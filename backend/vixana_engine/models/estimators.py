"""Estimator factory, learner input views and capped fitting / prediction for every CPU family.

Consolidated, bodies verbatim, from: ``research_core_v2`` (``CoreV2Config``, ``_ordinal``, ``_make_estimator``,
``_view``, ``_predict``), ``research_core_v5`` (``LEARNERS``, ``_V2``, ``_lightgbm``, ``_estimator``, ``_fit``,
``_pred``), ``research_core_v5_1`` (``CHUNK``, ``_fit_capped``) and ``research_core_v5_5_1`` (``build_estimator``,
``_fit3``, ``_pred3``; byte-identical in ``research_core_v5_7``). ML libraries are imported inside the functions.

Intentional edits (import lines only, plus one dead branch): ``_fit_capped``'s two function-local imports of
``_view`` and ``_V2`` are gone because both now live in this module; ``_make_estimator``'s ``cfg.learners == "v1"``
branch (Core V1 adapters, which imported modules outside this package) now raises ``ValueError``: every caller
passes ``_V2 = CoreV2Config()`` whose ``learners`` is ``"strong"``, so it never ran. ``_view`` keeps its
(equally dead) ``"v1"`` branch verbatim, as it needs nothing outside this module.
RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np
import pandas as pd

from ..encoding import _robust_pre, _xgb_frame
from .neural import _TorchMLP

LEARNERS = ("catboost", "lightgbm", "hist_gradient_boosting", "linear", "extra_trees")
CHUNK = 50
NEW_NN_FAMILIES = ("tabm", "realmlp")  # V6.0 enhancement members (pytabkit_members.py)


@dataclass(frozen=True)
class CoreV2Config:
    learners: str = "strong"          # "strong" | "v1"
    selection: str = "cv"             # "cv" | "holdout"
    cv_folds: int = 5
    cv_max_rows: int = 30000
    ensemble: bool = True
    ensemble_rounds: int = 25
    time_budget_seconds: float | None = None
    feature_gate: bool = False        # accept proposed features only if they improve gate CV
    gate_min_gain: float = 0.002      # AUC points, or relative loss reduction for log_loss/mae


_V2 = CoreV2Config()  # "strong" learner configs


def _ordinal(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in out.columns:
        if isinstance(out[c].dtype, pd.CategoricalDtype):
            out[c] = out[c].cat.codes.replace(-1, np.nan).astype(float)
    return out


def _make_estimator(learner: str, cfg: CoreV2Config, task_type: str, metric_id: str, seed: int, threads: int,
                    n_rows: int, iterations: int | None = None) -> Any:
    regression = task_type == "REGRESSION"
    if cfg.learners == "v1":
        raise ValueError("Core V1 learners (cfg.learners='v1') are not part of the consolidated engine")
    early = iterations is None
    if learner == "linear":
        from sklearn.compose import make_column_selector, make_column_transformer
        from sklearn.impute import SimpleImputer
        from sklearn.linear_model import LogisticRegression, Ridge
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import OneHotEncoder, StandardScaler
        pre = make_column_transformer(
            (make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), make_column_selector(dtype_include="number")),
            (make_pipeline(SimpleImputer(strategy="most_frequent"),
                           OneHotEncoder(handle_unknown="ignore", min_frequency=10, sparse_output=False)),
             make_column_selector(dtype_include="category")),
        )
        model = Ridge(alpha=1.0) if regression else LogisticRegression(C=1.0, max_iter=2000)
        return make_pipeline(pre, model)
    if learner == "hist_gradient_boosting":
        from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
        kw = dict(learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=20, l2_regularization=1.0,
                  categorical_features="from_dtype", random_state=seed % (2**31))
        kw.update(dict(max_iter=1000, early_stopping=True, validation_fraction=0.1, n_iter_no_change=30)
                  if early else dict(max_iter=max(10, iterations), early_stopping=False))
        if regression:
            return HistGradientBoostingRegressor(loss="absolute_error" if metric_id == "mae" else "squared_error", **kw)
        return HistGradientBoostingClassifier(**kw)
    if learner == "extra_trees":
        from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
        n_est = 300 if n_rows <= 100000 else 100
        if regression:
            return ExtraTreesRegressor(n_estimators=n_est, max_features=0.5, min_samples_leaf=2, n_jobs=threads,
                                       random_state=seed % (2**31))
        return ExtraTreesClassifier(n_estimators=n_est, max_features="sqrt", n_jobs=threads, random_state=seed % (2**31))
    if learner == "catboost":
        from catboost import CatBoostClassifier, CatBoostRegressor
        kw = dict(iterations=iterations or 1000, learning_rate=0.08, depth=6,
                  random_seed=seed % (2**31), thread_count=threads, verbose=0, allow_writing_files=False)
        if early:
            kw.update(od_type="Iter", od_wait=50)
        if regression:
            return CatBoostRegressor(loss_function="MAE" if metric_id == "mae" else "RMSE", **kw)
        return CatBoostClassifier(loss_function="Logloss" if task_type == "BINARY" else "MultiClass", **kw)
    raise ValueError(learner)


def _view(learner: str, cfg: CoreV2Config, X: pd.DataFrame) -> Any:
    """Learner input: V1 learners get Core V1's ordinal, zero-filled matrix; V2 learners their native view."""
    if cfg.learners == "v1":
        return _ordinal(X).fillna(0.0).to_numpy()
    if learner == "catboost":
        Xc = X.copy()
        for c in Xc.columns:
            if isinstance(Xc[c].dtype, pd.CategoricalDtype):
                Xc[c] = Xc[c].astype(str)
        return Xc
    if learner == "extra_trees":
        return _ordinal(X)
    return X  # linear pipeline one-hots categories; HGB uses native categorical support


