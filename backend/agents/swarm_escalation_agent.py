from __future__ import annotations

from typing import Any


class SwarmEscalationAgent:
    STAGES = ("normal", "stuck_sign", "swarm", "custom_model_lab")

    def decide(
        self,
        *,
        attempts: list[dict[str, Any]],
        clue_summary: dict[str, Any],
        target_score: float,
        best_score: float,
        user_benchmark: float | None,
        plateau_level: str,
        availability_report: dict[str, Any] | None = None,
        state: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        state = state or {}
        availability_report = availability_report or {}
        current_stage = state.get("active_swarm_stage", "normal")
        stage_history = list(state.get("stage_transition_history", []))
        stage_budgets = dict(state.get("stage_budgets", {"stuck_sign": 1, "swarm": 1, "custom_model_lab": 1}))
        exhausted = dict(state.get("stage_exhausted_flags", {"stuck_sign": False, "swarm": False, "custom_model_lab": False}))

        score_gap = float(target_score - best_score)
        serious_attempts = len([attempt for attempt in attempts if attempt.get("serious_attempt", True)])
        recent_scores = [float(attempt.get("score", 0.0)) for attempt in attempts[-3:]]
        recent_improvement = (max(recent_scores) - min(recent_scores)) if len(recent_scores) >= 2 else 0.0
        top_missing = availability_report.get("top_missing_models", [])
        benchmark_missed = user_benchmark is not None and best_score < float(user_benchmark) - 0.03

        transition = "stay"
        reason = ""
        next_stage = current_stage
        if current_stage == "normal":
            if serious_attempts >= 3 and best_score < target_score and (
                recent_improvement < 0.005
                or best_score < 0.80 <= target_score
                or benchmark_missed
                or availability_report.get("top_hypothesis_blocked")
            ):
                next_stage = "stuck_sign"
                transition = "to_stuck_sign"
                reason = "Normal stage did not close the target gap after repeated serious attempts."
        elif current_stage == "stuck_sign":
            if score_gap >= 0.15 or recent_improvement < 0.02 or benchmark_missed:
                next_stage = "swarm"
                transition = "to_swarm"
                reason = "Stuck Sign specialist cycle did not improve the score enough."
        elif current_stage == "swarm":
            if best_score < target_score and recent_improvement < 0.02:
                next_stage = "custom_model_lab"
                transition = "to_custom_model_lab"
                reason = "Swarm escalation found signal but standard hypotheses still plateaued."

        if transition != "stay":
            stage_budgets[next_stage] = max(0, int(stage_budgets.get(next_stage, 1)) - 1)
            exhausted[next_stage] = stage_budgets[next_stage] <= 0
            stage_history.append(
                {
                    "from_stage": current_stage,
                    "to_stage": next_stage,
                    "reason": reason,
                    "best_score": best_score,
                    "target_score": target_score,
                    "gap": score_gap,
                }
            )

        active_agents = self._active_agents(next_stage)
        clue_map = self._synthesize_clues(clue_summary, attempts, next_stage, top_missing)
        continue_search = best_score < target_score and not (
            current_stage == "custom_model_lab" and next_stage == "custom_model_lab" and recent_improvement < 0.005
        )
        return {
            "active_swarm_stage": next_stage,
            "stage_transition": transition,
            "stage_transition_history": stage_history,
            "stage_budgets": stage_budgets,
            "stage_exhausted_flags": exhausted,
            "active_agents": active_agents,
            "current_clue": clue_summary.get("current_clue"),
            "clue_map": clue_map,
            "escalation_reason": reason,
            "continue_search": continue_search,
            "score_gap": score_gap,
            "plateau_level": plateau_level,
        }

    def _active_agents(self, stage: str) -> list[str]:
        if stage == "stuck_sign":
            return [
                "ClueHunterAgent",
                "RepresentationEngineerAgent",
                "EncodingStrategistAgent",
                "MetricStrategistAgent",
                "SearchScoutAgent",
                "CustomModelArchitectAgent",
            ]
        if stage == "swarm":
            return [
                "ClueHunterAgent",
                "RepresentationEngineerAgent",
                "EncodingStrategistAgent",
                "MetricStrategistAgent",
                "SearchScoutAgent",
                "AblationScientistAgent",
                "ErrorForensicsAgent",
                "DataQualityInvestigatorAgent",
                "ExternalResearchAgent",
                "EnsembleDiversityAgent",
                "ValidationSkepticAgent",
                "ClueSynthesizerAgent",
            ]
        if stage == "custom_model_lab":
            return ["CustomModelArchitectAgent", "ClueSynthesizerAgent", "MetricStrategistAgent"]
        return ["SherlockAgent", "HypothesisOrchestrator", "HPOSearcher", "TrainingEngine"]

    def _synthesize_clues(
        self,
        clue_summary: dict[str, Any],
        attempts: list[dict[str, Any]],
        stage: str,
        top_missing_models: list[str],
    ) -> dict[str, Any]:
        current_clue = clue_summary.get("current_clue") or {}
        winning = []
        if current_clue:
            winning.append(current_clue.get("change_name", ""))
        if top_missing_models:
            winning.append("dependency_gated_boosted_models")
        dead = [
            item.get("change_name", "")
            for item in clue_summary.get("preview", [])
            if item.get("avoid")
        ]
        return {
            "stage": stage,
            "winning_directions": [item for item in winning if item],
            "dead_directions": [item for item in dead if item],
            "high_budget_candidates": [current_clue.get("follow_up_experiments", [])] if current_clue else [],
            "attempt_count": len(attempts),
        }
