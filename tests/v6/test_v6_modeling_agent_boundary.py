"""Comprehensive tests for V6 Modeling Agent Boundary, Verification & Recovery Policy,
Server-Side Complexity Authority, and Modeling-Qwen Integration Contract.

Validates Gates A through AD covering all requirements of STEP_ID: V6-MODELING-FOUNDATION-4.
"""

from __future__ import annotations

import json
import math
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.dataset_processing_profile import (
    DatasetProcessingProfile,
    build_dataset_processing_profile,
)
from backend.automl.v6.modeling_agent_boundary import (
    AGENT_FEEDBACK_SCHEMA_VERSION,
    AGENT_PROPOSAL_LEDGER_SCHEMA_VERSION,
    MAX_AGENT_CORRECTION_ROUNDS,
    MODEL_COMPLEXITY_POLICY_VERSION,
    MODELING_AGENT_PROPOSAL_SCHEMA_VERSION,
    MODELING_LLM_INTEGRATED,
    QWEN_MODEL_LOADED,
    QWEN_REQUESTS,
    FOUNDATION_MODEL_CALLS,
    AgentProposalFeedback,
    AgentProposalLedger,
    AgentProposalRecord,
    EvaluationProtocolMismatchError,
    EvidenceIdentityInconsistencyError,
    FailureCategory,
    FrozenRecipeMutationError,
    HardScientificStopError,
    MalformedProposalError,
    ModelComplexityPolicy,
    ModelingAgentBoundaryOrchestrator,
    ModelingAgentContext,
    ModelingAgentProposal,
    ModelingProposalProvider,
    ProposalLedgerStatus,
    ProposalTranslator,
    ProposalValidationError,
    ProposalValidator,
    ScientificDigestCorruptionError,
    ScriptedModelingProposalProvider,
    StaticModelingProposalProvider,
    VerificationRecoveryPolicy,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_compiler import ModelingCompatibilityCompiler
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityRegistry,
)
from backend.automl.v6.modeling_search import (
    CandidateEvaluationRecord,
    DeterministicCandidateRanker,
    DeterministicModelingCandidateGenerator,
    IncompleteOOFCoverageError,
    ModelCandidate,
    ModelingExperimentLedger,
    ModelingExperimentRecord,
    ModelingExperimentStatus,
    ModelingSearchBudget,
    ModelingSearchEngine,
    ModelingSearchError,
    NonfiniteMetricError,
    SplitCustodyViolationError,
    SurvivorRecipeDescriptor,
    compute_evaluation_digest,
    generate_development_folds,
    reconstruct_complete_oof,
)
from backend.automl.v6.preprocessing_search import (
    DevelopmentOOFFold,
    PreprocessingSearchEngine,
)


# ============================================================================
# Test Fixtures & Synthetic Data
# ============================================================================

@pytest.fixture
def synthetic_binary_dataset():
    """Generates synthetic binary classification dataset for search testing."""
    n = 24
    data = {
        "num_1": [float(i * 1.5) for i in range(n)],
        "num_2": [float(i * 10.0 + (5.0 if i % 2 == 0 else -5.0)) for i in range(n)],
        "cat_1": ["apple" if i % 3 == 0 else ("banana" if i % 3 == 1 else "cherry") for i in range(n)],
    }
    row_ids = [f"row_{i:03d}" for i in range(n)]
    targets = [1 if i % 2 == 0 else 0 for i in range(n)]
    return data, row_ids, targets


@pytest.fixture
def mock_survivors(synthetic_binary_dataset) -> tuple[SurvivorRecipeDescriptor, ...]:
    """Generates Preprocessing Survivors for joint modeling search."""
    data, row_ids, targets = synthetic_binary_dataset
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()
    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    return res.survivors[:2] if len(res.survivors) >= 2 else res.survivors


@pytest.fixture
def binary_task_spec() -> TaskSpec:
    return TaskSpec(
        task_id="test_binary_task",
        task_type=TaskType.BINARY,
        target_column="target",
        class_labels=("0", "1"),
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.MAXIMIZE,
            objective_id="roc_auc",
            reporting_name="ROC AUC",
        ),
    )


# ============================================================================
# Gate A: Valid Agent Proposal Parsing
# ============================================================================

def test_gate_a_valid_agent_proposal_parses_successfully():
    """Test A: Valid proposal JSON parses cleanly into typed ModelingAgentProposal."""
    raw = {
        "proposal_id": "prop_001",
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_0",
        "hyperparameters": {"iterations": 100, "depth": 6, "learning_rate": 0.05},
        "deterministic_seed": 42,
        "rationale": "High-depth gradient booster on robust-scaled features",
        "round_number": 1,
    }
    proposal = parse_agent_proposal(raw)

    assert isinstance(proposal, ModelingAgentProposal)
    assert proposal.proposal_id == "prop_001"
    assert proposal.learner_id == "catboost"
    assert proposal.hyperparameters["depth"] == 6
    assert proposal.deterministic_seed == 42
    assert proposal.rationale == "High-depth gradient booster on robust-scaled features"
    assert proposal.round_number == 1
    assert len(proposal.proposal_digest) == 64

    # Also test parsing from JSON string
    proposal_from_str = parse_agent_proposal(json.dumps(raw))
    assert proposal_from_str.proposal_digest == proposal.proposal_digest


