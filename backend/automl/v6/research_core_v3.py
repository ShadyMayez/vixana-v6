"""RESEARCH_ONLY Core V3 candidate: bagged multi-config portfolio + stacking + ensemble selection.

Architecture references (open-source AutoML):
- AutoGluon-Tabular (Erickson et al., 2020): k-fold bagging where the fold models are kept and
  averaged at prediction time (no refit), multi-layer stacking on out-of-fold predictions, and a
  final greedy weighted ensemble.
- TabRepo (Salinas & Erickson, 2023): a fixed zero-shot *portfolio* of several configurations per
  model family beats tuning a single default; candidates are ranked by expected value per cost.
- Caruana et al. (2004): ensemble selection with replacement on OOF predictions.

Each mechanism is switchable (``bagging``, ``stacking``, ``portfolio``) so ablations stay possible.
A wall-clock ``time_budget_seconds`` is honoured by projecting each candidate's cost from the
previous ones and skipping candidates that would not finish (recorded as NOT_RUN).
Held-out rows arrive without labels; all selection uses outer-train rows only.
"""

from __future__ import annotations

import math
import resource
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from .research_core_v2 import _Metric, _caruana, _frame, _ordinal

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
CORE_V3_IDENTITY = "V6_CORE_V3_RESEARCH_CANDIDATE/1"

