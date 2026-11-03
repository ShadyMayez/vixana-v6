"""RESEARCH_ONLY Core V2 candidate: targeted changes to Core V1, each independently switchable.

Changes relative to Core V1 (motivated by the credit-g smoke and B0 pilots):

- ``learners="strong"``: the same four learner families with useful capacity —
  scaled + one-hot linear model, early-stopped HistGradientBoosting and CatBoost
  (native categoricals), larger Extra Trees — and objective-aligned losses
  (absolute error for an MAE task). ``"v1"`` keeps the frozen Core V1 configs.
- ``selection="cv"``: score candidates on K-fold out-of-fold predictions over the
  whole outer-train partition instead of one 80/20 holdout (falls back to the
  holdout above ``cv_max_rows``).
- ``ensemble=True``: greedy forward ensemble selection with replacement
  (Caruana et al., 2004) over the candidates' out-of-sample predictions.
- ``time_budget_seconds``: candidates whose projected cost exceeds the remaining
  budget are recorded as NOT_RUN instead of overrunning the slot.

Held-out rows arrive without labels; selection uses only outer-train rows.
No Gate 6 authority is consulted and results are not production qualified.
"""

from __future__ import annotations

import math
import resource
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from .canonical import canonical_digest

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
CORE_V2_IDENTITY = "V6_CORE_V2_RESEARCH_CANDIDATE/1"
LEARNERS = ("linear", "hist_gradient_boosting", "extra_trees", "catboost")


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


@dataclass
class CandidateRecord:
    learner: str
    status: str
    score: float | None = None
    fit_seconds: float = 0.0
    iterations: int | None = None
    failure: str | None = None


@dataclass
class CoreV2Result:
    execution_class: str
    core_identity: str
    config: dict[str, Any]
    seed: int
    selection_rows: int
    selection_scheme: str
    candidates: list[CandidateRecord]
    ensemble_weights: dict[str, float]
    ensemble_selection_score: float | None
    best_single: str | None
    eval_row_ids: tuple[str, ...]
    eval_predictions: list[list[float]] | None
    wall_seconds: float = 0.0
    peak_rss_bytes: int = 0
    status: str = "FAILED"
    notes: list[str] = field(default_factory=list)
    feature_gate: list[dict[str, Any]] = field(default_factory=list)


def _frame(features: Mapping[str, Sequence[Any]], categories: dict[str, list[str]] | None) -> tuple[pd.DataFrame, dict]:
    df = pd.DataFrame({c: list(v) for c, v in sorted(features.items())})
    if categories is None:
        categories = {c: sorted({str(x) for x in df[c].dropna()}) for c in df.columns if df[c].dtype == object}
    for c in df.columns:
        if c in categories:
            df[c] = pd.Categorical(df[c].astype("string"), categories=categories[c])
        else:
            df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    return df, categories


