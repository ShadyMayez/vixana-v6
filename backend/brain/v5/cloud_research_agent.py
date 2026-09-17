"""
CloudResearchAgent — Opt-in search-grounded domain research agent.

Supports multi-round iterative feature discovery via the Iterative Browser
Feature Discovery Loop. Each round uses progressively deeper search queries
when the previous round's feature batch yields insufficient OOF accuracy gain.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.base_agent import BaseStageAgent
from backend.brain.v5.browser_use_research_provider import BrowserUseResearchProvider
from backend.brain.v5.interaction_ops import canonical_interaction_op

logger = logging.getLogger(__name__)


class CloudResearchAgent(BaseStageAgent):
    """
    Opt-in agent that routes domain research queries to cloud search-grounded models.
    ONLY receives aggregated column_facts and target_facts — NEVER raw rows.
    """

    def __init__(self, brain: OllamaBrain, cloud_enabled: bool = False) -> None:
        super().__init__(brain, agent_name="CloudResearchAgent")
        self.cloud_enabled = cloud_enabled

    def perform_cloud_research(
        self,
        domain_name: str,
        target_facts: dict[str, Any],
        column_facts: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Perform search-grounded domain research using aggregated metadata.
        """
        if not self.cloud_enabled:
            logger.info("[CloudResearchAgent] Opt-in cloud research disabled for this run. Skipping.")
            return {
                "cloud_enabled": False,
                "domain_insights": "Cloud research opt-in is disabled. Using local domain knowledge.",
                "grounded_sources": [],
            }

        # Privacy Guard Verification: Ensure NO raw dataframe or row list is passed
        safe_col_summary = {
            col: {"dtype": facts.get("dtype"), "missing_pct": facts.get("missing_pct")}
            for col, facts in list(column_facts.items())[:30]
        }

        context = (
            f"DOMAIN RESEARCH CONTEXT (AGGREGATED METADATA ONLY):\n"
            f"Domain: {domain_name}\n"
            f"Target facts: {target_facts}\n"
            f"Column summary: {safe_col_summary}\n"
        )

        res = self.speak_structured(
            briefing=context,
            my_role=(
                "You are Vixana's Senior Autonomous Domain Research Specialist. Your job is to search "
                "scientific publications (ArXiv, PubMed, Google Scholar) and industry benchmarks to discover "
                "canonical domain feature formulas, allometric scaling equations, and high-signal predictor interactions "
                f"for the '{domain_name}' domain. When triggered, formulate 3-5 word queries targeting established "
                "mathematical equations (e.g. Speed Score, Burst Score, Debt-to-Income ratios, Price per SqFt) "
                "that improve model prediction accuracy."
            ),
            question=(
                "Based on domain knowledge and web search benchmarks, what are the top "
                "standard predictors and mathematical formulas for this domain? Provide grounded research insights."
            ),
            response_schema={
                "domain_insights": "str",
                "grounded_sources": "list[str]",
                "suggested_features": "list[str]",
            },
        )

        if not isinstance(res, dict):
            res = {}

        return {
            "cloud_enabled": True,
            "domain_insights": str(res.get("domain_insights", "Search-grounded insights obtained.")),
            "grounded_sources": list(res.get("grounded_sources", [])),
            "suggested_features": list(res.get("suggested_features", [])),
        }

    # -----------------------------------------------------------------------
    # Round-aware query strategies for iterative feature discovery
    # -----------------------------------------------------------------------

    # Maps round number → query suffix that deepens the domain search.
    _ROUND_QUERY_STRATEGIES: dict[int, str] = {
        1: "standard feature engineering formulas predictors",
        2: "non-linear interaction features cross-product ratio log transform polynomial",
        3: "advanced composite index allometric scaling regression research paper benchmark",
    }

    def auto_search_fallback(
        self,
        columns: list[str],
        target_col: str = "",
        trigger_reason: str = "missing_context",
        round: int = 1,
        query_strategy: str = "",
    ) -> dict[str, Any]:
        """
        Triggered when supplementary context is absent, unrelated, or inadequate.
        Only the schema-derived query enters the browser provider; raw data never does.

        Args:
            columns:        Dataset column names (schema only, no values).
            target_col:     Target column name (excluded from feature search).
            trigger_reason: Reason code for triggering the search.
            round:          Iterative research round (1 = standard, 2 = interactions,
                            3 = advanced). Values >3 use the round-3 strategy.
            query_strategy: Optional explicit strategy override. If empty, the
                            strategy is derived from `round` automatically.
        """
        # —— Generic domain description from schema (no hardcoded domains) ——
        feature_cols = [c for c in columns if c != target_col]
        col_summary = ", ".join(feature_cols[:8])
        if len(feature_cols) > 8:
            col_summary += f" (and {len(feature_cols) - 8} more)"

        domain_name = "Tabular Classification/Regression"
        domain_prefix = f"tabular machine learning feature engineering for dataset with columns: {col_summary}"

        # —— Round-aware query strategy ——
        effective_round = max(1, min(round, max(self._ROUND_QUERY_STRATEGIES)))
        strategy_suffix = (
            query_strategy.strip()
            if query_strategy.strip()
            else self._ROUND_QUERY_STRATEGIES.get(effective_round, self._ROUND_QUERY_STRATEGIES[3])
        )
        search_query = f"{domain_prefix} {strategy_suffix}"

        logger.info(
            "[CloudResearchAgent] Iterative feature search — round=%d, strategy='%s', query='%s'",
            round, strategy_suffix, search_query,
        )

        provider_result = BrowserUseResearchProvider().research(search_query)
        suggestions = self._validated_suggestions(provider_result, columns)
        status = provider_result["status"]
        source_count = len(provider_result.get("sources", []))
        insights = (
            f"Browser research {status}. Round: {round}. Strategy: '{strategy_suffix}'. "
            f"Trigger: {trigger_reason}. Domain: {domain_name}. "
            f"Query: \"{search_query}\". Sources collected: {source_count}. "
            f"Validated feature suggestions: {len(suggestions['formulas'])} formulas, "
            f"{len(suggestions['named_interactions'])} interactions."
        )
        logger.info("[CloudResearchAgent] %s", insights)
        return {
            "domain_detected": domain_name,
            "search_query_used": search_query,
            "search_engine": provider_result["provider"],
            "status": status,
            "trigger_reason": trigger_reason,
            "round": round,
            "query_strategy": strategy_suffix,
            "web_insights": insights,
            "sources": provider_result.get("sources", []),
            "warnings": provider_result.get("warnings", []),
            "extracted_formulas": suggestions["formulas"],
            "named_interactions": suggestions["named_interactions"],
        }

    # Binary arithmetic between two identifiers, e.g. "credit_amount / duration".
    _FORMULA_PAIR_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*([*/+\-])\s*([A-Za-z_][A-Za-z0-9_]*)")

    _SYMBOL_TO_OP = {"/": "ratio", "*": "mult", "+": "add", "-": "sub"}

    @classmethod
    def _validated_suggestions(cls, provider_result: dict[str, Any], columns: list[str]) -> dict[str, list[Any]]:
        """Extract schema-valid suggestions from browser results — no hardcoded pairs.

        Two sources are accepted: explicit interaction dicts, and formula prose
        scraped from the page.  Formula text is parsed for binary arithmetic
        between two identifiers and kept only when BOTH identifiers name real
        columns in this dataset, so unrelated maths from a page cannot invent
        features.  Nothing here is executed — the output is a structured
        specification applied later by a fixed operator table.
        """
        if provider_result.get("status") != "ok":
            return {"formulas": [], "named_interactions": []}

        lookup = {column.lower(): column for column in columns}
        interactions: list[dict[str, str]] = []
        seen_pairs: set[tuple[str, str, str]] = set()

        def _record(raw_a: str, raw_b: str, raw_op: object) -> None:
            col_a, col_b = lookup.get(raw_a.lower()), lookup.get(raw_b.lower())
            op = canonical_interaction_op(raw_op)
            if not col_a or not col_b or op is None or col_a == col_b:
                return
            key = (col_a, col_b, op)
            if key in seen_pairs:
                return
            seen_pairs.add(key)
            interactions.append({"col_a": col_a, "col_b": col_b, "op": op})

        # 1. Explicit interaction pairs, if a provider supplies them.
        for ia in provider_result.get("interactions", []) or []:
            if isinstance(ia, dict):
                _record(str(ia.get("col_a", "")), str(ia.get("col_b", "")), ia.get("op", "ratio"))

        # 2. Formula prose extracted from the page by ArticleExtractor.
        formulas = [
            f for f in provider_result.get("formulas", []) or []
            if isinstance(f, str) and len(f) < 500
        ]
        for formula in formulas:
            for raw_a, symbol, raw_b in cls._FORMULA_PAIR_RE.findall(formula):
                _record(raw_a, raw_b, cls._SYMBOL_TO_OP.get(symbol))

        return {"formulas": formulas, "named_interactions": interactions}
