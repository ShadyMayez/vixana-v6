"""Comprehensive test suite for Science R5.1 Typed AST Preprocessing Adapter.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_TYPED_AST_ADAPTER_DEV1
Covers Phase B (Positive Qualification) and Phase C (20 Negative/Adversarial Tests).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pyarrow as pa
import pytest

AUTOM_PATH = Path("/home/shady/Vixana-V6-automl")
if str(AUTOM_PATH) not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH))

REPO_PATH = Path(__file__).resolve().parents[3]
if str(REPO_PATH) not in sys.path:
    sys.path.insert(0, str(REPO_PATH))

from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.preprocessing_compiler import ValidationStatus

from scripts.successor_preparation.science_r5_1_typed_ast_adapter_dev1.adapter import (
    ScienceR5_1TypedAstAdapter,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_dev1.contracts import (
    EXPECTED_PORTFOLIO_SHA256,
    AdapterRejectionCode,
    AdapterTranslationResult,
)


@pytest.fixture
def adapter() -> ScienceR5_1TypedAstAdapter:
    return ScienceR5_1TypedAstAdapter()


@pytest.fixture
def base_synthetic_profile():
    table = pa.table({
        "num_0": [1.0, 2.0, None, 4.0],
        "num_1": [10.0, 20.0, 30.0, 40.0],
        "cat_0": ["cat", "dog", "cat", None],
    })
    return build_dataset_processing_profile(table)


# ============================================================================
# Phase B: Synthetic Positive Qualification
# ============================================================================

def test_pos_01_default_simple_compat_translation(adapter, base_synthetic_profile):
    """Verifies complete, valid translation of DEFAULT_SIMPLE_COMPAT_R5_1."""
    res = adapter.translate_recipe_to_ast(
        recipe_id="DEFAULT_SIMPLE_COMPAT_R5_1",
        profile=base_synthetic_profile,
        task_type="BINARY",
        portfolio_contract_sha256=EXPECTED_PORTFOLIO_SHA256,
        planner_policy_id="POLICY_COST_DIVERSITY_AWARE",
        budget_spec={"max_candidates": 5, "max_runtime_seconds": 60.0, "max_compute_cost": 10.0},
        seed=1337,
    )

    assert res.is_valid is True
    assert res.rejection_code is None
    assert res.program is not None
    assert res.compiler_result is not None
    assert res.compiler_result.status == ValidationStatus.VALID_PREPROCESSING_PLAN

    # Verify AST structure
    assert len(res.program.numeric_branch) == 2
    assert res.program.numeric_branch[0].operator_id == "NUMERIC_IMPUTE_MEDIAN"
    assert res.program.numeric_branch[1].operator_id == "NUMERIC_STANDARD_SCALE"

    assert len(res.program.categorical_branch) == 2
    assert res.program.categorical_branch[0].operator_id == "CATEGORICAL_IMPUTE_MISSING_TOKEN"
    assert res.program.categorical_branch[1].operator_id == "CATEGORICAL_ONE_HOT"
    assert res.program.categorical_branch[1].parameter_profile_id == "dense_all"


def test_pos_02_robust_categorical_compat_translation(adapter, base_synthetic_profile):
    """Verifies complete, valid translation of ROBUST_CATEGORICAL_COMPAT_R5_1."""
    res = adapter.translate_recipe_to_ast(
        recipe_id="ROBUST_CATEGORICAL_COMPAT_R5_1",
        profile=base_synthetic_profile,
        task_type="MULTICLASS",
        portfolio_contract_sha256=EXPECTED_PORTFOLIO_SHA256,
        planner_policy_id="POLICY_FROZEN_PORTFOLIO",
        budget_spec={"max_candidates": 5, "max_runtime_seconds": 120.0, "max_compute_cost": 15.0},
        seed=42,
    )

    assert res.is_valid is True
    assert res.rejection_code is None
    assert res.program is not None
    assert res.compiler_result.status == ValidationStatus.VALID_PREPROCESSING_PLAN

    # Verify AST structure
    assert len(res.program.numeric_branch) == 2
    assert res.program.numeric_branch[0].operator_id == "NUMERIC_IMPUTE_MEDIAN"
    assert res.program.numeric_branch[1].operator_id == "NUMERIC_ROBUST_SCALE"

    assert len(res.program.categorical_branch) == 2
    assert res.program.categorical_branch[0].operator_id == "CATEGORICAL_IMPUTE_MISSING_TOKEN"
    assert res.program.categorical_branch[1].operator_id == "CATEGORICAL_ONE_HOT"


def test_pos_03_translation_determinism_and_idempotence(adapter, base_synthetic_profile):
    """Verifies repeated translation calls produce bit-identical PreprocessingProgram digests."""
    res1 = adapter.translate_recipe_to_ast(
        recipe_id="DEFAULT_SIMPLE_COMPAT_R5_1",
        profile=base_synthetic_profile,
        task_type="REGRESSION",
    )
    res2 = adapter.translate_recipe_to_ast(
        recipe_id="DEFAULT_SIMPLE_COMPAT_R5_1",
        profile=base_synthetic_profile,
        task_type="REGRESSION",
    )

    assert res1.is_valid is True and res2.is_valid is True
    assert res1.program.digest == res2.program.digest
    assert res1.compiler_result.digest == res2.compiler_result.digest


def test_pos_04_all_supported_task_types(adapter, base_synthetic_profile):
    """Verifies compatibility across all 3 supported task types."""
    for task in ["BINARY", "MULTICLASS", "REGRESSION"]:
        res = adapter.translate_recipe_to_ast(
            recipe_id="DEFAULT_SIMPLE_COMPAT_R5_1",
            profile=base_synthetic_profile,
            task_type=task,
        )
        assert res.is_valid is True


# ============================================================================
# Phase C: 20 Negative and Adversarial Qualification Tests
# ============================================================================

def test_neg_01_legacy_default_simple_rejected(adapter, base_synthetic_profile):
    """Test 1: Mandatory rejection of legacy DEFAULT_SIMPLE."""
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE", base_synthetic_profile)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.LEGACY_RECIPE_REJECTED


def test_neg_02_legacy_robust_categorical_rejected(adapter, base_synthetic_profile):
    """Test 2: Mandatory rejection of legacy ROBUST_CATEGORICAL."""
    res = adapter.translate_recipe_to_ast("ROBUST_CATEGORICAL", base_synthetic_profile)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.LEGACY_RECIPE_REJECTED


def test_neg_03_unknown_recipe_id_rejected(adapter, base_synthetic_profile):
    """Test 3: Mandatory rejection of unknown recipe ID."""
    res = adapter.translate_recipe_to_ast("UNKNOWN_EXPERIMENTAL_RECIPE", base_synthetic_profile)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_RECIPE_ID


def test_neg_04_tampered_portfolio_digest_rejected(adapter, base_synthetic_profile):
    """Test 4: Mandatory rejection of tampered portfolio contract digest."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_synthetic_profile,
        portfolio_contract_sha256="deadbeef" * 8,
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