def _predict(learner: str, cfg: CoreV2Config, est: Any, X: pd.DataFrame, regression: bool,
             n_classes: int) -> np.ndarray:
    V = _view(learner, cfg, X)
    if regression:
        return np.asarray(est.predict(V), dtype=float).reshape(-1, 1)
    proba = np.asarray(est.predict_proba(V), dtype=float)
    out = np.zeros((len(X), n_classes))
    out[:, [int(c) for c in est.classes_]] = proba
    return out


def _lightgbm(task_type: str, metric_id: str, n_classes: int, seed: int, threads: int, iterations: int | None) -> Any:
    import lightgbm as lgb
    regression = task_type == "REGRESSION"
    objective = ("l1" if metric_id == "mae" else "l2") if regression else ("binary" if n_classes == 2 else "multiclass")
    cls = lgb.LGBMRegressor if regression else lgb.LGBMClassifier
    return cls(n_estimators=iterations or 3000, learning_rate=0.05, num_leaves=31, min_child_samples=20,
               colsample_bytree=0.8, reg_lambda=1.0, objective=objective, random_state=seed % (2**31),
               n_jobs=threads, verbose=-1)


def _estimator(learner: str, task_type: str, metric_id: str, k: int, seed: int, threads: int, n_rows: int,
               iterations: int | None) -> Any:
    if learner == "lightgbm":
        return _lightgbm(task_type, metric_id, k, seed, threads, iterations)
    return _make_estimator(learner, _V2, task_type, metric_id, seed, threads, n_rows, iterations=iterations)


