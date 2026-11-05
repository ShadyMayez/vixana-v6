"""RESEARCH_ONLY Core V5 candidate: Core V2's lean CV design under a real time budget.

Dev-suite evidence (dev_v1, 12 tasks): Core V2 (4 strong learners, 5-fold CV selection with early
stopping on an inner 10% split of each *training* fold, Caruana over few candidates, refit on all
rows) ranked first (3.00), ahead of AutoGluon (3.33), Core V3 (3.83) and Core V4 (4.83). V3/V4 lose
on small data, where ensemble selection over 10-14 candidates plus L2 stacking overfits the OOF
rows, and fail when one fit exceeds the budget. V5 keeps V2's design and adds only:

- a LightGBM member (objective-aligned: L1 for MAE) — regression tasks were where V2 trailed;
- per-fit wall caps for boosting (CatBoost/LightGBM callbacks; best iteration kept), so a single
  slow learner cannot consume the slot (V3 dev_44964 failures);
- budget split: CV phase up to ``cv_fraction``; each ensemble member is then refit on all rows only
  if its projected refit fits the remaining budget, otherwise its CV fold models are averaged (bag);
- post-hoc temperature scaling on the OOF ensemble for log-loss objectives (V4 mechanism).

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

from .research_core_v2 import CoreV2Config, _caruana, _frame, _make_estimator, _Metric, _predict, _view
from .research_core_v4 import _apply_temperature, _temperature

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
CORE_V5_IDENTITY = "V6_CORE_V5_RESEARCH_CANDIDATE/1"
LEARNERS = ("catboost", "lightgbm", "hist_gradient_boosting", "linear", "extra_trees")


@dataclass(frozen=True)
class CoreV5Config:
    learners: tuple[str, ...] = LEARNERS
    cv_folds: int = 5
    cv_max_rows: int = 30000          # above: one 80/20 holdout (V2 rule)
    ensemble_rounds: int = 25
    refit: bool = True
    calibrate: bool = True
    time_budget_seconds: float | None = None
    cv_fraction: float = 0.7
    fit_cap_fraction: float = 0.2     # wall cap of one CV fit, as a share of the budget


@dataclass
class V5Candidate:
    learner: str
    status: str = "NOT_RUN"
    score: float | None = None
    seconds: float = 0.0
    fold_seconds: float = 0.0
    iterations: int | None = None
    final_mode: str | None = None     # "refit" | "bag"
    failure: str | None = None


@dataclass
class CoreV5Result:
    execution_class: str
    core_identity: str
    config: dict[str, Any]
    seed: int
    selection_scheme: str
    candidates: list[V5Candidate]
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


_V2 = CoreV2Config()  # "strong" learner configs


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


def run_core_v5(*, config: CoreV5Config, task_type: str, metric_id: str, class_order: Sequence[str],
                positive_class: str | None, seed: int, threads: int,
                train_features: Mapping[str, Sequence[Any]], train_targets: Sequence[Any],
                train_row_ids: Sequence[str], eval_features: Mapping[str, Sequence[Any]],
                eval_row_ids: Sequence[str]) -> CoreV5Result:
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
    if use_cv:
        splitter = (KFold if regression else StratifiedKFold)(config.cv_folds, shuffle=True, random_state=seed % (2**31))
        folds = list(splitter.split(np.zeros(n), y))
    else:
        tr, va = train_test_split(np.arange(n), test_size=0.2, random_state=seed % (2**31),
                                  stratify=None if regression else y)
        folds = [(tr, va)]
    sel = np.concatenate([va for _, va in folds])

    cands: list[V5Candidate] = []
    oos: dict[str, np.ndarray] = {}
    bag: dict[str, np.ndarray] = {}
    for learner in config.learners:
        cand = V5Candidate(learner=learner)
        cands.append(cand)
        known = [c.fold_seconds for c in cands if c.status == "COMPLETED"]
        projected = (sorted(known)[len(known) // 2] if known else 0.0) * len(folds)
        if time.perf_counter() + projected > cv_deadline:
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        start = time.perf_counter()
        try:
            pred, test_sum, used = np.zeros((n, k)), np.zeros((len(X_eval), k)), []
            for i, (tr, va) in enumerate(folds):
                fs = time.perf_counter()
                remaining = max(1, len(folds) - i)
                cap = min(fit_cap, max(1.0, (cv_deadline - fs) / remaining))
                est = _estimator(learner, task_type, metric_id, k, seed, threads, len(tr), None)
                used.append(_fit(learner, est, X.iloc[tr], y[tr], seed, True, fs + cap))
                pred[va] = _pred(learner, est, X.iloc[va], regression, k)
                test_sum += _pred(learner, est, X_eval, regression, k)
                cand.fold_seconds = max(cand.fold_seconds, time.perf_counter() - fs)
                if time.perf_counter() > cv_deadline and i < len(folds) - 1:
                    raise TimeoutError("CV phase budget reached")
            oos[learner], bag[learner] = pred[sel], test_sum / len(folds)
            cand.score = metric(y[sel], pred[sel])
            its = [u for u in used if u]
            cand.iterations = int(np.median(its) * (1.0 + 1.0 / config.cv_folds if use_cv else 1.1)) if its else None
            cand.status = "COMPLETED"
        except Exception as exc:
            cand.status, cand.failure = "FAILED", f"{type(exc).__name__}: {exc}"[:300]
        cand.seconds = time.perf_counter() - start

    done = [c for c in cands if c.status == "COMPLETED"]
    if not done:
        return CoreV5Result(EXECUTION_CLASS, CORE_V5_IDENTITY, asdict(config), seed, "cv" if use_cv else "holdout",
                            cands, {}, None, None, None, tuple(eval_row_ids), None, time.perf_counter() - t0, 0,
                            "FAILED", ["no completed candidate"])
    best = sorted(done, key=lambda c: (-c.score if metric.higher else c.score, config.learners.index(c.learner)))[0]
    if len(done) > 1:
        weights, ens = _caruana({c.learner: oos[c.learner] for c in done}, y[sel], metric, config.ensemble_rounds)
    else:
        weights, ens = {best.learner: 1.0}, best.score
    by = {c.learner: c for c in cands}
    final = np.zeros((len(X_eval), k))
    # Refit the heaviest-weighted members first; a member whose refit does not fit is bagged instead.
    for learner, w in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0])):
        cand = by[learner]
        refit_cost = cand.fold_seconds * (1.25 if use_cv else 1.3)
        if config.refit and time.perf_counter() + refit_cost <= deadline:
            try:
                est = _estimator(learner, task_type, metric_id, k, seed, threads, n, cand.iterations)
                _fit(learner, est, X, y, seed, False, max(deadline, time.perf_counter() + refit_cost))
                final += w * _pred(learner, est, X_eval, regression, k)
                cand.final_mode = "refit"
                continue
            except Exception as exc:
                cand.failure = f"refit {type(exc).__name__}: {exc}"[:300]
        if use_cv:
            final += w * bag[learner]
            cand.final_mode = "bag"
        else:  # holdout: the single fold model was trained on 80% of the rows
            final += w * bag[learner]
            cand.final_mode = "holdout_model"
    temperature = None
    if not regression:
        final = final / final.sum(axis=1, keepdims=True)
        if config.calibrate and metric_id == "log_loss":
            oof_ens = sum(w * oos[nm] for nm, w in weights.items())
            oof_ens = oof_ens / oof_ens.sum(axis=1, keepdims=True)
            temperature = _temperature(oof_ens, y[sel])
            if temperature != 1.0:
                final = _apply_temperature(final, temperature)
    return CoreV5Result(
        execution_class=EXECUTION_CLASS, core_identity=CORE_V5_IDENTITY, config=asdict(config), seed=seed,
        selection_scheme="cv" if use_cv else "holdout", candidates=cands, ensemble_weights=weights,
        ensemble_selection_score=ens, temperature=temperature, best_single=best.learner,
        eval_row_ids=tuple(eval_row_ids), eval_predictions=final.tolist(), wall_seconds=time.perf_counter() - t0,
        peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
        status="PENDING_INDEPENDENT_SCORING", notes=[],
    )
