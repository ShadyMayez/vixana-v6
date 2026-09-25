"""Gate 6 statistical plans and method-agnostic evidence custody."""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from enum import Enum

import numpy
import scipy
from scipy.optimize import brentq
from scipy.stats import nct as student_nct
from scipy.stats import t as student_t

from .canonical import canonical_digest
from .contracts import (
    MetricDirection,
    MetricSpec,
    PredictionBlock,
    PredictionKind,
)
from .gate6_authority import AttemptOutcome, FitAttemptReceipt
from .gate6_datasets import DatasetRoleAssignment, SplitManifest, TaskManifest
from .gate6_worker import WorkerExecutionEvidence
from .metrics import TargetBlock, score_predictions
from .gate6_types import (
    ClaimScope,
    DatasetRole,
    ExperimentalTier,
    require_digest,
    require_identity,
    require_unique,
)


class HypothesisIntent(str, Enum):
    SUPERIORITY = "SUPERIORITY"
    NON_INFERIORITY = "NON_INFERIORITY"
    EQUIVALENCE = "EQUIVALENCE"


class MdeAvailability(str, Enum):
    AVAILABLE_EMPIRICAL = "AVAILABLE_EMPIRICAL"
    AVAILABLE_ASSUMPTION_DEPENDENT = "AVAILABLE_ASSUMPTION_DEPENDENT"
    UNAVAILABLE = "UNAVAILABLE"


class EffectScaleId(str, Enum):
    SYMMETRIC_RELATIVE_EFFECT_V1 = "SYMMETRIC_RELATIVE_EFFECT/v1"


class StatisticalMethodOutcome(str, Enum):
    VALID = "VALID"
    METHOD_ASSUMPTIONS_UNSATISFIED = "METHOD_ASSUMPTIONS_UNSATISFIED"
    INCOMPLETE_EVIDENCE = "INCOMPLETE_EVIDENCE"
    NUMERICAL_ERROR = "NUMERICAL_ERROR"
    EVALUATION_ERROR = "EVALUATION_ERROR"


@dataclass(frozen=True, slots=True)
class StatisticalEvaluationPlan:
    plan_id: str
    hypothesis_intent: HypothesisIntent
    metric_id: str
    metric_direction: str
    experimental_unit: str
    pairing_policy_digest: str
    within_task_aggregation_digest: str
    across_task_method_id: str
    method_config_digest: str
    uncertainty_method: str
    confidence_level: float
    alpha: float
    practical_effect_threshold: float
    noninferiority_or_equivalence_margin: float | None
    hypothesis_family_id: str
    multiplicity_method: str
    missing_result_policy_digest: str
    required_assumptions: tuple[str, ...]
    power_target: float
    mde_availability: MdeAvailability
    mde_value: float | None
    mde_variance_source: str | None
    mde_assumptions: tuple[str, ...]
    effect_scale_id: EffectScaleId = EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
    schema_version: str = "vixana.v6.statistical-plan/1.1"

    def __post_init__(self) -> None:
        for value, name in (
            (self.plan_id, "plan_id"),
            (self.metric_id, "metric_id"),
            (self.metric_direction, "metric_direction"),
            (self.experimental_unit, "experimental_unit"),
            (self.across_task_method_id, "across_task_method_id"),
            (self.uncertainty_method, "uncertainty_method"),
            (self.hypothesis_family_id, "hypothesis_family_id"),
            (self.multiplicity_method, "multiplicity_method"),
        ):
            require_identity(value, name)
        if self.experimental_unit != "TASK_VERSION":
            raise ValueError("Gate 6 default top-level unit is TASK_VERSION")
        for value, name in (
            (self.pairing_policy_digest, "pairing_policy_digest"),
            (self.within_task_aggregation_digest, "within_task_aggregation_digest"),
            (self.method_config_digest, "method_config_digest"),
            (self.missing_result_policy_digest, "missing_result_policy_digest"),
        ):
            require_digest(value, name)
        if not isinstance(self.effect_scale_id, EffectScaleId):
            try:
                object.__setattr__(
                    self, "effect_scale_id", EffectScaleId(self.effect_scale_id)
                )
            except (ValueError, TypeError):
                raise ValueError(f"unsupported effect scale: {self.effect_scale_id}")
        if not 0 < self.alpha < 1 or not 0 < self.confidence_level < 1:
            raise ValueError("alpha and confidence level must be in (0, 1)")
        if not 0 < self.power_target < 1:
            raise ValueError("power target must be in (0, 1)")
        if not math.isfinite(self.practical_effect_threshold):
            raise ValueError("practical threshold must be finite")
        margin_required = self.hypothesis_intent in {
            HypothesisIntent.NON_INFERIORITY,
            HypothesisIntent.EQUIVALENCE,
        }
        if margin_required != (self.noninferiority_or_equivalence_margin is not None):
            raise ValueError("non-inferiority/equivalence margin does not match intent")
        if self.noninferiority_or_equivalence_margin is not None:
            if not math.isfinite(self.noninferiority_or_equivalence_margin):
                raise ValueError("comparison margin must be finite")
        require_unique(self.required_assumptions, "required_assumptions")
        require_unique(self.mde_assumptions, "mde_assumptions")
        if self.mde_availability is MdeAvailability.UNAVAILABLE:
            if self.mde_value is not None or self.mde_variance_source is not None:
                raise ValueError("unavailable MDE cannot carry a value or source")
        else:
            if self.mde_value is None or self.mde_value <= 0 or not math.isfinite(self.mde_value):
                raise ValueError("available MDE requires a finite positive value")
            require_identity(self.mde_variance_source or "", "mde_variance_source")
            if not self.mde_assumptions:
                raise ValueError("available MDE requires assumptions")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class PairingIdentity:
    task_version_id: str
    incumbent_execution_digest: str
    challenger_execution_digest: str
    split_manifest_digest: str
    seed_structure_digest: str
    repetition_structure_digest: str

    def __post_init__(self) -> None:
        require_identity(self.task_version_id, "task_version_id")
        for value, name in (
            (self.incumbent_execution_digest, "incumbent_execution_digest"),
            (self.challenger_execution_digest, "challenger_execution_digest"),
            (self.split_manifest_digest, "split_manifest_digest"),
            (self.seed_structure_digest, "seed_structure_digest"),
            (self.repetition_structure_digest, "repetition_structure_digest"),
        ):
            require_digest(value, name)

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class Gate6MetricEvidence:
    metric_evidence_id: str
    task_version_id: str
    task_manifest_digest: str
    split_manifest_digest: str
    dataset_role_assignment_digest: str
    dataset_role: DatasetRole
    arm_id: str
    execution_receipt_digest: str
    prediction_block_digest: str
    target_block_digest: str
    metric_spec_digest: str
    metric_id: str
    metric_direction: MetricDirection
    repetition_index: int
    seed: int
    metric_value: float
    schema_version: str = "vixana.v6.gate6-metric-evidence/1.1"

    def __post_init__(self) -> None:
        for value, name in (
            (self.metric_evidence_id, "metric_evidence_id"),
            (self.task_version_id, "task_version_id"),
            (self.arm_id, "arm_id"),
            (self.metric_id, "metric_id"),
        ):
            require_identity(value, name)
        for value, name in (
            (self.task_manifest_digest, "task_manifest_digest"),
            (self.split_manifest_digest, "split_manifest_digest"),
            (self.dataset_role_assignment_digest, "dataset_role_assignment_digest"),
            (self.execution_receipt_digest, "execution_receipt_digest"),
            (self.prediction_block_digest, "prediction_block_digest"),
            (self.target_block_digest, "target_block_digest"),
            (self.metric_spec_digest, "metric_spec_digest"),
        ):
            require_digest(value, name)
        if self.dataset_role not in {
            DatasetRole.DEVELOPMENT,
            DatasetRole.HISTORICAL_REGRESSION,
        }:
            raise ValueError(
                f"dataset role must be DEVELOPMENT or HISTORICAL_REGRESSION, got {self.dataset_role}"
            )
        if not isinstance(self.metric_direction, MetricDirection):
            try:
                object.__setattr__(
                    self, "metric_direction", MetricDirection(self.metric_direction)
                )
            except ValueError:
                raise ValueError(f"unsupported metric direction: {self.metric_direction}")
        if self.repetition_index < 0:
            raise ValueError("repetition_index cannot be negative")
        if not isinstance(self.seed, int):
            raise ValueError("seed must be an integer")
        if not math.isfinite(self.metric_value):
            raise ValueError("metric_value must be a finite float")

    @property
    def pairing_coordinate(self) -> tuple[int, int]:
        return (self.repetition_index, self.seed)

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class Gate6MetricScoringAuthorization:
    authorization_id: str
    experiment_specification_digest: str
    task_manifest_digest: str
    split_manifest_digest: str
    dataset_role_assignment_digest: str
    execution_receipt_digest: str
    prediction_block_digest: str
    target_block_digest: str
    metric_spec_digest: str
    user_authorized: bool
    may_read_real_outcomes: bool
    may_read_protected_rows: bool
    schema_version: str = "vixana.v6.metric-scoring-authorization/1.1"

    def __post_init__(self) -> None:
        require_identity(self.authorization_id, "authorization_id")
        for value, name in (
            (self.experiment_specification_digest, "experiment_specification_digest"),
            (self.task_manifest_digest, "task_manifest_digest"),
            (self.split_manifest_digest, "split_manifest_digest"),
            (self.dataset_role_assignment_digest, "dataset_role_assignment_digest"),
            (self.execution_receipt_digest, "execution_receipt_digest"),
            (self.prediction_block_digest, "prediction_block_digest"),
            (self.target_block_digest, "target_block_digest"),
            (self.metric_spec_digest, "metric_spec_digest"),
        ):
            require_digest(value, name)
        if not self.user_authorized:
            raise ValueError("metric scoring authorization requires user authority")
        if not self.may_read_real_outcomes:
            raise ValueError("metric scoring requires authority to read real outcomes")
        if self.may_read_protected_rows:
            raise ValueError("development/historical metric scoring cannot read protected rows")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


