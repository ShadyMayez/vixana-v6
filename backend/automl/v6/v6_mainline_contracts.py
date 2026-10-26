"""Authoritative contracts and schemas for Vixana V6 Mainline Core V1.

Frozen contracts for state machine, intake profiling, deterministic leakage audits,
candidate evidence, finalist selection, decision provenance, and run results.
Strictly decoupled from V5 legacy orchestration.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .canonical import canonical_digest, to_primitive
from .contracts import MetricDirection, MetricSpec, PredictionBlock
from .gate6_statistics import Gate6MetricEvidence
from .gate6_types import require_digest, require_identity


MAINLINE_CONTRACTS_SCHEMA_VERSION = "vixana.v6.mainline/1.0"


class V6MainlineState(str, Enum):
    """Sequential production lifecycle states for V6 Mainline Core V1."""

    INTAKE = "INTAKE"
    PROFILED = "PROFILED"
    SEARCH_AUTHORIZED = "SEARCH_AUTHORIZED"
    BASELINE_PORTFOLIO = "BASELINE_PORTFOLIO"
    DETERMINISTIC_FEATURE_SEARCH = "DETERMINISTIC_FEATURE_SEARCH"
    MODEL_PORTFOLIO_EVALUATION = "MODEL_PORTFOLIO_EVALUATION"
    FINALIST_FROZEN = "FINALIST_FROZEN"
    REFIT_COMMITTED = "REFIT_COMMITTED"
    LOCKED_REFIT = "LOCKED_REFIT"
    EVALUATED = "EVALUATED"
    REPORT_FROZEN = "REPORT_FROZEN"
    PENDING_EXTERNAL_VALIDATION = "PENDING_EXTERNAL_VALIDATION"
    COMPLETE = "COMPLETE"
    DEGRADED = "DEGRADED"
    FAILED = "FAILED"


class CandidateTierTag(str, Enum):
    """Empirical ablation tier classification."""

    B0 = "B0"  # Strong single-learner raw baseline (CatBoost)
    B1 = "B1"  # Four-learner CPU portfolio on raw features
    B2 = "B2"  # Four-learner CPU portfolio on selected deterministic features


class RepresentationKind(str, Enum):
    """Feature view representation identity."""

    RAW_CANONICAL_FEATURE_VIEW = "RAW_CANONICAL_FEATURE_VIEW"
    SELECTED_FEATURE_VIEW = "SELECTED_FEATURE_VIEW"


@dataclass(frozen=True, slots=True)
class V6DatasetProfile:
    """Structured deterministic profile of dataset intake."""

    row_count: int
    feature_count: int
    numeric_count: int
    categorical_count: int
    missingness_counts: dict[str, int]
    target_cardinality: int
    target_distribution: dict[str, int | float]
    constant_columns: tuple[str, ...]
    duplicate_feature_names: tuple[str, ...]
    high_cardinality_columns: tuple[str, ...]
    dataset_digest: str
    split_digest: str
    schema_version: str = "vixana.v6.dataset-profile/1.0"

    def __post_init__(self) -> None:
        if self.row_count <= 0:
            raise ValueError("row_count must be positive")
        if self.feature_count <= 0:
            raise ValueError("feature_count must be positive")
        require_digest(self.dataset_digest, "dataset_digest")
        require_digest(self.split_digest, "split_digest")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class V6LeakageAuditEvidence:
    """Immutable evidence emitted by the conservative deterministic leakage auditor."""

    passed: bool
    target_in_predictors: bool
    exact_target_copy: bool
    deterministic_target_recoding: bool
    train_eval_row_overlap: bool
    outer_eval_in_search: bool
    target_in_feature_program_inputs: bool
    violation_details: tuple[str, ...] = ()
    schema_version: str = "vixana.v6.leakage-audit/1.0"

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class V6ShiftMetadata:
    """Lightweight metadata stub for dataset-shift observability."""

    numeric_summary_digest: str
    categorical_cardinality_digest: str
    missingness_profile_digest: str
    schema_digest: str
    schema_version: str = "vixana.v6.shift-metadata/1.0"

    def __post_init__(self) -> None:
        require_digest(self.numeric_summary_digest, "numeric_summary_digest")
        require_digest(self.categorical_cardinality_digest, "categorical_cardinality_digest")
        require_digest(self.missingness_profile_digest, "missingness_profile_digest")
        require_digest(self.schema_digest, "schema_digest")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class V6MainlineCandidateEvidence:
    """Typed immutable evidence record for a pipeline candidate."""

    candidate_id: str
    learner_id: str
    learner_config_digest: str
    representation_id: str
    representation_kind: RepresentationKind
    feature_program_digest: str | None
    split_digest: str
    execution_identity: str
    prediction_evidence_digest: str | None
    metric_evidence_digest: str | None
    metric_id: str
    metric_direction: MetricDirection
    metric_value: float | None
    cpu_seconds: float | None
    wall_seconds: float | None
    peak_rss_bytes: int | None
    is_valid: bool
    tier_tags: tuple[CandidateTierTag, ...]
    failure_reason: str | None = None
    schema_version: str = "vixana.v6.candidate-evidence/1.0"

    def __post_init__(self) -> None:
        require_identity(self.candidate_id, "candidate_id")
        require_identity(self.learner_id, "learner_id")
        require_digest(self.learner_config_digest, "learner_config_digest")
        require_identity(self.representation_id, "representation_id")
        require_digest(self.split_digest, "split_digest")
        require_identity(self.execution_identity, "execution_identity")
        require_identity(self.metric_id, "metric_id")
        if self.feature_program_digest is not None:
            require_digest(self.feature_program_digest, "feature_program_digest")
        if self.prediction_evidence_digest is not None:
            require_digest(self.prediction_evidence_digest, "prediction_evidence_digest")
        if self.metric_evidence_digest is not None:
            require_digest(self.metric_evidence_digest, "metric_evidence_digest")
        if self.is_valid:
            if self.candidate_id == "finalist_refit_eval" and self.metric_value is None:
                if not self.prediction_evidence_digest or self.metric_evidence_digest is not None:
                    raise ValueError("an unscored locked refit requires prediction custody only")
            else:
                if self.metric_value is None or not math.isfinite(self.metric_value):
                    raise ValueError("a valid candidate requires a finite metric_value")
                if not self.prediction_evidence_digest or not self.metric_evidence_digest:
                    raise ValueError("a valid candidate requires prediction and metric evidence digests")
        if not self.tier_tags:
            raise ValueError("candidate must declare at least one tier tag (B0, B1, B2)")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class SelectedFeatureRepresentation:
    """The frozen feature representation selected by B2 search."""

    representation_id: str
    feature_program_id: str | None
    feature_program_digest: str | None
    static_cost: int | None
    anchor_score: float | None
    anchor_metric_evidence_digest: str | None
    status: str
    evaluated_k: int
    schema_version: str = "vixana.v6.selected-representation/1.0"

    def __post_init__(self) -> None:
        require_identity(self.representation_id, "representation_id")
        if self.feature_program_digest is not None:
            require_digest(self.feature_program_digest, "feature_program_digest")
        if self.anchor_metric_evidence_digest is not None:
            require_digest(self.anchor_metric_evidence_digest, "anchor_metric_evidence_digest")
        if self.evaluated_k < 0:
            raise ValueError("evaluated_k cannot be negative")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class V6MainlineFinalist:
    """The immutable sealed finalist selected by V6_CORE_V1_FINALIST_SELECTION_POLICY."""

    finalist_id: str
    candidate_evidence: V6MainlineCandidateEvidence
    learner_id: str
    representation_id: str
    configuration: dict[str, Any]
    metric_policy: MetricSpec
    split_digest: str
    source_identity: str
    selection_policy_identity: str = "V6_CORE_V1_FINALIST_SELECTION_POLICY"
    schema_version: str = "vixana.v6.finalist/1.0"

    def __post_init__(self) -> None:
        require_identity(self.finalist_id, "finalist_id")
        require_identity(self.learner_id, "learner_id")
        require_identity(self.representation_id, "representation_id")
        require_digest(self.split_digest, "split_digest")
        require_digest(self.source_identity, "source_identity")
        require_identity(self.selection_policy_identity, "selection_policy_identity")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class V6DecisionProvenanceArtifact:
    """Formal audit artifact recording all deterministic decisions of a Mainline run."""

    run_id: str
    task_id: str
    metric_id: str
    metric_direction: MetricDirection
    raw_candidates: tuple[V6MainlineCandidateEvidence, ...]
    deterministic_feature_programs: tuple[dict[str, Any], ...]
    feature_candidate_rejections: tuple[dict[str, str], ...]
    selected_feature_representation: SelectedFeatureRepresentation
    transformed_candidates: tuple[V6MainlineCandidateEvidence, ...]
    finalist_ranking_inputs: tuple[str, ...]
    winning_candidate: V6MainlineCandidateEvidence
    selection_policy_identity: str
    degraded_states: tuple[str, ...]
    resource_summary: dict[str, Any]
    outer_evaluation_evidence: dict[str, Any] | None
    diagnostics: dict[str, Any] = field(default_factory=dict)
    schema_version: str = "vixana.v6.decision-provenance/1.0"

    def __post_init__(self) -> None:
        require_identity(self.run_id, "run_id")
        require_identity(self.task_id, "task_id")
        require_identity(self.metric_id, "metric_id")
        require_identity(self.selection_policy_identity, "selection_policy_identity")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class V6MainlineRunResult:
    """Overall outcome of a V6 Mainline Core V1 pipeline execution."""

    status: str
    state: V6MainlineState
    finalist: V6MainlineFinalist | None
    outer_metric_evidence: Gate6MetricEvidence | None
    outer_prediction_block: PredictionBlock | None
    decision_provenance: V6DecisionProvenanceArtifact | None
    logical_fit_count: int
    agent_request_count: int = 0
    ensemble_fit_count: int = 0
    loop_round_count: int = 0
    degraded_reasons: tuple[str, ...] = ()
    preprocessing_search_result: Any | None = None
    outer_prediction_export: V6MainlinePredictionExport | None = None
    independent_metric_pending: bool = False

    def __post_init__(self) -> None:
        if self.status != self.state.value:
            raise ValueError("Mainline status must match its lifecycle state")
        if self.independent_metric_pending and self.state is V6MainlineState.COMPLETE:
            raise ValueError("Mainline cannot claim completion while independent validation is pending")
        if self.state is V6MainlineState.PENDING_EXTERNAL_VALIDATION:
            if (not self.independent_metric_pending
                    or self.outer_prediction_export is None
                    or self.outer_prediction_block is not self.outer_prediction_export.block):
                raise ValueError("pending external validation requires the exact held-out prediction export")
        if (self.independent_metric_pending and self.state is V6MainlineState.DEGRADED
                and self.outer_prediction_export is None):
            raise ValueError("degraded B0 output cannot claim a pending export without held-out predictions")


@dataclass(frozen=True, slots=True)
class V6MainlinePredictionExport:
    """Worker-verified locked-refit prediction custody without truth or score."""

    block: PredictionBlock
    task_id: str
    comparator: str
    metric_id: str
    positive_class: str | None
    finalist_id: str
    planned_fit_id: str
    authorization_digest: str
    commitment_digest: str
    started_receipt_digest: str
    finished_receipt_digest: str
    resource_observation_digest: str
    prediction_artifact_sha256: str
    model_artifact_sha256: str
    input_bundle_sha256: str
    training_row_ids_digest: str
    evaluation_row_ids_digest: str
    worker_identity: str
    os_boundary_observation_digest: str | None = None

    @property
    def digest(self) -> str:
        return canonical_digest(self)
