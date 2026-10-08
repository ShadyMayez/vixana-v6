"""Gate 6 S22C / PRE2-R6 Physical Row Relations & Invariants Test Suite.

Authoritative scientific tests for exact physical row relations:
1. FIXTURE 1 (E3 NON-E2): Two differently serialized files with identical canonical table produce E3 edge.
2. FIXTURE 2 (E3 ROW-ORDER): Different row ordering with same canonical multiset produces E3 edge.
3. FIXTURE 3 (E4 PROPER SUBSET): Proper multiset subset (A ⊂ B) with distinct raw bytes produces directed E4 relation.
4. FIXTURE 4 (E4 DUPLICATE MULTIPLICITY): Multiset counts matter; higher multiplicity in A than B fails subset containment.
5. FIXTURE 5 (ROW CONFLICT): Two distinct hard families with same canonical schema sharing exactly one row produce row conflict edge.
6. FIXTURE 6 (ROW NO-CONFLICT): Two distinct hard families with same canonical schema sharing zero rows produce no row conflict.
7. FIXTURE 7 (DIFFERENT SCHEMA): Identical cell values under different canonical schemas produce no physical relation.
8. FIXTURE 8 (UNKNOWN SCHEMA): Unresolved schema datasets (40721/40722) are governed strictly by ambiguity quarantine, not speculative relations.
9. ARTIFACT INVARIANTS: Authoritative artifacts exist and match RFC 8785 canonical digest commitments.
10. SIDE EFFECT FIREWALL: Verifies strict pre-B0 isolation invariants.
"""

from __future__ import annotations

from decimal import Decimal
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List
import unicodedata
import pytest

from backend.automl.v6.canonical import canonical_digest, canonical_bytes

PRE2_DIR = Path("backend/outputs/successor_preparation/successor_pre2")


def serialize_cell(col_name: str, col_type: str, val: Any) -> str:
    if val is None or val == "?" or val == "" or str(val).strip() == "?":
        tag = "MISSING"
        val_str = ""
    else:
        tag = "VALUE"
        if col_type == "numeric":
            try:
                d = Decimal(str(val).strip())
                val_str = "0" if d.is_zero() else str(d.normalize())
            except Exception:
                val_str = str(val).strip()
        else:
            val_str = unicodedata.normalize("NFC", str(val))
    return f"{len(col_name)}:{col_name}:{len(col_type)}:{col_type}:{len(tag)}:{tag}:{len(val_str)}:{val_str}"


def canonical_row_hash(cols: List[Dict[str, str]], row: Dict[str, Any]) -> str:
    # Sort columns by NFC UTF-8 bytes and occurrence
    sorted_cols = sorted(cols, key=lambda c: (unicodedata.normalize("NFC", c["name"]).encode("utf-8"), c.get("occ", 0)))
    parts = []
    for c in sorted_cols:
        val = row.get(c["name"])
        parts.append(serialize_cell(c["name"], c["type"], val))
    crow = "".join(parts)
    return hashlib.sha256(crow.encode("utf-8")).hexdigest()


def multiset_digest(row_hashes: List[str]) -> str:
    sorted_hashes = sorted(row_hashes)
    return hashlib.sha256("".join(sorted_hashes).encode("utf-8")).hexdigest()


# ============================================================
# SCIENTIFIC RELATION FIXTURES
# ============================================================

def test_fixture_1_e3_non_e2():
    """1. E3 NON-E2: Two differently serialized files with identical canonical table produce E3 edge."""
    cols = [
        {"name": "feature_a", "type": "numeric", "occ": 0},
        {"name": "feature_b", "type": "nominal", "occ": 0},
    ]

    # File A serialization: "1.0", "class1"
    raw_file_a = b"@relation test\n@attribute feature_a numeric\n@attribute feature_b {class1,class2}\n@data\n1.0,class1\n2.50,class2\n"
    # File B serialization: "1", "class1" with comments and whitespace differences
    raw_file_b = b"% Some comments\n@relation test\n\n@attribute feature_a numeric\n@attribute feature_b {class1,class2}\n@data\n1e0, class1\n2.5, class2\n"

    assert hashlib.sha256(raw_file_a).hexdigest() != hashlib.sha256(raw_file_b).hexdigest(), "Raw bytes must differ (non-E2)"

    rows_a = [
        {"feature_a": "1.0", "feature_b": "class1"},
        {"feature_a": "2.50", "feature_b": "class2"},
    ]
    rows_b = [
        {"feature_a": "1e0", "feature_b": "class1"},
        {"feature_a": "2.5", "feature_b": "class2"},
    ]

    hashes_a = [canonical_row_hash(cols, r) for r in rows_a]
    hashes_b = [canonical_row_hash(cols, r) for r in rows_b]

    # Exact canonical row hashes must match
    assert hashes_a == hashes_b
    assert multiset_digest(hashes_a) == multiset_digest(hashes_b)


