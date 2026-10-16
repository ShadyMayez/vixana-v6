"""Synthetic authorization-contract tests. No test invokes a learner fit."""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_science_guarded_ridge_smoke_handoff1 import guarded_request
from test_science_worker_no_fit_attestation1 import plan_for_ridge, synthetic_safe_data
from scripts.successor_preparation.science_r5_1_guarded_ridge_smoke_handoff1.handoff import authentic_worker_request_bytes
from scripts.successor_preparation.science_r5_1_resource_sandbox_remediation1 import (
    ProbeMode, ProbeRequest, RemediationOutcome, ResourceSandboxSupervisor, SandboxPolicy,
)
from scripts.successor_preparation.science_r5_1_resource_sandbox_remediation1.ridge_authorization import (
    EXPERIMENT_ID, SCHEMA, WORKER_PRIVATE_DIR, build_subject, canonical_bytes,
    claim_once, subject_digest, verify_approval,
)


AUTH_ID = "VIXANA_V6_RIDGE_SMOKE_TEST_ONLY"


@pytest.fixture
def subject(guarded_request):
    return build_subject(guarded_request, AUTH_ID)


@pytest.fixture
def test_store(tmp_path, subject):
    root = tmp_path / "artifacts"
    permit_dir = root / "fit_permits"
    permit_dir.mkdir(parents=True)
    record = {
        "schema_version": SCHEMA, "experiment_id": EXPERIMENT_ID,
        "authorization_id": AUTH_ID, "subject_sha256": subject_digest(subject),
        "decision": "APPROVED",
    }
    (permit_dir / "owner_approval.json").write_bytes(canonical_bytes(record))
    return root, permit_dir, record


def test_subject_is_exact_and_worker_file_bytes_are_stable(subject, guarded_request, test_store):
    assert subject["experiment_id"] == EXPERIMENT_ID
    assert subject["max_learner_fits"] == 1 and subject["synthetic_only"] is True
    assert subject["worker_request_sha256"] == hashlib.sha256(
        authentic_worker_request_bytes(guarded_request, WORKER_PRIVATE_DIR)
    ).hexdigest()
    assert subject["guarded_request_sha256"] == hashlib.sha256(canonical_bytes(guarded_request)).hexdigest()
    verify_approval(subject, test_store[1] / "owner_approval.json")


def test_other_request_or_authorization_id_cannot_reuse_approval(subject, guarded_request, test_store):
    other = copy.deepcopy(guarded_request)
    other["val_targets"][0] += 1.0
    changed = build_subject(other, AUTH_ID)
    assert changed["guarded_request_sha256"] != subject["guarded_request_sha256"]
    with pytest.raises(PermissionError, match="exact subject"):
        verify_approval(changed, test_store[1] / "owner_approval.json")
    changed_id = build_subject(guarded_request, "VIXANA_V6_RIDGE_SMOKE_OTHER")
    with pytest.raises(PermissionError, match="exact subject"):
        verify_approval(changed_id, test_store[1] / "owner_approval.json")


@pytest.mark.parametrize("field,value", [
    ("candidate_id", "other"), ("recipe_id", "other"),
    ("profile_digest", "0" * 64),
])
def test_wrong_candidate_recipe_or_profile_rejected_before_approval(guarded_request, field, value):
    altered = copy.deepcopy(guarded_request)
    altered[field] = value
    with pytest.raises((ValueError, PermissionError)):
        build_subject(altered, AUTH_ID)


def test_changed_resource_policy_or_source_identity_rejected(subject, guarded_request, test_store, monkeypatch):
    changed_policy = build_subject(guarded_request, AUTH_ID, SandboxPolicy(timeout_seconds=299))
    with pytest.raises(PermissionError, match="exact subject"):
        verify_approval(changed_policy, test_store[1] / "owner_approval.json")
    import scripts.successor_preparation.science_r5_1_resource_sandbox_remediation1.ridge_authorization as module
    monkeypatch.setattr(module, "EXPECTED_SCIENCE_SOURCE_SHA256", {"missing.py": "0" * 64})
    with pytest.raises(PermissionError):
        build_subject(guarded_request, AUTH_ID)


