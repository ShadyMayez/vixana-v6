"""Phase 1 skeleton. Not used by runtime BranchPlanner yet."""

from __future__ import annotations

from typing import Any


class TimeSeriesBranch:
    def plan(self, profile: dict[str, Any], arc: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        if not profile.get("datetime_columns"):
            return []
        return [{"branch": "timeseries", "arc": arc, "action": "create_lag_rolling_calendar_features", "protected": False}]

    def execute(self, step: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return {"status": "skeleton_not_executed", "step": step, "branch": "timeseries"}