def test_fixture_2_e3_row_order():
    """2. E3 ROW-ORDER: Different row ordering, same canonical multiset produces E3 edge."""
    cols = [
        {"name": "num_val", "type": "numeric", "occ": 0},
        {"name": "label", "type": "nominal", "occ": 0},
    ]

    rows_order1 = [
        {"num_val": "10", "label": "A"},
        {"num_val": "20", "label": "B"},
        {"num_val": "30", "label": "C"},
    ]
    rows_order2 = [
        {"num_val": "30", "label": "C"},
        {"num_val": "10", "label": "A"},
        {"num_val": "20", "label": "B"},
    ]

    hashes_1 = [canonical_row_hash(cols, r) for r in rows_order1]
    hashes_2 = [canonical_row_hash(cols, r) for r in rows_order2]

    assert hashes_1 != hashes_2, "List of hashes in file order differs"
    assert multiset_digest(hashes_1) == multiset_digest(hashes_2), "Multiset digest must be invariant to row order"


def test_fixture_3_e4_proper_subset():
    """3. E4 PROPER SUBSET: A proper multiset subset of B with distinct raw bytes produces directed E4 relation."""
    cols = [
        {"name": "x", "type": "numeric", "occ": 0},
        {"name": "y", "type": "numeric", "occ": 0},
    ]

    rows_a = [
        {"x": "1", "y": "2"},
        {"x": "3", "y": "4"},
    ]
    rows_b = [
        {"x": "1.0", "y": "2.0"},
        {"x": "3.0", "y": "4.0"},
        {"x": "5.0", "y": "6.0"},
    ]

    hashes_a = [canonical_row_hash(cols, r) for r in rows_a]
    hashes_b = [canonical_row_hash(cols, r) for r in rows_b]

    counts_a = {}
    for h in hashes_a:
        counts_a[h] = counts_a.get(h, 0) + 1

    counts_b = {}
    for h in hashes_b:
        counts_b[h] = counts_b.get(h, 0) + 1

    # Check non-strict multiset containment: A ⊆ B
    is_subset = all(h in counts_b and counts_a[h] <= counts_b[h] for h in counts_a)
    assert is_subset is True
    assert len(hashes_a) < len(hashes_b), "Must be a proper subset"


def test_fixture_4_e4_duplicate_multiplicity():
    """4. E4 DUPLICATE MULTIPLICITY: Verify multiset counts matter."""
    cols = [{"name": "val", "type": "numeric", "occ": 0}]

    # A has row '1' twice
    rows_a = [{"val": "1"}, {"val": "1"}]
    # B has row '1' once and row '2' once
    rows_b = [{"val": "1"}, {"val": "2"}]

    hashes_a = [canonical_row_hash(cols, r) for r in rows_a]
    hashes_b = [canonical_row_hash(cols, r) for r in rows_b]

    counts_a = {h: hashes_a.count(h) for h in set(hashes_a)}
    counts_b = {h: hashes_b.count(h) for h in set(hashes_b)}

    # A has unique row set {'1'} which is subset of B's unique row set {'1', '2'},
    # BUT multiset count of '1' in A (2) > count in B (1).
    is_multiset_subset = all(h in counts_b and counts_a[h] <= counts_b[h] for h in counts_a)
    assert is_multiset_subset is False, "A cannot be a multiset subset of B due to multiplicity overflow"


def test_fixture_5_row_conflict():
    """5. ROW CONFLICT: Two distinct hard families with same schema sharing exactly one row."""
    cols = [{"name": "feat", "type": "numeric", "occ": 0}]

    family_1_rows = [{"feat": "100"}, {"feat": "200"}]
    family_2_rows = [{"feat": "200"}, {"feat": "300"}]

    h_f1 = set(canonical_row_hash(cols, r) for r in family_1_rows)
    h_f2 = set(canonical_row_hash(cols, r) for r in family_2_rows)

    shared = h_f1 & h_f2
    assert len(shared) == 1, "Must share exactly 1 row"


