import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.stage5_mismatch_audit import MismatchAuditor


def test_mismatch_auditor_detects_distribution_drift():
    # Train set has N(0, 1) distribution, Holdout set has N(5, 1) distribution (severe scale drift)
    df_train = pd.DataFrame({
        "feature1": np.random.normal(loc=0.0, scale=1.0, size=100),
        "feature2": np.random.normal(loc=0.0, scale=1.0, size=100),
        "target": np.random.randint(0, 2, size=100),
    })

    df_holdout = pd.DataFrame({
        "feature1": np.random.normal(loc=5.0, scale=1.0, size=50),  # Drifting feature
        "feature2": np.random.normal(loc=0.0, scale=1.0, size=50),
        "target": np.random.randint(0, 2, size=50),
    })

    auditor = MismatchAuditor()
    report = auditor.audit_mismatch(df_train, df_holdout, target_col="target")

    assert report["status"] == "HALTED_FOR_HUMAN_REVIEW"
    assert report["drifted_features_count"] >= 1
    drifted_names = [f["feature"] for f in report["drifted_features"]]
    assert "feature1" in drifted_names


def test_mismatch_auditor_detects_target_leakage():
    # Leak feature is identical to target
    y = np.random.randint(0, 2, size=100)
    df_train = pd.DataFrame({
        "leak_col": y.astype(float),
        "normal_col": np.random.normal(size=100),
        "target": y,
    })

    df_holdout = pd.DataFrame({
        "leak_col": np.random.normal(size=50),
        "normal_col": np.random.normal(size=50),
        "target": np.random.randint(0, 2, size=50),
    })

    auditor = MismatchAuditor()
    report = auditor.audit_mismatch(df_train, df_holdout, target_col="target")

    assert report["status"] in ("HALTED_FOR_HUMAN_REVIEW", "QUARANTINED")
    assert report["leakage_suspects_count"] >= 1
    leak_names = [f["feature"] for f in report["leakage_suspects"]]
    assert "leak_col" in leak_names


def test_benjamini_hochberg_step_up():
    auditor = MismatchAuditor()
    
    # 1. Empty case
    assert auditor._benjamini_hochberg([]) == []
    
    # 2. None pass
    assert auditor._benjamini_hochberg([0.5, 0.8, 0.9], alpha=0.05) == [False, False, False]
    
    # 3. Step-up property test:
    # m = 3, alpha = 0.05
    # thresholds: rank 1 -> 0.05/3 = 0.01667
    #             rank 2 -> 0.10/3 = 0.03333
    #             rank 3 -> 0.15/3 = 0.05000
    # p-values: [0.010, 0.035, 0.045]
    # Here rank 1 (0.010 <= 0.01667) passes.
    # rank 2 (0.035 > 0.03333) fails the individual threshold!
    # BUT rank 3 (0.045 <= 0.05000) passes!
    # In true BH step-up, k = 3, so ALL 3 must be rejected (True, True, True).
    # The old naive implementation would return [True, False, True].
    res = auditor._benjamini_hochberg([0.010, 0.035, 0.045], alpha=0.05)
    assert res == [True, True, True]

    # 4. Unordered p-values preservation
    # p-values: [0.045, 0.010, 0.035] -> should return [True, True, True]
    assert auditor._benjamini_hochberg([0.045, 0.010, 0.035], alpha=0.05) == [True, True, True]
    
    # 5. Partial rejection:
    # m = 4, alpha = 0.05
    # thresholds: 0.0125, 0.025, 0.0375, 0.05
    # sorted p: [0.01, 0.02, 0.08, 0.09]
    # rank 1: 0.01 <= 0.0125 (pass)
    # rank 2: 0.02 <= 0.025 (pass)
    # rank 3: 0.08 > 0.0375 (fail)
    # rank 4: 0.09 > 0.05 (fail)
    # largest k = 2 -> [True, True, False, False]
    p_vals = [0.08, 0.01, 0.09, 0.02]
    res_partial = auditor._benjamini_hochberg(p_vals, alpha=0.05)
    assert res_partial == [False, True, False, True]

