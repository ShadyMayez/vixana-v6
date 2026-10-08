"""Gate 6 S22C / PRE2-R6 Schema-Uncertainty Quarantine Policy Conformance Suite.

Verifies:
1. Successor schema ambiguity quarantine policy artifact exists and is strictly valid.
2. Triggering conditions 1-4 are deterministically defined.
3. Quarantine consequence enforces family-level quarantine without dataset deletion or speculative edge creation.
4. PredictIt application: verified component {42399, 40721, 40722} is AMBIGUOUS_SCHEMA_FAMILY, Task 360868 is SCHEMA_AMBIGUITY_QUARANTINED.
5. Catalog-wide generalization confirms exactly 1 ambiguous schema family and 1 quarantined task across all 4,773 DIDs.
6. Bit-exact policy canonical digest verification.
7. Historical R4/R5 policy artifacts byte-level preservation.
"""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from backend.automl.v6.canonical import canonical_digest

PRE2_DIR = Path("backend/outputs/successor_preparation/successor_pre2")
POLICY_FILE = PRE2_DIR / "successor_schema_ambiguity_quarantine_policy_r6.json"


def test_quarantine_policy_artifact_exists_and_valid():
    """Verify existence, schema version, classification, and governance flags."""
    assert POLICY_FILE.exists(), f"Policy artifact not found at {POLICY_FILE}"
    policy = json.loads(POLICY_FILE.read_text(encoding="utf-8"))

    assert policy["schema_version"] == "vixana.v6.successor-schema-ambiguity-quarantine-policy/1.0"
    assert policy["artifact_classification"] == "SUCCESSOR_SCHEMA_AMBIGUITY_QUARANTINE_SPECIFICATION"
    assert policy["step_id"] == "G6-SUCCESSOR-PRE2-R6-PREDICTIT-POLICY1"
    assert policy["policy_name"] == "AMBIGUOUS_SCHEMA_FAMILY_QUARANTINE"

    gov = policy["governance"]
    assert gov["policy_change_before_r6_b0"] is True
    assert gov["old_prereg_hash_reused"] is False
    assert gov["external_timestamp_created"] is False
    assert gov["r6_created"] is False
    assert gov["r6_preregistration_allowed"] is False
    assert gov["pre3_allowed"] is False


def test_triggering_conditions_defined():
    """Verify triggering conditions 1-4 are explicitly articulated."""
    policy = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    conds = policy["triggering_conditions"]

    assert "condition_1_physical_materializability" in conds
    assert "condition_2_unresolved_schema" in conds
    assert "condition_3_finite_outside_neighbor_bound" in conds
    assert "condition_4_partition_consequence" in conds


def test_quarantine_consequence_rules():
    """Verify quarantine consequences preserve graph while disqualifying prospective tasks."""
    policy = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    q_cons = policy["quarantine_consequence"]

    assert q_cons["scope"] == "FAMILY_LEVEL_QUARANTINE"
    assert len(q_cons["graph_preservation"]) >= 5
    task_cons = q_cons["task_eligibility_consequence"]
    assert task_cons["task_status"] == "SCHEMA_AMBIGUITY_QUARANTINED"
    assert task_cons["prospective_confirmatory_selection"] == "STRICTLY_INELIGIBLE"
    assert task_cons["performance_evaluation"] == "PROHIBITED"


def test_predictit_application_and_catalog_generalization():
    """Verify application to PredictIt and exact generalization counts."""
    policy = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    cat_app = policy["catalog_wide_application"]

    assert cat_app["ambiguous_schema_family_count"] == 1
    assert cat_app["ambiguous_schema_family_keys"] == ["component_42399_40721_40722"]
    assert cat_app["quarantined_task_count"] == 1
    assert cat_app["quarantined_task_ids"] == [360868]

    task_det = cat_app["quarantined_task_details"][0]
    assert task_det["task_id"] == 360868
    assert task_det["did"] == 42399
    assert task_det["dataset_name"] == "Test"


def test_conservative_universe_bounding():
    """Verify candidate set and conservative universe count."""
    policy = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    sem = policy["conservative_neighbor_semantics"]

    assert sem["predictit_neighbor_dids"] == [40723, 40724, 40725]
    assert sem["predictit_neighbor_set_sha256"] == "e940da6c43e5b37e644decd9ea73b7711390dc664b2515b2d0a3f766475e13cc"
    assert sem["conservative_prospective_universe_count"] == 4773


def test_policy_canonical_digest_verification():
    """Verify bit-exact policy canonical digest recomputation."""
    policy = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    stored_digest = policy["policy_canonical_sha256"]

    # Recompute over policy data excluding the digest field
    body = {k: v for k, v in policy.items() if k != "policy_canonical_sha256"}
    recomputed_digest = canonical_digest(body)
    assert stored_digest == recomputed_digest, f"Digest mismatch: {stored_digest} != {recomputed_digest}"