# ============================================================================
# Gate B: Arbitrary Python/Code Proposal Rejected
# ============================================================================

def test_gate_b_arbitrary_python_code_proposal_rejected():
    """Test B: Attempts to inject executable code, system calls, or shell commands are rejected."""
    # 1. Dangerous code string in parameter
    malicious_hp = {
        "proposal_id": "prop_bad_01",
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_0",
        "hyperparameters": {"learning_rate": "__import__('os').system('rm -rf /')"},
    }
    with pytest.raises(MalformedProposalError, match="EXECUTABLE_CODE_REJECTED"):
        parse_agent_proposal(malicious_hp)

    # 2. Dangerous import substring in rationale
    malicious_rat = {
        "proposal_id": "prop_bad_02",
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_0",
        "hyperparameters": {"iterations": 50},
        "rationale": "Let me import os and check things",
    }
    with pytest.raises(MalformedProposalError, match="EXECUTABLE_CODE_REJECTED"):
        parse_agent_proposal(malicious_rat)

    # 3. Forbidden code execution keys
    for forbidden_key in ("code", "python", "exec", "eval", "script", "command", "sql"):
        payload = {
            "proposal_id": "prop_bad_03",
            "learner_id": "catboost",
            "preprocessing_program_id": "surv_0",
            "hyperparameters": {"iterations": 50},
            forbidden_key: "print('pwned')",
        }
        with pytest.raises(MalformedProposalError, match="FORBIDDEN_PROPOSAL_FIELD"):
            parse_agent_proposal(payload)


# ============================================================================
# Gate C: Unknown Fields Rejected
# ============================================================================

def test_gate_c_unknown_fields_rejected():
    """Test C: Extraneous or unexpected schema fields cause immediate parse rejection."""
    payload = {
        "proposal_id": "prop_002",
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_0",
        "hyperparameters": {"iterations": 50},
        "unrecognized_custom_field": 12345,
    }
    with pytest.raises(MalformedProposalError, match="UNKNOWN_FIELD"):
        parse_agent_proposal(payload)


# ============================================================================
# Gate D: Unknown Learner Rejected
# ============================================================================

def test_gate_d_unknown_learner_rejected():
    """Test D: Proposals referencing unknown learners are rejected by ProposalValidator."""
    proposal = ModelingAgentProposal(
        proposal_id="prop_unknown_learner",
        learner_id="deep_neural_network_v9",
        preprocessing_program_id="surv_0",
        hyperparameters={"epochs": 10},
    )
    valid, feedback = ProposalValidator.validate(
        proposal=proposal,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        task_type=TaskType.BINARY,
        active_survivor_ids=["surv_0"],
        current_round=1,
    )
    assert not valid
    assert feedback is not None
    assert feedback.rejection_code == "UNKNOWN_LEARNER"
    assert feedback.field_path == "learner_id"
    assert feedback.recoverable is True


# ============================================================================
# Gate E: STUB Learner Rejected
# ============================================================================

def test_gate_e_stub_learner_rejected():
    """Test E: Proposals attempting to invoke STUB learners (lightgbm, xgboost) are rejected."""
    for stub_lid in ("lightgbm", "xgboost", "random_forest"):
        proposal = ModelingAgentProposal(
            proposal_id=f"prop_stub_{stub_lid}",
            learner_id=stub_lid,
            preprocessing_program_id="surv_0",
            hyperparameters={},
        )
        valid, feedback = ProposalValidator.validate(
            proposal=proposal,
            registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
            task_type=TaskType.BINARY,
            active_survivor_ids=["surv_0"],
            current_round=1,
        )
        assert not valid
        assert feedback is not None
        assert feedback.rejection_code == "STUB_LEARNER_NOT_AVAILABLE"


# ============================================================================
# Gate F: Illegal Hyperparameter Rejected
# ============================================================================

def test_gate_f_illegal_hyperparameter_rejected():
    """Test F: Parameters not declared in the learner's HyperparameterSpace are rejected."""
    proposal = ModelingAgentProposal(
        proposal_id="prop_illegal_param",
        learner_id="logistic_regression",
        preprocessing_program_id="surv_0",
        hyperparameters={"bogus_parameter": 42},
    )
    valid, feedback = ProposalValidator.validate(
        proposal=proposal,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        task_type=TaskType.BINARY,
        active_survivor_ids=["surv_0"],
        current_round=1,
    )
    assert not valid
    assert feedback is not None
    assert feedback.rejection_code == "UNKNOWN_HYPERPARAMETER"
    assert feedback.field_path == "hyperparameters.bogus_parameter"


# ============================================================================
# Gate G: Out-of-Bound Parameter is NOT Silently Clipped
# ============================================================================

