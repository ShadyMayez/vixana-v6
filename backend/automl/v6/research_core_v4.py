"""RESEARCH_ONLY Core V4 candidate: size-adaptive bagging, repeated bagging, neural member, calibration.

Builds on Core V3 (bagged portfolio + L2 stacking + Caruana). Changes, each switchable for ablation:

- Size regimes (AutoGluon practice): small data gets 8-fold bagging and *repeated* bagging with the
  leftover budget (variance reduction); large data (> ``large_rows``) uses a single holdout split with a
  big-data portfolio (deep RF/ET, wide LightGBM), because k-fold bagging of every model does not fit
  the budget there.
- Neural member (``mlp``): RealMLP-TD (Holzmüller et al., 2024; pytabkit), the strongest CPU-trainable
  neural model in TabArena-v0.1, bagged on its own 3-fold split when the projected cost fits.
- Budget scheduler (successive-halving flavour): phase A fits every config on the first fold only
  (screen); phase B completes the k-fold bags of the best screened configs that fit; phase C repeats
  bags; then L2 stacking. No fitted fold is thrown away: when too few bags complete, ensemble
  selection runs on the first fold's validation rows with every screened model.
- Caruana selection keeps the best round (AutoGluon ``EnsembleSelection``), not the last.
- Post-hoc temperature scaling of the final ensemble on OOF predictions for log-loss objectives.

Held-out rows arrive without labels; every selection/calibration step uses outer-train OOF rows only.
"""

from __future__ import annotations

import math
import resource
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from .research_core_v2 import _Metric, _frame
from .research_core_v2 import _ordinal
from .research_core_v3 import CoreV3Config, _model

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
CORE_V4_IDENTITY = "V6_CORE_V4_RESEARCH_CANDIDATE/1"

