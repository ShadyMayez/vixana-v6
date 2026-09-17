from __future__ import annotations

from typing import Any


class StuckSignEscape:
    """Severity classifier for runs that are plateauing below target."""

    def assess(
        self,
        *,
        target_score: float,
        best_score: float,
        baseline_score: float,
        same_family_plateau: bool,
    ) -> dict[str, Any]:
        gap = float(target_score - best_score)
        if best_score < baseline_score + 0.05:
            plateau_level = "emergency"
        elif gap >= 0.15:
            plateau_level = "major"
        elif gap >= 0.05:
            plateau_level = "major"
        elif gap >= 0.01:
            plateau_level = "minor"
        else:
            plateau_level = "near_target"

        if best_score < 0.80 and target_score >= 0.90:
            plateau_level = "major"
        if best_score < 0.75 and same_family_plateau:
            plateau_level = "emergency"

        if plateau_level == "near_target" and gap > 0.03:
            plateau_level = "minor"

        if plateau_level in {"major", "emergency"}:
            diagnosis = "score is far below target and model changes are not enough"
            required_action = "representation_escape"
            should_trigger_search = True
        elif plateau_level == "minor":
            diagnosis = "score improved somewhat but remains meaningfully below target"
            required_action = "feature_and_threshold_refinement"
            should_trigger_search = False
        else:
            diagnosis = "score is close enough to target for small refinements"
            required_action = "minor_refinement"
            should_trigger_search = False

        return {
            "plateau_level": plateau_level,
            "diagnosis": diagnosis,
            "reason": f"best_score {best_score:.4f} is {gap:.4f} below target {target_score:.4f}",
            "required_action": required_action,
            "should_trigger_search": should_trigger_search,
            "gap": gap,
            "baseline_score": baseline_score,
        }
