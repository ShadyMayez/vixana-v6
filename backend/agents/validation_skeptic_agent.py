from __future__ import annotations

from typing import Any


class ValidationSkepticAgent:
    def analyze(
        self,
        validation_strategy: str,
        entity_or_time_clues: dict[str, Any],
        leakage_risk: dict[str, Any],
        error_forensics: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        time_detected = bool(entity_or_time_clues.get("is_time_series")) or bool(entity_or_time_clues.get("datetime_cols"))
        group_risk = bool(leakage_risk.get("requires_group_validation"))
        risk_level = "low"
        alternatives: list[str] = []
        if time_detected and "chronological" not in validation_strategy:
            risk_level = "high"
            alternatives.append("chronological_split")
        if group_risk and "group" not in validation_strategy:
            risk_level = "medium" if risk_level == "low" else risk_level
            alternatives.append("group_kfold")
        return {
            "validation_risk_level": risk_level,
            "split_alternatives": alternatives,
            "leakage_challenges": leakage_risk.get("warnings", []),
            "must_rerun_under_stricter_split": bool(alternatives),
            "error_forensics_summary": (error_forensics or {}).get("error_cluster_hypotheses", []),
        }

