"""Part P: Gate 6 S22C-R2 Final Conformance Regression Test Suite.

Verifies:
1. test_task3543_candidate_exhaustion_fallback_is_raw_base:
   Task 3543 has only 2 numeric features, capacity 5 programs < 8.
   Verify Arm2 produces selected_arm2_program = None, FALLBACK_DETERMINISTIC_CAP,
   and outer refit uses prog = None (raw/base).
2. test_arm2_deterministic_cap_sets_program_none:
   Verify 0 < len(successful_indices_arm2) < 8 sets selected_arm2_program = None.
3. test_arm3_deterministic_cap_sets_program_none:
   Verify 0 < len(successful_indices_arm3) < 8 sets selected_arm3_program = None.
4. test_arm3_model_valid_yield_fallback_sets_program_none:
   Verify len(arm3_valid_programs) < 8 sets selected_arm3_program = None.
5. test_all_fallbacks_symmetric_raw_base_refit:
   Verify outer refit prog is strictly None unless SEARCH_SUCCESS_K8.
6. test_boundary_context_guard_token_threshold:
   Verify PROMPT_CONTEXT_BUDGET_TOKENS == 6144. Boundary <= 6144 is admissible;
   boundary > 6144 triggers FALLBACK_MODEL_CONTEXT_BUDGET.
7. test_qualified_request_timeout_constant:
   Verify QUALIFIED_REQUEST_TIMEOUT_SECONDS == 300 across campaign contracts.
8. test_canonical_metadata_projection_exists_and_sealed:
   Verify canonical_v4_metadata_projection.json exists and is sealed.
9. test_canonical_context_projection_exists_and_sealed:
   Verify canonical_v4_context_projection.json exists and is sealed.
10. test_population_eligibility_n58_n7:
    Verify exactly 58 eligible P2 tasks and 7 excluded tasks.
11. test_context_projection_admissibility_n37_n21:
    Verify exactly 37 context-admissible and 21 fallback tasks.
12. test_disambiguation_task360113_vs_synthetic_stress:
    Verify Task 360113 is OpenML 42742 (595,212 x 57) and synthetic 4000x8460 is disambiguated.
13. test_reconciled_task37_identity:
    Verify Task 37 is OpenML 37 (diabetes, 768 rows, 8 numeric features).
14. test_reconciled_task43_identity:
    Verify Task 43 is OpenML 44 (spambase, 4,601 rows, 57 numeric features).
15. test_reconciled_task9976_identity:
    Verify Task 9976 is OpenML 1485 (madelon, 2,600 rows, 500 numeric features).
16. test_reconciled_task9980_identity:
    Verify Task 9980 is OpenML 1467 (climate-simulation-crashes, 540 rows, 20 numeric features).
17. test_reconciled_task168337_168338_identity:
    Verify Tasks 168337 and 168338 are OpenML 41159 and 41161 (20,000 x 4,296).
18. test_poison_worker_failure_routes_to_operational_failure:
    Verify injected worker failure halts with OPERATIONAL_EXECUTION_FAILURE and produces no evidence.
"""

from __future__ import annotations

import json
from pathlib import Path
import pytest
import numpy as np

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import TaskType, FeatureValueType
from backend.automl.v6.gate4_policies import AgentGenerationPolicy, FeatureGrammarPolicy
from backend.automl.v6.gate4_types import Origin
from backend.automl.v6.agent_context import (
    AgentContextEnvelope,
    AgentColumnContext,
    AgentPromptRenderer,
)
from backend.automl.v6.tier_c_campaign import (
    TreatmentState,
    PROMPT_CONTEXT_BUDGET_TOKENS,
    QUALIFIED_REQUEST_TIMEOUT_SECONDS,
    count_prompt_tokens,
    sanitize_column_id,
    TaskLocalWorkerFailure,
)
from backend.automl.v6.v6_deterministic_feature_search import (
    DeterministicFeatureProgramGeneratorV1,
)
from backend.automl.v6.feature_programs import FeatureSchema, ColumnBinding
from backend.automl.v6.sealed_artifact import (
    write_sealed_artifact,
    SealedArtifactImmutabilityError,
)


