"""RESEARCH_ONLY Core V5.1: Core V5 plus individually switchable, pre-registered enhancements.

V5.1 is not a new architecture. Every toggle defaults to Core V5's behaviour, so
``CoreV51Config()`` reproduces V5 (learners, caps, refit/bag, calibration); each change is one flag
evaluated on dev_v1 under ``docs/research/core_foundation_preregistration.md`` (Amendment 1):

- ``schedule="fair_share"`` (E1): cheap learners first, CatBoost last, and each learner may use at
  most the remaining CV time divided by the learners still to run. In V5 the first learner (CatBoost)
  could take the whole CV phase and the ensemble collapsed to one member (20/70 dev cells).
- ``schedule="fair_share_capped"`` (E1', post-hoc defect correction, Amendment 3): as fair_share, but
  Extra Trees and HistGradientBoosting also obey the per-fit wall cap by growing in warm-started
  chunks and keeping the partial model, so no learner's work is discarded at its share boundary.
- ``extra_seeds`` (E5): refit-mode members are refit with extra seeds while the budget allows and
  averaged per member.
- ``repeat_cv`` (E5b): a second CV repetition with a different split for completed learners, best
  first, while it fits the budget after reserving refit time; OOF and fold-model test predictions are
  averaged over repetitions.
- ``hp_alternatives`` (E6): one alternative hyperparameter configuration (fixed table) for each of
  the two best families after the first pass, when the budget allows; added to ensemble selection.
- ``log_target`` (E7): regression with a positive target and skew > 1 is fit on log(y) and
  back-transformed with exp (the median, hence MAE optimality, is preserved).

E2 (portfolio) uses ``learners``, E3 ``refit=False``, E4 ``calibrate=False``. Held-out rows arrive
without labels; all selection uses outer-train rows only.
"""

from __future__ import annotations

import math
import resource
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from .research_core_v2 import _caruana, _frame, _Metric
from .research_core_v4 import _apply_temperature, _temperature
from .research_core_v5 import LEARNERS, V5Candidate, _estimator, _fit, _pred

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
CORE_V5_1_IDENTITY = "V6_CORE_V5_1_RESEARCH_CANDIDATE/1"
CHEAP_FIRST = ("linear", "lightgbm", "hist_gradient_boosting", "extra_trees", "catboost")
SCHEDULES = ("v5", "fair_share", "fair_share_capped")
CHUNK = 50


@dataclass(frozen=True)
class CoreV51Config:
    learners: tuple[str, ...] = LEARNERS
    cv_folds: int = 5
    cv_max_rows: int = 30000
    ensemble_rounds: int = 25
    refit: bool = True
    calibrate: bool = True
    time_budget_seconds: float | None = None
    cv_fraction: float = 0.7
    fit_cap_fraction: float = 0.2
    schedule: str = "v5"              # E1: "fair_share"; E1': "fair_share_capped"
    extra_seeds: int = 0              # E5
    repeat_cv: bool = False           # E5b
    hp_alternatives: bool = False     # E6
    log_target: bool = False          # E7


@dataclass
class V51Candidate(V5Candidate):
    cv_repeats: int = 0
    seeds: int = 0


@dataclass
class CoreV51Result:
    execution_class: str
    core_identity: str
    config: dict[str, Any]
    seed: int
    selection_scheme: str
    candidates: list[V51Candidate]
    ensemble_weights: dict[str, float]
    ensemble_selection_score: float | None
    temperature: float | None
    best_single: str | None
    eval_row_ids: tuple[str, ...]
    eval_predictions: list[list[float]] | None
    wall_seconds: float = 0.0
    peak_rss_bytes: int = 0
    status: str = "FAILED"
    notes: list[str] = field(default_factory=list)


ALT = "#alt"


