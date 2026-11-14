"""AutoGluon-style API over the consolidated engine (``docs/research/engine_P2_contract.md``).

    p = VixanaPredictor(label="y", problem_type=None, eval_metric=None, path="models/run1")
    p.fit(train_df, time_limit=300, presets="best_cpu", seed=0)
    p.predict(df); p.predict_proba(df); p.leaderboard(); p.fit_summary()
    p.save(); VixanaPredictor.load("models/run1")

``fit`` runs the frozen arm (``compat.run_best_cpu`` / ``run_best_gpu``) on the training rows and keeps the fitted
state; ``predict`` replays the eval-prediction path on new rows (``core.replay``) without refitting.

The frozen arms always predicted their evaluation rows inside the timed run. ``fit`` therefore also predicts a
batch inside the run: ``predict_batch`` if given (the parity setting: the same batch the frozen arm saw), else
one probe row (a copy of the first training row's features). That batch decides two composition rules that
read the eval-batch size (k-NN work, CPU TabICL projection) and the time the run spends predicting it; see the
transductive list in the P2 report. A later ``predict`` replays the fixed ensemble on any batch.

Task types at this boundary are exactly ``BINARY`` / ``MULTICLASS`` / ``REGRESSION`` (``config.TaskType``);
anything else raises ``ValueError``. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import copy
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import __version__
from .config import TaskType, normalise_task_type
from .core.common import EXECUTION_CLASS
from .persist import checkpoint_refs, digest_drift, read_state, source_digests, write_state

CLASS_MAX_UNIQUE, CLASS_MAX_SHARE = 20, 0.05  # integer targets: classification at <= 20 values and <= 5% unique
METRICS = {"BINARY": ("roc_auc", "log_loss"), "MULTICLASS": ("log_loss",), "REGRESSION": ("mae",)}
DEFAULT_METRIC = {"BINARY": "roc_auc", "MULTICLASS": "log_loss", "REGRESSION": "mae"}
MANIFEST_FORMAT = "vixana-predictor/1"


def infer_problem(y: pd.Series, problem_type: Any = None, eval_metric: str | None = None) -> tuple[str, str]:
    """(task type, metric) for target ``y`` (engine_P2_contract.md §2); an explicit ``problem_type`` or
    ``eval_metric`` always wins, and is validated against what the cores implement."""
    unique = int(y.nunique(dropna=True))
    if problem_type is not None:
        task = normalise_task_type(problem_type)
    else:
        dtype = y.dtype
        categorical = (isinstance(dtype, pd.CategoricalDtype) or dtype == object or pd.api.types.is_bool_dtype(dtype)
                       or isinstance(dtype, pd.StringDtype))
        small_int = (pd.api.types.is_integer_dtype(dtype) and not pd.api.types.is_bool_dtype(dtype)
                     and unique <= CLASS_MAX_UNIQUE and unique <= CLASS_MAX_SHARE * len(y))
        if categorical or small_int:
            task = TaskType.BINARY.value if unique == 2 else TaskType.MULTICLASS.value
        else:
            task = TaskType.REGRESSION.value
    if task == "BINARY" and unique != 2:
        raise ValueError(f"BINARY needs exactly 2 classes, the target has {unique}")
    if task == "MULTICLASS" and unique < 3:
        raise ValueError(f"MULTICLASS needs at least 3 classes, the target has {unique}")
    metric = eval_metric if eval_metric is not None else DEFAULT_METRIC[task]
    if metric not in METRICS[task]:
        raise ValueError(f"metric {metric!r} is not implemented for {task}; the cores score {METRICS[task]}")
    return task, metric


def target_encoding(y_raw: pd.Series, task: str, metric: str) -> tuple[pd.Series, list[str], str | None]:
    """``load_dev``'s target conversion (copied; keyed on the task instead of the metric, equivalent for the pairs
    ``infer_problem`` allows): class labels as strings in sorted order, the positive class (roc_auc: the
    sorted-last class) in probability column 1; regression targets as floats."""
    y = y_raw.astype(str) if task != "REGRESSION" else y_raw.astype(float)
    class_order = sorted(y.unique().tolist()) if task != "REGRESSION" else []
    positive = None
    if metric == "roc_auc" and len(class_order) == 2:
        positive = class_order[1]  # sorted-last class, probability column 1
    if positive is not None:
        class_order = [c for c in class_order if c != positive] + [positive]
    return y, class_order, positive


def _column_key(c: Any) -> str:
    """``tools/research/dev_suite.load_dev``'s column key rule (copied)."""
    key = re.sub(r"[^A-Za-z0-9_.-]", "_", str(c))
    key = key if key[:1].isalpha() else f"f_{key}"
    return key


