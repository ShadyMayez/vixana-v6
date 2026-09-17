from __future__ import annotations

from copy import deepcopy
from typing import Any

import mlflow

from . import align_features_for_estimator, build_estimator, compute_primary_metric


class TrainingEngine:
    def __init__(self) -> None:
        mlflow.set_tracking_uri("file:./mlruns")

    def train(
        self,
        model_name: str,
        task_type: str,
        best_params: dict[str, Any],
        X_train,
        X_val,
        y_train,
        y_val,
        target_metric: float,
        patience: int = 10,
        stop_fn=None,
        model_builder=None,
    ) -> tuple[Any, list[dict[str, float]], str]:
        history: list[dict[str, float]] = []
        best_score = float("-inf")
        best_model = None
        no_improve = 0

        # --- Epoch budget depends on whether the model is iterative -----------
        # Non-iterative models (RandomForest, LogisticRegression, SVC, etc.)
        # produce identical results on every refit — running multiple epochs
        # wastes budget and generates false EARLY_STOPPED plateau signals.
        iterative_models = {
            "XGBoost", "LightGBM", "XGBoostRegressor", "LightGBMRegressor",
            "CatBoost", "CatBoostRegressor",
            "HistGradientBoosting", "HistGradientBoostingRegressor",
            "GradientBoosting", "GradientBoostingRegressor",
            "AdaBoost", "AdaBoostRegressor",
        }
        if model_name in {"VixanaTabularNNClassifier", "VixanaTabularNNRegressor"}:
            epochs = 1
        elif model_name in iterative_models and "n_estimators" in best_params:
            # Geometric warm-start: 50% → 70% → 85% → 95% → 100%
            epochs = 5
        else:
            # Non-iterative: single fit, single eval — no false plateau signals
            epochs = 1

        # Geometric scaling fractions for iterative models
        _SCALE_FRACTIONS = [0.50, 0.70, 0.85, 0.95, 1.0]

        with mlflow.start_run(run_name=f"train_{model_name}", nested=True):
            for epoch in range(epochs):
                if stop_fn and stop_fn() and best_model is not None:
                    return best_model, history, "CONFIRMED"
                params = dict(best_params)
                if "n_estimators" in params and epochs > 1:
                    frac = _SCALE_FRACTIONS[epoch] if epoch < len(_SCALE_FRACTIONS) else 1.0
                    params["n_estimators"] = max(10, int(params["n_estimators"] * frac))
                model = model_builder(params) if model_builder is not None else build_estimator(model_name, task_type, params)
                model.fit(X_train, y_train)
                y_pred = model.predict(X_val)
                y_proba = self._predict_score(model, X_val, task_type)
                score = compute_primary_metric(task_type, y_val, y_pred, y_proba)
                history.append({"epoch": float(epoch), "val_score": float(score)})
                mlflow.log_metric("val_score", score, step=epoch)

                if score > best_score:
                    best_score = score
                    best_model = deepcopy(model)
                    no_improve = 0
                else:
                    no_improve += 1

                if no_improve >= patience:
                    return best_model, history, "EARLY_STOPPED"

        return best_model, history, "BUDGET_EXHAUSTED"

    def _predict_score(self, model, X, task_type: str):
        if task_type != "classification":
            return None
        eval_X = X
        underlying_model = model
        if hasattr(model, "named_steps") and "model" in getattr(model, "named_steps", {}):
            underlying_model = model.named_steps["model"]
        eval_X = align_features_for_estimator(underlying_model, X)
        if hasattr(model, "predict_proba"):
            proba = model.predict_proba(eval_X)
            if proba.ndim == 2 and proba.shape[1] > 1:
                return proba[:, 1]
            return proba
        if hasattr(model, "decision_function"):
            return model.decision_function(eval_X)
        return None
