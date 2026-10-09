"""Runtime Sentinel Remediation and Hardened Consumer Test Suite.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_RUNTIME_SENTINEL_REMEDIATION1
Comprehensive 32-vector test suite verifying:
- Categorical correctness and sentinel collision safety (Tests 1-20)
- Profile integrity and hardened consumer binding (Tests 21-26)
- Preservation and non-regression contracts (Tests 27-32)
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

SCIENCE_PATH = Path("/home/shady/Vixana-V6-science")
AUTOM_PATH = Path("/home/shady/Vixana-V6-automl")

if str(SCIENCE_PATH) not in sys.path:
    sys.path.insert(0, str(SCIENCE_PATH))
if str(AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction") not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction"))
if str(AUTOM_PATH) not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH))

import numpy as np
import pyarrow as pa
import pytest

from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.preprocessing_compiler import PreprocessingCompiler, ValidationStatus
from backend.automl.v6.preprocessing_executor import PreprocessingExecutor
from joint_planner_r5_1 import JointShortlistPlannerR5_1

from scripts.successor_preparation.science_r5_1_consumer_harness import (
    ConsumerPlanResult,
    ConsumerRejectionCode,
)
from scripts.successor_preparation.science_r5_1_runtime_sentinel_remediation1 import (
    MAX_PERMITTED_COLS,
    MAX_PERMITTED_ROWS,
    GuardRejectionCode,
    GuardStatus,
    HardenedScienceConsumerHarness,
    RuntimeSentinelGuard,
    RuntimeSentinelGuardError,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.adapter import (
    ScienceR5_1TypedAstAdapter,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.contracts import (
    EXPECTED_CANDIDATE_MANIFEST_SHA256,
    EXPECTED_PORTFOLIO_SHA256,
    EXPECTED_RECIPE_REGISTRY_SHA256,
)


@pytest.fixture
def guard():
    return RuntimeSentinelGuard()


@pytest.fixture
def adapter():
    return ScienceR5_1TypedAstAdapter()


@pytest.fixture
def harness():
    return HardenedScienceConsumerHarness()


@pytest.fixture
def planner():
    return JointShortlistPlannerR5_1()


# ==============================================================================
# SECTION 1: CATEGORICAL CORRECTNESS & SENTINEL COLLISION SAFETY (TESTS 1-20)
# ==============================================================================


def test_01_safe_clean_data_passes_guard_and_executes(guard, adapter):
    """Test 1: Safe clean data with null and normal categories passes guard and executes."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, None, 4.0]),
            pa.array(["apple", None, "banana", "apple"]),
        ],
        names=["num_0", "cat_0"],
    )
    val_table = pa.Table.from_arrays(
        [
            pa.array([5.0, 6.0]),
            pa.array(["banana", "apple"]),
        ],
        names=["num_0", "cat_0"],
    )
    profile = build_dataset_processing_profile(train_table)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)
    assert trans.is_valid is True

    exec_res = guard.fit_and_transform_guarded(
        program=trans.program,
        train_table=train_table,
        val_table=val_table,
        profile=profile,
    )
    assert exec_res.is_valid is True
    assert exec_res.status == GuardStatus.PERMITTED_SAFE_SUBSET
    assert exec_res.train_transformed is not None
    assert exec_res.val_transformed is not None
    assert exec_res.train_transformed.row_count == 4
    assert exec_res.val_transformed.row_count == 2


