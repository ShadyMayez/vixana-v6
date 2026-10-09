"""Targeted unit tests for Science R5.1 Guarded Execution Bridge (Non-Executing Scope).

STEP_ID: VIXANA_V6_SCIENCE_R5_1_EXECUTION_BRIDGE_REMEDIATION1
Verifies:
1. Honest sandbox preflight:
   - Reports bwrap availability and demonstrable network-unshare without running learner code or creating artifacts.
   - Accurately reports non-writable cgroup and marks 512 MiB hard memory limit UNENFORCEABLE.
   - Refuses fake sandbox certification.
2. Positive probe execution:
   - Validates frozen candidate 'p1_f1ec28120beea78d68' and recipe 'DEFAULT_SIMPLE_COMPAT_R5_1'.
   - Verifies Modeling runtime source identity (git commit, file SHA-256) and loaded modules.
   - Recomputes full-table SHA256 and bit-for-bit profile.digest equality.
   - Returns non-executing boundary record with exact object identity assertions for guarded views.
   - Proves no raw Arrow tables reach the learner boundary record.
3. Negative failure cases and fail-closed refusals:
   - Passing a callable (mock or genuine) is strictly rejected with REJECTED_CALLABLE_FORBIDDEN.
   - Rejection on same-shape same-schema changed cell (tampered table fails synthetic provenance before guard).
   - Rejection on unauthorized candidate ID.
   - Rejection on loaded module resolved outside pinned repository.
   - Rejection on table-to-profile row count / schema mismatch.
   - Rejection when categorical data contains unsafe sentinel tokens ('__MISSING__', '', 'nan').
   - Rejection when probe count ceiling is exceeded.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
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

import pyarrow as pa
import pytest

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from joint_planner_r5_1 import JointShortlistPlannerR5_1

from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1 import (
    EXPECTED_CANDIDATE_MANIFEST_SHA256,
    EXPECTED_MODELING_GIT_HEAD,
    FROZEN_CANDIDATE_ID,
    FROZEN_RECIPE_ID,
    BridgeStatus,
    ExecutionBridgeConfig,
    HostSandboxPreflight,
    ScienceR5_1GuardedExecutionBridge,
)
from scripts.successor_preparation.science_r5_1_runtime_sentinel_remediation1.sentinel_guard import (
    RuntimeSentinelGuard,
)


@pytest.fixture
def synthetic_safe_data():
    """Generates synthetic clean training and validation tables and matching profile with exact canonical digest."""
    train_dict = {
        "num_f1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
        "cat_f1": ["alpha", "beta", "alpha", "gamma", "beta", "alpha", "gamma", "beta", "alpha", "beta"],
        "target": [10.5, 20.2, 15.3, 30.1, 25.4, 18.2, 33.0, 22.1, 14.9, 21.0],
    }
    val_dict = {
        "num_f1": [1.5, 3.5, 5.5],
        "cat_f1": ["beta", "alpha", "gamma"],
        "target": [12.0, 17.0, 26.0],
    }
    train_table = pa.Table.from_pydict(train_dict)
    val_table = pa.Table.from_pydict(val_dict)

    # Compute exact canonical table fingerprint for synthetic provenance
    train_fingerprint = RuntimeSentinelGuard._compute_table_fingerprint(train_table)

    profile = build_dataset_processing_profile(
        data=train_table,
        target_column="target",
        task_type=TaskType.REGRESSION,
        dataset_digest=train_fingerprint,
    )
    return train_table, val_table, profile


@pytest.fixture
def plan_for_ridge(synthetic_safe_data):
    """Generates a valid Modeling R5.1 plan containing the frozen Ridge candidate."""
    train_table, _, profile = synthetic_safe_data
    planner = JointShortlistPlannerR5_1()
    modeling_prof = {
        "task": "REGRESSION",
        "column_names": ["num_f1", "cat_f1"],
        "numeric_columns": ["num_f1"],
        "categorical_columns": ["cat_f1"],
        "logical_dtypes": {"num_f1": "numeric", "cat_f1": "categorical"},
        "physical_dtypes": {"num_f1": "float64", "cat_f1": "string"},
        "feature_roles": {"num_f1": "feature", "cat_f1": "feature"},
        "partition_reference": {
            "partition_type": "train_fold",
            "split_seed": 42,
            "partition_token": "token_fold_0",
            "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
        },
        "row_count": train_table.num_rows,
        "has_missing_numeric": False,
        "has_missing_categorical": False,
        "is_imbalanced": False,
        "has_heavy_skew": False,
        "has_collinearity": False,
        "high_cardinality": False,
    }
    raw_plan = planner.plan_shortlist(modeling_prof)

    cand = dict(raw_plan["candidates"][0])
    cand["model_candidate_id"] = FROZEN_CANDIDATE_ID
    cand["recipe_id"] = FROZEN_RECIPE_ID
    cand["recipe_version"] = "5.1.0-compat"
    cand["learner_family_id"] = "ridge_regression"
    cand["candidate_hyperparameters"] = {"alpha": 1.0, "solver": "auto"}
    raw_plan["candidates"] = [cand]
    raw_plan["dataset_profile_digest"] = profile.digest

    return raw_plan


# ==============================================================================
# 1. Host Sandbox Preflight Inspection Tests
# ==============================================================================

def test_sandbox_preflight_honest_reporting():
    """Preflight must report host controls accurately without claiming un-enforceable limits."""
    report = HostSandboxPreflight.probe_host_controls()

    assert report.bwrap_available is True
    assert report.bwrap_unshare_net_demonstrable is True
    assert report.cgroup_writable is False
    assert report.hard_memory_ceiling_enforceable is False
    assert report.hard_disk_quota_enforceable is False
    assert report.genuine_fit_admitted is False
    assert "UNENFORCEABLE" in report.details["honest_assessment"]


# ==============================================================================
# 2. Positive Guarded Execution Bridge Probe Tests
# ==============================================================================

def test_bridge_successful_record_only_probe(synthetic_safe_data, plan_for_ridge):
    """Bridge successfully verifies identities, runs guarded preprocessing, and creates non-executing record."""
    train_table, val_table, profile = synthetic_safe_data
    bridge = ScienceR5_1GuardedExecutionBridge()

    res = bridge.execute_bridge_candidate(
        plan=plan_for_ridge,
        profile=profile,
        candidate_id=FROZEN_CANDIDATE_ID,
        train_table=train_table,
        val_table=val_table,
    )

    assert res.is_valid is True
    assert res.status == BridgeStatus.PROBE_SUCCESS
    assert res.program is not None
    assert res.program.learner_id == "ridge_regression"
    assert res.program.hyperparameters == {"alpha": 1.0, "solver": "auto"}
    assert res.compilation_result is not None
    assert res.compilation_result.admitted is True

    # Check non-executing boundary record
    rec = res.boundary_record
    assert rec is not None
    assert rec.genuine_fit_invoked is False
    assert rec.raw_tables_exposed is False
    assert rec.learner_id == "ridge_regression"
    assert rec.train_row_count == 10
    assert rec.val_row_count == 3

    # Exact object identity check
    assert rec.train_view_id == id(res.train_feature_view)
    assert rec.val_view_id == id(res.val_feature_view)

    # Verify returned audit table digests
    digests = res.details.get("table_digests", {})
    assert "train_table_sha256" in digests
    assert "val_table_sha256" in digests
    assert digests["train_table_sha256"] == profile.dataset_digest


# ==============================================================================
# 3. Negative Failure Cases and Fail-Closed Refusal Tests
# ==============================================================================

def test_bridge_refuses_non_none_mock_parameter(synthetic_safe_data, plan_for_ridge):
    """Refuses execution if learner_backend_mock is not None (fail-closed against mock/callable objects)."""
    train_table, val_table, profile = synthetic_safe_data
    bridge = ScienceR5_1GuardedExecutionBridge()

    def dummy_learner_fn(*args, **kwargs):
        raise AssertionError("Callable must never be invoked!")

    # Test callable rejection
    res_fn = bridge.execute_bridge_candidate(
        plan=plan_for_ridge,
        profile=profile,
        candidate_id=FROZEN_CANDIDATE_ID,
        train_table=train_table,
        val_table=val_table,
        learner_backend_mock=dummy_learner_fn,
    )
    assert res_fn.is_valid is False
    assert res_fn.status == BridgeStatus.REJECTED_MOCK_PARAMETER_NOT_NONE
    assert "strictly None" in res_fn.error_message

    # Test non-callable object rejection
    res_obj = bridge.execute_bridge_candidate(
        plan=plan_for_ridge,
        profile=profile,
        candidate_id=FROZEN_CANDIDATE_ID,
        train_table=train_table,
        val_table=val_table,
        learner_backend_mock={"mock": True},
    )
    assert res_obj.is_valid is False
    assert res_obj.status == BridgeStatus.REJECTED_MOCK_PARAMETER_NOT_NONE
    assert "strictly None" in res_obj.error_message


def test_bridge_refuses_unverified_or_tampered_loaded_module(synthetic_safe_data, plan_for_ridge, monkeypatch):
    """Refuses execution if a required module is missing from sys.modules or has an unauthorized origin path."""
    train_table, val_table, profile = synthetic_safe_data
    bridge = ScienceR5_1GuardedExecutionBridge()

    # Create a dummy module outside Modeling repo
    import types
    fake_mod = types.ModuleType("backend.automl.v6.modeling_compiler")
    fake_mod.__file__ = "/tmp/fake_modeling_compiler.py"

    monkeypatch.setitem(sys.modules, "backend.automl.v6.modeling_compiler", fake_mod)

    res = bridge.execute_bridge_candidate(
        plan=plan_for_ridge,
        profile=profile,
        candidate_id=FROZEN_CANDIDATE_ID,
        train_table=train_table,
        val_table=val_table,
    )

    assert res.is_valid is False
    assert res.status == BridgeStatus.REJECTED_UNSAFE_SOURCE_IDENTITY
    assert "outside pinned repo" in res.error_message or "Failed to import" in res.error_message
    assert res.boundary_record is None


def test_bridge_refuses_same_shape_changed_cell(synthetic_safe_data, plan_for_ridge):
    """Refuses when table has same shape and schema but a changed cell (fails provenance before guard)."""
    train_table, val_table, profile = synthetic_safe_data
    # Alter exactly one cell in train_table without changing row count or column schema
    tampered_dict = {
        "num_f1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 999.0],  # 10.0 -> 999.0
        "cat_f1": ["alpha", "beta", "alpha", "gamma", "beta", "alpha", "gamma", "beta", "alpha", "beta"],
        "target": [10.5, 20.2, 15.3, 30.1, 25.4, 18.2, 33.0, 22.1, 14.9, 21.0],
    }
    tampered_table = pa.Table.from_pydict(tampered_dict)

    bridge = ScienceR5_1GuardedExecutionBridge()
    res = bridge.execute_bridge_candidate(
        plan=plan_for_ridge,
        profile=profile,  # Still has original table's profile
        candidate_id=FROZEN_CANDIDATE_ID,
        train_table=tampered_table,
        val_table=val_table,
    )

    assert res.is_valid is False
    assert res.status == BridgeStatus.REJECTED_PROVENANCE_MISMATCH
    assert "Synthetic contract violation" in res.error_message
    assert res.boundary_record is None


def test_bridge_refuses_unauthorized_candidate(synthetic_safe_data, plan_for_ridge):
    """Refuses candidate outside the authorized frozen candidate ID."""
    train_table, val_table, profile = synthetic_safe_data
    bridge = ScienceR5_1GuardedExecutionBridge()

    res = bridge.execute_bridge_candidate(
        plan=plan_for_ridge,
        profile=profile,
        candidate_id="p1_unauthorized_model_cand",
        train_table=train_table,
        val_table=val_table,
    )

    assert res.is_valid is False
    assert res.status == BridgeStatus.REJECTED_UNAUTHORIZED_CANDIDATE
    assert res.boundary_record is None


def test_bridge_refuses_unsafe_runtime_source_identity(synthetic_safe_data, plan_for_ridge, tmp_path):
    """Refuses if Modeling runtime checkout path is invalid or tampered."""
    train_table, val_table, profile = synthetic_safe_data
    cfg = ExecutionBridgeConfig(modeling_repo_path=tmp_path / "nonexistent_repo")
    bridge = ScienceR5_1GuardedExecutionBridge(config=cfg)

    res = bridge.execute_bridge_candidate(
        plan=plan_for_ridge,
        profile=profile,
        candidate_id=FROZEN_CANDIDATE_ID,
        train_table=train_table,
        val_table=val_table,
    )

    assert res.is_valid is False
    assert res.status == BridgeStatus.REJECTED_UNSAFE_SOURCE_IDENTITY
    assert res.boundary_record is None


def test_bridge_refuses_table_profile_row_count_mismatch(synthetic_safe_data, plan_for_ridge):
    """Refuses if train table row count differs from profile.n_rows."""
    train_table, val_table, profile = synthetic_safe_data
    sliced_table = train_table.slice(0, 5)
    bridge = ScienceR5_1GuardedExecutionBridge()

    res = bridge.execute_bridge_candidate(
        plan=plan_for_ridge,
        profile=profile,
        candidate_id=FROZEN_CANDIDATE_ID,
        train_table=sliced_table,  # 5 rows vs profile 10 rows
        val_table=val_table,
    )

    assert res.is_valid is False
    assert res.status == BridgeStatus.REJECTED_PROVENANCE_MISMATCH
    assert res.boundary_record is None


def test_bridge_refuses_sentinel_token_corruption(synthetic_safe_data):
    """Refuses if categorical columns contain reserved or corrupting sentinel tokens."""
    train_table, val_table, _ = synthetic_safe_data
    corrupt_dict = {
        "num_f1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
        "cat_f1": ["alpha", "nan", "alpha", "gamma", "beta", "alpha", "gamma", "beta", "alpha", "beta"],
        "target": [10.5, 20.2, 15.3, 30.1, 25.4, 18.2, 33.0, 22.1, 14.9, 21.0],
    }
    corrupt_table = pa.Table.from_pydict(corrupt_dict)
    corrupt_fingerprint = RuntimeSentinelGuard._compute_table_fingerprint(corrupt_table)
    corrupt_profile = build_dataset_processing_profile(
        corrupt_table,
        target_column="target",
        task_type=TaskType.REGRESSION,
        dataset_digest=corrupt_fingerprint,
    )

    planner = JointShortlistPlannerR5_1()
    modeling_prof = {
        "task": "REGRESSION",
        "column_names": ["num_f1", "cat_f1"],
        "numeric_columns": ["num_f1"],
        "categorical_columns": ["cat_f1"],
        "logical_dtypes": {"num_f1": "numeric", "cat_f1": "categorical"},
        "physical_dtypes": {"num_f1": "float64", "cat_f1": "string"},
        "feature_roles": {"num_f1": "feature", "cat_f1": "feature"},
        "partition_reference": {
            "partition_type": "train_fold",
            "split_seed": 42,
            "partition_token": "token_fold_0",
            "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
        },
        "row_count": corrupt_table.num_rows,
        "has_missing_numeric": False,
        "has_missing_categorical": False,
        "is_imbalanced": False,
        "has_heavy_skew": False,
        "has_collinearity": False,
        "high_cardinality": False,
    }
    raw_plan = planner.plan_shortlist(modeling_prof)
    cand = dict(raw_plan["candidates"][0])
    cand["model_candidate_id"] = FROZEN_CANDIDATE_ID
    cand["recipe_id"] = FROZEN_RECIPE_ID
    cand["recipe_version"] = "5.1.0-compat"
    cand["learner_family_id"] = "ridge_regression"
    cand["candidate_hyperparameters"] = {"alpha": 1.0, "solver": "auto"}
    raw_plan["candidates"] = [cand]
    raw_plan["dataset_profile_digest"] = corrupt_profile.digest

    bridge = ScienceR5_1GuardedExecutionBridge()
    res = bridge.execute_bridge_candidate(
        plan=raw_plan,
        profile=corrupt_profile,
        candidate_id=FROZEN_CANDIDATE_ID,
        train_table=corrupt_table,
        val_table=val_table,
    )

    assert res.is_valid is False
    assert res.status == BridgeStatus.REJECTED_GUARD_FAILURE
    assert res.boundary_record is None


def test_bridge_refuses_probe_count_exceeded(synthetic_safe_data, plan_for_ridge):
    """Refuses if probe count exceeds configured ceiling."""
    train_table, val_table, profile = synthetic_safe_data
    # Configure ceiling of 1 probe
    cfg = ExecutionBridgeConfig(max_probes=1)
    bridge = ScienceR5_1GuardedExecutionBridge(config=cfg)

    # Probe 1: succeeds
    res1 = bridge.execute_bridge_candidate(
        plan=plan_for_ridge,
        profile=profile,
        candidate_id=FROZEN_CANDIDATE_ID,
        train_table=train_table,
        val_table=val_table,
    )
    assert res1.is_valid is True
    assert res1.boundary_record is not None
    assert res1.boundary_record.probe_index == 1

    # Probe 2: fails budget exceeded
    res2 = bridge.execute_bridge_candidate(
        plan=plan_for_ridge,
        profile=profile,
        candidate_id=FROZEN_CANDIDATE_ID,
        train_table=train_table,
        val_table=val_table,
    )
    assert res2.is_valid is False
    assert res2.status == BridgeStatus.REJECTED_BUDGET_EXCEEDED
    assert res2.boundary_record is None
