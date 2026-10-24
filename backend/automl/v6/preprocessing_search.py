"""Deterministic Preprocessing Candidate Search, Fold-Local OOF Evaluation,
Survivor Selection, and Experiment Ledger for Vixana V6.

Implements Sections 8-17, 19-21, 23-25 of STEP_ID: V6-PREPROC-FOUNDATION-3.
Architectural Contract:
    Agents propose.
    Deterministic services validate.
    Deterministic services execute.
    Empirical OOF evidence decides.

Guarantees:
- Strict split custody: Development data only (outer_eval strictly forbidden).
- True multi-fold inner OOF: Every development row is predicted out-of-fold.
- Complete OOF coverage verification (fail-closed on missing/duplicate rows).
- Probe-dependent empirical evaluation: retains candidate x probe model pairing.
- Capability-based probe compatibility enforcement.
- Model-dependent survivor selection (probe champions + baseline + metric tolerance).
- Deterministic tie-breaking cascade (Metric -> Memory -> Width -> Complexity -> Program Digest).
- Append-only logical experiment ledger with cryptographic scientific digests.
- Zero wall-clock timestamps inside scientific digests.
"""

from __future__ import annotations

import collections
import datetime
import math
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

import numpy as np
import scipy.sparse as sp
from .canonical import canonical_digest, to_primitive
from .scientific_integrity import ScientificIntegrityError, is_scientific_integrity_failure
from .contracts import MetricDirection, TaskType
from .metric_registry import validate_task_metric
from .dataset_processing_profile import DatasetProcessingProfile
from .preprocessing_compiler import _resolve_resource_limit_bytes
from .preprocessing_executor import (
    MaterializedFeatureView,
    MemoryBudgetExceededError,
    PreprocessingExecutionError,
    PreprocessingExecutor,
)
from .preprocessing_planner import (
    CandidateCensusEntry,
    CensusEntryStatus,
    PlannerConfig,
    PreprocessingCandidateCensus,
    PreprocessingCandidatePlanner,
)
from .preprocessing_probe_models import (
    PROBE_MODELS,
    PROBE_MODEL_MAP,
    ProbeModelDescriptor,
    fit_probe_model,
    predict_probe_model,
)
from .preprocessing_programs import PreprocessingProgram

SEARCH_SCHEMA_VERSION = "vixana.v6.preprocessing-search/1.0"
LEDGER_SCHEMA_VERSION = "vixana.v6.preprocessing-experiment-ledger/1.0"
OOF_ARTIFACT_SCHEMA_VERSION = "vixana.v6.oof-prediction-artifact/1.0"


class SplitCustodyViolationError(ValueError, ScientificIntegrityError):
    """Raised when protected outer evaluation data attempts to participate in inner search."""


class IncompleteOOFCoverageError(ScientificIntegrityError):
    """Raised when out-of-fold prediction coverage is incomplete or contains duplicates."""


@dataclass(frozen=True, slots=True)
class DevelopmentOOFFold:
    fold_idx: int
    fold_id: str
    fold_train_row_ids: tuple[str, ...]
    fold_val_row_ids: tuple[str, ...]
    fold_digest: str
    is_partial_temporal_coverage: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "fold_idx": self.fold_idx,
            "fold_id": self.fold_id,
            "fold_train_row_ids": list(self.fold_train_row_ids),
            "fold_val_row_ids": list(self.fold_val_row_ids),
            "fold_digest": self.fold_digest,
            "is_partial_temporal_coverage": self.is_partial_temporal_coverage,
        }


def validate_development_folds(
    folds: Sequence[DevelopmentOOFFold],
    outer_train_row_ids: Sequence[str],
    *,
    allow_partial_validation_coverage: bool = False,
) -> None:
    """Validate custody before fitting, including caller-supplied fold manifests."""
    row_ids = tuple(outer_train_row_ids)
    allowed = set(row_ids)
    if len(allowed) != len(row_ids):
        raise SplitCustodyViolationError("Development row IDs must be unique")
    if not folds:
        raise SplitCustodyViolationError("At least one development fold is required")
    seen_fold_ids: set[str] = set()
    seen_fold_indices: set[int] = set()
    validation_counts: collections.Counter[str] = collections.Counter()
    for fold in folds:
        if fold.fold_id in seen_fold_ids or fold.fold_idx in seen_fold_indices:
            raise SplitCustodyViolationError("Development fold identities must be unique")
        seen_fold_ids.add(fold.fold_id)
        seen_fold_indices.add(fold.fold_idx)
        train_ids = set(fold.fold_train_row_ids)
        val_ids = set(fold.fold_val_row_ids)
        if not train_ids or not val_ids:
            raise SplitCustodyViolationError("Fold train and validation partitions must be nonempty")
        if len(train_ids) != len(fold.fold_train_row_ids) or len(val_ids) != len(fold.fold_val_row_ids):
            raise SplitCustodyViolationError("Fold partitions contain duplicate row IDs")
        if not train_ids.issubset(allowed) or not val_ids.issubset(allowed):
            raise SplitCustodyViolationError("Fold contains rows outside the development partition")
        if train_ids & val_ids:
            raise SplitCustodyViolationError("Fold train and validation partitions overlap")
        validation_counts.update(fold.fold_val_row_ids)
    if not allow_partial_validation_coverage:
        if set(validation_counts) != allowed or any(count != 1 for count in validation_counts.values()):
            raise SplitCustodyViolationError("Development validation folds must cover each row exactly once")
    else:
        if not set(validation_counts).issubset(allowed) or any(count != 1 for count in validation_counts.values()):
            raise SplitCustodyViolationError("Development validation folds must not contain duplicates and must be within development partition")


