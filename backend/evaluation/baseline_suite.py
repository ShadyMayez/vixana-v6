from __future__ import annotations

from typing import Any

import pandas as pd

from backend.agents import build_estimator, compute_primary_metric
from backend.agents.feature_engineer import FeatureEngineer


class BaselineSuite:
    def evaluate(
        self,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        profile: dict[str, Any],
        time_series_profile: dict[str, Any] | None = None,
        user_benchmark: float | None = None,
    ) -> dict[str, Any]:
        task_type = profile["task_type"]
        y_train = train_df[target_col]
        y_val = val_df[target_col]
        majority_baseline = float((y_val == y_train.mode().iloc[0]).mean()) if task_type == "classification" and not y_train.empty else 0.0

        results = {
            "majority_class_baseline": majority_baseline,
            "user_benchmark": user_benchmark,
            "baselines": {},
        }
        for model_name in ("LogisticRegression" if task_type == "classification" else "Ridge", "RandomForest" if task_type == "classification" else "RandomForestRegressor"):
            try:
                engineer = FeatureEngineer()
                X_train, y_tr, _, bundle = engineer.fit_transform(profile, train_df, target_col, time_series_profile=time_series_profile)
                X_val, y_va = engineer.transform(profile, val_df, target_col, bundle, time_series_profile=time_series_profile)
                model = build_estimator(model_name, task_type, {})
                model.fit(X_train, y_tr)
                preds = model.predict(X_val)
                proba = model.predict_proba(X_val)[:, 1] if task_type == "classification" and hasattr(model, "predict_proba") else None
                score = compute_primary_metric(task_type, y_va, preds, proba)
                results["baselines"][model_name] = float(score)
            except Exception as exc:
                results["baselines"][model_name] = f"failed: {exc}"
        return results
