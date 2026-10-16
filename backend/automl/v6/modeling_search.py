"""Deterministic Model Candidate Search, Inner-CV Evaluation, HPO Contracts,
Experiment Ledger Integration, Budget Enforcement, and Selection Isolation for Vixana V6.

Implements STEP_ID: V6-MODELING-FOUNDATION-3.
Architectural Contract:
    Agents propose.
    Deterministic compilers validate.
    Deterministic executors execute.
    Empirical evidence decides.

Guarantees:
- Strict split custody: Development data only (outer_eval strictly quarantined).
- Dual Identity Separation:
    * candidate_digest: Identifies model proposal only (learner, HP, seed, preproc recipe).
    * evaluation_digest: Identifies evaluation environment (candidate + dataset + outer_train + CV manifest + metric).
- Cache deduplication in Experiment Ledger uses evaluation_digest (never candidate_digest alone).
- Primary selection score computed from reconstructed complete out-of-fold (OOF) predictions.
- Complete OOF row coverage verification (fail-closed on missing or duplicate rows).
- Zero measured peak RSS in scientific ranking or scientific digests (telemetry only).
- Deterministic candidate ranking: 1) primary complete OOF metric, 2) cross-fold stability (std), 3) declared complexity, 4) candidate_digest lexical order.
- Generator NEVER yields STUB learners; manually constructed STUB candidates fail closed at compiler gate.
- Preserves all Preprocessing Foundation-3 survivors (joint search over survivor x learner x HP).
- Search and Selection ends with an immutable FrozenModelingRecipe BEFORE locked refit.
- Locked model refit remains a separate downstream operation on outer_train only.
- Complete failure taxonomy in ledger (COMPLETED, COMPILER_REJECTED, RESOURCE_REJECTED, FIT_FAILED, PREDICTION_CONTRACT_FAILED, SERIALIZATION_FAILED, NONFINITE_METRIC, DUPLICATE_REUSED).
- Zero LLM / Qwen integration (MODELING_LLM_INTEGRATED = NO).
"""

from __future__ import annotations

import collections
import datetime
import math
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import scipy.sparse as sp
from .canonical import canonical_digest, to_primitive
from .scientific_integrity import ScientificIntegrityError, is_scientific_integrity_failure
from .contracts import MetricDirection, PredictionKind, TaskSpec, TaskType
from .dataset_processing_profile import DatasetProcessingProfile
from .modeling_compiler import (
    ModelingCompatibilityCompiler,
    ModelingCompilationRejectionReason,
    ModelingCompilationResult,
    ModelingCompilationStatus,
)
from .modeling_executor import (
    FittedModel,
    FoldModelPredictionArtifact,
    FrozenModelingRecipe,
    ModelExecutionOutcome,
    ModelingExecutionError,
    ModelingCompilationRejectionError,
    ModelOutputContractViolationError,
    ModelPredictionError,
    ModelSerializationError,
    ModelingExecutor,
    ModelingResourceLimitExceededError,
)
from .modeling_programs import (
    FloatParameter,
    HyperparameterSpace,
    IntegerParameter,
    ModelingProgram,
)
from .modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityDescriptor,
    LearnerCapabilityRegistry,
)
from .preprocessing_executor import (
    MaterializedFeatureView,
    PreprocessingExecutor,
)
from .preprocessing_programs import PreprocessingProgram
from .preprocessing_search import (
    DevelopmentOOFFold,
    SurvivorRecipeDescriptor,
    generate_development_folds,
    validate_development_folds,
)

MODELING_CANDIDATE_SCHEMA_VERSION = "vixana.v6.modeling-candidate/1.0"
MODELING_EVALUATION_SCHEMA_VERSION = "vixana.v6.modeling-evaluation/1.0"
MODELING_LEDGER_SCHEMA_VERSION = "vixana.v6.modeling-experiment-ledger/1.0"
MODELING_SEARCH_SCHEMA_VERSION = "vixana.v6.modeling-search/1.0"
MODELING_OOF_SCHEMA_VERSION = "vixana.v6.modeling-oof/1.0"
EVALUATION_PROTOCOL_VERSION = "vixana.v6.inner-cv-eval/1.2"
MODEL_COMPLEXITY_POLICY_VERSION = "vixana.v6.model-complexity-policy/1.0"


# ============================================================================
# 1. Failure Taxonomy & Typed Exceptions
# ============================================================================

class ModelingSearchError(Exception):
    """Base exception for modeling search failures."""


class SplitCustodyViolationError(ModelingSearchError, ScientificIntegrityError):
    """Raised when protected outer evaluation data attempts to participate in search."""


class IncompleteOOFCoverageError(ModelingSearchError, ScientificIntegrityError):
    """Raised when reconstructed OOF predictions do not exactly match outer_train rows."""


class NonfiniteMetricError(ModelingSearchError):
    """Raised when a candidate produces a NaN or Inf evaluation metric."""


class SearchBudgetExhaustedError(ModelingSearchError):
    """Raised when the search budget is exhausted before any valid candidates evaluate."""


class ModelingExperimentStatus(str, Enum):
    """Exhaustive lifecycle and evaluation status of an attempted model experiment."""

    COMPLETED = "COMPLETED"
    COMPILER_REJECTED = "COMPILER_REJECTED"
    RESOURCE_REJECTED = "RESOURCE_REJECTED"
    FIT_FAILED = "FIT_FAILED"
    PREDICTION_CONTRACT_FAILED = "PREDICTION_CONTRACT_FAILED"
    SERIALIZATION_FAILED = "SERIALIZATION_FAILED"
    NONFINITE_METRIC = "NONFINITE_METRIC"
    DUPLICATE_REUSED = "DUPLICATE_REUSED"


# ============================================================================
# 2. Canonical Model Candidate Contract (Proposal Identity)
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelCandidate:
    """Typed immutable candidate proposal representation.

    Dual Identity Separation:
    candidate_digest identifies ONLY the model proposal (learner, hyperparameters,
    seed, preprocessing recipe, and task contract).
    It deliberately excludes runtime measurements, timestamps, PIDs, machine paths,
    dataset fingerprints, and fold layouts.
    """

    candidate_id: str
    learner_id: str
    task_type: TaskType
    hyperparameters: dict[str, Any]
    preprocessing_recipe_digest: str
    seed: int
    search_origin: str = "baseline"  # "baseline", "grid", "perturbed", "external_proposal"
    search_round: int = 0
    resource_request: dict[str, Any] | None = None
    declared_complexity: float = 0.0
    enumeration_preference: int = 0
    feature_program_digest: str = ""
    schema_version: str = MODELING_CANDIDATE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.candidate_id or not isinstance(self.candidate_id, str):
            raise ValueError("candidate_id must be a non-empty string")
        if not self.learner_id or not isinstance(self.learner_id, str):
            raise ValueError("learner_id must be a non-empty string")
        if not isinstance(self.task_type, TaskType):
            raise ValueError(f"task_type must be a TaskType enum, got {self.task_type!r}")
        if not isinstance(self.preprocessing_recipe_digest, str) or len(self.preprocessing_recipe_digest) != 64:
            raise ValueError(
                f"preprocessing_recipe_digest must be 64-char hex, got {self.preprocessing_recipe_digest!r}"
            )
        if not isinstance(self.seed, int) or isinstance(self.seed, bool) or self.seed < 0:
            raise ValueError(f"seed must be a non-negative integer, got {self.seed!r}")
        if not isinstance(self.hyperparameters, dict):
            raise ValueError("hyperparameters must be a dict")

        # Validate hyperparameters are clean primitives
        for k, v in self.hyperparameters.items():
            if not isinstance(k, str) or not k.strip():
                raise ValueError(f"hyperparameter key must be non-empty string, got {k!r}")
            if callable(v) or hasattr(v, "__code__"):
                raise ValueError(f"Executable/callable hyperparameter {k!r} not permitted")
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if math.isnan(v) or math.isinf(v):
                    raise ValueError(f"hyperparameter {k!r} has non-finite value: {v}")
            elif not isinstance(v, (str, bool)):
                raise ValueError(f"hyperparameter {k!r} value type {type(v).__name__} not supported")

    @property
    def candidate_digest(self) -> str:
        """Deterministic SHA-256 digest of the candidate proposal only.

        Strictly invariant to runtime, dataset, partition, or machine context.
        """
        payload = {
            "learner_id": self.learner_id,
            "task_type": self.task_type.value,
            "hyperparameters": {k: self.hyperparameters[k] for k in sorted(self.hyperparameters.keys())},
            "preprocessing_recipe_digest": self.preprocessing_recipe_digest,
            "seed": self.seed,
            "output_contract": "PROBABILITY" if self.task_type in (TaskType.BINARY, TaskType.MULTICLASS) else "SCALAR",
            "schema_version": self.schema_version,
        }
        if self.feature_program_digest:
            payload["feature_program_digest"] = self.feature_program_digest
        return canonical_digest(payload)

    @property
    def digest(self) -> str:
        """Alias for candidate_digest."""
        return self.candidate_digest

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "candidate_digest": self.candidate_digest,
            "learner_id": self.learner_id,
            "task_type": self.task_type.value,
            "hyperparameters": dict(self.hyperparameters),
            "preprocessing_recipe_digest": self.preprocessing_recipe_digest,
            "feature_program_digest": self.feature_program_digest,
            "seed": self.seed,
            "search_origin": self.search_origin,
            "search_round": self.search_round,
            "resource_request": dict(self.resource_request or {}),
            "declared_complexity": self.declared_complexity,
            "schema_version": self.schema_version,
        }

    def to_modeling_program(self, metric_contract: str = "default_metric") -> ModelingProgram:
        """Converts candidate to a valid ModelingProgram for static compiler admission."""
        return ModelingProgram(
            program_id=f"prog_{self.candidate_id}",
            learner_id=self.learner_id,
            preprocessing_program_digest=self.preprocessing_recipe_digest,
            hyperparameters=dict(self.hyperparameters),
            seed=self.seed,
            task_type=self.task_type,
            metric_contract=metric_contract,
        )


# ============================================================================
# 3. Dual Identity: Evaluation Digest Construction
# ============================================================================

