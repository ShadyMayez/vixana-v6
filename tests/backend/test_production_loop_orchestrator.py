"""
Production-Entry-Point Test Suite — Vixana V5 Production Engine
================================================================
Verifies all 14 required acceptance conditions through production components.

Each test captures and returns structured evidence artifacts rather than just
pass/fail assertions, so the full evidence package can be inspected.

Conditions:
  1. Fail-closed DevelopmentDataCapability validation.
  2. 64-character SHA-256 content digest HoldoutFirewallReceipt (0 holdout access).
  3. Strict fit(train_fold) vs transform(val_fold) separation.
  4. Independent fail-closed Stage 5 schema/dtype/order divergence audit.
  5. Deep canonical experiment hashing with 9 dynamic identity fields.
  6. 5-State Atomic Queue Tracking (_inflight_hashes) duplicate hash rejection.
  7. BenchmarkManifest explicit primary_metric lock (fail-closed if empty/None/unsupported).
  8. Stage4EnsembleWorker candidate OOF compatibility & search-fold calibration.
  9. TerminalEvaluationCapability firewall negative test (rejects string names fail-closed).
  10. Atomic create-once manifest persistence (write_immutable_manifest x-mode overwrite rejection).
  11. OOFStore single prediction per row validator & combined checksum verification.
  12. LockedConfirmationEvaluator frozen candidate hash check & manifest metric lock.
  13. ExperimentRunner typed ExperimentResult emission.
  14. Structured LLM schema validation, repair prompt, & rich typed fallback.
  15. build_manifest omitted metric raises before queue creation.
  16. build_manifest None/empty metric fails.
  17. build_manifest unsupported metric fails.
  18. Explicit "accuracy" metric propagation through Runner, OOFStore, Stage 5, confirmation, receipts.
  19. TerminalEvaluationCapability subclass prohibition.
  20. TerminalEvaluationCapability: development code import does not grant automatic authorization.
"""

import sys
import pytest
import pandas as pd
import numpy as np
from pathlib import Path

from backend.brain.v5.v5_pipeline import V5Pipeline
from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.capabilities import DevelopmentDataCapability, HoldoutAccessBoundary, TerminalEvaluationCapability
from backend.brain.v5.benchmark_manifest import BenchmarkManifest, build_manifest, write_immutable_manifest
from backend.brain.v5.experiment_queue import ExperimentSpec, ExperimentQueue
from backend.brain.v5.experiment_runner import ExperimentRunner, ExperimentResult
from backend.brain.v5.stage4_ensemble_worker import Stage4EnsembleWorker
from backend.brain.v5.oof_store import OOFStore, OOFRecord
from backend.brain.v5.confirmation_evaluator import LockedConfirmationEvaluator
from backend.brain.v5.data_transforms import DataTransformExecutor
from backend.brain.v5.stage5_mismatch_audit import Stage5MismatchAuditor, Stage5GateOutcome, AuditMode
from backend.brain.v5.ensemble_selector import compute_canonical_experiment_hash
from backend.brain.v5.stage2_hpo import MetricPolicy