def compute_target_block_digest(targets: TargetBlock) -> str:
    """Return canonical digest of a target block."""
    if hasattr(targets, "digest"):
        return str(targets.digest)
    return canonical_digest(targets)


class MetricScoringError(ValueError):
    """Raised when metric computation fails on structurally valid inputs."""


@dataclass(frozen=True, slots=True)
class Gate6MetricScoringService:
    name: str = "Gate6MetricScoringService"
    version: str = "1.0.0"
    scoring_kernel_id: str = "vixana.v6.score_predictions/1.0"
    schema_version: str = "vixana.v6.metric-scoring-service/1.0"

    @property
    def implementation_digest(self) -> str:
        return canonical_digest({
            "service_name": self.name,
            "service_version": self.version,
            "scoring_kernel_id": self.scoring_kernel_id,
            "schema_version": self.schema_version,
        })

    def score(
        self,
        *,
        authorization: Gate6MetricScoringAuthorization,
        task_manifest: TaskManifest,
        split_manifest: SplitManifest,
        role_assignment: DatasetRoleAssignment,
        execution: FitAttemptReceipt | WorkerExecutionEvidence,
        predictions: PredictionBlock,
        targets: TargetBlock,
        metric_spec: MetricSpec,
        arm_id: str,
        repetition_index: int,
        seed: int,
        expected_row_ids: tuple[str, ...] | None = None,
        metric_evidence_id: str | None = None,
    ) -> Gate6MetricEvidence:
        # 1. Authorization checks first (fail-closed before reading real outcomes)
        if not authorization.user_authorized:
            raise ValueError("metric scoring authorization requires user authority")
        if not authorization.may_read_real_outcomes:
            raise ValueError("metric scoring requires authority to read real outcomes")
        if authorization.may_read_protected_rows:
            raise ValueError("development/historical metric scoring cannot read protected rows")

        # 2. Lineage and digest agreements with authorization
        if task_manifest.digest != authorization.task_manifest_digest:
            raise ValueError("task manifest digest does not match authorization")
        if split_manifest.digest != authorization.split_manifest_digest:
            raise ValueError("split manifest digest does not match authorization")
        if role_assignment.digest != authorization.dataset_role_assignment_digest:
            raise ValueError("dataset role assignment digest does not match authorization")
        if predictions.digest != authorization.prediction_block_digest:
            raise ValueError("prediction block digest does not match authorization")
        if metric_spec.digest != authorization.metric_spec_digest:
            raise ValueError("metric spec digest does not match authorization")

        # 3. Dataset role authorization and validation
        if role_assignment.task_manifest_digest != task_manifest.digest:
            raise ValueError("role assignment does not bind the specified task manifest")
        if role_assignment.role is DatasetRole.LOCKED_EVALUATION:
            raise ValueError("LOCKED_EVALUATION role is strictly forbidden for Gate 6 metric scoring")
        if role_assignment.role not in {
            DatasetRole.DEVELOPMENT,
            DatasetRole.HISTORICAL_REGRESSION,
        }:
            raise ValueError(f"role {role_assignment.role} is not permitted for Gate 6 metric scoring")

        # 4. Target block custody and agreement
        target_digest = compute_target_block_digest(targets)
        if target_digest != authorization.target_block_digest:
            raise ValueError("target block digest does not match authorization")

        # 5. Execution custody and validity
        if isinstance(execution, WorkerExecutionEvidence):
            if execution.outcome != AttemptOutcome.COMPLETED:
                raise ValueError(f"execution failed with outcome {execution.outcome}")
            if execution.artifact_digest is None:
                raise ValueError("execution produced no artifact or artifact was rejected")
            exec_receipt_digest = execution.finished_receipt.digest
        elif isinstance(execution, FitAttemptReceipt):
            if execution.outcome != AttemptOutcome.COMPLETED:
                raise ValueError(f"execution attempt failed with outcome {execution.outcome}")
            exec_receipt_digest = execution.digest
        else:
            raise TypeError(f"unsupported execution evidence type: {type(execution).__name__}")

        if exec_receipt_digest != authorization.execution_receipt_digest:
            raise ValueError("execution receipt digest does not match authorization")

        # 6. Repetition, seed, and arm validation
        require_identity(arm_id, "arm_id")
        if repetition_index < 0:
            raise ValueError("repetition_index cannot be negative")
        if not isinstance(seed, int):
            raise ValueError("seed must be an integer")

        # 7. Exact row custody (completeness, ordering, no exclusions)
        if expected_row_ids is not None:
            if len(set(expected_row_ids)) != len(expected_row_ids):
                raise ValueError("expected_row_ids must contain unique identities")
            if set(targets.row_ids) != set(expected_row_ids):
                missing = sorted(set(expected_row_ids) - set(targets.row_ids))
                if missing:
                    raise ValueError(f"missing expected evaluation rows: {missing}")
                extra = sorted(set(targets.row_ids) - set(expected_row_ids))
                if extra:
                    raise ValueError(f"extra unexpected evaluation rows: {extra}")
            if targets.row_ids != expected_row_ids:
                raise ValueError("target row ordering does not match expected row set")

        if predictions.row_ids != targets.row_ids:
            raise ValueError("predictions and targets are not row-aligned")

        if not predictions.is_complete:
            raise ValueError("incomplete predictions cannot be scored; partial scoring forbidden")

        if any(not mask for mask in predictions.completeness_mask):
            raise ValueError("predictions contain excluded rows; excluded rows forbidden")

        # 8. Class ordering custody for classification
        if task_manifest.class_vocabulary:
            if predictions.class_order != task_manifest.class_vocabulary:
                raise ValueError(
                    f"prediction class order {predictions.class_order} does not match "
                    f"task manifest class vocabulary {task_manifest.class_vocabulary}"
                )
        else:
            if predictions.class_order != ():
                raise ValueError("regression prediction block cannot declare class order")

        # 9. Metric prediction kind validation and task eligibility
        if metric_spec.metric_id not in task_manifest.eligible_metrics:
            raise ValueError(
                f"metric {metric_spec.metric_id} is not eligible for task {task_manifest.task_id}"
            )

        if metric_spec.metric_id in {"log_loss", "accuracy"}:
            if predictions.effective_kind is not PredictionKind.PROBABILITY:
                raise ValueError(f"metric {metric_spec.metric_id} requires probability predictions")
        elif metric_spec.metric_id in {"rmse", "mae"}:
            if predictions.effective_kind is not PredictionKind.SCALAR:
                raise ValueError(f"metric {metric_spec.metric_id} requires scalar predictions")

        # 10. Deterministic scoring computation
        try:
            metric_val = score_predictions(
                metric=metric_spec,
                targets=targets,
                predictions=predictions,
            )
        except ValueError as exc:
            raise MetricScoringError(f"metric scoring computation failed: {exc}") from exc

        # 11. Metric numerical validation
        if not math.isfinite(metric_val):
            raise ValueError(f"metric computation returned non-finite value: {metric_val}")

        # 12. Evidence construction with authoritative fields
        ev_id = metric_evidence_id or f"mev_{task_manifest.task_id}_{arm_id}_{repetition_index}_{seed}"
        return Gate6MetricEvidence(
            metric_evidence_id=ev_id,
            task_version_id=task_manifest.identity,
            task_manifest_digest=task_manifest.digest,
            split_manifest_digest=split_manifest.digest,
            dataset_role_assignment_digest=role_assignment.digest,
            dataset_role=role_assignment.role,
            arm_id=arm_id,
            execution_receipt_digest=exec_receipt_digest,
            prediction_block_digest=predictions.digest,
            target_block_digest=target_digest,
            metric_spec_digest=metric_spec.digest,
            metric_id=metric_spec.metric_id,
            metric_direction=metric_spec.direction,
            repetition_index=repetition_index,
            seed=seed,
            metric_value=metric_val,
        )


class TaskEffectBuildStatus(str, Enum):
    SUCCESS = "SUCCESS"
    MISSING_REPETITION = "MISSING_REPETITION"
    FAILED_LINEAGE = "FAILED_LINEAGE"
    INCOMPATIBLE_METRICS = "INCOMPATIBLE_METRICS"
    NON_FINITE_METRIC = "NON_FINITE_METRIC"
    UNAUTHORIZED_INPUT = "UNAUTHORIZED_INPUT"


