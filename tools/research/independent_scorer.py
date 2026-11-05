"""Independent held-out scorer for RESEARCH_ONLY runs.

Recomputes the primary metric from saved prediction files and the custodian's
held-out truth using scikit-learn directly; it shares no scoring code with Core.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
from sklearn.metrics import log_loss, mean_absolute_error, roc_auc_score


def score(metric_id: str, y_true: Sequence[Any], predictions: Sequence[Sequence[float]],
          class_order: Sequence[str], positive_class: str | None = None) -> dict[str, Any]:
    p = np.asarray(predictions, dtype=float)
    n = len(y_true)
    if p.ndim != 2 or p.shape[0] != n or n == 0 or not np.isfinite(p).all():
        raise ValueError(f"prediction block shape {p.shape} invalid for {n} rows")
    if metric_id == "mae":
        if p.shape[1] != 1:
            raise ValueError("regression requires one scalar column")
        value = float(mean_absolute_error(np.asarray(y_true, dtype=float), p[:, 0]))
        return {"metric_id": "mae", "value": value, "direction": "MINIMIZE", "rows": n}
    labels = [str(c) for c in class_order]
    if p.shape[1] != len(labels) or (p < -1e-9).any() or not np.allclose(p.sum(axis=1), 1.0, atol=1e-6):
        raise ValueError("classification predictions must be probability rows in class order")
    y = [str(v) for v in y_true]
    if metric_id == "roc_auc":
        if len(labels) != 2 or positive_class not in labels:
            raise ValueError("ROC-AUC requires a binary class order containing the positive class")
        col = labels.index(positive_class)
        value = float(roc_auc_score([1 if v == positive_class else 0 for v in y], p[:, col]))
        return {"metric_id": "roc_auc", "value": value, "direction": "MAXIMIZE", "rows": n,
                "positive_class": positive_class, "probability_column": col}
    if metric_id == "log_loss":
        idx = {c: i for i, c in enumerate(labels)}
        enc = [idx[v] for v in y]
        clipped = np.clip(p, 1e-15, 1.0)
        clipped = clipped / clipped.sum(axis=1, keepdims=True)
        value = float(log_loss(enc, clipped, labels=list(range(len(labels)))))
        if not math.isfinite(value):
            raise ValueError("non-finite log loss")
        return {"metric_id": "log_loss", "value": value, "direction": "MINIMIZE", "rows": n}
    raise ValueError(f"unsupported metric {metric_id}")
