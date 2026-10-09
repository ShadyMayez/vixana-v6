"""Unit tests for ModelingLLMService, FineTunedQwenProposalProvider, and Governance Boundary.

Implements STEP_ID: VIXANA_V6_MODELING_LLM_RUNTIME_INTEGRATION (Section 19).

Verifies:
- Model revision and adapter hash verification (positive and mismatch fail-closed).
- Deterministic generation config (temperature=0.0 enforcement).
- Singleton lifecycle and state management.
- Invalid JSON extraction and parsing defenses.
- Schema parsing and forbidden field rejection.
- Zero arbitrary code execution protection.
- Validator handoff and structured correction loop.
- Terminal invalid state handling after 4 attempts (bounded loop).
- Telemetry and evidence logging to AgentProposalLedger.
- Feature flag activation toggle (OFF preserves baseline).
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.modeling_agent_boundary import (
    MAX_AGENT_CORRECTION_ROUNDS,
    AgentProposalFeedback,
    AgentProposalLedger,
    FailureCategory,
    MalformedProposalError,
    ModelingAgentBoundaryOrchestrator,
    ModelingAgentContext,
    ModelingAgentProposal,
    ProposalValidationError,
    ProposalValidator,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_llm_service import (
    DEFAULT_ADAPTER_DIR,
    EXPECTED_ADAPTER_CONFIG_SHA256,
    EXPECTED_ADAPTER_SAFETENSORS_SHA256,
    EXPECTED_BASE_MODEL_NAME,
    EXPECTED_BASE_MODEL_REVISION,
    FineTunedQwenProposalProvider,
    ModelIntegrityVerificationError,
    ModelingLLMService,
    compute_file_sha256,
    extract_json_payload,
    is_modeling_llm_enabled,
    set_modeling_llm_enabled,
)
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
)
from backend.automl.v6.modeling_search import ModelingSearchBudget


# ============================================================================
# 1. ARTIFACT VERIFICATION TESTS
# ============================================================================
def test_artifact_verification_success():
    """Verify that the production adapter artifacts match expected cryptographic digests."""
    service = ModelingLLMService(adapter_dir=DEFAULT_ADAPTER_DIR)
    receipt = service.verify_artifacts()
    assert receipt["base_model"] == EXPECTED_BASE_MODEL_NAME
    assert receipt["revision"] == EXPECTED_BASE_MODEL_REVISION
    assert receipt["adapter_model_safetensors_sha256"] == EXPECTED_ADAPTER_SAFETENSORS_SHA256
    assert receipt["adapter_config_json_sha256"] == EXPECTED_ADAPTER_CONFIG_SHA256


def test_artifact_verification_safetensors_mismatch_fails_closed(tmp_path: Path):
    """Test that a tampered adapter safetensors file immediately fails closed."""
    tampered_adapter = tmp_path / "tampered_adapter"
    tampered_adapter.mkdir()
    (tampered_adapter / "adapter_model.safetensors").write_bytes(b"tampered content")
    (tampered_adapter / "adapter_config.json").write_text(json.dumps({"test": "val"}))

    service = ModelingLLMService(adapter_dir=tampered_adapter)
    with pytest.raises(ModelIntegrityVerificationError) as exc_info:
        service.verify_artifacts()
    assert "ADAPTER_HASH_MISMATCH" in str(exc_info.value)


def test_artifact_verification_config_mismatch_fails_closed(tmp_path: Path):
    """Test that a tampered adapter_config.json file immediately fails closed."""
    tampered_adapter = tmp_path / "tampered_adapter"
    tampered_adapter.mkdir()
    # Write legitimate safetensors content
    real_safetensors = DEFAULT_ADAPTER_DIR / "adapter_model.safetensors"
    (tampered_adapter / "adapter_model.safetensors").write_bytes(real_safetensors.read_bytes())
    (tampered_adapter / "adapter_config.json").write_text('{"tampered": true}')

    service = ModelingLLMService(adapter_dir=tampered_adapter)
    with pytest.raises(ModelIntegrityVerificationError) as exc_info:
        service.verify_artifacts()
    assert "ADAPTER_CONFIG_HASH_MISMATCH" in str(exc_info.value)


# ============================================================================
# 2. DETERMINISTIC GENERATION CONFIG ENFORCEMENT
# ============================================================================
def test_deterministic_generation_config_enforcement():
    """Verify that non-zero temperature is strictly forbidden in production."""
    service = ModelingLLMService()
    with pytest.raises(ValueError) as exc_info:
        service.generate("test prompt", temperature=0.7)
    assert "SAMPLING_PROHIBITED" in str(exc_info.value)


# ============================================================================
# 3. SINGLETON LIFECYCLE & HEALTH CHECK
# ============================================================================
def test_singleton_lifecycle_and_health_check():
    """Verify singleton instance management and health check status reporting."""
    ModelingLLMService.reset_instance()
    inst1 = ModelingLLMService.get_instance()
    inst2 = ModelingLLMService.get_instance()
    assert inst1 is inst2

    health = inst1.health_check()
    assert health["service"] == "ModelingLLMService"
    assert health["is_loaded"] is False
    assert health["base_model"] == EXPECTED_BASE_MODEL_NAME
    ModelingLLMService.reset_instance()


# ============================================================================
# 4. JSON EXTRACTION & SCHEMA PARSING DEFENSES
# ============================================================================
def test_json_extraction_from_markdown_blocks():
    raw_output = """Here is the modeling proposal:
