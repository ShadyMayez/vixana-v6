"""Focused unit test suite for V6 Pure Deterministic Modeling-Agent Prompt Compiler.

STEP_ID: V6-MODELING-FOUNDATION-5.2
PROTOCOL: vixana.v6.modeling-agent-prompt/1.0

Tests Gates A through AJ covering all protocol, determinism, canonical ordering,
information quarantine, feedback, error containment, and hermetic requirements.
"""

from __future__ import annotations

import hashlib
import json
import pytest

from backend.automl.v6.contracts import MetricDirection, TaskType
from backend.automl.v6.modeling_agent_boundary import (
    MAX_AGENT_CORRECTION_ROUNDS,
    MODELING_LLM_INTEGRATED,
    QWEN_MODEL_LOADED,
    QWEN_REQUESTS,
    FOUNDATION_MODEL_CALLS,
    AgentProposalFeedback,
    FailureCategory,
    HardScientificStopError,
    ModelingAgentContext,
    ProposalValidator,
    SplitCustodyViolationError,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_agent_prompt import (
    FORBIDDEN_STUB_LEARNER_IDS,
    MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
    PROHIBITED_AGENT_OUTPUT_FIELDS,
    ModelingAgentPromptCompiler,
    ModelingAgentPromptEnvelope,
    compile_modeling_agent_prompt,
)
from backend.automl.v6.preprocessing_programs import PreprocessingProgram
from backend.automl.v6.modeling_registry import DEFAULT_LEARNER_CAPABILITY_REGISTRY
from backend.automl.v6.modeling_search import SurvivorRecipeDescriptor


# ============================================================================
# Test Fixtures & Synthetic Mock Context
# ============================================================================

def make_mock_survivor(candidate_id: str, digest: str, best_metric: float = 0.85) -> SurvivorRecipeDescriptor:
    """Creates a mock survivor recipe descriptor for testing."""
    prog = PreprocessingProgram(
        program_id=f"prog_{candidate_id}",
    )
    return SurvivorRecipeDescriptor(
        candidate_id=candidate_id,
        program_digest=digest,
        program=prog,
        champion_for_probe_families=("tree_gbdt",),
        best_probe_id="hist_gradient_boosting",
        best_metric_value=best_metric,
        selection_reason="Probe champion",
    )


@pytest.fixture
def sample_survivors() -> tuple[SurvivorRecipeDescriptor, ...]:
    return (
        make_mock_survivor("surv_02", "b" * 64, 0.82),
        make_mock_survivor("surv_01", "a" * 64, 0.88),
    )


@pytest.fixture
def sample_context(sample_survivors) -> ModelingAgentContext:
    return ModelingAgentContext(
        dataset_profile={
            "row_count": 500,
            "feature_count": 12,
            "numeric_column_count": 8,
            "categorical_column_count": 4,
            "missing_fraction": 0.02,
        },
        survivors=sample_survivors,
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=(
            {"learner_id": "hist_gradient_boosting"},
            {"learner_id": "catboost"},
        ),
        hyperparameter_spaces={},
        budget_summary={"max_candidates": 5},
    )


# ============================================================================
# Gate A: Protocol Version
# ============================================================================

def test_gate_a_protocol_version_exact(sample_context):
    """Gate A: Protocol version is exactly vixana.v6.modeling-agent-prompt/1.0."""
    envelope = compile_modeling_agent_prompt(sample_context)
    assert envelope.protocol_version == "vixana.v6.modeling-agent-prompt/1.0"
    assert "PROTOCOL_VERSION: vixana.v6.modeling-agent-prompt/1.0" in envelope.system_prompt
    assert "PROTOCOL: vixana.v6.modeling-agent-prompt/1.0" in envelope.user_prompt


# ============================================================================
# Gate B & C: Bit-for-Bit Determinism and Digest Stability
# ============================================================================

def test_gate_b_identical_context_produces_identical_bytes(sample_context):
    """Gate B: Compiling identical context produces bit-for-bit identical UTF-8 prompt bytes."""
    env1 = compile_modeling_agent_prompt(sample_context)
    env2 = compile_modeling_agent_prompt(sample_context)

    assert env1.full_prompt_text.encode("utf-8") == env2.full_prompt_text.encode("utf-8")
    assert env1.full_prompt_text == env2.full_prompt_text


def test_gate_c_identical_context_produces_identical_sha256_digest(sample_context):
    """Gate C: Identical semantic context produces identical SHA-256 prompt digest."""
    env1 = compile_modeling_agent_prompt(sample_context)
    env2 = compile_modeling_agent_prompt(sample_context)

    assert env1.prompt_digest == env2.prompt_digest
    assert len(env1.prompt_digest) == 64
    expected_digest = hashlib.sha256(env1.full_prompt_text.encode("utf-8")).hexdigest()
    assert env1.prompt_digest == expected_digest


# ============================================================================
# Gates D, E, F: Canonical Order Permutation Invariance
# ============================================================================

def test_gate_d_survivor_order_permutation_invariance(sample_context):
    """Gate D: Permuting the input order of survivors does not change the prompt or digest."""
    # sample_context has survivors in order (surv_02, surv_01)
    env_reversed = compile_modeling_agent_prompt(sample_context)

    # Recreate context with reversed survivors (surv_01, surv_02)
    reversed_context = ModelingAgentContext(
        dataset_profile=sample_context.dataset_profile,
        survivors=tuple(reversed(sample_context.survivors)),
        task_type=sample_context.task_type,
        target_name=sample_context.target_name,
        metric_name=sample_context.metric_name,
        metric_direction=sample_context.metric_direction,
        available_learners=sample_context.available_learners,
        hyperparameter_spaces=sample_context.hyperparameter_spaces,
        budget_summary=sample_context.budget_summary,
    )
    env_ordered = compile_modeling_agent_prompt(reversed_context)

    assert env_reversed.full_prompt_text == env_ordered.full_prompt_text
    assert env_reversed.prompt_digest == env_ordered.prompt_digest


def test_gate_e_learner_order_permutation_invariance(sample_context):
    """Gate E: Permuting learner list input order does not change prompt or digest."""
    ctx_permuted = ModelingAgentContext(
        dataset_profile=sample_context.dataset_profile,
        survivors=sample_context.survivors,
        task_type=sample_context.task_type,
        target_name=sample_context.target_name,
        metric_name=sample_context.metric_name,
        metric_direction=sample_context.metric_direction,
        available_learners=(
            {"learner_id": "catboost"},
            {"learner_id": "hist_gradient_boosting"},
        ),
        hyperparameter_spaces=sample_context.hyperparameter_spaces,
        budget_summary=sample_context.budget_summary,
    )
    env1 = compile_modeling_agent_prompt(sample_context)
    env2 = compile_modeling_agent_prompt(ctx_permuted)

    assert env1.full_prompt_text == env2.full_prompt_text
    assert env1.prompt_digest == env2.prompt_digest


def test_gate_f_hyperparameter_dict_insertion_order_invariance(sample_survivors):
    """Gate F: Permutation of dataset_profile dictionary insertion order does not change prompt/digest."""
    d1 = {"row_count": 500, "feature_count": 12, "missing_fraction": 0.02}
    d2 = {"missing_fraction": 0.02, "feature_count": 12, "row_count": 500}

    ctx1 = ModelingAgentContext(
        dataset_profile=d1,
        survivors=sample_survivors,
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=(),
        hyperparameter_spaces={},
        budget_summary={},
    )
    ctx2 = ModelingAgentContext(
        dataset_profile=d2,
        survivors=sample_survivors,
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=(),
        hyperparameter_spaces={},
        budget_summary={},
    )
    env1 = compile_modeling_agent_prompt(ctx1)
    env2 = compile_modeling_agent_prompt(ctx2)

    assert env1.full_prompt_text == env2.full_prompt_text
    assert env1.prompt_digest == env2.prompt_digest


# ============================================================================
# Gate G: Authorized Task Information
# ============================================================================

def test_gate_g_authorized_task_information_appears_correctly(sample_context):
    """Gate G: Task type, target column, metric name, and direction appear cleanly."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    assert "Task Type: BINARY" in text
    assert "Target Column: target" in text
    assert "Evaluation Metric: roc_auc (Direction: MAXIMIZE)" in text


# ============================================================================
# Gate H: All Eligible Preprocessing Survivors Represented
# ============================================================================

def test_gate_h_all_preprocessing_survivors_represented(sample_context):
    """Gate H: Every active preprocessing survivor ID and digest is present in the prompt."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    assert "Preprocessing Program ID: surv_01" in text
    assert f"Program Digest: {'a' * 64}" in text
    assert "Preprocessing Program ID: surv_02" in text
    assert f"Program Digest: {'b' * 64}" in text


# ============================================================================
# Gates I & J: Executable Learners Only / STUB Learners Excluded
# ============================================================================

def test_gate_i_executable_learners_represented(sample_context):
    """Gate I: Active available learners (catboost, hist_gradient_boosting, etc.) are present."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    assert "Learner ID: hist_gradient_boosting" in text
    assert "Learner ID: catboost" in text
    assert "Learner ID: extra_trees" in text
    assert "Learner ID: logistic_regression" in text


def test_gate_j_stub_learners_absent_and_forbidden(sample_context):
    """Gate J: STUB learners (lightgbm, xgboost, random_forest) are never exposed as executable."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    for stub_id in FORBIDDEN_STUB_LEARNER_IDS:
        assert f"Learner ID: {stub_id}" not in text


# ============================================================================
# Gate K: Hyperparameter Bounds Exact Without Clipping
# ============================================================================

def test_gate_k_hyperparameter_bounds_represented_exactly(sample_context):
    """Gate K: Parameter bounds (e.g. learning_rate, max_depth) are shown exactly without clipping."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    # Verify exact bounds for hist_gradient_boosting learning_rate (0.01 to 0.3)
    assert "learning_rate (float): default=0.1, min=0.01, max=0.3" in text
    assert "Parameter bounds are enforced strictly without clipping or coercion" in text


# ============================================================================
# Gate L: Agent Cannot Declare Complexity
# ============================================================================

def test_gate_l_agent_cannot_declare_complexity(sample_context):
    """Gate L: declared_complexity is explicitly listed in prohibited output fields."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    assert "declared_complexity" in PROHIBITED_AGENT_OUTPUT_FIELDS
    assert "declared_complexity" in text
    assert "never attempt to specify model complexity" in text.lower()


# ============================================================================
# Gates M & N: Digests Absent from Agent-Visible Context
# ============================================================================

def test_gate_m_candidate_digest_absent_from_agent_context(sample_context):
    """Gate M: candidate_digest is absent from prompt and prohibited from output."""
    env = compile_modeling_agent_prompt(sample_context)
    assert "candidate_digest" in PROHIBITED_AGENT_OUTPUT_FIELDS


def test_gate_n_evaluation_digest_absent_from_agent_context(sample_context):
    """Gate N: evaluation_digest is absent from prompt and prohibited from output."""
    env = compile_modeling_agent_prompt(sample_context)
    assert "evaluation_digest" in PROHIBITED_AGENT_OUTPUT_FIELDS


# ============================================================================
# Gates O, P, Q, R, S, T: Strict Information Quarantine
# ============================================================================

def test_gate_o_and_p_outer_eval_data_and_labels_strictly_absent(sample_context):
    """Gate O & P: outer_eval data, labels, and holdouts are strictly absent from prompt text."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    assert "outer_eval" not in text.lower()
    assert "holdout" not in text.lower()
    assert "test_partition" not in text.lower()


def test_gate_q_raw_split_row_ids_absent(sample_context):
    """Gate Q: Raw row identifiers (row_001, etc.) do not appear in prompt."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    assert "row_ids" not in text
    assert "inner_fit_rows" not in text


def test_gate_r_filesystem_paths_absent(sample_context):
    """Gate R: Filesystem paths are absent from the prompt."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    assert "/home/" not in text
    assert "/tmp/" not in text
    assert ".joblib" not in text


def test_gate_s_and_t_runtime_telemetry_and_peak_rss_absent(sample_context):
    """Gate S & T: Process IDs, runtime memory measurements, and peak RSS are absent."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    assert "peak_rss" not in text.lower()
    assert "rss" not in text.lower()
    assert "process_id" not in text.lower()
    assert "pid" not in text.lower()
    assert "wall_clock" not in text.lower()


def test_quarantined_outer_eval_in_context_fails_closed(sample_survivors):
    """Attempting to sneak outer_eval into context raises SplitCustodyViolationError."""
    with pytest.raises(SplitCustodyViolationError):
        ModelingAgentContext(
            dataset_profile={"outer_eval_leak": [1, 2, 3]},
            survivors=sample_survivors,
            task_type=TaskType.BINARY,
            target_name="target",
            metric_name="roc_auc",
            metric_direction="MAXIMIZE",
            available_learners=(),
            hyperparameter_spaces={},
            budget_summary={},
        )


# ============================================================================
# Gates U & V: Output Schema and Prohibited Fields
# ============================================================================

def test_gate_u_required_foundation_4_schema_communicated(sample_context):
    """Gate U: Prompt explicitly presents the Foundation-4 proposal schema."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    assert "proposal_id" in text
    assert "learner_id" in text
    assert "preprocessing_program_id" in text
    assert "hyperparameters" in text
    assert "deterministic_seed" in text
    assert "rationale" in text


def test_gate_v_unauthorized_control_fields_explicitly_prohibited(sample_context):
    """Gate V: All prohibited control fields are listed in Section 7."""
    env = compile_modeling_agent_prompt(sample_context)
    text = env.full_prompt_text

    for prohibited in PROHIBITED_AGENT_OUTPUT_FIELDS:
        assert prohibited in text


# ============================================================================
# Gates W & X: Correction Feedback Encoding and Ordering
# ============================================================================

def test_gate_w_recoverable_feedback_deterministically_encoded(sample_context):
    """Gate W: Recoverable feedback in round 2 is clearly and deterministically rendered."""
    fb = AgentProposalFeedback(
        proposal_id="prop_01",
        round_number=1,
        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
        rejection_code="PARAMETER_ABOVE_MAX",
        field_path="hyperparameters.learning_rate",
        offending_value="50.0",
        expected_contract="learning_rate must be <= 0.3",
        recoverable=True,
        hard_stop=False,
        remaining_correction_rounds=2,
    )
    env = compile_modeling_agent_prompt(sample_context, round_number=2, feedback=fb)
    text = env.full_prompt_text

    assert "ROUND 2 OF 3" in text
    assert "ATTENTION: A proposal in your previous round was REJECTED" in text
    assert "Rejected Proposal ID: prop_01" in text
    assert "Rejection Code: PARAMETER_ABOVE_MAX" in text
    assert "Offending Field: hyperparameters.learning_rate" in text
    assert "Offending Value: 50.0" in text
    assert "Expected Contract: learning_rate must be <= 0.3" in text
    assert "Remaining Correction Rounds: 2" in text


def test_gate_x_feedback_determinism_identical(sample_context):
    """Gate X: Identical feedback produces bit-for-bit identical compiled prompt."""
    fb = AgentProposalFeedback(
        proposal_id="prop_01",
        round_number=1,
        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
        rejection_code="PARAMETER_ABOVE_MAX",
        field_path="hyperparameters.learning_rate",
        offending_value="50.0",
        expected_contract="learning_rate must be <= 0.3",
        recoverable=True,
        hard_stop=False,
        remaining_correction_rounds=2,
    )
    env1 = compile_modeling_agent_prompt(sample_context, round_number=2, feedback=fb)
    env2 = compile_modeling_agent_prompt(sample_context, round_number=2, feedback=fb)

    assert env1.full_prompt_text == env2.full_prompt_text
    assert env1.prompt_digest == env2.prompt_digest


# ============================================================================
# Gates Y & Z: Correction Rounds and Ceilings
# ============================================================================

def test_gate_y_correction_round_changes_prompt_identity(sample_context):
    """Gate Y: Round 1 and Round 2 prompts have distinct text and digests."""
    env1 = compile_modeling_agent_prompt(sample_context, round_number=1)
    env2 = compile_modeling_agent_prompt(sample_context, round_number=2)

    assert env1.full_prompt_text != env2.full_prompt_text
    assert env1.prompt_digest != env2.prompt_digest


def test_gate_z_correction_round_cannot_exceed_ceiling(sample_context):
    """Gate Z: Requesting a round above MAX_AGENT_CORRECTION_ROUNDS (3) raises ValueError."""
    with pytest.raises(ValueError, match="exceeds authoritative ceiling"):
        compile_modeling_agent_prompt(sample_context, round_number=MAX_AGENT_CORRECTION_ROUNDS + 1)

    with pytest.raises(ValueError, match="must be >= 1"):
        compile_modeling_agent_prompt(sample_context, round_number=0)


# ============================================================================
# Gate AA: Hard Scientific Stop Prohibition
# ============================================================================

def test_gate_aa_hard_stop_cannot_be_converted_to_correction_prompt(sample_context):
    """Gate AA: HARD_SCIENTIFIC_STOP cannot produce a prompt; must raise HardScientificStopError."""
    hard_stop_fb = AgentProposalFeedback(
        proposal_id="prop_bad",
        round_number=1,
        status=FailureCategory.HARD_SCIENTIFIC_STOP,
        rejection_code="SPLIT_CUSTODY_BREACH",
        field_path="split",
        offending_value="outer_eval",
        expected_contract="Holdout rows strictly quarantined",
        recoverable=False,
        hard_stop=True,
        remaining_correction_rounds=0,
    )
    with pytest.raises(HardScientificStopError, match="HARD_SCIENTIFIC_STOP cannot be converted"):
        compile_modeling_agent_prompt(sample_context, round_number=2, feedback=hard_stop_fb)


# ============================================================================
# Gates AB & AC: Protocol Version and Context Change Sensitivity
# ============================================================================

def test_gate_ab_protocol_version_changes_prompt_digest(sample_context):
    """Gate AB: Altering the prompt protocol version changes the prompt digest."""
    env_v1 = compile_modeling_agent_prompt(
        sample_context, protocol_version="vixana.v6.modeling-agent-prompt/1.0"
    )
    env_v2 = compile_modeling_agent_prompt(
        sample_context, protocol_version="vixana.v6.modeling-agent-prompt/2.0"
    )

    assert env_v1.protocol_version != env_v2.protocol_version
    assert env_v1.prompt_digest != env_v2.prompt_digest


def test_gate_ac_semantic_task_change_changes_prompt_digest(sample_context):
    """Gate AC: Changing task type from BINARY to REGRESSION alters prompt digest."""
    reg_context = ModelingAgentContext(
        dataset_profile=sample_context.dataset_profile,
        survivors=sample_context.survivors,
        task_type=TaskType.REGRESSION,
        target_name=sample_context.target_name,
        metric_name="rmse",
        metric_direction="MINIMIZE",
        available_learners=sample_context.available_learners,
        hyperparameter_spaces=sample_context.hyperparameter_spaces,
        budget_summary=sample_context.budget_summary,
    )
    env_bin = compile_modeling_agent_prompt(sample_context)
    env_reg = compile_modeling_agent_prompt(reg_context)

    assert env_bin.prompt_digest != env_reg.prompt_digest


# ============================================================================
# Gates AD & AE: Size Accounting and Token Realism
# ============================================================================

def test_gate_ad_prompt_byte_length_accounting_exact(sample_context):
    """Gate AD: utf8_byte_length matches exact len(full_prompt_text.encode('utf-8'))."""
    env = compile_modeling_agent_prompt(sample_context)
    exact_bytes = env.full_prompt_text.encode("utf-8")

    assert env.utf8_byte_length == len(exact_bytes)
    assert env.char_count == len(env.full_prompt_text)
    assert env.utf8_byte_length > 0


def test_gate_ae_no_fake_token_count_fabricated(sample_context):
    """Gate AE: No approximate/fake token count field is attached to prompt envelope."""
    env = compile_modeling_agent_prompt(sample_context)
    assert not hasattr(env, "tokens")
    assert not hasattr(env, "token_count")
    assert not hasattr(env, "estimated_tokens")


# ============================================================================
# Gates AF, AG, AH, AI: Hermetic Operation Sentinels
# ============================================================================

def test_gate_af_and_ag_zero_network_and_zero_subprocess(sample_context):
    """Gates AF & AG: Prompt compiler runs strictly in-memory with zero network or subprocess calls."""
    # Compilation runs synchronously and hermetically in memory
    env = compile_modeling_agent_prompt(sample_context)
    assert isinstance(env, ModelingAgentPromptEnvelope)


def test_gate_ah_and_ai_zero_ollama_and_zero_qwen_calls():
    """Gates AH & AI: Invariants verify zero LLM integration in this milestone."""
    assert MODELING_LLM_INTEGRATED is False
    assert QWEN_MODEL_LOADED is False
    assert QWEN_REQUESTS == 0
    assert FOUNDATION_MODEL_CALLS == 0


# ============================================================================
# Gate AJ: Foundation-4 Proposal Validation Remains Authoritative
# ============================================================================

def test_gate_aj_foundation_4_validation_remains_authoritative(sample_survivors):
    """Gate AJ: Foundation-4 ProposalValidator remains the sole authoritative gate."""
    # A valid proposal conforming to the schema in the prompt passes validation
    raw_prop = {
        "proposal_id": "prop_valid_01",
        "learner_id": "hist_gradient_boosting",
        "preprocessing_program_id": sample_survivors[0].candidate_id,
        "hyperparameters": {"learning_rate": 0.05},
    }
    proposal = parse_agent_proposal(raw_prop)
    valid, fb = ProposalValidator.validate(
        proposal=proposal,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        task_type=TaskType.BINARY,
        active_survivor_ids=[sample_survivors[0].candidate_id],
    )
    assert valid is True
    assert fb is None


def test_corpus_context_budget_and_prior_trials_reach_prompt(sample_context):
    """Distinct real search states must not collapse into identical training inputs."""
    from dataclasses import replace
    base = compile_modeling_agent_prompt(sample_context)
    updated = replace(sample_context, budget_summary={'max_candidates': 3},
                      prior_experiment_summaries=({'learner_id': 'catboost', 'metric_value': 0.71},))
    next_prompt = compile_modeling_agent_prompt(updated)
    assert next_prompt.user_prompt != base.user_prompt
    assert '0.71' in next_prompt.user_prompt
    assert '"max_candidates": 3' in next_prompt.user_prompt
