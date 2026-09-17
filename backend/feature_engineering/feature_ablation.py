from __future__ import annotations

from typing import Any

import pandas as pd

from backend.agents import build_estimator, compute_primary_metric
from backend.agents.feature_engineer import FeatureEngineer
from .domain_feature_engineer import DomainFeatureEngineer


class FeatureAblation:
    def __init__(self) -> None:
        self.domain_engineer = DomainFeatureEngineer()

    def run(
        self,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        profile: dict[str, Any],
        family_hypotheses: list[dict[str, Any]],
        time_series_profile: dict[str, Any] | None = None,
    ) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]]]:
        current_train = train_df.copy()
        current_val = val_df.copy()
        baseline_score, baseline_model = self._quick_score(current_train, current_val, target_col, profile, time_series_profile)
        results: list[dict[str, Any]] = []

        for family in family_hypotheses:
            family_name = family.get("name", "")
            if family_name == "encoding_strategy_tournament":
                continue
            candidate = self.domain_engineer.apply_family(family_name, current_train, current_val, target_col)
            if not candidate.created_features:
                continue
            score, model_name = self._quick_score(candidate.train_df, candidate.val_df, target_col, profile, time_series_profile)
            delta = score - baseline_score
            kept = delta >= 0.001
            results.append(
                {
                    "feature_family": family_name,
                    "created_features": candidate.created_features,
                    "score_delta": round(delta, 6),
                    "baseline_score": round(baseline_score, 6),
                    "baseline_model": baseline_model,
                    "best_quick_model": model_name,
                    "kept": kept,
                    "reason": "Improved the strongest quick baseline." if kept else "Did not improve the strongest quick baseline enough.",
                }
            )
            if kept:
                current_train = candidate.train_df
                current_val = candidate.val_df
                baseline_score = score
                baseline_model = model_name
        return current_train, current_val, results

    def _quick_score(
        self,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        profile: dict[str, Any],
        time_series_profile: dict[str, Any] | None,
    ) -> tuple[float, str]:
        engineer = FeatureEngineer()
        X_train, y_train, _, bundle = engineer.fit_transform(profile, train_df, target_col, time_series_profile=time_series_profile)
        X_val, y_val = engineer.transform(profile, val_df, target_col, bundle, time_series_profile=time_series_profile)
        model_names = self._model_panel(profile["task_type"])
        best_score = float("-inf")
        best_model = ""
        for model_name in model_names:
            try:
                model = build_estimator(model_name, profile["task_type"], {})
                model.fit(X_train, y_train)
                preds = model.predict(X_val)
                proba = model.predict_proba(X_val)[:, 1] if profile["task_type"] == "classification" and hasattr(model, "predict_proba") else None
                score = float(compute_primary_metric(profile["task_type"], y_val, preds, proba))
            except Exception:
                score = float("-inf")
            if score > best_score:
                best_score = score
                best_model = model_name
        return best_score, best_model

    def _model_panel(self, task_type: str) -> list[str]:
        if task_type == "classification":
            return ["RidgeClassifier", "HistGradientBoosting", "RandomForest", "ExtraTrees"]
        return ["Ridge", "HistGradientBoostingRegressor", "RandomForestRegressor", "ExtraTreesRegressor"]