def _fit(learner: str, est: Any, X: pd.DataFrame, y: np.ndarray, seed: int, early: bool, stop_at: float) -> int | None:
    """V2 fit protocol (early stopping on an inner 10% split of the training rows) plus a wall cap."""
    from sklearn.model_selection import train_test_split
    if learner in ("catboost", "lightgbm") and early:
        strat = y if est.__class__.__name__.endswith("Classifier") else None
        tr, va = train_test_split(np.arange(len(y)), test_size=0.1, random_state=seed % (2**31), stratify=strat)
    if learner == "catboost":
        V = _view(learner, _V2, X)
        cats = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)]

        class _Cap:
            def after_iteration(self, info: Any) -> bool:
                return time.perf_counter() < stop_at

        if early:
            est.fit(V.iloc[tr], y[tr], cat_features=cats, eval_set=(V.iloc[va], y[va]), use_best_model=True,
                    callbacks=[_Cap()])
            return int(est.get_best_iteration() or 0) + 1
        est.fit(V, y, cat_features=cats, callbacks=[_Cap()])
        return None
    if learner == "lightgbm":
        import lightgbm as lgb

        def _cap(env: Any) -> None:
            if time.perf_counter() > stop_at:
                raise lgb.callback.EarlyStopException(env.iteration, env.evaluation_result_list)

        if early:
            est.fit(X.iloc[tr], y[tr], eval_set=[(X.iloc[va], y[va])],
                    callbacks=[lgb.early_stopping(50, verbose=False), _cap])
            return int(est.best_iteration_ or est.n_estimators)
        est.fit(X, y, callbacks=[_cap])
        return None
    est.fit(_view(learner, _V2, X), y)
    if learner == "hist_gradient_boosting" and early:
        return int(est.n_iter_)
    return None


def _pred(learner: str, est: Any, X: pd.DataFrame, regression: bool, k: int) -> np.ndarray:
    if learner == "lightgbm":
        if regression:
            return np.asarray(est.predict(X), dtype=float).reshape(-1, 1)
        out = np.zeros((len(X), k))
        out[:, [int(c) for c in est.classes_]] = est.predict_proba(X)
        return out
    return _predict(learner, _V2, est, X, regression, k)


def _fit_capped(learner: str, est: Any, X: Any, y: np.ndarray, seed: int, early: bool, stop_at: float) -> int | None:
    """V5 fit, except Extra Trees / HistGradientBoosting grow in warm-started chunks until done or the cap."""
    if learner not in ("extra_trees", "hist_gradient_boosting"):
        return _fit(learner, est, X, y, seed, early, stop_at)
    V = _view(learner, _V2, X)
    attr = "n_estimators" if learner == "extra_trees" else "max_iter"
    target = getattr(est, attr)
    est.set_params(warm_start=True, **{attr: min(CHUNK, target)})
    while True:
        t = time.perf_counter()
        est.fit(V, y)
        chunk_seconds = time.perf_counter() - t
        size = getattr(est, attr)
        if learner == "hist_gradient_boosting" and est.n_iter_ < size:
            break                           # early stopping triggered
        if size >= target or time.perf_counter() + chunk_seconds > stop_at:
            break
        est.set_params(**{attr: min(target, size + CHUNK)})
    if learner == "hist_gradient_boosting" and early:
        return int(est.n_iter_)
    return None


