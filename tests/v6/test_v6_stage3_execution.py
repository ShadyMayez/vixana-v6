"""Automated verification tests for Stage 3 Mass Empirical Evidence Execution,
Corpus Construction, Deduplication, Replay Verification, and Human Review Package.
"""
import json
from pathlib import Path
import pytest


STAGE_DIR = Path("artifacts/llm_finetune/discovery")
STAGE_3_DIR = Path("artifacts/llm_finetune/discovery/stage3")


def test_mass_execution_summary():
    path = STAGE_DIR / "MASS_EXECUTION_SUMMARY.json"
    assert path.is_file(), "MASS_EXECUTION_SUMMARY.json must exist"

    data = json.loads(path.read_text())
    assert data["STAGE_3_STATUS"] == "PASS"
    assert data["FULL_FINE_TUNING_STARTED"] is False
    assert data["READY_FOR_GPU_QLORA_FINE_TUNING"] is False
    assert data["STOP_MARKER"] == "READY_FOR_HUMAN_REVIEW"
    assert data["SEALED_BENCHMARK_CONTAMINATION"] == 0
    assert data["SYNTHETIC_PERFORMANCE_VALUES"] == 0
    assert data["INDEPENDENT_REPLAY"] == "PASS"
    assert data["ILLEGAL_OR_INCOMPATIBLE_EVIDENCE"] == 0
    assert data["FINAL_UNIQUE_EXAMPLES"] > 0
    assert data["RAW_CANDIDATE_EXAMPLES"] == data["TYPE_A_EXAMPLES"] + data["TYPE_B_EXAMPLES"]
    assert data["FINAL_UNIQUE_EXAMPLES"] <= data["RAW_CANDIDATE_EXAMPLES"]


def test_candidate_corpus_integrity():
    corpus_file = STAGE_3_DIR / "candidate_corpus.jsonl"
    assert corpus_file.is_file(), "candidate_corpus.jsonl must exist"

    registry_path = STAGE_DIR / "DATASET_CANONICAL_REGISTRY.json"
    assert registry_path.is_file(), "DATASET_CANONICAL_REGISTRY.json must exist"
    reg = json.loads(registry_path.read_text())
    sealed_families = set(reg.get("sealed_benchmark_family_list", []))

    seen_hashes = set()
    total_lines = 0
    type_a_count = 0
    type_b_count = 0

    valid_learners = {"logistic_regression", "ridge_regression", "catboost", "extra_trees", "hist_gradient_boosting"}

    with open(corpus_file, "r", encoding="utf-8") as f:
        for line in f:
            total_lines += 1
            ex = json.loads(line)

            # Uniqueness
            h = ex["semantic_digest"]
            assert h not in seen_hashes, f"Duplicate hash detected: {h}"
            seen_hashes.add(h)

            # Contamination law
            fam = ex["canonical_family_id"]
            assert fam not in sealed_families, f"Contamination: sealed benchmark {fam} found in corpus"

            # Structure
            assert "messages" in ex
            assert len(ex["messages"]) >= 2
            assert ex["messages"][0]["role"] in ("system", "user")
            assert any(m["role"] == "user" for m in ex["messages"])
            assert ex["messages"][-1]["role"] == "assistant"

            # Valid Types
            ex_type = ex["example_type"]
            if ex_type == "TYPE_A_EMPIRICAL_DECISION":
                type_a_count += 1
                assert ex["learner_id"] in valid_learners
                assert "lightgbm" != ex["learner_id"]
                assert "xgboost" != ex["learner_id"]
            elif ex_type == "TYPE_B_VALIDATOR_CORRECTION":
                type_b_count += 1
                assert ex["repaired_learner_id"] in valid_learners
            else:
                pytest.fail(f"Invalid example_type: {ex_type}")

    assert total_lines > 0
    assert type_a_count > 0
    assert type_b_count > 0


def test_human_review_sample_1000():
    sample_file = STAGE_DIR / "HUMAN_REVIEW_SAMPLE_1000.json"
    assert sample_file.is_file(), "HUMAN_REVIEW_SAMPLE_1000.json must exist"

    samples = json.loads(sample_file.read_text())
    assert len(samples) == 1000, f"Expected 1,000 samples, got {len(samples)}"

    # Check diverse representation
    types = {s["example_type"] for s in samples}
    assert "TYPE_A_EMPIRICAL_DECISION" in types
    assert "TYPE_B_VALIDATOR_CORRECTION" in types

    tasks = {s["task_type"] for s in samples}
    assert len(tasks) >= 2


def test_independent_replay_report():
    replay_file = STAGE_DIR / "INDEPENDENT_REPLAY_REPORT.json"
    assert replay_file.is_file(), "INDEPENDENT_REPLAY_REPORT.json must exist"

    rep = json.loads(replay_file.read_text())
    assert rep["INDEPENDENT_REPLAY_STATUS"] == "PASS"
    assert rep["replayed_receipts_count"] >= 25
    assert rep["mismatches"] == 0
    assert rep["max_numerical_error"] <= 1e-7


def test_tokenization_census():
    census_file = STAGE_DIR / "TOKENIZATION_CENSUS.json"
    assert census_file.is_file(), "TOKENIZATION_CENSUS.json must exist"

    census = json.loads(census_file.read_text())
    assert census["tokenizer_name"] == "Qwen/Qwen2.5-Coder-3B-Instruct"
    assert census["truncated_examples_count"] == 0
    assert census["all_examples_fit_in_context"] is True
    assert census["total_tokens_in_corpus"] > 0
    assert census["full_conversation_tokens"]["max"] < 32768


def test_diversity_and_anti_domination_audit():
    audit_file = STAGE_DIR / "CORPUS_DIVERSITY_AUDIT.json"
    assert audit_file.is_file(), "CORPUS_DIVERSITY_AUDIT.json must exist"

    audit = json.loads(audit_file.read_text())
    assert audit["anti_domination_cap_met"] is True
    assert audit["max_family_representation_percentage"] <= 5.0
    assert len(audit["task_type_distribution"]) >= 2
    assert len(audit["learner_distribution"]) >= 3


def test_stage_3_report_hard_stop():
    report_file = STAGE_DIR / "STAGE_3_MASS_EXECUTION_REPORT.md"
    assert report_file.is_file(), "STAGE_3_MASS_EXECUTION_REPORT.md must exist"

    content = report_file.read_text()
    assert "STOP_MARKER: READY_FOR_HUMAN_REVIEW" in content
    assert "FULL_FINE_TUNING_STARTED: NO" in content
    assert "READY_FOR_GPU_QLORA_FINE_TUNING: NO" in content
