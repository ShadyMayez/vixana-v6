"""AdaptAgent — The Experimentalist.

Takes the AnalystAgent's diagnosis and creates NEW experiments
that directly address the identified failure modes.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from backend.brain.v4.capability_brief import build_agent_capability_brief
from backend.brain.v4.experiment import (
    Experiment,
    ExperimentAnalysis,
    ExperimentResult,
    ExperimentSource,
)
from backend.brain.v4.ollama_brain import OllamaBrain

logger = logging.getLogger(__name__)
ADAPT_REASONING_TIMEOUT = (10.0, 40.0)
ADAPT_REASONING_MAX_TOKENS = 640


def _get_available_models(task_type: str) -> list[str]:
    """Get list of actually-installed model names."""
    try:
        from backend.agents import CLASSIFICATION_MODELS, REGRESSION_MODELS
        registry = CLASSIFICATION_MODELS if task_type == "classification" else REGRESSION_MODELS
        return [name for name, cls in registry.items() if cls is not None]
    except ImportError:
        return ["RandomForest", "HistGradientBoosting", "LogisticRegression", "ExtraTrees"]


ADAPT_SYSTEM = """You are an ML experimentalist. You just received a diagnosis of why the last
experiment scored the way it did. Your job is to propose 1-2 NEW experiments
that DIRECTLY address the identified weaknesses.

Rules:
1. Each experiment must be CAUSALLY connected to the diagnosis. 
   "The model overfits" → "Add L2 regularization and reduce tree depth" — not "Try a different model".
2. Don't repeat what was already tried.
3. If the diagnosis mentions a specific class or feature, target that.
4. Small, targeted changes beat big architectural shifts.
5. If the analysis says overfitting, your experiment must reduce model complexity.
   If it says underfitting, your experiment must increase capacity.