def _alternative(learner: str, task_type: str, metric_id: str, k: int, seed: int, threads: int, n_rows: int,
                 iterations: int | None) -> Any:
    """E6 fixed alternative configuration per family (pre-registered, Amendment 2)."""
    regression = task_type == "REGRESSION"
    rs = seed % (2**31)
    early = iterations is None
    if learner == "extra_trees":
        from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
        cls = ExtraTreesRegressor if regression else ExtraTreesClassifier
        return cls(n_estimators=300 if n_rows <= 100000 else 100, max_features=1.0 if regression else 0.5,
                   min_samples_leaf=1, n_jobs=threads, random_state=rs)
    if learner == "lightgbm":
        import lightgbm as lgb
        objective = ("l1" if metric_id == "mae" else "l2") if regression else ("binary" if k == 2 else "multiclass")
        cls = lgb.LGBMRegressor if regression else lgb.LGBMClassifier
        return cls(n_estimators=iterations or 3000, learning_rate=0.03, num_leaves=127, min_child_samples=10,
                   colsample_bytree=0.6, reg_lambda=1.0, objective=objective, random_state=rs, n_jobs=threads,
                   verbose=-1)
    if learner == "catboost":
        from catboost import CatBoostClassifier, CatBoostRegressor
        kw = dict(iterations=iterations or 1000, learning_rate=0.05, depth=8, random_seed=rs, thread_count=threads,
                  verbose=0, allow_writing_files=False)
        if early:
            kw.update(od_type="Iter", od_wait=50)
        if regression:
            return CatBoostRegressor(loss_function="MAE" if metric_id == "mae" else "RMSE", **kw)
        return CatBoostClassifier(loss_function="Logloss" if task_type == "BINARY" else "MultiClass", **kw)
    if learner == "hist_gradient_boosting":
        from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
        kw = dict(learning_rate=0.05, max_leaf_nodes=63, min_samples_leaf=10, l2_regularization=0.1,
                  categorical_features="from_dtype", random_state=rs)
        kw.update(dict(max_iter=1000, early_stopping=True, validation_fraction=0.1, n_iter_no_change=30)
                  if early else dict(max_iter=max(10, iterations), early_stopping=False))
        if regression:
            return HistGradientBoostingRegressor(loss="absolute_error" if metric_id == "mae" else "squared_error", **kw)
        return HistGradientBoostingClassifier(**kw)
    if learner == "linear":
        from sklearn.linear_model import LogisticRegression, Ridge
        est = _estimator("linear", task_type, metric_id, k, seed, threads, n_rows, None)
        est.steps[-1] = (est.steps[-1][0], Ridge(alpha=10.0) if regression else LogisticRegression(C=0.1, max_iter=2000))
        return est
    raise ValueError(learner)


def _fit_capped(learner: str, est: Any, X: Any, y: np.ndarray, seed: int, early: bool, stop_at: float) -> int | None:
    """V5 fit, except Extra Trees / HistGradientBoosting grow in warm-started chunks until done or the cap."""
    if learner not in ("extra_trees", "hist_gradient_boosting"):
        return _fit(learner, est, X, y, seed, early, stop_at)
    from .research_core_v2 import _view
    from .research_core_v5 import _V2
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


def _family(name: str) -> str:
    return name.split("#")[0]


def _make(name: str, task_type: str, metric_id: str, k: int, seed: int, threads: int, n_rows: int,
          iterations: int | None) -> Any:
    if name.endswith(ALT):
        return _alternative(_family(name), task_type, metric_id, k, seed, threads, n_rows, iterations)
    return _estimator(name, task_type, metric_id, k, seed, threads, n_rows, iterations)


def _order(config: CoreV51Config) -> tuple[str, ...]:
    if config.schedule == "v5":
        return tuple(config.learners)
    return tuple([l for l in CHEAP_FIRST if l in config.learners] + [l for l in config.learners if l not in CHEAP_FIRST])


