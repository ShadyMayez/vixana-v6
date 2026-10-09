"""Gate 6 S22C / PRE2-R6 Final Authoritative Graph Closure R2 Conformance Test Suite.

Verifies:
1. Conservative Universe Artifact invariants (4,773 DIDs, digest df977cab...).
2. Verified Family Partition Artifact invariants (3,208 families, 670 multi-DID, 6,027 hard edges).
3. Row-Conflict Graph Artifact invariants (0 cross-family conflict edges, 0 quarantined families).
4. Exposure Propagation Artifact invariants (78 exposure DIDs, 77 exposed families, 342 exposed DIDs, 754 tasks).
5. Task Governance Reason-Codes Artifact invariants (5,925 tasks, exactly 12 quarantined in OPENML_DATASET:50).
6. Master Final Graph Closure Artifact invariants (digests, losslessness matrix, side-effect firewall).
7. Immutability of quarantine policy and E2 verified graph.
"""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from backend.automl.v6.canonical import canonical_digest

PRE2_DIR = Path("backend/outputs/successor_preparation/successor_pre2")

EXPECTED_UNIVERSE_MEMBERSHIP_SHA256 = "df977cab39687c1ec77ed94f5c8b9d392fdaad2a884586e79854e04489bc239e"
EXPECTED_SEED_MEMBERSHIP_SHA256 = "f005e14c35d60dfa240fec8319946004918b69f6fffd2d05f96481e96c589ce4"
EXPECTED_CLOSURE_MEMBERSHIP_SHA256 = "8216b38ee81f4aa391457514e4e0f015f5b0a06e93b2eeb5783922337b28d29c"
EXPECTED_QUARANTINE_POLICY_CANONICAL_SHA256 = "5f1fa3dcbd864e46cdd0c46c7f38e91225e1f3c320dca297554e7702fc902e0e"
EXPECTED_E2_GRAPH_CANONICAL_SHA256 = "0914acff877b6b0b1cdd37a29c99a482337781c485caec4e93d6f7ce521935a5"

EXPECTED_PARTITION_DIGEST = "f6abdddf3c5bc24d3742e8b9c3da4fbbeed7b598e1b6a7e59db9234b939cc2d1"
EXPECTED_CONFLICT_DIGEST = "189398492c18c4d79c21901a7c9dc8285af81380dc4ca8b7e47d2089b660a44b"
EXPECTED_EXPOSURE_DIGEST = "cbd26b74c1db9387f06e1ef08d1ddbcdf7e69dc0d84f98ce8fb18af3338d4c01"
EXPECTED_REASON_CODES_DIGEST = "faed8d0441a5305c97fbbec6648cd6523730f83a5dbf8eeb980b68ffed7062ea"
EXPECTED_MASTER_CLOSURE_DIGEST = "9a6b8ca82ca75af364ff867b75c7fed3055ffde21a72e70895e92be8a2c587da"
EXPECTED_GRAPH_CANONICAL_SHA256 = "2e86718a17f4803808d7c75a65c478e51d4fca7d967d16e3419522efe2313362"

EXPECTED_QUARANTINED_TASK_IDS = [49, 279, 1813, 1929, 1983, 145804, 167167, 233206, 360868, 360869, 361498, 363513]


def test_conservative_universe_artifact():
    path = PRE2_DIR / "successor_final_conservative_universe_r6.json"
    assert path.exists(), f"Missing {path}"
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["schema_version"] == "vixana.v6.successor-conservative-universe/1.0"
    assert data["step_id"] == "G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2"
    assert data["seed_frame"]["task_linked_did_count"] == 2940
    assert data["seed_frame"]["exposure_did_count"] == 78
    assert data["seed_frame"]["seed_union_count"] == 2947
    assert data["seed_frame"]["seed_frame_membership_sha256"] == EXPECTED_SEED_MEMBERSHIP_SHA256

    assert data["verified_closure"]["verified_closure_did_count"] == 4770
    assert data["verified_closure"]["verified_closure_membership_sha256"] == EXPECTED_CLOSURE_MEMBERSHIP_SHA256

    assert data["conservative_bound"]["conservative_bound_addition_count"] == 3
    assert data["conservative_bound"]["conservative_bound_addition_dids"] == [40723, 40724, 40725]

    assert data["final_conservative_universe_did_count"] == 4773
    assert data["final_conservative_universe_membership_sha256"] == EXPECTED_UNIVERSE_MEMBERSHIP_SHA256
    assert len(data["universe_dids"]) == 4773

    # Recompute membership sha
    assert canonical_digest(data["universe_dids"]) == EXPECTED_UNIVERSE_MEMBERSHIP_SHA256

    # Recompute artifact canonical digest
    body = {k: v for k, v in data.items() if k != "artifact_canonical_sha256"}
    assert canonical_digest(body) == data["artifact_canonical_sha256"]