@pytest.mark.parametrize("field,value", [
    ("experiment_id", "other"), ("subject_sha256", "0" * 64),
    ("decision", "DENIED"), ("authorization_id", "VIXANA_V6_RIDGE_SMOKE_OTHER"),
])
def test_forged_or_changed_approval_content_rejected(subject, test_store, field, value):
    _, permit_dir, record = test_store
    altered = {**record, field: value}
    path = permit_dir / "owner_approval.json"
    path.write_bytes(canonical_bytes(altered))
    with pytest.raises(PermissionError, match="exact subject"):
        verify_approval(subject, path)


def test_missing_duplicate_extra_or_noncanonical_record_rejected(subject, test_store):
    _, permit_dir, record = test_store
    path = permit_dir / "owner_approval.json"
    path.unlink()
    with pytest.raises(PermissionError):
        verify_approval(subject, path)
    invalid = [
        b'{"decision":"APPROVED","decision":"APPROVED"}',
        canonical_bytes({**record, "unexpected": 1}),
        json.dumps(record, indent=2).encode(),
        b'{"schema_version":',
    ]
    for raw in invalid:
        path.write_bytes(raw)
        with pytest.raises(PermissionError):
            verify_approval(subject, path)


def test_experiment_global_one_use_and_concurrent_consumption(subject, test_store):
    root, permit_dir, _ = test_store
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(claim_once, subject, permit_dir, root) for _ in range(2)]
        outcomes = [future.exception() for future in futures]
    assert sum(error is None for error in outcomes) == 1
    assert sum(isinstance(error, PermissionError) for error in outcomes) == 1
    with pytest.raises(PermissionError, match="already consumed"):
        claim_once(subject, permit_dir, root)
    other_id = "VIXANA_V6_RIDGE_SMOKE_SECOND_TEST"
    other_subject = {**subject, "authorization_id": other_id}
    (permit_dir / "owner_approval.json").write_bytes(canonical_bytes({
        "schema_version": SCHEMA, "experiment_id": EXPERIMENT_ID,
        "authorization_id": other_id, "subject_sha256": subject_digest(other_subject),
        "decision": "APPROVED",
    }))
    with pytest.raises(PermissionError, match="already consumed"):
        claim_once(other_subject, permit_dir, root)
    assert (permit_dir / (EXPERIMENT_ID + ".used")).is_file()


def test_interrupted_marker_and_path_substitution_fail_closed(subject, test_store, tmp_path):
    root, permit_dir, _ = test_store
    marker = permit_dir / (EXPERIMENT_ID + ".used")
    marker.write_bytes(b"")
    with pytest.raises(PermissionError, match="already consumed"):
        claim_once(subject, permit_dir, root)
    marker.unlink()
    approval = permit_dir / "owner_approval.json"
    approval.unlink()
    approval.symlink_to(tmp_path / "forged.json")
    with pytest.raises(PermissionError):
        claim_once(subject, permit_dir, root)
    approval.unlink()
    permit_dir.rmdir()
    permit_dir.symlink_to(tmp_path)
    with pytest.raises(PermissionError):
        claim_once(subject, permit_dir, root)


def test_supervisor_rejects_fit_without_owner_record_before_launch(guarded_request, tmp_path, monkeypatch):
    import scripts.successor_preparation.science_r5_1_resource_sandbox_remediation1.supervisor as module
    monkeypatch.setattr(module, "FIT_PERMIT_DIR", tmp_path / "artifacts/fit_permits")
    result = ResourceSandboxSupervisor().run_probe(
        ProbeRequest(ProbeMode.GUARDED_RIDGE_FIT, {"request": guarded_request}),
        fit_authorization_id=AUTH_ID,
    )
    assert result.outcome is RemediationOutcome.SECURITY_REJECTED
    assert not (tmp_path / "artifacts/fit_permits").exists()
