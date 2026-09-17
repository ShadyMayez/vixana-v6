"""Phase 1 skeleton. Not used by runtime BranchPlanner yet."""

from __future__ import annotations

from typing import Any


class TextBranch:
    def plan(self, profile: dict[str, Any], arc: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        if not profile.get("text_columns"):
            return []
        return [{"branch": "text", "arc": arc, "action": "create_tfidf_or_embedding_features", "protected": False}]

    def execute(self, step: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        return {"status": "skeleton_not_executed", "step": step, "branch": "text"}
