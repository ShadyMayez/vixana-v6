from __future__ import annotations

from typing import Any


class EscalationPolicy:
    def decide(
        self,
        *,
        current_best: float,
        target: float,
        recent_scores: list[float] | list[dict[str, Any]],
        families_tried: list[str],
        branch_history: list[dict[str, Any]] | None = None,
        risk_flags: list[str] | None = None,
    ) -> str:
        scores = [float(item.get("score", 0.0) if isinstance(item, dict) else item) for item in recent_scores]
        below_target = float(current_best or 0.0) < float(target or 0.0)
        flat = len(scores) >= 3 and max(scores[-3:]) - min(scores[-3:]) < 0.005
        risks = set(risk_flags or [])
        if risks.intersection({"suspected_leakage", "single_target_value", "high_missingness"}):
            return "escalate_to_emergency"
        if below_target and (flat or len(set(families_tried)) >= 3):
            return "escalate_to_advanced"
        if below_target and (risks or branch_history):
            return "escalate_to_medium"
        return "stay"