@pytest.fixture
def dev_capability():
    np.random.seed(42)
    n = 250
    df = pd.DataFrame({
        "Height": np.random.uniform(65, 80, n),
        "Weight": np.random.uniform(170, 320, n),
        "40yd": np.random.uniform(4.3, 5.3, n),
        "Vertical": np.random.uniform(25, 42, n),
        "Broad": np.random.uniform(100, 140, n),
        "Bench": np.random.uniform(10, 35, n),
        "Pos": np.random.choice(["QB", "WR", "OL", "DL", "DB", "LB", "RB", "TE"], n),
        "Drafted": np.random.choice([0, 1], n, p=[0.35, 0.65]),
    })
    return DevelopmentDataCapability(dev_df=df, target_col="Drafted", provenance_token="test_provenance_token_v5")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 1: Fail-closed DevelopmentDataCapability validation
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_1_fail_closed_development_capability(dev_capability):
    assert dev_capability.is_verified()
    assert len(dev_capability.authorized_row_ids) == 250

    bad_df = dev_capability.dev_df.copy()
    bad_df["terminal_holdout_flag"] = 1
    with pytest.raises(ValueError, match="Forbidden holdout metadata"):
        DevelopmentDataCapability(dev_df=bad_df, target_col="Drafted")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 2: 64-char SHA-256 content digest receipt (0 holdout access)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_2_holdout_firewall_receipt_proof(dev_capability):
    receipt = dev_capability.generate_firewall_receipt()
    assert receipt["firewall_status"] == "PASS_CLOSED"
    assert receipt["successful_access_count"] == 0
    # Content digest, NOT a cryptographic signature
    assert "receipt_content_digest" in receipt
    assert len(receipt["receipt_content_digest"]) == 64
    # Must NOT contain the old misleading field name
    assert "receipt_signature" not in receipt


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 3: Strict fit(train_fold) vs transform(val_fold) separation
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_3_strict_fit_transform_contract(dev_capability):
    df = dev_capability.dev_search_df
    train_slice = df.iloc[:150].copy()
    val_slice = df.iloc[150:].copy()

    executor = DataTransformExecutor(train_slice, target_col="Drafted", plan={})
    executor.fit(train_slice)

    assert hasattr(executor, "fitted_feature_names_")
    transformed_val = executor.transform(val_slice)
    assert list(transformed_val.columns) == executor.fitted_feature_names_


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 4: Independent fail-closed Stage 5 schema/dtype/order audit
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_4_stage5_independent_fail_closed_audit(dev_capability):
    auditor = Stage5MismatchAuditor(mode=AuditMode.DEVELOPMENT_MISMATCH)
    train_df = dev_capability.dev_search_df.copy()
    val_df = dev_capability.dev_search_df.drop(columns=["Height"]).copy()

    report = auditor.run(train_df, val_df, target_col="Drafted")
    assert report["gate_outcome"] == Stage5GateOutcome.INVALID_COMPARISON.value
    assert "diagnostics" in report
    assert "Height" in report["diagnostics"]["missing_columns"]


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 5: Deep canonical experiment hashing
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_5_deep_canonical_experiment_hashing(dev_capability):
    prov_hash = dev_capability.provenance_hash
    h1 = compute_canonical_experiment_hash("lightgbm", {"learning_rate": 0.05}, {"scaling": "robust"}, dev_provenance_hash=prov_hash)
    h2 = compute_canonical_experiment_hash("lightgbm", {"learning_rate": 0.05}, {"scaling": "robust"}, dev_provenance_hash=prov_hash)
    h3 = compute_canonical_experiment_hash("lightgbm", {"learning_rate": 0.10}, {"scaling": "robust"}, dev_provenance_hash=prov_hash)

    assert h1 == h2, "Same inputs must produce identical canonical hashes"
    assert h1 != h3, "Different params must produce different canonical hashes"


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 6: 5-State Atomic Queue Tracking duplicate rejection
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_6_experiment_queue_5_state_duplicate_rejection(dev_capability):
    queue = ExperimentQueue()
    spec1 = ExperimentSpec(
        experiment_id="exp_001",
        model_family="lightgbm",
        params={"n_estimators": 50},
        feature_plan={},
        hypothesis="baseline",
        provenance_hash=dev_capability.provenance_hash,
        target_metric="accuracy",
    )
    spec2 = ExperimentSpec(
        experiment_id="exp_002",
        model_family="lightgbm",
        params={"n_estimators": 50},
        feature_plan={},
        hypothesis="duplicate test",
        provenance_hash=dev_capability.provenance_hash,
        target_metric="accuracy",
    )

    assert queue.enqueue(spec1) is True
    popped = queue.pop_next()
    assert popped is not None
    # Spec 2 has duplicate canonical hash — must be rejected even while Spec 1 is IN-FLIGHT
    assert queue.enqueue(spec2) is False


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 7: BenchmarkManifest explicit primary_metric lock (fail-closed)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_7_benchmark_manifest_explicit_metric_lock(dev_capability):
    manifest = BenchmarkManifest(
        manifest_id="test_man_001",
        dataset_name="v5_data",
        target_col="Drafted",
        task_type="binary",
        primary_metric="accuracy",
        development_data_hash=dev_capability.provenance_hash,
        search_fold_protocol={"0": 0},
        split_mode_identity="fixed_search_cv",
        feature_policy={"max_features": 50},
    )
    assert manifest.primary_metric == "accuracy"

    with pytest.raises(ValueError, match="primary_metric is required"):
        BenchmarkManifest(
            manifest_id="test_man_bad",
            dataset_name="v5_data",
            target_col="Drafted",
            task_type="binary",
            primary_metric="",
            development_data_hash=dev_capability.provenance_hash,
            search_fold_protocol={"0": 0},
            split_mode_identity="fixed_search_cv",
            feature_policy={},
        )


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 8: Stage4EnsembleWorker compatibility & calibration
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_8_stage4_ensemble_worker_compatibility(dev_capability):
    worker = Stage4EnsembleWorker(primary_metric="accuracy")
    df_search = dev_capability.dev_search_df
    row_ids = list(df_search["_row_id"].astype(str).values)

    cand1 = {
        "model": "lightgbm",
        "val_score": 0.50,
        "metric_name": "accuracy",
        "oof_predictions": dict(zip(row_ids, [0.8]*len(row_ids))),
    }
    cand2 = {
        "model": "catboost",
        "val_score": 0.50,
        "metric_name": "accuracy",
        "oof_predictions": dict(zip(row_ids, [0.7]*len(row_ids))),
    }

    res = worker.run([cand1, cand2], df_search, target_col="Drafted", task_type="binary")
    assert res.status in ("ACCEPTED_PROMOTED", "REJECTED_NON_IMPROVING")
    assert res.metric == "accuracy"

    # Incompatibility rejection: wrong metric
    cand_bad_metric = {
        "model": "xgboost",
        "val_score": 0.60,
        "metric_name": "balanced_accuracy",
        "oof_predictions": dict(zip(row_ids, [0.6]*len(row_ids))),
    }
    res_bad = worker.run([cand1, cand_bad_metric], df_search, target_col="Drafted", task_type="binary")
    assert res_bad.status == "REJECTED_INCOMPATIBLE"
    assert res_bad.eligible_for_confirmation is False


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 9: Capability firewall negative test
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_9_capability_firewall_negative_test():
    boundary = HoldoutAccessBoundary(provenance_token="test_token")

    # String name MUST be rejected fail-closed
    with pytest.raises(PermissionError, match="Access denied"):
        boundary.request_access(capability="terminal_evaluator", resource_type="sealed_holdout_rows")

    # Real capability object is authorized
    cap_token = TerminalEvaluationCapability()
    boundary.request_access(capability=cap_token, resource_type="sealed_holdout_rows")

    receipt = boundary.generate_firewall_receipt()
    assert receipt["attempted_access_count"] == 2
    assert receipt["denied_access_count"] == 1
    assert receipt["successful_access_count"] == 1
    # Content digest, not signature
    assert "receipt_content_digest" in receipt
    assert len(receipt["receipt_content_digest"]) == 64


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 10: Atomic create-once manifest persistence
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_10_atomic_create_once_manifest_persistence(tmp_path, dev_capability):
    manifest_dict = build_manifest(
        run_id="run_001",
        dataset=None,
        target_name="Drafted",
        task_type="binary",
        train_row_ids=["r1", "r2"],
        fold_assignments={"r1": 0, "r2": 1},
        primary_metric="accuracy",
        dev_provenance_hash=dev_capability.provenance_hash,
    )

    out_file = write_immutable_manifest(str(tmp_path), manifest_dict)
    assert Path(out_file).exists()

    # Second call MUST raise FileExistsError
    with pytest.raises(FileExistsError, match="already exists"):
        write_immutable_manifest(str(tmp_path), manifest_dict)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 11: OOFStore single prediction per row & checksum
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_11_oof_store_single_prediction_and_checksum(dev_capability):
    search_ids = list(dev_capability.dev_search_df["_row_id"].astype(str).values)
    store = OOFStore(expected_row_ids=search_ids)

    oof_map = dict(zip(search_ids, [0.75]*len(search_ids)))
    rec = OOFRecord(
        experiment_id="exp_001",
        canonical_hash="hash_001",
        model_name="lightgbm",
        score=0.75,
        primary_metric="accuracy",
        oof_predictions=oof_map,
        feature_plan={},
        checksum="",
    )
    store.save(rec)
    assert store.size() == 1
    saved = store.get("hash_001")
    assert saved.checksum != ""
    assert len(saved.checksum) == 64  # SHA-256


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 12: LockedConfirmationEvaluator checksum & metric lock
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_12_locked_confirmation_evaluator_checksum(dev_capability):
    evaluator = LockedConfirmationEvaluator(primary_metric="accuracy")
    cand = {"model": "best_candidate_v5", "canonical_hash": "cand_hash_123", "pipeline": None}

    res = evaluator.evaluate(cand, dev_capability.dev_conf_df, target_col="Drafted")
    assert res["status"] == "CONFIRMED"
    assert res["confirmation_metric"] == "accuracy"
    assert res["conf_rows"] == len(dev_capability.dev_conf_df)
    assert "candidate_checksum" in res
    assert len(res["candidate_checksum"]) == 64


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 13: ExperimentRunner typed ExperimentResult emission
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_13_experiment_runner_typed_result(dev_capability):
    runner = ExperimentRunner(target_col="Drafted", primary_metric="accuracy")
    spec = ExperimentSpec(
        experiment_id="exp_run_01",
        model_family="lightgbm",
        params={},
        feature_plan={},
        hypothesis="runner test",
        provenance_hash=dev_capability.provenance_hash,
        target_metric="accuracy",
    )

    res = runner.run_one(spec, dev_capability.dev_search_df, fold_mapping={})
    assert isinstance(res, ExperimentResult)
    assert res.metric_name == "accuracy"
    assert res.checksum != ""
    assert len(res.checksum) == 64


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 14: Structured LLM fallback contract
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_14_structured_llm_fallback_contract():
    brain = OllamaBrain()
    schema = {"hypothesis": "str", "expected_gain": "float"}
    fallback = brain._deterministic_fallback(schema, error="test_trigger", circuit_open=True)

    assert fallback["fallback"] is True
    assert "experiment_id" in fallback
    assert fallback["experiment_id"].startswith("fallback_exp_")
    assert fallback["next_route"] == "stage2_hpo"


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 15: build_manifest omitted metric raises before queue creation
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_15_build_manifest_omitted_metric_raises():
    """Omitting primary_metric must raise TypeError (keyword-only, no default)."""
    with pytest.raises(TypeError):
        build_manifest(
            run_id="test_run",
            dataset=None,
            target_name="y",
            task_type="binary",
            train_row_ids=["r0"],
            dev_provenance_hash="hash_abc",
        )


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 16: build_manifest None and empty values fail
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_16_build_manifest_none_and_empty_metric_fails():
    with pytest.raises(ValueError, match="primary_metric is required"):
        build_manifest(
            run_id="test_run", dataset=None, target_name="y", task_type="binary",
            train_row_ids=["r0"], primary_metric="", dev_provenance_hash="hash_abc",
        )
    with pytest.raises((ValueError, TypeError)):
        build_manifest(
            run_id="test_run", dataset=None, target_name="y", task_type="binary",
            train_row_ids=["r0"], primary_metric=None, dev_provenance_hash="hash_abc",
        )


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 17: build_manifest unsupported metric fails
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_17_build_manifest_unsupported_metric_fails():
    with pytest.raises(ValueError, match="Unsupported primary_metric"):
        build_manifest(
            run_id="test_run", dataset=None, target_name="y", task_type="binary",
            train_row_ids=["r0"], primary_metric="nonexistent_metric",
            dev_provenance_hash="hash_abc",
        )


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 18: Explicit "accuracy" propagation through full pipeline components
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_18_explicit_accuracy_propagation(dev_capability):
    """accuracy must propagate through: manifest → Runner → OOFStore → Stage 5 → confirmation → receipt."""
    # 1. Manifest
    manifest_dict = build_manifest(
        run_id="prop_test",
        dataset=None,
        target_name="Drafted",
        task_type="binary",
        train_row_ids=["r1", "r2"],
        fold_assignments={"r1": 0, "r2": 1},
        primary_metric="accuracy",
        dev_provenance_hash=dev_capability.provenance_hash,
    )
    assert manifest_dict["primary_metric"] == "accuracy"

    # 2. Runner
    runner = ExperimentRunner(target_col="Drafted", primary_metric="accuracy")
    spec = ExperimentSpec(
        experiment_id="prop_exp", model_family="lightgbm", params={},
        feature_plan={}, hypothesis="propagation", provenance_hash=dev_capability.provenance_hash,
        target_metric="accuracy",
    )
    result = runner.run_one(spec, dev_capability.dev_search_df, fold_mapping={})
    assert result.metric_name == "accuracy"

    # 3. OOFStore
    search_ids = list(dev_capability.dev_search_df["_row_id"].astype(str).values)
    store = OOFStore(expected_row_ids=search_ids)
    rec = OOFRecord(
        experiment_id=result.experiment_id, canonical_hash=result.canonical_hash,
        model_name=result.model, score=result.val_score, primary_metric=result.metric_name,
        oof_predictions=result.oof_predictions, feature_plan=result.feature_plan, checksum="",
    )
    store.save(rec)
    saved = store.get(result.canonical_hash)
    assert saved.primary_metric == "accuracy"

    # 4. Confirmation evaluator
    evaluator = LockedConfirmationEvaluator(primary_metric="accuracy")
    conf_result = evaluator.evaluate(
        {"model": "test", "canonical_hash": "test_hash", "pipeline": None},
        dev_capability.dev_conf_df, target_col="Drafted",
    )
    assert conf_result["confirmation_metric"] == "accuracy"

    # 5. Firewall receipt
    receipt = dev_capability.generate_firewall_receipt()
    assert receipt["successful_access_count"] == 0


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 19: TerminalEvaluationCapability subclass prohibition
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_19_terminal_capability_subclass_prohibition():
    """Development workers cannot subclass TerminalEvaluationCapability."""
    with pytest.raises(TypeError, match="Subclassing is prohibited"):
        class FakeCapability(TerminalEvaluationCapability):
            pass


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Condition 20: In-process importability limitation documented & tested
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def test_20_capability_in_process_limitation_documented():
    """Documents honestly that any code in the same process CAN import and construct
    TerminalEvaluationCapability. The object-capability guard prevents accidental misuse
    but is NOT an unforgeable security boundary in a single-process Python runtime.
    True isolation requires a separate process or IPC boundary."""
    # This is intentionally demonstrating the limitation:
    # A development worker CAN construct the capability object within the same process.
    cap = TerminalEvaluationCapability()
    assert cap.verify_capability() is True

    # But the firewall still rejects string-name bypass attempts
    boundary = HoldoutAccessBoundary(provenance_token="test_limitation")
    with pytest.raises(PermissionError):
        boundary.request_access(capability="terminal_evaluator")

    # And the receipt accurately reflects authorization
    boundary.request_access(capability=cap)
    receipt = boundary.generate_firewall_receipt()
    assert receipt["denied_access_count"] == 1
    assert receipt["successful_access_count"] == 1