def convert_features(df: pd.DataFrame) -> tuple[dict[str, list], list[dict]]:
    """``load_dev``'s feature conversion (copied, not imported): categorical / object / bool columns -> strings,
    everything else -> floats, missing -> ``None``. Also returns the column schema the conversion chose."""
    feats: dict[str, list] = {}
    schema: list[dict] = []
    for c in df.columns:
        col = df[c]
        key = _column_key(c)
        if key in feats:
            raise ValueError(f"columns {c!r} and another column both map to the key {key!r}")
        if isinstance(col.dtype, pd.CategoricalDtype) or col.dtype == object or col.dtype == bool:
            feats[key] = [None if pd.isna(v) else str(v) for v in col]
            kind = "str"
        else:
            feats[key] = [None if pd.isna(v) else float(v) for v in col.astype(float)]
            kind = "float"
        schema.append({"name": str(c), "key": key, "kind": kind, "dtype": str(col.dtype)})
    return feats, schema


def convert_with_schema(df: pd.DataFrame, schema: list[dict]) -> dict[str, list]:
    """The same conversion for new rows, with each column's kind fixed by the training schema (a batch's own
    dtype inference can differ from the training table's, e.g. an all-missing column)."""
    by_name = {str(c): c for c in df.columns}
    missing = [s["name"] for s in schema if s["name"] not in by_name]
    if missing:
        raise ValueError(f"columns missing from the data to predict: {missing}")
    feats: dict[str, list] = {}
    for s in schema:
        col = df[by_name[s["name"]]]
        if s["kind"] == "str":
            feats[s["key"]] = [None if pd.isna(v) else str(v) for v in col]
        else:
            feats[s["key"]] = [None if pd.isna(v) else float(v) for v in col.astype(float)]
    return feats


