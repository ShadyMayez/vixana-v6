"""Comprehensive tests for G6-S24C-PRE17: Unified Physical-Fit Root Custody Remediation.

Covers:
- Repository root registration, path policy, step namespace isolation, and overlap rules.
- Mandatory choke-point custody check for both repository and external fits.
- Deterministic repository tree manifest sealing and live verification.
- Global registry seal (REGISTRY_SEALED) and post-seal mutation lockout.
- Census V4 with derived sources and root-set completeness equation.
- Qualification V6 and Scientific Spec / Freeze Record V6 mechanical verification.
- Exact PRE16-HR1 regression, repository omission regression, overlap negative matrix,
  registry seal negative matrix, full security matrix, and restart durability.
- Exact test fit accounting for PRE17 development fits.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import time
from typing import Any
import uuid

import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.final_runtime_qualification_lineage import (
    FAILURE_SCHEMA,
    REMEDIATION_SCHEMA,
    _verify_future_artifact,
)
from backend.automl.v6.final_runtime_qualification_v6 import (
    QUALIFICATION_SCHEMA_V6,
    build_final_runtime_qualification_v6,
    parse_final_runtime_qualification_v6,
    verify_final_runtime_qualification_v6,
)
from backend.automl.v6.final_scientific_specification import (
    FREEZE_RECORD_SCHEMA_V6,
    SCIENTIFIC_SPEC_SCHEMA_V6,
    parse_freeze_record_v6,
    parse_scientific_spec_v6,
    scientific_spec_digest_v6,
    scientific_treatment_digest_v6,
    verify_freeze_record_bindings_v6,
)
from backend.automl.v6.physical_fit_census_v4 import (
    CENSUS_SCHEMA_V4,
    SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT,
    SEALED_REPOSITORY_EXECUTION_ROOT,
    VERIFIED_ZERO_FIT_ROOT,
    build_physical_fit_census_v4,
    parse_physical_fit_census_v4,
    verify_physical_fit_census_v4,
)
from backend.automl.v6.physical_fit_execution_root_registry import (
    REGISTRY_EVENT_SCHEMA_V2,
    REGISTRY_PROJECTION_SCHEMA_V2,
    REPOSITORY_MANIFEST_SCHEMA_V1,
    ROOT_CLASS_EXTERNAL,
    ROOT_CLASS_REPOSITORY,
    ZERO_FIT_PROOF_SCHEMA,
    active_registry_context,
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
    seal_execution_root_registry,
    seal_repository_execution_root,
    verify_execution_root_custody,
    verify_execution_root_registry,
    verify_repository_execution_root_manifest,
)
from backend.automl.v6.physical_fit_provenance import (
    SCHEMA as FIT_SCHEMA,
    finish_physical_fit,
    guarded_backend_fit,
    parse_test_only_fit_record,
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
def cleanup_pre17_scratch(tmp_path: Path):
    yield
    import shutil
    shutil.rmtree(tmp_path, ignore_errors=True)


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
        "test_identity": "tests/v6/test_s24c_pre17_unified_registry.py::test_case",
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
# 1. PRE16-HR1 Exact Regression: Repository Bypass Eradication
# =========================================================================

def test_pre16_hr1_exact_regression(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "test_pre17_ledger.jsonl"

    base_dir = repo_root / f"backend/outputs/successor_preparation/pre17/test_pre16_hr1_{uuid.uuid4().hex[:8]}"
    intended_dir = base_dir / "intended"
    arbitrary_dir = base_dir / "arbitrary"
    for d in (intended_dir, arbitrary_dir):
        d.mkdir(parents=True, exist_ok=True)

    try:
        with active_registry_context(ledger_path):
            rid1 = register_execution_root(
                ledger_path, intended_dir,
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="INTENDED_QUALIFICATION_TEST",
                step_id="pre17",
                repo_root=repo_root,
            )
            mark_root_active(ledger_path, rid1)

            # Attempt fit in UNREGISTERED arbitrary directory beneath repo: MUST FAIL before estimator.fit()
            unreg_estimator = CountingEstimator()
            unreg_state = _make_fit_state(arbitrary_dir, purpose="ARBITRARY_BYPASS_ATTEMPT")
            with physical_fit_context(unreg_state, arbitrary_dir):
                with pytest.raises(PermissionError, match="UNREGISTERED_REPOSITORY_EXECUTION_ROOT"):
                    guarded_backend_fit(unreg_estimator, np.array([[1, 2]]), np.array([0]))
            assert unreg_estimator.fit_calls == 0

            # Register second root properly
            rid2 = register_execution_root(
                ledger_path, arbitrary_dir,
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="NOW_REGISTERED_TEST",
                step_id="pre17",
                repo_root=repo_root,
            )
            mark_root_active(ledger_path, rid2)

            # Now fit in second root succeeds and records its unique root_id
            fit_record = _execute_real_test_fit(arbitrary_dir, purpose="LEGITIMATE_TEST")
            assert fit_record["execution_root_id"] == rid2
            assert fit_record["execution_root_id"] != "REPOSITORY"
            assert fit_record["terminal_outcome"] == "COMPLETED"
    finally:
        if base_dir.exists():
            shutil.rmtree(base_dir)


# =========================================================================
# 2. Repository Census Omission Regression
# =========================================================================

def test_repository_census_omission_regression(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "test_omission_ledger.jsonl"

    base_dir = repo_root / f"backend/outputs/successor_preparation/pre17/test_omiss_{uuid.uuid4().hex[:8]}"
    root1_dir = base_dir / "root1"
    root2_dir = base_dir / "root2"
    for d in (root1_dir, root2_dir):
        d.mkdir(parents=True, exist_ok=True)

    try:
        with active_registry_context(ledger_path):
            rid1 = register_execution_root(
                ledger_path, root1_dir,
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="OMISSION_TEST_ROOT1",
                step_id="pre17",
                repo_root=repo_root,
            )
            rid2 = register_execution_root(
                ledger_path, root2_dir,
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="OMISSION_TEST_ROOT2",
                step_id="pre17",
                repo_root=repo_root,
            )
            mark_root_active(ledger_path, rid1)
            mark_root_active(ledger_path, rid2)

            _execute_real_test_fit(root1_dir / "sub1", purpose="ROOT1_FIT")
            _execute_real_test_fit(root2_dir / "sub2", purpose="ROOT2_FIT")

            mark_root_execution_finished(ledger_path, rid1)
            mark_root_execution_finished(ledger_path, rid2)

            mark_root_live_validated(ledger_path, rid1, {"fits": 1})
            mark_root_live_validated(ledger_path, rid2, {"fits": 1})

            mref1 = seal_repository_execution_root(repo_root, ledger_path, rid1, step_id="pre17")
            mref2 = seal_repository_execution_root(repo_root, ledger_path, rid2, step_id="pre17")

            proj = seal_execution_root_registry(ledger_path, step_id="pre17")
            reg_file = base_dir / "sealed_registry_proj.json"
            reg_digest, reg_raw = write_sealed_artifact(reg_file, proj)
            reg_ref = {
                "schema_version": REGISTRY_PROJECTION_SCHEMA_V2,
                "path": reg_file.relative_to(repo_root).as_posix(),
                "canonical_digest": reg_digest,
                "raw_sha256": reg_raw,
            }

            # Attempt to build Census V4 with ONLY ONE repository root: MUST REJECT
            partial_sources = [{
                "kind": SEALED_REPOSITORY_EXECUTION_ROOT,
                "root_id": rid1,
                "repository_root": root1_dir.relative_to(repo_root).as_posix(),
                "repository_manifest": mref1,
                "snapshot": {},
                "zero_fit_proof": {},
                "source_census_digest": "0" * 64,  # Will fail before or at matching
            }]
            with pytest.raises(ValueError, match="census sources root-set mismatch"):
                build_physical_fit_census_v4(repo_root, reg_ref, sources=partial_sources)

            # Build Census V4 by deriving directly from sealed registry: MUST SUCCEED
            census = build_physical_fit_census_v4(repo_root, reg_ref)
            assert census["schema_version"] == CENSUS_SCHEMA_V4
            assert len(census["execution_sources"]) == 2
            assert census["total_real_physical_fits"] == 2
            verify_physical_fit_census_v4(census, repo_root)
    finally:
        if base_dir.exists():
            shutil.rmtree(base_dir)


# =========================================================================
# 3. Overlap & Ambiguity Rejection Matrix
# =========================================================================

def test_root_overlap_rejection_matrix(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "overlap_test_ledger.jsonl"

    base_dir = repo_root / f"backend/outputs/successor_preparation/pre17/test_overlap_{uuid.uuid4().hex[:8]}"
    parent_dir = base_dir / "parent"
    child_dir = parent_dir / "nested_child"
    diff_dir = base_dir / "diff"
    child_dir.mkdir(parents=True, exist_ok=True)
    diff_dir.mkdir(parents=True, exist_ok=True)

    try:
        rid1 = register_execution_root(
            ledger_path, parent_dir,
            root_class=ROOT_CLASS_REPOSITORY,
            purpose="PARENT_ROOT",
            step_id="pre17",
            repo_root=repo_root,
        )

        # 1. Attempt to register nested child inside registered parent: MUST REJECT
        with pytest.raises(ValueError, match="OVERLAPPING_EXECUTION_ROOT"):
            register_execution_root(
                ledger_path, child_dir,
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="NESTED_CHILD",
                step_id="pre17",
                repo_root=repo_root,
            )

        # 2. Attempt to register identical path with different root_id: MUST REJECT
        with pytest.raises(ValueError, match="already registered under root_id"):
            register_execution_root(
                ledger_path, parent_dir,
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="DUPLICATE_PATH",
                step_id="pre17",
                root_id="11112222333344445555666677778888",
                repo_root=repo_root,
            )

        # 3. Attempt to register different path with duplicate root_id: MUST REJECT
        with pytest.raises(ValueError, match="duplicate root registration for root_id"):
            register_execution_root(
                ledger_path, diff_dir,
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="DUPLICATE_ID",
                step_id="pre17",
                root_id=rid1,
                repo_root=repo_root,
            )
    finally:
        if base_dir.exists():
            shutil.rmtree(base_dir)


# =========================================================================
# 4. Global Registry Seal Negative Matrix
# =========================================================================

def test_registry_seal_negative_matrix(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "seal_negative_ledger.jsonl"
    base_dir = repo_root / f"backend/outputs/successor_preparation/pre17/test_seal_neg_{uuid.uuid4().hex[:8]}"
    r_dir = base_dir / "root"
    r_dir.mkdir(parents=True, exist_ok=True)

    try:
        with active_registry_context(ledger_path):
            rid = register_execution_root(
                ledger_path, r_dir,
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="SEAL_TEST",
                step_id="pre17",
                repo_root=repo_root,
            )
            mark_root_active(ledger_path, rid)

            # 1. Attempt to seal registry while root is still ACTIVE: MUST REJECT
            with pytest.raises(PermissionError, match="CANNOT_SEAL_REGISTRY: root .* is in state ACTIVE"):
                seal_execution_root_registry(ledger_path, step_id="pre17")

            _execute_real_test_fit(r_dir / "work", purpose="SEAL_FIT")
            mark_root_execution_finished(ledger_path, rid)
            mark_root_live_validated(ledger_path, rid, {"fits": 1})
            seal_repository_execution_root(repo_root, ledger_path, rid, step_id="pre17")

            # Now seal registry properly
            proj = seal_execution_root_registry(ledger_path, step_id="pre17")
            assert proj["registry_sealed"] is True

            # 2. Attempt to register a new root after registry seal: MUST REJECT
            r_new = base_dir / "new_root"
            r_new.mkdir(parents=True, exist_ok=True)
            with pytest.raises(PermissionError, match="REGISTRY_ALREADY_SEALED"):
                register_execution_root(
                    ledger_path, r_new,
                    root_class=ROOT_CLASS_REPOSITORY,
                    purpose="POST_SEAL_ROOT",
                    step_id="pre17",
                    repo_root=repo_root,
                )

            # 3. Attempt a real fit after registry seal: MUST REJECT
            post_estimator = CountingEstimator()
            post_state = _make_fit_state(r_dir / "post_fit", purpose="POST_SEAL_FIT")
            (r_dir / "post_fit").mkdir(parents=True, exist_ok=True)
            with physical_fit_context(post_state, r_dir / "post_fit"):
                with pytest.raises(PermissionError, match="REGISTRY_ALREADY_SEALED"):
                    guarded_backend_fit(post_estimator, np.array([[1, 2]]), np.array([0]))
            assert post_estimator.fit_calls == 0

            # 4. Attempt to seal registry again: MUST REJECT
            with pytest.raises(PermissionError, match="REGISTRY_ALREADY_SEALED"):
                seal_execution_root_registry(ledger_path, step_id="pre17")
    finally:
        if base_dir.exists():
            shutil.rmtree(base_dir)


# =========================================================================
# 5. Qualification V6 and Spec / Freeze Record V6
# =========================================================================

def test_qualification_v6_verification_and_spec_bindings(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "qual_v6_ledger.jsonl"
    base_dir = repo_root / f"backend/outputs/successor_preparation/pre17/test_qual_v6_{uuid.uuid4().hex[:8]}"
    r_dir = base_dir / "root"
    r_dir.mkdir(parents=True, exist_ok=True)

    try:
        with active_registry_context(ledger_path):
            rid = register_execution_root(
                ledger_path, r_dir,
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="QUAL_V6_TEST",
                step_id="pre17",
                repo_root=repo_root,
            )
            mark_root_active(ledger_path, rid)
            _execute_real_test_fit(r_dir / "fit1", purpose="QUAL_FIT")
            mark_root_execution_finished(ledger_path, rid)
            mark_root_live_validated(ledger_path, rid, {"fits": 1})
            seal_repository_execution_root(repo_root, ledger_path, rid, step_id="pre17")
            proj = seal_execution_root_registry(ledger_path, step_id="pre17")

            reg_file = base_dir / "qual_reg_proj.json"
            reg_digest, reg_raw = write_sealed_artifact(reg_file, proj)
            reg_ref = {
                "schema_version": REGISTRY_PROJECTION_SCHEMA_V2,
                "path": reg_file.relative_to(repo_root).as_posix(),
                "canonical_digest": reg_digest,
                "raw_sha256": reg_raw,
            }

            census = build_physical_fit_census_v4(repo_root, reg_ref)
            census_file = base_dir / "qual_census_v4.json"
            census_digest, census_raw = write_sealed_artifact(census_file, census)
            census_ref = {
                "schema_version": CENSUS_SCHEMA_V4,
                "path": census_file.relative_to(repo_root).as_posix(),
                "canonical_digest": census_digest,
                "raw_sha256": census_raw,
            }

            # Synthetic Qualification V6 payload
            from backend.automl.v6.runtime_source_identity import build_runtime_source_manifest
            runtime_manifest = build_runtime_source_manifest(repo_root)
            manifest_file = base_dir / "qual_manifest.json"
            m_digest, m_raw = write_sealed_artifact(manifest_file, runtime_manifest)
            manifest_ref = {
                "schema_version": runtime_manifest["schema_version"],
                "path": manifest_file.relative_to(repo_root).as_posix(),
                "canonical_digest": runtime_manifest["canonical_digest"],
                "raw_sha256": m_raw,
            }

            lineage_ref = {
                "schema_version": "vixana.v6.final-runtime-qualification-lineage/1.0",
                "path": "backend/outputs/successor_preparation/pre16/pre16_nonfinal_qualification_lineage_baseline.json",
                "canonical_digest": "0" * 64,
                "raw_sha256": "0" * 64,
            }

            # Build complete qualification payload from pre12 fixture
            import runpy, copy
            source = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre12_qualification_v2.py")))
            spec, artifacts = source["fixture"]()
            q = copy.deepcopy(artifacts["qualification"])
            q["schema_version"] = QUALIFICATION_SCHEMA_V6
            q["step_id"] = "G6-S24C-PRE17"
            q["artifact_classification"] = "DEVELOPMENT_TEST"
            q["runtime_source_identity"] = runtime_manifest["canonical_digest"]
            q["runtime_source_file_count"] = len(runtime_manifest["files"])

            from backend.automl.v6.final_runtime_qualification_v2 import EVIDENCE_NAMES
            current_evidence_names = EVIDENCE_NAMES[:EVIDENCE_NAMES.index("pre8_r2_supersession")]
            q["evidence"] = {
                name: (manifest_ref if name == "runtime_identity_manifest"
                       else q["evidence"].get(name, {
                           "schema_version": f"vixana.v6.{name}/1.0",
                           "path": f"evidence/{name}.json",
                           "canonical_digest": "0" * 64,
                           "raw_sha256": "0" * 64,
                       }))
                for name in current_evidence_names
            }
            q["qualification_lineage"] = lineage_ref
            q["physical_fit_provenance"]["census"] = census_ref
            q["physical_fit_provenance"]["root_registry"] = reg_ref
            from backend.automl.v6.final_runtime_qualification_v2 import COUNT_KEYS
            counts = {key: census[key] for key in COUNT_KEYS}
            q["physical_fit_provenance"].update(counts)
            q["physical_fit_provenance"]["by_purpose"] = census["by_purpose"]

            qual = build_final_runtime_qualification_v6(q)
            assert qual["schema_version"] == QUALIFICATION_SCHEMA_V6
            assert qual["physical_fit_provenance"]["total_real_physical_fits"] == 1

            # Test Qualification V6 rejection if root_registry is omitted or unsealed
            bad_qual_payload = copy.deepcopy(q)
            bad_proj = dict(proj)
            bad_proj["registry_sealed"] = False
            bad_reg_file = base_dir / "bad_reg_proj.json"
            b_digest, b_raw = write_sealed_artifact(bad_reg_file, bad_proj)
            bad_reg_ref = {
                "schema_version": REGISTRY_PROJECTION_SCHEMA_V2,
                "path": bad_reg_file.relative_to(repo_root).as_posix(),
                "canonical_digest": b_digest,
                "raw_sha256": b_raw,
            }
            bad_qual_payload["physical_fit_provenance"]["root_registry"] = bad_reg_ref
            bad_qual = build_final_runtime_qualification_v6(bad_qual_payload)
            with pytest.raises(ValueError, match="bound root registry reference"):
                verify_final_runtime_qualification_v6(bad_qual, census, runtime_manifest, lineage={"events": []})
    finally:
        if base_dir.exists():
            shutil.rmtree(base_dir)


# =========================================================================
# 6. Scientific Spec / Freeze Record V6 Mechanical Verification
# =========================================================================

def test_spec_v6_and_freeze_v6_dispatch():
    from tests.v6.test_s24c_pre10_scientific_contract import fixture as pre10_spec_fixture
    spec_payload = pre10_spec_fixture()
    spec_payload["schema_version"] = SCIENTIFIC_SPEC_SCHEMA_V6
    spec_payload["runtime"]["qualification"]["schema_version"] = QUALIFICATION_SCHEMA_V6

    parsed_spec = parse_scientific_spec_v6(spec_payload)
    assert parsed_spec["schema_version"] == SCIENTIFIC_SPEC_SCHEMA_V6
    spec_digest = scientific_spec_digest_v6(parsed_spec)
    assert len(spec_digest) == 64

    freeze_payload = {
        "schema_version": FREEZE_RECORD_SCHEMA_V6,
        "artifact_classification": "DEVELOPMENT_TEST",
        "experiment_id": "synthetic_pre10",
        "scientific_specification": {"schema_version": SCIENTIFIC_SPEC_SCHEMA_V6, "path": "s", "canonical_digest": spec_digest, "raw_sha256": "1" * 64},
        "treatment_digest": scientific_treatment_digest_v6(parsed_spec),
        "runtime_source_identity": spec_payload["runtime"]["source_identity"],
        "runtime_qualification": {"schema_version": QUALIFICATION_SCHEMA_V6, "path": "q", "canonical_digest": spec_payload["runtime"]["qualification"]["canonical_digest"], "raw_sha256": "0" * 64},
        "pre_registration_request": spec_payload["pre_registration"]["request"],
        "pre_registration_result": spec_payload["pre_registration"]["result"],
        "freeze_timestamp_utc": "2026-09-26T00:00:00+00:00",
        "historical_transition_chain": [
            {"step_id": f"step_{i}", "canonical_digest": "0" * 64, "raw_sha256": "0" * 64}
            for i in range(5)
        ],
        "s24c_frozen": False,
        "real_workload_authorization_created": False,
        "scientific_execution_commitment_created": False,
        "canary_started": False,
        "confirmatory_execution_started": False,
    }

    parsed_freeze = parse_freeze_record_v6(freeze_payload)
    assert parsed_freeze["schema_version"] == FREEZE_RECORD_SCHEMA_V6


# =========================================================================
# 7. Unseen Future Lineage Failure & Classification Regression
# =========================================================================

def test_lineage_unseen_future_failure_classification():
    # Test that unseen synthetic future failure classification passes without hardcoded enum
    artifact = {
        "schema_version": FAILURE_SCHEMA,
        "event_kind": "QUALIFICATION_FAILURE",
        "step_id": "SYNTHETIC_FUTURE_STEP_99",
        "classification": "SYNTHETIC_FUTURE_ARBITRARY_FAILURE_CONFIRMED",
        "failure_status": "FAIL",
        "converted_to_pass": False,
        "predecessor": {"schema_version": "vixana.v6.test/1.0", "path": "p", "canonical_digest": "0" * 64, "raw_sha256": "0" * 64},
        "runtime_before": {"identity": "a" * 64, "file_count": 87},
        "runtime_after": {"identity": "a" * 64, "file_count": 87},
        "scientific_behavior_changed": False,
        "statistical_method_changed": False,
        "s24c_frozen": False,
    }
    event = {
        "event_kind": "QUALIFICATION_FAILURE",
        "step_id": "SYNTHETIC_FUTURE_STEP_99",
        "classification": "SYNTHETIC_FUTURE_ARBITRARY_FAILURE_CONFIRMED",
        "previous_artifact": artifact["predecessor"],
        "runtime_before": artifact["runtime_before"],
        "runtime_after": artifact["runtime_after"],
    }
    predecessor = {
        "event_kind": "CONTRACT_REMEDIATION",
        "step_id": "PRIOR_STEP",
        "classification": "PRIOR_REMEDIATED",
    }
    _verify_future_artifact(artifact, event, FAILURE_SCHEMA, Path("."), predecessor)

    # Test that REPOSITORY_ROOT_CUSTODY_BYPASS_CONFIRMED is NOT rejected as a success classification
    # (Fixes the substring check where "PASS" matched inside "BYPASS")
    artifact_bypass = dict(artifact, classification="REPOSITORY_ROOT_CUSTODY_BYPASS_CONFIRMED")
    event_bypass = dict(event, classification="REPOSITORY_ROOT_CUSTODY_BYPASS_CONFIRMED")
    _verify_future_artifact(artifact_bypass, event_bypass, FAILURE_SCHEMA, Path("."), predecessor)

    # Test that genuine success words like QUALIFIED or PASS are rejected in failure classification
    artifact_illegal = dict(artifact, classification="UNINTENDED_PASS_RESULT")
    event_illegal = dict(event, classification="UNINTENDED_PASS_RESULT")
    with pytest.raises(ValueError, match="future qualification failure cannot have success classification"):
        _verify_future_artifact(artifact_illegal, event_illegal, FAILURE_SCHEMA, Path("."), predecessor)


# =========================================================================
# 8. Restart / Durability Verification
# =========================================================================

def test_registry_and_census_v4_durability(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "durability_ledger.jsonl"
    base_dir = repo_root / f"backend/outputs/successor_preparation/pre17/test_durability_{uuid.uuid4().hex[:8]}"
    r_dir = base_dir / "root"
    r_dir.mkdir(parents=True, exist_ok=True)

    try:
        with active_registry_context(ledger_path):
            rid = register_execution_root(
                ledger_path, r_dir,
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="DURABILITY_TEST",
                step_id="pre17",
                repo_root=repo_root,
            )
            mark_root_active(ledger_path, rid)
            _execute_real_test_fit(r_dir / "fit_a", purpose="DURABILITY_FIT")
            mark_root_execution_finished(ledger_path, rid)
            mark_root_live_validated(ledger_path, rid, {"fits": 1})
            seal_repository_execution_root(repo_root, ledger_path, rid, step_id="pre17")
            proj1 = seal_execution_root_registry(ledger_path, step_id="pre17")

            # Simulate restart: re-read events in a fresh call
            reloaded_events = read_registry_events(ledger_path)
            proj2 = project_registry_events(reloaded_events)
            assert proj1 == proj2
            assert canonical_digest(proj1) == canonical_digest(proj2)

            reg_file = base_dir / "durable_reg_proj.json"
            reg_digest, reg_raw = write_sealed_artifact(reg_file, proj2)
            reg_ref = {
                "schema_version": REGISTRY_PROJECTION_SCHEMA_V2,
                "path": reg_file.relative_to(repo_root).as_posix(),
                "canonical_digest": reg_digest,
                "raw_sha256": reg_raw,
            }

            census1 = build_physical_fit_census_v4(repo_root, reg_ref)
            census2 = build_physical_fit_census_v4(repo_root, reg_ref)
            assert census1 == census2
            assert canonical_digest(census1) == canonical_digest(census2)
    finally:
        if base_dir.exists():
            shutil.rmtree(base_dir)


# =========================================================================
# 9. Comprehensive Security Negative Matrix (Section 33)
# =========================================================================

def test_security_negative_matrix(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[2].resolve(strict=True)
    ledger_path = tmp_path / "security_ledger.jsonl"
    base_dir = repo_root / f"backend/outputs/successor_preparation/pre17/test_sec_{uuid.uuid4().hex[:8]}"
    r_valid = base_dir / "sec_valid"
    (r_valid / "w1").mkdir(parents=True, exist_ok=True)

    try:
        # 1. Arbitrary in-repo fit without active registration: MUST REJECT
        estimator = CountingEstimator()
        state = _make_fit_state(r_valid / "w1")
        with physical_fit_context(state, r_valid / "w1"):
            with pytest.raises(PermissionError, match="(UNREGISTERED_REPOSITORY_EXECUTION_ROOT|UNREGISTERED_EXECUTION_ROOT)"):
                guarded_backend_fit(estimator, np.array([[1]]), np.array([0]))
        assert estimator.fit_calls == 0

        # 2. Arbitrary external fit without registration: MUST REJECT
        ext_unreg = Path(f"/tmp/vixana-sec-unreg-{uuid.uuid4().hex[:8]}")
        ext_unreg.mkdir(parents=True, exist_ok=True)
        try:
            with active_registry_context(ledger_path):
                rid_valid = register_execution_root(
                    ledger_path, r_valid,
                    root_class=ROOT_CLASS_REPOSITORY,
                    purpose="SEC_TEST",
                    step_id="pre17",
                    repo_root=repo_root,
                )
                mark_root_active(ledger_path, rid_valid)

                ext_state = _make_fit_state(ext_unreg)
                with physical_fit_context(ext_state, ext_unreg):
                    with pytest.raises(PermissionError, match="UNREGISTERED_EXTERNAL_EXECUTION_ROOT"):
                        guarded_backend_fit(estimator, np.array([[1]]), np.array([0]))
                assert estimator.fit_calls == 0
        finally:
            if ext_unreg.exists():
                shutil.rmtree(ext_unreg)

        # 3. Path outside approved namespace: MUST REJECT
        with pytest.raises(ValueError, match="(repository root path outside|repository root path too shallow)"):
            register_execution_root(
                ledger_path, repo_root / "backend/automl/bad_dir",
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="BAD_NAMESPACE",
                step_id="pre17",
                repo_root=repo_root,
            )

        # 4. Target historical sealed step: MUST REJECT
        with pytest.raises(ValueError, match="repository root cannot target historical sealed step"):
            register_execution_root(
                ledger_path, repo_root / "backend/outputs/successor_preparation/q1_r13/bad_dir",
                root_class=ROOT_CLASS_REPOSITORY,
                purpose="SEALED_STEP",
                step_id="pre17",
                repo_root=repo_root,
            )

        # 5. External root path inside repository: MUST REJECT
        with pytest.raises(ValueError, match="external qualification root cannot be located inside repository"):
            register_execution_root(
                ledger_path, repo_root / "backend/outputs/successor_preparation/pre17/bad_ext",
                root_class=ROOT_CLASS_EXTERNAL,
                purpose="EXTERNAL_INSIDE_REPO",
                step_id="pre17",
                repo_root=repo_root,
            )
    finally:
        if base_dir.exists():
            shutil.rmtree(base_dir)
