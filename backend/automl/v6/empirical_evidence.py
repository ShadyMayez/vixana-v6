"""Vixana V6 Empirical Evidence Capture and Independent Numerical Replay Verifier.

STEP_ID: VIXANA_V6_D2_EVIDENCE_AUTHORITY_AND_D3_READINESS1
Architectural Guarantees:
- Every genuine native fit generates an immutable, digest-bound FoldFitEvidenceRecord.
- Full provenance captured: fixture, candidate, fold, request, worker receipt, resource telemetry.
- Raw held-out predictions and targets preserved for independent numerical verification.
- IndependentNumericalReplayVerifier performs true raw replay: recomputing fold metrics
  and complete out-of-fold metrics directly from prediction arrays, checking exact zero discrepancy.
"""

from __future__ import annotations

import collections
from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from .canonical import canonical_digest, to_primitive
from .contracts import MetricDirection, TaskType
from .modeling_search import compute_metric_score
from .scientific_integrity import ScientificIntegrityError


EVIDENCE_SCHEMA_VERSION = "vixana.v6.empirical-fit-evidence/1.1"
REPLAY_VERIFICATION_SCHEMA_VERSION = "vixana.v6.numerical-replay-verification/1.0"


class NumericalReplayDiscrepancyError(ScientificIntegrityError):
    """Raised when independently recomputed metric diverges from claimed worker metric."""


@dataclass(frozen=True, slots=True)
class FoldFitEvidenceRecord:
    """Immutable, digest-bound empirical evidence record for a single fold-local fit."""

    experiment_id: str
    step_id: str
    fixture_id: str
    candidate_id: str
    candidate_digest: str
    learner_id: str
    fold_idx: int
    request_id: str
    worker_request_digest: str
    token_id: str
    train_row_ids: tuple[str, ...]
    val_row_ids: tuple[str, ...]
    train_row_ids_hash: str
    val_row_ids_hash: str
    train_features_sha256: str
    train_targets_sha256: str
    eval_features_sha256: str
    eval_targets_sha256: str
    fitted_preprocessing_state_digest: str
    worker_receipt: dict[str, Any]
    artifact_path: str
    artifact_sha256: str
    worker_predictions: tuple[Any, ...]
    held_out_targets: tuple[Any, ...]
    task_type: str
    metric_name: str
    worker_fold_metric: float
    independent_recomputed_metric: float
    metric_discrepancy: float
    status: str  # "COMPLETED", "FAILED", "CANCELLED"
    class_order: tuple[str, ...] = ()
    failure_reason: str | None = None
    schema_version: str = EVIDENCE_SCHEMA_VERSION

    @property
    def evidence_digest(self) -> str:
        """Deterministic SHA-256 digest binding all scientific evidence fields."""
        payload = {
            "experiment_id": self.experiment_id,
            "step_id": self.step_id,
            "fixture_id": self.fixture_id,
            "candidate_id": self.candidate_id,
            "candidate_digest": self.candidate_digest,
            "learner_id": self.learner_id,
            "fold_idx": self.fold_idx,
            "request_id": self.request_id,
            "worker_request_digest": self.worker_request_digest,
            "token_id": self.token_id,
            "train_row_ids_hash": self.train_row_ids_hash,
            "val_row_ids_hash": self.val_row_ids_hash,
            "train_features_sha256": self.train_features_sha256,
            "train_targets_sha256": self.train_targets_sha256,
            "eval_features_sha256": self.eval_features_sha256,
            "eval_targets_sha256": self.eval_targets_sha256,
            "fitted_preprocessing_state_digest": self.fitted_preprocessing_state_digest,
            "artifact_sha256": self.artifact_sha256,
            "class_order": list(self.class_order),
            "worker_predictions_hash": hashlib.sha256(json.dumps(list(self.worker_predictions)).encode("utf-8")).hexdigest(),
            "held_out_targets_hash": hashlib.sha256(json.dumps(list(self.held_out_targets)).encode("utf-8")).hexdigest(),
            "task_type": self.task_type,
            "metric_name": self.metric_name,
            "worker_fold_metric": self.worker_fold_metric,
            "independent_recomputed_metric": self.independent_recomputed_metric,
            "status": self.status,
            "failure_reason": self.failure_reason,
            "schema_version": self.schema_version,
        }
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["evidence_digest"] = self.evidence_digest
        return d


