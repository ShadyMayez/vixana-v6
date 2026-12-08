"""RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED: Vixana Core V5.7.1 for the app (``core_v5_7`` architecture).

Same steps as the benchmark runner ``run_vixana_core_v5_7_1`` (handoff ``tools/research/systems.py``) with the
frozen options (``docs/research/amlb_unseen_options.json`` key ``vixana_core_v5_7``; ``core_v5_7_freeze.json``;
the V5.7.1 guard in ``core_v5_7_1_freeze.json``):

1. V5.6 table preparation (``PrepV56``) with the frozen prep options (text off for regression), fitted on the
   training rows; its seconds come out of the core budget (at least half the budget is kept).
2. Regression: Core V5.7. Binary / multiclass: Core V5.5.1. Both through ``app_core_v5_7.fit_retained``, which
   keeps the fitted models so the result can be saved, loaded and used to predict new rows.
3. V5.7.1 small-data guard: classification with fewer than ``small_rows`` (400) training rows runs with
   ``calibrate=False`` and ``member_temperature=False``, and its probabilities are shrunk towards the training
   class frequencies ``pi`` with ``small_prior`` (1) pseudo-rows: p = (n p + s pi) / (n + s). Otherwise V5.7.

Objective per task, as frozen: ROC AUC (binary; minority class positive), log loss (multiclass), MAE (regression).
No GPU, no TabPFN; TabICLv2 (BSD-3-Clause) from a local checkpoint only.
"""

from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
SYSTEM_NAME = "Vixana Core V5.7.1"
ARCHITECTURE = "core_v5_7"
REPO_ROOT = Path(__file__).resolve().parents[2]
OPTIONS_FILE = REPO_ROOT / "docs" / "research" / "amlb_unseen_options.json"
FREEZE_FILE = REPO_ROOT / "docs" / "research" / "core_v5_7_freeze.json"
FREEZE_FILE_V5_7_1 = REPO_ROOT / "docs" / "research" / "core_v5_7_1_freeze.json"
OPTIONS_KEY = "vixana_core_v5_7"
METRIC_BY_TASK = {"BINARY": "roc_auc", "MULTICLASS": "log_loss", "REGRESSION": "mae"}
DEFAULT_SEED = 42
REGRESSION_MAX_CLASS_SHARE = 0.05  # numeric targets with more distinct values than this share are regression


def frozen_routes() -> dict[str, Any]:
    """The frozen ``core_v5_7`` routes, checked against the freeze record."""
    routes = json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))[OPTIONS_KEY]["core_v5_7"]
    frozen = json.loads(FREEZE_FILE.read_text(encoding="utf-8"))["config"]["core_v5_7"]
    if routes != frozen:
        raise RuntimeError("V5.7 options differ from the freeze record")
    return routes


def small_data_guard() -> tuple[int, float]:
    """``(small_rows, small_prior)`` from the V5.7.1 freeze record, whose V5.7 options must match V5.7's."""
    options = json.loads(FREEZE_FILE_V5_7_1.read_text(encoding="utf-8"))["options"]
    if options["core_v5_7"] != frozen_routes():
        raise RuntimeError("V5.7.1 options differ from the V5.7 freeze record")
    return int(options["small_rows"]), float(options["small_prior"])


def _portfolio(portfolio_file: str, lodo: bool) -> tuple[dict, ...]:
    """``tools/research/portfolio.resolve`` without leave-one-dataset-out (frozen ``lodo: false``)."""
    if lodo:
        raise ValueError("leave-one-dataset-out portfolios are benchmark-only")
    doc = json.loads((REPO_ROOT / portfolio_file).read_text(encoding="utf-8"))
    return tuple(doc["items"][name] for name in doc["final"])


def _core_options(opts: dict[str, Any], budget_seconds: float | None) -> dict[str, Any]:
    """``tools/research/systems._core_options``."""
    opts = dict(opts)
    if "learners" in opts:
        opts["learners"] = tuple(opts["learners"])
    if "portfolio_file" in opts:
        opts["portfolio"] = _portfolio(opts.pop("portfolio_file"), opts.pop("lodo", False))
    if budget_seconds and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(budget_seconds)
    return opts


