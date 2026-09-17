"""Research Efficiency & Telemetry Tracker for Vixana.

Measures how effectively Vixana reasons about dataset problems, tracking score gain
versus number of experiments, wasted search rate, compute time, and token efficiency.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import math
import time
from typing import Any, Dict, List, Optional


logger = logging.getLogger(__name__)


@dataclass
class ResearchTelemetry:
    """Telemetry report recording Vixana's scientific research efficiency."""
    task_name: str
    target_metric_name: str
    anchor_score: float
    best_baseline_score: float
    final_vixana_score: float
    score_gap_vs_baseline: float
    total_experiments: int
    useful_experiments: int
    wasted_experiments: int
    wall_clock_seconds: float
    llm_tokens_used: int
    research_efficiency_index: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_name": self.task_name,
            "target_metric_name": self.target_metric_name,
            "anchor_score": round(self.anchor_score, 4),
            "best_baseline_score": round(self.best_baseline_score, 4),
            "final_vixana_score": round(self.final_vixana_score, 4),
            "score_gap_vs_baseline": round(self.score_gap_vs_baseline, 4),
            "total_experiments": self.total_experiments,
            "useful_experiments": self.useful_experiments,
            "wasted_experiments": self.wasted_experiments,
            "wall_clock_seconds": round(self.wall_clock_seconds, 2),
            "llm_tokens_used": self.llm_tokens_used,
            "research_efficiency_index": round(self.research_efficiency_index, 4),
        }


class ResearchEfficiencyTracker:
    """Tracks experiments, wall time, wasted search, and score deltas for a run."""

    def __init__(self, task_name: str, target_metric_name: str):
        self.task_name = task_name
        self.target_metric_name = target_metric_name
        self.start_time = time.time()
        self.anchor_score: float = 0.0
        self.best_baseline_score: float = 0.0
        self.current_best_score: float = 0.0
        self.experiments: List[Dict[str, Any]] = []
        self.useful_experiments: int = 0
        self.wasted_experiments: int = 0
        self.llm_tokens_used: int = 0

    def record_anchor(self, anchor_score: float, baseline_score: float) -> None:
        self.anchor_score = anchor_score
        self.best_baseline_score = baseline_score
        self.current_best_score = anchor_score

    def record_experiment(
        self,
        experiment_id: str,
        hypothesis_id: str,
        score: float,
        duration_seconds: float,
        tokens_used: int = 0,
    ) -> bool:
        """Record an experiment trial. Returns True if score improved."""
        self.llm_tokens_used += tokens_used

        # Check improvement based on metric (higher is better for AUC/r2, lower for RMSE/logloss)
        is_higher_better = self.target_metric_name in ("roc_auc", "r2", "accuracy", "balanced_accuracy")
        improved = (score > self.current_best_score) if is_higher_better else (score < self.current_best_score)

        if improved:
            self.useful_experiments += 1
            self.current_best_score = score
        else:
            self.wasted_experiments += 1

        self.experiments.append({
            "experiment_id": experiment_id,
            "hypothesis_id": hypothesis_id,
            "score": score,
            "duration_seconds": duration_seconds,
            "improved": improved,
        })

        return improved

    def compute_telemetry(self) -> ResearchTelemetry:
        """Compute final research efficiency metrics."""
        wall_clock_seconds = time.time() - self.start_time
        total_experiments = len(self.experiments)

        is_higher_better = self.target_metric_name in ("roc_auc", "r2", "accuracy", "balanced_accuracy")
        if is_higher_better:
            score_gap = self.current_best_score - self.best_baseline_score
        else:
            score_gap = self.best_baseline_score - self.current_best_score

        baseline_ref = max(abs(self.best_baseline_score), 1e-6)
        efficiency_idx = (self.current_best_score / baseline_ref) * (
            1.0 / math.log10(10 + self.wasted_experiments)
        )

        return ResearchTelemetry(
            task_name=self.task_name,
            target_metric_name=self.target_metric_name,
            anchor_score=self.anchor_score,
            best_baseline_score=self.best_baseline_score,
            final_vixana_score=self.current_best_score,
            score_gap_vs_baseline=score_gap,
            total_experiments=total_experiments,
            useful_experiments=self.useful_experiments,
            wasted_experiments=self.wasted_experiments,
            wall_clock_seconds=wall_clock_seconds,
            llm_tokens_used=self.llm_tokens_used,
            research_efficiency_index=efficiency_idx,
        )
