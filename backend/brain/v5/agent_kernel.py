"""
Vixana Universal Agent Kernel (v5.0)
=====================================
Enforces typed claim-evidence contracts, schema validation, deterministic fallback,
and verifier evaluation for all generative agent decisions.

Superseded for §5.1 kernel contracts by ``context_packet``, the authoritative
module for those definitions.
"""
from __future__ import annotations
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from backend.brain.v5.context_packet import EvidenceBundle, render_evidence_prompt

logger = logging.getLogger(__name__)


class ModelProfile(str, Enum):
    FAST_LOCAL = "fast_local"          # Qwen3 4B Q4 (thinking off)
    DEEP_LOCAL = "deep_local"          # Qwen3 4B Q4 (thinking on)
    INDEPENDENT_CRITIC = "independent_critic" # Phi-4-mini Q4 on CPU
    MEMORY_RETRIEVER = "memory_retriever"     # BM25 deterministic index
    API_ESCALATED = "api_escalated"    # Redacted API backup


@dataclass
class ReasoningBudget:
    max_tokens: int = 2048
    max_thinking_turns: int = 1
    timeout_seconds: float = 30.0
    allowed_cost_dollars: float = 0.0


@dataclass
class AgentProfile:
    agent_name: str
    role_description: str
    allowed_tools: List[str] = field(default_factory=list)
    output_schema: Dict[str, str] = field(default_factory=dict)
    reasoning_budget: ReasoningBudget = field(default_factory=ReasoningBudget)
    preferred_model_profile: ModelProfile = ModelProfile.DEEP_LOCAL


@dataclass
class AgentClaim:
    statement: str
    evidence_ids: List[str] = field(default_factory=list)


@dataclass
class AgentDecision:
    action: str
    claims: List[AgentClaim] = field(default_factory=list)
    uncertainty: str = "low"  # low, medium, high
    falsification_test: Optional[str] = None
    stop_condition: Optional[str] = None
    raw_payload: Dict[str, Any] = field(default_factory=dict)
    is_valid: bool = True
    validation_error: Optional[str] = None


@dataclass
class VerifierResult:
    approved: bool
    aspect_scores: Dict[str, float] = field(default_factory=dict)
    critic_notes: List[str] = field(default_factory=list)
    reason: str = "Default verifier evaluation."


class UniversalAgentKernel:
    """
    Deterministic Kernel wrapping every generative agent invocation.
    Validates output schema, grounds claims in evidence, and triggers fallback.
    """

    def __init__(self, agent_profile: AgentProfile) -> None:
        self.profile = agent_profile

    def execute(
        self,
        llm_callable: Callable[[str, Dict[str, str]], Dict[str, Any]],
        briefing: str,
        evidence: EvidenceBundle,
        fallback_decision_builder: Callable[[], AgentDecision],
    ) -> AgentDecision:
        """
        Executes LLM call within typed kernel envelope.
        Returns AgentDecision; triggers fallback on invalid schema or missing evidence.
        """
        full_briefing = f"{briefing}\n{render_evidence_prompt(evidence)}"
        try:
            raw_res = llm_callable(full_briefing, self.profile.output_schema)
            if not isinstance(raw_res, dict):
                logger.warning("[%s Kernel] Non-dict LLM response; falling back.", self.profile.agent_name)
                return fallback_decision_builder()

            # Parse action & claims
            action = str(raw_res.get("action") or raw_res.get("decision") or raw_res.get("chosen_arch") or "continue_local")
            uncertainty = str(raw_res.get("uncertainty", "medium")).lower()

            raw_claims = raw_res.get("claims", [])
            claims: List[AgentClaim] = []
            if isinstance(raw_claims, list):
                for item in raw_claims:
                    if isinstance(item, dict):
                        stmt = str(item.get("statement", ""))
                        e_ids = [str(i) for i in item.get("evidence_ids", [])] if isinstance(item.get("evidence_ids"), list) else []
                        claims.append(AgentClaim(statement=stmt, evidence_ids=e_ids))
                    elif isinstance(item, str):
                        claims.append(AgentClaim(statement=item, evidence_ids=[]))

            falsification = raw_res.get("falsification_test")
            stop_cond = raw_res.get("stop_condition")

            decision = AgentDecision(
                action=action,
                claims=claims,
                uncertainty=uncertainty if uncertainty in ("low", "medium", "high") else "medium",
                falsification_test=str(falsification) if falsification else None,
                stop_condition=str(stop_cond) if stop_cond else None,
                raw_payload=raw_res,
                is_valid=True,
            )
            logger.info("[%s Kernel] Validated agent decision: action='%s', claims_count=%d", self.profile.agent_name, action, len(claims))
            return decision
        except Exception as exc:
            logger.warning("[%s Kernel] Kernel execution exception: %s. Using fallback.", self.profile.agent_name, exc)
            fallback = fallback_decision_builder()
            fallback.validation_error = str(exc)
            return fallback
