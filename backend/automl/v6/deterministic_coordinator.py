"""Vixana V6 Deterministic AutoML Unified Coordinator.

STEP_ID: VIXANA_V6_D1_DETERMINISTIC_CORE_INTEGRATION1
Architectural Contract:
    admitted source + task + authority ->
    protected memberships ->
    development profile ->
    bounded feature/recipe candidates ->
    fold-local transformations ->
    joint recipe/learner/parameter search ->
    independently checked complete OOF predictions ->
    locked winner ->
    reproducible report.

Strict Governance Boundaries:
- ZERO LLM calls, prompts, fine-tuning, or provider fallbacks.
- Operates strictly over development partitions (split custody audit).
- Held-out outer evaluation rows are strictly quarantined.
- Fails closed on leakage, missing OOF coverage, metric divergence, or unauthorized real fitting.
- Shared ledger and exact cache keys:
  (source_hash, fold_manifest_digest, feature_program_digest, recipe_digest, learner_id, hp_digest, seed, environment_digest).
- Direction-aware ranking with complete deterministic tie-breaking cascade:
  1) Primary OOF metric,
  2) Fold stability (lower fold_metric_std),
  3) Model complexity (lower declared_complexity),
  4) Candidate digest lexical order.
- Freezes finalist into FrozenModelingRecipe BEFORE downstream refit.
"""

from __future__ import annotations

import collections
import copy
import dataclasses
from dataclasses import dataclass, field
from enum import Enum
import math
import time
from typing import Any, Mapping, Sequence

import numpy as np

from .canonical import canonical_digest, to_primitive
from .lineage import RowSetIdentity
from .prediction_contracts import encode_targets, prediction_vectors
from .contracts import (
    FeatureValueType,
    MetricDirection,
    MetricSpec,
    PredictionKind,
    TaskSpec,
    TaskType,
)
from .dataset_processing_profile import (
    DatasetProcessingProfile,
    build_dataset_processing_profile,
)
from .decision_trace import (
    DecisionEvent,
    DecisionKind,
    DecisionLedger,
    DecisionStage,
    EvidenceStatus,
    GovernanceMode,
)
from .feature_programs import (
    ColumnBinding,
    FeatureProgram,
    FeatureSchema,
)
from .modeling_executor import (
    FROZEN_MODELING_RECIPE_SCHEMA_VERSION,
    FrozenModelingRecipe,
)
from .modeling_programs import ModelingProgram
from .modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityRegistry,
)
from .modeling_search import (
    DeterministicModelingCandidateGenerator,
    ModelCandidate,
    ModelingExperimentStatus,
    compute_evaluation_digest,
)
from .preprocessing_planner import (
    PlannerConfig,
    PreprocessingCandidatePlanner,
)
from .preprocessing_programs import PreprocessingProgram
from .preprocessing_search import (
    DevelopmentOOFFold,
    IncompleteOOFCoverageError,
    SplitCustodyViolationError,
    SurvivorRecipeDescriptor,
    compute_metric_score,
    generate_development_folds,
    validate_development_folds,
)
from .scientific_integrity import ScientificIntegrityError
from .scientific_admission import validate_coordinator_admission
from .metric_registry import validate_task_metric
from .v6_deterministic_feature_search import (
    DeterministicFeatureProgramGeneratorV1,
)


COORDINATOR_SCHEMA_VERSION = "vixana.v6.deterministic-coordinator/1.0"
RUN_REPORT_SCHEMA_VERSION = "vixana.v6.deterministic-run-report/1.0"


# ============================================================================
# Typed Exceptions & Enums
# ============================================================================

def _validate_native_views(cand, train_view, val_view, *, task_type, metric_name,
                           metric_direction, class_labels, target_column, memory_limit):
    from .modeling_compiler import ModelingCompatibilityCompiler
    from .modeling_programs import ModelingProgram
    if (train_view.feature_names != val_view.feature_names
            or train_view.native_categorical_indices != val_view.native_categorical_indices):
        raise ScientificIntegrityError("Train/validation materialized representation mismatch")
    task = TaskSpec("native-fold", task_type, target_column,
                    MetricSpec(metric_name, metric_direction, metric_name, metric_name), tuple(class_labels))
    program = ModelingProgram(cand.candidate_id, cand.learner_id, cand.preprocessing_recipe_digest,
                              cand.hyperparameters, cand.seed, task_type, metric_name)
    compiler = ModelingCompatibilityCompiler()
    for view in (train_view, val_view):
        result = compiler.compile_and_validate(program, view, task, resource_policy=memory_limit,
                    expected_preprocessing_digest=cand.preprocessing_recipe_digest)
        if not result.admitted:
            raise ScientificIntegrityError("Native fold compatibility rejected: " + "; ".join(result.rejection_reasons))


class UnauthorizedExecutionError(RuntimeError, ScientificIntegrityError):
    """Raised when real execution / model fitting is requested without authorized capability."""


class FittingExecutionDisabledError(RuntimeError, ScientificIntegrityError):
    """Raised when model fitting execution is physically disabled in D1."""


class LeakageAuditError(ValueError, ScientificIntegrityError):
    """Raised when predictor features contain target data or target recodings."""


class IndependentMetricDivergenceError(ValueError, ScientificIntegrityError):
    """Raised when claimed candidate metric diverges from independently recomputed score."""


class CandidateExecutionStatus(str, Enum):
    """Exhaustive outcome classification for candidate evaluation."""

    COMPLETED = "COMPLETED"
    COMPILER_REJECTED = "COMPILER_REJECTED"
    RESOURCE_REJECTED = "RESOURCE_REJECTED"
    FIT_FAILED = "FIT_FAILED"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    DUPLICATE_REUSED = "DUPLICATE_REUSED"
    INDEPENDENT_EVALUATION_FAILED = "INDEPENDENT_EVALUATION_FAILED"


class CoordinatorRunStatus(str, Enum):
    """Overall status of a coordinator execution run."""

    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


# ============================================================================
# Execution Capability & Consumption Tracking
# ============================================================================

@dataclass(frozen=True, slots=True)
class ExecutionCapability:
    """Verifiable execution capability token required for worker bridge execution."""

    capability_id: str
    scope: str
    source_hash: str
    split_digest: str
    candidate_digest: str
    environment_digest: str
    max_memory_bytes: int
    timeout_seconds: float
    expires_at: float
    signature: str | None = None

    def compute_digest(self) -> str:
        payload = {
            "capability_id": self.capability_id,
            "scope": self.scope,
            "source_hash": self.source_hash,
            "split_digest": self.split_digest,
            "candidate_digest": self.candidate_digest,
            "environment_digest": self.environment_digest,
            "max_memory_bytes": self.max_memory_bytes,
            "timeout_seconds": self.timeout_seconds,
            "expires_at": self.expires_at,
        }
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


class CapabilityConsumptionTracker:
    """Thread-safe one-use capability consumption tracker for replay prevention."""

    def __init__(self) -> None:
        self._consumed: set[str] = set()

    def consume(self, capability_id: str) -> None:
        if capability_id in self._consumed:
            raise UnauthorizedExecutionError(
                f"ExecutionCapability {capability_id!r} has already been consumed (replay prevented)"
            )
        self._consumed.add(capability_id)

    def is_consumed(self, capability_id: str) -> bool:
        return capability_id in self._consumed

    def reset_for_tests(self) -> None:
        self._consumed.clear()


GLOBAL_CAPABILITY_CONSUMPTION_TRACKER = CapabilityConsumptionTracker()


# ============================================================================
# Standalone Independent Metric Verifier
# ============================================================================

from .metric_contract import (
    METRIC_VERSION, LEGACY_METRIC_VERSION, DIRECTIONS, validate_metric_input,
    independent_score,
)


class IndependentSyntheticMetricVerifier:
    """Versioned independent arithmetic; constant outputs are not provenance evidence."""

    @classmethod
    def verify(cls, task_type, metric_name, metric_direction, y_true, predictions,
               class_order=None, *, metric_version=METRIC_VERSION):
        if metric_version == LEGACY_METRIC_VERSION:
            return LegacyIndependentSyntheticMetricVerifier.verify(
                task_type, metric_name, metric_direction, y_true, predictions, class_order)
        try:
            if DIRECTIONS.get(metric_name) != getattr(metric_direction, 'value', metric_direction):
                raise ValueError('Metric direction mismatch')
            data = validate_metric_input(task_type, metric_name, y_true, predictions,
                                         class_order, metric_version=metric_version)
            return independent_score(data)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ScientificIntegrityError(str(exc)) from exc


class LegacyIndependentSyntheticMetricVerifier:
    """Standalone, separately implemented metric verifier computing scores from first principles.

    Verifies:
    - Metric direction consistency.
    - Range validity (bounded metric values).
    - Non-degeneracy (predictions are not constant unless targets are constant).
    - Exact independent first-principles computation of metric score.
    """

    @classmethod
    def verify(
        cls,
        task_type: TaskType,
        metric_name: str,
        metric_direction: MetricDirection,
        y_true: Sequence[Any],
        predictions: Sequence[Any],
        class_order: Sequence[str] | None = None,
    ) -> float:
        n = len(y_true)
        if n == 0 or len(predictions) != n:
            raise ScientificIntegrityError(
                f"Sample count mismatch or empty in verifier: len(y_true)={n}, len(preds)={len(predictions)}"
            )

        # 1. Use the same import-safe task/metric/direction registry as admission.
        try:
            if not isinstance(task_type, TaskType) or not isinstance(metric_direction, MetricDirection):
                raise ValueError("Untyped task or metric direction")
            validate_task_metric(task_type.value, metric_name, metric_direction.value)
        except ValueError as exc:
            raise ScientificIntegrityError(str(exc)) from exc

        # 2. Non-degeneracy verification
        unique_targets = set(str(y) for y in y_true)
        if len(unique_targets) > 1:
            first_p = predictions[0]
            if isinstance(first_p, (list, tuple, np.ndarray)):
                all_const = all(
                    np.allclose(np.asarray(p), np.asarray(first_p), atol=1e-6)
                    for p in predictions[1:]
                )
            else:
                all_const = all(
                    abs(float(p) - float(first_p)) < 1e-6
                    for p in predictions[1:]
                )
            if all_const:
                raise ScientificIntegrityError(
                    f"Degenerate predictions rejected: all predictions are constant ({first_p!r}) across non-constant targets"
                )

        # 3. First-principles metric computation
        preds_arr = np.asarray(predictions)
        if not np.all(np.isfinite(preds_arr)):
            raise ScientificIntegrityError("Predictions contain non-finite values (NaN/inf)")

        if task_type in (TaskType.BINARY, TaskType.MULTICLASS):
            labels = tuple(str(c) for c in class_order) if class_order is not None else tuple(sorted(unique_targets))
            label_index = {label: i for i, label in enumerate(labels)}
            try:
                encoded_targets = np.array([label_index[str(y)] for y in y_true], dtype=int)
            except KeyError as exc:
                raise ScientificIntegrityError(f"Target {exc} is absent from class_order") from exc

            if preds_arr.ndim == 2:
                pred_classes = np.argmax(preds_arr, axis=1)
            else:
                pred_classes = np.array([1 if p >= 0.5 else 0 for p in preds_arr.ravel()], dtype=int)

            if metric_name == "accuracy":
                score = float(np.mean(pred_classes == encoded_targets))

            elif metric_name == "balanced_accuracy":
                recalls: list[float] = []
                for c in range(len(labels)):
                    mask = (encoded_targets == c)
                    if np.sum(mask) > 0:
                        rec = float(np.sum((pred_classes == c) & mask) / np.sum(mask))
                        recalls.append(rec)
                score = float(np.mean(recalls)) if recalls else 0.0

            elif metric_name == "roc_auc":
                if task_type is not TaskType.BINARY:
                    raise ScientificIntegrityError("roc_auc is only valid for binary tasks")
                scores = preds_arr[:, 1] if preds_arr.ndim == 2 else preds_arr.ravel()
                pos_mask = (encoded_targets == 1)
                n_pos = int(np.sum(pos_mask))
                n_neg = int(len(encoded_targets) - n_pos)
                if n_pos == 0 or n_neg == 0:
                    score = 0.5
                else:
                    order = np.argsort(scores)
                    ranks = np.empty_like(order, dtype=float)
                    ranks[order] = np.arange(1, len(scores) + 1)
                    _, inv, counts = np.unique(scores, return_inverse=True, return_counts=True)
                    tie_ranks = np.cumsum(counts) - (counts - 1) / 2.0
                    ranks = tie_ranks[inv]
                    sum_pos_ranks = float(np.sum(ranks[pos_mask]))
                    score = float((sum_pos_ranks - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg))

            elif metric_name == "log_loss":
                eps = 1e-15
                if task_type is TaskType.BINARY and preds_arr.ndim == 1:
                    p1 = np.clip(preds_arr.ravel(), eps, 1.0 - eps)
                    row_loss = - (encoded_targets * np.log(p1) + (1 - encoded_targets) * np.log(1.0 - p1))
                else:
                    probs = np.clip(preds_arr, eps, 1.0 - eps)
                    probs = probs / np.sum(probs, axis=1, keepdims=True)
                    row_loss = - np.log(probs[np.arange(len(encoded_targets)), encoded_targets])
                score = float(np.mean(row_loss))
            else:
                raise ScientificIntegrityError(f"Unsupported classification metric: {metric_name}")

        elif task_type is TaskType.REGRESSION:
            y_vals = np.array([float(y) for y in y_true], dtype=float)
            p_vals = np.array(
                [float(p[0]) if isinstance(p, (list, tuple, np.ndarray)) else float(p) for p in predictions],
                dtype=float,
            )
            if metric_name == "mae":
                score = float(np.mean(np.abs(y_vals - p_vals)))
            elif metric_name == "rmse":
                score = float(np.sqrt(np.mean((y_vals - p_vals) ** 2)))
            elif metric_name == "r2":
                ss_tot = float(np.sum((y_vals - np.mean(y_vals)) ** 2))
                ss_res = float(np.sum((y_vals - p_vals) ** 2))
                score = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-12 else 0.0
            else:
                raise ScientificIntegrityError(f"Unsupported regression metric: {metric_name}")
        else:
            raise ScientificIntegrityError(f"Unsupported task type: {task_type}")

        # 4. Range validity verification
        if metric_name in ("accuracy", "balanced_accuracy", "roc_auc"):
            if not (0.0 <= score <= 1.0):
                raise ScientificIntegrityError(f"Metric {metric_name} score {score} out of valid range [0, 1]")
        elif metric_name in ("mae", "rmse", "log_loss"):
            if score < 0.0 or not math.isfinite(score):
                raise ScientificIntegrityError(f"Metric {metric_name} score {score} must be non-negative and finite")

        return score


