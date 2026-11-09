"""Run guards moved in from the research harness (``tools/research/systems.py``).

- ``_lane_guard`` and ``KUMO_*`` / ``LANE_MARGIN``: verbatim (G1.2 wide-table guard).
- ``small_data_guard``: the small-data guard that ``run_vixana_core_v5_7_1`` (CPU arm) and ``run_vixana_g1_1``
  (GPU arm) apply with identical bodies, which differ only in the routes key (``core_v5_7`` / ``core_g1``), the
  run they wrap and the route prefix (``v5_7_1`` / ``g1_1``); those three are parameters here.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

from typing import Any, Callable

KUMO_BASE_S, KUMO_CELL_S, LANE_MARGIN = 30.0, 1.8e-4, 0.9  # GTX 1650, Kumo small, 5 folds + full: s ≈ 30 + 1.8e-4·rows·cols


def _lane_guard(bundle: dict[str, Any], gpu: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """G1.2 wide-table guard (vs_autogluon_v1 Stage M, USPS): the lane must finish inside its share of the budget,
    else it runs to the deadline, fails, and takes CPU from the core the whole time. The Kumo time is projected
    from the vs_autogluon_v1 S/M lane timings (``KUMO_*``; Speech, 2,653 × 300, did not finish in 180 s while
    mtp, 3,560 × 202, took 162 s); when it passes ``LANE_MARGIN`` of the lane's seconds, ``rows``
    cuts the context and ``features`` cuts the columns (LightGBM gain, as above 300) until it fits."""
    mode = bundle.get("lane_guard")
    budget = bundle.get("framework_budget_seconds")
    if not mode or not budget:
        return gpu, ""
    n, p = len(bundle["train_targets"]), len(bundle["train_features"])
    rows, cols = min(int(0.8 * n), gpu.get("gpu_context_rows") or 8000), min(p, gpu.get("gpu_max_features", 300))
    room = LANE_MARGIN * gpu.get("gpu_share", 0.6) * budget - KUMO_BASE_S
    if KUMO_BASE_S + KUMO_CELL_S * rows * cols <= room + KUMO_BASE_S:
        return gpu, ""
    if mode == "rows":
        cut = max(500, int(room / (KUMO_CELL_S * cols)))
        return {**gpu, "gpu_context_rows": cut}, f"guard(rows {rows}->{cut})"
    cut = max(20, int(room / (KUMO_CELL_S * rows)))
    return {**gpu, "gpu_max_features": cut}, f"guard(cols {cols}->{cut})"


def small_data_guard(bundle: dict[str, Any], routes_key: str, run: Callable[[dict[str, Any]], dict[str, Any]],
                     prefix: str) -> dict[str, Any]:
    """V5.7.1 / G1.1 small-data guard for classification (owner report 2026-11-03: Iris, 40 training rows, V5.7
    last on log loss). Below ``small_rows`` training rows the out-of-fold predictions are too few to fit a
    temperature (a perfect CV drives it to 0.25 and sharpens every probability), so calibration and member
    temperature are off and the probabilities are shrunk towards the training class frequencies with
    ``small_prior`` pseudo-rows: p = (n p + s pi) / (n + s). At ``small_rows`` rows or more, or for regression,
    the run is ``run``'s, unchanged. The route gets ``prefix`` in front."""
    import numpy as np

    n = len(bundle["train_targets"])
    if bundle["task_type"] == "REGRESSION" or n >= bundle.get("small_rows", 400):
        out = run(bundle)
        out["route"] = f"{prefix}:" + out["route"]
        return out
    routes = dict(bundle.get(routes_key, {}))
    routes["classification"] = {**routes.get("classification", {}), "calibrate": False, "member_temperature": False}
    out = run({**bundle, routes_key: routes})
    s = float(bundle.get("small_prior", 1.0))
    if s > 0 and out.get("predictions"):
        order = list(bundle["class_order"])
        y = np.array([order.index(str(v)) if str(v) in order else order.index(v) for v in bundle["train_targets"]])
        pi = np.bincount(y, minlength=len(order)) / n
        p = np.asarray(out["predictions"], dtype=float)
        if p.ndim == 2 and p.shape[1] == len(order):
            out["predictions"] = ((n * p + s * pi) / (n + s)).tolist()
    out["route"] = f"{prefix}:small(n={n},prior={s:g}):" + out["route"]
    return out