def build_estimator(family: str, params: Mapping[str, Any], task_type: str, metric_id: str, k: int, seed: int,
                    threads: int, n_rows: int, iterations: int | None, surrogate: bool) -> Any:
    regression = task_type == "REGRESSION"
    if family in NEW_NN_FAMILIES:  # V6.0 enhancement (pytabkit_members.py); off by default
        from .pytabkit_members import build_member
        return build_member(family, params, task_type, metric_id, k, seed, threads, n_rows, iterations)
    if family == "xgboost":
        import xgboost as xgb
        if regression:
            objective = "reg:absoluteerror" if metric_id == "mae" and not surrogate else "reg:squarederror"
            eval_metric = "mae" if metric_id == "mae" else "rmse"
        else:
            objective, eval_metric = ("binary:logistic", "logloss") if k == 2 else ("multi:softprob", "mlogloss")
        kw = dict(n_estimators=iterations or 3000, learning_rate=0.05, max_depth=6, subsample=0.8,
                  colsample_bytree=0.8, reg_lambda=1.0, tree_method="hist", enable_categorical=True,
                  objective=objective, eval_metric=eval_metric, n_jobs=threads, random_state=seed % (2**31),
                  verbosity=0)
        if iterations is None:
            kw["early_stopping_rounds"] = 50
        return (xgb.XGBRegressor if regression else xgb.XGBClassifier)(**kw)
    if family == "mlp":
        if params.get("style") == "tabm":
            pre = _robust_pre(task_type)
        else:
            pre = _estimator("linear", task_type, metric_id, k, seed, threads, n_rows, None).steps[0][1]
        return _TorchMLP(pre, regression, metric_id, k, seed, threads, iterations,
                         **{p: params[p] for p in ("width", "dropout", "lr", "style", "members", "batch", "scaled_batch") if p in params})
    if family == "knn":
        from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
        est = _estimator("linear", task_type, metric_id, k, seed, threads, n_rows, iterations)
        est.steps[-1] = ("knn", (KNeighborsRegressor if regression else KNeighborsClassifier)(
            n_neighbors=params["n_neighbors"], weights=params["weights"], n_jobs=threads))
        return est
    if family == "random_forest":
        from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
        est = (RandomForestRegressor if regression else RandomForestClassifier)(
            n_estimators=300 if n_rows <= 100000 else 100, n_jobs=threads, random_state=seed % (2**31))
    else:
        est = _estimator(family, task_type, metric_id, k, seed, threads, n_rows, iterations)
    if params:
        if family == "linear":
            est.steps[-1][1].set_params(**{("alpha" if regression else "C"): params["reg"]})
        elif family == "lightgbm" and "subsample" in params:
            est.set_params(subsample_freq=1, **params)
        else:
            est.set_params(**params)
    if surrogate and regression and metric_id == "mae":
        if family == "lightgbm":
            est.set_params(objective="l2", metric="l1")
        elif family == "catboost":
            est.set_params(loss_function="RMSE", eval_metric="MAE")
        elif family == "hist_gradient_boosting":
            est.set_params(loss="squared_error", scoring="neg_mean_absolute_error")
    return est


def _fit3(family: str, est: Any, X: Any, y: np.ndarray, seed: int, early: bool, stop_at: float) -> int | None:
    """V5.2 fitting plus the XGBoost (inner 10% early stopping, wall cap) and neural paths."""
    if family == "xgboost":
        import xgboost as xgb
        from sklearn.model_selection import train_test_split

        class _Cap(xgb.callback.TrainingCallback):
            def after_iteration(self, model: Any, epoch: int, evals_log: Any) -> bool:
                return time.perf_counter() > stop_at

        X = _xgb_frame(X)
        classifier = est.__class__.__name__.endswith("Classifier")
        labels = y
        if classifier:  # XGBoost needs contiguous labels; keep the map for prediction
            est._vixana_classes, labels = np.unique(y, return_inverse=True)
        est.set_params(callbacks=[_Cap()])
        if early:
            tr, va = train_test_split(np.arange(len(y)), test_size=0.1, random_state=seed % (2**31),
                                      stratify=labels if classifier else None)
            est.fit(X.iloc[tr], labels[tr], eval_set=[(X.iloc[va], labels[va])], verbose=False)
            return int(est.best_iteration) + 1
        est.fit(X, labels, verbose=False)
        return None
    if family == "mlp" or family in NEW_NN_FAMILIES:
        return est.fit(X, y, stop_at, early)
    return _fit_capped(family, est, X, y, seed, early, stop_at)


def _pred3(family: str, est: Any, X: Any, regression: bool, k: int) -> np.ndarray:
    if family in ("xgboost", "mlp") or family in NEW_NN_FAMILIES:
        if family == "xgboost":
            X = _xgb_frame(X)
        if regression:
            return np.asarray(est.predict(X), dtype=float).reshape(-1, 1)
        classes = getattr(est, "_vixana_classes", None)
        if classes is None:
            classes = est.classes_
        out = np.zeros((len(X), k))
        out[:, [int(c) for c in classes]] = np.asarray(est.predict_proba(X), dtype=float)
        return out
    return _pred(family, est, X, regression, k)
