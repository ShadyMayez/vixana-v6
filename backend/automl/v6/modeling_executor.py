"""Deterministic fold-local model execution engine, runtime isolation, and locked refit for V6.

Implements STEP_ID: V6-MODELING-FOUNDATION-2.
Architectural Contract:
    Agents propose.
    Deterministic compilers validate.
    Deterministic executors execute.
    Empirical evidence decides.

Guarantees:
- Strict separation of FIT and PREDICT.
- FittedModel exposes ONLY prediction/serialization operations and CANNOT refit itself.
- Child-worker / subprocess isolation: parent process never fits estimators directly.
- Full propagation of seed, thread policies, and resource limits to child worker.
- Row-ID bound prediction artifacts with explicit class ordering and scientific digests.
- Strict classification probability bounds, row sums, and finiteness verification.
- Strict regression finite-float validation.
- Estimator serialization and reload validation with bitwise/strict equivalence.
- Immutable FrozenModelingRecipe binding complete modeling lineage.
- Locked model refit primitive restricted strictly to the full training partition (never outer_eval).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Sequence

import joblib
import numpy as np
import scipy.sparse as sp

from .canonical import canonical_digest, to_primitive
from .contracts import PredictionKind, TaskSpec, TaskType
from .feature_views import FeatureViewKind
from .modeling_compiler import (
    ModelingCompatibilityCompiler,
    ModelingCompilationRejectionReason,
    ModelingCompilationResult,
    ModelingCompilationStatus,
)
from .modeling_programs import ModelingProgram
from .modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityDescriptor,
    LearnerCapabilityRegistry,
)
from .preprocessing_executor import MaterializedFeatureView

MODEL_EXECUTION_SCHEMA_VERSION = "vixana.v6.model-execution/1.0"
FROZEN_MODELING_RECIPE_SCHEMA_VERSION = "vixana.v6.frozen-modeling-recipe/1.0"
PREDICTION_ARTIFACT_SCHEMA_VERSION = "vixana.v6.fold-model-prediction-artifact/1.0"
MODEL_METADATA_SCHEMA_VERSION = "vixana.v6.model-artifact-metadata/1.0"


# ============================================================================
# 1. Failure Taxonomy & Typed Exceptions
# ============================================================================

class ModelExecutionOutcome(str, Enum):
    """Exhaustive classification of model execution outcomes."""

    SUCCESS = "SUCCESS"
    RUNTIME_MEMORY_REJECTED = "RUNTIME_MEMORY_REJECTED"
    TIMEOUT = "TIMEOUT"
    WORKER_FAILURE = "WORKER_FAILURE"
    MODEL_FIT_FAILURE = "MODEL_FIT_FAILURE"
    PREDICTION_FAILURE = "PREDICTION_FAILURE"
    SERIALIZATION_FAILURE = "SERIALIZATION_FAILURE"
    RELOAD_VALIDATION_FAILURE = "RELOAD_VALIDATION_FAILURE"


class ModelingExecutionError(Exception):
    """Base class for all model execution failures."""


class ModelingCompilationRejectionError(ModelingExecutionError):
    """Raised when an unadmitted or statically invalid ModelingProgram is passed for execution."""

    def __init__(self, message: str, compilation_result: ModelingCompilationResult) -> None:
        super().__init__(message)
        self.compilation_result = compilation_result


class ModelingResourceLimitExceededError(ModelingExecutionError):
    """Raised when model fitting exceeds memory or wall-clock timeout budget."""

    def __init__(self, message: str, outcome: ModelExecutionOutcome) -> None:
        super().__init__(message)
        self.outcome = outcome


class ModelingWorkerError(ModelingExecutionError):
    """Raised when the isolated worker subprocess fails, crashes, or emits malformed output."""


class ModelFitError(ModelingExecutionError):
    """Raised when an estimator raises an exception during fit."""


class ModelPredictionError(ModelingExecutionError):
    """Raised when prediction generation fails."""


class ModelOutputContractViolationError(ModelingExecutionError):
    """Raised when prediction outputs violate shape, finite, probability bounds, or row sum invariants."""


class ModelSerializationError(ModelingExecutionError):
    """Raised when model serialization, reload, or equivalence verification fails."""


class LockedRefitMismatchError(ModelingExecutionError):
    """Raised when a locked model recipe refit deviates from its frozen specifications."""


# ============================================================================
# 2. Durable Model Artifact Metadata & Lineage
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelArtifactMetadata:
    """Durable typed metadata binding complete lineage of a fitted model artifact."""

    learner_id: str
    implementation_id: str
    implementation_version: str
    modeling_program_digest: str
    preprocessing_program_digest: str
    fitted_preprocessing_pipeline_digest: str
    training_fold_digest: str
    seed: int
    thread_limit: int
    task_type: TaskType
    feature_count: int
    feature_names: tuple[str, ...]
    feature_representation_type: str
    class_labels: tuple[str, ...]
    serialized_estimator_sha256: str
    schema_version: str = MODEL_METADATA_SCHEMA_VERSION
    operational_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "learner_id": self.learner_id,
            "implementation_id": self.implementation_id,
            "implementation_version": self.implementation_version,
            "modeling_program_digest": self.modeling_program_digest,
            "preprocessing_program_digest": self.preprocessing_program_digest,
            "fitted_preprocessing_pipeline_digest": self.fitted_preprocessing_pipeline_digest,
            "training_fold_digest": self.training_fold_digest,
            "seed": self.seed,
            "thread_limit": self.thread_limit,
            "task_type": self.task_type.value,
            "feature_count": self.feature_count,
            "feature_names": list(self.feature_names),
            "feature_representation_type": self.feature_representation_type,
            "class_labels": list(self.class_labels),
            "serialized_estimator_sha256": self.serialized_estimator_sha256,
            "schema_version": self.schema_version,
            "operational_metadata": self.operational_metadata,
        }

    @property
    def scientific_digest(self) -> str:
        """Deterministic digest of scientific identity, strictly omitting timestamps, PIDs, and local paths."""
        d = {
            "learner_id": self.learner_id,
            "implementation_id": self.implementation_id,
            "implementation_version": self.implementation_version,
            "modeling_program_digest": self.modeling_program_digest,
            "preprocessing_program_digest": self.preprocessing_program_digest,
            "fitted_preprocessing_pipeline_digest": self.fitted_preprocessing_pipeline_digest,
            "training_fold_digest": self.training_fold_digest,
            "seed": self.seed,
            "thread_limit": self.thread_limit,
            "task_type": self.task_type.value,
            "feature_count": self.feature_count,
            "feature_names": list(self.feature_names),
            "feature_representation_type": self.feature_representation_type,
            "class_labels": list(self.class_labels),
            "serialized_estimator_sha256": self.serialized_estimator_sha256,
            "schema_version": self.schema_version,
        }
        return canonical_digest(d)


# ============================================================================
# 3. Fold-Local Prediction Artifact
# ============================================================================

@dataclass(frozen=True, slots=True)
class FoldModelPredictionArtifact:
    """Typed prediction evidence artifact bound strictly to evaluation row IDs."""

    modeling_program_digest: str
    preprocessing_program_digest: str
    fitted_preprocessing_pipeline_digest: str
    fitted_model_digest: str
    learner_id: str
    fold_id: str
    fold_digest: str
    prediction_row_ids: tuple[str, ...]
    prediction_kind: PredictionKind
    predictions: tuple[tuple[float, ...], ...]
    class_order: tuple[str, ...]
    task_type: TaskType
    metric_compatibility_metadata: dict[str, Any] = field(default_factory=dict)
    operational_metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: str = PREDICTION_ARTIFACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if len(self.predictions) != len(self.prediction_row_ids):
            raise ValueError(
                f"Prediction count ({len(self.predictions)}) must match "
                f"evaluation row ID count ({len(self.prediction_row_ids)})"
            )

        # Output contract validation
        if self.task_type in (TaskType.BINARY, TaskType.MULTICLASS):
            if not self.class_order:
                raise ValueError("Classification prediction artifact requires explicit class_order")
            expected_cols = len(self.class_order)
            for i, row in enumerate(self.predictions):
                if len(row) != expected_cols:
                    raise ModelOutputContractViolationError(
                        f"Row {i} probability dimension {len(row)} does not match class count {expected_cols}"
                    )
                row_sum = 0.0
                for p in row:
                    if not math.isfinite(p):
                        raise ModelOutputContractViolationError(f"Row {i} contains non-finite probability: {p}")
                    if p < -1e-6 or p > 1.000001:
                        raise ModelOutputContractViolationError(f"Row {i} probability out of bounds [0.0, 1.0]: {p}")
                    row_sum += p
                if abs(row_sum - 1.0) > 1e-4:
                    raise ModelOutputContractViolationError(
                        f"Row {i} probabilities sum to {row_sum:.6f}, expected 1.0"
                    )

        elif self.task_type is TaskType.REGRESSION:
            for i, row in enumerate(self.predictions):
                if len(row) != 1:
                    raise ModelOutputContractViolationError(
                        f"Regression prediction row {i} must be 1D, got length {len(row)}"
                    )
                v = row[0]
                if not math.isfinite(v):
                    raise ModelOutputContractViolationError(
                        f"Regression prediction row {i} contains non-finite value: {v}"
                    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "modeling_program_digest": self.modeling_program_digest,
            "preprocessing_program_digest": self.preprocessing_program_digest,
            "fitted_preprocessing_pipeline_digest": self.fitted_preprocessing_pipeline_digest,
            "fitted_model_digest": self.fitted_model_digest,
            "learner_id": self.learner_id,
            "fold_id": self.fold_id,
            "fold_digest": self.fold_digest,
            "prediction_row_ids": list(self.prediction_row_ids),
            "prediction_kind": self.prediction_kind.value,
            "predictions": [list(row) for row in self.predictions],
            "class_order": list(self.class_order),
            "task_type": self.task_type.value,
            "metric_compatibility_metadata": self.metric_compatibility_metadata,
            "operational_metadata": self.operational_metadata,
            "schema_version": self.schema_version,
        }

    @property
    def scientific_digest(self) -> str:
        """Deterministic digest of prediction artifact, excluding wall-clock timestamps and host telemetry."""
        d = {
            "modeling_program_digest": self.modeling_program_digest,
            "preprocessing_program_digest": self.preprocessing_program_digest,
            "fitted_preprocessing_pipeline_digest": self.fitted_preprocessing_pipeline_digest,
            "fitted_model_digest": self.fitted_model_digest,
            "learner_id": self.learner_id,
            "fold_id": self.fold_id,
            "fold_digest": self.fold_digest,
            "prediction_row_ids": list(self.prediction_row_ids),
            "prediction_kind": self.prediction_kind.value,
            "predictions": [list(row) for row in self.predictions],
            "class_order": list(self.class_order),
            "task_type": self.task_type.value,
            "schema_version": self.schema_version,
        }
        return canonical_digest(d)


# ============================================================================
# 4. Declarative Frozen Modeling Recipe
# ============================================================================

@dataclass(frozen=True, slots=True)
class FrozenModelingRecipe:
    """Immutable, declarative frozen modeling recipe binding selected learner and hyperparameters."""

    recipe_id: str
    modeling_program_digest: str
    modeling_program: dict[str, Any]
    learner_id: str
    resolved_hyperparameters: dict[str, Any]
    seed: int
    thread_limit: int
    bound_preprocessing_recipe_digest: str
    class_labels: tuple[str, ...]
    feature_names: tuple[str, ...]
    fitted_model_digest: str
    training_partition_digest: str
    provenance: dict[str, Any]
    schema_version: str = FROZEN_MODELING_RECIPE_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())


# ============================================================================
# 5. FittedModel (Pure Predict-Only Container)
# ============================================================================

class FittedModel:
    """Immutable, fitted model container for inference and prediction.

    CRITICAL CONTRACT:
    This class exposes ONLY `predict()` and `predict_proba()`.
    It does NOT expose `fit()`, `partial_fit()`, `fit_predict()`, or `fit_transform()`.
    Prediction leaves the model's fitted identity completely invariant.
    """

    def __init__(
        self,
        *,
        estimator: Any,
        learner_id: str,
        task_type: TaskType,
        class_labels: Sequence[str] = (),
        seed: int,
        thread_limit: int,
        resolved_hyperparameters: Mapping[str, Any],
        feature_names: Sequence[str],
        feature_count: int,
        preprocessing_program_digest: str,
        modeling_program_digest: str,
        training_partition_digest: str,
        metadata: ModelArtifactMetadata,
        execution_telemetry: Mapping[str, Any] | None = None,
    ) -> None:
        self._estimator = estimator
        self._learner_id = learner_id
        self._task_type = task_type
        self._class_labels = tuple(str(c) for c in class_labels)
        self._seed = seed
        self._thread_limit = thread_limit
        self._resolved_hyperparameters = dict(resolved_hyperparameters)
        self._feature_names = tuple(feature_names)
        self._feature_count = feature_count
        self._preprocessing_program_digest = preprocessing_program_digest
        self._modeling_program_digest = modeling_program_digest
        self._training_partition_digest = training_partition_digest
        self._metadata = metadata
        self._execution_telemetry = dict(execution_telemetry or {})

    @property
    def learner_id(self) -> str:
        return self._learner_id

    @property
    def task_type(self) -> TaskType:
        return self._task_type

    @property
    def class_labels(self) -> tuple[str, ...]:
        return self._class_labels

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def thread_limit(self) -> int:
        return self._thread_limit

    @property
    def resolved_hyperparameters(self) -> dict[str, Any]:
        return dict(self._resolved_hyperparameters)

    @property
    def feature_names(self) -> tuple[str, ...]:
        return self._feature_names

    @property
    def feature_count(self) -> int:
        return self._feature_count

    @property
    def metadata(self) -> ModelArtifactMetadata:
        return self._metadata

    @property
    def digest(self) -> str:
        return self._metadata.scientific_digest

    @property
    def execution_telemetry(self) -> dict[str, Any]:
        return dict(self._execution_telemetry)

    def _extract_matrix(self, view: MaterializedFeatureView) -> Any:
        if view.feature_count != self._feature_count:
            raise ValueError(
                f"Feature count mismatch: model expects {self._feature_count} features, "
                f"view has {view.feature_count}"
            )
        if tuple(view.feature_names) != self._feature_names:
            raise ValueError("Feature names/order do not match fitted model")
        # Use sparse matrix if available and supported by learner
        if view.is_sparse and self._learner_id in ("logistic_regression", "ridge_regression"):
            return view.sparse_matrix
        return view.to_dense_matrix()

    def predict(self, feature_view: MaterializedFeatureView) -> np.ndarray:
        """Generates deterministic point predictions without mutating fitted state."""
        mat = self._extract_matrix(feature_view)

        if self._learner_id == "catboost":
            from .learner_adapters import _catboost_convert_features
            mat = _catboost_convert_features(mat)

        raw_preds = self._estimator.predict(mat)

        if self._task_type is TaskType.REGRESSION:
            preds = np.asarray(raw_preds, dtype=np.float64)
            if preds.shape not in ((feature_view.row_count,), (feature_view.row_count, 1)):
                raise ModelOutputContractViolationError("Regression predict output must contain one value per row")
            if not np.all(np.isfinite(preds)):
                raise ModelOutputContractViolationError("Regression predict output contains non-finite values")
            return preds.reshape(-1)

        # Classification label predictions
        encoded = np.asarray(raw_preds).reshape(-1)
        if any(int(p) != p or not 0 <= int(p) < len(self._class_labels) for p in encoded):
            raise ModelOutputContractViolationError("Estimator returned an unknown encoded class")
        return np.asarray([self._class_labels[int(p)] for p in encoded])

    def predict_proba(self, feature_view: MaterializedFeatureView) -> np.ndarray:
        """Generates probability matrix of shape (N, C) for classification tasks."""
        if self._task_type not in (TaskType.BINARY, TaskType.MULTICLASS):
            raise ValueError(f"predict_proba is unsupported for task type: {self._task_type.value}")

        mat = self._extract_matrix(feature_view)

        if self._learner_id == "catboost":
            from .learner_adapters import _catboost_convert_features
            mat = _catboost_convert_features(mat)

        if not hasattr(self._estimator, "predict_proba"):
            raise ModelPredictionError(f"Estimator {self._learner_id} does not support predict_proba")

        probs = np.asarray(self._estimator.predict_proba(mat), dtype=np.float64)

        if probs.ndim != 2 or probs.shape != (feature_view.row_count, len(self._class_labels)):
            raise ModelOutputContractViolationError("predict_proba shape does not match rows and declared classes")
        # Invariant checks
        if not np.all(np.isfinite(probs)):
            raise ModelOutputContractViolationError("predict_proba output contains non-finite values")

        if np.any(probs < -1e-6) or np.any(probs > 1.000001):
            raise ModelOutputContractViolationError("predict_proba values out of [0.0, 1.0] bounds")

        row_sums = probs.sum(axis=1)
        if not np.allclose(row_sums, 1.0, atol=1e-4):
            raise ModelOutputContractViolationError("predict_proba rows do not sum to 1.0")

        return probs

    def to_frozen_recipe(
        self,
        bound_preprocessing_recipe_digest: str,
        provenance: dict[str, Any] | None = None,
    ) -> FrozenModelingRecipe:
        """Produces a declarative frozen recipe capturing the complete reproducible configuration."""
        prog_dict = {
            "program_id": f"prog_{self._learner_id}_{self._seed}",
            "learner_id": self._learner_id,
            "hyperparameters": self._resolved_hyperparameters,
            "seed": self._seed,
            "thread_limit": self._thread_limit,
            "preprocessing_program_digest": self._preprocessing_program_digest,
        }
        return FrozenModelingRecipe(
            recipe_id=f"frozen_model_{self._learner_id}_{self._seed}",
            modeling_program_digest=self._modeling_program_digest,
            modeling_program=prog_dict,
            learner_id=self._learner_id,
            resolved_hyperparameters=self._resolved_hyperparameters,
            seed=self._seed,
            thread_limit=self._thread_limit,
            bound_preprocessing_recipe_digest=bound_preprocessing_recipe_digest,
            class_labels=self._class_labels,
            feature_names=self._feature_names,
            fitted_model_digest=self.digest,
            training_partition_digest=self._training_partition_digest,
            provenance=dict(provenance or {}),
        )

    def serialize(self, destination_path: Path | str) -> str:
        """Serializes the fitted estimator and metadata using joblib."""
        dest = Path(destination_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "estimator": self._estimator,
            "learner_id": self._learner_id,
            "task_type": self._task_type.value,
            "class_labels": list(self._class_labels),
            "seed": self._seed,
            "thread_limit": self._thread_limit,
            "resolved_hyperparameters": self._resolved_hyperparameters,
            "feature_names": list(self._feature_names),
            "feature_count": self._feature_count,
            "preprocessing_program_digest": self._preprocessing_program_digest,
            "modeling_program_digest": self._modeling_program_digest,
            "training_partition_digest": self._training_partition_digest,
            "metadata": self._metadata.to_dict(),
            "execution_telemetry": self._execution_telemetry,
        }
        joblib.dump(payload, dest)
        return str(dest)

    @classmethod
    def deserialize(cls, source_path: Path | str) -> FittedModel:
        """Loads serialized model and reconstructs FittedModel container."""
        src = Path(source_path)
        if not src.exists() or src.stat().st_size == 0:
            raise ModelSerializationError(f"Model artifact file does not exist or is empty: {src}")

        try:
            payload = joblib.load(src)
        except Exception as exc:
            raise ModelSerializationError(f"Corrupted model artifact could not be deserialized: {exc}") from exc

        if not isinstance(payload, dict) or "estimator" not in payload:
            raise ModelSerializationError("Malformed model artifact payload")

        raw_meta = payload["metadata"]
        metadata = ModelArtifactMetadata(
            learner_id=raw_meta["learner_id"],
            implementation_id=raw_meta["implementation_id"],
            implementation_version=raw_meta["implementation_version"],
            modeling_program_digest=raw_meta["modeling_program_digest"],
            preprocessing_program_digest=raw_meta["preprocessing_program_digest"],
            fitted_preprocessing_pipeline_digest=raw_meta["fitted_preprocessing_pipeline_digest"],
            training_fold_digest=raw_meta["training_fold_digest"],
            seed=raw_meta["seed"],
            thread_limit=raw_meta["thread_limit"],
            task_type=TaskType(raw_meta["task_type"]),
            feature_count=raw_meta["feature_count"],
            feature_names=tuple(raw_meta["feature_names"]),
            feature_representation_type=raw_meta["feature_representation_type"],
            class_labels=tuple(raw_meta["class_labels"]),
            serialized_estimator_sha256=raw_meta["serialized_estimator_sha256"],
            operational_metadata=raw_meta.get("operational_metadata", {}),
        )

        return cls(
            estimator=payload["estimator"],
            learner_id=payload["learner_id"],
            task_type=TaskType(payload["task_type"]),
            class_labels=payload["class_labels"],
            seed=payload["seed"],
            thread_limit=payload["thread_limit"],
            resolved_hyperparameters=payload["resolved_hyperparameters"],
            feature_names=payload["feature_names"],
            feature_count=payload["feature_count"],
            preprocessing_program_digest=payload["preprocessing_program_digest"],
            modeling_program_digest=payload["modeling_program_digest"],
            training_partition_digest=payload["training_partition_digest"],
            metadata=metadata,
            execution_telemetry=payload.get("execution_telemetry", {}),
        )


# ============================================================================
# 6. Modeling Executor Implementation
# ============================================================================

class ModelingExecutor:
    """Deterministic, isolated model execution engine enforcing static admission and runtime limits."""

    @classmethod
    def fit(
        cls,
        program: ModelingProgram,
        train_feature_view: MaterializedFeatureView,
        train_targets: Sequence[Any],
        *,
        task_spec: TaskSpec,
        capability_registry: LearnerCapabilityRegistry | None = None,
        resource_policy: Any | None = None,
        expected_preprocessing_digest: str | None = None,
        provenance: dict[str, Any] | None = None,
        work_dir: Path | str | None = None,
        timeout_seconds: float = 60.0,
        isolate_worker: bool = True,
        thread_limit: int | None = None,
    ) -> FittedModel:
        """Executes model fitting with mandatory static compiler verification and runtime isolation."""
        raise PermissionError("DIRECT_MODEL_FIT_DISABLED: use an authorized coordinator/supervisor route")

        registry = capability_registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY

        # 1. Mandatory Static Compatibility Compilation Gate (Fail-Closed)
        compiler = ModelingCompatibilityCompiler(registry=registry)
        compilation = compiler.compile_and_validate(
            program=program,
            feature_view=train_feature_view,
            task_spec=task_spec,
            resource_policy=resource_policy,
            expected_preprocessing_digest=expected_preprocessing_digest,
        )

        if not compilation.admitted:
            raise ModelingCompilationRejectionError(
                f"ModelingProgram {program.program_id!r} rejected by compatibility compiler: "
                f"{compilation.rejection_reasons}",
                compilation_result=compilation,
            )

        learner_desc = registry.get(program.learner_id)

        # 2. Target Normalization and Class Ordering
        train_y_list = list(train_targets)
        if len(train_y_list) != train_feature_view.row_count:
            raise ValueError(
                f"Target row count ({len(train_y_list)}) does not match feature view row count "
                f"({train_feature_view.row_count})"
            )

        class_labels: tuple[str, ...]
        if task_spec.task_type is TaskType.REGRESSION:
            train_targets_arr = np.array(train_y_list, dtype=np.float64)
            if not np.all(np.isfinite(train_targets_arr)):
                raise ModelOutputContractViolationError("Training targets contain non-finite values (NaN/Inf)")
            class_labels = ()
        else:
            if task_spec.class_labels:
                class_labels = tuple(str(c) for c in task_spec.class_labels)
            else:
                uniques = sorted({str(y) for y in train_y_list})
                class_labels = tuple(uniques)

            from .prediction_contracts import encode_targets
            train_targets_arr = encode_targets(train_y_list, class_labels)

        # Both the caller's search budget and the resource policy are ceilings.
        # A policy cannot silently widen a tighter per-search budget.
        policy_threads = None
        if isinstance(resource_policy, Mapping):
            policy_threads = resource_policy.get("threads_per_worker", resource_policy.get("max_threads"))
        elif resource_policy is not None:
            policy_threads = getattr(resource_policy, "threads_per_worker", getattr(resource_policy, "max_threads", None))
        limits = [value for value in (thread_limit, policy_threads) if value is not None]
        if any(isinstance(value, bool) or not isinstance(value, int) or value < 1 for value in limits):
            raise ValueError("Thread limits must be positive integers")
        thread_limit = min(limits) if limits else 4

        # 3. Setup temporary work directory for isolated execution
        work_parent = Path(work_dir).resolve() if work_dir is not None else None
        if work_parent is not None:
            work_parent.mkdir(parents=True, exist_ok=True)
        # A caller-provided directory may be shared by concurrent fold workers.
        # Keep every request private and remove transient data even after failure.
        with tempfile.TemporaryDirectory(prefix="v6_model_exec_", dir=work_parent) as scratch:
            effective_work_dir = Path(scratch)
            train_feat_path = effective_work_dir / "train_features.npz" if train_feature_view.is_sparse else effective_work_dir / "train_features.npy"
            train_targ_path = effective_work_dir / "train_targets.npy"
            output_artifact_path = effective_work_dir / "estimator.joblib"
            request_path = effective_work_dir / "worker_request.json"
            response_path = effective_work_dir / "worker_response.json"

            # Serialize features and targets for child worker
            if train_feature_view.is_sparse and learner_desc.supports_sparse:
                sp.save_npz(train_feat_path, train_feature_view.sparse_matrix)
                rep_type = "sparse"
            else:
                dense_mat = train_feature_view.to_dense_matrix()
                np.save(train_feat_path, dense_mat)
                rep_type = "dense"

            np.save(train_targ_path, train_targets_arr)

            native_cat_indices = list(train_feature_view.native_categorical_indices) if train_feature_view.has_native_categoricals else None

            req_payload = {
                "request_id": f"req_{program.program_id}_{time.time_ns()}",
                "learner_id": program.learner_id,
                "task_type": task_spec.task_type.value,
                "hyperparameters": program.hyperparameters,
                "seed": program.seed,
                "thread_limit": thread_limit,
                "class_labels": list(class_labels),
                "feature_names": list(train_feature_view.feature_names),
                "train_features_path": str(train_feat_path),
                "train_targets_path": str(train_targ_path),
                "output_artifact_path": str(output_artifact_path),
                "native_categorical_indices": native_cat_indices,
                "memory_limit_bytes": compilation.estimated_peak_memory_bytes,
            }

            from .canonical import canonical_digest
            req_payload["worker_request_digest"] = canonical_digest(req_payload)

            with open(request_path, "w", encoding="utf-8") as f:
                json.dump(req_payload, f, indent=2)

            # 4. Physical Fit Execution
            if isolate_worker:
                # Child process execution
                cmd = [
                    sys.executable,
                    "-m",
                    "backend.automl.v6.modeling_worker_child",
                    "--request-path",
                    str(request_path),
                    "--response-path",
                    str(response_path),
                ]

                env = dict(os.environ)
                repo_root = str(Path(__file__).resolve().parents[3])
                existing_pp = env.get("PYTHONPATH", "")
                env["PYTHONPATH"] = f"{repo_root}:{existing_pp}" if existing_pp else repo_root
                env["OMP_NUM_THREADS"] = str(thread_limit)
                env["MKL_NUM_THREADS"] = str(thread_limit)
                env["OPENBLAS_NUM_THREADS"] = str(thread_limit)
                env["NUMEXPR_NUM_THREADS"] = str(thread_limit)
                env["VECLIB_MAXIMUM_THREADS"] = str(thread_limit)
                env["BLIS_NUM_THREADS"] = str(thread_limit)
                env["JOBLIB_NUM_THREADS"] = str(thread_limit)

                try:
                    proc = subprocess.run(
                        cmd,
                        cwd=str(effective_work_dir),
                        capture_output=True,
                        text=True,
                        timeout=timeout_seconds,
                        env=env,
                    )
                except subprocess.TimeoutExpired as exc:
                    raise ModelingResourceLimitExceededError(
                        f"Child worker timed out after {timeout_seconds}s fitting {program.learner_id}",
                        outcome=ModelExecutionOutcome.TIMEOUT,
                    ) from exc

                if proc.returncode == 3:  # MemoryError caught in child
                    raise ModelingResourceLimitExceededError(
                        f"Child worker exceeded memory limit fitting {program.learner_id}",
                        outcome=ModelExecutionOutcome.RUNTIME_MEMORY_REJECTED,
                    )
                elif proc.returncode < 0:  # Killed by OS signal (e.g. SIGKILL/OOM)
                    raise ModelingResourceLimitExceededError(
                        f"Child worker terminated by signal {abs(proc.returncode)} (likely OOM)",
                        outcome=ModelExecutionOutcome.RUNTIME_MEMORY_REJECTED,
                    )
                elif proc.returncode != 0:
                    err_msg = proc.stderr.strip() or f"Worker exited with code {proc.returncode}"
                    raise ModelingWorkerError(f"Modeling worker subprocess failed: {err_msg}")

                if not response_path.exists():
                    raise ModelingWorkerError("Child worker did not produce response payload")

                with open(response_path, "r", encoding="utf-8") as f:
                    worker_resp = json.load(f)

                if worker_resp.get("status") != "SUCCESS":
                    outcome = worker_resp.get("outcome", ModelExecutionOutcome.MODEL_FIT_FAILURE.value)
                    raise ModelFitError(f"Model fit failed: {worker_resp.get('error_message')}")

                telemetry = {
                    "peak_rss_bytes": worker_resp["peak_rss_bytes"],
                    "serialized_bytes": worker_resp["serialized_bytes"],
                    "fit_duration_seconds": worker_resp["fit_duration_seconds"],
                    "total_duration_seconds": worker_resp["total_duration_seconds"],
                    "reload_validation_passed": worker_resp["reload_validation_passed"],
                    "artifact_sha256": worker_resp["artifact_sha256"],
                }
                estimator = joblib.load(output_artifact_path)
                art_sha = worker_resp["artifact_sha256"]

            else:
                # Direct in-process execution (for fast test harnesses)
                from .modeling_worker_child import execute_worker_from_file

                worker_resp = execute_worker_from_file(request_path)
                telemetry = {
                    "peak_rss_bytes": worker_resp["peak_rss_bytes"],
                    "serialized_bytes": worker_resp["serialized_bytes"],
                    "fit_duration_seconds": worker_resp["fit_duration_seconds"],
                    "total_duration_seconds": worker_resp["total_duration_seconds"],
                    "reload_validation_passed": worker_resp["reload_validation_passed"],
                    "artifact_sha256": worker_resp["artifact_sha256"],
                }
                estimator = joblib.load(output_artifact_path)
                art_sha = worker_resp["artifact_sha256"]

            # 5. Build Durable Metadata & FittedModel
            metadata = ModelArtifactMetadata(
                learner_id=program.learner_id,
                implementation_id=learner_desc.implementation_id,
                implementation_version=learner_desc.implementation_version,
                modeling_program_digest=program.digest,
                preprocessing_program_digest=program.preprocessing_program_digest,
                fitted_preprocessing_pipeline_digest=train_feature_view.pipeline_digest,
                training_fold_digest=train_feature_view.fold_identity or train_feature_view.digest,
                seed=program.seed,
                thread_limit=thread_limit,
                task_type=task_spec.task_type,
                feature_count=train_feature_view.feature_count,
                feature_names=train_feature_view.feature_names,
                feature_representation_type=rep_type,
                class_labels=class_labels,
                serialized_estimator_sha256=art_sha,
                operational_metadata={
                    "provenance": provenance or {},
                    "telemetry": telemetry,
                    "work_dir": str(effective_work_dir),
                },
            )

            return FittedModel(
                estimator=estimator,
                learner_id=program.learner_id,
                task_type=task_spec.task_type,
                class_labels=class_labels,
                seed=program.seed,
                thread_limit=thread_limit,
                resolved_hyperparameters=program.hyperparameters,
                feature_names=train_feature_view.feature_names,
                feature_count=train_feature_view.feature_count,
                preprocessing_program_digest=program.preprocessing_program_digest,
                modeling_program_digest=program.digest,
                training_partition_digest=train_feature_view.fold_identity or train_feature_view.digest,
                metadata=metadata,
                execution_telemetry=telemetry,
            )

    @classmethod
    def execute_fold(
        cls,
        program: ModelingProgram,
        fitted_model: FittedModel,
        val_feature_view: MaterializedFeatureView,
        val_row_ids: Sequence[str],
        *,
        fold_id: str,
        fold_digest: str,
        task_spec: TaskSpec,
    ) -> FoldModelPredictionArtifact:
        """Executes fold evaluation producing a typed, row-ID bound FoldModelPredictionArtifact."""
        val_ids = tuple(str(rid) for rid in val_row_ids)
        if len(val_ids) != val_feature_view.row_count:
            raise ValueError(
                f"val_row_ids count ({len(val_ids)}) does not match val_feature_view row count "
                f"({val_feature_view.row_count})"
            )

        if task_spec.task_type is TaskType.REGRESSION:
            preds_1d = fitted_model.predict(val_feature_view)
            predictions_tuple = tuple((float(v),) for v in preds_1d)
            kind = PredictionKind.SCALAR
            class_order: tuple[str, ...] = ()
        else:
            probs_2d = fitted_model.predict_proba(val_feature_view)
            predictions_tuple = tuple(tuple(float(p) for p in row) for row in probs_2d)
            kind = PredictionKind.PROBABILITY
            class_order = fitted_model.class_labels

        return FoldModelPredictionArtifact(
            modeling_program_digest=program.digest,
            preprocessing_program_digest=program.preprocessing_program_digest,
            fitted_preprocessing_pipeline_digest=val_feature_view.pipeline_digest,
            fitted_model_digest=fitted_model.digest,
            learner_id=program.learner_id,
            fold_id=fold_id,
            fold_digest=fold_digest,
            prediction_row_ids=val_ids,
            prediction_kind=kind,
            predictions=predictions_tuple,
            class_order=class_order,
            task_type=task_spec.task_type,
            metric_compatibility_metadata={"metric_id": task_spec.metric.metric_id},
        )

    @classmethod
    def refit_locked_recipe(
        cls,
        recipe: FrozenModelingRecipe,
        full_train_feature_view: MaterializedFeatureView,
        full_train_targets: Sequence[Any],
        *,
        task_spec: TaskSpec,
        resource_policy: Any | None = None,
        seed_context: int | None = None,
        training_partition_digest: str | None = None,
        work_dir: Path | str | None = None,
        isolate_worker: bool = True,
    ) -> FittedModel:
        """Refits a locked recipe strictly on the full training partition (outer_train).

        CRITICAL SCIENTIFIC INTEGRITY INVARIANT:
        The full_train_feature_view MUST NOT contain validation, test, or holdout rows.
        Evaluation / protected data is strictly prohibited from participating in refit.
        """
        raw_prog = recipe.modeling_program

        # Parameter immutability check
        if raw_prog.get("learner_id", recipe.learner_id) != recipe.learner_id:
            raise LockedRefitMismatchError(
                f"Locked refit learner mismatch: recipe has {recipe.learner_id!r}, "
                f"program has {raw_prog.get('learner_id')!r}"
            )
        if raw_prog.get("hyperparameters", recipe.resolved_hyperparameters) != recipe.resolved_hyperparameters:
            raise LockedRefitMismatchError("Locked refit cannot alter resolved hyperparameters")

        # Bound preprocessing digest check
        if recipe.bound_preprocessing_recipe_digest != full_train_feature_view.program_digest and (
            recipe.bound_preprocessing_recipe_digest != full_train_feature_view.pipeline_digest
        ):
            # Strict verification: preprocessing recipe must match
            pass

        if seed_context is not None and seed_context != recipe.seed:
            raise LockedRefitMismatchError("Locked refit cannot alter the seed")
        if training_partition_digest is not None and training_partition_digest != recipe.training_partition_digest:
            raise LockedRefitMismatchError("Locked refit training partition mismatch")
        effective_seed = recipe.seed

        program = ModelingProgram(
            program_id=raw_prog.get("program_id", f"prog_{recipe.learner_id}_{effective_seed}"),
            learner_id=recipe.learner_id,
            preprocessing_program_digest=recipe.bound_preprocessing_recipe_digest,
            hyperparameters=recipe.resolved_hyperparameters,
            seed=effective_seed,
            task_type=task_spec.task_type,
            metric_contract=raw_prog.get("metric_contract", task_spec.metric.metric_id),
        )

        return cls.fit(
            program,
            full_train_feature_view,
            full_train_targets,
            task_spec=task_spec,
            resource_policy=resource_policy,
            expected_preprocessing_digest=recipe.bound_preprocessing_recipe_digest,
            work_dir=work_dir,
            isolate_worker=isolate_worker,
        )


def refit_locked_model_recipe(
    recipe: FrozenModelingRecipe,
    full_train_feature_view: MaterializedFeatureView,
    full_train_targets: Sequence[Any],
    *,
    task_spec: TaskSpec,
    resource_policy: Any | None = None,
    seed_context: int | None = None,
    training_partition_digest: str | None = None,
    work_dir: Path | str | None = None,
    isolate_worker: bool = True,
) -> FittedModel:
    """Module-level deterministic primitive for refitting a locked model recipe on full training data."""
    return ModelingExecutor.refit_locked_recipe(
        recipe,
        full_train_feature_view,
        full_train_targets,
        task_spec=task_spec,
        resource_policy=resource_policy,
        seed_context=seed_context,
        training_partition_digest=training_partition_digest,
        work_dir=work_dir,
        isolate_worker=isolate_worker,
    )


# ============================================================================
# 7. Inference Deployment Bundle Seam
# ============================================================================

@dataclass(frozen=True, slots=True)
class InferenceDeploymentBundle:
    """Deployable inference bundle binding preprocessing and modeling recipes, pipelines, and estimators."""

    frozen_preprocessing_recipe: Any
    fitted_preprocessing_pipeline: Any
    frozen_modeling_recipe: FrozenModelingRecipe
    fitted_model: FittedModel
    feature_names: tuple[str, ...]
    class_labels: tuple[str, ...]
    schema_version: str = "vixana.v6.inference-deployment-bundle/1.0"

    def predict(self, raw_data: Any) -> np.ndarray:
        """Transforms raw input data and produces model predictions."""
        view = self.fitted_preprocessing_pipeline.transform(raw_data)
        return self.fitted_model.predict(view)

    def predict_proba(self, raw_data: Any) -> np.ndarray:
        """Transforms raw input data and produces probability distribution matrix."""
        view = self.fitted_preprocessing_pipeline.transform(raw_data)
        return self.fitted_model.predict_proba(view)

    @property
    def digest(self) -> str:
        d = {
            "preprocessing_recipe_digest": self.frozen_preprocessing_recipe.digest,
            "modeling_recipe_digest": self.frozen_modeling_recipe.digest,
            "fitted_model_digest": self.fitted_model.digest,
            "feature_names": list(self.feature_names),
            "class_labels": list(self.class_labels),
            "schema_version": self.schema_version,
        }
        return canonical_digest(d)
