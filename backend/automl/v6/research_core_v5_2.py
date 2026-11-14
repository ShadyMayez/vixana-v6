"""RESEARCH_ONLY Core V5.2: frozen Core V5.1 plus pre-registered, individually switchable candidates.

``CoreV52Config()`` reproduces the frozen V5.1 configuration (fair_share_capped schedule, 2 extra refit
seeds, log target, second CV repetition). Candidates (``docs/research/v5_2_preregistration.md``):

- ``surrogate_loss`` (A): regression scored by MAE trains the gradient-boosted learners on squared error
  and uses MAE only for early stopping and selection.
- ``portfolio`` (B): learned configurations (``tools/research/portfolio.py``) run after the first pass
  while the budget allows and join ensemble selection, repeated CV and refit like any other candidate.
  Adds a Random Forest family, which shares Extra Trees' input view and chunked growth.
- ``small_data_cv_repeats`` (C): up to this many CV repetitions when n ≤ 5,000 rows.
- ``surrogate_candidates`` (A′): for regression scored by MAE, squared-error variants of the boosted
  learners (``family~l2``) join as extra candidates after the first pass; ensemble selection decides.
- ``feature_prep`` (F): missing-value indicator columns for linear, Extra Trees and Random Forest inputs (F1);
  categoricals with more than 32 training levels get out-of-fold target encoding for every learner except
  CatBoost (F2). Both are fit on each training set only (per CV fold, per refit).
- ``hgb_target_encoding`` (F′): only HistGradientBoosting, and only categoricals with more than 255 levels
  (which it cannot fit), get the F2 encoding.

The frozen V5.1 module is not modified; V5.2 reuses its fitting primitives.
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
from .research_core_v5 import LEARNERS, _estimator, _pred
from .research_core_v5_1 import CHEAP_FIRST, V51Candidate, _fit_capped

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
CORE_V5_2_IDENTITY = "V6_CORE_V5_2_RESEARCH_CANDIDATE/1"
SMALL_ROWS = 5000
SURROGATE_FAMILIES = ("lightgbm", "catboost", "hist_gradient_boosting")
HIGH_CARDINALITY = 32
HGB_MAX_LEVELS = 255  # HistGradientBoosting raises on categoricals with more levels
TE_FOLDS, TE_SMOOTHING = 5, 10.0
INDICATOR_FAMILIES = ("linear", "extra_trees", "random_forest")
MAX_RESERVED = 6  # refit reserve counts the most expensive members only


@dataclass(frozen=True)
class CoreV52Config:
    learners: tuple[str, ...] = LEARNERS
    cv_folds: int = 5
    cv_max_rows: int = 30000
    ensemble_rounds: int = 25
    refit: bool = True
    calibrate: bool = True
    time_budget_seconds: float | None = None
    cv_fraction: float = 0.7
    fit_cap_fraction: float = 0.2
    extra_seeds: int = 2
    repeat_cv: bool = True
    log_target: bool = True
    surrogate_loss: bool = False                 # A
    portfolio: tuple[dict, ...] = ()             # B: ({"name", "family", "params"}, ...)
    small_data_cv_repeats: int = 2               # C
    surrogate_candidates: bool = False           # A′
    feature_prep: bool = False                   # F
    hgb_target_encoding: bool = False            # F′


@dataclass
class CoreV52Result:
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


def _plumb(family: str) -> str:
    """Fitting/prediction path: Random Forest uses Extra Trees' ordinal view and chunked growth."""
    return "extra_trees" if family == "random_forest" else family


def build_estimator(family: str, params: Mapping[str, Any], task_type: str, metric_id: str, k: int, seed: int,
                    threads: int, n_rows: int, iterations: int | None, surrogate: bool) -> Any:
    regression = task_type == "REGRESSION"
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


def _te_columns(y: np.ndarray, k: int, regression: bool) -> np.ndarray:
    """Encoding targets: the (possibly log) target for regression, P(class 1) for binary, one-hot for multiclass."""
    if regression:
        return y.reshape(-1, 1).astype(float)
    if k == 2:
        return (y == 1).astype(float).reshape(-1, 1)
    return np.eye(k)[y]


