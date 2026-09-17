"""
TabPFN Adapter for Vixana V5.

Integrates TabPFN / Tabular Transformer into Vixana's ExternalAutoMLAdapter interface.
Provides fast forward-pass prior-data fitted predictions for small-N tabular tasks (N <= 10,000, features <= 500).
Gracefully falls back to VixanaTabularNNClassifier when TabPFN auth token is unavailable.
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


class TabPFNAdapter(ExternalAutoMLAdapter):
    """Adapter for TabPFN and Vixana Tabular Transformer models."""

    def __init__(self) -> None:
        pass

    @property
    def name(self) -> str:
        return "TabPFN"

    @property
    def version(self) -> str:
        try:
            import tabpfn
            return getattr(tabpfn, "__version__", "1.0.0")
        except Exception:
            return "vixana_native_nn"

    @property
    def capabilities(self) -> ModelCapabilities:
        max_rows = 5_000
        try:
            from backend.brain.v5.plan_b_config import get_plan_b_config
            if get_plan_b_config().ml_device != "cpu":
                max_rows = 10_000
        except Exception:
            pass

        return ModelCapabilities(
            supported_task_types=[TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION],
            categorical_handling=CategoricalHandling.REQUIRES_ENCODING,
            missing_value_handling=MissingValueHandling.REQUIRES_IMPUTATION,
            min_dataset_rows=10,
            max_dataset_rows=max_rows,
            min_features=1,
            max_features=500,
            gpu_required=False,
            expected_latency=LatencyClass.FAST,
            memory_class=MemoryClass.MEDIUM,
            supports_predict_proba=True,
            supports_feature_importance=False,
            safe_for_default_install=True,
        )

    def is_available(self) -> bool:
        # VixanaTabPFNClassifier has a native PyTorch fallback (VixanaTabularNNClassifier),
        # so this adapter is always functional even without external token.
        return True

    def validate_schema(self, profile: SchemaProfile) -> ValidationResult:
        if profile.n_rows < 10:
            return ValidationResult(valid=False, reason="Dataset requires at least 10 rows.")

        is_cpu = True
        try:
            from backend.brain.v5.plan_b_config import get_plan_b_config
            is_cpu = (get_plan_b_config().ml_device == "cpu")
        except Exception:
            pass

        max_rows = 5_000 if is_cpu else 10_000
        if profile.n_rows > max_rows:
            return ValidationResult(
                valid=False,
                reason=f"Dataset rows ({profile.n_rows}) exceed TabPFN {'CPU' if is_cpu else 'GPU'} limit ({max_rows:,}).",
            )
        if profile.n_features > 500:
            return ValidationResult(valid=False, reason=f"Feature count ({profile.n_features}) exceeds TabPFN limit (500).")
        return ValidationResult(valid=True)

    def estimate_resources(self, profile: SchemaProfile) -> ResourceEstimate:
        est_sec = min(30.0, max(2.0, profile.n_rows / 1000.0 * 3.0))
        return ResourceEstimate(
            memory_mb=1000.0,
            wall_time_seconds=est_sec,
            gpu_required=False,
            reason="TabPFN / Tabular Transformer forward-pass budget",
        )

    def create_recipe(
        self,
        profile: SchemaProfile,
        stage_context: dict[str, Any] | None = None,
    ) -> Recipe:
        task_str = "classification" if profile.task_type in (TaskType.BINARY, TaskType.MULTICLASS) else "regression"
        return Recipe(
            adapter_name=self.name,
            model_params={
                "task": task_str,
                "random_state": (stage_context or {}).get("seed", 42),
            },
        )

    def _prepare_features(
        self, X: pd.DataFrame, encoders: dict[str, Any] | None = None
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight"}
        clean_X = X.drop(columns=[c for c in control_cols if c in X.columns], errors="ignore").copy()
        
        is_training = encoders is None
        learned_encoders = encoders if encoders is not None else {}

        for col in clean_X.columns:
            if not np.issubdtype(clean_X[col].dtype, np.number):
                if is_training:
                    # Learn category mapping
                    unique_vals, mapping = pd.factorize(clean_X[col])
                    learned_encoders[col] = {val: idx for idx, val in enumerate(mapping)}
                    clean_X[col] = unique_vals
                else:
                    mapping = learned_encoders.get(col, {})
                    clean_X[col] = clean_X[col].map(mapping).fillna(-1).astype(int)
            else:
                if is_training:
                    med = float(clean_X[col].median())
                    learned_encoders[f"{col}__median"] = med
                    clean_X[col] = clean_X[col].fillna(med if not np.isnan(med) else 0.0)
                else:
                    med = learned_encoders.get(f"{col}__median", 0.0)
                    clean_X[col] = clean_X[col].fillna(med)

        return clean_X, learned_encoders

    def fit_oof(
        self,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        recipe: Recipe,
        budget_seconds: float = 300.0,
    ) -> FittedModel:
        from backend.agents.custom_tabular_nn import VixanaTabPFNClassifier, VixanaTabPFNRegressor

        X_tr_proc, encoders = self._prepare_features(X_train)
        X_va_proc, _ = self._prepare_features(X_val, encoders=encoders)

        is_regression = recipe.model_params.get("task") == "regression" or y_train.nunique() > 20
        random_state = recipe.model_params.get("random_state", 42)

        # Convert y to appropriate numeric format
        y_mapping = None
        if not is_regression and (y_train.dtype == object or isinstance(y_train.iloc[0], str)):
            y_codes, y_mapping = pd.factorize(y_train)
            y_train_num = y_codes
        else:
            y_train_num = y_train.values

        if is_regression:
            model = VixanaTabPFNRegressor(random_state=random_state)
        else:
            model = VixanaTabPFNClassifier(random_state=random_state)

        model.fit(X_tr_proc, y_train_num)

        # Compute validation score
        val_score = 0.0
        try:
            if is_regression:
                from sklearn.metrics import r2_score
                preds = model.predict(X_va_proc)
                val_score = float(r2_score(y_val, preds))
            else:
                from sklearn.metrics import accuracy_score
                preds = model.predict(X_va_proc)
                y_val_num = y_val.map({v: k for k, v in enumerate(y_mapping)}).values if y_mapping is not None else y_val.values
                val_score = float(accuracy_score(y_val_num, preds))
        except Exception:
            pass

        return FittedModel(
            adapter_name=self.name,
            model_object={
                "model": model,
                "encoders": encoders,
                "y_mapping": y_mapping,
                "is_regression": is_regression,
            },
            training_score=val_score,
            metadata={
                "backend": getattr(model, "fit_backend_", "unknown"),
                "is_regression": is_regression,
            },
        )

    def predict(self, fitted_model: FittedModel, X: pd.DataFrame) -> np.ndarray:
        obj = fitted_model.model_object
        model = obj["model"]
        encoders = obj["encoders"]
        y_mapping = obj["y_mapping"]

        X_proc, _ = self._prepare_features(X, encoders=encoders)
        preds = model.predict(X_proc)

        if y_mapping is not None and len(y_mapping) > 0:
            # Map back to original labels if factorized
            return np.array([y_mapping[int(p)] if 0 <= int(p) < len(y_mapping) else p for p in preds])
        return np.asarray(preds)

    def predict_proba(self, fitted_model: FittedModel, X: pd.DataFrame) -> np.ndarray:
        obj = fitted_model.model_object
        model = obj["model"]
        encoders = obj["encoders"]

        X_proc, _ = self._prepare_features(X, encoders=encoders)
        if hasattr(model, "predict_proba"):
            return model.predict_proba(X_proc)
        preds = model.predict(X_proc)
        # Fallback dummy proba
        n_classes = len(np.unique(preds))
        n_samples = len(X)
        probs = np.zeros((n_samples, max(2, n_classes)))
        for i, p in enumerate(preds):
            idx = min(int(p), probs.shape[1] - 1) if p >= 0 else 0
            probs[i, idx] = 1.0
        return probs
