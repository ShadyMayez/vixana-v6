"""Unit tests for Empirical Evidence capture and Independent Numerical Replay Verifier.

STEP_ID: VIXANA_V6_D2_EVIDENCE_AUTHORITY_AND_D3_READINESS1
"""

from __future__ import annotations

import pytest
import numpy as np

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.empirical_evidence import (
    CandidateReplayVerificationResult,
    ExperimentEvidenceLedger,
    FoldFitEvidenceRecord,
    IndependentNumericalReplayVerifier,
    NumericalReplayDiscrepancyError,
)
from backend.automl.v6.modeling_search import compute_metric_score
from backend.automl.v6.scientific_integrity import ScientificIntegrityError


def _make_dummy_evidence_record(
    candidate_id: str = "cand_01",
    fold_idx: int = 0,
    val_row_ids: tuple[str, ...] = ("row_0", "row_1", "row_2"),
    val_preds: tuple[int, ...] = (1, 0, 1),
    val_targets: tuple[int, ...] = (1, 0, 1),
    claimed_score: float | None = None,
) -> FoldFitEvidenceRecord:
    task_type = TaskType.BINARY
    metric_name = "balanced_accuracy"
    score = compute_metric_score(task_type, metric_name, list(val_targets), list(val_preds))
    worker_metric = score if claimed_score is None else claimed_score

    return FoldFitEvidenceRecord(
        experiment_id="exp_test",
        step_id="VIXANA_V6_D2_EVIDENCE_AUTHORITY_AND_D3_READINESS1",
        fixture_id="VIXANA_TRUSTED_FIXTURE_BINARY_V1",
        candidate_id=candidate_id,
        candidate_digest="cand_digest_001",
        learner_id="logistic_regression",
        fold_idx=fold_idx,
        request_id=f"req_{candidate_id}_f{fold_idx}",
        worker_request_digest="req_digest_001",
        token_id=f"tok_{fold_idx}",
        train_row_ids=("train_0", "train_1"),
        val_row_ids=val_row_ids,
        train_row_ids_hash="hash_train",
        val_row_ids_hash="hash_val",
        train_features_sha256="sha_train_feat",
        train_targets_sha256="sha_train_targ",
        eval_features_sha256="sha_eval_feat",
        eval_targets_sha256="sha_eval_targ",
        fitted_preprocessing_state_digest="state_preproc_001",
        worker_receipt={"exit_code": 0, "wall_clock_seconds": 0.5, "worker_peak_mib": 45.0},
        artifact_path=f"/tmp/{candidate_id}_f{fold_idx}.joblib",
        artifact_sha256="sha_art_001",
        worker_predictions=tuple((float(1-p), float(p)) for p in val_preds),
        class_order=("0", "1"),
        held_out_targets=val_targets,
        task_type=task_type.value,
        metric_name=metric_name,
        worker_fold_metric=worker_metric,
        independent_recomputed_metric=score,
        metric_discrepancy=abs(worker_metric - score),
        status="COMPLETED",
        failure_reason=None,
    )


def test_fold_fit_evidence_record_digest_binding() -> None:
    """Verifies that evidence record digest changes when any field is altered."""
    rec1 = _make_dummy_evidence_record(fold_idx=0, val_preds=(1, 0, 1))
    rec2 = _make_dummy_evidence_record(fold_idx=0, val_preds=(0, 0, 1))
    assert rec1.evidence_digest != rec2.evidence_digest

    rec3 = _make_dummy_evidence_record(fold_idx=1)
    assert rec1.evidence_digest != rec3.evidence_digest


