"""Pareto Efficiency Analyzer for Model Accuracy vs Inference Latency.

Evaluates Pareto trade-off between predictive performance and single-row / batch
inference speed, matching Section 6.3 of the AMLB paper (JMLR 2024).
"""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator


@dataclass
class ModelParetoProfile:
    """Performance and inference latency profile for a model candidate."""
    model_name: str
    predictive_score: float
    single_row_latency_ms: float
    batch_rows_per_second: float
    is_pareto_optimal: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_name": self.model_name,
            "predictive_score": round(self.predictive_score, 4),
            "single_row_latency_ms": round(self.single_row_latency_ms, 3),
            "batch_rows_per_second": round(self.batch_rows_per_second, 1),
            "is_pareto_optimal": self.is_pareto_optimal,
        }


def profile_model_inference_speed(
    model: BaseEstimator,
    sample_df: pd.DataFrame,
    n_runs: int = 10,
) -> Tuple[float, float]:
    """Measure single-row latency (ms) and batch throughput (rows/sec)."""
    X_sample = sample_df.select_dtypes(include=[np.number]).fillna(0.0)
    if X_sample.shape[1] == 0:
        X_sample = pd.get_dummies(sample_df, drop_first=True).fillna(0.0)

    # 1. Single row in-memory inference speed
    single_row = X_sample.iloc[[0]]
    single_times = []
    for _ in range(n_runs):
        t0 = time.perf_counter()
        _ = model.predict(single_row)
        single_times.append((time.perf_counter() - t0) * 1000.0)
    single_row_latency_ms = float(np.median(single_times))

    # 2. Batch throughput
    batch_size = min(len(X_sample), 1000)
    batch_df = X_sample.iloc[:batch_size]
    batch_times = []
    for _ in range(n_runs):
        t0 = time.perf_counter()
        _ = model.predict(batch_df)
        batch_times.append(time.perf_counter() - t0)
    median_batch_sec = float(np.median(batch_times))
    batch_rows_per_second = float(batch_size / max(median_batch_sec, 1e-6))

    return single_row_latency_ms, batch_rows_per_second


def compute_pareto_frontier(
    profiles: List[ModelParetoProfile],
    is_higher_score_better: bool = True,
) -> List[ModelParetoProfile]:
    """Identify Pareto optimal models balancing predictive accuracy and throughput."""
    n = len(profiles)
    if n == 0:
        return profiles

    for i in range(n):
        p_i = profiles[i]
        dominated = False
        for j in range(n):
            if i == j:
                continue
            p_j = profiles[j]

            # Check if j dominates i
            score_better = (p_j.predictive_score >= p_i.predictive_score) if is_higher_score_better else (p_j.predictive_score <= p_i.predictive_score)
            speed_better = p_j.batch_rows_per_second >= p_i.batch_rows_per_second

            score_strictly = (p_j.predictive_score > p_i.predictive_score) if is_higher_score_better else (p_j.predictive_score < p_i.predictive_score)
            speed_strictly = p_j.batch_rows_per_second > p_i.batch_rows_per_second

            if (score_better and speed_better) and (score_strictly or speed_strictly):
                dominated = True
                break

        p_i.is_pareto_optimal = not dominated

    return profiles
