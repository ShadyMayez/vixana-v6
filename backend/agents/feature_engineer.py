from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from pandas.api.types import is_numeric_dtype
from sklearn.compose import ColumnTransformer
from sklearn.decomposition import PCA
from sklearn.feature_selection import SelectKBest, f_classif, f_regression
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import (
    MinMaxScaler,
    Normalizer,
    OneHotEncoder,
    OrdinalEncoder,
    PowerTransformer,
    QuantileTransformer,
    RobustScaler,
    StandardScaler,
    TargetEncoder,
)

from backend.preprocessing.column_policy import evaluate_column_policy


def _stable_hash_bucket(value: Any, bucket_count: int = 2048) -> float:
    digest = hashlib.blake2b(str(value).encode("utf-8"), digest_size=8).digest()
    bucket = int.from_bytes(digest, byteorder="big", signed=False) % bucket_count
    return float(bucket)


@dataclass
class FeatureBundle:
    scaler: Pipeline | None = None
    feature_names: list[str] = field(default_factory=list)
    transformed_frame: pd.DataFrame | None = None
    column_policy: dict[str, Any] = field(default_factory=dict)
    prepared_columns: list[str] = field(default_factory=list)
    dropped_columns: list[str] = field(default_factory=list)
    raw_state: dict[str, Any] = field(default_factory=dict)