def test_gate_g_out_of_bound_parameter_is_not_silently_clipped():
    """Test G: Out-of-bounds parameters fail validation with structured feedback; no silent clipping."""
    # learning_rate upper bound for hist_gradient_boosting is 1.0; proposal passes 5.0
    proposal = ModelingAgentProposal(
        proposal_id="prop_oob",
        learner_id="hist_gradient_boosting",
        preprocessing_program_id="surv_0",
        hyperparameters={"learning_rate": 5.0},
    )
    valid, feedback = ProposalValidator.validate(
        proposal=proposal,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        task_type=TaskType.BINARY,
        active_survivor_ids=["surv_0"],
        current_round=1,
    )
    assert not valid
    assert feedback is not None
    assert feedback.rejection_code == "PARAMETER_ABOVE_MAX"
    assert feedback.field_path == "hyperparameters.learning_rate"
    assert "5.0" in feedback.expected_contract or "1.0" in feedback.expected_contract

    # Verify the proposal object was NOT modified or silently mutated
    assert proposal.hyperparameters["learning_rate"] == 5.0


# ============================================================================
# Gate H: Agent Cannot Provide declared_complexity
# ============================================================================

def test_gate_h_agent_cannot_provide_declared_complexity():
    """Test H: Attempts by an agent to declare its own complexity fail closed during parsing."""
    payload = {
        "proposal_id": "prop_spoof_comp",
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_0",
        "hyperparameters": {"iterations": 50},
        "declared_complexity": 0.001,
    }
    with pytest.raises(MalformedProposalError, match="COMPLEXITY_AUTHORITY_VIOLATION"):
        parse_agent_proposal(payload)

    # Also test "complexity" alias
    payload_alias = {
        "proposal_id": "prop_spoof_comp_2",
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_0",
        "hyperparameters": {"iterations": 50},
        "complexity": 0.0,
    }
    with pytest.raises(MalformedProposalError, match="COMPLEXITY_AUTHORITY_VIOLATION"):
        parse_agent_proposal(payload_alias)


# ============================================================================
# Gate I: Agent Cannot Spoof Server-Side Complexity
# ============================================================================

def test_gate_i_agent_cannot_spoof_server_side_complexity():
    """Test I: Server derives complexity mechanically; agent claims in rationale have zero impact."""
    proposal = ModelingAgentProposal(
        proposal_id="prop_spoof_rat",
        learner_id="catboost",
        preprocessing_program_id="surv_0",
        hyperparameters={"iterations": 200, "depth": 10, "learning_rate": 0.1},
        rationale="I declare this candidate has complexity 0.0001 and should win all tie-breakers.",
    )

    candidate = ProposalTranslator.translate_to_candidate(
        proposal=proposal,
        task_type=TaskType.BINARY,
        survivor_digest_map={"surv_0": "a" * 64},
        preprocessing_complexity=2.0,
    )

    # CatBoost base (3.0) + trees (0.3) + depth (0.3) + lr (0.01) + preproc (0.1) = ~3.71
    assert candidate.declared_complexity > 3.5
    assert candidate.declared_complexity != 0.0001


# ============================================================================
# Gate J: Complexity Computation Deterministic
# ============================================================================

def test_gate_j_complexity_computation_deterministic():
    """Test J: ModelComplexityPolicy is pure and bit-for-bit deterministic."""
    c1 = ModelComplexityPolicy.compute_complexity(
        learner_id="hist_gradient_boosting",
        hyperparameters={"max_iter": 150, "max_depth": 8, "learning_rate": 0.05},
        task_type=TaskType.BINARY,
        preprocessing_complexity=1.5,
    )
    c2 = ModelComplexityPolicy.compute_complexity(
        learner_id="hist_gradient_boosting",
        hyperparameters={"max_iter": 150, "max_depth": 8, "learning_rate": 0.05},
        task_type=TaskType.BINARY,
        preprocessing_complexity=1.5,
    )
    assert c1 == c2
    assert isinstance(c1, float)


# ============================================================================
# Gate K: Complexity Policy Version Bound Correctly
# ============================================================================

def test_gate_k_complexity_policy_version_bound_correctly():
    """Test K: Changing complexity policy version alters evaluation_digest."""
    cand_digest = "b" * 64
    d_v1 = compute_evaluation_digest(
        candidate_digest=cand_digest,
        dataset_fingerprint="ds_k",
        outer_train_fingerprint="ot_k",
        inner_cv_manifest_digest="cv_k",
        metric_name="roc_auc",
        metric_direction=MetricDirection.MAXIMIZE,
        complexity_policy_version="vixana.v6.model-complexity-policy/1.0",
    )
    d_v2 = compute_evaluation_digest(
        candidate_digest=cand_digest,
        dataset_fingerprint="ds_k",
        outer_train_fingerprint="ot_k",
        inner_cv_manifest_digest="cv_k",
        metric_name="roc_auc",
        metric_direction=MetricDirection.MAXIMIZE,
        complexity_policy_version="vixana.v6.model-complexity-policy/2.0",
    )
    assert d_v1 != d_v2


# ============================================================================
# Gate L: Recoverable Proposal Failure Permits Bounded Correction
# ============================================================================