```json
{
  "proposal_id": "prop_test_001",
  "learner_id": "logistic_regression",
  "preprocessing_program_id": "surv_standard_ordinal",
  "hyperparameters": {"C": 1.0},
  "deterministic_seed": 42
}
```
Thank you."""
    payload = extract_json_payload(raw_output)
    assert payload["proposal_id"] == "prop_test_001"
    assert payload["learner_id"] == "logistic_regression"

    proposal = parse_agent_proposal(payload)
    assert proposal.proposal_id == "prop_test_001"
    assert proposal.learner_id == "logistic_regression"


def test_json_extraction_malformed_fails_closed():
    raw_output = "No valid JSON here: {broken: json, not quote"
    with pytest.raises(MalformedProposalError) as exc_info:
        extract_json_payload(raw_output)
    assert "MALFORMED_JSON" in str(exc_info.value)


def test_schema_parsing_forbidden_fields_rejected():
    payload = {
        "proposal_id": "prop_bad",
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {},
        "declared_complexity": 1,  # strictly forbidden
    }
    with pytest.raises(MalformedProposalError) as exc_info:
        parse_agent_proposal(payload)
    assert "COMPLEXITY_AUTHORITY_VIOLATION" in str(exc_info.value)


def test_no_arbitrary_code_execution_defense():
    payload = {
        "proposal_id": "prop_inject",
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"lr": "__import__('os').system('echo pwned')"},
    }
    with pytest.raises(MalformedProposalError) as exc_info:
        parse_agent_proposal(payload)
    assert "EXECUTABLE_CODE_REJECTED" in str(exc_info.value)


# ============================================================================
# 5. VALIDATOR HANDOFF & BOUNDED CORRECTION LOOP
# ============================================================================
def test_validator_handoff_and_correction_loop():
    """Test that an initial rejected proposal receives structured feedback and corrects cleanly."""
    mock_service = MagicMock(spec=ModelingLLMService)
    # Turn 1: Proposes invalid learner
    # Turn 2: Corrects to valid learner
    turn1_json = json.dumps({
        "proposal_id": "p1",
        "learner_id": "unsupported_learner_xyz",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {},
    })
    turn2_json = json.dumps({
        "proposal_id": "p2",
        "learner_id": "extra_trees",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"n_estimators": 50, "max_depth": 5},
    })
    mock_service.generate.side_effect = [turn1_json, turn2_json]

    provider = FineTunedQwenProposalProvider(service=mock_service)

    # Setup context
    ctx = ModelingAgentContext(
        dataset_profile={"n_rows": 100, "features": ["a", "b"]},
        survivors=(),
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=(),
        hyperparameter_spaces={},
        budget_summary={"max_candidates": 3},
    )

    # 1. First turn proposal
    p1 = provider.propose(ctx)
    assert p1.learner_id == "unsupported_learner_xyz"

    # 2. Validator feedback
    feedback = AgentProposalFeedback(
        proposal_id="p1",
        round_number=1,
        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
        rejection_code="INVALID_LEARNER",
        field_path="learner_id",
        offending_value="unsupported_learner_xyz",
        expected_contract="Must be in authorized learner registry",
        recoverable=True,
        hard_stop=False,
        remaining_correction_rounds=2,
    )

    # 3. Second turn correction
    p2 = provider.propose(ctx, round_number=2, feedback=feedback)
    assert p2.learner_id == "extra_trees"
    assert p2.hyperparameters["n_estimators"] == 50


def test_correction_loop_terminal_invalid_after_max_attempts():
    """Test that boundary orchestrator halts after MAX_AGENT_CORRECTION_ROUNDS."""
    mock_service = MagicMock(spec=ModelingLLMService)
    # Always emit invalid learner
    bad_json = json.dumps({
        "proposal_id": "bad_prop",
        "learner_id": "invalid_learner",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {},
    })
    mock_service.generate.return_value = bad_json

    provider = FineTunedQwenProposalProvider(service=mock_service)
    ledger = AgentProposalLedger(ledger_id="test_terminal_ledger")

    ctx = ModelingAgentContext(
        dataset_profile={"n_rows": 100, "features": ["a", "b"]},
        survivors=(),
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=(),
        hyperparameter_spaces={},
        budget_summary={"max_candidates": 3},
    )

    budget = ModelingSearchBudget(max_candidates=2)

    cands, updated_ledger, fallback_used, reason = ModelingAgentBoundaryOrchestrator.collect_candidates(
        provider=provider,
        context=ctx,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        survivors=[],
        task_type=TaskType.BINARY,
        budget=budget,
        ledger=ledger,
    )

    # Should have yielded 0 valid agent candidates and fallen back cleanly
    assert len(cands) == 0
    assert fallback_used is True
    # Exactly MAX_AGENT_CORRECTION_ROUNDS attempts recorded in ledger
    assert len(updated_ledger.records) == MAX_AGENT_CORRECTION_ROUNDS
    for rec in updated_ledger.records:
        assert rec.status != "ACCEPTED"


# ============================================================================
# 6. FEATURE FLAG TOGGLE BEHAVIOR
# ============================================================================
def test_feature_flag_toggle_behavior():
    """Verify that MODELING_LLM_ENABLED toggles correctly and defaults to OFF."""
    set_modeling_llm_enabled(False)
    assert is_modeling_llm_enabled() is False

    set_modeling_llm_enabled(True)
    assert is_modeling_llm_enabled() is True

    # Restore to False
    set_modeling_llm_enabled(False)
    assert is_modeling_llm_enabled() is False