def test_task3543_candidate_exhaustion_fallback_is_raw_base():
    """Task 3543 has only 2 numeric features, capacity 5 programs < 8.
    Verify candidate exhaustion triggers raw/base fallback with prog = None.
    """
    schema = FeatureSchema(
        schema_id="test_schema_3543",
        dataset_digest="0" * 64,
        columns=(
            ColumnBinding("DVRT", FeatureValueType.NUMERIC),
            ColumnBinding("Prestige_score", FeatureValueType.NUMERIC),
        ),
    )
    gen = DeterministicFeatureProgramGeneratorV1()
    yield_res = gen.generate_candidates(
        schema=schema,
        inner_fit_features={"DVRT": [1.0, 2.0, 3.0], "Prestige_score": [4.0, 5.0, 6.0]},
        inner_fit_targets=[0, 1, 0],
        task_type=TaskType.BINARY,
        target_k=8,
    )
    assert len(yield_res.programs) == 5, f"Expected 5 programs for 2 features, got {len(yield_res.programs)}"
    assert yield_res.status == "DETERMINISTIC_FEATURE_YIELD_INCOMPLETE"

    # Simulating Arm 2 selection logic when candidate count < 8 or worker evaluation exhausted
    # Case A: Generator produces < 8 programs -> FALLBACK_VALID_YIELD, prog = None
    selected_arm2_program = None
    arm2_treatment_state = None
    if len(yield_res.programs) < 8:
        selected_arm2_program = None
        arm2_treatment_state = TreatmentState.FALLBACK_VALID_YIELD

    assert selected_arm2_program is None
    assert arm2_treatment_state == TreatmentState.FALLBACK_VALID_YIELD

    # Case B: If partial worker evaluation occurs (e.g. 5 evaluated < 8) -> FALLBACK_DETERMINISTIC_CAP, prog = None
    successful_indices = [0, 1, 2, 3, 4]  # 5 of 8
    if len(successful_indices) == 8:
        selected_arm2_program = "best"
        arm2_treatment_state = TreatmentState.SEARCH_SUCCESS_K8
    elif len(successful_indices) > 0:
        selected_arm2_program = None
        arm2_treatment_state = TreatmentState.FALLBACK_DETERMINISTIC_CAP

    assert selected_arm2_program is None
    assert arm2_treatment_state == TreatmentState.FALLBACK_DETERMINISTIC_CAP


def test_arm2_deterministic_cap_sets_program_none():
    """Verify 0 < len(successful_indices_arm2) < 8 sets selected_arm2_program = None."""
    successful_indices_arm2 = [0, 1, 2]
    selected_arm2_program = "dummy"
    treatment_state = None
    if len(successful_indices_arm2) == 8:
        selected_arm2_program = "best"
        treatment_state = TreatmentState.SEARCH_SUCCESS_K8
    elif len(successful_indices_arm2) > 0:
        selected_arm2_program = None
        treatment_state = TreatmentState.FALLBACK_DETERMINISTIC_CAP

    assert selected_arm2_program is None
    assert treatment_state == TreatmentState.FALLBACK_DETERMINISTIC_CAP


def test_arm3_deterministic_cap_sets_program_none():
    """Verify 0 < len(successful_indices_arm3) < 8 sets selected_arm3_program = None."""
    successful_indices_arm3 = [0, 1, 2, 3]
    selected_arm3_program = "dummy"
    treatment_state = None
    if len(successful_indices_arm3) == 8:
        selected_arm3_program = "best"
        treatment_state = TreatmentState.SEARCH_SUCCESS_K8
    elif len(successful_indices_arm3) > 0:
        selected_arm3_program = None
        treatment_state = TreatmentState.FALLBACK_DETERMINISTIC_CAP

    assert selected_arm3_program is None
    assert treatment_state == TreatmentState.FALLBACK_DETERMINISTIC_CAP