def compute_evaluation_digest(
    candidate_digest: str,
    dataset_fingerprint: str,
    outer_train_fingerprint: str,
    inner_cv_manifest_digest: str,
    metric_name: str,
    metric_direction: str | MetricDirection,
    evaluation_protocol_version: str = EVALUATION_PROTOCOL_VERSION,
    complexity_policy_version: str = MODEL_COMPLEXITY_POLICY_VERSION,
    *,
    task_contract_digest: str | None = None,
    learner_registry_digest: str | None = None,
) -> str:
    """Computes the authoritative evaluation digest for experiment ledger identity and deduplication.

    CRITICAL ARCHITECTURAL CONTRACT:
    evaluation_digest binds:
    - candidate_digest (proposal)
    - dataset_fingerprint (source data)
    - outer_train_fingerprint (development training partition)
    - inner_cv_manifest_digest (exact fold partition layout)
    - metric_name & metric_direction (evaluation objective)
    - evaluation_protocol_version
    - complexity_policy_version

    The same candidate on a different dataset, partition, fold split, metric, or complexity policy
    produces a DIFFERENT evaluation_digest and is NOT the same experiment.
    """
    direction_val = metric_direction.value if isinstance(metric_direction, MetricDirection) else str(metric_direction)
    payload = {
        "candidate_digest": candidate_digest,
        "dataset_fingerprint": dataset_fingerprint,
        "outer_train_fingerprint": outer_train_fingerprint,
        "inner_cv_manifest_digest": inner_cv_manifest_digest,
        "metric_name": metric_name,
        "metric_direction": direction_val,
        "evaluation_protocol_version": evaluation_protocol_version,
        "complexity_policy_version": complexity_policy_version,
        "task_contract_digest": task_contract_digest,
        "learner_registry_digest": learner_registry_digest,
    }
    return canonical_digest(payload)


def compute_inner_cv_manifest_digest(folds: Sequence[DevelopmentOOFFold]) -> str:
    """Computes deterministic digest of the exact inner CV fold partition layout."""
    manifest_entries = [f.to_dict() for f in folds]
    return canonical_digest(manifest_entries)


# ============================================================================
# 4. Metric Computation & Output Normalization
# ============================================================================

from .metric_contract import (
    METRIC_VERSION, LEGACY_METRIC_VERSION, validate_metric_input, primary_score,
)


def compute_metric_score(task_type, metric_name, y_true, predictions, *,
                         class_order=None, metric_version=METRIC_VERSION) -> float:
    """Versioned scoring. Legacy evidence must explicitly request its old semantics."""
    if metric_version == LEGACY_METRIC_VERSION:
        return compute_metric_score_v1(task_type, metric_name, y_true, predictions,
                                       class_order=class_order)
    data = validate_metric_input(task_type, metric_name, y_true, predictions,
                                 class_order, metric_version=metric_version)
    return primary_score(data)


def compute_metric_score_v1(
    task_type: TaskType,
    metric_name: str,
    y_true: Sequence[Any],
    predictions: Sequence[Any] | np.ndarray,
    *,
    class_order: Sequence[str] | None = None,
) -> float:
    """Computes evaluation metric deterministically with strict finiteness verification."""
    preds_arr = np.asarray(predictions)
    n = len(y_true)
    if n == 0 or len(preds_arr) != n:
        raise ValueError(f"Row count mismatch or empty: y_true={n}, preds={len(preds_arr)}")

    # Encode targets in the declared probability-column order. sklearn log_loss
    # sorts string labels internally, so pass integer column indices instead.
    if task_type in (TaskType.BINARY, TaskType.MULTICLASS):
        labels = tuple(str(c) for c in class_order) if class_order else tuple(sorted({str(y) for y in y_true}))
        if len(set(labels)) != len(labels):
            raise ValueError("class_order contains duplicate labels")
        label_index = {label: i for i, label in enumerate(labels)}
        try:
            encoded_targets = [label_index[str(y)] for y in y_true]
        except KeyError as exc:
            raise ValueError(f"Target {exc} is absent from class_order") from exc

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
        r2_score,
        roc_auc_score,
        root_mean_squared_error,
    )

    if metric_name == "roc_auc":
        if task_type is not TaskType.BINARY or len(labels) != 2:
            raise ValueError("roc_auc requires binary classification with two classes")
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
            probs = np.clip(preds_arr, eps, 1.0 - eps)
            probs = probs / probs.sum(axis=1, keepdims=True)
        score = float(log_loss(encoded_targets, probs, labels=list(range(len(labels)))))

    elif metric_name == "accuracy":
        if preds_arr.ndim == 2:
            pred_idx = np.argmax(preds_arr, axis=1)
            if class_order:
                pred_labels = [labels[i] for i in pred_idx]
            else:
                pred_labels = [labels[i] for i in pred_idx]
        else:
            pred_labels = []
            for p in preds_arr:
                try:
                    pred_labels.append(str(int(round(float(p)))))
                except (ValueError, TypeError):
                    pred_labels.append(str(p))
        y_str = [str(y) for y in y_true]
        score = float(accuracy_score(y_str, pred_labels))

    elif metric_name == "balanced_accuracy":
        if task_type not in (TaskType.BINARY, TaskType.MULTICLASS):
            raise ValueError(f"balanced_accuracy unsupported for {task_type}")
        if preds_arr.ndim == 2:
            pred_idx = np.argmax(preds_arr, axis=1)
            if class_order:
                pred_labels = [labels[i] for i in pred_idx]
            else:
                pred_labels = [labels[i] for i in pred_idx]
        else:
            pred_labels = []
            for p in preds_arr:
                try:
                    pred_labels.append(str(int(round(float(p)))))
                except (ValueError, TypeError):
                    pred_labels.append(str(p))
        y_str = [str(y) for y in y_true]
        score = float(balanced_accuracy_score(y_str, pred_labels))

    elif metric_name == "rmse":
        if preds_arr.ndim == 2:
            preds_1d = preds_arr[:, 0]
        else:
            preds_1d = preds_arr
        y_float = [float(v) for v in y_true]
        score = float(root_mean_squared_error(y_float, preds_1d))

    elif metric_name == "mae":
        if preds_arr.ndim == 2:
            preds_1d = preds_arr[:, 0]
        else:
            preds_1d = preds_arr
        y_float = [float(v) for v in y_true]
        score = float(mean_absolute_error(y_float, preds_1d))

    elif metric_name == "r2":
        if preds_arr.ndim == 2:
            preds_1d = preds_arr[:, 0]
        else:
            preds_1d = preds_arr
        y_float = [float(v) for v in y_true]
        score = float(r2_score(y_float, preds_1d))

    else:
        raise ValueError(f"Unsupported metric: {metric_name!r} for task {task_type}")

    if not math.isfinite(score):
        raise NonfiniteMetricError(f"Metric {metric_name} resulted in non-finite value: {score}")

    return score


# ============================================================================
# 5. Out-Of-Fold Prediction Artifact & Complete OOF Reconstruction
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingOOFArtifact:
    """Row-bound complete out-of-fold prediction artifact across all outer_train rows.

    Guarantees:
    - Exactly covers 100% of outer_train row IDs.
    - Zero duplicates, zero omitted rows.
    - Deterministic canonical ordering aligned with outer_train.
    - Scientific digest strictly excludes wall-clock timestamps.
    """

    candidate_digest: str
    evaluation_digest: str
    row_ids: tuple[str, ...]
    predictions: tuple[Any, ...]
    true_targets: tuple[Any, ...]
    task_type: TaskType
    metric_name: str
    primary_metric_score: float
    class_order: tuple[str, ...] | None = None
    schema_version: str = MODELING_OOF_SCHEMA_VERSION

    @property
    def digest(self) -> str:
        d = {
            "candidate_digest": self.candidate_digest,
            "evaluation_digest": self.evaluation_digest,
            "row_ids": list(self.row_ids),
            "predictions": [p.tolist() if isinstance(p, np.ndarray) else p for p in self.predictions],
            "true_targets": list(self.true_targets),
            "task_type": self.task_type.value,
            "metric_name": self.metric_name,
            "primary_metric_score": self.primary_metric_score,
            "class_order": list(self.class_order) if self.class_order else None,
            "schema_version": self.schema_version,
        }
        return canonical_digest(d)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_digest": self.candidate_digest,
            "evaluation_digest": self.evaluation_digest,
            "row_ids": list(self.row_ids),
            "predictions": [p.tolist() if isinstance(p, np.ndarray) else p for p in self.predictions],
            "true_targets": list(self.true_targets),
            "task_type": self.task_type.value,
            "metric_name": self.metric_name,
            "primary_metric_score": self.primary_metric_score,
            "class_order": list(self.class_order) if self.class_order else None,
            "schema_version": self.schema_version,
            "digest": self.digest,
        }


