"""CPU TabICLv2 in-context prediction for the classification holdout blend (``research_core_v5_5_1``),
verbatim. The checkpoint is read from ``<repo>/artifacts/models/tabicl/`` (this file sits at the same depth below
the repository root as the frozen module, so ``parents[3]`` is unchanged); nothing is downloaded.
RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import math
import time
from typing import Any

import numpy as np

ICL_CHECKPOINT = "tabicl-classifier-v2-20260212.ckpt"  # jingang/TabICL, BSD-3-Clause, sha256 bdc7dbd5e4ff21f8...
# R2: refitted on the 27 datasets where V5.5 ran TabICL (2 CPU threads):
# a + b * (2n + n_eval) * (features + c) + q * n * (n + n_eval); V5.5's linear model underestimated
# large sets (6,582 rows: 141 s measured, 104 s projected; 8,456 rows: 195 s vs 112 s).
ICL_SECONDS = (6.0, 1.0e-4, 20, 8.5e-7)
ICL_MAX_CELLS = 420_000  # context rows x features; about 6.7 KB each at peak, kept under the 4 GiB cell limit
ICL_KV_CLASSES, ICL_CHUNK = 10, 64  # the context cache works up to 10 classes; then predict in small chunks
ICL_HARD_FACTOR = 1.25  # R4: hard stop at this multiple of the allowed TabICL share (checked between chunks)


def _icl_model_path() -> str:
    from pathlib import Path
    return str(Path(__file__).resolve().parents[3] / "artifacts" / "models" / "tabicl" / ICL_CHECKPOINT)


def _icl_predict(X_ctx: Any, y_ctx: np.ndarray, X_pred: Any, k: int, seed: int, threads: int,
                 stop_at: float = math.inf) -> np.ndarray:
    """TabICLv2 in-context prediction on CPU from the local checkpoint (never downloads); R4: raises
    TimeoutError between chunks once ``stop_at`` has passed."""
    import torch
    from tabicl import TabICLClassifier
    torch.set_num_threads(threads)
    kv = len(np.unique(y_ctx)) <= ICL_KV_CLASSES
    m = TabICLClassifier(n_estimators=1, device="cpu", model_path=_icl_model_path(), allow_auto_download=False,
                         random_state=seed % (2**31), kv_cache=kv)
    m.fit(X_ctx, y_ctx)
    out = np.zeros((len(X_pred), k))
    cols = [int(c) for c in m.classes_]
    step = ICL_CHUNK if kv else len(X_pred)
    for i in range(0, len(X_pred), max(1, step)):
        if time.perf_counter() > stop_at:
            raise TimeoutError("TabICL time cap")
        out[i:i + step, cols] = m.predict_proba(X_pred.iloc[i:i + step])
    return out