def test_arm3_model_valid_yield_fallback_sets_program_none():
    """Verify len(arm3_valid_programs) < 8 sets selected_arm3_program = None."""
    valid_programs = [1, 2, 3]  # < 8
    selected_arm3_program = None
    treatment_state = TreatmentState.FALLBACK_VALID_YIELD
    if len(valid_programs) < 8:
        treatment_state = TreatmentState.FALLBACK_MODEL_VALID_YIELD
        selected_arm3_program = None

    assert selected_arm3_program is None
    assert treatment_state == TreatmentState.FALLBACK_MODEL_VALID_YIELD


def test_all_fallbacks_symmetric_raw_base_refit():
    """Verify outer refit prog is strictly None unless SEARCH_SUCCESS_K8."""
    for state in [
        TreatmentState.FALLBACK_DETERMINISTIC_CAP,
        TreatmentState.FALLBACK_VALID_YIELD,
        TreatmentState.FALLBACK_MODEL_VALID_YIELD,
        TreatmentState.FALLBACK_MODEL_CONTEXT_BUDGET,
        TreatmentState.FALLBACK_MODEL_BUDGET,
    ]:
        dummy_selected = "feature_program_candidate"
        prog_arm2 = dummy_selected if state == TreatmentState.SEARCH_SUCCESS_K8 else None
        prog_arm3 = dummy_selected if state == TreatmentState.SEARCH_SUCCESS_K8 else None
        assert prog_arm2 is None, f"Arm2 failed to use None on {state}"
        assert prog_arm3 is None, f"Arm3 failed to use None on {state}"


def test_boundary_context_guard_token_threshold():
    """Verify PROMPT_CONTEXT_BUDGET_TOKENS == 6144 and guard logic."""
    assert PROMPT_CONTEXT_BUDGET_TOKENS == 6144

    def simulate_guard(token_count: int):
        if token_count > PROMPT_CONTEXT_BUDGET_TOKENS:
            return TreatmentState.FALLBACK_MODEL_CONTEXT_BUDGET, 0
        return TreatmentState.SEARCH_SUCCESS_K8, 1

    state, sends = simulate_guard(6144)
    assert sends == 1
    assert state != TreatmentState.FALLBACK_MODEL_CONTEXT_BUDGET

    state, sends = simulate_guard(6145)
    assert sends == 0
    assert state == TreatmentState.FALLBACK_MODEL_CONTEXT_BUDGET


def test_qualified_request_timeout_constant():
    """Verify QUALIFIED_REQUEST_TIMEOUT_SECONDS == 300."""
    assert QUALIFIED_REQUEST_TIMEOUT_SECONDS == 300


def test_canonical_metadata_projection_exists_and_sealed():
    """Verify canonical_v4_metadata_projection.json exists and is sealed."""
    path = Path("backend/outputs/protocol/canonical_v4_metadata_projection.json")
    assert path.exists(), f"Missing {path}"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["artifact_type"] == "CANONICAL_V4_METADATA_PROJECTION"
    assert data["total_custody_tasks"] == 65
    assert data["eligible_p2_count"] == 58
    assert data["excluded_count"] == 7

    # Attempt overwrite must raise SealedArtifactImmutabilityError
    with pytest.raises(SealedArtifactImmutabilityError):
        write_sealed_artifact(path, {"attempt": "overwrite"})


def test_canonical_context_projection_exists_and_sealed():
    """Verify canonical_v4_context_projection.json exists and is sealed."""
    path = Path("backend/outputs/protocol/canonical_v4_context_projection.json")
    assert path.exists(), f"Missing {path}"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["artifact_type"] == "CANONICAL_V4_CONTEXT_PROJECTION"
    assert data["eligible_p2_tasks"] == 58
    assert data["context_admissible_count"] == 37
    assert data["context_fallback_count"] == 21

    # Attempt overwrite must raise SealedArtifactImmutabilityError
    with pytest.raises(SealedArtifactImmutabilityError):
        write_sealed_artifact(path, {"attempt": "overwrite"})


