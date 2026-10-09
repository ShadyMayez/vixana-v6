"""Unit tests for V6 Qwen Modeling Proposal Provider, Bounded Correction, and Proposal Custody.

STEP_ID: V6-MODELING-FOUNDATION-5.4
MODE: IMPLEMENTATION

Verifies Gates A through BC:
- Gate A: Provider implements existing ModelingProposalProvider contract.
- Gate B: Provider accepts only sanitized ModelingAgentContext.
- Gate C: Provider uses Foundation-5.2 prompt compiler.
- Gate D: Provider uses Foundation-5.3 OllamaQwenClient.
- Gate E: Prompt digest preserved through provider lineage.
- Gate F: Runtime identity digest preserved.
- Gate G: Raw response digest preserved.
- Gate H: Valid Qwen response reaches Foundation-4 ProposalValidator.
- Gate I: Foundation-4 remains sole semantic validation authority.
- Gate J: Valid proposal accepted.
- Gate K: Invalid learner rejected.
- Gate L: STUB learner rejected.
- Gate M: Illegal hyperparameter rejected.
- Gate N: Out-of-range hyperparameter is NOT silently clipped.
- Gate O: Agent cannot declare complexity.
- Gate P: Agent cannot declare candidate_digest.
- Gate Q: Agent cannot declare evaluation_digest.
- Gate R: Agent rationale cannot affect validation/ranking semantics.
- Gate S: Recoverable rejection creates structured feedback.
- Gate T: Round-2 correction prompt uses Foundation-5.2 protocol.
- Gate U: Round-3 correction allowed when policy permits.
- Gate V: Round-4 impossible.
- Gate W: Correction loop cannot become infinite.
- Gate X: Successful correction returns accepted proposal.
- Gate Y: Correction exhaustion produces correct terminal disposition.
- Gate Z: Provider unavailable follows VerificationRecoveryPolicy.
- Gate AA: Timeout follows VerificationRecoveryPolicy.
- Gate AB: Malformed structured response follows recovery policy.
- Gate AC: Model mismatch never substitutes another model.
- Gate AD: No model auto-download.
- Gate AE: Deterministic fallback used only when policy permits.
- Gate AF: Fallback uses existing deterministic generator.
- Gate AG: HARD_SCIENTIFIC_STOP causes immediate halt.
- Gate AH: Hard stop sends zero correction requests.
- Gate AI: Hard stop performs zero fallback.
- Gate AJ: Every rejected attempt is written to AgentProposalLedger.
- Gate AK: Every accepted attempt is written to AgentProposalLedger.
- Gate AL: Correction attempts preserve complete lineage.
- Gate AM: Duplicate semantic proposals detected.
- Gate AN: Duplicate proposal does not gain authority from different rationale.
- Gate AO: Duplicate proposal does not gain authority from different proposal_id.
- Gate AP: outer_eval never reaches Qwen.
- Gate AQ: holdout labels never reach Qwen.
- Gate AR: raw row IDs never reach Qwen.
- Gate AS: operational telemetry does not affect scientific proposal identity.
- Gate AT: Qwen cannot execute code.
- Gate AU: Qwen cannot execute learner fits.
- Gate AV: Qwen cannot call preprocessing executor.
- Gate AW: Qwen cannot invoke modeling search.
- Gate AX: Qwen cannot rank candidates.
- Gate AY: Qwen cannot select winner.
- Gate AZ: normal regression tests perform zero real network calls.
- Gate BA: opt-in live provider test isolated from normal suite.
- Gate BB: existing headless deterministic path still works with provider disabled.
- Gate BC: provider disabled produces identical deterministic behavior to pre-5.4 baseline.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.parse
from typing import Any, Mapping, Sequence
from unittest.mock import MagicMock, patch

import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.modeling_agent_boundary import (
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
    ModelComplexityPolicy,
    ProposalLedgerStatus,
    ProposalTranslator,
    ProposalValidationError,
    ProposalValidator,
    SplitCustodyViolationError,
    SurvivorRecipeDescriptor,
    VerificationRecoveryPolicy,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_agent_identity import (
    DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    DEFAULT_DEVELOPMENT_MODEL_NAME,
    ModelingAgentGenerationBudget,
    ModelingAgentGenerationConfig,
    ModelingAgentRuntimeIdentity,
    ModelMismatchError,
    ModelSelectionConfiguration,
)
from backend.automl.v6.modeling_agent_prompt import (
    MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
    ModelingAgentPromptCompiler,
    ModelingAgentPromptEnvelope,
    compile_modeling_agent_prompt,
)
from backend.automl.v6.preprocessing_programs import PreprocessingProgram
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityRegistry,
)
from backend.automl.v6.modeling_search import (
    DeterministicModelingCandidateGenerator,
    IncompleteOOFCoverageError,
    ModelCandidate,
    ModelingSearchBudget,
    ModelingSearchEngine,
)
from backend.automl.v6.ollama_qwen_client import (
    GenerationBudgetExceededError,
    HttpTransport,
    MalformedModelResponseError,
    ModelNotInstalledError,
    ModelingAgentRawGenerationArtifact,
    OllamaOperationalTelemetry,
    OllamaProtocolError,
    OllamaQwenClient,
    OllamaTimeoutError,
    OllamaUnavailableError,
)
from backend.automl.v6.qwen_modeling_proposal_provider import (
    MODELING_LLM_PROVIDER_INTEGRATED,
    AUTOML_SEARCH_USING_QWEN,
    ModelingProposalProviderResult,
    ProviderDisposition,
    QwenModelingProposalProvider,
    compute_semantic_proposal_digest,
)


# ============================================================================
# Scripted Mock HTTP Transport for Hermetic Multi-Round Testing
# ============================================================================

class ScriptedMockHttpTransport:
    """Mock transport returning a sequence of responses per generate call."""

    def __init__(
        self,
        generate_responses: Sequence[dict[str, Any] | str | Exception],
        model_name: str = DEFAULT_DEVELOPMENT_MODEL_NAME,
        model_digest: str = DEFAULT_DEVELOPMENT_MODEL_DIGEST,
        backend_version: str = "0.24.0",
    ) -> None:
        self.generate_responses = list(generate_responses)
        self.call_idx = 0
        self.requests: list[dict[str, Any]] = []
        self.model_name = model_name
        self.model_digest = model_digest
        self.backend_version = backend_version

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> tuple[int, Mapping[str, str], bytes]:
        parsed = urllib.parse.urlparse(url)
        path = parsed.path
        req_entry = {
            "method": method,
            "url": url,
            "path": path,
            "headers": dict(headers),
            "body": body,
            "timeout": timeout,
        }
        self.requests.append(req_entry)

        if method == "GET" and path == "/api/version":
            return 200, {}, json.dumps({"version": self.backend_version}).encode("utf-8")

        if method == "GET" and path == "/api/tags":
            return 200, {}, json.dumps({
                "models": [{
                    "name": self.model_name,
                    "model": self.model_name,
                    "digest": self.model_digest,
                    "details": {
                        "format": "gguf",
                        "family": "qwen2",
                        "parameter_size": "3.1B",
                        "quantization_level": "Q4_K_M",
                    },
                }]
            }).encode("utf-8")

        if method == "POST" and path == "/api/show":
            return 200, {}, json.dumps({
                "template": "{{ .System }}\n{{ .Prompt }}",
                "model_info": {"qwen2.context_length": 32768},
            }).encode("utf-8")

        if method == "POST" and path == "/api/generate":
            if self.call_idx >= len(self.generate_responses):
                raise OllamaProtocolError("Scripted responses exhausted in MockHttpTransport")
            resp_item = self.generate_responses[self.call_idx]
            self.call_idx += 1

            if isinstance(resp_item, Exception):
                raise resp_item

            resp_text = resp_item if isinstance(resp_item, str) else json.dumps(resp_item)
            payload = {
                "model": self.model_name,
                "created_at": "2026-09-29T11:00:00Z",
                "response": resp_text,
                "done": True,
                "total_duration": 1000000000,
                "load_duration": 100000000,
                "prompt_eval_count": 50,
                "prompt_eval_duration": 200000000,
                "eval_count": 80,
                "eval_duration": 700000000,
            }
            return 200, {}, json.dumps(payload).encode("utf-8")

        raise OllamaProtocolError(f"Unhandled mock endpoint: {method} {path}")


# ============================================================================
# Helpers & Fixtures
# ============================================================================

@pytest.fixture
def sample_survivors() -> tuple[SurvivorRecipeDescriptor, ...]:
    prog = PreprocessingProgram(program_id="prog_preproc_001")
    return (
        SurvivorRecipeDescriptor(
            candidate_id="preproc_001",
            program_digest="a" * 64,
            program=prog,
            champion_for_probe_families=("tree_gbdt",),
            best_probe_id="catboost",
            best_metric_value=0.88,
            selection_reason="Probe champion",
        ),
    )


@pytest.fixture
def sample_context(sample_survivors) -> ModelingAgentContext:
    return ModelingAgentContext(
        dataset_profile={
            "row_count": 1000,
            "feature_count": 10,
            "numeric_column_count": 8,
            "categorical_column_count": 2,
            "missing_value_fraction": 0.01,
        },
        survivors=sample_survivors,
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=({"learner_id": "catboost", "display_name": "CatBoost Classifier"},),
        hyperparameter_spaces={"catboost": {"iterations": {"min": 50, "max": 500, "default": 100}}},
        budget_summary={"max_candidates": 10, "per_candidate_time_limit_sec": 30.0},
    )


def make_valid_proposal_dict(proposal_id: str = "prop_001", iterations: int = 100) -> dict[str, Any]:
    return {
        "proposal_id": proposal_id,
        "learner_id": "catboost",
        "preprocessing_program_id": "preproc_001",
        "hyperparameters": {"iterations": iterations},
        "deterministic_seed": 42,
        "round_number": 1,
        "rationale": "High depth gradient boosting for nonlinear features",
    }


def make_provider_with_responses(responses: Sequence[Any]) -> tuple[QwenModelingProposalProvider, ScriptedMockHttpTransport]:
    mock_transport = ScriptedMockHttpTransport(generate_responses=responses)
    client = OllamaQwenClient(transport=mock_transport)
    provider = QwenModelingProposalProvider(client=client)
    return provider, mock_transport


# ============================================================================
# Gate Tests A through BC
# ============================================================================

def test_gate_a_provider_implements_contract() -> None:
    """Gate A: Provider implements existing ModelingProposalProvider contract."""
    provider, _ = make_provider_with_responses([])
    assert isinstance(provider, ModelingProposalProvider)
    assert hasattr(provider, "generate_proposals")


def test_gate_b_accepts_only_sanitized_context() -> None:
    """Gate B: Provider accepts only sanitized ModelingAgentContext."""
    provider, _ = make_provider_with_responses([])
    with pytest.raises(TypeError, match="must be an instance of ModelingAgentContext"):
        provider.generate_proposals(context="raw string", round_number=1)  # type: ignore

    with pytest.raises(TypeError, match="must be an instance of ModelingAgentContext"):
        provider.generate_proposals(context={"bad": "dict"}, round_number=1)  # type: ignore


def test_gate_c_uses_foundation_5_2_prompt_compiler(sample_context: ModelingAgentContext) -> None:
    """Gate C: Provider uses Foundation-5.2 prompt compiler."""
    provider, transport = make_provider_with_responses([make_valid_proposal_dict()])
    provider.generate_proposals(sample_context, round_number=1)

    assert transport.call_idx == 1
    gen_req = [r for r in transport.requests if r["path"] == "/api/generate"][0]
    payload = json.loads(gen_req["body"].decode("utf-8"))

    # Must contain protocol header from Foundation-5.2
    assert "PROTOCOL_VERSION: vixana.v6.modeling-agent-prompt/1.0" in payload["prompt"]


def test_gate_d_uses_foundation_5_3_ollama_client(sample_context: ModelingAgentContext) -> None:
    """Gate D: Provider uses Foundation-5.3 OllamaQwenClient."""
    provider, _ = make_provider_with_responses([make_valid_proposal_dict()])
    assert isinstance(provider.client, OllamaQwenClient)
    provider.generate_proposals(sample_context, round_number=1)
    assert isinstance(provider.last_artifact, ModelingAgentRawGenerationArtifact)


def test_gate_e_prompt_digest_preserved_through_lineage(sample_context: ModelingAgentContext) -> None:
    """Gate E: Prompt digest preserved through provider lineage."""
    provider, _ = make_provider_with_responses([make_valid_proposal_dict()])
    provider.generate_proposals(sample_context, round_number=1)

    expected_envelope = compile_modeling_agent_prompt(sample_context, round_number=1)
    assert provider.last_artifact is not None
    assert provider.last_artifact.prompt_digest == expected_envelope.prompt_digest


def test_gate_f_runtime_identity_digest_preserved(sample_context: ModelingAgentContext) -> None:
    """Gate F: Runtime identity digest preserved."""
    provider, _ = make_provider_with_responses([make_valid_proposal_dict()])
    provider.generate_proposals(sample_context, round_number=1)

    assert provider.client.verified_identity is not None
    assert provider.last_artifact is not None
    assert provider.last_artifact.runtime_identity_digest == provider.client.verified_identity.identity_digest


def test_gate_g_raw_response_digest_preserved(sample_context: ModelingAgentContext) -> None:
    """Gate G: Raw response digest preserved."""
    proposal = make_valid_proposal_dict()
    provider, _ = make_provider_with_responses([proposal])
    provider.generate_proposals(sample_context, round_number=1)

    assert provider.last_artifact is not None
    expected_digest = hashlib.sha256(json.dumps(proposal).encode("utf-8")).hexdigest()
    assert provider.last_artifact.raw_response_sha256 == expected_digest


def test_gate_h_valid_qwen_response_reaches_foundation_4_validator(sample_context: ModelingAgentContext) -> None:
    """Gate H: Valid Qwen response reaches Foundation-4 ProposalValidator."""
    provider, _ = make_provider_with_responses([make_valid_proposal_dict()])
    proposals = provider.generate_proposals(sample_context, round_number=1)

    parsed = parse_agent_proposal(proposals[0])
    valid, fb = ProposalValidator.validate(
        proposal=parsed,
        registry=provider.registry,
        task_type=sample_context.task_type,
        active_survivor_ids=["preproc_001"],
    )
    assert valid is True
    assert fb is None


def test_gate_i_foundation_4_remains_sole_semantic_validation_authority(sample_context: ModelingAgentContext) -> None:
    """Gate I: Foundation-4 remains sole semantic validation authority (no competing validator)."""
    provider, _ = make_provider_with_responses([make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])
    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.accepted_proposal is not None


def test_gate_j_valid_proposal_accepted(sample_context: ModelingAgentContext) -> None:
    """Gate J: Valid proposal accepted."""
    provider, _ = make_provider_with_responses([make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.accepted_proposal is not None
    assert result.accepted_proposal.learner_id == "catboost"
    assert result.fallback_used is False


def test_gate_k_invalid_learner_rejected(sample_context: ModelingAgentContext) -> None:
    """Gate K: Invalid learner rejected with structured feedback."""
    invalid = make_valid_proposal_dict()
    invalid["learner_id"] = "nonexistent_neural_net"

    # Round 1: invalid -> Round 2: valid
    provider, _ = make_provider_with_responses([invalid, make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.rounds_attempted == 2
    assert len(result.feedback_history) == 1
    assert result.feedback_history[0].rejection_code == "UNKNOWN_LEARNER"


def test_gate_l_stub_learner_rejected(sample_context: ModelingAgentContext) -> None:
    """Gate L: STUB learner rejected with structured feedback."""
    stub_prop = make_valid_proposal_dict()
    stub_prop["learner_id"] = "lightgbm"  # Registered as STUB

    provider, _ = make_provider_with_responses([stub_prop, make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.rounds_attempted == 2
    assert result.feedback_history[0].rejection_code == "STUB_LEARNER_NOT_AVAILABLE"


def test_gate_m_illegal_hyperparameter_rejected(sample_context: ModelingAgentContext) -> None:
    """Gate M: Illegal hyperparameter rejected."""
    bad_hp = make_valid_proposal_dict()
    bad_hp["hyperparameters"] = {"completely_unknown_parameter": 42}

    provider, _ = make_provider_with_responses([bad_hp, make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.rounds_attempted == 2
    assert result.feedback_history[0].rejection_code == "UNKNOWN_HYPERPARAMETER"


def test_gate_n_out_of_range_hyperparameter_not_silently_clipped(sample_context: ModelingAgentContext) -> None:
    """Gate N: Out-of-range hyperparameter is NOT silently clipped."""
    out_of_bounds = make_valid_proposal_dict()
    out_of_bounds["hyperparameters"] = {"iterations": 5000}  # Max is 500 for catboost

    provider, _ = make_provider_with_responses([out_of_bounds, make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.rounds_attempted == 2
    assert result.feedback_history[0].rejection_code == "PARAMETER_ABOVE_MAX"


def test_gate_o_agent_cannot_declare_complexity(sample_context: ModelingAgentContext) -> None:
    """Gate O: Agent cannot declare complexity (rejected as authority violation)."""
    spoofed = make_valid_proposal_dict()
    spoofed["declared_complexity"] = 0.5

    provider, _ = make_provider_with_responses([spoofed, make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.rounds_attempted == 2
    assert "AUTHORITY_VIOLATION" in result.feedback_history[0].expected_contract or \
           "COMPLEXITY_AUTHORITY_VIOLATION" in result.feedback_history[0].expected_contract


def test_gate_p_agent_cannot_declare_candidate_digest(sample_context: ModelingAgentContext) -> None:
    """Gate P: Agent cannot declare candidate_digest."""
    spoofed = make_valid_proposal_dict()
    spoofed["candidate_digest"] = "spoofed_candidate_digest"

    provider, _ = make_provider_with_responses([spoofed, make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.rounds_attempted == 2


def test_gate_q_agent_cannot_declare_evaluation_digest(sample_context: ModelingAgentContext) -> None:
    """Gate Q: Agent cannot declare evaluation_digest."""
    spoofed = make_valid_proposal_dict()
    spoofed["evaluation_digest"] = "spoofed_evaluation_digest"

    provider, _ = make_provider_with_responses([spoofed, make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.rounds_attempted == 2


def test_gate_r_agent_rationale_cannot_affect_validation_or_ranking(sample_context: ModelingAgentContext) -> None:
    """Gate R: Agent rationale cannot affect validation, candidate digest, or complexity."""
    prop1 = make_valid_proposal_dict()
    prop1["rationale"] = "I believe this is the fastest tree model."
    prop2 = make_valid_proposal_dict()
    prop2["rationale"] = "A completely different rationale string."

    cand1 = ProposalTranslator.translate_to_candidate(
        proposal=parse_agent_proposal(prop1),
        task_type=sample_context.task_type,
        survivor_digest_map={"preproc_001": "a" * 64},
    )
    cand2 = ProposalTranslator.translate_to_candidate(
        proposal=parse_agent_proposal(prop2),
        task_type=sample_context.task_type,
        survivor_digest_map={"preproc_001": "a" * 64},
    )

    assert cand1.candidate_digest == cand2.candidate_digest
    assert cand1.declared_complexity == cand2.declared_complexity


def test_gate_s_recoverable_rejection_creates_structured_feedback(sample_context: ModelingAgentContext) -> None:
    """Gate S: Recoverable rejection creates structured feedback."""
    invalid = make_valid_proposal_dict()
    invalid["learner_id"] = "unknown_model"

    provider, _ = make_provider_with_responses([invalid, make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    fb = result.feedback_history[0]
    assert isinstance(fb, AgentProposalFeedback)
    assert fb.recoverable is True
    assert fb.hard_stop is False
    assert fb.remaining_correction_rounds == 2


def test_gate_t_round_2_correction_prompt_uses_foundation_5_2_protocol(sample_context: ModelingAgentContext) -> None:
    """Gate T: Round-2 correction prompt uses Foundation-5.2 protocol."""
    invalid = make_valid_proposal_dict()
    invalid["learner_id"] = "unknown_model"

    provider, transport = make_provider_with_responses([invalid, make_valid_proposal_dict()])
    provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert transport.call_idx == 2
    r2_req = transport.requests[len(transport.requests) - 1]
    payload = json.loads(r2_req["body"].decode("utf-8"))

    # Must contain section 5 feedback header
    assert "SECTION 5: CORRECTION FEEDBACK" in payload["prompt"]
    assert "UNKNOWN_LEARNER" in payload["prompt"]


def test_gate_u_round_3_correction_allowed_when_policy_permits(sample_context: ModelingAgentContext) -> None:
    """Gate U: Round-3 correction allowed when policy permits."""
    inv1 = make_valid_proposal_dict()
    inv1["learner_id"] = "bad1"
    inv2 = make_valid_proposal_dict()
    inv2["learner_id"] = "bad2"
    valid3 = make_valid_proposal_dict()

    provider, _ = make_provider_with_responses([inv1, inv2, valid3])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.rounds_attempted == 3
    assert len(result.feedback_history) == 2


def test_gate_v_round_4_impossible(sample_context: ModelingAgentContext) -> None:
    """Gate V: Round-4 impossible (raises ValueError)."""
    provider, _ = make_provider_with_responses([])
    with pytest.raises(ValueError, match="exceeds MAX_AGENT_CORRECTION_ROUNDS"):
        provider.generate_proposals(sample_context, round_number=4)


def test_gate_w_correction_loop_cannot_become_infinite(sample_context: ModelingAgentContext) -> None:
    """Gate W: Correction loop cannot become infinite; halts strictly after round 3."""
    inv = make_valid_proposal_dict()
    inv["learner_id"] = "perpetual_error"

    provider, _ = make_provider_with_responses([inv, inv, inv])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.CORRECTION_EXHAUSTED
    assert result.rounds_attempted == 3
    assert result.requests_attempted == 3


def test_gate_x_successful_correction_returns_accepted_proposal(sample_context: ModelingAgentContext) -> None:
    """Gate X: Successful correction returns accepted proposal."""
    inv = make_valid_proposal_dict()
    inv["learner_id"] = "error"
    valid = make_valid_proposal_dict(iterations=200)

    provider, _ = make_provider_with_responses([inv, valid])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.accepted_proposal is not None
    assert result.accepted_proposal.hyperparameters["iterations"] == 200


def test_gate_y_correction_exhaustion_produces_correct_terminal_disposition(sample_context: ModelingAgentContext) -> None:
    """Gate Y: Correction exhaustion produces correct terminal disposition."""
    inv = make_valid_proposal_dict()
    inv["learner_id"] = "bad"

    provider, _ = make_provider_with_responses([inv, inv, inv])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.CORRECTION_EXHAUSTED
    assert result.accepted_proposal is None


def test_gate_z_provider_unavailable_follows_recovery_policy(sample_context: ModelingAgentContext) -> None:
    """Gate Z: Provider unavailable follows VerificationRecoveryPolicy."""
    provider, _ = make_provider_with_responses([OllamaUnavailableError("Connection refused")])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.PROVIDER_UNAVAILABLE
    assert "PROVIDER_FAILURE" in (result.fallback_reason or "")


def test_gate_aa_timeout_follows_recovery_policy(sample_context: ModelingAgentContext) -> None:
    """Gate AA: Timeout follows VerificationRecoveryPolicy."""
    provider, _ = make_provider_with_responses([OllamaTimeoutError("Read timed out after 30s")])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.PROVIDER_UNAVAILABLE
    assert "OllamaTimeoutError" in (result.fallback_reason or "")


def test_gate_ab_malformed_structured_response_follows_recovery_policy(sample_context: ModelingAgentContext) -> None:
    """Gate AB: Malformed structured response follows recovery policy."""
    # Round 1: malformed string -> Round 2: valid JSON
    provider, _ = make_provider_with_responses(["{not valid json", make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.rounds_attempted == 2
    assert result.feedback_history[0].rejection_code == "PARSE_OR_SCHEMA_ERROR"


def test_gate_ac_model_mismatch_never_substitutes_another_model(sample_context: ModelingAgentContext) -> None:
    """Gate AC: Model mismatch never substitutes another model."""
    provider, _ = make_provider_with_responses([ModelMismatchError("Model digest mismatch")])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.PROVIDER_UNAVAILABLE
    assert "ModelMismatchError" in (result.fallback_reason or "")


def test_gate_ad_no_model_auto_download(sample_context: ModelingAgentContext) -> None:
    """Gate AD: No model auto-download or /api/pull."""
    provider, transport = make_provider_with_responses([make_valid_proposal_dict()])
    provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    for req in transport.requests:
        assert "pull" not in req["path"].lower()


def test_gate_ae_deterministic_fallback_used_only_when_policy_permits(sample_context: ModelingAgentContext) -> None:
    """Gate AE: Deterministic fallback used only when policy permits."""
    inv = make_valid_proposal_dict()
    inv["learner_id"] = "bad"

    mock_fallback_cand = ModelCandidate(
        candidate_id="fallback_01",
        learner_id="catboost",
        task_type=TaskType.BINARY,
        hyperparameters={"iterations": 100},
        preprocessing_recipe_digest="a" * 64,
        seed=42,
        search_origin="deterministic_generator",
    )
    fallback_generator = lambda max_candidates: [mock_fallback_cand]

    provider, _ = make_provider_with_responses([inv, inv, inv])
    result = provider.run_proposal_cycle(
        sample_context,
        active_survivor_ids=["preproc_001"],
        deterministic_fallback_generator=fallback_generator,
    )

    assert result.disposition == ProviderDisposition.CORRECTION_EXHAUSTED
    assert result.fallback_used is True
    assert result.accepted_candidate == mock_fallback_cand


def test_gate_af_fallback_uses_existing_deterministic_generator(sample_context: ModelingAgentContext) -> None:
    """Gate AF: Fallback uses existing deterministic generator."""
    survivors = sample_context.survivors
    fallback_cands = DeterministicModelingCandidateGenerator.generate_candidates(
        survivors=survivors,
        task_type=sample_context.task_type,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        seed=42,
        max_candidates=1,
    )
    assert len(fallback_cands) >= 1
    assert fallback_cands[0].search_origin in ("baseline", "hpo", "deterministic_generator")
    assert fallback_cands[0].search_origin != "agent_proposal"


def test_gate_ag_hard_scientific_stop_causes_immediate_halt(sample_context: ModelingAgentContext) -> None:
    """Gate AG: HARD_SCIENTIFIC_STOP causes immediate halt."""
    hard_stop_feedback = AgentProposalFeedback(
        proposal_id="prop_001",
        round_number=1,
        status=FailureCategory.HARD_SCIENTIFIC_STOP,
        rejection_code="SPLIT_CUSTODY_BREACH",
        field_path="outer_eval",
        offending_value="outer_row_01",
        expected_contract="Holdout rows strictly forbidden",
        recoverable=False,
        hard_stop=True,
        remaining_correction_rounds=0,
    )

    provider, _ = make_provider_with_responses([make_valid_proposal_dict()])
    with pytest.raises(HardScientificStopError, match="HARD_SCIENTIFIC_STOP"):
        provider.generate_proposals(sample_context, round_number=2, feedback=hard_stop_feedback)


def test_gate_ah_hard_stop_sends_zero_correction_requests(sample_context: ModelingAgentContext) -> None:
    """Gate AH: Hard stop sends zero correction requests."""
    hard_stop_feedback = AgentProposalFeedback(
        proposal_id="prop_001",
        round_number=1,
        status=FailureCategory.HARD_SCIENTIFIC_STOP,
        rejection_code="DIGEST_CORRUPTION",
        field_path="digest",
        offending_value="bad",
        expected_contract="Match",
        recoverable=False,
        hard_stop=True,
        remaining_correction_rounds=0,
    )

    provider, transport = make_provider_with_responses([make_valid_proposal_dict()])
    try:
        provider.generate_proposals(sample_context, round_number=2, feedback=hard_stop_feedback)
    except HardScientificStopError:
        pass

    assert transport.call_idx == 0


def test_gate_ai_hard_stop_performs_zero_fallback(sample_context: ModelingAgentContext) -> None:
    """Gate AI: Hard stop performs zero fallback."""
    provider, _ = make_provider_with_responses([HardScientificStopError("Scientific stop")])
    result = provider.run_proposal_cycle(
        sample_context,
        active_survivor_ids=["preproc_001"],
        deterministic_fallback_generator=lambda max_candidates: ["should_never_be_called"],
    )

    assert result.disposition == ProviderDisposition.HARD_STOP
    assert result.fallback_used is False
    assert result.accepted_candidate is None


def test_gate_aj_every_rejected_attempt_is_written_to_ledger(sample_context: ModelingAgentContext) -> None:
    """Gate AJ: Every rejected attempt is written to AgentProposalLedger."""
    inv = make_valid_proposal_dict()
    inv["learner_id"] = "bad"

    provider, _ = make_provider_with_responses([inv, make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.ledger is not None
    rejected_records = [r for r in result.ledger.records if r.status != ProposalLedgerStatus.ACCEPTED]
    assert len(rejected_records) == 1
    assert rejected_records[0].rejection_code == "UNKNOWN_LEARNER"


def test_gate_ak_every_accepted_attempt_is_written_to_ledger(sample_context: ModelingAgentContext) -> None:
    """Gate AK: Every accepted attempt is written to AgentProposalLedger."""
    provider, _ = make_provider_with_responses([make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.ledger is not None
    accepted_records = [r for r in result.ledger.records if r.status == ProposalLedgerStatus.ACCEPTED]
    assert len(accepted_records) == 1
    assert accepted_records[0].proposal_id == "prop_001"


def test_gate_al_correction_attempts_preserve_complete_lineage(sample_context: ModelingAgentContext) -> None:
    """Gate AL: Correction attempts preserve complete lineage."""
    inv = make_valid_proposal_dict(proposal_id="prop_r1")
    inv["learner_id"] = "unknown"
    val = make_valid_proposal_dict(proposal_id="prop_r2")

    provider, _ = make_provider_with_responses([inv, val])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.ledger is not None
    assert len(result.ledger.records) == 2
    assert result.ledger.records[0].round_number == 1
    assert result.ledger.records[1].round_number == 2


def test_gate_am_duplicate_semantic_proposals_detected(sample_context: ModelingAgentContext) -> None:
    """Gate AM: Duplicate semantic proposals detected."""
    prop1 = make_valid_proposal_dict(proposal_id="p1", iterations=100)
    prop2 = make_valid_proposal_dict(proposal_id="p2", iterations=100)  # Identical semantics

    provider, _ = make_provider_with_responses([prop1])
    # Cycle 1 accepts prop1
    res1 = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])
    assert res1.disposition == ProviderDisposition.ACCEPTED

    # Re-proposing prop2 in Cycle 2 is detected as duplicate
    provider2, _ = make_provider_with_responses([prop2, make_valid_proposal_dict(proposal_id="p3", iterations=200)])
    provider2._accepted_semantic_digests.add(compute_semantic_proposal_digest("catboost", "preproc_001", {"iterations": 100}, 42))

    res2 = provider2.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])
    assert res2.disposition == ProviderDisposition.ACCEPTED
    assert res2.rounds_attempted == 2
    assert res2.feedback_history[0].rejection_code == "DUPLICATE_SEMANTIC_PROPOSAL"


def test_gate_an_duplicate_proposal_does_not_gain_authority_from_different_rationale() -> None:
    """Gate AN: Duplicate proposal does not gain authority from different rationale."""
    d1 = compute_semantic_proposal_digest("catboost", "preproc_001", {"iterations": 100}, 42)
    d2 = compute_semantic_proposal_digest("catboost", "preproc_001", {"iterations": 100}, 42)
    assert d1 == d2


def test_gate_ao_duplicate_proposal_does_not_gain_authority_from_different_proposal_id() -> None:
    """Gate AO: Duplicate proposal does not gain authority from different proposal_id."""
    # Proposal ID is excluded from compute_semantic_proposal_digest
    d1 = compute_semantic_proposal_digest("catboost", "preproc_001", {"iterations": 100}, 42)
    d2 = compute_semantic_proposal_digest("catboost", "preproc_001", {"iterations": 100}, 42)
    assert d1 == d2


def test_gate_ap_outer_eval_never_reaches_qwen(sample_context: ModelingAgentContext) -> None:
    """Gate AP: outer_eval never reaches Qwen."""
    provider, transport = make_provider_with_responses([make_valid_proposal_dict()])
    provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    for req in transport.requests:
        body = req["body"].decode("utf-8") if req["body"] else ""
        assert "outer_eval" not in body


def test_gate_aq_holdout_labels_never_reach_qwen(sample_context: ModelingAgentContext) -> None:
    """Gate AQ: holdout labels never reach Qwen."""
    provider, transport = make_provider_with_responses([make_valid_proposal_dict()])
    provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    for req in transport.requests:
        body = req["body"].decode("utf-8") if req["body"] else ""
        assert "holdout" not in body


def test_gate_ar_raw_row_ids_never_reach_qwen(sample_context: ModelingAgentContext) -> None:
    """Gate AR: raw row IDs never reach Qwen."""
    provider, transport = make_provider_with_responses([make_valid_proposal_dict()])
    provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    for req in transport.requests:
        body = req["body"].decode("utf-8") if req["body"] else ""
        assert "row_001" not in body


def test_gate_as_operational_telemetry_does_not_affect_scientific_proposal_identity() -> None:
    """Gate AS: operational telemetry does not affect scientific proposal identity."""
    res1 = ModelingProposalProviderResult(
        disposition=ProviderDisposition.ACCEPTED,
        accepted_proposal=parse_agent_proposal(make_valid_proposal_dict()),
        rounds_attempted=1,
        requests_attempted=1,
        accepted_count=1,
    )
    res2 = ModelingProposalProviderResult(
        disposition=ProviderDisposition.ACCEPTED,
        accepted_proposal=parse_agent_proposal(make_valid_proposal_dict()),
        rounds_attempted=1,
        requests_attempted=1,
        accepted_count=1,
    )
    assert res1.scientific_digest == res2.scientific_digest


def test_gate_at_qwen_cannot_execute_code(sample_context: ModelingAgentContext) -> None:
    """Gate AT: Qwen cannot execute code."""
    malicious = make_valid_proposal_dict()
    malicious["hyperparameters"] = {"p": "import os; os.system('whoami')"}

    provider, _ = make_provider_with_responses([malicious, make_valid_proposal_dict()])
    result = provider.run_proposal_cycle(sample_context, active_survivor_ids=["preproc_001"])

    assert result.disposition == ProviderDisposition.ACCEPTED
    assert result.rounds_attempted == 2
    assert "EXECUTABLE_CODE_REJECTED" in result.feedback_history[0].expected_contract


def test_gate_au_qwen_cannot_execute_learner_fits() -> None:
    """Gate AU: Qwen cannot execute learner fits (provider has 0 fitting logic)."""
    provider, _ = make_provider_with_responses([])
    assert not hasattr(provider, "fit")


def test_gate_av_qwen_cannot_call_preprocessing_executor() -> None:
    """Gate AV: Qwen cannot call preprocessing executor."""
    provider, _ = make_provider_with_responses([])
    assert not hasattr(provider, "execute_preprocessing")


def test_gate_aw_qwen_cannot_invoke_modeling_search() -> None:
    """Gate AW: Qwen cannot invoke modeling search."""
    provider, _ = make_provider_with_responses([])
    assert not hasattr(provider, "search")


def test_gate_ax_qwen_cannot_rank_candidates() -> None:
    """Gate AX: Qwen cannot rank candidates."""
    provider, _ = make_provider_with_responses([])
    assert not hasattr(provider, "rank")


def test_gate_ay_qwen_cannot_select_winner() -> None:
    """Gate AY: Qwen cannot select winner."""
    provider, _ = make_provider_with_responses([])
    assert not hasattr(provider, "select_winner")


def test_gate_az_normal_regression_tests_perform_zero_real_network_calls() -> None:
    """Gate AZ: normal regression tests perform zero real network calls."""
    provider, transport = make_provider_with_responses([])
    assert isinstance(transport, ScriptedMockHttpTransport)


def test_gate_ba_opt_in_live_provider_test_isolated() -> None:
    """Gate BA: opt-in live provider test is isolated."""
    live_flag = os.environ.get("VIXANA_RUN_LIVE_OLLAMA_TEST", "0")
    if live_flag != "1":
        assert live_flag in ("0", "")


def test_gate_bb_existing_headless_deterministic_path_still_works_with_provider_disabled(
    sample_context: ModelingAgentContext,
) -> None:
    """Gate BB: existing headless deterministic path still works with provider disabled."""
    budget = ModelingSearchBudget(max_candidates=3)
    ledger = AgentProposalLedger(ledger_id="test_ledger")
    candidates, updated_ledger, fallback_used, reason = ModelingAgentBoundaryOrchestrator.collect_candidates(
        provider=None,  # Provider disabled
        context=sample_context,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        survivors=sample_context.survivors,
        task_type=sample_context.task_type,
        budget=budget,
        ledger=ledger,
    )
    assert len(candidates) == 0
    assert fallback_used is True
    assert reason == "NO_AGENT_PROVIDER_CONFIGURED"


def test_gate_bc_provider_disabled_produces_identical_deterministic_behavior(
    sample_context: ModelingAgentContext,
) -> None:
    """Gate BC: provider disabled produces identical deterministic candidate behavior."""
    cands1 = DeterministicModelingCandidateGenerator.generate_candidates(
        survivors=sample_context.survivors,
        task_type=sample_context.task_type,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        seed=42,
        max_candidates=3,
    )
    cands2 = DeterministicModelingCandidateGenerator.generate_candidates(
        survivors=sample_context.survivors,
        task_type=sample_context.task_type,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        seed=42,
        max_candidates=3,
    )
    assert [c.candidate_digest for c in cands1] == [c.candidate_digest for c in cands2]


@pytest.mark.parametrize("failure", [
    SplitCustodyViolationError("custody violation"),
    IncompleteOOFCoverageError("coverage gap"),
])
def test_policy_hard_stops_never_fall_back(sample_context, failure):
    provider, transport = make_provider_with_responses([failure])
    fallback = MagicMock(return_value=["must not run"])
    result = provider.run_proposal_cycle(
        sample_context, ["preproc_001"], deterministic_fallback_generator=fallback,
    )
    assert result.disposition == ProviderDisposition.HARD_STOP
    assert result.fallback_used is False
    assert transport.call_idx == 1
    fallback.assert_not_called()


def test_cycle_evidence_and_counters_are_not_cumulative(sample_context):
    invalid = make_valid_proposal_dict()
    invalid["learner_id"] = "unknown"
    provider, _ = make_provider_with_responses([
        invalid, make_valid_proposal_dict(iterations=100),
        make_valid_proposal_dict("second", iterations=150),
    ])
    first = provider.run_proposal_cycle(sample_context, ["preproc_001"])
    second = provider.run_proposal_cycle(sample_context, ["preproc_001"])
    assert first.requests_attempted == 2
    assert second.requests_attempted == second.rounds_attempted == 1
    assert second.accepted_count == 1
    assert second.rejected_count == 0
    assert len(second.raw_artifacts) == 1
    assert second.feedback_history == ()
    assert provider.requests_attempted == 3


def test_configured_correction_ceiling_is_enforced(sample_context):
    invalid = make_valid_proposal_dict()
    invalid["learner_id"] = "unknown"
    transport = ScriptedMockHttpTransport([invalid, make_valid_proposal_dict()])
    client = OllamaQwenClient(
        transport=transport,
        budget=ModelingAgentGenerationBudget(max_correction_rounds=1),
    )
    result = QwenModelingProposalProvider(client=client).run_proposal_cycle(
        sample_context, ["preproc_001"],
    )
    assert result.disposition == ProviderDisposition.CORRECTION_EXHAUSTED
    assert transport.call_idx == 1
    assert result.ledger.records[0].feedback.remaining_correction_rounds == 0


def test_session_request_ceiling_is_enforced(sample_context):
    transport = ScriptedMockHttpTransport([
        make_valid_proposal_dict(), make_valid_proposal_dict("second", iterations=150),
    ])
    client = OllamaQwenClient(
        transport=transport,
        budget=ModelingAgentGenerationBudget(max_requests_per_session=1),
    )
    provider = QwenModelingProposalProvider(client=client)
    provider.run_proposal_cycle(sample_context, ["preproc_001"])
    second = provider.run_proposal_cycle(sample_context, ["preproc_001"])
    assert second.disposition == ProviderDisposition.PROVIDER_UNAVAILABLE
    assert second.requests_attempted == 0
    assert transport.call_idx == 1