class VixanaPredictor:
    """Train once, save, load, predict new rows later (engine_P2_contract.md §2)."""

    def __init__(self, label: str, problem_type: Any = None, eval_metric: str | None = None,
                 path: str | os.PathLike | None = None):
        self.label = label
        self.problem_type = None if problem_type is None else normalise_task_type(problem_type)
        self.eval_metric = eval_metric
        self.path = None if path is None else Path(path)
        self._fitted: dict | None = None
        self._manifest: dict | None = None

    # ------------------------------------------------------------------------------------------------ fit
    def fit(self, train_data: pd.DataFrame, time_limit: float | None = None, presets: str = "best_cpu",
            seed: int = 0, *, num_cpus: int | None = None, options: dict | None = None,
            predict_batch: pd.DataFrame | None = None, keep_all_models: bool = False) -> "VixanaPredictor":
        """Fit on ``train_data`` (features plus the ``label`` column).

        - ``presets``: ``best_cpu`` or ``best_gpu`` (``presets.PRESETS``).
        - ``options``: top-level option blocks that replace the preset's (e.g. a light profile), as in
          ``compat.run_bundle``; ``None`` = the preset alone.
        - ``predict_batch``: rows the run also predicts inside its timed phase, as the frozen arms do with their
          evaluation rows (default: one probe row). ``predict`` on the same rows must return the same floats.
        - ``keep_all_models``: keep the fold models of every completed candidate, not only the ensemble's.
        """
        from .compat import ARMS, FIT_STATE_KEY
        from .core.replay import needed_members
        from .presets import PRESETS

        if presets not in ARMS:
            raise ValueError(f"unknown preset {presets!r}; expected one of {sorted(ARMS)}")
        if self.label not in train_data.columns:
            raise ValueError(f"label column {self.label!r} not in the training data")
        start = time.perf_counter()
        y_raw = train_data[self.label]
        if y_raw.isna().any():
            raise ValueError("the label has missing values")
        task, metric = infer_problem(y_raw, self.problem_type, self.eval_metric)
        features = train_data.drop(columns=[self.label])
        feats, schema = convert_features(features)
        y, class_order, positive = target_encoding(y_raw, task, metric)
        label_values = {str(v): v for v in y_raw.tolist()} if task != "REGRESSION" else {}
        if predict_batch is not None:
            eval_feats = convert_with_schema(predict_batch, schema)
        else:
            eval_feats = {key: values[:1] for key, values in feats.items()}
        n_eval = len(next(iter(eval_feats.values()))) if eval_feats else 0
        if n_eval == 0:
            raise ValueError("predict_batch has no rows")
        fit_state: dict = {}
        task_fields = {
            "execution_class": EXECUTION_CLASS, "openml_task_id": None, "task_type": task, "target": self.label,
            "metric_id": metric, "class_order": class_order, "positive_class": positive, "seed": int(seed),
            "threads": int(num_cpus or os.cpu_count() or 1), "train_row_ids": [str(i) for i in range(len(y))],
            "eval_row_ids": [f"eval-{i}" for i in range(n_eval)], "train_features": feats,
            "train_targets": y.tolist(), "eval_features": eval_feats,
            "framework_budget_seconds": None if time_limit is None else float(time_limit),
        }
        option_blocks = copy.deepcopy(PRESETS[presets])
        option_blocks.update(copy.deepcopy(options or {}))
        bundle = {**option_blocks, **task_fields, FIT_STATE_KEY: fit_state}
        out = ARMS[presets](bundle)
        if out.get("predictions") is None:
            raise RuntimeError(f"fit failed ({out.get('status')}): {out.get('notes')}")
        # small-data guard, as guards.small_data_guard computes it (same statements)
        n = len(bundle["train_targets"])
        small = not (bundle["task_type"] == "REGRESSION" or n >= bundle.get("small_rows", 400))
        s = float(bundle.get("small_prior", 1.0))
        pi = None
        if small:
            order = list(bundle["class_order"])
            y_codes = np.array([order.index(str(v)) if str(v) in order else order.index(v)
                                for v in bundle["train_targets"]])
            pi = np.bincount(y_codes, minlength=len(order)) / n
        core = fit_state["core"]
        core["core_kind"] = fit_state["core_kind"]
        keep = set(core["bag_log"]) if keep_all_models else (
            set(needed_members(core)) if core["mode"] == "ensemble" else set())
        core["bag_log"] = {name: log for name, log in core["bag_log"].items() if name in keep}
        core.pop("passes", None)
        fit_seconds = time.perf_counter() - start
        result_keys = ("core_identity", "selection_scheme", "ensemble_weights", "ensemble_selection_score",
                       "temperature", "best_single", "wall_seconds", "peak_rss_bytes", "status", "notes", "route",
                       "prep_report", "prep_seconds")
        self._fitted = {
            "task_type": task, "metric_id": metric, "class_order": class_order, "positive_class": positive,
            "label_values": label_values, "schema": schema, "preset": presets, "options": option_blocks,
            "prep": fit_state["prep"], "core": core, "lane": fit_state["lane"],
            "small": {"applied": small, "n": n, "s": s, "pi": pi},
            "candidates": out["candidates"], "result": {key: out.get(key) for key in result_keys},
            "inline_predictions": np.asarray(out["predictions"], dtype=float),
            "timings": {"fit_seconds": fit_seconds, "prep_seconds": out.get("prep_seconds"),
                        "core_wall_seconds": out.get("wall_seconds")},
            "seed": int(seed), "threads": task_fields["threads"], "time_limit": time_limit,
            "fit_batch_rows": n_eval, "keep_all_models": keep_all_models,
        }
        self.problem_type, self.eval_metric = task, metric
        return self

    # -------------------------------------------------------------------------------------------- predict
    def _require_fit(self) -> dict:
        if self._fitted is None:
            raise RuntimeError("the predictor is not fitted")
        return self._fitted

    def _predict_array(self, data: pd.DataFrame) -> np.ndarray:
        """Replayed eval predictions (rows in ``class_order`` probability columns, or one regression column)."""
        from .core.replay import gpu_labels, replay
        from .encoding import _frame
        from .lanes.gpu import lane_predict

        st = self._require_fit()
        if len(data) == 0:
            raise ValueError("no rows to predict")
        feats = convert_with_schema(data.drop(columns=[self.label], errors="ignore"), st["schema"])
        evals = st["prep"].transform(feats)
        core = st["core"]
        gpu_tests: dict[str, np.ndarray] = {}
        labels = gpu_labels(core) if core["mode"] == "ensemble" else []
        if labels:
            cfg = core["config"]
            gpu_tests = lane_predict(labels, cfg.gpu_members, task_type=core["task_type"],
                                     metric_id=core["metric_id"], k=core["k"], seed=core["seed"],
                                     estimators=cfg.gpu_estimators, context_rows=cfg.gpu_context_rows,
                                     max_features=cfg.gpu_max_features, X=core["X"], y=core["y"],
                                     X_eval=_frame(evals, core["cats"])[0])
        out = {"predictions": replay(core, evals, gpu_tests)}
        small = st["small"]
        if small["applied"]:  # guards.small_data_guard's shrink towards the training class frequencies
            n, s, pi, order = small["n"], small["s"], small["pi"], list(st["class_order"])
            if s > 0 and out.get("predictions"):
                p = np.asarray(out["predictions"], dtype=float)
                if p.ndim == 2 and p.shape[1] == len(order):
                    out["predictions"] = ((n * p + s * pi) / (n + s)).tolist()
        return np.asarray(out["predictions"], dtype=float)

    def predict_proba(self, data: pd.DataFrame) -> pd.DataFrame:
        st = self._require_fit()
        if st["task_type"] == "REGRESSION":
            raise ValueError("predict_proba is for classification")
        p = self._predict_array(data)
        return pd.DataFrame(p, columns=[st["label_values"].get(c, c) for c in st["class_order"]], index=data.index)

    def predict(self, data: pd.DataFrame) -> pd.Series:
        st = self._require_fit()
        p = self._predict_array(data)
        if st["task_type"] == "REGRESSION":
            return pd.Series(p[:, 0], index=data.index, name=self.label)
        order = st["class_order"]
        return pd.Series([st["label_values"].get(order[i], order[i]) for i in np.argmax(p, axis=1)],
                         index=data.index, name=self.label)

    # ------------------------------------------------------------------------------------------- reports
    def leaderboard(self) -> pd.DataFrame:
        """One row per candidate: CV score, status, timings, final mode and ensemble weight."""
        st = self._require_fit()
        weights = st["result"]["ensemble_weights"] or {}
        specs = st["core"].get("specs", {})
        rows = [{"model": c["learner"], "family": specs.get(c["learner"], (None,))[0], "status": c["status"],
                 "score_val": c["score"], "fit_seconds": c["seconds"], "fold_seconds": c["fold_seconds"],
                 "cv_repeats": c["cv_repeats"], "final_mode": c["final_mode"],
                 "weight": weights.get(c["learner"], 0.0), "failure": c["failure"]} for c in st["candidates"]]
        board = pd.DataFrame(rows, columns=["model", "family", "status", "score_val", "fit_seconds", "fold_seconds",
                                            "cv_repeats", "final_mode", "weight", "failure"])
        higher = st["metric_id"] == "roc_auc"
        return board.sort_values("score_val", ascending=not higher, na_position="last").reset_index(drop=True)

    def fit_summary(self) -> dict:
        """Members, weights, CV scores, route and timings."""
        st = self._require_fit()
        res = st["result"]
        return {
            "problem_type": st["task_type"], "eval_metric": st["metric_id"], "class_order": st["class_order"],
            "positive_class": st["positive_class"], "preset": st["preset"], "route": res["route"],
            "core_identity": res["core_identity"], "members": list(res["ensemble_weights"] or {}),
            "ensemble_weights": res["ensemble_weights"], "ensemble_selection_score": res["ensemble_selection_score"],
            "best_single": res["best_single"], "temperature": res["temperature"],
            "selection_scheme": res["selection_scheme"], "small_data_prior": st["small"]["applied"],
            "cv_scores": {c["learner"]: c["score"] for c in st["candidates"] if c["status"] == "COMPLETED"},
            "timings": st["timings"], "notes": res["notes"], "prep_report": res["prep_report"],
        }

    def fitted_members(self) -> dict[str, list]:
        """Fitted estimators the predictor holds, by candidate: fold models, then refits / extra seeds."""
        core = self._require_fit()["core"]
        out: dict[str, list] = {}
        for name, log in core.get("bag_log", {}).items():
            for entry in log:
                if entry[0] in ("pass", "repeat"):
                    out.setdefault(name, []).extend(est for _, _, est in entry[-1])
        for name, ops in core.get("member_log", {}).items():
            out.setdefault(name, []).extend(op[1] for op in ops if op[0] == "refit")
        return out

    # ---------------------------------------------------------------------------------------- persistence
    def save(self, path: str | os.PathLike | None = None) -> Path:
        st = self._require_fit()
        directory = Path(path) if path is not None else self.path
        if directory is None:
            raise ValueError("no path: pass one to save() or to VixanaPredictor(path=...)")
        directory.mkdir(parents=True, exist_ok=True)
        torch_files = write_state(directory, st)
        manifest = {
            "format": MANIFEST_FORMAT, "execution_class": EXECUTION_CLASS, "engine_version": __version__,
            "engine_sources": source_digests(), "label": self.label, "preset": st["preset"],
            "options": st["options"], "problem_type": st["task_type"], "eval_metric": st["metric_id"],
            "class_order": st["class_order"], "positive_class": st["positive_class"], "columns": st["schema"],
            "timings": st["timings"], "route": st["result"]["route"], "seed": st["seed"],
            "threads": st["threads"], "time_limit": st["time_limit"], "fit_batch_rows": st["fit_batch_rows"],
            "checkpoints": checkpoint_refs(st["core"]), "files": {"state": "state.joblib", "torch": torch_files},
        }
        (directory / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str))
        self.path, self._manifest = directory, manifest
        return directory

    @classmethod
    def load(cls, path: str | os.PathLike, allow_version_drift: bool = False) -> "VixanaPredictor":
        """Load a saved predictor. Refuses (``ValueError``) when any engine source file's sha256 differs from the
        manifest, unless ``allow_version_drift=True``."""
        directory = Path(path)
        manifest = json.loads((directory / "manifest.json").read_text())
        if manifest.get("format") != MANIFEST_FORMAT:
            raise ValueError(f"not a Vixana predictor directory (format {manifest.get('format')!r})")
        drift = digest_drift(manifest.get("engine_sources", {}))
        if drift and not allow_version_drift:
            raise ValueError("engine source drift since this predictor was saved (pass allow_version_drift=True "
                             "to load anyway): " + "; ".join(drift))
        predictor = cls(manifest["label"], manifest["problem_type"], manifest["eval_metric"], directory)
        predictor._fitted = read_state(directory, manifest["files"]["torch"])
        predictor._manifest = manifest
        return predictor
