"""EscalationAgent — Heavy artillery for stuck situations.

Activated after 3+ rounds without meaningful improvement.
Proposes fundamentally different approaches: ensembling, neural nets,
feature rethinks, or problem reframing.

V5 additions:
  - s1_reentry: triggers Stage 1 re-run with BranchConfig notes when stuck
  - FTTransformer / TabNet (import-guarded): tabular transformers for large datasets
  - SearchHints: ArXiv / HuggingFace results wired into LLM prompt
"""

from __future__ import annotations

import logging
from typing import Any

from backend.brain.v4.experiment import (
    Experiment,
    ExperimentResult,
    ExperimentSource,
)
from backend.brain.v4.ollama_brain import OllamaBrain

logger = logging.getLogger(__name__)
ESCALATION_REASONING_TIMEOUT = (10.0, 45.0)
ESCALATION_REASONING_MAX_TOKENS = 768

ESCALATION_SYSTEM = """You are the escalation ML engineer — called in when normal experiments
have plateaued. The team has tried multiple models and feature strategies
but the score is stuck.

Your approaches are FUNDAMENTALLY different from what was tried:
1. Stacking ensemble of the top models found so far
2. Neural network (VixanaTabularNN) with the best feature set
3. Complete feature rethink: deep feature synthesis, interaction terms, target encoding
4. Problem reframing: for extreme imbalance, try anomaly detection framing

Rules:
- These are LAST RESORT strategies. They are expensive.
- Only propose what hasn't been tried.
- Ensemble only if we have 2+ decent models with different error patterns.
- Neural network only if dataset > 500 rows.
- s1_reentry: Stage 1 re-entry with updated branch config when all model families exhausted.
- FT-Transformer / TabNet: tabular transformers for datasets > 1000 rows (escalation_count >= 1)."""

ESCALATION_SCHEMA = {
    "strategy": "str — the escalation approach chosen",
    "experiments": "list[dict] — 1-3 escalation experiments",
    "reasoning": "str — why this escalation strategy is appropriate",
    "trigger_s1_reentry": "bool — true if Stage 1 should be re-entered with updated branch config",
}

# V5: Tabular Transformer is always available — no external package required
# VixanaTabularTransformerClassifier/Regressor fall back to sklearn MLP automatically
TABULAR_TRANSFORMER_AVAILABLE = True


