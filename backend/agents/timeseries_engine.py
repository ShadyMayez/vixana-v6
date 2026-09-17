from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from .knowledge_registry import KnowledgeRegistry, pydantic_dump, pydantic_validate


class TimeSeriesFeaturePlan(BaseModel):
    feature_type: str
    examples: list[str] = Field(default_factory=list)
    leakage_warning: str


class TimeSeriesModelCandidate(BaseModel):
    model: str
    why: str
    confidence: float


class TimeSeriesReasoning(BaseModel):
    is_time_series: bool
    time_column: str | None = None
    frequency: str = "unknown"
    task_variant: str = "unknown"
    temporal_risks: list[str] = Field(default_factory=list)
    validation_strategy: str = "chronological_split"
    feature_plan: list[TimeSeriesFeaturePlan] = Field(default_factory=list)
    model_candidates: list[TimeSeriesModelCandidate] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)
    summary: str = ""


class TimeSeriesEngine:
    """Lightweight time-series specialist that keeps validation leakage-safe."""

    def __init__(self, knowledge_registry: KnowledgeRegistry) -> None:
        self.knowledge_registry = knowledge_registry
        self.registry = self.knowledge_registry.timeseries_registry()

    def reason_and_prepare(
        self,
        df: pd.DataFrame,
        target_col: str,
        sherlock_deduction: dict[str, Any],
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        time_profile = sherlock_deduction.get("time_series_profile", {}) or {}
        if not time_profile.get("is_time_series"):
            empty = TimeSeriesReasoning(is_time_series=False, summary="No time-aware routing was required.")
            return df.copy(), pydantic_dump(empty)

        time_column = time_profile.get("time_column")
        if not time_column or time_column not in df.columns:
            empty = TimeSeriesReasoning(is_time_series=False, summary="A time column was not available at runtime.")
            return df.copy(), pydantic_dump(empty)

        prepared = df.copy()
        prepared[time_column] = pd.to_datetime(prepared[time_column], errors="coerce")
        prepared = prepared.sort_values(time_column).reset_index(drop=True)
        frequency = time_profile.get("frequency", "unknown")
        task_variant = "forecasting" if sherlock_deduction.get("task_type") == "forecasting" else f"time_aware_{'classification' if 'classification' in sherlock_deduction.get('task_type', '') else 'regression'}"
        feature_plan = [
            {
                "feature_type": "lag",
                "examples": self._default_lag_examples(frequency, target_col),
                "leakage_warning": "Lag features must be built from past rows only.",
            },
            {
                "feature_type": "rolling",
                "examples": [f"{target_col}_rolling_mean_7", f"{target_col}_rolling_std_7"],
                "leakage_warning": "Rolling windows must exclude the current and future target.",
            },
            {
                "feature_type": "calendar",
                "examples": [f"{time_column}_month", f"{time_column}_weekday", f"{time_column}_is_weekend"],
                "leakage_warning": "Calendar parts are safe only if derived from the observed timestamp.",
            },
        ]
        candidates = [
            {"model": "LightGBM", "why": "Lagged boosting is a strong local baseline for time-aware tabular data.", "confidence": 0.86},
            {"model": "XGBoost", "why": "Boosted trees can absorb nonlinear lag interactions and exogenous signals.", "confidence": 0.82},
            {"model": "RandomForest", "why": "A tree ensemble baseline helps verify whether boosting-specific tuning is necessary.", "confidence": 0.67},
        ]
        payload = {
            "is_time_series": True,
            "time_column": time_column,
            "frequency": frequency,
            "task_variant": task_variant,
            "temporal_risks": [
                "future leakage if random split is used",
                "rolling features must be generated after chronological ordering",
            ],
            "validation_strategy": "chronological_split" if frequency != "irregular" else "rolling_origin",
            "feature_plan": feature_plan,
            "model_candidates": candidates,
            "avoid": ["random split", "future-aware rolling statistics", "target encoding on future labels"],
            "summary": f"Time-aware routing is active using {time_column} with {frequency} cadence and leakage-safe validation.",
        }
        return prepared, pydantic_dump(pydantic_validate(TimeSeriesReasoning, payload))

    def chronological_split(
        self,
        X: pd.DataFrame,
        y,
        test_size: float = 0.2,
    ):
        cutoff = max(1, int(len(X) * (1 - test_size)))
        return X.iloc[:cutoff].copy(), X.iloc[cutoff:].copy(), y.iloc[:cutoff].copy(), y.iloc[cutoff:].copy()

    def _default_lag_examples(self, frequency: str, target_col: str) -> list[str]:
        if frequency == "hourly":
            lags = [1, 2, 6, 12, 24]
        elif frequency == "monthly":
            lags = [1, 2, 3, 6, 12]
        else:
            lags = [1, 2, 3, 7, 14]
        return [f"{target_col}_lag_{lag}" for lag in lags]
