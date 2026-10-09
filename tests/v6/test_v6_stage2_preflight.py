"""Automated verification tests for Stage 2 Preflight: Large-Scale Execution Planning, Receipts & Pilot Replay."""
import json
from pathlib import Path
import pytest

from backend.automl.v6.corpus_acquisition_5_10 import sha_file


STAGE_2_DIR = Path("artifacts/llm_finetune/discovery")


def test_stage_2_registry_freeze_and_verification():
    vpath = STAGE_2_DIR / "STAGE_2_REGISTRY_VERIFICATION.json"
    rpath = STAGE_2_DIR / "DATASET_CANONICAL_REGISTRY.json"
    assert vpath.is_file(), "STAGE_2_REGISTRY_VERIFICATION.json must exist"
    assert rpath.is_file(), "DATASET_CANONICAL_REGISTRY.json must exist"

    v = json.loads(vpath.read_text())
    assert v["status"] == "PASS"
    assert v["training_eligible_families_count"] == 1656
    assert v["sealed_benchmark_families_count"] == 141
    assert v["sealed_contamination_detected"] == 0
    assert v["registry_sha256"] == sha_file(rpath)


def test_evidence_receipt_schema():
    spath = STAGE_2_DIR / "EVIDENCE_RECEIPT_SCHEMA.json"
    assert spath.is_file(), "EVIDENCE_RECEIPT_SCHEMA.json must exist"
    s = json.loads(spath.read_text())
    assert "$schema" in s
    assert "provenance" in s["properties"]
    assert "primary_oof_metric" in s["properties"]
    assert "cv_manifest_digest" in s["properties"]
    assert "hyperparameters" in s["properties"]
    assert "learner_id" in s["properties"]


def test_tier2_sampling_protocol():
    tpath = STAGE_2_DIR / "TIER2_SAMPLING_PROTOCOL.json"
    assert tpath.is_file(), "TIER2_SAMPLING_PROTOCOL.json must exist"
    t = json.loads(tpath.read_text())
    assert t["eligibility_criteria"]["tier"] == "TIER_2_STRATIFIED_VIEW"
    assert t["eligibility_criteria"]["max_sample_rows"] == 5000
    assert "StratifiedShuffleSplit" in t["stratification_method"]["BINARY"]
    assert t["receipt_custody_contract"]["view_mode_field"] == "DETERMINISTIC_SAMPLED_VIEW"
    assert t["receipt_custody_contract"]["full_dataset_mode_field"] == "FULL_DATASET"


def test_sealed_benchmark_audit():
    apath = STAGE_2_DIR / "SEALED_BENCHMARK_AUDIT.json"
    assert apath.is_file(), "SEALED_BENCHMARK_AUDIT.json must exist"
    a = json.loads(apath.read_text())
    assert a["total_sealed_families"] == 141
    assert a["contamination_check"]["contamination_found"] == 0
    assert a["contamination_check"]["status"] == "PASS_CLEAN_ISOLATION"
    assert any("TabArena" in s for s in a["benchmark_sources"])
    assert any("OpenML-CC18" in s for s in a["benchmark_sources"])


def test_large_scale_execution_plan_and_matrix_summary():
    ppath = STAGE_2_DIR / "LARGE_SCALE_EXECUTION_PLAN.json"
    mpath = STAGE_2_DIR / "EXECUTION_MATRIX_SUMMARY.json"
    assert ppath.is_file(), "LARGE_SCALE_EXECUTION_PLAN.json must exist"
    assert mpath.is_file(), "EXECUTION_MATRIX_SUMMARY.json must exist"

    p = json.loads(ppath.read_text())
    m = json.loads(mpath.read_text())

    assert len(p) == 1656
    assert m["training_eligible_families_covered"] == 1656
    assert m["PLANNED_RAW_EVALUATIONS"] == 203184
    assert m["EXPECTED_FINAL_CORPUS_SIZE"] == 55875
    assert m["EXPECTED_FINAL_CORPUS_SIZE"] >= 30000

    # Ensure no prohibited stub learners appear in the execution plan
    valid_learners = {"logistic_regression", "ridge_regression", "catboost", "extra_trees", "hist_gradient_boosting"}
    for fam_id, plan in p.items():
        assert set(plan["compatible_learners"]).issubset(valid_learners)
        assert "lightgbm" not in plan["compatible_learners"]
        assert "xgboost" not in plan["compatible_learners"]
        assert "random_forest" not in plan["compatible_learners"]