6. ONLY use models from this list: {available_models}"""

ADAPT_SCHEMA = {
    "experiments": "list[dict] — 1-2 targeted experiments",
    "reasoning": "str — why these experiments address the diagnosis",
}


class AdaptAgent:
    """Creates causally-motivated experiments from analysis diagnoses."""

    def __init__(self, brain: OllamaBrain | None = None) -> None:
        self.brain = brain or OllamaBrain()

    def propose(
        self,
        *,
        analysis: ExperimentAnalysis,
        current_best: ExperimentResult,
        profile: dict[str, Any],
        tried_models: list[str] | None = None,
        skill_hints: list[dict[str, Any]] | None = None,
        kb_hints: list[dict[str, Any]] | None = None,
    ) -> list[Experiment]:
        """Propose new experiments based on analysis diagnosis."""
        tried = set(tried_models or [])
        task_type = profile.get("task_type", "classification")
        available = _get_available_models(task_type)
        available_set = set(available)
        capability_brief = build_agent_capability_brief(skill_hints=skill_hints, kb_hints=kb_hints)

        system_prompt = ADAPT_SYSTEM.replace("{available_models}", ", ".join(available))

        prompt = (
            f"## Analysis Diagnosis\n"
            f"{analysis.diagnosis}\n\n"
            f"## Key Insights\n"
            f"{chr(10).join(f'- {i}' for i in analysis.key_insights)}\n\n"
            f"## Remaining Gap\n"
            f"{analysis.remaining_gap}\n\n"
            f"## Current Best\n"
            f"Model: {current_best.model_name}, Score: {current_best.score:.4f}\n"
            f"Overfitting gap: {current_best.overfitting_gap:.4f}\n\n"
            f"## Issues Detected\n"
            f"- Overfitting: {analysis.overfitting}\n"
            f"- Underfitting: {analysis.underfitting}\n"
            f"- Class imbalance issue: {analysis.class_imbalance_issue}\n"
            f"- Feature noise issue: {analysis.feature_noise_issue}\n"
            f"- Missing data issue: {analysis.missing_data_issue}\n\n"
            f"## Models Already Tried\n{', '.join(tried) if tried else 'None'}\n\n"
            f"## Available Models\n{', '.join(available)}\n\n"
            f"## Capability Brief\n{json.dumps(capability_brief.to_dict(), default=str)}\n\n"
            f"## Dataset\n"
            f"Rows: {profile.get('n_rows', '?')}, Cols: {profile.get('n_cols', '?')}\n"
            f"Task: {task_type}\n"
            f"Imbalance: {profile.get('imbalance_ratio', 1.0):.1f}:1\n\n"
            f"Propose 1-2 experiments. For each:\n"
            f'- "name": short identifier\n'
            f'- "model": MUST be one of: {", ".join(available[:8])}\n'
            f'- "feature_strategy": pass_through | boruta | interaction_terms | target_encode_categoricals | pca | knn_impute\n'
            f'- "preprocessing": auto | robust | quantile | none\n'
            f'- "balancing": none | smote | class_weight | adasyn\n'
            f'- "hpo_trials": 10-30\n'
            f'- "reason": how this experiment addresses the specific diagnosis\n'
        )

        llm_result = self.brain.reason(
            system=system_prompt,
            prompt=prompt,
            response_schema=ADAPT_SCHEMA,
            temperature=0.3,
            max_tokens=ADAPT_REASONING_MAX_TOKENS,
            request_timeout=ADAPT_REASONING_TIMEOUT,
        )

        experiments = self._parse_experiments(llm_result, task_type)

        # Also use the analyst's suggested experiments (if models are available)
        for raw in analysis.suggested_experiments[:2]:
            if isinstance(raw, dict) and raw.get("model"):
                model_name = str(raw["model"])
                if model_name not in available_set:
                    continue
                experiments.append(Experiment(
                    name=str(raw.get("name", "analyst_suggestion")),
                    model_name=model_name,
                    reason=str(raw.get("reason", "Suggested by analyst")),
                    source=ExperimentSource.ANALYST,
                    priority=0.7,
                    feature_strategy=str(raw.get("feature_strategy", "pass_through")),
                    balancing=str(raw.get("balancing", "none")),
                    hpo_trials=int(raw.get("hpo_trials", 15)),
                    parent_experiment_id=analysis.experiment_id,
                ))

        # Deterministic fallbacks based on structured diagnosis
        if not experiments:
            experiments = self._deterministic_adapt(analysis, current_best, profile, tried)

        return experiments[:3]

    def _parse_experiments(self, llm_result: dict[str, Any], task_type: str = "classification") -> list[Experiment]:
        """Parse LLM response into Experiment objects."""
        experiments: list[Experiment] = []
        available_set = set(_get_available_models(task_type))

        for raw in llm_result.get("experiments", []):
            if not isinstance(raw, dict):
                continue
            try:
                model_name = str(raw.get("model", "HistGradientBoosting"))
                if model_name not in available_set:
                    logger.warning("Adapt proposed unavailable model '%s', skipping", model_name)
                    continue

                experiments.append(Experiment(
                    name=str(raw.get("name", "adapt_experiment")),
                    model_name=model_name,
                    reason=str(raw.get("reason", "Adapt agent proposal")),
                    source=ExperimentSource.ADAPT,
                    priority=0.75,
                    feature_strategy=str(raw.get("feature_strategy", "pass_through")),
                    preprocessing=str(raw.get("preprocessing", "auto")),
                    balancing=str(raw.get("balancing", "none")),
                    hpo_trials=min(30, max(5, int(raw.get("hpo_trials", 15)))),
                ))
            except Exception as exc:
                logger.warning("Failed to parse adapt experiment: %s", exc)

        return experiments

    def _deterministic_adapt(
        self,
        analysis: ExperimentAnalysis,
        current_best: ExperimentResult,
        profile: dict[str, Any],
        tried: set[str],
    ) -> list[Experiment]:
        """Rule-based fallback when LLM fails."""
        experiments: list[Experiment] = []
        task = profile.get("task_type", "classification")
        available = set(_get_available_models(task))

        if analysis.overfitting:
            # Overfitting → regularized model
            for candidate in ["CatBoost", "XGBoost", "LightGBM", "GradientBoosting", "HistGradientBoosting", "AdaBoost", "RidgeClassifier"]:
                if task == "regression":
                    candidate = candidate.replace("Classifier", "") + ("Regressor" if not candidate.endswith("Regressor") else "")
                    if candidate == "HistGradientBoostingRegressor" or candidate == "GradientBoostingRegressor":
                        pass  # these are correct
                    elif candidate == "RidgeRegressor":
                        candidate = "Ridge"
                    elif candidate == "AdaBoostRegressor":
                        pass
                if candidate in available and candidate not in tried:
                    experiments.append(Experiment(
                        name=f"regularized_{candidate.lower()}",
                        model_name=candidate,
                        reason=f"Overfitting detected (gap={current_best.overfitting_gap:.3f}) — {candidate} with regularization",
                        source=ExperimentSource.ADAPT,
                        priority=0.75,
                        hpo_trials=20,
                    ))
                    break

        if analysis.class_imbalance_issue:
            # Imbalance → SMOTE + different model
            for candidate in ["CatBoost", "XGBoost", "LightGBM", "HistGradientBoosting", "GradientBoosting", "ExtraTrees"]:
                if task == "regression":
                    candidate += "Regressor"
                if candidate in available and candidate not in tried:
                    experiments.append(Experiment(
                        name=f"imbalance_fix_{candidate.lower()}",
                        model_name=candidate,
                        reason="Class imbalance is the primary issue — trying SMOTE with balanced model",
                        source=ExperimentSource.ADAPT,
                        priority=0.80,
                        balancing="smote",
                        hpo_trials=20,
                    ))
                    break

        if analysis.feature_noise_issue:
            best_model = current_best.model_name if current_best.model_name in available else "HistGradientBoosting"
            experiments.append(Experiment(
                name="boruta_cleanup",
                model_name=best_model,
                reason="Feature noise detected — Boruta feature selection to remove noise",
                source=ExperimentSource.ADAPT,
                priority=0.70,
                feature_strategy="boruta",
                hpo_trials=15,
            ))

        if not experiments:
            # Generic: try a model we haven't tried from available set
            untried = [m for m in available if m not in tried and m != current_best.model_name]
            if untried:
                experiments.append(Experiment(
                    name=f"diversity_{untried[0].lower()}",
                    model_name=untried[0],
                    reason=f"Haven't tried {untried[0]} yet — testing model diversity",
                    source=ExperimentSource.ADAPT,
                    priority=0.65,
                    hpo_trials=20,
                ))

        return experiments