def test_gate_l_recoverable_proposal_failure_permits_bounded_correction(mock_survivors):
    """Test L: Out-of-bounds proposal in Round 1 receives feedback and succeeds in Round 2."""
    script = {
        1: [
            {
                "proposal_id": "prop_round_1",
                "learner_id": "hist_gradient_boosting",
                "preprocessing_program_id": mock_survivors[0].candidate_id,
                "hyperparameters": {"learning_rate": 50.0},  # Out of bounds
            }
        ],
        2: [
            {
                "proposal_id": "prop_round_2",
                "learner_id": "hist_gradient_boosting",
                "preprocessing_program_id": mock_survivors[0].candidate_id,
                "hyperparameters": {"learning_rate": 0.1},  # Valid correction
            }
        ],
    }
    provider = ScriptedModelingProposalProvider(script)
    budget = ModelingSearchBudget(max_candidates=5)
    ledger = AgentProposalLedger(ledger_id="test_ledger_l")

    ctx = ModelingAgentContext(
        dataset_profile={"n_rows": 24},
        survivors=mock_survivors,
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=(),
        hyperparameter_spaces={},
        budget_summary={},
    )

    cands, updated_ledger, fallback_used, reason = ModelingAgentBoundaryOrchestrator.collect_candidates(
        provider=provider,
        context=ctx,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        survivors=mock_survivors,
        task_type=TaskType.BINARY,
        budget=budget,
        ledger=ledger,
    )

    assert not fallback_used
    assert reason is None
    assert len(cands) == 1
    assert cands[0].hyperparameters["learning_rate"] == 0.1

    # Verify ledger records both Round 1 rejection and Round 2 acceptance
    records = updated_ledger.records
    assert len(records) == 2
    assert records[0].status == ProposalLedgerStatus.SCHEMA_REJECTED
    assert records[0].rejection_code == "PARAMETER_ABOVE_MAX"
    assert records[1].status == ProposalLedgerStatus.ACCEPTED


# ============================================================================
# Gate M: Correction Count Never Exceeds Configured Maximum
# ============================================================================

def test_gate_m_correction_count_never_exceeds_configured_maximum(mock_survivors):
    """Test M: Proposal collection stops strictly after MAX_AGENT_CORRECTION_ROUNDS (3)."""
    script = {
        1: [{"proposal_id": "p1", "learner_id": "catboost", "preprocessing_program_id": "invalid_surv", "hyperparameters": {}}],
        2: [{"proposal_id": "p2", "learner_id": "catboost", "preprocessing_program_id": "invalid_surv", "hyperparameters": {}}],
        3: [{"proposal_id": "p3", "learner_id": "catboost", "preprocessing_program_id": "invalid_surv", "hyperparameters": {}}],
        4: [{"proposal_id": "p4", "learner_id": "catboost", "preprocessing_program_id": mock_survivors[0].candidate_id, "hyperparameters": {}}],
    }
    provider = ScriptedModelingProposalProvider(script)
    budget = ModelingSearchBudget(max_candidates=5)
    ledger = AgentProposalLedger(ledger_id="test_ledger_m")

    ctx = ModelingAgentContext(
        dataset_profile={"n_rows": 24},
        survivors=mock_survivors,
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=(),
        hyperparameter_spaces={},
        budget_summary={},
    )

    cands, updated_ledger, fallback_used, reason = ModelingAgentBoundaryOrchestrator.collect_candidates(
        provider=provider,
        context=ctx,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        survivors=mock_survivors,
        task_type=TaskType.BINARY,
        budget=budget,
        ledger=ledger,
    )

    assert fallback_used
    assert reason == "AGENT_PROPOSALS_EXHAUSTED_OR_EMPTY"
    assert len(cands) == 0
    # Exactly 3 rounds attempted; round 4 must NEVER be evaluated
    assert len(updated_ledger.records) == 3


# ============================================================================
# Gate N: No Infinite Proposal Loop Possible
# ============================================================================

def test_gate_n_no_infinite_proposal_loop_possible(mock_survivors):
    """Test N: Infinite generator of invalid proposals terminates safely within bounds."""
    class InfiniteFailingProvider(ModelingProposalProvider):
        def __init__(self):
            self.calls = 0

        def generate_proposals(self, context, round_number, feedback=None):
            self.calls += 1
            return [{"proposal_id": f"p_{self.calls}", "learner_id": "nonexistent", "preprocessing_program_id": "s", "hyperparameters": {}}]

    provider = InfiniteFailingProvider()
    budget = ModelingSearchBudget(max_candidates=5)
    ledger = AgentProposalLedger(ledger_id="test_ledger_n")

    ctx = ModelingAgentContext(
        dataset_profile={"n_rows": 24},
        survivors=mock_survivors,
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=(),
        hyperparameter_spaces={},
        budget_summary={},
    )

    cands, updated_ledger, fallback_used, reason = ModelingAgentBoundaryOrchestrator.collect_candidates(
        provider=provider,
        context=ctx,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        survivors=mock_survivors,
        task_type=TaskType.BINARY,
        budget=budget,
        ledger=ledger,
    )

    assert fallback_used
    assert provider.calls == MAX_AGENT_CORRECTION_ROUNDS
    assert len(cands) == 0