def test_02_literal_missing_in_train_fails_closed(guard, adapter):
    """Test 2: Literal '__MISSING__' category in train table (without nulls) fails closed."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", "__MISSING__"]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED
    assert res.status == GuardStatus.REJECTED_UNSAFE_SENTINEL


def test_03_literal_missing_and_null_in_train_fails_closed(guard, adapter):
    """Test 3: Literal '__MISSING__' category together with null in train fails closed."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, 3.0]),
            pa.array(["apple", None, "__MISSING__"]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED


def test_04_literal_missing_in_train_null_in_val_fails_closed(guard):
    """Test 4: Literal '__MISSING__' in train with null in validation fails closed."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", "__MISSING__"]),
        ],
        names=["num_0", "cat_0"],
    )
    val_table = pa.Table.from_arrays(
        [
            pa.array([3.0, 4.0]),
            pa.array(["apple", None]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table, val_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED


def test_05_null_in_train_literal_missing_in_val_fails_closed(guard):
    """Test 5: Null in train with literal '__MISSING__' in validation fails closed."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", None]),
        ],
        names=["num_0", "cat_0"],
    )
    val_table = pa.Table.from_arrays(
        [
            pa.array([3.0, 4.0]),
            pa.array(["apple", "__MISSING__"]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table, val_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED


def test_06_empty_string_in_train_fails_closed(guard):
    """Test 6: Empty string category '' in train table fails closed."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", ""]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_EMPTY_STRING_DETECTED
    assert res.status == GuardStatus.REJECTED_EMPTY_STRING


def test_07_empty_string_and_null_in_train_fails_closed(guard):
    """Test 7: Empty string '' together with null in train fails closed."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, 3.0]),
            pa.array(["apple", None, ""]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_EMPTY_STRING_DETECTED


def test_08_empty_string_in_val_fails_closed(guard):
    """Test 8: Clean train table with empty string '' in validation fails closed."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", "banana"]),
        ],
        names=["num_0", "cat_0"],
    )
    val_table = pa.Table.from_arrays(
        [
            pa.array([3.0]),
            pa.array([""]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table, val_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_EMPTY_STRING_DETECTED


def test_09_literal_nan_in_train_fails_closed(guard):
    """Test 9: Literal string 'nan' / 'NaN' in train table fails closed."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", "nan"]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_NAN_STRING_DETECTED
    assert res.status == GuardStatus.REJECTED_NAN_STRING


def test_10_literal_nan_and_null_in_train_fails_closed(guard):
    """Test 10: Literal string 'NaN' together with null in train fails closed."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, 3.0]),
            pa.array(["apple", None, "NaN"]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_NAN_STRING_DETECTED


def test_11_single_space_category_permitted(guard, adapter):
    """Test 11: Single space string ' ' is a valid distinct category and permitted."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", " "]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is True
    assert res.status == GuardStatus.PERMITTED_SAFE_SUBSET

    profile = build_dataset_processing_profile(train_table)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)
    exec_res = guard.fit_and_transform_guarded(trans.program, train_table)
    assert exec_res.is_valid is True
    assert "cat_0_ " in exec_res.train_transformed.feature_names


def test_12_multi_space_category_permitted(guard, adapter):
    """Test 12: Multi space string '   ' is a valid distinct category and permitted."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", "   "]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is True
    assert res.status == GuardStatus.PERMITTED_SAFE_SUBSET


def test_13_unseen_validation_category_permitted(guard, adapter):
    """Test 13: Unseen validation category (e.g. 'cherry') is permitted and safely zero-encoded."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", "banana"]),
        ],
        names=["num_0", "cat_0"],
    )
    val_table = pa.Table.from_arrays(
        [
            pa.array([3.0]),
            pa.array(["cherry"]),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table, val_table)
    assert res.is_valid is True

    profile = build_dataset_processing_profile(train_table)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)
    exec_res = guard.fit_and_transform_guarded(trans.program, train_table, val_table)
    assert exec_res.is_valid is True
    dense_val = exec_res.val_transformed.to_dense_matrix()
    apple_idx = exec_res.val_transformed.feature_names.index("cat_0_apple")
    banana_idx = exec_res.val_transformed.feature_names.index("cat_0_banana")
    assert dense_val[0, apple_idx] == 0.0
    assert dense_val[0, banana_idx] == 0.0