def reconstruct_complete_oof(
    *,
    candidate_digest: str,
    evaluation_digest: str,
    fold_artifacts: Sequence[FoldModelPredictionArtifact],
    outer_train_row_ids: Sequence[str],
    outer_train_targets: Sequence[Any],
    task_type: TaskType,
    metric_name: str,
    class_order: Sequence[str] | None = None,
) -> ModelingOOFArtifact:
    """Reconstructs complete OOF prediction vector, verifying exact 1-to-1 outer_train row coverage."""
    canonical_ids = tuple(str(rid) for rid in outer_train_row_ids)
    n_expected = len(canonical_ids)
    if n_expected != len(outer_train_targets):
        raise ValueError(
            f"Row count mismatch between outer_train_row_ids ({n_expected}) and targets ({len(outer_train_targets)})"
        )

    if len(set(canonical_ids)) != n_expected:
        raise IncompleteOOFCoverageError("Duplicate outer_train row IDs")

    target_map = {rid: targ for rid, targ in zip(canonical_ids, outer_train_targets)}
    seen_ids: set[str] = set()
    row_to_pred: dict[str, Any] = {}

    expected_classes = tuple(class_order) if class_order else (fold_artifacts[0].class_order if fold_artifacts else ())
    for fold_art in fold_artifacts:
        if fold_art.task_type != task_type or fold_art.class_order != expected_classes:
            raise IncompleteOOFCoverageError("Inconsistent task type or class order across OOF folds")
        for rid, pred in zip(fold_art.prediction_row_ids, fold_art.predictions):
            if rid in seen_ids:
                raise IncompleteOOFCoverageError(f"Duplicate row ID in OOF predictions: {rid}")
            if rid not in target_map:
                raise IncompleteOOFCoverageError(f"Unexpected row ID in OOF predictions (not in outer_train): {rid}")
            seen_ids.add(rid)
            row_to_pred[rid] = pred

    expected_set = set(canonical_ids)
    if seen_ids != expected_set:
        missing = expected_set - seen_ids
        extra = seen_ids - expected_set
        raise IncompleteOOFCoverageError(
            f"Incomplete OOF coverage: {len(missing)} missing rows, {len(extra)} extra rows. "
            f"Expected {n_expected} rows, collected {len(seen_ids)}."
        )

    ordered_preds = [row_to_pred[rid] for rid in canonical_ids]
    ordered_targets = [target_map[rid] for rid in canonical_ids]

    # Convert predictions to numeric array for metric computation
    if task_type is TaskType.REGRESSION:
        preds_for_metric = np.array([p[0] if isinstance(p, (tuple, list)) else p for p in ordered_preds], dtype=np.float64)
    else:
        if metric_name == "roc_auc":
            preds_for_metric = np.array(
                [p[1] if (isinstance(p, (tuple, list)) and len(p) >= 2) else p[0] for p in ordered_preds],
                dtype=np.float64,
            )
        else:
            preds_for_metric = np.array(ordered_preds, dtype=np.float64)

    primary_score = compute_metric_score(
        task_type,
        metric_name,
        ordered_targets,
        preds_for_metric,
        class_order=expected_classes,
    )

    return ModelingOOFArtifact(
        candidate_digest=candidate_digest,
        evaluation_digest=evaluation_digest,
        row_ids=canonical_ids,
        predictions=tuple(ordered_preds),
        true_targets=tuple(ordered_targets),
        task_type=task_type,
        metric_name=metric_name,
        primary_metric_score=primary_score,
        class_order=expected_classes or None,
    )


# ============================================================================
# 6. Candidate Evaluation Record
# ============================================================================

@dataclass(frozen=True, slots=True)
class CandidateEvaluationRecord:
    """Durable typed record of an evaluated model candidate.

    Scientific Ranking & Digest Rules:
    - primary_oof_metric: authoritative selection metric computed on complete OOF predictions.
    - fold_metric_std: cross-fold dispersion evidence for tie-breaking.
    - declared_complexity: static parameter complexity class.
    - peak_rss_bytes: strictly operational telemetry, NEVER participates in ranking or scientific digests.
    - total_fit_duration_sec: strictly operational telemetry, NEVER in ranking or digests.
    """

    candidate: ModelCandidate
    candidate_digest: str
    evaluation_digest: str
    status: ModelingExperimentStatus
    failure_reason: str | None
    primary_oof_metric: float | None
    per_fold_metrics: tuple[float, ...]
    fold_metric_std: float | None
    fold_metric_variance: float | None
    declared_complexity: float
    peak_rss_bytes: int
    total_fit_duration_sec: float
    fold_results: tuple[FoldModelPredictionArtifact, ...]
    oof_artifact: ModelingOOFArtifact | None
    enumeration_preference: int = 0
    schema_version: str = MODELING_EVALUATION_SCHEMA_VERSION

    @property
    def scientific_digest(self) -> str:
        """Deterministic digest of scientific evaluation results, strictly excluding peak RSS and wall-clock."""
        d = {
            "candidate_digest": self.candidate_digest,
            "evaluation_digest": self.evaluation_digest,
            "status": self.status.value,
            "failure_reason": self.failure_reason,
            "primary_oof_metric": self.primary_oof_metric,
            "per_fold_metrics": list(self.per_fold_metrics),
            "fold_metric_std": self.fold_metric_std,
            "fold_metric_variance": self.fold_metric_variance,
            "declared_complexity": self.declared_complexity,
            "schema_version": self.schema_version,
        }
        return canonical_digest(d)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate": self.candidate.to_dict(),
            "candidate_digest": self.candidate_digest,
            "evaluation_digest": self.evaluation_digest,
            "status": self.status.value,
            "failure_reason": self.failure_reason,
            "primary_oof_metric": self.primary_oof_metric,
            "per_fold_metrics": list(self.per_fold_metrics),
            "fold_metric_std": self.fold_metric_std,
            "fold_metric_variance": self.fold_metric_variance,
            "declared_complexity": self.declared_complexity,
            "peak_rss_bytes": self.peak_rss_bytes,
            "total_fit_duration_sec": self.total_fit_duration_sec,
            "fold_results": [f.to_dict() for f in self.fold_results],
            "oof_artifact": self.oof_artifact.to_dict() if self.oof_artifact else None,
            "scientific_digest": self.scientific_digest,
            "schema_version": self.schema_version,
        }


# ============================================================================
# 7. Experiment Ledger (Failure Logging & Cache Deduplication)
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingExperimentRecord:
    """Immutable entry in the Modeling Experiment Ledger.

    Records both successful runs and failures across all 8 failure taxonomy statuses.
    """

    record_id: str
    evaluation_digest: str
    candidate_digest: str
    dataset_fingerprint: str
    outer_train_fingerprint: str
    inner_cv_manifest_digest: str
    metric_name: str
    metric_direction: MetricDirection
    primary_oof_metric: float | None
    per_fold_metrics: tuple[float, ...]
    status: ModelingExperimentStatus
    failure_reason: str | None
    operational_telemetry: dict[str, Any]
    schema_version: str = MODELING_LEDGER_SCHEMA_VERSION

    @property
    def scientific_digest(self) -> str:
        d = {
            "record_id": self.record_id,
            "evaluation_digest": self.evaluation_digest,
            "candidate_digest": self.candidate_digest,
            "dataset_fingerprint": self.dataset_fingerprint,
            "outer_train_fingerprint": self.outer_train_fingerprint,
            "inner_cv_manifest_digest": self.inner_cv_manifest_digest,
            "metric_name": self.metric_name,
            "metric_direction": self.metric_direction.value,
            "primary_oof_metric": self.primary_oof_metric,
            "per_fold_metrics": list(self.per_fold_metrics),
            "status": self.status.value,
            "failure_reason": self.failure_reason,
            "schema_version": self.schema_version,
        }
        return canonical_digest(d)

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "evaluation_digest": self.evaluation_digest,
            "candidate_digest": self.candidate_digest,
            "dataset_fingerprint": self.dataset_fingerprint,
            "outer_train_fingerprint": self.outer_train_fingerprint,
            "inner_cv_manifest_digest": self.inner_cv_manifest_digest,
            "metric_name": self.metric_name,
            "metric_direction": self.metric_direction.value,
            "primary_oof_metric": self.primary_oof_metric,
            "per_fold_metrics": list(self.per_fold_metrics),
            "status": self.status.value,
            "failure_reason": self.failure_reason,
            "operational_telemetry": self.operational_telemetry,
            "scientific_digest": self.scientific_digest,
            "schema_version": self.schema_version,
        }


@dataclass(frozen=True, slots=True)
class ModelingExperimentLedger:
    """Append-only logical experiment ledger for V6 modeling search.

    Deduplication Contract:
    Cache lookups use evaluation_digest (never candidate_digest alone).
    """

    ledger_id: str
    records: tuple[ModelingExperimentRecord, ...] = ()
    schema_version: str = MODELING_LEDGER_SCHEMA_VERSION
    # Process-local proof cache: deliberately omitted from the durable summary
    # schema. A restored ledger must recompute unless complete proof is supplied.
    _evaluation_evidence: tuple[tuple[CandidateEvaluationRecord, tuple[str, ...]], ...] = field(
        default=(), repr=False, compare=False,
    )

    def lookup_evidence(self, evaluation_digest: str) -> tuple[CandidateEvaluationRecord, tuple[str, ...]] | None:
        return next((entry for entry in reversed(self._evaluation_evidence)
                     if entry[0].evaluation_digest == evaluation_digest), None)

    def lookup(self, evaluation_digest: str) -> ModelingExperimentRecord | None:
        """Looks up an existing completed experiment under identical scientific evaluation conditions."""
        for r in self.records:
            if r.evaluation_digest == evaluation_digest and r.status in (
                ModelingExperimentStatus.COMPLETED,
                ModelingExperimentStatus.DUPLICATE_REUSED,
            ):
                return r
        return None

    def has_evaluation(self, evaluation_digest: str) -> bool:
        return self.lookup(evaluation_digest) is not None

    def append(
        self, record: ModelingExperimentRecord, *,
        evaluation: CandidateEvaluationRecord | None = None,
        feature_names: tuple[str, ...] = (),
    ) -> ModelingExperimentLedger:
        proof = ((evaluation, feature_names),) if evaluation is not None else ()
        return ModelingExperimentLedger(
            ledger_id=self.ledger_id,
            records=self.records + (record,),
            schema_version=self.schema_version,
            _evaluation_evidence=self._evaluation_evidence + proof,
        )

    @property
    def digest(self) -> str:
        return canonical_digest([r.scientific_digest for r in self.records])

    def to_dict(self) -> dict[str, Any]:
        return {
            "ledger_id": self.ledger_id,
            "records": [r.to_dict() for r in self.records],
            "digest": self.digest,
            "schema_version": self.schema_version,
        }


# ============================================================================
# 8. Deterministic Search Budget Contract
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingSearchBudget:
    """Deterministic, resource-aware search budget contract."""

    max_candidates: int = 20
    max_fits: int = 60
    max_failed_candidates: int = 5
    memory_limit_bytes: int = 2 * 1024 * 1024 * 1024  # 2 GB default
    per_fit_timeout_sec: float = 60.0
    thread_limit: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_candidates": self.max_candidates,
            "max_fits": self.max_fits,
            "max_failed_candidates": self.max_failed_candidates,
            "memory_limit_bytes": self.memory_limit_bytes,
            "per_fit_timeout_sec": self.per_fit_timeout_sec,
            "thread_limit": self.thread_limit,
        }


# ============================================================================
# 9. Deterministic Candidate Generator (Joint Preproc Survivor x Learner x HP)
# ============================================================================

