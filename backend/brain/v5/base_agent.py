"""
BaseStageAgent — Shared thought protocol for all V5 agents.

Every agent in every stage must follow this pattern:
1. They receive the full group context before speaking.
2. They can see what other agents said before them.
3. They can vote between options.

Uses the existing OllamaBrain from V4 for LLM communication.
"""

from __future__ import annotations

import logging
from typing import Any

from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.context_packet import EvidenceBundle, render_evidence_prompt
from backend.llm.shared_ollama import OLLAMA_REQUEST_NUM_CTX_TOKENS
from backend.llm.model_router import resolve_v5_agent_model

logger = logging.getLogger(__name__)


# The reserve is set by _reason().  The system prompt and response schema add
# a measured 103 tokens, so retain one token of margin below the real window.
#
# num_predict caps the THINKING phase, not just the answer: Ollama generates the
# reasoning block, re-feeds it as prompt, then emits the answer.  A reserve below
# the reasoning requirement ends generation mid-thought, so `content` returns
# empty and the JSON never parses.  Measured over 48 calls against the real
# Stage 4 schema (docs/aip/P8_JSON_PARSE_FAILURE_PRECOMMITMENT.md):
#
#     thinking ON    total generation   max 2,061 tokens (median 1,424)
#     thinking OFF   total generation   max    78 tokens
#
# At the old 1_024 reserve, 9 of 12 baseline calls died with done_reason=length;
# the 3 that survived are exactly those whose reasoning fit under the cap
# (minimum observed requirement 991).  3_072 covers the thinking-ON maximum at
# 1.49x, so the failure cannot return if VIXANA_ENABLE_THINKING is switched on.
#
# Do NOT raise this to 4_096 without also raising num_ctx: MAX_AGENT_INPUT_TOKENS
# below is num_ctx minus this reserve, and 4_096 would leave 91 tokens over the
# measured 3,901-token input requirement, reinstating the truncation defect that
# be9d617 fixed.
AGENT_OUTPUT_RESERVE_TOKENS = 3_072
MEASURED_SYSTEM_SCHEMA_OVERHEAD_TOKENS = 103
ESTIMATED_CHARS_PER_TOKEN = 3.2


def validate_context_budget(num_ctx: int | None = None) -> int:
    """Validate that the context window leaves a positive conversational input budget.

    Fails loudly at startup if the configured Ollama context window cannot accommodate
    the thinking/output reserve and the system/schema overhead.
    """
    if num_ctx is not None and not isinstance(num_ctx, int):
        # In mock tests, brain.num_ctx may be a MagicMock
        return 1024
    ctx = num_ctx if num_ctx is not None else OLLAMA_REQUEST_NUM_CTX_TOKENS
    available = ctx - AGENT_OUTPUT_RESERVE_TOKENS - MEASURED_SYSTEM_SCHEMA_OVERHEAD_TOKENS - 1
    if available <= 0:
        raise ValueError(
            f"[Context Budget Error] Configured num_ctx={ctx} is insufficient for "
            f"reserve={AGENT_OUTPUT_RESERVE_TOKENS} and overhead={MEASURED_SYSTEM_SCHEMA_OVERHEAD_TOKENS}. "
            f"Available conversational tokens would be {available} <= 0. "
            f"Set VIXANA_OLLAMA_NUM_CTX to at least {AGENT_OUTPUT_RESERVE_TOKENS + MEASURED_SYSTEM_SCHEMA_OVERHEAD_TOKENS + 1024}."
        )
    return available


MAX_AGENT_INPUT_TOKENS = max(
    1024,
    OLLAMA_REQUEST_NUM_CTX_TOKENS
    - AGENT_OUTPUT_RESERVE_TOKENS
    - MEASURED_SYSTEM_SCHEMA_OVERHEAD_TOKENS
    - 1,
)


def _estimate_prompt_tokens(prompt: str) -> int:
    """Return the guard's conservative character-based prompt estimate."""
    return int(len(prompt) / ESTIMATED_CHARS_PER_TOKEN)