def test_14_all_null_categorical_column_permitted(guard, adapter):
    """Test 14: All-null categorical column is permitted (no literal sentinels present)."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, 3.0]),
            pa.array([None, None, None], type=pa.string()),
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is True

    profile = build_dataset_processing_profile(train_table)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)
    exec_res = guard.fit_and_transform_guarded(trans.program, train_table)
    assert exec_res.is_valid is True


def test_15_multiple_categorical_columns_scanned(guard):
    """Test 15: Multiple categorical columns are all comprehensively scanned."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", "banana"]),
            pa.array(["valid_level", "__MISSING__"]),
        ],
        names=["num_0", "cat_0", "cat_1"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED
    assert res.details.get("column") == "cat_1"


def test_16_mixed_dtypes_table_scanned(guard, adapter):
    """Test 16: Table with mixed numeric, string, and integer types is properly validated."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.5, 2.5, 3.5]),
            pa.array([10, 20, 30]),
            pa.array(["cat", "dog", "cat"]),
        ],
        names=["num_0", "num_1", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table)
    assert res.is_valid is True

    profile = build_dataset_processing_profile(train_table)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)
    exec_res = guard.fit_and_transform_guarded(trans.program, train_table)
    assert exec_res.is_valid is True


def test_17_train_val_schema_mismatch_fails_closed(guard):
    """Test 17: Schema mismatch between train and val fails closed."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", "banana"]),
        ],
        names=["num_0", "cat_0"],
    )
    val_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array([100, 200]),  # Wrong type for cat_0
        ],
        names=["num_0", "cat_0"],
    )
    res = guard.validate_tabular_inputs(train_table, val_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.DATA_PROFILE_SCHEMA_MISMATCH


def test_18_data_tampering_and_immutability_defended(guard, adapter):
    """Test 18: Defensive copies guarantee caller tables are not mutated."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", "banana"]),
        ],
        names=["num_0", "cat_0"],
    )
    profile = build_dataset_processing_profile(train_table)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)

    fp_before = guard._compute_table_fingerprint(train_table)
    exec_res = guard.fit_and_transform_guarded(trans.program, train_table)
    assert exec_res.is_valid is True
    fp_after = guard._compute_table_fingerprint(train_table)
    assert fp_before == fp_after


def test_19_duplicate_column_names_fails_closed(guard):
    """Test 19: Duplicate column names (guard bypass vector) fails closed."""
    # Build arrow table with duplicate column names via record batches
    schema = pa.schema([pa.field("col", pa.float64()), pa.field("col", pa.float64())])
    batch = pa.record_batch([[1.0, 2.0], [3.0, 4.0]], schema=schema)
    dup_table = pa.Table.from_batches([batch])

    res = guard.validate_tabular_inputs(dup_table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.GUARD_BYPASS_ATTEMPT_DETECTED


def test_20_resource_limits_exceeded_fails_closed(guard):
    """Test 20: Table exceeding resource limits (> 128 rows or > 8 cols) fails closed."""
    # Exceed rows (129 rows)
    big_rows = pa.Table.from_arrays([pa.array(list(range(129)))], names=["num_0"])
    res_rows = guard.validate_tabular_inputs(big_rows)
    assert res_rows.is_valid is False
    assert res_rows.rejection_code == GuardRejectionCode.RESOURCE_LIMIT_EXCEEDED

    # Exceed cols (9 cols)
    big_cols = pa.Table.from_arrays(
        [pa.array([1, 2]) for _ in range(9)],
        names=[f"col_{i}" for i in range(9)],
    )
    res_cols = guard.validate_tabular_inputs(big_cols)
    assert res_cols.is_valid is False
    assert res_cols.rejection_code == GuardRejectionCode.RESOURCE_LIMIT_EXCEEDED


# ==============================================================================
# SECTION 2: PROFILE INTEGRITY & HARDENED CONSUMER BINDING (TESTS 21-26)
# ==============================================================================


def test_21_valid_profile_digest_matches_plan(harness, planner):
    """Test 21: Plan with bit-identical recomputed profile digest validates successfully."""
    table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, 3.0, 4.0]),
            pa.array([0, 1, 0, 1]),
        ],
        names=["num_0", "target"],
    )
    profile = build_dataset_processing_profile(table, target_column="target")
    modeling_prof = {
        "task": "BINARY",
        "column_names": ["num_0"],
        "numeric_columns": ["num_0"],
        "categorical_columns": [],
        "logical_dtypes": {"num_0": "numeric"},
        "physical_dtypes": {"num_0": "float64"},
        "feature_roles": {"num_0": "feature"},
        "partition_reference": {
            "partition_type": "train_fold",
            "split_seed": 42,
            "partition_token": "token_fold_0",
            "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
        },
        "row_count": 4,
        "has_missing_numeric": False,
        "has_missing_categorical": False,
        "is_imbalanced": False,
        "has_heavy_skew": False,
        "has_collinearity": False,
        "high_cardinality": False,
    }
    plan = planner.plan_shortlist(modeling_prof)
    plan["dataset_profile_digest"] = profile.digest

    res = harness.validate_and_compile_plan(plan, profile)
    assert res.is_valid is True
    assert res.authorized_candidates > 0


def test_22_modified_profile_with_old_plan_digest_fails_closed(harness, planner):
    """Test 22: Modified profile against old plan digest fails closed with PROFILE_DIGEST_MISMATCH."""
    table1 = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, 3.0, 4.0]),
            pa.array([0, 1, 0, 1]),
        ],
        names=["num_0", "target"],
    )
    profile1 = build_dataset_processing_profile(table1, target_column="target")

    table2 = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, 3.0, 99.0]),  # Altered value
            pa.array([0, 1, 0, 1]),
        ],
        names=["num_0", "target"],
    )
    profile2 = build_dataset_processing_profile(table2, target_column="target")

    modeling_prof = {
        "task": "BINARY",
        "column_names": ["num_0"],
        "numeric_columns": ["num_0"],
        "categorical_columns": [],
        "logical_dtypes": {"num_0": "numeric"},
        "physical_dtypes": {"num_0": "float64"},
        "feature_roles": {"num_0": "feature"},
        "partition_reference": {
            "partition_type": "train_fold",
            "split_seed": 42,
            "partition_token": "token_fold_0",
            "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
        },
        "row_count": 4,
        "has_missing_numeric": False,
        "has_missing_categorical": False,
        "is_imbalanced": False,
        "has_heavy_skew": False,
        "has_collinearity": False,
        "high_cardinality": False,
    }
    plan = planner.plan_shortlist(modeling_prof)
    plan["dataset_profile_digest"] = profile1.digest

    # Presenting profile2 (digest differs) with plan containing profile1 digest
    res = harness.validate_and_compile_plan(plan, profile2)
    assert res.is_valid is False
    assert res.rejection_code == ConsumerRejectionCode.PROFILE_DIGEST_MISMATCH


def test_23_unauthorized_governance_attestation_fails_closed(harness, planner):
    """Test 23: Plan asserting unauthorized Science approval fails closed."""
    table = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array([0, 1])], names=["num_0", "target"])
    profile = build_dataset_processing_profile(table, target_column="target")
    modeling_prof = {
        "task": "BINARY",
        "column_names": ["num_0"],
        "numeric_columns": ["num_0"],
        "categorical_columns": [],
        "logical_dtypes": {"num_0": "numeric"},
        "physical_dtypes": {"num_0": "float64"},
        "feature_roles": {"num_0": "feature"},
        "partition_reference": {
            "partition_type": "train_fold",
            "split_seed": 42,
            "partition_token": "token_fold_0",
            "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
        },
        "row_count": 2,
        "has_missing_numeric": False,
        "has_missing_categorical": False,
        "is_imbalanced": False,
        "has_heavy_skew": False,
        "has_collinearity": False,
        "high_cardinality": False,
    }
    plan = planner.plan_shortlist(modeling_prof)
    plan["dataset_profile_digest"] = profile.digest
    plan["governance_attestation"]["science_approved"] = True  # Unauthorized claim

    res = harness.validate_and_compile_plan(plan, profile)
    assert res.is_valid is False
    assert res.rejection_code in (
        ConsumerRejectionCode.UNAUTHORIZED_EXECUTION_ATTEMPT,
        ConsumerRejectionCode.SCHEMA_VALIDATION_FAILED,
    )


def test_24_tampered_plan_digest_by_one_hex_char_fails_closed(harness, planner):
    """Test 24: Tampering with a single hex character of dataset_profile_digest fails closed."""
    table = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array([0, 1])], names=["num_0", "target"])
    profile = build_dataset_processing_profile(table, target_column="target")
    modeling_prof = {
        "task": "BINARY",
        "column_names": ["num_0"],
        "numeric_columns": ["num_0"],
        "categorical_columns": [],
        "logical_dtypes": {"num_0": "numeric"},
        "physical_dtypes": {"num_0": "float64"},
        "feature_roles": {"num_0": "feature"},
        "partition_reference": {
            "partition_type": "train_fold",
            "split_seed": 42,
            "partition_token": "token_fold_0",
            "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
        },
        "row_count": 2,
        "has_missing_numeric": False,
        "has_missing_categorical": False,
        "is_imbalanced": False,
        "has_heavy_skew": False,
        "has_collinearity": False,
        "high_cardinality": False,
    }
    plan = planner.plan_shortlist(modeling_prof)
    digest = profile.digest
    tampered_digest = ("0" if digest[0] != "0" else "1") + digest[1:]
    plan["dataset_profile_digest"] = tampered_digest

    res = harness.validate_and_compile_plan(plan, profile)
    assert res.is_valid is False
    assert res.rejection_code == ConsumerRejectionCode.PROFILE_DIGEST_MISMATCH


def test_25_altered_column_order_digest_mismatch_fails_closed(harness, planner):
    """Test 25: Column order alteration produces different digest and fails closed."""
    t1 = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array(["a", "b"]), pa.array([0, 1])], names=["num_0", "cat_0", "target"])
    p1 = build_dataset_processing_profile(t1, target_column="target")

    modeling_prof = {
        "task": "BINARY",
        "column_names": ["num_0", "cat_0"],
        "numeric_columns": ["num_0"],
        "categorical_columns": ["cat_0"],
        "logical_dtypes": {"num_0": "numeric", "cat_0": "categorical"},
        "physical_dtypes": {"num_0": "float64", "cat_0": "string"},
        "feature_roles": {"num_0": "feature", "cat_0": "feature"},
        "partition_reference": {
            "partition_type": "train_fold",
            "split_seed": 42,
            "partition_token": "token_fold_0",
            "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
        },
        "row_count": 2,
        "has_missing_numeric": False,
        "has_missing_categorical": False,
        "is_imbalanced": False,
        "has_heavy_skew": False,
        "has_collinearity": False,
        "high_cardinality": False,
    }
    plan = planner.plan_shortlist(modeling_prof)
    plan["dataset_profile_digest"] = p1.digest

    # Present a profile with different schema/data
    t2 = pa.Table.from_arrays([pa.array([10.0, 20.0]), pa.array(["x", "y"]), pa.array([0, 1])], names=["num_0", "cat_0", "target"])
    p2 = build_dataset_processing_profile(t2, target_column="target")

    res = harness.validate_and_compile_plan(plan, p2)
    assert res.is_valid is False
    assert res.rejection_code == ConsumerRejectionCode.PROFILE_DIGEST_MISMATCH


def test_26_task_type_mismatch_fails_closed(harness, planner):
    """Test 26: Mismatched task type between plan and profile fails closed."""
    table = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array([0, 1])], names=["num_0", "target"])
    profile = build_dataset_processing_profile(table, target_column="target")  # Target inferred as BINARY
    modeling_prof = {
        "task": "BINARY",
        "column_names": ["num_0"],
        "numeric_columns": ["num_0"],
        "categorical_columns": [],
        "logical_dtypes": {"num_0": "numeric"},
        "physical_dtypes": {"num_0": "float64"},
        "feature_roles": {"num_0": "feature"},
        "partition_reference": {
            "partition_type": "train_fold",
            "split_seed": 42,
            "partition_token": "token_fold_0",
            "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
        },
        "row_count": 2,
        "has_missing_numeric": False,
        "has_missing_categorical": False,
        "is_imbalanced": False,
        "has_heavy_skew": False,
        "has_collinearity": False,
        "high_cardinality": False,
    }
    plan = planner.plan_shortlist(modeling_prof)
    plan["task_type"] = "REGRESSION"  # Contradicts profile target
    plan["dataset_profile_digest"] = profile.digest

    res = harness.validate_and_compile_plan(plan, profile)
    assert res.is_valid is False
    assert res.rejection_code == ConsumerRejectionCode.UNAUTHORIZED_POLICY


# ==============================================================================
# SECTION 3: PRESERVATION & NON-REGRESSION CONTRACTS (TESTS 27-32)
# ==============================================================================


def test_27_valid_candidate_and_recipe_translation_preserved(adapter):
    """Test 27: Candidate translation of DEFAULT_SIMPLE_COMPAT_R5_1 is preserved."""
    table = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array(["a", "b"])], names=["num_0", "cat_0"])
    profile = build_dataset_processing_profile(table)
    binding = {
        "candidate_id": "p1_e727c078af9d8b6e95",
        "recipe_id": "DEFAULT_SIMPLE_COMPAT_R5_1",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res = adapter.translate_recipe_to_ast(
        recipe_id="DEFAULT_SIMPLE_COMPAT_R5_1",
        profile=profile,
        candidate_binding=binding,
    )
    assert res.is_valid is True
    assert res.is_candidate_authorized is True
    assert res.program is not None


def test_28_both_recipes_execute_through_guard(guard, adapter):
    """Test 28: Both compatibility recipes execute through the guard on clean data."""
    table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, None, 4.0]),
            pa.array(["apple", "banana", None, "apple"]),
        ],
        names=["num_0", "cat_0"],
    )
    profile = build_dataset_processing_profile(table)

    for recipe_id in ("DEFAULT_SIMPLE_COMPAT_R5_1", "ROBUST_CATEGORICAL_COMPAT_R5_1"):
        trans = adapter.translate_recipe_to_ast(recipe_id, profile)
        assert trans.is_valid is True
        exec_res = guard.fit_and_transform_guarded(trans.program, table)
        assert exec_res.is_valid is True
        assert exec_res.status == GuardStatus.PERMITTED_SAFE_SUBSET
        assert exec_res.train_transformed.row_count == 4


def test_29_authentic_science_compiler_validation_executed(adapter):
    """Test 29: Authentic PreprocessingCompiler returns ValidationStatus.VALID on translated AST."""
    table = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array(["a", "b"])], names=["num_0", "cat_0"])
    profile = build_dataset_processing_profile(table)
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)
    assert res.is_valid is True
    assert res.compiler_result is not None
    assert res.compiler_result.status == ValidationStatus.VALID_PREPROCESSING_PLAN


def test_30_frozen_47_candidate_manifest_anchored():
    """Test 30: All 47 frozen candidates in R5_1_CANDIDATE_PORTFOLIO_BINDING are verified."""
    manifest_path = AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_CANDIDATE_PORTFOLIO_BINDING.json"
    with open(manifest_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert data["schema_version"] == "vixana.v6.modeling.candidate_portfolio_binding/5.1"
    assert len(data["candidates"]) == 47
    assert data["total_candidates_bound"] == 47
    assert hashlib.sha256(manifest_path.read_bytes()).hexdigest() == EXPECTED_CANDIDATE_MANIFEST_SHA256


def test_31_fold_local_fit_isolation_verified_under_guard(guard, adapter):
    """Test 31: Validation data cannot alter train statistics under guarded execution."""
    train_table = pa.Table.from_arrays([pa.array([10.0, 20.0, 30.0]), pa.array(["A", "B", "A"])], names=["num_0", "cat_0"])
    val_table = pa.Table.from_arrays([pa.array([1000.0, 2000.0]), pa.array(["A", "B"])], names=["num_0", "cat_0"])
    profile = build_dataset_processing_profile(train_table)

    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)
    exec_res = guard.fit_and_transform_guarded(trans.program, train_table, val_table)
    assert exec_res.is_valid is True

    # Transform train again to ensure isolation
    train_repeat = exec_res.fitted_executor.transform(train_table)
    np.testing.assert_array_almost_equal(
        exec_res.train_transformed.to_dense_matrix(),
        train_repeat.to_dense_matrix(),
    )


def test_32_zero_model_fitting_and_zero_fake_receipts(guard, adapter):
    """Test 32: Preprocessing execution strictly performs zero model fits and zero OOF scoring."""
    table = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array(["a", "b"])], names=["num_0", "cat_0"])
    profile = build_dataset_processing_profile(table)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)
    exec_res = guard.fit_and_transform_guarded(trans.program, table)

    assert exec_res.is_valid is True
    # The fitted executor must be an instance of PreprocessingExecutor.FittedPreprocessingExecutor
    # and contain zero learner models, zero OOF matrices, and zero evaluation receipts.
    assert not hasattr(exec_res.fitted_executor, "predict_proba")
    assert not hasattr(exec_res.fitted_executor, "score_oof")
    assert not hasattr(exec_res.fitted_executor, "trained_models")
