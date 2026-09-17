from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


COMBINE_NUMERIC_COLUMNS = [
    "Height",
    "Weight",
    "Sprint_40yd",
    "Vertical_Jump",
    "Broad_Jump",
    "Bench_Press_Reps",
    "Agility_3cone",
    "Shuttle",
]

CANONICAL_COLUMN_ALIASES = {
    "Height": ["Height", "height"],
    "Weight": ["Weight", "weight"],
    "Sprint_40yd": ["Sprint_40yd", "sprint_40yd", "Sprint40yd", "sprint40yd"],
    "Vertical_Jump": ["Vertical_Jump", "vertical_jump", "VerticalJump", "verticaljump"],
    "Broad_Jump": ["Broad_Jump", "broad_jump", "BroadJump", "broadjump"],
    "Bench_Press_Reps": ["Bench_Press_Reps", "bench_press_reps", "BenchPressReps", "benchpressreps"],
    "Agility_3cone": ["Agility_3cone", "agility_3cone", "Agility3cone", "agility3cone"],
    "Shuttle": ["Shuttle", "shuttle"],
    "Year": ["Year", "year"],
    "Position": ["Position", "position"],
    "Position_Type": ["Position_Type", "position_type"],
    "Player_Type": ["Player_Type", "player_type"],
    "School": ["School", "school"],
}


@dataclass
class FamilyApplicationResult:
    train_df: pd.DataFrame
    val_df: pd.DataFrame
    created_features: list[str]
    state: dict[str, Any]


