"""V6 Qwen Modeling Proposal Provider, Bounded Correction Orchestration, and Proposal Custody.

STEP_ID: V6-MODELING-FOUNDATION-5.4
MODE: IMPLEMENTATION

ARCHITECTURAL PRINCIPLES:
    QWEN PROPOSES
          ↓
    DETERMINISTIC VALIDATOR ACCEPTS/REJECTS
          ↓
    DETERMINISTIC EXECUTOR EXECUTES
          ↓
    EMPIRICAL COMPLETE-OOF EVIDENCE DECIDES

CONTRACT GUARANTEES:
1. Qwen is a non-authoritative untrusted proposer with ZERO execution authority.
2. One authoritative validation path: Foundation-4 ProposalValidator is the SOLE semantic judge.
3. Strict bounded correction: maximum 3 rounds (MAX_AGENT_CORRECTION_ROUNDS = 3).
   Round 4 is impossible. Zero silent hyperparameter clipping. Zero silent coercion.
4. Hard Scientific Stop invariant: HARD_SCIENTIFIC_STOP causes immediate halt with zero
   correction prompts, zero retry, and zero deterministic fallback.
5. VerificationRecoveryPolicy governs failure classification: provider/transport failures
   are distinguished from hard stops, enabling deterministic fallback when permitted.
6. Proposal custody and ledger integration: EVERY attempt (accepted, rejected, duplicate)
   is written to append-only AgentProposalLedger for training evidence.
7. Semantic duplicate detection: identical learner, preproc, and hyperparameters are detected
   using server-owned canonical digests. Different rationale or proposal_id cannot bypass duplicates.
8. Non-authoritative rationale: rationale is optional metadata with zero ranking/complexity effect.
9. Strict context custody: outer_eval, holdout rows, holdout labels, and raw row IDs never reach Qwen.
10. Separation of identities: prompt digest, runtime identity digest, raw response digest,
    proposal digest, candidate digest, and evaluation digest remain strictly separate.
11. Hermetic execution: normal regression tests make ZERO real network requests.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

from .canonical import canonical_bytes, canonical_digest, to_primitive
from .contracts import TaskType
from .modeling_agent_boundary import (
    MAX_AGENT_CORRECTION_ROUNDS,
    AgentProposalFeedback,
    AgentProposalLedger,
    AgentProposalRecord,
    FailureCategory,
    HardScientificStopError,
    ModelingAgentBoundaryOrchestrator,
    ModelingAgentContext,
    ModelingAgentProposal,
    ModelingProposalProvider,
    ProposalLedgerStatus,
    ProposalTranslator,
    ProposalValidationError,
    ProposalValidator,
    SplitCustodyViolationError,
    VerificationRecoveryPolicy,
    parse_agent_proposal,
)
from .modeling_agent_identity import (
    DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    DEFAULT_DEVELOPMENT_MODEL_NAME,
    ModelingAgentGenerationBudget,
    ModelingAgentGenerationConfig,
    ModelingAgentRuntimeIdentity,
    ModelMismatchError,
    ModelSelectionConfiguration,
)
from .modeling_agent_prompt import (
    MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
    ModelingAgentPromptCompiler,
    ModelingAgentPromptEnvelope,
    compile_modeling_agent_prompt,
)
from .modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityRegistry,
)
from .modeling_search import ModelCandidate
from .ollama_qwen_client import (
    GenerationBudgetExceededError,
    HttpTransport,
    MalformedModelResponseError,
    ModelNotInstalledError,
    ModelingAgentRawGenerationArtifact,
    OllamaProtocolError,
    OllamaQwenClient,
    OllamaSecurityError,
    OllamaTimeoutError,
    OllamaTransportError,
    OllamaUnavailableError,
)

# ============================================================================
# Central Schema Versions & Sentinels
# ============================================================================

PROVIDER_RESULT_SCHEMA_VERSION = "vixana.v6.modeling-proposal-provider-result/1.0"

# Explicit Foundation-5.4 Architecture Markers
MODELING_LLM_PROVIDER_INTEGRATED: bool = True
AUTOML_SEARCH_USING_QWEN: bool = False


# ============================================================================
# 1. Provider Dispositions & Result Artifact
# ============================================================================

class ProviderDisposition(str, Enum):
    """Authoritative outcome classification for a Modeling Proposal Provider cycle."""

    ACCEPTED = "ACCEPTED"
    FALLBACK_REQUIRED = "FALLBACK_REQUIRED"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    CORRECTION_EXHAUSTED = "CORRECTION_EXHAUSTED"
    HARD_STOP = "HARD_STOP"


def compute_semantic_proposal_digest(
    learner_id: str,
    preprocessing_program_id: str,
    hyperparameters: Mapping[str, Any],
    deterministic_seed: int | None = None,
) -> str:
    """Computes deterministic SHA-256 digest of core semantic candidate attributes.

    CRITICAL RULE:
    Rationale, proposal_id, and JSON formatting/key order have ZERO effect on semantic identity.
    """
    payload = {
        "deterministic_seed": deterministic_seed,
        "hyperparameters": {str(k): to_primitive(hyperparameters[k]) for k in sorted(hyperparameters.keys())},
        "learner_id": str(learner_id),
        "preprocessing_program_id": str(preprocessing_program_id),
    }
    return canonical_digest(payload)


@dataclass(frozen=True, slots=True)
class ModelingProposalProviderResult:
    """Immutable evidence artifact capturing complete provider execution lineage.

    Preserves cryptographic provenance across prompt, runtime, raw output,
    validation disposition, correction rounds, and proposal ledger.
    """

    disposition: ProviderDisposition
    accepted_proposal: ModelingAgentProposal | None = None
    accepted_candidate: ModelCandidate | None = None
    rounds_attempted: int = 0
    requests_attempted: int = 0
    accepted_count: int = 0
    rejected_count: int = 0
    fallback_used: bool = False
    fallback_reason: str | None = None
    raw_artifacts: tuple[ModelingAgentRawGenerationArtifact, ...] = ()
    feedback_history: tuple[AgentProposalFeedback, ...] = ()
    ledger: AgentProposalLedger | None = None
    schema_version: str = PROVIDER_RESULT_SCHEMA_VERSION

    def to_scientific_dict(self) -> dict[str, Any]:
        """Returns the scientific reproducibility payload EXCLUDING transient telemetry."""
        return {
            "accepted_count": self.accepted_count,
            "accepted_proposal": self.accepted_proposal.to_dict() if self.accepted_proposal else None,
            "disposition": self.disposition.value,
            "fallback_reason": self.fallback_reason,
            "fallback_used": self.fallback_used,
            "raw_response_digests": [a.raw_response_sha256 for a in self.raw_artifacts],
            "rejected_count": self.rejected_count,
            "requests_attempted": self.requests_attempted,
            "rounds_attempted": self.rounds_attempted,
            "schema_version": self.schema_version,
        }

    def canonical_bytes(self) -> bytes:
        return canonical_bytes(self.to_scientific_dict())

    @property
    def scientific_digest(self) -> str:
        return canonical_digest(self.to_scientific_dict())

    def to_dict(self) -> dict[str, Any]:
        d = self.to_scientific_dict()
        d["feedback_history"] = [f.to_dict() for f in self.feedback_history]
        d["ledger_digest"] = self.ledger.digest if self.ledger else None
        d["raw_artifacts"] = [a.to_dict() for a in self.raw_artifacts]
        d["scientific_digest"] = self.scientific_digest
        return d


# ============================================================================
# 2. Qwen Modeling Proposal Provider
# ============================================================================

class QwenModelingProposalProvider(ModelingProposalProvider):
    """Production proposal provider integrating local Ollama Qwen with Foundation-4 boundary.

    RESPONSIBILITIES:
    - Receives sanitized ModelingAgentContext (verified holdout quarantine).
    - Compiles deterministic versioned prompt via ModelingAgentPromptCompiler.
    - Submits prompt through verified, local-only OllamaQwenClient.
    - Receives immutable raw response custody artifact.
    - Routes candidate proposals into authoritative Foundation-4 ProposalValidator.
    - Enforces strictly bounded correction loop (max 3 rounds).
    - Detects and prevents semantic duplicates.
    - Records complete lineage (accepted and rejected) into AgentProposalLedger.
    - Falls back to deterministic candidate generation upon provider/correction failure
      when permitted by VerificationRecoveryPolicy.
    - Halts immediately upon any HARD_SCIENTIFIC_STOP.

    ABSOLUTE PROHIBITIONS:
    - NEVER fits learners or executes code.
    - NEVER computes complexity or overrides server complexity policy.
    - NEVER replaces deterministic search in production AutoML until shadow evaluation.
    - NEVER touches outer_eval or holdout labels.
    - NEVER substitutes another LLM or downloads models automatically.
    """

    def __init__(
        self,
        client: OllamaQwenClient | None = None,
        registry: LearnerCapabilityRegistry | None = None,
        recovery_policy: type[VerificationRecoveryPolicy] = VerificationRecoveryPolicy,
        prompt_protocol_version: str = MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
    ) -> None:
        self._client = client or OllamaQwenClient()
        self._registry = registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY
        self._recovery_policy = recovery_policy
        self._prompt_protocol_version = prompt_protocol_version

        # Operational request accounting
        self._requests_attempted: int = 0
        self._rounds_attempted: int = 0
        self._accepted_proposals_count: int = 0
        self._rejected_proposals_count: int = 0
        self._raw_artifacts: list[ModelingAgentRawGenerationArtifact] = []
        self._last_artifact: ModelingAgentRawGenerationArtifact | None = None
        self._feedback_history: list[AgentProposalFeedback] = []
        self._accepted_semantic_digests: set[str] = set()

    @property
    def client(self) -> OllamaQwenClient:
        return self._client

    @property
    def registry(self) -> LearnerCapabilityRegistry:
        return self._registry

    @property
    def requests_attempted(self) -> int:
        return self._requests_attempted

    @property
    def rounds_attempted(self) -> int:
        return self._rounds_attempted

    @property
    def accepted_proposals_count(self) -> int:
        return self._accepted_proposals_count

    @property
    def rejected_proposals_count(self) -> int:
        return self._rejected_proposals_count

    @property
    def last_artifact(self) -> ModelingAgentRawGenerationArtifact | None:
        return self._last_artifact

    @property
    def raw_artifacts(self) -> tuple[ModelingAgentRawGenerationArtifact, ...]:
        return tuple(self._raw_artifacts)

    @property
    def feedback_history(self) -> tuple[AgentProposalFeedback, ...]:
        return tuple(self._feedback_history)

    # ------------------------------------------------------------------------
    # Base ModelingProposalProvider Interface
    # ------------------------------------------------------------------------

    def generate_proposals(
        self,
        context: ModelingAgentContext,
        round_number: int,
        feedback: AgentProposalFeedback | None = None,
    ) -> Sequence[str | dict[str, Any] | ModelingAgentProposal]:
        """Generates candidate proposals for a round using verified Ollama Qwen.

        Implements the authoritative ModelingProposalProvider contract for integration
        with ModelingAgentBoundaryOrchestrator.

        Raises:
            TypeError: If context is not a ModelingAgentContext.
            ValueError: If round_number exceeds MAX_AGENT_CORRECTION_ROUNDS (3).
            HardScientificStopError: If feedback represents a hard scientific stop.
            OllamaTransportError: On transport/network failures.
        """
        if not isinstance(context, ModelingAgentContext):
            raise TypeError(
                f"context must be an instance of ModelingAgentContext, got {type(context).__name__}"
            )

        if round_number > MAX_AGENT_CORRECTION_ROUNDS:
            raise ValueError(
                f"round_number ({round_number}) exceeds MAX_AGENT_CORRECTION_ROUNDS ({MAX_AGENT_CORRECTION_ROUNDS})"
            )

        # Enforce Hard Scientific Stop Invariant: HALT immediately with ZERO requests
        if feedback is not None:
            if feedback.hard_stop or self._recovery_policy.is_hard_stop(feedback.status):
                raise HardScientificStopError(
                    f"HARD_SCIENTIFIC_STOP: cannot generate proposals after hard stop ({feedback.rejection_code})"
                )

        # Ensure context quarantine
        context._assert_no_outer_eval_leakage(context.to_dict())

        # Compile deterministic prompt envelope via Foundation-5.2
        envelope = compile_modeling_agent_prompt(
            context=context,
            round_number=round_number,
            feedback=feedback,
            registry=self._registry,
            protocol_version=self._prompt_protocol_version,
        )

        # The session budget belongs to this provider, across proposal cycles.
        if self._requests_attempted >= self._client.budget.max_requests_per_session:
            raise GenerationBudgetExceededError("Provider session request budget exhausted")
        if round_number > self._client.budget.max_correction_rounds:
            raise GenerationBudgetExceededError("Provider correction round budget exhausted")

        # Execute generation through Foundation-5.3 client
        self._requests_attempted += 1
        self._rounds_attempted = max(self._rounds_attempted, round_number)
        if feedback is not None:
            self._feedback_history.append(feedback)

        try:
            artifact = self._client.generate(envelope)
        except Exception as e:
            if self._recovery_policy.is_hard_stop(e):
                raise
            raise

        self._last_artifact = artifact
        self._raw_artifacts.append(artifact)

        # Attempt transport-level JSON parsing
        try:
            payload = artifact.parse_json_payload()
            return (payload,)
        except MalformedModelResponseError:
            # Return raw string so Foundation-4 parse_agent_proposal catches and logs it
            return (artifact.raw_response_text,)

    # ------------------------------------------------------------------------
    # Complete Bounded Proposal Coordination Cycle
    # ------------------------------------------------------------------------

    def run_proposal_cycle(
        self,
        context: ModelingAgentContext,
        active_survivor_ids: Sequence[str],
        ledger: AgentProposalLedger | None = None,
        dataset_fingerprint: str = "",
        target_name: str = "",
        deterministic_fallback_generator: Any | None = None,
        max_rounds: int = MAX_AGENT_CORRECTION_ROUNDS,
    ) -> ModelingProposalProviderResult:
        """Executes the full 1-to-3 round bounded correction loop against Foundation-4 validator.

        max_rounds lets callers narrow a cycle to their remaining request budget.
        Returns an immutable ModelingProposalProviderResult capturing the exact disposition,
        accepted proposal (if any), all raw artifacts, and updated ledger.
        """
        if not isinstance(max_rounds, int) or isinstance(max_rounds, bool) or max_rounds < 1:
            raise ValueError("max_rounds must be a positive integer")
        active_ledger = ledger or AgentProposalLedger(ledger_id="qwen_proposal_ledger")
        current_round = 1
        last_feedback: AgentProposalFeedback | None = None
        record_idx = len(active_ledger.records)
        requests_before = self._requests_attempted
        accepted_before = self._accepted_proposals_count
        rejected_before = self._rejected_proposals_count
        artifacts_before = len(self._raw_artifacts)
        feedback_before = len(self._feedback_history)
        max_rounds = min(max_rounds, MAX_AGENT_CORRECTION_ROUNDS, self._client.budget.max_correction_rounds)

        def cycle_evidence() -> dict[str, Any]:
            requests = self._requests_attempted - requests_before
            return {
                "rounds_attempted": min(current_round, max_rounds, requests),
                "requests_attempted": requests,
                "accepted_count": self._accepted_proposals_count - accepted_before,
                "rejected_count": self._rejected_proposals_count - rejected_before,
                "raw_artifacts": tuple(self._raw_artifacts[artifacts_before:]),
                "feedback_history": tuple(self._feedback_history[feedback_before:]),
                "ledger": active_ledger,
            }

        while current_round <= max_rounds:
            # 1. Generate proposals for current round
            try:
                raw_proposals = self.generate_proposals(
                    context=context,
                    round_number=current_round,
                    feedback=last_feedback,
                )
            except Exception as e:
                # Hard stops also include custody/OOF exceptions outside the
                # HardScientificStopError inheritance tree. Policy is authoritative.
                if self._recovery_policy.is_hard_stop(e):
                    return ModelingProposalProviderResult(
                        disposition=ProviderDisposition.HARD_STOP,
                        fallback_reason="HARD_SCIENTIFIC_STOP",
                        **cycle_evidence(),
                    )
                # Transport/provider error: classify via recovery policy
                record_idx += 1
                rec = AgentProposalRecord(
                    record_id=f"rec_err_{current_round}_{record_idx}",
                    proposal_id=f"provider_err_r{current_round}",
                    round_number=current_round,
                    status=ProposalLedgerStatus.EXECUTION_FAILED,
                    raw_proposal=str(e),
                    rejection_reason=f"Provider call failed: {e}",
                    dataset_fingerprint=dataset_fingerprint,
                    task_type=context.task_type.value,
                    target_name=target_name,
                )
                active_ledger = active_ledger.append(rec)

                # Check if deterministic fallback is permitted
                fallback_used = False
                fallback_candidate: ModelCandidate | None = None
                if deterministic_fallback_generator is not None:
                    fallback_cands = deterministic_fallback_generator(max_candidates=1)
                    if fallback_cands:
                        fallback_used = True
                        fallback_candidate = fallback_cands[0]

                return ModelingProposalProviderResult(
                    disposition=ProviderDisposition.PROVIDER_UNAVAILABLE,
                    accepted_proposal=None,
                    accepted_candidate=fallback_candidate,
                    fallback_used=fallback_used,
                    fallback_reason=f"PROVIDER_FAILURE: {type(e).__name__}: {e}",
                    **cycle_evidence(),
                )

            if not raw_proposals:
                break

            # 2. Process returned proposal(s)
            for item in raw_proposals:
                record_idx += 1
                prop_id_temp = f"prop_r{current_round}_{record_idx}"
                raw_repr = item if isinstance(item, (dict, str)) else item.to_dict()

                # Step 2a: Strict Parse via Foundation-4
                try:
                    proposal = parse_agent_proposal(item)
                    prop_id_temp = proposal.proposal_id
                except Exception as pe:
                    self._rejected_proposals_count += 1
                    remaining_rounds = max(0, max_rounds - current_round)
                    fb = AgentProposalFeedback(
                        proposal_id=prop_id_temp,
                        round_number=current_round,
                        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                        rejection_code="PARSE_OR_SCHEMA_ERROR",
                        field_path="proposal",
                        offending_value=str(item)[:200],
                        expected_contract=str(pe),
                        recoverable=remaining_rounds > 0,
                        hard_stop=False,
                        remaining_correction_rounds=remaining_rounds,
                    )
                    rec = AgentProposalRecord(
                        record_id=f"rec_{current_round}_{record_idx}",
                        proposal_id=prop_id_temp,
                        round_number=current_round,
                        status=ProposalLedgerStatus.PARSE_REJECTED,
                        raw_proposal=raw_repr,
                        rejection_code=fb.rejection_code,
                        rejection_reason=str(pe),
                        feedback=fb,
                        dataset_fingerprint=dataset_fingerprint,
                        task_type=context.task_type.value,
                        target_name=target_name,
                    )
                    active_ledger = active_ledger.append(rec)
                    last_feedback = fb
                    continue

                # Step 2b: Semantic Duplicate Detection
                semantic_digest = compute_semantic_proposal_digest(
                    learner_id=proposal.learner_id,
                    preprocessing_program_id=proposal.preprocessing_program_id,
                    hyperparameters=proposal.hyperparameters,
                    deterministic_seed=proposal.deterministic_seed,
                )
                if semantic_digest in self._accepted_semantic_digests:
                    self._rejected_proposals_count += 1
                    remaining_rounds = max(0, max_rounds - current_round)
                    fb = AgentProposalFeedback(
                        proposal_id=proposal.proposal_id,
                        round_number=current_round,
                        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                        rejection_code="DUPLICATE_SEMANTIC_PROPOSAL",
                        field_path="proposal",
                        offending_value=proposal.proposal_id,
                        expected_contract=(
                            f"Proposal matches already accepted configuration (digest: {semantic_digest[:16]}). "
                            f"Diverse candidate required."
                        ),
                        recoverable=remaining_rounds > 0,
                        hard_stop=False,
                        remaining_correction_rounds=remaining_rounds,
                    )
                    rec = AgentProposalRecord(
                        record_id=f"rec_{current_round}_{record_idx}",
                        proposal_id=proposal.proposal_id,
                        round_number=current_round,
                        status=ProposalLedgerStatus.DUPLICATE_REUSED,
                        raw_proposal=raw_repr,
                        rejection_code=fb.rejection_code,
                        rejection_reason=fb.expected_contract,
                        feedback=fb,
                        candidate_digest=semantic_digest,
                        dataset_fingerprint=dataset_fingerprint,
                        task_type=context.task_type.value,
                        target_name=target_name,
                        rationale=proposal.rationale,
                    )
                    active_ledger = active_ledger.append(rec)
                    last_feedback = fb
                    continue

                # Step 2c: Semantic Validation via Foundation-4 ProposalValidator
                valid, fb = ProposalValidator.validate(
                    proposal=proposal,
                    registry=self._registry,
                    task_type=context.task_type,
                    active_survivor_ids=active_survivor_ids,
                    current_round=current_round,
                    max_rounds=max_rounds,
                )
                if not valid and fb is not None:
                    self._rejected_proposals_count += 1
                    rec = AgentProposalRecord(
                        record_id=f"rec_{current_round}_{record_idx}",
                        proposal_id=proposal.proposal_id,
                        round_number=current_round,
                        status=ProposalLedgerStatus.SCHEMA_REJECTED,
                        raw_proposal=raw_repr,
                        rejection_code=fb.rejection_code,
                        rejection_reason=fb.expected_contract,
                        feedback=fb,
                        dataset_fingerprint=dataset_fingerprint,
                        task_type=context.task_type.value,
                        target_name=target_name,
                        rationale=proposal.rationale,
                    )
                    active_ledger = active_ledger.append(rec)
                    last_feedback = fb
                    continue

                # Step 2d: Accepted!
                self._accepted_proposals_count += 1
                self._accepted_semantic_digests.add(semantic_digest)
                rec = AgentProposalRecord(
                    record_id=f"rec_{current_round}_{record_idx}",
                    proposal_id=proposal.proposal_id,
                    round_number=current_round,
                    status=ProposalLedgerStatus.ACCEPTED,
                    raw_proposal=raw_repr,
                    candidate_digest=semantic_digest,
                    dataset_fingerprint=dataset_fingerprint,
                    task_type=context.task_type.value,
                    target_name=target_name,
                    rationale=proposal.rationale,
                )
                active_ledger = active_ledger.append(rec)

                return ModelingProposalProviderResult(
                    disposition=ProviderDisposition.ACCEPTED,
                    accepted_proposal=proposal,
                    accepted_candidate=None,  # Translated upstream by boundary orchestrator
                    fallback_used=False,
                    fallback_reason=None,
                    **cycle_evidence(),
                )

            current_round += 1

        # 3. Exhausted all allowed correction rounds (max 3 rounds)
        fallback_used = False
        fallback_candidate = None
        if deterministic_fallback_generator is not None:
            fallback_cands = deterministic_fallback_generator(max_candidates=1)
            if fallback_cands:
                fallback_used = True
                fallback_candidate = fallback_cands[0]

        return ModelingProposalProviderResult(
            disposition=ProviderDisposition.CORRECTION_EXHAUSTED,
            accepted_proposal=None,
            accepted_candidate=fallback_candidate,
            fallback_used=fallback_used,
            fallback_reason=f"CORRECTION_ROUNDS_EXHAUSTED_MAX_{max_rounds}",
            **cycle_evidence(),
        )
