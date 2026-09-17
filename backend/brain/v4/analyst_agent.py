"""AnalystAgent — The Debugger.

After every experiment, this agent analyzes WHAT happened and WHY.
It looks at confusion matrices, feature importances, overfitting gaps,
and per-class metrics to produce actionable diagnoses.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from backend.brain.v4.experiment import (
    ExperimentAnalysis,
    ExperimentResult,
)
from backend.brain.v4.ollama_brain import OllamaBrain

logger = logging.getLogger(__name__)
ANALYST_REASONING_TIMEOUT = (10.0, 40.0)
ANALYST_REASONING_MAX_TOKENS = 768

ANALYST_SYSTEM = """You are an ML experiment analyst. After each experiment, you examine the results
and diagnose exactly what went right or wrong. You are SPECIFIC, not vague.

Bad analysis: "The model could be overfitting."
Good analysis: "Train-val gap is 0.08 (82% train vs 74% val). The model memorized the 12 high-cardinality
categorical features. Next: try target-encoding instead of one-hot, or add regularization."

Rules:
1. Always compare to the previous best — did we improve? By how much? On which classes?
2. Identify the ROOT CAUSE of any remaining errors.
3. If overfitting > 0.05, that's the primary issue — say so clearly.
4. If a class has recall < 0.4, that's the primary issue — say so clearly.
5. Suggest 1-2 specific next experiments based on your diagnosis."""

ANALYST_SCHEMA = {
    "diagnosis": "str — specific explanation of what happened and why",
    "improvement_source": "str — what drove the score change (e.g. 'better handling of class imbalance')",
    "remaining_gap": "str — what's still causing errors",
    "key_insights": "list[str] — 2-3 actionable insights",
    "overfitting": "bool",
    "underfitting": "bool",
    "class_imbalance_issue": "bool",
    "feature_noise_issue": "bool",
    "missing_data_issue": "bool",
    "suggested_experiments": "list[dict] — 1-2 specific experiments to try next",
}


class AnalystAgent:
    """Analyzes experiment results and produces actionable diagnoses."""

    def __init__(self, brain: OllamaBrain | None = None) -> None:
        self.brain = brain or OllamaBrain()

    def analyze(
        self,
        *,
        result: ExperimentResult,
        previous_best: ExperimentResult | None,
        profile: dict[str, Any],
        round_number: int = 0,
    ) -> ExperimentAnalysis:
        """Analyze an experiment result and diagnose what happened."""

        context = self._build_context(result, previous_best, profile, round_number)

        llm_result = self.brain.reason(
            system=ANALYST_SYSTEM,
            prompt=context,
            response_schema=ANALYST_SCHEMA,
            temperature=0.2,
            max_tokens=ANALYST_REASONING_MAX_TOKENS,
            request_timeout=ANALYST_REASONING_TIMEOUT,
        )

        analysis = self._parse_analysis(result.experiment_id, llm_result)

        # If LLM failed, add deterministic analysis
        if llm_result.get("fallback"):
            analysis = self._deterministic_analysis(result, previous_best, profile)

        return analysis

    def _build_context(
        self,
        result: ExperimentResult,
        previous_best: ExperimentResult | None,
        profile: dict[str, Any],
        round_number: int,
    ) -> str:
        """Build the analysis prompt from experiment diagnostics."""
        parts = [
            f"## Experiment: {result.experiment_name}",
            f"Model: {result.model_name}",
            f"Score: {result.score:.4f} ({result.metric_name})",
            f"Round: {round_number}",
        ]

        if previous_best and previous_best.score > 0:
            delta = result.score - previous_best.score
            parts.append(
                f"Previous best: {previous_best.score:.4f} ({previous_best.model_name})"
            )
            parts.append(
                f"Change: {'+' if delta >= 0 else ''}{delta:.4f}"
            )

        parts.append(f"Overfitting gap (train - val): {result.overfitting_gap:.4f}")
        parts.append(f"Training time: {result.training_time_seconds:.1f}s")

        if result.cv_scores:
            parts.append(
                f"CV scores: {result.cv_scores} (std={result.cv_std:.4f})"
            )

        if result.confusion_matrix:
            parts.append(f"\nConfusion Matrix:\n{json.dumps(result.confusion_matrix)}")

        if result.class_scores:
            parts.append("\nPer-class metrics:")
            for cls, metrics in result.class_scores.items():
                if isinstance(metrics, dict):
                    parts.append(
                        f"  Class {cls}: precision={metrics.get('precision', '?'):.3f}, "
                        f"recall={metrics.get('recall', '?'):.3f}, "
                        f"f1={metrics.get('f1', '?'):.3f}, "
                        f"support={metrics.get('support', '?')}"
                    )

        if result.feature_importances:
            top_features = list(result.feature_importances.items())[:8]
            parts.append("\nTop features by importance:")
            for fname, fimp in top_features:
                parts.append(f"  {fname}: {fimp:.4f}")

        if result.top_error_features:
            parts.append(f"\nFeatures correlated with errors: {', '.join(result.top_error_features[:5])}")

        parts.append(f"\nDataset: {profile.get('n_rows', '?')} rows, {profile.get('n_cols', '?')} cols")
        parts.append(f"Imbalance: {profile.get('imbalance_ratio', 1.0):.1f}:1")

        return "\n".join(parts)

    def _parse_analysis(
        self, experiment_id: str, llm_result: dict[str, Any]
    ) -> ExperimentAnalysis:
        """Parse LLM response into ExperimentAnalysis."""
        suggested = []
        for raw_exp in llm_result.get("suggested_experiments", []):
            if isinstance(raw_exp, dict):
                suggested.append(raw_exp)

        return ExperimentAnalysis(
            experiment_id=experiment_id,
            diagnosis=str(llm_result.get("diagnosis", "")),
            improvement_source=str(llm_result.get("improvement_source", "")),
            remaining_gap=str(llm_result.get("remaining_gap", "")),
            key_insights=[str(i) for i in llm_result.get("key_insights", []) if i],
            overfitting=bool(llm_result.get("overfitting", False)),
            underfitting=bool(llm_result.get("underfitting", False)),
            class_imbalance_issue=bool(llm_result.get("class_imbalance_issue", False)),
            feature_noise_issue=bool(llm_result.get("feature_noise_issue", False)),
            missing_data_issue=bool(llm_result.get("missing_data_issue", False)),
            encoding_issue=bool(llm_result.get("encoding_issue", False)),
            suggested_experiments=suggested,
        )

    def _deterministic_analysis(
        self,
        result: ExperimentResult,
        previous_best: ExperimentResult | None,
        profile: dict[str, Any],
    ) -> ExperimentAnalysis:
        """Fallback analysis when LLM is unavailable."""
        issues: list[str] = []
        insights: list[str] = []
        overfitting = result.overfitting_gap > 0.05
        underfitting = result.score < 0.6
        imbalance_issue = False

        if overfitting:
            issues.append(f"Overfitting detected (gap={result.overfitting_gap:.3f})")
            insights.append("Add regularization or reduce model complexity")

        if underfitting:
            issues.append(f"Score is low ({result.score:.3f})")
            insights.append("Try more expressive model or better features")

        # Check class imbalance
        if result.class_scores:
            weak_recalls = [
                (cls, m.get("recall", 1.0))
                for cls, m in result.class_scores.items()
                if isinstance(m, dict) and m.get("recall", 1.0) < 0.4
            ]
            if weak_recalls:
                imbalance_issue = True
                for cls, recall in weak_recalls:
                    issues.append(f"Class {cls} recall is only {recall:.2f}")
                insights.append("Try SMOTE or class_weight to improve minority class recall")

        diagnosis = "; ".join(issues) if issues else f"Score {result.score:.4f} — no critical issues detected"
        remaining = "Unknown — LLM analysis unavailable for deeper diagnosis"

        return ExperimentAnalysis(
            experiment_id=result.experiment_id,
            diagnosis=diagnosis,
            improvement_source="deterministic_fallback",
            remaining_gap=remaining,
            key_insights=insights,
            overfitting=overfitting,
            underfitting=underfitting,
            class_imbalance_issue=imbalance_issue,
        )