def _ordinal(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in out.columns:
        if isinstance(out[c].dtype, pd.CategoricalDtype):
            out[c] = out[c].cat.codes.replace(-1, np.nan).astype(float)
    return out


class _Metric:
    def __init__(self, metric_id: str, class_order: Sequence[str], positive: str | None):
        self.metric_id, self.classes, self.positive = metric_id, list(class_order), positive
        self.higher = metric_id == "roc_auc"

    def __call__(self, y: np.ndarray, p: np.ndarray) -> float:
        from sklearn.metrics import log_loss, mean_absolute_error, roc_auc_score
        if self.metric_id == "mae":
            return float(mean_absolute_error(y, p[:, 0]))
        if self.metric_id == "roc_auc":
            col = self.classes.index(self.positive)
            return float(roc_auc_score((y == col).astype(int), p[:, col]))
        q = np.clip(p, 1e-15, 1.0)
        return float(log_loss(y, q / q.sum(axis=1, keepdims=True), labels=list(range(len(self.classes)))))

    def better(self, a: float, b: float) -> bool:
        return a > b if self.higher else a < b


def _make_estimator(learner: str, cfg: CoreV2Config, task_type: str, metric_id: str, seed: int, threads: int,
                    n_rows: int, iterations: int | None = None) -> Any:
    regression = task_type == "REGRESSION"
    if cfg.learners == "v1":
        from .contracts import TaskType
        from .learner_adapters import resolve_learner_adapter
        from .research_core import build_core_estimator
        lid = {"linear": "ridge_regression" if regression else "logistic_regression"}.get(learner, learner)
        tt = TaskType(task_type)
        return build_core_estimator(resolve_learner_adapter(lid)(learner_id=lid, seed=seed, thread_limit=threads,
                                                                 task_type=tt), tt)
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


def _fit(learner: str, cfg: CoreV2Config, est: Any, X: pd.DataFrame, y: np.ndarray, seed: int,
         early: bool) -> int | None:
    """Fit; early-stopped learners hold out 10% of the *training* rows. Returns iterations used."""
    V = _view(learner, cfg, X)
    if learner == "catboost" and cfg.learners == "strong":
        cats = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)]
        if early:
            from sklearn.model_selection import train_test_split
            strat = y if est.__class__.__name__.endswith("Classifier") else None
            tr, va = train_test_split(np.arange(len(y)), test_size=0.1, random_state=seed % (2**31), stratify=strat)
            est.fit(V.iloc[tr], y[tr], cat_features=cats, eval_set=(V.iloc[va], y[va]), use_best_model=True)
            return int(est.get_best_iteration() or 0) + 1
        est.fit(V, y, cat_features=cats)
        return None
    est.fit(V, y)
    if learner == "hist_gradient_boosting" and cfg.learners == "strong" and early:
        return int(est.n_iter_)
    return None


def _predict(learner: str, cfg: CoreV2Config, est: Any, X: pd.DataFrame, regression: bool,
             n_classes: int) -> np.ndarray:
    V = _view(learner, cfg, X)
    if regression:
        return np.asarray(est.predict(V), dtype=float).reshape(-1, 1)
    proba = np.asarray(est.predict_proba(V), dtype=float)
    out = np.zeros((len(X), n_classes))
    out[:, [int(c) for c in est.classes_]] = proba
    return out


def apply_terms(terms: Sequence[Mapping[str, Any]], train: pd.DataFrame,
                others: Sequence[pd.DataFrame]) -> tuple[pd.DataFrame, list[pd.DataFrame], list[str]]:
    """Add grammar-term columns; group statistics are fitted on ``train`` rows only."""
    train = train.copy()
    others = [o.copy() for o in others]
    names = []
    for t in terms:
        op, a = t["op"], t["a"]
        name = f"x_{op}_{a}_{t.get('b') or t.get('g') or ''}".rstrip("_")
        frames = [train, *others]
        if op == "group_mean":
            means = train.groupby(t["g"], observed=False)[a].mean()
            fill = float(train[a].mean())
            for f in frames:
                f[name] = f[t["g"]].map(means).astype(float).fillna(fill)
        else:
            for f in frames:
                x = f[a].astype(float)
                if op == "log1p":
                    v = np.log1p(x.clip(lower=0))
                else:
                    y = f[t["b"]].astype(float)
                    v = {"ratio": x / y.where(y.abs() > 1e-12), "product": x * y, "diff": x - y, "sum": x + y}[op]
                f[name] = v.replace([np.inf, -np.inf], np.nan)
        names.append(name)
    return train, others, names


