import pytest
from backend.brain.v5.diagnostic_engine import (
    diagnose,
    derive_diagnostic_thresholds,
    MAX_MISMATCH_THRESHOLD,
    MAX_VARIANCE_THRESHOLD,
)


def test_derive_diagnostic_thresholds_classification():
    thresholds = derive_diagnostic_thresholds(
        n_samples=1000,
        n_holdout=200,
        task_type="binary",
        metric_name="accuracy",
        naive_baseline=0.5,
        greater_is_better=True,
    )
    assert thresholds["is_regression"] is False
    assert thresholds["mismatch_threshold"] > 0.03
    assert thresholds["ceiling_eps"] >= 0.015


def test_derive_diagnostic_thresholds_r2_regression():
    thresholds = derive_diagnostic_thresholds(
        n_samples=1000,
        n_holdout=200,
        task_type="regression",
        metric_name="r2",
        naive_baseline=0.0,
        greater_is_better=True,
    )
    assert thresholds["is_regression"] is True
    assert thresholds["mismatch_threshold"] > 0.03
    assert thresholds["bias_threshold"] > 0.05


def test_derive_diagnostic_thresholds_rmse_regression():
    # Large scale continuous metric (RMSE = 1500.0) — must not produce NaN or crash!
    thresholds = derive_diagnostic_thresholds(
        n_samples=1000,
        n_holdout=200,
        task_type="regression",
        metric_name="rmse",
        naive_baseline=1500.0,
        greater_is_better=False,
    )
    assert thresholds["is_regression"] is True
    assert thresholds["mismatch_threshold"] > 10.0
    assert thresholds["bias_threshold"] > 50.0
    assert thresholds["se_cv"] > 0.0


def test_small_sample_threshold_capping():
    # N=30 small sample — must cap at MAX_MISMATCH_THRESHOLD (0.15)
    thresholds = derive_diagnostic_thresholds(
        n_samples=30,
        n_holdout=10,
        task_type="binary",
        metric_name="accuracy",
        naive_baseline=0.5,
        greater_is_better=True,
    )
    assert thresholds["mismatch_threshold"] <= MAX_MISMATCH_THRESHOLD
    assert thresholds["variance_threshold"] <= MAX_VARIANCE_THRESHOLD


def test_diagnose_mismatch_branch_classification():
    category, evidence = diagnose(
        train_score=0.90,
        cv_score=0.85,
        holdout_score=0.70,
        naive_baseline_score=0.50,
        ceiling_estimate=0.95,
        task_type="binary",
        metric_name="accuracy",
        greater_is_better=True,
        n_samples=1000,
        n_holdout=200,
    )
    assert category == "MISMATCH"
    assert pytest.approx(evidence["cv_holdout_gap"]) == 0.15


def test_diagnose_mismatch_branch_rmse_regression():
    # RMSE metric: CV RMSE 150.0 vs Holdout RMSE 450.0 -> gap 300.0 > mismatch threshold
    category, evidence = diagnose(
        train_score=100.0,
        cv_score=150.0,
        holdout_score=450.0,
        naive_baseline_score=1000.0,
        ceiling_estimate=50.0,
        task_type="regression",
        metric_name="rmse",
        greater_is_better=False,
        n_samples=1000,
        n_holdout=200,
    )
    assert category == "MISMATCH"
    assert pytest.approx(evidence["cv_holdout_gap"]) == 300.0


def test_diagnose_bias_branch_r2_regression():
    # R² metric: Naive baseline 0.0, CV R² 0.05 -> gap vs naive 0.05 < derived bias threshold
    category, evidence = diagnose(
        train_score=0.10,
        cv_score=0.05,
        holdout_score=0.05,
        naive_baseline_score=0.0,
        ceiling_estimate=0.90,
        task_type="regression",
        metric_name="r2",
        greater_is_better=True,
        n_samples=1000,
        n_holdout=200,
    )
    assert category == "BIAS"
    assert pytest.approx(evidence["gap_vs_naive"]) == 0.05


def test_diagnose_variance_branch_rmse_regression():
    # RMSE metric: Train RMSE 50.0 vs CV RMSE 250.0 -> train_cv_gap 200.0 > variance threshold
    category, evidence = diagnose(
        train_score=50.0,
        cv_score=250.0,
        holdout_score=250.0,
        naive_baseline_score=1000.0,
        ceiling_estimate=30.0,
        task_type="regression",
        metric_name="rmse",
        greater_is_better=False,
        n_samples=1000,
        n_holdout=200,
    )
    assert category == "VARIANCE"
    assert pytest.approx(evidence["train_cv_gap"]) == 200.0


def test_diagnose_near_ceiling_branch():
    category, evidence = diagnose(
        train_score=0.91,
        cv_score=0.895,
        holdout_score=0.895,
        naive_baseline_score=0.50,
        ceiling_estimate=0.90,
        task_type="binary",
        metric_name="accuracy",
        greater_is_better=True,
        n_samples=1000,
        n_holdout=200,
    )
    assert category == "NEAR_CEILING"
    assert pytest.approx(evidence["distance_to_ceiling"]) == 0.005