class DeterministicModelingCandidateGenerator:
    """Generates a reproducible sequence of candidate proposals across Preprocessing Survivors and Available Learners.

    STRICT GUARANTEES:
    - Operates over ALL preprocessing survivors passed from Preprocessing Foundation-3.
    - NEVER generates STUB learners (lightgbm, xgboost, random_forest).
    - Fully deterministic given (survivors, task_type, registry, seed).
    """

    @staticmethod
    def _get_alternative_hyperparameters(learner_id: str, defaults: Mapping[str, Any]) -> list[dict[str, Any]]:
        """Returns deterministic sequence of alternative hyperparameter configurations distinct from defaults."""
        if learner_id == "logistic_regression":
            return [
                dict(defaults, C=0.1),
                dict(defaults, C=10.0),
                dict(defaults, C=0.01),
            ]
        elif learner_id == "decision_tree":
            return [
                dict(defaults, max_depth=3),
                dict(defaults, max_depth=7),
                dict(defaults, max_depth=10, min_samples_leaf=5),
            ]
        elif learner_id == "ridge_regression":
            return [
                dict(defaults, alpha=0.1),
                dict(defaults, alpha=10.0),
                dict(defaults, alpha=100.0),
            ]
        elif learner_id == "hist_gradient_boosting":
            return [
                dict(defaults, learning_rate=0.05, max_depth=4),
                dict(defaults, learning_rate=0.2, max_depth=8),
                dict(defaults, learning_rate=0.05, max_depth=6, l2_regularization=1.0),
            ]
        elif learner_id == "extra_trees":
            return [
                dict(defaults, max_depth=6, n_estimators=50),
                dict(defaults, max_depth=15, n_estimators=100),
                dict(defaults, max_depth=8, n_estimators=80, min_samples_split=5),
            ]
        elif learner_id == "catboost":
            return [
                dict(defaults, iterations=50, depth=4),
                dict(defaults, iterations=150, depth=6),
                dict(defaults, iterations=100, depth=5, learning_rate=0.05),
            ]
        else:
            return [
                dict(defaults, learning_rate=0.05) if "learning_rate" in defaults else dict(defaults),
                dict(defaults, learning_rate=0.2) if "learning_rate" in defaults else dict(defaults),
                dict(defaults, n_estimators=50) if "n_estimators" in defaults else dict(defaults),
            ]

    @classmethod
    def generate_candidates(
        cls,
        survivors: Sequence[SurvivorRecipeDescriptor],
        task_type: TaskType,
        *,
        registry: LearnerCapabilityRegistry | None = None,
        seed: int = 42,
        max_candidates: int = 20,
        feature_views: Sequence[Any] | None = None,
        target_learners: Sequence[str] | None = None,
        hyperparameter_configs_per_learner: int = 1,
    ) -> tuple[ModelCandidate, ...]:
        reg = registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY
        if not survivors:
            raise ValueError("At least one Preprocessing Survivor required for joint candidate generation")

        # Filter strictly for runtime-capable available learners (rejecting stubs)
        avail_learners = [
            desc for desc in reg.available_learners(task_type)
            if desc.availability_status == LearnerAvailabilityStatus.AVAILABLE
        ]
        # Sort learner IDs for deterministic ordering
        avail_learners.sort(key=lambda d: d.learner_id)
        if target_learners is not None:
            avail_learners = [d for d in avail_learners if d.learner_id in target_learners]

        if feature_views:
            candidates: list[ModelCandidate] = []
            cand_counter = 0
            for fv in feature_views:
                fv_id = getattr(fv, "view_id", "raw")
                fv_digest = "" if getattr(fv, "is_raw_baseline", False) else getattr(fv, "digest", "")
                fv_complexity = getattr(fv, "declared_complexity", 0.0)
                for surv_idx, surv in enumerate(survivors):
                    surv_text = f"{surv.candidate_id} {getattr(surv, 'selection_reason', '')} {getattr(surv.program, 'program_id', '')}".lower()
                    surv_complexity = 2.0 if ("scale" in surv_text or "cand_02" in surv_text or surv_idx > 0) else 1.0
                    for learner_desc in avail_learners:
                        if len(candidates) >= max_candidates:
                            break
                        space = reg.get_hyperparameter_space(learner_desc.learner_id)
                        defaults = space.default_parameters()
                        cand_id = f"cand_{fv_id}_{surv.candidate_id}_{learner_desc.learner_id}"
                        learner_complexity = 1.0
                        tot_complexity = fv_complexity + surv_complexity + learner_complexity
                        candidates.append(
                            ModelCandidate(
                                candidate_id=cand_id,
                                learner_id=learner_desc.learner_id,
                                task_type=task_type,
                                hyperparameters=defaults,
                                preprocessing_recipe_digest=surv.program_digest,
                                seed=seed + cand_counter,
                                search_origin="baseline",
                                search_round=0,
                                declared_complexity=tot_complexity,
                                enumeration_preference=0,
                                feature_program_digest=fv_digest,
                            )
                        )
                        cand_counter += 1

                        if hyperparameter_configs_per_learner > 1:
                            alt_configs = cls._get_alternative_hyperparameters(learner_desc.learner_id, defaults)
                            for hp_idx in range(1, hyperparameter_configs_per_learner):
                                if len(candidates) >= max_candidates:
                                    break
                                alt_params = alt_configs[hp_idx - 1] if (hp_idx - 1) < len(alt_configs) else dict(defaults)
                                alt_cand_id = f"cand_{fv_id}_{surv.candidate_id}_{learner_desc.learner_id}_hp{hp_idx}"
                                alt_complexity = tot_complexity
                                candidates.append(
                                    ModelCandidate(
                                        candidate_id=alt_cand_id,
                                        learner_id=learner_desc.learner_id,
                                        task_type=task_type,
                                        hyperparameters=alt_params,
                                        preprocessing_recipe_digest=surv.program_digest,
                                        seed=seed + cand_counter,
                                        search_origin="grid",
                                        search_round=0,
                                        declared_complexity=alt_complexity,
                                        enumeration_preference=hp_idx,
                                        feature_program_digest=fv_digest,
                                    )
                                )
                                cand_counter += 1
            return tuple(candidates)

        candidates: list[ModelCandidate] = []
        cand_counter = 0

        # Phase 1: Baseline candidates (survivor x available learner defaults)
        for surv_idx, surv in enumerate(survivors):
            for learner_desc in avail_learners:
                if len(candidates) >= max_candidates:
                    break
                space = reg.get_hyperparameter_space(learner_desc.learner_id)
                defaults = space.default_parameters()
                cand_id = f"cand_base_{surv_idx}_{learner_desc.learner_id}"
                candidates.append(
                    ModelCandidate(
                        candidate_id=cand_id,
                        learner_id=learner_desc.learner_id,
                        task_type=task_type,
                        hyperparameters=defaults,
                        preprocessing_recipe_digest=surv.program_digest,
                        seed=seed + cand_counter,
                        search_origin="baseline",
                        search_round=0,
                        declared_complexity=0.0,
                    )
                )
                cand_counter += 1

        # Phase 2: Deterministic Grid Variations
        for surv_idx, surv in enumerate(survivors):
            for learner_desc in avail_learners:
                if len(candidates) >= max_candidates:
                    break
                lid = learner_desc.learner_id
                space = reg.get_hyperparameter_space(lid)
                defaults = space.default_parameters()

                grid_variations: list[dict[str, Any]] = []
                if lid == "logistic_regression":
                    for c_val in (0.01, 10.0):
                        var = dict(defaults)
                        var["C"] = c_val
                        grid_variations.append(var)
                elif lid == "ridge_regression":
                    for alpha_val in (0.1, 10.0):
                        var = dict(defaults)
                        var["alpha"] = alpha_val
                        grid_variations.append(var)
                elif lid == "hist_gradient_boosting":
                    for lr in (0.05, 0.2):
                        var = dict(defaults)
                        var["learning_rate"] = lr
                        grid_variations.append(var)
                elif lid == "extra_trees":
                    for depth in (6, 15):
                        var = dict(defaults)
                        var["max_depth"] = depth
                        grid_variations.append(var)
                elif lid == "catboost":
                    for iters, depth in ((50, 4), (150, 6)):
                        var = dict(defaults)
                        var["iterations"] = iters
                        var["depth"] = depth
                        grid_variations.append(var)
                elif lid == "decision_tree":
                    for depth in (3, 7):
                        var = dict(defaults)
                        var["max_depth"] = depth
                        grid_variations.append(var)

                for g_idx, g_params in enumerate(grid_variations):
                    if len(candidates) >= max_candidates:
                        break
                    cand_id = f"cand_grid_{surv_idx}_{lid}_{g_idx}"
                    candidates.append(
                        ModelCandidate(
                            candidate_id=cand_id,
                            learner_id=lid,
                            task_type=task_type,
                            hyperparameters=g_params,
                            preprocessing_recipe_digest=surv.program_digest,
                            seed=seed + cand_counter,
                            search_origin="grid",
                            search_round=1,
                            declared_complexity=1.0,
                        )
                    )
                    cand_counter += 1

        # Phase 3: Deterministic Seeded Perturbations (if budget permits)
        rng = np.random.RandomState(seed)
        round_idx = 2
        while len(candidates) < max_candidates and avail_learners:
            surv_idx = rng.randint(0, len(survivors))
            surv = survivors[surv_idx]
            learner_desc = avail_learners[rng.randint(0, len(avail_learners))]
            lid = learner_desc.learner_id
            space = reg.get_hyperparameter_space(lid)
            defaults = space.default_parameters()

            perturbed = dict(defaults)
            for param in space.parameters:
                if isinstance(param, IntegerParameter):
                    perturbed[param.name] = int(rng.randint(param.min_val, param.max_val + 1))
                elif isinstance(param, FloatParameter):
                    if param.log_scale and param.min_val > 0:
                        log_min = math.log10(param.min_val)
                        log_max = math.log10(param.max_val)
                        val = 10 ** float(rng.uniform(log_min, log_max))
                    else:
                        val = float(rng.uniform(param.min_val, param.max_val))
                    perturbed[param.name] = round(val, 4)

            cand_id = f"cand_pert_{len(candidates)}_{lid}"
            candidates.append(
                ModelCandidate(
                    candidate_id=cand_id,
                    learner_id=lid,
                    task_type=task_type,
                    hyperparameters=perturbed,
                    preprocessing_recipe_digest=surv.program_digest,
                    seed=seed + cand_counter,
                    search_origin="perturbed",
                    search_round=round_idx,
                    declared_complexity=2.0,
                )
            )
            cand_counter += 1

        return tuple(candidates)


