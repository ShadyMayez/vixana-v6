"""TDD test suite for G6-S24C-PRE18: Qualification Fit-Gate Orchestration Closure.

Tests:
1. Escape rejection before fit: fit in unregistered external/repo directory is rejected.
2. Zero-fit gate closure: verified zero-fit proof and safe cleanup.
3. Nonzero exit preservation: fits executed before gate failure are durably captured.
4. External real-fit gate: snapshot capture, detached verification, safe cleanup.
5. Repository real-fit gate: repository tree manifest seal, disk retention.
6. Multi-gate accounting and Census V4 completeness: exact 1-to-1 root-set closure.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import uuid
from typing import Any

import numpy as np
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.physical_fit_census_v4 import (
    CENSUS_SCHEMA_V4,
    build_physical_fit_census_v4,
    parse_physical_fit_census_v4,
    verify_physical_fit_census_v4,
)
from backend.automl.v6.physical_fit_execution_root_registry import (
    REGISTRY_PROJECTION_SCHEMA_V2,
    ROOT_CLASS_EXTERNAL,
    ROOT_CLASS_REPOSITORY,
    RegisteredFitGateResult,
    active_registry_context,
    project_registry_events,
    read_registry_events,
    run_registered_fit_gate,
    seal_execution_root_registry,
    verify_execution_root_custody,
)
from backend.automl.v6.physical_fit_provenance import (
    SCHEMA as FIT_SCHEMA,
    finish_physical_fit,
    guarded_backend_fit,
    physical_fit_context,
)
from backend.automl.v6.sealed_artifact import write_sealed_artifact


class CountingEstimator:
    def __init__(self):
        self.fit_calls = 0

    def fit(self, X, y):
        self.fit_calls += 1
        return self


@pytest.fixture(autouse=True)
def cleanup_pre999():
    yield
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    test_out = repo_root / "backend/outputs/successor_preparation/pre999"
    if test_out.exists():
        shutil.rmtree(test_out, ignore_errors=True)


def _make_fit_state(work_dir: Path, purpose: str = "TEST_FIT") -> dict[str, Any]:
    fit_id = uuid.uuid4().hex
    return {
        "schema_version": FIT_SCHEMA,
        "provenance_class": "TEST_ONLY_DIRECT_FIT",
        "phase": "STARTED",
        "dataset_role": "DEVELOPMENT_TEST",
        "nonconfirmatory": True,
        "scientific_authority": False,
        "scientific_evidence": False,
        "fit_identity": fit_id,
        "nonce": uuid.uuid4().hex,
        "request_identity": "req_" + fit_id[:8],
        "input_identity": "inp_" + fit_id[:8],
        "learner_identity": "lrn_" + fit_id[:8],
        "model_configuration_identity": "cfg_" + fit_id[:8],
        "work_dir_identity": str(work_dir.resolve(strict=False)),
        "worker_source_sha256": "0" * 64,
        "worker_pid": os.getpid(),
        "worker_start_token": 1,
        "test_run_id": "test_run_" + fit_id[:8],
        "test_identity": "tests/v6/test_s24c_pre18_fit_gate_runner.py::test_case",
        "purpose": purpose,
        "worker_execution_mode": "DIRECT_ADAPTER",
        "gate6_started_receipt_digest": None,
        "terminal_outcome": None,
        "fit_finish_timestamp_ns": None,
        "failure_classification": None,
        "model_artifact_path": None,
        "model_artifact_sha256": None,
        "prediction_artifact_path": None,
        "prediction_artifact_sha256": None,
        "terminal_reporter": None,
    }


def _execute_real_test_fit(work_dir: Path, purpose: str = "TEST_FIT") -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    state_payload = _make_fit_state(work_dir, purpose=purpose)
    estimator = CountingEstimator()
    X = np.array([[1.0, 2.0], [3.0, 4.0]])
    y = np.array([0, 1])

    with physical_fit_context(state_payload, work_dir) as state:
        guarded_backend_fit(estimator, X, y)
        finish_physical_fit(state, "COMPLETED")
        return dict(state["base"])


# =========================================================================
# 1. Escape Rejection Before Fit
# =========================================================================

def test_gate_runner_escape_rejection_before_fit(tmp_path: Path):
    """Attempting a fit in an unregistered directory while gate is running MUST reject fail-closed."""
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "escape_rejection_ledger.jsonl"
    unregistered_tmp = Path(f"/tmp/vixana-unreg-{uuid.uuid4().hex[:12]}")
    unregistered_tmp.mkdir(parents=True, exist_ok=True)

    try:
        def gate_body():
            # Current process is inside registered gate root
            estimator = CountingEstimator()
            bad_state = _make_fit_state(unregistered_tmp, purpose="ESCAPE_FIT")
            with physical_fit_context(bad_state, unregistered_tmp):
                with pytest.raises(PermissionError, match="UNREGISTERED_EXTERNAL_EXECUTION_ROOT"):
                    guarded_backend_fit(estimator, np.array([[1, 2]]), np.array([0]))
            assert estimator.fit_calls == 0
            return 0

        res = run_registered_fit_gate(
            ledger_path,
            gate_name="escape_rejection_gate",
            command_or_callable=gate_body,
            root_class=ROOT_CLASS_EXTERNAL,
            step_id="pre999",
            repo_root=repo_root,
        )
        assert res.exit_code == 0
        assert res.fit_count == 0
        assert res.closure_kind == "VERIFIED_ZERO_FIT"
        assert not Path(res.root_path).exists()
    finally:
        if unregistered_tmp.exists():
            shutil.rmtree(unregistered_tmp)


# =========================================================================
# 2. Zero-Fit Gate Closure
# =========================================================================

def test_gate_runner_zero_fit_closure(tmp_path: Path):
    """Gate with zero fits produces a valid zero-fit proof and cleans up external root."""
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "zero_fit_ledger.jsonl"

    def no_fit_body():
        # Do some work but no fits
        x = 1 + 1
        return x == 2

    res = run_registered_fit_gate(
        ledger_path,
        gate_name="zero_fit_test_gate",
        command_or_callable=no_fit_body,
        root_class=ROOT_CLASS_EXTERNAL,
        step_id="pre999",
        repo_root=repo_root,
    )
    assert res.exit_code == 0
    assert res.fit_count == 0
    assert res.closure_kind == "VERIFIED_ZERO_FIT"
    assert "path" in res.closure_ref
    assert not Path(res.root_path).exists()

    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    entry = proj["roots"][res.root_id]
    assert entry["closure_state"] == "CLOSED"
    assert entry["closure_kind"] == "VERIFIED_ZERO_FIT"


# =========================================================================
# 3. Nonzero Exit Preservation
# =========================================================================

def test_gate_runner_nonzero_exit_preservation(tmp_path: Path):
    """Fits executed before a gate failure MUST be captured and root closed; exit_code preserved."""
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "nonzero_exit_ledger.jsonl"

    def failing_gate_body():
        # 1. Execute a real fit inside gate work directory
        gate_work = Path(os.environ["VIXANA_GATE_WORK_DIR"])
        _execute_real_test_fit(gate_work / "fit_before_fail", purpose="FAILING_GATE_FIT")
        # 2. Raise an error / fail
        raise RuntimeError("simulated gate failure after physical fit")

    res = run_registered_fit_gate(
        ledger_path,
        gate_name="failing_gate",
        command_or_callable=failing_gate_body,
        root_class=ROOT_CLASS_EXTERNAL,
        step_id="pre999",
        repo_root=repo_root,
        check=False,
    )
    assert res.exit_code == 1
    assert res.fit_count == 1
    assert res.closure_kind == "SNAPSHOT_BACKED"
    assert res.exception is not None
    assert "simulated gate failure after physical fit" in res.exception
    assert not Path(res.root_path).exists()

    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    entry = proj["roots"][res.root_id]
    assert entry["closure_state"] == "CLOSED"
    assert entry["closure_kind"] == "SNAPSHOT_BACKED"


# =========================================================================
# 4. External Real-Fit Gate
# =========================================================================

def test_gate_runner_external_real_fit_snapshot(tmp_path: Path):
    """External gate with real fits captures snapshot, detached-verifies, and cleans up /tmp."""
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "external_real_fit_ledger.jsonl"

    def external_fit_body():
        gate_work = Path(os.environ["VIXANA_GATE_WORK_DIR"])
        _execute_real_test_fit(gate_work / "ext_fit_1", purpose="EXT_FIT_1")
        _execute_real_test_fit(gate_work / "ext_fit_2", purpose="EXT_FIT_2")
        return 0

    res = run_registered_fit_gate(
        ledger_path,
        gate_name="ext_fit_gate",
        command_or_callable=external_fit_body,
        root_class=ROOT_CLASS_EXTERNAL,
        step_id="pre999",
        repo_root=repo_root,
    )
    assert res.exit_code == 0
    assert res.fit_count == 2
    assert res.closure_kind == "SNAPSHOT_BACKED"
    assert not Path(res.root_path).exists()

    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    entry = proj["roots"][res.root_id]
    assert entry["closure_state"] == "CLOSED"
    assert entry["closure_kind"] == "SNAPSHOT_BACKED"
    assert entry["lifecycle_state"] == "CLOSED"


# =========================================================================
# 5. Repository Real-Fit Gate
# =========================================================================

def test_gate_runner_repository_real_fit_manifest(tmp_path: Path):
    """Repository gate with real fits seals manifest, retains repository tree on disk."""
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "repo_real_fit_ledger.jsonl"

    def repo_fit_body():
        gate_work = Path(os.environ["VIXANA_GATE_WORK_DIR"])
        _execute_real_test_fit(gate_work / "repo_fit_1", purpose="REPO_FIT_1")
        return 0

    res = run_registered_fit_gate(
        ledger_path,
        gate_name="repo_fit_gate",
        command_or_callable=repo_fit_body,
        root_class=ROOT_CLASS_REPOSITORY,
        step_id="pre999",
        repo_root=repo_root,
    )
    assert res.exit_code == 0
    assert res.fit_count == 1
    assert res.closure_kind == "REPOSITORY_TREE_SEALED"
    assert Path(res.root_path).exists()

    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    entry = proj["roots"][res.root_id]
    assert entry["closure_state"] == "CLOSED"
    assert entry["closure_kind"] == "REPOSITORY_TREE_SEALED"


# =========================================================================
# 6. Multi-Gate Accounting & Census V4 Completeness
# =========================================================================

def test_gate_runner_multi_gate_accounting_and_census(tmp_path: Path):
    """Multiple gates in one ledger seal globally and produce 100% complete Census V4."""
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "multi_gate_ledger.jsonl"

    # Gate 1: Zero fits
    res1 = run_registered_fit_gate(
        ledger_path,
        gate_name="multi_gate_1_zero",
        command_or_callable=lambda: 0,
        root_class=ROOT_CLASS_EXTERNAL,
        step_id="pre999",
        repo_root=repo_root,
    )
    assert res1.fit_count == 0

    # Gate 2: External with 2 fits
    def body2():
        w = Path(os.environ["VIXANA_GATE_WORK_DIR"])
        _execute_real_test_fit(w / "mfit_1", purpose="MULTI_1")
        _execute_real_test_fit(w / "mfit_2", purpose="MULTI_2")
        return 0

    res2 = run_registered_fit_gate(
        ledger_path,
        gate_name="multi_gate_2_ext",
        command_or_callable=body2,
        root_class=ROOT_CLASS_EXTERNAL,
        step_id="pre999",
        repo_root=repo_root,
    )
    assert res2.fit_count == 2

    # Gate 3: Repository with 1 fit
    def body3():
        w = Path(os.environ["VIXANA_GATE_WORK_DIR"])
        _execute_real_test_fit(w / "mfit_3", purpose="MULTI_3")
        return 0

    res3 = run_registered_fit_gate(
        ledger_path,
        gate_name="multi_gate_3_repo",
        command_or_callable=body3,
        root_class=ROOT_CLASS_REPOSITORY,
        step_id="pre999",
        repo_root=repo_root,
    )
    assert res3.fit_count == 1

    # Seal global registry
    proj = seal_execution_root_registry(ledger_path, step_id="pre999")
    assert proj["registry_sealed"] is True
    assert set(proj["registered_root_ids"]) == {res1.root_id, res2.root_id, res3.root_id}

    # Write registry projection artifact
    reg_dir = repo_root / f"backend/outputs/successor_preparation/pre18/roots/test_reg_{uuid.uuid4().hex[:8]}"
    reg_dir.mkdir(parents=True, exist_ok=True)
    try:
        reg_file = reg_dir / "multi_gate_reg_proj.json"
        reg_digest, reg_raw = write_sealed_artifact(reg_file, proj)
        reg_ref = {
            "schema_version": REGISTRY_PROJECTION_SCHEMA_V2,
            "path": reg_file.relative_to(repo_root).as_posix(),
            "canonical_digest": reg_digest,
            "raw_sha256": reg_raw,
        }

        # Build Census V4
        census = build_physical_fit_census_v4(repo_root, reg_ref)
        assert census["total_real_physical_fits"] == 3
        assert len(census["execution_sources"]) == 3
        assert {s["root_id"] for s in census["execution_sources"]} == {res1.root_id, res2.root_id, res3.root_id}
        assert len(census["fits"]) == 3
        assert census["unresolved"] == 0
        assert census["duplicates"] == 0
        assert census["unprovenanced"] == 0
        assert census["unknown_artifacts"] == 0
    finally:
        if reg_dir.exists():
            shutil.rmtree(reg_dir)


def test_gate_runner_subprocess_pytest_execution(tmp_path: Path):
    """Subprocess running pytest automatically inherits basetemp and closes root."""
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "subprocess_ledger.jsonl"

    res = run_registered_fit_gate(
        ledger_path,
        gate_name="subproc_pytest_gate",
        command_or_callable=[
            "pytest",
            "tests/v6/test_s24c_pre18_fit_gate_runner.py",
            "-k", "test_gate_runner_zero_fit_closure",
            "-q",
        ],
        root_class=ROOT_CLASS_EXTERNAL,
        step_id="pre18_unit_tests",
        repo_root=repo_root,
    )
    assert res.exit_code == 0
    assert res.fit_count == 0
    assert res.closure_kind == "VERIFIED_ZERO_FIT"
    assert not Path(res.root_path).exists()

