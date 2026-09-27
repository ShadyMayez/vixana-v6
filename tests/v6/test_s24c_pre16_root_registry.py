"""PRE16 Execution-Root Closure Registry, Capture-Before-Delete, Census V3, and Qualification V5 Tests."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import runpy
import shutil
import uuid
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from backend.automl.v6.external_execution_root_snapshot import (
    SNAPSHOT_SCHEMA_V1,
    capture_external_execution_root,
    verify_external_execution_root_snapshot,
)
from backend.automl.v6.final_runtime_qualification_lineage import (
    BOOTSTRAP,
    FAILURE_SCHEMA,
    LINEAGE_SCHEMA,
    REMEDIATION_SCHEMA,
    _safe_ref,
    build_bootstrap_events,
    parse_qualification_lineage_json,
    verify_qualification_lineage,
)
from backend.automl.v6.final_runtime_qualification_v2 import (
    COUNT_KEYS,
    build_physical_fit_census_v1,
)
from backend.automl.v6.final_runtime_qualification_v5 import (
    CURRENT_EVIDENCE_NAMES,
    QUALIFICATION_SCHEMA_V5,
    build_final_runtime_qualification_v5,
    parse_final_runtime_qualification_v5,
    verify_final_runtime_qualification_v5,
)
from backend.automl.v6.final_scientific_specification import (
    FREEZE_RECORD_SCHEMA_V5,
    QUALIFICATION_SCHEMA_V5,
    SCIENTIFIC_SPEC_SCHEMA_V5,
    canonical_digest,
    parse_freeze_record_v5,
    parse_scientific_spec_v5,
    read_scientific_reference,
    scientific_treatment_digest_v5,
    verify_freeze_record_bindings_v5,
    verify_scientific_bindings,
)
from backend.automl.v6.physical_fit_census_v3 import (
    CENSUS_SCHEMA_V3,
    REPOSITORY_EXECUTION_ROOT,
    SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT,
    VERIFIED_ZERO_FIT_ROOT,
    build_physical_fit_census_v3,
    parse_physical_fit_census_v3,
    repository_execution_source,
    sealed_external_execution_source,
    verified_zero_fit_execution_source,
    verify_physical_fit_census_v3,
)
from backend.automl.v6.physical_fit_execution_root_registry import (
    ENV_EXECUTION_ROOT_REGISTRY,
    REGISTRY_EVENT_SCHEMA,
    REGISTRY_PROJECTION_SCHEMA,
    ZERO_FIT_PROOF_SCHEMA,
    append_registry_event,
    audit_and_close_zero_fit_root,
    capture_and_close_snapshot_root,
    mark_root_active,
    mark_root_execution_finished,
    mark_root_live_validated,
    project_registry_events,
    read_registry_events,
    register_execution_root,
    safe_delete_registered_execution_root,
    verify_execution_root_registry,
    verify_external_root_custody,
    verify_ledger_events_integrity,
    write_sealed_artifact,
)
from backend.automl.v6.physical_fit_provenance import (
    SCHEMA as FIT_SCHEMA,
    _base,
    guarded_backend_fit,
    physical_fit_context,
)
from backend.automl.v6.runtime_source_identity import build_runtime_source_manifest

SOURCE_ROOT = Path(__file__).resolve().parents[2]


class DummyEstimator:
    def __init__(self):
        self.fitted = False

    def fit(self, X, y):
        self.fitted = True
        return self


def _write_completed_fit(work_dir: Path, purpose: str, root_id: str, fit_id: str | None = None) -> None:
    work_dir.mkdir(parents=True, exist_ok=True)
    fit_id = fit_id or uuid.uuid4().hex
    state_start = _base(
        work_dir=work_dir, schema=FIT_SCHEMA, fit_identity=fit_id,
        nonce="n" + fit_id[:8], test_run_id="run_" + fit_id[:8], test_identity="test_" + fit_id[:8],
        purpose=purpose, worker_execution_mode="DIRECT_ADAPTER", request_identity="req_" + fit_id[:8],
        input_identity="inp_" + fit_id[:8], learner_identity="lrn_" + fit_id[:8],
        model_configuration_identity="cfg_" + fit_id[:8], dataset_role="DEVELOPMENT_TEST"
    )
    state_start["execution_root_id"] = root_id
    state_start["fit_start_timestamp_ns"] = 1000
    (work_dir / "test_only_fit_started.json").write_bytes(canonical_bytes(state_start) + b"\n")

    state_finish = dict(state_start)
    state_finish["phase"] = "FINISHED"
    state_finish["terminal_outcome"] = "COMPLETED"
    state_finish["terminal_reporter"] = "WORKER"
    state_finish["fit_finish_timestamp_ns"] = 2000
    (work_dir / "test_only_fit_finished.json").write_bytes(canonical_bytes(state_finish) + b"\n")


@pytest.fixture(autouse=True)
def cleanup_pre16_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture
def clean_registry(tmp_path: Path):
    ledger = tmp_path / "test_execution_roots.jsonl"
    old_env = os.environ.get(ENV_EXECUTION_ROOT_REGISTRY)
    os.environ[ENV_EXECUTION_ROOT_REGISTRY] = str(ledger)
    yield ledger
    if old_env is not None:
        os.environ[ENV_EXECUTION_ROOT_REGISTRY] = old_env
    else:
        os.environ.pop(ENV_EXECUTION_ROOT_REGISTRY, None)


# =========================================================================
# 1. Monotonic Event Ledger and Hash Chain Integrity Tests
# =========================================================================

def test_ledger_append_and_hash_chain_integrity(tmp_path: Path):
    ledger = tmp_path / "roots.jsonl"
    r1 = tmp_path / "root1"
    r1.mkdir()
    rid = "0123456789abcdef"

    e0 = append_registry_event(ledger, "ROOT_REGISTERED", rid, str(r1), {
        "root_kind": "EXTERNAL_MANAGED", "purpose": "TEST", "step_id": "pre16",
        "timestamp_utc": "2026-09-25T00:00:00Z"
    })
    assert e0["sequence"] == 0
    assert e0["previous_event_digest"] == ""
    assert e0["event_digest"] is not None

    e1 = append_registry_event(ledger, "ROOT_ACTIVE", rid, str(r1), {
        "timestamp_utc": "2026-09-25T00:01:00Z"
    })
    assert e1["sequence"] == 1
    assert e1["previous_event_digest"] == e0["event_digest"]

    e2 = append_registry_event(ledger, "EXECUTION_FINISHED", rid, str(r1), {
        "timestamp_utc": "2026-09-25T00:02:00Z"
    })
    assert e2["sequence"] == 2
    assert e2["previous_event_digest"] == e1["event_digest"]

    events = read_registry_events(ledger)
    assert len(events) == 3
    verify_ledger_events_integrity(events)


def test_ledger_tamper_detection(tmp_path: Path):
    ledger = tmp_path / "roots_tamper.jsonl"
    r1 = tmp_path / "root1"
    r1.mkdir()
    rid = "0123456789abcdef"

    append_registry_event(ledger, "ROOT_REGISTERED", rid, str(r1), {
        "root_kind": "EXTERNAL_MANAGED", "purpose": "TEST", "step_id": "pre16",
        "timestamp_utc": "2026-09-25T00:00:00Z"
    })
    append_registry_event(ledger, "ROOT_ACTIVE", rid, str(r1), {
        "timestamp_utc": "2026-09-25T00:01:00Z"
    })

    events = read_registry_events(ledger)
    verify_ledger_events_integrity(events)

    # Tamper with event sequence
    tampered_events = copy.deepcopy(events)
    tampered_events[1]["sequence"] = 5
    with pytest.raises(ValueError, match="ledger sequence gap/disorder"):
        verify_ledger_events_integrity(tampered_events)

    # Tamper with predecessor hash
    tampered_events = copy.deepcopy(events)
    tampered_events[1]["previous_event_digest"] = "0" * 64
    with pytest.raises(ValueError, match="ledger hash chain broken at event"):
        verify_ledger_events_integrity(tampered_events)

    # Tamper with event digest
    tampered_events = copy.deepcopy(events)
    tampered_events[1]["event_digest"] = "f" * 64
    with pytest.raises(ValueError, match="ledger event digest mismatch at event"):
        verify_ledger_events_integrity(tampered_events)


# =========================================================================
# 2. Lifecycle State Machine and Projection Tests
# =========================================================================

def test_registry_projection_lifecycle(tmp_path: Path):
    ledger = tmp_path / "lifecycle.jsonl"
    r1 = tmp_path / "root1"
    r1.mkdir()

    rid = register_execution_root(ledger, r1, root_kind="EXTERNAL_MANAGED", purpose="TEST", step_id="pre16")
    mark_root_active(ledger, rid)
    mark_root_execution_finished(ledger, rid)
    mark_root_live_validated(ledger, rid, {"live": True})

    events = read_registry_events(ledger)
    proj = project_registry_events(events)

    assert rid in proj["roots"]
    entry = proj["roots"][rid]
    assert entry["lifecycle_state"] == "LIVE_VALIDATED"
    assert entry["closure_state"] == "OPEN"
    assert proj["registered_root_ids"] == [rid]
    assert proj["closed_root_ids"] == []


def test_invalid_lifecycle_transition_order(tmp_path: Path):
    ledger = tmp_path / "bad_order.jsonl"
    r1 = tmp_path / "root1"
    r1.mkdir()

    # Attempting to mark active before register
    with pytest.raises(ValueError, match="unregistered root_id"):
        mark_root_active(ledger, "0123456789abcdef")

    rid = register_execution_root(ledger, r1, root_kind="EXTERNAL_MANAGED", purpose="TEST", step_id="pre16")

    # Manually append an invalid transition from REGISTERED directly to EXECUTION_FINISHED
    append_registry_event(ledger, "EXECUTION_FINISHED", rid, str(r1), {})
    events = read_registry_events(ledger)
    with pytest.raises(ValueError, match="cannot finish execution from state REGISTERED"):
        project_registry_events(events)


# =========================================================================
# 3. Capture-Before-Delete Enforcement Tests
# =========================================================================

def test_capture_before_delete_enforcement(tmp_path: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    ledger = tmp_path / "cbd.jsonl"
    r1 = Path("/tmp/vixana-test-cbd-root")
    if r1.exists():
        shutil.rmtree(r1)
    r1.mkdir()
    (r1 / "file.txt").write_text("data")

    rid = register_execution_root(ledger, r1, root_kind="EXTERNAL_MANAGED", purpose="TEST", step_id="pre16")
    mark_root_active(ledger, rid)

    # Attempt delete while ACTIVE: fails
    with pytest.raises(PermissionError, match="PREMATURE_DELETION_FORBIDDEN"):
        safe_delete_registered_execution_root(ledger, rid, repo_root=repo_root)
    assert r1.exists()

    mark_root_execution_finished(ledger, rid)
    # Attempt delete while FINISHED: fails
    with pytest.raises(PermissionError, match="PREMATURE_DELETION_FORBIDDEN"):
        safe_delete_registered_execution_root(ledger, rid, repo_root=repo_root)
    assert r1.exists()

    # Create valid fit records in root so snapshot can be captured
    work_dir = r1 / "fits"
    _write_completed_fit(work_dir, "TEST", rid)

    # Mark live validated
    mark_root_live_validated(ledger, rid, {"total_fits": 1})

    # Capture snapshot and close
    snap_ref = capture_and_close_snapshot_root(repo_root, ledger, rid, step_id="pre16")
    assert snap_ref["schema_version"] == SNAPSHOT_SCHEMA_V1

    # Safe delete now succeeds
    safe_delete_registered_execution_root(ledger, rid, repo_root=repo_root)
    assert not r1.exists()


# =========================================================================
# 4. Zero-Fit Audit and Closure Tests
# =========================================================================

def test_zero_fit_audit_and_closure(tmp_path: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    ledger = tmp_path / "zero_fit.jsonl"
    r_dirty = Path("/tmp/vixana-test-dirty-root")
    if r_dirty.exists():
        shutil.rmtree(r_dirty)
    r_dirty.mkdir()
    (r_dirty / "test_only_fit_started.json").write_text("{}")

    rid_dirty = register_execution_root(ledger, r_dirty, root_kind="PYTEST_CHILD", purpose="TEST", step_id="pre16")
    mark_root_active(ledger, rid_dirty)
    mark_root_execution_finished(ledger, rid_dirty)
    mark_root_live_validated(ledger, rid_dirty, {"total_fits": 0})

    # Dirty root audit MUST fail
    with pytest.raises(ValueError, match="ZERO_FIT_VIOLATION"):
        audit_and_close_zero_fit_root(repo_root, ledger, rid_dirty, step_id="pre16", relative_out_dir="proofs")

    shutil.rmtree(r_dirty)

    # Clean root audit succeeds
    r_clean = Path("/tmp/vixana-test-clean-root")
    if r_clean.exists():
        shutil.rmtree(r_clean)
    r_clean.mkdir()
    (r_clean / "pytest.log").write_text("all tests passed")

    rid_clean = register_execution_root(ledger, r_clean, root_kind="PYTEST_CHILD", purpose="TEST", step_id="pre16")
    mark_root_active(ledger, rid_clean)
    mark_root_execution_finished(ledger, rid_clean)
    mark_root_live_validated(ledger, rid_clean, {"total_fits": 0})

    proof_ref = audit_and_close_zero_fit_root(repo_root, ledger, rid_clean, step_id="pre16", relative_out_dir="proofs")
    assert proof_ref["schema_version"] == ZERO_FIT_PROOF_SCHEMA

    proof = read_scientific_reference(repo_root, proof_ref)
    assert proof["physical_started_count"] == 0
    assert proof["physical_finished_count"] == 0

    # Safe delete succeeds
    safe_delete_registered_execution_root(ledger, rid_clean, repo_root=repo_root)
    assert not r_clean.exists()


# =========================================================================
# 5. Choke-Point Real-Fit Enforcement Tests
# =========================================================================

def test_choke_point_unregistered_external_root(tmp_path: Path):
    unreg_dir = Path("/tmp/vixana-unreg-test-dir")
    if unreg_dir.exists():
        shutil.rmtree(unreg_dir)
    unreg_dir.mkdir()

    estimator = DummyEstimator()
    state = _base(
        work_dir=unreg_dir, schema=FIT_SCHEMA, fit_identity=uuid.uuid4().hex,
        nonce="n1", test_run_id="run1", test_identity="t1", purpose="test",
        worker_execution_mode="DIRECT_ADAPTER", request_identity="req1",
        input_identity="inp1", learner_identity="lrn1",
        model_configuration_identity="cfg1", dataset_role="DEVELOPMENT_TEST"
    )

    # Unregistered root: guarded_backend_fit MUST raise PermissionError before estimator.fit()
    with physical_fit_context(state, unreg_dir):
        with pytest.raises(PermissionError, match="UNREGISTERED_EXTERNAL_EXECUTION_ROOT"):
            guarded_backend_fit(estimator, [1, 2], [1, 2])

    assert estimator.fitted is False
    shutil.rmtree(unreg_dir)


def test_choke_point_registered_active_root(tmp_path: Path, clean_registry: Path):
    reg_dir = Path("/tmp/vixana-reg-test-dir")
    if reg_dir.exists():
        shutil.rmtree(reg_dir)
    reg_dir.mkdir()

    rid = register_execution_root(clean_registry, reg_dir, root_kind="EXTERNAL_MANAGED", purpose="TEST", step_id="pre16")

    estimator = DummyEstimator()
    state = _base(
        work_dir=reg_dir, schema=FIT_SCHEMA, fit_identity=uuid.uuid4().hex,
        nonce="n1", test_run_id="run1", test_identity="t1", purpose="test",
        worker_execution_mode="DIRECT_ADAPTER", request_identity="req1",
        input_identity="inp1", learner_identity="lrn1",
        model_configuration_identity="cfg1", dataset_role="DEVELOPMENT_TEST"
    )

    # State is REGISTERED (not ACTIVE): fails
    with physical_fit_context(state, reg_dir):
        with pytest.raises(PermissionError, match="INACTIVE_EXECUTION_ROOT"):
            guarded_backend_fit(estimator, [1, 2], [1, 2])
    assert estimator.fitted is False

    # Mark ACTIVE: succeeds
    mark_root_active(clean_registry, rid)
    with physical_fit_context(state, reg_dir):
        guarded_backend_fit(estimator, [1, 2], [1, 2])

    assert estimator.fitted is True

    # Started record was written with execution_root_id bound
    started_file = reg_dir / "test_only_fit_started.json"
    assert started_file.exists()
    started_data = json.loads(started_file.read_text())
    assert started_data["execution_root_id"] == rid

    shutil.rmtree(reg_dir)


# =========================================================================
# 6. Exact Q1-R13 Regression Test: 3 Roots, Only 1 Captured
# =========================================================================

def test_exact_q1_r13_failure_regression(tmp_path: Path, clean_registry: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    r_managed = Path("/tmp/vixana-q1-r13-managed")
    r_target = Path("/tmp/vixana-q1-r13-targeted")
    r_full = Path("/tmp/vixana-q1-r13-full-v6")

    for r in (r_managed, r_target, r_full):
        if r.exists():
            shutil.rmtree(r)
        r.mkdir()

    rid_managed = register_execution_root(clean_registry, r_managed, root_kind="EXTERNAL_MANAGED", purpose="MANAGED", step_id="q1_r13")
    rid_target = register_execution_root(clean_registry, r_target, root_kind="PYTEST_CHILD", purpose="TARGETED", step_id="q1_r13")
    rid_full = register_execution_root(clean_registry, r_full, root_kind="PYTEST_CHILD", purpose="FULL", step_id="q1_r13")

    for rid in (rid_managed, rid_target, rid_full):
        mark_root_active(clean_registry, rid)

    # Put a fit record in managed root
    _write_completed_fit(r_managed / "fits", "MANAGED", rid_managed)

    for rid in (rid_managed, rid_target, rid_full):
        mark_root_execution_finished(clean_registry, rid)
        mark_root_live_validated(clean_registry, rid, {"fits": 0})

    # Q1-R13 behavior: only r_managed is captured and closed
    snap_ref = capture_and_close_snapshot_root(repo_root, clean_registry, rid_managed, step_id="q1_r13")

    # Q1-R13 attempted to delete r_target and r_full via safe delete without closing:
    with pytest.raises(PermissionError, match="PREMATURE_DELETION_FORBIDDEN"):
        safe_delete_registered_execution_root(clean_registry, rid_target, repo_root=repo_root)

    with pytest.raises(PermissionError, match="PREMATURE_DELETION_FORBIDDEN"):
        safe_delete_registered_execution_root(clean_registry, rid_full, repo_root=repo_root)

    # If Census V3 is attempted with unclosed roots in registry:
    events = read_registry_events(clean_registry)
    proj = project_registry_events(events)
    reg_path = repo_root / "registry_proj.json"
    reg_digest, reg_raw = write_sealed_artifact(reg_path, proj)
    reg_ref = {
        "schema_version": REGISTRY_PROJECTION_SCHEMA,
        "path": "registry_proj.json",
        "canonical_digest": reg_digest,
        "raw_sha256": reg_raw,
    }

    managed_source = sealed_external_execution_source(repo_root, snap_ref, rid_managed)
    with pytest.raises(ValueError, match=r"unclosed roots remain in registry"):
        build_physical_fit_census_v3(repo_root, [managed_source], reg_ref)

    shutil.rmtree(r_managed, ignore_errors=True)
    shutil.rmtree(r_target, ignore_errors=True)
    shutil.rmtree(r_full, ignore_errors=True)


# =========================================================================
# 7. Multi-Root Positive Case and Census V3 Verification
# =========================================================================

def test_multi_root_positive_case_census_v3(tmp_path: Path, clean_registry: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    repo_fits = repo_root / "repo_fits"
    repo_fits.mkdir()

    r_snap = Path("/tmp/vixana-snap-root")
    r_zero = Path("/tmp/vixana-zero-root")
    for r in (r_snap, r_zero):
        if r.exists():
            shutil.rmtree(r)
        r.mkdir()

    # 1. Repo fit
    _write_completed_fit(repo_fits, "REPO_FIT", "REPOSITORY")

    # 2. External snapshot root fit
    rid_snap = register_execution_root(clean_registry, r_snap, root_kind="EXTERNAL_MANAGED", purpose="SNAP", step_id="pre16")
    mark_root_active(clean_registry, rid_snap)
    _write_completed_fit(r_snap / "fits", "SNAP_FIT", rid_snap)
    mark_root_execution_finished(clean_registry, rid_snap)
    mark_root_live_validated(clean_registry, rid_snap, {"fits": 1})
    snap_ref = capture_and_close_snapshot_root(repo_root, clean_registry, rid_snap, step_id="pre16")

    # 3. External zero-fit root
    rid_zero = register_execution_root(clean_registry, r_zero, root_kind="PYTEST_CHILD", purpose="ZERO", step_id="pre16")
    mark_root_active(clean_registry, rid_zero)
    (r_zero / "test.log").write_text("clean")
    mark_root_execution_finished(clean_registry, rid_zero)
    mark_root_live_validated(clean_registry, rid_zero, {"fits": 0})
    proof_ref = audit_and_close_zero_fit_root(repo_root, clean_registry, rid_zero, step_id="pre16", relative_out_dir="proofs")

    # Safe delete both external roots
    safe_delete_registered_execution_root(clean_registry, rid_snap, repo_root=repo_root)
    safe_delete_registered_execution_root(clean_registry, rid_zero, repo_root=repo_root)
    assert not r_snap.exists()
    assert not r_zero.exists()

    # Seal registry projection
    events = read_registry_events(clean_registry)
    proj = project_registry_events(events)
    reg_path = repo_root / "registry_proj.json"
    reg_digest, reg_raw = write_sealed_artifact(reg_path, proj)
    reg_ref = {
        "schema_version": REGISTRY_PROJECTION_SCHEMA,
        "path": "registry_proj.json",
        "canonical_digest": reg_digest,
        "raw_sha256": reg_raw,
    }

    # Build Census V3
    sources = [
        repository_execution_source(repo_root, "repo_fits"),
        sealed_external_execution_source(repo_root, snap_ref, rid_snap),
        verified_zero_fit_execution_source(repo_root, proof_ref, rid_zero),
    ]
    census = build_physical_fit_census_v3(repo_root, sources, reg_ref)

    assert census["schema_version"] == CENSUS_SCHEMA_V3
    assert census["total_real_physical_fits"] == 2
    assert census["completed"] == 2
    assert census["by_purpose"] == {"REPO_FIT": 1, "SNAP_FIT": 1}

    verify_physical_fit_census_v3(census, repo_root)


# =========================================================================
# 8. Census V3 and Qualification V5 Verification Tests
# =========================================================================

def test_qualification_v5_verification(tmp_path: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    # Write dummy registry projection
    proj = project_registry_events([])
    reg_path = repo_root / "reg_proj.json"
    reg_digest, reg_raw = write_sealed_artifact(reg_path, proj)
    reg_ref = {
        "schema_version": REGISTRY_PROJECTION_SCHEMA,
        "path": "reg_proj.json",
        "canonical_digest": reg_digest,
        "raw_sha256": reg_raw,
    }

    # Dummy repo fit source
    fits_dir = repo_root / "repo_fits"
    _write_completed_fit(fits_dir, "REPO_FIT", "REPOSITORY")

    source = repository_execution_source(repo_root, "repo_fits")
    census = build_physical_fit_census_v3(repo_root, [source], reg_ref)
    c_path = repo_root / "census_v3.json"
    c_digest, c_raw = write_sealed_artifact(c_path, census)
    c_ref = {
        "schema_version": CENSUS_SCHEMA_V3,
        "path": "census_v3.json",
        "canonical_digest": c_digest,
        "raw_sha256": c_raw,
    }

    # Manifest from PRE15 baseline
    manifest_rel = "backend/outputs/successor_preparation/pre15/post_pre15_runtime_source_identity_manifest_v2.json"
    manifest = json.loads((SOURCE_ROOT / manifest_rel).read_text())
    m_digest = manifest["canonical_digest"]
    m_ref = _safe_ref(SOURCE_ROOT, manifest_rel, manifest["schema_version"])

    # Lineage from PRE15 baseline
    lineage_rel = "backend/outputs/successor_preparation/pre15/pre15_nonfinal_qualification_lineage_baseline.json"
    lineage = json.loads((SOURCE_ROOT / lineage_rel).read_text())
    l_ref = _safe_ref(SOURCE_ROOT, lineage_rel, LINEAGE_SCHEMA)

    evidence = {}
    for name in CURRENT_EVIDENCE_NAMES:
        if name == "runtime_identity_manifest":
            evidence[name] = m_ref
        else:
            dummy = {"schema_version": f"vixana.v6.{name}/1.0", "data": "dummy"}
            d_path = repo_root / f"{name}.json"
            d_dig, d_raw = write_sealed_artifact(d_path, dummy)
            evidence[name] = {
                "schema_version": f"vixana.v6.{name}/1.0",
                "path": f"{name}.json",
                "canonical_digest": d_dig,
                "raw_sha256": d_raw,
            }

    source = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre12_qualification_v2.py")))
    spec, artifacts = source["fixture"]()
    q = copy.deepcopy(artifacts["qualification"])
    q["schema_version"] = QUALIFICATION_SCHEMA_V5
    q["step_id"] = "test_v5"
    q["artifact_classification"] = "DEVELOPMENT_TEST"
    q["runtime_source_identity"] = m_digest
    q["runtime_source_file_count"] = len(manifest["files"])
    q["physical_fit_provenance"]["census"] = c_ref
    q["physical_fit_provenance"]["root_registry"] = reg_ref
    q["qualification_lineage"] = l_ref
    counts = {key: census[key] for key in COUNT_KEYS}
    q["physical_fit_provenance"].update(counts)
    q["physical_fit_provenance"]["by_purpose"] = census["by_purpose"]

    q["evidence"] = {
        name: (m_ref if name == "runtime_identity_manifest"
               else q["evidence"].get(name, {
                   "schema_version": f"vixana.v6.{name}/1.0",
                   "path": f"evidence/{name}.json",
                   "canonical_digest": "0" * 64,
                   "raw_sha256": "0" * 64,
               }))
        for name in CURRENT_EVIDENCE_NAMES
    }
    for name, ref in q["evidence"].items():
        if name != "runtime_identity_manifest":
            p = repo_root / ref["path"]
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.exists():
                data = {"data": name}
                d, raw = write_sealed_artifact(p, data)
                ref["canonical_digest"] = d
                ref["raw_sha256"] = raw

    qual_v5 = build_final_runtime_qualification_v5(q)
    assert qual_v5["schema_version"] == QUALIFICATION_SCHEMA_V5

    verify_final_runtime_qualification_v5(qual_v5, census, manifest, lineage=lineage, lineage_root=SOURCE_ROOT)


# =========================================================================
# 9. Scientific Spec V5 and Freeze Record V5 Propagation Tests
# =========================================================================

def test_scientific_spec_and_freeze_record_v5(tmp_path: Path):
    source = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre12_qualification_v2.py")))
    spec, artifacts = source["fixture"]()

    spec["schema_version"] = SCIENTIFIC_SPEC_SCHEMA_V5
    spec["runtime"]["qualification"]["schema_version"] = QUALIFICATION_SCHEMA_V5
    parsed_spec = parse_scientific_spec_v5(spec)
    assert parsed_spec["schema_version"] == SCIENTIFIC_SPEC_SCHEMA_V5

    t_digest = scientific_treatment_digest_v5(spec)
    assert len(t_digest) == 64

    manifest = artifacts["inventory"]
    freeze = {
        "schema_version": FREEZE_RECORD_SCHEMA_V5,
        "artifact_classification": "DEVELOPMENT_TEST",
        "experiment_id": spec["experiment"]["experiment_id"],
        "scientific_specification": {
            "schema_version": SCIENTIFIC_SPEC_SCHEMA_V5,
            "path": "sealed/spec_v5.json",
            "canonical_digest": canonical_digest(spec),
            "raw_sha256": "0" * 64,
        },
        "treatment_digest": t_digest,
        "runtime_source_identity": manifest["runtime_source_identity"],
        "runtime_qualification": spec["runtime"]["qualification"],
        "pre_registration_request": spec["pre_registration"]["request"],
        "pre_registration_result": spec["pre_registration"]["result"],
        "freeze_timestamp_utc": "2026-09-25T00:00:00Z",
        "historical_transition_chain": [
            {"step_id": f"PRE{i}", "canonical_digest": "a" * 64, "raw_sha256": "b" * 64}
            for i in range(5)
        ],
        "s24c_frozen": False,
        "real_workload_authorization_created": False,
        "scientific_execution_commitment_created": False,
        "canary_started": False,
        "confirmatory_execution_started": False,
    }
    parsed_freeze = parse_freeze_record_v5(freeze)
    assert parsed_freeze["schema_version"] == FREEZE_RECORD_SCHEMA_V5


# =========================================================================
# 10. Lineage Extensibility Regression (No Schema Churn)
# =========================================================================

def test_lineage_extensibility_unseen_classification(tmp_path: Path):
    # Load existing baseline lineage
    baseline_path = SOURCE_ROOT / "backend/outputs/successor_preparation/pre15/pre15_nonfinal_qualification_lineage_baseline.json"
    lineage = json.loads(baseline_path.read_text())

    # Add sealed HR1 failure event
    hr1_path = "backend/outputs/successor_preparation/q1_r13/q1_r13_hr1_lineage_event.json"
    hr1_ref = _safe_ref(SOURCE_ROOT, hr1_path, FAILURE_SCHEMA)
    hr1_event = {
        "sequence": len(lineage["events"]),
        "event_kind": "QUALIFICATION_FAILURE",
        "step_id": "G6-S24C-Q1-R13-HR1",
        "classification": "Q1_R13_QUALIFICATION_EVIDENCE_INCOMPLETE",
        "artifact": hr1_ref,
        "previous_artifact": lineage["events"][-1]["artifact"],
        "runtime_before": lineage["events"][-1]["runtime_after"],
        "runtime_after": lineage["events"][-1]["runtime_after"],
        "scientific_behavior_changed": False,
        "statistical_method_changed": False,
        "s24c_frozen": False,
    }
    lineage["events"].append(hr1_event)

    # Add synthetic future failure event with an UNSEEN classification string
    unseen_classification = "SOME_NEW_FUTURE_FAILURE_REASON_XYZ"
    synth_artifact = {
        "schema_version": FAILURE_SCHEMA,
        "event_kind": "QUALIFICATION_FAILURE",
        "step_id": "G6-S24C-Q1-R14",
        "classification": unseen_classification,
        "predecessor": hr1_ref,
        "runtime_before": hr1_event["runtime_after"],
        "runtime_after": hr1_event["runtime_after"],
        "scientific_behavior_changed": False,
        "statistical_method_changed": False,
        "s24c_frozen": False,
        "failure_status": "FAIL",
        "converted_to_pass": False,
    }

    # Write synthetic failure into repo temporarily
    synth_path = SOURCE_ROOT / "backend/outputs/successor_preparation/q1_r13/synthetic_test_failure.json"
    try:
        s_digest, s_raw = write_sealed_artifact(synth_path, synth_artifact)
        synth_ref = {
            "schema_version": FAILURE_SCHEMA,
            "path": "backend/outputs/successor_preparation/q1_r13/synthetic_test_failure.json",
            "canonical_digest": s_digest,
            "raw_sha256": s_raw,
        }

        synth_event = {
            "sequence": len(lineage["events"]),
            "event_kind": "QUALIFICATION_FAILURE",
            "step_id": "G6-S24C-Q1-R14",
            "classification": unseen_classification,
            "artifact": synth_ref,
            "previous_artifact": hr1_ref,
            "runtime_before": hr1_event["runtime_after"],
            "runtime_after": hr1_event["runtime_after"],
            "scientific_behavior_changed": False,
            "statistical_method_changed": False,
            "s24c_frozen": False,
        }
        lineage["events"].append(synth_event)
        lineage["head_runtime"] = synth_event["runtime_after"]

        # Verify lineage: it must verify cleanly with NO code modifications!
        verify_qualification_lineage(lineage, SOURCE_ROOT)
    finally:
        if synth_path.exists():
            synth_path.unlink()


# =========================================================================
# 11. Security Negative Matrix Tests
# =========================================================================

def test_security_negative_matrix(tmp_path: Path):
    ledger = tmp_path / "sec.jsonl"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    # 1. Path traversal in root path rejected
    with pytest.raises(ValueError, match=r"absolute qualification root required|source outside approved"):
        register_execution_root(ledger, Path("/tmp/vixana-test/../outside"), root_kind="EXTERNAL_MANAGED", purpose="TEST", step_id="pre16")

    # 2. Non-approved root path rejected
    with pytest.raises(ValueError, match=r"source outside approved /tmp/vixana- or /tmp/pytest- prefix"):
        register_execution_root(ledger, Path("/etc/vixana"), root_kind="EXTERNAL_MANAGED", purpose="TEST", step_id="pre16")

    # 3. Deletion of unapproved root rejected
    with pytest.raises(ValueError, match="unregistered root_id"):
        safe_delete_registered_execution_root(ledger, "nonexistent", repo_root=repo_root)