def test_independent_numerical_replay_verifies_valid_reconstruction() -> None:
    """Verifies full numerical replay across complete fold reconstruction."""
    dev_row_ids = [f"row_{i}" for i in range(9)]
    dev_targets = [1, 0, 1, 0, 1, 0, 1, 0, 1]

    # Fold 0: rows 0, 1, 2
    r0 = _make_dummy_evidence_record(fold_idx=0, val_row_ids=("row_0", "row_1", "row_2"), val_preds=(1, 0, 1), val_targets=(1, 0, 1))
    # Fold 1: rows 3, 4, 5
    r1 = _make_dummy_evidence_record(fold_idx=1, val_row_ids=("row_3", "row_4", "row_5"), val_preds=(0, 1, 0), val_targets=(0, 1, 0))
    # Fold 2: rows 6, 7, 8
    r2 = _make_dummy_evidence_record(fold_idx=2, val_row_ids=("row_6", "row_7", "row_8"), val_preds=(1, 0, 1), val_targets=(1, 0, 1))

    # All predictions are perfect (balanced accuracy 1.0)
    result = IndependentNumericalReplayVerifier.verify_candidate_reconstruction(
        records=[r0, r1, r2],
        claimed_primary_oof_metric=1.0,
        claimed_fold_std=0.0,
        dev_row_ids=dev_row_ids,
        dev_targets=dev_targets,
    )

    assert result.verified is True
    assert result.total_folds_verified == 3
    assert result.recomputed_primary_oof_metric == 1.0
    assert result.primary_metric_discrepancy == 0.0
    assert result.verification_digest


def test_independent_numerical_replay_detects_metric_discrepancy() -> None:
    """Verifies that an unfaithful claimed score raises NumericalReplayDiscrepancyError."""
    dev_row_ids = [f"row_{i}" for i in range(3)]
    dev_targets = [1, 0, 1]
    r0 = _make_dummy_evidence_record(fold_idx=0, val_row_ids=("row_0", "row_1", "row_2"), val_preds=(1, 0, 1), val_targets=(1, 0, 1))

    # Actual score is 1.0; claimed is 0.85 -> mismatch!
    with pytest.raises(NumericalReplayDiscrepancyError, match="metric discrepancy"):
        IndependentNumericalReplayVerifier.verify_candidate_reconstruction(
            records=[r0],
            claimed_primary_oof_metric=0.85,
            claimed_fold_std=0.0,
            dev_row_ids=dev_row_ids,
            dev_targets=dev_targets,
        )


def test_independent_numerical_replay_detects_missing_rows() -> None:
    """Verifies that missing validation rows fail closed with ScientificIntegrityError."""
    dev_row_ids = [f"row_{i}" for i in range(4)]
    dev_targets = [1, 0, 1, 0]
    # Only covers rows 0, 1, 2; row 3 is missing!
    r0 = _make_dummy_evidence_record(fold_idx=0, val_row_ids=("row_0", "row_1", "row_2"), val_preds=(1, 0, 1), val_targets=(1, 0, 1))

    with pytest.raises(ScientificIntegrityError, match="Incomplete OOF coverage"):
        IndependentNumericalReplayVerifier.verify_candidate_reconstruction(
            records=[r0],
            claimed_primary_oof_metric=1.0,
            claimed_fold_std=0.0,
            dev_row_ids=dev_row_ids,
            dev_targets=dev_targets,
        )


def test_independent_numerical_replay_detects_duplicate_rows() -> None:
    """Verifies that duplicate validation row predictions fail closed."""
    dev_row_ids = [f"row_{i}" for i in range(3)]
    dev_targets = [1, 0, 1]
    r0 = _make_dummy_evidence_record(fold_idx=0, val_row_ids=("row_0", "row_1"), val_preds=(1, 0), val_targets=(1, 0))
    # r1 accidentally covers row_1 again!
    r1 = _make_dummy_evidence_record(fold_idx=1, val_row_ids=("row_1", "row_2"), val_preds=(0, 1), val_targets=(0, 1))

    with pytest.raises(ScientificIntegrityError, match="Duplicate validation prediction"):
        IndependentNumericalReplayVerifier.verify_candidate_reconstruction(
            records=[r0, r1],
            claimed_primary_oof_metric=1.0,
            claimed_fold_std=0.0,
            dev_row_ids=dev_row_ids,
            dev_targets=dev_targets,
        )


def test_experiment_evidence_ledger_append_and_digest() -> None:
    """Verifies ledger record tracking and digest stability."""
    ledger = ExperimentEvidenceLedger(
        experiment_id="exp_ledger_test",
        step_id="VIXANA_V6_D2_EVIDENCE_AUTHORITY_AND_D3_READINESS1",
    )
    assert ledger.total_fits == 0

    r0 = _make_dummy_evidence_record(fold_idx=0)
    ledger.record_fit(r0)
    assert ledger.total_fits == 1
    assert ledger.completed_fits == 1
    assert ledger.failed_fits == 0
    assert ledger.digest