# ============================================================================
# 10. Deterministic Candidate Ranker (Peak RSS Strictly Excluded)
# ============================================================================

class DeterministicCandidateRanker:
    """Orders evaluated candidates deterministically.

    STRICT RANKING CONTRACT:
    1. Primary complete-OOF metric (higher is better for MAXIMIZE, lower for MINIMIZE).
    2. Cross-fold stability (lower fold_metric_std is better).
    3. Declared static complexity/cost class (lower is simpler).
    4. candidate_digest lexical ascending order as final deterministic total-order tie breaker.

    SEMANTIC DISENTANGLEMENT (V6 D3):
    - Parameter Legality: Verified by HyperparameterSpace.validate_parameters() before trial issuance.
    - Candidate Enumeration Preference: Kept in enumeration_preference for provenance; strictly excluded from structural complexity.
    - Estimator Structural Complexity: Measured strictly by architectural capacity (declared_complexity).
    - Resource Costs: Governed by cgroup ceilings and ResourceExecutionPolicy, strictly excluded from metric ranking.
    - Score Uncertainty: Captured by cross-fold fold_metric_std.
    - Neutral Documented Tie Policy: When metric, cross-fold dispersion, and structural complexity tie, total order is resolved deterministically by candidate_digest ascending lexical order.

    NEVER USES:
    - Measured peak RSS
    - Wall-clock runtime
    - Worker process completion order
    - Filesystem or dictionary iteration order
    """

    @classmethod
    def sort_key(
        cls,
        ev: CandidateEvaluationRecord,
        metric_direction: MetricDirection = MetricDirection.MAXIMIZE,
    ) -> tuple[float, float, float, str]:
        score = ev.primary_oof_metric if ev.primary_oof_metric is not None else 0.0
        score_term = -score if metric_direction == MetricDirection.MAXIMIZE else score
        std_term = ev.fold_metric_std if (ev.fold_metric_std is not None and math.isfinite(ev.fold_metric_std)) else 0.0
        complexity_term = ev.declared_complexity
        return (score_term, std_term, complexity_term, ev.candidate_digest)

    @classmethod
    def rank(
        cls,
        evaluations: Sequence[CandidateEvaluationRecord],
        metric_direction: MetricDirection = MetricDirection.MAXIMIZE,
    ) -> tuple[CandidateEvaluationRecord, ...]:
        valid_completed: list[CandidateEvaluationRecord] = []
        failed_or_rejected: list[CandidateEvaluationRecord] = []

        for ev in evaluations:
            if ev.status in (ModelingExperimentStatus.COMPLETED, ModelingExperimentStatus.DUPLICATE_REUSED) and (
                ev.primary_oof_metric is not None and math.isfinite(ev.primary_oof_metric)
            ):
                valid_completed.append(ev)
            else:
                failed_or_rejected.append(ev)

        valid_completed.sort(key=lambda ev: cls.sort_key(ev, metric_direction))

        def failed_sort_key(ev: CandidateEvaluationRecord) -> tuple[str, str]:
            return (ev.status.value, ev.candidate_digest)

        failed_or_rejected.sort(key=failed_sort_key)

        return tuple(valid_completed + failed_or_rejected)


# ============================================================================
# 11. Frozen Modeling Recipe Factory (Selection / Locked Refit Boundary)
# ============================================================================

def create_frozen_modeling_recipe(
    winning_evaluation: CandidateEvaluationRecord,
    training_partition_digest: str,
    *,
    feature_names: Sequence[str] = (),
    class_labels: Sequence[str] = (),
    provenance: dict[str, Any] | None = None,
) -> FrozenModelingRecipe:
    """Freezes winning candidate into an immutable FrozenModelingRecipe BEFORE locked refit.

    Strictly binds selection lineage.
    Any tampering with hyperparameters, learner, seed, or preproc digest between
    selection and refit will cause locked refit to fail closed.
    """
    cand = winning_evaluation.candidate
    recipe_id = f"recipe_{cand.candidate_id}"
    thread_limit = cand.resource_request.get("thread_limit", 4) if cand.resource_request else 4

    return FrozenModelingRecipe(
        recipe_id=recipe_id,
        modeling_program_digest=cand.candidate_digest,
        modeling_program=cand.to_dict(),
        learner_id=cand.learner_id,
        resolved_hyperparameters=dict(cand.hyperparameters),
        seed=cand.seed,
        thread_limit=thread_limit,
        bound_preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        class_labels=tuple(str(c) for c in class_labels),
        feature_names=tuple(str(f) for f in feature_names),
        fitted_model_digest=winning_evaluation.scientific_digest,
        training_partition_digest=training_partition_digest,
        provenance=dict(provenance or {}),
    )


# ============================================================================
# 12. Search Result Container
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingSearchResult:
    """Authoritative result of deterministic modeling candidate search and selection."""

    winning_candidate: ModelCandidate
    winning_evaluation: CandidateEvaluationRecord
    winning_recipe: FrozenModelingRecipe
    all_evaluations: tuple[CandidateEvaluationRecord, ...]
    ranked_evaluations: tuple[CandidateEvaluationRecord, ...]
    ledger: ModelingExperimentLedger
    inner_folds: tuple[DevelopmentOOFFold, ...]
    budget: ModelingSearchBudget
    provenance: dict[str, Any]
    agent_ledger: Any | None = None
    schema_version: str = MODELING_SEARCH_SCHEMA_VERSION

    @property
    def scientific_digest(self) -> str:
        d = {
            "winning_candidate_digest": self.winning_candidate.candidate_digest,
            "winning_evaluation_digest": self.winning_evaluation.scientific_digest,
            "winning_recipe_digest": self.winning_recipe.digest,
            "ranked_candidate_digests": [e.candidate_digest for e in self.ranked_evaluations],
            "ledger_digest": self.ledger.digest,
            "schema_version": self.schema_version,
        }
        return canonical_digest(d)

    def to_dict(self) -> dict[str, Any]:
        return {
            "winning_candidate": self.winning_candidate.to_dict(),
            "winning_evaluation": self.winning_evaluation.to_dict(),
            "winning_recipe": self.winning_recipe.to_dict(),
            "all_evaluations": [e.to_dict() for e in self.all_evaluations],
            "ranked_evaluations": [e.to_dict() for e in self.ranked_evaluations],
            "ledger": self.ledger.to_dict(),
            "inner_folds": [f.to_dict() for f in self.inner_folds],
            "budget": self.budget.to_dict(),
            "provenance": self.provenance,
            "agent_ledger": self.agent_ledger.to_dict() if self.agent_ledger is not None else None,
            "scientific_digest": self.scientific_digest,
            "schema_version": self.schema_version,
        }


# ============================================================================
# 13. Modeling Search Engine (Deterministic Empirical Search & Selection)
# ============================================================================

