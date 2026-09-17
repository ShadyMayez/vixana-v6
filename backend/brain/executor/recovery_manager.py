from __future__ import annotations

from typing import Any


class RecoveryManager:
    def should_run_advanced_recovery(
        self,
        *,
        executor_profile: str,
        target_score: float,
        best_score: float,
        trained_models: list[dict[str, Any]],
        explicit_stuck: bool = False,
    ) -> dict[str, Any]:
        evaluated = len(trained_models)
        if evaluated <= 0:
            return {"should_run": False, "reason": "no_validated_candidates_yet", "evidence": {"evaluated_candidates": evaluated}}
        if best_score >= target_score:
            return {"should_run": False, "reason": "target_already_met", "evidence": {"best_score": best_score, "target_score": target_score}}

        scores = [float(item.get("score", 0.0) or 0.0) for item in trained_models]
        families = {str(item.get("model_name", "")) for item in trained_models if item.get("model_name")}
        recent = scores[-3:]
        recent_improvement = max(recent) - min(recent) if len(recent) >= 2 else 0.0
        plateau = len(recent) >= 3 and recent_improvement < 0.005
        enough_families = len(families) >= 3
        aggressive = executor_profile in {"aggressive", "debug"}

        evidence = {
            "evaluated_candidates": evaluated,
            "family_count": len(families),
            "recent_improvement": recent_improvement,
            "plateau": plateau,
            "explicit_stuck": explicit_stuck,
            "executor_profile": executor_profile,
            "best_score": best_score,
            "target_score": target_score,
        }
        if evaluated < 3:
            return {"should_run": False, "reason": "not_enough_candidates_for_recovery", "evidence": evidence}
        if plateau or enough_families or explicit_stuck or aggressive:
            reason = "aggressive_profile_target_miss" if aggressive and not (plateau or enough_families or explicit_stuck) else "target_miss_with_recovery_evidence"
            return {"should_run": True, "reason": reason, "evidence": evidence}
        return {"should_run": False, "reason": "target_miss_without_plateau_or_family_evidence", "evidence": evidence}
