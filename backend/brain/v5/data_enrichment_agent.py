"""
DataEnrichmentAgent — Stage 1 agent for suggesting external dataset enrichment categories.
"""

from __future__ import annotations

import logging
from typing import Any

from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.base_agent import BaseStageAgent

logger = logging.getLogger(__name__)


class DataEnrichmentAgent(BaseStageAgent):
    """
    Stage 1 agent that assesses data domain gaps and proposes named enrichment
    categories based on dataset profile and baseline probe feasibility ceiling.
    """

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="DataEnrichmentAgent")

    def propose_enrichment(
        self,
        briefing: str,
        domain_name: str,
        task_type: str,
        baseline_probe: dict[str, Any],
        column_facts: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Propose non-executed structured data enrichment categories.
        """
        baseline_score = float(baseline_probe.get("baseline_score", 0.5))
        noise_pct = float(baseline_probe.get("noise_pct", 0.0))
        # Estimate feasibility ceiling based on baseline probe performance and noise level
        raw_ceiling = max(baseline_score, 1.0 - noise_pct if task_type != "regression" else baseline_score + 0.1)
        feasibility_ceiling = min(0.99, max(0.01, round(raw_ceiling, 4)))

        col_names = list(column_facts.keys())[:30]
        context = (
            f"{briefing}\n\n"
            f"DATA ENRICHMENT CONTEXT:\n"
            f"  - Domain: {domain_name}\n"
            f"  - Task Type: {task_type}\n"
            f"  - Key Columns ({len(column_facts)} total): {col_names}\n"
            f"  - Baseline Probe Accuracy/R2: {baseline_score:.4f}\n"
            f"  - Estimated Label Noise %: {noise_pct:.2%}\n"
            f"  - Observed Feasibility Ceiling: {feasibility_ceiling:.4f}\n"
        )

        res = self.speak_structured(
            briefing=context,
            my_role=(
                "Data enrichment specialist. You analyze the dataset's domain, current features, "
                "and observed baseline feasibility ceiling to identify fundamental domain information gaps. "
                "You propose named, external data categories that a human engineer could source "
                "to overcome current performance ceilings."
            ),
            question=(
                "What external data categories should be sourced to enrich this dataset? "
                "Analyze the predictor gap and provide structured recommendations. "
                "Do NOT attempt to fetch data; return named categories, rationales, and expected impacts."
            ),
            response_schema={
                "observed_gap_analysis": "str",
                "feasibility_ceiling": "float",
                "suggested_enrichment": "list[dict]",
            },
        )

        if not isinstance(res, dict):
            res = {}

        suggested = res.get("suggested_enrichment")
        if not isinstance(suggested, list):
            suggested = []

        clean_suggestions: list[dict[str, str]] = []
        for item in suggested:
            if isinstance(item, dict):
                cat = str(item.get("category", "")).strip()
                rat = str(item.get("rationale", "")).strip()
                imp = str(item.get("expected_impact", "medium")).strip().lower()
                if cat and rat:
                    clean_suggestions.append({
                        "category": cat,
                        "rationale": rat,
                        "expected_impact": imp if imp in ("high", "medium", "low") else "medium",
                    })

        # The agent is advisory.  In particular, deterministic fallback values
        # (numeric fields default to zero) must never become execution policy.
        # Preserve a numeric agent estimate as research evidence, but do not
        # let it overwrite the locally computed reference.
        llm_ceiling = res.get("feasibility_ceiling")
        advisory_ceiling = (
            min(0.99, max(0.01, round(float(llm_ceiling), 4)))
            if isinstance(llm_ceiling, (int, float)) and not res.get("fallback")
            else None
        )

        if res.get("fallback"):
            clean_suggestions = []

        gap_analysis = str(res.get("observed_gap_analysis", "")).strip()
        if not gap_analysis:
            gap_analysis = (
                f"Feature coverage for domain '{domain_name}' may have unobserved factors limiting performance to ~{feasibility_ceiling:.2f}."
            )

        return {
            "observed_gap_analysis": gap_analysis,
            "feasibility_ceiling": feasibility_ceiling,
            "feasibility_ceiling_source": "deterministic_baseline_reference",
            "advisory_feasibility_ceiling": advisory_ceiling,
            "suggested_enrichment": clean_suggestions,
        }
