"""RESEARCH_ONLY CPU Kumo lane (CPU plan 2026-11-14, candidate C3k = V5.7.1 + Kumo on CPU).

The G1 GPU lane (``research_gpu_lane``) unchanged in method: Kumo-Tabular small gives out-of-fold predictions on the
core's own folds and test predictions with the whole training set as context, in one worker process beside the core.
Differences, all forced by the device:

- device ``cpu`` (the frozen ``_kumo`` hard-codes ``cuda``), so ``_kumo_cpu`` is a copy with the device changed;
- no VRAM probe: size ``kumo:small`` and ``context_rows`` from the lane's options (probe 1 sets them);
- worker torch threads from ``lane_threads`` (the frozen worker uses 1);
- no CUDA check in ``start``; no out-of-memory step-down (CPU memory is capped by the cell's cgroup).

The frozen GPU-lane module is imported, never edited. The worker lives in this module so that a spawned process
imports it (a patch applied in the parent would not reach a spawned child)."""

from __future__ import annotations

import time
from typing import Any, Sequence

import numpy as np

from .research_gpu_lane import (CHUNK, KUMO_DIR, PROBA_FLOOR, GpuLane, _select_features, _subsample,
                                numeric_view)


def _kumo_cpu(regression: bool, metric_id: str, k: int, Xc: np.ndarray, yc: np.ndarray, Xp: np.ndarray,
              cat_idx: list[int], estimators: int, stop_at: float) -> np.ndarray:
    import pandas as pd
    import sdm
    import sdm.models.kumo.tabular.model as km
    km.download_checkpoint = lambda repo_id, filename, revision=None, config_filename=None: str(KUMO_DIR / filename)
    cols = [f"f{j}" for j in range(Xc.shape[1])]
    tr = pd.DataFrame(Xc, columns=cols).assign(target=yc)
    te = pd.DataFrame(Xp, columns=cols)
    overrides = {cols[j]: "categorical" for j in cat_idx}
    overrides["target"] = "numerical" if regression else "categorical"
    st = sdm.infer_stypes(tr, overrides=overrides)
    ttr = sdm.TableTensor.from_pandas(df=tr, stypes=st, device="cpu")
    tte = sdm.TableTensor.from_pandas(df=te, stypes={c: s for c, s in st.items() if c != "target"}, device="cpu")
    m = sdm.models.KumoTabular(task="regression" if regression else "classification", size="small", device="cpu")
    m.fit(x=ttr.drop_columns("target"), y=ttr[:, "target"], num_estimators=estimators)
    parts = []
    for i in range(0, len(te), CHUNK):
        if time.time() > stop_at:
            raise TimeoutError("CPU lane deadline")
        parts.append(m.predict(tte[i:i + CHUNK]).to_pandas())
    m.clear()
    out = pd.concat(parts, ignore_index=True)
    if regression:
        q = out[[c for c in out.columns if str(c).startswith("q")]]
        return (q["q500"] if metric_id == "mae" else q.mean(axis=1)).to_numpy(float)[:, None]
    proba = np.zeros((len(out), k))
    for c in out.columns:
        proba[:, int(float(c))] = out[c].to_numpy(float)
    proba = np.clip(np.nan_to_num(proba, nan=0.0), PROBA_FLOOR, None)
    return proba / proba.sum(axis=1, keepdims=True)


def _member_oof(regression: bool, metric_id: str, k: int, X: np.ndarray, y: np.ndarray, X_eval: np.ndarray,
                folds: Sequence[tuple[np.ndarray, np.ndarray]], cat_idx: list[int], estimators: int, seed: int,
                rows: int, stop_at: float) -> tuple[np.ndarray, np.ndarray]:
    import torch
    torch.manual_seed(seed % (2**31))
    oof = np.zeros((len(y), 1 if regression else k))
    for tr, va in folds:
        keep = tr[_subsample(len(tr), y[tr], rows, regression, seed)]
        oof[va] = _kumo_cpu(regression, metric_id, k, X[keep], y[keep], X[va], cat_idx, estimators, stop_at)
    keep = _subsample(len(y), y, rows, regression, seed)
    test = _kumo_cpu(regression, metric_id, k, X[keep], y[keep], X_eval, cat_idx, estimators, stop_at)
    return oof, test


def worker(q: Any, payload: dict) -> None:
    """CPU worker process: Kumo small out-of-fold, then sends it to ``q``."""
    import torch
    torch.set_num_threads(int(payload.get("lane_threads", 1)))
    stop_at = time.time() + payload["seconds"]
    X, y, X_eval, cat_idx = payload["X"], payload["y"], payload["X_eval"], payload["cat_idx"]
    regression = payload["regression"]
    rows = payload["context_rows"]
    try:
        q.put(("note", f"cpu kumo lane: kumo:small, context {rows}, {payload.get('lane_threads', 1)} threads"))
        if X.shape[1] > payload["max_features"]:
            cols = _select_features(X, y, regression, payload["max_features"], payload["seed"])
            X, X_eval = X[:, cols], X_eval[:, cols]
            cat_idx = [int(np.searchsorted(cols, j)) for j in cat_idx if j in set(cols.tolist())]
            q.put(("note", f"cpu kumo lane: {len(cols)} of {payload['X'].shape[1]} features (LightGBM gain)"))
        start = time.time()
        try:
            oof, test = _member_oof(regression, payload["metric_id"], payload["k"], X, y, X_eval, payload["folds"],
                                    cat_idx, payload["estimators"], payload["seed"], rows, stop_at)
            q.put(("member", "kumo:small", oof, test, time.time() - start, []))
        except Exception as exc:
            q.put(("fail", "kumo:small", f"{type(exc).__name__}: {exc}"[:200], time.time() - start, []))
    finally:
        q.put(("done",))


class CpuKumoLane(GpuLane):
    """``GpuLane`` with the CPU worker; ``collect`` is inherited unchanged."""

    lane_threads = 1
    default_context_rows = 4000

    def start(self, X: Any, y: np.ndarray, X_eval: Any, folds: Sequence[tuple[np.ndarray, np.ndarray]],
              seconds: float) -> None:
        import multiprocessing as mp
        Xn, Xe, cat_idx = numeric_view(X, X_eval)
        ctx = mp.get_context("spawn")
        self.q = ctx.Queue()
        payload = {"X": Xn, "y": np.asarray(y), "X_eval": Xe, "cat_idx": cat_idx, "folds": list(folds),
                   "regression": self.task_type == "REGRESSION", "metric_id": self.metric_id, "k": self.k,
                   "seed": self.seed, "estimators": self.estimators,
                   "context_rows": self.context_rows or self.default_context_rows,
                   "max_features": self.max_features, "seconds": max(1.0, seconds),
                   "lane_threads": self.lane_threads}
        self.proc = ctx.Process(target=worker, args=(self.q, payload), daemon=True)
        self.proc.start()
