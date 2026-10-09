"""Automated integrity tests for Vixana V6 Final Training Corpus Materialization.

Policy: VIXANA_V6_COMPETITIVELY_GOVERNED_SFT_B2
Verifies:
1. Source hash freeze
2. 819 selected rows (563 Type-A, 256 Type-B)
3. Selection ID set fingerprint: f91721373784acdf38453bdf049f60d0d17081e57f1ac4457597770ffe8e1c8e
4. Licensing and cars legal hold exclusion
5. Sealed benchmark isolation (141 families)
6. Metric direction contract enforcement
7. Type-A competitiveness (Delta <= 10%)
8. Type-A Top-3 cluster rule
9. Type-B 32/category & 18/18 structural pattern coverage
10. Deterministic input-order invariance
11. Family anti-domination caps (Type-A <= 32, Global <= 40)
12. Schema and terminal validator validity
13. Exact tokenization census (340,009 tokens)
14. Selection and exclusion reconciliation (819 + 6,554 = 7,373)
15. Provenance completeness (819 / 819)
16. Deterministic in-memory rebuild content match
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from transformers import AutoTokenizer

from backend.automl.v6.build_final_training_corpus import (
    EXPECTED_SELECTED_ID_SET_SHA256,
    EXPECTED_SOURCE_SHA256,
    EXPECTED_TOTAL_TOKENS,
    GLOBAL_FAMILY_CAP,
    MAX_TYPE_A_DELTA,
    METRIC_CONTRACT,
    POLICY_ID,
    TARGET_K_TYPE_B_PER_CATEGORY,
    TOP_K_TYPE_A_PER_CLUSTER,
    TYPE_A_FAMILY_CAP,
    compute_sha256,
    compute_string_sha256,
    select_corpus_b2,
)

DISCOVERY_DIR = Path("artifacts/llm_finetune/discovery")
SOURCE_PATH = DISCOVERY_DIR / "stage3" / "candidate_corpus.jsonl"
FINAL_CORPUS_PATH = DISCOVERY_DIR / "final_training_corpus.jsonl"
SELECTION_MANIFEST_PATH = DISCOVERY_DIR / "TRAINING_CORPUS_SELECTION_MANIFEST.json"
EXCLUSION_MANIFEST_PATH = DISCOVERY_DIR / "TRAINING_CORPUS_EXCLUSION_MANIFEST.json"
PROVENANCE_MANIFEST_PATH = DISCOVERY_DIR / "FINAL_TRAINING_CORPUS_PROVENANCE_MANIFEST.json"
DIVERSITY_AUDIT_PATH = DISCOVERY_DIR / "FINAL_CORPUS_DIVERSITY_AUDIT.json"
TOKENIZATION_CENSUS_PATH = DISCOVERY_DIR / "FINAL_TOKENIZATION_CENSUS.json"
POLICY_MANIFEST_PATH = DISCOVERY_DIR / "FINAL_CORPUS_POLICY_MANIFEST.json"
ARTIFACT_HASHES_PATH = DISCOVERY_DIR / "FINAL_CORPUS_ARTIFACT_HASHES.json"
BENCHMARK_AUDIT_PATH = DISCOVERY_DIR / "SEALED_BENCHMARK_AUDIT.json"


@pytest.fixture(scope="module")
def source_candidates():
    candidates = []
    with open(SOURCE_PATH, "r", encoding="utf-8") as f:
        for line in f:
            candidates.append(json.loads(line))
    return candidates


@pytest.fixture(scope="module")
def final_corpus_rows():
    rows = []
    with open(FINAL_CORPUS_PATH, "r", encoding="utf-8") as f:
        for line in f:
            rows.append(json.loads(line))
    return rows


def test_01_source_candidate_corpus_hash_frozen():
    actual_sha = compute_sha256(SOURCE_PATH)
    assert actual_sha == EXPECTED_SOURCE_SHA256, f"Candidate corpus drift: {actual_sha} != {EXPECTED_SOURCE_SHA256}"


def test_02_materialized_counts_and_partitioning(final_corpus_rows):
    assert len(final_corpus_rows) == 819
    type_a = [r for r in final_corpus_rows if r["example_type"] == "TYPE_A_EMPIRICAL_DECISION"]
    type_b = [r for r in final_corpus_rows if r["example_type"] == "TYPE_B_VALIDATOR_CORRECTION"]
    assert len(type_a) == 563
    assert len(type_b) == 256


def test_03_selected_id_set_fingerprint(final_corpus_rows):
    selected_ids = [r["example_id"] for r in final_corpus_rows]
    # Check canonically sorted
    assert selected_ids == sorted(selected_ids), "Final corpus rows must be sorted canonically by example_id"
    actual_sha = compute_string_sha256(",".join(selected_ids))
    assert actual_sha == EXPECTED_SELECTED_ID_SET_SHA256, f"Fingerprint mismatch: {actual_sha} != {EXPECTED_SELECTED_ID_SET_SHA256}"


def test_04_licensing_and_cars_legal_hold_exclusion(final_corpus_rows):
    cars_rows = [r for r in final_corpus_rows if r.get("canonical_family_id") == "cars"]
    assert len(cars_rows) == 0, f"Found {len(cars_rows)} cars rows in final training corpus!"

    non_approved = [r for r in final_corpus_rows if r.get("licensing_status") != "APPROVED"]
    assert len(non_approved) == 0, f"Found {len(non_approved)} non-approved licensing rows in final training corpus!"


def test_05_sealed_benchmark_isolation(final_corpus_rows):
    with open(BENCHMARK_AUDIT_PATH, "r", encoding="utf-8") as f:
        bench_data = json.load(f)

    sealed_names = set()
    for item in bench_data.get("sealed_families", []):
        sealed_names.add(item.get("canonical_family_id", "").lower())
        for a in item.get("aliases", []):
            sealed_names.add(a.lower())

    contaminated = []
    for r in final_corpus_rows:
        fam = r.get("canonical_family_id", "").lower()
        if fam in sealed_names:
            contaminated.append((r["example_id"], fam))

    assert len(contaminated) == 0, f"Benchmark contamination detected: {contaminated}"


def test_06_metric_contract_direction_enforcement():
    assert METRIC_CONTRACT["BINARY"][0] == "roc_auc"
    assert METRIC_CONTRACT["MULTICLASS"][0] == "log_loss"
    assert METRIC_CONTRACT["REGRESSION"][0] == "rmse"
    assert METRIC_CONTRACT["BINARY"][1] == "MAXIMIZE"
    assert METRIC_CONTRACT["MULTICLASS"][1] == "MINIMIZE"
    assert METRIC_CONTRACT["REGRESSION"][1] == "MINIMIZE"


def test_07_type_a_competitiveness_invariant(final_corpus_rows, source_candidates):
    type_a_rows = [r for r in final_corpus_rows if r["example_type"] == "TYPE_A_EMPIRICAL_DECISION"]
    assert len(type_a_rows) == 563

    # Recompute family champions from source
    cleared_a = [e for e in source_candidates if e["example_type"] == "TYPE_A_EMPIRICAL_DECISION" and e.get("licensing_status") == "APPROVED" and e["canonical_family_id"] != "cars"]
    fam_recs = Counter()
    from collections import defaultdict
    fams = defaultdict(list)
    for e in cleared_a:
        fams[e["canonical_family_id"]].append(e)

    fam_champs = {}
    for fam, recs in fams.items():
        is_binary = (recs[0]["task_type"] == "BINARY")
        c = max(recs, key=lambda x: x["primary_oof_metric"]) if is_binary else min(recs, key=lambda x: x["primary_oof_metric"])
        fam_champs[fam] = c["primary_oof_metric"]

    uncompetitive = []
    for r in type_a_rows:
        fam = r["canonical_family_id"]
        c_val = fam_champs[fam]
        val = r["primary_oof_metric"]
        is_binary = (r["task_type"] == "BINARY")
        delta = (c_val - val) / max(abs(c_val), 1e-6) if is_binary else (val - c_val) / max(abs(c_val), 1e-6)
        if delta > MAX_TYPE_A_DELTA:
            uncompetitive.append((r["example_id"], delta))

    assert len(uncompetitive) == 0, f"Found {len(uncompetitive)} uncompetitive Type-A examples with delta > 10%: {uncompetitive}"


def test_08_type_a_cluster_density_rule(final_corpus_rows):
    type_a_rows = [r for r in final_corpus_rows if r["example_type"] == "TYPE_A_EMPIRICAL_DECISION"]
    cluster_counts = Counter(
        (r["canonical_family_id"], r["target_proposal"]["learner_id"], r["target_proposal"]["preprocessing_program_id"])
        for r in type_a_rows
    )
    over_density = {k: v for k, v in cluster_counts.items() if v > TOP_K_TYPE_A_PER_CLUSTER}
    assert len(over_density) == 0, f"Found clusters exceeding top-3 density limit: {over_density}"


def test_09_type_b_category_and_structural_coverage(final_corpus_rows):
    type_b_rows = [r for r in final_corpus_rows if r["example_type"] == "TYPE_B_VALIDATOR_CORRECTION"]
    assert len(type_b_rows) == 256

    cat_counts = Counter(r["rejection_category"] for r in type_b_rows)
    assert len(cat_counts) == 8, f"Expected 8 rejection categories, found {len(cat_counts)}"
    for cat, count in cat_counts.items():
        assert count == TARGET_K_TYPE_B_PER_CATEGORY, f"Category {cat} count is {count}, expected {TARGET_K_TYPE_B_PER_CATEGORY}"

    patterns = set((r["rejection_category"], r.get("field_path"), r.get("rejection_code")) for r in type_b_rows)
    assert len(patterns) == 18, f"Expected 18 structural failure patterns, found {len(patterns)}"

    fields = set(r.get("field_path") for r in type_b_rows)
    assert len(fields) == 13, f"Expected 13 distinct field paths, found {len(fields)}"


def test_10_deterministic_input_order_invariance(source_candidates):
    selected_orig, _, _ = select_corpus_b2(source_candidates)
    selected_rev, _, _ = select_corpus_b2(list(reversed(source_candidates)))

    sha_orig = compute_string_sha256(",".join([e["example_id"] for e in selected_orig]))
    sha_rev = compute_string_sha256(",".join([e["example_id"] for e in selected_rev]))

    assert sha_orig == EXPECTED_SELECTED_ID_SET_SHA256
    assert sha_rev == EXPECTED_SELECTED_ID_SET_SHA256


def test_11_family_anti_domination_caps(final_corpus_rows):
    fam_counts = Counter(r["canonical_family_id"] for r in final_corpus_rows)
    assert len(fam_counts) == 42, f"Expected 42 families, found {len(fam_counts)}"

    for fam, count in fam_counts.items():
        assert count <= GLOBAL_FAMILY_CAP, f"Family {fam} exceeded global cap {GLOBAL_FAMILY_CAP}: count={count}"

    type_a_rows = [r for r in final_corpus_rows if r["example_type"] == "TYPE_A_EMPIRICAL_DECISION"]
    fam_a_counts = Counter(r["canonical_family_id"] for r in type_a_rows)
    for fam, count in fam_a_counts.items():
        assert count <= TYPE_A_FAMILY_CAP, f"Family {fam} exceeded Type-A cap {TYPE_A_FAMILY_CAP}: count={count}"

    top_fam, top_count = fam_counts.most_common(1)[0]
    assert top_fam == "thoracicsurgerydata"
    assert top_count == 39
    assert top_count <= GLOBAL_FAMILY_CAP


def test_12_schema_and_terminal_validator_validity(final_corpus_rows):
    allowed_learners = {"catboost", "hist_gradient_boosting", "extra_trees", "logistic_regression", "ridge_regression"}
    for r in final_corpus_rows:
        if r["example_type"] == "TYPE_A_EMPIRICAL_DECISION":
            prop = r.get("target_proposal", {})
            assert prop.get("learner_id") in allowed_learners
            assert prop.get("preprocessing_program_id")
            assert isinstance(prop.get("hyperparameters"), dict)
        else:
            rep = r.get("repaired_proposal", {})
            assert rep.get("learner_id") in allowed_learners
            assert rep.get("preprocessing_program_id")
            assert isinstance(rep.get("hyperparameters"), dict)
            assert len(r.get("messages", [])) >= 4


def test_13_exact_tokenization_census(final_corpus_rows):
    with open(TOKENIZATION_CENSUS_PATH, "r", encoding="utf-8") as f:
        census = json.load(f)

    assert census["total_examples"] == 819
    assert census["total_tokens"] == EXPECTED_TOTAL_TOKENS
    assert census["type_a_tokens"] == 186746
    assert census["type_b_tokens"] == 153263
    assert census["mean"] == 415.15
    assert census["median"] == 339
    assert census["p95"] == 637
    assert census["max"] == 694
    assert census["truncated_examples"] == 0


def test_14_selection_and_exclusion_reconciliation():
    with open(SELECTION_MANIFEST_PATH, "r", encoding="utf-8") as f:
        sel_man = json.load(f)
    with open(EXCLUSION_MANIFEST_PATH, "r", encoding="utf-8") as f:
        excl_man = json.load(f)

    sel_count = sel_man["total_selected"]
    excl_count = excl_man["total_excluded"]
    assert sel_count == 819
    assert excl_count == 6554
    assert sel_count + excl_count == 7373

    summary = excl_man["summary"]
    assert summary["EXC_LEGAL_HOLD_PENDING"] == 199
    assert summary["EXC_EMPIRICALLY_WEAK_POSITIVE_TARGET"] == 196
    assert summary["EXC_CLUSTER_DENSITY_REDUNDANT"] == 3514
    assert summary["EXC_VALIDATOR_PATTERN_SATURATED"] == 2645
    assert summary["EXC_FAMILY_ANTI_DOMINATION"] == 0


def test_15_provenance_manifest_completeness(final_corpus_rows):
    with open(PROVENANCE_MANIFEST_PATH, "r", encoding="utf-8") as f:
        prov_man = json.load(f)

    assert prov_man["total_provenance_records"] == 819
    prov_ids = {r["example_id"] for r in prov_man["records"]}
    corpus_ids = {r["example_id"] for r in final_corpus_rows}
    assert prov_ids == corpus_ids


def test_16_deterministic_rebuild_content_match(source_candidates):
    rebuilt_selected, _, _ = select_corpus_b2(source_candidates)
    rebuilt_lines = [json.dumps(r, separators=(",", ":")) for r in rebuilt_selected]
    rebuilt_content_sha = compute_string_sha256("\n".join(rebuilt_lines) + "\n")
    written_file_sha = compute_sha256(FINAL_CORPUS_PATH)

    assert written_file_sha == rebuilt_content_sha
    assert written_file_sha == "95ae6e498b35e36e2f4bbbcfdfcbef8dabf39e83861831377db84f59e927b96e"
