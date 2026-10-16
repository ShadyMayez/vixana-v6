"""No-fit qualification for the synthetic Ridge handoff; no normal worker launch."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_science_worker_no_fit_attestation1 import plan_for_ridge, synthetic_safe_data

from backend.automl.v6 import modeling_worker_child
from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1 import (
    FROZEN_CANDIDATE_ID, ScienceR5_1GuardedExecutionBridge,
)
from scripts.successor_preparation.science_r5_1_guarded_ridge_smoke_handoff1 import (
    build_guarded_ridge_request, serialize_authentic_worker_request,
    validate_guarded_ridge_request,
)
from scripts.successor_preparation.science_r5_1_resource_sandbox_remediation1 import (
    ProbeMode, ProbeRequest, RemediationOutcome, ResourceSandboxSupervisor, SandboxPolicy,
)
from scripts.successor_preparation.unified_repo_binding_v1 import verify_science_source_files


@pytest.fixture
def guarded_request(synthetic_safe_data, plan_for_ridge):
    train, val, profile = synthetic_safe_data
    result = ScienceR5_1GuardedExecutionBridge().execute_bridge_candidate(
        plan=plan_for_ridge, profile=profile, candidate_id=FROZEN_CANDIDATE_ID,
        train_table=train, val_table=val,
    )
    assert result.is_valid
    return build_guarded_ridge_request(result, profile=profile, train_table=train, val_table=val)


def test_fixed_synthetic_request_and_authentic_file_contract(guarded_request, tmp_path):
    request = guarded_request
    validate_guarded_ridge_request(request)
    assert request["candidate_id"] == FROZEN_CANDIDATE_ID
    assert request["recipe_id"] == "DEFAULT_SIMPLE_COMPAT_R5_1"
    assert request["program"]["learner_id"] == "ridge_regression"
    assert request["program"]["hyperparameters"] == {"alpha": 1.0, "solver": "auto"}
    assert request["target_column"] not in request["feature_names"]
    assert not set(request["train_row_digests"]) & set(request["val_row_digests"])
    worker = serialize_authentic_worker_request(request, tmp_path)
    assert worker["learner_id"] == "ridge_regression"
    assert worker["thread_limit"] == 1
    assert worker["train_features_path"].endswith("train_features.npy")
    assert set(worker) >= {
        "learner_id", "task_type", "hyperparameters", "seed", "thread_limit",
        "train_features_path", "train_targets_path", "eval_features_path", "output_artifact_path",
    }
    assert np.array_equal(np.load(worker["train_features_path"], allow_pickle=False), request["train_matrix"])
    assert np.array_equal(np.load(worker["train_targets_path"], allow_pickle=False), request["train_targets"])
    assert np.array_equal(np.load(worker["eval_features_path"], allow_pickle=False), request["val_matrix"])
    assert not Path(worker["output_artifact_path"]).exists()


@pytest.mark.parametrize("field,value", [
    ("candidate_id", "forged"), ("recipe_id", "forged"),
    ("profile_digest", "0" * 64), ("synthetic_only", False),
])
def test_forged_request_identity_rejected(guarded_request, field, value):
    forged = copy.deepcopy(guarded_request)
    forged[field] = value
    with pytest.raises(ValueError):
        validate_guarded_ridge_request(forged)


def test_matrix_targets_rows_and_program_cannot_be_swapped(guarded_request):
    mutations = []
    value = copy.deepcopy(guarded_request)
    value["train_matrix"][0][0] += 1
    mutations.append(value)
    value = copy.deepcopy(guarded_request)
    value["feature_names"][0] = value["target_column"]
    mutations.append(value)
    value = copy.deepcopy(guarded_request)
    value["val_row_digests"][0] = value["train_row_digests"][0]
    mutations.append(value)
    value = copy.deepcopy(guarded_request)
    value["program"]["hyperparameters"]["alpha"] = 2.0
    mutations.append(value)
    value = copy.deepcopy(guarded_request)
    value["train_targets"][0] = float("nan")
    mutations.append(value)
    value = copy.deepcopy(guarded_request)
    value["callback"] = "os.system('true')"
    mutations.append(value)
    for forged in mutations:
        with pytest.raises((ValueError, TypeError)):
            validate_guarded_ridge_request(forged)


def test_modified_synthetic_table_rejected_after_guard(synthetic_safe_data, plan_for_ridge):
    train, val, profile = synthetic_safe_data
    result = ScienceR5_1GuardedExecutionBridge().execute_bridge_candidate(
        plan=plan_for_ridge, profile=profile, candidate_id=FROZEN_CANDIDATE_ID,
        train_table=train, val_table=val,
    )
    altered = train.set_column(1, "cat_f1", pa.array(["__MISSING__", *train.column("cat_f1").to_pylist()[1:]]))
    with pytest.raises(ValueError, match="changed after guarded preprocessing"):
        build_guarded_ridge_request(result, profile=profile, train_table=altered, val_table=val)


def test_unreviewed_handoff_source_is_rejected_before_worker_launch(guarded_request, monkeypatch):
    from scripts.successor_preparation import unified_repo_binding_v1 as binding
    key = "scripts/successor_preparation/science_r5_1_guarded_ridge_smoke_handoff1/handoff.py"
    monkeypatch.setitem(binding.EXPECTED_SCIENCE_SOURCE_SHA256, key, "0" * 64)
    assert not verify_science_source_files()[0]
    result = ResourceSandboxSupervisor().run_probe(
        ProbeRequest(ProbeMode.GUARDED_RIDGE_DRY_RUN, {"request": guarded_request}),
    )
    assert result.outcome is RemediationOutcome.SECURITY_REJECTED
    assert "Science source hash mismatch" in (result.error_message or "")


def test_structurally_valid_but_unprepared_request_cannot_launch(guarded_request):
    forged = copy.deepcopy(guarded_request)
    validate_guarded_ridge_request(forged)
    result = ResourceSandboxSupervisor().run_probe(
        ProbeRequest(ProbeMode.GUARDED_RIDGE_DRY_RUN, {"request": forged}),
    )
    assert result.outcome is RemediationOutcome.SECURITY_REJECTED
    assert "not prepared" in (result.error_message or "")


def test_missing_fit_authorization_and_invalid_policy_rejected_before_launch(guarded_request, tmp_path, monkeypatch):
    request = ProbeRequest(ProbeMode.GUARDED_RIDGE_FIT, {"request": guarded_request})
    supervisor = ResourceSandboxSupervisor()
    with pytest.raises(PermissionError, match="authorization"):
        supervisor.run_probe(request)
    with pytest.raises(ValueError, match="full verified sandbox"):
        supervisor.run_probe(request, fit_authorization_id="VIXANA_V6_RIDGE_SMOKE_TEST", do_runtime_import=False)
    with pytest.raises(ValueError, match="memory_delta_bytes"):
        SandboxPolicy(memory_delta_bytes=256 * 1024 * 1024).validate()
    import scripts.successor_preparation.science_r5_1_resource_sandbox_remediation1.supervisor as supervisor_module
    monkeypatch.setattr(supervisor_module, "FIT_PERMIT_DIR", tmp_path / "artifacts/fit_permits")
    with pytest.raises(PermissionError, match="missing or outside trusted storage"):
        supervisor._claim_single_fit(guarded_request, "VIXANA_V6_RIDGE_SMOKE_TEST")


def test_real_worker_dry_run_in_existing_sandbox(guarded_request, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("no fit or prediction is permitted in handoff qualification")
    monkeypatch.setattr(modeling_worker_child, "_build_estimator", forbidden)
    evidence = ResourceSandboxSupervisor().run_probe(
        ProbeRequest(ProbeMode.GUARDED_RIDGE_DRY_RUN, {"request": guarded_request}),
    )
    assert evidence.outcome is RemediationOutcome.SUCCESS, (evidence.error_message, evidence.stderr_captured)
    assert evidence.cleaned_up_cleanly
    assert evidence.scope_evidence.enforced_memory_max == evidence.scope_evidence.baseline_memory_current + 512 * 1024 * 1024
    assert evidence.scope_evidence.enforced_memory_swap_max == 0
    assert evidence.sandbox_evidence.unshare_net_proven
    assert evidence.sandbox_evidence.unshare_pid_proven
    assert evidence.sandbox_evidence.gpu_devices_absent
    assert evidence.sandbox_evidence.dbus_absent
    assert evidence.probe_output["worker_request_contract_validated"] is True
    report = evidence.probe_output["authentic_worker_report"]
    assert report["status"] == "NO_FIT_OBSERVED_TEST_ONLY"
    assert report["fit_invoked"] is False
    assert report["predictions_generated"] is False
    assert evidence.probe_output["worker_cgroup"] == report["cgroup"]
    assert verify_science_source_files()[0]
