"""Bounded Synthetic Execution Readiness and Safety Tests.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_BOUNDED_EXECUTION_READINESS1
Tests Gate 0 integrity, authentic runtime path, profile digest binding,
runtime sentinel collision vulnerability, and fold-local fit isolation.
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
from backend.automl.v6.preprocessing_compiler import DEFAULT_OPERATOR_REGISTRY, PreprocessingCompiler, ValidationStatus
from backend.automl.v6.preprocessing_executor import PreprocessingExecutor
from backend.automl.v6.modeling_executor import ModelingExecutor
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
    EXPECTED_RECIPE_REGISTRY_SHA256,
    AdapterRejectionCode,
)


@pytest.fixture
def adapter():
    return ScienceR5_1TypedAstAdapter()


@pytest.fixture
def harness():
    return ScienceR5_1ConsumerHarness()


# ==============================================================================
# SECTION 1: GATE 0 SOURCE INTEGRITY & CONTRACTS
# ==============================================================================


def test_gate0_source_integrity():
    """Verify bit-identical hashes of root contracts."""
    portfolio_path = AUTOM_PATH / "artifacts/modeling_dataset_v2/phase3/phase3c/closeout_r4/DETERMINISTIC_MODELING_PORTFOLIO_CONTRACT.json"
    manifest_path = AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_CANDIDATE_PORTFOLIO_BINDING.json"
    recipe_path = AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_RECIPE_REGISTRY.json"

    assert hashlib.sha256(portfolio_path.read_bytes()).hexdigest() == EXPECTED_PORTFOLIO_SHA256
    assert hashlib.sha256(manifest_path.read_bytes()).hexdigest() == EXPECTED_CANDIDATE_MANIFEST_SHA256
    assert hashlib.sha256(recipe_path.read_bytes()).hexdigest() == EXPECTED_RECIPE_REGISTRY_SHA256


def test_gate0_runtime_implementations_present():
    """Verify that genuine PreprocessingExecutor and ModelingExecutor exist."""
    assert hasattr(PreprocessingExecutor, "fit")
    assert hasattr(ModelingExecutor, "fit")


# ==============================================================================
# SECTION 2: PROFILE DIGEST & CUSTODY BOUNDARY
# ==============================================================================


def test_profile_digest_recomputation():
    """Verify that canonical profile digest is deterministically recomputed from profile data."""
    table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, None, 4.0]),
            pa.array(["apple", "banana", None, "apple"]),
            pa.array([0, 1, 0, 1]),
        ],
        names=["num_0", "cat_0", "target"],
    )
    prof = build_dataset_processing_profile(table, target_column="target")
    assert isinstance(prof.digest, str)
    assert len(prof.digest) == 64

    # Rebuilding from same table produces bit-identical digest
    prof_same = build_dataset_processing_profile(table, target_column="target")
    assert prof.digest == prof_same.digest


def test_consumer_harness_profile_digest_mismatch_detected(harness):
    """Verify that supplying an arbitrary or mismatched profile digest fails closed."""
    from joint_planner_r5_1 import JointShortlistPlannerR5_1
    table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, 3.0, 4.0]),
            pa.array([0, 1, 0, 1]),
        ],
        names=["num_0", "target"],
    )
    prof = build_dataset_processing_profile(table, target_column="target")
    planner = JointShortlistPlannerR5_1()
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
    plan["dataset_profile_digest"] = "f" * 64

    res = harness.validate_and_compile_plan(plan, prof, expected_profile_digest=prof.digest)
    assert res.is_valid is False
    assert res.rejection_code == ConsumerRejectionCode.PROFILE_DIGEST_MISMATCH


# ==============================================================================
# SECTION 3: RUNTIME SENTINEL COLLISION GATE (CRITICAL SCIENTIFIC SAFETY)
# ==============================================================================


def test_runtime_sentinel_collision_clean_data_succeeds(adapter):
    """Normal data without literal '__MISSING__' succeeds through PreprocessingExecutor."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, None, 4.0]),
            pa.array(["apple", None, "banana", "apple"]),
        ],
        names=["num_0", "cat_0"],
    )
    prof = build_dataset_processing_profile(train_table)
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", prof)
    assert res.is_valid is True

    fitted = PreprocessingExecutor.fit(res.program, train_table)
    tx = fitted.transform(train_table)
    assert tx.row_count == 4
    assert "cat_0___MISSING__" in tx.feature_names
    assert "cat_0_apple" in tx.feature_names
    assert "cat_0_banana" in tx.feature_names