class BaseStageAgent:
    """
    All V5 agents inherit from this.
    The key feature: they receive the full group context before speaking.
    """

    def __init__(self, brain: OllamaBrain, agent_name: str = "BaseAgent") -> None:
        self.brain = brain
        self.agent_name = agent_name
        self.agent_model = resolve_v5_agent_model(agent_name)
        brain_ctx = getattr(brain, "num_ctx", None) or getattr(brain, "num_ctx_tokens", None)
        if brain_ctx is not None:
            validate_context_budget(brain_ctx)

    def _reason(self, **kwargs: Any) -> dict[str, Any]:
        """Call the production brain with a compact output budget.

        Lightweight test/extension brains written against the older protocol
        may not expose ``max_tokens``.  Retry only that explicit signature
        mismatch so the context fix remains backwards compatible without
        swallowing inference errors.
        """
        if self.agent_model:
            kwargs.setdefault("model_override", self.agent_model)
        try:
            return self.brain.reason(max_tokens=AGENT_OUTPUT_RESERVE_TOKENS, **kwargs)
        except TypeError as exc:
            if "max_tokens" not in str(exc):
                raise
            return self.brain.reason(**kwargs)

    def _check_and_guard_context_length(
        self, prompt: str, max_input_tokens: int = MAX_AGENT_INPUT_TOKENS
    ) -> str:
        """Keep agent input inside the shared client's 8,192-token window.

        V5 agent calls reserve 1,024 tokens for compact structured output.  The
        remaining allowance also has to contain the system prompt and JSON
        schema added by :class:`OllamaBrain`; the conversational budget is
        derived from that window and the measured 103-token overhead, with a
        one-token safety margin.
        """
        max_allowed_chars = int(max_input_tokens * ESTIMATED_CHARS_PER_TOKEN)
        estimated_tokens = _estimate_prompt_tokens(prompt)
        context_truncated = estimated_tokens > max_input_tokens
        self._last_context_guard = {
            "context_truncated": context_truncated,
            "context_estimated_tokens": estimated_tokens,
            "context_budget_tokens": max_input_tokens,
        }
        if context_truncated:
            logger.warning(
                "[BaseStageAgent] Prompt for %s is ~%d tokens (%d chars), exceeding safe input budget %d (%d chars). Actively truncating intermediate context.",
                self.agent_name,
                estimated_tokens,
                len(prompt),
                max_input_tokens,
                max_allowed_chars,
            )
            # Facts are at the head and the bounded decision/question is at
            # the tail.  Keep both rather than relying on Ollama's implicit
            # truncation, which can silently remove the schema-derived facts.
            head = prompt[:4200]
            tail = prompt[-1700:]
            prompt = head + "\n\n[... compacted to the guarded runtime context ...]\n\n" + tail
        return prompt

    def _attach_context_guard_metadata(self, decision: Any) -> Any:
        """Make prompt-compaction status durable in an AgentDecision artifact."""
        metadata = getattr(self, "_last_context_guard", None)
        if not isinstance(metadata, dict):
            metadata = {
                "context_truncated": False,
                "context_estimated_tokens": 0,
                "context_budget_tokens": MAX_AGENT_INPUT_TOKENS,
            }
        decision.context_truncated = bool(metadata["context_truncated"])
        decision.context_estimated_tokens = int(metadata["context_estimated_tokens"])
        decision.context_budget_tokens = int(metadata["context_budget_tokens"])
        return decision

    def speak(
        self,
        briefing: str,
        my_role: str,
        question: str,
        others_said: dict[str, str] | None = None,
    ) -> str:
        """
        Generate a response considering what other agents said.

        Args:
            briefing: Full shared context (data profile + ledger + hypothesis)
            my_role: Description of this agent's specialty
            question: The specific question to answer
            others_said: {"agent_name": "their output", ...}

        Returns:
            Agent's response text.
        """
        context = briefing + "\n"
        if others_said:
            context += "\nWhat other agents said before you:\n"
            for agent, said in others_said.items():
                context += f"  [{agent}]: {said[:500]}\n"
        context += f"\nYour role: {my_role}\nQuestion: {question}\nYour response:"
        context = self._check_and_guard_context_length(context)

        result = self._reason(
            system=(
                f"You are {self.agent_name}, a specialist agent in the Vixana V5 ML pipeline. "
                f"Your specialty: {my_role}. "
                "Respond with a JSON object containing your analysis and recommendations."
            ),
            prompt=context,
            response_schema={
                "analysis": "str",
                "recommendations": "list[str]",
                "confidence": "float",
            },
            model_override=self.agent_model,
        )
        # Return the analysis text, or the full JSON as string if no analysis key
        if isinstance(result, dict):
            return result.get("analysis", str(result))
        return str(result)

    def speak_structured(
        self,
        briefing: str,
        my_role: str,
        question: str,
        response_schema: dict[str, str],
        others_said: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """
        Like speak() but returns structured JSON matching the given schema.
        """
        context = briefing + "\n"
        if others_said:
            context += "\nWhat other agents said before you:\n"
            for agent, said in others_said.items():
                context += f"  [{agent}]: {said[:500]}\n"
        context += f"\nYour role: {my_role}\nQuestion: {question}"
        context = self._check_and_guard_context_length(context)

        result = self._reason(
            system=(
                f"You are {self.agent_name}, a specialist agent in the Vixana V5 ML pipeline. "
                f"Your specialty: {my_role}. "
                "Respond with a JSON object matching the requested schema."
            ),
            prompt=context,
            response_schema=response_schema,
            model_override=self.agent_model,
        )
        return result if isinstance(result, dict) else {}

    def vote(self, option_a: str, option_b: str, briefing: str) -> str:
        """Vote between two options. Returns 'a' or 'b' with reasoning."""
        result = self._reason(
            system=(
                f"You are {self.agent_name}. You must vote between two options. "
                "Return a JSON object with your vote and reasoning."
            ),
            prompt=(
                f"{briefing}\n\nVote: Which is better for this dataset?\n"
                f"Option A: {option_a}\nOption B: {option_b}\n"
                f"Answer with 'a' or 'b' in the 'vote' field."
            ),
            response_schema={
                "vote": "str",
                "reasoning": "str",
            },
            model_override=self.agent_model,
        )
        if isinstance(result, dict):
            vote_val = str(result.get("vote", "a")).strip().lower()
            return "a" if vote_val.startswith("a") else "b"
        return "a"

    # ------------------------------------------------------------------
    # V5 Evidence-Driven Reasoning Protocol
    # ------------------------------------------------------------------

    def reason_with_context_packet(
        self,
        evidence_bundle: EvidenceBundle,
        my_role: str,
        question: str,
        others_said: dict[str, str] | None = None,
        *,
        parent_decision_id: str | None = None,
    ) -> Any:
        """Run the V5 7-step reasoning protocol against an EvidenceBundle.

        Steps enforced in the prompt:
        1. Read the redacted context packet and schema facts.
        2. Separate observed facts, inferred hypotheses, and unknowns.
        3. Identify the likely missing representation or conclude that none is demonstrated.
        4. Consider no-change, local transformation, browser research, and feature-proposal alternatives.
        5. Check leakage, target dependence, fold safety, privacy, cost, and generalization risk.
        6. Cite evidence ids and state confidence.
        7. Return a typed decision, proposal/request if needed, experiment plan, and stop condition.

        Falls back deterministically to 'continue_local' if LLM output is malformed.
        """
        from backend.brain.v5.context_packet import AgentDecision

        briefing = render_evidence_prompt(evidence_bundle)
        context = briefing + "\n"
        if others_said:
            context += "\nWhat other agents said before you:\n"
            for agent, said in others_said.items():
                context += f"  [{agent}]: {said[:500]}\n"
        context += f"\nYour role: {my_role}\nQuestion: {question}"
        context = self._check_and_guard_context_length(context)

        protocol_prompt = (
            "You are applying the V5 Evidence-Driven Reasoning Protocol. "
            "Follow these 7 steps:\n"
            "1. Read the redacted context packet.\n"
            "2. List observed facts, inferred hypotheses, and unknowns.\n"
            "3. Identify the missing representation gap, or state 'none demonstrated'.\n"
            "4. Consider all alternatives: no_change_needed, continue_local, "
            "research_needed, feature_proposal.\n"
            "5. Check leakage, target dependence, fold safety, privacy, cost, generalization risk.\n"
            "6. Cite evidence ids from the context packet. State your confidence 0-1.\n"
            "7. Return a typed JSON decision.\n\n"
            "IMPORTANT: Only propose research if you have a concrete, evidence-backed gap. "
            "Never activate research for low score alone, upload completion, or vague curiosity. "
            "If no concrete gap exists, return decision=no_change_needed."
        )

        try:
            result = self._reason(
                system=(
                    f"You are {self.agent_name}, a specialist agent in the Vixana V5 ML pipeline. "
                    f"Your specialty: {my_role}. {protocol_prompt} "
                    "Respond ONLY with a JSON object matching the requested schema."
                ),
                prompt=context,
                response_schema={
                    "observed_facts": "list[str]",
                    "inferred_hypotheses": "list[str]",
                    "unknowns": "list[str]",
                    "identified_gap": "str",
                    "alternatives_considered": "list[str]",
                    "leakage_check": "str",
                    "decision": "str",
                    "evidence_refs": "list[str]",
                    "confidence": "float",
                    "uncertainty": "str",
                    "expected_generalization_benefit": "str",
                    "fold_safety_confirmed": "bool",
                    "experiment_plan": "str",
                    "stop_condition": "str",
                    "memory_candidates": "list[str]",
                },
                model_override=self.agent_model,
            )
        except Exception as exc:
            logger.warning(
                "[BaseStageAgent] %s LLM call failed: %s. Falling back to continue_local.",
                self.agent_name, exc,
            )
            return self._attach_context_guard_metadata(
                AgentDecision.fallback(
                    self.agent_name, "unknown",
                    str(evidence_bundle.manifest_summary.get("packet_id", evidence_bundle.bundle_id)),
                    f"llm_error: {exc}",
                    parent_decision_id=parent_decision_id,
                )
            )

        return self._attach_context_guard_metadata(
            self._validate_decision_contract(
                result,
                str(evidence_bundle.manifest_summary.get("packet_id", evidence_bundle.bundle_id)),
                parent_decision_id=parent_decision_id,
            )
        )

    def _validate_decision_contract(
        self,
        raw: object,
        packet_id: str,
        *,
        parent_decision_id: str | None = None,
    ) -> Any:
        """Parse and validate an LLM response into an AgentDecision.

        Any malformed or unsafe output produces a deterministic 'continue_local'
        fallback so no pipeline stage can be blocked by a bad agent response.
        """
        import uuid as _uuid
        from backend.brain.v5.context_packet import AgentDecision

        _VALID_DECISIONS = frozenset([
            "continue_local", "no_change_needed",
            "research_needed", "feature_proposal", "reject",
        ])

        if not isinstance(raw, dict):
            logger.warning(
                "[BaseStageAgent] %s returned non-dict output (%s). Falling back.",
                self.agent_name, type(raw).__name__,
            )
            return AgentDecision.fallback(
                self.agent_name, "unknown", packet_id, "non_dict_output",
                parent_decision_id=parent_decision_id,
            )

        decision_kind = str(raw.get("decision", "")).strip().lower()
        if decision_kind not in _VALID_DECISIONS:
            logger.warning(
                "[BaseStageAgent] %s returned unknown decision kind '%s'. Falling back.",
                self.agent_name, decision_kind,
            )
            return AgentDecision.fallback(
                self.agent_name, "unknown", packet_id,
                f"unknown_decision_kind:{decision_kind}",
                parent_decision_id=parent_decision_id,
            )

        evidence_refs = raw.get("evidence_refs", [])
        if not isinstance(evidence_refs, list):
            evidence_refs = []

        # research_needed requires evidence refs — reject without them
        if decision_kind == "research_needed" and not evidence_refs:
            logger.warning(
                "[BaseStageAgent] %s requested research without evidence refs. "
                "Demoting to continue_local.",
                self.agent_name,
            )
            return AgentDecision.fallback(
                self.agent_name, "unknown", packet_id,
                "research_without_evidence",
                parent_decision_id=parent_decision_id,
            )

        try:
            confidence = float(raw.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5

        memory_candidates = raw.get("memory_candidates", [])
        if not isinstance(memory_candidates, list):
            memory_candidates = []

        return AgentDecision(
            decision_id=f"ad_{_uuid.uuid4().hex[:8]}",
            packet_id=packet_id,
            agent_name=self.agent_name,
            stage="unknown",
            parent_decision_id=parent_decision_id,
            decision=decision_kind,  # type: ignore[arg-type]
            evidence_refs=[str(r) for r in evidence_refs[:20]],
            observed_gap=str(raw.get("identified_gap", "none"))[:500],
            hypothesis="; ".join(str(h) for h in (raw.get("inferred_hypotheses") or [])[:3])[:500],
            alternatives_considered=[str(a) for a in (raw.get("alternatives_considered") or [])[:5]],
            confidence=max(0.0, min(1.0, confidence)),
            uncertainty=str(raw.get("uncertainty", ""))[:300],
            expected_generalization_benefit=str(raw.get("expected_generalization_benefit", ""))[:300],
            leakage_assessment=str(raw.get("leakage_check", "none"))[:200],
            fold_safety_confirmed=bool(raw.get("fold_safety_confirmed", True)),
            experiment_plan=str(raw.get("experiment_plan", ""))[:500],
            stop_condition=str(raw.get("stop_condition", ""))[:300],
            memory_candidates=[
                candidate.strip()
                for candidate in memory_candidates[:20]
                if isinstance(candidate, str) and candidate.strip()
            ],
            # T-062 owns the three research-gate fields; leave them unwired here.
        )