class FeatureEngineer:
    def __init__(self) -> None:
        self.bundle = FeatureBundle()

    def fit_transform(
        self,
        profile: dict[str, Any],
        df: pd.DataFrame,
        target_col: str,
        preprocessor: str = "auto_pipeline",
        time_series_profile: dict[str, Any] | None = None,
        allow_id_features: bool = False,
    ) -> tuple[pd.DataFrame, pd.Series, list[str], FeatureBundle]:
        X = df.drop(columns=[target_col]).copy()
        y = df[target_col].copy()
        policy = self._resolve_policy(profile, X, y, allow_id_features=allow_id_features)
        prepared_X, raw_state = self.prepare_raw_frame(
            X,
            profile,
            time_series_profile=time_series_profile,
            drop_columns=policy["drop_columns"],
            fit=True,
        )
        pipeline = self._get_preprocessing_pipeline(
            preprocessor,
            prepared_X,
            y,
            profile,
            column_policy=policy,
        )
        fit_y = y.astype(str) if profile["task_type"] == "classification" else y
        transformed = pipeline.fit_transform(prepared_X, fit_y)
        if hasattr(transformed, "toarray"):
            transformed = transformed.toarray()
        feature_names = list(pipeline.get_feature_names_out())

        self.bundle.scaler = pipeline
        self.bundle.feature_names = feature_names
        self.bundle.column_policy = policy
        self.bundle.prepared_columns = list(prepared_X.columns)
        self.bundle.dropped_columns = list(policy["drop_columns"])
        self.bundle.raw_state = raw_state
        self.bundle.transformed_frame = pd.DataFrame(transformed, columns=feature_names).replace([np.inf, -np.inf], 0).fillna(0)
        return self.bundle.transformed_frame, y, feature_names, self.bundle

    def transform(
        self,
        profile: dict[str, Any],
        df: pd.DataFrame,
        target_col: str,
        bundle: FeatureBundle,
        time_series_profile: dict[str, Any] | None = None,
    ) -> tuple[pd.DataFrame, pd.Series]:
        if bundle.scaler is None:
            raise ValueError("Feature bundle is missing a fitted preprocessing pipeline.")
        X = df.drop(columns=[target_col]).copy()
        y = df[target_col].copy()
        prepared_X, _ = self.prepare_raw_frame(
            X,
            profile,
            time_series_profile=time_series_profile,
            drop_columns=bundle.dropped_columns,
            fit=False,
            state=bundle.raw_state,
        )
        transformed = bundle.scaler.transform(prepared_X)
        if hasattr(transformed, "toarray"):
            transformed = transformed.toarray()
        frame = pd.DataFrame(transformed, columns=bundle.feature_names).replace([np.inf, -np.inf], 0).fillna(0)
        return frame, y

    def _resolve_policy(
        self,
        profile: dict[str, Any],
        X: pd.DataFrame,
        y: pd.Series,
        *,
        allow_id_features: bool,
    ) -> dict[str, Any]:
        policy_keys = {
            "drop_columns",
            "keep_columns",
            "warnings",
            "id_like_columns",
            "possible_leakage_columns",
            "requires_group_validation",
            "group_columns",
            "high_cardinality_strategy",
            "metadata_columns",
        }
        if policy_keys.issubset(profile.keys()):
            resolved = {key: profile.get(key) for key in policy_keys}
            resolved.setdefault("drop_columns", [])
            resolved.setdefault("keep_columns", [])
            resolved.setdefault("warnings", [])
            resolved.setdefault("id_like_columns", [])
            resolved.setdefault("possible_leakage_columns", [])
            resolved.setdefault("requires_group_validation", False)
            resolved.setdefault("group_columns", [])
            resolved.setdefault("high_cardinality_strategy", {})
            resolved.setdefault("metadata_columns", [])
            return resolved
        return evaluate_column_policy(X, y, allow_id_features=allow_id_features).to_dict()

    def prepare_raw_frame(
        self,
        X: pd.DataFrame,
        profile: dict[str, Any],
        time_series_profile: dict[str, Any] | None = None,
        drop_columns: list[str] | None = None,
        fit: bool = False,
        state: dict[str, Any] | None = None,
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        time_series_profile = time_series_profile or {}
        state = {} if state is None else dict(state)
        working = X.copy()
        for column in drop_columns or []:
            working = working.drop(columns=[column], errors="ignore")

        strategy_map = dict(profile.get("high_cardinality_strategy", {}))
        frequency_maps = dict(state.get("frequency_maps", {}))
        count_maps = dict(state.get("count_maps", {}))

        if fit:
            datetime_columns = [column for column in profile.get("datetime_cols", []) if column in working.columns]
            time_column = time_series_profile.get("time_column")
            if time_column and time_column in working.columns and time_column not in datetime_columns:
                datetime_columns.append(time_column)
            state["datetime_columns"] = datetime_columns
        datetime_columns = state.get("datetime_columns", [])

        for column in datetime_columns:
            if column not in working.columns:
                working[column] = pd.NaT
            parsed = pd.to_datetime(working[column], errors="coerce")
            working[f"{column}_year"] = parsed.dt.year
            working[f"{column}_month"] = parsed.dt.month
            working[f"{column}_day"] = parsed.dt.day
            working[f"{column}_weekday"] = parsed.dt.weekday
            working[f"{column}_is_weekend"] = parsed.dt.weekday.isin([5, 6]).astype(float)
            if time_series_profile.get("time_column") == column:
                working[f"{column}_trend_index"] = np.arange(len(working))
            working = working.drop(columns=[column], errors="ignore")

        working = self._add_competition_features(working, profile, fit=fit, state=state)

        if fit:
            for column, strategy in strategy_map.items():
                if column not in working.columns:
                    continue
                if strategy == "frequency":
                    freqs = working[column].astype(str).value_counts(normalize=True)
                    frequency_maps[column] = freqs.to_dict()
                    working[column] = working[column].astype(str).map(freqs).fillna(0.0)
                elif strategy == "count":
                    counts = working[column].astype(str).value_counts(normalize=False)
                    count_maps[column] = counts.to_dict()
                    working[column] = working[column].astype(str).map(counts).fillna(0.0)
                elif strategy == "hashing":
                    working[column] = working[column].astype(str).map(lambda value: _stable_hash_bucket(value)).astype(float)
            state["frequency_maps"] = frequency_maps
            state["count_maps"] = count_maps
        else:
            for column, strategy in strategy_map.items():
                if column not in working.columns:
                    continue
                if strategy == "frequency":
                    freqs = frequency_maps.get(column, {})
                    working[column] = working[column].astype(str).map(freqs).fillna(0.0)
                elif strategy == "count":
                    counts = count_maps.get(column, {})
                    working[column] = working[column].astype(str).map(counts).fillna(0.0)
                elif strategy == "hashing":
                    working[column] = working[column].astype(str).map(lambda value: _stable_hash_bucket(value)).astype(float)

        if fit:
            state["prepared_columns"] = list(working.columns)
            state["numeric_cols"] = [col for col in working.columns if is_numeric_dtype(working[col])]
            state["categorical_cols"] = [col for col in working.columns if col not in state["numeric_cols"]]

        for col in state.get("numeric_cols", []):
            if col in working.columns:
                working[col] = pd.to_numeric(working[col], errors="coerce").astype(float)

        for col in state.get("categorical_cols", []):
            if col in working.columns:
                working[col] = working[col].astype(object).where(working[col].notna(), np.nan)

        for column in state.get("prepared_columns", []):
            if column not in working.columns:
                working[column] = np.nan
        if state.get("prepared_columns"):
            working = working[state["prepared_columns"]]
        return working, state

    def _add_competition_features(
        self,
        working: pd.DataFrame,
        profile: dict[str, Any],
        *,
        fit: bool,
        state: dict[str, Any],
    ) -> pd.DataFrame:
        competition_mode = self._should_enable_competition_features(working, profile)
        state["competition_mode"] = competition_mode
        if not competition_mode:
            return working

        enriched = working.copy()
        numeric_cols = [col for col in enriched.columns if is_numeric_dtype(enriched[col])]
        numeric_feature_cols = [col for col in numeric_cols if col.lower() not in {"id"}]
        combine_candidates = [
            col
            for col in numeric_feature_cols
            if any(
                token in col.lower()
                for token in (
                    "age",
                    "height",
                    "weight",
                    "sprint",
                    "40",
                    "vertical",
                    "bench",
                    "broad",
                    "agility",
                    "shuttle",
                    "phys_",
                )
            )
        ]
        selected_numeric = combine_candidates[:10] if combine_candidates else numeric_feature_cols[:10]
        categorical_lookup = {col.lower(): col for col in enriched.columns if not is_numeric_dtype(enriched[col])}
        position_col = categorical_lookup.get("position")
        school_col = categorical_lookup.get("school")
        year_col = next((col for col in enriched.columns if col.lower() == "year"), None)

        missing_sources = [col for col in selected_numeric if col in enriched.columns]
        if missing_sources:
            enriched["comp_total_missing_measurements"] = enriched[missing_sources].isna().sum(axis=1).astype(float)
            enriched["comp_missing_share"] = enriched[missing_sources].isna().mean(axis=1).astype(float)

        if school_col and school_col in enriched.columns:
            school_frequency = enriched[school_col].astype(str).fillna("__MISSING__").value_counts(normalize=True)
            enriched["comp_school_frequency"] = enriched[school_col].astype(str).map(school_frequency).fillna(0.0)

        if position_col and school_col and position_col in enriched.columns and school_col in enriched.columns:
            enriched["comp_school_position"] = enriched[school_col].astype(str) + "__" + enriched[position_col].astype(str)
        if position_col and year_col and position_col in enriched.columns and year_col in enriched.columns:
            enriched["comp_position_year"] = enriched[position_col].astype(str) + "__" + enriched[year_col].astype(str)

        if fit:
            rank_maps: dict[str, dict[str, float]] = {}
            position_stats: dict[str, dict[str, dict[str, float]]] = {}
            for col in selected_numeric:
                series = pd.to_numeric(enriched[col], errors="coerce")
                if series.notna().sum() < 5:
                    continue
                rank_maps[col] = series.rank(pct=True).fillna(0.5).to_dict()
                enriched[f"comp_{col}_pct_rank"] = series.rank(pct=True).fillna(0.5).astype(float)
                if position_col and position_col in enriched.columns:
                    grouped = pd.DataFrame({"value": series, "group": enriched[position_col].astype(str)})
                    stats = grouped.groupby("group")["value"].agg(["mean", "std"])
                    position_stats[col] = {
                        str(idx): {
                            "mean": float(row["mean"]) if pd.notna(row["mean"]) else 0.0,
                            "std": float(row["std"]) if pd.notna(row["std"]) and float(row["std"]) > 1e-9 else 1.0,
                        }
                        for idx, row in stats.iterrows()
                    }
                    merged = grouped["group"].map({k: v["mean"] for k, v in position_stats[col].items()}).fillna(series.median())
                    std = grouped["group"].map({k: v["std"] for k, v in position_stats[col].items()}).fillna(1.0)
                    enriched[f"comp_{col}_pos_zscore"] = ((series - merged) / std).fillna(0.0).astype(float)
            state["competition_selected_numeric"] = selected_numeric
            state["competition_position_stats"] = position_stats
        else:
            selected_numeric = list(state.get("competition_selected_numeric", selected_numeric))
            position_stats = dict(state.get("competition_position_stats", {}))
            for col in selected_numeric:
                if col not in enriched.columns:
                    continue
                series = pd.to_numeric(enriched[col], errors="coerce")
                if series.notna().sum() < 1:
                    continue
                enriched[f"comp_{col}_pct_rank"] = series.rank(pct=True).fillna(0.5).astype(float)
                if position_col and position_col in enriched.columns and col in position_stats:
                    group_stats = position_stats[col]
                    group_key = enriched[position_col].astype(str)
                    mean = group_key.map({k: v["mean"] for k, v in group_stats.items()}).fillna(series.median())
                    std = group_key.map({k: v["std"] for k, v in group_stats.items()}).fillna(1.0)
                    enriched[f"comp_{col}_pos_zscore"] = ((series - mean) / std).fillna(0.0).astype(float)

        return enriched

    def _should_enable_competition_features(self, working: pd.DataFrame, profile: dict[str, Any]) -> bool:
        if str(profile.get("task_type", "")).lower() != "classification":
            return False
        columns_lower = {col.lower() for col in working.columns}
        sports_markers = {"school", "position", "player_type", "position_type", "sprint_40yd", "vertical_jump", "broad_jump", "shuttle"}
        marker_count = len(columns_lower & sports_markers)
        high_card_cols = {str(col).lower() for col in profile.get("high_cardinality_cols", [])}
        if bool(profile.get("competition_mode")):
            return True
        return marker_count >= 4 and ("school" in columns_lower or "school" in high_card_cols)

    def _get_preprocessing_pipeline(
        self,
        preprocessor_name: str,
        X: pd.DataFrame,
        y: pd.Series,
        profile: dict[str, Any],
        column_policy: dict[str, Any] | None = None,
    ) -> Pipeline:
        from .hypothesis_orchestrator import LEGACY_PREPROCESSOR_ALIASES, PREPROCESSING_STRATEGIES

        policy = column_policy or evaluate_column_policy(X, y).to_dict()
        canonical_name = LEGACY_PREPROCESSOR_ALIASES.get(preprocessor_name, preprocessor_name)
        strategy = PREPROCESSING_STRATEGIES.get(canonical_name) or PREPROCESSING_STRATEGIES.get("auto_pipeline", {})
        numeric_cols = [column for column in X.columns if is_numeric_dtype(X[column])]
        categorical_cols = [column for column in X.columns if column not in numeric_cols]

        transformers = []

        numeric_steps: list[tuple[str, Any]] = [("imputer", SimpleImputer(strategy="median"))]
        scaler_name = strategy.get("scaler")
        if scaler_name == "StandardScaler":
            numeric_steps.append(("scaler", StandardScaler()))
        elif scaler_name == "RobustScaler":
            numeric_steps.append(("scaler", RobustScaler()))
        elif scaler_name == "MinMaxScaler":
            numeric_steps.append(("scaler", MinMaxScaler()))
        elif scaler_name == "QuantileTransformer":
            numeric_steps.append(("scaler", QuantileTransformer(n_quantiles=min(1000, max(len(X), 10)), random_state=42)))
        elif scaler_name == "PowerTransformer":
            numeric_steps.append(("scaler", PowerTransformer()))
        elif scaler_name == "Normalizer":
            numeric_steps.append(("scaler", Normalizer()))
        if numeric_cols:
            transformers.append(("num", Pipeline(numeric_steps), numeric_cols))

        low_card: list[str] = []
        rare_one_hot: list[str] = []
        target_card: list[str] = []
        ordinal_card: list[str] = []
        for column in categorical_cols:
            strategy_name = policy.get("high_cardinality_strategy", {}).get(column, "one_hot")
            if strategy_name == "one_hot":
                low_card.append(column)
            elif strategy_name == "rare_one_hot":
                rare_one_hot.append(column)
            elif strategy_name == "target":
                target_card.append(column)
            elif strategy_name == "ordinal":
                ordinal_card.append(column)
            elif strategy_name == "frequency":
                target_card.append(column)
            elif X[column].nunique(dropna=True) <= 100:
                target_card.append(column)
            else:
                ordinal_card.append(column)

        if low_card:
            transformers.append(
                (
                    "cat_low",
                    Pipeline(
                        [
                            ("imputer", SimpleImputer(strategy="most_frequent")),
                            ("encoder", OneHotEncoder(sparse_output=False, handle_unknown="ignore")),
                        ]
                    ),
                    low_card,
                )
            )
        if rare_one_hot:
            transformers.append(
                (
                    "cat_rare",
                    Pipeline(
                        [
                            ("imputer", SimpleImputer(strategy="most_frequent")),
                            ("encoder", OneHotEncoder(sparse_output=False, handle_unknown="infrequent_if_exist", min_frequency=max(2, int(len(X) * 0.01)))),
                        ]
                    ),
                    rare_one_hot,
                )
            )
        if target_card:
            transformers.append(
                (
                    "cat_target",
                    Pipeline(
                        [
                            ("imputer", SimpleImputer(strategy="most_frequent")),
                            ("encoder", TargetEncoder(cv=5, random_state=42)),
                        ]
                    ),
                    target_card,
                )
            )
        if ordinal_card:
            transformers.append(
                (
                    "cat_ordinal",
                    Pipeline(
                        [
                            ("imputer", SimpleImputer(strategy="most_frequent")),
                            ("encoder", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)),
                        ]
                    ),
                    ordinal_card,
                )
            )

        encoder = ColumnTransformer(transformers=transformers, remainder="drop")
        pipeline_steps: list[tuple[str, Any]] = [("encoder", encoder)]

        if strategy.get("dim_reduction") == "PCA":
            pipeline_steps.append(("pca", PCA(n_components=strategy.get("n_components", 0.95), random_state=42)))
        if strategy.get("feature_selection") == "SelectKBest":
            score_func = f_classif if profile["task_type"] == "classification" else f_regression
            pipeline_steps.append(("select_k_best", SelectKBest(score_func=score_func, k=min(15, max(len(X.columns), 1)))))

        return Pipeline(pipeline_steps)