def _identifier(name: str) -> str:
    """``tools/research/datasets._identifier``: LightGBM-safe column names."""
    out = "".join(c if c.isalnum() or c in "_.-" else "_" for c in str(name))
    return out if out[:1].isalpha() else f"f_{out}"


def _column_dict(df: pd.DataFrame, names: dict[str, str]) -> dict[str, list[Any]]:
    """Harness column dicts: numbers as floats (NaN/inf -> None), everything else as str, ``None`` for missing."""
    out: dict[str, list[Any]] = {}
    for raw, safe in names.items():
        col = df[raw] if raw in df.columns else pd.Series([None] * len(df), index=df.index)
        if pd.api.types.is_numeric_dtype(col) and not pd.api.types.is_bool_dtype(col):
            values = pd.to_numeric(col, errors="coerce").astype(float).to_numpy()
            out[safe] = [float(v) if math.isfinite(v) else None for v in values]
        else:
            out[safe] = [None if (v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA) else str(v)
                         for v in col.tolist()]
    return out


def infer_task_type(target: pd.Series, hint: str | None = None) -> str:
    hint = (hint or "auto").strip().lower()
    y = target.dropna()
    numeric = pd.api.types.is_numeric_dtype(y) and not pd.api.types.is_bool_dtype(y)
    if hint == "regression":
        if not numeric:
            raise ValueError("regression needs a numeric target column")
        return "REGRESSION"
    if hint in ("auto", ""):
        if numeric and y.nunique() > max(20, REGRESSION_MAX_CLASS_SHARE * len(y)):
            return "REGRESSION"
    elif hint not in ("classification", "binary", "multiclass"):
        raise ValueError(f"Core V5.7 supports classification and regression, not {hint!r}")
    levels = y.astype(str).nunique()
    if levels < 2:
        raise ValueError("the target needs at least two classes")
    return "BINARY" if levels == 2 else "MULTICLASS"


def _class_labels(target: pd.Series) -> pd.Series:
    """Class labels as strings; integral floats print as integers (1.0 -> "1")."""
    if pd.api.types.is_float_dtype(target):
        y = target.dropna()
        if len(y) and np.all(np.equal(np.mod(y, 1), 0)):
            return target.map(lambda v: None if pd.isna(v) else str(int(v)))
    return target.map(lambda v: None if pd.isna(v) else str(v))


