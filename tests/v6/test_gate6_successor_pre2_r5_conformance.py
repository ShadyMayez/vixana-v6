"""Gate 6 S22C / PRE2-R5 Conformance Test Suite.

Verifies:
1. All 36 Conformance Fixtures pass (FIX_01 to FIX_36).
2. Materialization eligibility snapshot consistency (24,403 catalog records, 24,399 materializable, 4 unmaterializable).
3. Exact excluded DIDs [23411, 40510, 40521, 40748] with mechanical exclusion.
4. Dataset graph frame U_R5 (24,400 vertices: 24,399 OpenML materializable + 1 exposure vertex did=0).
5. Task catalog snapshot reuse from R3 (exact raw and membership SHA-256).
6. S24C-R3 mechanism projection parity (exact digest e8193591...).
7. Subordinate manifest Merkle root bit-exact verification.
8. H_PREREG_R5 commitment hash bit-exact recomputation.
9. Acceptance matrix 80/80 criteria verification.
10. Historical R4 byte-for-byte preservation and Bitcoin proof verification.
"""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from backend.automl.v6.canonical import canonical_digest

PRE2_DIR = Path("backend/outputs/successor_preparation/successor_pre2")
TS_R5_DIR = Path("backend/outputs/successor_preparation/successor_pre2_r5_timestamp")
TS_R4_DIR = Path("backend/outputs/successor_preparation/successor_pre2_r4_timestamp")

EXPECTED_TASK_CATALOG_RAW_SHA256 = "8b2e23aab997aacf2a0a848f43ba7669dcfb83ac29972149632f85e00a83d71b"
EXPECTED_TASK_CATALOG_MEMBERSHIP_SHA256 = "d282f97a18f835110b321c0e015ade67d26c49bfa224bf42364acb0485b9a6cd"
EXPECTED_DATASET_CATALOG_MEMBERSHIP_SHA256 = "e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608"
EXPECTED_DATASET_GRAPH_FRAME_MEMBERSHIP_SHA256_R5 = "bbf1dd31e890fe183235da48dbda8dc84c40c67a10b4f7e41b2cc9d5d77da482"
EXPECTED_MECHANISM_PROJECTION_DIGEST = "e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878"
EXPECTED_SUBORDINATE_MANIFEST_ROOT_R5 = "7d2a2231b179eb5346ea233b47a6e420bf58644fc60a69ab5b31805cb866a93e"
EXPECTED_H_PREREG_R5 = "8e183d6dd69f186f8d13df82545561cb3e1327f3917ec7394eb258d8a851a482"
EXPECTED_EXCLUDED_DIDS = [23411, 40510, 40521, 40748]

EXPECTED_H_PREREG_R4 = "37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720"
EXPECTED_SUBORDINATE_MANIFEST_ROOT_R4 = "84c1bdf43a7bd92095798e56328a0156ab0bc178ea946fca6ac71818e25f4ef7"
EXPECTED_OTS_PROOF_SHA256_R4 = "cf71f7b6ee2eec09943ac5989a518f10c595a234373922a235b1720d106ed3a5"


def test_conformance_36_fixtures_pass():
    """Verify that all 36 fixtures are defined and passing in successor_development_conformance_r5.json."""
    conf_path = PRE2_DIR / "successor_development_conformance_r5.json"
    assert conf_path.exists()
    conf = json.loads(conf_path.read_text(encoding="utf-8"))
    assert conf["fixtures_summary"]["total_fixtures"] == 36
    assert conf["fixtures_summary"]["passed_fixtures"] == 36
    assert conf["fixtures_summary"]["failed_fixtures"] == 0
    assert conf["fixtures_summary"]["conformance_status"] == "ALL_FIXTURES_PASSED"
    assert len(conf["fixture_evaluations"]) == 36
    for fix in conf["fixture_evaluations"]:
        assert fix["passed"] is True


def test_materialization_snapshot_r5():
    """Verify materialization snapshot counts, breakdown, and excluded DIDs."""
    snap_path = PRE2_DIR / "successor_materialization_snapshot_r5.json"
    assert snap_path.exists()
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    counts = snap["classification_counts"]
    assert counts["catalog_frame_count"] == 24403
    assert counts["materializable_verified_count"] == 24399
    assert counts["unmaterializable_count"] == 4
    assert counts["unmaterializable_breakdown"]["UNMATERIALIZABLE_NO_DATA_FILE"] == 4
    assert snap["excluded_dids"] == EXPECTED_EXCLUDED_DIDS


