"""RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED: Vixana Core V5.7 as a fitted, reusable model for the app.

The frozen research cores (``research_core_v5_5_1.run_core_v5_5_1`` for classification and
``research_core_v5_7.run_core_v5_7`` for regression; ``docs/research/core_v5_7_freeze.json``) are transductive:
they receive the evaluation rows up front, predict them inside the CV loops and discard every fitted model.
``fit_retained`` is the same algorithm, line for line, with one change: the fitted fold models, refits, stack
inputs and the TabICL context are kept, and prediction happens later in ``RetainedCore.predict``. With no time
budget and the same seed the two give the same predictions (``tests/backend/test_core_v5_7_app.py``).

Only the frozen routing is supported (V5.5.1 for BINARY/MULTICLASS, V5.7 for REGRESSION). Options that both frozen
configs leave off (``nn_holdout``, ``member_temperature``) raise instead of being re-implemented. The frozen
modules are imported, never modified.

G-final (the G1 cores, ``research_core_g1_classification`` / ``research_core_g1_regression``) is the same run plus
the GPU lane: their configs subclass the V5.5.1 / V5.7 ones, and a config with ``gpu_members`` starts the lane on
the core's folds (``app_gpu_lane.RetainedLane``). Its finished members join exactly where the G1 cores add them
(``# G1`` comments) and predict later through ``app_gpu_lane.FmMember``.

Differences that are not part of the model: ``n_eval_hint`` stands in for ``len(eval_features)`` in the two
cost projections that use it (k-NN work, TabICL time and memory), and evaluation rows are no longer predicted
inside the time budget, so later stages may get slightly more time than in the frozen run.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from . import research_core_v5_5_1 as V551
from . import research_core_v5_7 as V57
from .research_core_v2 import _caruana, _frame, _Metric
from .research_core_v4 import _apply_temperature, _temperature
from .research_core_v5_1 import CHEAP_FIRST, V51Candidate

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
RETAINED_IDENTITY = "VIXANA_CORE_V5_7_RETAINED_FIT_PREDICT/1"

# A bag is the average of one or more CV passes; each pass is (weight, [(training rows, fold model), ...]).
Bag = list[tuple[float, list[tuple[np.ndarray, Any]]]]
_ICL_LOCK = threading.Lock()  # one TabICL build/predict at a time per process (predictions run in worker threads)


@dataclass
class RetainedFit:
    """What the frozen ``*Result`` reports, without the evaluation predictions."""

    core_identity: str
    config: dict[str, Any]
    seed: int
    selection_scheme: str
    candidates: list[V51Candidate]
    ensemble_weights: dict[str, float]
    ensemble_selection_score: float | None
    temperature: float | None
    best_single: str | None
    oof_rows: list[int] = field(default_factory=list)
    oof_predictions: list[list[float]] | None = None
    wall_seconds: float = 0.0
    status: str = "FAILED"
    notes: list[str] = field(default_factory=list)


class RetainedCore:
    """The fitted ensemble. ``predict`` takes a frame from ``research_core_v2._frame`` with the training
    categories and returns probability rows in ``class_order`` (classification) or one column (regression)."""

    def __init__(self, **state: Any) -> None:
        self.__dict__.update(state)

    @property
    def module(self) -> Any:  # stored by name so the model pickles without module objects
        return V551 if self.module_name == V551.__name__ else V57

    # -- input views -----------------------------------------------------------------------------------
    def _prep(self, name: str, rows: np.ndarray | None, Xn: Any, Zn: Any) -> Any:
        import pandas as pd
        M = self.module
        if name in self.stacked:
            base = Xn if self.stacked[name] else Xn.iloc[:, :0]
            return pd.concat([base, Zn], axis=1)
        Xr = self.X if rows is None else self.X.iloc[rows]
        yr = self.y_fit if rows is None else self.y_fit[rows]
        if self.config.hgb_target_encoding and not self.config.feature_prep and \
                self.specs[name][0] == "hist_gradient_boosting":
            return M.target_encode([Xr, Xn], yr, self.k, self.regression, self.seed, M.HGB_MAX_LEVELS)[1][0]
        if not self.config.feature_prep:
            return Xn
        return M.prepare(self.specs[name][0], Xr, yr, [Xn], self.k, self.regression, self.seed)[1][0]

    @property
    def fm_members(self) -> dict[str, Any]:  # G1 lane members; models saved before G-final have none
        return self.__dict__.get("fm", {})

    def _inv(self, p: np.ndarray) -> np.ndarray:
        return np.exp(p) if self.log_target else p

    def _fm(self, name: str, Xn: Any) -> np.ndarray:
        """G1 lane member: predictions with every training row as context, cached per frame."""
        cache = self.__dict__.setdefault("_fm_cache", {})
        hit = cache.get(name)
        if hit is not None and hit[0] is Xn:
            return hit[1]
        out = self.fm_members[name].predict(self.X, self.y, Xn)
        cache[name] = (Xn, out)
        return out

    def _bag(self, name: str, bag: Bag, Xn: Any, Zn: Any) -> np.ndarray:
        if name in self.fm_members:
            return self._fm(name, Xn)
        out = np.zeros((len(Xn), self.k))
        for weight, fold_models in bag:
            s = np.zeros((len(Xn), self.k))
            for rows, est in fold_models:
                s += self._inv(self.module._pred3(self.fam[name], est, self._prep(name, rows, Xn, Zn),
                                                  self.regression, self.k))
            out += weight * (s / len(fold_models))
        return out

    def _stack_inputs(self, Xn: Any) -> Any:
        import pandas as pd
        if not self.stack_inputs:
            return None
        if self.regression:
            fwd = np.log if self.log_target else (lambda p: p)
        else:
            fwd = lambda p: np.log(np.clip(p, 1e-6, 1.0))
        parts = [fwd(self._bag(name, bag, Xn, None)) for name, bag in self.stack_inputs]
        return pd.DataFrame(np.hstack(parts), columns=self.stack_columns, index=Xn.index)

    # -- prediction --------------------------------------------------------------------------------------
    def predict(self, Xn: Any) -> np.ndarray:
        if self.icl_only:
            return self._icl(Xn)
        Zn = self._stack_inputs(Xn) if any(name in self.stacked for name in self.weights) else None
        final = np.zeros((len(Xn), self.k))
        for learner, w in self.weights.items():
            parts = []
            for kind, obj in self.members[learner]:
                if kind == "fm":
                    parts.append(self._fm(learner, Xn))
                elif kind == "est":
                    parts.append(self._inv(self.module._pred3(self.fam[learner], obj, self._prep(learner, None, Xn, Zn),
                                                              self.regression, self.k)))
                else:
                    parts.append(self._bag(learner, obj, Xn, Zn))
            final += w * np.mean(parts, axis=0)
        if self.regression:
            if self.snap_step:
                final = np.round(final / self.snap_step) * self.snap_step
            return final
        final = final / final.sum(axis=1, keepdims=True)
        if self.temperature is not None and self.temperature != 1.0:
            final = _apply_temperature(final, self.temperature)
        if self.alpha > 0:
            final = (1 - self.alpha) * final + self.alpha * self._icl(Xn)
        self.__dict__.pop("_fm_cache", None)
        return final

    def _icl(self, Xn: Any) -> np.ndarray:
        """``research_core_v5_5_1._icl_predict(X, y, Xn, ...)`` with the fitted TabICL kept between calls."""
        with _ICL_LOCK:
            return self._icl_locked(Xn)

    def _icl_locked(self, Xn: Any) -> np.ndarray:
        import torch
        torch.set_num_threads(self.threads)
        m = self.__dict__.get("_icl_model")
        if m is None:
            from tabicl import TabICLClassifier
            kv = len(np.unique(self.y)) <= V551.ICL_KV_CLASSES
            m = TabICLClassifier(n_estimators=1, device="cpu", model_path=V551._icl_model_path(),
                                 allow_auto_download=False, random_state=self.seed % (2**31), kv_cache=kv)
            m.fit(self.X, self.y)
            self._icl_model, self._icl_kv = m, kv
        out = np.zeros((len(Xn), self.k))
        cols = [int(c) for c in m.classes_]
        step = V551.ICL_CHUNK if self._icl_kv else len(Xn)
        for i in range(0, len(Xn), max(1, step)):
            out[i:i + step, cols] = m.predict_proba(Xn.iloc[i:i + step])
        return out

    def __getstate__(self) -> dict[str, Any]:  # the fitted TabICL is rebuilt from X, y after loading
        return {k: v for k, v in self.__dict__.items() if k not in ("_icl_model", "_icl_kv", "_fm_cache")}


def fit_retained(*, config: Any, task_type: str, metric_id: str, class_order: Sequence[str],
                 positive_class: str | None, seed: int, threads: int,
                 train_features: Mapping[str, Sequence[Any]], train_targets: Sequence[Any],
                 n_eval_hint: int) -> tuple[RetainedCore | None, RetainedFit, dict]:
    """Fit the frozen core; returns (model, report, training categories). Mirrors ``run_core_v5_5_1`` /
    ``run_core_v5_7``; comments name the frozen step where the code differs."""
    from sklearn.model_selection import KFold, StratifiedKFold, train_test_split

    regression = task_type == "REGRESSION"
    v551 = isinstance(config, V551.CoreV551Config)
    if v551 == regression or not isinstance(config, (V551.CoreV551Config, V57.CoreV57Config)):
        raise ValueError("frozen V5.7 routing: V5.5.1 (or G1) config for classification, V5.7 (or G1) for regression")
    if config.nn_holdout or config.member_temperature:
        raise NotImplementedError("nn_holdout / member_temperature are off in the frozen V5.7 configs")
    M = V551 if v551 else V57
    build_estimator, _fit3, _pred3, _plumb, _reserve = M.build_estimator, M._fit3, M._pred3, M._plumb, M._reserve
    l2_on = v551 and config.l2
    bag_only = v551 and config.bag_only

    t0 = time.perf_counter()
    budget = config.time_budget_seconds * config.soft_budget_factor if config.time_budget_seconds else None
    deadline = t0 + budget if budget else math.inf
    cv_deadline = t0 + budget * (config.l1_fraction if l2_on else config.cv_fraction) if budget else math.inf
    fit_cap = budget * config.fit_cap_fraction if budget else math.inf
    X, cats = _frame(train_features, None)
    n_eval = int(n_eval_hint)  # frozen: len(X_eval)
    if regression:
        y = np.asarray(train_targets, dtype=float)
    else:
        index = {c: i for i, c in enumerate(class_order)}
        y = np.asarray([index[str(v)] for v in train_targets], dtype=int)
    n, k = len(y), (1 if regression else len(class_order))
    metric = _Metric(metric_id, class_order, positive_class)
    cv_folds, cv_max_rows = config.cv_folds, config.cv_max_rows
    if config.deep_bag and n <= M.SMALL_ROWS:
        cv_folds = M.DEEP_BAG_FOLDS
    if config.focus and n > M.FOCUS_ROWS:
        cv_folds, cv_max_rows = M.FOCUS_FOLDS, max(cv_max_rows, config.focus_cv_max_rows)
    use_cv = n <= cv_max_rows
    notes: list[str] = []
    y_fit, log_target = y, False
    inv = lambda p: p
    if config.log_target and regression and y.min() > 0:
        from scipy.stats import skew
        if skew(y) > 1.0:
            y_fit, inv, log_target = np.log(y), np.exp, True
            notes.append("log_target applied")
    multiclass_focus = config.multiclass_focus and not regression and k >= 3
    learners = tuple(l for l in config.learners if not (multiclass_focus and l in M.MULTICLASS_DROP))
    specs: dict[str, tuple[str, dict, bool]] = {l: (l, {}, config.surrogate_loss) for l in learners}
    extras: list[dict] = []
    if config.surrogate_candidates and regression and metric_id == "mae":
        extras = [{"name": f"{f}~l2", "family": f, "params": {}, "surrogate": True}
                  for f in M.SURROGATE_FAMILIES if f in learners]
    if config.knn:
        per_fold = n * (cv_folds - 1) / cv_folds * (n / cv_folds + n_eval) * max(1, X.shape[1])
        if per_fold <= M.KNN_MAX_WORK:
            extras += list(M.KNN_ITEMS)
        else:
            notes.append("knn skipped: neighbour search too large")
    if config.xgboost:
        extras.append(dict(M.XGB_ITEM))
    if v551 and config.lgb_xt:
        extras.append(dict(V551.LGB_XT_ITEM))
    if config.neural and n <= M.NEURAL_MAX_ROWS:
        extras.append(dict(M.NEURAL_ITEM, params={"style": "tabm", "members": config.neural_members})
                      if config.neural_members else dict(M.NEURAL_ITEM))
    if multiclass_focus and config.neural and n <= M.NEURAL_MAX_ROWS:
        extras.append(dict(M.MLP_WIDE_ITEM))
    portfolio_names = {item["name"] for item in config.portfolio}
    extras += list(config.portfolio)
    if multiclass_focus:
        extras = [i for i in extras if i["family"] not in M.MULTICLASS_DROP]
    for item in extras:
        specs[item["name"]] = (item["family"], dict(item["params"]), item.get("surrogate", config.surrogate_loss))
    fam = {name: _plumb(f) for name, (f, _, _) in specs.items()}

    def make(name: str, s: int, rows: int, iterations: int | None) -> Any:
        family, params, surrogate = specs[name]
        return build_estimator(family, params, task_type, metric_id, k, s, threads, rows, iterations, surrogate)

    stacked: dict[str, bool] = {}
    stack_frames: dict[str, Any] = {}

    def prep(name: str, rows: np.ndarray | None, others: Sequence[np.ndarray]) -> tuple[Any, list]:
        """Frozen ``prep`` for training rows; evaluation frames are prepared later by ``RetainedCore._prep``."""
        if name in stacked:
            import pandas as pd
            base = X if stacked[name] else X.iloc[:, :0]
            Z = stack_frames["train"]
            idx = lambda r: slice(None) if r is None else r
            Xr = pd.concat([base.iloc[idx(rows)], Z.iloc[idx(rows)]], axis=1)
            return Xr, [pd.concat([base.iloc[o], Z.iloc[o]], axis=1) for o in others]
        Xr = X if rows is None else X.iloc[rows]
        parts = [X.iloc[o] for o in others]
        if config.hgb_target_encoding and not config.feature_prep and specs[name][0] == "hist_gradient_boosting":
            return M.target_encode([Xr] + parts, y_fit if rows is None else y_fit[rows], k, regression, seed,
                                   M.HGB_MAX_LEVELS)
        if not config.feature_prep:
            return Xr, parts
        return M.prepare(specs[name][0], Xr, y_fit if rows is None else y_fit[rows], parts, k, regression, seed)

    def split(split_seed: int) -> list:
        if use_cv:
            splitter = (KFold if regression else StratifiedKFold)(cv_folds, shuffle=True,
                                                                  random_state=split_seed % (2**31))
            return list(splitter.split(np.zeros(n), y))
        tr, va = train_test_split(np.arange(n), test_size=0.2, random_state=split_seed % (2**31),
                                  stratify=None if regression else y)
        return [(tr, va)]

    folds = split(seed)
    sel = np.concatenate([va for _, va in folds])
    gpu, external = None, set()
    if getattr(config, "gpu_members", ()):  # G1: the GPU lane works on the same folds while the CPU candidates train
        from .app_gpu_lane import RetainedLane
        from .research_gpu_lane import lane_seconds
        gpu = RetainedLane(config.gpu_members, task_type=task_type, metric_id=metric_id, k=k, seed=seed,
                           estimators=config.gpu_estimators, context_rows=config.gpu_context_rows,
                           max_features=config.gpu_max_features)
        gpu.start(X, y, folds, lane_seconds(t0, budget, config.gpu_share))

    nn_hold = None  # frozen: (hold rows, holdout predictions, eval predictions); here eval predictions come later
    hold_label = "tabm~holdout"
    if v551 and config.icl and not regression and use_cv:
        a, b, c, q = V551.ICL_SECONDS
        rows = 2 * n + n_eval
        projected = a + b * rows * (X.shape[1] + c) + q * n * (n + n_eval)
        cells = (n if k <= V551.ICL_KV_CLASSES else n + n_eval) * X.shape[1]
        if budget and projected > config.icl_share * budget:
            notes.append(f"icl skipped: projected {projected:.0f}s")
        elif cells > V551.ICL_MAX_CELLS:
            notes.append(f"icl skipped: {cells} context cells (memory)")
        else:
            try:
                trh, hold = train_test_split(np.arange(n), test_size=0.2, random_state=(seed + 17) % (2**31), stratify=y)
                start_icl = time.perf_counter()
                icl_stop = t0 + V551.ICL_HARD_FACTOR * config.icl_share * budget if budget else math.inf
                nn_hold = (hold, V551._icl_predict(X.iloc[trh], y[trh], X.iloc[hold], k, seed, threads, icl_stop), None)
                hold_label = "tabicl~holdout"
                notes.append(f"icl: {time.perf_counter() - start_icl:.0f}s (projected {projected:.0f}s)")
            except Exception as exc:
                notes.append(f"icl {type(exc).__name__}: {exc}"[:160])
            if budget:
                l2_abs = t0 + (config.l2_end if l2_on else 1.0) * budget
                share = (config.l1_fraction / config.l2_end) if l2_on else config.cv_fraction
                now = time.perf_counter()
                cv_deadline = max(now + share * max(0.0, l2_abs - now), min(deadline, now + config.l1_min_share * budget))
    phase_start = time.perf_counter()

    def cv_pass(name: str, fold_set: list, stop: float) -> tuple[np.ndarray, list, float, list]:
        """Frozen ``cv_pass``; returns the fold models instead of their evaluation predictions."""
        pred, models, used, slowest = np.zeros((n, k)), [], [], 0.0
        for i, (tr, va) in enumerate(fold_set):
            fs = time.perf_counter()
            cap = min(fit_cap, max(1.0, (stop - fs) / max(1, len(fold_set) - i)))
            est = make(name, seed, len(tr), None)
            X_tr, (X_va,) = prep(name, tr, [va])
            used.append(_fit3(fam[name], est, X_tr, y_fit[tr], seed, True, fs + cap))
            pred[va] = inv(_pred3(fam[name], est, X_va, regression, k))
            models.append((tr, est))
            slowest = max(slowest, time.perf_counter() - fs)
            limit = cv_deadline if stop <= cv_deadline else stop
            if time.perf_counter() > limit and i < len(fold_set) - 1:
                raise TimeoutError("CV phase budget reached")
        return pred, models, slowest, used

    cands: list[V51Candidate] = []
    oof: dict[str, np.ndarray] = {}
    bag: dict[str, Bag] = {}

    def evaluate(cand: V51Candidate, stop: float, fold_set: list | None = None) -> None:
        start = time.perf_counter()
        try:
            pred, models, cand.fold_seconds, used = cv_pass(cand.learner, fold_set or folds, stop)
            oof[cand.learner], bag[cand.learner] = pred, [(1.0, models)]
            cand.score = metric(y[sel], pred[sel])
            its = [u for u in used if u]
            cand.iterations = int(np.median(its) * (1.0 + 1.0 / cv_folds if use_cv else 1.1)) if its else None
            cand.status, cand.cv_repeats = "COMPLETED", 1
        except Exception as exc:
            cand.status, cand.failure = "FAILED", f"{type(exc).__name__}: {exc}"[:300]
        cand.seconds = time.perf_counter() - start

    order = tuple([l for l in CHEAP_FIRST if l in learners] + [l for l in learners if l not in CHEAP_FIRST])
    if config.screen:
        priority = [i for i in extras if config.neural_priority > 0 and i["family"] == "mlp"]
        extras = [i for i in extras if i not in priority]
        if v551:
            screened_extra = lambda i: i["family"] in M.SCREENED_FAMILIES or i.get("screen") or \
                (config.screen_surrogates and i.get("surrogate"))
        else:
            screened_extra = lambda i: i["family"] in M.SCREENED_FAMILIES or (config.screen_surrogates and i.get("surrogate"))
        pool = list(order) + [i["name"] for i in extras if screened_extra(i)]
        extras = [i for i in extras if not screened_extra(i)]
        tr0, va0 = folds[0]
        if len(tr0) > M.SCREEN_MAX_ROWS:
            tr0 = np.sort(np.random.default_rng(seed).choice(tr0, M.SCREEN_MAX_ROWS, replace=False))
        fraction = config.screen_fraction if v551 else M.SCREEN_FRACTION
        screen_end = phase_start + (deadline - phase_start) * fraction if budget else math.inf
        screened: dict[str, float] = {}
        for j, name in enumerate(pool):
            now = time.perf_counter()
            cap = (screen_end - now) / (len(pool) - j)
            if cap < 0.5:
                break
            try:
                est = make(name, seed, len(tr0), None)
                X_tr, (X_va,) = prep(name, tr0, [va0])
                _fit3(fam[name], est, X_tr, y_fit[tr0], seed, True, now + cap)
                screened[name] = metric(y[va0], inv(_pred3(fam[name], est, X_va, regression, k)))
            except Exception as exc:
                notes.append(f"screen {name}: {type(exc).__name__}"[:120])
        ranked = sorted(screened, key=lambda nm: (-screened[nm] if metric.higher else screened[nm], nm))
        for item in priority:
            cand = V51Candidate(learner=item["name"])
            cands.append(cand)
            nn_folds = folds
            if config.neural_folds and use_cv:
                nn_folds = list((KFold if regression else StratifiedKFold)(
                    config.neural_folds, shuffle=True, random_state=(seed + 31) % (2**31)).split(np.zeros(n), y))
            now = time.perf_counter()
            evaluate(cand, now + config.neural_priority * (cv_deadline - now), nn_folds)
        notes.append("screen order: " + ", ".join(ranked))
        for name in ranked + [nm for nm in pool if nm not in screened]:
            cand = V51Candidate(learner=name)
            cands.append(cand)
            now = time.perf_counter()
            stop = now + 0.5 * (cv_deadline - now)
            if name not in screened or stop - now < 0.5 * len(folds):
                cand.failure = "SCREEN_SKIPPED" if name not in screened else "TIME_BUDGET_PROJECTION"
                continue
            evaluate(cand, stop)
    for j, learner in enumerate(order if not config.screen else ()):
        cand = V51Candidate(learner=learner)
        cands.append(cand)
        now = time.perf_counter()
        stop = now + (cv_deadline - now) / (len(order) - j)
        if stop - now < 0.5 * len(folds):
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        evaluate(cand, stop)

    refit_reserve = 1.25 if config.refit and not (bag_only and use_cv) else 0.0
    base_cost = {fam[c.learner]: c.fold_seconds for c in cands if c.status == "COMPLETED"}
    first = sorted((c for c in cands if c.status == "COMPLETED"), key=lambda c: -c.score if metric.higher else c.score)
    top_families = {c.learner for c in first[:3]}
    for item in extras:
        cand = V51Candidate(learner=item["name"])
        cands.append(cand)
        if config.focus and item["name"] in portfolio_names and _plumb(item["family"]) not in top_families:
            cand.failure = "FOCUS_SKIPPED"
            continue
        cost = base_cost.get({"xgboost": "lightgbm"}.get(fam[item["name"]], fam[item["name"]]))
        done = [c for c in cands if c.status == "COMPLETED"]
        stop = min(cv_deadline, deadline - _reserve(done, refit_reserve))
        if fam[item["name"]] == "mlp":
            cost = 0.0 if budget is None or stop - time.perf_counter() >= M.NEURAL_MIN_SHARE * budget else None
        if cost is None or time.perf_counter() + 1.5 * cost * len(folds) > stop:
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        evaluate(cand, stop)

    fm: dict[str, Any] = {}
    if gpu is not None:  # G1: finished GPU members join as completed candidates
        from .app_gpu_lane import FmMember
        clip = 0.5 * y.min() if regression and log_target else None
        for name, (o, _test, secs) in gpu.collect(t0 + config.gpu_share * budget if budget else math.inf).items():
            if clip is not None:  # stacking reads log predictions
                o = np.maximum(o, clip)
            specs[name], fam[name] = (name, {}, False), name
            cand = V51Candidate(learner=name, status="COMPLETED", seconds=secs, cv_repeats=1,
                                final_mode="full_context")
            cand.score = metric(y[sel], o[sel])
            cands.append(cand)
            oof[name], bag[name] = o, []
            fm[name] = FmMember(name, regression=regression, metric_id=metric_id, k=k, seed=seed,
                                estimators=config.gpu_estimators, context_rows=config.gpu_context_rows,
                                max_features=config.gpu_max_features, clip_min=clip)
            external.add(name)
        notes += gpu.notes

    # Second level. Frozen: the evaluation inputs are the level-1 bagged predictions at this moment, so the
    # level-1 bags are snapshotted here (a later CV repetition does not change them).
    stack_inputs: list[tuple[str, Bag]] = []
    stack_columns: list[str] = []
    done = [c for c in cands if c.status == "COMPLETED"]
    level1 = sorted(done, key=lambda c: -c.score if metric.higher else c.score)[:M.STACK_INPUTS]
    if regression:
        fwd = np.log if log_target else (lambda p: p)
    else:
        fwd = lambda p: np.log(np.clip(p, 1e-6, 1.0))
    if l2_on and use_cv and len(done) >= 2:
        import pandas as pd
        per: dict[str, int] = {}
        level1 = []
        for c in sorted(done, key=lambda c: -c.score if metric.higher else c.score):
            f = specs[c.learner][0]
            if per.get(f, 0) < V551.L2_PER_FAMILY:
                per[f] = per.get(f, 0) + 1
                level1.append(c)
            if len(level1) >= V551.L2_INPUTS:
                break
        stack_columns = [f"__l1_{c.learner}_{j}" for c in level1 for j in range(k)]
        stack_frames["train"] = pd.DataFrame(np.hstack([fwd(oof[c.learner]) for c in level1]), columns=stack_columns,
                                             index=X.index)
        stack_inputs = [(c.learner, list(bag[c.learner])) for c in level1]
        notes.append("l2 inputs: " + ", ".join(c.learner for c in level1))
        l2_stop = t0 + config.l2_end * budget if budget else math.inf
        for j, (name, family, params, with_x) in enumerate(V551.L2_STACKERS):
            if family == "mlp" and (not config.neural or n > M.NEURAL_MAX_ROWS):
                continue
            specs[name], fam[name], stacked[name] = (family, dict(params), False), _plumb(family), with_x
            cand = V51Candidate(learner=name)
            cands.append(cand)
            now = time.perf_counter()
            stop = now + (l2_stop - now) / (len(V551.L2_STACKERS) - j)
            if stop - now < 0.5 * len(folds):
                cand.failure = "TIME_BUDGET_PROJECTION"
                continue
            evaluate(cand, stop)
    elif config.stack and use_cv and len(level1) >= 2:
        import pandas as pd
        stack_columns = [f"__stack_{c.learner}_{j}" for c in level1 for j in range(k)]
        stack_frames["train"] = pd.DataFrame(np.hstack([fwd(oof[c.learner]) for c in level1]), columns=stack_columns,
                                             index=X.index)
        stack_inputs = [(c.learner, list(bag[c.learner])) for c in level1]
        for name, family, with_x in (("stack~lightgbm", "lightgbm", True), ("stack~linear", "linear", False)):
            if family == "lightgbm" and n < config.stack_lightgbm_min_rows:
                continue
            specs[name], fam[name], stacked[name] = (family, {}, False), family, with_x
            cand = V51Candidate(learner=name)
            cands.append(cand)
            cost = base_cost.get(family)
            stop = deadline - _reserve(done, refit_reserve)
            if cost is None or time.perf_counter() + 1.5 * cost * len(folds) > stop:
                cand.failure = "TIME_BUDGET_PROJECTION"
                continue
            evaluate(cand, stop)

    done = [c for c in cands if c.status == "COMPLETED"]
    rank = {c.learner: i for i, c in enumerate(cands)}
    repeats = config.small_data_cv_repeats if n <= M.SMALL_ROWS else 2
    if config.repeat_cv and use_cv and done:
        for r in range(2, repeats + 1):
            folds_r = split(seed + 7919 * (r - 1))
            for cand in sorted(done, key=lambda c: (-c.score if metric.higher else c.score, rank[c.learner])):
                if cand.cv_repeats != r - 1 or cand.learner in stacked or cand.learner in external or \
                        (config.neural_folds and fam[cand.learner] == "mlp"):
                    continue
                stop = deadline - _reserve(done, refit_reserve)
                if time.perf_counter() + cand.fold_seconds * len(folds_r) > stop:
                    continue
                try:
                    start = time.perf_counter()
                    pred_r, models_r, _, _ = cv_pass(cand.learner, folds_r, stop)
                    w = 1.0 / r
                    oof[cand.learner] = (1 - w) * oof[cand.learner] + w * pred_r
                    bag[cand.learner] = [(pw * (1 - w), m) for pw, m in bag[cand.learner]] + [(w, models_r)]
                    cand.score = metric(y[sel], oof[cand.learner][sel])
                    cand.cv_repeats = r
                    cand.seconds += time.perf_counter() - start
                except Exception as exc:
                    notes.append(f"repeat_cv {cand.learner}: {type(exc).__name__}"[:120])

    common = dict(module_name=M.__name__, config=config, X=X, y=y, y_fit=y_fit, log_target=log_target, regression=regression,
                  k=k, seed=seed, threads=threads, specs=specs, fam=fam, stacked=stacked, stack_inputs=stack_inputs,
                  stack_columns=stack_columns, snap_step=None, temperature=None, alpha=0.0, members={}, weights={},
                  fm=fm)
    identity = M.CORE_V5_5_1_IDENTITY if v551 else M.CORE_V5_7_IDENTITY
    if gpu is not None:
        from . import research_core_g1_classification as G1C, research_core_g1_regression as G1R
        identity = G1C.CORE_G1_CLASSIFICATION_IDENTITY if v551 else G1R.CORE_G1_REGRESSION_IDENTITY
    report = lambda **kw: RetainedFit(core_identity=identity, config=asdict(config), seed=seed,
                                      selection_scheme="cv" if use_cv else "holdout", candidates=cands,
                                      wall_seconds=time.perf_counter() - t0, notes=notes, **kw)
    if v551 and not done and nn_hold is not None:  # R1: TabICL alone rather than a failed run
        notes.append(f"no completed candidate: {hold_label} alone")
        hold, nn_h, _ = nn_hold
        model = RetainedCore(**common, icl_only=True)
        return model, report(ensemble_weights={hold_label: 1.0}, ensemble_selection_score=metric(y[hold], nn_h),
                             temperature=None, best_single=hold_label, oof_rows=hold.tolist(),
                             oof_predictions=np.asarray(nn_h).tolist(), status="FITTED"), cats
    if not done:
        notes.append("no completed candidate")
        return None, report(ensemble_weights={}, ensemble_selection_score=None, temperature=None,
                            best_single=None, status="FAILED"), cats
    oos = {c.learner: oof[c.learner][sel] for c in done}
    best = sorted(done, key=lambda c: (-c.score if metric.higher else c.score, rank[c.learner]))[0]
    if len(done) > 1:
        weights, ens = _caruana(oos, y[sel], metric, config.ensemble_rounds)
    else:
        weights, ens = {best.learner: 1.0}, best.score
    by = {c.learner: c for c in cands}
    members: dict[str, list[tuple[str, Any]]] = {}
    for learner, w in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0])):
        cand = by[learner]
        if learner in external:  # G1: test predictions already use every training row as context
            members[learner] = [("fm", None)]
            continue
        refit_cost = cand.fold_seconds * (1.25 if use_cv else 1.3)
        refit_allowed = config.refit and not (config.neural_bag_only and fam[learner] == "mlp")
        if v551:
            refit_allowed = refit_allowed and not (bag_only and use_cv) and not (l2_on and learner in stacked)
        if refit_allowed and time.perf_counter() + refit_cost <= deadline:
            try:
                est = make(learner, seed, n, cand.iterations)
                X_all, _ = prep(learner, None, [])
                _fit3(fam[learner], est, X_all, y_fit, seed, False, max(deadline, time.perf_counter() + refit_cost))
                members[learner] = [("est", est)]
                cand.final_mode, cand.seeds = "refit", 1
                continue
            except Exception as exc:
                cand.failure = f"refit {type(exc).__name__}: {exc}"[:300]
        members[learner] = [("bag", bag[learner])]
        cand.final_mode = "bag" if use_cv else "holdout_model"
    for s in range(1, config.extra_seeds + 1):
        for learner, _ in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0])):
            cand = by[learner]
            refit_cost = cand.fold_seconds * (1.25 if use_cv else 1.3)
            if cand.final_mode != "refit" or time.perf_counter() + refit_cost > deadline:
                continue
            try:
                est = make(learner, seed + 104729 * s, n, cand.iterations)
                X_all, _ = prep(learner, None, [])
                _fit3(fam[learner], est, X_all, y_fit, seed + 104729 * s, False, deadline)
                members[learner].append(("est", est))
                cand.seeds += 1
            except Exception as exc:
                notes.append(f"extra seed {learner}: {type(exc).__name__}"[:120])
    if config.deep_bag and use_cv:
        for learner in weights:
            if by[learner].final_mode == "refit":
                members[learner].append(("bag", bag[learner]))
    for learner in members:  # the XGBoost wall-cap callback is a closure; it is not needed after fitting
        for kind, obj in members[learner]:
            for est in ([obj] if kind == "est" else [] if kind == "fm" else [e for _, ms in obj for _, e in ms]):
                if est.__class__.__name__.startswith("XGB"):
                    est.set_params(callbacks=None)
    for _, b in stack_inputs:
        for _, ms in b:
            for _, est in ms:
                if est.__class__.__name__.startswith("XGB"):
                    est.set_params(callbacks=None)

    oof_ens = sum(w * oos[nm] for nm, w in weights.items())
    temperature, snap_step, alpha = None, None, 0.0
    member_weights = dict(weights)  # the TabICL blend below is applied after the members, in predict()
    if regression and getattr(config, "snap_lattice", False) and metric_id == "mae":
        step = V57._lattice_step(y)
        if step:
            snap = lambda v: np.round(v / step) * step
            raw_mae, snap_mae = float(np.mean(np.abs(oof_ens[:, 0] - y[sel]))), float(np.mean(np.abs(snap(oof_ens[:, 0]) - y[sel])))
            notes.append(f"snap_lattice step {step:g}: oof mae {raw_mae:.6g} -> {snap_mae:.6g}")
            if snap_mae < raw_mae:
                snap_step = step
                oof_ens = snap(oof_ens)
    if not regression:
        oof_ens = oof_ens / oof_ens.sum(axis=1, keepdims=True)
        if config.calibrate and metric_id == "log_loss":
            temperature = _temperature(oof_ens, y[sel])
            if temperature != 1.0:
                oof_ens = _apply_temperature(oof_ens, temperature)
        if nn_hold is not None:
            hold, nn_h, _ = nn_hold
            ens_h = sum(w * oof[nm][hold] for nm, w in weights.items())
            ens_h = ens_h / ens_h.sum(axis=1, keepdims=True)
            if temperature is not None and temperature != 1.0:
                ens_h = _apply_temperature(ens_h, temperature)
            grid = [a / 20 for a in range(21)]
            scores = [metric(y[hold], (1 - a) * ens_h + a * nn_h) for a in grid]
            alpha = grid[int(np.argmax(scores) if metric.higher else np.argmin(scores))]
            notes.append(f"{hold_label} alpha {alpha:.2f}")
            if alpha > 0:
                weights = {**{nm: w * (1 - alpha) for nm, w in weights.items()}, hold_label: alpha}
    common.update(snap_step=snap_step, temperature=temperature, alpha=alpha, members=members, weights=member_weights)
    model = RetainedCore(**common, icl_only=False)
    return model, report(ensemble_weights=weights, ensemble_selection_score=ens, temperature=temperature,
                         best_single=best.learner, oof_rows=sel.tolist(), oof_predictions=oof_ens.tolist(),
                         status="FITTED"), cats