class DomainFeatureEngineer:
    def _resolve_aliases(self, frame: pd.DataFrame) -> dict[str, str]:
        resolved: dict[str, str] = {}
        for canonical_name, aliases in CANONICAL_COLUMN_ALIASES.items():
            for alias in aliases:
                if alias in frame.columns:
                    resolved[canonical_name] = alias
                    break
        return resolved

    def apply_family(
        self,
        family_name: str,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
    ) -> FamilyApplicationResult:
        alias_map = self._resolve_aliases(train_df)
        if family_name == "missingness_signal":
            return self._missingness_signal(train_df, val_df, target_col, alias_map)
        if family_name == "athletic_composite":
            return self._athletic_composite(train_df, val_df, target_col, alias_map)
        if family_name == "position_aware_normalization":
            return self._position_aware(train_df, val_df, target_col, alias_map)
        if family_name == "year_aware_trend":
            return self._year_aware(train_df, val_df, target_col, alias_map)
        if family_name == "school_context_interactions":
            return self._school_context_interactions(train_df, val_df, target_col, alias_map)
        return FamilyApplicationResult(train_df.copy(), val_df.copy(), [], {})

    def _missingness_signal(
        self,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        alias_map: dict[str, str],
    ) -> FamilyApplicationResult:
        train = train_df.copy()
        val = val_df.copy()
        created: list[str] = []
        numeric_cols = [col for col in train.columns if col != target_col and pd.api.types.is_numeric_dtype(train[col])]
        for column in numeric_cols:
            feature_name = f"{column}__missing"
            train[feature_name] = train[column].isna().astype(float)
            val[feature_name] = val[column].isna().astype(float)
            created.append(feature_name)

        missing_cols = [alias_map[col] for col in COMBINE_NUMERIC_COLUMNS if col in alias_map]
        train["total_missing_measurements"] = train[missing_cols].isna().sum(axis=1) if missing_cols else 0
        val["total_missing_measurements"] = val[missing_cols].isna().sum(axis=1) if missing_cols else 0
        created.append("total_missing_measurements")

        for group_name, cols in {
            "has_speed_score": [alias_map[col] for col in ["Sprint_40yd"] if col in alias_map],
            "has_explosion_score": [alias_map[col] for col in ["Vertical_Jump", "Broad_Jump"] if col in alias_map],
            "has_agility_score": [alias_map[col] for col in ["Agility_3cone", "Shuttle"] if col in alias_map],
            "all_drills_present": [alias_map[col] for col in COMBINE_NUMERIC_COLUMNS if col in alias_map],
        }.items():
            if not cols:
                continue
            train[group_name] = train[cols].notna().all(axis=1).astype(float)
            val[group_name] = val[cols].notna().all(axis=1).astype(float)
            created.append(group_name)
        return FamilyApplicationResult(train, val, created, {})

    def _athletic_composite(
        self,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        alias_map: dict[str, str],
    ) -> FamilyApplicationResult:
        train = train_df.copy()
        val = val_df.copy()
        created: list[str] = []

        def safe_div(frame: pd.DataFrame, num: str, den: str) -> pd.Series:
            return pd.to_numeric(frame[num], errors="coerce") / pd.to_numeric(frame[den], errors="coerce").replace(0, np.nan)

        if {"Height", "Weight"}.issubset(alias_map):
            height_col = alias_map["Height"]
            weight_col = alias_map["Weight"]
            for frame in (train, val):
                frame["BMI"] = pd.to_numeric(frame[weight_col], errors="coerce") / ((pd.to_numeric(frame[height_col], errors="coerce") / 100.0).replace(0, np.nan) ** 2)
                frame["height_weight_ratio"] = safe_div(frame, height_col, weight_col)
            created.extend(["BMI", "height_weight_ratio"])
        if {"Weight", "Sprint_40yd"}.issubset(alias_map):
            weight_col = alias_map["Weight"]
            sprint_col = alias_map["Sprint_40yd"]
            for frame in (train, val):
                frame["speed_score"] = safe_div(frame, weight_col, sprint_col)
            created.append("speed_score")
        if {"Vertical_Jump", "Broad_Jump"}.issubset(alias_map):
            vertical_col = alias_map["Vertical_Jump"]
            broad_col = alias_map["Broad_Jump"]
            for frame in (train, val):
                frame["explosion_score"] = pd.to_numeric(frame[vertical_col], errors="coerce") + pd.to_numeric(frame[broad_col], errors="coerce")
            created.append("explosion_score")
        if {"Bench_Press_Reps", "Weight"}.issubset(alias_map):
            bench_col = alias_map["Bench_Press_Reps"]
            weight_col = alias_map["Weight"]
            for frame in (train, val):
                frame["power_score"] = pd.to_numeric(frame[bench_col], errors="coerce") * pd.to_numeric(frame[weight_col], errors="coerce")
            created.append("power_score")
        if {"Agility_3cone", "Shuttle"}.issubset(alias_map):
            agility_col = alias_map["Agility_3cone"]
            shuttle_col = alias_map["Shuttle"]
            for frame in (train, val):
                frame["agility_score"] = pd.to_numeric(frame[agility_col], errors="coerce") + pd.to_numeric(frame[shuttle_col], errors="coerce")
                frame["speed_agility_ratio"] = safe_div(frame, alias_map["Sprint_40yd"], shuttle_col) if "Sprint_40yd" in alias_map else np.nan
            created.extend(["agility_score", "speed_agility_ratio"])
        return FamilyApplicationResult(train, val, created, {})

    def _position_aware(
        self,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        alias_map: dict[str, str],
    ) -> FamilyApplicationResult:
        train = train_df.copy()
        val = val_df.copy()
        created: list[str] = []
        state: dict[str, Any] = {"group_stats": {}}
        group_cols = [col for col in ["Position", "Position_Type", "Player_Type"] if col in alias_map]
        numeric_cols = [col for col in COMBINE_NUMERIC_COLUMNS if col in alias_map]
        for group_canonical in group_cols:
            group_col = alias_map[group_canonical]
            for numeric_canonical in numeric_cols:
                numeric_col = alias_map[numeric_canonical]
                stats = train.groupby(group_col)[numeric_col].agg(["mean", "std"]).replace(0, np.nan)
                state["group_stats"][(group_col, numeric_col)] = stats
                feature_name = f"{numeric_canonical}__z_by_{group_canonical}"
                train = self._apply_group_z(train, group_col, numeric_col, stats, feature_name)
                val = self._apply_group_z(val, group_col, numeric_col, stats, feature_name)
                created.append(feature_name)
            freq_name = f"{group_canonical}__frequency"
            freqs = train[group_col].astype(str).value_counts(normalize=True)
            state[f"{group_col}_freq"] = freqs
            train[freq_name] = train[group_col].astype(str).map(freqs).fillna(0.0)
            val[freq_name] = val[group_col].astype(str).map(freqs).fillna(0.0)
            created.append(freq_name)
        if {"Player_Type", "Position"}.issubset(alias_map):
            player_col = alias_map["Player_Type"]
            position_col = alias_map["Position"]
            for frame in (train, val):
                frame["Player_Type_x_Position"] = frame[player_col].astype(str) + "__" + frame[position_col].astype(str)
            created.append("Player_Type_x_Position")
        if {"Position_Type", "Position"}.issubset(alias_map):
            position_type_col = alias_map["Position_Type"]
            position_col = alias_map["Position"]
            for frame in (train, val):
                frame["Position_Type_x_Position"] = frame[position_type_col].astype(str) + "__" + frame[position_col].astype(str)
            created.append("Position_Type_x_Position")
        return FamilyApplicationResult(train, val, created, state)

    def _year_aware(
        self,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        alias_map: dict[str, str],
    ) -> FamilyApplicationResult:
        train = train_df.copy()
        val = val_df.copy()
        created: list[str] = []
        if "Year" not in alias_map:
            return FamilyApplicationResult(train, val, created, {})
        year_col = alias_map["Year"]
        min_year = pd.to_numeric(train[year_col], errors="coerce").min()
        for frame in (train, val):
            frame["years_since_min_year"] = pd.to_numeric(frame[year_col], errors="coerce") - min_year
        created.append("years_since_min_year")
        if "Position" in alias_map:
            position_col = alias_map["Position"]
            for frame in (train, val):
                frame["Year_x_Position"] = frame[year_col].astype(str) + "__" + frame[position_col].astype(str)
            created.append("Year_x_Position")
        return FamilyApplicationResult(train, val, created, {"min_year": float(min_year) if pd.notna(min_year) else None})

    def _school_context_interactions(
        self,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        alias_map: dict[str, str],
    ) -> FamilyApplicationResult:
        train = train_df.copy()
        val = val_df.copy()
        created: list[str] = []
        if "School" not in alias_map:
            return FamilyApplicationResult(train, val, created, {})

        school_col = alias_map["School"]
        context_columns = [canonical for canonical in ["Position", "Position_Type", "Player_Type", "Year"] if canonical in alias_map]
        for context_name in context_columns:
            context_col = alias_map[context_name]
            feature_name = f"School_x_{context_name}"
            for frame in (train, val):
                frame[feature_name] = frame[school_col].astype(str) + "__" + frame[context_col].astype(str)
            created.append(feature_name)

        if "Position" in alias_map:
            position_col = alias_map["Position"]
            school_position = train.groupby([school_col, position_col]).size().rename("school_position_count")
            school_position_total = train.groupby(school_col).size().rename("school_total_count")
            school_position_rate = (
                school_position.reset_index()
                .merge(school_position_total.reset_index(), on=school_col, how="left")
            )
            school_position_rate["school_position_share"] = school_position_rate["school_position_count"] / school_position_rate["school_total_count"].replace(0, np.nan)
            lookup = school_position_rate.set_index([school_col, position_col])["school_position_share"]
            train["School__Position_share"] = [
                float(lookup.get((school, position), 0.0))
                for school, position in zip(train[school_col].astype(str), train[position_col].astype(str), strict=False)
            ]
            val["School__Position_share"] = [
                float(lookup.get((school, position), 0.0))
                for school, position in zip(val[school_col].astype(str), val[position_col].astype(str), strict=False)
            ]
            created.append("School__Position_share")

        return FamilyApplicationResult(train, val, created, {})

    def _apply_group_z(
        self,
        frame: pd.DataFrame,
        group_col: str,
        numeric_col: str,
        stats: pd.DataFrame,
        feature_name: str,
    ) -> pd.DataFrame:
        enriched = frame[[group_col, numeric_col]].copy()
        enriched = enriched.join(stats, on=group_col, rsuffix="_stat")
        values = pd.to_numeric(enriched[numeric_col], errors="coerce")
        frame[feature_name] = (values - enriched["mean"]) / enriched["std"].replace(0, np.nan)
        return frame