PORTFOLIO: tuple[tuple[str, str, dict[str, Any]], ...] = (
    ("lgb_default", "lightgbm", {"learning_rate": 0.05, "num_leaves": 31, "min_child_samples": 20,
                                 "feature_fraction": 0.9}),
    ("cat_d6", "catboost", {"depth": 6, "learning_rate": 0.08, "l2_leaf_reg": 3}),
    ("xgb_d6", "xgboost", {"max_depth": 6, "learning_rate": 0.05, "subsample": 0.8, "colsample_bytree": 0.8,
                           "min_child_weight": 1}),
    ("lgb_large", "lightgbm", {"learning_rate": 0.03, "num_leaves": 128, "min_child_samples": 10,
                               "feature_fraction": 0.7, "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 1.0}),
    ("extra_trees", "extra_trees", {}),
    ("linear", "linear", {}),
    ("cat_d8", "catboost", {"depth": 8, "learning_rate": 0.05, "l2_leaf_reg": 5}),
    ("random_forest", "random_forest", {}),
    ("xgb_d10", "xgboost", {"max_depth": 10, "learning_rate": 0.03, "subsample": 0.7, "colsample_bytree": 0.6,
                            "min_child_weight": 3}),
    ("lgb_small", "lightgbm", {"learning_rate": 0.05, "num_leaves": 8, "min_child_samples": 40,
                               "feature_fraction": 0.6, "lambda_l2": 5.0}),
    ("realmlp", "realmlp", {}),  # last: costly on CPU; runs only with a large enough budget share left
)
# Large data: deep trees dominate (B0 covertype: Tuned RF 0.104 vs budgeted GBDT AutoML 0.16-0.32 log loss).
PORTFOLIO_LARGE: tuple[tuple[str, str, dict[str, Any]], ...] = (
    ("lgb_wide", "lightgbm", {"learning_rate": 0.1, "num_leaves": 255, "min_child_samples": 10,
                              "feature_fraction": 0.8, "max_bin": 255}),
    ("rf_deep", "random_forest", {}),
    ("et_deep", "extra_trees", {}),
    ("xgb_d10", "xgboost", {"max_depth": 10, "learning_rate": 0.1, "subsample": 0.8, "colsample_bytree": 0.8,
                            "min_child_weight": 1}),
    ("lgb_default", "lightgbm", {"learning_rate": 0.05, "num_leaves": 63, "min_child_samples": 20,
                                 "feature_fraction": 0.9}),
    ("cat_d8", "catboost", {"depth": 8, "learning_rate": 0.1, "l2_leaf_reg": 3}),
    ("linear", "linear", {}),
)
STACKER_NAMES = ("lgb_default", "linear")


@dataclass(frozen=True)
class CoreV4Config:
    small_rows: int = 5000           # <= : 8 folds + repeated bagging
    large_rows: int = 100000         # >  : single holdout, large-data portfolio
    folds_small: int = 8
    folds_medium: int = 5
    holdout_fraction: float = 0.1
    max_repeats: int = 3             # bagging repeats (small/medium data) when time remains
    repeat_top: int = 4              # repeat only the best-scoring L1 candidates
    mlp: bool = True
    mlp_max_rows: int = 30000
    mlp_min_budget_share: float = 0.3  # RealMLP needs this share of the screening window still free
    stacking: bool = True
    ensemble_rounds: int = 50
    calibrate: bool = True
    time_budget_seconds: float | None = None
    fit_cap_fraction: float = 0.15   # wall cap for any single screening fit (boosting stops early)
    screen_fraction: float = 0.45    # phase A: every config on the first fold
    bag_fraction: float = 0.75       # phase B: complete the bags of the best screened configs
    repeat_fraction: float = 0.85    # phase C: repeated bagging; the rest is L2 + ensemble
    max_rounds_boosting: int = 4000
    early_stopping_rounds: int = 50


@dataclass
class V4Candidate:
    name: str
    layer: int
    family: str
    status: str = "NOT_RUN"
    score: float | None = None
    screen_score: float | None = None
    folds_fitted: int = 0
    seconds: float = 0.0
    repeats: int = 0
    iterations: list[int] = field(default_factory=list)
    failure: str | None = None


@dataclass
class CoreV4Result:
    execution_class: str
    core_identity: str
    config: dict[str, Any]
    seed: int
    regime: str
    folds: int
    candidates: list[V4Candidate]
    ensemble_weights: dict[str, float]
    ensemble_oof_score: float | None
    temperature: float | None
    best_single: str | None
    eval_row_ids: tuple[str, ...]
    eval_predictions: list[list[float]] | None
    wall_seconds: float = 0.0
    peak_rss_bytes: int = 0
    status: str = "FAILED"
    notes: list[str] = field(default_factory=list)


def _deep_trees(family: str, task_type: str, metric_id: str, seed: int, threads: int) -> Any:
    from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor, RandomForestClassifier, RandomForestRegressor
    regression = task_type == "REGRESSION"
    if family == "random_forest":
        cls = RandomForestRegressor if regression else RandomForestClassifier
    else:
        cls = ExtraTreesRegressor if regression else ExtraTreesClassifier
    return cls(n_estimators=100, max_features=0.5 if regression else "sqrt", min_samples_leaf=1, n_jobs=threads,
               random_state=seed % (2**31))


class _RealMLP:
    """pytabkit RealMLP-TD with the V3 fit/predict protocol (internal 20% validation for early stopping)."""

    def __init__(self, task_type: str, seed: int, threads: int):
        import logging
        for name in ("pytorch_lightning", "lightning", "lightning.pytorch"):
            logging.getLogger(name).setLevel(logging.ERROR)
        from pytabkit import RealMLP_TD_Classifier, RealMLP_TD_Regressor
        cls = RealMLP_TD_Regressor if task_type == "REGRESSION" else RealMLP_TD_Classifier
        self.est = cls(device="cpu", n_threads=threads, random_state=seed % (2**31), verbosity=0)
        self.classes_: Any = None

    def fit(self, X: pd.DataFrame, y: np.ndarray) -> "_RealMLP":
        self.est.fit(X, y)
        self.classes_ = getattr(self.est, "classes_", None)
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return self.est.predict(X)

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return self.est.predict_proba(X)


def _caruana_best(preds: dict[str, np.ndarray], y: np.ndarray, metric: _Metric, rounds: int) -> tuple[dict[str, float], float]:
    names = sorted(preds)
    counts = {n: 0 for n in names}
    total, best, best_counts = None, None, None
    for r in range(rounds):
        trial = {n: metric(y, preds[n] if total is None else (total * r + preds[n]) / (r + 1)) for n in names}
        pick = sorted(names, key=lambda n: (-trial[n] if metric.higher else trial[n], n))[0]
        counts[pick] += 1
        total = preds[pick] if total is None else (total * r + preds[pick]) / (r + 1)
        if best is None or metric.better(trial[pick], best):
            best, best_counts = trial[pick], dict(counts)
    used = sum(best_counts.values())
    return {n: c / used for n, c in best_counts.items() if c}, float(best)


def _temperature(oof: np.ndarray, y: np.ndarray) -> float:
    from scipy.optimize import minimize_scalar
    logp = np.log(np.clip(oof, 1e-12, 1.0))

    def nll(t: float) -> float:
        z = logp / t
        z = z - z.max(axis=1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(axis=1, keepdims=True)
        return float(-np.mean(np.log(np.clip(p[np.arange(len(y)), y], 1e-15, 1.0))))

    res = minimize_scalar(nll, bounds=(0.25, 4.0), method="bounded")
    return float(res.x) if nll(res.x) < nll(1.0) - 1e-6 else 1.0


def _apply_temperature(p: np.ndarray, t: float) -> np.ndarray:
    z = np.log(np.clip(p, 1e-12, 1.0)) / t
    z = z - z.max(axis=1, keepdims=True)
    q = np.exp(z)
    return q / q.sum(axis=1, keepdims=True)


def _fit_predict(family: str, est: Any, Xtr: pd.DataFrame, ytr: np.ndarray, Xva: pd.DataFrame, yva: np.ndarray,
                 others: list[pd.DataFrame], regression: bool, k: int, cfg: CoreV3Config,
                 stop_at: float) -> tuple[list[np.ndarray], int | None]:
    """V3 fit/predict protocol plus a wall-clock cap: boosting stops at ``stop_at`` (best iteration kept)."""
    it = None
    view: Any = lambda f: f  # noqa: E731
    if family == "catboost":
        cats = [c for c in Xtr.columns if isinstance(Xtr[c].dtype, pd.CategoricalDtype)]
        view = lambda f: f.assign(**{c: f[c].astype(str) for c in cats})  # noqa: E731

        class _Cap:
            def after_iteration(self, info: Any) -> bool:
                return time.perf_counter() < stop_at

        est.fit(view(Xtr), ytr, cat_features=cats, eval_set=(view(Xva), yva), use_best_model=True, callbacks=[_Cap()])
        it = int(est.get_best_iteration() or 0) + 1
    elif family == "lightgbm":
        import lightgbm as lgb

        def _cap(env: Any) -> None:
            if time.perf_counter() > stop_at:
                raise lgb.callback.EarlyStopException(env.iteration, env.evaluation_result_list)

        est.fit(Xtr, ytr, eval_set=[(Xva, yva)],
                callbacks=[lgb.early_stopping(cfg.early_stopping_rounds, verbose=False), _cap])
        it = int(est.best_iteration_ or est.n_estimators)
    elif family == "xgboost":
        import xgboost as xgb

        class _XCap(xgb.callback.TrainingCallback):
            def after_iteration(self, model: Any, epoch: int, evals_log: Any) -> bool:
                return time.perf_counter() > stop_at

        est.set_params(callbacks=[_XCap()])
        est.fit(Xtr, ytr, eval_set=[(Xva, yva)], verbose=False)
        it = int(getattr(est, "best_iteration", 0) or 0) + 1
    elif family in ("extra_trees", "random_forest"):
        est.fit(_ordinal(Xtr), ytr)
        view = _ordinal
    else:
        est.fit(Xtr, ytr)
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


def run_core_v4(*, config: CoreV4Config, task_type: str, metric_id: str, class_order: Sequence[str],
                positive_class: str | None, seed: int, threads: int,
                train_features: Mapping[str, Sequence[Any]], train_targets: Sequence[Any],
                train_row_ids: Sequence[str], eval_features: Mapping[str, Sequence[Any]],
                eval_row_ids: Sequence[str]) -> CoreV4Result:
    from sklearn.model_selection import KFold, StratifiedKFold, train_test_split

    t0 = time.perf_counter()
    budget = config.time_budget_seconds
    at = (lambda f: t0 + budget * f) if budget else (lambda f: math.inf)
    deadline = at(1.0)
    regression = task_type == "REGRESSION"
    if set(train_row_ids) & set(eval_row_ids):
        raise ValueError("train/eval row overlap")
    X, _cats = _frame(train_features, None)
    X_eval, _ = _frame(eval_features, _cats)
    if regression:
        y = np.asarray(train_targets, dtype=float)
    else:
        index = {c: i for i, c in enumerate(class_order)}
        y = np.asarray([index[str(v)] for v in train_targets], dtype=int)
    n, k = len(y), (1 if regression else len(class_order))
    metric = _Metric(metric_id, class_order, positive_class)
    v3cfg = CoreV3Config(max_rounds_boosting=config.max_rounds_boosting,
                         early_stopping_rounds=config.early_stopping_rounds)
    regime = "large" if n > config.large_rows else ("small" if n <= config.small_rows else "medium")

    def make_folds(n_folds: int, rseed: int) -> list[tuple[np.ndarray, np.ndarray]]:
        if n_folds == 1:
            tr, va = train_test_split(np.arange(n), test_size=config.holdout_fraction, random_state=rseed % (2**31),
                                      stratify=None if regression else y)
            return [(tr, va)]
        splitter = (KFold if regression else StratifiedKFold)(n_folds, shuffle=True, random_state=rseed % (2**31))
        return list(splitter.split(np.zeros(n), y))

    n_folds = {"small": config.folds_small, "medium": config.folds_medium, "large": 1}[regime]
    folds = make_folds(n_folds, seed)
    va0 = folds[0][1]
    portfolio = list(PORTFOLIO_LARGE if regime == "large" else PORTFOLIO)
    if not config.mlp or n > config.mlp_max_rows:
        portfolio = [p for p in portfolio if p[1] != "realmlp"]
    spec = {f"L1_{name}": (family, params) for name, family, params in portfolio}

    candidates: dict[str, V4Candidate] = {}
    oof: dict[str, np.ndarray] = {}       # summed OOF predictions over repeats
    cnt: dict[str, np.ndarray] = {}       # OOF prediction count per row
    test: dict[str, np.ndarray] = {}      # summed test predictions
    test_n: dict[str, int] = {}
    p0: dict[str, tuple[np.ndarray, np.ndarray]] = {}  # first-fold (va0, test) predictions
    fold_cost: dict[str, float] = {}
    notes: list[str] = []

    def estimator(family: str, params: dict[str, Any], n_rows: int) -> Any:
        if family == "realmlp":
            return _RealMLP(task_type, seed, threads)
        if regime == "large" and family in ("random_forest", "extra_trees"):
            return _deep_trees(family, task_type, metric_id, seed, threads)
        return _model(family, params, task_type, metric_id, k, seed, threads, n_rows, v3cfg)

    fit_cap = budget * config.fit_cap_fraction if budget else math.inf

    def fit_fold(name: str, family: str, params: dict[str, Any], tr: np.ndarray, va: np.ndarray,
                 Xl: pd.DataFrame, Xl_eval: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        cand = candidates[name]
        start = time.perf_counter()
        cap = fit_cap if name not in fold_cost else max(fold_cost[name] * 1.5, 1.0)  # bag folds ~ screened fold
        est = estimator(family, params, len(tr))
        (p_va, p_te), it = _fit_predict(family if family != "realmlp" else "plain", est, Xl.iloc[tr], y[tr],
                                        Xl.iloc[va], y[va], [Xl_eval], regression, k, v3cfg, start + cap)
        if it:
            cand.iterations.append(it)
        spent = time.perf_counter() - start
        cand.seconds += spent
        fold_cost[name] = max(fold_cost.get(name, 0.0), spent)
        return p_va, p_te

    def full_score(name: str) -> float:
        rows = cnt[name] > 0
        return metric(y[rows], oof[name][rows] / cnt[name][rows, None])

    def bag(name: str, family: str, params: dict[str, Any], bag_folds: list[tuple[np.ndarray, np.ndarray]],
            Xl: pd.DataFrame, Xl_eval: pd.DataFrame, limit: float, first: tuple[np.ndarray, np.ndarray] | None) -> bool:
        """Fit a complete bag (reusing ``first`` for fold 0 when given); False if it would overrun ``limit``."""
        p_oof, c, p_te = np.zeros((n, k)), np.zeros(n), np.zeros((len(Xl_eval), k))
        for i, (tr, va) in enumerate(bag_folds):
            if i == 0 and first is not None:
                p_va, p_t = first
            else:
                if time.perf_counter() + fold_cost.get(name, 0.0) > limit:
                    return False
                p_va, p_t = fit_fold(name, family, params, tr, va, Xl, Xl_eval)
            p_oof[va] += p_va
            c[va] += 1
            p_te += p_t / len(bag_folds)
        if name in oof:
            oof[name] += p_oof
            cnt[name] += c
            test[name] += p_te
            test_n[name] += 1
        else:
            oof[name], cnt[name], test[name], test_n[name] = p_oof, c, p_te, 1
        cand = candidates[name]
        cand.repeats += 1
        cand.folds_fitted = len(bag_folds)
        cand.score = full_score(name)
        cand.status = "COMPLETED"
        return True

    def ranked(names: list[str], key: Any) -> list[str]:
        return sorted(names, key=lambda nm: ((-key(nm)) if metric.higher else key(nm), nm))

    # Phase A: screen every config on fold 0.
    screen_limit = at(config.screen_fraction)
    for name, (family, params) in spec.items():
        cand = candidates[name] = V4Candidate(name=name, layer=1, family=family)
        same = [fold_cost[nm] for nm in fold_cost if candidates[nm].family == family]
        others = sorted(fold_cost.values())
        est = max(same) if same else (others[len(others) // 2] if others else 0.0)
        if family == "realmlp" and budget:
            est = max(est, config.mlp_min_budget_share * (screen_limit - t0))
        if time.perf_counter() + est > screen_limit:
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        try:
            tr, va = folds[0]
            p0[name] = fit_fold(name, family, params, tr, va, X, X_eval)
            cand.screen_score = metric(y[va], p0[name][0])
            cand.status, cand.folds_fitted = "SCREENED", 1
        except Exception as exc:
            cand.status, cand.failure = "FAILED", f"{type(exc).__name__}: {exc}"[:300]

    screened = [nm for nm in candidates if nm in p0]
    # Phase B: complete bags, best screen score first.
    for name in ranked(screened, lambda nm: candidates[nm].screen_score):
        family, params = spec[name]
        bag(name, family, params, folds, X, X_eval, at(config.bag_fraction), p0[name])
    complete = [nm for nm in screened if candidates[nm].status == "COMPLETED"]
    # Phase C: repeated bagging of the best complete members (small/medium data only).
    if regime != "large":
        for r in range(1, config.max_repeats):
            for name in ranked(complete, lambda nm: candidates[nm].score)[: config.repeat_top]:
                family, params = spec[name]
                if time.perf_counter() + fold_cost[name] * n_folds > at(config.repeat_fraction):
                    continue
                if bag(name, family, params, make_folds(n_folds, seed + 1000 * r), X, X_eval,
                       at(config.repeat_fraction), None):
                    pass
    # Phase D: L2 stacking on complete L1 members (k-fold regimes only).
    if config.stacking and regime != "large" and len(complete) >= 2:
        def stack_cols(get: Any) -> dict[str, np.ndarray]:
            cols = {}
            for nm in complete:
                arr = get(nm)
                for j in ([1] if k == 2 else range(arr.shape[1])):
                    cols[f"s_{nm}_{j}"] = arr[:, j]
            return cols
        X2 = pd.concat([X.reset_index(drop=True), pd.DataFrame(stack_cols(lambda nm: oof[nm] / cnt[nm][:, None]))],
                       axis=1)
        X2_eval = pd.concat([X_eval.reset_index(drop=True),
                             pd.DataFrame(stack_cols(lambda nm: test[nm] / test_n[nm]))], axis=1)
        for name, family, params in [p for p in PORTFOLIO if p[0] in STACKER_NAMES]:
            nm2 = f"L2_{name}"
            candidates[nm2] = V4Candidate(name=nm2, layer=2, family=family)
            fold_cost[nm2] = fold_cost.get(f"L1_{name}", 0.0) * 1.5
            try:
                if not bag(nm2, family, params, folds, X2, X2_eval, deadline, None):
                    candidates[nm2].failure = "TIME_BUDGET_PROJECTION"
            except Exception as exc:
                candidates[nm2].status, candidates[nm2].failure = "FAILED", f"{type(exc).__name__}: {exc}"[:300]

    members = [nm for nm, c in candidates.items() if c.status == "COMPLETED"]
    if len(members) >= 2 or (members and len(screened) == 1):
        rows = np.flatnonzero(cnt[members[0]] > 0)
        pool = {nm: oof[nm][rows] / cnt[nm][rows, None] for nm in members}
        tests = {nm: test[nm] / test_n[nm] for nm in members}
        notes.append("ENSEMBLE_ON_FULL_OOF")
    elif screened:  # too few complete bags: ensemble the fold-0 models on fold-0 validation rows
        rows = va0
        pool = {nm: p0[nm][0] for nm in screened}
        tests = {nm: (test[nm] / test_n[nm]) if nm in test else p0[nm][1] for nm in screened}  # full bag if any
        for nm in screened:
            candidates[nm].score = candidates[nm].score or candidates[nm].screen_score
        notes.append("ENSEMBLE_ON_FOLD0_HOLDOUT")
    else:
        return CoreV4Result(EXECUTION_CLASS, CORE_V4_IDENTITY, asdict(config), seed, regime, n_folds,
                            list(candidates.values()), {}, None, None, None, tuple(eval_row_ids), None,
                            time.perf_counter() - t0, 0, "FAILED", ["no candidate"])
    scores = {nm: metric(y[rows], pool[nm]) for nm in pool}
    best = ranked(list(pool), lambda nm: scores[nm])[0]
    if len(pool) > 1:
        weights, ens = _caruana_best(pool, y[rows], metric, config.ensemble_rounds)
    else:
        weights, ens = {best: 1.0}, scores[best]
    final = sum(w * tests[nm] for nm, w in weights.items())
    temperature = None
    if not regression:
        final = final / final.sum(axis=1, keepdims=True)
        if config.calibrate and metric_id == "log_loss":
            oof_ens = sum(w * pool[nm] for nm, w in weights.items())
            oof_ens = oof_ens / oof_ens.sum(axis=1, keepdims=True)
            temperature = _temperature(oof_ens, y[rows])
            if temperature != 1.0:
                final = _apply_temperature(final, temperature)
                ens = metric(y[rows], _apply_temperature(oof_ens, temperature))
    if regime == "large" or "ENSEMBLE_ON_FOLD0_HOLDOUT" in notes:
        notes.append("HOLDOUT_MODELS_NOT_REFIT")
    return CoreV4Result(
        execution_class=EXECUTION_CLASS, core_identity=CORE_V4_IDENTITY, config=asdict(config), seed=seed,
        regime=regime, folds=n_folds, candidates=list(candidates.values()), ensemble_weights=weights,
        ensemble_oof_score=ens, temperature=temperature, best_single=best, eval_row_ids=tuple(eval_row_ids),
        eval_predictions=np.asarray(final).tolist(), wall_seconds=time.perf_counter() - t0,
        peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
        status="PENDING_INDEPENDENT_SCORING", notes=notes,
    )
