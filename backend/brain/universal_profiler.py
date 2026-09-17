from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


class UniversalProfiler:
    def profile(self, dataframe: pd.DataFrame, target_col: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        metadata = metadata or {}
        df = dataframe.copy()
        feature_df = df.drop(columns=[target_col], errors="ignore")
        target = df[target_col] if target_col in df.columns else pd.Series(dtype="object")
        numeric_columns = [str(col) for col in feature_df.select_dtypes(include=["number", "bool"]).columns]
        categorical_columns = [str(col) for col in feature_df.select_dtypes(include=["object", "category", "string"]).columns]
        datetime_columns = self._datetime_columns(feature_df)
        text_columns = self._text_columns(feature_df)
        image_path_columns = self._image_path_columns(feature_df)
        high_cardinality_columns = self._high_cardinality_columns(feature_df)
        suspected_leakage_columns = self._suspected_leakage_columns(feature_df, target, target_col)
        missing_pct = float(df.isna().mean().mean() * 100.0) if len(df.columns) else 0.0
        task_type = self._task_type(target, datetime_columns, metadata)
        imbalance_ratio = self._imbalance_ratio(target) if self._is_classification_task(task_type) else 1.0
        risk_flags = self._risk_flags(missing_pct, imbalance_ratio, suspected_leakage_columns, target, task_type)
        modalities = self._modalities(feature_df, numeric_columns, categorical_columns, text_columns, image_path_columns, datetime_columns)
        complexity_score = self._complexity_score(
            n_rows=len(df),
            n_cols=len(feature_df.columns),
            missing_pct=missing_pct,
            imbalance_ratio=imbalance_ratio,
            text_columns=text_columns,
            image_path_columns=image_path_columns,
            datetime_columns=datetime_columns,
            high_cardinality_columns=high_cardinality_columns,
            risk_flags=risk_flags,
        )
        return {
            "task_type": task_type,
            "modalities": modalities,
            "n_rows": int(len(df)),
            "n_cols": int(len(feature_df.columns)),
            "missing_pct": missing_pct,
            "imbalance_ratio": imbalance_ratio,
            "text_columns": text_columns,
            "image_path_columns": image_path_columns,
            "datetime_columns": datetime_columns,
            "high_cardinality_columns": high_cardinality_columns,
            "numeric_columns": numeric_columns,
            "categorical_columns": categorical_columns,
            "suspected_leakage_columns": suspected_leakage_columns,
            "complexity_score": complexity_score,
            "risk_flags": risk_flags,
        }

    def _task_type(self, target: pd.Series, datetime_columns: list[str], metadata: dict[str, Any]) -> str:
        if metadata.get("task_type"):
            return str(metadata["task_type"])
        non_null = target.dropna()
        if non_null.empty:
            return "unknown"
        unique_count = int(non_null.nunique())
        if metadata.get("forecasting") or metadata.get("time_index") or (datetime_columns and metadata.get("target_is_future")):
            return "forecasting"
        if pd.api.types.is_numeric_dtype(non_null) and unique_count > max(20, int(len(non_null) * 0.1)):
            return "regression"
        if unique_count == 2:
            return "binary_classification"
        if unique_count > 2:
            return "multiclass_classification"
        return "unknown"

    def _datetime_columns(self, df: pd.DataFrame) -> list[str]:
        columns: list[str] = []
        for col in df.columns:
            series = df[col]
            if pd.api.types.is_datetime64_any_dtype(series):
                columns.append(str(col))
                continue
            if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
                sample = series.dropna().astype(str).head(30)
                if len(sample) < 3:
                    continue
                parsed = pd.to_datetime(sample, errors="coerce")
                if float(parsed.notna().mean()) >= 0.8:
                    columns.append(str(col))
        return columns

    def _text_columns(self, df: pd.DataFrame) -> list[str]:
        columns: list[str] = []
        for col in df.select_dtypes(include=["object", "string"]).columns:
            sample = df[col].dropna().astype(str).head(100)
            if sample.empty:
                continue
            avg_len = float(sample.str.len().mean())
            avg_words = float(sample.str.split().map(len).mean())
            if avg_len >= 80 or avg_words >= 10:
                columns.append(str(col))
        return columns

    def _image_path_columns(self, df: pd.DataFrame) -> list[str]:
        suffixes = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff")
        columns: list[str] = []
        for col in df.select_dtypes(include=["object", "string"]).columns:
            sample = df[col].dropna().astype(str).head(100)
            if sample.empty:
                continue
            if float(sample.str.lower().str.endswith(suffixes).mean()) >= 0.5:
                columns.append(str(col))
        return columns

    def _high_cardinality_columns(self, df: pd.DataFrame) -> list[str]:
        columns: list[str] = []
        row_count = max(len(df), 1)
        for col in df.select_dtypes(include=["object", "category", "string"]).columns:
            unique_count = int(df[col].nunique(dropna=True))
            if unique_count >= 20 and unique_count / row_count >= 0.2:
                columns.append(str(col))
        return columns

    def _suspected_leakage_columns(self, df: pd.DataFrame, target: pd.Series, target_col: str) -> list[str]:
        columns: list[str] = []
        target_name = target_col.lower()
        for col in df.columns:
            lowered = str(col).lower()
            if target_name and target_name in lowered and lowered != target_name:
                columns.append(str(col))
                continue
            if target.empty or df[col].nunique(dropna=True) <= 1:
                continue
            try:
                if pd.api.types.is_numeric_dtype(df[col]) and pd.api.types.is_numeric_dtype(target):
                    corr = float(abs(np.corrcoef(df[col].fillna(0), target.fillna(0))[0, 1]))
                    if np.isfinite(corr) and corr >= 0.995:
                        columns.append(str(col))
            except Exception:
                continue
        return columns

    def _imbalance_ratio(self, target: pd.Series) -> float:
        counts = target.dropna().value_counts()
        if len(counts) < 2:
            return 1.0
        smallest = max(float(counts.min()), 1.0)
        return float(counts.max() / smallest)

    def _risk_flags(self, missing_pct: float, imbalance_ratio: float, leakage_columns: list[str], target: pd.Series, task_type: str) -> list[str]:
        flags: list[str] = []
        if missing_pct > 15.0:
            flags.append("high_missingness")
        elif missing_pct > 3.0:
            flags.append("moderate_missingness")
        if self._is_classification_task(task_type):
            if imbalance_ratio >= 5.0:
                flags.append("major_imbalance")
            elif imbalance_ratio >= 2.0:
                flags.append("moderate_imbalance")
        if leakage_columns:
            flags.append("suspected_leakage")
        if target.dropna().nunique() <= 1:
            flags.append("single_target_value")
        return flags

    def _is_classification_task(self, task_type: str) -> bool:
        return task_type in {"classification", "binary_classification", "multiclass_classification"}

    def _modalities(
        self,
        df: pd.DataFrame,
        numeric_columns: list[str],
        categorical_columns: list[str],
        text_columns: list[str],
        image_path_columns: list[str],
        datetime_columns: list[str],
    ) -> list[str]:
        modalities = ["tabular"] if numeric_columns or categorical_columns else []
        if text_columns:
            modalities.append("text")
        if image_path_columns:
            modalities.append("image")
        if datetime_columns:
            modalities.append("timeseries")
        if self._looks_physics_math(df):
            modalities.append("physics_math")
        if len(set(modalities) - {"tabular"}) >= 2:
            modalities.append("multimodal")
        return list(dict.fromkeys(modalities or ["tabular"]))

    def _looks_physics_math(self, df: pd.DataFrame) -> bool:
        names = {str(col).lower() for col in df.columns}
        groups = [
            {"height", "weight", "speed", "velocity", "acceleration", "force", "mass", "distance", "time"},
            {"yards", "touchdown", "sprint", "dash", "vertical", "combine", "bench", "broad"},
            {"voltage", "current", "resistance", "pressure", "temperature", "energy", "power"},
        ]
        return any(len({term for term in group if any(term in name for name in names)}) >= 2 for group in groups)

    def _complexity_score(
        self,
        *,
        n_rows: int,
        n_cols: int,
        missing_pct: float,
        imbalance_ratio: float,
        text_columns: list[str],
        image_path_columns: list[str],
        datetime_columns: list[str],
        high_cardinality_columns: list[str],
        risk_flags: list[str],
    ) -> float:
        score = 0.0
        score += min(n_cols / 120.0, 0.18)
        score += min(missing_pct / 100.0, 0.2)
        score += min(max(imbalance_ratio - 1.0, 0.0) / 20.0, 0.16)
        score += 0.08 if n_rows < 100 else 0.0
        score += min(len(high_cardinality_columns) * 0.06, 0.18)
        score += min((len(text_columns) + len(image_path_columns) + len(datetime_columns)) * 0.08, 0.24)
        score += min(len(risk_flags) * 0.08, 0.24)
        return float(max(0.0, min(1.0, score)))
