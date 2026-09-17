from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


class ComparisonReporter:
    def build_model_comparison(self, candidates: list[dict[str, Any]], best_model_name: str, best_score: float) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        for index, item in enumerate(candidates, start=1):
            accepted = bool(item.get("accepted_by_keeper", False))
            rows.append(
                {
                    "rank_observed": index,
                    "model_name": item.get("model_name", ""),
                    "score": float(item.get("score", 0.0) or 0.0),
                    "source": item.get("source", ""),
                    "accepted_by_keeper": accepted,
                    "decision": "promoted" if accepted else "rejected_lower_than_keeper",
                    "reason": "accepted_by_best_model_keeper" if accepted else "trained_but_not_promoted_because_score_was_lower",
                    "elapsed_seconds": float(item.get("elapsed_seconds", 0.0) or 0.0),
                }
            )
        return {
            "best_model_name": best_model_name,
            "best_score": float(best_score or 0.0),
            "candidate_count": len(rows),
            "candidates": rows,
        }

    def build_tool_decisions(
        self,
        *,
        executor_profile: str,
        tool_decisions: list[dict[str, Any]],
        recovery_actions: list[dict[str, Any]],
        disabled_branches: list[dict[str, Any]],
        skill_usage: dict[str, Any],
        kb_usage: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "executor_profile": executor_profile,
            "tool_decisions": tool_decisions,
            "recovery_actions": recovery_actions,
            "disabled_branches": disabled_branches,
            "skill_usage": skill_usage,
            "kb_usage": kb_usage,
        }

    def write_json(self, path: Path, payload: dict[str, Any]) -> None:
        path.write_text(json.dumps(payload, indent=2, default=_json_default), encoding="utf-8")