@dataclass(frozen=True, slots=True)
class TaskEffectBuilderAuthorization:
    authorization_id: str
    experiment_specification_digest: str
    task_manifest_digest: str
    split_manifest_digest: str
    pairing_identity_digest: str
    builder_implementation_digest: str
    exact_metric_evidence_digests: tuple[str, ...]
    user_authorized: bool
    may_read_real_outcomes: bool
    may_read_protected_rows: bool
    incumbent_arm_id: str = "incumbent"
    challenger_arm_id: str = "challenger"
    schema_version: str = "vixana.v6.task-effect-builder-authorization/1.1"

    def __post_init__(self) -> None:
        require_identity(self.authorization_id, "authorization_id")
        require_identity(self.incumbent_arm_id, "incumbent_arm_id")
        require_identity(self.challenger_arm_id, "challenger_arm_id")
        if self.incumbent_arm_id == self.challenger_arm_id:
            raise ValueError("incumbent and challenger arm IDs must be distinct")
        for value, name in (
            (self.experiment_specification_digest, "experiment_specification_digest"),
            (self.task_manifest_digest, "task_manifest_digest"),
            (self.split_manifest_digest, "split_manifest_digest"),
            (self.pairing_identity_digest, "pairing_identity_digest"),
            (self.builder_implementation_digest, "builder_implementation_digest"),
        ):
            require_digest(value, name)
        if not self.exact_metric_evidence_digests:
            raise ValueError("task effect builder requires non-empty closed metric evidence set")
        for digest in self.exact_metric_evidence_digests:
            require_digest(digest, "metric evidence digest")
        require_unique(self.exact_metric_evidence_digests, "exact_metric_evidence_digests")
        if not self.user_authorized:
            raise ValueError("task effect builder requires user authority")
        if not self.may_read_real_outcomes:
            raise ValueError("task effect builder requires authority to read real outcomes")
        if self.may_read_protected_rows:
            raise ValueError("task effect builder cannot read protected rows")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class TaskEffectBuildResult:
    build_id: str
    status: TaskEffectBuildStatus
    task_effect: TaskEffectEvidence | None
    diagnostic_codes: tuple[str, ...]
    builder_authorization_digest: str
    builder_implementation_digest: str
    schema_version: str = "vixana.v6.task-effect-build-result/1.0"

    def __post_init__(self) -> None:
        require_identity(self.build_id, "build_id")
        require_digest(self.builder_authorization_digest, "builder_authorization_digest")
        require_digest(self.builder_implementation_digest, "builder_implementation_digest")
        for code in self.diagnostic_codes:
            require_identity(code, "diagnostic code")
            if not code.replace("_", "").isalnum():
                raise ValueError("diagnostic codes must be categorical alphanumeric tokens")
        if self.status is TaskEffectBuildStatus.SUCCESS:
            if self.task_effect is None:
                raise ValueError("SUCCESS build result requires valid task_effect")
        else:
            if self.task_effect is not None:
                raise ValueError("unsuccessful build result must not fabricate a task_effect")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class TaskEffectEvidence:
    task_version_id: str
    pairing_identity_digest: str
    within_task_aggregation_digest: str
    effect_estimate: float
    uncertainty: float | None
    valid_repetition_count: int
    source_metric_evidence_digests: tuple[str, ...]
    effect_scale_id: EffectScaleId
    metric_id: str
    metric_spec_digest: str

    def __post_init__(self) -> None:
        require_identity(self.task_version_id, "task_version_id")
        require_identity(self.metric_id, "metric_id")
        require_digest(self.metric_spec_digest, "metric_spec_digest")
        require_digest(self.pairing_identity_digest, "pairing_identity_digest")
        require_digest(
            self.within_task_aggregation_digest,
            "within_task_aggregation_digest",
        )
        if not isinstance(self.effect_scale_id, EffectScaleId):
            try:
                object.__setattr__(
                    self, "effect_scale_id", EffectScaleId(self.effect_scale_id)
                )
            except (ValueError, TypeError):
                raise ValueError(f"unsupported effect scale: {self.effect_scale_id}")
        if not math.isfinite(self.effect_estimate):
            raise ValueError("task effect must be finite")
        if self.effect_scale_id is EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1:
            if not -2.0 <= self.effect_estimate <= 2.0:
                raise ValueError(
                    f"effect_estimate {self.effect_estimate} out of bounds for "
                    f"{self.effect_scale_id.value} (expected [-2.0, 2.0])"
                )
        if self.uncertainty is not None and (
            not math.isfinite(self.uncertainty) or self.uncertainty < 0
        ):
            raise ValueError("task uncertainty must be finite and non-negative")
        if self.valid_repetition_count <= 0:
            raise ValueError("task effect requires at least one valid repetition")
        if not self.source_metric_evidence_digests:
            raise ValueError("task effect requires source metric evidence")
        for digest in self.source_metric_evidence_digests:
            require_digest(digest, "source metric evidence digest")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


TASK_EFFECT_AGGREGATION_SPEC = {
    "builder_name": "TaskEffectBuilder",
    "builder_version": "1.0.0",
    "effect_scale_id": EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1.value,
    "pairing_coordinate": "(repetition_index, seed)",
    "normalization_order": "PAIR_THEN_TRANSFORM_THEN_AGGREGATE",
    "weighting": "UNWEIGHTED_REPETITION_MEAN",
    "uncertainty": "SAMPLE_SE_TRANSFORMED_EFFECTS_OR_NONE",
    "source_ordering": "PAIR_ASCENDING_INCUMBENT_THEN_CHALLENGER",
    "metric_compatibility_rule": "EXACT_TASK_SPLIT_ROLE_METRIC_MATCH",
}
TASK_EFFECT_AGGREGATION_DIGEST = canonical_digest(TASK_EFFECT_AGGREGATION_SPEC)


@dataclass(frozen=True, slots=True)
class TaskEffectBuilder:
    name: str = "TaskEffectBuilder"
    version: str = "1.0.0"
    schema_version: str = "vixana.v6.task-effect-builder/1.0"

    IMPLEMENTATION_DIGEST = canonical_digest({
        "name": "TaskEffectBuilder",
        "version": "1.0.0",
        "effect_scale": EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1.value,
        "aggregation_digest": TASK_EFFECT_AGGREGATION_DIGEST,
    })

    @property
    def implementation_digest(self) -> str:
        return self.IMPLEMENTATION_DIGEST

    def build(
        self,
        *,
        authorization: TaskEffectBuilderAuthorization,
        metric_evidence: tuple[Gate6MetricEvidence, ...] | list[Gate6MetricEvidence],
        build_id: str | None = None,
    ) -> TaskEffectBuildResult:
        # 1. Authorization validation (fail-closed on authority violations)
        if not authorization.user_authorized:
            raise PermissionError("task effect builder requires user authority")
        if not authorization.may_read_real_outcomes:
            raise PermissionError("task effect builder requires authority to read real outcomes")
        if authorization.may_read_protected_rows:
            raise PermissionError("task effect builder cannot read protected rows")
        if authorization.builder_implementation_digest != self.implementation_digest:
            raise PermissionError("authorization specifies another builder implementation")
        if authorization.incumbent_arm_id == authorization.challenger_arm_id:
            raise ValueError("incumbent and challenger arm IDs must be distinct")

        # 2. Input closed set validation
        ev_tuple = tuple(metric_evidence)
        if not ev_tuple:
            raise ValueError("metric evidence set cannot be empty")
        ev_digests = tuple(ev.digest for ev in ev_tuple)
        if len(ev_digests) != len(set(ev_digests)):
            raise ValueError("duplicate metric evidence in input set")

        auth_digests = set(authorization.exact_metric_evidence_digests)
        ev_digests_set = set(ev_digests)
        if ev_digests_set != auth_digests:
            if not ev_digests_set.issubset(auth_digests):
                raise PermissionError("input contains unauthorized metric evidence digests")
            else:
                raise ValueError("input metric evidence is missing authorized digests")

        # 3. Dataset role authorization
        for ev in ev_tuple:
            if ev.dataset_role is DatasetRole.LOCKED_EVALUATION:
                raise PermissionError("LOCKED_EVALUATION role is strictly forbidden for TaskEffectBuilder")
            if ev.dataset_role not in {DatasetRole.DEVELOPMENT, DatasetRole.HISTORICAL_REGRESSION}:
                raise PermissionError(f"role {ev.dataset_role} is not permitted for TaskEffectBuilder")

        first = ev_tuple[0]
        # 4. Single task version invariant (ONE_BUILDER_CALL_ONE_TASK_EFFECT)
        for ev in ev_tuple:
            if ev.task_version_id != first.task_version_id:
                return TaskEffectBuildResult(
                    build_id=build_id or f"teb_fail_{first.task_version_id}",
                    status=TaskEffectBuildStatus.FAILED_LINEAGE,
                    task_effect=None,
                    diagnostic_codes=("MIXED_TASK_VERSIONS",),
                    builder_authorization_digest=authorization.digest,
                    builder_implementation_digest=self.implementation_digest,
                )

        # 5. Lineage agreement with authorization & across evidence
        for ev in ev_tuple:
            if ev.task_manifest_digest != authorization.task_manifest_digest:
                return TaskEffectBuildResult(
                    build_id=build_id or f"teb_fail_{first.task_version_id}",
                    status=TaskEffectBuildStatus.FAILED_LINEAGE,
                    task_effect=None,
                    diagnostic_codes=("TASK_MANIFEST_MISMATCH",),
                    builder_authorization_digest=authorization.digest,
                    builder_implementation_digest=self.implementation_digest,
                )
            if ev.split_manifest_digest != authorization.split_manifest_digest:
                return TaskEffectBuildResult(
                    build_id=build_id or f"teb_fail_{first.task_version_id}",
                    status=TaskEffectBuildStatus.FAILED_LINEAGE,
                    task_effect=None,
                    diagnostic_codes=("SPLIT_MANIFEST_MISMATCH",),
                    builder_authorization_digest=authorization.digest,
                    builder_implementation_digest=self.implementation_digest,
                )
            if (
                ev.dataset_role_assignment_digest != first.dataset_role_assignment_digest
                or ev.dataset_role != first.dataset_role
            ):
                return TaskEffectBuildResult(
                    build_id=build_id or f"teb_fail_{first.task_version_id}",
                    status=TaskEffectBuildStatus.FAILED_LINEAGE,
                    task_effect=None,
                    diagnostic_codes=("ROLE_ASSIGNMENT_MISMATCH",),
                    builder_authorization_digest=authorization.digest,
                    builder_implementation_digest=self.implementation_digest,
                )

        # 6. Metric homogeneity
        for ev in ev_tuple:
            if (
                ev.metric_id != first.metric_id
                or ev.metric_spec_digest != first.metric_spec_digest
                or ev.metric_direction != first.metric_direction
            ):
                return TaskEffectBuildResult(
                    build_id=build_id or f"teb_fail_{first.task_version_id}",
                    status=TaskEffectBuildStatus.INCOMPATIBLE_METRICS,
                    task_effect=None,
                    diagnostic_codes=("METRIC_MISMATCH",),
                    builder_authorization_digest=authorization.digest,
                    builder_implementation_digest=self.implementation_digest,
                )

        # 7. Arm resolution and coordinate pairing
        inc_arm = authorization.incumbent_arm_id
        chal_arm = authorization.challenger_arm_id
        inc_by_coord: dict[tuple[int, int], Gate6MetricEvidence] = {}
        chal_by_coord: dict[tuple[int, int], Gate6MetricEvidence] = {}

        for ev in ev_tuple:
            coord = ev.pairing_coordinate
            if ev.arm_id == inc_arm:
                if coord in inc_by_coord:
                    return TaskEffectBuildResult(
                        build_id=build_id or f"teb_fail_{first.task_version_id}",
                        status=TaskEffectBuildStatus.FAILED_LINEAGE,
                        task_effect=None,
                        diagnostic_codes=("DUPLICATE_INCUMBENT_COORDINATE",),
                        builder_authorization_digest=authorization.digest,
                        builder_implementation_digest=self.implementation_digest,
                    )
                inc_by_coord[coord] = ev
            elif ev.arm_id == chal_arm:
                if coord in chal_by_coord:
                    return TaskEffectBuildResult(
                        build_id=build_id or f"teb_fail_{first.task_version_id}",
                        status=TaskEffectBuildStatus.FAILED_LINEAGE,
                        task_effect=None,
                        diagnostic_codes=("DUPLICATE_CHALLENGER_COORDINATE",),
                        builder_authorization_digest=authorization.digest,
                        builder_implementation_digest=self.implementation_digest,
                    )
                chal_by_coord[coord] = ev
            else:
                return TaskEffectBuildResult(
                    build_id=build_id or f"teb_fail_{first.task_version_id}",
                    status=TaskEffectBuildStatus.FAILED_LINEAGE,
                    task_effect=None,
                    diagnostic_codes=("UNKNOWN_ARM_ID",),
                    builder_authorization_digest=authorization.digest,
                    builder_implementation_digest=self.implementation_digest,
                )

        # 8. Coordinate match (missing repetitions check)
        if set(inc_by_coord.keys()) != set(chal_by_coord.keys()):
            return TaskEffectBuildResult(
                build_id=build_id or f"teb_fail_{first.task_version_id}",
                status=TaskEffectBuildStatus.MISSING_REPETITION,
                task_effect=None,
                diagnostic_codes=("MISSING_REPETITION",),
                builder_authorization_digest=authorization.digest,
                builder_implementation_digest=self.implementation_digest,
            )

        # 9. Target block agreement & metric value preconditions
        for coord, inc_ev in inc_by_coord.items():
            chal_ev = chal_by_coord[coord]
            if inc_ev.target_block_digest != chal_ev.target_block_digest:
                return TaskEffectBuildResult(
                    build_id=build_id or f"teb_fail_{first.task_version_id}",
                    status=TaskEffectBuildStatus.FAILED_LINEAGE,
                    task_effect=None,
                    diagnostic_codes=("TARGET_BLOCK_MISMATCH",),
                    builder_authorization_digest=authorization.digest,
                    builder_implementation_digest=self.implementation_digest,
                )
            if not math.isfinite(inc_ev.metric_value) or not math.isfinite(chal_ev.metric_value):
                return TaskEffectBuildResult(
                    build_id=build_id or f"teb_fail_{first.task_version_id}",
                    status=TaskEffectBuildStatus.NON_FINITE_METRIC,
                    task_effect=None,
                    diagnostic_codes=("NON_FINITE_METRIC_VALUE",),
                    builder_authorization_digest=authorization.digest,
                    builder_implementation_digest=self.implementation_digest,
                )
            if inc_ev.metric_value < 0.0 or chal_ev.metric_value < 0.0:
                return TaskEffectBuildResult(
                    build_id=build_id or f"teb_fail_{first.task_version_id}",
                    status=TaskEffectBuildStatus.INCOMPATIBLE_METRICS,
                    task_effect=None,
                    diagnostic_codes=("NEGATIVE_METRIC_VALUE",),
                    builder_authorization_digest=authorization.digest,
                    builder_implementation_digest=self.implementation_digest,
                )

        # 10. Deterministic sort and transformed effect computation
        sorted_coords = sorted(inc_by_coord.keys(), key=lambda c: (c[0], c[1]))
        effects: list[float] = []
        source_digests: list[str] = []
        direction = first.metric_direction

        for coord in sorted_coords:
            inc_ev = inc_by_coord[coord]
            chal_ev = chal_by_coord[coord]
            i = inc_ev.metric_value
            c = chal_ev.metric_value
            source_digests.append(inc_ev.digest)
            source_digests.append(chal_ev.digest)

            if direction is MetricDirection.MAXIMIZE:
                if c == 0.0 and i == 0.0:
                    e = 0.0
                else:
                    e = 2.0 * (c - i) / (c + i)
            elif direction is MetricDirection.MINIMIZE:
                if c == 0.0 and i == 0.0:
                    e = 0.0
                else:
                    e = 2.0 * (i - c) / (i + c)
            else:
                raise ValueError(f"unsupported metric direction: {direction}")

            if not math.isfinite(e) or not -2.0 <= e <= 2.0:
                raise ValueError(f"transformed effect out of bounds: {e}")
            effects.append(e)

        # 11. Aggregation (Pair -> Transform -> Aggregate)
        k = len(effects)
        effect_estimate = sum(effects) / k
        if k == 1:
            uncertainty = None
        elif all(e == effects[0] for e in effects):
            uncertainty = 0.0
        else:
            variance = sum((e - effect_estimate) ** 2 for e in effects) / (k - 1)
            sd = math.sqrt(variance) if variance > 0.0 else 0.0
            uncertainty = sd / math.sqrt(k)

        # 12. Build TaskEffectEvidence
        task_effect = TaskEffectEvidence(
            task_version_id=first.task_version_id,
            pairing_identity_digest=authorization.pairing_identity_digest,
            within_task_aggregation_digest=TASK_EFFECT_AGGREGATION_DIGEST,
            effect_estimate=effect_estimate,
            uncertainty=uncertainty,
            valid_repetition_count=k,
            source_metric_evidence_digests=tuple(source_digests),
            effect_scale_id=EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1,
            metric_id=first.metric_id,
            metric_spec_digest=first.metric_spec_digest,
        )

        res_id = build_id or f"teb_{first.task_version_id}_{canonical_digest(source_digests)[:16]}"
        return TaskEffectBuildResult(
            build_id=res_id,
            status=TaskEffectBuildStatus.SUCCESS,
            task_effect=task_effect,
            diagnostic_codes=("OK",),
            builder_authorization_digest=authorization.digest,
            builder_implementation_digest=self.implementation_digest,
        )