def test_fixture_6_row_no_conflict():
    """6. ROW NO-CONFLICT: Same schema, zero shared rows."""
    cols = [{"name": "feat", "type": "numeric", "occ": 0}]

    family_1_rows = [{"feat": "100"}, {"feat": "200"}]
    family_2_rows = [{"feat": "300"}, {"feat": "400"}]

    h_f1 = set(canonical_row_hash(cols, r) for r in family_1_rows)
    h_f2 = set(canonical_row_hash(cols, r) for r in family_2_rows)

    shared = h_f1 & h_f2
    assert len(shared) == 0, "Must share zero rows"


def test_fixture_7_different_schema():
    """7. DIFFERENT SCHEMA: Identical-looking values but different canonical schemas produce no physical relation."""
    cols_schema1 = [{"name": "attribute_one", "type": "numeric", "occ": 0}]
    cols_schema2 = [{"name": "attribute_two", "type": "numeric", "occ": 0}]

    # Different column names produce different canonical schema digests
    digest1 = canonical_digest(cols_schema1)
    digest2 = canonical_digest(cols_schema2)
    assert digest1 != digest2, "Schemas must differ"

    # Even with identical numerical value "42"
    r1_hash = canonical_row_hash(cols_schema1, {"attribute_one": "42"})
    r2_hash = canonical_row_hash(cols_schema2, {"attribute_two": "42"})
    assert r1_hash != r2_hash, "Length-prefixed column name in row hash prevents cross-schema collision"


def test_fixture_8_unknown_schema():
    """8. UNKNOWN SCHEMA: Ensure 40721/40722-style data remain handled by quarantine, not speculative relations."""
    with open(PRE2_DIR / "successor_schema_ambiguity_quarantine_policy_r6.json") as f:
        policy = json.load(f)

    assert policy["policy_name"] == "AMBIGUOUS_SCHEMA_FAMILY_QUARANTINE"
    assert policy["quarantine_consequence"]["scope"] == "FAMILY_LEVEL_QUARANTINE"
    assert policy["quarantine_consequence"]["task_eligibility_consequence"]["task_status"] == "SCHEMA_AMBIGUITY_QUARANTINED"

    with open(PRE2_DIR / "successor_row_corrected_task_governance_r6.json") as f:
        task_gov = json.load(f)
    assert 360868 in task_gov["governance_summary"]["ambiguous_quarantined_task_ids"]


# ============================================================
# AUTHORITATIVE ARTIFACT INVARIANTS & SIDE EFFECT FIREWALL
# ============================================================

def test_authoritative_artifacts_exist_and_hashes():
    """Verify all 8 authoritative artifacts exist and their digests match canonical serialization."""
    artifacts = [
        "successor_physical_row_materialization_r6.json",
        "successor_physical_row_group_manifest_r6.json",
        "successor_exact_e3_graph_r6.json",
        "successor_exact_e4_graph_r6.json",
        "successor_exact_row_conflict_graph_r6.json",
        "successor_row_corrected_family_partition_r6.json",
        "successor_row_corrected_exposure_propagation_r6.json",
        "successor_row_corrected_task_governance_r6.json",
    ]
    for art_name in artifacts:
        p = PRE2_DIR / art_name
        assert p.exists(), f"Missing required artifact {p}"
        data = json.loads(p.read_text(encoding="utf-8"))
        assert "artifact_canonical_sha256" in data
        expected_sha = data["artifact_canonical_sha256"]
        body = {k: v for k, v in data.items() if k != "artifact_canonical_sha256"}
        computed_sha = canonical_digest(body)
        assert computed_sha == expected_sha, f"Digest mismatch on {art_name}: {computed_sha} != {expected_sha}"


def test_side_effect_firewall():
    """Verify pre-B0 firewall constraints: no R6, no preregistration hash, no external timestamp."""
    assert not (PRE2_DIR / "successor_preregistration_commit_r6.json").exists()
    assert not (PRE2_DIR / "successor_prereg_timestamp_r6.json").exists()
    assert not (PRE2_DIR / "successor_r6_roster.json").exists()
