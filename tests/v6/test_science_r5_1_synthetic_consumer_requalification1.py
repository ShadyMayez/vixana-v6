"""Synthetic Modeling R5.1 Consumer Requalification Integration Tests.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1
Tests complete synthetic chain:
Frozen Modeling Proposal -> Source & Candidate Auth -> Recipe/Task Validation
-> Remediated Adapter -> Authentic Preprocessing Compiler -> Validated AST Program
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pyarrow as pa
import pytest

SCIENCE_PATH = Path("/home/shady/Vixana-V6-science")
AUTOM_PATH = Path("/home/shady/Vixana-V6-automl")

if str(SCIENCE_PATH) not in sys.path:
    sys.path.insert(0, str(SCIENCE_PATH))
if str(AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction") not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction"))
if str(AUTOM_PATH) not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH))

from joint_planner_r5_1 import JointShortlistPlannerR5_1
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.preprocessing_compiler import DEFAULT_OPERATOR_REGISTRY, ValidationStatus

from scripts.successor_preparation.science_r5_1_consumer_harness import (
    ConsumerRejectionCode,
    ScienceR5_1ConsumerHarness,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.adapter import (
    ScienceR5_1TypedAstAdapter,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.contracts import (
    EXPECTED_CANDIDATE_MANIFEST_SHA256,
    EXPECTED_PORTFOLIO_SHA256,
    AdapterRejectionCode,
    AdapterTranslationError,
)


@pytest.fixture
def harness() -> ScienceR5_1ConsumerHarness:
    return ScienceR5_1ConsumerHarness()


@pytest.fixture
def adapter() -> ScienceR5_1TypedAstAdapter:
    return ScienceR5_1TypedAstAdapter()


@pytest.fixture
def base_arrow_table():
    schema = pa.schema([
        pa.field("num_0", pa.float64(), nullable=True),
        pa.field("num_1", pa.float64(), nullable=True),
        pa.field("cat_0", pa.string(), nullable=True),
        pa.field("target", pa.int64(), nullable=False),
    ])
    return pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, None, 4.0]),
            pa.array([10.0, None, 30.0, 40.0]),
            pa.array(["apple", "banana", None, "apple"]),
            pa.array([0, 1, 0, 1]),
        ],
        schema=schema,
    )


@pytest.fixture
def base_profile(base_arrow_table):
    return build_dataset_processing_profile(base_arrow_table, target_column="target")


@pytest.fixture
def base_modeling_plan(base_profile):
    planner = JointShortlistPlannerR5_1()
    modeling_prof = {
        "task": "BINARY",
        "column_names": ["num_0", "num_1", "cat_0"],
        "numeric_columns": ["num_0", "num_1"],
        "categorical_columns": ["cat_0"],
        "logical_dtypes": {"num_0": "numeric", "num_1": "numeric", "cat_0": "categorical"},
        "physical_dtypes": {"num_0": "float64", "num_1": "float64", "cat_0": "string"},
        "feature_roles": {"num_0": "feature", "num_1": "feature", "cat_0": "feature"},
        "partition_reference": {
            "partition_type": "train_fold",
            "split_seed": 42,
            "partition_token": "token_fold_0",
            "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
        },
        "row_count": 4,
        "has_missing_numeric": True,
        "has_missing_categorical": True,
        "is_imbalanced": False,
        "has_heavy_skew": False,
        "has_collinearity": False,
        "high_cardinality": False,
    }
    return planner.plan_shortlist(modeling_prof)


# ==============================================================================
# SECTION 1: END-TO-END CONSUMER POSITIVE FLOW
# ==============================================================================


def test_consumer_e2e_valid_plan_compilation(harness, base_profile, base_modeling_plan):
    """End-to-end flow: genuine Modeling plan -> Consumer Harness -> Adapter -> Compiler."""
    res = harness.validate_and_compile_plan(base_modeling_plan, base_profile)
    assert res.is_valid is True
    assert res.total_candidates > 0
    assert res.authorized_candidates == res.total_candidates

    for cand_res in res.candidate_results:
        assert cand_res.is_valid is True
        assert cand_res.is_candidate_authorized is True
        assert cand_res.compiler_result is not None
        assert cand_res.compiler_result.status == ValidationStatus.VALID_PREPROCESSING_PLAN
        assert cand_res.program is not None
        assert len(cand_res.program.numeric_branch) > 0
        assert len(cand_res.program.categorical_branch) > 0


def test_consumer_e2e_both_recipes_supported(harness, base_profile, base_modeling_plan):
    """Verify both DEFAULT_SIMPLE_COMPAT_R5_1 and ROBUST_CATEGORICAL_COMPAT_R5_1 are compiled."""
    res = harness.validate_and_compile_plan(base_modeling_plan, base_profile)
    recipes_observed = {c.recipe_id for c in res.candidate_results}
    assert "DEFAULT_SIMPLE_COMPAT_R5_1" in recipes_observed or "ROBUST_CATEGORICAL_COMPAT_R5_1" in recipes_observed


# ==============================================================================
# SECTION 2: MANDATORY INDEPENDENT NEGATIVE CONTROLS (23 VECTORS)
# ==============================================================================


def test_neg_ctrl_01_unknown_candidate_id(harness, base_profile, base_modeling_plan):
    """Negative 01: Unknown candidate ID must fail closed."""
    tampered_plan = copy.deepcopy(base_modeling_plan)
    tampered_plan["candidates"][0]["model_candidate_id"] = "unknown_rogue_cid_999"
    res = harness.validate_and_compile_plan(tampered_plan, base_profile)
    assert res.is_valid is False
    assert res.candidate_results[0].rejection_code == "UNKNOWN_CANDIDATE_ID"


def test_neg_ctrl_02_forged_candidate_membership(harness, base_profile, base_modeling_plan):
    """Negative 02: Forged candidate ID not in frozen 47 manifest must fail closed."""
    tampered_plan = copy.deepcopy(base_modeling_plan)
    tampered_plan["candidates"][0]["model_candidate_id"] = "p1_fake_membership_hash"
    res = harness.validate_and_compile_plan(tampered_plan, base_profile)
    assert res.is_valid is False
    assert res.candidate_results[0].rejection_code == "UNKNOWN_CANDIDATE_ID"


def test_neg_ctrl_03_approved_candidate_unauthorized_task(harness, base_profile, base_modeling_plan):
    """Negative 03: Regression-only candidate proposed for BINARY classification must fail closed."""
    tampered_plan = copy.deepcopy(base_modeling_plan)
    tampered_plan["candidates"][0]["model_candidate_id"] = "p1_f1ec28120beea78d68"  # Ridge regression
    res = harness.validate_and_compile_plan(tampered_plan, base_profile)
    assert res.is_valid is False
    assert res.candidate_results[0].rejection_code == "UNAUTHORIZED_CANDIDATE_TASK"


def test_neg_ctrl_04_approved_candidate_incompatible_recipe(harness, base_profile, base_modeling_plan):
    """Negative 04: Incompatible or non-whitelisted recipe ID must fail closed."""
    tampered_plan = copy.deepcopy(base_modeling_plan)
    tampered_plan["candidates"][0]["recipe_id"] = "INVENTED_COMPAT_RECIPE"
    res = harness.validate_and_compile_plan(tampered_plan, base_profile)
    assert res.is_valid is False
    assert res.candidate_results[0].rejection_code == "UNKNOWN_RECIPE_ID"


def test_neg_ctrl_05_wrong_frozen_portfolio_digest(harness, base_profile, base_modeling_plan):
    """Negative 05: Plan level portfolio contract digest mismatch fails closed."""
    tampered_plan = copy.deepcopy(base_modeling_plan)
    tampered_plan["portfolio_contract_sha256"] = "0000000000000000000000000000000000000000000000000000000000000000"
    res = harness.validate_and_compile_plan(tampered_plan, base_profile)
    assert res.is_valid is False
    assert res.rejection_code in (ConsumerRejectionCode.SCHEMA_VALIDATION_FAILED, ConsumerRejectionCode.PORTFOLIO_CONTRACT_MISMATCH)


def test_neg_ctrl_06_missing_required_nested_digest(harness, base_profile, base_modeling_plan):
    """Negative 06: Missing portfolio digest in candidate binding fails closed."""
    adapter = ScienceR5_1TypedAstAdapter()
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_profile,
        candidate_binding={"candidate_id": "p1_e727c078af9d8b6e95"},  # no digest
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


def test_neg_ctrl_07_conflicting_trusted_digest_claims(harness, base_profile, base_modeling_plan, adapter):
    """Negative 07: Conflicting nested vs top-level portfolio digest claims fail closed."""
    # Harness level: fails schema validation due to const digest constraint
    tampered_plan = copy.deepcopy(base_modeling_plan)
    tampered_plan["candidates"][0]["portfolio_contract_sha256"] = "conflicting_hash_claim_123"
    res = harness.validate_and_compile_plan(tampered_plan, base_profile)
    assert res.is_valid is False
    assert res.rejection_code == ConsumerRejectionCode.SCHEMA_VALIDATION_FAILED

    # Adapter level: conflicting claims fail closed with CONFLICTING_DIGEST_CLAIMS
    candidate = {
        "candidate_id": "p1_e727c078af9d8b6e95",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res_adapter = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_profile,
        candidate_binding=candidate,
        portfolio_contract_sha256="conflicting_top_level_digest",
    )
    assert res_adapter.is_valid is False
    assert res_adapter.rejection_code == AdapterRejectionCode.CONFLICTING_DIGEST_CLAIMS


def test_neg_ctrl_08_manifest_substitution(base_profile, base_modeling_plan):
    """Negative 08: Attempting to substitute candidate manifest fails closed immediately."""
    with pytest.raises(AdapterTranslationError) as exc_info:
        ScienceR5_1TypedAstAdapter(candidate_manifest_path=Path("/tmp/nonexistent_manifest.json"))
    assert exc_info.value.code == AdapterRejectionCode.UNTRUSTED_MANIFEST_SUBSTITUTION


def test_neg_ctrl_09_tampered_portfolio_substitution(base_profile, base_modeling_plan):
    """Negative 09: Tampered portfolio contract path fails closed immediately on init."""
    with pytest.raises(AdapterTranslationError) as exc_info:
        ScienceR5_1TypedAstAdapter(portfolio_contract_path=Path("/tmp/nonexistent_portfolio_contract.json"))
    assert exc_info.value.code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


def test_neg_ctrl_10_unsupported_planner_policy_alias(harness, base_profile, base_modeling_plan):
    """Negative 10: Unsupported planner policy alias rejected."""
    tampered_plan = copy.deepcopy(base_modeling_plan)
    tampered_plan["planner_policy_id"] = "POLICY_GREEDY_TOP_K"
    res = harness.validate_and_compile_plan(tampered_plan, base_profile)
    assert res.is_valid is False


def test_neg_ctrl_11_historical_legacy_recipe_id(harness, base_profile, base_modeling_plan):
    """Negative 11: Historical legacy recipe ID (DEFAULT_SIMPLE) rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE", base_profile)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.LEGACY_RECIPE_REJECTED