def _gate(terms: Sequence[Mapping[str, Any]], X: pd.DataFrame, y: np.ndarray, folds: list, metric: "_Metric",
          cfg: CoreV2Config, task_type: str, seed: int, threads: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Greedy forward gate with a fast fixed HGB scorer on the selection folds (outer-train only)."""
    from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
    regression = task_type == "REGRESSION"
    k = 1 if regression else len(metric.classes)

    def cv_score(frame: pd.DataFrame) -> float:
        pred = np.zeros((len(y), k))
        idx = np.concatenate([va for _, va in folds])
        for tr, va in folds:
            cls = HistGradientBoostingRegressor if regression else HistGradientBoostingClassifier
            est = cls(max_iter=150, learning_rate=0.1, categorical_features="from_dtype", random_state=seed % (2**31))
            est.fit(frame.iloc[tr], y[tr])
            if regression:
                pred[va] = est.predict(frame.iloc[va]).reshape(-1, 1)
            else:
                out = np.zeros((len(va), k))
                out[:, [int(c) for c in est.classes_]] = est.predict_proba(frame.iloc[va])
                pred[va] = out
        return metric(y[idx], pred[idx])

    def gain(new: float, old: float) -> float:
        return new - old if metric.higher else (old - new) / max(abs(old), 1e-12)

    base = cv_score(X)
    accepted: list[dict[str, Any]] = []
    log = [{"term": None, "score": base, "decision": "BASELINE"}]
    for t in terms:
        try:
            trial, _, _ = apply_terms(accepted + [dict(t)], X, [])
            sc = cv_score(trial)
        except Exception as exc:
            log.append({"term": dict(t), "decision": "ERROR", "error": str(exc)[:200]})
            continue
        ok = gain(sc, base) >= cfg.gate_min_gain
        log.append({"term": dict(t), "score": sc, "gain": gain(sc, base), "decision": "ACCEPT" if ok else "REJECT"})
        if ok:
            accepted.append(dict(t))
            base = sc
    return accepted, log


def _caruana(preds: dict[str, np.ndarray], y: np.ndarray, metric: _Metric, rounds: int) -> tuple[dict[str, float], float]:
    names = sorted(preds)
    counts = {n: 0 for n in names}
    total = None
    best_score = None
    for r in range(rounds):
        trial = {}
        for n in names:
            cand = preds[n] if total is None else (total * r + preds[n]) / (r + 1)
            trial[n] = metric(y, cand)
        pick = sorted(names, key=lambda n: (-trial[n] if metric.higher else trial[n], n))[0]
        counts[pick] += 1
        total = preds[pick] if total is None else (total * r + preds[pick]) / (r + 1)
        if best_score is None or metric.better(trial[pick], best_score) or trial[pick] == best_score:
            best_score = trial[pick]
    weights = {n: c / rounds for n, c in counts.items() if c}
    return weights, float(metric(y, total))


def run_core_v2(*, config: CoreV2Config, task_type: str, metric_id: str, class_order: Sequence[str],
                positive_class: str | None, seed: int, threads: int,
                train_features: Mapping[str, Sequence[Any]], train_targets: Sequence[Any],
                train_row_ids: Sequence[str], eval_features: Mapping[str, Sequence[Any]],
                eval_row_ids: Sequence[str], feature_proposals: Sequence[Mapping[str, Any]] = ()) -> CoreV2Result:
    from sklearn.model_selection import KFold, StratifiedKFold, train_test_split

    t0 = time.perf_counter()
    deadline = t0 + config.time_budget_seconds if config.time_budget_seconds else math.inf
    regression = task_type == "REGRESSION"
    if set(train_row_ids) & set(eval_row_ids):
        raise ValueError("train/eval row overlap")
    X, categories = _frame(train_features, None)
    X_eval, _ = _frame(eval_features, categories)
    if regression:
        y = np.asarray(train_targets, dtype=float)
    else:
        index = {c: i for i, c in enumerate(class_order)}
        y = np.asarray([index[str(v)] for v in train_targets], dtype=int)
    n = len(y)
    metric = _Metric(metric_id, class_order, positive_class)
    k = len(class_order) if not regression else 1
    use_cv = config.selection == "cv" and n <= config.cv_max_rows
    if use_cv:
        splitter = (KFold if regression else StratifiedKFold)(config.cv_folds, shuffle=True, random_state=seed % (2**31))
        folds = list(splitter.split(np.zeros(n), y))
    else:
        tr, va = train_test_split(np.arange(n), test_size=0.2, random_state=seed % (2**31),
                                  stratify=None if regression else y)
        folds = [(tr, va)]
    sel_idx = np.concatenate([va for _, va in folds])
    gate_log: list[dict[str, Any]] = []
    if config.feature_gate and feature_proposals:
        accepted, gate_log = _gate(feature_proposals, X, y, folds, metric, config, task_type, seed, threads)
        if accepted:
            X, (X_eval,), _ = apply_terms(accepted, X, [X_eval])
    records: list[CandidateRecord] = []
    oos: dict[str, np.ndarray] = {}
    iters: dict[str, int | None] = {}
    early_capable = config.learners == "strong"
    for learner in LEARNERS:
        rec = CandidateRecord(learner=learner, status="NOT_RUN")
        records.append(rec)
        elapsed_per_fit = [r.fit_seconds / max(1, len(folds)) for r in records if r.status == "COMPLETED"]
        projected = (max(elapsed_per_fit) if elapsed_per_fit else 0.0) * (len(folds) + 1)
        if time.perf_counter() + projected > deadline:
            rec.failure = "TIME_BUDGET_PROJECTION"
            continue
        start = time.perf_counter()
        try:
            pred = np.zeros((n, k))
            used = []
            for tr, va in folds:
                est = _make_estimator(learner, config, task_type, metric_id, seed, threads, len(tr))
                it = _fit(learner, config, est, X.iloc[tr], y[tr], seed, early_capable)
                used.append(it)
                pred[va] = _predict(learner, config, est, X.iloc[va], regression, k)
            oos[learner] = pred[sel_idx]
            rec.score = metric(y[sel_idx], pred[sel_idx])
            its = [u for u in used if u]
            iters[learner] = int(np.median(its) * (1.0 + 1.0 / config.cv_folds if use_cv else 1.1)) if its else None
            rec.iterations, rec.status = iters[learner], "COMPLETED"
        except Exception as exc:
            rec.status, rec.failure = "FAILED", f"{type(exc).__name__}: {exc}"[:400]
        rec.fit_seconds = time.perf_counter() - start
    done = [r for r in records if r.status == "COMPLETED"]
    if not done:
        return CoreV2Result(EXECUTION_CLASS, CORE_V2_IDENTITY, asdict(config), seed, len(sel_idx),
                            "cv" if use_cv else "holdout", records, {}, None, None, tuple(eval_row_ids), None,
                            time.perf_counter() - t0, 0, "FAILED", ["no completed candidate"])
    best = sorted(done, key=lambda r: (-r.score if metric.higher else r.score, LEARNERS.index(r.learner)))[0]
    if config.ensemble and len(done) > 1:
        weights, ens_score = _caruana({r.learner: oos[r.learner] for r in done}, y[sel_idx], metric,
                                      config.ensemble_rounds)
    else:
        weights, ens_score = {best.learner: 1.0}, best.score
    notes = []
    final = np.zeros((len(X_eval), k))
    for learner, w in sorted(weights.items()):
        est = _make_estimator(learner, config, task_type, metric_id, seed, threads, n, iterations=iters.get(learner))
        _fit(learner, config, est, X, y, seed, early=False)
        final += w * _predict(learner, config, est, X_eval, regression, k)
    if not regression:
        final = final / final.sum(axis=1, keepdims=True)
    if time.perf_counter() > deadline:
        notes.append("TIME_BUDGET_EXCEEDED_DURING_REFIT")
    return CoreV2Result(
        execution_class=EXECUTION_CLASS, core_identity=CORE_V2_IDENTITY, config=asdict(config), seed=seed,
        selection_rows=int(len(sel_idx)), selection_scheme="cv" if use_cv else "holdout", candidates=records,
        ensemble_weights=weights, ensemble_selection_score=ens_score, best_single=best.learner,
        eval_row_ids=tuple(eval_row_ids), eval_predictions=final.tolist(), wall_seconds=time.perf_counter() - t0,
        peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
        status="PENDING_INDEPENDENT_SCORING", notes=notes, feature_gate=gate_log,
    )


def config_digest(config: CoreV2Config) -> str:
    return canonical_digest(asdict(config))