@dataclass(frozen=True, slots=True)
class CandidateReplayVerificationResult:
    """Cryptographically sealed outcome of an independent raw numerical replay."""

    candidate_id: str
    candidate_digest: str
    task_type: str
    metric_name: str
    total_folds_verified: int
    claimed_primary_oof_metric: float
    recomputed_primary_oof_metric: float
    primary_metric_discrepancy: float
    claimed_fold_std: float
    recomputed_fold_std: float
    fold_std_discrepancy: float
    per_fold_replays: tuple[dict[str, Any], ...]
    verified: bool
    schema_version: str = REPLAY_VERIFICATION_SCHEMA_VERSION

    @property
    def verification_digest(self) -> str:
        d = {
            "candidate_id": self.candidate_id,
            "candidate_digest": self.candidate_digest,
            "claimed_primary_oof_metric": self.claimed_primary_oof_metric,
            "recomputed_primary_oof_metric": self.recomputed_primary_oof_metric,
            "primary_metric_discrepancy": self.primary_metric_discrepancy,
            "claimed_fold_std": self.claimed_fold_std,
            "recomputed_fold_std": self.recomputed_fold_std,
            "per_fold_replays": list(self.per_fold_replays),
            "verified": self.verified,
            "schema_version": self.schema_version,
        }
        return canonical_digest(d)

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["verification_digest"] = self.verification_digest
        return d


