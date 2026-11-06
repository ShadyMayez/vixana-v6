"""Selection metrics (``research_core_v2._Metric``, verbatim). RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED."""

from __future__ import annotations

from typing import Sequence

import numpy as np


class _Metric:
    def __init__(self, metric_id: str, class_order: Sequence[str], positive: str | None):
        self.metric_id, self.classes, self.positive = metric_id, list(class_order), positive
        self.higher = metric_id == "roc_auc"

    def __call__(self, y: np.ndarray, p: np.ndarray) -> float:
        from sklearn.metrics import log_loss, mean_absolute_error, roc_auc_score
        if self.metric_id == "mae":
            return float(mean_absolute_error(y, p[:, 0]))
        if self.metric_id == "roc_auc":
            col = self.classes.index(self.positive)
            return float(roc_auc_score((y == col).astype(int), p[:, col]))
        q = np.clip(p, 1e-15, 1.0)
        return float(log_loss(y, q / q.sum(axis=1, keepdims=True), labels=list(range(len(self.classes)))))

    def better(self, a: float, b: float) -> bool:
        return a > b if self.higher else a < b
