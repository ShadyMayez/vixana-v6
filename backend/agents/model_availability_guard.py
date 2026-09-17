from __future__ import annotations

import importlib
from typing import Any

from . import CLASSIFICATION_MODELS, REGRESSION_MODELS


class ModelAvailabilityGuard:
    """Checks whether ranked model hypotheses are actually runnable in the current runtime."""

    FALLBACKS = {
        "CatBoost": ["HistGradientBoosting", "RandomForest", "ExtraTrees"],
        "CatBoostRegressor": ["HistGradientBoostingRegressor", "RandomForestRegressor", "ExtraTreesRegressor"],
        "LightGBM": ["HistGradientBoosting", "RandomForest", "ExtraTrees"],
        "LightGBMRegressor": ["HistGradientBoostingRegressor", "RandomForestRegressor", "ExtraTreesRegressor"],
        "XGBoost": ["HistGradientBoosting", "RandomForest", "ExtraTrees"],
        "XGBoostRegressor": ["HistGradientBoostingRegressor", "RandomForestRegressor", "ExtraTreesRegressor"],
    }

    IMPORT_CHECKS = {
        "CatBoost": ("catboost", "CatBoostClassifier"),
        "CatBoostRegressor": ("catboost", "CatBoostRegressor"),
        "LightGBM": ("lightgbm", "LGBMClassifier"),
        "LightGBMRegressor": ("lightgbm", "LGBMRegressor"),
        "XGBoost": ("xgboost", "XGBClassifier"),
        "XGBoostRegressor": ("xgboost", "XGBRegressor"),
    }

    def _is_runnable(self, model_name: str, registry: dict[str, Any]) -> bool:
        estimator_cls = registry.get(model_name)
        if estimator_cls is None:
            return False
        module_spec = self.IMPORT_CHECKS.get(model_name)
        if not module_spec:
            return True
        try:
            module = importlib.import_module(module_spec[0])
            getattr(module, module_spec[1])
            return True
        except Exception:
            return False

    def inspect(self, hypotheses: list[dict[str, Any]], task_type: str) -> dict[str, Any]:
        registry = CLASSIFICATION_MODELS if task_type == "classification" else REGRESSION_MODELS
        available_models = {name for name in registry if self._is_runnable(name, registry)}
        ranked_models = [item.get("model", "") for item in hypotheses]
        missing_models = [model for model in ranked_models if model and model not in available_models]
        top_ranked = ranked_models[:3]
        top_missing = [model for model in top_ranked if model and model not in available_models]
        top_hypothesis_blocked = bool(top_ranked and top_ranked[0] not in available_models)
        quality_risk = "low"
        if len(top_missing) >= 2:
            quality_risk = "high"
        elif top_hypothesis_blocked or top_missing:
            quality_risk = "medium"
        if len(top_missing) == len(top_ranked) and top_ranked:
            quality_risk = "high"
        return {
            "available_models": sorted(available_models),
            "missing_models": sorted(dict.fromkeys(missing_models)),
            "top_hypothesis_blocked": top_hypothesis_blocked,
            "quality_risk": quality_risk,
            "required_action": "skip_and_replan" if top_missing else "use_fallback",
            "top_missing_models": top_missing,
            "top_three_unavailable": bool(top_ranked and len(top_missing) == len(top_ranked)),
        }

    def filter_and_replan(
        self,
        hypotheses: list[dict[str, Any]],
        task_type: str,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        report = self.inspect(hypotheses, task_type)
        available = set(report["available_models"])
        filtered = [item for item in hypotheses if item.get("model") in available]
        if filtered:
            return filtered, report

        replanned: list[dict[str, Any]] = []
        for item in hypotheses[:5]:
            model = item.get("model", "")
            for fallback in self.FALLBACKS.get(model, []):
                if fallback in available:
                    replanned.append(
                        {
                            **item,
                            "model": fallback,
                            "confidence": max(0.45, float(item.get("confidence", 0.5)) - 0.1),
                            "reason": f"{item.get('reason', 'Unavailable top model')}. Replanned because {model} is unavailable in this runtime.",
                        }
                    )
                    break
        return replanned, report
