"""
Unit safety tests for Sandbox Architecture and Upgraded Stage 5 & 6 Audit Engines (v5.0)
========================================================================================
"""
import pytest
import pandas as pd
import numpy as np
from pathlib import Path
from backend.brain.v5.run_sandbox import RunSandbox, CapabilityGateway
from backend.brain.v5.stage5_mismatch_audit import Stage5MismatchAuditor, AuditMode, Stage5GateOutcome, LeakageQuarantineState
from backend.brain.v5.stage6_ceiling_audit import Stage6CeilingAuditor, FeasibilityClass, FeasibilityBand


def test_run_sandbox_layout_and_capabilities(tmp_path):
    sandbox = RunSandbox(base_dir=tmp_path, run_id="test_run_1")
    assert sandbox.input_dev.exists()
    assert sandbox.artifacts.exists()

    # Capability permissions
    assert CapabilityGateway.check_permission("Stage1FeatureAgent", "read_dev_data") is True
    assert CapabilityGateway.check_permission("Stage1FeatureAgent", "access_holdout") is False
    assert CapabilityGateway.check_permission("Stage3BCodeLab", "propose_feature_code") is True

    # Receipt generation
    receipt = sandbox.generate_receipt(
        agent_role="Stage3BCodeLab",
        code_str="def custom_feature(df): return df['a'] * 2",
        input_manifest={"target_col": "target"},
        exit_status="SUCCESS",
        validation_status="VERIFIED",
    )
    assert receipt.exit_status == "SUCCESS"
    assert receipt.code_hash is not None


def test_stage5_mismatch_pre_check_and_drift(tmp_path):
    auditor = Stage5MismatchAuditor(mode=AuditMode.DEVELOPMENT_MISMATCH)
    
    # Train and Val DataFrames
    np.random.seed(42)
    train_df = pd.DataFrame({"feat1": np.random.normal(0, 1, 100), "target": np.random.randint(0, 2, 100)})
    val_df = pd.DataFrame({"feat1": np.random.normal(2, 1, 100), "target": np.random.randint(0, 2, 100)})

    res = auditor.run(train_df, val_df, target_col="target")
    assert res["gate_outcome"] in (Stage5GateOutcome.PASS.value, Stage5GateOutcome.DRIFT_DETECTED.value)


def test_stage5_target_leakage_quarantine():
    auditor = Stage5MismatchAuditor(mode=AuditMode.DEVELOPMENT_MISMATCH)
    
    # Create data with target leakage feature
    np.random.seed(42)
    y = np.random.randint(0, 2, 100)
    leak_feat = y * 0.999 + np.random.normal(0, 0.001, 100)
    train_df = pd.DataFrame({"feat_normal": np.random.normal(0, 1, 100), "leak_feat": leak_feat, "target": y})

    leakage_info = auditor.audit_target_leakage(train_df, "target")
    assert leakage_info["quarantined_count"] > 0
    assert leakage_info["quarantined_features"][0]["feature"] == "leak_feat"
    assert leakage_info["quarantined_features"][0]["quarantine_state"] == LeakageQuarantineState.CONFIRMED_LEAKAGE.value


def test_stage6_empirical_ceiling_and_feasibility():
    auditor = Stage6CeilingAuditor()
    df = pd.DataFrame({"f1": [1, 1, 2, 2, 3], "target": [1, 0, 1, 1, 0]})
    conflict_rate, empirical_ceiling = auditor.compute_empirical_local_consistency_ceiling(df, "target")
    assert conflict_rate >= 0.0

    report = auditor.run(df, target_col="target", cv_score=0.85, target_metric=0.90)
    assert report["status"] == "CEILING_AUDIT_COMPLETE"
    assert "feasibility_classification" in report
    assert "feasibility_band" in report
