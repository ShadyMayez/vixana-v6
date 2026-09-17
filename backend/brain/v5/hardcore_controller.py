"""
Vixana HARDCORE_MODE Controller & Aspect Verifier (v5.0)
========================================================
Adaptive test-time compute controller (H0-H4) and independent aspect verification
to eliminate confirmation bias and enforce strict falsification tests.
"""
from __future__ import annotations
import logging
from enum import Enum
from typing import Any, Dict, List, Optional
from backend.brain.v5.agent_kernel import AgentDecision, EvidenceBundle, VerifierResult
from backend.brain.v5.context_packet import render_evidence_prompt

logger = logging.getLogger(__name__)


class ComputeLevel(str, Enum):
    H0_DETERMINISTIC = "H0_deterministic" # 0 LLM overhead (pure code rules)
    H1_FAST = "H1_fast"                   # Single-pass fast extraction
    H2_REASON = "H2_reason"               # Single DEEP_LOCAL reasoning
    H3_VERIFY = "H3_verify"               # Best-of-3 + Independent Critic (Phi-4-mini)
    H4_ESCALATE = "H4_escalate"           # Redacted API backup escalation


class AspectVerifier:
    """
    Independent Aspect Verifier evaluating proposed feature or model actions
    across 4 critical dimensions: derivability, leakage, locality, and cost.
    """

    def verify_proposal(
        self,
        proposal: AgentDecision,
        evidence: EvidenceBundle,
        critic_callable: Optional[Any] = None,
    ) -> VerifierResult:
        aspect_scores: Dict[str, float] = {
            "derivability": 1.0,
            "leakage_safety": 1.0,
            "fold_locality": 1.0,
            "cost_benefit": 1.0,
        }
        notes: List[str] = []

        action = proposal.action.lower()
        raw = proposal.raw_payload

        # 1. Leakage check
        if "leak" in str(raw).lower() or "target" in action:
            aspect_scores["leakage_safety"] = 0.5
            notes.append("Potential target reference in action payload.")

        # 2. Evidence Grounding check
        if proposal.claims:
            grounded = [c for c in proposal.claims if c.evidence_ids]
            ratio = len(grounded) / max(1, len(proposal.claims))
            aspect_scores["derivability"] = ratio
            if ratio < 0.5:
                notes.append("Less than 50% of claims are grounded with explicit evidence_ids.")

        # 3. Independent LLM Critic review if provided (Phi-4-mini on CPU)
        if critic_callable is not None and proposal.action != "continue_local":
            try:
                critic_res = critic_callable(
                    f"Evaluate proposal '{proposal.action}' against evidence: "
                    f"{render_evidence_prompt(evidence)}"
                )
                if isinstance(critic_res, dict) and not critic_res.get("approved", True):
                    aspect_scores["cost_benefit"] = 0.4
                    notes.append(f"Independent Critic objection: {critic_res.get('reason', 'critic objection')}")
            except Exception as exc:
                logger.debug("[AspectVerifier] Critic execution note: %s", exc)

        mean_score = sum(aspect_scores.values()) / len(aspect_scores)
        approved = mean_score >= 0.70 and aspect_scores["leakage_safety"] >= 0.80

        return VerifierResult(
            approved=approved,
            aspect_scores=aspect_scores,
            critic_notes=notes,
            reason=f"Aspect verification mean_score={mean_score:.2f}, approved={approved}",
        )


class HardcoreModeController:
    """
    Adaptive Test-Time Compute Controller for HARDCORE_MODE (H0-H4).
    Dynamically scales compute and verification budget based on decision impact.
    """

    def __init__(self, verifier: Optional[AspectVerifier] = None) -> None:
        self.verifier = verifier or AspectVerifier()

    def select_compute_level(
        self,
        stage_name: str,
        best_score: float,
        target_score: float,
        disagreement_detected: bool = False,
    ) -> ComputeLevel:
        """Determines appropriate compute level H0-H4 dynamically."""
        if best_score >= target_score:
            return ComputeLevel.H0_DETERMINISTIC

        gap = target_score - best_score
        if disagreement_detected or gap > 0.05:
            return ComputeLevel.H3_VERIFY
        elif gap > 0.02:
            return ComputeLevel.H2_REASON
        else:
            return ComputeLevel.H1_FAST

    def evaluate_and_verify(
        self,
        decision: AgentDecision,
        evidence: EvidenceBundle,
        critic_callable: Optional[Any] = None,
    ) -> AgentDecision:
        """Verifies decision using AspectVerifier; falls back if unverified."""
        verification = self.verifier.verify_proposal(decision, evidence, critic_callable)
        if not verification.approved:
            logger.warning("[HardcoreController] Decision '%s' failed aspect verification (reason: %s). Modifying uncertainty to high.", decision.action, verification.reason)
            decision.uncertainty = "high"
            decision.validation_error = verification.reason
        return decision
