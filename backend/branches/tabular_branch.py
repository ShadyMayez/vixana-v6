"""Phase 1 skeleton. Not used by runtime BranchPlanner yet."""

from __future__ import annotations

from typing import Any


class TabularBranch:
    def plan(self, profile: dict[str, Any], arc: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        family = "LightGBM" if arc in {"medium", "advanced"} else "HistGradientBoosting"
        return [{"branch": "tabular", "arc": arc, "action": "train_family", "model_family": family, "protected": False}]

    def execute(self, step: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return {"status": "planned_only", "step": step, "branch": "tabular"}