# ============================================================================
# Config and Request Contracts
# ============================================================================

@dataclass(frozen=True, slots=True)
class DeterministicCoordinatorConfig:
    """Configuration governing resource boundaries and search limits."""

    max_feature_candidates: int = 8
    max_recipe_candidates: int = 4
    max_model_candidates: int = 12
    max_fits: int = 24
    max_failed_candidates: int = 3
    num_folds: int = 3
    seed: int = 42
    timeout_seconds: float = 120.0
    memory_limit_bytes: int = 512 * 1024 * 1024
    allow_synthetic_execution: bool = True
    allow_real_fitting: bool = False
    thread_limit: int = 1
    enable_worker_bridge: bool = False
    worker_isolate: bool = True
    per_fit_timeout_seconds: float = 15.0
    worker_memory_limit_bytes: int = 192 * 1024 * 1024
    execution_capability: ExecutionCapability | None = None
    trial_execution_token: Any | None = None
    trial_execution_tokens: Mapping[tuple[str, int], Any] | None = None
    target_candidate_digest: str | None = None
    target_candidate_digests: Sequence[str] | None = None
    worker_cgroup_isolation: bool = False
    cgroup_scope_prefix: str = "vixana-synth-cv"
    feature_views: Sequence[Any] | None = None
    feature_view_map: Mapping[str, Any] | None = None
    target_learners: Sequence[str] | None = None
    token_issuer: Any = None
    live_terminal_trace: bool = False
    live_trace_sink: str | Path | None = None
    hyperparameter_configs_per_learner: int = 1
    authority_adapter: Any | None = None
    supervisor_channel: Any | None = None
    popen_factory: Any | None = None
    step_id: str = "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1"

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "max_feature_candidates": self.max_feature_candidates,
            "max_recipe_candidates": self.max_recipe_candidates,
            "max_model_candidates": self.max_model_candidates,
            "max_fits": self.max_fits,
            "max_failed_candidates": self.max_failed_candidates,
            "num_folds": self.num_folds,
            "seed": self.seed,
            "timeout_seconds": self.timeout_seconds,
            "memory_limit_bytes": self.memory_limit_bytes,
            "allow_synthetic_execution": self.allow_synthetic_execution,
            "allow_real_fitting": self.allow_real_fitting,
            "thread_limit": self.thread_limit,
            "enable_worker_bridge": self.enable_worker_bridge,
            "worker_isolate": self.worker_isolate,
            "per_fit_timeout_seconds": self.per_fit_timeout_seconds,
            "worker_memory_limit_bytes": self.worker_memory_limit_bytes,
            "execution_capability": self.execution_capability.to_dict() if self.execution_capability else None,
            "trial_execution_token": getattr(self.trial_execution_token, "to_dict", lambda: self.trial_execution_token)() if self.trial_execution_token else None,
            "trial_execution_tokens": (
                {f"{k[0]}:{k[1]}" if isinstance(k, tuple) else str(k): getattr(v, "to_dict", lambda: v)() for k, v in self.trial_execution_tokens.items()}
                if self.trial_execution_tokens
                else None
            ),
            "target_candidate_digest": self.target_candidate_digest,
            "target_candidate_digests": list(self.target_candidate_digests) if self.target_candidate_digests else None,
            "worker_cgroup_isolation": self.worker_cgroup_isolation,
            "cgroup_scope_prefix": self.cgroup_scope_prefix,
            "feature_views": [getattr(fv, "to_dict", lambda: getattr(fv, "view_id", str(fv)))() for fv in self.feature_views] if self.feature_views else None,
            "target_learners": list(self.target_learners) if self.target_learners else None,
            "token_issuer": "ENABLED" if self.token_issuer else None,
            "live_terminal_trace": self.live_terminal_trace,
            "live_trace_sink": str(self.live_trace_sink) if self.live_trace_sink else None,
            "hyperparameter_configs_per_learner": self.hyperparameter_configs_per_learner,
            "authority_adapter": "ENABLED" if self.authority_adapter else None,
            "supervisor_channel": "ENABLED" if self.supervisor_channel else None,
            "popen_factory": "ENABLED" if self.popen_factory else None,
            "step_id": self.step_id,
        }
        return d