@dataclass(frozen=True, slots=True)
class StatisticalEvaluatorAuthorization:
    authorization_id: str
    experiment_specification_digest: str
    statistical_plan_digest: str
    evaluator_implementation_digest: str
    exact_input_evidence_digests: tuple[str, ...]
    may_read_real_outcomes: bool
    may_read_protected_rows: bool
    user_authorized: bool
    evidence_ref: str
    schema_version: str = "vixana.v6.statistical-evaluator-authorization/1.0"

    def __post_init__(self) -> None:
        require_identity(self.authorization_id, "authorization_id")
        require_identity(self.evidence_ref, "evidence_ref")
        for value, name in (
            (self.experiment_specification_digest, "experiment_specification_digest"),
            (self.statistical_plan_digest, "statistical_plan_digest"),
            (self.evaluator_implementation_digest, "evaluator_implementation_digest"),
        ):
            require_digest(value, name)
        if not self.exact_input_evidence_digests:
            raise ValueError("evaluator authorization requires exact input evidence")
        for digest in self.exact_input_evidence_digests:
            require_digest(digest, "input evidence digest")
        require_unique(self.exact_input_evidence_digests, "input evidence digests")
        if (self.may_read_real_outcomes or self.may_read_protected_rows) and not self.user_authorized:
            raise ValueError("real/protected statistical computation requires user authority")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class Gate6ComparisonEvidence:
    comparison_id: str
    hypothesis_family_id: str
    statistical_plan_digest: str
    evaluator_authorization_digest: str
    task_effects: tuple[TaskEffectEvidence, ...]
    method_outcome: StatisticalMethodOutcome
    aggregate_effect: float | None
    uncertainty_representation: str | None
    confidence_interval: tuple[float, float] | None
    raw_p_value: float | None
    diagnostic_codes: tuple[str, ...]
    alpha: float
    practical_effect_threshold: float
    noninferiority_or_equivalence_margin: float | None
    scientific_evidence: bool
    schema_version: str = "vixana.v6.comparison-evidence/1.0"

    def __post_init__(self) -> None:
        require_identity(self.comparison_id, "comparison_id")
        require_identity(self.hypothesis_family_id, "hypothesis_family_id")
        require_digest(self.statistical_plan_digest, "statistical_plan_digest")
        require_digest(
            self.evaluator_authorization_digest,
            "evaluator_authorization_digest",
        )
        if not self.task_effects:
            raise ValueError("comparison evidence must preserve per-task effects")
        task_ids = tuple(item.task_version_id for item in self.task_effects)
        require_unique(task_ids, "task effect identities")
        require_unique(self.diagnostic_codes, "diagnostic_codes")
        if not 0 < self.alpha < 1:
            raise ValueError("comparison alpha must be in (0, 1)")
        if self.method_outcome is StatisticalMethodOutcome.VALID:
            required = (
                self.aggregate_effect,
                self.uncertainty_representation,
                self.confidence_interval,
                self.raw_p_value,
            )
            if any(value is None for value in required):
                raise ValueError("valid statistical evidence is incomplete")
            if not 0 <= float(self.raw_p_value) <= 1:
                raise ValueError("raw p-value must be in [0, 1]")
            low, high = self.confidence_interval or (math.nan, math.nan)
            if not all(math.isfinite(value) for value in (low, high, float(self.aggregate_effect))):
                raise ValueError("comparison estimates must be finite")
            if not low <= float(self.aggregate_effect) <= high:
                raise ValueError("confidence interval must contain aggregate effect")
        elif any(
            value is not None
            for value in (
                self.aggregate_effect,
                self.uncertainty_representation,
                self.confidence_interval,
                self.raw_p_value,
            )
        ):
            raise ValueError("invalid/incomplete method outcome cannot fabricate inference")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def require_scientific_authority(self) -> None:
        if not self.scientific_evidence:
            raise PermissionError(
                "scripted comparison evidence cannot enter protected scientific policy"
            )