class VixanaCoreV57Model:
    """Fitted V5.7.1 model: ``predict`` / ``predict_proba`` on raw frames with the training columns."""

    execution_class = EXECUTION_CLASS
    system_name = SYSTEM_NAME
    settings_name = "V5.7.1"
    engine = "cpu"
    architecture = ARCHITECTURE
    freeze_file = FREEZE_FILE_V5_7_1

    # ---------------------------------------------------------------- arm (overridden by G-final)
    def _routes(self) -> dict[str, Any]:
        return frozen_routes()

    def _small_guard(self) -> tuple[int, float]:
        return small_data_guard()

    def _core_config(self, regression: bool, small: bool, small_prior: float, routes: dict[str, Any], *,
                     n_rows: int, n_cols: int, budget: float | None, inner_budget: float | None,
                     say: Callable[[str], None]) -> Any:
        """``run_vixana_core_v5_7_1`` routing: the core config and ``self.route``."""
        from .v6 import research_core_v5_5_1 as V551
        from .v6 import research_core_v5_7 as V57
        if regression:
            Config, self.route = V57.CoreV57Config, "regression:v5_7"
            opts = routes.get("regression", {})
        else:
            Config, self.route = V551.CoreV551Config, "v5_7:classification:v5_5_1"
            opts = routes.get("classification", {})
            if small:
                opts = {**opts, "calibrate": False, "member_temperature": False}
                self.route = f"v5_7_1:small(n={n_rows},prior={small_prior:g}):" + self.route
            self.icl_checkpoint_available = Path(V551._icl_model_path()).is_file()
            if opts.get("icl") and not self.icl_checkpoint_available:
                say("TabICL checkpoint not found; the run continues without TabICL (differs from the frozen V5.7)")
        if not small:
            self.route = "v5_7_1:" + self.route
        return Config(**_core_options(opts, inner_budget))

    def __init__(self) -> None:
        self.target_col = ""
        self.task_type = ""
        self.metric_id = ""
        self.class_order: list[str] = []
        self.positive_class: str | None = None
        self.feature_names: dict[str, str] = {}
        self.prep: Any = None
        self.categories: dict[str, list[str]] = {}
        self.core: Any = None
        self.fit_report: Any = None
        self.prep_report: dict[str, list[str]] = {}
        self.prep_seconds = 0.0
        self.fit_seconds = 0.0
        self.budget_seconds: float | None = None
        self.seed = DEFAULT_SEED
        self.threads = 1
        self.route = ""
        self.oof_metrics: dict[str, float] = {}
        self.icl_checkpoint_available = False
        self.prior: list[float] | None = None  # V5.7.1: training class frequencies when the guard applies
        self.prior_rows = 0.0                  # n / (n + s) mixes the core's probabilities with ``prior``
        self.prior_weight = 0.0

    # ---------------------------------------------------------------- fit
    def fit(self, df: pd.DataFrame, target_col: str, *, task_hint: str | None = None,
            budget_seconds: float | None = None, seed: int = DEFAULT_SEED, threads: int = 1,
            n_eval_hint: int | None = None, progress: Callable[[str], None] | None = None) -> "VixanaCoreV57Model":
        from .v6.app_core_v5_7 import fit_retained
        from .v6.research_prep_v5_6 import PrepV56

        say = progress or (lambda _msg: None)
        if target_col not in df.columns:
            raise ValueError(f"target column {target_col!r} is not in the dataset")
        start = time.perf_counter()
        df = df[df[target_col].notna()].reset_index(drop=True)
        self.target_col, self.seed, self.threads, self.budget_seconds = target_col, int(seed), int(threads), budget_seconds
        self.task_type = infer_task_type(df[target_col], task_hint)
        self.metric_id = METRIC_BY_TASK[self.task_type]
        regression = self.task_type == "REGRESSION"
        if regression:
            targets: list[Any] = pd.to_numeric(df[target_col], errors="coerce").astype(float).tolist()
        else:
            labels = _class_labels(df[target_col])
            counts = labels.value_counts()
            if self.task_type == "BINARY":  # the minority class is the positive class (probability column 1)
                ordered = sorted(counts.index, key=lambda c: (counts[c], c))
                self.positive_class = ordered[0]
                self.class_order = [ordered[1], ordered[0]]
            else:
                self.class_order = sorted(counts.index)
            targets = labels.tolist()
        small_rows, small_prior = self._small_guard()
        small = not regression and len(df) < small_rows
        features = [c for c in df.columns if c != target_col]
        if not features:
            raise ValueError("the dataset needs at least one feature column")
        self.feature_names = {}
        for c in features:
            safe, j = _identifier(c), 1
            while safe in self.feature_names.values():
                safe, j = f"{_identifier(c)}_{j}", j + 1
            self.feature_names[c] = safe
        train = _column_dict(df, self.feature_names)

        routes = self._routes()
        options = {**routes.get("prep", {}), **(routes.get("prep_regression", {}) if regression else {})}
        say(f"Preparing {len(df)} rows x {len(features)} columns (dates, text, cleaning)")
        self.prep = PrepV56(self.task_type, tuple(self.class_order), self.seed, **options)
        train = self.prep.fit_transform(train, targets)
        self.prep_report = {k: list(v) for k, v in self.prep.report.items()}
        self.prep_seconds = time.perf_counter() - start
        budget = budget_seconds
        inner_budget = max(0.5 * budget, budget - self.prep_seconds) if budget else budget
        config = self._core_config(regression, small, small_prior, routes, n_rows=len(df), n_cols=len(features),
                                   budget=budget, inner_budget=inner_budget, say=say)
        say(f"Training {self.route} with the frozen {self.settings_name} settings ({self.metric_id})")
        hint = n_eval_hint if n_eval_hint is not None else max(1, round(len(df) / 9))
        self.core, self.fit_report, self.categories = fit_retained(
            config=config, task_type=self.task_type, metric_id=self.metric_id, class_order=self.class_order,
            positive_class=self.positive_class, seed=self.seed, threads=self.threads, train_features=train,
            train_targets=targets, n_eval_hint=hint)
        self.fit_seconds = time.perf_counter() - start
        if self.core is None:
            raise RuntimeError(f"{self.system_name} finished with no completed candidate")
        self.prior, self.prior_rows, self.prior_weight = None, 0.0, 0.0
        if small and small_prior > 0:
            index = {c: i for i, c in enumerate(self.class_order)}
            y = np.asarray([index[t] for t in targets], dtype=int)
            self.prior = (np.bincount(y, minlength=len(self.class_order)) / len(y)).tolist()
            self.prior_rows, self.prior_weight = float(len(y)), small_prior
        self.oof_metrics = self._oof_metrics(np.asarray(targets, dtype=object))
        self.oof_table = self._oof_table(np.asarray(targets, dtype=object))
        return self

    # ---------------------------------------------------------------- predict
    def __getstate__(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "_last_raw"}

    def _raw_predictions(self, df: pd.DataFrame) -> np.ndarray:
        if self.core is None:
            raise RuntimeError("model is not fitted")
        last = self.__dict__.get("_last_raw")
        if last is not None and last[0] is df:  # the registry calls predict and predict_proba on one frame
            return last[1]
        raw = self._compute_raw(df)
        self._last_raw = (df, raw)
        return raw

    def _compute_raw(self, df: pd.DataFrame) -> np.ndarray:
        from .v6.research_core_v2 import _frame
        prepared = self.prep.transform(_column_dict(df.reset_index(drop=True), self.feature_names))
        frame, _ = _frame(prepared, self.categories)
        return self._shrink(np.asarray(self.core.predict(frame), dtype=float))

    def _shrink(self, p: np.ndarray) -> np.ndarray:
        """V5.7.1: p = (n p + s pi) / (n + s) when the small-data guard applied; unchanged otherwise."""
        prior = self.__dict__.get("prior")  # models saved before V5.7.1 have no prior
        if prior is None or p.ndim != 2 or p.shape[1] != len(prior):
            return p
        n, s = self.prior_rows, self.prior_weight
        return (n * p + s * np.asarray(prior)) / (n + s)

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        if self.task_type == "REGRESSION":
            raise AttributeError("regression models have no class probabilities")
        return self._raw_predictions(df)

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        raw = self._raw_predictions(df)
        if self.task_type == "REGRESSION":
            return raw[:, 0]
        return np.asarray(self.class_order, dtype=object)[np.argmax(raw, axis=1)]

    # ---------------------------------------------------------------- reporting
    def _oof_metrics(self, targets: np.ndarray) -> dict[str, float]:
        report = self.fit_report
        rows = np.asarray(report.oof_rows, dtype=int)
        pred = self._shrink(np.asarray(report.oof_predictions, dtype=float))
        return compute_task_metrics(self.task_type, self.class_order, self.positive_class, targets[rows], pred)

    def _oof_table(self, targets: np.ndarray) -> dict[str, Any]:
        """Every scored row's out-of-fold prediction (from models that never saw that row), as plain lists, so the
        experiment notebook can recompute ``oof_metrics`` with scikit-learn alone."""
        report = self.fit_report
        rows = np.asarray(report.oof_rows, dtype=int)
        pred = self._shrink(np.asarray(report.oof_predictions, dtype=float))
        truth = targets[rows]
        return {"rows": rows.tolist(),
                "target": [float(v) for v in truth] if self.task_type == "REGRESSION" else [str(v) for v in truth],
                "predictions": pred.tolist()}

    def leaderboard(self) -> list[dict[str, Any]]:
        report = self.fit_report
        weights = report.ensemble_weights or {}
        rows = []
        for cand in report.candidates:
            rows.append({
                "model": cand.learner,
                "status": cand.status,
                "cv_score": None if cand.score is None or not math.isfinite(cand.score) else float(cand.score),
                "ensemble_weight": float(weights.get(cand.learner, 0.0)),
                "final_mode": getattr(cand, "final_mode", None),
                "cv_repeats": getattr(cand, "cv_repeats", 0),
                "seconds": float(cand.seconds or 0.0),
                "note": cand.failure or "",
            })
        for name, w in weights.items():
            if name.endswith("~holdout"):
                rows.append({"model": name, "status": "COMPLETED", "cv_score": None, "ensemble_weight": float(w),
                             "final_mode": "holdout_blend", "cv_repeats": 0, "seconds": 0.0, "note": ""})
        higher = self.metric_id == "roc_auc"
        rows.sort(key=lambda r: (r["status"] != "COMPLETED", -r["ensemble_weight"],
                                 math.inf if r["cv_score"] is None else (-r["cv_score"] if higher else r["cv_score"])))
        return rows

    def summary(self) -> dict[str, Any]:
        report = self.fit_report
        return {
            "system": self.system_name,
            "engine": self.__dict__.get("engine", self.engine),
            "architecture": self.architecture,
            "execution_class": EXECUTION_CLASS,
            "core_identity": report.core_identity,
            "route": self.route,
            "task_type": self.task_type,
            "metric_id": self.metric_id,
            "class_order": list(self.class_order),
            "positive_class": self.positive_class,
            "ensemble_selection_score": report.ensemble_selection_score,
            "ensemble_weights": dict(report.ensemble_weights),
            "best_single": report.best_single,
            "temperature": report.temperature,
            "selection_scheme": report.selection_scheme,
            "oof_metrics": dict(self.oof_metrics),
            "budget_seconds": self.budget_seconds,
            "prep_seconds": self.prep_seconds,
            "fit_seconds": self.fit_seconds,
            "seed": self.seed,
            "threads": self.threads,
            "prep_report": self.prep_report,
            "icl_checkpoint_available": self.icl_checkpoint_available,
            "small_data_guard": None if self.prior is None else {
                "train_rows": int(self.prior_rows), "prior_rows": self.prior_weight,
                "class_prior": dict(zip(self.class_order, self.prior)), "calibrate": False,
                "member_temperature": False},
            "notes": list(report.notes),
            "freeze_record": str(Path(self.freeze_file).relative_to(REPO_ROOT)),
        }

    def save(self, path: str | Path) -> Path:
        """Pickle with cloudpickle (local classes and closures in the frozen learners); ``joblib.load`` reads it."""
        import cloudpickle
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            cloudpickle.dump(self, handle)
        return path

    @staticmethod
    def load(path: str | Path) -> "VixanaCoreV57Model":
        import joblib
        model = joblib.load(path)
        if not isinstance(model, VixanaCoreV57Model):
            raise TypeError("not a Vixana Core model file")
        return model