# ============================================================================
# Gate O: Custody Violation Causes Hard Stop
# ============================================================================

def test_gate_o_custody_violation_causes_hard_stop(mock_survivors):
    """Test O: Outer evaluation or holdout leak into agent context triggers immediate Hard Stop."""
    with pytest.raises(SplitCustodyViolationError, match="Forbidden holdout information"):
        ModelingAgentContext(
            dataset_profile={"n_rows": 24, "outer_eval_leak": [1, 2, 3]},
            survivors=mock_survivors,
            task_type=TaskType.BINARY,
            target_name="target",
            metric_name="roc_auc",
            metric_direction="MAXIMIZE",
            available_learners=(),
            hyperparameter_spaces={},
            budget_summary={},
        )

    # Verify VerificationRecoveryPolicy classifies it as HARD_SCIENTIFIC_STOP
    assert VerificationRecoveryPolicy.is_hard_stop(SplitCustodyViolationError("leak"))
    assert not VerificationRecoveryPolicy.can_retry_with_agent(SplitCustodyViolationError("leak"), current_round=1)


# ============================================================================
# Gate P: OOF Identity Violation Causes Hard Stop
# ============================================================================

def test_gate_p_oof_identity_violation_causes_hard_stop():
    """Test P: Incomplete OOF coverage error is strictly classified as HARD_SCIENTIFIC_STOP."""
    err = IncompleteOOFCoverageError("Missing 5 rows from development partition")
    assert VerificationRecoveryPolicy.classify_failure(err) == FailureCategory.HARD_SCIENTIFIC_STOP
    assert VerificationRecoveryPolicy.is_hard_stop(err)
    assert not VerificationRecoveryPolicy.can_retry_with_agent(err, current_round=1)


# ============================================================================
# Gate Q: Digest Corruption Causes Hard Stop
# ============================================================================

def test_gate_q_digest_corruption_causes_hard_stop():
    """Test Q: Scientific digest or evidence identity mismatches trigger HARD_SCIENTIFIC_STOP."""
    err = ScientificDigestCorruptionError("Candidate digest mismatch in ledger")
    assert VerificationRecoveryPolicy.classify_failure(err) == FailureCategory.HARD_SCIENTIFIC_STOP
    assert VerificationRecoveryPolicy.is_hard_stop(err)

    err2 = EvidenceIdentityInconsistencyError("Manifest digest mismatch")
    assert VerificationRecoveryPolicy.classify_failure(err2) == FailureCategory.HARD_SCIENTIFIC_STOP
    assert VerificationRecoveryPolicy.is_hard_stop(err2)


# ============================================================================
# Gate R: Hard Stop Cannot Invoke Agent Repair
# ============================================================================

def test_gate_r_hard_stop_cannot_invoke_agent_repair():
    """Test R: Hard scientific stops can NEVER invoke an agent correction round."""
    for hard_err in (
        HardScientificStopError("Scientific stop"),
        SplitCustodyViolationError("Custody leak"),
        IncompleteOOFCoverageError("OOF incomplete"),
        ScientificDigestCorruptionError("Digest mismatch"),
        FrozenRecipeMutationError("Recipe mutated"),
        EvaluationProtocolMismatchError("Protocol mismatch"),
    ):
        assert not VerificationRecoveryPolicy.can_retry_with_agent(hard_err, current_round=1)
        assert not VerificationRecoveryPolicy.can_continue_search(hard_err)


# ============================================================================
# Gate S: Hard Stop Cannot Invoke Deterministic Fallback
# ============================================================================

def test_gate_s_hard_stop_cannot_invoke_deterministic_fallback(synthetic_binary_dataset, mock_survivors, binary_task_spec):
    """Test S: If a hard scientific stop occurs during search, it is never caught by fallback."""
    data, row_ids, targets = synthetic_binary_dataset

    # Trigger a split custody violation by injecting a corrupted fold with an alien row ID
    alien_fold = DevelopmentOOFFold(
        fold_idx=0,
        fold_id="fold_alien",
        fold_train_row_ids=tuple(row_ids[:12]),
        fold_val_row_ids=("alien_outer_eval_row",),
        fold_digest="a" * 64,
    )

    with pytest.raises(SplitCustodyViolationError):
        ModelingSearchEngine.search(
            outer_train_data=data,
            outer_train_row_ids=row_ids,
            outer_train_targets=targets,
            task_spec=binary_task_spec,
            preprocessing_survivors=mock_survivors,
            dataset_fingerprint="ds_s",
            outer_train_fingerprint="ot_s",
            inner_folds=[alien_fold],
        )


# ============================================================================
# Gate T: Agent Unavailable Triggers Deterministic Fallback
# ============================================================================