def test_verified_family_partition_artifact():
    path = PRE2_DIR / "successor_final_verified_family_partition_r6.json"
    assert path.exists(), f"Missing {path}"
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["schema_version"] == "vixana.v6.successor-verified-family-partition/1.0"
    assert data["step_id"] == "G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2"
    assert data["universe_did_count"] == 4773
    assert data["universe_membership_sha256"] == EXPECTED_UNIVERSE_MEMBERSHIP_SHA256

    counts = data["hard_edge_counts"]
    assert counts["e1_edge_count"] == 5022
    assert counts["e2_edge_count"] == 2503
    assert counts["e3_edge_count"] == 2087
    assert counts["e4_edge_count"] == 2087
    assert counts["e5_edge_count"] == 934
    assert counts["e6_edge_count"] == 0
    assert counts["union_hard_edge_count"] == 6027

    metrics = data["partition_metrics"]
    assert metrics["verified_hard_family_count"] == 3208
    assert metrics["verified_multi_did_family_count"] == 670
    assert metrics["verified_singleton_family_count"] == 2538
    assert metrics["max_verified_hard_family_size"] == 78
    assert metrics["task_bearing_family_count"] == 2021

    assert len(data["families"]) == 3208
    body = {k: v for k, v in data.items() if k != "artifact_canonical_sha256"}
    computed = canonical_digest(body)
    assert computed == EXPECTED_PARTITION_DIGEST
    assert data["artifact_canonical_sha256"] == EXPECTED_PARTITION_DIGEST


def test_row_conflict_graph_artifact():
    path = PRE2_DIR / "successor_final_row_conflict_graph_r6.json"
    assert path.exists(), f"Missing {path}"
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["schema_version"] == "vixana.v6.successor-row-conflict-graph/1.0"
    assert data["step_id"] == "G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2"
    metrics = data["conflict_metrics"]
    assert metrics["vertex_family_count"] == 3208
    assert metrics["row_conflict_edge_count"] == 0
    assert metrics["row_conflict_component_count"] == 3208
    assert metrics["row_conflict_quarantined_hard_family_count"] == 0
    assert data["conflict_edges"] == []
    assert data["quarantined_family_keys"] == []

    body = {k: v for k, v in data.items() if k != "artifact_canonical_sha256"}
    computed = canonical_digest(body)
    assert computed == EXPECTED_CONFLICT_DIGEST
    assert data["artifact_canonical_sha256"] == EXPECTED_CONFLICT_DIGEST


def test_exposure_propagation_artifact():
    path = PRE2_DIR / "successor_final_exposure_propagation_r6.json"
    assert path.exists(), f"Missing {path}"
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["schema_version"] == "vixana.v6.successor-exposure-propagation/1.0"
    assert data["step_id"] == "G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2"
    metrics = data["exposure_metrics"]
    assert metrics["exposure_identity_count"] == 78
    assert metrics["exposed_hard_family_count"] == 77
    assert metrics["exposed_did_count"] == 342
    assert metrics["exposed_task_count"] == 754
    assert metrics["clean_hard_family_count"] == 3131
    assert metrics["clean_did_count"] == 4431

    assert "OPENML_DATASET:50" in data["exposed_family_keys"]
    assert 50 in data["exposed_dids"]

    body = {k: v for k, v in data.items() if k != "artifact_canonical_sha256"}
    computed = canonical_digest(body)
    assert computed == EXPECTED_EXPOSURE_DIGEST
    assert data["artifact_canonical_sha256"] == EXPECTED_EXPOSURE_DIGEST


def test_task_governance_reason_codes_artifact():
    path = PRE2_DIR / "successor_final_task_governance_reason_codes_r6.json"
    assert path.exists(), f"Missing {path}"
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["schema_version"] == "vixana.v6.successor-task-governance-reason-codes/1.0"
    assert data["step_id"] == "G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2"
    assert data["total_catalog_tasks"] == 5925
    summary = data["reason_code_summary"]
    assert summary["development_lineage_exposed_task_count"] == 754
    assert summary["schema_ambiguity_quarantined_task_count"] == 12
    assert summary["row_overlap_ambiguous_task_count"] == 0
    assert summary["both_exposed_and_quarantined_task_count"] == 12
    assert summary["clean_governance_task_count"] == 5171

    assert data["quarantined_task_ids"] == EXPECTED_QUARANTINED_TASK_IDS

    # Check the 12 quarantined tasks in detail
    task_map = {tr["task_id"]: tr for tr in data["task_reason_codes"]}
    for q_tid in EXPECTED_QUARANTINED_TASK_IDS:
        assert q_tid in task_map
        reasons = task_map[q_tid]["reason_codes"]
        assert "DEVELOPMENT_LINEAGE_EXPOSED" in reasons
        assert "SCHEMA_AMBIGUITY_QUARANTINED" in reasons

    body = {k: v for k, v in data.items() if k != "artifact_canonical_sha256"}
    computed = canonical_digest(body)
    assert computed == EXPECTED_REASON_CODES_DIGEST
    assert data["artifact_canonical_sha256"] == EXPECTED_REASON_CODES_DIGEST