class ScriptedStatisticalEvaluator:
    """Passes supplied fake values through typed custody; computes no statistics."""

    IMPLEMENTATION_DIGEST = canonical_digest(
        {"name": "ScriptedStatisticalEvaluator", "version": "1.0.0"}
    )

    def evaluate(
        self,
        *,
        plan: StatisticalEvaluationPlan,
        authorization: StatisticalEvaluatorAuthorization,
        task_effects: tuple[TaskEffectEvidence, ...],
        method_outcome: StatisticalMethodOutcome,
        aggregate_effect: float | None = None,
        uncertainty_representation: str | None = None,
        confidence_interval: tuple[float, float] | None = None,
        raw_p_value: float | None = None,
        diagnostic_codes: tuple[str, ...] = (),
    ) -> Gate6ComparisonEvidence:
        if authorization.statistical_plan_digest != plan.digest:
            raise PermissionError("statistical authorization does not match plan")
        if authorization.evaluator_implementation_digest != self.IMPLEMENTATION_DIGEST:
            raise PermissionError("statistical authorization names another evaluator")
        if authorization.may_read_real_outcomes or authorization.may_read_protected_rows:
            raise PermissionError("scripted evaluator cannot read real/protected outcomes")
        if tuple(item.digest for item in task_effects) != authorization.exact_input_evidence_digests:
            raise PermissionError("statistical inputs do not match authorization")
        for item in task_effects:
            if item.effect_scale_id != plan.effect_scale_id:
                item_scale = (
                    item.effect_scale_id.value
                    if isinstance(item.effect_scale_id, Enum)
                    else str(item.effect_scale_id)
                )
                plan_scale = (
                    plan.effect_scale_id.value
                    if isinstance(plan.effect_scale_id, Enum)
                    else str(plan.effect_scale_id)
                )
                raise ValueError(
                    f"task effect scale {item_scale} does not match "
                    f"plan effect scale {plan_scale}"
                )
            if item.metric_id != plan.metric_id:
                raise ValueError(
                    f"task effect metric {item.metric_id} does not match "
                    f"plan metric {plan.metric_id}"
                )
        return Gate6ComparisonEvidence(
            comparison_id=f"scripted_{canonical_digest(task_effects)[:20]}",
            hypothesis_family_id=plan.hypothesis_family_id,
            statistical_plan_digest=plan.digest,
            evaluator_authorization_digest=authorization.digest,
            task_effects=task_effects,
            method_outcome=method_outcome,
            aggregate_effect=aggregate_effect,
            uncertainty_representation=uncertainty_representation,
            confidence_interval=confidence_interval,
            raw_p_value=raw_p_value,
            diagnostic_codes=diagnostic_codes,
            alpha=plan.alpha,
            practical_effect_threshold=plan.practical_effect_threshold,
            noninferiority_or_equivalence_margin=(
                plan.noninferiority_or_equivalence_margin
            ),
            scientific_evidence=False,
        )


class EmpiricalTaskMeanTEvaluator:
    """Computes empirical paired-task mean Student-t statistics across task versions."""

    IMPLEMENTATION_DIGEST = canonical_digest(
        {
            "evaluator_name": "EmpiricalTaskMeanTEvaluator",
            "evaluator_version": "1.1.0",
            "method": "PAIRED_TASK_MEAN_T",
            "engine": "scipy.stats.t",
            "scipy_version": scipy.__version__,
            "numpy_version": numpy.__version__,
            "python_version": f"{sys.version_info.major}.{sys.version_info.minor}",
        }
    )
    MIN_TASK_COUNT = 5

    def evaluate(
        self,
        *,
        plan: StatisticalEvaluationPlan,
        authorization: StatisticalEvaluatorAuthorization,
        task_effects: tuple[TaskEffectEvidence, ...],
        claim_scope: ClaimScope | str = ClaimScope.DEVELOPMENT_ONLY,
        tier: ExperimentalTier | str = ExperimentalTier.DETERMINISTIC_DEVELOPMENT,
        independence_attestation_present: bool = True,
        task_dependence_detected: bool = False,
    ) -> Gate6ComparisonEvidence:
        if authorization.statistical_plan_digest != plan.digest:
            raise PermissionError("statistical authorization does not match plan")
        if authorization.evaluator_implementation_digest != self.IMPLEMENTATION_DIGEST:
            raise PermissionError("statistical authorization names another evaluator")
        if not authorization.user_authorized:
            raise PermissionError("empirical evaluator requires user authority")
        if not authorization.may_read_real_outcomes:
            raise PermissionError("empirical evaluator requires authority to read real outcomes")
        if authorization.may_read_protected_rows:
            raise PermissionError("empirical development evaluator cannot read protected rows")

        # Claim scope boundary (Section E)
        if isinstance(claim_scope, str):
            try:
                claim_scope_enum = ClaimScope(claim_scope)
            except ValueError:
                raise PermissionError(f"invalid or forbidden claim scope: {claim_scope}")
        else:
            claim_scope_enum = claim_scope

        if claim_scope_enum not in {
            ClaimScope.DEVELOPMENT_ONLY,
            ClaimScope.HISTORICAL_REGRESSION,
        }:
            raise PermissionError(f"forbidden claim scope: {claim_scope_enum}")

        # Tier boundary (Section E)
        if isinstance(tier, str):
            try:
                tier_enum = ExperimentalTier(tier)
            except ValueError:
                raise PermissionError(f"invalid or forbidden tier: {tier}")
        else:
            tier_enum = tier

        if tier_enum is ExperimentalTier.ADAPTER_RUNTIME_SMOKE:
            raise PermissionError("Tier A is forbidden for inferential statistical evaluation")
        if tier_enum is ExperimentalTier.LOCKED_PROSPECTIVE:
            raise PermissionError("Tier E is forbidden for empirical development evaluator")
        if tier_enum not in {
            ExperimentalTier.DETERMINISTIC_DEVELOPMENT,
            ExperimentalTier.FEATURE_SEARCH_ABLATION,
            ExperimentalTier.HISTORICAL_REGRESSION,
        }:
            raise PermissionError(f"unsupported experimental tier: {tier_enum}")

        # Plan constraints (Section F)
        if plan.experimental_unit != "TASK_VERSION":
            raise ValueError("EmpiricalTaskMeanTEvaluator requires experimental_unit == 'TASK_VERSION'")
        if plan.across_task_method_id != "PAIRED_TASK_MEAN_T":
            raise ValueError("EmpiricalTaskMeanTEvaluator requires across_task_method_id == 'PAIRED_TASK_MEAN_T'")
        if "task_independence" not in plan.required_assumptions:
            raise ValueError("EmpiricalTaskMeanTEvaluator requires 'task_independence' assumption in plan")
        if plan.mde_availability is not MdeAvailability.UNAVAILABLE:
            raise ValueError("EmpiricalTaskMeanTEvaluator requires mde_availability == UNAVAILABLE in v1")

        # Input evidence presence & task-level uniqueness (Section G & H)
        if not task_effects:
            raise ValueError("comparison evidence must preserve per-task effects")

        for item in task_effects:
            if item.effect_scale_id != plan.effect_scale_id:
                item_scale = (
                    item.effect_scale_id.value
                    if isinstance(item.effect_scale_id, Enum)
                    else str(item.effect_scale_id)
                )
                plan_scale = (
                    plan.effect_scale_id.value
                    if isinstance(plan.effect_scale_id, Enum)
                    else str(plan.effect_scale_id)
                )
                raise ValueError(
                    f"task effect scale {item_scale} does not match "
                    f"plan effect scale {plan_scale}"
                )
            if item.metric_id != plan.metric_id:
                raise ValueError(
                    f"task effect metric {item.metric_id} does not match "
                    f"plan metric {plan.metric_id}"
                )

        task_version_ids = tuple(item.task_version_id for item in task_effects)
        if len(task_version_ids) != len(set(task_version_ids)):
            raise ValueError("duplicate task_version_id in task_effects")

        pairing_digests = tuple(item.pairing_identity_digest for item in task_effects)
        if len(pairing_digests) != len(set(pairing_digests)):
            raise ValueError("duplicate pairing_identity_digest in task_effects")

        task_digests = tuple(item.digest for item in task_effects)
        if len(task_digests) != len(set(task_digests)):
            raise ValueError("duplicate task effect evidence in inputs")

        authorized_digests_set = set(authorization.exact_input_evidence_digests)

        # Rejection of unauthorized or substituted extra evidence (Section G)
        if any(d not in authorized_digests_set for d in task_digests):
            raise PermissionError("statistical inputs contain unauthorized evidence")

        # Missing preregistered tasks -> INCOMPLETE_EVIDENCE (Section G)
        if len(task_effects) < len(authorization.exact_input_evidence_digests):
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.INCOMPLETE_EVIDENCE,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("MISSING_PREREGISTERED_TASK",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )

        # Independence evidence checks (Section I)
        if not independence_attestation_present:
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.INCOMPLETE_EVIDENCE,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("MISSING_INDEPENDENCE_ATTESTATION",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )

        if task_dependence_detected:
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("TASK_DEPENDENCE_DETECTED",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )

        # Minimum sample size enforcement (n < 5) -> METHOD_ASSUMPTIONS_UNSATISFIED (Section J)
        if len(task_effects) < self.MIN_TASK_COUNT:
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("TASK_COUNT_BELOW_MINIMUM",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )

        # Numerical input validation (Section K)
        effects = tuple(item.effect_estimate for item in task_effects)
        for val in effects:
            if not math.isfinite(val):
                raise ValueError(f"non-finite task effect value: {val}")

        try:
            return self._compute_paired_task_mean_t(
                plan=plan,
                authorization=authorization,
                task_effects=task_effects,
                effects=effects,
            )
        except (ArithmeticError, FloatingPointError):
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.NUMERICAL_ERROR,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("NUMERICAL_CALCULATION_FAILED",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )
        except Exception as exc:
            if isinstance(exc, (PermissionError, ValueError)):
                raise
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.EVALUATION_ERROR,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("EVALUATOR_RUNTIME_FAILURE",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )

    def _compute_paired_task_mean_t(
        self,
        *,
        plan: StatisticalEvaluationPlan,
        authorization: StatisticalEvaluatorAuthorization,
        task_effects: tuple[TaskEffectEvidence, ...],
        effects: tuple[float, ...],
    ) -> Gate6ComparisonEvidence:
        n = len(effects)
        x_bar = sum(effects) / n
        sample_variance = sum((y - x_bar) ** 2 for y in effects) / (n - 1)
        sample_sd = math.sqrt(sample_variance) if sample_variance > 0 else 0.0

        # Zero-variance check -> METHOD_ASSUMPTIONS_UNSATISFIED (Section M)
        if sample_variance == 0.0 or sample_sd == 0.0:
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.METHOD_ASSUMPTIONS_UNSATISFIED,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("SAMPLE_VARIANCE_ZERO",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )

        df = n - 1
        se = sample_sd / math.sqrt(n)
        if se <= 0.0 or not math.isfinite(se):
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.NUMERICAL_ERROR,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("NUMERICAL_CALCULATION_FAILED",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )

        uncertainty_rep = f"t_se:{se:.8f};sd:{sample_sd:.8f};df:{df};n:{n}"

        # Descriptive two-sided Student-t confidence interval (Section N)
        c = plan.confidence_level
        q = (1.0 + c) / 2.0
        t_crit = float(student_t.ppf(q, df))
        ci_low = x_bar - t_crit * se
        ci_high = x_bar + t_crit * se

        if not (math.isfinite(t_crit) and math.isfinite(ci_low) and math.isfinite(ci_high)):
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.NUMERICAL_ERROR,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("NUMERICAL_CALCULATION_FAILED",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )

        if not (ci_low <= x_bar <= ci_high):
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.NUMERICAL_ERROR,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("NUMERICAL_CALCULATION_FAILED",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )

        confidence_interval = (ci_low, ci_high)

        if plan.hypothesis_intent == HypothesisIntent.SUPERIORITY:
            t_stat = x_bar / se
            raw_p_val = float(student_t.sf(t_stat, df))
        elif plan.hypothesis_intent == HypothesisIntent.NON_INFERIORITY:
            delta = plan.noninferiority_or_equivalence_margin
            if delta is None or delta <= 0 or not math.isfinite(delta):
                raise ValueError("non-inferiority margin must be a positive finite float")
            t_stat = (x_bar + delta) / se
            raw_p_val = float(student_t.sf(t_stat, df))
        elif plan.hypothesis_intent == HypothesisIntent.EQUIVALENCE:
            delta = plan.noninferiority_or_equivalence_margin
            if delta is None or delta <= 0 or not math.isfinite(delta):
                raise ValueError("equivalence margin must be a positive finite float")
            t_lower = (x_bar + delta) / se
            p_lower = float(student_t.sf(t_lower, df))
            t_upper = (x_bar - delta) / se
            p_upper = float(student_t.cdf(t_upper, df))
            raw_p_val = max(p_lower, p_upper)
        else:
            raise ValueError(f"unsupported hypothesis intent: {plan.hypothesis_intent}")

        if not math.isfinite(raw_p_val):
            return Gate6ComparisonEvidence(
                comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
                hypothesis_family_id=plan.hypothesis_family_id,
                statistical_plan_digest=plan.digest,
                evaluator_authorization_digest=authorization.digest,
                task_effects=task_effects,
                method_outcome=StatisticalMethodOutcome.NUMERICAL_ERROR,
                aggregate_effect=None,
                uncertainty_representation=None,
                confidence_interval=None,
                raw_p_value=None,
                diagnostic_codes=("NUMERICAL_CALCULATION_FAILED",),
                alpha=plan.alpha,
                practical_effect_threshold=plan.practical_effect_threshold,
                noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
                scientific_evidence=False,
            )

        raw_p_val = max(0.0, min(1.0, raw_p_val))

        return Gate6ComparisonEvidence(
            comparison_id=f"t_eval_{canonical_digest(task_effects)[:20]}",
            hypothesis_family_id=plan.hypothesis_family_id,
            statistical_plan_digest=plan.digest,
            evaluator_authorization_digest=authorization.digest,
            task_effects=task_effects,
            method_outcome=StatisticalMethodOutcome.VALID,
            aggregate_effect=x_bar,
            uncertainty_representation=uncertainty_rep,
            confidence_interval=confidence_interval,
            raw_p_value=raw_p_val,
            diagnostic_codes=("OK",),
            alpha=plan.alpha,
            practical_effect_threshold=plan.practical_effect_threshold,
            noninferiority_or_equivalence_margin=plan.noninferiority_or_equivalence_margin,
            scientific_evidence=False,
        )


