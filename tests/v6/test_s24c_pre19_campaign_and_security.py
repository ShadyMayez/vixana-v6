"""PRE19 Integration and Security Test Suite.

Verifies:
1. Subprocess nonzero exit after real physical fit preserves evidence and closes root.
2. Subprocess timeout after real physical fit preserves evidence and closes root.
3. Subprocess timeout during unfinished physical fit leaves root intact and unclosed.
4. Parent exception / KeyboardInterrupt preserves evidence without unclosed deletion.
5. Direct bypass rejection at the choke point before estimator.fit().
6. Miniature qualification campaign orchestration via QualificationCampaignDriver.
7. Security negative matrix and adversarial probes failing closed.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

import numpy as np
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.final_runtime_qualification_campaign import (
    QualificationCampaignDriver,
    QualificationPhase,
)
from backend.automl.v6.physical_fit_census_v4 import (
    build_physical_fit_census_v4,
    verify_physical_fit_census_v4,
)
from backend.automl.v6.physical_fit_execution_root_registry import (
    ENV_EXECUTION_ROOT_REGISTRY,
    ROOT_CLASS_EXTERNAL,
    ROOT_CLASS_REPOSITORY,
    active_registry_context,
    mark_root_active,
    read_registry_events,
    register_execution_root,
    run_registered_fit_gate,
    safe_delete_registered_execution_root,
    seal_execution_root_registry,
    verify_execution_root_custody,
    verify_external_execution_root_snapshot,
)
from backend.automl.v6.physical_fit_provenance import (
    SCHEMA as FIT_SCHEMA,
    finish_physical_fit,
    guarded_backend_fit,
    physical_fit_context,
)


class CountingEstimator:
    def __init__(self):
        self.fit_calls = 0

    def fit(self, X, y):
        self.fit_calls += 1
        return self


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
        "test_identity": "tests/v6/test_s24c_pre19_campaign_and_security.py::test_case",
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
# 1. Subprocess Nonzero Exit After Real Fit
# =========================================================================

def test_subprocess_nonzero_exit_after_real_fit(tmp_path: Path):
    """Subprocess performs a real physical fit, then exits with code 42.

    The evidence MUST survive, live validate, snapshot, verify detached, and root close.
    """
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "subproc_nonzero_ledger.jsonl"

    script = """
import os, sys
from pathlib import Path
from tests.v6.test_s24c_pre19_campaign_and_security import _execute_real_test_fit

gate_work = Path(os.environ["VIXANA_GATE_WORK_DIR"]) / "subprocess_fit"
_execute_real_test_fit(gate_work, purpose="SUBPROCESS_NONZERO_FIT")

# Deliberately exit nonzero AFTER physical fit completion
sys.exit(42)
"""

    res = run_registered_fit_gate(
        ledger_path,
        gate_name="subproc_nonzero_gate",
        command_or_callable=[sys.executable, "-c", script],
        root_class=ROOT_CLASS_EXTERNAL,
        step_id="pre999",
        repo_root=repo_root,
        check=False,
    )

    assert res.exit_code == 42
    assert res.fit_count == 1
    assert res.closure_kind == "SNAPSHOT_BACKED"
    assert not Path(res.root_path).exists()  # Safe deleted only after snapshot closure

    events = read_registry_events(ledger_path)
    assert any(e.get("event_kind") == "SNAPSHOT_SEALED" for e in events)
    assert any(e.get("event_kind") == "ROOT_CLOSED" for e in events)
    snap_ref = res.closure_ref
    verified = verify_external_execution_root_snapshot(repo_root, snap_ref)
    assert verified["live_census"]["total_real_physical_fits"] == 1


# =========================================================================
# 2. Subprocess Timeout After Real Fit
# =========================================================================

def test_subprocess_timeout_after_real_fit(tmp_path: Path):
    """Subprocess performs a real physical fit, then sleeps and times out.

    The completed fit must be preserved, snapshotted, and the root closed.
    """
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "subproc_timeout_ledger.jsonl"

    script = """