def generate_development_folds(
    outer_train_row_ids: Sequence[str],
    *,
    num_folds: int = 3,
    seed: int = 42,
    task_type: TaskType = TaskType.BINARY,
    targets: Sequence[Any] | None = None,
    groups: Sequence[Any] | None = None,
    split_policy: str = "IID",
    temporal_order: Sequence[Any] | None = None,
    temporal_embargo: float | int | None = None,
) -> tuple[DevelopmentOOFFold, ...]:
    """Deterministically partitions outer_train row IDs into K disjoint development folds.

    Supports IID (Stratified/Standard KFold), GROUPED (GroupKFold), and TEMPORAL (TimeSeriesSplit).
    Fails closed on combined metadata, missing class coverage, temporal boundary ties, or silent IID fallbacks.
    """
    row_ids = tuple(str(r) for r in outer_train_row_ids)
    n_rows = len(row_ids)
    if len(set(row_ids)) != n_rows:
        raise SplitCustodyViolationError("Development row IDs must be unique")
    if targets is not None and len(targets) != n_rows:
        raise ValueError("Development targets and row IDs must have equal lengths")
    if n_rows < 2:
        raise ValueError(f"At least 2 rows required for development folds, got {n_rows}")

    # 1. Reject combined ambiguous metadata
    if groups is not None and temporal_order is not None:
        raise SplitCustodyViolationError(
            "Ambiguous combined metadata: both groups and temporal_order are present. "
            "Combined grouped and temporal splitting is rejected because no qualified joint split policy exists."
        )

    # 2. Reject silent fallback to IID if metadata indicates group or temporal structure
    if split_policy in ("IID", "AUTO"):
        if groups is not None or temporal_order is not None:
            raise SplitCustodyViolationError(
                f"Dataset specifies grouping or temporal metadata, but split policy is {split_policy!r}. "
                "Silent fallback to IID is strictly forbidden; isolation cannot be guaranteed without explicit split policy ('GROUPED' or 'TEMPORAL')."
            )

    k = max(2, min(num_folds, n_rows))
    indices = np.arange(n_rows)
    order_indices = indices

    if split_policy in ("GROUPED", "GroupKFold"):
        if groups is None:
            raise SplitCustodyViolationError("Grouped split policy requested but no groups provided")
        if len(groups) != n_rows:
            raise SplitCustodyViolationError(f"Groups length ({len(groups)}) must match row count ({n_rows})")
        if any(g is None for g in groups):
            raise SplitCustodyViolationError("Group metadata contains null/None entries; all rows must belong to a defined group")
        unique_groups = sorted(set(groups))
        if len(unique_groups) < k:
            raise SplitCustodyViolationError(
                f"Cannot form {k} grouped folds: only {len(unique_groups)} unique groups available (minimum {k} required)"
            )
        from sklearn.model_selection import GroupKFold
        splitter = GroupKFold(n_splits=k)
        splits = list(splitter.split(indices, targets, groups=groups))

        # Check grouped custody and representative class coverage
        all_targets = set(targets) if targets is not None else set()
        for fold_idx, (train_idx, val_idx) in enumerate(splits):
            train_g = {groups[i] for i in train_idx}
            val_g = {groups[i] for i in val_idx}
            if not train_g.isdisjoint(val_g):
                raise SplitCustodyViolationError(
                    f"Fold {fold_idx} grouped custody violated: train and validation share groups {train_g.intersection(val_g)}"
                )
            if targets is not None and task_type in (TaskType.BINARY, TaskType.MULTICLASS):
                train_classes = {targets[i] for i in train_idx}
                if train_classes != all_targets:
                    missing_cls = all_targets - train_classes
                    raise SplitCustodyViolationError(
                        f"Fold {fold_idx} grouped partition lacks representative class coverage: "
                        f"missing class(es) {missing_cls} in training fold."
                    )
                val_classes = {targets[i] for i in val_idx}
                if not val_classes:
                    raise SplitCustodyViolationError(
                        f"Fold {fold_idx} validation partition has no targets."
                    )

    elif split_policy in ("TEMPORAL", "TimeSeriesSplit"):
        if temporal_order is None:
            raise SplitCustodyViolationError("Temporal split policy requested but no temporal_order provided")
        if len(temporal_order) != n_rows:
            raise SplitCustodyViolationError(f"Temporal order length ({len(temporal_order)}) must match row count ({n_rows})")
        if any(t is None for t in temporal_order):
            raise SplitCustodyViolationError("Temporal order metadata contains null/None timestamps")
        order_indices = np.argsort(temporal_order)
        from sklearn.model_selection import TimeSeriesSplit
        splitter = TimeSeriesSplit(n_splits=k)
        splits = list(splitter.split(order_indices))

        # Check temporal custody: validation timestamps must strictly follow train timestamps
        for fold_idx, (train_idx, val_idx) in enumerate(splits):
            train_times = [temporal_order[order_indices[i]] for i in train_idx]
            val_times = [temporal_order[order_indices[i]] for i in val_idx]
            max_train = max(train_times)
            min_val = min(val_times)
            if max_train >= min_val:
                if max_train == min_val:
                    raise SplitCustodyViolationError(
                        f"Fold {fold_idx} temporal tie violation: identical timestamp ({max_train}) "
                        "spans both training and validation partitions without an embargo."
                    )
                else:
                    raise SplitCustodyViolationError(
                        f"Fold {fold_idx} temporal custody violated: train timestamp {max_train} exceeds validation timestamp {min_val}"
                    )
            if temporal_embargo is not None and temporal_embargo > 0:
                gap = min_val - max_train
                if gap < temporal_embargo:
                    raise SplitCustodyViolationError(
                        f"Fold {fold_idx} temporal embargo violated: gap ({gap}) is less than required embargo ({temporal_embargo})"
                    )
    elif split_policy == "IID":
        from sklearn.model_selection import KFold, StratifiedKFold
        if task_type in {TaskType.BINARY, TaskType.MULTICLASS} and targets is not None:
            unique_targets, counts = np.unique(targets, return_counts=True)
            if len(unique_targets) >= 2 and min(counts) >= k:
                splitter = StratifiedKFold(n_splits=k, shuffle=True, random_state=seed)
            else:
                splitter = KFold(n_splits=k, shuffle=True, random_state=seed)
        else:
            splitter = KFold(n_splits=k, shuffle=True, random_state=seed)
        splits = list(splitter.split(indices, targets if isinstance(splitter, StratifiedKFold) else None))
    else:
        raise ValueError(f"Unsupported split policy: {split_policy}")

    folds: list[DevelopmentOOFFold] = []
    seen_val_ids: set[str] = set()
    is_temporal = (split_policy in ("TEMPORAL", "TimeSeriesSplit"))

    for fold_idx, (train_idx, val_idx) in enumerate(splits):
        if is_temporal:
            fold_train_ids = tuple(row_ids[order_indices[i]] for i in train_idx)
            fold_val_ids = tuple(row_ids[order_indices[i]] for i in val_idx)
        else:
            fold_train_ids = tuple(row_ids[i] for i in train_idx)
            fold_val_ids = tuple(row_ids[i] for i in val_idx)

        # Invariant: fold train and fold val are disjoint
        s_train = set(fold_train_ids)
        s_val = set(fold_val_ids)
        if not s_train.isdisjoint(s_val):
            raise SplitCustodyViolationError(f"Fold {fold_idx} train and validation partitions overlap")
        if not seen_val_ids.isdisjoint(s_val):
            raise SplitCustodyViolationError(f"Fold {fold_idx} validation rows overlap with previous folds")

        seen_val_ids.update(s_val)

        fold_id = f"dev_fold_{fold_idx}"
        digest_input = {
            "fold_idx": fold_idx,
            "fold_id": fold_id,
            "train_row_ids": list(fold_train_ids),
            "val_row_ids": list(fold_val_ids),
            "seed": seed,
            "split_policy": split_policy,
        }
        f_digest = canonical_digest(digest_input)

        folds.append(
            DevelopmentOOFFold(
                fold_idx=fold_idx,
                fold_id=fold_id,
                fold_train_row_ids=fold_train_ids,
                fold_val_row_ids=fold_val_ids,
                fold_digest=f_digest,
                is_partial_temporal_coverage=is_temporal,
            )
        )

    # Invariant: all rows are covered exactly once across validation folds for non-temporal splits
    if not is_temporal:
        if seen_val_ids != set(row_ids):
            raise SplitCustodyViolationError("Union of fold validation partitions does not equal outer_train rows")

    return tuple(folds)

    return tuple(folds)


