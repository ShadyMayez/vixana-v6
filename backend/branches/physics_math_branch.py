"""Phase 1 skeleton. Not used by runtime BranchPlanner yet."""

from __future__ import annotations

from typing import Any


class PhysicsMathBranch:
    def plan(self, profile: dict[str, Any], arc: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        if "physics_math" not in profile.get("modalities", []):
            return []
        return [{"branch": "physics_math", "arc": arc, "action": "add_physics_features", "protected": True}]

    def execute(self, step: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return {"status": "planned_only", "step": step, "branch": "physics_math"}
