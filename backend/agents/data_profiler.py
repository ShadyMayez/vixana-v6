from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from pandas.api.types import is_numeric_dtype


class DataProfiler:
    def __init__(self) -> None:
        self.datetime_parse_threshold = 0.7

    def profile(
        self,
        csv_path: str | Path,
        target_col: str,
        sherlock_hints: dict[str, Any] | None = None,
        preloaded_df: pd.DataFrame | None = None,
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        df = preloaded_df.copy() if preloaded_df is not None else pd.read_csv(csv_path)
        if target_col not in df.columns:
            raise ValueError(f"Target column '{target_col}' not found in dataset")

        sherlock_hints = sherlock_hints or {}
        time_profile = sherlock_hints.get("time_series_profile", {}) or {}
        data_quality = sherlock_hints.get("data_quality", {}) or {}
        datetime_cols = list(
            dict.fromkeys(
                list(time_profile.get("time_column") and [time_profile["time_column"]] or [])
                + self._detect_datetime_columns(df.drop(columns=[target_col], errors="ignore"))
            )
        )
        task_type = self._infer_task_type(df[target_col], sherlock_hints.get("task_type"))
        target_guard = sherlock_hints.get("target_guard", {}) or {}
        column_policy = sherlock_hints.get("column_policy", {}) or {}
        imbalance_ratio = self._imbalance_ratio(df[target_col], task_type)
        missing_pct = (df.isnull().mean() * 100.0).round(4).to_dict()
        high_cardinality_cols = [
            col
            for col in df.columns
            if col != target_col and df[col].dtype == "object" and df[col].nunique(dropna=True) > 20
        ]
        size_mb = float(df.memory_usage(deep=True).sum() / 1e6)

        warnings: list[str] = []
        flags: list[str] = []
        for col, pct in missing_pct.items():
            if pct > 80:
                warnings.append(f"Column '{col}' has {pct:.1f}% missing values.")
        if size_mb > 800:
            warnings.append(f"Dataset size is {size_mb:.1f} MB; chunked processing may be required.")
            flags.append("large_dataset")
        if imbalance_ratio > 5:
            warnings.append(f"Class imbalance detected at {imbalance_ratio:.2f}:1.")
            flags.append("imbalanced")
        if target_guard.get("target_status") == "suspicious":
            warnings.extend(target_guard.get("warnings", []))
            flags.append("target_suspicious")
        warnings.extend(column_policy.get("warnings", []))
        warnings.extend(data_quality.get("warnings", []))
        if data_quality.get("summary", {}).get("dropped_rows", 0) > 0:
            flags.append("malformed_rows_removed")

        profile = {
            "n_rows": int(len(df)),
            "n_cols": int(len(df.columns)),
            "dtypes": {k: str(v) for k, v in df.dtypes.to_dict().items()},
            "missing_pct": missing_pct,
            "task_type": task_type,
            "imbalance_ratio": float(imbalance_ratio),
            "high_cardinality_cols": high_cardinality_cols,
            "datetime_cols": datetime_cols,
            "size_mb": size_mb,
            "warnings": warnings,
            "flags": flags,
            "target_col": target_col,
            "n_features": max(int(len(df.columns)) - 1, 0),
            "missing_cols_over_threshold_count": sum(1 for value in missing_pct.values() if float(value) >= 40.0),
            "feature_to_row_ratio": float(max(int(len(df.columns)) - 1, 0) / max(len(df), 1)),
            "validation_strategy": time_profile.get("validation_required", "standard"),
            "drop_columns": column_policy.get("drop_columns", []),
            "keep_columns": column_policy.get("keep_columns", []),
            "id_like_columns": column_policy.get("id_like_columns", []),
            "possible_leakage_columns": column_policy.get("possible_leakage_columns", []),
            "requires_group_validation": bool(column_policy.get("requires_group_validation", False)),
            "group_columns": column_policy.get("group_columns", []),
            "high_cardinality_strategy": column_policy.get("high_cardinality_strategy", {}),
            "target_guard": target_guard,
            "data_quality": data_quality,
        }
        return df, profile

    def _infer_task_type(self, target: pd.Series, sherlock_task_type: str | None = None) -> str:
        if sherlock_task_type:
            if sherlock_task_type in {"binary_classification", "multiclass_classification"}:
                return "classification"
            if sherlock_task_type in {"forecasting", "time_aware_regression", "regression"}:
                return "regression"
            if sherlock_task_type == "time_aware_classification":
                return "classification"
        unique_count = target.nunique(dropna=True)
        if is_numeric_dtype(target) and unique_count > max(20, int(len(target) * 0.1)):
            return "regression"
        return "classification"

    def _imbalance_ratio(self, target: pd.Series, task_type: str) -> float:
        if task_type != "classification":
            return 1.0
        counts = target.value_counts(dropna=False)
        if counts.empty or counts.min() == 0:
            return 1.0
        return float(counts.max() / max(counts.min(), 1))

    def _detect_datetime_columns(self, df: pd.DataFrame) -> list[str]:
        detected: list[str] = []
        for col in df.columns:
            series = df[col]
            if str(series.dtype).startswith("datetime64"):
                detected.append(col)
                continue
            if series.dtype != "object":
                continue
            parsed = pd.to_datetime(series, errors="coerce")
            if parsed.notna().mean() >= self.datetime_parse_threshold:
                detected.append(col)
        return detected
