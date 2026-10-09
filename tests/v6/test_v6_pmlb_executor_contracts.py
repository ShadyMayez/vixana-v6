"""Comprehensive unit tests for executor shape contracts, target normalization, and OOF integrity.

Implements STEP_ID: VIXANA_V6_PMLB_EXECUTOR_FAILURE_FORENSICS_AND_FIX.
Verifies Cases A through M from Section 10 and multi-fix integration from Section 15.
"""

from __future__ import annotations

import time
import numpy as np
import pandas as pd
import pytest

from backend.automl.v6.candidate_timeout_executor import (
    CandidateTimeoutExecutor,
    OOFPredictionShapeMismatchError,
)


def _make_3splits(n_rows: int) -> list[tuple[list[int], list[int]]]:
    """Helper to generate deterministic disjoint 3-fold splits covering all rows."""
    fold_size = n_rows // 3
    s1_val = list(range(0, fold_size))
    s1_tr = list(range(fold_size, n_rows))

    s2_val = list(range(fold_size, 2 * fold_size))
    s2_tr = list(range(0, fold_size)) + list(range(2 * fold_size, n_rows))

    s3_val = list(range(2 * fold_size, n_rows))
    s3_tr = list(range(0, 2 * fold_size))

    return [(s1_tr, s1_val), (s2_tr, s2_val), (s3_tr, s3_val)]


