"""
Dataset Fingerprinting & Profiling Module.

Extracts dataset profiling patterns (inspired by AutoGluon-Tabular) to construct
a rich, domain-agnostic `DatasetProfile` from raw schema and statistics.

Exposes:
- Task type auto-detection (binary, multiclass, regression)
- Feature semantic role breakdown (numeric, categorical, datetime, text-like, constant)
- Cardinality & missingness profiles
- Dataset complexity index (used for model routing and budget allocation)
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field, asdict
from typing import Any
import numpy as np
import pandas as pd

from backend.brain.v5.external_adapter import TaskType, SchemaProfile

logger = logging.getLogger(__name__)


@dataclass
class DatasetProfile:
    """Rich domain-agnostic profile of a dataset."""

    dataset_fingerprint: str
    n_rows: int
    n_features: int
    target_col: str
    task_type: TaskType
    n_classes: int = 0
    numeric_cols: list[str] = field(default_factory=list)
    categorical_cols: list[str] = field(default_factory=list)
    datetime_cols: list[str] = field(default_factory=list)
    text_like_cols: list[str] = field(default_factory=list)
    constant_cols: list[str] = field(default_factory=list)
    duplicate_cols: list[str] = field(default_factory=list)
    missingness_profile: dict[str, float] = field(default_factory=dict)
    cardinality_profile: dict[str, int] = field(default_factory=dict)
    complexity_score: float = 0.0  # 0.0 (simple) to 1.0 (highly complex)
    recommended_models: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["task_type"] = self.task_type.value
        return d

    def to_schema_profile(self) -> SchemaProfile:
        return SchemaProfile(
            n_rows=self.n_rows,
            n_features=self.n_features,
            task_type=self.task_type,
            n_classes=self.n_classes,
            numeric_count=len(self.numeric_cols),
            categorical_count=len(self.categorical_cols),
            missing_rate=float(np.mean(list(self.missingness_profile.values()))) if self.missingness_profile else 0.0,
            max_cardinality=max(self.cardinality_profile.values()) if self.cardinality_profile else 0,
        )


def profile_dataset(df: pd.DataFrame, target_col: str) -> DatasetProfile:
    """
    Construct a complete DatasetProfile from a DataFrame without touching holdout splits.
    """
    control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", target_col}
    feature_cols = [c for c in df.columns if c not in control_cols]

    # Target audit
    y = df[target_col].dropna()
    n_unique_y = y.nunique()

    if pd.api.types.is_float_dtype(y) or n_unique_y > 20:
        task_type = TaskType.REGRESSION
        n_classes = 0
    elif n_unique_y == 2:
        task_type = TaskType.BINARY
        n_classes = 2
    else:
        task_type = TaskType.MULTICLASS
        n_classes = int(n_unique_y)

    numeric_cols: list[str] = []
    categorical_cols: list[str] = []
    datetime_cols: list[str] = []
    text_like_cols: list[str] = []
    constant_cols: list[str] = []
    missingness: dict[str, float] = {}
    cardinality: dict[str, int] = {}

    for col in feature_cols:
        series = df[col]
        missing_rate = float(series.isnull().mean())
        missingness[col] = round(missing_rate, 4)

        nunique = int(series.nunique(dropna=True))
        cardinality[col] = nunique

        if nunique <= 1:
            constant_cols.append(col)
            continue

        if pd.api.types.is_datetime64_any_dtype(series):
            datetime_cols.append(col)
        elif pd.api.types.is_numeric_dtype(series):
            numeric_cols.append(col)
        else:
            # String / object column: check if text-like or categorical
            avg_length = series.astype(str).str.len().mean()
            if avg_length > 50 and nunique > 50:
                text_like_cols.append(col)
            else:
                categorical_cols.append(col)

    # Compute complexity score (0.0 to 1.0)
    row_factor = min(1.0, len(df) / 100_000.0)
    col_factor = min(1.0, len(feature_cols) / 200.0)
    cat_ratio = len(categorical_cols) / max(1, len(feature_cols))
    missing_ratio = float(np.mean(list(missingness.values()))) if missingness else 0.0

    complexity = float(np.clip(0.3 * row_factor + 0.3 * col_factor + 0.2 * cat_ratio + 0.2 * missing_ratio, 0.0, 1.0))

    # Model routing heuristics (AutoGluon-inspired)
    recommended: list[str] = ["LightGBM", "CatBoost", "XGBoost", "ExtraTrees", "RandomForest"]
    if len(categorical_cols) > 0:
        # CatBoost excels with categoricals
        recommended = ["CatBoost", "LightGBM", "XGBoost", "ExtraTrees", "RandomForest"]
    if len(df) < 500:
        # Small dataset: ExtraTrees and RandomForest often beat boosting
        recommended = ["ExtraTrees", "RandomForest", "CatBoost", "LightGBM", "XGBoost"]

    summary_str = f"rows={len(df)};cols={len(feature_cols)};target={target_col};task={task_type.value}"
    fingerprint = hashlib.md5(summary_str.encode("utf-8")).hexdigest()[:16]

    profile = DatasetProfile(
        dataset_fingerprint=fingerprint,
        n_rows=len(df),
        n_features=len(feature_cols),
        target_col=target_col,
        task_type=task_type,
        n_classes=n_classes,
        numeric_cols=numeric_cols,
        categorical_cols=categorical_cols,
        datetime_cols=datetime_cols,
        text_like_cols=text_like_cols,
        constant_cols=constant_cols,
        missingness_profile=missingness,
        cardinality_profile=cardinality,
        complexity_score=round(complexity, 4),
        recommended_models=recommended,
    )

    logger.info(
        "[DatasetFingerprint] Profiled dataset: fingerprint=%s, rows=%d, features=%d, task=%s, complexity=%.2f",
        fingerprint, len(df), len(feature_cols), task_type.value, complexity,
    )

    return profile