def test_master_final_graph_closure_artifact():
    path = PRE2_DIR / "successor_final_graph_closure_r6.json"
    assert path.exists(), f"Missing {path}"
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["schema_version"] == "vixana.v6.successor-final-graph-closure/1.0"
    assert data["step_id"] == "G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2"
    assert data["governance_status"] == "READY_FOR_FINAL_GRAPH_CLOSURE_R2_HR1"

    metrics = data["core_metrics"]
    assert metrics["final_conservative_universe_did_count"] == 4773
    assert metrics["final_conservative_universe_membership_sha256"] == EXPECTED_UNIVERSE_MEMBERSHIP_SHA256
    assert metrics["verified_hard_family_count"] == 3208
    assert metrics["verified_multi_did_family_count"] == 670
    assert metrics["max_verified_hard_family_size"] == 78
    assert metrics["ambiguous_schema_family_count"] == 1
    assert metrics["quarantined_task_count"] == 12
    assert metrics["exposed_hard_family_count"] == 77
    assert metrics["exposed_did_count"] == 342
    assert metrics["exposed_task_count"] == 754
    assert metrics["row_conflict_quarantined_hard_family_count"] == 0

    sub_digests = data["subordinate_artifact_digests"]
    assert sub_digests["verified_family_partition_artifact_sha256"] == EXPECTED_PARTITION_DIGEST
    assert sub_digests["row_conflict_graph_artifact_sha256"] == EXPECTED_CONFLICT_DIGEST
    assert sub_digests["exposure_propagation_artifact_sha256"] == EXPECTED_EXPOSURE_DIGEST
    assert sub_digests["task_governance_reason_codes_artifact_sha256"] == EXPECTED_REASON_CODES_DIGEST

    assert data["verified_graph_canonical_sha256"] == EXPECTED_GRAPH_CANONICAL_SHA256

    matrix = data["losslessness_matrix"]
    assert matrix["E1_GLOBAL_RELATIONS_COMPLETE"] == "YES"
    assert matrix["E2_VERIFIED_RELATIONS_COMPLETE_UNDER_ACCEPTED_PROTOCOL"] == "YES"
    assert matrix["E3_VERIFIED_EDGE_GRAPH_COMPLETE"] == "YES"
    assert matrix["E4_VERIFIED_EDGE_GRAPH_COMPLETE"] == "YES"
    assert matrix["ROW_CONFLICT_VERIFIED_GRAPH_COMPLETE"] == "YES"
    assert matrix["UNKNOWN_SCHEMA_RELATIONS_EXIST"] == "YES"
    assert matrix["UNKNOWN_SCHEMA_RELATIONS_LOSSLESSLY_CONTAINED"] == "YES"
    assert matrix["SCHEMA_AMBIGUITY_QUARANTINE_APPLIED"] == "YES"
    assert matrix["CONSERVATIVE_UNIVERSE_BOUNDARY_LOSSLESS"] == "YES"
    assert matrix["PROSPECTIVE_SELECTION_INDEPENDENCE_SAFE"] == "YES"

    fw = data["side_effect_firewall"]
    assert fw["task_performance_evaluated"] is False
    assert fw["task_eligibility_evaluated"] is False
    assert fw["model_admissible_evaluated"] is False
    assert fw["family_ranking_executed"] is False
    assert fw["task_ranking_executed"] is False
    assert fw["roster_selected"] is False
    assert fw["model_sends"] == 0
    assert fw["learner_fits"] == 0
    assert fw["r6_created"] is False
    assert fw["h_prereg_r6_created"] is False
    assert fw["external_timestamp_created"] is False
    assert fw["pre3_started"] is False

    body = {k: v for k, v in data.items() if k != "artifact_canonical_sha256"}
    computed = canonical_digest(body)
    assert computed == EXPECTED_MASTER_CLOSURE_DIGEST
    assert data["artifact_canonical_sha256"] == EXPECTED_MASTER_CLOSURE_DIGEST


def test_quarantine_policy_and_e2_graph_immutability():
    q_path = PRE2_DIR / "successor_schema_ambiguity_quarantine_policy_r6.json"
    q_data = json.loads(q_path.read_text(encoding="utf-8"))
    q_body = {k: v for k, v in q_data.items() if k != "policy_canonical_sha256"}
    assert canonical_digest(q_body) == EXPECTED_QUARANTINE_POLICY_CANONICAL_SHA256

    e2_path = PRE2_DIR / "successor_e2_verified_graph_r6.json"
    e2_data = json.loads(e2_path.read_text(encoding="utf-8"))
    e2_body = {k: v for k, v in e2_data.items() if k != "e2_verified_graph_canonical_sha256"}
    assert canonical_digest(e2_body) == EXPECTED_E2_GRAPH_CANONICAL_SHA256
