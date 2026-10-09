"""Unit and contract tests for Vixana V6 Modeling Qwen QLoRA smoke training and evaluation.

Milestone: V6-MODELING-FOUNDATION-5.7
"""

import json
from pathlib import Path
import pytest
from transformers import AutoTokenizer

from backend.automl.v6.qwen_qlora_smoke_trainer import (
    EXPECTED_BASE_MODEL,
    CustodyViolationError,
    QLoRASmokeConfig,
    format_example_tokens,
    load_dataset_records,
)
from backend.automl.v6.evaluate_finetuned_adapter import (
    EVALUATION_SCHEMA_VERSION,
    EvaluationCaseResult,
)


def test_qlora_smoke_config_defaults():
    """Validates default parameters match Foundation-5.7 requirements."""
    cfg = QLoRASmokeConfig()
    assert cfg.base_model_name == EXPECTED_BASE_MODEL
    assert cfg.lora_r == 8
    assert cfg.lora_alpha == 16
    assert cfg.lora_dropout == 0.05
    assert "q_proj" in cfg.target_modules
    assert "k_proj" in cfg.target_modules
    assert "v_proj" in cfg.target_modules
    assert "o_proj" in cfg.target_modules
    assert "gate_proj" in cfg.target_modules
    assert "up_proj" in cfg.target_modules
    assert "down_proj" in cfg.target_modules
    assert cfg.batch_size == 1
    assert cfg.max_seq_length == 2048
    assert cfg.load_in_4bit is True
    assert cfg.bnb_4bit_quant_type == "nf4"
    assert cfg.compute_dtype == "float16"


def test_qlora_smoke_config_model_lock():
    """Asserts that attempting to change base model name violates model lock."""
    with pytest.raises(ValueError, match="MODEL_LOCK_VIOLATION"):
        QLoRASmokeConfig(base_model_name="meta-llama/Llama-3-8B")


def test_strict_custody_assertion(tmp_path: Path):
    """Asserts that load_dataset_records strictly prevents loading held_out_test data."""
    test_file = tmp_path / "held_out_test.jsonl"
    test_file.write_text('{"example_id": "test_1"}\n', encoding="utf-8")

    with pytest.raises(CustodyViolationError, match="STRICT_CUSTODY_VIOLATION"):
        load_dataset_records(test_file, custody_test_path=test_file)


def test_format_example_tokens_masking():
    """Tests causal LM token masking: prompt tokens MUST have label -100."""
    tokenizer = AutoTokenizer.from_pretrained(EXPECTED_BASE_MODEL)
    conversation = [
        {"role": "user", "content": "What is the capital of France?"},
        {"role": "assistant", "content": '{"city": "Paris"}'},
    ]

    result = format_example_tokens(tokenizer, conversation, max_seq_length=512)
    input_ids = result["input_ids"]
    labels = result["labels"]
    attention_mask = result["attention_mask"]

    assert len(input_ids) == len(labels)
    assert len(input_ids) == len(attention_mask)

    # First tokens must be masked with -100
    assert labels[0] == -100
    # Assistant tokens must match input_ids
    non_masked_indices = [i for i, lbl in enumerate(labels) if lbl != -100]
    assert len(non_masked_indices) > 0
    for idx in non_masked_indices:
        assert labels[idx] == input_ids[idx]

    # Decoded non-masked tokens must contain the assistant's answer
    assistant_tokens = [input_ids[idx] for idx in non_masked_indices]
    decoded_assistant = tokenizer.decode(assistant_tokens)
    assert '{"city": "Paris"}' in decoded_assistant


def test_dataset_split_isolation_and_integrity():
    """Asserts held-out datasets never leak into train or validation sets."""
    train_path = Path("artifacts/llm_finetune/dataset/train.jsonl")
    val_path = Path("artifacts/llm_finetune/dataset/validation.jsonl")
    test_path = Path("artifacts/llm_finetune/dataset/held_out_test.jsonl")

    assert train_path.exists(), "train.jsonl must exist"
    assert val_path.exists(), "validation.jsonl must exist"
    assert test_path.exists(), "held_out_test.jsonl must exist"

    def get_datasets(p: Path) -> set[str]:
        names = set()
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    names.add(rec.get("upstream_dataset_name"))
        return names

    train_ds = get_datasets(train_path)
    val_ds = get_datasets(val_path)
    test_ds = get_datasets(test_path)

    # Train and val must not intersect with held_out_test
    assert not (train_ds & test_ds), f"Train leaked into test: {train_ds & test_ds}"
    assert not (val_ds & test_ds), f"Val leaked into test: {val_ds & test_ds}"
    # Train and val must not intersect with each other
    assert not (train_ds & val_ds), f"Train and Val intersect: {train_ds & val_ds}"


def test_evaluation_case_result_contract():
    """Asserts EvaluationCaseResult schema serialization."""
    res = EvaluationCaseResult(
        example_id="test_ex_1",
        upstream_dataset_name="fiat_500",
        task_type="REGRESSION",
        prompt_length_chars=1200,
        raw_response_text='{"learner_id": "catboost"}',
        is_valid_json=True,
        is_valid_proposal_schema=True,
        is_validator_accepted=True,
    )
    d = res.to_dict()
    assert d["example_id"] == "test_ex_1"
    assert d["is_validator_accepted"] is True
    assert d["rejection_code"] is None