def _te_map(codes: np.ndarray, T: np.ndarray, levels: int, prior: np.ndarray) -> np.ndarray:
    """Smoothed per-level means; level ``levels`` stands for missing/unseen and maps to the prior."""
    sums = np.zeros((levels + 1, T.shape[1]))
    np.add.at(sums, codes, T)
    counts = np.bincount(codes, minlength=levels + 1)[:, None].astype(float)
    table = (sums + TE_SMOOTHING * prior) / (counts + TE_SMOOTHING)
    table[levels] = prior
    return table


def prepare(family: str, X_train: Any, y_train: np.ndarray, others: Sequence[Any], k: int, regression: bool,
            seed: int) -> tuple[Any, list]:
    """F: fit feature preparation on ``X_train`` only and apply it to ``others``."""
    frames = [X_train.copy()] + [o.copy() for o in others]
    if family in INDICATOR_FAMILIES:
        for c in X_train.columns:
            if X_train[c].isna().any():
                for f in frames:
                    f[f"{c}__missing"] = f[c].isna().astype(float).to_numpy()
    if family == "catboost":
        return frames[0], frames[1:]
    return target_encode(frames, y_train, k, regression, seed, HIGH_CARDINALITY)


def target_encode(frames: list, y_train: np.ndarray, k: int, regression: bool, seed: int,
                  threshold: int) -> tuple[Any, list]:
    """F2: categoricals of ``frames[0]`` with more than ``threshold`` levels become out-of-fold target means."""
    import pandas as pd
    from sklearn.model_selection import KFold

    X_train = frames[0]
    high = [c for c in X_train.columns if isinstance(X_train[c].dtype, pd.CategoricalDtype)
            and len(X_train[c].cat.categories) > threshold]
    if not high:
        return frames[0], frames[1:]
    T = _te_columns(y_train, k, regression)
    prior = T.mean(axis=0)
    inner = list(KFold(min(TE_FOLDS, len(T)), shuffle=True, random_state=seed % (2**31)).split(T))
    added: list[dict[str, np.ndarray]] = [{} for _ in frames]
    for c in high:
        levels = len(X_train[c].cat.categories)
        codes = [np.where(f[c].cat.codes.to_numpy() < 0, levels, f[c].cat.codes.to_numpy()) for f in frames]
        enc = [np.zeros((len(f), T.shape[1])) for f in frames]
        for tr, va in inner:
            enc[0][va] = _te_map(codes[0][tr], T[tr], levels, prior)[codes[0][va]]
        table = _te_map(codes[0], T, levels, prior)
        for i in range(1, len(frames)):
            enc[i] = table[codes[i]]
        for cols, e in zip(added, enc):
            cols.update({f"{c}__te{j}": e[:, j] for j in range(T.shape[1])})
    frames = [pd.concat([f.drop(columns=high), pd.DataFrame(cols, index=f.index)], axis=1)
              for f, cols in zip(frames, added)]
    return frames[0], frames[1:]


def _reserve(cands: Sequence[V51Candidate], factor: float) -> float:
    secs = sorted((c.fold_seconds for c in cands), reverse=True)[:MAX_RESERVED]
    return factor * sum(secs)