def compute_metric_score(
    task_type: TaskType,
    metric_name: str,
    y_true: Sequence[Any],
    predictions: Sequence[Any] | np.ndarray,
    *,
    class_order: Sequence[str] | None = None,
) -> float:
    """Computes fold or out-of-fold metric deterministically."""
    validate_task_metric(task_type.value, metric_name)
    preds_arr = np.asarray(predictions)
    n = len(y_true)
    if n == 0 or len(preds_arr) != n:
        raise ValueError(f"Row count mismatch or empty: y_true={n}, preds={len(preds_arr)}")

    if not np.all(np.isfinite(preds_arr)):
        raise ValueError("Metric predictions must be finite")

    if task_type in (TaskType.BINARY, TaskType.MULTICLASS):
        labels = tuple(str(c) for c in class_order) if class_order is not None else tuple(sorted({str(y) for y in y_true}))
        if len(set(labels)) != len(labels):
            raise ValueError("class_order contains duplicate labels")
        if len(labels) < 2 or (task_type is TaskType.BINARY and len(labels) != 2):
            raise ValueError("Classification metric requires a complete class order")
        label_index = {label: i for i, label in enumerate(labels)}
        try:
            encoded_targets = [label_index[str(y)] for y in y_true]
        except KeyError as exc:
            raise ValueError(f"Target {exc} is absent from class_order") from exc
        if preds_arr.ndim == 2 and preds_arr.shape[1] != len(labels):
            raise ValueError("Probability columns do not match class_order")
        if preds_arr.ndim not in (1, 2):
            raise ValueError("Classification predictions must be a vector or matrix")

    if task_type in (TaskType.BINARY, TaskType.MULTICLASS):
        if len(labels) < 2 or (task_type is TaskType.BINARY and len(labels) != 2):
            raise ValueError("Classification metric requires a complete class order")
        if preds_arr.ndim not in (1, 2):
            raise ValueError("Classification predictions must be a vector or matrix")
        if preds_arr.ndim == 2 or metric_name in ("log_loss", "roc_auc"):
            if not np.all(np.isfinite(preds_arr)) or np.any(preds_arr < 0) or np.any(preds_arr > 1):
                raise ValueError("Probability predictions must be finite and within [0, 1]")
            if preds_arr.ndim == 2:
                if preds_arr.shape[1] != len(labels) or not np.allclose(preds_arr.sum(axis=1), 1.0, rtol=0.0, atol=1e-8):
                    raise ValueError("Probability columns must match class order and rows must sum to one")
            elif task_type is TaskType.MULTICLASS:
                raise ValueError("Multiclass probabilities must be a matrix")

    if task_type is TaskType.REGRESSION:
        if preds_arr.ndim not in (1, 2) or (preds_arr.ndim == 2 and preds_arr.shape[1] != 1):
            raise ValueError("Regression predictions must contain exactly one scalar per row")
        if not np.all(np.isfinite(preds_arr)):
            raise ValueError("Regression predictions must be finite")

    from sklearn.metrics import (
        accuracy_score,
        balanced_accuracy_score,
        log_loss,
        mean_absolute_error,
        roc_auc_score,
        root_mean_squared_error,
    )

    if metric_name == "roc_auc":
        if task_type is not TaskType.BINARY:
            raise ValueError("roc_auc is only supported for binary classification")
        scores = preds_arr[:, 1] if preds_arr.ndim == 2 else preds_arr
        score = float(roc_auc_score(encoded_targets, scores))

    elif metric_name == "log_loss":
        if task_type not in (TaskType.BINARY, TaskType.MULTICLASS):
            raise ValueError(f"log_loss unsupported for {task_type}")
        eps = 1e-15
        if task_type is TaskType.BINARY and preds_arr.ndim == 1:
            p1 = np.clip(preds_arr, eps, 1.0 - eps)
            probs = np.column_stack([1.0 - p1, p1])
        else:
            if preds_arr.ndim != 2:
                raise ValueError("Multiclass probabilities must be a matrix")
            probs = np.clip(preds_arr, eps, 1.0 - eps)
            probs = probs / probs.sum(axis=1, keepdims=True)
        # sklearn sorts string labels; integer column indices preserve the
        # declared order, including reversed binary and nonzero numeric labels.
        score = float(log_loss(encoded_targets, probs, labels=list(range(len(labels)))))

    elif metric_name == "balanced_accuracy":
        if task_type not in (TaskType.BINARY, TaskType.MULTICLASS):
            raise ValueError(f"balanced_accuracy unsupported for {task_type}")
        if preds_arr.ndim == 2:
            pred_classes = np.argmax(preds_arr, axis=1)
        else:
            pred_classes = np.array([1 if p >= 0.5 else 0 for p in preds_arr])
        score = float(balanced_accuracy_score(encoded_targets, pred_classes))

    elif metric_name == "accuracy":
        if task_type not in (TaskType.BINARY, TaskType.MULTICLASS):
            raise ValueError(f"accuracy unsupported for {task_type}")
        if preds_arr.ndim == 2:
            pred_classes = np.argmax(preds_arr, axis=1)
        else:
            pred_classes = np.array([1 if p >= 0.5 else 0 for p in preds_arr])
        score = float(accuracy_score(encoded_targets, pred_classes))

    elif metric_name == "rmse":
        preds_1d = preds_arr[:, 0] if preds_arr.ndim == 2 else preds_arr
        score = float(root_mean_squared_error([float(v) for v in y_true], preds_1d))

    elif metric_name == "mae":
        if task_type is not TaskType.REGRESSION:
            raise ValueError(f"mae unsupported for {task_type}")
        preds_1d = preds_arr[:, 0] if preds_arr.ndim == 2 else preds_arr
        score = float(mean_absolute_error([float(v) for v in y_true], preds_1d))
    else:
        raise ValueError(f"Unsupported metric: {metric_name} for task {task_type}")

    if not math.isfinite(score):
        raise ValueError("Metric score must be finite")
    return score


@dataclass(frozen=True, slots=True)
class FoldEvaluationEvidence:
    candidate_id: str
    program_digest: str
    probe_id: str
    fold_idx: int
    fold_id: str
    pipeline_digest: str
    metric_name: str
    fold_metric: float
    row_ids: tuple[str, ...]
    predictions: tuple[Any, ...]
    true_targets: tuple[Any, ...]
    transformed_bytes: int
    feature_width: int
    is_sparse: bool
    fit_duration_sec: float
    transform_duration_sec: float
    probe_fit_duration_sec: float
    predict_duration_sec: float
    status: str
    failure_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "program_digest": self.program_digest,
            "probe_id": self.probe_id,
            "fold_idx": self.fold_idx,
            "fold_id": self.fold_id,
            "pipeline_digest": self.pipeline_digest,
            "metric_name": self.metric_name,
            "fold_metric": self.fold_metric,
            "row_ids": list(self.row_ids),
            "transformed_bytes": self.transformed_bytes,
            "feature_width": self.feature_width,
            "is_sparse": self.is_sparse,
            "status": self.status,
            "failure_reason": self.failure_reason,
        }


