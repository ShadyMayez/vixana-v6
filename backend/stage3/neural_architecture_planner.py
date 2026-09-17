from __future__ import annotations

from typing import Any


def plan_neural_architectures(profile: dict[str, Any]) -> list[dict[str, Any]]:
    row_count = int(profile.get("row_count", profile.get("rows", 0)) or 0)
    small_data = row_count > 0 and row_count < 1000
    return [
        {
            "architecture": "custom_mlp",
            "enabled": not small_data,
            "reason": "Use only when dataset size supports neural regularization.",
            "promotion_authority": "BestModelKeeper only",
        },
        {
            "architecture": "entity_embedding_mlp",
            "enabled": not small_data,
            "reason": "Useful for high-cardinality categorical profiles after Stage 3 gate.",
            "promotion_authority": "BestModelKeeper only",
        },
    ]

