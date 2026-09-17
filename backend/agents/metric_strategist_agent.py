from __future__ import annotations

from typing import Any


class MetricStrategistAgent:
    def plan(
        self,
        task_type: str,
        current_best_model: str,
        current_best_score: float,
        target_score: float,
        benchmark: float | None,
    ) -> dict[str, Any]:
        gap = float(target_score - current_best_score)
        return {
            "metric_diagnosis": (
                "Target remains materially above the current validation score."
                if gap > 0.03
                else "Target gap is small enough for threshold and calibration refinements."
            ),
            "threshold_plan": {"enabled": task_type == "classification", "objective": "accuracy"},
            "calibration_plan": {"enabled": task_type == "classification", "method": "sigmoid"},
            "class_weight_plan": {"enabled": task_type == "classification", "mode": "balanced"},
            "recommended_primary_metric": "accuracy" if task_type == "classification" else "r2",
            "benchmark_gap": None if benchmark is None else float(current_best_score - benchmark),
            "current_best_model": current_best_model,
        }