@dataclass(frozen=True, slots=True)
class OutOfFoldPredictionArtifact:
    candidate_id: str
    program_digest: str
    probe_id: str
    task_type: str
    metric_name: str
    aggregate_metric: float
    row_ids: tuple[str, ...]
    predictions: tuple[Any, ...]
    true_targets: tuple[Any, ...]
    schema_version: str = OOF_ARTIFACT_SCHEMA_VERSION
    class_order: tuple[str, ...] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "program_digest": self.program_digest,
            "probe_id": self.probe_id,
            "task_type": self.task_type,
            "metric_name": self.metric_name,
            "aggregate_metric": self.aggregate_metric,
            "row_ids": list(self.row_ids),
            "predictions": [p.tolist() if isinstance(p, np.ndarray) else p for p in self.predictions],
            "true_targets": list(self.true_targets),
            "class_order": list(self.class_order) if self.class_order is not None else None,
            "schema_version": self.schema_version,
        }

    @property
    def digest(self) -> str:
        # Excludes timestamps for determinism
        return canonical_digest(self.to_dict())


@dataclass(frozen=True, slots=True)
class CandidateProbeAggregateEvidence:
    candidate_id: str
    program_digest: str
    probe_id: str
    probe_family: str
    metric_name: str
    metric_direction: MetricDirection
    aggregate_metric: float | None
    fold_metrics: tuple[float, ...]
    fold_metrics_mean: float | None
    fold_metrics_std: float | None
    valid_oof_row_count: int
    mean_feature_width: int
    max_memory_bytes: int
    total_execution_sec: float
    status: str
    failure_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "program_digest": self.program_digest,
            "probe_id": self.probe_id,
            "probe_family": self.probe_family,
            "metric_name": self.metric_name,
            "metric_direction": self.metric_direction.value,
            "aggregate_metric": self.aggregate_metric,
            "fold_metrics": list(self.fold_metrics),
            "fold_metrics_mean": self.fold_metrics_mean,
            "fold_metrics_std": self.fold_metrics_std,
            "valid_oof_row_count": self.valid_oof_row_count,
            "mean_feature_width": self.mean_feature_width,
            "max_memory_bytes": self.max_memory_bytes,
            "status": self.status,
            "failure_reason": self.failure_reason,
        }

    @property
    def scientific_digest(self) -> str:
        # Excludes wall-clock total_execution_sec
        d = {
            "candidate_id": self.candidate_id,
            "program_digest": self.program_digest,
            "probe_id": self.probe_id,
            "probe_family": self.probe_family,
            "metric_name": self.metric_name,
            "metric_direction": self.metric_direction.value,
            "aggregate_metric": self.aggregate_metric,
            "fold_metrics": list(self.fold_metrics),
            "fold_metrics_mean": self.fold_metrics_mean,
            "fold_metrics_std": self.fold_metrics_std,
            "valid_oof_row_count": self.valid_oof_row_count,
            "mean_feature_width": self.mean_feature_width,
            "max_memory_bytes": self.max_memory_bytes,
            "status": self.status,
            "failure_reason": self.failure_reason,
        }
        return canonical_digest(d)


@dataclass(frozen=True, slots=True)
class SurvivorRecipeDescriptor:
    candidate_id: str
    program_digest: str
    program: PreprocessingProgram
    champion_for_probe_families: tuple[str, ...]
    best_probe_id: str
    best_metric_value: float | None
    selection_reason: str
    empirical_evaluation_status: str = "PLANNED_STRUCTURAL_ONLY"

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "program_digest": self.program_digest,
            "program": self.program.to_dict(),
            "champion_for_probe_families": list(self.champion_for_probe_families),
            "best_probe_id": self.best_probe_id,
            "best_metric_value": self.best_metric_value,
            "selection_reason": self.selection_reason,
            "empirical_evaluation_status": self.empirical_evaluation_status,
        }


@dataclass(frozen=True, slots=True)
class PreprocessingExperimentRecord:
    record_id: str
    experiment_id: str
    profile_digest: str
    task_type: str
    split_digest: str
    fold_id: str
    candidate_id: str
    program_digest: str
    probe_id: str
    probe_config_digest: str
    seed: int
    compiler_status: str
    pipeline_digest: str | None
    metric_name: str
    fold_metric: float | None
    status: str
    failure_reason: str | None
    execution_stats: dict[str, Any]
    timestamp_iso: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "experiment_id": self.experiment_id,
            "profile_digest": self.profile_digest,
            "task_type": self.task_type,
            "split_digest": self.split_digest,
            "fold_id": self.fold_id,
            "candidate_id": self.candidate_id,
            "program_digest": self.program_digest,
            "probe_id": self.probe_id,
            "probe_config_digest": self.probe_config_digest,
            "seed": self.seed,
            "compiler_status": self.compiler_status,
            "pipeline_digest": self.pipeline_digest,
            "metric_name": self.metric_name,
            "fold_metric": self.fold_metric,
            "status": self.status,
            "failure_reason": self.failure_reason,
            "execution_stats": self.execution_stats,
            "timestamp_iso": self.timestamp_iso,
        }

    @property
    def scientific_digest(self) -> str:
        # STRICT REQUIREMENT: Wall-clock timestamps and execution durations must NOT participate in scientific digests
        deterministic_dict = {
            "record_id": self.record_id,
            "experiment_id": self.experiment_id,
            "profile_digest": self.profile_digest,
            "task_type": self.task_type,
            "split_digest": self.split_digest,
            "fold_id": self.fold_id,
            "candidate_id": self.candidate_id,
            "program_digest": self.program_digest,
            "probe_id": self.probe_id,
            "probe_config_digest": self.probe_config_digest,
            "seed": self.seed,
            "compiler_status": self.compiler_status,
            "pipeline_digest": self.pipeline_digest,
            "metric_name": self.metric_name,
            "fold_metric": self.fold_metric,
            "status": self.status,
            "failure_reason": self.failure_reason,
            "feature_width": self.execution_stats.get("feature_width"),
            "transformed_bytes": self.execution_stats.get("transformed_bytes"),
            "is_sparse": self.execution_stats.get("is_sparse"),
        }
        return canonical_digest(deterministic_dict)


@dataclass(frozen=True, slots=True)
class PreprocessingExperimentLedger:
    ledger_id: str
    records: tuple[PreprocessingExperimentRecord, ...]
    schema_version: str = LEDGER_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "ledger_id": self.ledger_id,
            "records": [r.to_dict() for r in self.records],
            "schema_version": self.schema_version,
        }

    @property
    def digest(self) -> str:
        # Based only on scientific digests
        return canonical_digest([r.scientific_digest for r in self.records])


