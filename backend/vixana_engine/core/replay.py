"""Predict-time replay of the cores' eval-prediction path (``docs/research/engine_P2_contract.md`` §3).

``run_classification`` / ``run_regression`` record, when given a ``fit_state`` dict, the fitted members and every
decision their eval path took (which fold models made each bagged prediction, repeated-CV weights, level-1 stack
inputs, refits and extra seeds, ensemble weights, member and ensemble temperatures, the holdout blend weight,
the lattice snap). ``replay`` recomputes the eval predictions for new rows with the same statements in the same
order: every statement that computes a prediction is copied from the run (``prep`` is the run's closure,
verbatim). Nothing is refitted except the deterministic per-fold target-encoding tables inside ``prep``, which
depend on the training rows only. Wall-clock decisions are not replayed: the fitted ensemble is fixed.
RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from ..encoding import HGB_MAX_LEVELS, _frame, prepare, target_encode
from ..ensemble import _apply_temperature
from ..models.estimators import _pred3
from ..models.icl import _icl_predict


def needed_members(state: dict) -> list[str]:
    """Members whose bagged eval predictions the ensemble reads: the weighted ones and, when a weighted member is
    a stacker, every level-1 input of the stack."""
    names = list(state["weights"])
    if state["stack"] is not None and any(name in state["stacked"] for name in names):
        level1, _ = state["stack"]
        names = [c.learner for c in level1 if c.learner not in names] + names
    return names


def gpu_labels(state: dict) -> list[str]:
    """GPU lane members among the needed ones (their eval predictions come from ``lanes.gpu.lane_predict``)."""
    return [name for name in needed_members(state) if state["bag_log"][name][0][0] == "gpu"]


def replay(state: dict, eval_features: Mapping[str, Sequence[Any]],
           gpu_tests: Mapping[str, np.ndarray] | None = None) -> list:
    """Eval predictions (the run's ``eval_predictions`` list) for ``eval_features`` (the ``PrepV56`` output for the
    new rows), from the fitted state of one core run. ``gpu_tests``: lane predictions for ``gpu_labels(state)``."""
    gpu_tests = gpu_tests or {}
    X, y, cats, config = state["X"], state["y"], state["cats"], state["config"]
    from ..enhance import replay_guard
    replay_guard(config)  # V6.0 enhancement views are not replayed: refuse rather than predict differently
    task_type, metric_id, k, seed, threads = (state["task_type"], state["metric_id"], state["k"], state["seed"],
                                              state["threads"])
    specs, fam, stacked = state["specs"], state["fam"], state["stacked"]
    regression = task_type == "REGRESSION"
    if state["core_kind"] == "regression" and not regression:
        raise ValueError("the regression core's classification branches are not replayed (the engine never routes "
                         "classification there)")
    X_eval, _ = _frame(eval_features, cats)
    y_fit, inv = y, (lambda p: p)
    if config.log_target and regression and y.min() > 0:
        from scipy.stats import skew
        if skew(y) > 1.0:
            y_fit, inv = np.log(y), np.exp
    stack_frames: dict[str, Any] = {"train": state["stack_train"]}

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
        if config.hgb_target_encoding and not config.feature_prep and specs[name][0] == "hist_gradient_boosting":
            return target_encode([Xr] + parts, y_fit if rows is None else y_fit[rows], k, regression, seed,
                                 HGB_MAX_LEVELS)
        if not config.feature_prep:
            return Xr, parts
        return prepare(specs[name][0], Xr, y_fit if rows is None else y_fit[rows], parts, k, regression, seed)


    def cv_bag(name: str, fold_set: list) -> np.ndarray:
        """The eval half of ``cv_pass``: each fold model predicts the new rows; the mean over folds."""
        test_sum = np.zeros((len(X_eval), k))
        for tr, va, est in fold_set:
            X_tr, (X_va, X_te) = prep(name, tr, [va, X_eval])
            test_sum += inv(_pred3(fam[name], est, X_te, regression, k))
        return test_sum / len(fold_set)

    nn_hold = state["nn_hold"]
    nn_te = None
    if nn_hold is not None:  # the holdout model's eval predictions (TabM-style net or CPU TabICL)
        if nn_hold[0] == "mlp":
            est = nn_hold[1]
            nn_te = _pred3("mlp", est, X_eval, regression, k)
        else:
            icl_stop = math.inf  # the fit run's hard stop is a wall-clock guard; replay has no deadline
            nn_te = _icl_predict(X, y, X_eval, k, seed, threads, icl_stop)
    if state["mode"] == "holdout_alone":  # R1: TabICL alone
        return np.asarray(nn_te).tolist()

    log, by = state["bag_log"], {c.learner: c for c in state["candidates"]}
    needed = needed_members(state)
    oof: dict[str, np.ndarray] = {}
    bag: dict[str, np.ndarray] = {}
    for name in needed:  # level 1 (and lane members): first-pass bags, as evaluate() set them
        if name in stacked:
            continue
        if log[name][0][0] == "gpu":
            test = np.asarray(gpu_tests[name])
            if regression and inv is np.exp:  # stacking reads log predictions
                test = np.maximum(test, 0.5 * y.min())
            bag[name] = test
        else:
            bag[name] = cv_bag(name, log[name][0][1])
    if any(name in stacked for name in needed):  # stack inputs: level-1 bags before repeated CV, as in the run
        import pandas as pd
        level1, cols = state["stack"]
        if regression:
            fwd = np.log if inv is np.exp else (lambda p: p)
        else:
            fwd = lambda p: np.log(np.clip(p, 1e-6, 1.0))
        stack_frames["eval"] = pd.DataFrame(np.hstack([fwd(bag[c.learner]) for c in level1]), columns=cols,
                                            index=X_eval.index)
        for name in needed:
            if name in stacked:
                bag[name] = cv_bag(name, log[name][0][1])
    for name in needed:  # repeated CV: each later pass mixed in with weight 1/r, in pass order
        for _, w, fold_set in log[name][1:]:
            cand = by[name]
            test_r = cv_bag(name, fold_set)
            bag[cand.learner] = (1 - w) * bag[cand.learner] + w * test_r

    member: dict[str, list[np.ndarray]] = {}
    for learner, ops in state["member_log"].items():  # refit / extra seeds / bag / deep-bag, in the run's order
        for op in ops:
            if op[0] == "bag":
                if learner not in member:
                    member[learner] = [bag[learner]]
                else:
                    member[learner].append(bag[learner])
                continue
            est = op[1]
            X_all, (X_te,) = prep(learner, None, [X_eval])
            if learner not in member:
                member[learner] = [inv(_pred3(fam[learner], est, X_te, regression, k))]
            else:
                member[learner].append(inv(_pred3(fam[learner], est, X_te, regression, k)))
    weights, member_t = state["weights"], state["member_t"]
    final = np.zeros((len(X_eval), k))
    for learner, w in weights.items():
        p = np.mean(member[learner], axis=0)
        if learner in member_t:
            p = _apply_temperature(p / p.sum(axis=1, keepdims=True), member_t[learner])
        final += w * p
    if state["core_kind"] == "regression":
        if regression and config.snap_lattice and metric_id == "mae":
            step = state["snap_step"]  # recorded only when the run snapped (out-of-fold MAE improved)
            if step:
                snap = lambda v: np.round(v / step) * step
                final = snap(final)
        return final.tolist()
    temperature = state["temperature"]
    if not regression:
        final = final / final.sum(axis=1, keepdims=True)
        if config.calibrate and metric_id == "log_loss":  # ensemble temperature fitted by the run on its OOF rows
            if temperature != 1.0:
                final = _apply_temperature(final, temperature)
        if nn_hold is not None:  # the run's mixing weight between the calibrated ensemble and the holdout model
            alpha = state["alpha"]
            if alpha > 0:
                final = (1 - alpha) * final + alpha * nn_te
    return final.tolist()