# =====================================================================
# Gate 6 MDE and Power Adequacy Planning Service (G6-S13A)
# =====================================================================

TOST_POWER_PLANNING: str = "NOT_IMPLEMENTED_BY_DESIGN"


class PlanningDispersionProvenance(str, Enum):
    EXTERNAL_ASSUMPTION = "EXTERNAL_ASSUMPTION"
    HISTORICAL_NONPROTECTED = "HISTORICAL_NONPROTECTED"
    PILOT_NONPROTECTED = "PILOT_NONPROTECTED"
    SENSITIVITY_SCENARIO = "SENSITIVITY_SCENARIO"


class PowerPlanningOutcome(str, Enum):
    VALID = "VALID"
    METHOD_ASSUMPTIONS_UNSATISFIED = "METHOD_ASSUMPTIONS_UNSATISFIED"
    POWER_TARGET_UNATTAINABLE_WITHIN_EFFECT_SCALE = "POWER_TARGET_UNATTAINABLE_WITHIN_EFFECT_SCALE"
    TASK_COUNT_SEARCH_LIMIT_REACHED = "TASK_COUNT_SEARCH_LIMIT_REACHED"
    NUMERICAL_ERROR = "NUMERICAL_ERROR"
    INVALID_PLAN = "INVALID_PLAN"