def test_execution_budget_and_diversity_plan():
    bpath = STAGE_2_DIR / "EXECUTION_BUDGET.json"
    dpath = STAGE_2_DIR / "DATASET_DIVERSITY_PLAN.json"
    assert bpath.is_file(), "EXECUTION_BUDGET.json must exist"
    assert dpath.is_file(), "DATASET_DIVERSITY_PLAN.json must exist"

    b = json.loads(bpath.read_text())
    d = json.loads(dpath.read_text())

    assert b["total_estimated_cpu_core_hours"] > 0
    assert b["memory_requirements"]["per_worker_limit_mb"] == 1024
    assert d["max_family_representation_percentage"] <= 5.0
    assert "target_task_type_distribution" in d


def test_pilot_execution_results_and_replay_verification():
    eres_path = STAGE_2_DIR / "PILOT_EXECUTION_RESULTS.json"
    rep_path = STAGE_2_DIR / "PILOT_INDEPENDENT_REPLAY.json"
    corr_path = STAGE_2_DIR / "TYPE_B_CORRECTION_SAMPLES.json"

    assert eres_path.is_file(), "PILOT_EXECUTION_RESULTS.json must exist"
    assert rep_path.is_file(), "PILOT_INDEPENDENT_REPLAY.json must exist"
    assert corr_path.is_file(), "TYPE_B_CORRECTION_SAMPLES.json must exist"

    eres = json.loads(eres_path.read_text())
    rep = json.loads(rep_path.read_text())
    corr = json.loads(corr_path.read_text())

    assert eres["PILOT_DATASET_FAMILIES"] >= 50
    assert eres["PILOT_EMPIRICAL_EVALUATIONS"] >= 30000
    assert eres["PILOT_COMPLETE_OOF_VERIFIED"] is True

    assert rep["PILOT_REPLAY_VERIFIED"] is True
    assert rep["replayed_receipt_count"] >= 25
    assert rep["mismatches"] == 0
    assert rep["max_numerical_error"] <= 1e-7

    assert len(corr) >= 4
    for c in corr:
        assert c["validator_feedback"]["status"] == "RECOVERABLE_AGENT_PROPOSAL_FAILURE"
        assert c["repaired_status"] == "PASS"


def test_stage_2_preflight_report():
    rpath = STAGE_2_DIR / "STAGE_2_PREFLIGHT_REPORT.md"
    assert rpath.is_file(), "STAGE_2_PREFLIGHT_REPORT.md must exist"
    text = rpath.read_text()

    required_markers = [
        "STAGE_2_STATUS",
        "REGISTRY_FROZEN",
        "TRAINING_ELIGIBLE_FAMILIES",
        "SEALED_FAMILIES",
        "PLANNED_RAW_EVALUATIONS",
        "PROJECTED_FINAL_UNIQUE_EXAMPLES",
        "PILOT_DATASET_FAMILIES",
        "PILOT_EMPIRICAL_EVALUATIONS",
        "PILOT_COMPLETE_OOF_VERIFIED",
        "PILOT_REPLAY_VERIFIED",
        "SEALED_BENCHMARK_CONTAMINATION",
        "SYNTHETIC_PERFORMANCE_VALUES",
        "FULL_FINE_TUNING_STARTED",
        "MASS_CORPUS_EXECUTION_STARTED",
        "READY_FOR_STAGE_3_MASS_EXECUTION",
        "STOP_MARKER: READY_FOR_HUMAN_REVIEW",
    ]
    for marker in required_markers:
        assert marker in text, f"Missing marker: {marker}"

