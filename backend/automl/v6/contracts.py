"""Public, immutable contracts for the isolated Vixana V6 engine."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from .canonical import canonical_digest
from .lineage import ExclusionEvidence
from .metric_registry import DIRECTIONS, validate_task_metric


CONTRACT_SCHEMA_VERSION = "vixana.v6.contract/1.0"
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


class CompletionState(str, Enum):
    COMPLETED = "COMPLETED"
    COMPLETED_DEGRADED = "COMPLETED_DEGRADED"
    INCOMPLETE_FINALIZATION = "INCOMPLETE_FINALIZATION"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class AgentAvailability(str, Enum):
    DISABLED = "DISABLED"
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"
    FAILED = "FAILED"


class AgentExecutionStatus(str, Enum):
    NOT_REQUESTED = "NOT_REQUESTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class TaskType(str, Enum):
    BINARY = "BINARY"
    MULTICLASS = "MULTICLASS"
    REGRESSION = "REGRESSION"


class MetricDirection(str, Enum):
    MAXIMIZE = "MAXIMIZE"
    MINIMIZE = "MINIMIZE"
    FAVOR_HIGHER = "MAXIMIZE"
    FAVOR_LOWER = "MINIMIZE"


class TrialStatus(str, Enum):
    SCORED = "SCORED"
    REJECTED = "REJECTED"
    TIMED_OUT = "TIMED_OUT"
    FAILED = "FAILED"


class ProvenanceOrigin(str, Enum):
    DETERMINISTIC = "DETERMINISTIC"
    MODEL = "MODEL"
    CACHE = "CACHE"
    REPLAY = "REPLAY"


class EvaluationScope(str, Enum):
    SCRIPTED = "SCRIPTED"
    SEARCH = "SEARCH"
    PROMOTION = "PROMOTION"
    TERMINAL = "TERMINAL"


class PredictionKind(str, Enum):
    PROBABILITY = "PROBABILITY"
    SCALAR = "SCALAR"


class LearnerAvailability(str, Enum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


class FeatureValueType(str, Enum):
    NUMERIC = "NUMERIC"
    BOOLEAN = "BOOLEAN"
    CATEGORICAL = "CATEGORICAL"
    DATETIME = "DATETIME"


@dataclass(frozen=True, slots=True)
class FeatureNode:
    node_id: str
    operator_id: str
    input_refs: tuple[str, ...]
    output_type: FeatureValueType
    parameters: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not self.node_id.strip() or not self.operator_id.strip():
            raise ValueError("feature node and operator identities are required")
        if not self.input_refs:
            raise ValueError("feature nodes require at least one typed input")
        parameter_names = [name for name, _value in self.parameters]
        if any(not name.strip() for name in parameter_names):
            raise ValueError("feature parameter names must be non-empty")
        if len(parameter_names) != len(set(parameter_names)):
            raise ValueError("feature parameter names must be unique")


@dataclass(frozen=True, slots=True)
class FeatureProgram:
    program_id: str
    grammar_version: str
    input_columns: tuple[str, ...]
    nodes: tuple[FeatureNode, ...]
    output_node_ids: tuple[str, ...]
    origin: ProvenanceOrigin
    schema_version: str = CONTRACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.program_id.strip() or not self.grammar_version.strip():
            raise ValueError("feature program and grammar identities are required")
        if not self.input_columns or len(set(self.input_columns)) != len(self.input_columns):
            raise ValueError("feature input columns must be non-empty and unique")
        node_ids = [node.node_id for node in self.nodes]
        if not node_ids or len(node_ids) != len(set(node_ids)):
            raise ValueError("feature node IDs must be non-empty and unique")

        available_refs = {f"column:{column}" for column in self.input_columns}
        for node in self.nodes:
            unknown = set(node.input_refs) - available_refs
            if unknown:
                raise ValueError(
                    f"feature node {node.node_id!r} has unknown or forward references: "
                    f"{sorted(unknown)}"
                )
            available_refs.add(f"node:{node.node_id}")
        if not self.output_node_ids:
            raise ValueError("feature program requires at least one output node")
        if not set(self.output_node_ids).issubset(set(node_ids)):
            raise ValueError("feature outputs must reference declared node IDs")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class MetricSpec:
    metric_id: str
    direction: MetricDirection
    objective_id: str
    reporting_name: str
    schema_version: str = CONTRACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not isinstance(self.direction, MetricDirection):
            raise ValueError("metric direction must be MetricDirection")
        if not isinstance(self.metric_id, str):
            raise ValueError("metric identifier must be a string")
        # A standalone MetricSpec is also used by generic selection tests
        # with declared custom metrics. The closed scientific registry is
        # enforced when a TaskSpec binds the metric to an executable task.
        if self.metric_id in DIRECTIONS and self.direction.value != DIRECTIONS[self.metric_id]:
            raise ValueError("metric direction mismatch")
        for name, value in (
            ("metric_id", self.metric_id),
            ("objective_id", self.objective_id),
            ("reporting_name", self.reporting_name),
        ):
            if not value.strip():
                raise ValueError(f"{name} must be non-empty")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class TaskSpec:
    task_id: str
    task_type: TaskType
    target_column: str
    metric: MetricSpec
    class_labels: tuple[str, ...] = ()
    split_semantics: str = "IID"
    schema_version: str = CONTRACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not isinstance(self.task_type, TaskType):
            raise ValueError("task_type must be TaskType")
        if not isinstance(self.metric, MetricSpec):
            raise ValueError("task metric must be MetricSpec")
        validate_task_metric(self.task_type.value, self.metric.metric_id, self.metric.direction.value)
        if not self.task_id.strip() or not self.target_column.strip():
            raise ValueError("task_id and target_column must be non-empty")
        if not self.split_semantics.strip():
            raise ValueError("split_semantics must be non-empty")
        if len(set(self.class_labels)) != len(self.class_labels):
            raise ValueError("class labels must be unique and ordered")
        if self.task_type is TaskType.BINARY and len(self.class_labels) != 2:
            raise ValueError("binary tasks require exactly two class labels")
        if self.task_type is TaskType.MULTICLASS and len(self.class_labels) < 3:
            raise ValueError("multiclass tasks require at least three class labels")
        if self.task_type is TaskType.REGRESSION and self.class_labels:
            raise ValueError("regression tasks cannot declare class labels")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class FitLineage:
    training_membership_digest: str
    preprocessing_state_digest: str
    learner_fit_digest: str
    excluded_row_ids_digest: str | None = None
    dataset_digest: str | None = None
    task_digest: str | None = None
    training_partition_id: str | None = None
    recipe_digest: str | None = None
    learner_id: str | None = None
    random_seed: int | None = None
    resource_policy_digest: str | None = None
    software_digest: str | None = None
    configuration_digest: str | None = None
    parent_lineage_digests: tuple[str, ...] = ()
    provenance_origin: ProvenanceOrigin = ProvenanceOrigin.DETERMINISTIC
    exclusion_evidence: ExclusionEvidence | None = None
    schema_version: str = CONTRACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        required = (
            self.training_membership_digest,
            self.preprocessing_state_digest,
            self.learner_fit_digest,
        )
        if any(_SHA256_RE.fullmatch(value) is None for value in required):
            raise ValueError("fit-lineage identities must be SHA-256 digests")
        optional_digests = (
            self.excluded_row_ids_digest,
            self.dataset_digest,
            self.task_digest,
            self.recipe_digest,
            self.resource_policy_digest,
            self.software_digest,
            self.configuration_digest,
            *self.parent_lineage_digests,
        )
        if any(
            value is not None and _SHA256_RE.fullmatch(value) is None
            for value in optional_digests
        ):
            raise ValueError("optional fit-lineage identities must be SHA-256 digests")
        if self.training_partition_id is not None and not self.training_partition_id.strip():
            raise ValueError("training partition identity cannot be blank")
        if self.learner_id is not None and not self.learner_id.strip():
            raise ValueError("learner identity cannot be blank")
        if self.random_seed is not None and self.random_seed < 0:
            raise ValueError("fit-lineage random seed must be non-negative")
        if len(set(self.parent_lineage_digests)) != len(self.parent_lineage_digests):
            raise ValueError("parent lineage identities must be unique")
        if self.exclusion_evidence is not None and self.excluded_row_ids_digest is not None:
            proven_sets = self.exclusion_evidence.excluded_row_set_digests
            if len(proven_sets) != 1 or proven_sets[0] != self.excluded_row_ids_digest:
                raise ValueError(
                    "legacy exclusion digest conflicts with authoritative evidence"
                )
        if (
            self.exclusion_evidence is not None
            and not self.parent_lineage_digests
            and any(
                stage.training_membership_digest != self.training_membership_digest
                for stage in self.exclusion_evidence.stages
            )
        ):
            raise ValueError(
                "direct exclusion evidence belongs to another training membership"
            )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class PredictionBlock:
    block_id: str
    row_ids: tuple[str, ...]
    values: tuple[tuple[float, ...], ...]
    class_order: tuple[str, ...]
    completeness_mask: tuple[bool, ...]
    evaluation_scope: EvaluationScope
    fit_lineage: FitLineage
    prediction_kind: PredictionKind | None = None
    partition_id: str | None = None
    fold_id: str | None = None
    learner_id: str | None = None
    recipe_digest: str | None = None
    fitted_state_digest: str | None = None
    training_partition_digest: str | None = None
    provenance_origin: ProvenanceOrigin = ProvenanceOrigin.DETERMINISTIC
    parent_prediction_digests: tuple[str, ...] = ()
    schema_version: str = CONTRACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.block_id.strip() or not self.row_ids:
            raise ValueError("prediction block identity and rows are required")
        if len(set(self.row_ids)) != len(self.row_ids):
            raise ValueError("prediction row IDs must be unique")
        if len(self.row_ids) != len(self.values):
            raise ValueError("prediction values must align one-to-one with row IDs")
        if len(self.row_ids) != len(self.completeness_mask):
            raise ValueError("completeness mask must align with row IDs")
        width = len(self.class_order) if self.class_order else 1
        if any(len(row) != width for row in self.values):
            raise ValueError("prediction width must match class order or scalar output")
        if any(not math.isfinite(value) for row in self.values for value in row):
            raise ValueError("prediction values must be finite")
        effective_kind = self.prediction_kind or (
            PredictionKind.PROBABILITY if self.class_order else PredictionKind.SCALAR
        )
        if effective_kind is PredictionKind.PROBABILITY and not self.class_order:
            raise ValueError("probability predictions require an explicit class order")
        if effective_kind is PredictionKind.SCALAR and self.class_order:
            raise ValueError("scalar predictions cannot declare a class order")
        for name, value in (
            ("partition_id", self.partition_id),
            ("fold_id", self.fold_id),
            ("learner_id", self.learner_id),
        ):
            if value is not None and not value.strip():
                raise ValueError(f"{name} cannot be blank")
        identity_digests = (
            self.recipe_digest,
            self.fitted_state_digest,
            self.training_partition_digest,
            *self.parent_prediction_digests,
        )
        if any(
            value is not None and _SHA256_RE.fullmatch(value) is None
            for value in identity_digests
        ):
            raise ValueError("prediction identities must be SHA-256 digests")
        if len(set(self.parent_prediction_digests)) != len(
            self.parent_prediction_digests
        ):
            raise ValueError("parent prediction identities must be unique")

    @property
    def is_complete(self) -> bool:
        return all(self.completeness_mask)

    @property
    def effective_kind(self) -> PredictionKind:
        return self.prediction_kind or (
            PredictionKind.PROBABILITY if self.class_order else PredictionKind.SCALAR
        )

    @property
    def comparison_key(self) -> tuple[object, ...]:
        """Identity fields that must match before predictions can be compared."""

        return (
            self.row_ids,
            self.effective_kind,
            self.class_order,
            self.evaluation_scope,
            self.partition_id,
            self.fold_id,
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class TrialOutcome:
    trial_id: str
    learner_id: str
    status: TrialStatus
    metric_id: str
    score: float | None = None
    prediction_block_digest: str | None = None
    reason_code: str | None = None
    schema_version: str = CONTRACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.trial_id.strip() or not self.learner_id.strip():
            raise ValueError("trial and learner identities are required")
        if self.status is TrialStatus.SCORED:
            if self.score is None or not math.isfinite(self.score):
                raise ValueError("a scored trial requires a finite score")
            if not self.prediction_block_digest:
                raise ValueError("a scored trial requires prediction evidence")
        elif self.score is not None:
            raise ValueError("failed, rejected, or timed-out trials are not numbers")
        if self.prediction_block_digest is not None:
            if _SHA256_RE.fullmatch(self.prediction_block_digest) is None:
                raise ValueError("prediction block identity must be a SHA-256 digest")
        if self.status is not TrialStatus.SCORED and not self.reason_code:
            raise ValueError("non-scored trials require a reason_code")


@dataclass(frozen=True, slots=True)
class AgentArtifact:
    artifact_id: str
    origin: ProvenanceOrigin
    execution_status: AgentExecutionStatus
    model_id: str | None
    model_digest: str | None
    prompt_sha256: str | None
    response_sha256: str | None
    attempt_id: str
    completion_reason: str
    token_usage: int | None
    latency_ms: int | None
    proposal_digest: str | None = None
    schema_version: str = CONTRACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.artifact_id.strip() or not self.attempt_id.strip():
            raise ValueError("agent artifact and attempt identities are required")
        if not self.completion_reason.strip():
            raise ValueError("agent completion reason is required")
        if self.token_usage is not None and self.token_usage < 0:
            raise ValueError("token usage cannot be negative")
        if self.latency_ms is not None and self.latency_ms < 0:
            raise ValueError("latency cannot be negative")
        for field_name, digest in (
            ("model_digest", self.model_digest),
            ("prompt_sha256", self.prompt_sha256),
            ("response_sha256", self.response_sha256),
            ("proposal_digest", self.proposal_digest),
        ):
            if digest is not None and _SHA256_RE.fullmatch(digest) is None:
                raise ValueError(f"{field_name} must be a SHA-256 digest")
        if self.execution_status is not AgentExecutionStatus.SUCCEEDED:
            if self.proposal_digest is not None:
                raise ValueError("a failed/cancelled agent call cannot carry a proposal")
        model_backed_origins = {
            ProvenanceOrigin.MODEL,
            ProvenanceOrigin.CACHE,
            ProvenanceOrigin.REPLAY,
        }
        if self.origin in model_backed_origins:
            if not self.model_id or not self.model_digest:
                raise ValueError("model-backed provenance requires model identity")
            if (
                self.origin is not ProvenanceOrigin.MODEL
                and self.execution_status is AgentExecutionStatus.SUCCEEDED
            ):
                if not self.prompt_sha256 or not self.response_sha256:
                    raise ValueError(
                        "successful model-backed provenance requires prompt and response identities"
                    )
        if self.origin is ProvenanceOrigin.MODEL:
            if self.execution_status is AgentExecutionStatus.SUCCEEDED:
                required_model_evidence = (
                    self.prompt_sha256,
                    self.response_sha256,
                    self.token_usage,
                    self.latency_ms,
                )
                if any(value is None for value in required_model_evidence):
                    raise ValueError(
                        "successful live model provenance requires prompt, response, usage, and latency"
                    )


@dataclass(frozen=True, slots=True)
class FittedLearner:
    requested_learner_id: str
    actual_backend_id: str
    artifact_digest: str
    execution_scope: EvaluationScope
    schema_version: str = CONTRACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.requested_learner_id != self.actual_backend_id:
            raise ValueError(
                "learner substitution is forbidden: requested and actual identities differ"
            )
        if _SHA256_RE.fullmatch(self.artifact_digest) is None:
            raise ValueError("learner artifact identity must be a SHA-256 digest")


@runtime_checkable
class LearnerAdapter(Protocol):
    """Closed execution boundary implemented by concrete learner adapters."""

    @property
    def learner_id(self) -> str: ...

    def availability(self) -> LearnerAvailability: ...

    def fit(self, *, task: TaskSpec, authorization_decision_id: str) -> FittedLearner: ...

    def predict(self, fitted: FittedLearner) -> PredictionBlock: ...

    def save(self, fitted: FittedLearner, destination: str) -> str: ...


@dataclass(frozen=True, slots=True)
class ModelBundle:
    bundle_id: str
    completion_state: CompletionState
    evidence_scope: EvaluationScope
    deployable: bool
    learner_ids: tuple[str, ...]
    weights: tuple[float, ...]
    calibration_id: str | None
    preprocessing_artifact_digests: tuple[str, ...]
    policy_identities: tuple[tuple[str, str], ...]
    manifest_digest: str
    artifact_digests: tuple[str, ...]
    prediction_entrypoint: str | None
    schema_version: str = CONTRACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.bundle_id.strip() or not self.learner_ids:
            raise ValueError("bundle and learner identities are required")
        if len(self.learner_ids) != len(self.weights):
            raise ValueError("learner weights must align with learner identities")
        if len(self.learner_ids) != len(self.artifact_digests):
            raise ValueError("artifact identities must align with learners")
        if self.preprocessing_artifact_digests:
            if len(self.learner_ids) != len(self.preprocessing_artifact_digests):
                raise ValueError("preprocessing identities must align with learners")
        if any(weight < 0.0 or not math.isfinite(weight) for weight in self.weights):
            raise ValueError("learner weights must be finite and non-negative")
        if abs(sum(self.weights) - 1.0) > 1e-12:
            raise ValueError("learner weights must sum to one")
        if _SHA256_RE.fullmatch(self.manifest_digest) is None:
            raise ValueError("manifest identity must be a SHA-256 digest")
        if any(_SHA256_RE.fullmatch(value) is None for value in self.artifact_digests):
            raise ValueError("artifact identities must be SHA-256 digests")
        if any(
            _SHA256_RE.fullmatch(value) is None
            for value in self.preprocessing_artifact_digests
        ):
            raise ValueError("preprocessing identities must be SHA-256 digests")
        if self.deployable and not self.prediction_entrypoint:
            raise ValueError("a deployable bundle requires a prediction entrypoint")
        if self.completion_state is CompletionState.INCOMPLETE_FINALIZATION:
            if self.deployable:
                raise ValueError("an incomplete-finalization bundle cannot be deployable")

    @property
    def digest(self) -> str:
        return canonical_digest(self)
