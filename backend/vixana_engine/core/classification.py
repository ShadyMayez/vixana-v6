"""The classification run: ``research_core_g1_classification.run_core_g1_classification`` verbatim (Core V5.5.1's
run plus the GPU lane). With ``gpu_members=()`` the lane is off and the run is ``research_core_v5_5_1``'s
``run_core_v5_5_1`` (the CPU arm's classification core): the two differ only in the lane lines and the
``core_identity`` constant (plus the lane fields that ``asdict(config)`` records); ``compat`` maps both back for
the CPU arm. Renamed names only:
``run_core_g1_classification`` -> ``run_classification``, ``CoreG1ClassificationConfig`` ->
``ClassificationConfig``, ``CoreV551Result`` -> ``CoreResult``, ``V51Candidate`` -> ``Candidate``.

- The lane starts on the core's own folds right after they are drawn and runs in its own process while the CPU
  candidates train. Its finished members are collected before stacking (waiting at most until ``gpu_share`` of
  the budget) and join the run as completed candidates: stacking / level-2 inputs, ensemble selection and
  member temperature treat them like CPU candidates. They are never refitted or re-cross-validated; their test
  predictions use all training rows as context.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import math
import resource
import time
from dataclasses import asdict
from typing import Any, Mapping, Sequence

import numpy as np

from ..config import Candidate, ClassificationConfig, CoreResult
from ..encoding import HGB_MAX_LEVELS, _frame, _plumb, prepare, target_encode
from ..ensemble import _apply_temperature, _caruana, _temperature
from ..lanes.gpu import GpuLane, lane_seconds
from .. import enhance, levers
from ..metrics import _Metric
from ..models.estimators import _fit3, _pred3, build_estimator
from ..models.icl import ICL_HARD_FACTOR, ICL_KV_CLASSES, ICL_MAX_CELLS, ICL_SECONDS, _icl_predict
from .common import (
    CHEAP_FIRST, CORE_G1_CLASSIFICATION_IDENTITY, DEEP_BAG_FOLDS, EXECUTION_CLASS, FOCUS_FOLDS, FOCUS_ROWS,
    KNN_ITEMS, KNN_MAX_WORK, L2_INPUTS, L2_PER_FAMILY, L2_STACKERS, LGB_XT_ITEM, MLP_WIDE_ITEM, MULTICLASS_DROP,
    NEURAL_ITEM, NEURAL_MAX_ROWS, NEURAL_MIN_SHARE, NN_HOLDOUT_PARAMS, SCREENED_FAMILIES, SCREEN_MAX_ROWS,
    SMALL_ROWS, STACK_INPUTS, SURROGATE_FAMILIES, XGB_ITEM, _reserve,
)


def run_classification(*, config: ClassificationConfig, task_type: str, metric_id: str,
                                class_order: Sequence[str], positive_class: str | None, seed: int, threads: int,
                                train_features: Mapping[str, Sequence[Any]], train_targets: Sequence[Any],
                                train_row_ids: Sequence[str], eval_features: Mapping[str, Sequence[Any]],
                                eval_row_ids: Sequence[str], fit_state: dict | None = None,
                            receipt: Any = None) -> CoreResult:
    from sklearn.model_selection import KFold, StratifiedKFold, train_test_split
    if fit_state is not None:  # P2 fit state (never read by this run)
        fit_state.update(passes={}, bag_log={}, member_log={}, nn_hold=None, stack=None, alpha=None, snap_step=None)

    from ..policy.plan import choose_p1b, choose_p2, member_allowed, shape_from_features
    from ..receipts import NullReceipt
    rc = receipt or NullReceipt()  # V6 receipt (spec §5.1): records phases; never changes a prediction
    # V6 P1b (spec §3.1): split and icl from the plan, before any deadline. Policy off: config unchanged.
    _p1b = lambda c: {"icl": getattr(c, "icl", None) if task_type != "REGRESSION" else None,  # noqa: E731
                      "split": list((c.screen_fraction, c.l1_fraction, c.l2_end)),
                      "members": list(c.member_plan) if c.member_plan else None, "drop_priority": c.drop_priority}
    _frozen_p1b = _p1b(config)
    config = choose_p1b(config, shape_from_features(train_features, train_targets, class_order, task_type),
                        config.policy_mode)
    rc.merge("plan_frozen", {**_frozen_p1b, "members": None, "drop_priority": False})
    rc.merge("plan_chosen", _p1b(config))
    t0 = time.perf_counter()
    budget = config.time_budget_seconds * config.soft_budget_factor if config.time_budget_seconds else None
    deadline = t0 + budget if budget else math.inf
    cv_deadline = t0 + budget * (config.l1_fraction if config.l2 else config.cv_fraction) if budget else math.inf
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
    cv_folds, cv_max_rows = config.cv_folds, config.cv_max_rows
    if config.deep_bag and n <= SMALL_ROWS:
        cv_folds = DEEP_BAG_FOLDS
    if config.focus and n > FOCUS_ROWS:
        cv_folds, cv_max_rows = FOCUS_FOLDS, max(cv_max_rows, config.focus_cv_max_rows)
    use_cv = n <= cv_max_rows
    notes: list[str] = []
    y_fit, inv = y, (lambda p: p)
    if config.log_target and regression and y.min() > 0:
        from scipy.stats import skew
        if skew(y) > 1.0:
            y_fit, inv = np.log(y), np.exp
            notes.append("log_target applied")
    multiclass_focus = config.multiclass_focus and not regression and k >= 3
    learners = tuple(l for l in config.learners if not (multiclass_focus and l in MULTICLASS_DROP))
    specs: dict[str, tuple[str, dict, bool]] = {l: (l, {}, config.surrogate_loss) for l in learners}
    extras: list[dict] = []
    if config.surrogate_candidates and regression and metric_id == "mae":
        extras = [{"name": f"{f}~l2", "family": f, "params": {}, "surrogate": True}
                  for f in SURROGATE_FAMILIES if f in learners]
    if config.knn:
        per_fold = n * (cv_folds - 1) / cv_folds * (n / cv_folds + len(X_eval)) * max(1, X.shape[1])
        if per_fold <= KNN_MAX_WORK:
            extras += list(KNN_ITEMS)
        else:
            notes.append("knn skipped: neighbour search too large")
    if config.xgboost:
        extras.append(dict(XGB_ITEM))
    if config.neural and n <= NEURAL_MAX_ROWS:
        extras.append(dict(NEURAL_ITEM, params={"style": "tabm", "members": config.neural_members})
                      if config.neural_members else dict(NEURAL_ITEM))
    if config.lgb_xt:
        extras.append(dict(LGB_XT_ITEM))
    if multiclass_focus and config.neural and n <= NEURAL_MAX_ROWS:
        extras.append(dict(MLP_WIDE_ITEM))
    portfolio_names = {item["name"] for item in config.portfolio}
    extras += list(config.portfolio)
    if multiclass_focus:
        extras = [i for i in extras if i["family"] not in MULTICLASS_DROP]
    if config.mlp_scaled_batch:  # queued network fix (levers.py): batch from the row count
        extras = [dict(i, params={**i["params"], "scaled_batch": True})
                  if i["family"] == "mlp" and "batch" not in i["params"] else i for i in extras]
    prep_names: set[str] = set()
    if config.prep_members and n >= config.prep_min_rows:  # A2: prep feature member
        extras.append({"name": "lightgbm~prep", "family": "lightgbm", "params": {}})
        prep_names.add("lightgbm~prep")
    rsfc_names: set[str] = set()
    rsfc_notes: dict[str, str] = {}
    if config.rsfc_members and X.shape[1] >= 2:  # A2b: RSFC feature member
        extras.append({"name": "lightgbm~rsfc", "family": "lightgbm", "params": {}})
        rsfc_names.add("lightgbm~rsfc")
    enh_items = enhance.member_items(config, n, X.shape[1], notes)  # V6.0 enhancements; all off: []
    extras += enh_items
    views = {i["name"]: i["view"] for i in enh_items if "view" in i}
    view_notes: dict[str, str] = {}
    dl = enhance.data_layer(config, k, regression, seed, threads)  # V6.0 data layer; all off: None
    for item in extras:
        specs[item["name"]] = (item["family"], dict(item["params"]), item.get("surrogate", config.surrogate_loss))
    fam = {name: _plumb(f) for name, (f, _, _) in specs.items()}

    def make(name: str, s: int, rows: int, iterations: int | None) -> Any:
        family, params, surrogate = specs[name]
        return build_estimator(family, params, task_type, metric_id, k, s, threads, rows, iterations, surrogate)

    stacked: dict[str, bool] = {}  # stack candidate -> uses original features too
    stack_frames: dict[str, Any] = {}

    def prep(name: str, rows: np.ndarray | None, others: Sequence[Any]) -> tuple[Any, list]:
        """Training frame for ``rows`` (all rows if None) and the matching frames for ``others``."""
        if name in stacked:
            import pandas as pd
            base, base_eval = (X, X_eval) if stacked[name] else (X.iloc[:, :0], X_eval.iloc[:, :0])
            Z, Z_eval = stack_frames["train"], stack_frames["eval"]
            idx = lambda r: slice(None) if r is None else r
            Xr = pd.concat([base.iloc[idx(rows)], Z.iloc[idx(rows)]], axis=1)
            parts = [pd.concat([base.iloc[o], Z.iloc[o]], axis=1) if isinstance(o, np.ndarray)
                     else pd.concat([base_eval, Z_eval], axis=1) for o in others]
            return Xr, parts
        Xr = X if rows is None else X.iloc[rows]
        parts = [X.iloc[o] if isinstance(o, np.ndarray) else o for o in others]
        if dl is not None:  # V6.0 data layer: decisions fitted on these rows only
            Xr, parts = dl(rows, y_fit if rows is None else y_fit[rows], Xr, parts)
        if name in views:  # V6.0 view members: features fitted on these rows only
            Xa, pa, view_notes[name] = enhance.apply_view(views[name], Xr, y_fit if rows is None else y_fit[rows],
                                                          parts, k, regression, seed)
            return Xa, pa
        if name in prep_names:  # A2: features fitted on these rows only
            return levers.augment(Xr, y_fit if rows is None else y_fit[rows], parts, k, regression, seed)
        if name in rsfc_names:  # A2b: RSFC features fitted on these rows only
            Xa, pa, note = levers.rsfc(Xr, y_fit if rows is None else y_fit[rows], parts, k, regression, seed)
            rsfc_notes[name] = note  # the last fit's note: at refit or the last CV fold, its last frame is the test frame
            return Xa, pa
        if config.hgb_target_encoding and not config.feature_prep and specs[name][0] == "hist_gradient_boosting":
            return target_encode([Xr] + parts, y_fit if rows is None else y_fit[rows], k, regression, seed,
                                 HGB_MAX_LEVELS)
        if not config.feature_prep:
            return Xr, parts
        return prepare(specs[name][0], Xr, y_fit if rows is None else y_fit[rows], parts, k, regression, seed)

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
    if config.gpu_members:  # G1: the GPU lane works on the same folds while the CPU candidates train
        gpu = GpuLane(config.gpu_members, task_type=task_type, metric_id=metric_id, k=k, seed=seed,
                      estimators=config.gpu_estimators, context_rows=config.gpu_context_rows,
                      max_features=config.gpu_max_features,
                      # V6 lane backstops (spec §4); all off at their defaults, as in the frozen arms
                      watchdog_coef=config.lane_watchdog_coef, cap_mb=config.cap_mb, status=config.lane_status)
        gpu.start(X, y, X_eval, folds, lane_seconds(t0, budget, config.gpu_share))

    # max4: one TabM-style network (Gorishniy et al. 2025; RealMLP preprocessing) trained once on 80% of the
    # rows. It is not cross-validated; its single blend weight is fitted on the 20% it never saw.
    rc.phase("icl_holdout")
    nn_hold = None
    if config.nn_holdout and not regression and k >= 3 and n <= NEURAL_MAX_ROWS and use_cv:
        try:
            trh, hold = train_test_split(np.arange(n), test_size=0.2, random_state=(seed + 17) % (2**31), stratify=y)
            est = build_estimator("mlp", NN_HOLDOUT_PARAMS, task_type, metric_id, k, seed, threads, len(trh), None, False)
            stop_nn = time.perf_counter() + config.nn_share * budget if budget else math.inf
            epochs = _fit3("mlp", est, X.iloc[trh], y_fit[trh], seed, True, stop_nn)
            nn_hold = (hold, _pred3("mlp", est, X.iloc[hold], regression, k), _pred3("mlp", est, X_eval, regression, k))
            if fit_state is not None:  # P2 fit state
                fit_state["nn_hold"] = ("mlp", est)
            notes.append(f"nn_holdout: {epochs} epochs, {time.perf_counter() - t0:.0f}s")
        except Exception as exc:
            notes.append(f"nn_holdout {type(exc).__name__}"[:120])
        if budget:  # the CV phase is a share of what is left after the network
            cv_deadline = time.perf_counter() + config.cv_fraction * (deadline - time.perf_counter())
    hold_label = "tabm~holdout"
    if config.icl and not regression and use_cv and nn_hold is None:
        a, b, c, q = ICL_SECONDS
        rows = 2 * n + len(X_eval)
        projected = a + b * rows * (X.shape[1] + c) + q * n * (n + len(X_eval))
        cells = (n if k <= ICL_KV_CLASSES else n + len(X_eval)) * X.shape[1]
        if budget and projected > config.icl_share * budget:
            notes.append(f"icl skipped: projected {projected:.0f}s")
        elif cells > ICL_MAX_CELLS:
            notes.append(f"icl skipped: {cells} context cells (memory)")
        else:
            try:
                trh, hold = train_test_split(np.arange(n), test_size=0.2, random_state=(seed + 17) % (2**31), stratify=y)
                start_icl = time.perf_counter()
                icl_stop = t0 + ICL_HARD_FACTOR * config.icl_share * budget if budget else math.inf
                nn_hold = (hold, _icl_predict(X.iloc[trh], y[trh], X.iloc[hold], k, seed, threads, icl_stop),
                           _icl_predict(X, y, X_eval, k, seed, threads, icl_stop))
                if fit_state is not None:  # P2 fit state
                    fit_state["nn_hold"] = ("icl", None)
                hold_label = "tabicl~holdout"
                notes.append(f"icl: {time.perf_counter() - start_icl:.0f}s (projected {projected:.0f}s)")
            except Exception as exc:
                notes.append(f"icl {type(exc).__name__}: {exc}"[:160])
            if budget:  # level 1 keeps its share of what is left before the level-2 deadline
                l2_abs = t0 + (config.l2_end if config.l2 else 1.0) * budget
                share = (config.l1_fraction / config.l2_end) if config.l2 else config.cv_fraction
                now = time.perf_counter()
                cv_deadline = max(now + share * max(0.0, l2_abs - now), min(deadline, now + config.l1_min_share * budget))
    phase_start = time.perf_counter()

    lead: dict[str, Any] = {"oof": None, "score": None}  # P3a: best completed level-1 candidate so far

    def cv_pass(name: str, fold_set: list, stop: float) -> tuple[np.ndarray, np.ndarray, float, list]:
        """One CV pass; per-fold wall cap shares ``stop`` over the remaining folds. Original target scale."""
        pred, test_sum, used, slowest = np.zeros((n, k)), np.zeros((len(X_eval), k)), [], 0.0
        if fit_state is not None:  # P2 fit state
            models = []
        for i, (tr, va) in enumerate(fold_set):
            fs = time.perf_counter()
            cap = min(fit_cap, max(1.0, (stop - fs) / max(1, len(fold_set) - i)))
            est = make(name, seed, len(tr), None)
            X_tr, (X_va, X_te) = prep(name, tr, [va, X_eval])
            used.append(_fit3(fam[name], est, X_tr, y_fit[tr], seed, True, fs + cap))
            if fit_state is not None:  # P2 fit state
                models.append((tr, va, est))
            pred[va] = inv(_pred3(fam[name], est, X_va, regression, k))
            test_sum += inv(_pred3(fam[name], est, X_te, regression, k))
            slowest = max(slowest, time.perf_counter() - fs)
            if config.early_stop_tol > 0 and n >= config.early_stop_min_rows and lead["oof"] is not None \
                    and fold_set is folds and name not in stacked \
                    and i + 1 >= levers.EARLY_MIN_FOLDS and i < len(fold_set) - 1:
                done_rows = np.concatenate([v for _, v in fold_set[:i + 1]])
                part, ref = metric(y[done_rows], pred[done_rows]), metric(y[done_rows], lead["oof"][done_rows])
                if levers.trails(metric, part, ref, config.early_stop_tol):
                    raise levers.EarlyStopped(f"after {i + 1} folds: {part:.5g} vs best {ref:.5g}")
            limit = cv_deadline if stop <= cv_deadline else stop
            if time.perf_counter() > limit and i < len(fold_set) - 1:
                raise TimeoutError("CV phase budget reached")
        if fit_state is not None:  # P2 fit state
            fit_state["passes"][name] = models
        return pred, test_sum / len(fold_set), slowest, used

    cands: list[Candidate] = []
    oof: dict[str, np.ndarray] = {}
    bag: dict[str, np.ndarray] = {}

    def evaluate(cand: Candidate, stop: float, fold_set: list | None = None) -> None:
        start = time.perf_counter()
        try:
            pred, test, cand.fold_seconds, used = cv_pass(cand.learner, fold_set or folds, stop)
            oof[cand.learner], bag[cand.learner] = pred, test
            if fit_state is not None:  # P2 fit state
                fit_state["bag_log"][cand.learner] = [("pass", fit_state["passes"][cand.learner])]
            cand.score = metric(y[sel], pred[sel])
            its = [u for u in used if u]
            cand.iterations = int(np.median(its) * (1.0 + 1.0 / cv_folds if use_cv else 1.1)) if its else None
            cand.status, cand.cv_repeats = "COMPLETED", 1
            if cand.learner not in stacked and (lead["score"] is None or metric.better(cand.score, lead["score"])):
                lead["oof"], lead["score"] = pred, cand.score
                rc.best(cand.score)
        except Exception as exc:
            cand.status, cand.failure = "FAILED", f"{type(exc).__name__}: {exc}"[:300]
        cand.seconds = time.perf_counter() - start

    # First pass: one default per family, cheap first, fair share of the CV phase (V5.1 E1').
    order = tuple([l for l in CHEAP_FIRST if l in learners] + [l for l in learners if l not in CHEAP_FIRST])
    if config.screen:
        rc.phase("screen")
        # T2: one capped fit per candidate on fold 0 (≤ 10,000 training rows), then full CV best-first.
        priority = [i for i in extras if config.neural_priority > 0 and i["family"] == "mlp"]
        extras = [i for i in extras if i not in priority]
        for item in [i for i in priority if config.drop_priority  # V6: the plan drops the priority network
                     or not member_allowed(i["name"], i["family"], config.member_plan)]:
            cands.append(Candidate(learner=item["name"], failure="PLAN_SKIPPED"))
            priority.remove(item)
        screened_extra = lambda i: i["family"] in SCREENED_FAMILIES or i.get("screen") or \
            (config.screen_surrogates and i.get("surrogate"))
        pool = list(order) + [i["name"] for i in extras if screened_extra(i)]
        for nm in [nm for nm in pool if not member_allowed(nm, specs[nm][0], config.member_plan)]:  # V6
            cands.append(Candidate(learner=nm, failure="PLAN_SKIPPED"))
            pool.remove(nm)
        extras = [i for i in extras if not screened_extra(i)]
        tr0, va0 = folds[0]
        if len(tr0) > SCREEN_MAX_ROWS:
            tr0 = np.sort(np.random.default_rng(seed).choice(tr0, SCREEN_MAX_ROWS, replace=False))
        screen_end = phase_start + (deadline - phase_start) * config.screen_fraction if budget else math.inf
        sf_on, sf_end = config.sample_first and n > config.sample_first_rows, screen_end  # V6.0 lever 4
        if sf_on and budget:  # stage 1 gets the first half of the screen window, stage 2 the rest
            screen_end = phase_start + 0.5 * (sf_end - phase_start)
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
        if sf_on and screened:  # V6.0 lever 4: FLAML-style second stage on a larger sample of fold 0
            rows2 = enhance.sample_first_rows(tr0, folds[0][0], seed)

            def fit_score(nm: str, stop: float) -> float:
                est = make(nm, seed, len(rows2), None)
                X_tr, (X_va,) = prep(nm, rows2, [va0])
                _fit3(fam[nm], est, X_tr, y_fit[rows2], seed, True, stop)
                return metric(y[va0], inv(_pred3(fam[nm], est, X_va, regression, k)))

            ranked, sf_note = enhance.sample_first(screened, metric.higher, fit_score, sf_end, time.perf_counter)
            notes.append(sf_note)
        ranked = choose_p2(config, ranked, screened, {}, config.policy_mode)  # V6 P2 (off: unchanged)
        rc.set(screen_scores=dict(screened))
        rc.phase("priority_net")
        for item in priority:  # max4: the network gets a reserved share of the CV phase, on its own folds
            cand = Candidate(learner=item["name"])
            cands.append(cand)
            nn_folds = folds
            if config.neural_folds and use_cv:
                nn_folds = list((KFold if regression else StratifiedKFold)(
                    config.neural_folds, shuffle=True, random_state=(seed + 31) % (2**31)).split(np.zeros(n), y))
            now = time.perf_counter()
            evaluate(cand, now + config.neural_priority * (cv_deadline - now), nn_folds)
        notes.append("screen order: " + ", ".join(ranked))
        rc.phase("l1")
        for name in ranked + [nm for nm in pool if nm not in screened]:
            cand = Candidate(learner=name)
            cands.append(cand)
            now = time.perf_counter()
            stop = now + 0.5 * (cv_deadline - now)
            if name not in screened or stop - now < 0.5 * len(folds):
                cand.failure = "SCREEN_SKIPPED" if name not in screened else "TIME_BUDGET_PROJECTION"
                continue
            evaluate(cand, stop)
    if not config.screen:
        rc.phase("l1")
    for j, learner in enumerate(order if not config.screen else ()):
        cand = Candidate(learner=learner)
        cands.append(cand)
        if not member_allowed(learner, specs[learner][0], config.member_plan):  # V6
            cand.failure = "PLAN_SKIPPED"
            continue
        now = time.perf_counter()
        stop = now + (cv_deadline - now) / (len(order) - j)
        if stop - now < 0.5 * len(folds):
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        evaluate(cand, stop)

    # A′ variants, then B portfolio configurations in learned order, within the CV phase, after
    # reserving refit time.
    rc.phase("extras")
    base_cost = {fam[c.learner]: c.fold_seconds for c in cands if c.status == "COMPLETED"}
    first = sorted((c for c in cands if c.status == "COMPLETED"), key=lambda c: -c.score if metric.higher else c.score)
    top_families = {c.learner for c in first[:3]}
    for item in extras:
        cand = Candidate(learner=item["name"])
        cands.append(cand)
        if not member_allowed(item["name"], item["family"], config.member_plan):  # V6
            cand.failure = "PLAN_SKIPPED"
            continue
        if config.focus and item["name"] in portfolio_names and _plumb(item["family"]) not in top_families:
            cand.failure = "FOCUS_SKIPPED"
            continue
        cost = base_cost.get({"xgboost": "lightgbm"}.get(fam[item["name"]], fam[item["name"]]))
        done = [c for c in cands if c.status == "COMPLETED"]
        stop = min(cv_deadline, deadline - _reserve(done, 1.25 if config.refit and not (config.bag_only and use_cv) else 0.0))
        if fam[item["name"]] in enhance.NN_FAMILIES:  # no cost estimate: needs a fixed share of the budget left
            cost = 0.0 if budget is None or stop - time.perf_counter() >= NEURAL_MIN_SHARE * budget else None
        if cost is None or time.perf_counter() + 1.5 * cost * len(folds) > stop:
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        evaluate(cand, stop)

    rc.phase("lane_collect")
    if gpu is not None:  # G1: finished GPU members join as completed candidates
        for name, (o, test, secs) in gpu.collect(t0 + config.gpu_share * budget if budget else math.inf).items():
            if regression and inv is np.exp:  # stacking reads log predictions
                o, test = np.maximum(o, 0.5 * y.min()), np.maximum(test, 0.5 * y.min())
            specs[name], fam[name] = (name, {}, False), name
            cand = Candidate(learner=name, status="COMPLETED", seconds=secs, cv_repeats=1,
                                final_mode="full_context")
            cand.score = metric(y[sel], o[sel])
            cands.append(cand)
            oof[name], bag[name] = o, test
            if fit_state is not None:  # P2 fit state
                fit_state["bag_log"][name] = [("gpu",)]
            external.add(name)
        notes += gpu.notes
        if getattr(gpu, "kill", None) is not None:  # V6: the lane child was killed (watchdog exit 75, kernel -9, MemoryLimit)
            rc.event("lane_kill", exitcode=getattr(gpu, "kill", None))
        if getattr(gpu, "rss_peak", 0):
            rc.set(lane_rss_peak_mb=round(gpu.rss_peak / 2**20, 1))
        if getattr(gpu, "context", None):  # V6: the lane's resolved context, model and halvings (watchdog fit)
            rc.set(lane_context=gpu.context)
        if any("stopped at its deadline" in nt for nt in gpu.notes):
            rc.event("lane_deadline")
    alone = None  # V6 lane_final "alone" (spec §3.1): the best lane member by OOF score, weight 1.0
    if config.lane_final == "alone":
        lane_done = [c for c in cands if c.learner in external and c.status == "COMPLETED"]
        if lane_done:
            alone = sorted(lane_done, key=lambda c: (-c.score if metric.higher else c.score, c.learner))[0]
            notes.append(f"lane alone: {alone.learner}")
        else:
            notes.append("alone_fallback: no lane member completed; the ensemble is used")
            rc.event("alone_fallback")

    notes += [f"{nm} {nt}" for nm, nt in rsfc_notes.items()]  # A2b
    notes += [f"{nm} {nt}" for nm, nt in view_notes.items()]  # V6.0 view members (off: none)
    if dl is not None:  # V6.0 data layer: the last fit's decisions
        notes += dl.notes[-1:]
    # S: second level on out-of-fold predictions of the best first-level candidates (same folds). Test
    # inputs are the first-level bagged test predictions, frozen here.
    rc.phase("l2")
    done = [c for c in cands if c.status == "COMPLETED"]
    level1 = sorted(done, key=lambda c: -c.score if metric.higher else c.score)[:STACK_INPUTS]
    if alone is None and config.l2 and use_cv and len(done) >= 2:
        # V5.4 H1: AutoGluon-style level 2 (features + top level-1 OOF, at most two per family).
        import pandas as pd
        per: dict[str, int] = {}
        level1 = []
        if config.l2_inputs:  # S2: AutoGluon's per-family cap (or all), probabilities
            level1 = levers.l2_inputs(done, {c.learner: specs[c.learner][0] for c in done}, n, config.l2_inputs,
                                      metric.higher)
        for c in sorted(done, key=lambda c: -c.score if metric.higher else c.score) if not config.l2_inputs else ():
            f = specs[c.learner][0]
            if per.get(f, 0) < L2_PER_FAMILY:
                per[f] = per.get(f, 0) + 1
                level1.append(c)
            if len(level1) >= L2_INPUTS:
                break
        if config.l2_inputs and not regression:
            fwd = lambda p: levers.l2_matrix(p, k, regression)
        elif regression:
            fwd = np.log if inv is np.exp else (lambda p: p)
        else:
            fwd = lambda p: np.log(np.clip(p, 1e-6, 1.0))
        width = fwd(oof[level1[0].learner][:1]).shape[1]
        cols = [f"__l1_{c.learner}_{j}" for c in level1 for j in range(width)]
        stack_frames["train"] = pd.DataFrame(np.hstack([fwd(oof[c.learner]) for c in level1]), columns=cols, index=X.index)
        stack_frames["eval"] = pd.DataFrame(np.hstack([fwd(bag[c.learner]) for c in level1]), columns=cols,
                                            index=X_eval.index)
        if fit_state is not None:  # P2 fit state
            fit_state["stack"] = (list(level1), cols)
        notes.append("l2 inputs: " + ", ".join(c.learner for c in level1))
        l2_stop = t0 + config.l2_end * budget if budget else math.inf
        stackers = L2_STACKERS + ((levers.L2_LGBREG,) if config.l2_regularised else ())  # S3
        stackers = stackers + enhance.l2_stackers(config, n)  # V6.0: TabM / CatBoost stackers (off: ())
        for j, (name, family, params, with_x) in enumerate(stackers):
            if family == "mlp" and (not config.neural or n > NEURAL_MAX_ROWS):
                continue
            specs[name], fam[name], stacked[name] = (family, dict(params), False), _plumb(family), with_x
            cand = Candidate(learner=name)
            cands.append(cand)
            now = time.perf_counter()
            stop = now + (l2_stop - now) / (len(stackers) - j)
            if stop - now < 0.5 * len(folds):
                cand.failure = "TIME_BUDGET_PROJECTION"
                continue
            evaluate(cand, stop)
    elif alone is None and config.stack and use_cv and len(level1) >= 2:
        import pandas as pd
        if regression:
            fwd = np.log if inv is np.exp else (lambda p: p)
        else:
            fwd = lambda p: np.log(np.clip(p, 1e-6, 1.0))
        cols = [f"__stack_{c.learner}_{j}" for c in level1 for j in range(k)]
        stack_frames["train"] = pd.DataFrame(np.hstack([fwd(oof[c.learner]) for c in level1]), columns=cols, index=X.index)
        stack_frames["eval"] = pd.DataFrame(np.hstack([fwd(bag[c.learner]) for c in level1]), columns=cols,
                                            index=X_eval.index)
        if fit_state is not None:  # P2 fit state
            fit_state["stack"] = (list(level1), cols)
        for name, family, with_x in (("stack~lightgbm", "lightgbm", True), ("stack~linear", "linear", False)):
            if family == "lightgbm" and n < config.stack_lightgbm_min_rows:
                continue
            specs[name], fam[name], stacked[name] = (family, {}, False), family, with_x
            cand = Candidate(learner=name)
            cands.append(cand)
            cost = base_cost.get(family)
            stop = deadline - _reserve(done, 1.25 if config.refit and not (config.bag_only and use_cv) else 0.0)
            if cost is None or time.perf_counter() + 1.5 * cost * len(folds) > stop:
                cand.failure = "TIME_BUDGET_PROJECTION"
                continue
            evaluate(cand, stop)

    rc.phase("repeat_fill")
    done = [c for c in cands if c.status == "COMPLETED"]
    rank = {c.learner: i for i, c in enumerate(cands)}
    repeats = config.small_data_cv_repeats if n <= SMALL_ROWS else 2
    if config.repeat_cv and use_cv and done:
        for r in range(2, repeats + 1):
            folds_r = split(seed + 7919 * (r - 1))
            for cand in sorted(done, key=lambda c: (-c.score if metric.higher else c.score, rank[c.learner])):
                if cand.cv_repeats != r - 1 or cand.learner in stacked or cand.learner in external or \
                        (config.neural_folds and fam[cand.learner] == "mlp"):
                    continue
                stop = deadline - _reserve(done, 1.25 if config.refit and not (config.bag_only and use_cv) else 0.0)
                if time.perf_counter() + cand.fold_seconds * len(folds_r) > stop:
                    continue
                try:
                    start = time.perf_counter()
                    pred_r, test_r, _, _ = cv_pass(cand.learner, folds_r, stop)
                    w = 1.0 / r
                    oof[cand.learner] = (1 - w) * oof[cand.learner] + w * pred_r
                    bag[cand.learner] = (1 - w) * bag[cand.learner] + w * test_r
                    if fit_state is not None:  # P2 fit state
                        fit_state["bag_log"][cand.learner].append(("repeat", w, fit_state["passes"][cand.learner]))
                    cand.score = metric(y[sel], oof[cand.learner][sel])
                    cand.cv_repeats = r
                    cand.seconds += time.perf_counter() - start
                except Exception as exc:
                    notes.append(f"repeat_cv {cand.learner}: {type(exc).__name__}"[:120])

    if config.fill_budget and use_cv and done and config.time_budget_seconds:  # P1: fill the budget
        fill_stop = min(t0 + config.fill_end * config.time_budget_seconds,
                        deadline - _reserve(done, 1.25 if config.refit and not (config.bag_only and use_cv) else 0.0))
        added = 0
        for r in range(max(c.cv_repeats for c in done) + 1, config.fill_max_repeats + 1):
            progressed = False
            folds_r = split(seed + 7919 * (r - 1))
            for cand in sorted(done, key=lambda c: (-c.score if metric.higher else c.score, rank[c.learner])):
                if cand.cv_repeats != r - 1 or cand.learner in stacked or cand.learner in external or \
                        (config.neural_folds and fam[cand.learner] == "mlp"):
                    continue
                if time.perf_counter() + 1.2 * cand.fold_seconds * len(folds_r) > fill_stop:
                    continue
                try:
                    start = time.perf_counter()
                    pred_r, test_r, _, _ = cv_pass(cand.learner, folds_r, fill_stop)
                    w = 1.0 / r
                    oof[cand.learner] = (1 - w) * oof[cand.learner] + w * pred_r
                    bag[cand.learner] = (1 - w) * bag[cand.learner] + w * test_r
                    cand.score = metric(y[sel], oof[cand.learner][sel])
                    cand.cv_repeats = r
                    cand.seconds += time.perf_counter() - start
                    progressed, added = True, added + 1
                except Exception as exc:
                    notes.append(f"fill {cand.learner}: {type(exc).__name__}"[:120])
            if not progressed:
                break
        notes.append(f"fill: {added} extra CV passes, max repeats {max(c.cv_repeats for c in done)}, "
                     f"{time.perf_counter() - t0:.0f}s of {config.time_budget_seconds:.0f}s")
        deadline = min(deadline, t0 + config.time_budget_seconds)  # refits and seeds end by the raw budget

    if not done and nn_hold is not None:  # R1: TabICL alone rather than a failed run
        notes.append(f"no completed candidate: {hold_label} alone")
        hold, nn_h, nn_te = nn_hold
        if fit_state is not None:  # P2 fit state
            fit_state.update(mode="holdout_alone", X=X, y=y, cats=cats, config=config, task_type=task_type,
                             metric_id=metric_id, k=k, seed=seed, threads=threads, specs=specs, fam=fam,
                             stacked=stacked, stack_train=stack_frames.get("train"), candidates=cands,
                             weights={}, member_t={}, temperature=None, hold_label=hold_label)
        return CoreResult(
            execution_class=EXECUTION_CLASS, core_identity=CORE_G1_CLASSIFICATION_IDENTITY, config=asdict(config), seed=seed,
            selection_scheme="holdout", candidates=cands, ensemble_weights={hold_label: 1.0},
            ensemble_selection_score=metric(y[hold], nn_h), temperature=None, best_single=hold_label,
            eval_row_ids=tuple(eval_row_ids), eval_predictions=np.asarray(nn_te).tolist(),
            wall_seconds=time.perf_counter() - t0,
            peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
            status="PENDING_INDEPENDENT_SCORING", notes=notes,
        )
    if not done:
        return CoreResult(EXECUTION_CLASS, CORE_G1_CLASSIFICATION_IDENTITY, asdict(config), seed, "cv" if use_cv else "holdout",
                              cands, {}, None, None, None, tuple(eval_row_ids), None, time.perf_counter() - t0, 0,
                              "FAILED", notes + ["no completed candidate"])
    rc.phase("select")
    oos = {c.learner: oof[c.learner][sel] for c in done}
    member_t: dict[str, float] = {}
    if config.member_temperature and not regression and metric_id == "log_loss":
        for c in done:  # one temperature per member on its OOF predictions, before ensemble selection
            t = _temperature(oos[c.learner] / oos[c.learner].sum(axis=1, keepdims=True), y[sel])
            if t != 1.0:
                member_t[c.learner] = t
                oos[c.learner] = _apply_temperature(oos[c.learner], t)
    best = sorted(done, key=lambda c: (-c.score if metric.higher else c.score, rank[c.learner]))[0]
    if alone is not None:  # V6: the lane member alone; no ensemble selection
        weights, ens = {alone.learner: 1.0}, alone.score
    elif len(done) > 1 and config.xfit_select_rows and n < config.xfit_select_rows:  # P4
        weights, ens, xnote = levers.xfit_select(oos, y[sel], metric, config.ensemble_rounds, regression, seed)
        notes.append(xnote)
    elif len(done) > 1 and config.best_of_family and n <= config.bof_max_rows:  # V6.0 lever 5 (H2O best of family)
        weights, ens, xnote = enhance.best_of_family(oos, y[sel], metric, config.ensemble_rounds,
                                                     {c.learner: specs[c.learner][0] for c in done}, regression, seed)
        notes.append(xnote)
    elif len(done) > 1 and config.l3_select:  # S4
        weights, ens, xnote = levers.l3_select(oos, y[sel], metric, config.ensemble_rounds,
                                               {c.learner for c in done if c.learner not in stacked}, regression, seed)
        notes.append(xnote)
    elif len(done) > 1:
        weights, ens = _caruana(oos, y[sel], metric, config.ensemble_rounds)
    else:
        weights, ens = {best.learner: 1.0}, best.score
    rc.phase("refit_seeds")
    by = {c.learner: c for c in cands}
    member: dict[str, list[np.ndarray]] = {}
    for learner, w in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0])):
        if learner in external:  # G1: test predictions already use every training row as context
            member[learner] = [bag[learner]]
            if fit_state is not None:  # P2 fit state
                fit_state["member_log"][learner] = [("bag",)]
            continue
        cand = by[learner]
        refit_cost = cand.fold_seconds * (1.25 if use_cv else 1.3)
        if config.refit and not (config.bag_only and use_cv) and not (config.neural_bag_only and fam[learner] == "mlp") \
                and not (config.l2 and learner in stacked) \
                and time.perf_counter() + refit_cost <= deadline:
            try:
                est = make(learner, seed, n, cand.iterations)
                X_all, (X_te,) = prep(learner, None, [X_eval])
                _fit3(fam[learner], est, X_all, y_fit, seed, False, max(deadline, time.perf_counter() + refit_cost))
                member[learner] = [inv(_pred3(fam[learner], est, X_te, regression, k))]
                if fit_state is not None:  # P2 fit state
                    fit_state["member_log"][learner] = [("refit", est)]
                cand.final_mode, cand.seeds = "refit", 1
                continue
            except Exception as exc:
                cand.failure = f"refit {type(exc).__name__}: {exc}"[:300]
        member[learner] = [bag[learner]]
        if fit_state is not None:  # P2 fit state
            fit_state["member_log"][learner] = [("bag",)]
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
                _fit3(fam[learner], est, X_all, y_fit, seed + 104729 * s, False, deadline)
                member[learner].append(inv(_pred3(fam[learner], est, X_te, regression, k)))
                if fit_state is not None:  # P2 fit state
                    fit_state["member_log"][learner].append(("refit", est))
                cand.seeds += 1
            except Exception as exc:
                notes.append(f"extra seed {learner}: {type(exc).__name__}"[:120])
    if config.deep_bag and use_cv:  # D: fold models join the refits in each member's average
        for learner in weights:
            if by[learner].final_mode == "refit":
                member[learner].append(bag[learner])
                if fit_state is not None:  # P2 fit state
                    fit_state["member_log"][learner].append(("bag",))
    notes += [f"{nm} final {nt}" for nm, nt in rsfc_notes.items()]  # A2b: test-frame key overlap after refits
    if fit_state is not None:  # P2 fit state
        fit_state.update(weights=dict(weights), member_t=dict(member_t))
    final = np.zeros((len(X_eval), k))
    for learner, w in weights.items():
        p = np.mean(member[learner], axis=0)
        if learner in member_t:
            p = _apply_temperature(p / p.sum(axis=1, keepdims=True), member_t[learner])
        final += w * p
    rc.phase("calibrate")
    temperature = None
    if not regression:
        final = final / final.sum(axis=1, keepdims=True)
        if config.calibrate and metric_id == "log_loss":  # ensemble temperature on its OOF rows, as in V5.4
            oof_ens = sum(w * oos[nm] for nm, w in weights.items())
            oof_ens = oof_ens / oof_ens.sum(axis=1, keepdims=True)
            temperature = _temperature(oof_ens, y[sel])
            if temperature != 1.0:
                final = _apply_temperature(final, temperature)
        if nn_hold is not None:  # one mixing weight between the calibrated ensemble and the holdout model
            hold, nn_h, nn_te = nn_hold
            ens_h = sum(w * (_apply_temperature(oof[nm][hold] / oof[nm][hold].sum(axis=1, keepdims=True), member_t[nm])
                             if nm in member_t else oof[nm][hold]) for nm, w in weights.items())
            ens_h = ens_h / ens_h.sum(axis=1, keepdims=True)
            if temperature is not None and temperature != 1.0:
                ens_h = _apply_temperature(ens_h, temperature)
            grid = [a / 20 for a in range(21)]
            scores = [metric(y[hold], (1 - a) * ens_h + a * nn_h) for a in grid]
            alpha = grid[int(np.argmax(scores) if metric.higher else np.argmin(scores))]
            if fit_state is not None:  # P2 fit state
                fit_state["alpha"] = alpha
            notes.append(f"{hold_label} alpha {alpha:.2f}")
            if alpha > 0:
                final = (1 - alpha) * final + alpha * nn_te
                weights = {**{nm: w * (1 - alpha) for nm, w in weights.items()}, hold_label: alpha}
    if fit_state is not None:  # P2 fit state
        fit_state.update(mode="ensemble", X=X, y=y, cats=cats, config=config, task_type=task_type,
                         metric_id=metric_id, k=k, seed=seed, threads=threads, specs=specs, fam=fam,
                         stacked=stacked, stack_train=stack_frames.get("train"), candidates=cands,
                         temperature=temperature, hold_label=hold_label)
    return CoreResult(
        execution_class=EXECUTION_CLASS, core_identity=CORE_G1_CLASSIFICATION_IDENTITY, config=asdict(config), seed=seed,
        selection_scheme="cv" if use_cv else "holdout", candidates=cands, ensemble_weights=weights,
        ensemble_selection_score=ens, temperature=temperature, best_single=best.learner,
        eval_row_ids=tuple(eval_row_ids), eval_predictions=final.tolist(), wall_seconds=time.perf_counter() - t0,
        peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
        status="PENDING_INDEPENDENT_SCORING", notes=notes,
    )