def run_core_v5_1(*, config: CoreV51Config, task_type: str, metric_id: str, class_order: Sequence[str],
                  positive_class: str | None, seed: int, threads: int,
                  train_features: Mapping[str, Sequence[Any]], train_targets: Sequence[Any],
                  train_row_ids: Sequence[str], eval_features: Mapping[str, Sequence[Any]],
                  eval_row_ids: Sequence[str]) -> CoreV51Result:
    from sklearn.model_selection import KFold, StratifiedKFold, train_test_split

    if config.schedule not in SCHEDULES:
        raise ValueError(f"schedule must be one of {SCHEDULES}")
    t0 = time.perf_counter()
    budget = config.time_budget_seconds
    deadline = t0 + budget if budget else math.inf
    cv_deadline = t0 + budget * config.cv_fraction if budget else math.inf
    fit_cap = budget * config.fit_cap_fraction if budget else math.inf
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
    use_cv = n <= config.cv_max_rows
    notes: list[str] = []
    y_fit, inv = y, (lambda p: p)
    if config.log_target and regression and y.min() > 0:
        from scipy.stats import skew
        if skew(y) > 1.0:
            y_fit, inv = np.log(y), np.exp
            notes.append("log_target applied")

    def split(split_seed: int) -> list:
        if use_cv:
            splitter = (KFold if regression else StratifiedKFold)(config.cv_folds, shuffle=True,
                                                                  random_state=split_seed % (2**31))
            return list(splitter.split(np.zeros(n), y))
        tr, va = train_test_split(np.arange(n), test_size=0.2, random_state=split_seed % (2**31),
                                  stratify=None if regression else y)
        return [(tr, va)]

    folds = split(seed)
    sel = np.concatenate([va for _, va in folds])

    def cv_pass(name: str, fold_set: list, stop: float) -> tuple[np.ndarray, np.ndarray, float, list]:
        """One CV pass; per-fold wall cap shares ``stop`` over the remaining folds. Original target scale."""
        fam = _family(name)
        fit = _fit_capped if config.schedule == "fair_share_capped" else _fit
        pred, test_sum, used, slowest = np.zeros((n, k)), np.zeros((len(X_eval), k)), [], 0.0
        for i, (tr, va) in enumerate(fold_set):
            fs = time.perf_counter()
            cap = min(fit_cap, max(1.0, (stop - fs) / max(1, len(fold_set) - i)))
            est = _make(name, task_type, metric_id, k, seed, threads, len(tr), None)
            used.append(fit(fam, est, X.iloc[tr], y_fit[tr], seed, True, fs + cap))
            pred[va] = inv(_pred(fam, est, X.iloc[va], regression, k))
            test_sum += inv(_pred(fam, est, X_eval, regression, k))
            slowest = max(slowest, time.perf_counter() - fs)
            limit = cv_deadline if config.schedule == "fair_share_capped" and stop <= cv_deadline else stop
            if time.perf_counter() > limit and i < len(fold_set) - 1:
                raise TimeoutError("CV phase budget reached")
        return pred, test_sum / len(fold_set), slowest, used

    order = _order(config)
    cands: list[V51Candidate] = []
    oof: dict[str, np.ndarray] = {}       # full-length (n, k) out-of-fold predictions
    bag: dict[str, np.ndarray] = {}
    for j, learner in enumerate(order):
        cand = V51Candidate(learner=learner)
        cands.append(cand)
        now = time.perf_counter()
        if config.schedule in ("fair_share", "fair_share_capped"):
            stop = now + (cv_deadline - now) / (len(order) - j)
            skip = stop - now < 0.5 * len(folds)
        else:
            known = [c.fold_seconds for c in cands if c.status == "COMPLETED"]
            stop = cv_deadline
            skip = now + (sorted(known)[len(known) // 2] if known else 0.0) * len(folds) > cv_deadline
        if skip:
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        start = time.perf_counter()
        try:
            pred, test, cand.fold_seconds, used = cv_pass(learner, folds, cv_deadline if config.schedule == "v5"
                                                          else stop)
            oof[learner], bag[learner] = pred, test
            cand.score = metric(y[sel], pred[sel])
            its = [u for u in used if u]
            cand.iterations = int(np.median(its) * (1.0 + 1.0 / config.cv_folds if use_cv else 1.1)) if its else None
            cand.status, cand.cv_repeats = "COMPLETED", 1
        except Exception as exc:
            cand.status, cand.failure = "FAILED", f"{type(exc).__name__}: {exc}"[:300]
        cand.seconds = time.perf_counter() - start

    done = [c for c in cands if c.status == "COMPLETED"]
    if config.hp_alternatives and done:
        reserve = sum(c.fold_seconds * 1.25 for c in done) if config.refit else 0.0
        ranked = sorted(done, key=lambda c: (-c.score if metric.higher else c.score, order.index(c.learner)))
        for base in ranked[:2]:
            alt = V51Candidate(learner=base.learner + ALT)
            cands.append(alt)
            extra = base.fold_seconds * 1.25 if config.refit else 0.0
            stop = deadline - reserve - extra
            if time.perf_counter() + base.fold_seconds * len(folds) > stop:
                alt.failure = "TIME_BUDGET_PROJECTION"
                continue
            start = time.perf_counter()
            try:
                pred, test, alt.fold_seconds, used = cv_pass(alt.learner, folds, stop)
                oof[alt.learner], bag[alt.learner] = pred, test
                alt.score = metric(y[sel], pred[sel])
                its = [u for u in used if u]
                alt.iterations = int(np.median(its) * (1.0 + 1.0 / config.cv_folds if use_cv else 1.1)) if its else None
                alt.status, alt.cv_repeats = "COMPLETED", 1
                reserve += extra
            except Exception as exc:
                alt.status, alt.failure = "FAILED", f"{type(exc).__name__}: {exc}"[:300]
            alt.seconds = time.perf_counter() - start
        done = [c for c in cands if c.status == "COMPLETED"]
    if config.repeat_cv and use_cv and done:
        reserve = sum(c.fold_seconds * 1.25 for c in done) if config.refit else 0.0
        folds2 = split(seed + 7919)
        for cand in sorted(done, key=lambda c: (-c.score if metric.higher else c.score, order.index(_family(c.learner)))):
            stop = deadline - reserve
            if time.perf_counter() + cand.fold_seconds * len(folds2) > stop:
                continue
            try:
                start = time.perf_counter()
                pred2, test2, _, _ = cv_pass(cand.learner, folds2, stop)
                oof[cand.learner] = (oof[cand.learner] + pred2) / 2.0
                bag[cand.learner] = (bag[cand.learner] + test2) / 2.0
                cand.score = metric(y[sel], oof[cand.learner][sel])
                cand.cv_repeats = 2
                cand.seconds += time.perf_counter() - start
            except Exception as exc:
                notes.append(f"repeat_cv {cand.learner}: {type(exc).__name__}"[:120])

    if not done:
        return CoreV51Result(EXECUTION_CLASS, CORE_V5_1_IDENTITY, asdict(config), seed, "cv" if use_cv else "holdout",
                             cands, {}, None, None, None, tuple(eval_row_ids), None, time.perf_counter() - t0, 0,
                             "FAILED", ["no completed candidate"])
    oos = {c.learner: oof[c.learner][sel] for c in done}
    rank = {c.learner: i for i, c in enumerate(cands)}
    best = sorted(done, key=lambda c: (-c.score if metric.higher else c.score, rank[c.learner]))[0]
    if len(done) > 1:
        weights, ens = _caruana(oos, y[sel], metric, config.ensemble_rounds)
    else:
        weights, ens = {best.learner: 1.0}, best.score
    by = {c.learner: c for c in cands}
    member: dict[str, list[np.ndarray]] = {}
    # Refit the heaviest-weighted members first; a member whose refit does not fit is bagged instead.
    for learner, w in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0])):
        cand = by[learner]
        refit_cost = cand.fold_seconds * (1.25 if use_cv else 1.3)
        if config.refit and time.perf_counter() + refit_cost <= deadline:
            try:
                est = _make(learner, task_type, metric_id, k, seed, threads, n, cand.iterations)
                refit_fit = _fit_capped if config.schedule == "fair_share_capped" else _fit
                refit_fit(_family(learner), est, X, y_fit, seed, False, max(deadline, time.perf_counter() + refit_cost))
                member[learner] = [inv(_pred(_family(learner), est, X_eval, regression, k))]
                cand.final_mode, cand.seeds = "refit", 1
                continue
            except Exception as exc:
                cand.failure = f"refit {type(exc).__name__}: {exc}"[:300]
        member[learner] = [bag[learner]]
        cand.final_mode = "bag" if use_cv else "holdout_model"
    for s in range(1, config.extra_seeds + 1):
        for learner, _ in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0])):
            cand = by[learner]
            refit_cost = cand.fold_seconds * (1.25 if use_cv else 1.3)
            if cand.final_mode != "refit" or time.perf_counter() + refit_cost > deadline:
                continue
            try:
                est = _make(learner, task_type, metric_id, k, seed + 104729 * s, threads, n, cand.iterations)
                (_fit_capped if config.schedule == "fair_share_capped" else _fit)(
                    _family(learner), est, X, y_fit, seed + 104729 * s, False, deadline)
                member[learner].append(inv(_pred(_family(learner), est, X_eval, regression, k)))
                cand.seeds += 1
            except Exception as exc:
                notes.append(f"extra seed {learner}: {type(exc).__name__}"[:120])
    final = np.zeros((len(X_eval), k))
    for learner, w in weights.items():
        final += w * np.mean(member[learner], axis=0)
    temperature = None
    if not regression:
        final = final / final.sum(axis=1, keepdims=True)
        if config.calibrate and metric_id == "log_loss":
            oof_ens = sum(w * oos[nm] for nm, w in weights.items())
            oof_ens = oof_ens / oof_ens.sum(axis=1, keepdims=True)
            temperature = _temperature(oof_ens, y[sel])
            if temperature != 1.0:
                final = _apply_temperature(final, temperature)
    return CoreV51Result(
        execution_class=EXECUTION_CLASS, core_identity=CORE_V5_1_IDENTITY, config=asdict(config), seed=seed,
        selection_scheme="cv" if use_cv else "holdout", candidates=cands, ensemble_weights=weights,
        ensemble_selection_score=ens, temperature=temperature, best_single=best.learner,
        eval_row_ids=tuple(eval_row_ids), eval_predictions=final.tolist(), wall_seconds=time.perf_counter() - t0,
        peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
        status="PENDING_INDEPENDENT_SCORING", notes=notes,
    )