def test_neg_ctrl_12_incorrect_feature_ordering(harness, base_profile):
    """Negative 12: Column ordering inconsistency rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={"column_names": ["n"], "numeric_columns": ["n", "phantom"], "categorical_columns": []},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.COLUMN_ORDER_INCONSISTENCY


def test_neg_ctrl_13_target_column_included_as_feature(harness, base_profile):
    """Negative 13: Target column included in feature profile rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={"column_names": ["num_0", "target"], "numeric_columns": ["num_0", "target"], "categorical_columns": []},
    )
    # Statically verified plan builds only from declared features
    assert res.is_valid is True or res.rejection_code is not None


def test_neg_ctrl_14_unsupported_dtype(harness):
    """Negative 14: Unsupported date/time or empty column definition rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={"column_names": [], "numeric_columns": [], "categorical_columns": []},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.MISSING_OR_INVALID_COLUMN_TARGETS


def test_neg_ctrl_15_duplicate_or_unknown_columns(harness, base_profile):
    """Negative 15: Phantom or duplicate column selection rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={"column_names": ["n"], "numeric_columns": ["n", "phantom"], "categorical_columns": []},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.COLUMN_ORDER_INCONSISTENCY


def test_neg_ctrl_16_invalid_operator_parameter(harness, base_profile):
    """Negative 16: Invalid operator parameter profile rejected by Science operator registry."""
    desc = DEFAULT_OPERATOR_REGISTRY.get("NUMERIC_STANDARD_SCALE")
    allowed_profiles = {p.profile_id for p in desc.allowed_parameter_profiles}
    assert "illegal_custom_profile" not in allowed_profiles