# (name, family, params). Order = priority: strong, cheap configs first (TabRepo-style greedy order).
PORTFOLIO: tuple[tuple[str, str, dict[str, Any]], ...] = (
    ("lgb_default", "lightgbm", {"learning_rate": 0.05, "num_leaves": 31, "min_child_samples": 20,
                                 "feature_fraction": 0.9, "bagging_fraction": 1.0}),
    ("cat_d6", "catboost", {"depth": 6, "learning_rate": 0.08, "l2_leaf_reg": 3}),
    ("xgb_d6", "xgboost", {"max_depth": 6, "learning_rate": 0.05, "subsample": 0.8, "colsample_bytree": 0.8,
                           "min_child_weight": 1}),
    ("lgb_large", "lightgbm", {"learning_rate": 0.03, "num_leaves": 128, "min_child_samples": 10,
                               "feature_fraction": 0.7, "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 1.0}),
    ("extra_trees", "extra_trees", {}),
    ("random_forest", "random_forest", {}),
    ("linear", "linear", {}),
    ("cat_d8", "catboost", {"depth": 8, "learning_rate": 0.05, "l2_leaf_reg": 5}),
    ("xgb_d10", "xgboost", {"max_depth": 10, "learning_rate": 0.03, "subsample": 0.7, "colsample_bytree": 0.6,
                            "min_child_weight": 3}),
    ("lgb_small", "lightgbm", {"learning_rate": 0.05, "num_leaves": 8, "min_child_samples": 40,
                               "feature_fraction": 0.6, "lambda_l2": 5.0}),
)
STACKER_NAMES = ("lgb_default", "linear")


@dataclass(frozen=True)
class CoreV3Config:
    bagging: bool = True             # keep k fold models and average them (no refit)
    folds: int = 5
    large_rows: int = 100000         # above this: 3 folds and trimmed portfolio
    portfolio: str = "full"          # "full" | "one_per_family"
    stacking: bool = True            # L2 models on original features + L1 OOF predictions
    ensemble: bool = True
    ensemble_rounds: int = 40
    time_budget_seconds: float | None = None
    max_rounds_boosting: int = 4000
    early_stopping_rounds: int = 50


@dataclass
class V3Candidate:
    name: str
    layer: int
    status: str = "NOT_RUN"
    score: float | None = None
    seconds: float = 0.0
    iterations: list[int] = field(default_factory=list)
    failure: str | None = None


@dataclass
class CoreV3Result:
    execution_class: str
    core_identity: str
    config: dict[str, Any]
    seed: int
    folds: int
    candidates: list[V3Candidate]
    ensemble_weights: dict[str, float]
    ensemble_oof_score: float | None
    best_single: str | None
    eval_row_ids: tuple[str, ...]
    eval_predictions: list[list[float]] | None
    wall_seconds: float = 0.0
    peak_rss_bytes: int = 0
    status: str = "FAILED"
    notes: list[str] = field(default_factory=list)


def _model(family: str, params: dict[str, Any], task_type: str, metric_id: str, n_classes: int, seed: int,
           threads: int, n_rows: int, cfg: CoreV3Config) -> Any:
    regression = task_type == "REGRESSION"
    rs = seed % (2**31)
    if family == "lightgbm":
        import lightgbm as lgb
        objective = ("l1" if metric_id == "mae" else "l2") if regression else ("binary" if n_classes == 2 else "multiclass")
        cls = lgb.LGBMRegressor if regression else lgb.LGBMClassifier
        return cls(n_estimators=cfg.max_rounds_boosting, objective=objective, random_state=rs, n_jobs=threads,
                   verbose=-1, **params)
    if family == "xgboost":
        import xgboost as xgb
        cls = xgb.XGBRegressor if regression else xgb.XGBClassifier
        extra = {"objective": "reg:absoluteerror"} if regression and metric_id == "mae" else {}
        return cls(n_estimators=cfg.max_rounds_boosting, tree_method="hist", enable_categorical=True,
                   early_stopping_rounds=cfg.early_stopping_rounds, random_state=rs, n_jobs=threads,
                   max_cat_to_onehot=1, **extra, **params)
    if family == "catboost":
        from catboost import CatBoostClassifier, CatBoostRegressor
        kw = dict(iterations=cfg.max_rounds_boosting, random_seed=rs, thread_count=threads, verbose=0,
                  allow_writing_files=False, od_type="Iter", od_wait=cfg.early_stopping_rounds, **params)
        if regression:
            return CatBoostRegressor(loss_function="MAE" if metric_id == "mae" else "RMSE", **kw)
        return CatBoostClassifier(loss_function="Logloss" if n_classes == 2 else "MultiClass", **kw)
    if family in ("extra_trees", "random_forest"):
        from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor, RandomForestClassifier, RandomForestRegressor
        n_est = 300 if n_rows <= 100000 else 100
        if family == "extra_trees":
            cls = ExtraTreesRegressor if regression else ExtraTreesClassifier
        else:
            cls = RandomForestRegressor if regression else RandomForestClassifier
        mf = 0.5 if regression else "sqrt"
        crit = {"criterion": "absolute_error"} if regression and metric_id == "mae" and n_rows <= 5000 else {}
        return cls(n_estimators=n_est, max_features=mf, min_samples_leaf=2 if regression else 1, n_jobs=threads,
                   random_state=rs, **crit)
    if family == "linear":
        from sklearn.compose import make_column_selector, make_column_transformer
        from sklearn.impute import SimpleImputer
        from sklearn.linear_model import LogisticRegression, Ridge
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import OneHotEncoder, QuantileTransformer
        pre = make_column_transformer(
            (make_pipeline(SimpleImputer(strategy="median"),
                           QuantileTransformer(n_quantiles=min(1000, max(10, n_rows // 2)), output_distribution="normal",
                                               random_state=rs)),
             make_column_selector(dtype_include="number")),
            (make_pipeline(SimpleImputer(strategy="most_frequent"),
                           OneHotEncoder(handle_unknown="ignore", min_frequency=10, sparse_output=False)),
             make_column_selector(dtype_include="category")),
        )
        return make_pipeline(pre, Ridge(alpha=1.0) if regression else LogisticRegression(C=1.0, max_iter=3000))
    raise ValueError(family)


def _fit_predict(family: str, est: Any, Xtr: pd.DataFrame, ytr: np.ndarray, Xva: pd.DataFrame, yva: np.ndarray,
                 others: list[pd.DataFrame], regression: bool, k: int, cfg: CoreV3Config) -> tuple[list[np.ndarray], int | None]:
    """Fit on (Xtr, ytr) with early stopping on (Xva, yva); predict Xva and every frame in ``others``."""
    it = None
    if family == "catboost":
        cats = [c for c in Xtr.columns if isinstance(Xtr[c].dtype, pd.CategoricalDtype)]
        conv = lambda f: f.assign(**{c: f[c].astype(str) for c in cats})  # noqa: E731
        est.fit(conv(Xtr), ytr, cat_features=cats, eval_set=(conv(Xva), yva), use_best_model=True)
        it = int(est.get_best_iteration() or 0) + 1
        view = conv
    elif family == "lightgbm":
        import lightgbm as lgb
        est.fit(Xtr, ytr, eval_set=[(Xva, yva)], callbacks=[lgb.early_stopping(cfg.early_stopping_rounds, verbose=False)])
        it = int(est.best_iteration_ or est.n_estimators)
        view = lambda f: f  # noqa: E731
    elif family == "xgboost":
        est.fit(Xtr, ytr, eval_set=[(Xva, yva)], verbose=False)
        it = int(getattr(est, "best_iteration", 0) or 0) + 1
        view = lambda f: f  # noqa: E731
    elif family in ("extra_trees", "random_forest"):
        est.fit(_ordinal(Xtr), ytr)
        view = _ordinal
    else:
        est.fit(Xtr, ytr)
        view = lambda f: f  # noqa: E731
    outs = []
    for frame in [Xva, *others]:
        V = view(frame)
        if regression:
            outs.append(np.asarray(est.predict(V), dtype=float).reshape(-1, 1))
        else:
            proba = np.asarray(est.predict_proba(V), dtype=float)
            out = np.zeros((len(frame), k))
            out[:, [int(c) for c in est.classes_]] = proba
            outs.append(out)
    return outs, it


def run_core_v3(*, config: CoreV3Config, task_type: str, metric_id: str, class_order: Sequence[str],
                positive_class: str | None, seed: int, threads: int,
                train_features: Mapping[str, Sequence[Any]], train_targets: Sequence[Any],
                train_row_ids: Sequence[str], eval_features: Mapping[str, Sequence[Any]],
                eval_row_ids: Sequence[str]) -> CoreV3Result:
    from sklearn.model_selection import KFold, StratifiedKFold, train_test_split

    t0 = time.perf_counter()
    deadline = t0 + config.time_budget_seconds if config.time_budget_seconds else math.inf
    regression = task_type == "REGRESSION"
    if set(train_row_ids) & set(eval_row_ids):
        raise ValueError("train/eval row overlap")
    X, cats = _frame(train_features, None)
    X_eval, _ = _frame(eval_features, cats)
    if regression:
        y = np.asarray(train_targets, dtype=float)
    else:
        index = {c: i for i, c in enumerate(class_order)}
        y = np.asarray([index[str(v)] for v in train_targets], dtype=int)
    n, k = len(y), (1 if regression else len(class_order))
    metric = _Metric(metric_id, class_order, positive_class)
    large = n > config.large_rows
    n_folds = (3 if large else config.folds) if config.bagging else 1
    if config.bagging:
        splitter = (KFold if regression else StratifiedKFold)(n_folds, shuffle=True, random_state=seed % (2**31))
        folds = list(splitter.split(np.zeros(n), y))
    else:
        tr, va = train_test_split(np.arange(n), test_size=0.2, random_state=seed % (2**31),
                                  stratify=None if regression else y)
        folds = [(tr, va)]
    sel = np.concatenate([va for _, va in folds])
    portfolio = list(PORTFOLIO)
    if config.portfolio == "one_per_family":
        seen: set[str] = set()
        portfolio = [p for p in portfolio if not (p[1] in seen or seen.add(p[1]))]
    if large:
        portfolio = [p for p in portfolio if p[0] in ("lgb_default", "cat_d6", "xgb_d6", "lgb_large", "extra_trees", "linear")]

    candidates: list[V3Candidate] = []
    oof: dict[str, np.ndarray] = {}
    test: dict[str, np.ndarray] = {}
    costs: list[float] = []

    def run_layer(entries: list[tuple[str, str, dict[str, Any]]], layer: int, Xl: pd.DataFrame, Xl_eval: pd.DataFrame) -> None:
        for name, family, params in entries:
            cand = V3Candidate(name=f"L{layer}_{name}", layer=layer)
            candidates.append(cand)
            projected = (max(costs) if costs else 0.0)
            if time.perf_counter() + projected > deadline:
                cand.failure = "TIME_BUDGET_PROJECTION"
                continue
            start = time.perf_counter()
            try:
                pred_oof = np.zeros((n, k))
                pred_test = np.zeros((len(Xl_eval), k))
                for tr, va in folds:
                    est = _model(family, params, task_type, metric_id, k, seed, threads, len(tr), config)
                    (p_va, p_te), it = _fit_predict(family, est, Xl.iloc[tr], y[tr], Xl.iloc[va], y[va], [Xl_eval],
                                                    regression, k, config)
                    pred_oof[va] = p_va
                    pred_test += p_te / len(folds)
                    if it:
                        cand.iterations.append(it)
                    if time.perf_counter() > deadline and (tr, va) is not folds[-1]:
                        raise TimeoutError("time budget reached inside bagging")
                cand.score = metric(y[sel], pred_oof[sel])
                cand.status = "COMPLETED"
                oof[cand.name], test[cand.name] = pred_oof, pred_test
            except Exception as exc:
                cand.status, cand.failure = "FAILED", f"{type(exc).__name__}: {exc}"[:300]
            cand.seconds = time.perf_counter() - start
            costs.append(cand.seconds)

    run_layer(portfolio, 1, X, X_eval)
    done1 = [c for c in candidates if c.status == "COMPLETED"]
    notes: list[str] = []
    if config.stacking and config.bagging and len(done1) >= 2:
        # L2 features: original columns + L1 OOF predictions (test side uses the bagged test predictions).
        def stack_cols(store: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
            cols = {}
            for c in done1:
                arr = store[c.name]
                for j in range(arr.shape[1] if not (k == 2) else 1):
                    cols[f"s_{c.name}_{j}"] = arr[:, j if k != 2 else 1]
            return cols
        X2 = pd.concat([X.reset_index(drop=True), pd.DataFrame(stack_cols(oof))], axis=1)
        X2_eval = pd.concat([X_eval.reset_index(drop=True), pd.DataFrame(stack_cols(test))], axis=1)
        run_layer([p for p in PORTFOLIO if p[0] in STACKER_NAMES], 2, X2, X2_eval)
    done = [c for c in candidates if c.status == "COMPLETED"]
    if not done:
        return CoreV3Result(EXECUTION_CLASS, CORE_V3_IDENTITY, asdict(config), seed, n_folds, candidates, {}, None,
                            None, tuple(eval_row_ids), None, time.perf_counter() - t0, 0, "FAILED", ["no candidate"])
    best = sorted(done, key=lambda c: (-c.score if metric.higher else c.score, c.name))[0]
    if config.ensemble and len(done) > 1:
        weights, ens = _caruana({c.name: oof[c.name][sel] for c in done}, y[sel], metric, config.ensemble_rounds)
    else:
        weights, ens = {best.name: 1.0}, best.score
    final = sum(w * test[name] for name, w in weights.items())
    if not config.bagging:  # holdout mode: models were trained on 80%; documented, no refit in V3
        notes.append("HOLDOUT_MODELS_NOT_REFIT")
    if not regression:
        final = final / final.sum(axis=1, keepdims=True)
    return CoreV3Result(
        execution_class=EXECUTION_CLASS, core_identity=CORE_V3_IDENTITY, config=asdict(config), seed=seed,
        folds=n_folds, candidates=candidates, ensemble_weights=weights, ensemble_oof_score=ens,
        best_single=best.name, eval_row_ids=tuple(eval_row_ids), eval_predictions=np.asarray(final).tolist(),
        wall_seconds=time.perf_counter() - t0,
        peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
        status="PENDING_INDEPENDENT_SCORING", notes=notes,
    )
