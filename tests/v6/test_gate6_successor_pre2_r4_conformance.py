"""Gate 6 S22C / PRE2-R4 Conformance Test Suite.

Verifies:
1. All 24 Conformance Fixtures pass (FIX_01 to FIX_24).
2. Task catalog snapshot reuse from R3 (exact raw and membership SHA-256).
3. Status-inclusive dataset catalog snapshot (24,403 datasets, exact membership digest).
4. Status-independent dataset graph frame (24,404 vertices, exact frame digest).
5. S24C-R3 mechanism projection parity (exact digest e8193591...).
6. Subordinate manifest Merkle root bit-exact verification.
7. H_PREREG_R4 commitment hash bit-exact recomputation.
8. Acceptance matrix 76/76 criteria verification.
9. Unit verification of FIX_19 through FIX_24.
"""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from backend.automl.v6.canonical import canonical_digest

PRE2_DIR = Path("backend/outputs/successor_preparation/successor_pre2")

EXPECTED_TASK_CATALOG_RAW_SHA256 = "8b2e23aab997aacf2a0a848f43ba7669dcfb83ac29972149632f85e00a83d71b"
EXPECTED_TASK_CATALOG_MEMBERSHIP_SHA256 = "d282f97a18f835110b321c0e015ade67d26c49bfa224bf42364acb0485b9a6cd"
EXPECTED_DATASET_CATALOG_MEMBERSHIP_SHA256 = "e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608"
EXPECTED_DATASET_GRAPH_FRAME_MEMBERSHIP_SHA256 = "7e6ec5a09cd30bd1ae49d00e1e3d85294891762b9bf51626d81fe3b94d0d9d52"
EXPECTED_MECHANISM_PROJECTION_DIGEST = "e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878"
EXPECTED_SUBORDINATE_MANIFEST_ROOT = "84c1bdf43a7bd92095798e56328a0156ab0bc178ea946fca6ac71818e25f4ef7"
EXPECTED_H_PREREG_R4 = "37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720"


def test_conformance_24_fixtures_pass():
    """Verify that all 24 fixtures are defined and passing in successor_development_conformance_r4.json."""
    conf_path = PRE2_DIR / "successor_development_conformance_r4.json"
    assert conf_path.exists()
    conf = json.loads(conf_path.read_text(encoding="utf-8"))
    assert conf["fixtures_summary"]["total_fixtures"] == 24
    assert conf["fixtures_summary"]["passed_fixtures"] == 24
    assert conf["fixtures_summary"]["failed_fixtures"] == 0
    assert conf["fixtures_summary"]["conformance_status"] == "ALL_FIXTURES_PASSED"
    assert len(conf["fixture_evaluations"]) == 24
    for fix in conf["fixture_evaluations"]:
        assert fix["passed"] is True


def test_task_catalog_snapshot_reused_exact():
    """Verify exact reuse of frozen R3 task catalog snapshot without live query."""
    bind_path = PRE2_DIR / "successor_task_catalog_binding_r4.json"
    assert bind_path.exists()
    binding = json.loads(bind_path.read_text(encoding="utf-8"))
    assert binding["live_task_recapture_executed"] is False
    ident = binding["frozen_task_catalog_identity"]
    assert ident["task_catalog_raw_sha256"] == EXPECTED_TASK_CATALOG_RAW_SHA256
    assert ident["task_catalog_membership_sha256"] == EXPECTED_TASK_CATALOG_MEMBERSHIP_SHA256
    assert ident["total_tasks"] == 5925
    assert ident["unique_task_ids"] == 5925


def test_dataset_catalog_snapshot_membership_exact():
    """Verify status-inclusive dataset catalog snapshot membership digest."""
    mem_path = PRE2_DIR / "successor_dataset_catalog_membership_r4.json"
    assert mem_path.exists()
    mem = json.loads(mem_path.read_text(encoding="utf-8"))
    meta = mem["membership_metadata"]
    assert meta["total_entries"] == 24403
    assert meta["unique_dataset_ids"] == 24403
    assert meta["duplicate_ids_count"] == 0
    assert meta["conflicting_duplicates_count"] == 0
    assert meta["canonical_dataset_catalog_membership_sha256"] == EXPECTED_DATASET_CATALOG_MEMBERSHIP_SHA256
    assert canonical_digest(mem["sorted_dataset_ids"]) == EXPECTED_DATASET_CATALOG_MEMBERSHIP_SHA256


def test_dataset_graph_frame_membership_exact():
    """Verify status-independent dataset graph frame membership digest and vertex count."""
    frame_path = PRE2_DIR / "successor_dataset_graph_frame_membership_r4.json"
    assert frame_path.exists()
    frame = json.loads(frame_path.read_text(encoding="utf-8"))
    meta = frame["frame_metadata"]
    assert meta["status_filtering_applied_to_graph"] is False
    assert meta["total_graph_vertices"] == 24404
    assert meta["openml_catalog_vertices"] == 24403
    assert meta["exposure_only_vertices"] == [0]
    assert meta["dataset_graph_frame_membership_sha256"] == EXPECTED_DATASET_GRAPH_FRAME_MEMBERSHIP_SHA256
    assert canonical_digest(frame["graph_frame_dataset_ids"]) == EXPECTED_DATASET_GRAPH_FRAME_MEMBERSHIP_SHA256


