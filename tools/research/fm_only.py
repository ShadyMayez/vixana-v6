"""RESEARCH_ONLY foundation-model-alone baseline for the paper review (v2_fair_v1, item R15).

Kumo-Tabular as G-final's GPU lane runs it (same preparation, same numeric view, same column cut, same model size,
context cap and estimators, same out-of-memory step-down), but alone: no CPU learners, no stacking, no ensemble
selection, no calibration. It predicts the test rows once with the training rows as context, and it gets the whole
budget B (the lane inside G-final gets 0.6 B for k + 1 predictions). Context is cut only when the lane's own
projection, scaled to one pass, says it would not fit in 0.9 B.

With ``fm_full`` (arm kumo_only@full) none of the lane's caps apply: every training row is context and every column is
kept; only the out-of-memory step-down (halve the context and retry) and the budget deadline remain.
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np

FM_SHARE = 1.0  # the FM alone owns the budget
PASSES = 4.0  # KUMO_CELL_S is calibrated on 6 passes (5 folds + full); one pass, with a 1.5x safety factor


def run_kumo_only(bundle: dict[str, Any]) -> dict[str, Any]:
    from backend.automl.v6.research_core_v2 import _frame
    from backend.automl.v6.research_gpu_lane import (_select_features, numeric_view, predict_stepdown,
                                                     vram_defaults)
    from backend.automl.v6.research_prep_v5_6 import PrepV56
    from tools.research.systems import KUMO_BASE_S, KUMO_CELL_S, LANE_MARGIN

    t0 = time.perf_counter()
    regression = bundle["task_type"] == "REGRESSION"
    routes = bundle.get("core_g1", {})
    options = {**routes.get("prep", {}), **(routes.get("prep_regression", {}) if regression else {})}
    prep = PrepV56(bundle["task_type"], tuple(bundle["class_order"]), bundle["seed"], **options)
    train = prep.fit_transform(bundle["train_features"], bundle["train_targets"])
    evals = prep.transform(bundle["eval_features"])
    X, cats = _frame(train, None)
    X_eval, _ = _frame(evals, cats)
    if regression:
        y, k = np.asarray(bundle["train_targets"], dtype=float), 1
    else:
        index = {c: i for i, c in enumerate(bundle["class_order"])}
        y, k = np.asarray([index[str(v)] for v in bundle["train_targets"]], dtype=int), len(bundle["class_order"])
    Xn, Xe, cat_idx = numeric_view(X, X_eval)
    budget = float(bundle.get("framework_budget_seconds") or 300)
    gpu = routes.get("gpu", {})
    defaults = vram_defaults()
    member = defaults["kumo"]
    max_features = int(gpu.get("gpu_max_features", 300))
    full = bool(bundle.get("fm_full"))  # kumo_only@full: no lane caps; context = all rows, columns kept, OOM step-down only
    notes = [f"kumo_only{'@full' if full else ''}: {member} on {defaults['gb']:.0f} GB"]
    if Xn.shape[1] > max_features and not full:
        cols = _select_features(Xn, y, regression, max_features, bundle["seed"])
        Xn, Xe = Xn[:, cols], Xe[:, cols]
        cat_idx = [int(np.searchsorted(cols, j)) for j in cat_idx if j in set(cols.tolist())]
        notes.append(f"{len(cols)} of {X.shape[1]} features (LightGBM gain)")
    rows = len(y) if full else min(len(y), int(gpu.get("gpu_context_rows") or defaults["context_rows"]))
    room = LANE_MARGIN * FM_SHARE * budget - KUMO_BASE_S
    cell = KUMO_CELL_S / PASSES
    if not full and cell * rows * Xn.shape[1] > room:
        rows = max(500, int(room / (cell * Xn.shape[1])))
        notes.append(f"guard(rows -> {rows})")
    stop_at = time.time() + max(1.0, budget - (time.perf_counter() - t0))
    pred = predict_stepdown(member, regression, bundle["metric_id"], k, Xn, y, Xe, cat_idx,
                            int(gpu.get("gpu_estimators", 4)), bundle["seed"], rows, stop_at, notes)
    return {"execution_class": "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED", "core_identity": "KUMO_TABULAR_ALONE/1",
            "predictions": np.asarray(pred, dtype=float).reshape(len(pred), -1)[:, :1].tolist() if regression else pred.tolist(), "notes": notes,
            "context_rows": rows, "route": "kumo_only", "prep_report": prep.report,
            "wall_seconds": time.perf_counter() - t0}