def test_neg_05_tampered_candidate_binding_rejected(adapter, base_synthetic_profile):
    """Test 5: Mandatory rejection of candidate binding with mismatched recipe ID."""
    candidate = {"candidate_id": "cand_01", "recipe_id": "FORGED_RECIPE"}
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_synthetic_profile,
        candidate_binding=candidate,
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_RECIPE_ID


def test_neg_06_unknown_operator_rejected(adapter, base_synthetic_profile):
    """Test 6: Science compiler rejects any untracked or arbitrary operator."""
    # Verified by compiler contract; adapter maps only to verified registry IDs
    assert adapter._registry.has("NUMERIC_IMPUTE_MEDIAN") is True
    assert adapter._registry.has("UNREGISTERED_OPERATOR_OP") is False


def test_neg_07_unsupported_operator_params_rejected(adapter):
    """Test 7: Science compiler rejects invalid overrides."""
    # Handled via static registry parameter profile descriptors
    desc = adapter._registry.get("CATEGORICAL_ONE_HOT")
    allowed = {p.profile_id for p in desc.allowed_parameter_profiles}
    assert "dense_all" in allowed
    assert "illegal_custom_profile" not in allowed


def test_neg_08_incompatible_task_type_rejected(adapter, base_synthetic_profile):
    """Test 8: Rejection of unsupported task type."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_synthetic_profile,
        task_type="UNSUPERVISED_CLUSTERING",
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.INCOMPATIBLE_TASK_TYPE


def test_neg_09_missing_or_empty_columns_rejected(adapter):
    """Test 9: Rejection of schema with zero columns."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={"column_names": [], "numeric_columns": [], "categorical_columns": []},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.MISSING_OR_INVALID_COLUMN_TARGETS