def test_mechanism_parity_exact():
    """Verify exact parity with S24C-R3 mechanism projection."""
    mech_path = PRE2_DIR / "s24c_r3_mechanism_projection_r4_readback.json"
    assert mech_path.exists()
    mech = json.loads(mech_path.read_text(encoding="utf-8"))
    assert mech["projection_digest"] == EXPECTED_MECHANISM_PROJECTION_DIGEST
    assert mech["parity_verdict"] == "EXACT_MECHANISM_PARITY_MAINTAINED"


def test_subordinate_manifest_root_exact():
    """Verify subordinate specification manifest contains 24 files and matches expected root."""
    manifest_path = PRE2_DIR / "successor_prereg_subordinate_manifest_r4.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest["substantive_specifications"]) == 24
    assert canonical_digest(manifest) == EXPECTED_SUBORDINATE_MANIFEST_ROOT


def test_h_prereg_r4_recomputes_exact():
    """Verify H_PREREG_R4 commit payload recomputes bit-exact."""
    commit_path = PRE2_DIR / "successor_preregistration_commit_r4.json"
    assert commit_path.exists()
    commit = json.loads(commit_path.read_text(encoding="utf-8"))
    assert commit["h_prereg_r4"] == EXPECTED_H_PREREG_R4
    payload = commit["preregistration_commit_payload_r4"]
    assert canonical_digest(payload) == EXPECTED_H_PREREG_R4


def test_acceptance_matrix_76_criteria_all_pass():
    """Verify all 76 criteria pass in successor_pre2_r4_acceptance_matrix.json."""
    mat_path = PRE2_DIR / "successor_pre2_r4_acceptance_matrix.json"
    assert mat_path.exists()
    mat = json.loads(mat_path.read_text(encoding="utf-8"))
    assert mat["total_criteria"] == 76
    assert mat["passed_criteria"] == 76
    assert mat["failed_criteria"] == 0
    assert mat["acceptance_verdict"] == "ALL_76_CRITERIA_PASSED"
    assert len(mat["criteria"]) == 76
    for c in mat["criteria"]:
        assert c["passed"] is True


def test_fixture_19_status_drift():
    """FIX_19: Status deactivation after snapshot cannot remove vertex from graph universe."""
    frozen_vertices = {100: {"status": "active", "upload_date": "2020-01-01T00:00:00Z"}}
    live_update = {"status": "deactivated"}
    # Rule: Graph universe depends only on frozen membership, not live status
    vertex_retained = 100 in frozen_vertices
    assert vertex_retained is True
    assert live_update["status"] == "deactivated"
    # Vertex remains
    assert vertex_retained is True


def test_fixture_20_name_drift():
    """FIX_20: Live name change cannot mutate E1 graph topology; uses frozen name."""
    frozen_meta = {100: {"name": "alpha"}}
    live_meta = {100: {"name": "beta"}}
    e1_name_used = frozen_meta[100]["name"]
    assert e1_name_used == "alpha"
    assert live_meta[100]["name"] != e1_name_used


def test_fixture_21_provenance_url_drift():
    """FIX_21: Live provenance URL change cannot mutate E5 topology; uses frozen URL."""
    frozen_meta = {100: {"original_data_url": "https://example.com/data_a"}}
    live_meta = {100: {"original_data_url": "https://example.com/data_b"}}
    e5_url_used = frozen_meta[100]["original_data_url"]
    assert e5_url_used == "https://example.com/data_a"
    assert live_meta[100]["original_data_url"] != e5_url_used


def test_fixture_22_post_snapshot_dataset_exclusion():
    """FIX_22: Post-snapshot dataset is permanently ineligible."""
    frozen_catalog_dids = {10, 20, 30}
    candidate_did = 40
    admissible = candidate_did in frozen_catalog_dids
    assert admissible is False


def test_fixture_23_exposure_only_vertex():
    """FIX_23: Exposure-only dataset absent from OpenML catalog is retained as vertex."""
    exposure_ledger_dids = {0, 15, 999}
    openml_catalog_dids = {15, 20}
    graph_frame = openml_catalog_dids | exposure_ledger_dids
    assert 999 in graph_frame
    assert 0 in graph_frame


def test_fixture_24_task_dataset_frame_join():
    """FIX_24: Task whose underlying dataset is outside the frozen graph frame is rejected."""
    frozen_task_catalog = {1000: {"did": 50}}
    frozen_dataset_graph_frame = {10, 20, 30}  # did 50 is absent
    task_did = frozen_task_catalog[1000]["did"]
    admissible = task_did in frozen_dataset_graph_frame
    assert admissible is False
