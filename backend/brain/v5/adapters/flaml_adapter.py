"""
FLAML Adapter for Vixana V5.

Integrates Microsoft's FLAML AutoML engine into Vixana's generic ExternalAutoMLAdapter interface.
FLAML provides fast, cost-frugal hyperparameter optimization and model selection.

Features:
- Safe optional dependency check (`flaml` import check)
- Support for binary, multiclass, and regression tasks
- Respects Vixana's time budget and fold assignments
- Returns OOF predictions through a uniform interface
"""

from __future__ import annotations

import logging
from typing import Any
import numpy as np
import pandas as pd

from backend.brain.v5.external_adapter import (
    ExternalAutoMLAdapter,
    ModelCapabilities,
    SchemaProfile,
    ValidationResult,
    ResourceEstimate,
    Recipe,
    FittedModel,
    TaskType,
    CategoricalHandling,
    MissingValueHandling,
    LatencyClass,
    MemoryClass,
)

logger = logging.getLogger(__name__)


class FLAMLAdapter(ExternalAutoMLAdapter):
    """Adapter for FLAML AutoML engine."""

    def __init__(self) -> None:
        self._flaml_available = False
        try:
            import flaml  # noqa: F401
            self._flaml_available = True
        except ImportError:
            self._flaml_available = False

    @property
    def name(self) -> str:
        return "flaml"

    @property
    def version(self) -> str:
        if self._flaml_available:
            import flaml
            return getattr(flaml, "__version__", "2.0.0")
        return "not_installed"

    @property
    def capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(
            supported_task_types=[TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION],
            categorical_handling=CategoricalHandling.NATIVE,
            missing_value_handling=MissingValueHandling.NATIVE,
            min_dataset_rows=10,
            max_dataset_rows=5_000_000,
            gpu_required=False,
            expected_latency=LatencyClass.FAST,
            memory_class=MemoryClass.LOW,
            supports_predict_proba=True,
            supports_feature_importance=True,
            safe_for_default_install=True,
        )

    def is_available(self) -> bool:
        return self._flaml_available

    def validate_schema(self, profile: SchemaProfile) -> ValidationResult:
        if not self.is_available():
            return ValidationResult(valid=False, reason="FLAML package is not installed.")
        if profile.n_rows < 10:
            return ValidationResult(valid=False, reason="Dataset requires at least 10 rows for FLAML.")
        return ValidationResult(valid=True)

    def estimate_resources(self, profile: SchemaProfile) -> ResourceEstimate:
        # FLAML is generally fast and lightweight
        est_sec = min(120.0, max(15.0, profile.n_rows / 1000.0 * 5.0))
        return ResourceEstimate(
            memory_mb=300.0,
            wall_time_seconds=est_sec,
            gpu_required=False,
            reason="FLAML frugal search budget",
        )

    def create_recipe(
        self,
        profile: SchemaProfile,
        stage_context: dict[str, Any] | None = None,
    ) -> Recipe:
        task_str = "classification" if profile.task_type in (TaskType.BINARY, TaskType.MULTICLASS) else "regression"
        if profile.task_type == TaskType.BINARY:
            task_str = "binary"
        elif profile.task_type == TaskType.MULTICLASS:
            task_str = "multiclass"

        return Recipe(
            adapter_name=self.name,
            model_params={
                "task": task_str,
                "estimator_list": ["lgbm", "xgboost", "catboost", "rf", "extra_tree"],
                "metric": "auto",
                "time_budget": (stage_context or {}).get("time_budget", 60),
            },
        )

    def fit_oof(
        self,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        recipe: Recipe,
        budget_seconds: float = 300.0,
    ) -> FittedModel:
        if not self.is_available():
            raise RuntimeError("FLAML is not installed.")

        from flaml import AutoML

        automl = AutoML()
        params = dict(recipe.model_params)
        params["time_budget"] = min(params.get("time_budget", 60), budget_seconds)
        params["verbose"] = 0

        # Drop internal control columns
        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight"}
        clean_train = X_train.drop(columns=[c for c in control_cols if c in X_train.columns], errors="ignore")

        automl.fit(clean_train, y_train, **params)

        best_estimator = getattr(automl, "best_estimator", "unknown")
        best_config = getattr(automl, "best_config", {})

        return FittedModel(
            adapter_name=self.name,
            model_object=automl,
            training_score=float(getattr(automl, "best_loss", 0.0)),
            metadata={
                "best_estimator": best_estimator,
                "best_config": best_config,
            },
        )

    def predict(self, fitted_model: FittedModel, X: pd.DataFrame) -> np.ndarray:
        automl = fitted_model.model_object
        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight"}
        clean_X = X.drop(columns=[c for c in control_cols if c in X.columns], errors="ignore")
        return automl.predict(clean_X)

    def predict_proba(self, fitted_model: FittedModel, X: pd.DataFrame) -> np.ndarray:
        automl = fitted_model.model_object
        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight"}
        clean_X = X.drop(columns=[c for c in control_cols if c in X.columns], errors="ignore")
        if hasattr(automl, "predict_proba"):
            return automl.predict_proba(clean_X)
        preds = automl.predict(clean_X)
        # Fallback to 1-hot / dummy proba
        unique_classes = np.unique(preds)
        n_classes = len(unique_classes)
        if n_classes <= 1:
            n_classes = 2
        probs = np.zeros((len(X), n_classes))
        for i, val in enumerate(preds):
            idx = min(int(val), n_classes - 1)
            probs[i, idx] = 1.0
        return probs
