"""Synthetic-only authentic worker attestation; no estimator or prediction calls."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import pyarrow as pa

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction"))

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from scripts.successor_preparation.science_r5_1_runtime_sentinel_remediation1.sentinel_guard import RuntimeSentinelGuard
from joint_planner_r5_1 import JointShortlistPlannerR5_1

from backend.automl.v6 import modeling_worker_child as authentic_worker
from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1 import (
    FROZEN_CANDIDATE_ID,
    FROZEN_RECIPE_ID,
    ScienceR5_1GuardedExecutionBridge,
)
from scripts.successor_preparation.science_r5_1_resource_sandbox_remediation1 import (
    ProbeMode,
    ProbeRequest,
    RemediationOutcome,
    ResourceSandboxSupervisor,
)
from scripts.successor_preparation.science_r5_1_worker_attestation1 import (
    build_synthetic_attestation_request,
    validate_attestation_envelope,
)
from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.contracts import EXPECTED_MODULE_SHA256


@pytest.fixture
def synthetic_safe_data():
    train = pa.Table.from_pydict({
        "num_f1": [float(i) for i in range(1, 11)],
        "cat_f1": ["alpha", "beta", "alpha", "gamma", "beta", "alpha", "gamma", "beta", "alpha", "beta"],
        "target": [10.5, 20.2, 15.3, 30.1, 25.4, 18.2, 33.0, 22.1, 14.9, 21.0],
    })
    val = pa.Table.from_pydict({
        "num_f1": [1.5, 3.5, 5.5],
        "cat_f1": ["beta", "alpha", "gamma"],
        "target": [12.0, 17.0, 26.0],
    })
    profile = build_dataset_processing_profile(
        data=train, target_column="target", task_type=TaskType.REGRESSION,
        dataset_digest=RuntimeSentinelGuard._compute_table_fingerprint(train),
    )
    return train, val, profile


@pytest.fixture
def plan_for_ridge(synthetic_safe_data):
    train, _, profile = synthetic_safe_data
    raw_plan = JointShortlistPlannerR5_1().plan_shortlist({
        "task": "REGRESSION",
        "column_names": ["num_f1", "cat_f1"],
        "numeric_columns": ["num_f1"],
        "categorical_columns": ["cat_f1"],
        "logical_dtypes": {"num_f1": "numeric", "cat_f1": "categorical"},
        "physical_dtypes": {"num_f1": "float64", "cat_f1": "string"},
        "feature_roles": {"num_f1": "feature", "cat_f1": "feature"},
        "partition_reference": {
            "partition_type": "train_fold", "split_seed": 42, "partition_token": "token_fold_0",
            "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
        },
        "row_count": train.num_rows,
        "has_missing_numeric": False,
        "has_missing_categorical": False,
        "is_imbalanced": False,
        "has_heavy_skew": False,
        "has_collinearity": False,
        "high_cardinality": False,
    })
    candidate = dict(raw_plan["candidates"][0])
    candidate.update({
        "model_candidate_id": FROZEN_CANDIDATE_ID,
        "recipe_id": FROZEN_RECIPE_ID,
        "recipe_version": "5.1.0-compat",
        "learner_family_id": "ridge_regression",
        "candidate_hyperparameters": {"alpha": 1.0, "solver": "auto"},
    })
    raw_plan["candidates"] = [candidate]
    raw_plan["dataset_profile_digest"] = profile.digest
    return raw_plan


@pytest.fixture
def guarded_result(synthetic_safe_data, plan_for_ridge):
    train_table, val_table, profile = synthetic_safe_data
    result = ScienceR5_1GuardedExecutionBridge().execute_bridge_candidate(
        plan=plan_for_ridge, profile=profile, candidate_id=FROZEN_CANDIDATE_ID,
        train_table=train_table, val_table=val_table,
    )
    assert result.is_valid and result.compilation_result.admitted
    return result


@pytest.fixture
def attestation(synthetic_safe_data, guarded_result):
    return build_synthetic_attestation_request(guarded_result, profile=synthetic_safe_data[2])


def test_builder_rejects_unbound_profile(synthetic_safe_data, guarded_result):
    profile = synthetic_safe_data[2]
    forged = SimpleNamespace(dataset_digest=profile.dataset_digest, digest="0" * 64)
    with pytest.raises(ValueError, match="profile is not bound"):
        build_synthetic_attestation_request(guarded_result, profile=forged)


def test_closed_request_and_invalid_bindings_rejected(attestation):
    validate_attestation_envelope(attestation)
    mutations = (
        ("candidate_id", "forged"), ("recipe_id", "forged"),
        ("profile_digest", "forged"), ("synthetic_only", False),
    )
    for field, value in mutations:
        forged = copy.deepcopy(attestation)
        forged[field] = value
        with pytest.raises((ValueError, RuntimeError)):
            authentic_worker.execute_no_fit_attestation(forged)
    forged = copy.deepcopy(attestation)
    forged["program"]["hyperparameters"]["alpha"] = 2.0
    with pytest.raises(ValueError, match="digest|candidate"):
        authentic_worker.execute_no_fit_attestation(forged)
    forged = copy.deepcopy(attestation)
    forged["train_view"]["feature_names"] = ["forged"]
    with pytest.raises(ValueError):
        authentic_worker.execute_no_fit_attestation(forged)
    forged = copy.deepcopy(attestation)
    forged["val_table_sha256"] = forged["train_table_sha256"]
    with pytest.raises(ValueError, match="coincide"):
        validate_attestation_envelope(forged)
    forged = copy.deepcopy(attestation)
    forged["arbitrary_callback"] = "os.system('true')"
    with pytest.raises(ValueError, match="unexpected"):
        validate_attestation_envelope(forged)


def test_unsandboxed_authentic_worker_fails_closed_without_fit(attestation, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("estimator construction is forbidden")
    monkeypatch.setattr(authentic_worker, "_build_estimator", forbidden)
    with pytest.raises(RuntimeError, match="transient-scope"):
        authentic_worker.execute_no_fit_attestation(attestation)
    child = subprocess.run(
        ["/srv/vixana/backend/.venv312/bin/python3", "-m", "backend.automl.v6.modeling_worker_child",
         "--no-fit-attestation"],
        input=json.dumps(attestation), capture_output=True, text=True, timeout=15,
    )
    assert child.returncode != 0
    assert "transient-scope" in child.stderr
    assert not child.stdout.strip()


def test_authentic_worker_under_verified_scope(attestation):
    supervisor = ResourceSandboxSupervisor()
    request = ProbeRequest(ProbeMode.NO_FIT_ATTESTATION, {"attestation": attestation})
    evidence = supervisor.run_probe(request)
    assert evidence.outcome is RemediationOutcome.SUCCESS, (
        evidence.error_message, evidence.probe_output.get("status"),
        evidence.probe_output.get("authentic_worker_report"), evidence.sandbox_evidence,
    )
    assert evidence.cleaned_up_cleanly
    assert evidence.scope_evidence is not None
    assert evidence.scope_evidence.enforced_memory_max == (
        evidence.scope_evidence.baseline_memory_current + 512 * 1024 * 1024)
    assert evidence.scope_evidence.enforced_memory_swap_max == 0
    assert evidence.scope_evidence.tasks_max == 128
    assert evidence.sandbox_evidence is not None
    assert evidence.sandbox_evidence.unshare_net_proven
    assert evidence.sandbox_evidence.unshare_pid_proven
    assert evidence.sandbox_evidence.gpu_devices_absent
    assert evidence.sandbox_evidence.dbus_absent
    report = evidence.probe_output["authentic_worker_report"]
    assert report["status"] == "NO_FIT_OBSERVED_TEST_ONLY"
    assert report["production_receipt"] is False
    assert report["worker_source_sha256"] == EXPECTED_MODULE_SHA256["backend.automl.v6.modeling_worker_child"]
    assert report["worker_source_path"] == str(Path(authentic_worker.__file__).resolve())
    assert report["fit_invoked"] is False
    assert report["estimator_constructed"] is False
    assert report["predictions_generated"] is False


def test_attestation_cannot_disable_runtime_source_check(attestation):
    supervisor = ResourceSandboxSupervisor()
    request = ProbeRequest(ProbeMode.NO_FIT_ATTESTATION, {"attestation": attestation})
    with pytest.raises(ValueError, match="full verified sandbox"):
        supervisor.run_probe(request, do_runtime_import=False)
    with pytest.raises(ValueError, match="full verified sandbox"):
        supervisor.run_probe(request, initial_cap_override=64 * 1024 * 1024)


def test_normal_worker_cli_contract_is_preserved_without_fit(tmp_path, monkeypatch, capsys):
    expected = {"status": "SYNTHETIC_STUB_ONLY", "schema_version": authentic_worker.WORKER_CHILD_SCHEMA_VERSION}
    request_path = tmp_path / "request.json"
    response_path = tmp_path / "response.json"
    request_path.write_text("{}", encoding="utf-8")
    def stubbed_normal_path(path):
        assert path == request_path
        return expected
    def forbidden(*args, **kwargs):
        raise AssertionError("estimator construction is forbidden")
    monkeypatch.setattr(authentic_worker, "execute_worker_from_file", stubbed_normal_path)
    monkeypatch.setattr(authentic_worker, "_build_estimator", forbidden)
    monkeypatch.setattr("sys.argv", [
        "modeling_worker_child.py", "--request-path", str(request_path),
        "--response-path", str(response_path),
    ])
    assert authentic_worker.main() == 0
    assert json.loads(response_path.read_text(encoding="utf-8")) == expected
    assert json.loads(capsys.readouterr().out) == expected