class EscalationAgent:
    """Proposes heavy-duty strategies when the experiment loop is stuck."""

    def __init__(self, brain: OllamaBrain | None = None) -> None:
        self.brain = brain or OllamaBrain()

    def escalate(
        self,
        *,
        best_result: ExperimentResult,
        all_results: list[ExperimentResult],
        profile: dict[str, Any],
        escalation_count: int = 0,
        search_hints: Any | None = None,
    ) -> tuple[list[Experiment], bool]:
        """Generate escalation experiments for stuck situations. Returns (experiments, trigger_s1_reentry)."""
        successful = [r for r in all_results if r.score > 0]
        n_rows = int(profile.get("n_rows", 0) or 0)
        task_type = profile.get("task_type", "classification")
        tried_models = list({r.model_name for r in successful})

        # Use LLM for creative escalation
        prompt = (
            f"## Situation: Pipeline is STUCK\n"
            f"Best score: {best_result.score:.4f} ({best_result.model_name})\n"
            f"Target: {profile.get('target_score', 0.9)}\n"
            f"Models tried: {', '.join(tried_models)}\n"
            f"Experiments run: {len(all_results)}\n"
            f"Dataset: {n_rows} rows, {profile.get('n_cols', '?')} cols\n"
            f"Task: {task_type}\n"
            f"Escalation attempt: {escalation_count + 1}\n\n"
            f"Top-3 results:\n"
        )

        for r in sorted(successful, key=lambda x: x.score, reverse=True)[:3]:
            prompt += f"- {r.model_name}: {r.score:.4f} (overfit gap={r.overfitting_gap:.3f})\n"

        # Inject search hints if available
        if search_hints is not None and not search_hints.is_empty():
            techs = search_hints.suggested_techniques[:5]
            if techs:
                prompt += f"\n## External Search Hints\nSuggested techniques from ArXiv: {', '.join(techs)}\n"

        transformer_options: list[str] = ["VixanaTabularTransformerClassifier", "VixanaTabularTransformerRegressor"]

        available_strategies = [
            "stacking_ensemble", "neural_network",
            "tabular_transformer",
            "deep_feature_synthesis", "boruta_aggressive",
            "anomaly_reframe", "interaction_polynomial",
            "s1_reentry",
        ]

        prompt += (
            f"\nPropose 1-3 FUNDAMENTALLY different experiments.\n"
            f"Available strategies: {', '.join(available_strategies)}\n"
            "Set trigger_s1_reentry=true if all standard model families are exhausted "
            "and preprocessing changes are needed.\n"
        )

        llm_result = self.brain.reason(
            system=ESCALATION_SYSTEM,
            prompt=prompt,
            response_schema=ESCALATION_SCHEMA,
            temperature=0.4,
            max_tokens=ESCALATION_REASONING_MAX_TOKENS,
            request_timeout=ESCALATION_REASONING_TIMEOUT,
        )

        experiments = self._parse_experiments(llm_result)
        trigger_s1_reentry = bool(llm_result.get("trigger_s1_reentry", False))

        # Always add deterministic escalation strategies
        if len(experiments) < 2:
            det_exps, det_reentry = self._deterministic_escalation(
                best_result, successful, profile, escalation_count
            )
            experiments.extend(det_exps)
            trigger_s1_reentry = trigger_s1_reentry or det_reentry

        return experiments[:3], trigger_s1_reentry

    def _parse_experiments(self, llm_result: dict[str, Any]) -> list[Experiment]:
        """Parse LLM escalation response."""
        experiments: list[Experiment] = []

        for raw in llm_result.get("experiments", []):
            if not isinstance(raw, dict):
                continue
            try:
                experiments.append(Experiment(
                    name=str(raw.get("name", "escalation_experiment")),
                    model_name=str(raw.get("model", "LightGBM")),
                    reason=str(raw.get("reason", "Escalation strategy")),
                    source=ExperimentSource.ESCALATION,
                    priority=0.95,
                    feature_strategy=str(raw.get("feature_strategy", "pass_through")),
                    preprocessing=str(raw.get("preprocessing", "auto")),
                    balancing=str(raw.get("balancing", "none")),
                    hpo_trials=min(40, max(10, int(raw.get("hpo_trials", 30)))),
                ))
            except Exception as exc:
                logger.warning("Failed to parse escalation experiment: %s", exc)

        return experiments

    def _deterministic_escalation(
        self,
        best_result: ExperimentResult,
        successful: list[ExperimentResult],
        profile: dict[str, Any],
        escalation_count: int,
    ) -> tuple[list[Experiment], bool]:
        """Deterministic escalation strategies when LLM fails.
        
        Returns (experiments, trigger_s1_reentry).
        """
        experiments: list[Experiment] = []
        task = profile.get("task_type", "classification")
        n_rows = int(profile.get("n_rows", 0) or 0)
        trigger_s1_reentry = False

        # Strategy 1: Stacking ensemble (if we have diverse models)
        if len(successful) >= 2 and escalation_count == 0:
            top_models = sorted(successful, key=lambda r: r.score, reverse=True)[:3]
            model_names = [r.model_name for r in top_models]
            experiments.append(Experiment(
                name="stacking_ensemble",
                model_name="StackingEnsemble",
                reason=f"Stack top models ({', '.join(model_names)}) — different models catch different errors",
                source=ExperimentSource.ESCALATION,
                priority=0.95,
                feature_strategy="pass_through",
                feature_instructions={
                    "ensemble_members": [
                        {"model": r.model_name, "score": r.score}
                        for r in top_models
                    ]
                },
                hpo_trials=1,  # No HPO for stacking itself
            ))

        # Strategy 2: Neural network (if dataset is large enough)
        if n_rows >= 500 and escalation_count <= 1:
            nn_model = "VixanaTabularNNClassifier" if task == "classification" else "VixanaTabularNNRegressor"
            experiments.append(Experiment(
                name="neural_network",
                model_name=nn_model,
                reason="Plateau in tree models — neural network may capture non-linear interactions",
                source=ExperimentSource.ESCALATION,
                priority=0.90,
                preprocessing="quantile",
                preprocessing_branch="quantile_target_encoder_linear_safe",
                hpo_trials=15,
                hpo_timeout_seconds=180,
            ))

        # Strategy 3 (V5): FT-Transformer — always available via VixanaTabularTransformer
        if n_rows >= 500 and escalation_count >= 1:
            transformer_model = (
                "VixanaTabularTransformerClassifier"
                if task == "classification"
                else "VixanaTabularTransformerRegressor"
            )
            experiments.append(Experiment(
                name="tabular_transformer",
                model_name=transformer_model,
                reason=(
                    "FT-Transformer: feature tokenization → multi-head self-attention → MLP head. "
                    "Captures feature interactions that tree models miss."
                ),
                source=ExperimentSource.ESCALATION,
                priority=0.91,
                preprocessing="quantile",
                preprocessing_branch="quantile_target_encoder_linear_safe",
                hpo_trials=12,
                hpo_timeout_seconds=300,
            ))

        # Strategy 4: Aggressive feature engineering
        if escalation_count >= 1:
            experiments.append(Experiment(
                name="deep_feature_synthesis",
                model_name=best_result.model_name or "LightGBM",
                reason="All model families exhausted — deep feature synthesis (Featuretools DFS depth 2)",
                source=ExperimentSource.ESCALATION,
                priority=0.85,
                feature_strategy="dfs",
                feature_instructions={"dfs_depth": 2, "max_features": 200},
                hpo_trials=25,
            ))

        # Strategy 5 (V5): S1 re-entry — when all model families exhausted at escalation_count >= 2
        if escalation_count >= 2:
            trigger_s1_reentry = True
            logger.info(
                "EscalationAgent: triggering Stage 1 re-entry (escalation_count=%d)",
                escalation_count,
            )

        return experiments, trigger_s1_reentry