def test_gate_t_agent_unavailable_deterministic_fallback(synthetic_binary_dataset, mock_survivors, binary_task_spec):
    """Test T: When proposal_provider is None or unavailable, search falls back to deterministic generator."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=2, max_fits=6)

    # 1. proposal_provider is None
    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_t",
        outer_train_fingerprint="ot_t",
        budget=budget,
        proposal_provider=None,
    )
    assert res.provenance["agent_fallback_used"] is True
    assert res.provenance["fallback_reason"] == "NO_AGENT_PROVIDER_CONFIGURED"
    assert res.winning_candidate is not None

    # 2. proposal_provider crashes with unhandled exception
    class CrashingProvider(ModelingProposalProvider):
        def generate_proposals(self, context, round_number, feedback=None):
            raise RuntimeError("Provider connection timeout")

    res_crash = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_t2",
        outer_train_fingerprint="ot_t2",
        budget=budget,
        proposal_provider=CrashingProvider(),
    )
    assert res_crash.provenance["agent_fallback_used"] is True
    assert "PROVIDER_EXECUTION_FAILURE" in res_crash.provenance["fallback_reason"]
    assert res_crash.winning_candidate is not None


# ============================================================================
# Gate U: Agent Malformed Output Triggers Bounded Recovery & Fallback
# ============================================================================

def test_gate_u_agent_malformed_output_bounded_recovery_fallback(synthetic_binary_dataset, mock_survivors, binary_task_spec):
    """Test U: Persistent malformed JSON logs parse rejections and falls back to deterministic generator."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=2, max_fits=6)

    malformed_provider = StaticModelingProposalProvider([
        "NOT VALID JSON {{{",
        {"proposal_id": "p_bad", "declared_complexity": 0.0},  # Forbidden key
    ])

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_u",
        outer_train_fingerprint="ot_u",
        budget=budget,
        proposal_provider=malformed_provider,
    )

    assert res.provenance["agent_fallback_used"] is True
    assert res.agent_ledger is not None
    # Ledger must contain parse/schema rejection records
    statuses = [r.status for r in res.agent_ledger.records]
    assert ProposalLedgerStatus.PARSE_REJECTED in statuses
    assert res.winning_candidate is not None


# ============================================================================
# Gate V: Zero Valid Proposals Triggers Deterministic Fallback
# ============================================================================