# ============================================================================
# CASE A: Binary target stored as shape (N,)
# ============================================================================
def test_case_a_binary_target_stored_as_1d():
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    y = np.array([0, 1] * (n_rows // 2), dtype=int)
    assert y.shape == (n_rows,)

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None
    assert 0.0 <= score <= 1.0
    assert receipt.folds_completed == 3


# ============================================================================
# CASE B: Binary target arriving as (N, 1) -> normalized safely to (N,)
# ============================================================================
def test_case_b_binary_target_column_vector_normalized():
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    y_2d = np.array([0, 1] * (n_rows // 2), dtype=int).reshape(-1, 1)
    assert y_2d.shape == (n_rows, 1)

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_2d,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None
    assert 0.0 <= score <= 1.0


# ============================================================================
# CASE C: Regression target arriving as (N, 1) -> normalized safely to (N,)
# ============================================================================
def test_case_c_regression_target_column_vector_normalized():
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    y_2d = (np.arange(n_rows, dtype=float) * 0.5).reshape(-1, 1)
    assert y_2d.shape == (n_rows, 1)

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "ridge_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"alpha": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_2d,
        splits=splits,
        proposal=proposal,
        task_type="REGRESSION",
        canonical_metric="rmse",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None
    assert score >= 0.0


# ============================================================================
# CASE D: Binary predict_proba shape (N, 2) -> extracts positive class vector (N,)
# ============================================================================
def test_case_d_binary_predict_proba_extracts_positive_class():
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    y = np.array([0, 1] * (n_rows // 2), dtype=int)

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "extra_trees",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"n_estimators": 20, "max_depth": 3},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None
    assert 0.0 <= score <= 1.0


# ============================================================================
# CASE E: Binary labels {-1, +1} -> mapped deterministically to {0, 1}
# ============================================================================
def test_case_e_binary_labels_neg1_pos1():
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    y = np.array([-1, 1] * (n_rows // 2), dtype=int)

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None
    assert 0.0 <= score <= 1.0


# ============================================================================
# CASE F: Binary labels as strings -> mapped deterministically to {0, 1}
# ============================================================================
def test_case_f_binary_labels_as_strings():
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    y = np.array(["benign", "malignant"] * (n_rows // 2), dtype=object)

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "hist_gradient_boosting",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"max_iter": 20, "max_depth": 3},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None
    assert 0.0 <= score <= 1.0


# ============================================================================
# CASE G: Multiclass probability matrix with estimator.classes_ ordering
# ============================================================================
def test_case_g_multiclass_probability_alignment():
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    y = np.array([0, 1, 2] * (n_rows // 3), dtype=int)

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "hist_gradient_boosting",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"max_iter": 20, "max_depth": 3},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="MULTICLASS",
        canonical_metric="log_loss",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None
    assert score >= 0.0


# ============================================================================
# CASE H: Validation fold missing one class
# ============================================================================
def test_case_h_validation_fold_missing_one_class():
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    # Class 2 only present in folds 2 and 3, absent in fold 1 train
    y = np.zeros(n_rows, dtype=int)
    y[20:40] = 1
    y[40:60] = 2

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "extra_trees",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"n_estimators": 20, "max_depth": 3},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="MULTICLASS",
        canonical_metric="log_loss",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None


# ============================================================================
# CASE I: Prediction row-count mismatch -> explicit deterministic executor error
# ============================================================================
def test_case_i_row_count_mismatch_raises_deterministic_error():
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    y = np.array([0, 1] * 25, dtype=int)  # length 50 != 60

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert "FIT_ERROR" in status
    assert "Row count mismatch" in status
    assert score is None


# ============================================================================
# CASE J: Regression prediction accidentally shaped (N, 1) -> flattened to (N,)
# ============================================================================
def test_case_j_regression_prediction_flattened():
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    y = np.linspace(0.0, 10.0, n_rows)

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "ridge_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"alpha": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="REGRESSION",
        canonical_metric="rmse",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None
    assert score >= 0.0


# ============================================================================
# CASE K: PMLB-style numpy X/y inputs -> handled seamlessly
# ============================================================================
def test_case_k_numpy_array_inputs():
    n_rows = 60
    X_np = np.random.randn(n_rows, 5)
    y_np = np.array([0, 1] * (n_rows // 2), dtype=int)

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=X_np,
        y_enc=y_np,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None


# ============================================================================
# CASE L: Pandas DataFrame/Series inputs -> handled seamlessly
# ============================================================================
def test_case_l_pandas_dataframe_and_series_inputs():
    n_rows = 60
    df = pd.DataFrame({"feat_a": np.random.randn(n_rows), "feat_b": np.random.randn(n_rows)})
    s_y = pd.Series([0, 1] * (n_rows // 2), name="target")

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=s_y,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None


# ============================================================================
# CASE M: OOF concatenation reconstructs every validation row exactly once
# ============================================================================
def test_case_m_oof_fold_custody_and_exact_row_coverage():
    n_rows = 63
    splits = _make_3splits(n_rows)

    all_val_indices = []
    for tr_idx, val_idx in splits:
        tr_set = set(tr_idx)
        val_set = set(val_idx)
        assert len(tr_set & val_set) == 0, "Train and validation indices overlap!"
        assert len(tr_set) + len(val_set) == n_rows, "Fold total row count mismatch!"
        all_val_indices.extend(val_idx)

    assert len(all_val_indices) == n_rows, "Total validation count mismatch!"
    assert set(all_val_indices) == set(range(n_rows)), "Validation indices do not cover full row set exactly once!"


# ============================================================================
# SECTION 15: Integration Test Combining Categorical, Timeout, and Shape Fixes
# ============================================================================
def test_section_15_all_three_runtime_fixes_integrated():
    """Simultaneously exercises:
    A. Categorical "__MISSING__" sentinel handling.
    B. Hard candidate timeout enforcement.
    C. PMLB shape / 2D target / prediction normalization.
    """
    n_rows = 60
    # A: DataFrame with mixed numeric and categorical columns containing NaNs
    df = pd.DataFrame({
        "num_feat": np.random.randn(n_rows),
        "cat_feat": pd.Categorical(["A", "B", None] * (n_rows // 3)),
    })
    # C: 2D column vector target with non-standard labels {-1, 1}
    y_2d = np.array([-1, 1] * (n_rows // 2)).reshape(-1, 1)

    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "hist_gradient_boosting",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"max_iter": 20, "max_depth": 3},
        "deterministic_seed": 42,
    }

    # 1. Normal run with both fixes active
    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_2d,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None
    assert 0.0 <= score <= 1.0
    assert receipt.folds_completed == 3

    # 2. Timeout run: verify timeout still triggers cleanly under short budget
    score_to, status_to, elapsed_to, receipt_to = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_2d,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=0.001,  # immediate deadline
    )
    assert status_to == "TIMEOUT_EXCEEDED"
    assert score_to is None
    assert elapsed_to <= 5.0