def test_runtime_sentinel_collision_vulnerability_detected(adapter):
    """FORENSIC PROBE: When data contains literal '__MISSING__' alongside nulls,
    PreprocessingExecutor fails to detect or reject the collision, conflating observed
    data with unobserved nulls. This establishes the BLOCKED_RUNTIME_SENTINEL_SAFETY finding.
    """
    collision_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, None, 4.0]),
            pa.array(["apple", None, "__MISSING__", "banana"]),  # Row 1 is null, Row 2 is literal __MISSING__
        ],
        names=["num_0", "cat_0"],
    )
    prof = build_dataset_processing_profile(collision_table)
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", prof)
    assert res.is_valid is True

    # PreprocessingExecutor.fit currently accepts this and silently conflates them!
    fitted = PreprocessingExecutor.fit(res.program, collision_table)
    tx = fitted.transform(collision_table)
    dense = tx.to_dense_matrix()

    # Find column index for cat_0___MISSING__
    col_idx = tx.feature_names.index("cat_0___MISSING__")

    # In row 1 (null) and row 2 (literal '__MISSING__'), both have 1.0!
    assert dense[1, col_idx] == 1.0  # Null imputed as __MISSING__
    assert dense[2, col_idx] == 1.0  # Literal __MISSING__ treated as same token!
    # Proves the vulnerability: runtime does not reject sentinel collisions in data values!


def test_runtime_empty_string_conflation_vulnerability_detected(adapter):
    """FORENSIC PROBE: Empty string '' is silently replaced with '__MISSING__',
    conflating valid empty string categories with nulls.
    """
    empty_str_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["", "apple"]),  # Row 0 is empty string
        ],
        names=["num_0", "cat_0"],
    )
    prof = build_dataset_processing_profile(empty_str_table)
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", prof)

    fitted = PreprocessingExecutor.fit(res.program, empty_str_table)
    tx = fitted.transform(empty_str_table)
    dense = tx.to_dense_matrix()

    col_idx = tx.feature_names.index("cat_0___MISSING__")
    # Row 0 had empty string "", but was converted to __MISSING__!
    assert dense[0, col_idx] == 1.0


# ==============================================================================
# SECTION 4: FOLD-LOCAL FIT ISOLATION
# ==============================================================================


def test_fold_local_fit_isolation(adapter):
    """Verify that validation rows cannot alter fitted statistics."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([10.0, 20.0, 30.0]),
            pa.array(["A", "B", "A"]),
        ],
        names=["num_0", "cat_0"],
    )
    val_table = pa.Table.from_arrays(
        [
            pa.array([1000.0, 2000.0]),  # Extreme validation numbers
            pa.array(["A", "B"]),
        ],
        names=["num_0", "cat_0"],
    )
    prof = build_dataset_processing_profile(train_table)
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", prof)

    fitted = PreprocessingExecutor.fit(res.program, train_table)

    # Statistics must reflect train: mean=20, std=sqrt(((10-20)^2 + (20-20)^2 + (30-20)^2)/3) = 8.1649658
    train_tx = fitted.transform(train_table)
    val_tx = fitted.transform(val_table)

    # Transforming val_table does NOT alter train_tx
    train_tx_repeat = fitted.transform(train_table)
    np.testing.assert_array_almost_equal(train_tx.to_dense_matrix(), train_tx_repeat.to_dense_matrix())


def test_unseen_validation_category_safely_ignored(adapter):
    """Verify that unseen categories in validation are safely ignored (encoded as 0 across all levels)."""
    train_table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0]),
            pa.array(["apple", "banana"]),
        ],
        names=["num_0", "cat_0"],
    )
    val_table = pa.Table.from_arrays(
        [
            pa.array([1.0]),
            pa.array(["cherry"]),  # Unseen category 'cherry'
        ],
        names=["num_0", "cat_0"],
    )
    prof = build_dataset_processing_profile(train_table)
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", prof)

    fitted = PreprocessingExecutor.fit(res.program, train_table)
    val_tx = fitted.transform(val_table)
    dense = val_tx.to_dense_matrix()

    # In val_tx, both apple and banana columns should be 0.0
    apple_idx = val_tx.feature_names.index("cat_0_apple")
    banana_idx = val_tx.feature_names.index("cat_0_banana")
    assert dense[0, apple_idx] == 0.0
    assert dense[0, banana_idx] == 0.0
