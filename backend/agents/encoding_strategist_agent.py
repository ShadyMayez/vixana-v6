from __future__ import annotations

from typing import Any


class EncodingStrategistAgent:
    def plan(
        self,
        high_cardinality_cols: list[str],
        current_clue: dict[str, Any] | None,
        task_type: str,
        available_models: list[str],
        swarm_stage: str = "stuck_sign",
    ) -> dict[str, Any]:
        if not high_cardinality_cols:
            return {"encoding_tournament": []}
        strategies = ["frequency", "count", "rare_one_hot", "fold_safe_target", "hashing"]
        if "CatBoost" in available_models or "CatBoostRegressor" in available_models:
            strategies.append("catboost_native")
        if swarm_stage == "custom_model_lab":
            strategies.append("neural_embeddings")
        return {
            "encoding_tournament": [
                {
                    "column_group": ", ".join(high_cardinality_cols),
                    "strategies": strategies,
                    "validation_required": "evaluate full pipeline inside validation split or CV",
                    "risk": "target encoding and leave-one-out methods must remain fold-safe",
                    "current_clue": (current_clue or {}).get("change_name", ""),
                    "task_type": task_type,
                }
            ]
        }