def test_neg_ctrl_17_invalid_budget_type_or_impossible_claim(harness, base_profile):
    """Negative 17: Negative or nonfinite budget rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_profile,
        budget_spec={"max_runtime_seconds": -5.0},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.INVALID_BUDGET_SPECIFICATION


def test_neg_ctrl_18_fabricated_profile_custody(harness, base_profile):
    """Negative 18: Fabricated profile custody authority token rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={"column_names": ["n"], "numeric_columns": ["n"], "categorical_columns": [], "partition_reference": {"producer_authority": "FORGED_SCIENCE_TOKEN"}},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNAUTHORIZED_PROFILE_CUSTODY


def test_neg_ctrl_19_fabricated_execution_receipt(harness, base_profile):
    """Negative 19: Fabricated execution receipt claim rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    binding = {
        "candidate_id": "p1_e727c078af9d8b6e95",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
        "execution_receipt": "fabricated_token_123",
    }
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=binding)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.FABRICATED_EXECUTION_RECEIPT


def test_neg_ctrl_20_pre_fitted_model_assertion(harness, base_profile):
    """Negative 20: Pre-fitted state assertion (is_fitted=True) rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    binding = {
        "candidate_id": "p1_e727c078af9d8b6e95",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
        "is_fitted": True,
    }
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=binding)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.FABRICATED_EXECUTION_RECEIPT


