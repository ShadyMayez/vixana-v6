"""Phase 1 skeleton. Not used by runtime BranchPlanner yet."""

from __future__ import annotations

from typing import Any


class DirtyDataBranch:
    def plan(self, profile: dict[str, Any], arc: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        risk_flags = set(profile.get("risk_flags", []))
        if not risk_flags:
            return []
        return [{"branch": "dirty_data", "arc": arc, "action": "repair_data_quality", "risk_flags": sorted(risk_flags), "protected": True}]

    def execute(self, step: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return {"status": "skeleton_not_executed", "step": step, "branch": "dirty_data"}
