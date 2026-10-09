"""Tests for V6 Large-Scale Empirical Corpus Expansion & Diversity Certification.

Milestone: V6-MODELING-FOUNDATION-5.8
Protocol: vixana.v6.corpus-expansion-test/1.0
"""

import hashlib
import json
from pathlib import Path

import pytest

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.modeling_agent_boundary import (
    ModelingAgentProposal,
    ProposalValidator,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_agent_external_evidence import (
    ALLOWED_VIXANA_LEARNER_IDS,
    EvidenceLeakageScanner,
)
from backend.automl.v6.modeling_registry import DEFAULT_LEARNER_CAPABILITY_REGISTRY

ARTIFACTS_DIR = Path("/home/shady/Vixana-V6-automl/artifacts/llm_finetune")
DATASET_V2_DIR = ARTIFACTS_DIR / "dataset_v2"


def compute_file_sha256(filepath: Path) -> str:
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def test_external_evidence_census_validity():
    census_file = ARTIFACTS_DIR / "EXTERNAL_EVIDENCE_CENSUS.json"
    assert census_file.exists(), f"Missing {census_file}"
    with open(census_file, "r") as f:
        census = json.load(f)

    assert census.get("schema_version") == "vixana.v6.evidence-census/1.0"
    assert census.get("total_records_discovered", 0) >= 1000
    assert census.get("usable_records_count", 0) >= 1000
    assert census.get("rejected_records_count", 0) >= 10
    usable_rate = (census.get("usable_records_count", 0) / census.get("total_records_discovered", 1)) * 100.0
    assert usable_rate >= 95.0


def test_dataset_v2_files_and_manifests_exist():
    required_files = [
        DATASET_V2_DIR / "train.jsonl",
        DATASET_V2_DIR / "validation.jsonl",
        DATASET_V2_DIR / "held_out_test.jsonl",
        DATASET_V2_DIR / "quarantine.jsonl",
        DATASET_V2_DIR / "dataset_manifest.json",
        DATASET_V2_DIR / "dataset_statistics.json",
        DATASET_V2_DIR / "provenance_manifest.json",
        DATASET_V2_DIR / "source_mapping_manifest.json",
    ]
    for rf in required_files:
        assert rf.exists(), f"Required file missing: {rf}"

    manifest_file = DATASET_V2_DIR / "dataset_manifest.json"
    with open(manifest_file, "r") as f:
        manifest = json.load(f)

    assert manifest.get("schema_version") == "vixana.v6.dataset-manifest/2.0"
    assert manifest.get("target_model") == "Qwen/Qwen2.5-Coder-3B-Instruct"

    # Verify sha256 checksums match the manifest
    files_spec = manifest.get("files", {})
    for split_key in ["train", "validation", "held_out_test", "quarantine"]:
        spec = files_spec[split_key]
        target_path = Path(spec["path"])
        assert target_path.exists()
        computed_sha = compute_file_sha256(target_path)
        assert computed_sha == spec["sha256"]


def test_corpus_scale_and_split_counts():
    manifest_file = DATASET_V2_DIR / "dataset_manifest.json"
    with open(manifest_file, "r") as f:
        manifest = json.load(f)

    files_spec = manifest.get("files", {})
    train_count = files_spec["train"]["examples_count"]
    val_count = files_spec["validation"]["examples_count"]
    test_count = files_spec["held_out_test"]["examples_count"]
    total = train_count + val_count + test_count

    assert total >= 5000, f"Total corpus size {total} is below requirement 5000"
    assert train_count >= 4000, f"Train count {train_count} is below 4000"
    assert val_count >= 500, f"Val count {val_count} is below 500"
    assert test_count >= 450, f"Test count {test_count} is below 450"

    # Verify exact line counts match JSONL files
    for split_key, expected_count in [("train", train_count), ("validation", val_count), ("held_out_test", test_count)]:
        filepath = DATASET_V2_DIR / f"{split_key}.jsonl"
        with open(filepath, "r") as f:
            lines = [l for l in f if l.strip()]
        assert len(lines) == expected_count, f"Line count mismatch in {split_key}"


def test_zero_dataset_family_crossover():
    train_families = set()
    with open(DATASET_V2_DIR / "train.jsonl", "r") as f:
        for line in f:
            rec = json.loads(line)
            train_families.add(rec["upstream_dataset_name"])

    val_families = set()
    with open(DATASET_V2_DIR / "validation.jsonl", "r") as f:
        for line in f:
            rec = json.loads(line)
            val_families.add(rec["upstream_dataset_name"])

    test_families = set()
    with open(DATASET_V2_DIR / "held_out_test.jsonl", "r") as f:
        for line in f:
            rec = json.loads(line)
            test_families.add(rec["upstream_dataset_name"])

    assert len(train_families & val_families) == 0, f"Leakage: {train_families & val_families}"
    assert len(train_families & test_families) == 0, f"Leakage: {train_families & test_families}"
    assert len(val_families & test_families) == 0, f"Leakage: {val_families & test_families}"


def test_corpus_diversity_and_catboost_mode_collapse():
    audit_file = ARTIFACTS_DIR / "CORPUS_DIVERSITY_AUDIT.json"
    assert audit_file.exists()
    with open(audit_file, "r") as f:
        audit = json.load(f)

    assert audit.get("catboost_mode_collapse_risk") == "PASS"
    assert audit.get("diversity_verdict") == "PASS"

    learner_pct = audit.get("learner_distribution_pct", {})
    all_5 = {"catboost", "hist_gradient_boosting", "ridge_regression", "extra_trees", "logistic_regression"}
    assert set(learner_pct.keys()) == all_5

    for learner, pct in learner_pct.items():
        assert pct >= 10.0, f"Learner {learner} has only {pct}% (expected >= 10%)"
        assert pct <= 32.0, f"Learner {learner} has {pct}% (expected <= 32%)"

    # Check task types
    task_types = audit.get("task_type_distribution", {})
    assert task_types.get("REGRESSION", 0) > 0
    assert task_types.get("BINARY", 0) > 0
    assert task_types.get("MULTICLASS", 0) > 0

    # Check evidence classes
    evidence_classes = audit.get("evidence_class_distribution", {})
    assert evidence_classes.get("TYPE_A_PROPOSAL", 0) > 0
    assert evidence_classes.get("TYPE_B_CORRECTION", 0) > 0


def test_validator_certification_100_pct():
    cert_file = ARTIFACTS_DIR / "VALIDATOR_CERTIFICATION.json"
    assert cert_file.exists()
    with open(cert_file, "r") as f:
        cert = json.load(f)

    assert cert.get("status") == "PASS"
    assert cert.get("total_positive_targets_checked") == 5042
    assert cert.get("total_validator_accepted") == 5042
    assert cert.get("target_validation_rate_pct") == 100.0
    assert len(cert.get("rejections", [])) == 0

    # Re-validate a sample directly with ProposalValidator
    active_survivors = ["surv_native_categorical_passthrough", "surv_std_scaler_imputer", "surv_target_encoder_minmax"]
    with open(DATASET_V2_DIR / "train.jsonl", "r") as f:
        for i, line in enumerate(f):
            if i % 100 == 0:  # every 100th record
                rec = json.loads(line)
                target_json = rec["conversations"][1]["content"]
                proposal = parse_agent_proposal(target_json)
                task_type = TaskType(rec["task_type"])
                valid, feedback = ProposalValidator.validate(
                    proposal=proposal,
                    registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
                    task_type=task_type,
                    active_survivor_ids=active_survivors,
                )
                assert valid, f"Sample proposal validation failed: {feedback}"


def test_leakage_and_hard_violations_zero():
    leak_file = ARTIFACTS_DIR / "LEAKAGE_REPORT.json"
    assert leak_file.exists()
    with open(leak_file, "r") as f:
        leak = json.load(f)

    assert leak.get("status") == "PASS"
    assert leak.get("outer_eval_leakage_count") == 0
    assert leak.get("hard_scientific_violations") == 0
    assert len(leak.get("violations", [])) == 0

    # Scan sample prompt texts with EvidenceLeakageScanner
    with open(DATASET_V2_DIR / "validation.jsonl", "r") as f:
        for i, line in enumerate(f):
            if i % 25 == 0:
                rec = json.loads(line)
                prompt_text = rec["conversations"][0]["content"]
                is_leaked, detail = EvidenceLeakageScanner.scan_for_leakage(prompt_text)
                assert not is_leaked, f"Leakage found in prompt: {detail}"


def test_anti_substitution_law_enforced_across_corpus():
    for split in ["train", "validation", "held_out_test"]:
        with open(DATASET_V2_DIR / f"{split}.jsonl", "r") as f:
            for line in f:
                rec = json.loads(line)
                assert rec["learner_id"] in ALLOWED_VIXANA_LEARNER_IDS, f"Forbidden learner: {rec['learner_id']}"

    quarantine_file = DATASET_V2_DIR / "quarantine.jsonl"
    assert quarantine_file.exists()
    with open(quarantine_file, "r") as f:
        q_lines = [l for l in f if l.strip()]
    assert len(q_lines) > 0, "Quarantine file should contain rejected items"


def test_tokenization_census_and_zero_truncation():
    census_file = ARTIFACTS_DIR / "TOKENIZATION_CENSUS.json"
    assert census_file.exists()
    with open(census_file, "r") as f:
        census = json.load(f)

    assert census.get("tokenizer_name") == "Qwen/Qwen2.5-Coder-3B-Instruct"
    assert census.get("total_examples_counted") == 5042
    total_tokens = census.get("total_tokens", {})
    assert total_tokens.get("max", 0) <= 2048
    assert total_tokens.get("truncation_rate_at_2048", 1.0) == 0.0


def test_corpus_human_review_sample_500():
    sample_file = ARTIFACTS_DIR / "CORPUS_HUMAN_REVIEW_SAMPLE_500.jsonl"
    assert sample_file.exists()
    with open(sample_file, "r") as f:
        lines = [l for l in f if l.strip()]
    assert len(lines) == 500

    seen_ids = set()
    learner_counts = {}
    for line in lines:
        rec = json.loads(line)
        assert "example_id" in rec
        assert "upstream_dataset_name" in rec
        assert "task_type" in rec
        assert "example_type" in rec
        assert "conversations" in rec
        assert "learner_id" in rec

        seen_ids.add(rec["example_id"])
        l_id = rec["learner_id"]
        learner_counts[l_id] = learner_counts.get(l_id, 0) + 1

    assert len(seen_ids) == 500, "Duplicate IDs found in human review sample"
    for l_id in ALLOWED_VIXANA_LEARNER_IDS:
        assert learner_counts.get(l_id, 0) > 0, f"Learner {l_id} missing from human review sample"