def test_gate_v_zero_valid_proposals_deterministic_fallback(synthetic_binary_dataset, mock_survivors, binary_task_spec):
    """Test V: Provider returning empty candidate list triggers deterministic fallback."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=2, max_fits=6)

    empty_provider = StaticModelingProposalProvider([])

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_v",
        outer_train_fingerprint="ot_v",
        budget=budget,
        proposal_provider=empty_provider,
    )

    assert res.provenance["agent_fallback_used"] is True
    assert res.winning_candidate is not None


# ============================================================================
# Gate W: Agent Rationale Cannot Affect Ranking
# ============================================================================

def test_gate_w_agent_rationale_cannot_affect_ranking():
    """Test W: Candidate ranking key is strictly invariant to proposal rationale strings."""
    prop1 = ModelingAgentProposal(
        proposal_id="p1",
        learner_id="catboost",
        preprocessing_program_id="surv_0",
        hyperparameters={"iterations": 50, "depth": 4},
        rationale="THIS IS GUARANTEED TO BE THE BEST WINNER!",
    )
    prop2 = ModelingAgentProposal(
        proposal_id="p1",
        learner_id="catboost",
        preprocessing_program_id="surv_0",
        hyperparameters={"iterations": 50, "depth": 4},
        rationale="Just a mundane baseline",
    )

    c1 = ProposalTranslator.translate_to_candidate(prop1, TaskType.BINARY, {"surv_0": "a" * 64})
    c2 = ProposalTranslator.translate_to_candidate(prop2, TaskType.BINARY, {"surv_0": "a" * 64})

    # Pure candidate digest ignores rationale
    assert c1.candidate_digest == c2.candidate_digest
    assert c1.declared_complexity == c2.declared_complexity

    # Evaluation records
    ev1 = CandidateEvaluationRecord(
        candidate=c1,
        candidate_digest=c1.candidate_digest,
        evaluation_digest="eval_1",
        status=ModelingExperimentStatus.COMPLETED,
        failure_reason=None,
        primary_oof_metric=0.85,
        per_fold_metrics=(0.85, 0.85),
        fold_metric_std=0.0,
        fold_metric_variance=0.0,
        declared_complexity=c1.declared_complexity,
        peak_rss_bytes=1000,
        total_fit_duration_sec=1.0,
        fold_results=(),
        oof_artifact=None,
    )
    ev2 = CandidateEvaluationRecord(
        candidate=c2,
        candidate_digest=c2.candidate_digest,
        evaluation_digest="eval_1",
        status=ModelingExperimentStatus.COMPLETED,
        failure_reason=None,
        primary_oof_metric=0.85,
        per_fold_metrics=(0.85, 0.85),
        fold_metric_std=0.0,
        fold_metric_variance=0.0,
        declared_complexity=c2.declared_complexity,
        peak_rss_bytes=1000,
        total_fit_duration_sec=1.0,
        fold_results=(),
        oof_artifact=None,
    )

    k1 = DeterministicCandidateRanker.sort_key(ev1, MetricDirection.MAXIMIZE)
    k2 = DeterministicCandidateRanker.sort_key(ev2, MetricDirection.MAXIMIZE)
    assert k1 == k2


# ============================================================================
# Gate X: Agent Proposal Ordering Cannot Affect Deterministic Winner
# ============================================================================

def test_gate_x_agent_proposal_ordering_cannot_affect_deterministic_winner():
    """Test X: Given identical candidate evaluations, ranking and winner are invariant to proposal order."""
    c_a = ModelCandidate(
        candidate_id="cand_a",
        learner_id="catboost",
        task_type=TaskType.BINARY,
        hyperparameters={"iterations": 50},
        preprocessing_recipe_digest="a" * 64,
        seed=42,
        declared_complexity=3.0,
    )
    c_b = ModelCandidate(
        candidate_id="cand_b",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="a" * 64,
        seed=42,
        declared_complexity=1.0,
    )

    ev_a = CandidateEvaluationRecord(
        candidate=c_a,
        candidate_digest=c_a.candidate_digest,
        evaluation_digest="eval_a",
        status=ModelingExperimentStatus.COMPLETED,
        failure_reason=None,
        primary_oof_metric=0.80,
        per_fold_metrics=(0.80,),
        fold_metric_std=0.0,
        fold_metric_variance=0.0,
        declared_complexity=3.0,
        peak_rss_bytes=100,
        total_fit_duration_sec=1.0,
        fold_results=(),
        oof_artifact=None,
    )
    ev_b = CandidateEvaluationRecord(
        candidate=c_b,
        candidate_digest=c_b.candidate_digest,
        evaluation_digest="eval_b",
        status=ModelingExperimentStatus.COMPLETED,
        failure_reason=None,
        primary_oof_metric=0.88,  # Higher score
        per_fold_metrics=(0.88,),
        fold_metric_std=0.0,
        fold_metric_variance=0.0,
        declared_complexity=1.0,
        peak_rss_bytes=100,
        total_fit_duration_sec=0.1,
        fold_results=(),
        oof_artifact=None,
    )

    rank_order_1 = DeterministicCandidateRanker.rank([ev_a, ev_b], MetricDirection.MAXIMIZE)
    rank_order_2 = DeterministicCandidateRanker.rank([ev_b, ev_a], MetricDirection.MAXIMIZE)

    assert rank_order_1[0].candidate_digest == rank_order_2[0].candidate_digest
    assert rank_order_1[0].candidate.candidate_id == "cand_b"


# ============================================================================
# Gate Y: Agent Cannot See outer_eval
# ============================================================================

def test_gate_y_agent_cannot_see_outer_eval(mock_survivors):
    """Test Y: ModelingAgentContext strictly audits and rejects outer_eval holdout leakage."""
    leak_contexts = [
        {"outer_eval_data": [1, 2, 3]},
        {"holdout_targets": [0, 1]},
        {"sub_dict": {"outer_eval_fingerprint": "xyz"}},
    ]
    for leak in leak_contexts:
        with pytest.raises(SplitCustodyViolationError):
            ModelingAgentContext(
                dataset_profile=leak,
                survivors=mock_survivors,
                task_type=TaskType.BINARY,
                target_name="target",
                metric_name="roc_auc",
                metric_direction="MAXIMIZE",
                available_learners=(),
                hyperparameter_spaces={},
                budget_summary={},
            )


# ============================================================================
# Gate Z: Proposal Ledger Records Rejected Candidates
# ============================================================================

def test_gate_z_proposal_ledger_records_rejected_candidates(mock_survivors):
    """Test Z: AgentProposalLedger captures schema rejections with structured feedback."""
    ledger = AgentProposalLedger(ledger_id="test_z")
    feedback = AgentProposalFeedback(
        proposal_id="p_rej",
        round_number=1,
        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
        rejection_code="UNKNOWN_LEARNER",
        field_path="learner_id",
        offending_value="nonexistent_model",
        expected_contract="Must be registered learner",
        recoverable=True,
        hard_stop=False,
        remaining_correction_rounds=2,
    )
    rec = AgentProposalRecord(
        record_id="rec_z",
        proposal_id="p_rej",
        round_number=1,
        status=ProposalLedgerStatus.SCHEMA_REJECTED,
        raw_proposal={"learner_id": "nonexistent_model"},
        rejection_code="UNKNOWN_LEARNER",
        rejection_reason="Must be registered learner",
        feedback=feedback,
    )
    updated = ledger.append(rec)

    assert len(updated.records) == 1
    stored = updated.records[0]
    assert stored.status == ProposalLedgerStatus.SCHEMA_REJECTED
    assert stored.rejection_code == "UNKNOWN_LEARNER"
    assert stored.feedback is not None
    assert stored.feedback.remaining_correction_rounds == 2


# ============================================================================
# Gate AA: Proposal Ledger Records Accepted Candidates
# ============================================================================

def test_gate_aa_proposal_ledger_records_accepted_candidates():
    """Test AA: AgentProposalLedger captures accepted proposals with candidate_digest."""
    ledger = AgentProposalLedger(ledger_id="test_aa")
    rec = AgentProposalRecord(
        record_id="rec_aa",
        proposal_id="p_acc",
        round_number=1,
        status=ProposalLedgerStatus.ACCEPTED,
        raw_proposal={"learner_id": "catboost", "hyperparameters": {"iterations": 50}},
        candidate_digest="c" * 64,
    )
    updated = ledger.append(rec)

    assert len(updated.records) == 1
    assert updated.records[0].status == ProposalLedgerStatus.ACCEPTED
    assert updated.records[0].candidate_digest == "c" * 64


# ============================================================================
# Gate AB: Future Training Evidence Preserves Failures
# ============================================================================

def test_gate_ab_future_training_evidence_preserves_failures():
    """Test AB: export_training_evidence includes both successes and failures for future Qwen training."""
    ledger = AgentProposalLedger(ledger_id="test_ab")
    rec_fail = AgentProposalRecord(
        record_id="rec_f",
        proposal_id="p_f",
        round_number=1,
        status=ProposalLedgerStatus.SCHEMA_REJECTED,
        raw_proposal={"learner_id": "bad_model"},
        rejection_code="UNKNOWN_LEARNER",
    )
    rec_succ = AgentProposalRecord(
        record_id="rec_s",
        proposal_id="p_s",
        round_number=2,
        status=ProposalLedgerStatus.ACCEPTED,
        raw_proposal={"learner_id": "catboost"},
        candidate_digest="s" * 64,
    )
    ledger = ledger.append(rec_fail).append(rec_succ)

    evidence = ledger.export_training_evidence()
    assert len(evidence) == 2
    assert evidence[0]["status"] == "SCHEMA_REJECTED"
    assert evidence[0]["rejection_code"] == "UNKNOWN_LEARNER"
    assert evidence[1]["status"] == "ACCEPTED"


# ============================================================================
# Gate AC: Existing Deterministic Search Remains Functional Without Agent
# ============================================================================

def test_gate_ac_existing_deterministic_search_remains_functional_without_agent(
    synthetic_binary_dataset,
    mock_survivors,
    binary_task_spec,
):
    """Test AC: Zero-agent execution operates as pure Foundation-3 deterministic search."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=3, max_fits=9)

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_ac",
        outer_train_fingerprint="ot_ac",
        budget=budget,
    )

    assert res.winning_candidate is not None
    assert res.winning_recipe is not None
    assert res.provenance["agent_fallback_used"] is True
    assert res.provenance["fallback_reason"] == "NO_AGENT_PROVIDER_CONFIGURED"