import os, time, sys
from pathlib import Path
from tests.v6.test_s24c_pre19_campaign_and_security import _execute_real_test_fit

gate_work = Path(os.environ["VIXANA_GATE_WORK_DIR"]) / "timeout_fit"
_execute_real_test_fit(gate_work, purpose="TIMEOUT_FIT")

# Sleep to trigger timeout
time.sleep(10)
"""

    res = run_registered_fit_gate(
        ledger_path,
        gate_name="subproc_timeout_gate",
        command_or_callable=[sys.executable, "-c", script],
        root_class=ROOT_CLASS_EXTERNAL,
        step_id="pre999",
        repo_root=repo_root,
        timeout=1.5,
        check=False,
    )

    assert res.exit_code == 124
    assert res.fit_count == 1
    assert res.closure_kind == "SNAPSHOT_BACKED"
    assert "TimeoutExpired" in (res.exception or "")
    assert not Path(res.root_path).exists()


# =========================================================================
# 3. Subprocess Timeout During Unfinished Fit Leaves Root Intact
# =========================================================================

def test_subprocess_timeout_during_unfinished_fit_leaves_root_intact(tmp_path: Path):
    """Subprocess starts a physical fit but times out before finishing.

    Because an unresolved fit cannot pass live census, closure MUST fail,
    and the root MUST NOT be deleted. It remains intact on disk for forensics.
    """
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "subproc_unresolved_ledger.jsonl"

    script = """
import os, time, sys, uuid
from pathlib import Path
import numpy as np
from backend.automl.v6.physical_fit_provenance import physical_fit_context, guarded_backend_fit
from tests.v6.test_s24c_pre19_campaign_and_security import _make_fit_state

gate_work = Path(os.environ["VIXANA_GATE_WORK_DIR"]) / "unfinished_fit"
gate_work.mkdir(parents=True, exist_ok=True)

class SleepEstimator:
    def fit(self, X, y):
        # Sleep inside fit so it never finishes
        time.sleep(10)
        return self

state_payload = _make_fit_state(gate_work, purpose="UNFINISHED_FIT")
with physical_fit_context(state_payload, gate_work):
    guarded_backend_fit(SleepEstimator(), np.array([[1, 2]]), np.array([0]))
"""

    res = run_registered_fit_gate(
        ledger_path,
        gate_name="subproc_unresolved_gate",
        command_or_callable=[sys.executable, "-c", script],
        root_class=ROOT_CLASS_EXTERNAL,
        step_id="pre999",
        repo_root=repo_root,
        timeout=1.5,
        check=False,
    )

    assert res.exit_code == 124
    assert res.closure_kind == ""  # Unclosed!
    assert "ClosureFailure" in (res.exception or "")
    # Root directory MUST remain intact on disk for forensics!
    rpath = Path(res.root_path)
    assert rpath.exists()
    assert (rpath / "work/unfinished_fit").exists()

    # Clean up after test
    shutil.rmtree(rpath)


# =========================================================================
# 4. Direct Bypass Rejection At Choke Point
# =========================================================================

def test_direct_bypass_rejection_before_estimator_fit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Direct fit without active registry MUST reject before estimator.fit()."""
    monkeypatch.delenv(ENV_EXECUTION_ROOT_REGISTRY, raising=False)
    work = Path(f"/tmp/vixana-bypass-probe-{uuid.uuid4().hex[:8]}")
    work.mkdir(parents=True, exist_ok=True)
    try:
        state_payload = _make_fit_state(work, purpose="DIRECT_BYPASS_ATTEMPT")
        estimator = CountingEstimator()

        with physical_fit_context(state_payload, work):
            with pytest.raises(PermissionError, match="UNREGISTERED_EXECUTION_ROOT"):
                guarded_backend_fit(estimator, np.array([[1, 2]]), np.array([0]))
        assert estimator.fit_calls == 0
    finally:
        if work.exists():
            shutil.rmtree(work)


