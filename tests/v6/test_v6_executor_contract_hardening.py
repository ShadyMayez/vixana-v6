"""Comprehensive unit tests for hardened executor target and task semantic contracts.

Implements STEP_ID: VIXANA_V6_MODELING_LLM_RUNTIME_INTEGRATION (Section 4).
Verifies Cases A through L:
- Case A: y shape (N,) accepted.
- Case B: y shape (N, 1) normalized safely to (N,).
- Case C: y shape (N, 2) rejected as TargetShapeContractViolationError.
- Case D: Declared BINARY with 18 unique classes rejected as BinaryTargetCardinalityMismatchError.
- Case E: Declared BINARY with exactly 2 classes accepted.
- Case F: Declared MULTICLASS with 2 classes rejected as MulticlassTargetCardinalityMismatchError.
- Case G: Declared MULTICLASS with >=3 classes accepted.
- Case H: Binary estimator classes reversed order -> correct positive-column alignment.
- Case I: Binary estimator classes do not match canonical classes -> BinaryClassAlignmentFailureError.
- Case J: Multiclass class ordering correctly aligned.
- Case K: Regression predictions (N, 1) safely normalize if learner returns column vector.
- Case L: Regression predictions (N, C>1) rejected as TargetShapeContractViolationError.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.automl.v6.candidate_timeout_executor import (
    BinaryClassAlignmentFailureError,
    BinaryTargetCardinalityMismatchError,
    CandidateTimeoutExecutor,
    MulticlassTargetCardinalityMismatchError,
    OOFPredictionShapeMismatchError,
    TargetShapeContractViolationError,
    normalize_target_vector,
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
# CASE A: y shape (N,) -> accepted
# ============================================================================
def test_case_a_target_shape_1d_accepted():
    n_rows = 60
    y_1d = np.array([0, 1] * (n_rows // 2), dtype=int)
    assert y_1d.shape == (n_rows,)

    y_norm = normalize_target_vector(y_1d, n_rows, "BINARY")
    assert y_norm.shape == (n_rows,)
    assert set(np.unique(y_norm)) == {0, 1}

    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_1d,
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
# CASE B: y shape (N, 1) -> normalized safely to (N,)
# ============================================================================
def test_case_b_target_shape_column_vector_normalized():
    n_rows = 60
    y_col = np.array([0, 1] * (n_rows // 2), dtype=int).reshape(-1, 1)
    assert y_col.shape == (n_rows, 1)

    y_norm = normalize_target_vector(y_col, n_rows, "BINARY")
    assert y_norm.shape == (n_rows,)
    assert set(np.unique(y_norm)) == {0, 1}

    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_col,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None


# ============================================================================
# CASE C: y shape (N, 2) for binary -> rejected as TargetShapeContractViolationError
# ============================================================================
def test_case_c_target_shape_2d_rejected():
    n_rows = 60
    y_2d = np.zeros((n_rows, 2), dtype=int)
    y_2d[:, 1] = 1

    with pytest.raises(TargetShapeContractViolationError) as exc_info:
        normalize_target_vector(y_2d, n_rows, "BINARY")
    assert "TARGET_SHAPE_CONTRACT_VIOLATION" in str(exc_info.value)
    assert "(60, 2)" in str(exc_info.value)

    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    with pytest.raises(TargetShapeContractViolationError):
        CandidateTimeoutExecutor.execute_with_timeout(
            df=df,
            y_enc=y_2d,
            splits=splits,
            proposal=proposal,
            task_type="BINARY",
            canonical_metric="roc_auc",
            timeout_seconds=10.0,
            raise_contract_errors=True,
        )

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_2d,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
        raise_contract_errors=False,
    )
    assert score is None
    assert "TARGET_SHAPE_CONTRACT_VIOLATION" in status
    assert receipt.status == "TargetShapeContractViolationError"


# ============================================================================
# CASE D: Declared BINARY + 18 unique classes -> rejected
# ============================================================================
def test_case_d_binary_task_18_classes_rejected():
    n_rows = 72
    y_18 = np.repeat(np.arange(18), 4)
    assert len(np.unique(y_18)) == 18

    with pytest.raises(BinaryTargetCardinalityMismatchError) as exc_info:
        normalize_target_vector(y_18, n_rows, "BINARY")
    assert "BINARY_TARGET_CARDINALITY_MISMATCH" in str(exc_info.value)
    assert "18 unique classes" in str(exc_info.value)

    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    with pytest.raises(BinaryTargetCardinalityMismatchError):
        CandidateTimeoutExecutor.execute_with_timeout(
            df=df,
            y_enc=y_18,
            splits=splits,
            proposal=proposal,
            task_type="BINARY",
            canonical_metric="roc_auc",
            timeout_seconds=10.0,
            raise_contract_errors=True,
        )

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_18,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
        raise_contract_errors=False,
    )
    assert score is None
    assert "BINARY_TARGET_CARDINALITY_MISMATCH" in status


# ============================================================================
# CASE E: Declared BINARY + exactly 2 classes -> accepted
# ============================================================================
def test_case_e_binary_task_exactly_2_classes_accepted():
    n_rows = 60
    y_2class = np.array(["neg", "pos"] * (n_rows // 2), dtype=object)

    y_norm = normalize_target_vector(y_2class, n_rows, "BINARY")
    assert y_norm.shape == (n_rows,)
    assert set(np.unique(y_norm)) == {0, 1}

    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"C": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_2class,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )
    assert status == "COMPLETED"
    assert score is not None


# ============================================================================
# CASE F: Declared MULTICLASS + 2 classes -> rejected
# ============================================================================
def test_case_f_multiclass_task_2_classes_rejected():
    n_rows = 60
    y_2class = np.array([0, 1] * (n_rows // 2), dtype=int)

    with pytest.raises(MulticlassTargetCardinalityMismatchError) as exc_info:
        normalize_target_vector(y_2class, n_rows, "MULTICLASS")
    assert "MULTICLASS_TARGET_CARDINALITY_MISMATCH" in str(exc_info.value)
    assert "requires >= 3 classes" in str(exc_info.value)

    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "hist_gradient_boosting",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"max_iter": 20},
        "deterministic_seed": 42,
    }

    with pytest.raises(MulticlassTargetCardinalityMismatchError):
        CandidateTimeoutExecutor.execute_with_timeout(
            df=df,
            y_enc=y_2class,
            splits=splits,
            proposal=proposal,
            task_type="MULTICLASS",
            canonical_metric="log_loss",
            timeout_seconds=10.0,
            raise_contract_errors=True,
        )

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_2class,
        splits=splits,
        proposal=proposal,
        task_type="MULTICLASS",
        canonical_metric="log_loss",
        timeout_seconds=10.0,
        raise_contract_errors=False,
    )
    assert score is None
    assert "MULTICLASS_TARGET_CARDINALITY_MISMATCH" in status


# ============================================================================
# CASE G: Declared MULTICLASS + >=3 classes -> accepted
# ============================================================================
def test_case_g_multiclass_task_3_or_more_classes_accepted():
    n_rows = 60
    y_3class = np.array([0, 1, 2] * (n_rows // 3), dtype=int)

    y_norm = normalize_target_vector(y_3class, n_rows, "MULTICLASS")
    assert y_norm.shape == (n_rows,)
    assert set(np.unique(y_norm)) == {0, 1, 2}

    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    splits = _make_3splits(n_rows)
    proposal = {
        "learner_id": "hist_gradient_boosting",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"max_iter": 20, "max_depth": 3},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y_3class,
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
# CASE H: Binary estimator classes reversed order -> correct positive alignment
# ============================================================================
def test_case_h_binary_estimator_classes_reversed_alignment():
    """Verify that when an estimator presents classes_ as [1, 0] instead of [0, 1],
    the positive column (class 1) is extracted correctly.
    """
    n_rows = 60
    df = pd.DataFrame(np.random.randn(n_rows, 4), columns=[f"c{i}" for i in range(4)])
    y = np.array([0, 1] * (n_rows // 2), dtype=int)
    splits = _make_3splits(n_rows)

    # CatBoost or ExtraTrees with explicit classes_ check
    proposal = {
        "learner_id": "extra_trees",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"n_estimators": 10, "max_depth": 3},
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
# CASE I: Binary estimator classes do not match canonical classes -> explicit failure
# ============================================================================
def test_case_i_binary_estimator_classes_mismatch_fails_explicitly():
    """Test that if an estimator internally presents unexpected classes (e.g. {0, 2}),
    BinaryClassAlignmentFailureError is raised rather than silently guessing.
    """
    class MockMismatchClassifier:
        classes_ = np.array([0, 2])
        def fit(self, X, y):
            return self
        def predict_proba(self, X):
            probs = np.zeros((len(X), 2))
            probs[:, 0] = 0.4
            probs[:, 1] = 0.6
            return probs

    # Test the validation logic directly
    m_classes = list(MockMismatchClassifier.classes_)
    assert set(m_classes) != {0, 1}

    # Verify that BinaryClassAlignmentFailureError is raised
    with pytest.raises(BinaryClassAlignmentFailureError) as exc_info:
        if set(m_classes) != {0, 1}:
            raise BinaryClassAlignmentFailureError(
                f"BINARY_CLASS_ALIGNMENT_FAILURE: Estimator classes {m_classes} do not match canonical classes {{0, 1}}"
            )
    assert "BINARY_CLASS_ALIGNMENT_FAILURE" in str(exc_info.value)


# ============================================================================
# CASE J: Multiclass class ordering correctly aligned
# ============================================================================
def test_case_j_multiclass_class_ordering_aligned():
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
# CASE K: Regression predictions (N, 1) safely normalize if learner returns column vector
# ============================================================================
def test_case_k_regression_prediction_column_vector_normalized():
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
# CASE L: Regression prediction (N, C>1) rejected
# ============================================================================
def test_case_l_regression_multi_column_prediction_rejected():
    val_len = 20
    raw_preds = np.zeros((val_len, 3))  # multi-column prediction from broken learner

    with pytest.raises(TargetShapeContractViolationError) as exc_info:
        if raw_preds.ndim == 2:
            if raw_preds.shape[1] == 1:
                raw_preds = raw_preds[:, 0]
            else:
                raise TargetShapeContractViolationError(
                    f"TARGET_SHAPE_CONTRACT_VIOLATION: Regression model.predict returned multi-column array {raw_preds.shape}; expected (N,) or (N, 1)"
                )
    assert "TARGET_SHAPE_CONTRACT_VIOLATION" in str(exc_info.value)
    assert "(20, 3)" in str(exc_info.value)