@dataclass(frozen=True, slots=True)
class PreprocessingSearchResult:
    census: PreprocessingCandidateCensus
    fold_evidences: tuple[FoldEvaluationEvidence, ...]
    aggregate_evidences: tuple[CandidateProbeAggregateEvidence, ...]
    survivors: tuple[SurvivorRecipeDescriptor, ...]
    oof_prediction_artifacts: tuple[OutOfFoldPredictionArtifact, ...]
    ledger: PreprocessingExperimentLedger
    provenance: dict[str, Any]
    schema_version: str = SEARCH_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "census": self.census.to_dict(),
            "fold_evidences": [f.to_dict() for f in self.fold_evidences],
            "aggregate_evidences": [a.to_dict() for a in self.aggregate_evidences],
            "survivors": [s.to_dict() for s in self.survivors],
            "oof_prediction_artifacts": [o.to_dict() for o in self.oof_prediction_artifacts],
            "ledger": self.ledger.to_dict(),
            "provenance": self.provenance,
            "schema_version": self.schema_version,
        }

    @property
    def scientific_digest(self) -> str:
        summary = {
            "census_digest": self.census.digest,
            "aggregate_digests": [a.scientific_digest for a in self.aggregate_evidences],
            "survivor_digests": [s.program_digest for s in self.survivors],
            "oof_digests": [o.digest for o in self.oof_prediction_artifacts],
            "ledger_digest": self.ledger.digest,
        }
        return canonical_digest(summary)


