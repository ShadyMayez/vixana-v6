from __future__ import annotations

from typing import Any

from .kb_experiment_generator import KBExperimentGenerator
from backend.knowledge_base.kb_runtime import KBRuntime


class TargetNotMetController:
    def __init__(self, kb_runtime: KBRuntime) -> None:
        self.kb_runtime = kb_runtime
        self.generator = KBExperimentGenerator()

    def analyze(
        self,
        *,
        best_score: float,
        target_score: float,
        metric: str,
        dataset_profile: dict[str, Any],
        sherlock_deduction: dict[str, Any],
        plateau_events: list[dict[str, Any]],
        failed_models: list[str],
        successful_clues: list[dict[str, Any]],
        current_errors: dict[str, Any],
        user_benchmark: float | None = None,
        metric_mismatch: bool = False,
    ) -> dict[str, Any]:
        gap = float(target_score - best_score)
        if best_score >= target_score:
            return {
                "state": "SUCCESS_TARGET_MET",
                "best_score": best_score,
                "target_score": target_score,
                "gap": gap,
                "diagnosis": [],
                "kb_cards_used": [],
                "next_experiments": [],
                "must_not_export_as_success": False,
                "primary_metric": metric,
            }

        context = {
            "task_type": dataset_profile.get("task_type", "classification"),
            "metric": metric,
            "target_score": target_score,
            "best_score": best_score,
            "score_gap": gap,
            "dataset_profile": dataset_profile,
            "sherlock_deduction": sherlock_deduction,
            "plateau_events": plateau_events,
            "failed_models": failed_models,
            "successful_clues": successful_clues,
            "current_errors": current_errors,
            "available_libraries": self.kb_runtime.available_libraries(),
            "metric_mismatch": metric_mismatch,
        }
        kb = self.kb_runtime.query(context, "target_not_met")
        diagnosis = []
        if failed_models:
            diagnosis.append("capability failure")
        if metric_mismatch:
            diagnosis.append("metric mismatch")
        if dataset_profile.get("requires_group_validation") or sherlock_deduction.get("time_series_profile", {}).get("is_time_series"):
            diagnosis.append("wrong validation")
        if dataset_profile.get("id_like_columns"):
            diagnosis.append("weak representation")
        if user_benchmark is not None and best_score < float(user_benchmark):
            diagnosis.append("underperforming user benchmark")
        if gap >= 0.10 and not diagnosis:
            diagnosis.append("weak representation")

        state = "TARGET_NOT_MET_MAJOR_GAP" if gap >= 0.10 else "TARGET_NOT_MET"
        next_experiments = self.generator.generate(
            dataset_profile=dataset_profile,
            sherlock_deduction=sherlock_deduction,
            target_not_met={"target_score": target_score, "primary_metric": metric},
            retrieved_cards=kb["retrieval"]["matched_cards"],
            clue_ledger=successful_clues,
        )
        return {
            "state": state,
            "best_score": best_score,
            "target_score": target_score,
            "gap": gap,
            "diagnosis": diagnosis,
            "kb_cards_used": [card.get("id") for card in kb["retrieval"]["matched_cards"]],
            "next_experiments": next_experiments,
            "must_not_export_as_success": True,
            "missing_dependencies": kb["retrieval"].get("missing_dependencies", []),
            "risk_warnings": kb["retrieval"].get("risk_warnings", []),
            "knowledge_synthesis": kb["synthesis"],
            "primary_metric": metric,
        }
