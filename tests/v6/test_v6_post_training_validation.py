"""Unit test for Vixana V6 Post-Training Adapter Validation Artifacts."""

import json
from pathlib import Path
import pytest


def test_post_training_validation_report_invariants():
    report_p = Path("artifacts/llm_finetune/discovery/POST_TRAINING_VALIDATION_REPORT.json")
    assert report_p.exists(), "POST_TRAINING_VALIDATION_REPORT.json missing"

    with open(report_p, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert data["step_id"] == "VIXANA_V6_POST_TRAINING_VALIDATION"
    assert data["authoritative_input_identities"]["status"] == "PASS"
    assert data["adapter_configuration"]["status"] == "PASS"
    assert data["forensic_training_log_audit"]["status"] == "PASS"
    assert data["loss_reconciliation"]["status"] == "PASS"
    assert data["learning_rate_schedule"]["status"] == "PASS"
    assert data["checkpoint_provenance"]["status"] == "PASS"
    assert data["clean_process_load_test"]["status"] == "PASS"
    assert data["base_model_integrity"]["status"] == "PASS"
    assert data["adapter_effect_test"]["status"] == "PASS"
    assert data["structured_generation_canary_suite"]["status"] == "PASS"
    assert data["loss_mask_reproduction_check"]["status"] == "PASS"
    assert data["training_artifact_manifest_audit"]["status"] == "PASS"
    assert data["sealed_benchmark_firewall"]["status"] == "PASS"

    assert data["checkpoint_provenance"]["final_adapter_equals_epoch_3"] is True
    assert data["base_model_integrity"]["base_model_artifact_mutation"] == "NO"
    assert data["sealed_benchmark_firewall"]["SEALED_BENCHMARK_DATASETS_LOADED"] == 0
