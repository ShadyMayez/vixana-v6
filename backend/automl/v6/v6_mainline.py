"""Production orchestrator for Vixana V6 Mainline Core V1.

Frozen implementation of V6_MAINLINE_CORE_V1:
- Independent of V5 orchestration (NO_V6_TO_V5_RUNTIME_FALLBACK).
- Deterministic native intake & column profiling.
- Conservative deterministic leakage audit.
- B0: Single CatBoost baseline (0 duplicate physical fits).
- B1: Four-learner CPU portfolio on raw canonical features.
- B2: Deterministic typed feature discovery (K=8) on frozen CatBoost anchor.
- Selected feature representation evaluation on 4-learner portfolio.
- Finalist selection strictly via V6_CORE_V1_FINALIST_SELECTION_POLICY.
- Dedicated locked refit on full outer_train.
- Touchless outer evaluation.
- Emits V6_DECISION_PROVENANCE_ARTIFACT_V1.
- Total logical learner fits: 17 (B0=0 extra, B1=4, B2_search=8, B2_portfolio=4, refit=1).
- Zero agent calls (B3 boundary). Zero loops (B4 boundary). Zero ensembles (B5 boundary).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from functools import wraps
from numbers import Real
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from sklearn.metrics import log_loss, mean_absolute_error, roc_auc_score, root_mean_squared_error

from .canonical import canonical_digest, to_primitive
from .authorization import ExecutionAuthorization, ExecutionGuard, WorkloadKind
from .contracts import (
    CONTRACT_SCHEMA_VERSION,
    FeatureValueType,
    MetricDirection,
    MetricSpec,
    PredictionBlock,
    PredictionKind,
    TaskSpec,
    TaskType,
)
from .feature_programs import (
    ColumnBinding,
    FeatureProgram,
    FeatureSchema,
    compute_program_static_cost,
)
from .gate6_authority import (
    ExecutionCommitment,
    Gate6AuthorizationError,
    Gate6ExecutionAuthority,
    PlannedFit,
    WorkloadAuthorization,
)
from .gate6_custody import DatasetRole, DatasetRoleAssignment, DevelopmentNestedSplitManifest
from .gate6_statistics import Gate6MetricEvidence
from .gate6_worker import (
    AttemptOutcome,
    RealWorkerFitRequest,
    ScriptedSubprocessCoordinator,
    WorkerExecutionMode,
    WorkerInputBundle,
    WorkerExecutionEvidence,
)
from .gate6_types import ExperimentSpecification, ProtectedAccess
from .stage3_b0_mainline_handoff import (
    B0CoreHandoff, validate_b0_planned_fits, validate_b0_probability_block,
)
from .v6_mainline_prediction_export import build_mainline_prediction_export

from .learner_adapters import (
    CatBoostLearnerAdapter,
    ExtraTreesLearnerAdapter,
    HistGradientBoostingLearnerAdapter,
    LogisticRegressionLearnerAdapter,
    resolve_learner_adapter,
)
from .v6_deterministic_feature_search import (
    DeterministicFeatureProgramGeneratorV1,
    execute_feature_program,
)
from .v6_mainline_contracts import (
    CandidateTierTag,
    RepresentationKind,
    SelectedFeatureRepresentation,
    V6DatasetProfile,
    V6DecisionProvenanceArtifact,
    V6LeakageAuditEvidence,
    V6MainlineCandidateEvidence,
    V6MainlineFinalist,
    V6MainlineRunResult,
    V6MainlinePredictionExport,
    V6MainlineState,
    V6ShiftMetadata,
)
from .v6_mainline_selection import (
    CORE_V1_MODEL_COMPLEXITY_TIEBREAK_ORDER,
    SELECTION_POLICY_IDENTITY,
    rank_candidates,
    select_finalist_candidate,
)


Gate6WorkerPool = ScriptedSubprocessCoordinator
_B0_PROCESS_RUN_LOCK = threading.Lock()


class V6MainlineError(Exception):
    """Base exception for V6 Mainline runtime errors."""


class UnsupportedMetricError(V6MainlineError):
    """Raised when an unsupported metric policy is requested."""


class LeakageDetectedError(V6MainlineError):
    """Raised when deterministic data leakage is detected."""


class InvalidStateTransitionError(V6MainlineError):
    """Raised when an authority-sensitive transition violation occurs."""


# Canonical metric mappings for Core V1
SUPPORTED_METRIC_MAPPINGS: dict[tuple[TaskType, str], MetricDirection] = {
    (TaskType.BINARY, "roc_auc"): MetricDirection.FAVOR_HIGHER,
    (TaskType.BINARY, "log_loss"): MetricDirection.FAVOR_LOWER,
    (TaskType.MULTICLASS, "log_loss"): MetricDirection.FAVOR_LOWER,
    (TaskType.REGRESSION, "rmse"): MetricDirection.FAVOR_LOWER,
    (TaskType.REGRESSION, "mae"): MetricDirection.FAVOR_LOWER,
}

CORE_V1_LEARNER_IDS: tuple[str, ...] = (
    "logistic_regression",
    "hist_gradient_boosting",
    "extra_trees",
    "catboost",
)


def get_core_v1_learner_ids(task_type: TaskType) -> tuple[str, ...]:
    """Returns the frozen Core V1 portfolio learner IDs for the given task type."""
    if task_type is TaskType.REGRESSION:
        return (
            "ridge_regression",
            "hist_gradient_boosting",
            "extra_trees",
            "catboost",
        )
    return (
        "logistic_regression",
        "hist_gradient_boosting",
        "extra_trees",
        "catboost",
    )


def validate_metric_mapping(task_type: TaskType, metric_id: str, direction: MetricDirection) -> None:
    """Validates that the requested task type and metric match the frozen Core V1 mapping."""
    key = (task_type, metric_id)
    if key not in SUPPORTED_METRIC_MAPPINGS:
        raise UnsupportedMetricError(
            f"Unsupported V6 metric mapping: {task_type.value} with {metric_id!r}. "
            f"Core V1 supports: {list(SUPPORTED_METRIC_MAPPINGS.keys())}"
        )
    expected_direction = SUPPORTED_METRIC_MAPPINGS[key]
    if direction is not expected_direction:
        raise UnsupportedMetricError(
            f"Metric direction mismatch for {metric_id}: expected {expected_direction.value}, got {direction.value}"
        )


def score_predictions_deterministic(
    metric_spec: MetricSpec,
    task_type: TaskType,
    y_true: Sequence[Any],
    predictions: Sequence[Sequence[float]],
    class_order: Sequence[str],
) -> float:
    """Computes primary metric score deterministically."""
    validate_metric_mapping(task_type, metric_spec.metric_id, metric_spec.direction)
    if len(y_true) != len(predictions):
        raise ValueError("y_true and predictions row count mismatch")
    if len(y_true) == 0:
        raise ValueError("cannot score empty predictions")

    values = np.asarray(predictions, dtype=float)
    expected_width = 1 if task_type is TaskType.REGRESSION else len(class_order)
    if values.shape != (len(y_true), expected_width):
        raise ValueError("prediction shape does not match task and class order")
    if not np.isfinite(values).all():
        raise ValueError("predictions must be finite")
    encoded_targets = None
    if task_type is not TaskType.REGRESSION:
        labels = [str(label) for label in class_order]
        if len(labels) < 2 or len(set(labels)) != len(labels):
            raise ValueError("classification requires unique class labels")
        label_indices = {label: i for i, label in enumerate(labels)}
        try:
            encoded_targets = [label_indices[str(y)] for y in y_true]
        except KeyError as exc:
            raise ValueError("target label absent from class order") from exc
        if (values < 0).any() or (values > 1).any() or not np.allclose(values.sum(axis=1), 1.0):
            raise ValueError("invalid probability predictions")

    if metric_spec.metric_id == "roc_auc":
        if task_type is not TaskType.BINARY:
            raise UnsupportedMetricError("roc_auc is only supported for binary classification")
        # Ensure positive class probability is extracted
        pos_class_idx = 1 if len(class_order) == 2 else 0
        y_score = [row[pos_class_idx] for row in predictions]
        # Binarize y_true
        pos_label = class_order[pos_class_idx]
        y_bin = [1 if str(y) == str(pos_label) else 0 for y in y_true]
        return float(roc_auc_score(y_bin, y_score))

    if metric_spec.metric_id == "log_loss":
        y_prob = np.array(predictions)
        # Clip to prevent log(0)
        eps = 1e-15
        y_prob = np.clip(y_prob, eps, 1.0 - eps)
        # Normalize rows
        y_prob = y_prob / y_prob.sum(axis=1, keepdims=True)
        return float(log_loss(encoded_targets, y_prob, labels=list(range(len(class_order)))))

    if metric_spec.metric_id == "rmse":
        y_pred = [row[0] for row in predictions]
        y_actual = [float(v) for v in y_true]
        return float(root_mean_squared_error(y_actual, y_pred))

    if metric_spec.metric_id == "mae":
        y_pred = [row[0] for row in predictions]
        y_actual = [float(v) for v in y_true]
        return float(mean_absolute_error(y_actual, y_pred))

    raise UnsupportedMetricError(f"unsupported metric scoring kernel: {metric_spec.metric_id}")


def _exclusive_mainline_run(method: Any) -> Any:
    """Keep mutable coordinator state owned by one run at a time."""
    @wraps(method)
    def run(self: Any, *args: Any, **kwargs: Any) -> Any:
        if not self._run_lock.acquire(blocking=False):
            raise V6MainlineError("This mainline orchestrator is already running")
        b0_lock_acquired = False
        slot_reservation = None
        try:
            if kwargs.get("b0_handoff") is not None:
                b0_lock_acquired = _B0_PROCESS_RUN_LOCK.acquire(blocking=False)
                if not b0_lock_acquired:
                    raise V6MainlineError("credit-g B0 requires serial Mainline execution")
                if self._worker_pool is None or type(kwargs.get("execution_commitment")) is not ExecutionCommitment:
                    raise V6MainlineError("credit-g B0 requires a registered protected execution slot")
                slot_reservation = self._worker_pool.reserve_serial_slot(kwargs["execution_commitment"])
                slot_reservation.__enter__()
            return method(self, *args, **kwargs)
        except Exception:
            self._state = V6MainlineState.FAILED
            self._record_event("RUN_FAILED", {"run_id": kwargs.get("run_id")})
            raise
        finally:
            try:
                if slot_reservation is not None:
                    slot_reservation.__exit__(None, None, None)
            finally:
                if b0_lock_acquired:
                    _B0_PROCESS_RUN_LOCK.release()
                self._run_lock.release()
    return run


def _resolve_authorized_run_seed(
    authorization: WorkloadAuthorization,
    b0_handoff: B0CoreHandoff | None,
) -> int:
    """Use only a B0-derived seed or one unambiguous registered fit seed."""
    if b0_handoff is not None:
        return b0_handoff.derived_seed
    seeds = {fit.seed for fit in authorization.planned_fits}
    if len(seeds) != 1:
        raise V6MainlineError("pipeline requires one explicit seed bound by every registered planned fit")
    return next(iter(seeds))


class V6MainlineOrchestrator:
    """Primary production entry point for V6 Mainline Core V1.

    Coordinates deterministic services across the frozen 12-state pipeline.
    Does NOT call learner .fit() directly. Coordinates via verified adapters and worker boundaries.
    """

    def __init__(
        self,
        *,
        worker_pool: Gate6WorkerPool | None = None,
        feature_generator: DeterministicFeatureProgramGeneratorV1 | None = None,
    ) -> None:
        self._worker_pool = worker_pool
        self._owns_worker_pool = worker_pool is None
        self._run_lock = threading.Lock()
        self._feature_generator = feature_generator or DeterministicFeatureProgramGeneratorV1()
        self._state = V6MainlineState.INTAKE
        self._logical_fits = 0
        self._child_worker_fits = 0
        self._coordinator_fits = 0
        self._observed_events: list[dict[str, Any]] = []
        self._search_preprocessing_pipeline: Any | None = None
        self._locked_preprocessing_pipeline: Any | None = None
        self._frozen_preprocessing_recipe: Any | None = None
        self._preprocessing_search_result: Any | None = None
        self._locked_refit_worker_result: tuple[WorkerExecutionEvidence, RealWorkerFitRequest, PlannedFit] | None = None
        self._b0_handoff: B0CoreHandoff | None = None

    @property
    def current_state(self) -> V6MainlineState:
        return self._state

    @property
    def logical_fit_count(self) -> int:
        return self._logical_fits

    @property
    def child_worker_fit_count(self) -> int:
        return self._child_worker_fits

    @property
    def coordinator_fit_count(self) -> int:
        return self._coordinator_fits

    @property
    def worker_pool(self) -> ScriptedSubprocessCoordinator:
        if self._worker_pool is None:
            raise V6MainlineError("Mainline requires an externally registered Gate 6 worker pool")
        return self._worker_pool

    @property
    def observed_events(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._observed_events)

    @property
    def search_preprocessing_pipeline(self) -> Any:
        return self._search_preprocessing_pipeline

    @property
    def locked_preprocessing_pipeline(self) -> Any:
        return self._locked_preprocessing_pipeline

    @property
    def frozen_preprocessing_recipe(self) -> Any:
        return self._frozen_preprocessing_recipe

    @property
    def preprocessing_search_result(self) -> Any:
        return self._preprocessing_search_result

    def _record_event(self, event_name: str, payload: dict[str, Any]) -> None:
        self._observed_events.append({
            "event": event_name,
            "timestamp": time.time(),
            "payload": payload,
        })

    @_exclusive_mainline_run
    def run_pipeline(
        self,
        *,
        run_id: str,
        task_spec: TaskSpec,
        split_manifest: DevelopmentNestedSplitManifest,
        role_assignment: DatasetRoleAssignment,
        authorization: WorkloadAuthorization,
        execution_commitment: ExecutionCommitment | None = None,
        experiment_specification: ExperimentSpecification | None = None,
        base_authorization: ExecutionAuthorization | None = None,
        b0_handoff: B0CoreHandoff | None = None,
        source_identity: str,
        features: Mapping[str, Sequence[Any]],
        targets: Sequence[Any],
        row_ids: Sequence[str],
        work_dir: Path | None = None,
        preprocessing_program: Any | None = None,
        enable_deterministic_preprocessing_search: bool = False,
        preprocessing_search_config: Any | None = None,
    ) -> V6MainlineRunResult:
        """Executes the full V6 Mainline Core V1 pipeline."""
        degraded_reasons: list[str] = []
        self._logical_fits = 0
        self._child_worker_fits = 0
        self._coordinator_fits = 0
        self._observed_events.clear()
        self._search_preprocessing_pipeline = None
        self._locked_preprocessing_pipeline = None
        self._frozen_preprocessing_recipe = None
        self._preprocessing_search_result = None
        self._locked_refit_worker_result = None
        self._b0_handoff = None
        if self._owns_worker_pool:
            self._worker_pool = None

        # No preprocessing fit, output directory, or worker input can precede
        # this registered-authority check. An in-memory fixture is insufficient.
        if (self._worker_pool is None
                or type(self._worker_pool) is not ScriptedSubprocessCoordinator
                or type(self._worker_pool.authority) is not Gate6ExecutionAuthority
                or type(task_spec) is not TaskSpec
                or type(split_manifest) is not DevelopmentNestedSplitManifest
                or type(role_assignment) is not DatasetRoleAssignment
                or type(authorization) is not WorkloadAuthorization
                or type(execution_commitment) is not ExecutionCommitment
                or type(experiment_specification) is not ExperimentSpecification
                or type(base_authorization) is not ExecutionAuthorization):
            raise V6MainlineError("registered production Gate 6 handoff is required")
        commitment = execution_commitment
        policy = self._worker_pool.policy
        if (experiment_specification.digest != authorization.experiment_specification_digest
                or experiment_specification.digest != commitment.experiment_specification_digest
                or experiment_specification.resource_policy_digest != policy.digest
                or source_identity not in experiment_specification.architecture_identities
                or f"openml_task_{getattr(split_manifest, 'openml_task_id', -1)}" not in experiment_specification.task_manifest_ids
                or split_manifest.split_id not in experiment_specification.split_manifest_ids
                or any(fit.task_manifest_digest != split_manifest.task_manifest_digest
                       or fit.split_manifest_digest != split_manifest.digest
                       for fit in authorization.planned_fits)):
            raise V6MainlineError("Gate 6 experiment, source, task, split or policy identity differs")
        decision = ExecutionGuard().require(
            WorkloadKind.REAL_FIT, base_authorization, run_id=run_id,
            scope_digest=experiment_specification.digest,
        )
        if commitment.base_authorization_decision_id != decision.decision_id:
            raise V6MainlineError("base authorization decision differs from registered commitment")
        self._worker_pool.authority.require_registered_real_handoff(
            authorization=authorization, commitment=commitment, policy=policy,
        )
        if split_manifest.openml_task_id == 168757:
            if b0_handoff is None or type(b0_handoff) is not B0CoreHandoff:
                raise V6MainlineError("credit-g B0 requires explicit approved seed and resource handoff")
            b0_handoff.validate(task_spec=task_spec, split=split_manifest, policy=policy)
            b0_handoff.require_current(
                now_unix_ms=int(time.time() * 1000),
                minimum_remaining_ms=int(policy.batch_wall_seconds * 1000),
            )
            declared = dict(experiment_specification.policy_identities)
            if (declared.get("b0_seed_approval") != b0_handoff.seed_approval_digest
                    or declared.get("b0_resource_approval") != b0_handoff.resource_approval_digest
                    or declared.get("b0_positive_class_approval") != b0_handoff.positive_class_approval_digest
                    or declared.get("b0_handoff") != b0_handoff.digest
                    or declared.get("b0_dataset_admission") != b0_handoff.dataset_admission_digest
                    or declared.get("b0_official_split") != b0_handoff.official_split_digest
                    or declared.get("worker") != "gate6_real_worker_child/1.0"
                    or authorization.network_allowed
                    or authorization.live_ollama_capability_digest is not None
                    or authorization.protected_access is ProtectedAccess.NONE):
                raise V6MainlineError("B0 approvals, worker, protected scope or seed lineage differ")
            validate_b0_planned_fits(authorization.planned_fits, b0_handoff.derived_seed)
            if enable_deterministic_preprocessing_search or preprocessing_program is not None:
                raise V6MainlineError("credit-g B0 raw preprocessing proposal forbids fitted preprocessing")
            usable_seconds = policy.batch_wall_seconds - policy.finalization_reserve_seconds
            if len(authorization.planned_fits) * policy.per_attempt_wall_seconds > usable_seconds:
                raise V6MainlineError("credit-g B0 cannot fund all 17 attempts inside the complete slot")
            self._worker_pool.authority.begin_registered_batch(
                authorization=authorization, commitment=commitment, policy=policy,
            )
            self._b0_handoff = b0_handoff
        elif b0_handoff is not None:
            raise V6MainlineError("B0 handoff cannot authorize a different task")
        run_seed = _resolve_authorized_run_seed(authorization, b0_handoff)

        # ====================================================================
        # STAGE 1: INTAKE
        # ====================================================================
        self._state = V6MainlineState.INTAKE
        self._record_event("INTAKE_BEGIN", {"run_id": run_id, "task_id": task_spec.task_id})

        # Dataset role verification
        if role_assignment.role is not DatasetRole.DEVELOPMENT:
            self._state = V6MainlineState.FAILED
            raise V6MainlineError(f"Mainline requires DEVELOPMENT dataset role, got {role_assignment.role}")
        if role_assignment.digest != split_manifest.dataset_role_assignment_digest:
            raise V6MainlineError("dataset role assignment differs from authorized split")

        # Metric mapping verification
        validate_metric_mapping(task_spec.task_type, task_spec.metric.metric_id, task_spec.metric.direction)

        # Split and row integrity
        all_row_ids = tuple(row_ids)
        if not all_row_ids or not features or len(targets) != len(all_row_ids) or any(
            len(values) != len(all_row_ids) for values in features.values()
        ):
            self._state = V6MainlineState.FAILED
            raise V6MainlineError("Intake requires nonempty, row-aligned features and targets")
        if len(set(all_row_ids)) != len(all_row_ids):
            self._state = V6MainlineState.FAILED
            raise V6MainlineError("Duplicate row IDs detected in intake")

        inner_fit_ids = split_manifest.inner_fit_row_ids
        inner_val_ids = split_manifest.inner_search_validation_row_ids
        outer_train_ids = split_manifest.outer_train_row_ids
        outer_eval_ids = split_manifest.outer_evaluation_row_ids

        # Ensure split rows are subsets of provided data
        row_id_set = set(all_row_ids)
        if not set(outer_train_ids).issubset(row_id_set) or not set(outer_eval_ids).issubset(row_id_set):
            self._state = V6MainlineState.FAILED
            raise V6MainlineError("Split manifest rows do not belong to the provided dataset")

        # Row indices mapping
        row_index_map = {rid: i for i, rid in enumerate(all_row_ids)}

        # Extract partitions
        def get_sub_data(target_ids: Sequence[str]) -> tuple[dict[str, list[Any]], list[Any]]:
            indices = [row_index_map[rid] for rid in target_ids]
            sub_feat = {col: [features[col][idx] for idx in indices] for col in features}
            sub_y = [targets[idx] for idx in indices]
            return sub_feat, sub_y

        inner_fit_feat, inner_fit_y = get_sub_data(inner_fit_ids)
        inner_val_feat, inner_val_y = get_sub_data(inner_val_ids)
        outer_train_feat, outer_train_y = get_sub_data(outer_train_ids)
        outer_eval_feat, outer_eval_y = get_sub_data(outer_eval_ids)
        if b0_handoff is not None:
            if any(label is not None for label in outer_eval_y):
                raise V6MainlineError("B0 held-out truth must remain with the independent custodian")
            if any(str(label) not in b0_handoff.class_order for label in outer_train_y):
                raise V6MainlineError("B0 training labels differ from admitted source class order")

        # ====================================================================
        # STAGE 2: PROFILE & DETERMINISTIC LEAKAGE AUDIT
        # ====================================================================
        self._state = V6MainlineState.PROFILED
        self._record_event("PROFILE_BEGIN", {"run_id": run_id})

        # Build Dataset Profile
        feature_names = tuple(sorted(features.keys()))
        def is_numeric_column(values: Sequence[Any]) -> bool:
            return all(v is None or (isinstance(v, Real) and not isinstance(v, (bool, np.bool_))) for v in values)

        numeric_columns = {col for col in feature_names if is_numeric_column(inner_fit_feat[col])}
        numeric_count = len(numeric_columns)
        categorical_count = len(feature_names) - numeric_count
        missingness = {col: sum(1 for v in outer_train_feat[col] if v is None or (isinstance(v, Real) and not math.isfinite(v))) for col in feature_names}
        constant_cols = tuple(col for col in feature_names if len(set(outer_train_feat[col])) <= 1)

        # Target distribution
        target_counts = Counter(str(y) for y in outer_train_y)
        target_dist: dict[str, int | float] = dict(sorted(target_counts.items()))

        profile = V6DatasetProfile(
            row_count=len(outer_train_ids),
            feature_count=len(feature_names),
            numeric_count=numeric_count,
            categorical_count=categorical_count,
            missingness_counts=missingness,
            target_cardinality=len(target_dist),
            target_distribution=target_dist,
            constant_columns=constant_cols,
            duplicate_feature_names=(),
            high_cardinality_columns=tuple(col for col in feature_names if len(set(outer_train_feat[col])) > 100),
            dataset_digest=getattr(split_manifest, "snapshot_manifest_digest", getattr(split_manifest, "dataset_snapshot_digest", "0" * 64)),
            split_digest=split_manifest.digest,
        )

        shift_metadata = V6ShiftMetadata(
            numeric_summary_digest=canonical_digest({"numeric_count": numeric_count}),
            categorical_cardinality_digest=canonical_digest({"categorical_count": categorical_count}),
            missingness_profile_digest=canonical_digest(missingness),
            schema_digest=canonical_digest(list(feature_names)),
        )

        # Deterministic Leakage Checks
        target_in_predictors = task_spec.target_column in feature_names
        exact_copy = False
        target_str = [str(t) for t in outer_train_y]
        for col in feature_names:
            col_str = [str(v) for v in outer_train_feat[col]]
            if col_str == target_str:
                exact_copy = True
                break

        train_eval_overlap = bool(set(outer_train_ids) & set(outer_eval_ids))
        outer_eval_in_search = bool((set(inner_fit_ids) | set(inner_val_ids)) & set(outer_eval_ids))

        violations: list[str] = []
        if target_in_predictors:
            violations.append("TARGET_COLUMN_IN_PREDICTORS")
        if exact_copy:
            violations.append("EXACT_TARGET_COPY_DETECTED")
        if train_eval_overlap:
            violations.append("TRAIN_EVAL_ROW_OVERLAP")
        if outer_eval_in_search:
            violations.append("OUTER_EVAL_ROWS_IN_SEARCH")

        leakage_passed = len(violations) == 0
        leakage_evidence = V6LeakageAuditEvidence(
            passed=leakage_passed,
            target_in_predictors=target_in_predictors,
            exact_target_copy=exact_copy,
            deterministic_target_recoding=False,
            train_eval_row_overlap=train_eval_overlap,
            outer_eval_in_search=outer_eval_in_search,
            target_in_feature_program_inputs=False,
            violation_details=tuple(violations),
        )

        if not leakage_passed:
            self._state = V6MainlineState.FAILED
            self._record_event("LEAKAGE_REJECTED", {"violations": violations})
            raise LeakageDetectedError(f"Deterministic leakage detected: {violations}")

        # Build FeatureSchema
        schema_bindings = []
        for col in feature_names:
            v_type = FeatureValueType.NUMERIC if col in numeric_columns else FeatureValueType.CATEGORICAL
            schema_bindings.append(ColumnBinding(column_id=col, value_type=v_type))
        feature_schema = FeatureSchema(
            schema_id=f"schema_{task_spec.task_id}",
            columns=tuple(schema_bindings),
            dataset_digest=getattr(split_manifest, "snapshot_manifest_digest", getattr(split_manifest, "dataset_snapshot_digest", "0" * 64)),
            protected_columns=(task_spec.target_column,) if task_spec.target_column in feature_names else (),
        )

        # ====================================================================
        # STAGE 3: SEARCH_AUTHORIZED
        # ====================================================================
        self._state = V6MainlineState.SEARCH_AUTHORIZED
        auth_id = getattr(authorization, "workload_authorization_id", getattr(authorization, "authorization_id", "auth"))
        self._record_event("AUTHORITY_VALIDATED", {
            "authorization_id": auth_id,
            "user_authorized": authorization.user_authorized,
            "digest": authorization.digest,
        })

        if not authorization.user_authorized:
            self._state = V6MainlineState.FAILED
            raise V6MainlineError("Workload authorization is not user authorized")

        if work_dir is not None:
            run_work_dir = Path(work_dir).resolve()
        elif os.environ.get("VIXANA_GATE_WORK_DIR"):
            run_work_dir = Path(os.environ["VIXANA_GATE_WORK_DIR"]).resolve() / f"v6_run_{run_id}"
        elif os.environ.get("TMPDIR"):
            run_work_dir = Path(os.environ["TMPDIR"]).resolve() / f"v6_run_{run_id}"
        else:
            from .physical_fit_execution_root_registry import active_registry_ledger_path
            reg_ledger = active_registry_ledger_path()
            if reg_ledger is not None:
                run_work_dir = reg_ledger.parent / f"v6_run_{run_id}"
            else:
                run_work_dir = Path("backend/runs").resolve() / f"v6_run_{run_id}"
        run_work_dir.mkdir(parents=True, exist_ok=True)
        # A caller may reuse its output root. Keep each run's receipts and
        # worker artifacts separate instead of deleting prior evidence.
        run_work_dir = Path(tempfile.mkdtemp(prefix="mainline_", dir=run_work_dir))

        ledger_dir = self._worker_pool.authority.ledger.directory
        if ledger_dir is None:
            raise V6MainlineError("durable Gate 6 registration receipts disappeared")

        self._record_event("COMMITMENT_SEALED", {
            "commitment_id": commitment.commitment_id,
            "commitment_digest": commitment.digest,
            "planned_attempt_count": len(commitment.planned_attempt_ids),
        })

        planned_fits_by_id = {f.planned_fit_id: f for f in authorization.planned_fits}

        # ====================================================================
        # STAGE 4: BASELINE_PORTFOLIO (B1 & B0)
        # ====================================================================
        self._state = V6MainlineState.BASELINE_PORTFOLIO
        raw_candidates: list[V6MainlineCandidateEvidence] = []

        # Fit categorical vocabularies on the training partition, then replay them.
        def category_mappings(train_features: Mapping[str, Sequence[Any]]) -> dict[str, dict[str, float]]:
            return {
                col: {cat: float(i + 1) for i, cat in enumerate(sorted({str(v) for v in train_features[col] if v is not None}))}
                for col in feature_names if col not in numeric_columns
            }

        search_categories = category_mappings(inner_fit_feat)

        def to_matrix(feat_dict: Mapping[str, Sequence[Any]], mappings: dict[str, dict[str, float]]) -> np.ndarray:
            cols_data = []
            for col in feature_names:
                raw_vals = feat_dict[col]
                if col in numeric_columns:
                    col_floats = [
                        float(v) if v is not None and not (isinstance(v, Real) and not math.isfinite(v)) else 0.0
                        for v in raw_vals
                    ]
                else:
                    cat_to_id = mappings[col]
                    col_floats = [cat_to_id.get(str(v), 0.0) if v is not None else 0.0 for v in raw_vals]
                cols_data.append(col_floats)
            return np.column_stack(cols_data) if cols_data else np.empty((len(next(iter(feat_dict.values()))), 0))

        if preprocessing_program is not None:
            from .preprocessing_executor import PreprocessingExecutor
            search_pipeline = PreprocessingExecutor.fit(
                preprocessing_program,
                inner_fit_feat,
                resource_policy=self._worker_pool.policy if self._worker_pool else None,
                seed=run_seed,
                training_partition_digest=split_manifest.digest,
                split_identity=split_manifest.digest,
                fold_identity="inner_fit",
            )
            inner_fit_view = search_pipeline.transform(inner_fit_feat, split_identity=split_manifest.digest, fold_identity="inner_fit")
            inner_val_view = search_pipeline.transform(inner_val_feat, split_identity=split_manifest.digest, fold_identity="inner_val")
            inner_fit_X_raw = inner_fit_view.to_dense_matrix()
            inner_val_X_raw = inner_val_view.to_dense_matrix()
            self._search_preprocessing_pipeline = search_pipeline
        elif enable_deterministic_preprocessing_search:
            from .dataset_processing_profile import build_dataset_processing_profile
            from .preprocessing_executor import PreprocessingExecutor
            from .preprocessing_search import PreprocessingSearchEngine

            # Build development profile strictly on outer_train
            dev_profile = build_dataset_processing_profile(outer_train_feat, target_column=None)
            search_engine = PreprocessingSearchEngine()
            search_res = search_engine.search(
                dev_profile,
                outer_train_feat,
                outer_train_ids,
                outer_train_y,
                task_type=task_spec.task_type,
                metric_name=task_spec.metric.metric_id,
                metric_direction=task_spec.metric.direction,
                class_order=task_spec.class_labels or None,
                seed=run_seed,
                resource_policy=self._worker_pool.policy if self._worker_pool else None,
            )
            self._preprocessing_search_result = search_res

            # If survivors selected, select top survivor as active preprocessing program
            if search_res.survivors:
                active_program = search_res.survivors[0].program
                preprocessing_program = active_program
                search_pipeline = PreprocessingExecutor.fit(
                    active_program,
                    inner_fit_feat,
                    resource_policy=self._worker_pool.policy if self._worker_pool else None,
                    seed=run_seed,
                    training_partition_digest=split_manifest.digest,
                    split_identity=split_manifest.digest,
                    fold_identity="inner_fit",
                )
                inner_fit_view = search_pipeline.transform(inner_fit_feat, split_identity=split_manifest.digest, fold_identity="inner_fit")
                inner_val_view = search_pipeline.transform(inner_val_feat, split_identity=split_manifest.digest, fold_identity="inner_val")
                inner_fit_X_raw = inner_fit_view.to_dense_matrix()
                inner_val_X_raw = inner_val_view.to_dense_matrix()
                self._search_preprocessing_pipeline = search_pipeline
            else:
                inner_fit_X_raw = to_matrix(inner_fit_feat, search_categories)
                inner_val_X_raw = to_matrix(inner_val_feat, search_categories)
        else:
            inner_fit_X_raw = to_matrix(inner_fit_feat, search_categories)
            inner_val_X_raw = to_matrix(inner_val_feat, search_categories)

        search_feature_names = (
            self._search_preprocessing_pipeline.output_feature_names
            if self._search_preprocessing_pipeline is not None else feature_names
        )

        # Coordinate mappings for raw portfolio
        raw_coords = {
            "logistic_regression": "raw_logistic_regression_eval",
            "ridge_regression": "raw_ridge_regression_eval",
            "hist_gradient_boosting": "raw_hist_gradient_boosting_eval",
            "extra_trees": "raw_extra_trees_eval",
            "catboost": "raw_catboost_eval",
        }

        task_learner_ids = get_core_v1_learner_ids(task_spec.task_type)
        for learner_id in task_learner_ids:
            coord_name = raw_coords[learner_id]
            cand = self._execute_candidate_fit(
                coordinate_name=coord_name,
                learner_id=learner_id,
                representation_id="RAW_CANONICAL_FEATURE_VIEW",
                representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
                feature_program_digest=None,
                tier_tags=(CandidateTierTag.B0, CandidateTierTag.B1) if learner_id == "catboost" else (CandidateTierTag.B1,),
                train_X=inner_fit_X_raw,
                train_y=inner_fit_y,
                train_row_ids=inner_fit_ids,
                eval_X=inner_val_X_raw,
                eval_y=inner_val_y,
                eval_row_ids=inner_val_ids,
                feature_names=search_feature_names,
                task_spec=task_spec,
                split_manifest=split_manifest,
                commitment=commitment,
                planned_fit=planned_fits_by_id.get(coord_name),
                run_work_dir=run_work_dir,
                seed=run_seed,
            )
            raw_candidates.append(cand)
            self._logical_fits += 1

        self._record_event("BASELINE_PORTFOLIO_COMPLETE", {
            "candidate_count": len(raw_candidates),
            "b0_duplicate_fits": 0,
        })

        # ====================================================================
        # STAGE 5: DETERMINISTIC_FEATURE_SEARCH (B2 Search on CatBoost Anchor)
        # ====================================================================
        self._state = V6MainlineState.DETERMINISTIC_FEATURE_SEARCH
        yield_result = self._feature_generator.generate_candidates(
            schema=feature_schema,
            inner_fit_features=inner_fit_feat,
            inner_fit_targets=inner_fit_y,
            task_type=task_spec.task_type,
            target_k=8,
        )

        feature_programs = yield_result.programs
        evaluated_feature_candidates: list[tuple[float, FeatureProgram, Gate6MetricEvidence]] = []
        anchor_search_candidates: list[V6MainlineCandidateEvidence] = []

        if len(feature_programs) < 8:
            degraded_reasons.append(f"DETERMINISTIC_FEATURE_YIELD_INCOMPLETE (yielded K={len(feature_programs)})")

        for k, prog in enumerate(feature_programs):
            coord_name = f"feature_anchor_search_{k}"
            # Transform inner_fit and inner_val
            try:
                new_col_fit = execute_feature_program(prog, feature_schema, inner_fit_ids, inner_fit_feat, self._feature_generator.grammar_policy)
                new_col_val = execute_feature_program(prog, feature_schema, inner_val_ids, inner_val_feat, self._feature_generator.grammar_policy)
                trans_fit_X = np.column_stack([inner_fit_X_raw, new_col_fit])
                trans_val_X = np.column_stack([inner_val_X_raw, new_col_val])

                cand = self._execute_candidate_fit(
                    coordinate_name=coord_name,
                    learner_id="catboost",
                    representation_id=f"FEATURE_PROGRAM_{prog.program_id}",
                    representation_kind=RepresentationKind.SELECTED_FEATURE_VIEW,
                    feature_program_digest=prog.digest,
                    tier_tags=(CandidateTierTag.B2,),
                    train_X=trans_fit_X,
                    train_y=inner_fit_y,
                    train_row_ids=inner_fit_ids,
                    eval_X=trans_val_X,
                    eval_y=inner_val_y,
                    eval_row_ids=inner_val_ids,
                    feature_names=list(search_feature_names) + [prog.program_id],
                    task_spec=task_spec,
                    split_manifest=split_manifest,
                    commitment=commitment,
                    planned_fit=planned_fits_by_id.get(coord_name),
                    run_work_dir=run_work_dir,
                    seed=run_seed,
                )
                self._logical_fits += 1
                anchor_search_candidates.append(cand)
                if cand.is_valid and cand.metric_value is not None:
                    evaluated_feature_candidates.append((cand.metric_value, prog, cand))
            except (V6MainlineError, Gate6AuthorizationError, PermissionError):
                raise
            except Exception as exc:
                self._record_event("FEATURE_CANDIDATE_FAILED", {"program_id": prog.program_id, "error": str(exc)})

        # Select Best Feature Representation
        selected_representation: SelectedFeatureRepresentation
        best_program: FeatureProgram | None = None

        if evaluated_feature_candidates:
            # Sort according to primary metric direction
            def sort_key_prog(item: tuple[float, FeatureProgram, Any]) -> tuple[float, int, str]:
                score, p, c = item
                cost = compute_program_static_cost(p, self._feature_generator.grammar_policy, self._feature_generator.cost_policy)
                metric_order = -score if task_spec.metric.direction is MetricDirection.FAVOR_HIGHER else score
                return (metric_order, cost.total_cost, p.digest)

            evaluated_feature_candidates.sort(key=sort_key_prog)
            best_score, best_program, best_cand = evaluated_feature_candidates[0]
            best_cost = compute_program_static_cost(best_program, self._feature_generator.grammar_policy, self._feature_generator.cost_policy)

            selected_representation = SelectedFeatureRepresentation(
                representation_id=f"SELECTED_{best_program.program_id}",
                feature_program_id=best_program.program_id,
                feature_program_digest=best_program.digest,
                static_cost=best_cost.total_cost,
                anchor_score=best_score,
                anchor_metric_evidence_digest=best_cand.metric_evidence_digest,
                status="SELECTED_DETERMINISTIC_PROGRAM",
                evaluated_k=len(feature_programs),
            )
        else:
            selected_representation = SelectedFeatureRepresentation(
                representation_id="RAW_CANONICAL_FEATURE_VIEW",
                feature_program_id=None,
                feature_program_digest=None,
                static_cost=0,
                anchor_score=None,
                anchor_metric_evidence_digest=None,
                status="RAW_FALLBACK_DEGRADED",
                evaluated_k=len(feature_programs),
            )
            degraded_reasons.append("DEGRADED_FEATURE_SEARCH (no valid feature candidates)")

        # ====================================================================
        # STAGE 6: MODEL_PORTFOLIO_EVALUATION (B2 Transformed Portfolio)
        # ====================================================================
        self._state = V6MainlineState.MODEL_PORTFOLIO_EVALUATION
        transformed_candidates: list[V6MainlineCandidateEvidence] = []

        if best_program is not None:
            # Compute transformed matrices
            new_col_fit = execute_feature_program(best_program, feature_schema, inner_fit_ids, inner_fit_feat, self._feature_generator.grammar_policy)
            new_col_val = execute_feature_program(best_program, feature_schema, inner_val_ids, inner_val_feat, self._feature_generator.grammar_policy)
            trans_fit_X = np.column_stack([inner_fit_X_raw, new_col_fit])
            trans_val_X = np.column_stack([inner_val_X_raw, new_col_val])

            trans_coords = {
                "logistic_regression": "trans_logistic_regression_eval",
                "ridge_regression": "trans_ridge_regression_eval",
                "hist_gradient_boosting": "trans_hist_gradient_boosting_eval",
                "extra_trees": "trans_extra_trees_eval",
                "catboost": "trans_catboost_eval",
            }

            for learner_id in task_learner_ids:
                coord_name = trans_coords[learner_id]
                cand = self._execute_candidate_fit(
                    coordinate_name=coord_name,
                    learner_id=learner_id,
                    representation_id=selected_representation.representation_id,
                    representation_kind=RepresentationKind.SELECTED_FEATURE_VIEW,
                    feature_program_digest=best_program.digest,
                    tier_tags=(CandidateTierTag.B2,),
                    train_X=trans_fit_X,
                    train_y=inner_fit_y,
                    train_row_ids=inner_fit_ids,
                    eval_X=trans_val_X,
                    eval_y=inner_val_y,
                    eval_row_ids=inner_val_ids,
                    feature_names=list(search_feature_names) + [best_program.program_id],
                    task_spec=task_spec,
                    split_manifest=split_manifest,
                    commitment=commitment,
                    planned_fit=planned_fits_by_id.get(coord_name),
                    run_work_dir=run_work_dir,
                    seed=run_seed,
                )
                transformed_candidates.append(cand)
                self._logical_fits += 1

        # ====================================================================
        # STAGE 7: FINALIST_FROZEN
        # ====================================================================
        self._state = V6MainlineState.FINALIST_FROZEN
        candidate_pool = tuple(raw_candidates + transformed_candidates)
        winner = select_finalist_candidate(candidate_pool, expected_metric=task_spec.metric)

        finalist = V6MainlineFinalist(
            finalist_id=f"finalist_{run_id}_{winner.candidate_id}",
            candidate_evidence=winner,
            learner_id=winner.learner_id,
            representation_id=winner.representation_id,
            configuration={"learner_id": winner.learner_id, "seed": run_seed},
            metric_policy=task_spec.metric,
            split_digest=split_manifest.digest,
            source_identity=source_identity,
            selection_policy_identity=SELECTION_POLICY_IDENTITY,
        )
        self._record_event("FINALIST_FROZEN", {"finalist_id": finalist.finalist_id, "winner": winner.candidate_id})

        # ====================================================================
        # STAGE 8 & 9: REFIT_COMMITTED & LOCKED_REFIT
        # ====================================================================
        self._state = V6MainlineState.REFIT_COMMITTED
        self._record_event("REFIT_COMMITTED", {"finalist_id": finalist.finalist_id})

        self._state = V6MainlineState.LOCKED_REFIT
        if preprocessing_program is not None:
            from .preprocessing_executor import PreprocessingExecutor
            # LOCKED REFIT: Refit selected recipe ONLY on full outer_train_feat!
            # Under NO circumstances may outer_eval participate in fit!
            locked_refit_pipeline = PreprocessingExecutor.fit(
                preprocessing_program,
                outer_train_feat,
                resource_policy=self._worker_pool.policy if self._worker_pool else None,
                seed=run_seed,
                training_partition_digest=split_manifest.digest,
                split_identity=split_manifest.digest,
                fold_identity="outer_train",
            )
            outer_train_view = locked_refit_pipeline.transform(outer_train_feat, split_identity=split_manifest.digest, fold_identity="outer_train")
            outer_eval_view = locked_refit_pipeline.transform(outer_eval_feat, split_identity=split_manifest.digest, fold_identity="outer_eval")
            outer_train_X = outer_train_view.to_dense_matrix()
            outer_eval_X = outer_eval_view.to_dense_matrix()
            self._locked_preprocessing_pipeline = locked_refit_pipeline
            self._frozen_preprocessing_recipe = locked_refit_pipeline.to_frozen_recipe(
                source_profile_digest=profile.digest,
                provenance={"run_id": run_id, "finalist_id": finalist.finalist_id},
            )
        else:
            refit_categories = category_mappings(outer_train_feat)
            outer_train_X = to_matrix(outer_train_feat, refit_categories)
            outer_eval_X = to_matrix(outer_eval_feat, refit_categories)

        if winner.representation_kind is RepresentationKind.SELECTED_FEATURE_VIEW and best_program is not None:
            new_col_train = execute_feature_program(best_program, feature_schema, outer_train_ids, outer_train_feat, self._feature_generator.grammar_policy)
            new_col_eval = execute_feature_program(best_program, feature_schema, outer_eval_ids, outer_eval_feat, self._feature_generator.grammar_policy)
            outer_train_X = np.column_stack([outer_train_X, new_col_train])
            outer_eval_X = np.column_stack([outer_eval_X, new_col_eval])

        refit_feat_names = list(
            self._locked_preprocessing_pipeline.output_feature_names
            if self._locked_preprocessing_pipeline is not None else feature_names
        ) + (
            [best_program.program_id]
            if winner.representation_kind is RepresentationKind.SELECTED_FEATURE_VIEW and best_program is not None
            else []
        )
        refit_candidate = self._execute_candidate_fit(
            coordinate_name="finalist_refit_eval",
            learner_id=winner.learner_id,
            representation_id=winner.representation_id,
            representation_kind=winner.representation_kind,
            feature_program_digest=winner.feature_program_digest,
            tier_tags=winner.tier_tags,
            train_X=outer_train_X,
            train_y=outer_train_y,
            train_row_ids=outer_train_ids,
            eval_X=outer_eval_X,
            eval_y=outer_eval_y,
            eval_row_ids=outer_eval_ids,
            feature_names=refit_feat_names,
            task_spec=task_spec,
            split_manifest=split_manifest,
            commitment=commitment,
            planned_fit=planned_fits_by_id.get("finalist_refit_eval"),
            run_work_dir=run_work_dir,
            seed=run_seed,
            score_eval=b0_handoff is None,
        )
        self._logical_fits += 1
        if not refit_candidate.is_valid:
            degraded_reasons.append(f"LOCKED_REFIT_FAILED: {refit_candidate.failure_reason}")

        outer_prediction_export: V6MainlinePredictionExport | None = None
        if refit_candidate.is_valid:
            if self._locked_refit_worker_result is None:
                raise V6MainlineError("locked refit returned no authenticated worker prediction evidence")
            worker_evidence, worker_request, refit_planned_fit = self._locked_refit_worker_result
            outer_prediction_export = build_mainline_prediction_export(
                authority=self._worker_pool.authority,
                evidence=worker_evidence, request=worker_request,
                planned_fit=refit_planned_fit, task_spec=task_spec,
                expected_train_row_ids=tuple(outer_train_ids),
                expected_row_ids=tuple(outer_eval_ids), finalist_id=finalist.finalist_id,
                policy=policy,
                authorization=authorization, commitment=commitment,
                comparator=b0_handoff.comparator if b0_handoff is not None else "V6_MAINLINE_CORE_V1",
                positive_class=(b0_handoff.positive_class if b0_handoff is not None
                                else (str(task_spec.class_labels[1]) if len(task_spec.class_labels) == 2 else None)),
            )
            if b0_handoff is not None:
                validate_b0_probability_block(
                    outer_prediction_export.block, row_ids=tuple(outer_eval_ids),
                    class_order=b0_handoff.class_order,
                    positive_class=b0_handoff.positive_class,
                )

        # ====================================================================
        # STAGE 10: EVALUATED (Touchless Outer Evaluation)
        # ====================================================================
        self._state = V6MainlineState.EVALUATED
        outer_metric_evidence: Gate6MetricEvidence | None = None
        if b0_handoff is None and refit_candidate.is_valid and refit_candidate.metric_value is not None:
            outer_metric_evidence = Gate6MetricEvidence(
                metric_evidence_id=f"ev_outer_{run_id}",
                task_version_id=task_spec.task_id,
                task_manifest_digest=split_manifest.task_manifest_digest,
                split_manifest_digest=split_manifest.digest,
                dataset_role_assignment_digest=role_assignment.digest,
                dataset_role=DatasetRole.DEVELOPMENT,
                arm_id="V6_MAINLINE_CORE_V1",
                execution_receipt_digest=refit_candidate.digest,
                prediction_block_digest=(outer_prediction_export.block.digest
                                         if outer_prediction_export is not None else ("0" * 64)),
                target_block_digest=canonical_digest(list(outer_eval_y)),
                metric_spec_digest=task_spec.metric.digest,
                metric_id=task_spec.metric.metric_id,
                metric_direction=task_spec.metric.direction,
                repetition_index=0,
                seed=run_seed,
                metric_value=refit_candidate.metric_value,
            )

        # ====================================================================
        # STAGE 11: REPORT_FROZEN
        # ====================================================================
        self._state = V6MainlineState.REPORT_FROZEN

        provenance = V6DecisionProvenanceArtifact(
            run_id=run_id,
            task_id=task_spec.task_id,
            metric_id=task_spec.metric.metric_id,
            metric_direction=task_spec.metric.direction,
            raw_candidates=tuple(raw_candidates),
            deterministic_feature_programs=tuple({"id": p.program_id, "digest": p.digest} for p in feature_programs),
            feature_candidate_rejections=yield_result.candidate_rejections,
            selected_feature_representation=selected_representation,
            transformed_candidates=tuple(transformed_candidates),
            finalist_ranking_inputs=tuple(c.candidate_id for c in rank_candidates(
                candidate_pool, expected_metric=task_spec.metric)),
            winning_candidate=winner,
            selection_policy_identity=SELECTION_POLICY_IDENTITY,
            degraded_states=tuple(degraded_reasons),
            resource_summary={
                "total_logical_fits": self._logical_fits,
                "raw_fits": len(raw_candidates),
                "feature_search_fits": len(anchor_search_candidates),
                "transformed_fits": len(transformed_candidates),
                "refit_fits": 1,
            },
            outer_evaluation_evidence=outer_metric_evidence.to_primitive() if hasattr(outer_metric_evidence, "to_primitive") else to_primitive(outer_metric_evidence),
            diagnostics={
                "target_distribution": target_dist,
                "profile_row_count": len(outer_train_ids),
                "receipt_directory": str(ledger_dir),
                "independent_metric_pending": b0_handoff is not None,
            },
        )
        if task_spec.task_type is TaskType.REGRESSION:
            regression_provenance = {}
            for cand in list(raw_candidates) + list(anchor_search_candidates) + list(transformed_candidates) + [refit_candidate]:
                ad_cls = resolve_learner_adapter(cand.learner_id)
                inst = ad_cls(learner_id=cand.learner_id, task_type=TaskType.REGRESSION)
                regression_provenance[cand.candidate_id] = {
                    "coordinate": cand.candidate_id,
                    "learner_id": cand.learner_id,
                    "adapter_identity": ad_cls.__name__,
                    "concrete_estimator_class": inst.concrete_estimator_class,
                }
            provenance.diagnostics["regression_estimator_provenance"] = regression_provenance

        # Close batch if ready in coordinator authority
        if self._worker_pool is not None:
            try:
                batch_stop = self._worker_pool.close_batch_if_ready(commitment=commitment)
                provenance.diagnostics["authority_batch_closed"] = batch_stop is not None
                if batch_stop is None:
                    self._record_event("BATCH_NOT_CLOSED", {"commitment_digest": commitment.digest})
            except Exception as exc:
                self._record_event("BATCH_FINALIZATION_FAILED", {"error_type": type(exc).__name__})
                raise V6MainlineError("Authority batch finalization failed") from exc

        # ====================================================================
        # STAGE 12: external validation handoff or terminal failure
        # ====================================================================
        if b0_handoff is not None:
            timing = self._worker_pool.authority.get_batch_timing(commitment)
            if timing is None or time.monotonic() > timing.batch_deadline_monotonic:
                raise V6MainlineError("credit-g B0 complete-slot deadline expired before finalization")
        outcome_available = (outer_prediction_export is not None if b0_handoff is not None
                             else outer_metric_evidence is not None)
        if not outcome_available:
            final_state = V6MainlineState.FAILED
        elif degraded_reasons:
            final_state = V6MainlineState.DEGRADED
        elif b0_handoff is not None:
            final_state = V6MainlineState.PENDING_EXTERNAL_VALIDATION
        else:
            final_state = V6MainlineState.COMPLETE
        self._state = final_state

        return V6MainlineRunResult(
            status=final_state.value,
            state=final_state,
            finalist=finalist,
            outer_metric_evidence=outer_metric_evidence,
            outer_prediction_block=outer_prediction_export.block if outer_prediction_export is not None else None,
            outer_prediction_export=outer_prediction_export,
            decision_provenance=provenance,
            logical_fit_count=self._logical_fits,
            agent_request_count=0,
            ensemble_fit_count=0,
            loop_round_count=0,
            degraded_reasons=tuple(degraded_reasons),
            preprocessing_search_result=self._preprocessing_search_result,
            independent_metric_pending=b0_handoff is not None,
        )

    def _execute_candidate_fit(
        self,
        *,
        coordinate_name: str,
        learner_id: str,
        representation_id: str,
        representation_kind: RepresentationKind,
        feature_program_digest: str | None,
        tier_tags: tuple[CandidateTierTag, ...],
        train_X: np.ndarray,
        train_y: Sequence[Any],
        train_row_ids: Sequence[str],
        eval_X: np.ndarray,
        eval_y: Sequence[Any],
        eval_row_ids: Sequence[str],
        feature_names: Sequence[str],
        task_spec: TaskSpec,
        split_manifest: DevelopmentNestedSplitManifest,
        commitment: ExecutionCommitment,
        planned_fit: PlannedFit | None,
        run_work_dir: Path,
        seed: int,
        score_eval: bool = True,
    ) -> V6MainlineCandidateEvidence:
        """Executes one learner fit/evaluation via dedicated child worker subprocess."""
        if self._worker_pool is None or planned_fit is None:
            raise V6MainlineError("candidate fit requires a registered, enumerated Gate 6 fit")
        if self._b0_handoff is not None:
            timing = self._worker_pool.authority.get_batch_timing(commitment)
            if timing is None or coordinate_name not in commitment.planned_attempt_ids:
                raise V6MainlineError("credit-g B0 fit lacks complete-slot timing")
            remaining_fits = len(commitment.planned_attempt_ids) - commitment.planned_attempt_ids.index(coordinate_name)
            if (time.monotonic() + remaining_fits * self._worker_pool.policy.per_attempt_wall_seconds
                    > timing.usable_attempt_deadline_monotonic):
                raise V6MainlineError("credit-g B0 remaining slot cannot reserve every fit and locked refit")
        thread_limit = self._worker_pool.policy.cpu_threads
        if (commitment.resource_execution_policy_digest != self._worker_pool.policy.digest
                or seed != planned_fit.seed):
            raise V6MainlineError("candidate seed or worker policy differs from authorized fit")
        adapter_cls = resolve_learner_adapter(learner_id)
        temp_adapter = adapter_cls(seed=seed, thread_limit=thread_limit, task_type=task_spec.task_type)
        config_digest = temp_adapter.configuration_digest
        estimator_cfg = temp_adapter.configuration
        if (planned_fit.planned_fit_id != coordinate_name
                or planned_fit.learner_id != learner_id
                or planned_fit.adapter_contract_digest != config_digest
                or planned_fit.estimator_configuration_digest != canonical_digest(estimator_cfg)
                or planned_fit.task_manifest_digest != split_manifest.task_manifest_digest
                or planned_fit.split_manifest_digest != split_manifest.digest):
            raise V6MainlineError("candidate worker identity or configuration differs from approved planned fit")

        attempt_work_dir = (run_work_dir / f"attempt_{coordinate_name}").resolve()
        attempt_work_dir.mkdir(parents=True, exist_ok=True)

        train_targets = (
            tuple(float(y) for y in train_y)
            if task_spec.task_type is TaskType.REGRESSION
            else tuple(str(y) if isinstance(y, str) else int(y) for y in train_y)
        )
        bundle = WorkerInputBundle(
            bundle_id=f"bundle_{coordinate_name}",
            dataset_role=DatasetRole.DEVELOPMENT,
            train_row_ids=tuple(train_row_ids),
            train_features=tuple(tuple(float(v) for v in row) for row in train_X),
            train_targets=train_targets,
            eval_row_ids=tuple(eval_row_ids),
            eval_features=tuple(tuple(float(v) for v in row) for row in eval_X),
            feature_names=tuple(feature_names),
            task_type=task_spec.task_type,
        )
        bundle_path = attempt_work_dir / "input_bundle.json"
        bundle_digest = bundle.to_file(bundle_path)

        output_artifact_path = attempt_work_dir / f"artifact_{coordinate_name}.joblib"
        prediction_output_path = attempt_work_dir / f"pred_{coordinate_name}.json"
        eval_row_digest = hashlib.sha256(json.dumps(list(eval_row_ids)).encode("utf-8")).hexdigest()

        expected_prediction_kind = (
            PredictionKind.SCALAR
            if task_spec.task_type is TaskType.REGRESSION
            else PredictionKind.PROBABILITY
        )
        expected_class_order = (
            ()
            if task_spec.task_type is TaskType.REGRESSION
            else tuple(str(c) for c in task_spec.class_labels)
        )

        real_req = RealWorkerFitRequest(
            attempt_id=f"att_{coordinate_name}",
            planned_fit_id=coordinate_name,
            execution_commitment_digest=commitment.digest,
            learner_id=learner_id,
            adapter_contract_digest=config_digest,
            estimator_configuration=estimator_cfg,
            estimator_configuration_digest=canonical_digest(estimator_cfg),
            task_manifest_digest=split_manifest.task_manifest_digest,
            split_manifest_digest=split_manifest.digest,
            seed=seed,
            thread_limit=thread_limit,
            input_bundle_path=str(bundle_path),
            input_bundle_digest=bundle_digest,
            output_artifact_path=str(output_artifact_path),
            prediction_output_path=str(prediction_output_path),
            expected_prediction_kind=expected_prediction_kind,
            expected_class_order=expected_class_order,
            evaluation_row_ids_digest=eval_row_digest,
            launch_nonce="",
            work_dir=str(attempt_work_dir),
        )

        t_wall_start = time.perf_counter()
        t_cpu_start = time.process_time()

        evidence = self._worker_pool.execute(
            commitment=commitment,
            planned_action_id=coordinate_name,
            artifact_path=output_artifact_path,
            work_dir=attempt_work_dir,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=real_req,
            planned_fit=planned_fit,
        )

        t_wall_end = time.perf_counter()
        t_cpu_end = time.process_time()

        # Emit real worker lifecycle events
        self._record_event("COORDINATE_CONSUMED", {
            "coordinate": coordinate_name,
            "planned_fit_id": coordinate_name,
        })
        self._record_event("LAUNCH_INTENT", {
            "coordinate": coordinate_name,
            "attempt_id": evidence.started_receipt.attempt_id if evidence.started_receipt else "",
            "nonce": evidence.started_receipt.launch_nonce if evidence.started_receipt else "",
        })
        self._record_event("WORKER_SPAWN", {
            "coordinate": coordinate_name,
            "attempt_id": evidence.started_receipt.attempt_id if evidence.started_receipt else "",
            "pid": evidence.started_receipt.physical_identity.worker_pid if evidence.started_receipt and evidence.started_receipt.physical_identity else None,
        })
        self._record_event("WORKER_HANDSHAKE", {
            "coordinate": coordinate_name,
            "attempt_id": evidence.started_receipt.attempt_id if evidence.started_receipt else "",
            "status": "HANDSHAKE_OK",
        })
        if evidence.milestones and evidence.milestones.fit_start_monotonic is not None:
            self._record_event("FIT_BEGIN", {
                "coordinate": coordinate_name,
                "timestamp": evidence.milestones.fit_start_monotonic,
            })
        if evidence.milestones and evidence.milestones.fit_end_monotonic is not None:
            self._record_event("FIT_END", {
                "coordinate": coordinate_name,
                "timestamp": evidence.milestones.fit_end_monotonic,
            })
        self._record_event("PREDICTION_BEGIN", {
            "coordinate": coordinate_name,
            "timestamp": evidence.milestones.fit_end_monotonic if evidence.milestones else None,
        })
        if evidence.milestones and evidence.milestones.predict_end_monotonic is not None:
            self._record_event("PREDICTION_END", {
                "coordinate": coordinate_name,
                "timestamp": evidence.milestones.predict_end_monotonic,
            })
        if evidence.milestones and evidence.milestones.serialize_end_monotonic is not None:
            self._record_event("ARTIFACT_SERIALIZED", {
                "coordinate": coordinate_name,
                "artifact_digest": evidence.artifact_digest,
            })
        if (
            evidence.reload_verification is not None
            and evidence.reload_verification.comparison_passed
        ):
            self._record_event("RELOAD_VERIFIED", {
                "coordinate": coordinate_name,
                "passed": True,
                "reload_prediction_digest": evidence.reload_verification.reload_prediction_digest,
            })
        self._record_event("CHILD_EXIT", {
            "coordinate": coordinate_name,
            "exit_code": evidence.worker_exit_code,
        })
        self._record_event("ARTIFACT_ACCEPTED_OR_REJECTED", {
            "coordinate": coordinate_name,
            "accepted": evidence.outcome == AttemptOutcome.COMPLETED,
            "reason_code": evidence.reason_code,
        })

        if evidence.outcome != AttemptOutcome.COMPLETED:
            return V6MainlineCandidateEvidence(
                candidate_id=coordinate_name,
                learner_id=learner_id,
                learner_config_digest=config_digest,
                representation_id=representation_id,
                representation_kind=representation_kind,
                feature_program_digest=feature_program_digest,
                split_digest=split_manifest.digest,
                execution_identity=f"exec_{coordinate_name}",
                prediction_evidence_digest=None,
                metric_evidence_digest=None,
                metric_id=task_spec.metric.metric_id,
                metric_direction=task_spec.metric.direction,
                metric_value=None,
                cpu_seconds=float(t_cpu_end - t_cpu_start),
                wall_seconds=float(t_wall_end - t_wall_start),
                peak_rss_bytes=evidence.resource_observation.peak_rss_bytes if evidence.resource_observation else None,
                is_valid=False,
                tier_tags=tier_tags,
                failure_reason=f"WORKER_EXECUTION_FAILED:{evidence.reason_code}",
            )

        block = evidence.prediction_block
        if (not evidence.fit_called or block is None or evidence.prediction_digest is None
                or evidence.prediction_path != str(prediction_output_path)
                or hashlib.sha256(prediction_output_path.read_bytes()).hexdigest() != evidence.prediction_digest
                or block.row_ids != tuple(eval_row_ids)
                or block.class_order != expected_class_order
                or block.prediction_kind is not expected_prediction_kind
                or evidence.resource_observation is None
                or evidence.resource_observation.configured_threads != thread_limit
                or evidence.resource_observation.wall_seconds > self._worker_pool.policy.per_attempt_wall_seconds
                or (evidence.resource_observation.peak_rss_bytes is not None
                    and evidence.resource_observation.peak_rss_bytes > self._worker_pool.policy.memory_threshold_bytes)):
            raise V6MainlineError("completed worker evidence differs from authorized request or resource policy")
        self._child_worker_fits += 1
        pred_values = block.values
        class_order = block.class_order
        if coordinate_name == "finalist_refit_eval":
            self._locked_refit_worker_result = (evidence, real_req, planned_fit)

        if not score_eval:
            if coordinate_name != "finalist_refit_eval":
                raise V6MainlineError("only the locked B0 refit may export unscored predictions")
            return V6MainlineCandidateEvidence(
                candidate_id=coordinate_name, learner_id=learner_id,
                learner_config_digest=config_digest, representation_id=representation_id,
                representation_kind=representation_kind,
                feature_program_digest=feature_program_digest, split_digest=split_manifest.digest,
                execution_identity=f"exec_{coordinate_name}",
                prediction_evidence_digest=evidence.prediction_digest,
                metric_evidence_digest=None, metric_id=task_spec.metric.metric_id,
                metric_direction=task_spec.metric.direction, metric_value=None,
                cpu_seconds=float(t_cpu_end - t_cpu_start),
                wall_seconds=float(t_wall_end - t_wall_start),
                peak_rss_bytes=evidence.resource_observation.peak_rss_bytes,
                is_valid=True, tier_tags=tier_tags, failure_reason=None,
            )

        # Score predictions
        classes = class_order if class_order else task_spec.class_labels
        y_eval_scored = eval_y
        if classes and isinstance(classes[0], str) and eval_y and not isinstance(eval_y[0], str):
            y_eval_scored = [str(y) for y in eval_y]
        elif classes and not isinstance(classes[0], str) and eval_y and isinstance(eval_y[0], str):
            classes = tuple(str(c) for c in classes)

        score = score_predictions_deterministic(
            metric_spec=task_spec.metric,
            task_type=task_spec.task_type,
            y_true=y_eval_scored,
            predictions=pred_values,
            class_order=classes,
        )

        pred_digest = evidence.prediction_digest
        metric_digest = canonical_digest({
            "metric_id": task_spec.metric.metric_id,
            "score": score,
            "coordinate": coordinate_name,
        })

        return V6MainlineCandidateEvidence(
            candidate_id=coordinate_name,
            learner_id=learner_id,
            learner_config_digest=config_digest,
            representation_id=representation_id,
            representation_kind=representation_kind,
            feature_program_digest=feature_program_digest,
            split_digest=split_manifest.digest,
            execution_identity=f"exec_{coordinate_name}",
            prediction_evidence_digest=pred_digest,
            metric_evidence_digest=metric_digest,
            metric_id=task_spec.metric.metric_id,
            metric_direction=task_spec.metric.direction,
            metric_value=score,
            cpu_seconds=float(t_cpu_end - t_cpu_start),
            wall_seconds=float(t_wall_end - t_wall_start),
            peak_rss_bytes=evidence.resource_observation.peak_rss_bytes if evidence.resource_observation else None,
            is_valid=True,
            tier_tags=tier_tags,
            failure_reason=None,
        )
