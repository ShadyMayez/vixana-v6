from __future__ import annotations

from typing import Any


class ComplexityBrain:
    def select_arc(
        self,
        profile: dict[str, Any],
        current_best: float,
        target_score: float,
        recent_scores: list[float] | list[dict[str, Any]] | None = None,
        families_tried: list[str] | None = None,
        risk_flags: list[str] | None = None,
        evaluated_finalists: int = 0,
    ) -> dict[str, Any]:
        recent_values = self._score_values(recent_scores or [])
        families = list(dict.fromkeys(families_tried or []))
        risks = set(risk_flags or profile.get("risk_flags", []))
        below_target = float(current_best or 0.0) < float(target_score or 0.0)
        plateau = len(recent_values) >= 3 and max(recent_values[-3:]) - min(recent_values[-3:]) < 0.005
        major_quality_risk = bool(risks.intersection({"suspected_leakage", "single_target_value", "high_missingness"}))
        has_model_evidence = int(evaluated_finalists or 0) > 0 or bool(recent_values) or bool(families)
        poor_score = has_model_evidence and below_target and float(current_best or 0.0) < max(0.15, float(target_score or 0.0) * 0.45)
        if major_quality_risk or poor_score:
            return {
                "arc": "emergency",
                "reason": "Data quality, leakage, label noise, or very low score requires diagnosis before heavier search.",
                "required_actions": ["diagnose_target_quality", "review_leakage", "reframe_if_needed"],
                "blocked_actions": ["blind_heavy_hpo"],
                "escalation_needed": True,
            }
        if below_target and (plateau or len(families) >= 3):
            return {
                "arc": "advanced",
                "reason": "Plateau below target after multiple families or flat recent validation scores.",
                "required_actions": ["force_neural_fallback", "use_memory", "feature_selection", "stacking_probe"],
                "blocked_actions": [],
                "escalation_needed": True,
            }
        if risks.intersection({"moderate_imbalance", "major_imbalance", "moderate_missingness"}) or profile.get("high_cardinality_columns") or profile.get("complexity_score", 0.0) >= 0.35:
            return {
                "arc": "medium",
                "reason": "Moderate data complexity requires robust preprocessing and model-family breadth.",
                "required_actions": ["handle_missingness", "handle_cardinality", "try_boosting"],
                "blocked_actions": [],
                "escalation_needed": False,
            }
        return {
            "arc": "simple",
            "reason": "Clean low-complexity dataset with no plateau evidence.",
            "required_actions": ["simple_baselines", "evidence_backed_training"],
            "blocked_actions": ["heavy_escalation"],
            "escalation_needed": False,
        }

    def _score_values(self, recent_scores: list[float] | list[dict[str, Any]]) -> list[float]:
        values: list[float] = []
        for item in recent_scores:
            try:
                if isinstance(item, dict):
                    values.append(float(item.get("score", 0.0) or 0.0))
                else:
                    values.append(float(item))
            except (TypeError, ValueError):
                continue
        return values