class PreprocessingSearchEngine:
    """Deterministic empirical preprocessing search engine for Vixana V6."""

    def __init__(
        self,
        planner: PreprocessingCandidatePlanner | None = None,
        probes: Sequence[ProbeModelDescriptor] | None = None,
    ) -> None:
        self._planner = planner or PreprocessingCandidatePlanner()
        self._probes = tuple(probes or PROBE_MODELS)

    def search(
        self,
        profile: DatasetProcessingProfile,
        outer_train_data: Mapping[str, Sequence[Any]],
        outer_train_row_ids: Sequence[str],
        outer_train_targets: Sequence[Any],
        *,
        task_type: TaskType = TaskType.BINARY,
        metric_name: str = "roc_auc",
        metric_direction: MetricDirection = MetricDirection.MAXIMIZE,
        num_folds: int = 3,
        seed: int = 42,
        resource_policy: Any | None = None,
        max_survivors: int = 3,
        tolerance: float = 0.05,
        census_override: PreprocessingCandidateCensus | None = None,
        folds_override: Sequence[DevelopmentOOFFold] | None = None,
        class_order: Sequence[str] | None = None,
        pipeline_cache_max_bytes: int = 64 * 1024 * 1024,
        # Strictly enforce that outer_eval cannot be passed here
        outer_eval_row_ids: Sequence[str] | None = None,
        outer_eval_targets: Sequence[Any] | None = None,
    ) -> PreprocessingSearchResult:
        """Executes fold-local OOF preprocessing search on the development partition only."""
        validate_task_metric(task_type.value, metric_name, metric_direction.value)
        if isinstance(pipeline_cache_max_bytes, bool) or not isinstance(pipeline_cache_max_bytes, int) or pipeline_cache_max_bytes < 0:
            raise ValueError("pipeline_cache_max_bytes must be a non-negative integer")

        # Split custody enforcement
        if outer_eval_row_ids is not None or outer_eval_targets is not None:
            raise SplitCustodyViolationError(
                "outer_eval data is strictly forbidden from participating in preprocessing search"
            )

        outer_train_row_ids = tuple(str(r) for r in outer_train_row_ids)
        n_rows = len(outer_train_row_ids)
        if len(outer_train_targets) != n_rows or any(len(values) != n_rows for values in outer_train_data.values()):
            raise ValueError("Development features, targets, and row IDs must have equal lengths")

        if task_type in (TaskType.BINARY, TaskType.MULTICLASS):
            class_order = tuple(str(c) for c in class_order) if class_order is not None else tuple(sorted({str(y) for y in outer_train_targets}))
            if len(class_order) != len(set(class_order)):
                raise ValueError("class_order contains duplicate labels")
            if len(class_order) < 2 or (task_type is TaskType.BINARY and len(class_order) != 2):
                raise ValueError("Classification search requires a complete class order")
            if not {str(y) for y in outer_train_targets}.issubset(set(class_order)):
                raise ValueError("Development targets are absent from class_order")

        # 1. Candidate Planning & Census
        census: PreprocessingCandidateCensus
        if census_override is not None:
            census = census_override
        else:
            census = self._planner.plan(
                profile,
                task_type=task_type,
                resource_policy=resource_policy,
                seed_context=seed,
            )

        # 2. Generate Development Inner Folds
        if folds_override is not None:
            folds = tuple(folds_override)
        else:
            folds = generate_development_folds(
                outer_train_row_ids,
                num_folds=num_folds,
                seed=seed,
                task_type=task_type,
                targets=outer_train_targets,
            )

        validate_development_folds(folds, outer_train_row_ids)
        row_id_to_idx = {r_id: idx for idx, r_id in enumerate(outer_train_row_ids)}
        max_allowed_bytes = _resolve_resource_limit_bytes(resource_policy)

        experiment_id = f"exp_{census.digest[:12]}_{seed}"
        fold_evidences: list[FoldEvaluationEvidence] = []
        ledger_records: list[PreprocessingExperimentRecord] = []
        aggregates: list[CandidateProbeAggregateEvidence] = []
        oof_artifacts: list[OutOfFoldPredictionArtifact] = []

        # 3. Evaluate each admitted candidate with each compatible probe
        admitted = census.admitted_candidates

        for cand_entry in admitted:
            prog = cand_entry.program
            if prog is None:
                continue

            # Candidate-local cache: fitted fold pipelines only, never mutable
            # probe input views. Every probe still gets fresh transformations.
            # Charge the conservative full candidate peak estimate per entry;
            # cache retention is capped and never crosses a search boundary.
            pipeline_cache: dict[str, Any] = {}
            cache_bytes = 0
            cache_limit = pipeline_cache_max_bytes
            if max_allowed_bytes is not None:
                cache_limit = min(cache_limit, max_allowed_bytes // 4)
            cache_entry_bytes = max(1, cand_entry.static_estimated_memory_bytes)

            for probe in self._probes:
                # Check task compatibility
                if task_type not in probe.supported_tasks:
                    continue

                # Capability-based compatibility check
                is_compatible_probe = probe.probe_id in cand_entry.compatible_probe_ids

                if not is_compatible_probe:
                    # Incompatible probe pairing recorded deterministically
                    incompat_reason = (
                        f"Probe {probe.probe_id} incompatible with candidate {cand_entry.candidate_id} "
                        f"representation ({cand_entry.representation_expectation})"
                    )
                    aggregates.append(
                        CandidateProbeAggregateEvidence(
                            candidate_id=cand_entry.candidate_id,
                            program_digest=cand_entry.canonical_digest,
                            probe_id=probe.probe_id,
                            probe_family=probe.family.value,
                            metric_name=metric_name,
                            metric_direction=metric_direction,
                            aggregate_metric=None,
                            fold_metrics=(),
                            fold_metrics_mean=None,
                            fold_metrics_std=None,
                            valid_oof_row_count=0,
                            mean_feature_width=0,
                            max_memory_bytes=0,
                            total_execution_sec=0.0,
                            status="INCOMPATIBLE_PROBE",
                            failure_reason=incompat_reason,
                        )
                    )
                    ledger_records.append(
                        PreprocessingExperimentRecord(
                            record_id=f"rec_{cand_entry.candidate_id}_{probe.probe_id}_incompat",
                            experiment_id=experiment_id,
                            profile_digest=profile.digest,
                            task_type=task_type.value,
                            split_digest=folds[0].fold_digest if folds else "",
                            fold_id="ALL_FOLDS",
                            candidate_id=cand_entry.candidate_id,
                            program_digest=cand_entry.canonical_digest,
                            probe_id=probe.probe_id,
                            probe_config_digest=probe.digest,
                            seed=seed,
                            compiler_status=cand_entry.compiler_status,
                            pipeline_digest=None,
                            metric_name=metric_name,
                            fold_metric=None,
                            status="INCOMPATIBLE_PROBE",
                            failure_reason=incompat_reason,
                            execution_stats={},
                            timestamp_iso=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        )
                    )
                    continue

                # Candidate is compatible with probe -> Execute across all inner folds
                fold_metrics: list[float] = []
                oof_row_ids: list[str] = []
                oof_preds: list[Any] = []
                oof_targets: list[Any] = []
                feature_widths: list[int] = []
                memory_bytes_list: list[int] = []
                fold_durations: list[float] = []
                evaluation_failed = False
                failure_reason: str | None = None

                for fold in folds:
                    # Slice fold train and fold val data strictly by row IDs
                    fold_train_indices = [row_id_to_idx[r] for r in fold.fold_train_row_ids]
                    fold_val_indices = [row_id_to_idx[r] for r in fold.fold_val_row_ids]

                    fold_train_feat = {
                        k: [outer_train_data[k][i] for i in fold_train_indices]
                        for k in outer_train_data
                    }
                    fold_val_feat = {
                        k: [outer_train_data[k][i] for i in fold_val_indices]
                        for k in outer_train_data
                    }
                    fold_train_y = [outer_train_targets[i] for i in fold_train_indices]
                    fold_val_y = [outer_train_targets[i] for i in fold_val_indices]

                    t0 = time.perf_counter()
                    try:
                        # Fold-local fit on fold train ONLY. Full fold identity
                        # guards against reused indices with different row sets.
                        cache_key = canonical_digest(fold.to_dict())
                        cache_hit = cache_key in pipeline_cache
                        if cache_hit:
                            pipeline = pipeline_cache[cache_key]
                            t_fit = 0.0
                        else:
                            pipeline = PreprocessingExecutor.fit(
                                prog,
                                fold_train_feat,
                                resource_policy=resource_policy,
                                seed=seed + fold.fold_idx,
                                training_partition_digest=fold.fold_digest,
                                split_identity=fold.fold_digest,
                                fold_identity=fold.fold_id,
                            )
                            t_fit = time.perf_counter() - t0
                            if cache_bytes + cache_entry_bytes <= cache_limit:
                                pipeline_cache[cache_key] = pipeline
                                cache_bytes += cache_entry_bytes

                        # Transform fold train and fold val using fold pipeline
                        t1 = time.perf_counter()
                        train_view = pipeline.transform(
                            fold_train_feat,
                            split_identity=fold.fold_digest,
                            fold_identity=fold.fold_id,
                        )
                        val_view = pipeline.transform(
                            fold_val_feat,
                            split_identity=fold.fold_digest,
                            fold_identity=fold.fold_id,
                        )
                        t_transform = time.perf_counter() - t1

                        # Validate capability compatibility at view level
                        comp_ok, comp_msg = probe.is_compatible(train_view)
                        if not comp_ok:
                            raise ValueError(comp_msg or "Probe incompatible with materialized view")

                        # Fit probe learner on transformed fold train view
                        t2 = time.perf_counter()
                        model = fit_probe_model(
                            probe,
                            task_type,
                            train_view,
                            fold_train_y,
                            seed=seed + fold.fold_idx,
                            max_allowed_bytes=max_allowed_bytes,
                        )
                        t_pfit = time.perf_counter() - t2

                        # Predict on transformed fold validation view
                        t3 = time.perf_counter()
                        preds = predict_probe_model(
                            model,
                            probe,
                            task_type,
                            val_view,
                            max_allowed_bytes=max_allowed_bytes,
                            class_order=class_order,
                        )
                        t_pred = time.perf_counter() - t3

                        # Evaluate fold metric score
                        f_score = compute_metric_score(
                            task_type,
                            metric_name,
                            fold_val_y,
                            preds,
                            class_order=class_order,
                        )

                        fold_metrics.append(f_score)
                        oof_row_ids.extend(fold.fold_val_row_ids)
                        oof_preds.extend(preds)
                        oof_targets.extend(fold_val_y)
                        feature_widths.append(train_view.feature_count)
                        memory_bytes_list.append(train_view.actual_memory_bytes or train_view.estimated_memory_bytes)
                        fold_durations.append(t_fit + t_transform + t_pfit + t_pred)

                        fold_ev = FoldEvaluationEvidence(
                            candidate_id=cand_entry.candidate_id,
                            program_digest=cand_entry.canonical_digest,
                            probe_id=probe.probe_id,
                            fold_idx=fold.fold_idx,
                            fold_id=fold.fold_id,
                            pipeline_digest=pipeline.digest,
                            metric_name=metric_name,
                            fold_metric=f_score,
                            row_ids=fold.fold_val_row_ids,
                            predictions=tuple(preds),
                            true_targets=tuple(fold_val_y),
                            transformed_bytes=train_view.actual_memory_bytes or train_view.estimated_memory_bytes,
                            feature_width=train_view.feature_count,
                            is_sparse=train_view.is_sparse,
                            fit_duration_sec=t_fit,
                            transform_duration_sec=t_transform,
                            probe_fit_duration_sec=t_pfit,
                            predict_duration_sec=t_pred,
                            status="SUCCESS",
                        )
                        fold_evidences.append(fold_ev)

                        ledger_records.append(
                            PreprocessingExperimentRecord(
                                record_id=f"rec_{cand_entry.candidate_id}_{probe.probe_id}_{fold.fold_id}",
                                experiment_id=experiment_id,
                                profile_digest=profile.digest,
                                task_type=task_type.value,
                                split_digest=fold.fold_digest,
                                fold_id=fold.fold_id,
                                candidate_id=cand_entry.candidate_id,
                                program_digest=cand_entry.canonical_digest,
                                probe_id=probe.probe_id,
                                probe_config_digest=probe.digest,
                                seed=seed + fold.fold_idx,
                                compiler_status=cand_entry.compiler_status,
                                pipeline_digest=pipeline.digest,
                                metric_name=metric_name,
                                fold_metric=f_score,
                                status="SUCCESS",
                                failure_reason=None,
                                execution_stats={
                                    "feature_width": train_view.feature_count,
                                    "transformed_bytes": train_view.actual_memory_bytes or train_view.estimated_memory_bytes,
                                    "is_sparse": train_view.is_sparse,
                                    "fit_sec": t_fit,
                                    "pipeline_cache_hit": cache_hit,
                                    "transform_sec": t_transform,
                                    "probe_fit_sec": t_pfit,
                                    "predict_sec": t_pred,
                                },
                                timestamp_iso=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            )
                        )

                    except Exception as err:
                        # Integrity errors cannot become recoverable probe failures.
                        if is_scientific_integrity_failure(err):
                            raise
                        if isinstance(err, MemoryBudgetExceededError) or "memory" in str(err).lower():
                            evaluation_failed = True
                            failure_reason = f"Runtime memory limit exceeded: {err}"
                            ledger_records.append(
                                PreprocessingExperimentRecord(
                                    record_id=f"rec_{cand_entry.candidate_id}_{probe.probe_id}_{fold.fold_id}_mem_err",
                                    experiment_id=experiment_id,
                                    profile_digest=profile.digest,
                                    task_type=task_type.value,
                                    split_digest=fold.fold_digest,
                                    fold_id=fold.fold_id,
                                    candidate_id=cand_entry.candidate_id,
                                    program_digest=cand_entry.canonical_digest,
                                    probe_id=probe.probe_id,
                                    probe_config_digest=probe.digest,
                                    seed=seed + fold.fold_idx,
                                    compiler_status=cand_entry.compiler_status,
                                    pipeline_digest=None,
                                    metric_name=metric_name,
                                    fold_metric=None,
                                    status="RUNTIME_RESOURCE_REJECTED",
                                    failure_reason=failure_reason,
                                    execution_stats={},
                                    timestamp_iso=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                )
                            )
                            break
                        else:
                            evaluation_failed = True
                            failure_reason = f"Fold execution error: {type(err).__name__}: {err}"
                            ledger_records.append(
                                PreprocessingExperimentRecord(
                                    record_id=f"rec_{cand_entry.candidate_id}_{probe.probe_id}_{fold.fold_id}_err",
                                    experiment_id=experiment_id,
                                    profile_digest=profile.digest,
                                    task_type=task_type.value,
                                    split_digest=fold.fold_digest,
                                    fold_id=fold.fold_id,
                                    candidate_id=cand_entry.candidate_id,
                                    program_digest=cand_entry.canonical_digest,
                                    probe_id=probe.probe_id,
                                    probe_config_digest=probe.digest,
                                    seed=seed + fold.fold_idx,
                                    compiler_status=cand_entry.compiler_status,
                                    pipeline_digest=None,
                                    metric_name=metric_name,
                                    fold_metric=None,
                                    status="EVALUATION_FAILED",
                                    failure_reason=failure_reason,
                                    execution_stats={},
                                    timestamp_iso=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                )
                            )
                            break

                if evaluation_failed or len(fold_metrics) < len(folds):
                    aggregates.append(
                        CandidateProbeAggregateEvidence(
                            candidate_id=cand_entry.candidate_id,
                            program_digest=cand_entry.canonical_digest,
                            probe_id=probe.probe_id,
                            probe_family=probe.family.value,
                            metric_name=metric_name,
                            metric_direction=metric_direction,
                            aggregate_metric=None,
                            fold_metrics=tuple(fold_metrics),
                            fold_metrics_mean=None,
                            fold_metrics_std=None,
                            valid_oof_row_count=len(oof_row_ids),
                            mean_feature_width=0,
                            max_memory_bytes=0,
                            total_execution_sec=sum(fold_durations),
                            status="EVALUATION_FAILED",
                            failure_reason=failure_reason or "Incomplete fold evaluations",
                        )
                    )
                    continue

                # 4. Verify Complete OOF Coverage
                if len(oof_row_ids) != len(outer_train_row_ids) or set(oof_row_ids) != set(outer_train_row_ids):
                    raise IncompleteOOFCoverageError(
                        f"Incomplete OOF coverage: expected {len(outer_train_row_ids)} unique rows, got {len(oof_row_ids)}"
                    )

                # Check duplicate predictions
                counts = collections.Counter(oof_row_ids)
                duplicates = [r for r, count in counts.items() if count > 1]
                if duplicates:
                    raise IncompleteOOFCoverageError(f"Duplicate OOF predictions detected for rows: {duplicates[:5]}")

                # 5. Compute Aggregate Out-of-Fold Metric
                agg_metric = compute_metric_score(
                    task_type,
                    metric_name,
                    oof_targets,
                    oof_preds,
                    class_order=class_order,
                )

                mean_width = int(np.mean(feature_widths))
                max_mem = max(memory_bytes_list) if memory_bytes_list else 0

                agg_ev = CandidateProbeAggregateEvidence(
                    candidate_id=cand_entry.candidate_id,
                    program_digest=cand_entry.canonical_digest,
                    probe_id=probe.probe_id,
                    probe_family=probe.family.value,
                    metric_name=metric_name,
                    metric_direction=metric_direction,
                    aggregate_metric=agg_metric,
                    fold_metrics=tuple(fold_metrics),
                    fold_metrics_mean=float(np.mean(fold_metrics)),
                    fold_metrics_std=float(np.std(fold_metrics)),
                    valid_oof_row_count=len(oof_row_ids),
                    mean_feature_width=mean_width,
                    max_memory_bytes=max_mem,
                    total_execution_sec=sum(fold_durations),
                    status="EVALUATED",
                    failure_reason=None,
                )
                aggregates.append(agg_ev)

                oof_artifact = OutOfFoldPredictionArtifact(
                    candidate_id=cand_entry.candidate_id,
                    program_digest=cand_entry.canonical_digest,
                    probe_id=probe.probe_id,
                    task_type=task_type.value,
                    metric_name=metric_name,
                    aggregate_metric=agg_metric,
                    row_ids=tuple(oof_row_ids),
                    predictions=tuple(oof_preds),
                    true_targets=tuple(oof_targets),
                    class_order=tuple(class_order) if class_order is not None else None,
                )
                oof_artifacts.append(oof_artifact)

        # 6. Survivor Selection
        survivors, updated_census = select_survivors(
            aggregates,
            census,
            max_survivors=max_survivors,
            tolerance=tolerance,
        )

        ledger = PreprocessingExperimentLedger(
            ledger_id=f"ledger_{experiment_id}",
            records=tuple(ledger_records),
        )

        provenance = {
            "experiment_id": experiment_id,
            "seed": seed,
            "num_folds": num_folds,
            "task_type": task_type.value,
            "metric_name": metric_name,
            "metric_direction": metric_direction.value,
            "outer_train_row_count": len(outer_train_row_ids),
            "survivor_count": len(survivors),
            "planner_version": census.planner_version,
            "search_version": SEARCH_SCHEMA_VERSION,
        }

        return PreprocessingSearchResult(
            census=updated_census,
            fold_evidences=tuple(fold_evidences),
            aggregate_evidences=tuple(aggregates),
            survivors=tuple(survivors),
            oof_prediction_artifacts=tuple(oof_artifacts),
            ledger=ledger,
            provenance=provenance,
        )


def select_survivors(
    aggregates: Sequence[CandidateProbeAggregateEvidence],
    census: PreprocessingCandidateCensus,
    *,
    baseline_candidate_id: str = "cand_01",
    max_survivors: int = 3,
    tolerance: float = 0.05,
) -> tuple[tuple[SurvivorRecipeDescriptor, ...], PreprocessingCandidateCensus]:
    """Deterministically selects survivor recipes based on empirical OOF evidence.

    Selection Rules:
    1. Family Champions: Candidate with the best aggregate metric for each probe family.
    2. Baseline Retention: Mandatory retention of the baseline candidate if valid.
    3. Tolerance: Candidates within tolerance (e.g. 5%) of the best family metric.
    4. Deterministic Tie-Breaking Cascade:
       - Best metric score (respecting direction)
       - Lower memory bytes
       - Lower feature width
       - Lower program complexity (operator count)
       - Lexicographical canonical program digest
    5. Bounded by max_survivors.
    """
    valid_aggs = [a for a in aggregates if a.status == "EVALUATED" and a.aggregate_metric is not None]
    candidate_map = {e.candidate_id: e for e in census.entries}

    if not valid_aggs:
        # If no evaluations succeeded, return empty survivors
        return ((), census)

    metric_dir = valid_aggs[0].metric_direction

    def is_better(val1: float, val2: float) -> bool:
        if metric_dir is MetricDirection.MAXIMIZE:
            return val1 > val2
        return val1 < val2

    # Group valid aggregates by probe family
    family_aggs: dict[str, list[CandidateProbeAggregateEvidence]] = collections.defaultdict(list)
    for a in valid_aggs:
        family_aggs[a.probe_family].append(a)

    # 1. Identify champions per probe family
    champion_cands: dict[str, list[str]] = collections.defaultdict(list)  # cand_id -> list of families
    best_per_family: dict[str, float] = {}

    for fam, aggs in family_aggs.items():
        best_agg = aggs[0]
        for a in aggs[1:]:
            if is_better(a.aggregate_metric, best_agg.aggregate_metric):  # type: ignore[arg-type]
                best_agg = a
        champion_cands[best_agg.candidate_id].append(fam)
        best_per_family[fam] = best_agg.aggregate_metric  # type: ignore[assignment]

    # 2. Candidate summary metrics
    cand_best_metric: dict[str, float] = {}
    cand_best_probe: dict[str, str] = {}
    cand_max_mem: dict[str, int] = {}
    cand_mean_width: dict[str, int] = {}

    for a in valid_aggs:
        cid = a.candidate_id
        if cid not in cand_best_metric or is_better(a.aggregate_metric, cand_best_metric[cid]):  # type: ignore[arg-type]
            cand_best_metric[cid] = a.aggregate_metric  # type: ignore[assignment]
            cand_best_probe[cid] = a.probe_id
        cand_max_mem[cid] = max(cand_max_mem.get(cid, 0), a.max_memory_bytes)
        cand_mean_width[cid] = max(cand_mean_width.get(cid, 0), a.mean_feature_width)

    # Eligible candidate IDs: Champions + Baseline + Tolerance
    eligible_cids: set[str] = set(champion_cands.keys())

    # Always retain baseline if evaluated
    if baseline_candidate_id in cand_best_metric:
        eligible_cids.add(baseline_candidate_id)

    # Within tolerance of family champion
    for fam, fam_best in best_per_family.items():
        for a in family_aggs[fam]:
            metric_val = a.aggregate_metric
            if metric_val is None:
                continue
            if metric_dir is MetricDirection.MAXIMIZE:
                diff = (fam_best - metric_val) / max(abs(fam_best), 1e-6)
            else:
                diff = (metric_val - fam_best) / max(abs(fam_best), 1e-6)
            if diff <= tolerance:
                eligible_cids.add(a.candidate_id)

    # Deterministic tie-breaking key
    def sort_key(cid: str) -> tuple[float, int, int, int, str]:
        score = cand_best_metric[cid]
        # For sorting ascending: lower is better
        # If MAXIMIZE: -score
        # If MINIMIZE: +score
        norm_score = -score if metric_dir is MetricDirection.MAXIMIZE else score
        mem = cand_max_mem.get(cid, 0)
        width = cand_mean_width.get(cid, 0)
        entry = candidate_map[cid]
        prog = entry.program
        prog_len = len(prog.invocations) if prog else 0
        digest = prog.canonical_digest if prog else cid
        return (norm_score, mem, width, prog_len, digest)

    sorted_cids = sorted(eligible_cids, key=sort_key)
    survivor_cids = sorted_cids[:max_survivors]

    # Build descriptors
    survivors: list[SurvivorRecipeDescriptor] = []
    for cid in survivor_cids:
        entry = candidate_map[cid]
        champs = tuple(champion_cands.get(cid, []))
        reason_parts: list[str] = []
        if champs:
            reason_parts.append(f"Champion for {', '.join(champs)}")
        if cid == baseline_candidate_id:
            reason_parts.append("Mandatory baseline retention")
        if not reason_parts:
            reason_parts.append(f"Within {int(tolerance * 100)}% metric tolerance of family champion")

        survivors.append(
            SurvivorRecipeDescriptor(
                candidate_id=cid,
                program_digest=entry.canonical_digest,
                program=entry.program,  # type: ignore[arg-type]
                champion_for_probe_families=champs,
                best_probe_id=cand_best_probe[cid],
                best_metric_value=cand_best_metric[cid],
                selection_reason="; ".join(reason_parts),
            )
        )

    # Update census statuses: survivors get SURVIVOR, evaluated non-survivors get DOMINATED
    updated_census = census
    survivor_set = set(survivor_cids)
    for entry in census.admitted_candidates:
        if entry.candidate_id in survivor_set:
            updated_census = updated_census.with_entry_status(
                entry.candidate_id,
                CensusEntryStatus.SURVIVOR,
            )
        else:
            updated_census = updated_census.with_entry_status(
                entry.candidate_id,
                CensusEntryStatus.DOMINATED,
                reasons=("Dominated by survivor candidates in empirical OOF evaluation",),
            )

    return (tuple(survivors), updated_census)