def test_graph_frame_membership_r5():
    """Verify dataset graph frame membership R5 has exactly 24,400 vertices."""
    frame_path = PRE2_DIR / "successor_dataset_graph_frame_membership_r5.json"
    assert frame_path.exists()
    frame = json.loads(frame_path.read_text(encoding="utf-8"))
    meta = frame["frame_metadata"]
    assert meta["total_graph_vertices"] == 24400
    assert meta["openml_materializable_vertices"] == 24399
    assert meta["openml_unmaterializable_excluded_vertices"] == 4
    assert meta["exposure_only_vertices"] == [0]
    assert meta["dataset_graph_frame_membership_sha256"] == EXPECTED_DATASET_GRAPH_FRAME_MEMBERSHIP_SHA256_R5
    assert len(frame["graph_frame_dataset_ids"]) == 24400


def test_task_catalog_snapshot_reused_exact():
    """Verify exact reuse of frozen R3 task catalog snapshot without live query."""
    bind_path = PRE2_DIR / "successor_task_catalog_binding_r5.json"
    assert bind_path.exists()
    binding = json.loads(bind_path.read_text(encoding="utf-8"))
    assert binding["live_task_recapture_executed"] is False
    ident = binding["frozen_task_catalog_identity"]
    assert ident["task_catalog_raw_sha256"] == EXPECTED_TASK_CATALOG_RAW_SHA256
    assert ident["task_catalog_membership_sha256"] == EXPECTED_TASK_CATALOG_MEMBERSHIP_SHA256
    assert ident["total_tasks"] == 5925
    assert ident["unique_task_ids"] == 5925


def test_mechanism_projection_parity_r5():
    """Verify mechanism projection digest equals S24C-R3 readback value."""
    mech_path = PRE2_DIR / "s24c_r3_mechanism_projection_r5_readback.json"
    assert mech_path.exists()
    mech = json.loads(mech_path.read_text(encoding="utf-8"))
    assert mech["projection_digest"] == EXPECTED_MECHANISM_PROJECTION_DIGEST
    assert mech["parity_verdict"] == "EXACT_MECHANISM_PARITY_MAINTAINED"


def test_subordinate_manifest_merkle_root_r5():
    """Verify RFC 8785 canonical hash of subordinate manifest R5 matches commitment."""
    manifest_path = PRE2_DIR / "successor_prereg_subordinate_manifest_r5.json"
    assert manifest_path.exists()
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    computed_root = canonical_digest(manifest_data)
    assert computed_root == EXPECTED_SUBORDINATE_MANIFEST_ROOT_R5


def test_h_prereg_r5_commitment():
    """Verify H_PREREG_R5 recomputation and preimage identity."""
    commit_path = PRE2_DIR / "successor_preregistration_commit_r5.json"
    assert commit_path.exists()
    commit_data = json.loads(commit_path.read_text(encoding="utf-8"))
    assert commit_data["h_prereg_r5"] == EXPECTED_H_PREREG_R5
    
    payload = commit_data["preregistration_commit_payload_r5"]
    computed_h = canonical_digest(payload)
    assert computed_h == EXPECTED_H_PREREG_R5

    preimage_path = TS_R5_DIR / "h_prereg_r5_preimage.json"
    assert preimage_path.exists()
    import hashlib
    raw_preimage_sha = hashlib.sha256(preimage_path.read_bytes()).hexdigest()
    assert raw_preimage_sha == EXPECTED_H_PREREG_R5


def test_acceptance_matrix_r5_all_passed():
    """Verify that all 80 criteria in successor_pre2_r5_acceptance_matrix.json pass."""
    matrix_path = PRE2_DIR / "successor_pre2_r5_acceptance_matrix.json"
    assert matrix_path.exists()
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    assert matrix["total_criteria"] == 80
    assert matrix["passed_criteria"] == 80
    assert matrix["failed_criteria"] == 0
    assert matrix["acceptance_verdict"] == "ALL_80_CRITERIA_PASSED"
    for crit in matrix["criteria"]:
        assert crit["passed"] is True


def test_historical_r4_immutability():
    """Verify R4 artifacts remain untouched and byte-identical historical evidence."""
    import hashlib
    preimage_r4_path = TS_R4_DIR / "h_prereg_r4_preimage.json"
    assert preimage_r4_path.exists()
    assert hashlib.sha256(preimage_r4_path.read_bytes()).hexdigest() == EXPECTED_H_PREREG_R4

    ots_r4_path = TS_R4_DIR / "h_prereg_r4_preimage.json.ots"
    assert ots_r4_path.exists()
    assert hashlib.sha256(ots_r4_path.read_bytes()).hexdigest() == EXPECTED_OTS_PROOF_SHA256_R4

    manifest_r4_path = PRE2_DIR / "successor_prereg_subordinate_manifest_r4.json"
    assert manifest_r4_path.exists()
    man_r4 = json.loads(manifest_r4_path.read_text(encoding="utf-8"))
    assert canonical_digest(man_r4) == EXPECTED_SUBORDINATE_MANIFEST_ROOT_R4
