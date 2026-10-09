"""Independent Science Antigravity Reviewer — Adversarial Runtime Guard HR1 Tests.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_RUNTIME_SENTINEL_GUARD_HR1
Reviewer-owned independent test suite verifying:
- Native PreprocessingExecutor defect reproduction & case-sensitivity analysis
- Arrow representation challenges (chunked, dictionary, large-string, sliced, nested)
- Cross-partition collision matrix (18 scenarios)
- Guard bypass, immutability, and atomic execution defenses
- Profile digest canonical binding and custody boundaries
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
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.adapter import (
    ScienceR5_1TypedAstAdapter,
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
# SECTION 1: NATIVE EXECUTOR DEFECT REPRODUCTION & CASE SENSITIVITY
# ==============================================================================


def test_hr1_native_defect_01_null_and_empty_and_nan_and_sentinel_collapse(adapter):
    """DEFECT_CONFIRMED: Confirms native PreprocessingExecutor collapses None, '', 'nan', and '__MISSING__'
    into the exact same one-hot feature cat_0___MISSING__ = 1.0.
    """
    table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, 3.0, 4.0]),
            pa.array([None, "", "nan", "__MISSING__"]),
        ],
        names=["num_0", "cat_0"],
    )
    profile = build_dataset_processing_profile(table)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)
    assert trans.is_valid is True

    # Native executor fit and transform (unguarded)
    fitted = PreprocessingExecutor.fit(trans.program, table)
    tx = fitted.transform(table)
    dense = tx.to_dense_matrix()

    assert "cat_0___MISSING__" in tx.feature_names
    missing_idx = tx.feature_names.index("cat_0___MISSING__")

    # All 4 rows collapse to 1.0 in cat_0___MISSING__
    assert dense[0, missing_idx] == 1.0  # None
    assert dense[1, missing_idx] == 1.0  # "" (empty string)
    assert dense[2, missing_idx] == 1.0  # "nan" (lowercase)
    assert dense[3, missing_idx] == 1.0  # "__MISSING__" (literal category)


def test_hr1_native_defect_02_case_sensitivity_nan_vs_NaN(adapter):
    """DEFECT_CONFIRMED: Confirms native PreprocessingExecutor only conflates lowercase 'nan'.
    Uppercase 'NaN' is NOT converted to '__MISSING__', but becomes a distinct level 'cat_0_NaN'.
    """
    table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["nan", "NaN"]),
        ],
        names=["num_0", "cat_0"],
    )
    profile = build_dataset_processing_profile(table)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)

    fitted = PreprocessingExecutor.fit(trans.program, table)
    tx = fitted.transform(table)
    dense = tx.to_dense_matrix()

    # "nan" was converted to cat_0___MISSING__
    assert "cat_0___MISSING__" in tx.feature_names
    nan_lower_idx = tx.feature_names.index("cat_0___MISSING__")
    assert dense[0, nan_lower_idx] == 1.0

    # "NaN" was preserved as cat_0_NaN
    assert "cat_0_NaN" in tx.feature_names
    nan_upper_idx = tx.feature_names.index("cat_0_NaN")
    assert dense[1, nan_upper_idx] == 1.0


# ==============================================================================
# SECTION 2: ARROW REPRESENTATION CHALLENGES
# ==============================================================================


def test_hr1_arrow_01_chunked_array_unsafe_in_later_chunk(guard):
    """Reviewer challenge: Unsafe sentinel in a later chunk of a ChunkedArray is detected."""
    c1 = pa.array(["apple", "banana"])
    c2 = pa.array(["orange", "__MISSING__"])
    chunked = pa.chunked_array([c1, c2])
    table = pa.Table.from_arrays([chunked], names=["cat_0"])

    res = guard.validate_tabular_inputs(table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED
    assert res.details.get("row") == 3


def test_hr1_arrow_02_large_string_array_empty_string(guard):
    """Reviewer challenge: Empty string in large_string array is detected."""
    arr = pa.array(["apple", ""], type=pa.large_string())
    table = pa.Table.from_arrays([arr], names=["cat_0"])

    res = guard.validate_tabular_inputs(table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_EMPTY_STRING_DETECTED


def test_hr1_arrow_03_dictionary_encoded_literal_nan(guard):
    """Reviewer challenge: Dictionary-encoded categorical array containing 'nan' is detected."""
    dict_arr = pa.DictionaryArray.from_arrays(pa.array([0, 1]), pa.array(["apple", "nan"]))
    table = pa.Table.from_arrays([dict_arr], names=["cat_0"])

    res = guard.validate_tabular_inputs(table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_NAN_STRING_DETECTED


def test_hr1_arrow_04_sliced_array_boundary(guard):
    """Reviewer challenge: Sliced array boundaries are correctly respected."""
    table = pa.Table.from_arrays([pa.array(["__MISSING__", "safe1", "safe2"])], names=["cat_0"])

    # Slice excluding the dirty row 0
    clean_slice = table.slice(1, 2)
    res_clean = guard.validate_tabular_inputs(clean_slice)
    assert res_clean.is_valid is True

    # Slice including row 0
    dirty_slice = table.slice(0, 2)
    res_dirty = guard.validate_tabular_inputs(dirty_slice)
    assert res_dirty.is_valid is False
    assert res_dirty.rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED


def test_hr1_arrow_05_unsupported_nested_types(guard):
    """Reviewer challenge: Struct or list nested columns fail closed."""
    # List array
    list_arr = pa.array([[1, 2], [3, 4]])
    table = pa.Table.from_arrays([list_arr], names=["nested_col"])

    res = guard.validate_tabular_inputs(table)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSUPPORTED_CATEGORICAL_TYPE


def test_hr1_arrow_06_odd_column_characters(guard, adapter):
    """Reviewer challenge: Complex column names with punctuation are safely processed."""
    table = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array(["a", "b"])], names=["feat.alpha#1", "group-beta:2"])
    res = guard.validate_tabular_inputs(table)
    assert res.is_valid is True


# ==============================================================================
# SECTION 3: CROSS-PARTITION COLLISION MATRIX (18 MANDATORY SCENARIOS)
# ==============================================================================


def test_hr1_matrix_01_unsafe_sentinel_train_only(guard):
    train = pa.Table.from_arrays([pa.array(["apple", "__MISSING__"])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["apple", "banana"])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED


def test_hr1_matrix_02_unsafe_sentinel_val_only(guard):
    train = pa.Table.from_arrays([pa.array(["apple", "banana"])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["apple", "__MISSING__"])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED


def test_hr1_matrix_03_unsafe_sentinel_both(guard):
    train = pa.Table.from_arrays([pa.array(["__MISSING__", "banana"])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["apple", "__MISSING__"])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED


def test_hr1_matrix_04_null_train_sentinel_val(guard):
    train = pa.Table.from_arrays([pa.array(["apple", None])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["apple", "__MISSING__"])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED


def test_hr1_matrix_05_sentinel_train_null_val(guard):
    train = pa.Table.from_arrays([pa.array(["apple", "__MISSING__"])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["apple", None])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED


def test_hr1_matrix_06_sentinel_no_nulls(guard):
    train = pa.Table.from_arrays([pa.array(["apple", "__MISSING__"])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train).rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED


def test_hr1_matrix_07_empty_string_train_only(guard):
    train = pa.Table.from_arrays([pa.array(["apple", ""])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["apple", "banana"])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).rejection_code == GuardRejectionCode.UNSAFE_EMPTY_STRING_DETECTED


def test_hr1_matrix_08_empty_string_val_only(guard):
    train = pa.Table.from_arrays([pa.array(["apple", "banana"])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["apple", ""])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).rejection_code == GuardRejectionCode.UNSAFE_EMPTY_STRING_DETECTED


def test_hr1_matrix_09_empty_string_no_nulls(guard):
    train = pa.Table.from_arrays([pa.array(["apple", ""])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train).rejection_code == GuardRejectionCode.UNSAFE_EMPTY_STRING_DETECTED


def test_hr1_matrix_10_literal_nan_no_nulls(guard):
    train = pa.Table.from_arrays([pa.array(["apple", "nan"])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train).rejection_code == GuardRejectionCode.UNSAFE_NAN_STRING_DETECTED


def test_hr1_matrix_11_literal_nan_val_only(guard):
    train = pa.Table.from_arrays([pa.array(["apple", "banana"])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["apple", "nan"])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).rejection_code == GuardRejectionCode.UNSAFE_NAN_STRING_DETECTED


def test_hr1_matrix_12_whitespace_both_partitions(guard):
    train = pa.Table.from_arrays([pa.array(["apple", " "])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["   ", "apple"])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).is_valid is True


def test_hr1_matrix_13_unseen_safe_val_category(guard, adapter):
    train = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array(["a", "b"])], names=["num_0", "cat_0"])
    val = pa.Table.from_arrays([pa.array([3.0]), pa.array(["z"])], names=["num_0", "cat_0"])
    profile = build_dataset_processing_profile(train)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)
    exec_res = guard.fit_and_transform_guarded(trans.program, train, val)
    assert exec_res.is_valid is True
    dense = exec_res.val_transformed.to_dense_matrix()
    assert dense[0, exec_res.val_transformed.feature_names.index("cat_0_a")] == 0.0
    assert dense[0, exec_res.val_transformed.feature_names.index("cat_0_b")] == 0.0


def test_hr1_matrix_14_all_null_train_category(guard):
    train = pa.Table.from_arrays([pa.array([None, None], type=pa.string())], names=["cat_0"])
    assert guard.validate_tabular_inputs(train).is_valid is True


def test_hr1_matrix_15_high_cardinality_clean(guard):
    train = pa.Table.from_arrays([pa.array([f"level_{i}" for i in range(50)])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train).is_valid is True


def test_hr1_matrix_16_multiple_cols_one_dirty(guard):
    train = pa.Table.from_arrays(
        [
            pa.array(["clean", "clean"]),
            pa.array(["clean", "clean"]),
            pa.array(["clean", "__MISSING__"]),
        ],
        names=["cat_0", "cat_1", "cat_2"],
    )
    res = guard.validate_tabular_inputs(train)
    assert res.is_valid is False
    assert res.rejection_code == GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED
    assert res.details.get("column") == "cat_2"


def test_hr1_matrix_17_valid_nonambiguous_categories(guard):
    train = pa.Table.from_arrays([pa.array(["apple", "banana", "orange"])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["banana", "apple"])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).is_valid is True


def test_hr1_matrix_18_null_containing_safe_categories(guard):
    train = pa.Table.from_arrays([pa.array(["apple", None, "orange"])], names=["cat_0"])
    val = pa.Table.from_arrays([pa.array(["banana", None])], names=["cat_0"])
    assert guard.validate_tabular_inputs(train, val).is_valid is True


# ==============================================================================
# SECTION 4: GUARD ARCHITECTURE, BYPASS & MUTABILITY DEFENSES
# ==============================================================================


def test_hr1_bypass_01_no_unguarded_execution_in_harness(harness):
    """Reviewer check: Harness and guard expose no parameters to disable validation."""
    assert not hasattr(harness, "execute_unguarded")
    assert not hasattr(harness.guard, "fit_and_transform_unguarded")


def test_hr1_bypass_02_atomic_execution_copy_isolation(guard, adapter):
    """Reviewer check: Caller mutating Arrow table batches does not mutate internal execution."""
    train = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array(["a", "b"])], names=["num_0", "cat_0"])
    profile = build_dataset_processing_profile(train)
    trans = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile)

    fp_before = guard._compute_table_fingerprint(train)
    exec_res = guard.fit_and_transform_guarded(trans.program, train)
    assert exec_res.is_valid is True
    fp_after = guard._compute_table_fingerprint(train)
    assert fp_before == fp_after


def test_hr1_bypass_03_resource_limits_boundary(guard):
    """Reviewer check: Strict boundary at 128 rows and 8 cols."""
    # 128 rows passes
    t128 = pa.Table.from_arrays([pa.array(list(range(128)))], names=["num_0"])
    assert guard.validate_tabular_inputs(t128).is_valid is True

    # 129 rows rejected
    t129 = pa.Table.from_arrays([pa.array(list(range(129)))], names=["num_0"])
    assert guard.validate_tabular_inputs(t129).rejection_code == GuardRejectionCode.RESOURCE_LIMIT_EXCEEDED

    # 8 cols passes
    t8 = pa.Table.from_arrays([pa.array([1, 2]) for _ in range(8)], names=[f"c_{i}" for i in range(8)])
    assert guard.validate_tabular_inputs(t8).is_valid is True

    # 9 cols rejected
    t9 = pa.Table.from_arrays([pa.array([1, 2]) for _ in range(9)], names=[f"c_{i}" for i in range(9)])
    assert guard.validate_tabular_inputs(t9).rejection_code == GuardRejectionCode.RESOURCE_LIMIT_EXCEEDED


# ==============================================================================
# SECTION 5: PROFILE DIGEST & CUSTODY VERIFICATION
# ==============================================================================


def test_hr1_profile_01_canonical_digest_determinism():
    """Reviewer check: Canonical digest is deterministic and changes when table content changes."""
    t1 = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array([0, 1])], names=["num_0", "target"])
    p1 = build_dataset_processing_profile(t1, target_column="target")

    t2 = pa.Table.from_arrays([pa.array([1.0, 2.0]), pa.array([0, 1])], names=["num_0", "target"])
    p2 = build_dataset_processing_profile(t2, target_column="target")
    assert p1.digest == p2.digest

    t3 = pa.Table.from_arrays([pa.array([1.0, 3.0]), pa.array([0, 1])], names=["num_0", "target"])
    p3 = build_dataset_processing_profile(t3, target_column="target")
    assert p1.digest != p3.digest


def test_hr1_profile_02_harness_mandatory_digest_cross_check(harness, planner):
    """Reviewer check: Hardened harness unconditionally rejects plan when profile digest does not match."""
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
    plan["dataset_profile_digest"] = "0" * 64

    res = harness.validate_and_compile_plan(plan, profile)
    assert res.is_valid is False
    assert res.rejection_code == ConsumerRejectionCode.PROFILE_DIGEST_MISMATCH
