from __future__ import annotations

from typing import Any

import pandas as pd


SPORTS_TOKENS = {
    "drafted",
    "position",
    "position_type",
    "player_type",
    "school",
    "height",
    "weight",
    "sprint",
    "vertical",
    "broad",
    "bench",
    "agility",
    "shuttle",
}


class FeatureHypothesisEngine:
    def generate(
        self,
        df: pd.DataFrame,
        target_col: str,
        profile: dict[str, Any],
        sherlock_deduction: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        sherlock_deduction = sherlock_deduction or {}
        columns = {column.lower() for column in df.columns}
        hypotheses: list[dict[str, Any]] = []
        numeric_cols = [col for col in df.columns if col != target_col and pd.api.types.is_numeric_dtype(df[col])]

        if numeric_cols:
            hypotheses.append(
                {
                    "family_id": "missingness_signal",
                    "name": "missingness_signal",
                    "hypothesis": "Missing combine-like values may carry signal about skipped or unavailable drills.",
                    "transformations": [f"add_missing_indicator:{col}" for col in numeric_cols[:12]] + ["add_missing_count_per_row"],
                    "expected_effect": "capture structured missingness rather than erasing it",
                    "risk": "may overfit if missingness is not stable across datasets",
                }
            )

        if SPORTS_TOKENS.intersection(columns):
            hypotheses.append(
                {
                    "family_id": "athletic_composite",
                    "name": "athletic_composite",
                    "hypothesis": "Athletic ratios and composite drill scores may separate drafted vs not drafted better than raw fields alone.",
                    "transformations": [
                        "add_feature:BMI",
                        "add_feature:speed_score",
                        "add_feature:explosion_score",
                        "add_feature:power_score",
                        "add_feature:agility_score",
                        "add_feature:speed_agility_ratio",
                    ],
                    "expected_effect": "surface sports/combine domain structure",
                    "risk": "composite features can amplify noise when raw measurements are sparse",
                }
            )
            hypotheses.append(
                {
                    "family_id": "position_aware_normalization",
                    "name": "position_aware_normalization",
                    "hypothesis": "Combine metrics have different meaning by position and player archetype.",
                    "transformations": [
                        "group_zscore:Position",
                        "group_zscore:Position_Type",
                        "group_frequency:School",
                        "interaction:Player_Type_x_Position",
                    ],
                    "expected_effect": "normalize role-dependent signals and high-cardinality context",
                    "risk": "small position groups can create unstable statistics",
                }
            )

        if "Year" in df.columns:
            hypotheses.append(
                {
                    "family_id": "year_aware_trend",
                    "name": "year_aware_trend",
                    "hypothesis": "Draft behavior and combine context may drift across years.",
                    "transformations": [
                        "add_feature:years_since_min_year",
                        "group_zscore:Year",
                        "interaction:Year_x_Position",
                    ],
                    "expected_effect": "capture temporal drift and cohort effects",
                    "risk": "may overfit if only a few years are present",
                }
            )

        if profile.get("high_cardinality_cols"):
            hypotheses.append(
                {
                    "family_id": "encoding_strategy_tournament",
                    "name": "encoding_strategy_tournament",
                    "hypothesis": "High-cardinality categoricals need systematic encoding experiments instead of one generic encoding.",
                    "transformations": [
                        "test:rare_one_hot",
                        "test:frequency",
                        "test:fold_safe_target",
                        "test:hashing",
                        "test:catboost_native_if_available",
                    ],
                    "expected_effect": "find a stable representation for School / Position-like columns",
                    "risk": "can increase compute cost if too many strategies are evaluated",
                }
            )
            if "school" in columns:
                hypotheses.append(
                    {
                        "family_id": "school_context_interactions",
                        "name": "school_context_interactions",
                        "hypothesis": "School effects may become clearer when paired with role, archetype, and cohort context.",
                        "transformations": [
                            "interaction:School_x_Position",
                            "interaction:School_x_Position_Type",
                            "interaction:School_x_Player_Type",
                            "interaction:School_x_Year",
                            "group_frequency:School_x_Position",
                        ],
                        "expected_effect": "expose school-specific pathways that are hidden in a single global encoding",
                        "risk": "interaction terms can inflate sparsity if the school signal is mostly noise",
                    }
                )

        return hypotheses