def compute_task_metrics(task_type: str, class_order: list[str], positive_class: str | None,
                         y_true: Any, pred: np.ndarray) -> dict[str, float]:
    from sklearn import metrics as M
    y_true = np.asarray(y_true, dtype=object)
    if task_type == "REGRESSION":
        y = y_true.astype(float)
        p = pred[:, 0] if pred.ndim == 2 else pred
        return {"mae": float(M.mean_absolute_error(y, p)), "rmse": float(math.sqrt(M.mean_squared_error(y, p))),
                "r2": float(M.r2_score(y, p))}
    index = {c: i for i, c in enumerate(class_order)}
    keep = np.asarray([str(v) in index for v in y_true])
    y = np.asarray([index[str(v)] for v in y_true[keep]], dtype=int)
    proba = np.clip(pred[keep], 1e-15, 1.0)
    proba = proba / proba.sum(axis=1, keepdims=True)
    labels = np.argmax(proba, axis=1)
    out = {"rows_scored": float(keep.sum()), "rows_unseen_class": float((~keep).sum()),
           "accuracy": float(M.accuracy_score(y, labels)),
           "balanced_accuracy": float(M.balanced_accuracy_score(y, labels)),
           "log_loss": float(M.log_loss(y, proba, labels=list(range(len(class_order)))))}
    if task_type == "BINARY":
        out["roc_auc"] = float(M.roc_auc_score(y, proba[:, 1]))
        out["f1"] = float(M.f1_score(y, labels))
    else:
        out["f1_macro"] = float(M.f1_score(y, labels, average="macro"))
        try:
            out["roc_auc_ovr"] = float(M.roc_auc_score(y, proba, multi_class="ovr", labels=list(range(len(class_order)))))
        except ValueError:
            pass
    return out


def default_threads() -> int:
    raw = os.environ.get("VIXANA_CORE_THREADS")
    if raw:
        return max(1, int(raw))
    return max(1, min(4, (os.cpu_count() or 2) // 2))

