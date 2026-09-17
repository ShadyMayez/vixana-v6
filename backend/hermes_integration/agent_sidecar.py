from __future__ import annotations

from typing import Any

from .client import HermesClient


class HermesAgentSidecar:
    def __init__(self, client: HermesClient | None = None) -> None:
        self.client = client or HermesClient()

    def review_sherlock_output(self, profile: dict[str, Any], sherlock_reasoning: dict[str, Any]) -> dict[str, Any]:
        return self.client.review("SherlockAgent", "Review dataset profile and Sherlock deductions.", {"profile": profile, "sherlock": sherlock_reasoning})

    def review_physics_math_features(
        self,
        profile: dict[str, Any],
        added_features: list[str],
        score_impact: float | None = None,
    ) -> dict[str, Any]:
        return self.client.review(
            "PhysicsMathAgent",
            "Review physics/math feature usefulness.",
            {"profile": profile, "added_features": added_features, "score_impact": score_impact},
        )

    def review_hypotheses(
        self,
        profile: dict[str, Any],
        hypotheses: list[dict[str, Any]],
        memory_matches: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return self.client.review(
            "HypothesisOrchestrator",
            "Review generated hypotheses and memory matches.",
            {"profile": profile, "hypotheses": hypotheses, "memory_matches": memory_matches},
        )

    def review_plateau_event(
        self,
        state: dict[str, Any],
        plateau_event: dict[str, Any],
        recent_scores: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return self.client.review(
            "PlateauAwareness",
            "Review stuck or plateau event.",
            {"state": self._state_summary(state), "plateau_event": plateau_event, "recent_scores": recent_scores},
        )

    def review_nn_plan(self, profile: dict[str, Any], current_best: float, target_score: float) -> dict[str, Any]:
        return self.client.review(
            "CustomModelArchitectAgent",
            "Review forced neural fallback plan.",
            {"profile": profile, "current_best": current_best, "target_score": target_score},
        )

    def review_final_cycle(self, cycle_summary: dict[str, Any], best_candidate: dict[str, Any]) -> dict[str, Any]:
        return self.client.review(
            "VixanaFinalCycle",
            "Review final cycle summary without changing export authority.",
            {"cycle_summary": cycle_summary, "best_candidate": best_candidate},
        )

    def _state_summary(self, state: dict[str, Any]) -> dict[str, Any]:
        return {
            "stage": state.get("stage"),
            "accuracy_so_far": state.get("accuracy_so_far"),
            "best_score": state.get("best_score"),
            "best_model_name": state.get("best_model_name"),
            "target_score": state.get("target_score"),
            "active_swarm_stage": state.get("active_swarm_stage"),
            "lean_tabular_mode": state.get("lean_tabular_mode"),
            "evaluated_finalists": state.get("evaluated_finalists"),
            "validation_score_history": state.get("validation_score_history", [])[-5:],
        }
