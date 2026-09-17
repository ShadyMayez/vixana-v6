from __future__ import annotations

from typing import Any


class KBExperimentGenerator:
    def _default_model(self, task_type: str, card_id: str, template: str) -> str:
        lowered = f"{card_id} {template}".lower()
        if "catboost" in lowered:
            return "CatBoost" if task_type == "classification" else "CatBoostRegressor"
        if "lightgbm" in lowered:
            return "LightGBM" if task_type == "classification" else "LightGBMRegressor"
        if "xgboost" in lowered:
            return "XGBoost" if task_type == "classification" else "XGBoostRegressor"
        if "neural" in lowered or "embedding" in lowered:
            return "VixanaTabularNNClassifier" if task_type == "classification" else "VixanaTabularNNRegressor"
        if "benchmark" in lowered or "baseline" in lowered:
            return "LogisticRegression" if task_type == "classification" else "ElasticNet"
        return "HistGradientBoosting" if task_type == "classification" else "HistGradientBoostingRegressor"

    def _preprocessing_steps(self, card_id: str, template: str) -> list[str]:
        lowered = f"{card_id} {template}".lower()
        if "catboost" in lowered:
            return ["catboost_native_categoricals"]
        if "target" in lowered:
            return ["target_encoding_crossfit"]
        if "hash" in lowered:
            return ["hashing_encoding"]
        if "frequency" in lowered or "count" in lowered:
            return ["frequency_encoding"]
        if "threshold" in lowered or "calibration" in lowered:
            return ["threshold_tuning"]
        return [template]

    def generate(
        self,
        *,
        dataset_profile: dict[str, Any],
        sherlock_deduction: dict[str, Any],
        target_not_met: dict[str, Any],
        retrieved_cards: list[dict[str, Any]],
        clue_ledger: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        experiments: list[dict[str, Any]] = []
        task_type = dataset_profile.get("task_type", "classification")
        for card in retrieved_cards:
            for template in card.get("experiment_templates", [])[:2]:
                card_id = card.get("id", "")
                model = self._default_model(task_type, card_id, template)
                feature_engineering = clue_ledger[-1].get("next_deeper_questions", []) if clue_ledger else []
                if not feature_engineering and card_id == "feature_engineering":
                    feature_engineering = ["interaction_family", "domain_ratios", "group_normalization"]
                if not feature_engineering and card_id == "missingness_handling":
                    feature_engineering = ["missing_indicators", "missing_count_per_row"]
                experiments.append(
                    {
                        "experiment_id": f"{card_id}::{template}",
                        "source_card": card_id,
                        "hypothesis": f"{card.get('title')} suggests {template}",
                        "pipeline_changes": {
                            "preprocessing": self._preprocessing_steps(card_id, template),
                            "feature_engineering": feature_engineering,
                            "model": model,
                            "hpo": {},
                            "validation": dataset_profile.get("validation_strategy", "standard"),
                            "metric": target_not_met.get("primary_metric", "accuracy"),
                        },
                        "expected_lift": "high" if card.get("priority", 0) >= 0.95 else "medium",
                        "risk": ", ".join(card.get("anti_patterns", [])[:1]) or "normal experimentation risk",
                        "budget": "quick" if "benchmark" in template or "threshold" in template else "medium",
                        "success_criteria": f"Improve {target_not_met.get('primary_metric', 'accuracy')} toward {target_not_met.get('target_score')}",
                    }
                )
        return experiments[:12]