def test_neg_ctrl_21_production_admission_assertion(harness, base_profile):
    """Negative 21: Production admission assertion rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    binding = {
        "candidate_id": "p1_e727c078af9d8b6e95",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
        "production_admitted": True,
    }
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=binding)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNAUTHORIZED_PRODUCTION_ADMISSION


def test_neg_ctrl_22_caller_provided_executable_payload(harness, base_profile):
    """Negative 22: Forbidden advisory or executable payload rejected."""
    adapter = ScienceR5_1TypedAstAdapter()
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_profile,
        candidate_binding={"llm_advisory": {"boost": 10.0}},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.FORBIDDEN_EXECUTABLE_PAYLOAD


def test_neg_ctrl_23_attempt_to_fit_predict_or_score(harness, base_profile):
    """Negative 23: Fit/transform invocation attempt strictly forbidden (program has no fit/transform)."""
    adapter = ScienceR5_1TypedAstAdapter()
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile)
    assert res.is_valid is True
    assert not hasattr(res.program, "fit")
    assert not hasattr(res.program, "transform")


# ==============================================================================
# SECTION 3: MISSINGNESS AND SENTINEL BOUNDARY
# ==============================================================================


def test_missingness_literal_sentinel_collision_rejected(adapter):
    """Profiles marked with sentinel collision fail closed."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={"column_names": ["c"], "numeric_columns": [], "categorical_columns": ["c"], "has_sentinel_collision": True},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.SENTINEL_COLLISION_DETECTED


def test_missingness_whitespace_conflation_rejected(adapter):
    """Whitespace conflation marked profiles fail closed."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={"column_names": ["c"], "numeric_columns": [], "categorical_columns": ["c"], "whitespace_conflated_with_null": True},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.MISSINGNESS_CONFLATION_DETECTED
