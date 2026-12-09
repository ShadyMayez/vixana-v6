"""RESEARCH_ONLY foundation-model-alone baseline for the paper review (v2_fair_v1, item R15).

Kumo-Tabular as G-final's GPU lane runs it (same preparation, same numeric view, same column cut, same model size,
context cap and estimators, same out-of-memory step-down), but alone: no CPU learners, no stacking, no ensemble
selection, no calibration. It predicts the test rows once with the training rows as context, and it gets the whole
budget B (the lane inside G-final gets 0.6 B for k + 1 predictions). Context is cut only when the lane's own
projection, scaled to one pass, says it would not fit in 0.9 B.

With ``fm_full`` (arm kumo_only@full) none of the lane's caps apply: every training row is context and every column is
kept; only the out-of-memory step-down (halve the context and retry) and the budget deadline remain.

Amendment kumo_v1 (2026-12-08, v2_fair_v1_kumo_amendment.md; option ``fm_stepdown: "process"``, default off, so the
counted v2_fair_v1 cells are unchanged): each attempt runs in a fresh process, so a failed attempt's GPU and host memory
are released before the next one; any CUDA out-of-memory error (``torch.OutOfMemoryError`` or an ``AcceleratorError``
whose message says out of memory) halves the context; and a watchdog kills an attempt whose cell anonymous memory
(``anon`` in the cell cgroup's ``memory.stat``, as the D0 sampler reads it; page cache is not counted, since the kernel can
reclaim it) passes 85% of the cell cap, then halves the context. Each attempt's context rows, outcome and anon peak are
in the notes. The first attempt uses the same context rows,
the same seeded subsample and the same model call as before, so a cell that did not fail gives the same prediction.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

FM_SHARE = 1.0  # the FM alone owns the budget
PASSES = 4.0  # KUMO_CELL_S is calibrated on 6 passes (5 folds + full); one pass, with a 1.5x safety factor
WATCH_FRACTION, WATCH_PERIOD = 0.85, 0.2  # amendment kumo_v1: kill an attempt at 85% of the cell cap, checked every 0.2 s
EXIT_GPU_OOM = 3


def _cgroup_file(name: str) -> Path | None:
    try:
        rel = open("/proc/self/cgroup").read().strip().split("::")[-1]
    except OSError:
        return None
    path = Path("/sys/fs/cgroup") / rel.lstrip("/") / name
    return path if path.exists() else None


def _cgroup_bytes(name: str) -> int | None:
    path = _cgroup_file(name)
    if path is None:
        return None
    text = path.read_text().strip()
    return None if text == "max" else int(text)


def _cgroup_anon() -> int | None:
    """``anon`` of the cell cgroup's ``memory.stat`` (reviewer, amendment §7 item 1)."""
    path = _cgroup_file("memory.stat")
    if path is None:
        return None
    for line in path.read_text().splitlines():
        key, _, value = line.partition(" ")
        if key == "anon":
            return int(value)
    return None


def _attempt(payload: dict, out_path: str) -> None:
    """Child process: one context size. Exit 0 with the prediction saved, or EXIT_GPU_OOM."""
    import torch
    from backend.automl.v6.research_gpu_lane import _subsample, fm_predict
    torch.set_num_threads(1)
    p = payload
    keep = _subsample(len(p["Xc"]), p["yc"], p["rows"], p["regression"], p["seed"])
    try:
        out = fm_predict(p["member"], p["regression"], p["metric_id"], p["k"], p["Xc"][keep], p["yc"][keep], p["Xp"],
                         p["cat_idx"], p["estimators"], p["seed"], p["stop_at"])
    except Exception as exc:  # noqa: BLE001 - every CUDA out-of-memory class; anything else is a real failure
        if isinstance(exc, torch.OutOfMemoryError) or "out of memory" in str(exc).lower():
            os._exit(EXIT_GPU_OOM)
        raise
    np.save(out_path, np.asarray(out, dtype=float))
    os._exit(0)


def predict_stepdown_process(member: str, regression: bool, metric_id: str, k: int, Xc: np.ndarray, yc: np.ndarray,
                             Xp: np.ndarray, cat_idx: list[int], estimators: int, seed: int, rows: int,
                             stop_at: float, notes: list[str]) -> tuple[np.ndarray, int]:
    """``predict_stepdown`` with each attempt in a fresh process and a cell-memory watchdog (amendment kumo_v1).
    Returns the prediction and the context rows of the attempt that produced it."""
    from backend.automl.v6.research_gpu_lane import MIN_CONTEXT
    cap = _cgroup_bytes("memory.max")
    limit = int(WATCH_FRACTION * cap) if cap else None
    ctx = mp.get_context("spawn")
    rows = min(rows, len(Xc))
    with tempfile.TemporaryDirectory(prefix="kumo_only_") as tmp:
        out_path = os.path.join(tmp, "pred.npy")
        while True:
            payload = dict(member=member, regression=regression, metric_id=metric_id, k=k, Xc=Xc, yc=yc, Xp=Xp,
                           cat_idx=cat_idx, estimators=estimators, seed=seed, rows=rows, stop_at=stop_at)
            proc = ctx.Process(target=_attempt, args=(payload, out_path), daemon=True)
            proc.start()
            why, peak = None, 0
            while proc.is_alive():
                proc.join(WATCH_PERIOD)
                used = _cgroup_anon()
                peak = max(peak, used or 0)
                if limit and used and used > limit and proc.is_alive():
                    proc.kill(); proc.join(); why = "host memory watchdog"
                elif time.time() > stop_at and proc.is_alive():
                    proc.kill(); proc.join()
                    raise TimeoutError("kumo_only deadline")
            if why is None and proc.exitcode == 0:
                notes.append(f"{member}: context {rows}: done, anon peak {peak / 2**30:.2f} GiB")
                return np.load(out_path), rows
            if why is None and proc.exitcode == EXIT_GPU_OOM:
                why = "out of GPU memory"
            if why is None:
                notes.append(f"{member}: context {rows}: failed (exit {proc.exitcode}), anon peak {peak / 2**30:.2f} GiB")
                raise RuntimeError(f"{member}: attempt failed (exit {proc.exitcode}) at context {rows}")
            notes.append(f"{member}: context {rows}: {why}, anon peak {peak / 2**30:.2f} GiB")
            rows //= 2
            if rows < MIN_CONTEXT:
                raise MemoryError(f"{member}: context {rows} is below {MIN_CONTEXT} rows after {why}")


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
    if bundle.get("fm_stepdown") == "process":  # amendment kumo_v1
        pred, rows = predict_stepdown_process(member, regression, bundle["metric_id"], k, Xn, y, Xe, cat_idx,
                                              int(gpu.get("gpu_estimators", 4)), bundle["seed"], rows, stop_at, notes)
    else:
        pred = predict_stepdown(member, regression, bundle["metric_id"], k, Xn, y, Xe, cat_idx,
                                int(gpu.get("gpu_estimators", 4)), bundle["seed"], rows, stop_at, notes)
    return {"execution_class": "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED", "core_identity": "KUMO_TABULAR_ALONE/1",
            "predictions": np.asarray(pred, dtype=float).reshape(len(pred), -1)[:, :1].tolist() if regression else pred.tolist(), "notes": notes,
            "context_rows": rows, "route": "kumo_only", "prep_report": prep.report,
            "wall_seconds": time.perf_counter() - t0}
