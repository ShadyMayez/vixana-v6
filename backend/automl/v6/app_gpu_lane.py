"""RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED: the G1 GPU lane (``research_gpu_lane``) for fitted, reusable models.

The frozen lane computes each member's out-of-fold predictions on the core's folds and, in the same worker, its
predictions for the evaluation rows with every training row as context. A saved model has no evaluation rows at
fit time, so here the lane worker computes the out-of-fold part only, and ``FmMember.predict`` computes the
evaluation part later with the same call the frozen worker makes (``predict_stepdown`` on the whole training set,
the same context-row count, feature cut and seed). The frozen module is imported, never modified.

Checkpoints come from ``VIXANA_MODELS_DIR`` when it is set (the research worktree keeps them), else from the
frozen module's own ``artifacts/models``.
"""

from __future__ import annotations

import math
import os
import threading
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from . import research_gpu_lane as L

_GPU_LOCK = threading.Lock()  # one FM prediction at a time per process


def models_dir() -> Path:
    raw = os.environ.get("VIXANA_MODELS_DIR")
    return Path(raw) if raw else L.MODELS


def use_models_dir(path: str | Path) -> None:
    """Point the frozen lane at ``path`` (its checkpoint paths are module constants read at call time)."""
    path = Path(path)
    L.MODELS = path
    L.KUMO_DIR = path / "kumo_tabular_v1.0.1"
    L.TABICL_CKPT = {"cls": path / "tabicl" / "tabicl-classifier-v2-20260212.ckpt",
                     "reg": path / "tabicl" / "tabicl-regressor-v2-20260212.ckpt"}
    L.TABDPT_WEIGHTS = path / "tabdpt" / "tabdpt1_3.safetensors"
    L.NORI_CKPT = path / "nori_30m" / "nori.pt"


def _oof_only(member: str, regression: bool, metric_id: str, k: int, X: np.ndarray, y: np.ndarray,
              X_eval: np.ndarray, folds: Sequence[tuple[np.ndarray, np.ndarray]], cat_idx: list[int],
              estimators: int, seed: int, rows: int, stop_at: float, notes: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Frozen ``member_oof`` without its evaluation call (``FmMember.predict`` makes it later)."""
    oof = np.zeros((len(y), 1 if regression else k))
    for tr, va in folds:
        oof[va] = L.predict_stepdown(member, regression, metric_id, k, X[tr], y[tr], X[va], cat_idx, estimators,
                                     seed, rows, stop_at, notes)
    return oof, np.zeros((0, oof.shape[1]))


def _worker(q: Any, payload: dict, models: str) -> None:
    use_models_dir(models)
    L.member_oof = _oof_only
    L.worker(q, payload)


class RetainedLane(L.GpuLane):
    """``GpuLane`` whose worker skips the evaluation rows; ``collect`` is the frozen one."""

    def start(self, X: Any, y: np.ndarray, folds: Sequence[tuple[np.ndarray, np.ndarray]], seconds: float) -> None:
        import multiprocessing as mp
        try:
            import torch
            if not torch.cuda.is_available():
                self.notes.append("gpu lane off: no CUDA device")
                return
        except Exception as exc:
            self.notes.append(f"gpu lane off: {type(exc).__name__}")
            return
        os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
        Xn, Xe, cat_idx = L.numeric_view(X, X.iloc[:0])
        ctx = mp.get_context("spawn")
        self.q = ctx.Queue()
        payload = {"X": Xn, "y": np.asarray(y), "X_eval": Xe, "cat_idx": cat_idx, "folds": list(folds),
                   "members": self.members, "regression": self.task_type == "REGRESSION", "metric_id": self.metric_id,
                   "k": self.k, "seed": self.seed, "estimators": self.estimators,
                   "context_rows": self.context_rows, "max_features": self.max_features,
                   "seconds": max(1.0, seconds)}
        self.proc = ctx.Process(target=_worker, args=(self.q, payload, str(models_dir())), daemon=True)
        self.proc.start()


class FmMember:
    """A finished lane member (label ``gpu~<member>``): predicts new rows with every training row as context."""

    def __init__(self, label: str, *, regression: bool, metric_id: str, k: int, seed: int, estimators: int,
                 context_rows: int, max_features: int, clip_min: float | None) -> None:
        self.label, self.regression, self.metric_id, self.k, self.seed = label, regression, metric_id, k, seed
        self.estimators, self.context_rows, self.max_features, self.clip_min = estimators, context_rows, max_features, clip_min
        self.cols: np.ndarray | None = None
        self.cols_ready = False

    @property
    def member(self) -> str:  # the frozen label is "gpu~" + member with ':' -> '_'
        return self.label.removeprefix("gpu~").replace("_", ":", 1)

    def predict(self, X: Any, y: np.ndarray, Xn: Any) -> np.ndarray:
        """The frozen worker's evaluation call: ``predict_stepdown(member, ..., X, y, X_eval, ...)``."""
        import torch
        with _GPU_LOCK:
            use_models_dir(models_dir())
            torch.set_num_threads(1)
            Xc, Xp, cat_idx = L.numeric_view(X, Xn)
            if Xc.shape[1] > self.max_features:
                if not self.cols_ready:
                    self.cols, self.cols_ready = L._select_features(Xc, y, self.regression, self.max_features, self.seed), True
                cols = self.cols
                Xc, Xp = Xc[:, cols], Xp[:, cols]
                cat_idx = [int(np.searchsorted(cols, j)) for j in cat_idx if j in set(cols.tolist())]
            rows = self.context_rows or L.vram_defaults()["context_rows"]
            try:
                out = L.predict_stepdown(self.member, self.regression, self.metric_id, self.k, Xc, np.asarray(y), Xp,
                                         cat_idx, self.estimators, self.seed, rows, math.inf, [])
            finally:
                torch.cuda.empty_cache()
        if self.clip_min is not None:  # frozen: log-target regression clips the lane's predictions
            out = np.maximum(out, self.clip_min)
        return out
