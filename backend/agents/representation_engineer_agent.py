from __future__ import annotations

from typing import Any


class RepresentationEngineerAgent:
    def plan(
        self,
        sherlock_deduction: dict[str, Any],
        clue_summary: dict[str, Any],
        profile: dict[str, Any],
        recent_failed_directions: list[str],
    ) -> dict[str, Any]:
        families: list[dict[str, Any]] = []
        missing_features = sherlock_deduction.get("feature_engineering_hypotheses", [])
        if profile.get("missing_cols_over_threshold_count") or any("missing" in str(item).lower() for item in missing_features):
            families.append(
                {
                    "family": "missingness_signal",
                    "why": "Missingness clues are present and may encode selection or participation effects.",
                    "features": ["missing_indicators", "total_missing_measurements", "no_drills_present"],
                    "expected_lift": "medium",
                    "risk": "dataset-specific missingness can overfit",
                }
            )
        if profile.get("high_cardinality_cols"):
            families.append(
                {
                    "family": "categorical_representation",
                    "why": "High-cardinality categoricals remain a primary signal source.",
                    "features": ["school_frequency", "position_frequency", "rare_category_grouping"],
                    "expected_lift": "high",
                    "risk": "unsafe target encoding can leak if not cross-fitted",
                }
            )
        if any(token in " ".join(profile.get("categorical_cols", [])).lower() for token in ["position", "player", "school"]):
            families.append(
                {
                    "family": "group_normalized_domain_features",
                    "why": "Entity/role context suggests position-aware normalization could help.",
                    "features": ["position_group_zscores", "player_type_position_interactions", "school_frequency"],
                    "expected_lift": "medium",
                    "risk": "small groups may be unstable",
                }
            )
        if clue_summary.get("current_clue", {}).get("change_type") == "feature_engineering":
            families.insert(
                0,
                {
                    "family": clue_summary["current_clue"].get("change_name", "clue_follow_up"),
                    "why": "This feature direction already produced a useful validation jump.",
                    "features": clue_summary["current_clue"].get("next_deeper_questions", []),
                    "expected_lift": "high",
                    "risk": "could be a false clue if validation is weak",
                },
            )
        filtered = [family for family in families if family["family"] not in recent_failed_directions]
        return {"feature_families_to_try": filtered[:5]}