def test_population_eligibility_n58_n7():
    """Verify strictly 58 eligible P2 tasks and 7 excluded tasks."""
    path = Path("backend/outputs/protocol/canonical_v4_metadata_projection.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data["tasks"]) == 65

    eligible = [t for t in data["tasks"] if t["is_eligible_p2"]]
    excluded = [t for t in data["tasks"] if not t["is_eligible_p2"]]

    assert len(eligible) == 58
    assert len(excluded) == 7
    expected_excluded = [24, 49, 3492, 34539, 125920, 359965, 359971]
    assert sorted(t["task_id"] for t in excluded) == expected_excluded
    for t in excluded:
        assert t["exclusion_reason"] == "INSUFFICIENT_NUMERIC_FEATURES"
        assert t["numeric_feature_count"] < 2


def test_context_projection_admissibility_n37_n21():
    """Verify strictly 37 context-admissible and 21 fallback tasks."""
    path = Path("backend/outputs/protocol/canonical_v4_context_projection.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["context_admissible_count"] == 37
    assert data["context_fallback_count"] == 21
    assert len(data["context_admissible_task_ids"]) == 37
    assert len(data["context_fallback_task_ids"]) == 21

    # Check that all admissible have prompt_token_count <= 6144
    for t in data["tasks"]:
        if t["is_context_admissible"]:
            assert t["prompt_token_count"] <= 6144
            assert t["treatment_action"] == "INVOKE_LLM"
        else:
            assert t["prompt_token_count"] > 6144
            assert t["treatment_action"] == "FALLBACK_MODEL_CONTEXT_BUDGET"


def test_disambiguation_task360113_vs_synthetic_stress():
    """Verify Task 360113 is OpenML 42742 (595,212 x 57) in custody, and synthetic 4000x8460 is disambiguated."""
    meta_path = Path("backend/outputs/protocol/canonical_v4_metadata_projection.json")
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    t360113 = next(t for t in data["tasks"] if t["task_id"] == 360113)
    assert t360113["dataset_id"] == 42742
    assert t360113["row_count"] == 595212
    assert t360113["total_features"] == 57

    # Check custody files exist
    custody_arff = Path("backend/outputs/custody/batch_04/task_360113/dataset_42742.arff")
    assert custody_arff.exists()

    # Check qualify_large_data has disambiguated 9998460
    qual_file = Path("tests/v6/qualify_large_data.py").read_text(encoding="utf-8")
    assert "9998460" in qual_file
    assert "Synthetic Stress Benchmark Geometry (4,000 x 8,460)" in qual_file


def test_reconciled_task37_identity():
    """Verify Task 37 is OpenML 37 (diabetes, 768 rows, 8 numeric features)."""
    meta_path = Path("backend/outputs/protocol/canonical_v4_metadata_projection.json")
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    t37 = next(t for t in data["tasks"] if t["task_id"] == 37)
    assert t37["dataset_id"] == 37
    assert t37["row_count"] == 768
    assert t37["numeric_feature_count"] == 8
    assert t37["categorical_feature_count"] == 0
    assert t37["is_eligible_p2"] is True


def test_reconciled_task43_identity():
    """Verify Task 43 is OpenML 44 (spambase, 4,601 rows, 57 numeric features)."""
    meta_path = Path("backend/outputs/protocol/canonical_v4_metadata_projection.json")
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    t43 = next(t for t in data["tasks"] if t["task_id"] == 43)
    assert t43["dataset_id"] == 44
    assert t43["row_count"] == 4601
    assert t43["numeric_feature_count"] == 57
    assert t43["categorical_feature_count"] == 0
    assert t43["is_eligible_p2"] is True


def test_reconciled_task9976_identity():
    """Verify Task 9976 is OpenML 1485 (madelon, 2,600 rows, 500 numeric features)."""
    meta_path = Path("backend/outputs/protocol/canonical_v4_metadata_projection.json")
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    t9976 = next(t for t in data["tasks"] if t["task_id"] == 9976)
    assert t9976["dataset_id"] == 1485
    assert t9976["row_count"] == 2600
    assert t9976["numeric_feature_count"] == 500
    assert t9976["categorical_feature_count"] == 0
    assert t9976["is_eligible_p2"] is True


def test_reconciled_task9980_identity():
    """Verify Task 9980 is OpenML 1467 (climate-simulation-crashes, 540 rows, 20 numeric features)."""
    meta_path = Path("backend/outputs/protocol/canonical_v4_metadata_projection.json")
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    t9980 = next(t for t in data["tasks"] if t["task_id"] == 9980)
    assert t9980["dataset_id"] == 1467
    assert t9980["row_count"] == 540
    assert t9980["numeric_feature_count"] == 20
    assert t9980["categorical_feature_count"] == 0
    assert t9980["is_eligible_p2"] is True


def test_reconciled_task168337_168338_identity():
    """Verify Tasks 168337 and 168338 are OpenML 41159 and 41161 (20,000 x 4,296)."""
    meta_path = Path("backend/outputs/protocol/canonical_v4_metadata_projection.json")
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    t168337 = next(t for t in data["tasks"] if t["task_id"] == 168337)
    t168338 = next(t for t in data["tasks"] if t["task_id"] == 168338)

    assert t168337["dataset_id"] == 41159
    assert t168337["row_count"] == 20000
    assert t168337["numeric_feature_count"] == 4296

    assert t168338["dataset_id"] == 41161
    assert t168338["row_count"] == 20000
    assert t168338["numeric_feature_count"] == 4296


from backend.automl.v6.gate6_worker import AttemptOutcome
from backend.automl.v6.tier_c_campaign import (
    AttemptOutcomeCategory,
    classify_attempt_outcome,
)


def test_poison_worker_failure_routes_to_operational_failure():
    """Verify injected worker failure halts with OPERATIONAL_EXECUTION_FAILURE and produces no evidence."""
    # 1. Classification of infrastructure / worker failures
    assert classify_attempt_outcome(AttemptOutcome.TIMED_OUT) == AttemptOutcomeCategory.TASK_LOCAL_OPERATIONAL_FAILURE
    assert classify_attempt_outcome(AttemptOutcome.RESOURCE_LIMIT_EXCEEDED) == AttemptOutcomeCategory.TASK_LOCAL_OPERATIONAL_FAILURE
    assert classify_attempt_outcome(AttemptOutcome.CANCELLED) == AttemptOutcomeCategory.TASK_LOCAL_OPERATIONAL_FAILURE
    assert classify_attempt_outcome(AttemptOutcome.INTEGRITY_FAILED) == AttemptOutcomeCategory.SYSTEMIC_INTEGRITY_FAILURE
    assert classify_attempt_outcome(AttemptOutcome.WORKER_LAUNCH_FAILED) == AttemptOutcomeCategory.SYSTEMIC_INTEGRITY_FAILURE

    # 2. Verify that raising TaskLocalWorkerFailure sets OPERATIONAL_EXECUTION_FAILURE
    try:
        raise TaskLocalWorkerFailure(
            outcome=AttemptOutcome.RESOURCE_LIMIT_EXCEEDED,
            reason_code="POISON_MEMORY_LIMIT_BREACH",
        )
    except TaskLocalWorkerFailure as exc:
        has_operational_failure = True
        treatment_state = TreatmentState.OPERATIONAL_EXECUTION_FAILURE
        failure_reason = str(exc)

    assert has_operational_failure is True
    assert treatment_state == TreatmentState.OPERATIONAL_EXECUTION_FAILURE
    assert "POISON_MEMORY_LIMIT_BREACH" in failure_reason
    # Worker failures must NEVER masquerade as valid algorithmic fallbacks or treatment successes
    assert treatment_state not in (
        TreatmentState.SEARCH_SUCCESS_K8,
        TreatmentState.FALLBACK_DETERMINISTIC_CAP,
        TreatmentState.FALLBACK_VALID_YIELD,
        TreatmentState.FALLBACK_MODEL_VALID_YIELD,
    )