def run_core_v5_2(*, config: CoreV52Config, task_type: str, metric_id: str, class_order: Sequence[str],
                  positive_class: str | None, seed: int, threads: int,
                  train_features: Mapping[str, Sequence[Any]], train_targets: Sequence[Any],
                  train_row_ids: Sequence[str], eval_features: Mapping[str, Sequence[Any]],
                  eval_row_ids: Sequence[str]) -> CoreV52Result:
    from sklearn.model_selection import KFold, StratifiedKFold, train_test_split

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
    specs: dict[str, tuple[str, dict, bool]] = {l: (l, {}, config.surrogate_loss) for l in config.learners}
    extras = list(config.portfolio)
    if config.surrogate_candidates and regression and metric_id == "mae":
        extras = [{"name": f"{f}~l2", "family": f, "params": {}, "surrogate": True}
                  for f in SURROGATE_FAMILIES if f in config.learners] + extras
    for item in extras:
        specs[item["name"]] = (item["family"], dict(item["params"]), item.get("surrogate", config.surrogate_loss))
    fam = {name: _plumb(f) for name, (f, _, _) in specs.items()}

    def make(name: str, s: int, rows: int, iterations: int | None) -> Any:
        family, params, surrogate = specs[name]
        return build_estimator(family, params, task_type, metric_id, k, s, threads, rows, iterations, surrogate)

    def prep(name: str, rows: np.ndarray | None, others: Sequence[Any]) -> tuple[Any, list]:
        """Training frame for ``rows`` (all rows if None) and the matching frames for ``others``."""
        Xr = X if rows is None else X.iloc[rows]
        parts = [X.iloc[o] if isinstance(o, np.ndarray) else o for o in others]
        if config.hgb_target_encoding and not config.feature_prep and specs[name][0] == "hist_gradient_boosting":
            return target_encode([Xr] + parts, y_fit if rows is None else y_fit[rows], k, regression, seed,
                                 HGB_MAX_LEVELS)
        if not config.feature_prep:
            return Xr, parts
        return prepare(specs[name][0], Xr, y_fit if rows is None else y_fit[rows], parts, k, regression, seed)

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
        pred, test_sum, used, slowest = np.zeros((n, k)), np.zeros((len(X_eval), k)), [], 0.0
        for i, (tr, va) in enumerate(fold_set):
            fs = time.perf_counter()
            cap = min(fit_cap, max(1.0, (stop - fs) / max(1, len(fold_set) - i)))
            est = make(name, seed, len(tr), None)
            X_tr, (X_va, X_te) = prep(name, tr, [va, X_eval])
            used.append(_fit_capped(fam[name], est, X_tr, y_fit[tr], seed, True, fs + cap))
            pred[va] = inv(_pred(fam[name], est, X_va, regression, k))
            test_sum += inv(_pred(fam[name], est, X_te, regression, k))
            slowest = max(slowest, time.perf_counter() - fs)
            limit = cv_deadline if stop <= cv_deadline else stop
            if time.perf_counter() > limit and i < len(fold_set) - 1:
                raise TimeoutError("CV phase budget reached")
        return pred, test_sum / len(fold_set), slowest, used

    cands: list[V51Candidate] = []
    oof: dict[str, np.ndarray] = {}
    bag: dict[str, np.ndarray] = {}

    def evaluate(cand: V51Candidate, stop: float) -> None:
        start = time.perf_counter()
        try:
            pred, test, cand.fold_seconds, used = cv_pass(cand.learner, folds, stop)
            oof[cand.learner], bag[cand.learner] = pred, test
            cand.score = metric(y[sel], pred[sel])
            its = [u for u in used if u]
            cand.iterations = int(np.median(its) * (1.0 + 1.0 / config.cv_folds if use_cv else 1.1)) if its else None
            cand.status, cand.cv_repeats = "COMPLETED", 1
        except Exception as exc:
            cand.status, cand.failure = "FAILED", f"{type(exc).__name__}: {exc}"[:300]
        cand.seconds = time.perf_counter() - start

    # First pass: one default per family, cheap first, fair share of the CV phase (V5.1 E1').
    order = tuple([l for l in CHEAP_FIRST if l in config.learners] + [l for l in config.learners if l not in CHEAP_FIRST])
    for j, learner in enumerate(order):
        cand = V51Candidate(learner=learner)
        cands.append(cand)
        now = time.perf_counter()
        stop = now + (cv_deadline - now) / (len(order) - j)
        if stop - now < 0.5 * len(folds):
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        evaluate(cand, stop)

    # A′ variants, then B portfolio configurations in learned order, within the CV phase, after
    # reserving refit time.
    base_cost = {fam[c.learner]: c.fold_seconds for c in cands if c.status == "COMPLETED"}
    for item in extras:
        cand = V51Candidate(learner=item["name"])
        cands.append(cand)
        cost = base_cost.get(fam[item["name"]])
        done = [c for c in cands if c.status == "COMPLETED"]
        stop = min(cv_deadline, deadline - _reserve(done, 1.25 if config.refit else 0.0))
        if cost is None or time.perf_counter() + 1.5 * cost * len(folds) > stop:
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        evaluate(cand, stop)

    done = [c for c in cands if c.status == "COMPLETED"]
    rank = {c.learner: i for i, c in enumerate(cands)}
    repeats = config.small_data_cv_repeats if n <= SMALL_ROWS else 2
    if config.repeat_cv and use_cv and done:
        for r in range(2, repeats + 1):
            folds_r = split(seed + 7919 * (r - 1))
            for cand in sorted(done, key=lambda c: (-c.score if metric.higher else c.score, rank[c.learner])):
                if cand.cv_repeats != r - 1:
                    continue
                stop = deadline - _reserve(done, 1.25 if config.refit else 0.0)
                if time.perf_counter() + cand.fold_seconds * len(folds_r) > stop:
                    continue
                try:
                    start = time.perf_counter()
                    pred_r, test_r, _, _ = cv_pass(cand.learner, folds_r, stop)
                    w = 1.0 / r
                    oof[cand.learner] = (1 - w) * oof[cand.learner] + w * pred_r
                    bag[cand.learner] = (1 - w) * bag[cand.learner] + w * test_r
                    cand.score = metric(y[sel], oof[cand.learner][sel])
                    cand.cv_repeats = r
                    cand.seconds += time.perf_counter() - start
                except Exception as exc:
                    notes.append(f"repeat_cv {cand.learner}: {type(exc).__name__}"[:120])

    if not done:
        return CoreV52Result(EXECUTION_CLASS, CORE_V5_2_IDENTITY, asdict(config), seed, "cv" if use_cv else "holdout",
                             cands, {}, None, None, None, tuple(eval_row_ids), None, time.perf_counter() - t0, 0,
                             "FAILED", ["no completed candidate"])
    oos = {c.learner: oof[c.learner][sel] for c in done}
    best = sorted(done, key=lambda c: (-c.score if metric.higher else c.score, rank[c.learner]))[0]
    if len(done) > 1:
        weights, ens = _caruana(oos, y[sel], metric, config.ensemble_rounds)
    else:
        weights, ens = {best.learner: 1.0}, best.score
    by = {c.learner: c for c in cands}
    member: dict[str, list[np.ndarray]] = {}
    for learner, w in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0])):
        cand = by[learner]
        refit_cost = cand.fold_seconds * (1.25 if use_cv else 1.3)
        if config.refit and time.perf_counter() + refit_cost <= deadline:
            try:
                est = make(learner, seed, n, cand.iterations)
                X_all, (X_te,) = prep(learner, None, [X_eval])
                _fit_capped(fam[learner], est, X_all, y_fit, seed, False, max(deadline, time.perf_counter() + refit_cost))
                member[learner] = [inv(_pred(fam[learner], est, X_te, regression, k))]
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
                est = make(learner, seed + 104729 * s, n, cand.iterations)
                X_all, (X_te,) = prep(learner, None, [X_eval])
                _fit_capped(fam[learner], est, X_all, y_fit, seed + 104729 * s, False, deadline)
                member[learner].append(inv(_pred(fam[learner], est, X_te, regression, k)))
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
    return CoreV52Result(
        execution_class=EXECUTION_CLASS, core_identity=CORE_V5_2_IDENTITY, config=asdict(config), seed=seed,
        selection_scheme="cv" if use_cv else "holdout", candidates=cands, ensemble_weights=weights,
        ensemble_selection_score=ens, temperature=temperature, best_single=best.learner,
        eval_row_ids=tuple(eval_row_ids), eval_predictions=final.tolist(), wall_seconds=time.perf_counter() - t0,
        peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
        status="PENDING_INDEPENDENT_SCORING", notes=notes,
    )
