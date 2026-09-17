"""Phase 1 skeleton. Not used by runtime BranchPlanner yet."""

from __future__ import annotations

from typing import Any


class MultimodalBranch:
    def plan(self, profile: dict[str, Any], arc: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        if "multimodal" not in profile.get("modalities", []):
            return []
        return [{"branch": "multimodal", "arc": arc, "action": "combine_modality_features", "protected": False}]

    def execute(self, step: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return {"status": "skeleton_not_executed", "step": step, "branch": "multimodal"}