@dataclass(frozen=True, slots=True)
class PlanningDispersionAssumption:
    assumption_id: str
    assumed_task_sd: float
    provenance_kind: PlanningDispersionProvenance
    provenance_id: str
    provenance_digest: str
    effect_scale_id: EffectScaleId = EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
    note: str | None = None
    schema_version: str = "vixana.v6.planning-dispersion-assumption/1.0"

    def __post_init__(self) -> None:
        require_identity(self.assumption_id, "assumption_id")
        require_identity(self.provenance_id, "provenance_id")
        require_digest(self.provenance_digest, "provenance_digest")

        if not isinstance(self.effect_scale_id, EffectScaleId):
            try:
                object.__setattr__(
                    self,
                    "effect_scale_id",
                    EffectScaleId(self.effect_scale_id),
                )
            except (ValueError, TypeError):
                raise ValueError(f"unsupported effect scale: {self.effect_scale_id}")

        if self.effect_scale_id is not EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1:
            raise ValueError(f"unsupported effect scale: {self.effect_scale_id}")

        if not isinstance(self.provenance_kind, PlanningDispersionProvenance):
            try:
                object.__setattr__(
                    self,
                    "provenance_kind",
                    PlanningDispersionProvenance(self.provenance_kind),
                )
            except (ValueError, TypeError):
                raise ValueError(f"unsupported planning dispersion provenance kind: {self.provenance_kind}")

        prov_str = str(self.provenance_kind.value).upper()
        id_str = str(self.provenance_id).upper()
        for forbidden in (
            "PROTECTED",
            "TERMINAL",
            "OBSERVED_VARIANCE",
            "OBSERVED_STUDY",
            "SAME_EXPERIMENT",
        ):
            if forbidden in prov_str or forbidden in id_str:
                raise PermissionError(
                    f"forbidden protected or observed-variance planning dispersion source: {self.provenance_id}"
                )

        if not math.isfinite(self.assumed_task_sd) or self.assumed_task_sd <= 0.0:
            raise ValueError(
                f"assumed_task_sd must be a finite float > 0, got {self.assumed_task_sd}"
            )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class PowerAdequacyPlan:
    plan_id: str
    alpha: float
    target_power: float
    dispersion_assumption_digest: str
    null_boundary: float = 0.0
    method_id: str = "PAIRED_TASK_MEAN_T"
    effect_scale_id: EffectScaleId = EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
    hypothesis_intent: HypothesisIntent = HypothesisIntent.SUPERIORITY
    task_count: int | None = None
    target_effect: float | None = None
    max_task_count: int | None = None
    practical_effect_threshold: float | None = None
    metric_id: str | None = None
    schema_version: str = "vixana.v6.power-adequacy-plan/1.1"

    def __post_init__(self) -> None:
        require_identity(self.plan_id, "plan_id")
        require_identity(self.method_id, "method_id")
        require_digest(self.dispersion_assumption_digest, "dispersion_assumption_digest")

        if self.method_id != "PAIRED_TASK_MEAN_T":
            raise ValueError(f"unsupported method_id: expected PAIRED_TASK_MEAN_T, got {self.method_id}")

        if not isinstance(self.effect_scale_id, EffectScaleId):
            try:
                object.__setattr__(
                    self,
                    "effect_scale_id",
                    EffectScaleId(self.effect_scale_id),
                )
            except (ValueError, TypeError):
                raise ValueError(f"unsupported effect scale: {self.effect_scale_id}")

        if self.effect_scale_id is not EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1:
            raise ValueError(f"unsupported effect scale: {self.effect_scale_id}")

        if not isinstance(self.hypothesis_intent, HypothesisIntent):
            try:
                object.__setattr__(
                    self,
                    "hypothesis_intent",
                    HypothesisIntent(self.hypothesis_intent),
                )
            except (ValueError, TypeError):
                raise ValueError(f"unsupported hypothesis intent: {self.hypothesis_intent}")

        if self.hypothesis_intent is HypothesisIntent.EQUIVALENCE:
            raise NotImplementedError("TOST equivalence power planning is NOT_IMPLEMENTED_BY_DESIGN for this step")

        if self.hypothesis_intent not in {HypothesisIntent.SUPERIORITY, HypothesisIntent.NON_INFERIORITY}:
            raise ValueError(f"unsupported hypothesis intent: {self.hypothesis_intent}")

        if not math.isfinite(self.alpha) or not (0.0 < self.alpha < 1.0):
            raise ValueError(f"alpha must be a finite float in (0, 1), got {self.alpha}")

        if not math.isfinite(self.target_power) or not (0.0 < self.target_power < 1.0):
            raise ValueError(f"target_power must be a finite float in (0, 1), got {self.target_power}")

        if self.target_power <= self.alpha:
            raise ValueError(
                f"target_power ({self.target_power}) must be strictly greater than alpha ({self.alpha}) for directional power planning"
            )

        if not math.isfinite(self.null_boundary) or not (-2.0 <= self.null_boundary <= 2.0):
            raise ValueError(f"null_boundary out of bounds for {self.effect_scale_id.value}: {self.null_boundary}")

        if self.task_count is None and self.target_effect is None:
            raise ValueError("plan must specify at least one of task_count or target_effect")

        if self.task_count is not None:
            if not isinstance(self.task_count, int) or self.task_count < 5:
                raise ValueError(f"task_count must be an integer >= 5 (method floor), got {self.task_count}")

        if self.target_effect is not None:
            if not math.isfinite(self.target_effect) or not (-2.0 <= self.target_effect <= 2.0):
                raise ValueError(f"target_effect out of bounds for {self.effect_scale_id.value}: {self.target_effect}")
            if self.hypothesis_intent is HypothesisIntent.SUPERIORITY:
                if self.target_effect <= self.null_boundary:
                    raise ValueError(
                        f"target_effect ({self.target_effect}) must be strictly greater than null_boundary ({self.null_boundary}) for upper-tail superiority"
                    )
            if self.max_task_count is None:
                raise ValueError(
                    "max_task_count must be explicitly specified when target_effect is provided for required-task-count inversion"
                )

        if self.max_task_count is not None:
            if isinstance(self.max_task_count, bool) or not isinstance(self.max_task_count, int):
                raise ValueError(
                    f"max_task_count must be an integer, got {type(self.max_task_count).__name__}: {self.max_task_count}"
                )
            if self.max_task_count < 5:
                raise ValueError(f"max_task_count must be >= 5 (method floor), got {self.max_task_count}")

        if self.practical_effect_threshold is not None:
            if not math.isfinite(self.practical_effect_threshold) or not (-2.0 <= self.practical_effect_threshold <= 2.0):
                raise ValueError(
                    f"practical_effect_threshold out of bounds for {self.effect_scale_id.value}: {self.practical_effect_threshold}"
                )

        if self.metric_id is not None:
            require_identity(self.metric_id, "metric_id")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class PowerAdequacyResult:
    plan_digest: str
    planner_version: str
    planner_implementation_digest: str
    outcome: PowerPlanningOutcome
    reason_code: str
    null_boundary: float
    alpha: float
    target_power: float
    assumed_task_sd: float
    effect_scale_id: EffectScaleId = EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
    task_count: int | None = None
    target_effect: float | None = None
    planned_power: float | None = None
    mde_gap: float | None = None
    mde_absolute_effect: float | None = None
    required_task_count: int | None = None
    practical_effect_threshold: float | None = None
    schema_version: str = "vixana.v6.power-adequacy-result/1.0"

    def __post_init__(self) -> None:
        require_digest(self.plan_digest, "plan_digest")
        require_identity(self.planner_version, "planner_version")
        require_digest(self.planner_implementation_digest, "planner_implementation_digest")
        require_identity(self.reason_code, "reason_code")

        if not isinstance(self.outcome, PowerPlanningOutcome):
            try:
                object.__setattr__(self, "outcome", PowerPlanningOutcome(self.outcome))
            except (ValueError, TypeError):
                raise ValueError(f"unsupported outcome: {self.outcome}")

        if not isinstance(self.effect_scale_id, EffectScaleId):
            try:
                object.__setattr__(self, "effect_scale_id", EffectScaleId(self.effect_scale_id))
            except (ValueError, TypeError):
                raise ValueError(f"unsupported effect scale: {self.effect_scale_id}")

        if not math.isfinite(self.null_boundary) or not (-2.0 <= self.null_boundary <= 2.0):
            raise ValueError("null_boundary out of bounds")
        if not math.isfinite(self.alpha) or not (0.0 < self.alpha < 1.0):
            raise ValueError("alpha must be in (0, 1)")
        if not math.isfinite(self.target_power) or not (0.0 < self.target_power < 1.0):
            raise ValueError("target_power must be in (0, 1)")
        if not math.isfinite(self.assumed_task_sd) or self.assumed_task_sd <= 0.0:
            raise ValueError("assumed_task_sd must be finite > 0")

        if self.outcome is PowerPlanningOutcome.VALID:
            if self.planned_power is not None:
                if not math.isfinite(self.planned_power) or not (0.0 <= self.planned_power <= 1.0):
                    raise ValueError("planned_power must be in [0, 1]")
            if self.mde_gap is not None:
                if not math.isfinite(self.mde_gap) or self.mde_gap <= 0.0:
                    raise ValueError("mde_gap must be finite > 0")
            if self.mde_absolute_effect is not None:
                if not math.isfinite(self.mde_absolute_effect) or not (-2.0 <= self.mde_absolute_effect <= 2.0):
                    raise ValueError("mde_absolute_effect must be in [-2, 2]")
            if self.required_task_count is not None:
                if not isinstance(self.required_task_count, int) or self.required_task_count < 5:
                    raise ValueError("required_task_count must be int >= 5")
        else:
            if self.outcome is PowerPlanningOutcome.POWER_TARGET_UNATTAINABLE_WITHIN_EFFECT_SCALE:
                if self.mde_gap is not None or self.mde_absolute_effect is not None:
                    raise ValueError("mde must be None when unattainable within scale")
            if self.outcome is PowerPlanningOutcome.TASK_COUNT_SEARCH_LIMIT_REACHED:
                if self.required_task_count is not None:
                    raise ValueError("required_task_count must be None when search limit reached")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class Gate6PowerAdequacyPlanner:
    name: str = "Gate6PowerAdequacyPlanner"
    version: str = "1.1.0"
    method_id: str = "PAIRED_TASK_MEAN_T"
    engine: str = "scipy.stats.t+scipy.stats.nct"
    effect_scale_id: EffectScaleId = EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1
    min_task_count: int = 5
    schema_version: str = "vixana.v6.power-adequacy-planner/1.1"

    IMPLEMENTATION_DIGEST: str = canonical_digest({
        "planner_name": "Gate6PowerAdequacyPlanner",
        "planner_version": "1.1.0",
        "method_id": "PAIRED_TASK_MEAN_T",
        "engine": "scipy.stats.t+scipy.stats.nct",
        "effect_scale_id": EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1.value,
        "min_task_count": 5,
        "scipy_version": scipy.__version__,
        "numpy_version": numpy.__version__,
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}",
        "schema_version": "vixana.v6.power-adequacy-planner/1.1",
    })

    @property
    def implementation_digest(self) -> str:
        return self.IMPLEMENTATION_DIGEST

    def evaluate_power(
        self,
        *,
        task_count: int,
        target_effect: float,
        assumed_task_sd: float,
        alpha: float,
        null_boundary: float = 0.0,
    ) -> float:
        """Compute exact planned power using the noncentral t distribution."""
        if not isinstance(task_count, int) or task_count < self.min_task_count:
            raise ValueError(f"task_count must be an integer >= {self.min_task_count}, got {task_count}")
        if not math.isfinite(assumed_task_sd) or assumed_task_sd <= 0.0:
            raise ValueError(f"assumed_task_sd must be a finite float > 0, got {assumed_task_sd}")
        if not math.isfinite(alpha) or not (0.0 < alpha < 1.0):
            raise ValueError(f"alpha must be in (0, 1), got {alpha}")
        if not math.isfinite(null_boundary) or not (-2.0 <= null_boundary <= 2.0):
            raise ValueError(f"null_boundary out of bounds [-2, 2]: {null_boundary}")
        if not math.isfinite(target_effect) or not (-2.0 <= target_effect <= 2.0):
            raise ValueError(f"target_effect out of bounds [-2, 2]: {target_effect}")
        if target_effect <= null_boundary:
            raise ValueError(
                f"target_effect ({target_effect}) must be > null_boundary ({null_boundary}) for upper-tail superiority"
            )

        df = task_count - 1
        effect_gap = target_effect - null_boundary
        t_crit = float(student_t.ppf(1.0 - alpha, df))
        ncp = (effect_gap * math.sqrt(task_count)) / assumed_task_sd
        power = float(student_nct.sf(t_crit, df, ncp))
        if not math.isfinite(power):
            raise ArithmeticError("noncentral-t power calculation returned non-finite value")
        return max(0.0, min(1.0, power))

    def compute_mde(
        self,
        *,
        task_count: int,
        target_power: float,
        assumed_task_sd: float,
        alpha: float,
        null_boundary: float = 0.0,
        scale_max: float = 2.0,
        xtol: float = 1e-12,
        rtol: float = 1e-10,
    ) -> tuple[float, float] | None:
        """Compute minimum detectable effect gap and absolute effect on scale.

        Returns (mde_gap, mde_absolute_effect) or None if target power is
        unattainable within the scale bounds [-2, +2].
        """
        if not isinstance(task_count, int) or task_count < self.min_task_count:
            raise ValueError(f"task_count must be an integer >= {self.min_task_count}, got {task_count}")
        if not math.isfinite(assumed_task_sd) or assumed_task_sd <= 0.0:
            raise ValueError(f"assumed_task_sd must be a finite float > 0, got {assumed_task_sd}")
        if not math.isfinite(alpha) or not (0.0 < alpha < 1.0):
            raise ValueError(f"alpha must be in (0, 1), got {alpha}")
        if not math.isfinite(target_power) or not (0.0 < target_power < 1.0):
            raise ValueError(f"target_power must be in (0, 1), got {target_power}")
        if target_power <= alpha:
            raise ValueError(f"target_power ({target_power}) must be strictly greater than alpha ({alpha})")
        if not math.isfinite(null_boundary) or not (-2.0 <= null_boundary <= 2.0):
            raise ValueError(f"null_boundary out of bounds [-2, 2]: {null_boundary}")
        if null_boundary >= scale_max:
            return None

        max_gap = scale_max - null_boundary
        # Evaluate power at maximum possible scale boundary
        max_power = self.evaluate_power(
            task_count=task_count,
            target_effect=scale_max,
            assumed_task_sd=assumed_task_sd,
            alpha=alpha,
            null_boundary=null_boundary,
        )
        if max_power < target_power:
            return None

        df = task_count - 1
        t_crit = float(student_t.ppf(1.0 - alpha, df))

        def objective(gap: float) -> float:
            ncp = (gap * math.sqrt(task_count)) / assumed_task_sd
            return float(student_nct.sf(t_crit, df, ncp)) - target_power

        # Monotonic root finding between 0.0 and max_gap
        mde_gap = float(brentq(objective, 0.0, max_gap, xtol=xtol, rtol=rtol))
        mde_absolute = null_boundary + mde_gap
        if not (-2.0 <= mde_absolute <= scale_max + 1e-9):
            return None
        mde_absolute = min(scale_max, mde_absolute)
        return (mde_gap, mde_absolute)

    def compute_required_task_count(
        self,
        *,
        target_effect: float,
        target_power: float,
        assumed_task_sd: float,
        alpha: float,
        max_task_count: int,
        null_boundary: float = 0.0,
        min_task_count: int | None = None,
    ) -> int | None:
        """Find the smallest integer task count meeting target power.

        Returns the minimal integer n in [min_task_count, max_task_count]
        or None if target power is not attained within max_task_count.
        """
        if isinstance(max_task_count, bool) or not isinstance(max_task_count, int):
            raise ValueError(
                f"max_task_count must be an integer, got {type(max_task_count).__name__}: {max_task_count}"
            )
        min_n = self.min_task_count if min_task_count is None else min_task_count
        if min_n < self.min_task_count:
            raise ValueError(f"min_task_count cannot be below method floor {self.min_task_count}")
        if max_task_count < min_n:
            raise ValueError(f"max_task_count ({max_task_count}) cannot be below min_task_count ({min_n})")

        # Fast boundary check at max_task_count
        p_max = self.evaluate_power(
            task_count=max_task_count,
            target_effect=target_effect,
            assumed_task_sd=assumed_task_sd,
            alpha=alpha,
            null_boundary=null_boundary,
        )
        if p_max < target_power:
            return None

        # Check floor
        p_min = self.evaluate_power(
            task_count=min_n,
            target_effect=target_effect,
            assumed_task_sd=assumed_task_sd,
            alpha=alpha,
            null_boundary=null_boundary,
        )
        if p_min >= target_power:
            return min_n

        # Binary search for smallest integer n satisfying power(n) >= target_power
        low = min_n
        high = max_task_count
        ans = high
        while low <= high:
            mid = (low + high) // 2
            p = self.evaluate_power(
                task_count=mid,
                target_effect=target_effect,
                assumed_task_sd=assumed_task_sd,
                alpha=alpha,
                null_boundary=null_boundary,
            )
            if p >= target_power:
                ans = mid
                high = mid - 1
            else:
                low = mid + 1
        return ans

    def plan(
        self,
        plan: PowerAdequacyPlan,
        dispersion_assumption: PlanningDispersionAssumption,
    ) -> PowerAdequacyResult:
        """Execute deterministic power adequacy planning."""
        # 1. Authority and identity checks
        if plan.effect_scale_id is not self.effect_scale_id:
            raise ValueError(f"plan effect scale {plan.effect_scale_id} does not match planner {self.effect_scale_id}")
        if dispersion_assumption.effect_scale_id is not self.effect_scale_id:
            raise ValueError(
                f"dispersion assumption effect scale {dispersion_assumption.effect_scale_id} does not match planner {self.effect_scale_id}"
            )
        if dispersion_assumption.digest != plan.dispersion_assumption_digest:
            return PowerAdequacyResult(
                plan_digest=plan.digest,
                planner_version=self.version,
                planner_implementation_digest=self.implementation_digest,
                outcome=PowerPlanningOutcome.INVALID_PLAN,
                reason_code="DISPERSION_DIGEST_MISMATCH",
                null_boundary=plan.null_boundary,
                alpha=plan.alpha,
                target_power=plan.target_power,
                assumed_task_sd=dispersion_assumption.assumed_task_sd,
                effect_scale_id=plan.effect_scale_id,
                task_count=plan.task_count,
                target_effect=plan.target_effect,
                practical_effect_threshold=plan.practical_effect_threshold,
            )
        if plan.method_id != self.method_id:
            raise ValueError(f"plan method {plan.method_id} does not match planner {self.method_id}")

        # 2. Extract verified parameters
        alpha = plan.alpha
        target_power = plan.target_power
        null_boundary = plan.null_boundary
        assumed_sd = dispersion_assumption.assumed_task_sd

        planned_power: float | None = None
        mde_gap: float | None = None
        mde_absolute: float | None = None
        required_n: int | None = None

        # 3. Compute planned power if both task_count and target_effect are present
        if plan.task_count is not None and plan.target_effect is not None:
            try:
                planned_power = self.evaluate_power(
                    task_count=plan.task_count,
                    target_effect=plan.target_effect,
                    assumed_task_sd=assumed_sd,
                    alpha=alpha,
                    null_boundary=null_boundary,
                )
            except (ArithmeticError, FloatingPointError):
                return PowerAdequacyResult(
                    plan_digest=plan.digest,
                    planner_version=self.version,
                    planner_implementation_digest=self.implementation_digest,
                    outcome=PowerPlanningOutcome.NUMERICAL_ERROR,
                    reason_code="NUMERICAL_CALCULATION_FAILED",
                    null_boundary=null_boundary,
                    alpha=alpha,
                    target_power=target_power,
                    assumed_task_sd=assumed_sd,
                    effect_scale_id=plan.effect_scale_id,
                    task_count=plan.task_count,
                    target_effect=plan.target_effect,
                    practical_effect_threshold=plan.practical_effect_threshold,
                )

        # 4. Compute MDE if task_count is present
        if plan.task_count is not None:
            try:
                mde_res = self.compute_mde(
                    task_count=plan.task_count,
                    target_power=target_power,
                    assumed_task_sd=assumed_sd,
                    alpha=alpha,
                    null_boundary=null_boundary,
                )
            except (ArithmeticError, FloatingPointError):
                return PowerAdequacyResult(
                    plan_digest=plan.digest,
                    planner_version=self.version,
                    planner_implementation_digest=self.implementation_digest,
                    outcome=PowerPlanningOutcome.NUMERICAL_ERROR,
                    reason_code="NUMERICAL_CALCULATION_FAILED",
                    null_boundary=null_boundary,
                    alpha=alpha,
                    target_power=target_power,
                    assumed_task_sd=assumed_sd,
                    effect_scale_id=plan.effect_scale_id,
                    task_count=plan.task_count,
                    target_effect=plan.target_effect,
                    planned_power=planned_power,
                    practical_effect_threshold=plan.practical_effect_threshold,
                )
            if mde_res is None:
                return PowerAdequacyResult(
                    plan_digest=plan.digest,
                    planner_version=self.version,
                    planner_implementation_digest=self.implementation_digest,
                    outcome=PowerPlanningOutcome.POWER_TARGET_UNATTAINABLE_WITHIN_EFFECT_SCALE,
                    reason_code="POWER_TARGET_UNATTAINABLE_WITHIN_EFFECT_SCALE",
                    null_boundary=null_boundary,
                    alpha=alpha,
                    target_power=target_power,
                    assumed_task_sd=assumed_sd,
                    effect_scale_id=plan.effect_scale_id,
                    task_count=plan.task_count,
                    target_effect=plan.target_effect,
                    planned_power=planned_power,
                    practical_effect_threshold=plan.practical_effect_threshold,
                )
            mde_gap, mde_absolute = mde_res

        # 5. Compute required task count if target_effect is present
        if plan.target_effect is not None:
            try:
                required_n = self.compute_required_task_count(
                    target_effect=plan.target_effect,
                    target_power=target_power,
                    assumed_task_sd=assumed_sd,
                    alpha=alpha,
                    null_boundary=null_boundary,
                    min_task_count=self.min_task_count,
                    max_task_count=plan.max_task_count,
                )
            except (ArithmeticError, FloatingPointError):
                return PowerAdequacyResult(
                    plan_digest=plan.digest,
                    planner_version=self.version,
                    planner_implementation_digest=self.implementation_digest,
                    outcome=PowerPlanningOutcome.NUMERICAL_ERROR,
                    reason_code="NUMERICAL_CALCULATION_FAILED",
                    null_boundary=null_boundary,
                    alpha=alpha,
                    target_power=target_power,
                    assumed_task_sd=assumed_sd,
                    effect_scale_id=plan.effect_scale_id,
                    task_count=plan.task_count,
                    target_effect=plan.target_effect,
                    planned_power=planned_power,
                    mde_gap=mde_gap,
                    mde_absolute_effect=mde_absolute,
                    practical_effect_threshold=plan.practical_effect_threshold,
                )
            if required_n is None:
                return PowerAdequacyResult(
                    plan_digest=plan.digest,
                    planner_version=self.version,
                    planner_implementation_digest=self.implementation_digest,
                    outcome=PowerPlanningOutcome.TASK_COUNT_SEARCH_LIMIT_REACHED,
                    reason_code="TASK_COUNT_SEARCH_LIMIT_REACHED",
                    null_boundary=null_boundary,
                    alpha=alpha,
                    target_power=target_power,
                    assumed_task_sd=assumed_sd,
                    effect_scale_id=plan.effect_scale_id,
                    task_count=plan.task_count,
                    target_effect=plan.target_effect,
                    planned_power=planned_power,
                    mde_gap=mde_gap,
                    mde_absolute_effect=mde_absolute,
                    practical_effect_threshold=plan.practical_effect_threshold,
                )

        return PowerAdequacyResult(
            plan_digest=plan.digest,
            planner_version=self.version,
            planner_implementation_digest=self.implementation_digest,
            outcome=PowerPlanningOutcome.VALID,
            reason_code="OK",
            null_boundary=null_boundary,
            alpha=alpha,
            target_power=target_power,
            assumed_task_sd=assumed_sd,
            effect_scale_id=plan.effect_scale_id,
            task_count=plan.task_count,
            target_effect=plan.target_effect,
            planned_power=planned_power,
            mde_gap=mde_gap,
            mde_absolute_effect=mde_absolute,
            required_task_count=required_n,
            practical_effect_threshold=plan.practical_effect_threshold,
        )

