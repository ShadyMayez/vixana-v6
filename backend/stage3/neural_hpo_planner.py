from __future__ import annotations

from typing import Any


def plan_neural_hpo_budget(profile: dict[str, Any], budget_remaining: float) -> dict[str, Any]:
    return {
        "max_trials": 0 if budget_remaining <= 0 else min(8, max(1, int(budget_remaining // 60))),
        "regularization_required": True,
        "early_stopping_required": True,
        "profile_summary": {
            "task_type": profile.get("task_type"),
            "row_count": profile.get("row_count", profile.get("rows")),
            "feature_count": profile.get("feature_count", profile.get("columns")),
        },
        "promotion_authority": "BestModelKeeper only",
    }

