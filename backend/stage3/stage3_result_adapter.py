from __future__ import annotations

from typing import Any, Iterable


def adapt_stage3_results_for_keeper(stage3_results: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Normalize Stage 3 results while preserving keeper-only authority."""

    accepted_for_keeper_review: list[dict[str, Any]] = []
    rejected_candidates: list[dict[str, Any]] = []
    for raw in stage3_results:
        item = dict(raw)
        item["promotion_authority"] = "BestModelKeeper only"
        item["can_promote_directly"] = False
        if bool(item.get("valid_candidate", False)):
            accepted_for_keeper_review.append(item)
        else:
            item.setdefault("status", "trained_or_planned_but_rejected")
            rejected_candidates.append(item)
    return {
        "accepted_for_keeper_review": accepted_for_keeper_review,
        "rejected_candidates": rejected_candidates,
        "promotion_authority": "BestModelKeeper only",
        "stage3_direct_promotion_allowed": False,
    }