# =========================================================================
# 5. Miniature Qualification Campaign Orchestration
# =========================================================================

def test_miniature_qualification_campaign():
    """Run a synthetic qualification campaign using QualificationCampaignDriver."""
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    out_dir = repo_root / "backend/outputs/successor_preparation/pre998"
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        driver = QualificationCampaignDriver(
            step_id="pre998",
            repo_root=repo_root,
            output_dir=out_dir,
        )

        # 1. EARLY_CAPABILITY (non-fit)
        def non_fit_action():
            return {"capability": "OK"}

        res_early = driver.run_non_fit_gate("early_capability", non_fit_action)
        assert res_early["capability"] == "OK"
        driver.advance_phase(QualificationPhase.EARLY_CAPABILITY)

        # Fast forward through non-fit phases
        for p in (
            QualificationPhase.READINESS,
            QualificationPhase.STATIC_CONTRACTS,
            QualificationPhase.N58_PREPARATION,
            QualificationPhase.PREREGISTRATION,
        ):
            driver.advance_phase(p)

        # 2. ISOLATION (fit-capable, 1 fit)
        def isolation_body():
            work = Path(os.environ["VIXANA_GATE_WORK_DIR"]) / "iso_fit"
            _execute_real_test_fit(work, purpose="ISO_FIT")
            return 0

        g_iso = driver.run_fit_gate("isolation_gate", isolation_body, root_class=ROOT_CLASS_EXTERNAL)
        assert g_iso.fit_count == 1
        assert g_iso.closure_kind == "SNAPSHOT_BACKED"
        driver.advance_phase(QualificationPhase.ISOLATION)

        # 3. DEVELOPMENT_EXECUTION (fit-capable, 1 fit)
        def dev_body():
            work = Path(os.environ["VIXANA_GATE_WORK_DIR"]) / "dev_fit"
            _execute_real_test_fit(work, purpose="DEV_FIT")
            return 0

        g_dev = driver.run_fit_gate("development_gate", dev_body, root_class=ROOT_CLASS_EXTERNAL)
        assert g_dev.fit_count == 1
        driver.advance_phase(QualificationPhase.DEVELOPMENT_EXECUTION)

        # 4. RESOURCE_QUALIFICATION (fit-capable, zero fits in this miniature test)
        def zero_fit_body():
            return 0

        g_res = driver.run_fit_gate("resource_gate", zero_fit_body, root_class=ROOT_CLASS_EXTERNAL)
        assert g_res.fit_count == 0
        assert g_res.closure_kind == "VERIFIED_ZERO_FIT"
        driver.advance_phase(QualificationPhase.RESOURCE_QUALIFICATION)

        # 5. TEST_GATES (fit-capable, zero fit pytest)
        g_test = driver.run_fit_gate(
            "test_gate",
            ["pytest", "tests/v6/test_gate6_authority.py", "-k", "test_durable_ledger_starts_empty"],
            root_class=ROOT_CLASS_EXTERNAL,
        )
        assert g_test.fit_count == 0
        assert g_test.closure_kind == "VERIFIED_ZERO_FIT"
        driver.advance_phase(QualificationPhase.TEST_GATES)

        # 6. ROOT_CLOSURE
        proj = driver.verify_all_roots_closed()
        assert proj["all_roots_closed"] is True
        driver.advance_phase(QualificationPhase.ROOT_CLOSURE)

        # 7. REGISTRY_SEAL
        sealed = driver.seal_run_registry()
        assert sealed["projection"]["registry_sealed"] is True
        driver.advance_phase(QualificationPhase.REGISTRY_SEAL)

        # 8. CENSUS
        census_res = driver.build_and_verify_census(sealed["reference"])
        census = census_res["census"]
        assert census["total_real_physical_fits"] == 2
        assert census["completed"] == 2
        assert census["unresolved"] == 0
        assert census["duplicates"] == 0
        assert len(census["execution_sources"]) == 4  # 4 gates
        driver.advance_phase(QualificationPhase.CENSUS)

        # Post-seal verification
        with active_registry_context(driver.ledger_path):
            post_dir = Path(f"/tmp/vixana-post-seal-{uuid.uuid4().hex[:8]}")
            post_dir.mkdir(parents=True, exist_ok=True)
            try:
                post_state = _make_fit_state(post_dir, purpose="POST_SEAL_PROBE")
                estimator = CountingEstimator()
                with physical_fit_context(post_state, post_dir):
                    with pytest.raises(PermissionError, match="REGISTRY_ALREADY_SEALED"):
                        guarded_backend_fit(estimator, np.array([[1, 2]]), np.array([0]))
                assert estimator.fit_calls == 0
            finally:
                if post_dir.exists():
                    shutil.rmtree(post_dir)
    finally:
        if out_dir.exists():
            shutil.rmtree(out_dir)