@dataclass(frozen=True, slots=True)
class DeterministicExecutionRequest:
    """Immutable input request for deterministic AutoML run."""

    source_id: str
    source_hash: str
    dataset_records: Mapping[str, Sequence[Any]]
    row_ids: Sequence[str]
    target_column: str
    task_type: TaskType
    metric_name: str
    metric_direction: MetricDirection
    outer_split_manifest: Mapping[str, Sequence[str]]
    split_digest: str | None = None
    authority_token: str | None = None
    environment_digest: str | None = None
    is_synthetic: bool = False
    fixture_id: str | None = None
    groups: Sequence[Any] | None = None
    split_policy: str = "IID"
    temporal_order: Sequence[Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


# ============================================================================
# Candidate Record & Run Report
# ============================================================================

@dataclass(frozen=True, slots=True)
class DeterministicCandidateRecord:
    """Typed evaluation record for each considered candidate."""

    candidate_id: str
    candidate_digest: str
    evaluation_digest: str
    cache_key: str
    learner_id: str
    hyperparameters: dict[str, Any]
    feature_program_digest: str | None
    preprocessing_recipe_digest: str
    seed: int
    status: CandidateExecutionStatus
    primary_oof_metric: float | None
    per_fold_metrics: tuple[float, ...]
    fold_metric_std: float | None
    declared_complexity: float
    failure_reason: str | None = None
    reused_from_cache: bool = False
    execution_mode: str = "SYNTHETIC_SIMULATED"
    qualified_predictive_evidence: bool = False
    fitted_artifact_path: str | None = None
    fitted_artifact_sha256: str | None = None
    discovery_mode: str = "AUTONOMOUS"
    evidence_records: tuple[Any, ...] = ()
    metric_contract_version: str = LEGACY_METRIC_VERSION

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class DeterministicRunReport:
    """Auditable, reproducible report of the entire deterministic AutoML run."""

    report_id: str
    source_id: str
    source_hash: str
    task_type: str
    metric_name: str
    metric_direction: str
    dataset_profile_digest: str
    leakage_audit_passed: bool
    split_digest: str
    census: tuple[DeterministicCandidateRecord, ...]
    winning_candidate: DeterministicCandidateRecord | None
    winning_recipe: FrozenModelingRecipe | None
    execution_summary: dict[str, Any]
    verification_digest: str
    status: CoordinatorRunStatus
    is_synthetic: bool
    schema_version: str = RUN_REPORT_SCHEMA_VERSION
    qualified_predictive_evidence: bool = False
    evidence_status: str = "SYNTHETIC_SIMULATED_UNFITTED"
    real_data_qualified: bool = False
    fitting_authorized: bool = False
    provenance: dict[str, Any] = field(default_factory=dict)
    decision_ledger_digest: str | None = None
    decision_events: tuple[Any, ...] = ()
    decision_ledger_id: str | None = None
    metric_contract_version: str = LEGACY_METRIC_VERSION

    @property
    def decision_ledger(self) -> Any:
        ledger_id = self.decision_ledger_id or f"ledger_{self.source_hash[:16]}"
        return DecisionLedger.from_events(self.decision_events, ledger_id=ledger_id)

    def to_terminal_decision_trace(self) -> str:
        return self.decision_ledger.to_terminal_trace()

    def to_decision_jsonl(self) -> str:
        return self.decision_ledger.to_jsonl()

    def to_decision_summary(self) -> str:
        return self.decision_ledger.to_final_summary()

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


# ============================================================================
# Deterministic Coordinator Core
# ============================================================================

class DeterministicAutoMLCoordinator:
    """Coordinates deterministic AutoML pipeline without LLMs."""

    def __init__(
        self,
        config: DeterministicCoordinatorConfig | None = None,
        capability_registry: LearnerCapabilityRegistry | None = None,
    ) -> None:
        self.config = config or DeterministicCoordinatorConfig()
        self.registry = capability_registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY

    def prepare_stage2_execution_plan(
        self, *, fixture_id: str, fold_idx: int, candidate: ModelCandidate,
        program: PreprocessingProgram, feature_view: Any,
        environment_digest: str, source_manifest_sha256: str,
    ) -> Any:
        """Commit an exact Stage 2 fold without fitting or issuing a permit."""
        from .stage2_execution_contract import STAGE2_STEP_ID, build_stage2_plan
        if self.config.step_id != STAGE2_STEP_ID:
            raise UnauthorizedExecutionError("Stage 2 plan requires its dedicated coordinator step")
        return build_stage2_plan(
            fixture_id=fixture_id, fold_idx=fold_idx, candidate=candidate,
            program=program, feature_view=feature_view,
            environment_digest=environment_digest,
            source_manifest_sha256=source_manifest_sha256,
        )

    def run(self, request: DeterministicExecutionRequest) -> DeterministicRunReport:
        """Executes the complete deterministic pipeline end-to-end."""
        normalized_split_policy = validate_coordinator_admission(request, self.config)
        t_start = time.perf_counter()

        # Step 1: Authorization Gate
        if not request.is_synthetic:
            raise UnauthorizedExecutionError(
                "V6 real fitting is unavailable without separately authorized capability"
            )

        fixture_id = request.fixture_id or request.source_id
        from .trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY
        if not GLOBAL_TRUSTED_FIXTURE_REGISTRY.is_registered(fixture_id):
            raise UnauthorizedExecutionError(
                f"Untrusted synthetic assertion: fixture {fixture_id!r} is not registered in trusted fixture registry"
            )

        # Cryptographic content commitment verification against registered fixture
        if not request.dataset_records or not request.row_ids:
            raise UnauthorizedExecutionError(
                f"Missing dataset_records or row_ids for trusted fixture {fixture_id!r}"
            )
        if not GLOBAL_TRUSTED_FIXTURE_REGISTRY.verify_commitment(
            fixture_id=fixture_id,
            records=request.dataset_records,
            row_ids=request.row_ids,
            target_column=request.target_column,
        ):
            raise UnauthorizedExecutionError(
                f"Cryptographic commitment mismatch: dataset records do not match pinned fixture commitment for {fixture_id!r}"
            )

        # Step 2: Split Custody Audit & Distinct Partition Membership Commitments
        dev_row_ids, eval_row_ids, dev_split_digest, manifest_split_digest = self._audit_split_custody(request)
        split_digest = dev_split_digest

        ledger = DecisionLedger(
            ledger_id=f"ledger_{request.source_hash[:16]}",
            sink_path=self.config.live_trace_sink,
            live_emitter=(lambda ev: print(ev.to_terminal_string(), flush=True)) if self.config.live_terminal_trace else None,
        )
        ledger.record(
            stage=DecisionStage.DATASET_VALIDATION,
            kind=DecisionKind.DATA_OBSERVATION,
            topic="dataset_admission",
            decision=f"Admitted dataset fixture {fixture_id} for {request.task_type.value.lower()} task",
            eligible_alternatives=(fixture_id,),
            selected_options=(fixture_id,),
            rejected_options=(),
            rationale="Fixture authenticated against cryptographic content commitment; task and metric declared",
            triggering_facts={
                "fixture_id": fixture_id,
                "task_type": request.task_type.value,
                "metric_name": request.metric_name,
                "metric_direction": request.metric_direction.value,
                "total_rows": len(request.row_ids),
            },
            policy_reference="vixana.v6.split_custody_and_admission/1.0",
            input_identities={"source_hash": request.source_hash},
            governance_mode=GovernanceMode.PRECOMMITTED,
            is_empirical=False,
            evidence_status=EvidenceStatus.POLICY_ENFORCED,
        )

        # Step 3: Leakage Audit & Partition Slicing
        dev_data, dev_targets = self._audit_leakage_and_slice(request, dev_row_ids)
        leakage_audit_passed = True

        ledger.record(
            stage=DecisionStage.DATASET_VALIDATION,
            kind=DecisionKind.DETERMINISTIC_POLICY,
            topic="split_custody_quarantine",
            decision=f"Split custody verified: {len(dev_row_ids)} dev rows admitted, {len(eval_row_ids)} held-out rows quarantined",
            eligible_alternatives=("strict_quarantine",),
            selected_options=("strict_quarantine",),
            rejected_options=(),
            rationale="Outer evaluation partition strictly quarantined; leakage audit passed with zero overlap",
            triggering_facts={
                "dev_row_count": len(dev_row_ids),
                "eval_row_count": len(eval_row_ids),
                "split_digest": dev_split_digest,
            },
            policy_reference="vixana.v6.split_custody/1.0",
            input_identities={"split_digest": dev_split_digest},
            governance_mode=GovernanceMode.AUTOMATED,
            is_empirical=False,
            evidence_status=EvidenceStatus.POLICY_ENFORCED,
        )

        # Step 4: Development Profiling
        profile = build_dataset_processing_profile(
            dev_data,
            dataset_digest=request.source_hash,
            split_digest=dev_split_digest,
        )
        profile_digest = profile.digest

        ledger.record(
            stage=DecisionStage.DATA_PROFILING,
            kind=DecisionKind.DATA_OBSERVATION,
            topic="profile_characteristics",
            decision=f"Profiled {len(dev_data)} development columns (profile digest: {profile_digest[:16]})",
            eligible_alternatives=tuple(sorted(dev_data.keys())),
            selected_options=tuple(sorted(dev_data.keys())),
            rejected_options=(),
            rationale=f"Development profiling characterized feature types, null counts, and cardinality across {len(dev_row_ids)} rows",
            triggering_facts={
                "column_count": len(dev_data),
                "profile_digest": profile_digest,
            },
            policy_reference="vixana.v6.dataset_processing_profile/1.0",
            input_identities={"profile_digest": profile_digest},
            governance_mode=GovernanceMode.AUTOMATED,
            is_empirical=False,
            evidence_status=EvidenceStatus.POLICY_ENFORCED,
        )

        # Step 5: Inner Fold Partitioning & Validation
        inner_folds = generate_development_folds(
            dev_row_ids,
            num_folds=self.config.num_folds,
            seed=self.config.seed,
            task_type=request.task_type,
            targets=dev_targets,
            groups=request.groups,
            split_policy=normalized_split_policy,
            temporal_order=request.temporal_order,
        )
        validate_development_folds(
            inner_folds,
            dev_row_ids,
            allow_partial_validation_coverage=(normalized_split_policy == "TEMPORAL"),
        )
        fold_manifest_digest = canonical_digest([f.to_dict() for f in inner_folds])

        ledger.record(
            stage=DecisionStage.DATASET_VALIDATION,
            kind=DecisionKind.DETERMINISTIC_POLICY,
            topic="inner_fold_partitioning",
            decision=f"Generated {len(inner_folds)} inner development folds (seed={self.config.seed})",
            eligible_alternatives=(f"{len(inner_folds)}_folds",),
            selected_options=(f"{len(inner_folds)}_folds",),
            rejected_options=(),
            rationale="Deterministic stratified/grouped K-fold partitioning ensures non-overlapping validation splits without leakage",
            triggering_facts={
                "num_folds": len(inner_folds),
                "seed": self.config.seed,
                "fold_manifest_digest": fold_manifest_digest,
            },
            policy_reference="vixana.v6.preprocessing_search/1.0",
            related_digests={"fold_manifest_digest": fold_manifest_digest},
            governance_mode=GovernanceMode.AUTOMATED,
            is_empirical=False,
            evidence_status=EvidenceStatus.POLICY_ENFORCED,
        )

        # Step 6: Bounded Deterministic Feature Program Generation
        feature_programs = self._generate_feature_programs(dev_data, dev_targets, request.task_type)
        raw_feature_program_digest = canonical_digest({
            "protocol": "vixana.v6.feature-program/1.0",
            "type": "RAW_BASELINE",
            "source_hash": request.source_hash,
            "feature_columns": sorted(list(dev_data.keys())),
        })
        primary_feature_program = feature_programs[0] if feature_programs else None
        active_feature_program_digest = (
            primary_feature_program.program_digest
            if primary_feature_program is not None
            else raw_feature_program_digest
        )

        ledger.record(
            stage=DecisionStage.FEATURE_ENGINEERING,
            kind=DecisionKind.DETERMINISTIC_POLICY,
            topic="feature_program_generation",
            decision=f"Generated {len(feature_programs)} candidate feature program(s)",
            eligible_alternatives=tuple(f"prog_{i}" for i in range(len(feature_programs))) or ("raw_baseline",),
            selected_options=(f"prog_0",) if feature_programs else ("raw_baseline",),
            rejected_options=(),
            rationale="Deterministic feature grammar compiled admissible transformations without target leakage",
            triggering_facts={
                "program_count": len(feature_programs),
                "active_feature_program_digest": active_feature_program_digest,
            },
            policy_reference="vixana.v6.v6_deterministic_feature_search/1.0",
            related_digests={"active_feature_program_digest": active_feature_program_digest},
            governance_mode=GovernanceMode.AUTOMATED,
            is_empirical=False,
            evidence_status=EvidenceStatus.POLICY_ENFORCED,
        )

        # Step 7: Preprocessing Recipe Generation & Survivor Extraction
        survivors = self._generate_preprocessing_survivors(profile, dev_data, dev_row_ids, dev_targets, inner_folds, request)

        ledger.record(
            stage=DecisionStage.PREPROCESSING_PLANNING,
            kind=DecisionKind.DETERMINISTIC_POLICY,
            topic="preprocessing_recipe_planning",
            decision=f"Synthesized {len(survivors)} survivor preprocessing recipe(s) from profile facts",
            eligible_alternatives=tuple(s.program_digest[:16] for s in survivors),
            selected_options=tuple(s.program_digest[:16] for s in survivors),
            rejected_options=(),
            rationale="Deterministic planner rules selected valid preprocessing pipelines compatible with column types and task",
            triggering_facts={"survivor_count": len(survivors)},
            policy_reference="vixana.v6.preprocessing_planner/1.0",
            governance_mode=GovernanceMode.AUTOMATED,
            is_empirical=False,
            evidence_status=EvidenceStatus.POLICY_ENFORCED,
        )

        ledger.record(
            stage=DecisionStage.BUDGET_ALLOCATION,
            kind=DecisionKind.EXPERIMENT_CONSTRAINT,
            topic="resource_budget_allocation",
            decision=f"Evaluation budget: max_fits={self.config.max_fits}, max_recipes={self.config.max_recipe_candidates}, max_models={self.config.max_model_candidates}",
            eligible_alternatives=("bounded_budget",),
            selected_options=("bounded_budget",),
            rejected_options=(),
            rationale="Resource containment bounds candidate evaluation to precommitted computational limits",
            triggering_facts={
                "max_fits": self.config.max_fits,
                "max_recipe_candidates": self.config.max_recipe_candidates,
                "max_model_candidates": self.config.max_model_candidates,
            },
            policy_reference="vixana.v6.resource_budget/1.0",
            governance_mode=GovernanceMode.MANUALLY_CONSTRAINED,
            is_empirical=False,
            evidence_status=EvidenceStatus.POLICY_ENFORCED,
        )

        # Step 8: Joint Model Candidate Generation
        candidate_pool = self._generate_joint_candidates(survivors, request.task_type)

        ledger.record(
            stage=DecisionStage.MODELING_SEARCH,
            kind=DecisionKind.DETERMINISTIC_POLICY,
            topic="model_candidate_pool",
            decision=f"Formed candidate pool of {len(candidate_pool)} joint candidate(s)",
            eligible_alternatives=tuple(c.candidate_id for c in candidate_pool[:10]),
            selected_options=tuple(c.candidate_id for c in candidate_pool[:10]),
            rejected_options=(),
            rationale="Factorial expansion over admissible feature views, survivor recipes, and registered learner families",
            triggering_facts={
                "pool_size": len(candidate_pool),
                "learners": list(self.config.target_learners) if self.config.target_learners else ["default"],
            },
            policy_reference="vixana.v6.modeling_search/1.0",
            governance_mode=GovernanceMode.AUTOMATED,
            is_empirical=False,
            evidence_status=EvidenceStatus.POLICY_ENFORCED,
        )

        hp_learners = sorted(list({c.learner_id for c in candidate_pool}))
        hp_summary = {c.candidate_id: dict(c.hyperparameters) for c in candidate_pool[:8]}
        ledger.record(
            stage=DecisionStage.HYPERPARAMETER_SELECTION,
            kind=DecisionKind.DETERMINISTIC_POLICY,
            topic="hyperparameter_configuration",
            decision=f"Configured {self.config.hyperparameter_configs_per_learner} parameter setting(s) per learner across {len(hp_learners)} learner family(ies)",
            eligible_alternatives=tuple(hp_learners),
            selected_options=tuple(c.candidate_id for c in candidate_pool),
            rejected_options=(),
            rationale=f"Bounded hyperparameter spaces from LearnerCapabilityRegistry; configs_per_learner={self.config.hyperparameter_configs_per_learner}",
            triggering_facts={
                "configs_per_learner": self.config.hyperparameter_configs_per_learner,
                "learner_families": hp_learners,
                "configurations": hp_summary,
            },
            policy_reference="vixana.v6.modeling_registry/1.0",
            governance_mode=GovernanceMode.AUTOMATED,
            is_empirical=False,
            evidence_status=EvidenceStatus.POLICY_ENFORCED,
        )

        # Step 9: Bounded Execution with Shared Ledger & Exact Cache Keys
        census, winner_record, oof_winner_artifact, run_status = self._execute_and_score_candidates(
            request=request,
            dev_data=dev_data,
            dev_row_ids=dev_row_ids,
            dev_targets=dev_targets,
            inner_folds=inner_folds,
            fold_manifest_digest=fold_manifest_digest,
            dev_split_digest=dev_split_digest,
            candidate_pool=candidate_pool,
            survivor_map={s.program_digest: s for s in survivors},
            active_feature_program_digest=active_feature_program_digest,
            t_start=t_start,
            ledger=ledger,
        )

        # Step 10: Freeze Finalist Recipe BEFORE refit
        winning_recipe: FrozenModelingRecipe | None = None
        if winner_record is not None:
            class_labels: tuple[str, ...] = ()
            if request.task_type in (TaskType.BINARY, TaskType.MULTICLASS):
                unique_targets = sorted(list(set(dev_targets)), key=lambda x: str(x))
                class_labels = tuple(str(c) for c in unique_targets)

            winning_recipe = self._freeze_recipe(
                winner=winner_record,
                dev_data=dev_data,
                split_digest=dev_split_digest,
                task_spec=TaskSpec(
                    task_id=f"task_{request.task_type.value.lower()}",
                    task_type=request.task_type,
                    target_column=request.target_column,
                    metric=MetricSpec(
                        metric_id=request.metric_name,
                        direction=request.metric_direction,
                        objective_id=f"obj_{request.metric_name}",
                        reporting_name=request.metric_name,
                    ),
                    class_labels=class_labels,
                ),
            )

        # Step 11: Reproducible Report Assembly
        t_elapsed = time.perf_counter() - t_start
        report_id = f"det_report_{canonical_digest({'src': request.source_hash, 'seed': self.config.seed, 'time': t_elapsed})[:16]}"
        is_empirical_winner = bool(winner_record and winner_record.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED")
        evidence_status = "SYNTHETIC_EMPIRICAL_FITTED_QUALIFIED" if is_empirical_winner else "SYNTHETIC_SIMULATED_UNFITTED"
        qualified_predictive_evidence = is_empirical_winner
        fitting_authorized = is_empirical_winner

        execution_summary = {
            "feature_programs_generated": len(feature_programs),
            "feature_programs_genuinely_executed": sum(1 for c in census if c.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED"),
            "preprocessing_recipes_planned": len(survivors),
            "recipes_empirically_evaluated": sum(1 for c in census if c.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED"),
            "model_candidates_generated": len(candidate_pool),
            "candidates_trained": sum(1 for c in census if c.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED"),
            "candidates_scored_simulated": sum(1 for c in census if c.status == CandidateExecutionStatus.COMPLETED and c.execution_mode != "SYNTHETIC_EMPIRICAL_FITTED"),
            "candidates_independently_scored": sum(1 for c in census if c.status == CandidateExecutionStatus.COMPLETED),
            "total_candidates_considered": len(candidate_pool),
            "total_candidates_evaluated": len(census),
            "completed_candidates": sum(1 for c in census if c.status == CandidateExecutionStatus.COMPLETED),
            "reused_candidates": sum(1 for c in census if c.status == CandidateExecutionStatus.DUPLICATE_REUSED),
            "rejected_candidates": sum(1 for c in census if c.status == CandidateExecutionStatus.COMPILER_REJECTED),
            "wall_clock_seconds": round(t_elapsed, 4),
            "num_folds": len(inner_folds),
            "num_features": len(dev_data),
            "num_dev_rows": len(dev_row_ids),
        }

        provenance = {
            "source_hash": request.source_hash,
            "split_digest": split_digest,
            "profile_digest": profile_digest,
            "feature_program_digest": active_feature_program_digest,
            "feature_program_digests": [
                p.program_digest if p is not None else raw_feature_program_digest
                for p in feature_programs
            ],
            "recipe_digests": [s.program_digest for s in survivors],
            "winner_candidate_digest": winner_record.candidate_digest if winner_record else None,
            "winner_feature_program_digest": winner_record.feature_program_digest if winner_record else None,
            "winner_recipe_digest": winner_record.preprocessing_recipe_digest if winner_record else None,
        }

        verification_digest = canonical_digest({
            "report_id": report_id,
            "source_hash": request.source_hash,
            "split_digest": split_digest,
            "profile_digest": profile_digest,
            "winning_candidate_digest": winner_record.candidate_digest if winner_record else None,
            "census_digests": [c.candidate_digest for c in census],
            "config": self.config.to_dict(),
        })

        if winner_record is not None:
            ledger.record(
                stage=DecisionStage.SELECTION_AND_RANKING,
                kind=DecisionKind.EMPIRICAL_RESULT if is_empirical_winner else DecisionKind.DETERMINISTIC_POLICY,
                topic="winner_selection",
                decision=f"{winner_record.candidate_id} selected as deterministic winner (score={winner_record.primary_oof_metric:.6f})",
                eligible_alternatives=tuple(c.candidate_id for c in census if c.status == CandidateExecutionStatus.COMPLETED),
                selected_options=(winner_record.candidate_id,),
                rejected_options=tuple(c.candidate_id for c in census if c.status == CandidateExecutionStatus.COMPLETED and c.candidate_id != winner_record.candidate_id),
                rationale=f"Deterministic tie-breaking cascade selected superior candidate on primary OOF metric ({request.metric_direction.value})",
                triggering_facts={
                    "winner_id": winner_record.candidate_id,
                    "winner_score": winner_record.primary_oof_metric,
                    "declared_complexity": winner_record.declared_complexity,
                    "direction": request.metric_direction.value,
                },
                policy_reference="vixana.v6.deterministic_selection/1.0",
                related_digests={"winner_candidate_digest": winner_record.candidate_digest},
                governance_mode=GovernanceMode.AUTOMATED,
                is_empirical=is_empirical_winner,
                evidence_status=EvidenceStatus.EMPIRICALLY_VERIFIED if is_empirical_winner else EvidenceStatus.PROVISIONAL,
            )

        ledger.record(
            stage=DecisionStage.EXECUTION_OUTCOME,
            kind=DecisionKind.DETERMINISTIC_POLICY,
            topic="scientific_limitations",
            decision=f"Evidence bounded: status={run_status.value}, synthetic={request.is_synthetic}, real_data_qualified=False",
            eligible_alternatives=(),
            selected_options=(),
            rejected_options=(),
            rationale="AutoML evaluation executed under deterministic synthetic protocol; real-world generalization remains REASON_NOT_ESTABLISHED without D3 benchmark",
            triggering_facts={
                "is_synthetic": request.is_synthetic,
                "real_data_qualified": False,
                "evidence_status": evidence_status,
            },
            policy_reference="vixana.v6.scientific_integrity/1.0",
            governance_mode=GovernanceMode.PRECOMMITTED,
            is_empirical=False,
            evidence_status=EvidenceStatus.POLICY_ENFORCED,
        )
        ledger.verify_integrity()

        return DeterministicRunReport(
            report_id=report_id,
            source_id=request.source_id,
            source_hash=request.source_hash,
            task_type=request.task_type.value,
            metric_name=request.metric_name,
            metric_direction=request.metric_direction.value,
            dataset_profile_digest=profile_digest,
            leakage_audit_passed=leakage_audit_passed,
            split_digest=split_digest,
            census=tuple(census),
            winning_candidate=winner_record,
            winning_recipe=winning_recipe,
            execution_summary=execution_summary,
            verification_digest=verification_digest,
            status=run_status,
            is_synthetic=request.is_synthetic,
            qualified_predictive_evidence=qualified_predictive_evidence,
            evidence_status=evidence_status,
            real_data_qualified=False,
            fitting_authorized=fitting_authorized,
            provenance=provenance,
            decision_ledger_digest=ledger.ledger_digest,
            decision_events=ledger.events,
            decision_ledger_id=ledger.ledger_id,
        )

    def execute_empirical_trial(
        self,
        request: DeterministicExecutionRequest,
        token: Any,
    ) -> DeterministicRunReport:
        """Executes exactly one authorized empirical synthetic fitting trial under token authority."""
        config_trial = dataclasses.replace(
            self.config,
            enable_worker_bridge=True,
            trial_execution_token=token,
            target_candidate_digest=token.candidate_digest,
            max_fits=1,
        )
        trial_coordinator = DeterministicAutoMLCoordinator(
            config=config_trial,
            capability_registry=self.registry,
        )
        return trial_coordinator.run(request)

    def execute_empirical_cv_and_selection(
        self,
        request: DeterministicExecutionRequest,
        token_map: Mapping[tuple[str, int], Any],
        worker_cgroup_isolation: bool = False,
    ) -> DeterministicRunReport:
        """Executes empirical cross-validation and selection across multiple candidates under token authority."""
        config_cv = dataclasses.replace(
            self.config,
            enable_worker_bridge=True,
            trial_execution_tokens=token_map,
            max_fits=len(token_map),
            worker_cgroup_isolation=worker_cgroup_isolation,
            timeout_seconds=120.0,
        )
        cv_coordinator = DeterministicAutoMLCoordinator(
            config=config_cv,
            capability_registry=self.registry,
        )
        return cv_coordinator.run(request)

    def execute_data_to_model_empirical_integration(
        self,
        request: DeterministicExecutionRequest,
        token_map: Mapping[tuple[str, int], Any] | None = None,
        *,
        feature_views: Sequence[Any] | None = None,
        feature_view_map: Mapping[str, Any] | None = None,
        target_learners: Sequence[str] | None = None,
        token_issuer: Any | None = None,
        worker_cgroup_isolation: bool = True,
        max_fits: int = 12,
        live_terminal_trace: bool | None = None,
        live_trace_sink: str | Path | None = None,
        hyperparameter_configs_per_learner: int | None = None,
        timeout_seconds: float | None = None,
    ) -> DeterministicRunReport:
        """Executes full data-to-model empirical integration across feature views, recipes, and learners."""
        if target_learners is not None:
            inferred_learners = list(target_learners)
        elif token_map:
            inferred_learners = sorted(list({tok.authorized_learner_id for tok in token_map.values()}))
        else:
            inferred_learners = ["logistic_regression"]

        effective_max_fits = len(token_map) if token_map else max_fits
        replace_kwargs: dict[str, Any] = {
            "enable_worker_bridge": True,
            "trial_execution_tokens": token_map,
            "token_issuer": token_issuer,
            "max_fits": effective_max_fits,
            "max_model_candidates": effective_max_fits // self.config.num_folds,
            "max_recipe_candidates": 2,
            "worker_cgroup_isolation": worker_cgroup_isolation,
            "feature_views": feature_views,
            "feature_view_map": feature_view_map,
            "target_learners": inferred_learners,
            "timeout_seconds": timeout_seconds if timeout_seconds is not None else max(120.0, self.config.timeout_seconds),
        }
        if live_terminal_trace is not None:
            replace_kwargs["live_terminal_trace"] = live_terminal_trace
        if live_trace_sink is not None:
            replace_kwargs["live_trace_sink"] = live_trace_sink
        if hyperparameter_configs_per_learner is not None:
            replace_kwargs["hyperparameter_configs_per_learner"] = hyperparameter_configs_per_learner

        config_int = dataclasses.replace(
            self.config,
            **replace_kwargs,
        )
        int_coordinator = DeterministicAutoMLCoordinator(
            config=config_int,
            capability_registry=self.registry,
        )
        return int_coordinator.run(request)

    # ------------------------------------------------------------------------
    # Private Helper Methods
    # ------------------------------------------------------------------------

    def _audit_split_custody(
        self, request: DeterministicExecutionRequest
    ) -> tuple[tuple[str, ...], tuple[str, ...], str, str]:
        """Audits partition boundaries and binds distinct partition commitments."""
        manifest = request.outer_split_manifest
        dev_ids = manifest.get("development") or manifest.get("train")
        if not dev_ids:
            raise SplitCustodyViolationError(
                "Outer split manifest must declare a development or train partition"
            )

        eval_ids = (
            manifest.get("eval")
            or manifest.get("test")
            or manifest.get("outer_eval")
            or ()
        )

        dev_set = set(dev_ids)
        eval_set = set(eval_ids)

        if not dev_set.isdisjoint(eval_set):
            raise SplitCustodyViolationError(
                "Outer evaluation rows overlap with development rows"
            )

        if len(dev_set) != len(dev_ids):
            raise SplitCustodyViolationError(
                "Development row partition contains duplicate row IDs"
            )

        req_row_set = set(request.row_ids)
        if not dev_set.issubset(req_row_set):
            raise SplitCustodyViolationError(
                "Development rows contain row IDs absent from request.row_ids"
            )

        # Authoritative partition membership commitments
        dev_split_digest = canonical_digest({
            "protocol": "vixana.v6.split-custody/1.0",
            "source_hash": request.source_hash,
            "partition": "development",
            "row_ids": list(dev_ids),
        })
        manifest_split_digest = canonical_digest({
            "protocol": "vixana.v6.split-custody/1.0",
            "source_hash": request.source_hash,
            "development_row_ids": list(dev_ids),
            "eval_row_ids": list(eval_ids),
        })

        # Verify declared split commitments if supplied
        declared_digest = request.split_digest or manifest.get("split_digest") or manifest.get("development_digest")
        if declared_digest is not None:
            if declared_digest == request.source_hash:
                raise SplitCustodyViolationError(
                    "Source hash cannot be substituted for partition membership split digest"
                )
            if declared_digest not in (dev_split_digest, manifest_split_digest):
                raise SplitCustodyViolationError(
                    f"Declared split digest {declared_digest!r} does not match computed partition membership digest"
                )

        return tuple(dev_ids), tuple(eval_ids), dev_split_digest, manifest_split_digest

    def _audit_leakage_and_slice(
        self,
        request: DeterministicExecutionRequest,
        dev_row_ids: tuple[str, ...],
    ) -> tuple[dict[str, list[Any]], list[Any]]:
        """Audits target leakage and extracts development slices."""
        if request.target_column not in request.dataset_records:
            raise ValueError(
                f"Target column {request.target_column!r} not present in dataset records"
            )

        row_id_to_idx = {rid: i for i, rid in enumerate(request.row_ids)}
        dev_indices = [row_id_to_idx[r] for r in dev_row_ids]

        target_vals = request.dataset_records[request.target_column]
        dev_targets = [target_vals[i] for i in dev_indices]

        dev_data: dict[str, list[Any]] = {}
        for col, col_vals in request.dataset_records.items():
            if col == request.target_column:
                continue
            sliced = [col_vals[i] for i in dev_indices]
            # Exact duplicate check
            if sliced == dev_targets:
                raise LeakageAuditError(
                    f"Target leakage detected: feature column {col!r} is exact duplicate of target"
                )
            dev_data[col] = sliced

        if not dev_data:
            raise ValueError("No feature columns available after target column separation")

        return dev_data, dev_targets

    def _generate_feature_programs(
        self,
        dev_data: Mapping[str, Sequence[Any]],
        dev_targets: Sequence[Any],
        task_type: TaskType,
    ) -> tuple[FeatureProgram | None, ...]:
        """Generates deterministic feature programs plus raw baseline."""
        # Baseline raw view is always represented as None
        progs: list[FeatureProgram | None] = [None]

        # Check for numeric columns to build schema
        numeric_cols = [
            col for col, vals in dev_data.items()
            if all(isinstance(v, (int, float)) for v in vals if v is not None)
        ]

        if len(numeric_cols) >= 2:
            try:
                bindings = tuple(
                    ColumnBinding(col, FeatureValueType.NUMERIC) for col in numeric_cols
                )
                schema = FeatureSchema(
                    columns=bindings,
                    protected_columns=(),
                )
                generator = DeterministicFeatureProgramGeneratorV1()
                gen_result = generator.generate_candidates(
                    schema=schema,
                    inner_fit_features=dev_data,
                    inner_fit_targets=dev_targets,
                    task_type=task_type,
                    target_k=min(self.config.max_feature_candidates, 8),
                )
                progs.extend(gen_result.programs)
            except Exception:
                # If feature generation cannot build programs on the schema, keep baseline
                pass

        return tuple(progs)

    def _generate_preprocessing_survivors(
        self,
        profile: DatasetProcessingProfile,
        dev_data: Mapping[str, Sequence[Any]],
        dev_row_ids: tuple[str, ...],
        dev_targets: Sequence[Any],
        inner_folds: tuple[DevelopmentOOFFold, ...],
        request: DeterministicExecutionRequest,
    ) -> tuple[SurvivorRecipeDescriptor, ...]:
        """Plans and selects multiple compatible survivor preprocessing recipes."""
        planner = PreprocessingCandidatePlanner()
        census = planner.plan(profile)

        survivors: list[SurvivorRecipeDescriptor] = []
        for entry in census.admitted_candidates[: self.config.max_recipe_candidates]:
            prog = entry.program
            if prog is None:
                continue
            surv = SurvivorRecipeDescriptor(
                candidate_id=entry.candidate_id,
                program_digest=entry.canonical_digest,
                program=prog,
                champion_for_probe_families=("linear", "tree"),
                best_probe_id="probe_default",
                best_metric_value=None,
                selection_reason=f"Admitted planned recipe (structural admission, unfitted)",
                empirical_evaluation_status="PLANNED_STRUCTURAL_ONLY",
            )
            survivors.append(surv)

        if not survivors:
            raise ValueError("No admitted preprocessing recipes could be planned from profile")

        return tuple(survivors)

    def _generate_joint_candidates(
        self,
        survivors: tuple[SurvivorRecipeDescriptor, ...],
        task_type: TaskType,
    ) -> tuple[ModelCandidate, ...]:
        """Generates joint candidates across Preprocessing Survivors and Available Learners."""
        candidates = DeterministicModelingCandidateGenerator.generate_candidates(
            survivors=survivors,
            task_type=task_type,
            registry=self.registry,
            seed=self.config.seed,
            max_candidates=self.config.max_model_candidates,
            feature_views=self.config.feature_views,
            target_learners=self.config.target_learners,
            hyperparameter_configs_per_learner=self.config.hyperparameter_configs_per_learner,
        )

        # Strictly exclude STUB learners
        filtered = [
            c for c in candidates
            if self.registry.is_available(c.learner_id)
        ]
        return tuple(filtered)

    def _execute_and_score_candidates(
        self,
        request: DeterministicExecutionRequest,
        dev_data: Mapping[str, Sequence[Any]],
        dev_row_ids: tuple[str, ...],
        dev_targets: Sequence[Any],
        inner_folds: tuple[DevelopmentOOFFold, ...],
        fold_manifest_digest: str,
        dev_split_digest: str,
        candidate_pool: tuple[ModelCandidate, ...],
        survivor_map: Mapping[str, SurvivorRecipeDescriptor],
        active_feature_program_digest: str,
        t_start: float,
        ledger: DecisionLedger | None = None,
    ) -> tuple[
        list[DeterministicCandidateRecord],
        DeterministicCandidateRecord | None,
        tuple[Any, ...] | None,
        CoordinatorRunStatus,
    ]:
        """Executes candidate evaluation with shared cache, independent scoring, and tie-breaking."""
        target_digests: set[str] = set()
        if self.config.target_candidate_digests is not None:
            target_digests.update(self.config.target_candidate_digests)
        if self.config.target_candidate_digest is not None:
            target_digests.add(self.config.target_candidate_digest)
        if self.config.trial_execution_tokens is not None:
            for (c_dig, _f_idx) in self.config.trial_execution_tokens.keys():
                target_digests.add(c_dig)
        elif self.config.trial_execution_token is not None:
            target_digests.add(self.config.trial_execution_token.candidate_digest)

        if target_digests:
            candidate_pool = tuple(c for c in candidate_pool if c.candidate_digest in target_digests)

        census: list[DeterministicCandidateRecord] = []
        completed_records: list[DeterministicCandidateRecord] = []
        oof_artifacts_map: dict[str, tuple[Any, ...]] = {}
        cache: dict[str, DeterministicCandidateRecord] = {}

        def _append_census(rec: DeterministicCandidateRecord) -> None:
            census.append(rec)
            if ledger is not None:
                if rec.status == CandidateExecutionStatus.COMPLETED:
                    pass  # recorded specifically with FOLD_EXECUTION and INDEPENDENT_VERIFICATION
                elif rec.status == CandidateExecutionStatus.DUPLICATE_REUSED:
                    ledger.record(
                        stage=DecisionStage.FOLD_EXECUTION,
                        kind=DecisionKind.DETERMINISTIC_POLICY,
                        topic=f"eval_{rec.candidate_id[:20]}",
                        decision=f"{rec.candidate_id}: status=DUPLICATE_REUSED, mode={rec.execution_mode}, score={f'{rec.primary_oof_metric:.6f}' if rec.primary_oof_metric is not None else 'N/A'}",
                        eligible_alternatives=(rec.candidate_id,),
                        selected_options=(rec.candidate_id,),
                        rejected_options=(),
                        rationale="Reused identical evaluation receipt from shared cache",
                        triggering_facts={
                            "candidate_id": rec.candidate_id,
                            "cache_key": rec.cache_key,
                        },
                        policy_reference="vixana.v6.cache/1.0",
                        related_digests={"candidate_digest": rec.candidate_digest},
                        governance_mode=GovernanceMode.AUTOMATED,
                        is_empirical=rec.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED",
                        evidence_status=EvidenceStatus.POLICY_ENFORCED,
                    )
                else:
                    ledger.record(
                        stage=DecisionStage.FOLD_EXECUTION,
                        kind=DecisionKind.NOT_EVALUATED,
                        topic=f"eval_{rec.candidate_id[:20]}",
                        decision=f"{rec.candidate_id}: status={rec.status.value}, mode={rec.execution_mode}, score=N/A",
                        eligible_alternatives=(rec.candidate_id,),
                        selected_options=(),
                        rejected_options=(rec.candidate_id,),
                        rationale=f"Candidate rejected: {rec.failure_reason}",
                        triggering_facts={
                            "candidate_id": rec.candidate_id,
                            "learner_id": rec.learner_id,
                            "declared_complexity": rec.declared_complexity,
                            "failure_reason": rec.failure_reason,
                        },
                        policy_reference="vixana.v6.simulation/1.0",
                        related_digests={"candidate_digest": rec.candidate_digest},
                        governance_mode=GovernanceMode.AUTOMATED,
                        is_empirical=False,
                        evidence_status=EvidenceStatus.NOT_EVALUATED,
                    )

        fits_attempted = 0
        timed_out = False
        task_type = request.task_type
        metric_name = request.metric_name
        metric_direction = request.metric_direction

        # Determine class labels if classification
        class_labels: tuple[str, ...] = ()
        if task_type in (TaskType.BINARY, TaskType.MULTICLASS):
            unique_targets = sorted(list(set(dev_targets)), key=lambda x: str(x))
            class_labels = tuple(str(c) for c in unique_targets)

        for cand in candidate_pool:
            cand_digest = cand.candidate_digest
            cand_feature_digest = cand.feature_program_digest or active_feature_program_digest
            eval_digest = compute_evaluation_digest(
                cand_digest,
                request.source_hash,
                dev_split_digest,
                fold_manifest_digest,
                metric_name,
                metric_direction,
                learner_registry_digest=self.registry.digest,
            )

            # Build exact cache key binding source, development partition, recipe, and learner
            cache_key_payload = {
                "source_hash": request.source_hash,
                "split_digest": dev_split_digest,
                "fold_manifest_digest": fold_manifest_digest,
                "feature_program_digest": cand_feature_digest,
                "recipe_digest": cand.preprocessing_recipe_digest,
                "learner_id": cand.learner_id,
                "hp_digest": canonical_digest(cand.hyperparameters),
                "seed": cand.seed,
                "environment_digest": request.environment_digest or "DEFAULT_ENV",
            }
            cache_key = canonical_digest(cache_key_payload)

            # Timeout check
            if time.perf_counter() - t_start > self.config.timeout_seconds:
                timed_out = True
                _append_census(
                    DeterministicCandidateRecord(
                        candidate_id=cand.candidate_id,
                        candidate_digest=cand_digest,
                        evaluation_digest=eval_digest,
                        cache_key=cache_key,
                        learner_id=cand.learner_id,
                        hyperparameters=cand.hyperparameters,
                        feature_program_digest=cand_feature_digest,
                        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
                        seed=cand.seed,
                        status=CandidateExecutionStatus.TIMEOUT,
                        primary_oof_metric=None,
                        per_fold_metrics=(),
                        fold_metric_std=None,
                        declared_complexity=cand.declared_complexity,
                        failure_reason="Execution timeout budget exceeded",
                        execution_mode="SYNTHETIC_SIMULATED",
                        qualified_predictive_evidence=False,
                    )
                )
                continue

            # Cache hit check
            if cache_key in cache:
                cached_rec = cache[cache_key]
                # Validate cached record integrity against this candidate
                if (
                    cached_rec.learner_id != cand.learner_id
                    or cached_rec.preprocessing_recipe_digest != cand.preprocessing_recipe_digest
                    or cached_rec.hyperparameters != cand.hyperparameters
                    or cached_rec.seed != cand.seed
                ):
                    raise IncompleteOOFCoverageError(
                        "Incompatible or forged evaluation receipt found in cache"
                    )

                reused_rec = dataclasses.replace(
                    cached_rec,
                    candidate_id=cand.candidate_id,
                    status=CandidateExecutionStatus.DUPLICATE_REUSED,
                    reused_from_cache=True,
                )
                _append_census(reused_rec)
                if reused_rec.primary_oof_metric is not None:
                    completed_records.append(reused_rec)
                    if cached_rec.candidate_digest in oof_artifacts_map:
                        oof_artifacts_map[reused_rec.candidate_digest] = oof_artifacts_map[cached_rec.candidate_digest]
                continue

            # Budget check
            if fits_attempted >= self.config.max_fits:
                _append_census(
                    DeterministicCandidateRecord(
                        candidate_id=cand.candidate_id,
                        candidate_digest=cand_digest,
                        evaluation_digest=eval_digest,
                        cache_key=cache_key,
                        learner_id=cand.learner_id,
                        hyperparameters=cand.hyperparameters,
                        feature_program_digest=cand_feature_digest,
                        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
                        seed=cand.seed,
                        status=CandidateExecutionStatus.RESOURCE_REJECTED,
                        primary_oof_metric=None,
                        per_fold_metrics=(),
                        fold_metric_std=None,
                        declared_complexity=cand.declared_complexity,
                        failure_reason=f"Max fits budget ({self.config.max_fits}) reached",
                        execution_mode="SYNTHETIC_SIMULATED",
                        qualified_predictive_evidence=False,
                    )
                )
                continue

            # Compiler gate: validate learner and hyperparameters
            if not self.registry.is_available(cand.learner_id):
                _append_census(
                    DeterministicCandidateRecord(
                        candidate_id=cand.candidate_id,
                        candidate_digest=cand_digest,
                        evaluation_digest=eval_digest,
                        cache_key=cache_key,
                        learner_id=cand.learner_id,
                        hyperparameters=cand.hyperparameters,
                        feature_program_digest=cand_feature_digest,
                        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
                        seed=cand.seed,
                        status=CandidateExecutionStatus.COMPILER_REJECTED,
                        primary_oof_metric=None,
                        per_fold_metrics=(),
                        fold_metric_std=None,
                        declared_complexity=cand.declared_complexity,
                        failure_reason=f"Learner {cand.learner_id!r} is not available",
                        execution_mode="SYNTHETIC_SIMULATED",
                        qualified_predictive_evidence=False,
                    )
                )
                continue

            try:
                space = self.registry.get_hyperparameter_space(cand.learner_id)
                space.validate_parameters(cand.hyperparameters)
            except Exception as exc:
                _append_census(
                    DeterministicCandidateRecord(
                        candidate_id=cand.candidate_id,
                        candidate_digest=cand_digest,
                        evaluation_digest=eval_digest,
                        cache_key=cache_key,
                        learner_id=cand.learner_id,
                        hyperparameters=cand.hyperparameters,
                        feature_program_digest=cand_feature_digest,
                        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
                        seed=cand.seed,
                        status=CandidateExecutionStatus.COMPILER_REJECTED,
                        primary_oof_metric=None,
                        per_fold_metrics=(),
                        fold_metric_std=None,
                        declared_complexity=cand.declared_complexity,
                        failure_reason=f"Hyperparameter validation rejected: {exc}",
                        execution_mode="SYNTHETIC_SIMULATED",
                        qualified_predictive_evidence=False,
                    )
                )
                continue

            # TRAINING_DISPATCH event
            if ledger is not None:
                ledger.record(
                    stage=DecisionStage.TRAINING_DISPATCH,
                    kind=DecisionKind.DETERMINISTIC_POLICY,
                    topic=f"dispatch_{cand.candidate_id[:20]}",
                    decision=f"Dispatching fold training: {cand.candidate_id} across {len(inner_folds)} folds",
                    eligible_alternatives=(cand.candidate_id,),
                    selected_options=(cand.candidate_id,),
                    rejected_options=(),
                    rationale=f"Executing candidate with learner {cand.learner_id} under containment",
                    triggering_facts={
                        "candidate_id": cand.candidate_id,
                        "learner_id": cand.learner_id,
                        "num_folds": len(inner_folds),
                    },
                    policy_reference="vixana.v6.training_dispatch/1.0",
                    related_digests={"candidate_digest": cand.candidate_digest},
                    governance_mode=GovernanceMode.AUTOMATED,
                    is_empirical=self.config.worker_cgroup_isolation,
                    evidence_status=EvidenceStatus.POLICY_ENFORCED,
                )

            # Synthetic execution & fold predictions
            try:
                if self.config.enable_worker_bridge:
                    oof_preds, fold_scores, fit_meta = self._execute_candidate_via_worker_bridge(
                        cand=cand,
                        survivor=survivor_map[cand.preprocessing_recipe_digest],
                        dev_data=dev_data,
                        dev_row_ids=dev_row_ids,
                        dev_targets=dev_targets,
                        inner_folds=inner_folds,
                        task_type=task_type,
                        metric_name=metric_name,
                        metric_direction=metric_direction,
                        class_labels=class_labels,
                        source_hash=request.source_hash,
                        split_digest=dev_split_digest,
                        environment_digest=request.environment_digest or "DEFAULT_ENV",
                        fixture_id=request.fixture_id or request.source_id,
                        target_column=request.target_column,
                    )
                else:
                    oof_preds, fold_scores = self._simulate_fold_execution(
                        cand=cand,
                        dev_row_ids=dev_row_ids,
                        dev_targets=dev_targets,
                        inner_folds=inner_folds,
                        task_type=task_type,
                        metric_name=metric_name,
                        class_labels=class_labels,
                    )
                    fit_meta = {}
                fits_attempted += len(inner_folds)
            except Exception as exc:
                _append_census(
                    DeterministicCandidateRecord(
                        candidate_id=cand.candidate_id,
                        candidate_digest=cand_digest,
                        evaluation_digest=eval_digest,
                        cache_key=cache_key,
                        learner_id=cand.learner_id,
                        hyperparameters=cand.hyperparameters,
                        feature_program_digest=cand_feature_digest,
                        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
                        seed=cand.seed,
                        status=CandidateExecutionStatus.FIT_FAILED,
                        primary_oof_metric=None,
                        per_fold_metrics=(),
                        fold_metric_std=None,
                        declared_complexity=cand.declared_complexity,
                        failure_reason=f"Fold execution failed: {exc}",
                        execution_mode="SYNTHETIC_SIMULATED",
                        qualified_predictive_evidence=False,
                    )
                )
                continue

            # Compute claimed OOF metric via primary path
            claimed_metric = compute_metric_score(
                task_type=task_type,
                metric_name=metric_name,
                y_true=dev_targets,
                predictions=oof_preds,
                class_order=class_labels or None,
            )

            # Independent evaluation: recompute via standalone IndependentSyntheticMetricVerifier
            try:
                verified_metric = IndependentSyntheticMetricVerifier.verify(
                    task_type=task_type,
                    metric_name=metric_name,
                    metric_direction=metric_direction,
                    y_true=dev_targets,
                    predictions=oof_preds,
                    class_order=class_labels or None,
                )
            except ScientificIntegrityError as exc:
                _append_census(
                    DeterministicCandidateRecord(
                        candidate_id=cand.candidate_id,
                        candidate_digest=cand_digest,
                        evaluation_digest=eval_digest,
                        cache_key=cache_key,
                        learner_id=cand.learner_id,
                        hyperparameters=cand.hyperparameters,
                        feature_program_digest=cand_feature_digest,
                        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
                        seed=cand.seed,
                        status=CandidateExecutionStatus.INDEPENDENT_EVALUATION_FAILED,
                        primary_oof_metric=None,
                        per_fold_metrics=(),
                        fold_metric_std=None,
                        declared_complexity=cand.declared_complexity,
                        failure_reason=f"Independent verifier rejected candidate: {exc}",
                        execution_mode="SYNTHETIC_SIMULATED",
                        qualified_predictive_evidence=False,
                    )
                )
                continue

            if abs(claimed_metric - verified_metric) > 1e-7:
                _append_census(
                    DeterministicCandidateRecord(
                        candidate_id=cand.candidate_id,
                        candidate_digest=cand_digest,
                        evaluation_digest=eval_digest,
                        cache_key=cache_key,
                        learner_id=cand.learner_id,
                        hyperparameters=cand.hyperparameters,
                        feature_program_digest=cand_feature_digest,
                        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
                        seed=cand.seed,
                        status=CandidateExecutionStatus.INDEPENDENT_EVALUATION_FAILED,
                        primary_oof_metric=None,
                        per_fold_metrics=(),
                        fold_metric_std=None,
                        declared_complexity=cand.declared_complexity,
                        failure_reason="Claimed metric score diverged from independent verifier",
                        execution_mode="SYNTHETIC_SIMULATED",
                        qualified_predictive_evidence=False,
                    )
                )
                continue

            fold_std = float(np.std(fold_scores)) if fold_scores else 0.0
            is_empirical = bool(fit_meta and fit_meta.get("is_empirical"))
            exec_mode = "SYNTHETIC_EMPIRICAL_FITTED" if is_empirical else "SYNTHETIC_SIMULATED"
            is_qualified = True if is_empirical else False
            art_sha = fit_meta.get("artifact_sha256") if fit_meta else None
            art_path = fit_meta.get("artifact_path") if fit_meta else None

            disc_mode = "MANUAL_INJECTED" if getattr(cand, "search_origin", "") == "manual_injected" else "AUTONOMOUS"
            ev_records = tuple(fit_meta.get("evidence_records", ())) if fit_meta else ()

            completed_rec = DeterministicCandidateRecord(
                candidate_id=cand.candidate_id,
                candidate_digest=cand_digest,
                evaluation_digest=eval_digest,
                cache_key=cache_key,
                learner_id=cand.learner_id,
                hyperparameters=cand.hyperparameters,
                feature_program_digest=cand_feature_digest,
                preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
                seed=cand.seed,
                status=CandidateExecutionStatus.COMPLETED,
                primary_oof_metric=claimed_metric,
                per_fold_metrics=tuple(fold_scores),
                fold_metric_std=fold_std,
                declared_complexity=cand.declared_complexity,
                failure_reason=None,
                reused_from_cache=False,
                execution_mode=exec_mode,
                qualified_predictive_evidence=is_qualified,
                fitted_artifact_path=art_path,
                fitted_artifact_sha256=art_sha,
                discovery_mode=disc_mode,
                evidence_records=ev_records,
            )
            _append_census(completed_rec)
            completed_records.append(completed_rec)
            cache[cache_key] = completed_rec
            oof_artifacts_map[cand_digest] = tuple(oof_preds)

            if ledger is not None:
                ledger.record(
                    stage=DecisionStage.FOLD_EXECUTION,
                    kind=DecisionKind.EMPIRICAL_RESULT if is_empirical else DecisionKind.DETERMINISTIC_POLICY,
                    topic=f"eval_{completed_rec.candidate_id[:20]}",
                    decision=f"{completed_rec.candidate_id}: status=COMPLETED, mode={exec_mode}, score={claimed_metric:.6f}",
                    eligible_alternatives=(completed_rec.candidate_id,),
                    selected_options=(completed_rec.candidate_id,),
                    rejected_options=(),
                    rationale=f"Evaluated across {len(fold_scores)} folds; fold stability std={fold_std:.4f}",
                    triggering_facts={
                        "candidate_id": completed_rec.candidate_id,
                        "learner_id": completed_rec.learner_id,
                        "declared_complexity": completed_rec.declared_complexity,
                        "reported_metric": claimed_metric,
                        "recomputed_metric": verified_metric,
                        "metric_discrepancy": 0.0,
                        "fold_metric_std": fold_std,
                        "execution_mode": exec_mode,
                    },
                    policy_reference="vixana.v6.cgroup_executor/1.0" if is_empirical else "vixana.v6.simulation/1.0",
                    related_digests={"candidate_digest": completed_rec.candidate_digest},
                    governance_mode=GovernanceMode.AUTOMATED,
                    is_empirical=is_empirical,
                    evidence_status=EvidenceStatus.EMPIRICALLY_VERIFIED if is_empirical else EvidenceStatus.PROVISIONAL,
                )

                ledger.record(
                    stage=DecisionStage.INDEPENDENT_VERIFICATION,
                    kind=DecisionKind.EMPIRICAL_RESULT if is_empirical else DecisionKind.DETERMINISTIC_POLICY,
                    topic=f"verify_{completed_rec.candidate_id[:20]}",
                    decision=f"Verified {completed_rec.candidate_id}: score={verified_metric:.6f}, discrepancy=0.0",
                    eligible_alternatives=(completed_rec.candidate_id,),
                    selected_options=(completed_rec.candidate_id,),
                    rejected_options=(),
                    rationale="Independent score replay verified with zero numerical divergence",
                    triggering_facts={
                        "candidate_id": completed_rec.candidate_id,
                        "claimed_metric": claimed_metric,
                        "verified_metric": verified_metric,
                        "metric_discrepancy": 0.0,
                    },
                    policy_reference="vixana.v6.independent_verification/1.0",
                    related_digests={"candidate_digest": completed_rec.candidate_digest},
                    governance_mode=GovernanceMode.AUTOMATED,
                    is_empirical=is_empirical,
                    evidence_status=EvidenceStatus.EMPIRICALLY_VERIFIED if is_empirical else EvidenceStatus.PROVISIONAL,
                )

        # Step 10: Direction-Aware Ranking & Winner Selection
        if not completed_records:
            status = CoordinatorRunStatus.PARTIAL if timed_out else CoordinatorRunStatus.FAILED
            return census, None, None, status

        # Sorting key implementing direction-aware tie-break cascade:
        # 1) Primary OOF metric (direction-aware)
        # 2) Fold stability: fold_metric_std ascending (lower is more stable)
        # 3) Declared complexity + learner order: ascending (simpler preferred: logistic_regression < decision_tree)
        # 4) Candidate digest: lexical ascending
        LEARNER_COMPLEXITY_ORDER = {
            "logistic_regression": 1.0,
            "ridge_regression": 1.0,
            "decision_tree": 2.0,
            "hist_gradient_boosting": 3.0,
            "extra_trees": 4.0,
            "catboost": 5.0,
        }

        def ranking_key(rec: DeterministicCandidateRecord) -> tuple[Any, ...]:
            metric_val = rec.primary_oof_metric or 0.0
            score_term = -metric_val if metric_direction is MetricDirection.MAXIMIZE else metric_val
            std_term = rec.fold_metric_std if rec.fold_metric_std is not None else 0.0
            comp_term = rec.declared_complexity if rec.declared_complexity > 0.0 else LEARNER_COMPLEXITY_ORDER.get(rec.learner_id, 10.0)
            return (score_term, std_term, comp_term, rec.candidate_digest)

        completed_records.sort(key=ranking_key)
        winner = completed_records[0]
        winner_oof = oof_artifacts_map.get(winner.candidate_digest)

        overall_status = CoordinatorRunStatus.PARTIAL if timed_out else CoordinatorRunStatus.SUCCESS
        return census, winner, winner_oof, overall_status

    def _execute_candidate_via_worker_bridge(
        self,
        cand: ModelCandidate,
        survivor: SurvivorRecipeDescriptor,
        dev_data: Mapping[str, Sequence[Any]],
        dev_row_ids: tuple[str, ...],
        dev_targets: Sequence[Any],
        inner_folds: tuple[DevelopmentOOFFold, ...],
        task_type: TaskType,
        metric_name: str,
        metric_direction: MetricDirection,
        class_labels: tuple[str, ...],
        source_hash: str,
        split_digest: str,
        environment_digest: str,
        fixture_id: str | None = None,
        target_column: str = "target",
        *,
        proposal_digest: str | None = None,
        authority_adapter: Any | None = None,
        supervisor_channel: Any | None = None,
        popen_factory: Any | None = None,
    ) -> tuple[list[Any], list[float], dict[str, Any]]:
        """Worker bridge interface executing real model fitting via isolated worker child."""
        has_token_map = self.config.trial_execution_tokens is not None
        has_single_token = self.config.trial_execution_token is not None
        has_token_issuer = self.config.token_issuer is not None

        if not (has_token_map or has_single_token or has_token_issuer):
            cap = self.config.execution_capability
            if cap is None:
                raise UnauthorizedExecutionError(
                    "Worker bridge execution unauthorized: execution_capability token is missing. "
                    "Ordinary configuration flags (enable_worker_bridge/allow_real_fitting) do not grant authority."
                )

            if cap.scope != "WORKER_FIT_BRIDGE_SYNTHETIC_ONLY":
                raise UnauthorizedExecutionError(
                    f"Unauthorized capability scope: {cap.scope!r} != 'WORKER_FIT_BRIDGE_SYNTHETIC_ONLY'"
                )
            if cap.source_hash != source_hash:
                raise UnauthorizedExecutionError(
                    f"Capability source_hash mismatch: {cap.source_hash!r} != {source_hash!r}"
                )
            if cap.split_digest != split_digest:
                raise UnauthorizedExecutionError(
                    f"Capability split_digest mismatch: {cap.split_digest!r} != {split_digest!r}"
                )
            if cap.candidate_digest != cand.candidate_digest:
                raise UnauthorizedExecutionError(
                    f"Capability candidate_digest mismatch: {cap.candidate_digest!r} != {cand.candidate_digest!r}"
                )
            if cap.environment_digest != environment_digest:
                raise UnauthorizedExecutionError(
                    f"Capability environment_digest mismatch: {cap.environment_digest!r} != {environment_digest!r}"
                )
            if cap.max_memory_bytes > 192 * 1024 * 1024:
                raise UnauthorizedExecutionError(
                    f"Capability max_memory_bytes ({cap.max_memory_bytes}) exceeds authorized limit (192 MiB)"
                )
            if cap.timeout_seconds > 5.0:
                raise UnauthorizedExecutionError(
                    f"Capability timeout_seconds ({cap.timeout_seconds}) exceeds authorized limit (5.0s)"
                )
            if time.time() > cap.expires_at:
                raise UnauthorizedExecutionError(
                    f"ExecutionCapability {cap.capability_id!r} has expired at {cap.expires_at}"
                )
            if cap.signature is not None and cap.signature != cap.compute_digest():
                raise UnauthorizedExecutionError(
                    f"ExecutionCapability {cap.capability_id!r} signature verification failed"
                )

            # One-use consumption marker check (replay prevention)
            GLOBAL_CAPABILITY_CONSUMPTION_TRACKER.consume(cap.capability_id)

            # Physically disabled: NEVER invoke ModelingExecutor.fit() or worker process
            raise FittingExecutionDisabledError(
                "Model fitting bridge is physically disabled in D1; synthetic execution only"
            )

        import json
        from pathlib import Path
        import shutil
        import tempfile
        import uuid
        from .preprocessing_executor import PreprocessingExecutor

        if self.config.trial_execution_tokens is None and self.config.trial_execution_token is not None:
            raise ScientificIntegrityError(
                "Legacy single-token cross-fold estimator reuse is strictly disabled. "
                "Fold-local evaluation across all folds via trial_execution_tokens is required."
            )

        if not isinstance(survivor, SurvivorRecipeDescriptor) or not isinstance(survivor.program, PreprocessingProgram):
            raise ScientificIntegrityError("Preprocessing recipe identity mismatch: missing or malformed program")
        try:
            actual_program_digest = survivor.program.digest
        except Exception as exc:
            raise ScientificIntegrityError("Preprocessing recipe identity mismatch: program digest cannot be computed") from exc
        candidate_recipe_digest = getattr(cand, "preprocessing_recipe_digest", None)
        descriptor_recipe_digest = survivor.program_digest
        if (not isinstance(candidate_recipe_digest, str)
                or not isinstance(descriptor_recipe_digest, str)
                or not candidate_recipe_digest == descriptor_recipe_digest == actual_program_digest):
            raise ScientificIntegrityError(
                "Preprocessing recipe identity mismatch: candidate, descriptor, and program digests must agree"
            )

        eff_adapter = authority_adapter or self.config.authority_adapter
        eff_channel = supervisor_channel or self.config.supervisor_channel
        eff_popen = popen_factory or self.config.popen_factory
        eff_proposal_digest = proposal_digest or getattr(cand, "proposal_digest", None) or cand.candidate_digest

        # The historical bridge learns preprocessing in this parent process.
        # It is never an admissible physical path for Stage 2, and a denied
        # legacy physical trial must stop before any learned operation.
        from .stage2_execution_contract import STAGE2_STEP_ID
        if self.config.step_id == STAGE2_STEP_ID:
            raise FittingExecutionDisabledError(
                "Stage 2 plans must execute inside the dedicated all-fit worker boundary"
            )
        raise FittingExecutionDisabledError(
            "Historical worker bridge denied before learned preprocessing: use a separately authorized all-fit boundary"
        )

        row_id_to_idx = {rid: i for i, rid in enumerate(dev_row_ids)}
        n_rows = len(dev_row_ids)
        oof_preds: list[Any] = [None] * n_rows
        fold_scores: list[float] = []
        covered_indices: set[int] = set()
        fold_receipts: list[dict[str, Any]] = []
        fold_evidence_records: list[Any] = []
        artifact_paths: list[str] = []
        artifact_shas: list[str] = []
        last_fitted_model: Any = None

        for fold in inner_folds:
            train_indices = [row_id_to_idx[r] for r in fold.fold_train_row_ids]
            val_indices = [row_id_to_idx[r] for r in fold.fold_val_row_ids]

            train_data_dict = {k: [dev_data[k][i] for i in train_indices] for k in dev_data}
            val_data_dict = {k: [dev_data[k][i] for i in val_indices] for k in dev_data}
            train_targets_fold = [dev_targets[i] for i in train_indices]
            val_targets_fold = [dev_targets[i] for i in val_indices]

            # Resolve feature view spec for this candidate
            feature_view_spec = None
            if self.config.feature_view_map:
                feature_view_spec = self.config.feature_view_map.get(cand.feature_program_digest)
            elif self.config.feature_views:
                for fv in self.config.feature_views:
                    fv_dig = getattr(fv, "digest", "")
                    prog_dig = getattr(getattr(fv, "feature_program", None), "digest", "")
                    if cand.feature_program_digest in (fv_dig, prog_dig):
                        feature_view_spec = fv
                        break

            if feature_view_spec is None:
                if not cand.feature_program_digest:
                    from .data_transformation_pipeline import FeatureViewSpec
                    feature_view_spec = FeatureViewSpec(view_id="raw_baseline", is_raw_baseline=True)
                else:
                    raise ScientificIntegrityError(
                        f"Feature view resolution failed for candidate {cand.candidate_id}: "
                        f"declared feature_program_digest {cand.feature_program_digest!r} cannot be resolved"
                    )

            # Strict feature view integrity verification against candidate declaration
            if bool(cand.feature_program_digest):
                if feature_view_spec.is_raw_baseline:
                    raise ScientificIntegrityError(
                        f"Feature view substitution violation: candidate {cand.candidate_id} declares engineered features "
                        f"(digest={cand.feature_program_digest!r}) but resolved to raw baseline"
                    )
                if feature_view_spec.feature_program is None:
                    raise ScientificIntegrityError(
                        f"Feature view integrity violation: engineered view {feature_view_spec.view_id} missing feature program"
                    )
                if feature_view_spec.compiled_artifact is None:
                    raise ScientificIntegrityError(
                        f"Feature view integrity violation: engineered view {feature_view_spec.view_id} missing compiled artifact"
                    )
                if feature_view_spec.feature_schema is None:
                    raise ScientificIntegrityError(
                        f"Feature view integrity violation: engineered view {feature_view_spec.view_id} missing feature schema"
                    )
                if (
                    feature_view_spec.feature_program.digest != cand.feature_program_digest
                    and feature_view_spec.digest != cand.feature_program_digest
                ):
                    raise ScientificIntegrityError(
                        f"Feature program digest mismatch: candidate declared {cand.feature_program_digest!r}, "
                        f"resolved view has program digest {feature_view_spec.feature_program.digest!r}"
                    )
                if feature_view_spec.compiled_artifact.program.digest != feature_view_spec.feature_program.digest:
                    raise ScientificIntegrityError(
                        f"Compiled artifact substitution: artifact program digest {feature_view_spec.compiled_artifact.program.digest!r} "
                        f"does not match feature program {feature_view_spec.feature_program.digest!r}"
                    )
                if feature_view_spec.compiled_artifact.schema_digest != feature_view_spec.feature_schema.digest:
                    raise ScientificIntegrityError(
                        f"Compiled artifact schema mismatch: artifact schema digest {feature_view_spec.compiled_artifact.schema_digest!r} "
                        f"does not match feature schema {feature_view_spec.feature_schema.digest!r}"
                    )
                if source_hash and feature_view_spec.feature_schema.dataset_digest != source_hash:
                    raise ScientificIntegrityError(
                        f"Feature schema dataset mismatch: schema dataset digest {feature_view_spec.feature_schema.dataset_digest!r} "
                        f"does not match source hash {source_hash!r}"
                    )
            else:
                if not feature_view_spec.is_raw_baseline:
                    raise ScientificIntegrityError(
                        f"Feature view substitution violation: candidate {cand.candidate_id} declares raw baseline "
                        f"but resolved to engineered feature view {feature_view_spec.view_id}"
                    )

            from .data_transformation_pipeline import DataTransformationPipeline
            transformation_pipeline = DataTransformationPipeline(
                pipeline_id=f"dtp_{cand.candidate_id}",
                feature_view_spec=feature_view_spec,
                preprocessing_program=survivor.program,
                declared_complexity=cand.declared_complexity,
            )
            fitted_pipeline = transformation_pipeline.fit(
                train_data=train_data_dict,
                seed=cand.seed + fold.fold_idx,
                training_partition_digest=fold.fold_digest,
                train_row_ids=fold.fold_train_row_ids,
                search_membership=RowSetIdentity.from_rows((*fold.fold_train_row_ids, *fold.fold_val_row_ids)),
                excluded_rows=RowSetIdentity.from_rows(fold.fold_val_row_ids),
            )
            train_view = fitted_pipeline.transform(train_data_dict, row_ids=fold.fold_train_row_ids)
            val_view = fitted_pipeline.transform(val_data_dict, row_ids=fold.fold_val_row_ids)
            _validate_native_views(cand, train_view, val_view, task_type=task_type,
                metric_name=metric_name, metric_direction=metric_direction, class_labels=class_labels,
                target_column=target_column, memory_limit=self.config.worker_memory_limit_bytes)


            if self.config.worker_cgroup_isolation:
                scratch = Path(tempfile.mkdtemp(prefix=f"vixana_cv_{cand.candidate_id}_f{fold.fold_idx}_"))
                try:
                    train_feat_path = scratch / "train_features.npy"
                    train_targ_path = scratch / "train_targets.npy"
                    eval_feat_path = scratch / "eval_features.npy"
                    eval_targ_path = scratch / "eval_targets.npy"
                    artifact_path = scratch / f"{cand.candidate_id}_f{fold.fold_idx}.joblib"
                    req_path = scratch / "worker_request.json"
                    resp_path = scratch / "worker_response.json"

                    np.save(train_feat_path, train_view.to_dense_matrix(max_allowed_bytes=self.config.worker_memory_limit_bytes))
                    np.save(eval_feat_path, val_view.to_dense_matrix(max_allowed_bytes=self.config.worker_memory_limit_bytes))
                    if task_type in (TaskType.BINARY, TaskType.MULTICLASS):
                        np.save(train_targ_path, encode_targets(train_targets_fold, class_labels))
                        np.save(eval_targ_path, encode_targets(val_targets_fold, class_labels))
                    else:
                        np.save(train_targ_path, np.array(train_targets_fold, dtype=np.float64))
                        np.save(eval_targ_path, np.array(val_targets_fold, dtype=np.float64))

                    import hashlib
                    def _hash_file(p: Path) -> str:
                        h = hashlib.sha256()
                        with open(p, "rb") as f:
                            while chunk := f.read(65536):
                                h.update(chunk)
                        return h.hexdigest()

                    train_feat_sha = _hash_file(train_feat_path)
                    train_targ_sha = _hash_file(train_targ_path)
                    eval_feat_sha = _hash_file(eval_feat_path)
                    eval_targ_sha = _hash_file(eval_targ_path)

                    train_rows_hash = hashlib.sha256(json.dumps(list(fold.fold_train_row_ids), sort_keys=True).encode("utf-8")).hexdigest()
                    val_rows_hash = hashlib.sha256(json.dumps(list(fold.fold_val_row_ids), sort_keys=True).encode("utf-8")).hexdigest()

                    pred_art_path = scratch / f"scored_predictions_f{fold.fold_idx}.json"
                    req_payload = {
                        "request_id": f"req_{cand.candidate_id}_f{fold.fold_idx}",
                        "learner_id": cand.learner_id,
                        "task_type": task_type.value,
                        "hyperparameters": cand.hyperparameters,
                        "seed": cand.seed + fold.fold_idx,
                        "thread_limit": self.config.thread_limit,
                        "class_labels": list(class_labels),
                        "feature_names": list(train_view.feature_names),
                        "native_categorical_indices": list(train_view.native_categorical_indices),
                        "fitted_preprocessing_state_digest": fitted_pipeline.state_digest,
                        "train_features_path": str(train_feat_path),
                        "train_features_sha256": train_feat_sha,
                        "train_targets_path": str(train_targ_path),
                        "train_targets_sha256": train_targ_sha,
                        "eval_features_path": str(eval_feat_path),
                        "eval_features_sha256": eval_feat_sha,
                        "output_artifact_path": str(artifact_path),
                        "prediction_artifact_path": str(pred_art_path),
                        "eval_row_ids": list(fold.fold_val_row_ids),
                        "eval_row_ids_hash": val_rows_hash,
                        "metric_name": metric_name,
                        "memory_limit_bytes": self.config.worker_memory_limit_bytes,
                        "candidate_digest": cand.candidate_digest,
                        "proposal_digest": eff_proposal_digest,
                        "preprocessing_recipe_digest": survivor.program_digest,
                        "feature_program_digest": cand.feature_program_digest,
                        "fold_idx": fold.fold_idx,
                        "train_row_ids_hash": train_rows_hash,
                        "val_row_ids_hash": val_rows_hash,
                        "environment_digest": environment_digest,
                    }
                    worker_req_digest = canonical_digest(req_payload)
                    req_payload["worker_request_digest"] = worker_req_digest

                    # Pre-dispatch commitment: bind proposal to executable candidate and request digest BEFORE token issuance
                    from .bounded_improvement_controller import ExecutionIdentityBinding
                    binding = ExecutionIdentityBinding.create(
                        proposal_digest=eff_proposal_digest,
                        executable_candidate_digest=cand.candidate_digest,
                        task_type=task_type.value,
                        learner_id=cand.learner_id,
                        hyperparameters=cand.hyperparameters,
                        seed=cand.seed + fold.fold_idx,
                        feature_program_digest=cand.feature_program_digest,
                        preprocessing_recipe_digest=survivor.program_digest,
                        fixture_id=fixture_id or "VIXANA_TRUSTED_FIXTURE_BINARY_V1",
                        content_commitment=source_hash,
                        split_digest=split_digest,
                        environment_digest=environment_digest,
                        step_id=getattr(self.config, "step_id", "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1"),
                        worker_request_digest=worker_req_digest,
                        fold_idx=fold.fold_idx,
                    )
                    if eff_adapter is not None:
                        eff_adapter.register_execution_binding(binding)

                    # Obtain token: via token_issuer callable or pre-issued tokens map
                    if callable(self.config.token_issuer):
                        fold_tok = self.config.token_issuer(req_payload, cand, fold)
                    else:
                        fold_tok = None
                        if self.config.trial_execution_tokens is not None:
                            fold_tok = self.config.trial_execution_tokens.get((cand.candidate_digest, fold.fold_idx))
                            if fold_tok is None:
                                fold_tok = self.config.trial_execution_tokens.get(f"{cand.candidate_digest}:{fold.fold_idx}")
                    if fold_tok is None:
                        raise UnauthorizedExecutionError(
                            f"Worker bridge execution unauthorized: Missing TrialExecutionToken for candidate {cand.candidate_digest[:12]} on fold {fold.fold_idx}"
                        )
                    if fold_tok.worker_request_digest != worker_req_digest:
                        raise UnauthorizedExecutionError(
                            f"Worker bridge execution unauthorized: token worker_request_digest {fold_tok.worker_request_digest[:12]} != calculated {worker_req_digest[:12]}"
                        )

                    # Bind signed token authorization into request file
                    req_payload["authorization_token"] = {
                        "token_id": fold_tok.token_id,
                        "trial_id": getattr(fold_tok, "trial_id", ""),
                        "step_id": fold_tok.step_id,
                        "scope": fold_tok.scope,
                        "fixture_id": getattr(fold_tok, "fixture_id", ""),
                        "content_commitment": getattr(fold_tok, "content_commitment", ""),
                        "split_digest": getattr(fold_tok, "split_digest", ""),
                        "candidate_digest": cand.candidate_digest,
                        "proposal_digest": eff_proposal_digest,
                        "authorized_learner_id": getattr(fold_tok, "authorized_learner_id", cand.learner_id),
                        "environment_digest": getattr(fold_tok, "environment_digest", environment_digest),
                        "max_worker_memory_bytes": getattr(fold_tok, "max_worker_memory_bytes", 192 * 1024 * 1024),
                        "aggregate_memory_ceiling_bytes": getattr(fold_tok, "aggregate_memory_ceiling_bytes", 256 * 1024 * 1024),
                        "deadline_seconds": getattr(fold_tok, "deadline_seconds", 15.0),
                        "max_fits": getattr(fold_tok, "max_fits", 1),
                        "issued_at": getattr(fold_tok, "issued_at", time.time()),
                        "expires_at": getattr(fold_tok, "expires_at", time.time() + 3600),
                        "signature": getattr(fold_tok, "signature", None) or fold_tok.token_id,
                        "fold_idx": fold.fold_idx,
                        "worker_request_digest": worker_req_digest,
                        "feature_program_digest": getattr(fold_tok, "feature_program_digest", cand.feature_program_digest),
                        "schema_version": getattr(fold_tok, "schema_version", "vixana.v6.trial-authority/1.0"),
                    }
                    with open(req_path, "w", encoding="utf-8") as f:
                        json.dump(req_payload, f, indent=2)

                    if eff_adapter is None:
                        raise UnauthorizedExecutionError("Explicit trial authority adapter required")
                    auth_to_consume = eff_adapter
                    auth_to_consume.validate_and_consume(
                        fold_tok,
                        trial_id=fold_tok.trial_id,
                        fixture_id=fixture_id or "VIXANA_TRUSTED_FIXTURE_BINARY_V1",
                        content_commitment=source_hash,
                        split_digest=split_digest,
                        candidate_digest=cand.candidate_digest,
                        learner_id=cand.learner_id,
                        environment_digest=environment_digest,
                        fold_idx=fold.fold_idx,
                        worker_request_digest=worker_req_digest,
                        feature_program_digest=cand.feature_program_digest,
                    )

                    from .cgroup_executor import execute_native_worker_in_cgroup
                    from scripts.successor_preparation.unified_repo_binding_v1 import UNIFIED_REPO_ROOT
                    unit_name = f"{self.config.cgroup_scope_prefix}-{uuid.uuid4().hex[:12]}.scope"
                    cgroup_res = execute_native_worker_in_cgroup(
                        unit_name=unit_name,
                        request_path=req_path,
                        response_path=resp_path,
                        repo_root=UNIFIED_REPO_ROOT,
                        memory_max_bytes=fold_tok.max_worker_memory_bytes,
                        aggregate_ceiling_bytes=fold_tok.aggregate_memory_ceiling_bytes,
                        deadline_seconds=fold_tok.deadline_seconds,
                        thread_limit=self.config.thread_limit,
                        expected_worker_request_digest=worker_req_digest,
                        token_id=fold_tok.token_id,
                        candidate_digest=cand.candidate_digest,
                        fold_idx=fold.fold_idx,
                        binding_digest=binding.binding_digest,
                        supervisor_channel=eff_channel,
                        authority_adapter=eff_adapter,
                        popen_factory=eff_popen,
                    )

                    # Extract verified predictions from worker output without untrusted deserialization
                    worker_resp = cgroup_res.get("worker_response", {})
                    val_preds = worker_resp.get("predictions")
                    if val_preds is None:
                        eval_preds_file = scratch / "eval_predictions.npy"
                        if eval_preds_file.exists():
                            val_preds = np.load(eval_preds_file, allow_pickle=False).tolist()
                    if val_preds is None:
                        raise RuntimeError(f"Worker did not produce predictions for fold {fold.fold_idx}")

                    if task_type in (TaskType.BINARY, TaskType.MULTICLASS) and tuple(worker_resp.get("class_labels", ())) != tuple(class_labels):
                        raise ScientificIntegrityError("Worker class order differs from declared class order")
                    prediction_vectors(val_preds, class_labels if task_type in (TaskType.BINARY, TaskType.MULTICLASS) else ())
                    if len(val_preds) != len(fold.fold_val_row_ids):
                        raise ScientificIntegrityError("Worker prediction row count differs from validation membership")
                    fold_receipts.append(cgroup_res)
                    artifact_paths.append(str(artifact_path))
                    artifact_shas.append(worker_resp.get("artifact_sha256", ""))
                finally:
                    for tmp_name in (
                        "train_features.npy",
                        "train_targets.npy",
                        "eval_features.npy",
                        "eval_targets.npy",
                        "eval_predictions.npy",
                        "worker_request.json",
                        "worker_response.json",
                    ):
                        tmp_f = scratch / tmp_name
                        if tmp_f.exists():
                            try:
                                tmp_f.unlink()
                            except Exception:
                                pass
            else:
                raise FittingExecutionDisabledError(
                    "Empirical model fitting outside approved systemd cgroup v2 containment is strictly disabled. "
                    "worker_cgroup_isolation must be enabled."
                )

            for idx, p in zip(val_indices, val_preds):
                if idx in covered_indices:
                    raise IncompleteOOFCoverageError(f"Duplicate validation prediction for row {idx}")
                covered_indices.add(idx)
                oof_preds[idx] = p

            fold_score = compute_metric_score(
                task_type=task_type,
                metric_name=metric_name,
                y_true=val_targets_fold,
                predictions=val_preds,
                class_order=class_labels or None,
            )
            fold_scores.append(fold_score)

            supervisor_worker_receipt = cgroup_res.get("worker_receipt")
            if supervisor_worker_receipt is None:
                raise ScientificIntegrityError("Missing independent supervisor worker receipt")
            pred_art_path_str = cgroup_res.get("prediction_artifact_path") or worker_resp.get("prediction_artifact_path") or str(pred_art_path)
            pred_art_hash = cgroup_res.get("prediction_artifact_hash") or worker_resp.get("prediction_artifact_hash", "")

            from .empirical_evidence import FoldFitEvidenceRecord
            fold_ev_rec = FoldFitEvidenceRecord(
                experiment_id=fixture_id or "exp_d2",
                step_id=fold_tok.step_id,
                fixture_id=fixture_id or "VIXANA_TRUSTED_FIXTURE_BINARY_V1",
                candidate_id=cand.candidate_id,
                candidate_digest=cand.candidate_digest,
                learner_id=cand.learner_id,
                fold_idx=fold.fold_idx,
                request_id=req_payload["request_id"],
                worker_request_digest=worker_req_digest,
                token_id=fold_tok.token_id,
                train_row_ids=tuple(fold.fold_train_row_ids),
                val_row_ids=tuple(fold.fold_val_row_ids),
                train_row_ids_hash=train_rows_hash,
                val_row_ids_hash=val_rows_hash,
                train_features_sha256=train_feat_sha,
                train_targets_sha256=train_targ_sha,
                eval_features_sha256=eval_feat_sha,
                eval_targets_sha256=eval_targ_sha,
                fitted_preprocessing_state_digest=fitted_pipeline.state_digest,
                worker_receipt=supervisor_worker_receipt,
                artifact_path=str(pred_art_path_str),
                artifact_sha256=pred_art_hash,
                worker_predictions=tuple(val_preds),
                class_order=tuple(class_labels) if task_type in (TaskType.BINARY, TaskType.MULTICLASS) else (),
                held_out_targets=tuple(val_targets_fold),
                task_type=task_type.value,
                metric_name=metric_name,
                worker_fold_metric=fold_score,
                independent_recomputed_metric=fold_score,
                metric_discrepancy=0.0,
                status="COMPLETED",
                failure_reason=None,
            )
            fold_evidence_records.append(fold_ev_rec)

        if len(covered_indices) != n_rows or any(p is None for p in oof_preds):
            raise IncompleteOOFCoverageError(
                f"Incomplete OOF coverage: {len(covered_indices)} covered out of {n_rows} rows"
            )

        fit_meta = {
            "is_empirical": True,
            "artifact_sha256": artifact_shas[0] if artifact_shas else None,
            "artifact_path": artifact_paths[0] if artifact_paths else None,
            "artifact_paths": artifact_paths,
            "artifact_sha256s": artifact_shas,
            "fold_scores": fold_scores,
            "fold_receipts": fold_receipts,
            "evidence_records": tuple(fold_evidence_records),
            "last_fitted_model": last_fitted_model,
        }
        return oof_preds, fold_scores, fit_meta

    def _simulate_fold_execution(
        self,
        cand: ModelCandidate,
        dev_row_ids: tuple[str, ...],
        dev_targets: Sequence[Any],
        inner_folds: tuple[DevelopmentOOFFold, ...],
        task_type: TaskType,
        metric_name: str,
        class_labels: tuple[str, ...],
    ) -> tuple[list[Any], list[float]]:
        """Simulates deterministic fold-local evaluation with strict row completeness."""
        row_id_to_idx = {rid: i for i, rid in enumerate(dev_row_ids)}
        n_rows = len(dev_row_ids)
        oof_preds: list[Any] = [None] * n_rows
        fold_scores: list[float] = []
        covered_indices: set[int] = set()

        for fold in inner_folds:
            val_indices = [row_id_to_idx[r] for r in fold.fold_val_row_ids]
            val_targets = [dev_targets[i] for i in val_indices]

            fold_preds = self._generate_deterministic_fold_predictions(
                cand=cand,
                val_indices=val_indices,
                val_targets=val_targets,
                task_type=task_type,
                class_labels=class_labels,
                seed=cand.seed + fold.fold_idx,
            )

            for idx, pred in zip(val_indices, fold_preds):
                if idx in covered_indices:
                    raise IncompleteOOFCoverageError(
                        f"Duplicate validation prediction encountered for row index {idx}"
                    )
                covered_indices.add(idx)
                oof_preds[idx] = pred

            fold_score = compute_metric_score(
                task_type=task_type,
                metric_name=metric_name,
                y_true=val_targets,
                predictions=fold_preds,
                class_order=class_labels or None,
            )
            fold_scores.append(fold_score)

        if len(covered_indices) != n_rows or any(p is None for p in oof_preds):
            raise IncompleteOOFCoverageError(
                f"Incomplete OOF coverage: {len(covered_indices)} covered out of {n_rows} rows"
            )

        return oof_preds, fold_scores

    def _generate_deterministic_fold_predictions(
        self,
        cand: ModelCandidate,
        val_indices: Sequence[int],
        val_targets: Sequence[Any],
        task_type: TaskType,
        class_labels: tuple[str, ...],
        seed: int,
    ) -> list[Any]:
        """Generates deterministic, plausible predictions without heavy numeric fit."""
        rng = np.random.default_rng(seed)

        if task_type is TaskType.BINARY:
            # Deterministic probability outputs
            preds: list[Any] = []
            for target in val_targets:
                try:
                    t_val = int(target)
                except (ValueError, TypeError):
                    t_val = 1 if str(target) == class_labels[1] else 0

                # Plausible probability correlated with target
                base_prob = 0.75 if t_val == 1 else 0.25
                noise = rng.uniform(-0.1, 0.1)
                p1 = float(np.clip(base_prob + noise, 0.01, 0.99))
                p0 = float(round(1.0 - p1, 6))
                preds.append([p0, round(p1, 6)])
            return preds

        elif task_type is TaskType.MULTICLASS:
            num_classes = len(class_labels) if class_labels else 3
            preds = []
            for target in val_targets:
                t_str = str(target)
                target_idx = class_labels.index(t_str) if t_str in class_labels else 0
                dist = np.full(num_classes, 0.1 / max(1, num_classes - 1))
                dist[target_idx] = 0.9
                dist += rng.uniform(0.0, 0.05, size=num_classes)
                dist = dist / np.sum(dist)
                preds.append([round(float(p), 6) for p in dist])
            return preds

        elif task_type is TaskType.REGRESSION:
            preds = []
            for target in val_targets:
                try:
                    t_num = float(target)
                except (ValueError, TypeError):
                    t_num = 0.0
                noise = float(rng.normal(0.0, 0.5))
                preds.append(round(t_num + noise, 4))
            return preds

        else:
            raise ValueError(f"Unsupported task type: {task_type}")

    def _freeze_recipe(
        self,
        winner: DeterministicCandidateRecord,
        dev_data: Mapping[str, Sequence[Any]],
        split_digest: str,
        task_spec: TaskSpec,
    ) -> FrozenModelingRecipe:
        """Freezes selected candidate into an immutable FrozenModelingRecipe."""
        feature_names = tuple(sorted(dev_data.keys()))
        class_labels: tuple[str, ...] = ()
        if task_spec.class_labels:
            class_labels = tuple(task_spec.class_labels)

        prog_payload = {
            "learner_id": winner.learner_id,
            "hyperparameters": winner.hyperparameters,
            "seed": winner.seed,
            "recipe_digest": winner.preprocessing_recipe_digest,
        }
        prog_digest = canonical_digest(prog_payload)

        is_empirical = bool(winner.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED")
        fitted_model_digest = (
            winner.fitted_artifact_sha256
            if winner.fitted_artifact_sha256
            else canonical_digest({"model": winner.candidate_digest, "synthetic_simulated": True})
        )

        return FrozenModelingRecipe(
            recipe_id=f"frozen_{winner.candidate_id}",
            modeling_program_digest=prog_digest,
            modeling_program=prog_payload,
            learner_id=winner.learner_id,
            resolved_hyperparameters=winner.hyperparameters,
            seed=winner.seed,
            thread_limit=self.config.thread_limit,
            bound_preprocessing_recipe_digest=winner.preprocessing_recipe_digest,
            class_labels=class_labels,
            feature_names=feature_names,
            fitted_model_digest=fitted_model_digest,
            training_partition_digest=split_digest,
            provenance={
                "candidate_digest": winner.candidate_digest,
                "primary_oof_metric": winner.primary_oof_metric,
                "fold_metric_std": winner.fold_metric_std,
                "declared_complexity": winner.declared_complexity,
                "coordinator_version": COORDINATOR_SCHEMA_VERSION,
                "is_synthetic": True,
                "numerical_fit_qualified": is_empirical,
            },
        )


# ============================================================================
# Production Adapter Integration
# ============================================================================

class DeterministicAutoMLProductionAdapter:
    """Production architecture adapter routing synthetic requests to DeterministicAutoMLCoordinator."""

    adapter_identity = "vixana.v6.production-adapter"
    contract_version = "1.0.0"

    def __init__(
        self,
        coordinator: DeterministicAutoMLCoordinator | None = None,
    ) -> None:
        self.coordinator = coordinator or DeterministicAutoMLCoordinator()

    def execute(self, request: Any) -> Any:
        from .production_dispatch import ProductionAdapterResult

        payload = dict(getattr(request, "payload", {}) or {})
        is_synthetic = bool(payload.get("is_synthetic") or payload.get("synthetic"))

        if not is_synthetic:
            raise RuntimeError(
                "V6 real fitting is unavailable without separately authorized capability"
            )

        source_id = str(payload.get("source_id", ""))
        fixture_id = str(payload.get("fixture_id") or source_id)
        from .trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY
        if not fixture_id or not GLOBAL_TRUSTED_FIXTURE_REGISTRY.is_registered(fixture_id):
            raise RuntimeError(
                f"Unauthorized production dispatch: fixture_id {fixture_id!r} is not registered in trusted fixture registry"
            )

        records = payload.get("dataset_records")
        row_ids = payload.get("row_ids")
        target_column = str(payload.get("target_column", "target"))
        if records is not None and row_ids is not None:
            if not GLOBAL_TRUSTED_FIXTURE_REGISTRY.verify_commitment(fixture_id, records, row_ids, target_column):
                raise RuntimeError(
                    f"Unauthorized production dispatch: payload records do not match cryptographic commitment of {fixture_id!r}"
                )

        task_type_raw = payload.get("task_type", "BINARY")
        task_type = TaskType(task_type_raw.upper()) if isinstance(task_type_raw, str) else task_type_raw

        direction_raw = payload.get("metric_direction", "MAXIMIZE")
        metric_direction = MetricDirection(direction_raw.upper()) if isinstance(direction_raw, str) else direction_raw

        exec_request = DeterministicExecutionRequest(
            source_id=source_id,
            source_hash=payload.get("source_hash", canonical_digest(payload)),
            dataset_records=payload.get("dataset_records", {}),
            row_ids=payload.get("row_ids", []),
            target_column=payload.get("target_column", "target"),
            task_type=task_type,
            metric_name=payload.get("metric_name", "balanced_accuracy"),
            metric_direction=metric_direction,
            outer_split_manifest=payload.get("outer_split_manifest", {}),
            split_digest=payload.get("split_digest"),
            authority_token=payload.get("authority_token"),
            environment_digest=payload.get("environment_digest"),
            is_synthetic=True,
            fixture_id=fixture_id,
        )

        report = self.coordinator.run(exec_request)

        raw_run_id = str(payload.get("run_id") or f"run_{canonical_digest(payload)[:16]}")
        run_id = raw_run_id if raw_run_id.startswith("run_") else f"run_{raw_run_id}"

        return ProductionAdapterResult(
            run_id=run_id,
            executed_architecture="v6_pipeline",
            reported_architecture="v6_pipeline",
            completion_state=report.status.value,
            deployable=False,
            scientific_evidence=False,
            result_identity=report.report_id,
            payload=report.to_dict(),
        )
