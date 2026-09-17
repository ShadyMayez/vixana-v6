from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import KNNImputer
from sklearn.preprocessing import QuantileTransformer, RobustScaler, StandardScaler, TargetEncoder

from backend.brain.v4.domain_feature_engineer import (
    COMBINE_DRILL_COLUMNS,
    LOWER_IS_BETTER_DRILLS,
    add_missingness_meta_features,
    engineer_combine_features,
)

try:
    from sklearn.experimental import enable_iterative_imputer  # noqa: F401
    from sklearn.impute import IterativeImputer
    ITERATIVE_IMPUTER_AVAILABLE = True
except ImportError:  # pragma: no cover
    ITERATIVE_IMPUTER_AVAILABLE = False


@dataclass
class PreparedBranch:
    branch_name: str
    X_train: pd.DataFrame
    X_val: pd.DataFrame
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PositionGroupContext:
    train_labels: pd.Series
    val_labels: pd.Series
    mode: str
    fallback_counts: dict[str, int]
    support_threshold: int


class V4PreprocessingDispatcher:
    def __init__(
        self,
        X_train_raw: pd.DataFrame,
        X_val_raw: pd.DataFrame,
        clues: dict[str, Any],
        y_train: pd.Series | None = None,
    ) -> None:
        self.X_train_raw = X_train_raw.reset_index(drop=True).copy()
        self.X_val_raw = X_val_raw.reset_index(drop=True).copy()
        self.clues = clues
        self.y_train = y_train.reset_index(drop=True) if y_train is not None else None
        self._cache: dict[str, PreparedBranch] = {}

    def get(self, branch_name: str) -> PreparedBranch:
        if branch_name in self._cache:
            return self._cache[branch_name]

        builder = {
            "count_safe_tree": self._build_count_safe_tree,
            "native_categorical_hgb": self._build_native_categorical_hgb,
            "linear_safe": self._build_linear_safe,
            "target_encoder_linear_safe": self._build_target_encoder_linear_safe,
            "robust_linear_safe": self._build_robust_linear_safe,
            "quantile_target_encoder_linear_safe": self._build_quantile_target_encoder_linear_safe,
            "ordinal_frequency_tree": self._build_ordinal_frequency_tree,
            "missingness_augmented_linear_safe": self._build_missingness_augmented_linear_safe,
            "missingness_frequency_tree": self._build_missingness_frequency_tree,
            "position_relative_athletic_linear_safe": self._build_position_relative_athletic_linear_safe,
            "position_missingness_strategy_tree": self._build_position_missingness_strategy_tree,
            "knn_impute_tree": self._build_knn_impute_tree,
            "iterative_impute_linear": self._build_iterative_impute_linear,
            "polynomial_interaction_tree": self._build_polynomial_interaction_tree,
            "legacy_shared": self._build_legacy_shared_branch,
        }.get(branch_name)
        if builder is None:
            raise ValueError(f"Unknown preprocessing branch: {branch_name}")

        branch = builder()
        self._cache[branch_name] = branch
        return branch

    def _build_legacy_shared_branch(self) -> PreparedBranch:
        X_tr, X_va = build_legacy_shared_features(self.X_train_raw, self.X_val_raw, self.clues)
        return PreparedBranch(
            "legacy_shared",
            X_tr,
            X_va,
            metadata={"feature_count": len(X_tr.columns)}
        )

    def _high_cardinality_cols(self) -> set[str]:
        return set(self.clues.get("high_cardinality_cols", []) or [])

    def _missing_indicator_cols(self) -> list[str]:
        cols: list[str] = []
        for col in self.X_train_raw.columns:
            if self.X_train_raw[col].isna().any() or self.X_val_raw[col].isna().any():
                cols.append(col)
        return cols

    def _add_missing_indicators(
        self,
        train: pd.DataFrame,
        val: pd.DataFrame,
        *,
        indicator_cols: list[str] | None = None,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        cols = indicator_cols if indicator_cols is not None else self._missing_indicator_cols()
        for col in cols:
            if col in train.columns:
                train[f"{col}__missing"] = train[col].isna().astype(float)
                val[f"{col}__missing"] = val[col].isna().astype(float)
        return train, val

    def _one_hot_from_train(
        self,
        train_series: pd.Series,
        val_series: pd.Series,
        prefix: str,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        train_text = train_series.astype("string").fillna("__MISSING__")
        val_text = val_series.astype("string").fillna("__MISSING__")
        categories = list(pd.Index(train_text.unique()).sort_values())
        train_cat = pd.Categorical(train_text, categories=categories)
        val_cat = pd.Categorical(val_text, categories=categories)
        train_frame = pd.get_dummies(train_cat, prefix=prefix, dtype=float)
        val_frame = pd.get_dummies(val_cat, prefix=prefix, dtype=float)
        val_frame = val_frame.reindex(columns=train_frame.columns, fill_value=0.0)
        return train_frame, val_frame

    def _count_safe_category_features(
        self,
        train_series: pd.Series,
        val_series: pd.Series,
        prefix: str,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        train_text = train_series.astype("string").fillna("__MISSING__")
        val_text = val_series.astype("string").fillna("__MISSING__")
        counts = train_text.value_counts(dropna=False)
        total = max(len(train_text), 1)
        freqs = (counts / total).to_dict()
        top_categories = set(counts.head(10).index.tolist())
        train_frame = pd.DataFrame(
            {
                f"{prefix}__freq": train_text.map(freqs).fillna(0.0).astype(float),
                f"{prefix}__count": train_text.map(counts.to_dict()).fillna(0.0).astype(float),
                f"{prefix}__is_rare": (~train_text.isin(top_categories)).astype(float),
            }
        )
        val_frame = pd.DataFrame(
            {
                f"{prefix}__freq": val_text.map(freqs).fillna(0.0).astype(float),
                f"{prefix}__count": val_text.map(counts.to_dict()).fillna(0.0).astype(float),
                f"{prefix}__is_rare": (~val_text.isin(top_categories)).astype(float),
            }
        )
        return train_frame, val_frame

    def _linear_encoded_category_features(
        self,
        train_series: pd.Series,
        val_series: pd.Series,
        prefix: str,
        high_cardinality: bool,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        train_text = train_series.astype("string").fillna("__MISSING__")
        val_text = val_series.astype("string").fillna("__MISSING__")
        unique_count = int(train_text.nunique(dropna=True))
        if high_cardinality or unique_count > 50:
            counts = train_text.value_counts(dropna=False)
            freqs = (counts / max(len(train_text), 1)).to_dict()
            top_categories = set(counts.head(10).index.tolist())
            train_frame = pd.DataFrame(
                {
                    f"{prefix}__freq": train_text.map(freqs).fillna(0.0).astype(float),
                    f"{prefix}__is_rare": (~train_text.isin(top_categories)).astype(float),
                }
            )
            val_frame = pd.DataFrame(
                {
                    f"{prefix}__freq": val_text.map(freqs).fillna(0.0).astype(float),
                    f"{prefix}__is_rare": (~val_text.isin(top_categories)).astype(float),
                }
            )
            return train_frame, val_frame

        if unique_count <= 12:
            return self._one_hot_from_train(train_text, val_text, prefix)

        top_categories = list(train_text.value_counts(dropna=False).head(10).index)
        keep = set(top_categories)
        train_bucketed = train_text.where(train_text.isin(keep), "OTHER")
        val_bucketed = val_text.where(val_text.isin(keep), "OTHER")
        return self._one_hot_from_train(train_bucketed, val_bucketed, prefix)

    def _ordinal_frequency_category_features(
        self,
        train_series: pd.Series,
        val_series: pd.Series,
        prefix: str,
        high_cardinality: bool,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        train_text = train_series.astype("string").fillna("__MISSING__")
        val_text = val_series.astype("string").fillna("__MISSING__")
        unique_count = int(train_text.nunique(dropna=True))
        if high_cardinality or unique_count > 20:
            return self._count_safe_category_features(train_text, val_text, prefix)

        categories = list(pd.Index(train_text.unique()).sort_values())
        mapping = {value: float(idx) for idx, value in enumerate(categories)}
        unknown_code = float(len(categories))
        train_frame = pd.DataFrame(
            {
                f"{prefix}__ordinal": train_text.map(mapping).fillna(unknown_code).astype(float),
            }
        )
        val_frame = pd.DataFrame(
            {
                f"{prefix}__ordinal": val_text.map(mapping).fillna(unknown_code).astype(float),
            }
        )
        return train_frame, val_frame

    def _prepare_numeric_block(
        self,
        train: pd.DataFrame,
        val: pd.DataFrame,
        *,
        scale_mode: str = "standard",
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        numeric_train = train.copy()
        numeric_val = val.copy()
        indicator_cols = [col for col in numeric_train.columns if col.endswith("__missing")]
        scale_cols: list[str] = []

        group_col = "Position_Type"
        use_group_impute = (group_col in self.X_train_raw.columns)

        if use_group_impute:
            train_group = self.X_train_raw.loc[train.index, group_col]
            val_group = self.X_val_raw.loc[val.index, group_col]

        for col in numeric_train.columns:
            numeric_train[col] = pd.to_numeric(numeric_train[col], errors="coerce")
            numeric_val[col] = pd.to_numeric(numeric_val[col], errors="coerce")
            if col in indicator_cols:
                numeric_train[col] = numeric_train[col].fillna(0.0)
                numeric_val[col] = numeric_val[col].fillna(0.0)
                continue

            overall_median = float(numeric_train[col].median()) if numeric_train[col].notna().any() else 0.0

            if use_group_impute:
                # Vectorized conditional median imputation based on Position_Type
                group_medians = numeric_train[col].groupby(train_group).median()
                imputed_train_vals = train_group.map(group_medians)
                numeric_train[col] = numeric_train[col].fillna(imputed_train_vals).fillna(overall_median)

                imputed_val_vals = val_group.map(group_medians)
                numeric_val[col] = numeric_val[col].fillna(imputed_val_vals).fillna(overall_median)
            else:
                numeric_train[col] = numeric_train[col].fillna(overall_median)
                numeric_val[col] = numeric_val[col].fillna(overall_median)

            scale_cols.append(col)

        if not scale_cols or scale_mode == "none":
            return numeric_train, numeric_val

        for col in scale_cols:
            numeric_train[col] = numeric_train[col].astype(float)
            numeric_val[col] = numeric_val[col].astype(float)

        scaler: StandardScaler | RobustScaler | QuantileTransformer
        if scale_mode == "robust":
            scaler = RobustScaler()
        elif scale_mode == "quantile":
            n_quantiles = max(5, min(128, len(numeric_train)))
            scaler = QuantileTransformer(
                n_quantiles=n_quantiles,
                output_distribution="normal",
                random_state=42,
            )
        else:
            scaler = StandardScaler()

        scaled_train = scaler.fit_transform(numeric_train[scale_cols])
        scaled_val = scaler.transform(numeric_val[scale_cols])
        for idx, col in enumerate(scale_cols):
            numeric_train[col] = scaled_train[:, idx]
            numeric_val[col] = scaled_val[:, idx]
        return numeric_train, numeric_val

    def _sports_domain_sources(
        self,
        *,
        include_missingness_meta: bool = False,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        train_source = engineer_combine_features(self.X_train_raw)
        val_source = engineer_combine_features(self.X_val_raw)
        if include_missingness_meta:
            train_source = add_missingness_meta_features(train_source)
            val_source = add_missingness_meta_features(val_source)
        return train_source, val_source

    def _coarse_position_tier(self, frame: pd.DataFrame) -> pd.Series:
        raw_position = (
            frame["Position"].astype("string")
            if "Position" in frame.columns
            else pd.Series(pd.array([""] * len(frame), dtype="string"), index=frame.index)
        )
        raw_position_type = (
            frame["Position_Type"].astype("string")
            if "Position_Type" in frame.columns
            else pd.Series(pd.array([""] * len(frame), dtype="string"), index=frame.index)
        )
        raw_player_type = (
            frame["Player_Type"].astype("string")
            if "Player_Type" in frame.columns
            else pd.Series(pd.array([""] * len(frame), dtype="string"), index=frame.index)
        )
        values: list[str] = []
        for pos, pos_type, player_type in zip(raw_position.fillna(""), raw_position_type.fillna(""), raw_player_type.fillna("")):
            token = str(pos).strip().upper()
            pos_type_token = str(pos_type).strip().lower()
            player_type_token = str(player_type).strip().lower()
            if token in {"WR", "RB", "CB", "S", "FS", "SS", "DB"}:
                values.append("skill")
                continue
            if token in {"TE", "LB", "OLB", "ILB", "EDGE", "DE", "FB"}:
                values.append("big_skill")
                continue
            if token in {"OT", "OG", "C", "G", "T", "OL", "DT", "NT", "DL"}:
                values.append("linemen")
                continue
            if player_type_token == "speed":
                values.append("skill")
                continue
            if player_type_token == "hybrid":
                values.append("big_skill")
                continue
            if player_type_token == "power":
                values.append("linemen")
                continue
            if pos_type_token == "offense":
                values.append("skill")
                continue
            if pos_type_token == "defense":
                values.append("big_skill")
                continue
            values.append("__UNKNOWN__")
        return pd.Series(values, index=frame.index, dtype="string", name="Position_Tier")

    def _build_position_group_context(
        self,
        train_source: pd.DataFrame,
        val_source: pd.DataFrame,
        *,
        min_support: int = 30,
    ) -> PositionGroupContext:
        train_tier = self._coarse_position_tier(train_source)
        val_tier = self._coarse_position_tier(val_source)
        candidate_series: list[tuple[str, pd.Series, pd.Series]] = []
        if not train_tier.empty:
            candidate_series.append(("coarse_tier", train_tier, val_tier))
        if "Position_Type" in train_source.columns:
            candidate_series.append(
                (
                    "position_type",
                    train_source["Position_Type"].astype("string").fillna("__MISSING__"),
                    val_source["Position_Type"].astype("string").fillna("__MISSING__"),
                )
            )
        if "Position" in train_source.columns:
            candidate_series.append(
                (
                    "position",
                    train_source["Position"].astype("string").fillna("__MISSING__"),
                    val_source["Position"].astype("string").fillna("__MISSING__"),
                )
            )

        default_mode = "global"
        for mode, train_values, _ in candidate_series:
            counts = train_values.value_counts(dropna=False)
            eligible = [value for value, count in counts.items() if count >= min_support and str(value) not in {"", "__MISSING__", "__UNKNOWN__"}]
            if eligible:
                default_mode = mode
                break

        def pick_labels(frame_values: list[pd.Series], train_side: bool) -> tuple[pd.Series, dict[str, int]]:
            output: list[str] = []
            fallback_counts = {
                "coarse_tier": 0,
                "position_type": 0,
                "position": 0,
                "global": 0,
            }
            for row_index in range(len(frame_values[0]) if frame_values else 0):
                chosen = "__GLOBAL__"
                chosen_mode = "global"
                for mode, train_values, current_values in candidate_series:
                    current_value = str(current_values.iloc[row_index] if not train_side else train_values.iloc[row_index])
                    if current_value in {"", "__MISSING__", "__UNKNOWN__"}:
                        continue
                    count = int(train_values.value_counts(dropna=False).get(current_value, 0))
                    if count >= min_support:
                        chosen = f"{mode}:{current_value}"
                        chosen_mode = mode
                        break
                fallback_counts[chosen_mode] += 1
                output.append(chosen)
            return pd.Series(output, dtype="string"), fallback_counts

        train_labels, train_fallbacks = pick_labels([series for _, series, _ in candidate_series], True)
        val_labels, val_fallbacks = pick_labels([series for _, _, series in candidate_series], False)
        fallback_counts = {
            key: int(train_fallbacks.get(key, 0) + val_fallbacks.get(key, 0))
            for key in {"coarse_tier", "position_type", "position", "global"}
        }
        mode = default_mode if fallback_counts.get(default_mode, 0) > 0 else "mixed_fallback"
        if sum(1 for value in fallback_counts.values() if value > 0) > 1:
            mode = "mixed_fallback"
        return PositionGroupContext(
            train_labels=train_labels.reset_index(drop=True),
            val_labels=val_labels.reset_index(drop=True),
            mode=mode,
            fallback_counts=fallback_counts,
            support_threshold=min_support,
        )

    def _domain_anchor_columns(self, train_source: pd.DataFrame) -> list[str]:
        anchor_candidates = [
            "Weight",
            "Sprint_40yd",
            "Vertical_Jump",
            "Bench_Press_Reps",
            "Broad_Jump",
            "BMI",
            "Bench_Reps__allo",
            "Vert_Power__est",
            "Broad_Power__est",
            "Accel_Phase__speed",
            "TopEnd_Phase__speed",
        ]
        return [col for col in anchor_candidates if col in train_source.columns]

    def _athletic_orientation(self, series: pd.Series, feature_name: str) -> pd.Series:
        if feature_name in LOWER_IS_BETTER_DRILLS:
            return -pd.to_numeric(series, errors="coerce")
        return pd.to_numeric(series, errors="coerce")

    def _percentile_from_train(
        self,
        train_values: pd.Series,
        eval_values: pd.Series,
    ) -> pd.Series:
        train_numeric = pd.to_numeric(train_values, errors="coerce").dropna().to_numpy()
        eval_numeric = pd.to_numeric(eval_values, errors="coerce")
        if train_numeric.size <= 0:
            return pd.Series(np.nan, index=eval_values.index, dtype=float)
        train_sorted = np.sort(train_numeric)
        eval_array = eval_numeric.astype(float).to_numpy()
        positions = np.searchsorted(train_sorted, eval_array, side="right")
        percentiles = positions / float(train_sorted.size)
        percentiles = np.where(np.isnan(eval_array), np.nan, percentiles)
        return pd.Series(percentiles, index=eval_values.index, dtype=float)

    def _build_position_relative_domain_frames(
        self,
        train_source: pd.DataFrame,
        val_source: pd.DataFrame,
        *,
        base_columns: list[str],
    ) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
        context = self._build_position_group_context(train_source, val_source)
        train_parts: list[pd.DataFrame] = []
        val_parts: list[pd.DataFrame] = []
        normalized_columns: list[str] = []
        composite_train_terms: list[pd.Series] = []
        composite_val_terms: list[pd.Series] = []

        train_groups = context.train_labels.reset_index(drop=True)
        val_groups = context.val_labels.reset_index(drop=True)
        train_group_series = train_groups.fillna("__GLOBAL__")
        val_group_series = val_groups.fillna("__GLOBAL__")

        for col in base_columns:
            train_oriented = self._athletic_orientation(train_source[col], col)
            val_oriented = self._athletic_orientation(val_source[col], col)
            z_train = pd.Series(np.nan, index=train_source.index, dtype=float)
            z_val = pd.Series(np.nan, index=val_source.index, dtype=float)
            p_train = pd.Series(np.nan, index=train_source.index, dtype=float)
            p_val = pd.Series(np.nan, index=val_source.index, dtype=float)

            for group_name, train_idx in train_group_series.groupby(train_group_series).groups.items():
                train_idx = pd.Index(train_idx)
                val_idx = pd.Index(val_group_series[val_group_series == group_name].index)
                train_values = train_oriented.loc[train_idx]
                valid_train = train_values.dropna()
                if valid_train.empty:
                    continue
                mean = float(valid_train.mean())
                std = float(valid_train.std()) if len(valid_train) > 1 else 0.0
                std = std if std > 1e-9 else 1.0
                z_train.loc[train_idx] = (train_values - mean) / std
                p_train.loc[train_idx] = self._percentile_from_train(train_values, train_values)
                if len(val_idx) > 0:
                    val_values = val_oriented.loc[val_idx]
                    z_val.loc[val_idx] = (val_values - mean) / std
                    p_val.loc[val_idx] = self._percentile_from_train(train_values, val_values)

            z_name = f"{col}__pos_z"
            p_name = f"{col}__pos_pctl"
            train_parts.append(pd.DataFrame({z_name: z_train.reset_index(drop=True), p_name: p_train.reset_index(drop=True)}))
            val_parts.append(pd.DataFrame({z_name: z_val.reset_index(drop=True), p_name: p_val.reset_index(drop=True)}))
            normalized_columns.extend([z_name, p_name])
            composite_train_terms.append(z_train)
            composite_val_terms.append(z_val)

        if composite_train_terms:
            train_composite = pd.concat(composite_train_terms, axis=1).mean(axis=1, skipna=True)
            val_composite = pd.concat(composite_val_terms, axis=1).mean(axis=1, skipna=True)
            train_parts.append(pd.DataFrame({"composite_athleticism__pos_z": train_composite.reset_index(drop=True)}))
            val_parts.append(pd.DataFrame({"composite_athleticism__pos_z": val_composite.reset_index(drop=True)}))
            normalized_columns.append("composite_athleticism__pos_z")

        train_parts.append(pd.DataFrame({"__position_group": train_groups.reset_index(drop=True)}))
        val_parts.append(pd.DataFrame({"__position_group": val_groups.reset_index(drop=True)}))
        metadata = {
            "position_group_mode": context.mode,
            "position_group_fallback_counts": context.fallback_counts,
            "position_group_support_threshold": context.support_threshold,
            "normalized_feature_columns": normalized_columns,
            "base_feature_columns": list(base_columns),
        }
        return (
            pd.concat(train_parts, axis=1) if train_parts else pd.DataFrame(index=train_source.index),
            pd.concat(val_parts, axis=1) if val_parts else pd.DataFrame(index=val_source.index),
            metadata,
        )

    def _select_domain_feature_columns(
        self,
        *,
        include_raw_drills: bool = False,
        include_missingness: bool = False,
    ) -> tuple[list[str], list[str]]:
        numeric_cols: list[str] = []
        categorical_cols: list[str] = []

        raw_drills = {
            "Height",
            "Weight",
            "Sprint_40yd",
            "Vertical_Jump",
            "Bench_Press_Reps",
            "Broad_Jump",
            "Agility_3cone",
            "Shuttle",
        }
        categorical_allow = ["Position", "Position_Type", "Player_Type"]

        for col in self.X_train_raw.columns:
            lower = col.lower()
            if col in categorical_allow:
                categorical_cols.append(col)
                continue
            if include_raw_drills and col in raw_drills:
                numeric_cols.append(col)
                continue
            if (
                col.endswith("_filled")
                or col.endswith("_pos_zscore")
                or lower.startswith("phys_")
                or lower in {"year_offset", "age_filled"}
            ):
                numeric_cols.append(col)
                continue
            if include_missingness and (
                col.endswith("_nan")
                or lower in {"drills_completed", "drills_skipped", "drill_completion_rate"}
            ):
                numeric_cols.append(col)

        return list(dict.fromkeys(numeric_cols)), list(dict.fromkeys(categorical_cols))

    def _row_missingness_meta_features(
        self,
        train_source: pd.DataFrame,
        val_source: pd.DataFrame,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        column_count = max(int(train_source.shape[1]), 1)
        train_missing = train_source.isna().sum(axis=1).astype(float)
        val_missing = val_source.isna().sum(axis=1).astype(float)
        train_meta = pd.DataFrame(
            {
                "__row_missing_count": train_missing,
                "__row_missing_ratio": train_missing / float(column_count),
                "__row_complete": (train_missing == 0).astype(float),
            }
        )
        val_meta = pd.DataFrame(
            {
                "__row_missing_count": val_missing,
                "__row_missing_ratio": val_missing / float(column_count),
                "__row_complete": (val_missing == 0).astype(float),
            }
        )
        return train_meta, val_meta

    def _build_count_safe_tree(self) -> PreparedBranch:
        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        high_card_cols = self._high_cardinality_cols()
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        for col in categorical_cols:
            used_cols.add(col)
            unique_count = int(train[col].astype("string").nunique(dropna=True))
            is_high = col in high_card_cols or unique_count > 15
            if is_high:
                train_part, val_part = self._count_safe_category_features(train[col], val[col], col)
            else:
                train_part, val_part = self._one_hot_from_train(train[col], val[col], col)
            train_parts.append(train_part)
            val_parts.append(val_part)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_train, numeric_val = self._prepare_numeric_block(
            numeric_train,
            numeric_val,
            scale_mode="none",
        )

        X_train = pd.concat([numeric_train.reset_index(drop=True), *[item.reset_index(drop=True) for item in train_parts]], axis=1)
        X_val = pd.concat([numeric_val.reset_index(drop=True), *[item.reset_index(drop=True) for item in val_parts]], axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch("count_safe_tree", X_train, X_val, metadata={"feature_count": len(X_train.columns)})

    def _build_native_categorical_hgb(self) -> PreparedBranch:
        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        indicator_cols = self._missing_indicator_cols()
        train, val = self._add_missing_indicators(train, val, indicator_cols=indicator_cols)

        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()
        for col in categorical_cols:
            train[col] = train[col].astype("category")
            val[col] = pd.Categorical(val[col], categories=train[col].cat.categories)
            val[col] = pd.Series(val[col], index=val.index, name=col)

        for col in train.columns:
            if col in categorical_cols:
                continue
            train[col] = pd.to_numeric(train[col], errors="coerce")
            val[col] = pd.to_numeric(val[col], errors="coerce")

        train = pd.concat([train.reset_index(drop=True), row_meta_train.reset_index(drop=True)], axis=1)
        val = pd.concat([val.reset_index(drop=True), row_meta_val.reset_index(drop=True)], axis=1)

        val = val.reindex(columns=train.columns)
        return PreparedBranch(
            "native_categorical_hgb",
            train,
            val,
            metadata={"categorical_columns": categorical_cols, "feature_count": len(train.columns)},
        )

    def _build_linear_safe(self) -> PreparedBranch:
        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        high_card_cols = self._high_cardinality_cols()
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        for col in categorical_cols:
            used_cols.add(col)
            train_part, val_part = self._linear_encoded_category_features(
                train[col],
                val[col],
                col,
                high_cardinality=col in high_card_cols,
            )
            train_parts.append(train_part)
            val_parts.append(val_part)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_train, numeric_val = self._prepare_numeric_block(
            numeric_train,
            numeric_val,
            scale_mode="standard",
        )

        X_train = pd.concat([numeric_train.reset_index(drop=True), *[item.reset_index(drop=True) for item in train_parts]], axis=1)
        X_val = pd.concat([numeric_val.reset_index(drop=True), *[item.reset_index(drop=True) for item in val_parts]], axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch("linear_safe", X_train, X_val, metadata={"feature_count": len(X_train.columns)})

    def _build_position_relative_athletic_linear_safe(self) -> PreparedBranch:
        train_source, val_source = self._sports_domain_sources(include_missingness_meta=False)
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train_source, val_source)
        anchor_cols = self._domain_anchor_columns(train_source)
        normalized_train, normalized_val, position_meta = self._build_position_relative_domain_frames(
            train_source,
            val_source,
            base_columns=anchor_cols,
        )

        anchor_train = train_source[anchor_cols].copy() if anchor_cols else pd.DataFrame(index=train_source.index)
        anchor_val = val_source[anchor_cols].copy() if anchor_cols else pd.DataFrame(index=val_source.index)
        anchor_train, anchor_val = self._prepare_numeric_block(
            anchor_train,
            anchor_val,
            scale_mode="robust",
        )
        normalized_numeric_train = normalized_train.drop(columns=["__position_group"], errors="ignore")
        normalized_numeric_val = normalized_val.drop(columns=["__position_group"], errors="ignore")
        normalized_numeric_train, normalized_numeric_val = self._prepare_numeric_block(
            normalized_numeric_train,
            normalized_numeric_val,
            scale_mode="robust",
        )

        train_parts: list[pd.DataFrame] = [
            anchor_train.reset_index(drop=True),
            normalized_numeric_train.reset_index(drop=True),
            row_meta_train.reset_index(drop=True),
        ]
        val_parts: list[pd.DataFrame] = [
            anchor_val.reset_index(drop=True),
            normalized_numeric_val.reset_index(drop=True),
            row_meta_val.reset_index(drop=True),
        ]
        group_train, group_val = self._linear_encoded_category_features(
            normalized_train["__position_group"],
            normalized_val["__position_group"],
            "__position_group",
            high_cardinality=False,
        )
        train_parts.append(group_train.reset_index(drop=True))
        val_parts.append(group_val.reset_index(drop=True))

        X_train = pd.concat(train_parts, axis=1)
        X_val = pd.concat(val_parts, axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch(
            "position_relative_athletic_linear_safe",
            X_train,
            X_val,
            metadata={
                "feature_count": len(X_train.columns),
                "domain_first": True,
                "domain_strategy": "position_relative_athletic",
                "domain_feature_set": "sports_combine_position_relative_compact_v2",
                "selected_numeric_columns": anchor_cols,
                "selected_normalized_columns": position_meta["normalized_feature_columns"],
                "selected_categorical_columns": ["__position_group"],
                "position_group_mode": position_meta["position_group_mode"],
                "position_group_fallback_counts": position_meta["position_group_fallback_counts"],
                "position_group_support_threshold": position_meta["position_group_support_threshold"],
            },
        )

    def _build_position_missingness_strategy_tree(self) -> PreparedBranch:
        train_source, val_source = self._sports_domain_sources(include_missingness_meta=True)
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train_source, val_source)
        anchor_cols = self._domain_anchor_columns(train_source)
        normalized_train, normalized_val, position_meta = self._build_position_relative_domain_frames(
            train_source,
            val_source,
            base_columns=anchor_cols,
        )

        drill_cols = [col for col in COMBINE_DRILL_COLUMNS if col in train_source.columns and col not in {"Height", "Weight", "Split_10yd"}]
        interaction_cols: list[str] = []
        train_source["__position_group"] = normalized_train["__position_group"].astype("string")
        val_source["__position_group"] = normalized_val["__position_group"].astype("string")
        for col in drill_cols:
            interaction_name = f"{col}__missing_x_posgroup"
            interaction_cols.append(interaction_name)
            train_source[interaction_name] = (
                train_source["__position_group"].fillna("__GLOBAL__")
                + "__"
                + train_source[col].isna().astype(int).astype(str)
            )
            val_source[interaction_name] = (
                val_source["__position_group"].fillna("__GLOBAL__")
                + "__"
                + val_source[col].isna().astype(int).astype(str)
            )

        numeric_cols = [
            col
            for col in (*anchor_cols, "drills_completed", "drills_skipped", "drill_completion_rate")
            if col in train_source.columns
        ]
        numeric_train = train_source[numeric_cols].copy() if numeric_cols else pd.DataFrame(index=train_source.index)
        numeric_val = val_source[numeric_cols].copy() if numeric_cols else pd.DataFrame(index=val_source.index)
        numeric_train, numeric_val = self._prepare_numeric_block(
            numeric_train,
            numeric_val,
            scale_mode="none",
        )
        normalized_numeric_train = normalized_train.drop(columns=["__position_group"], errors="ignore")
        normalized_numeric_val = normalized_val.drop(columns=["__position_group"], errors="ignore")
        normalized_numeric_train, normalized_numeric_val = self._prepare_numeric_block(
            normalized_numeric_train,
            normalized_numeric_val,
            scale_mode="none",
        )

        train_parts: list[pd.DataFrame] = [
            numeric_train.reset_index(drop=True),
            normalized_numeric_train.reset_index(drop=True),
            row_meta_train.reset_index(drop=True),
        ]
        val_parts: list[pd.DataFrame] = [
            numeric_val.reset_index(drop=True),
            normalized_numeric_val.reset_index(drop=True),
            row_meta_val.reset_index(drop=True),
        ]
        categorical_cols = ["__position_group"]
        for col in categorical_cols + interaction_cols:
            if col not in train_source.columns:
                continue
            train_part, val_part = self._count_safe_category_features(
                train_source[col],
                val_source[col],
                col,
            )
            train_parts.append(train_part.reset_index(drop=True))
            val_parts.append(val_part.reset_index(drop=True))

        X_train = pd.concat(train_parts, axis=1)
        X_val = pd.concat(val_parts, axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch(
            "position_missingness_strategy_tree",
            X_train,
            X_val,
            metadata={
                "feature_count": len(X_train.columns),
                "domain_first": True,
                "domain_strategy": "position_missingness_strategy",
                "selected_numeric_columns": numeric_cols,
                "selected_categorical_columns": categorical_cols,
                "interaction_columns": interaction_cols,
                "domain_feature_set": "sports_combine_missingness_position_v2",
                "position_group_mode": position_meta["position_group_mode"],
                "position_group_fallback_counts": position_meta["position_group_fallback_counts"],
                "position_group_support_threshold": position_meta["position_group_support_threshold"],
                "selected_normalized_columns": position_meta["normalized_feature_columns"],
            },
        )

    def _build_target_encoder_linear_safe(self) -> PreparedBranch:
        if self.y_train is None:
            raise ValueError("target_encoder_linear_safe requires y_train for fold-safe target encoding")

        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        if categorical_cols:
            used_cols.update(categorical_cols)
            train_cat = train[categorical_cols].astype("string").fillna("__MISSING__")
            val_cat = val[categorical_cols].astype("string").fillna("__MISSING__")
            class_counts = self.y_train.value_counts(dropna=False)
            min_class_count = int(class_counts.min()) if not class_counts.empty else 0
            cv_folds = max(2, min(5, min_class_count)) if min_class_count >= 2 else 2
            encoder = TargetEncoder(cv=cv_folds, random_state=42)
            encoded_train = encoder.fit_transform(train_cat, self.y_train)
            encoded_val = encoder.transform(val_cat)
            train_target = pd.DataFrame(
                np.asarray(encoded_train),
                columns=[f"{col}__target" for col in categorical_cols],
                index=train.index,
            )
            val_target = pd.DataFrame(
                np.asarray(encoded_val),
                columns=[f"{col}__target" for col in categorical_cols],
                index=val.index,
            )
            train_parts.append(train_target)
            val_parts.append(val_target)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_train, numeric_val = self._prepare_numeric_block(
            numeric_train,
            numeric_val,
            scale_mode="standard",
        )

        X_train = pd.concat([numeric_train.reset_index(drop=True), *[item.reset_index(drop=True) for item in train_parts]], axis=1)
        X_val = pd.concat([numeric_val.reset_index(drop=True), *[item.reset_index(drop=True) for item in val_parts]], axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch("target_encoder_linear_safe", X_train, X_val, metadata={"feature_count": len(X_train.columns)})

    def _build_robust_linear_safe(self) -> PreparedBranch:
        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        high_card_cols = self._high_cardinality_cols()
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        for col in categorical_cols:
            used_cols.add(col)
            train_part, val_part = self._linear_encoded_category_features(
                train[col],
                val[col],
                col,
                high_cardinality=col in high_card_cols,
            )
            train_parts.append(train_part)
            val_parts.append(val_part)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_train, numeric_val = self._prepare_numeric_block(
            numeric_train,
            numeric_val,
            scale_mode="robust",
        )

        X_train = pd.concat([numeric_train.reset_index(drop=True), *[item.reset_index(drop=True) for item in train_parts]], axis=1)
        X_val = pd.concat([numeric_val.reset_index(drop=True), *[item.reset_index(drop=True) for item in val_parts]], axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch(
            "robust_linear_safe",
            X_train,
            X_val,
            metadata={"feature_count": len(X_train.columns), "scaler": "robust"},
        )

    def _build_quantile_target_encoder_linear_safe(self) -> PreparedBranch:
        if self.y_train is None:
            raise ValueError("quantile_target_encoder_linear_safe requires y_train for fold-safe target encoding")

        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        if categorical_cols:
            used_cols.update(categorical_cols)
            train_cat = train[categorical_cols].astype("string").fillna("__MISSING__")
            val_cat = val[categorical_cols].astype("string").fillna("__MISSING__")
            class_counts = self.y_train.value_counts(dropna=False)
            min_class_count = int(class_counts.min()) if not class_counts.empty else 0
            cv_folds = max(2, min(5, min_class_count)) if min_class_count >= 2 else 2
            encoder = TargetEncoder(cv=cv_folds, random_state=42)
            encoded_train = encoder.fit_transform(train_cat, self.y_train)
            encoded_val = encoder.transform(val_cat)
            train_target = pd.DataFrame(
                np.asarray(encoded_train),
                columns=[f"{col}__target" for col in categorical_cols],
                index=train.index,
            )
            val_target = pd.DataFrame(
                np.asarray(encoded_val),
                columns=[f"{col}__target" for col in categorical_cols],
                index=val.index,
            )
            train_parts.append(train_target)
            val_parts.append(val_target)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_train, numeric_val = self._prepare_numeric_block(
            numeric_train,
            numeric_val,
            scale_mode="quantile",
        )

        X_train = pd.concat([numeric_train.reset_index(drop=True), *[item.reset_index(drop=True) for item in train_parts]], axis=1)
        X_val = pd.concat([numeric_val.reset_index(drop=True), *[item.reset_index(drop=True) for item in val_parts]], axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch(
            "quantile_target_encoder_linear_safe",
            X_train,
            X_val,
            metadata={"feature_count": len(X_train.columns), "scaler": "quantile"},
        )

    def _build_ordinal_frequency_tree(self) -> PreparedBranch:
        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        high_card_cols = self._high_cardinality_cols()
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        for col in categorical_cols:
            used_cols.add(col)
            train_part, val_part = self._ordinal_frequency_category_features(
                train[col],
                val[col],
                col,
                high_cardinality=col in high_card_cols,
            )
            train_parts.append(train_part)
            val_parts.append(val_part)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_train, numeric_val = self._prepare_numeric_block(
            numeric_train,
            numeric_val,
            scale_mode="none",
        )

        X_train = pd.concat([numeric_train.reset_index(drop=True), *[item.reset_index(drop=True) for item in train_parts]], axis=1)
        X_val = pd.concat([numeric_val.reset_index(drop=True), *[item.reset_index(drop=True) for item in val_parts]], axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch(
            "ordinal_frequency_tree",
            X_train,
            X_val,
            metadata={"feature_count": len(X_train.columns)},
        )

    def _build_missingness_augmented_linear_safe(self) -> PreparedBranch:
        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        high_card_cols = self._high_cardinality_cols()
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        for col in categorical_cols:
            used_cols.add(col)
            train_part, val_part = self._linear_encoded_category_features(
                train[col],
                val[col],
                col,
                high_cardinality=col in high_card_cols,
            )
            train_parts.append(train_part)
            val_parts.append(val_part)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_train, numeric_val = self._prepare_numeric_block(
            numeric_train,
            numeric_val,
            scale_mode="robust",
        )

        X_train = pd.concat([numeric_train.reset_index(drop=True), *[item.reset_index(drop=True) for item in train_parts]], axis=1)
        X_val = pd.concat([numeric_val.reset_index(drop=True), *[item.reset_index(drop=True) for item in val_parts]], axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch(
            "missingness_augmented_linear_safe",
            X_train,
            X_val,
            metadata={"feature_count": len(X_train.columns), "scaler": "robust", "row_missingness_meta": True},
        )

    def _build_missingness_frequency_tree(self) -> PreparedBranch:
        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        high_card_cols = self._high_cardinality_cols()
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        for col in categorical_cols:
            used_cols.add(col)
            unique_count = int(train[col].astype("string").nunique(dropna=True))
            is_high = col in high_card_cols or unique_count > 12
            if is_high:
                train_part, val_part = self._count_safe_category_features(train[col], val[col], col)
            else:
                train_part, val_part = self._one_hot_from_train(train[col], val[col], col)
            train_parts.append(train_part)
            val_parts.append(val_part)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_train, numeric_val = self._prepare_numeric_block(
            numeric_train,
            numeric_val,
            scale_mode="none",
        )

        X_train = pd.concat([numeric_train.reset_index(drop=True), *[item.reset_index(drop=True) for item in train_parts]], axis=1)
        X_val = pd.concat([numeric_val.reset_index(drop=True), *[item.reset_index(drop=True) for item in val_parts]], axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch(
            "missingness_frequency_tree",
            X_train,
            X_val,
            metadata={"feature_count": len(X_train.columns), "row_missingness_meta": True},
        )

    def _build_knn_impute_tree(self) -> PreparedBranch:
        """KNN imputation + count-safe encoding for tree models.

        KNN imputation preserves correlational structure between features
        instead of replacing with median. Good for datasets where feature
        relationships matter (e.g., athletic metrics correlated by position).
        """
        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        high_card_cols = self._high_cardinality_cols()
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        for col in categorical_cols:
            used_cols.add(col)
            unique_count = int(train[col].astype("string").nunique(dropna=True))
            is_high = col in high_card_cols or unique_count > 15
            if is_high:
                train_part, val_part = self._count_safe_category_features(train[col], val[col], col)
            else:
                train_part, val_part = self._one_hot_from_train(train[col], val[col], col)
            train_parts.append(train_part)
            val_parts.append(val_part)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()

        # Convert to numeric
        indicator_cols = [col for col in numeric_train.columns if col.endswith("__missing")]
        for col in numeric_train.columns:
            numeric_train[col] = pd.to_numeric(numeric_train[col], errors="coerce")
            numeric_val[col] = pd.to_numeric(numeric_val[col], errors="coerce")
            if col in indicator_cols:
                numeric_train[col] = numeric_train[col].fillna(0.0)
                numeric_val[col] = numeric_val[col].fillna(0.0)

        # KNN imputation on non-indicator numeric columns
        impute_cols = [c for c in numeric_train.columns if c not in indicator_cols]
        if impute_cols:
            has_missing = numeric_train[impute_cols].isna().any().any()
            if has_missing:
                try:
                    n_neighbors = min(5, len(numeric_train) - 1)
                    imputer = KNNImputer(n_neighbors=max(1, n_neighbors))
                    imputed_train = imputer.fit_transform(numeric_train[impute_cols])
                    imputed_val = imputer.transform(numeric_val[impute_cols])
                    for idx, col in enumerate(impute_cols):
                        numeric_train[col] = imputed_train[:, idx]
                        numeric_val[col] = imputed_val[:, idx]
                except Exception:
                    # Fallback to median
                    for col in impute_cols:
                        median = float(numeric_train[col].median()) if numeric_train[col].notna().any() else 0.0
                        numeric_train[col] = numeric_train[col].fillna(median)
                        numeric_val[col] = numeric_val[col].fillna(median)
            else:
                for col in impute_cols:
                    numeric_train[col] = numeric_train[col].fillna(0.0)
                    numeric_val[col] = numeric_val[col].fillna(0.0)

        X_train = pd.concat([numeric_train.reset_index(drop=True), *[item.reset_index(drop=True) for item in train_parts]], axis=1)
        X_val = pd.concat([numeric_val.reset_index(drop=True), *[item.reset_index(drop=True) for item in val_parts]], axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch("knn_impute_tree", X_train, X_val, metadata={"feature_count": len(X_train.columns), "imputer": "knn"})

    def _build_iterative_impute_linear(self) -> PreparedBranch:
        """Iterative (MICE) imputation + standard scaling for linear models.

        Iterative imputation models each feature with missing values as a
        function of other features, preserving multivariate relationships.
        """
        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        high_card_cols = self._high_cardinality_cols()
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        for col in categorical_cols:
            used_cols.add(col)
            train_part, val_part = self._linear_encoded_category_features(
                train[col], val[col], col,
                high_cardinality=col in high_card_cols,
            )
            train_parts.append(train_part)
            val_parts.append(val_part)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()

        indicator_cols = [col for col in numeric_train.columns if col.endswith("__missing")]
        scale_cols: list[str] = []
        for col in numeric_train.columns:
            numeric_train[col] = pd.to_numeric(numeric_train[col], errors="coerce")
            numeric_val[col] = pd.to_numeric(numeric_val[col], errors="coerce")
            if col in indicator_cols:
                numeric_train[col] = numeric_train[col].fillna(0.0)
                numeric_val[col] = numeric_val[col].fillna(0.0)
            else:
                scale_cols.append(col)

        # Iterative (MICE) imputation
        if scale_cols and ITERATIVE_IMPUTER_AVAILABLE:
            has_missing = numeric_train[scale_cols].isna().any().any()
            if has_missing:
                try:
                    imputer = IterativeImputer(max_iter=10, random_state=42, sample_posterior=False)
                    imputed_train = imputer.fit_transform(numeric_train[scale_cols])
                    imputed_val = imputer.transform(numeric_val[scale_cols])
                    for idx, col in enumerate(scale_cols):
                        numeric_train[col] = imputed_train[:, idx]
                        numeric_val[col] = imputed_val[:, idx]
                except Exception:
                    for col in scale_cols:
                        median = float(numeric_train[col].median()) if numeric_train[col].notna().any() else 0.0
                        numeric_train[col] = numeric_train[col].fillna(median)
                        numeric_val[col] = numeric_val[col].fillna(median)
            else:
                for col in scale_cols:
                    numeric_train[col] = numeric_train[col].fillna(0.0)
                    numeric_val[col] = numeric_val[col].fillna(0.0)
        else:
            for col in scale_cols:
                median = float(numeric_train[col].median()) if numeric_train[col].notna().any() else 0.0
                numeric_train[col] = numeric_train[col].fillna(median)
                numeric_val[col] = numeric_val[col].fillna(median)

        # Standard scaling
        if scale_cols:
            for col in scale_cols:
                numeric_train[col] = numeric_train[col].astype(float)
                numeric_val[col] = numeric_val[col].astype(float)
            scaler = StandardScaler()
            scaled_train = scaler.fit_transform(numeric_train[scale_cols])
            scaled_val = scaler.transform(numeric_val[scale_cols])
            for idx, col in enumerate(scale_cols):
                numeric_train[col] = scaled_train[:, idx]
                numeric_val[col] = scaled_val[:, idx]

        X_train = pd.concat([numeric_train.reset_index(drop=True), *[item.reset_index(drop=True) for item in train_parts]], axis=1)
        X_val = pd.concat([numeric_val.reset_index(drop=True), *[item.reset_index(drop=True) for item in val_parts]], axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch(
            "iterative_impute_linear", X_train, X_val,
            metadata={"feature_count": len(X_train.columns), "imputer": "iterative", "scaler": "standard"},
        )

    def _build_polynomial_interaction_tree(self) -> PreparedBranch:
        """Count-safe encoding + polynomial interaction features for tree models.

        Adds pairwise products and squared terms of the top numeric features
        to give trees more explicit interaction signal.
        """
        train = self.X_train_raw.copy()
        val = self.X_val_raw.copy()
        row_meta_train, row_meta_val = self._row_missingness_meta_features(train, val)
        train, val = self._add_missing_indicators(train, val)
        high_card_cols = self._high_cardinality_cols()
        categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()

        train_parts: list[pd.DataFrame] = [row_meta_train.reset_index(drop=True)]
        val_parts: list[pd.DataFrame] = [row_meta_val.reset_index(drop=True)]
        used_cols: set[str] = set()
        for col in categorical_cols:
            used_cols.add(col)
            unique_count = int(train[col].astype("string").nunique(dropna=True))
            is_high = col in high_card_cols or unique_count > 15
            if is_high:
                train_part, val_part = self._count_safe_category_features(train[col], val[col], col)
            else:
                train_part, val_part = self._one_hot_from_train(train[col], val[col], col)
            train_parts.append(train_part)
            val_parts.append(val_part)

        numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()
        numeric_train, numeric_val = self._prepare_numeric_block(
            numeric_train, numeric_val, scale_mode="none",
        )

        # Generate polynomial interaction features from top numeric columns
        raw_numeric = [c for c in numeric_train.columns if not c.endswith("__missing")]
        # Pick top columns by variance (proxy for informativeness)
        if len(raw_numeric) > 6:
            variances = numeric_train[raw_numeric].var().sort_values(ascending=False)
            raw_numeric = variances.head(6).index.tolist()

        interaction_train_parts: list[pd.DataFrame] = []
        interaction_val_parts: list[pd.DataFrame] = []
        from itertools import combinations as _combinations
        for a, b in _combinations(raw_numeric, 2):
            product_tr = (numeric_train[a] * numeric_train[b]).astype(float)
            product_va = (numeric_val[a] * numeric_val[b]).astype(float)
            interaction_train_parts.append(pd.DataFrame({f"{a}_x_{b}": product_tr.values}))
            interaction_val_parts.append(pd.DataFrame({f"{a}_x_{b}": product_va.values}))

        for col in raw_numeric[:4]:
            sq_tr = (numeric_train[col] ** 2).astype(float)
            sq_va = (numeric_val[col] ** 2).astype(float)
            interaction_train_parts.append(pd.DataFrame({f"{col}__sq": sq_tr.values}))
            interaction_val_parts.append(pd.DataFrame({f"{col}__sq": sq_va.values}))

        all_train = [numeric_train.reset_index(drop=True)] + [item.reset_index(drop=True) for item in train_parts]
        all_val = [numeric_val.reset_index(drop=True)] + [item.reset_index(drop=True) for item in val_parts]
        all_train.extend(interaction_train_parts)
        all_val.extend(interaction_val_parts)

        X_train = pd.concat(all_train, axis=1)
        X_val = pd.concat(all_val, axis=1)
        X_val = X_val.reindex(columns=X_train.columns, fill_value=0.0)
        return PreparedBranch(
            "polynomial_interaction_tree", X_train, X_val,
            metadata={"feature_count": len(X_train.columns), "interactions": True},
        )


def build_legacy_shared_features(
    X_train_raw: pd.DataFrame,
    X_val_raw: pd.DataFrame,
    clues: dict[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    train = X_train_raw.copy()
    val = X_val_raw.copy()
    missing_cols = [
        col for col in train.columns
        if train[col].isna().any() or (col in val.columns and val[col].isna().any())
    ]
    for col in missing_cols:
        train[f"{col}__missing"] = train[col].isna().astype(float)
        val[f"{col}__missing"] = val[col].isna().astype(float)

    high_card_cols = set(clues.get("high_cardinality_cols", []) or [])
    categorical_cols = train.select_dtypes(include=["object", "category"]).columns.tolist()
    train_parts: list[pd.DataFrame] = []
    val_parts: list[pd.DataFrame] = []
    used_cols: set[str] = set()
    for col in categorical_cols:
        used_cols.add(col)
        train_text = train[col].astype("string").fillna("__MISSING__")
        val_text = val[col].astype("string").fillna("__MISSING__")
        nunique = int(train_text.nunique(dropna=True))
        is_high = col in high_card_cols or nunique > 15
        if not is_high:
            categories = list(pd.Index(train_text.unique()).sort_values())
            train_cat = pd.Categorical(train_text, categories=categories)
            val_cat = pd.Categorical(val_text, categories=categories)
            train_frame = pd.get_dummies(train_cat, prefix=col, dtype=float)
            val_frame = pd.get_dummies(val_cat, prefix=col, dtype=float).reindex(columns=train_frame.columns, fill_value=0.0)
        else:
            counts = train_text.value_counts(dropna=False)
            freqs = (counts / max(len(train_text), 1)).to_dict()
            top_categories = set(counts.head(10).index.tolist())
            train_frame = pd.DataFrame(
                {
                    f"{col}__freq": train_text.map(freqs).fillna(0.0).astype(float),
                    f"{col}__count": train_text.map(counts.to_dict()).fillna(0.0).astype(float),
                    f"{col}__is_rare": (~train_text.isin(top_categories)).astype(float),
                }
            )
            val_frame = pd.DataFrame(
                {
                    f"{col}__freq": val_text.map(freqs).fillna(0.0).astype(float),
                    f"{col}__count": val_text.map(counts.to_dict()).fillna(0.0).astype(float),
                    f"{col}__is_rare": (~val_text.isin(top_categories)).astype(float),
                }
            )
        train_parts.append(train_frame.reset_index(drop=True))
        val_parts.append(val_frame.reset_index(drop=True))

    numeric_train = train.drop(columns=list(used_cols), errors="ignore").copy()
    numeric_val = val.drop(columns=list(used_cols), errors="ignore").copy()
    for col in numeric_train.columns:
        numeric_train[col] = pd.to_numeric(numeric_train[col], errors="coerce")
        numeric_val[col] = pd.to_numeric(numeric_val[col], errors="coerce")
        median = float(numeric_train[col].median()) if numeric_train[col].notna().any() else 0.0
        numeric_train[col] = numeric_train[col].fillna(median)
        numeric_val[col] = numeric_val[col].fillna(median)

    train_frame = pd.concat([numeric_train.reset_index(drop=True), *train_parts], axis=1)
    val_frame = pd.concat([numeric_val.reset_index(drop=True), *val_parts], axis=1)
    val_frame = val_frame.reindex(columns=train_frame.columns, fill_value=0.0)
    return train_frame, val_frame