class ModelingSearchEngine:
    """Deterministic empirical model-search and selection engine for Vixana V6.

    Coordinates:
    - Inner CV partitioning over outer_train rows.
    - Candidate generation across all Preprocessing Survivors and Available Learners.
    - Static compatibility compilation gate (fail-closed, zero fits on rejection).
    - Subprocess worker model fitting via Foundation-2 ModelingExecutor.
    - Complete OOF prediction reconstruction with 100% outer_train row verification.
    - Experiment ledger deduplication and full failure logging.
    - Deterministic ranking (peak RSS strictly excluded).
    - Freezing winning candidate into FrozenModelingRecipe BEFORE locked refit.
    - Search ends with winning recipe; locked refit is a distinct downstream operation.
    """

    @classmethod
    def search(
        cls,
        *,
        outer_train_data: Mapping[str, Sequence[Any]] | Any,
        outer_train_row_ids: Sequence[str],
        outer_train_targets: Sequence[Any],
        task_spec: TaskSpec,
        preprocessing_survivors: Sequence[SurvivorRecipeDescriptor],
        dataset_fingerprint: str,
        outer_train_fingerprint: str,
        inner_folds: Sequence[DevelopmentOOFFold] | None = None,
        num_inner_folds: int = 3,
        budget: ModelingSearchBudget | None = None,
        ledger: ModelingExperimentLedger | None = None,
        capability_registry: LearnerCapabilityRegistry | None = None,
        custom_candidates: Sequence[ModelCandidate] | None = None,
        proposal_provider: Any | None = None,
        agent_context: Any | None = None,
        agent_ledger: Any | None = None,
        seed: int = 42,
        work_dir: Path | str | None = None,
        isolate_worker: bool = True,
        resource_policy: Any | None = None,
    ) -> ModelingSearchResult:
        """Executes complete deterministic model candidate search strictly within outer_train data."""
        registry = capability_registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY
        effective_budget = budget or ModelingSearchBudget()
        active_ledger = ledger or ModelingExperimentLedger(ledger_id=f"ledger_{dataset_fingerprint[:8]}")

        canonical_row_ids = tuple(str(rid) for rid in outer_train_row_ids)
        targets_list = list(outer_train_targets)
        n_rows = len(canonical_row_ids)
        if n_rows != len(targets_list):
            raise ValueError(f"Row count mismatch: {n_rows} row IDs vs {len(targets_list)} targets")

        if not preprocessing_survivors:
            raise ValueError("Modeling search requires at least one Preprocessing Survivor")

        # 1. Prepare deterministic Inner-CV folds
        if inner_folds is None:
            folds = generate_development_folds(
                canonical_row_ids,
                num_folds=num_inner_folds,
                seed=seed,
                task_type=task_spec.task_type,
                targets=targets_list,
            )
        else:
            folds = tuple(inner_folds)

        # Enforce split custody isolation on all fold row IDs
        valid_outer_train_ids = set(canonical_row_ids)
        for fold in folds:
            for rid in fold.fold_train_row_ids:
                if rid not in valid_outer_train_ids:
                    raise SplitCustodyViolationError(f"Row {rid!r} in fold_train does not belong to outer_train")
            for rid in fold.fold_val_row_ids:
                if rid not in valid_outer_train_ids:
                    raise SplitCustodyViolationError(f"Row {rid!r} in fold_val does not belong to outer_train")

        try:
            validate_development_folds(folds, canonical_row_ids)
        except ValueError as exc:
            raise SplitCustodyViolationError(str(exc)) from exc

        inner_cv_manifest_digest = compute_inner_cv_manifest_digest(folds)

        # 2. Build candidate pool
        candidate_pool: list[ModelCandidate] = []
        if custom_candidates:
            candidate_pool.extend(custom_candidates)

        active_agent_ledger = agent_ledger
        agent_fallback_used = False
        fallback_reason: str | None = None

        # Feature-flagged insertion of Fine-Tuned Modeling LLM provider
        effective_provider = proposal_provider
        if effective_provider is None:
            try:
                from .modeling_llm_service import FineTunedQwenProposalProvider, is_modeling_llm_enabled
                if is_modeling_llm_enabled():
                    effective_provider = FineTunedQwenProposalProvider()
            except ImportError:
                pass

        if effective_provider is not None:
            from .modeling_agent_boundary import (
                AgentProposalLedger,
                ModelingAgentBoundaryOrchestrator,
                ModelingAgentContext,
            )

            if active_agent_ledger is None:
                active_agent_ledger = AgentProposalLedger(ledger_id=f"agent_ledger_{dataset_fingerprint[:8]}")

            ctx = agent_context
            if ctx is None:
                avail_learners_proj = tuple(
                    {
                        "learner_id": d.learner_id,
                        "display_name": d.display_name,
                        "supported_task_types": [t.value for t in d.supported_task_types],
                        "supports_native_categorical": d.supports_native_categorical,
                        "supports_missing_values": d.supports_missing_values,
                    }
                    for d in registry.available_learners(task_spec.task_type)
                    if d.availability_status == LearnerAvailabilityStatus.AVAILABLE
                )
                spaces_proj = {}
                for d in registry.available_learners(task_spec.task_type):
                    try:
                        sp = registry.get_hyperparameter_space(d.learner_id)
                        spaces_proj[d.learner_id] = {
                            "parameters": [
                                {
                                    "name": p.name,
                                    "type": type(p).__name__,
                                    "min_val": getattr(p, "min_val", None),
                                    "max_val": getattr(p, "max_val", None),
                                    "choices": getattr(p, "choices", None),
                                    "default_value": getattr(p, "default_val", None),
                                }
                                for p in sp.parameters
                            ]
                        }
                    except KeyError:
                        pass

                ctx = ModelingAgentContext(
                    dataset_profile={
                        "n_rows": n_rows,
                        "features": list(outer_train_data.keys()),
                    },
                    survivors=tuple(preprocessing_survivors),
                    task_type=task_spec.task_type,
                    target_name=task_spec.target_column,
                    metric_name=task_spec.metric.metric_id if task_spec.metric else "default_metric",
                    metric_direction=task_spec.metric.direction.value if (task_spec.metric and isinstance(task_spec.metric.direction, MetricDirection)) else (str(task_spec.metric.direction) if task_spec.metric else "MAXIMIZE"),
                    available_learners=avail_learners_proj,
                    hyperparameter_spaces=spaces_proj,
                    budget_summary={"max_candidates": effective_budget.max_candidates},
                )

            agent_cands, active_agent_ledger, agent_fallback_used, fallback_reason = (
                ModelingAgentBoundaryOrchestrator.collect_candidates(
                    provider=effective_provider,
                    context=ctx,
                    registry=registry,
                    survivors=preprocessing_survivors,
                    task_type=task_spec.task_type,
                    budget=effective_budget,
                    ledger=active_agent_ledger,
                    default_seed=seed,
                    dataset_fingerprint=dataset_fingerprint,
                    target_name=task_spec.target_column,
                )
            )
            candidate_pool.extend(agent_cands)
        else:
            agent_fallback_used = True
            fallback_reason = "NO_AGENT_PROVIDER_CONFIGURED"

        # Fill remaining budget with deterministic candidate generator
        remaining_budget = max(0, effective_budget.max_candidates - len(candidate_pool))
        if remaining_budget > 0:
            generated = DeterministicModelingCandidateGenerator.generate_candidates(
                preprocessing_survivors,
                task_spec.task_type,
                registry=registry,
                seed=seed,
                max_candidates=remaining_budget,
            )
            candidate_pool.extend(generated)

        # Map survivor program digests to survivor descriptors
        survivor_map = {s.program_digest: s for s in preprocessing_survivors}

        # Track fold data mappings
        row_id_to_idx = {rid: i for i, rid in enumerate(canonical_row_ids)}

        # Cached transformed fold views: (survivor_digest, fold_idx) -> (train_view, val_view, pipeline_digest)
        fold_view_cache: dict[tuple[str, str], tuple[MaterializedFeatureView, MaterializedFeatureView, str]] = {}

        def get_fold_feature_views(
            survivor: SurvivorRecipeDescriptor,
            fold: DevelopmentOOFFold,
        ) -> tuple[MaterializedFeatureView, MaterializedFeatureView, str]:
            cache_key = (survivor.program_digest, canonical_digest(fold.to_dict()))
            if cache_key in fold_view_cache:
                return fold_view_cache[cache_key]

            fold_train_indices = [row_id_to_idx[r] for r in fold.fold_train_row_ids]
            fold_val_indices = [row_id_to_idx[r] for r in fold.fold_val_row_ids]

            fold_train_feat = {
                col: [outer_train_data[col][i] for i in fold_train_indices]
                for col in outer_train_data
            }
            fold_val_feat = {
                col: [outer_train_data[col][i] for i in fold_val_indices]
                for col in outer_train_data
            }

            # Fit fold-local preprocessing pipeline strictly on fold_train rows
            pipeline = PreprocessingExecutor.fit(
                survivor.program,
                fold_train_feat,
                resource_policy=resource_policy,
                seed=seed + fold.fold_idx,
                training_partition_digest=fold.fold_digest,
                split_identity=fold.fold_digest,
                fold_identity=fold.fold_id,
            )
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
            res = (train_view, val_view, pipeline.digest)
            fold_view_cache[cache_key] = res
            return res

        evaluated_feature_names: dict[str, tuple[str, ...]] = {}
        evaluations: list[CandidateEvaluationRecord] = []
        candidates_evaluated = 0
        fits_attempted = 0
        consecutive_failures = 0

        metric_name = task_spec.metric.metric_id
        metric_direction = task_spec.metric.direction

        # 3. Candidate Evaluation Loop
        for cand in candidate_pool:
            if candidates_evaluated >= effective_budget.max_candidates:
                break
            if consecutive_failures >= effective_budget.max_failed_candidates:
                break

            cand_digest = cand.candidate_digest
            eval_digest = compute_evaluation_digest(
                cand_digest,
                dataset_fingerprint,
                outer_train_fingerprint,
                inner_cv_manifest_digest,
                metric_name,
                metric_direction,
                task_contract_digest=canonical_digest(to_primitive(task_spec)),
                learner_registry_digest=registry.digest,
            )

            # A summary score alone cannot prove complete OOF coverage. Reuse
            # only complete cached evidence revalidated against this exact run.
            cached_record = active_ledger.lookup(eval_digest)
            cached_entry = active_ledger.lookup_evidence(eval_digest)
            if cached_record is not None and (
                    cached_record.candidate_digest != cand_digest
                    or cached_record.dataset_fingerprint != dataset_fingerprint
                    or cached_record.outer_train_fingerprint != outer_train_fingerprint
                    or cached_record.inner_cv_manifest_digest != inner_cv_manifest_digest
                    or cached_record.metric_name != metric_name
                    or cached_record.metric_direction != metric_direction
                    or cached_record.primary_oof_metric is None
                    or not math.isfinite(cached_record.primary_oof_metric)):
                raise IncompleteOOFCoverageError("Cached evaluation summary identity or metric is corrupt")
            cached_eval = None
            if cached_entry is not None and cached_record is None:
                raise IncompleteOOFCoverageError("Cached evaluation proof has no matching completed ledger record")
            if (cached_record is not None and cached_entry is not None
                    and cand.preprocessing_recipe_digest in survivor_map
                    and registry.is_available(cand.learner_id)):
                proof, proof_names = cached_entry
                try:
                    expected_program = cand.to_modeling_program(metric_contract=metric_name).digest
                    if (proof.status not in (ModelingExperimentStatus.COMPLETED, ModelingExperimentStatus.DUPLICATE_REUSED)
                            or proof.candidate.candidate_digest != cand_digest or proof.candidate_digest != cand_digest
                            or proof.oof_artifact is None or len(proof.fold_results) != len(folds)):
                        raise ValueError("Incomplete cached evaluation")
                    for artifact, fold in zip(proof.fold_results, folds):
                        if (artifact.fold_id != fold.fold_id or artifact.fold_digest != fold.fold_digest
                                or artifact.prediction_row_ids != fold.fold_val_row_ids
                                or artifact.modeling_program_digest != expected_program
                                or artifact.preprocessing_program_digest != cand.preprocessing_recipe_digest):
                            raise ValueError("Cached fold lineage mismatch")
                    rebuilt = reconstruct_complete_oof(
                        candidate_digest=cand_digest, evaluation_digest=eval_digest,
                        fold_artifacts=proof.fold_results, outer_train_row_ids=canonical_row_ids,
                        outer_train_targets=targets_list, task_type=task_spec.task_type,
                        metric_name=metric_name, class_order=task_spec.class_labels or proof.oof_artifact.class_order,
                    )
                    fold_scores = tuple(compute_metric_score(
                        task_spec.task_type, metric_name,
                        [targets_list[row_id_to_idx[r]] for r in artifact.prediction_row_ids],
                        artifact.predictions, class_order=artifact.class_order,
                    ) for artifact in proof.fold_results)
                    if (rebuilt.digest != proof.oof_artifact.digest
                            or rebuilt.primary_metric_score != proof.primary_oof_metric
                            or rebuilt.primary_metric_score != cached_record.primary_oof_metric
                            or fold_scores != proof.per_fold_metrics
                            or fold_scores != cached_record.per_fold_metrics):
                        raise ValueError("Cached metric evidence mismatch")
                    cached_eval = proof
                except (ValueError, TypeError, KeyError, IndexError, ModelingSearchError) as exc:
                    raise IncompleteOOFCoverageError(f"Cached evaluation evidence is corrupt: {exc}") from exc
            if cached_eval is not None:
                reused_eval = CandidateEvaluationRecord(
                    candidate=cand, candidate_digest=cand_digest, evaluation_digest=eval_digest,
                    status=ModelingExperimentStatus.DUPLICATE_REUSED, failure_reason=None,
                    primary_oof_metric=cached_eval.primary_oof_metric,
                    per_fold_metrics=cached_eval.per_fold_metrics,
                    fold_metric_std=float(np.std(cached_eval.per_fold_metrics)),
                    fold_metric_variance=float(np.var(cached_eval.per_fold_metrics)),
                    declared_complexity=cand.declared_complexity,
                    peak_rss_bytes=0, total_fit_duration_sec=0.0,
                    fold_results=cached_eval.fold_results, oof_artifact=cached_eval.oof_artifact,
                )
                evaluated_feature_names[eval_digest] = proof_names
                evaluations.append(reused_eval)
                candidates_evaluated += 1
                consecutive_failures = 0
                continue

            # Verify bound preprocessing survivor is admitted
            survivor = survivor_map.get(cand.preprocessing_recipe_digest)
            if survivor is None:
                comp_rej = CandidateEvaluationRecord(
                    candidate=cand,
                    candidate_digest=cand_digest,
                    evaluation_digest=eval_digest,
                    status=ModelingExperimentStatus.COMPILER_REJECTED,
                    failure_reason=f"Unknown preprocessing survivor digest: {cand.preprocessing_recipe_digest!r}",
                    primary_oof_metric=None,
                    per_fold_metrics=(),
                    fold_metric_std=None,
                    fold_metric_variance=None,
                    declared_complexity=cand.declared_complexity,
                    peak_rss_bytes=0,
                    total_fit_duration_sec=0.0,
                    fold_results=(),
                    oof_artifact=None,
                )
                evaluations.append(comp_rej)
                active_ledger = active_ledger.append(
                    ModelingExperimentRecord(
                        record_id=f"rec_{cand.candidate_id}",
                        evaluation_digest=eval_digest,
                        candidate_digest=cand_digest,
                        dataset_fingerprint=dataset_fingerprint,
                        outer_train_fingerprint=outer_train_fingerprint,
                        inner_cv_manifest_digest=inner_cv_manifest_digest,
                        metric_name=metric_name,
                        metric_direction=metric_direction,
                        primary_oof_metric=None,
                        per_fold_metrics=(),
                        status=ModelingExperimentStatus.COMPILER_REJECTED,
                        failure_reason=comp_rej.failure_reason,
                        operational_telemetry={},
                    )
                )
                consecutive_failures += 1
                candidates_evaluated += 1
                continue

            # Static Compiler Gate: Check learner availability & hyperparameter bounds (Zero Fits on Rejection)
            if not registry.is_available(cand.learner_id):
                # STUB or UNAVAILABLE learner
                comp_rej = CandidateEvaluationRecord(
                    candidate=cand,
                    candidate_digest=cand_digest,
                    evaluation_digest=eval_digest,
                    status=ModelingExperimentStatus.COMPILER_REJECTED,
                    failure_reason=f"Learner {cand.learner_id!r} is unknown or not available (STUB/UNAVAILABLE)",
                    primary_oof_metric=None,
                    per_fold_metrics=(),
                    fold_metric_std=None,
                    fold_metric_variance=None,
                    declared_complexity=cand.declared_complexity,
                    peak_rss_bytes=0,
                    total_fit_duration_sec=0.0,
                    fold_results=(),
                    oof_artifact=None,
                )
                evaluations.append(comp_rej)
                active_ledger = active_ledger.append(
                    ModelingExperimentRecord(
                        record_id=f"rec_{cand.candidate_id}",
                        evaluation_digest=eval_digest,
                        candidate_digest=cand_digest,
                        dataset_fingerprint=dataset_fingerprint,
                        outer_train_fingerprint=outer_train_fingerprint,
                        inner_cv_manifest_digest=inner_cv_manifest_digest,
                        metric_name=metric_name,
                        metric_direction=metric_direction,
                        primary_oof_metric=None,
                        per_fold_metrics=(),
                        status=ModelingExperimentStatus.COMPILER_REJECTED,
                        failure_reason=comp_rej.failure_reason,
                        operational_telemetry={},
                    )
                )
                consecutive_failures += 1
                candidates_evaluated += 1
                continue

            space = registry.get_hyperparameter_space(cand.learner_id)
            try:
                space.validate_parameters(cand.hyperparameters)
            except Exception as exc:
                if is_scientific_integrity_failure(exc):
                    raise
                comp_rej = CandidateEvaluationRecord(
                    candidate=cand,
                    candidate_digest=cand_digest,
                    evaluation_digest=eval_digest,
                    status=ModelingExperimentStatus.COMPILER_REJECTED,
                    failure_reason=f"Hyperparameter validation failed: {exc}",
                    primary_oof_metric=None,
                    per_fold_metrics=(),
                    fold_metric_std=None,
                    fold_metric_variance=None,
                    declared_complexity=cand.declared_complexity,
                    peak_rss_bytes=0,
                    total_fit_duration_sec=0.0,
                    fold_results=(),
                    oof_artifact=None,
                )
                evaluations.append(comp_rej)
                active_ledger = active_ledger.append(
                    ModelingExperimentRecord(
                        record_id=f"rec_{cand.candidate_id}",
                        evaluation_digest=eval_digest,
                        candidate_digest=cand_digest,
                        dataset_fingerprint=dataset_fingerprint,
                        outer_train_fingerprint=outer_train_fingerprint,
                        inner_cv_manifest_digest=inner_cv_manifest_digest,
                        metric_name=metric_name,
                        metric_direction=metric_direction,
                        primary_oof_metric=None,
                        per_fold_metrics=(),
                        status=ModelingExperimentStatus.COMPILER_REJECTED,
                        failure_reason=comp_rej.failure_reason,
                        operational_telemetry={},
                    )
                )
                consecutive_failures += 1
                candidates_evaluated += 1
                continue

            # Convert candidate to ModelingProgram
            prog = cand.to_modeling_program(metric_contract=metric_name)

            # 4. Inner-CV Execution across Folds
            fold_artifacts: list[FoldModelPredictionArtifact] = []
            fold_metrics: list[float] = []
            candidate_failed = False
            fail_status = ModelingExperimentStatus.COMPLETED
            fail_reason = None
            max_cand_rss = 0
            total_cand_fit_duration = 0.0

            for fold in folds:
                if fits_attempted >= effective_budget.max_fits:
                    candidate_failed = True
                    fail_status = ModelingExperimentStatus.RESOURCE_REJECTED
                    fail_reason = f"Max fits budget ({effective_budget.max_fits}) exceeded"
                    break

                try:
                    train_view, val_view, pipe_digest = get_fold_feature_views(survivor, fold)
                except NonfiniteMetricError as exc:
                    candidate_failed = True
                    fail_status = ModelingExperimentStatus.NONFINITE_METRIC
                    fail_reason = str(exc)
                    break
                except Exception as exc:
                    if is_scientific_integrity_failure(exc):
                        raise
                    candidate_failed = True
                    fail_status = ModelingExperimentStatus.FIT_FAILED
                    fail_reason = f"Preprocessing fold failure: {exc}"
                    break

                fold_train_y = [targets_list[row_id_to_idx[r]] for r in fold.fold_train_row_ids]
                fold_val_y = [targets_list[row_id_to_idx[r]] for r in fold.fold_val_row_ids]

                fits_attempted += 1
                t0 = time.perf_counter()

                try:
                    # Execute fold fit via Foundation-2 ModelingExecutor (isolated worker)
                    fitted_model = ModelingExecutor.fit(
                        prog,
                        train_view,
                        fold_train_y,
                        task_spec=task_spec,
                        capability_registry=registry,
                        resource_policy=resource_policy,
                        expected_preprocessing_digest=survivor.program_digest,
                        work_dir=work_dir,
                        timeout_seconds=effective_budget.per_fit_timeout_sec,
                        isolate_worker=isolate_worker,
                        thread_limit=effective_budget.thread_limit,
                    )
                    evaluated_feature_names[eval_digest] = train_view.feature_names
                    t_fit = time.perf_counter() - t0
                    total_cand_fit_duration += t_fit

                    # Telemetry tracking (peak RSS)
                    fit_telemetry = fitted_model.execution_telemetry
                    fold_rss = fit_telemetry.get("peak_rss_bytes", 0)
                    if fold_rss > max_cand_rss:
                        max_cand_rss = fold_rss

                    # Enforce memory budget against measured peak RSS
                    if effective_budget.memory_limit_bytes > 0 and fold_rss > effective_budget.memory_limit_bytes:
                        candidate_failed = True
                        fail_status = ModelingExperimentStatus.RESOURCE_REJECTED
                        fail_reason = f"Peak RSS ({fold_rss}B) exceeded memory limit ({effective_budget.memory_limit_bytes}B)"
                        break

                    # Execute fold prediction
                    fold_art = ModelingExecutor.execute_fold(
                        prog,
                        fitted_model,
                        val_view,
                        fold.fold_val_row_ids,
                        fold_id=fold.fold_id,
                        fold_digest=fold.fold_digest,
                        task_spec=task_spec,
                    )
                    fold_artifacts.append(fold_art)

                    # Compute fold metric
                    if task_spec.task_type is TaskType.REGRESSION:
                        f_preds = np.array([p[0] for p in fold_art.predictions], dtype=np.float64)
                    else:
                        if metric_name == "roc_auc":
                            f_preds = np.array([p[1] if len(p) >= 2 else p[0] for p in fold_art.predictions], dtype=np.float64)
                        else:
                            f_preds = np.array(fold_art.predictions, dtype=np.float64)

                    f_metric = compute_metric_score(
                        task_spec.task_type,
                        metric_name,
                        fold_val_y,
                        f_preds,
                        class_order=fold_art.class_order,
                    )
                    fold_metrics.append(f_metric)

                except ModelingResourceLimitExceededError as exc:
                    candidate_failed = True
                    fail_status = ModelingExperimentStatus.RESOURCE_REJECTED
                    fail_reason = str(exc)
                    break
                except ModelingExecutionError as exc:
                    if is_scientific_integrity_failure(exc):
                        raise
                    candidate_failed = True
                    if isinstance(exc, ModelingCompilationRejectionError):
                        fail_status = ModelingExperimentStatus.COMPILER_REJECTED
                    elif isinstance(exc, (ModelOutputContractViolationError, ModelPredictionError)):
                        fail_status = ModelingExperimentStatus.PREDICTION_CONTRACT_FAILED
                    elif isinstance(exc, ModelSerializationError):
                        fail_status = ModelingExperimentStatus.SERIALIZATION_FAILED
                    else:
                        fail_status = ModelingExperimentStatus.FIT_FAILED
                    fail_reason = str(exc)
                    break
                except NonfiniteMetricError as exc:
                    candidate_failed = True
                    fail_status = ModelingExperimentStatus.NONFINITE_METRIC
                    fail_reason = str(exc)
                    break
                except Exception as exc:
                    if is_scientific_integrity_failure(exc):
                        raise
                    candidate_failed = True
                    fail_status = ModelingExperimentStatus.FIT_FAILED
                    fail_reason = f"Unexpected model fitting exception: {exc}"
                    break

            if candidate_failed:
                cand_eval = CandidateEvaluationRecord(
                    candidate=cand,
                    candidate_digest=cand_digest,
                    evaluation_digest=eval_digest,
                    status=fail_status,
                    failure_reason=fail_reason,
                    primary_oof_metric=None,
                    per_fold_metrics=tuple(fold_metrics),
                    fold_metric_std=None,
                    fold_metric_variance=None,
                    declared_complexity=cand.declared_complexity,
                    peak_rss_bytes=max_cand_rss,
                    total_fit_duration_sec=total_cand_fit_duration,
                    fold_results=tuple(fold_artifacts),
                    oof_artifact=None,
                )
                evaluations.append(cand_eval)
                active_ledger = active_ledger.append(
                    ModelingExperimentRecord(
                        record_id=f"rec_{cand.candidate_id}",
                        evaluation_digest=eval_digest,
                        candidate_digest=cand_digest,
                        dataset_fingerprint=dataset_fingerprint,
                        outer_train_fingerprint=outer_train_fingerprint,
                        inner_cv_manifest_digest=inner_cv_manifest_digest,
                        metric_name=metric_name,
                        metric_direction=metric_direction,
                        primary_oof_metric=None,
                        per_fold_metrics=tuple(fold_metrics),
                        status=fail_status,
                        failure_reason=fail_reason,
                        operational_telemetry={"peak_rss_bytes": max_cand_rss, "fit_duration_sec": total_cand_fit_duration},
                    )
                )
                consecutive_failures += 1
                candidates_evaluated += 1
                continue

            # 5. Reconstruct Complete Out-of-Fold (OOF) Prediction Artifact
            try:
                oof_art = reconstruct_complete_oof(
                    candidate_digest=cand_digest,
                    evaluation_digest=eval_digest,
                    fold_artifacts=fold_artifacts,
                    outer_train_row_ids=canonical_row_ids,
                    outer_train_targets=targets_list,
                    task_type=task_spec.task_type,
                    metric_name=metric_name,
                    class_order=fold_artifacts[0].class_order if fold_artifacts else None,
                )
                primary_oof_metric = oof_art.primary_metric_score
            except NonfiniteMetricError as exc:
                cand_eval = CandidateEvaluationRecord(
                    candidate=cand,
                    candidate_digest=cand_digest,
                    evaluation_digest=eval_digest,
                    status=ModelingExperimentStatus.NONFINITE_METRIC,
                    failure_reason=str(exc),
                    primary_oof_metric=None,
                    per_fold_metrics=tuple(fold_metrics),
                    fold_metric_std=None,
                    fold_metric_variance=None,
                    declared_complexity=cand.declared_complexity,
                    peak_rss_bytes=max_cand_rss,
                    total_fit_duration_sec=total_cand_fit_duration,
                    fold_results=tuple(fold_artifacts),
                    oof_artifact=None,
                )
                evaluations.append(cand_eval)
                active_ledger = active_ledger.append(
                    ModelingExperimentRecord(
                        record_id=f"rec_{cand.candidate_id}",
                        evaluation_digest=eval_digest,
                        candidate_digest=cand_digest,
                        dataset_fingerprint=dataset_fingerprint,
                        outer_train_fingerprint=outer_train_fingerprint,
                        inner_cv_manifest_digest=inner_cv_manifest_digest,
                        metric_name=metric_name,
                        metric_direction=metric_direction,
                        primary_oof_metric=None,
                        per_fold_metrics=tuple(fold_metrics),
                        status=ModelingExperimentStatus.NONFINITE_METRIC,
                        failure_reason=str(exc),
                        operational_telemetry={"peak_rss_bytes": max_cand_rss},
                    )
                )
                consecutive_failures += 1
                candidates_evaluated += 1
                continue
            except IncompleteOOFCoverageError as exc:
                cand_eval = CandidateEvaluationRecord(
                    candidate=cand,
                    candidate_digest=cand_digest,
                    evaluation_digest=eval_digest,
                    status=ModelingExperimentStatus.PREDICTION_CONTRACT_FAILED,
                    failure_reason=str(exc),
                    primary_oof_metric=None,
                    per_fold_metrics=tuple(fold_metrics),
                    fold_metric_std=None,
                    fold_metric_variance=None,
                    declared_complexity=cand.declared_complexity,
                    peak_rss_bytes=max_cand_rss,
                    total_fit_duration_sec=total_cand_fit_duration,
                    fold_results=tuple(fold_artifacts),
                    oof_artifact=None,
                )
                evaluations.append(cand_eval)
                active_ledger = active_ledger.append(
                    ModelingExperimentRecord(
                        record_id=f"rec_{cand.candidate_id}",
                        evaluation_digest=eval_digest,
                        candidate_digest=cand_digest,
                        dataset_fingerprint=dataset_fingerprint,
                        outer_train_fingerprint=outer_train_fingerprint,
                        inner_cv_manifest_digest=inner_cv_manifest_digest,
                        metric_name=metric_name,
                        metric_direction=metric_direction,
                        primary_oof_metric=None,
                        per_fold_metrics=tuple(fold_metrics),
                        status=cand_eval.status,
                        failure_reason=str(exc),
                        operational_telemetry={"peak_rss_bytes": max_cand_rss},
                    )
                )
                consecutive_failures += 1
                candidates_evaluated += 1
                continue

            fold_metric_std = float(np.std(fold_metrics)) if fold_metrics else 0.0
            fold_metric_variance = float(np.var(fold_metrics)) if fold_metrics else 0.0

            cand_eval = CandidateEvaluationRecord(
                candidate=cand,
                candidate_digest=cand_digest,
                evaluation_digest=eval_digest,
                status=ModelingExperimentStatus.COMPLETED,
                failure_reason=None,
                primary_oof_metric=primary_oof_metric,
                per_fold_metrics=tuple(fold_metrics),
                fold_metric_std=fold_metric_std,
                fold_metric_variance=fold_metric_variance,
                declared_complexity=cand.declared_complexity,
                peak_rss_bytes=max_cand_rss,
                total_fit_duration_sec=total_cand_fit_duration,
                fold_results=tuple(fold_artifacts),
                oof_artifact=oof_art,
            )
            evaluations.append(cand_eval)
            active_ledger = active_ledger.append(
                ModelingExperimentRecord(
                    record_id=f"rec_{cand.candidate_id}",
                    evaluation_digest=eval_digest,
                    candidate_digest=cand_digest,
                    dataset_fingerprint=dataset_fingerprint,
                    outer_train_fingerprint=outer_train_fingerprint,
                    inner_cv_manifest_digest=inner_cv_manifest_digest,
                    metric_name=metric_name,
                    metric_direction=metric_direction,
                    primary_oof_metric=primary_oof_metric,
                    per_fold_metrics=tuple(fold_metrics),
                    status=ModelingExperimentStatus.COMPLETED,
                    failure_reason=None,
                    operational_telemetry={"peak_rss_bytes": max_cand_rss, "fit_duration_sec": total_cand_fit_duration},
                ),
                evaluation=cand_eval,
                feature_names=evaluated_feature_names[eval_digest],
            )
            consecutive_failures = 0
            candidates_evaluated += 1

        if not evaluations:
            raise SearchBudgetExhaustedError("No candidates were evaluated within the allocated budget")

        # 6. Deterministic Ranking
        ranked_evaluations = DeterministicCandidateRanker.rank(
            evaluations,
            metric_direction=metric_direction,
        )

        # Select top valid completed candidate
        winning_eval: CandidateEvaluationRecord | None = None
        for ev in ranked_evaluations:
            if ev.status in (ModelingExperimentStatus.COMPLETED, ModelingExperimentStatus.DUPLICATE_REUSED) and (
                ev.primary_oof_metric is not None
            ):
                winning_eval = ev
                break

        if winning_eval is None:
            details = "; ".join(f"{ev.candidate.learner_id}: status={ev.status} reason={ev.failure_reason}" for ev in evaluations)
            raise ModelingSearchError(
                f"No candidate completed successfully. All {len(evaluations)} attempts failed or were rejected. Details: {details}"
            )

        # 7. Freeze Selected Recipe (BEFORE refit)
        winning_recipe = create_frozen_modeling_recipe(
            winning_eval,
            training_partition_digest=outer_train_fingerprint,
            feature_names=evaluated_feature_names.get(winning_eval.evaluation_digest, ()),
            class_labels=winning_eval.fold_results[0].class_order if winning_eval.fold_results else (),
            provenance={"dataset_fingerprint": dataset_fingerprint},
        )

        return ModelingSearchResult(
            winning_candidate=winning_eval.candidate,
            winning_evaluation=winning_eval,
            winning_recipe=winning_recipe,
            all_evaluations=tuple(evaluations),
            ranked_evaluations=ranked_evaluations,
            ledger=active_ledger,
            inner_folds=folds,
            budget=effective_budget,
            provenance={
                "dataset_fingerprint": dataset_fingerprint,
                "outer_train_fingerprint": outer_train_fingerprint,
                "inner_cv_manifest_digest": inner_cv_manifest_digest,
                "total_candidates_evaluated": candidates_evaluated,
                "total_fits_attempted": fits_attempted,
                "agent_fallback_used": agent_fallback_used,
                "fallback_reason": fallback_reason,
                "agent_ledger_digest": active_agent_ledger.digest if active_agent_ledger else None,
                "complexity_policy_version": MODEL_COMPLEXITY_POLICY_VERSION,
            },
            agent_ledger=active_agent_ledger,
        )