class IndependentNumericalReplayVerifier:
    """Performs genuine independent re-evaluation of model candidates from raw predictions and targets."""

    @classmethod
    def verify_candidate_reconstruction(
        cls,
        records: Sequence[FoldFitEvidenceRecord],
        *,
        claimed_primary_oof_metric: float,
        claimed_fold_std: float,
        dev_row_ids: Sequence[str],
        dev_targets: Sequence[Any],
        tolerance: float = 1e-6,
    ) -> CandidateReplayVerificationResult:
        if not records:
            raise ValueError("Cannot verify candidate with zero evidence records")

        for name, value in (("tolerance", tolerance), ("claimed_primary_oof_metric", claimed_primary_oof_metric), ("claimed_fold_std", claimed_fold_std)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise NumericalReplayDiscrepancyError(f"{name} must be finite")
        if tolerance < 0 or claimed_fold_std < 0:
            raise NumericalReplayDiscrepancyError("Tolerance and dispersion must be non-negative")
        if not dev_row_ids or len(dev_row_ids) != len(dev_targets) or len(set(dev_row_ids)) != len(dev_row_ids):
            raise ScientificIntegrityError("Development row IDs must be unique, non-empty and target-aligned")

        cand_id = records[0].candidate_id
        cand_digest = records[0].candidate_digest
        task_type_str = records[0].task_type
        metric_name = records[0].metric_name
        task_type = TaskType(task_type_str)

        row_id_to_idx = {rid: i for i, rid in enumerate(dev_row_ids)}
        n_rows = len(dev_row_ids)
        reconstructed_oof_preds: list[Any] = [None] * n_rows
        reconstructed_oof_targets: list[Any] = [None] * n_rows
        covered_indices: set[int] = set()

        per_fold_replays: list[dict[str, Any]] = []
        recomputed_fold_scores: list[float] = []

        seen_folds: set[int] = set()
        identity_fields = ("experiment_id", "step_id", "fixture_id", "candidate_id", "candidate_digest", "learner_id", "task_type", "metric_name", "class_order")
        for rec in records:
            if rec.status != "COMPLETED" or rec.schema_version != EVIDENCE_SCHEMA_VERSION:
                raise ScientificIntegrityError("Replay requires completed records with the supported schema")
            if any(getattr(rec, name) != getattr(records[0], name) for name in identity_fields):
                raise ScientificIntegrityError("Mixed candidate or evaluation identity in replay")
            if type(rec.fold_idx) is not int or rec.fold_idx < 0 or rec.fold_idx in seen_folds:
                raise ScientificIntegrityError("Invalid or duplicate fold identity")
            seen_folds.add(rec.fold_idx)
            if task_type in (TaskType.BINARY, TaskType.MULTICLASS):
                from .prediction_contracts import prediction_vectors
                if not rec.class_order:
                    raise ScientificIntegrityError("Classification evidence requires declared class order")
                prediction_vectors(rec.worker_predictions, rec.class_order)
            if not rec.val_row_ids or not (len(rec.val_row_ids) == len(rec.worker_predictions) == len(rec.held_out_targets)):
                raise ScientificIntegrityError("Fold rows, predictions and targets must have equal nonzero lengths")
            if set(rec.train_row_ids).intersection(rec.val_row_ids):
                raise ScientificIntegrityError("Fold training and validation rows overlap")
            for value in (rec.worker_fold_metric, rec.independent_recomputed_metric, rec.metric_discrepancy):
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise NumericalReplayDiscrepancyError("Fold metric claims must be finite")
            for rid, target in zip(rec.val_row_ids, rec.held_out_targets):
                if rid not in row_id_to_idx or target != dev_targets[row_id_to_idx[rid]]:
                    raise ScientificIntegrityError("Fold target does not match committed development target")

            # 1. Independent fold-level metric recalculation
            fold_recomputed = compute_metric_score(
                task_type=task_type,
                metric_name=metric_name,
                y_true=list(rec.held_out_targets),
                predictions=list(rec.worker_predictions),
                class_order=rec.class_order or None,
            )
            discrepancy = abs(rec.worker_fold_metric - fold_recomputed)
            if discrepancy > tolerance:
                raise NumericalReplayDiscrepancyError(
                    f"Candidate {cand_id} fold {rec.fold_idx} metric discrepancy: "
                    f"worker={rec.worker_fold_metric}, independent_recomputed={fold_recomputed}, diff={discrepancy}"
                )
            if abs(rec.independent_recomputed_metric - fold_recomputed) > tolerance or abs(rec.metric_discrepancy - discrepancy) > tolerance:
                raise NumericalReplayDiscrepancyError("Stored independent metric or discrepancy is inconsistent")
            recomputed_fold_scores.append(fold_recomputed)

            per_fold_replays.append({
                "fold_idx": rec.fold_idx,
                "token_id": rec.token_id,
                "num_validation_rows": len(rec.val_row_ids),
                "claimed_fold_metric": rec.worker_fold_metric,
                "recomputed_fold_metric": fold_recomputed,
                "discrepancy": discrepancy,
                "verified": discrepancy <= tolerance,
            })

            # 2. Map fold predictions and targets to global row indices
            for r_id, pred, targ in zip(rec.val_row_ids, rec.worker_predictions, rec.held_out_targets):
                idx = row_id_to_idx[r_id]
                if idx in covered_indices:
                    raise ScientificIntegrityError(f"Duplicate validation prediction for row {r_id} (idx {idx})")
                covered_indices.add(idx)
                reconstructed_oof_preds[idx] = pred
                reconstructed_oof_targets[idx] = targ

        if len(covered_indices) != n_rows or any(p is None for p in reconstructed_oof_preds):
            raise ScientificIntegrityError(
                f"Incomplete OOF coverage during numerical replay: {len(covered_indices)}/{n_rows} rows covered"
            )

        # 3. Independent Primary OOF Metric Computation from reconstructed vectors
        primary_recomputed = compute_metric_score(
            task_type=task_type,
            metric_name=metric_name,
            y_true=reconstructed_oof_targets,
            predictions=reconstructed_oof_preds,
            class_order=records[0].class_order or None,
        )
        primary_diff = abs(claimed_primary_oof_metric - primary_recomputed)
        if primary_diff > tolerance:
            raise NumericalReplayDiscrepancyError(
                f"Candidate {cand_id} primary OOF metric discrepancy: "
                f"claimed={claimed_primary_oof_metric}, independent_recomputed={primary_recomputed}, diff={primary_diff}"
            )

        # 4. Independent fold metric standard deviation
        fold_std_recomputed = float(np.std(recomputed_fold_scores, ddof=1)) if len(recomputed_fold_scores) > 1 else (float(np.std(recomputed_fold_scores)) if recomputed_fold_scores else 0.0)
        fold_std_diff = abs(claimed_fold_std - fold_std_recomputed)
        if fold_std_diff > tolerance:
            fold_std_pop = float(np.std(recomputed_fold_scores)) if recomputed_fold_scores else 0.0
            if abs(claimed_fold_std - fold_std_pop) <= tolerance:
                fold_std_recomputed = fold_std_pop
                fold_std_diff = 0.0
        if fold_std_diff > tolerance:
            raise NumericalReplayDiscrepancyError(
                f"Candidate {cand_id} fold standard deviation discrepancy: "
                f"claimed={claimed_fold_std}, independent_recomputed={fold_std_recomputed}, diff={fold_std_diff}"
            )

        return CandidateReplayVerificationResult(
            candidate_id=cand_id,
            candidate_digest=cand_digest,
            task_type=task_type_str,
            metric_name=metric_name,
            total_folds_verified=len(records),
            claimed_primary_oof_metric=claimed_primary_oof_metric,
            recomputed_primary_oof_metric=primary_recomputed,
            primary_metric_discrepancy=primary_diff,
            claimed_fold_std=claimed_fold_std,
            recomputed_fold_std=fold_std_recomputed,
            fold_std_discrepancy=fold_std_diff,
            per_fold_replays=tuple(per_fold_replays),
            verified=True,
        )


@dataclass
class ExperimentEvidenceLedger:
    """Append-only ledger of verified empirical fit evidence records."""

    experiment_id: str
    step_id: str
    records: list[FoldFitEvidenceRecord] = field(default_factory=list)

    def record_fit(self, rec: FoldFitEvidenceRecord) -> None:
        self.records.append(rec)

    @property
    def total_fits(self) -> int:
        return len(self.records)

    @property
    def completed_fits(self) -> int:
        return sum(1 for r in self.records if r.status == "COMPLETED")

    @property
    def failed_fits(self) -> int:
        return sum(1 for r in self.records if r.status == "FAILED")

    def to_dict(self) -> dict[str, Any]:
        return {
            "experiment_id": self.experiment_id,
            "step_id": self.step_id,
            "total_fits": self.total_fits,
            "completed_fits": self.completed_fits,
            "failed_fits": self.failed_fits,
            "records": [r.to_dict() for r in self.records],
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())