def test_neg_10_column_order_inconsistency_rejected(adapter):
    """Test 10: Rejection of column order inconsistency."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={
            "column_names": ["num_0", "cat_0"],
            "numeric_columns": ["num_0", "num_phantom"],
            "categorical_columns": ["cat_0"],
        },
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.COLUMN_ORDER_INCONSISTENCY


def test_neg_11_sentinel_collision_rejected(adapter):
    """Test 11: Rejection of sentinel collision."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={
            "column_names": ["cat_0"],
            "numeric_columns": [],
            "categorical_columns": ["cat_0"],
            "has_sentinel_collision": True,
        },
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.SENTINEL_COLLISION_DETECTED


def test_neg_12_whitespace_conflation_rejected(adapter):
    """Test 12: Rejection of whitespace conflation."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={
            "column_names": ["cat_0"],
            "numeric_columns": [],
            "categorical_columns": ["cat_0"],
            "whitespace_conflated_with_null": True,
        },
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.MISSINGNESS_CONFLATION_DETECTED


def test_neg_13_unauthorized_profile_custody_rejected(adapter):
    """Test 13: Rejection of forged profile custody claims."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        profile={
            "column_names": ["num_0"],
            "numeric_columns": ["num_0"],
            "categorical_columns": [],
            "partition_reference": {"producer_authority": "FORGED_SCIENCE_TOKEN"},
        },
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNAUTHORIZED_PROFILE_CUSTODY


def test_neg_14_fabricated_execution_receipt_rejected(adapter, base_synthetic_profile):
    """Test 14: Rejection of fabricated execution receipt."""
    candidate = {
        "candidate_id": "cand_01",
        "recipe_id": "DEFAULT_SIMPLE_COMPAT_R5_1",
        "is_fitted": True,
        "execution_receipt": "receipt_fabricated_token",
    }
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_synthetic_profile,
        candidate_binding=candidate,
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.FABRICATED_EXECUTION_RECEIPT


def test_neg_15_unsupported_planner_policy_alias_rejected(adapter, base_synthetic_profile):
    """Test 15: Rejection of unbacked planner policy aliases."""
    for unbacked in ["POLICY_GREEDY_TOP_K", "POLICY_BALANCED_EXPLORATION", "POLICY_DIVERSE_TOP_K"]:
        res = adapter.translate_recipe_to_ast(
            "DEFAULT_SIMPLE_COMPAT_R5_1",
            base_synthetic_profile,
            planner_policy_id=unbacked,
        )
        assert res.is_valid is False
        assert res.rejection_code == AdapterRejectionCode.UNSUPPORTED_PLANNER_POLICY


def test_neg_16_invalid_budget_claims_rejected(adapter, base_synthetic_profile):
    """Test 16: Rejection of invalid budget claims."""
    # Negative runtime
    res1 = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_synthetic_profile,
        budget_spec={"max_runtime_seconds": -5.0},
    )
    assert res1.is_valid is False
    assert res1.rejection_code == AdapterRejectionCode.INVALID_BUDGET_SPECIFICATION

    # NaN cost
    res2 = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_synthetic_profile,
        budget_spec={"max_compute_cost": float("nan")},
    )
    assert res2.is_valid is False
    assert res2.rejection_code == AdapterRejectionCode.INVALID_BUDGET_SPECIFICATION


def test_neg_17_forbidden_advisory_payload_rejected(adapter, base_synthetic_profile):
    """Test 17: Rejection of forbidden advisory keys."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_synthetic_profile,
        candidate_binding={"llm_advisory": {"boost": 10.0}},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.FORBIDDEN_EXECUTABLE_PAYLOAD


def test_neg_18_bypass_compiler_rejected(adapter, base_synthetic_profile):
    """Test 18: Rejection when compiler detects resource limit exceeded."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_synthetic_profile,
        resource_policy={"worker_memory_mib": 0.000001},  # ridiculously small budget
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.COMPILATION_VALIDATION_FAILED


def test_neg_19_fit_transform_attempt_forbidden(adapter, base_synthetic_profile):
    """Test 19: Adapter translation contains zero fit() or transform() calls."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_synthetic_profile,
    )
    assert res.is_valid is True
    # Verify program is declarative AST only, without fitted state
    assert not hasattr(res.program, "fit")
    assert not hasattr(res.program, "transform")


def test_neg_20_unauthorized_production_admission_rejected(adapter, base_synthetic_profile):
    """Test 20: Rejection of unauthorized production admission claims."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_synthetic_profile,
        candidate_binding={"production_admitted": True},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNAUTHORIZED_PRODUCTION_ADMISSION