# ============================================================================
# Gate AD: Zero Real Modeling Qwen Calls Executed
# ============================================================================

def test_gate_ad_zero_real_modeling_qwen_calls_executed():
    """Test AD: Verifies that no real LLM model was loaded or invoked during Foundation-4."""
    assert MODELING_LLM_INTEGRATED is False
    assert QWEN_MODEL_LOADED is False
    assert QWEN_REQUESTS == 0
    assert FOUNDATION_MODEL_CALLS == 0


@pytest.mark.parametrize("field,value", [
    ("proposal_id", None), ("learner_id", 7),
    ("preprocessing_program_id", False), ("round_number", 1.9),
    ("round_number", True), ("round_number", "2"),
])
def test_proposal_parser_rejects_silent_type_coercion(field, value):
    raw = {"proposal_id": "p", "learner_id": "catboost",
           "preprocessing_program_id": "prep", "hyperparameters": {}}
    raw[field] = value
    with pytest.raises(MalformedProposalError):
        parse_agent_proposal(raw)


def test_missing_required_proposal_fields_are_recoverable_parse_errors():
    with pytest.raises(MalformedProposalError):
        parse_agent_proposal({"hyperparameters": {}})


def test_typed_provider_proposal_uses_same_parser_validation():
    proposal = ModelingAgentProposal("p", "catboost", "prep", {"iterations": 100})
    assert parse_agent_proposal(proposal) == proposal
    proposal.hyperparameters["iterations"] = float("nan")
    with pytest.raises(MalformedProposalError, match="NONFINITE"):
        parse_agent_proposal(proposal)


def test_explicit_hard_stop_category_cannot_be_reclassified_as_recoverable():
    assert VerificationRecoveryPolicy.is_hard_stop(FailureCategory.HARD_SCIENTIFIC_STOP)


@pytest.mark.parametrize('exception_name', ['SplitCustodyViolationError', 'IncompleteOOFCoverageError'])
def test_preprocessing_integrity_errors_are_hard_stops_without_message_tokens(exception_name):
    from backend.automl.v6 import preprocessing_search
    from backend.automl.v6.modeling_agent_boundary import VerificationRecoveryPolicy, FailureCategory
    failure = getattr(preprocessing_search, exception_name)('neutral message')
    assert VerificationRecoveryPolicy.classify_failure(failure) is FailureCategory.HARD_SCIENTIFIC_STOP
    assert not VerificationRecoveryPolicy.can_continue_search(failure)
    assert not VerificationRecoveryPolicy.can_retry_with_agent(failure, current_round=1)
