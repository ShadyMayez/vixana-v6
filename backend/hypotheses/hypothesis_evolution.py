from __future__ import annotations

from typing import Any

from .hypothesis_schema import MLHypothesis, normalize_hypotheses


class HypothesisEvolutionEngine:
    MODEL_FALLBACKS = {
        "CatBoost": ["HistGradientBoosting", "RandomForest"],
        "LightGBM": ["HistGradientBoosting", "ExtraTrees"],
        "XGBoost": ["HistGradientBoosting", "RandomForest"],
        "HistGradientBoosting": ["ExtraTrees", "RandomForest"],
        "RandomForest": ["ExtraTrees", "HistGradientBoosting"],
        "ExtraTrees": ["HistGradientBoosting", "RandomForest"],
        "LogisticRegression": ["HistGradientBoosting", "RidgeClassifier"],
        "RidgeClassifier": ["LogisticRegression", "HistGradientBoosting"],
    }
    PREPROCESSOR_FALLBACKS = {
        "auto_pipeline": "tree_shape_focus",
        "tree_shape_focus": "categorical_signal_focus",
        "categorical_signal_focus": "linear_signal_probe",
        "linear_signal_probe": "outlier_robust",
        "outlier_robust": "auto_pipeline",
    }

    def evolve(
        self,
        parents: list[MLHypothesis],
        *,
        cycle_index: int,
        limit: int = 4,
        meta_feedback: dict[str, Any] | None = None,
    ) -> list[MLHypothesis]:
        meta_feedback = meta_feedback or {}
        children: list[dict[str, Any]] = []
        top_parents = parents[: max(1, min(3, len(parents)))]
        if len(top_parents) >= 2:
            left = top_parents[0]
            right = top_parents[1]
            children.append(
                {
                    "parent_hypothesis_id": left.hypothesis_id,
                    "model": left.pipeline_plan.model,
                    "preprocessor": right.pipeline_plan.preprocessor,
                    "feature_engineering": sorted(
                        set(left.pipeline_plan.feature_engineering + right.pipeline_plan.feature_engineering)
                    ),
                    "reason": f"Cross-pollinate {left.hypothesis_id} model choice with {right.hypothesis_id} preprocessing and feature cues.",
                    "confidence": round((left.confidence + right.confidence) / 2.0, 4),
                    "validation": left.pipeline_plan.validation,
                    "expected_signal": "Combine two strong hypotheses while preserving leakage-safe validation.",
                    "evidence_refs": [left.hypothesis_id, right.hypothesis_id],
                    "source": "evolution",
                }
            )

        for parent in top_parents:
            next_preprocessor = self.PREPROCESSOR_FALLBACKS.get(parent.pipeline_plan.preprocessor, "auto_pipeline")
            next_model = self._next_model(parent.pipeline_plan.model, meta_feedback)
            children.append(
                {
                    "parent_hypothesis_id": parent.hypothesis_id,
                    "model": parent.pipeline_plan.model,
                    "preprocessor": next_preprocessor,
                    "feature_engineering": list(parent.pipeline_plan.feature_engineering),
                    "reason": f"Test whether {next_preprocessor} improves the signal discovered by {parent.hypothesis_id}.",
                    "confidence": max(0.55, parent.confidence - 0.03),
                    "validation": parent.pipeline_plan.validation,
                    "expected_signal": "Strengthen the same clue direction with a different preprocessing bias.",
                    "evidence_refs": [parent.hypothesis_id],
                    "source": "evolution",
                }
            )
            children.append(
                {
                    "parent_hypothesis_id": parent.hypothesis_id,
                    "model": next_model,
                    "preprocessor": parent.pipeline_plan.preprocessor,
                    "feature_engineering": list(parent.pipeline_plan.feature_engineering),
                    "reason": f"Keep {parent.hypothesis_id} data assumptions but switch the model family to probe generalization.",
                    "confidence": max(0.52, parent.confidence - 0.05),
                    "validation": parent.pipeline_plan.validation,
                    "expected_signal": "Probe whether the learned clue is representation-limited rather than model-limited.",
                    "evidence_refs": [parent.hypothesis_id],
                    "source": "evolution",
                }
            )

        normalized = normalize_hypotheses(children[:limit], cycle_index=cycle_index, source="evolution")
        for child, payload in zip(normalized, children[:limit]):
            child.parent_hypothesis_id = str(payload.get("parent_hypothesis_id") or child.parent_hypothesis_id or "")
        return normalized

    def _next_model(self, model_name: str, meta_feedback: dict[str, Any]) -> str:
        avoid_models = {str(item) for item in meta_feedback.get("avoid_models", [])}
        for candidate in self.MODEL_FALLBACKS.get(model_name, ["HistGradientBoosting", "RandomForest"]):
            if candidate not in avoid_models:
                return candidate
        return self.MODEL_FALLBACKS.get(model_name, ["HistGradientBoosting"])[0]
