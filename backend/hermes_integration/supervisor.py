from __future__ import annotations

from typing import Any

from .client import HermesClient


class HermesSupervisorReviewer:
    def __init__(self, client: HermesClient | None = None) -> None:
        self.client = client or HermesClient()

    def review_run(
        self,
        *,
        run_id: str,
        dataset_profile: dict[str, Any],
        sherlock_output: dict[str, Any],
        skills_matched: list[dict[str, Any]],
        memory_recalled: list[dict[str, Any]],
        hypotheses_generated: list[dict[str, Any]],
        plateau_events: list[dict[str, Any]],
        finalist_results: list[dict[str, Any]],
        best_candidate: dict[str, Any],
        trace_events: list[dict[str, Any]],
    ) -> dict[str, Any]:
        review = self.client.review(
            "HermesSupervisor",
            "Review the whole Vixana run and suggest future improvements only.",
            {
                "run_id": run_id,
                "dataset_profile": dataset_profile,
                "sherlock_output": sherlock_output,
                "skills_matched": skills_matched,
                "memory_recalled": memory_recalled,
                "hypotheses_generated": hypotheses_generated,
                "plateau_events": plateau_events,
                "finalist_results": finalist_results,
                "best_candidate": best_candidate,
                "trace_events": trace_events[-50:],
            },
        )
        review.setdefault("review", review.get("raw_response", ""))
        review.setdefault("next_cycle_recommendations", list(review.get("suggestions", [])))
        review.setdefault("new_skill_suggestions", list(review.get("skill_ideas", [])))
        review.setdefault("risks", list(review.get("warnings", [])))
        review.setdefault("should_force_nn", False)
        review.setdefault("should_try_physics", False)
        review.setdefault("should_start_new_cycle", False)
        return review