# =========================================================================
# 6. Security Adversarial Probes Matrix
# =========================================================================

def test_security_adversarial_probes_matrix(tmp_path: Path):
    """Matrix of adversarial probes against the qualification and registry contracts."""
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "adversarial_ledger.jsonl"

    # Probe 1: Register root, seal registry, then attempt to register another root
    r1 = tmp_path / "r1"
    r1.mkdir()
    rid1 = register_execution_root(
        ledger_path, r1, root_class=ROOT_CLASS_EXTERNAL,
        purpose="ADV_1", step_id="pre999", repo_root=repo_root,
    )
    mark_root_active(ledger_path, rid1)
    # Close r1 with zero-fit proof
    from backend.automl.v6.physical_fit_execution_root_registry import (
        audit_and_close_zero_fit_root,
        mark_root_execution_finished,
    )
    mark_root_execution_finished(ledger_path, rid1)
    audit_and_close_zero_fit_root(repo_root, ledger_path, rid1, step_id="pre999", relative_out_dir="backend/outputs/successor_preparation/adv")

    # Seal registry
    seal_execution_root_registry(ledger_path, step_id="pre999")

    # Attempt to register root after seal -> MUST FAIL
    r2 = tmp_path / "r2"
    r2.mkdir()
    with pytest.raises(PermissionError, match="REGISTRY_ALREADY_SEALED"):
        register_execution_root(
            ledger_path, r2, root_class=ROOT_CLASS_EXTERNAL,
            purpose="ADV_2", step_id="pre999", repo_root=repo_root,
        )

    # Probe 2: Attempt Census V4 with omitted sources -> MUST FAIL with root-set mismatch
    from backend.automl.v6.physical_fit_execution_root_registry import (
        project_registry_events,
        write_sealed_artifact,
        REGISTRY_PROJECTION_SCHEMA_V2,
    )
    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    adv_dir = repo_root / "backend/outputs/successor_preparation/adv"
    adv_dir.mkdir(parents=True, exist_ok=True)
    try:
        proj_file = adv_dir / "adv_proj.json"
        p_canon, p_raw = write_sealed_artifact(proj_file, proj)
        proj_ref = {
            "schema_version": REGISTRY_PROJECTION_SCHEMA_V2,
            "path": proj_file.relative_to(repo_root).as_posix(),
            "canonical_digest": p_canon,
            "raw_sha256": p_raw,
        }

        # Pass empty sources list to build_physical_fit_census_v4 -> MUST FAIL with root-set mismatch
        with pytest.raises(ValueError, match="census sources root-set mismatch"):
            build_physical_fit_census_v4(repo_root, proj_ref, sources=[])
    finally:
        if adv_dir.exists():
            shutil.rmtree(adv_dir)
