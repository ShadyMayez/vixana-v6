from __future__ import annotations

from typing import Any

import pandas as pd

from backend.agents import build_estimator, compute_primary_metric
from backend.agents.feature_engineer import FeatureEngineer


class EncodingStrategyTournament:
    BASE_STRATEGIES = ["rare_one_hot", "target", "ordinal", "frequency", "count", "hashing"]

    def run(
        self,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        profile: dict[str, Any],
        time_series_profile: dict[str, Any] | None = None,
        swarm_stage: str = "normal",
        available_models: list[str] | None = None,
    ) -> dict[str, Any]:
        high_card_cols = list(profile.get("high_cardinality_cols", []))
        if not high_card_cols:
            return {"results": [], "best_strategy": "", "score_by_strategy": {}, "selected_reason": "No high-cardinality columns detected."}

        strategies = self._candidate_strategy_maps(high_card_cols, profile, train_df)
        available_models = available_models or []
        score_by_strategy: dict[str, float] = {}
        column_results: list[dict[str, Any]] = []
        best_strategy_name = ""
        best_strategy_map: dict[str, str] = {}
        best_strategy_score = float("-inf")
        best_model_name = ""

        for strategy_name, strategy_map in strategies:
            profile_variant = dict(profile)
            profile_variant["high_cardinality_strategy"] = strategy_map
            try:
                strategy_score, model_name, per_model_scores = self._score_strategy_map(
                    profile_variant,
                    train_df,
                    val_df,
                    target_col,
                    time_series_profile=time_series_profile,
                    available_models=available_models,
                )
            except Exception:
                strategy_score = float("-inf")
                model_name = ""
                per_model_scores = {}

            score_by_strategy[strategy_name] = float(strategy_score)
            if strategy_score > best_strategy_score:
                best_strategy_score = float(strategy_score)
                best_strategy_name = strategy_name
                best_strategy_map = dict(strategy_map)
                best_model_name = model_name
            column_results.append(
                {
                    "strategy_name": strategy_name,
                    "strategy_map": dict(strategy_map),
                    "score": float(strategy_score),
                    "best_model": model_name,
                    "score_by_model": per_model_scores,
                }
            )

        results: list[dict[str, Any]] = []
        for column in high_card_cols:
            column_results_for_column = [item for item in column_results if column in item["strategy_map"]]
            best_for_column = max(column_results_for_column, key=lambda item: item["score"], default={})
            results.append(
                {
                    "column": column,
                    "strategies_tested": [name for name, _ in strategies],
                    "best_strategy": best_for_column.get("strategy_name", best_strategy_name),
                    "best_strategy_map": best_for_column.get("strategy_map", best_strategy_map),
                    "score_by_strategy": score_by_strategy,
                    "score_by_model": best_for_column.get("score_by_model", {}),
                    "best_model": best_for_column.get("best_model", best_model_name),
                    "selected_reason": (
                        f"{best_for_column.get('strategy_name', best_strategy_name)} produced the strongest quick validation baseline "
                        f"across the representative model panel."
                    ),
                }
            )

        return {
            "results": results,
            "best_strategy": best_strategy_name,
            "best_strategy_map": best_strategy_map,
            "score_by_strategy": score_by_strategy,
            "best_model": best_model_name,
            "selected_reason": f"Selected {best_strategy_name} after quick encoding tournament on the training split.",
        }

    def _candidate_strategy_maps(
        self,
        high_card_cols: list[str],
        profile: dict[str, Any],
        train_df: pd.DataFrame,
    ) -> list[tuple[str, dict[str, str]]]:
        strategy_maps: list[tuple[str, dict[str, str]]] = []
        base = dict(profile.get("high_cardinality_strategy", {}))
        for strategy in self.BASE_STRATEGIES:
            strategy_map = dict(base)
            for column in high_card_cols:
                strategy_map[column] = strategy
            strategy_maps.append((strategy, strategy_map))

        heuristic_map = dict(base)
        for column in high_card_cols:
            unique_count = int(train_df[column].nunique(dropna=True)) if column in train_df.columns else 0
            if unique_count >= 200:
                heuristic_map[column] = "target"
            elif unique_count >= 100:
                heuristic_map[column] = "frequency"
            elif unique_count >= 30:
                heuristic_map[column] = "count"
            else:
                heuristic_map[column] = "rare_one_hot"
        strategy_maps.append(("heuristic_mixed", heuristic_map))

        deduped: list[tuple[str, dict[str, str]]] = []
        seen: set[tuple[tuple[str, str], ...]] = set()
        for name, strategy_map in strategy_maps:
            key = tuple(sorted(strategy_map.items()))
            if key in seen:
                continue
            seen.add(key)
            deduped.append((name, strategy_map))
        return deduped

    def _score_strategy_map(
        self,
        profile_variant: dict[str, Any],
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        target_col: str,
        *,
        time_series_profile: dict[str, Any] | None,
        available_models: list[str],
    ) -> tuple[float, str, dict[str, float]]:
        engineer = FeatureEngineer()
        X_train, y_train, _, bundle = engineer.fit_transform(profile_variant, train_df, target_col, time_series_profile=time_series_profile)
        X_val, y_val = engineer.transform(profile_variant, val_df, target_col, bundle, time_series_profile=time_series_profile)
        model_names = self._model_panel(profile_variant["task_type"], available_models)
        scores: dict[str, float] = {}
        best_score = float("-inf")
        best_model = ""
        for model_name in model_names:
            try:
                model = build_estimator(model_name, profile_variant["task_type"], {})
                model.fit(X_train, y_train)
                preds = model.predict(X_val)
                proba = y_proba = None
                if profile_variant["task_type"] == "classification" and hasattr(model, "predict_proba"):
                    y_proba = model.predict_proba(X_val)
                    if getattr(y_proba, "ndim", 1) == 2 and y_proba.shape[1] > 1:
                        proba = y_proba[:, 1]
                    else:
                        proba = y_proba
                score = compute_primary_metric(profile_variant["task_type"], y_val, preds, proba)
                scores[model_name] = float(score)
                if score > best_score:
                    best_score = float(score)
                    best_model = model_name
            except Exception as exc:
                scores[model_name] = float("-inf")
        return best_score, best_model, scores

    def _model_panel(self, task_type: str, available_models: list[str]) -> list[str]:
        if task_type == "classification":
            panel = ["RidgeClassifier", "HistGradientBoosting", "RandomForest", "ExtraTrees"]
        else:
            panel = ["Ridge", "HistGradientBoostingRegressor", "RandomForestRegressor", "ExtraTreesRegressor"]
        if not available_models:
            return panel
        filtered = [model for model in panel if model in available_models]
        return filtered or panel
