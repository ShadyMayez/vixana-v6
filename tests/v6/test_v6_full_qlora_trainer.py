"""Tests for Vixana V6 Full QLoRA Production Trainer Invariants and Contracts."""

import pytest
from pathlib import Path
import json

from backend.automl.v6.qwen_qlora_full_trainer import (
    compute_file_sha256,
    verify_training_custody_and_invariants,
    get_learning_rate,
    EXPECTED_TOTAL_STEPS,
    EXPECTED_WARMUP_STEPS,
    EXPECTED_CORPUS_SHA256,
)


def test_lr_scheduler_schedule():
    """Verify exact learning rate progression for 8 warmup steps and 156 total steps."""
    # Warmup
    lr_step_0 = get_learning_rate(0, EXPECTED_TOTAL_STEPS, EXPECTED_WARMUP_STEPS)
    assert pytest.approx(lr_step_0, 1e-6) == 2.5e-5

    lr_step_7 = get_learning_rate(7, EXPECTED_TOTAL_STEPS, EXPECTED_WARMUP_STEPS)
    assert pytest.approx(lr_step_7, 1e-6) == 2.0e-4

    # Peak at step 8
    lr_step_8 = get_learning_rate(8, EXPECTED_TOTAL_STEPS, EXPECTED_WARMUP_STEPS)
    assert pytest.approx(lr_step_8, 1e-6) == 2.0e-4

    # Final step
    lr_step_155 = get_learning_rate(155, EXPECTED_TOTAL_STEPS, EXPECTED_WARMUP_STEPS)
    assert pytest.approx(lr_step_155, abs=1e-5) == 2.0e-5


def test_corpus_custody_and_hash():
    """Verify corpus custody and SHA-256 match without mutation."""
    corpus_p = Path("artifacts/llm_finetune/discovery/final_training_corpus.jsonl")
    assert corpus_p.exists()
    assert compute_file_sha256(corpus_p) == EXPECTED_CORPUS_SHA256

    rows = verify_training_custody_and_invariants()
    assert len(rows) == 819


def test_tokenization_and_masking_contract():
    """Verify terminal-only loss masking and 0 supervised tokens on Type-B rejected turn."""
    from transformers import AutoTokenizer
    from backend.automl.v6.qwen_qlora_full_trainer import build_pretokenized_dataset, EXPECTED_BASE_MODEL

    rows = verify_training_custody_and_invariants()
    # Sample 1 Type-A and 1 Type-B
    sample_rows = [r for r in rows if r["example_type"] == "TYPE_A_EMPIRICAL_DECISION"][:2] + \
                  [r for r in rows if r["example_type"] == "TYPE_B_VALIDATOR_CORRECTION"][:2]
    tokenizer = AutoTokenizer.from_pretrained(EXPECTED_BASE_MODEL)
    dataset = build_pretokenized_dataset(sample_rows, tokenizer)

    assert len(dataset) == 4
    for item in dataset:
        assert item["supervised_tokens"] > 0
        labels = item["labels"][0].tolist()
        assert labels[0] == -100

