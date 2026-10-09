"""V6 Development-Only Shadow Evaluation, Matched Candidate Comparison,
Empirical Agent Evidence, and Fine-Tuning Data Capture.

STEP_ID: V6-MODELING-FOUNDATION-5.5
MODE: IMPLEMENTATION

ARCHITECTURAL PRINCIPLES:
    QWEN PROPOSES
          ↓
    DETERMINISTIC VALIDATOR ACCEPTS/REJECTS
          ↓
    DETERMINISTIC EXECUTOR EXECUTES
          ↓
    EMPIRICAL COMPLETE-OOF EVIDENCE DECIDES

ABSOLUTE ARCHITECTURAL CONTRACT:
1. SHADOW EVALUATION IS DEVELOPMENT-ONLY:
   - Does NOT influence production AutoML search winners or finalist selection.
   - MODELING_LLM_PROVIDER_INTEGRATED: YES
   - AUTOML_SEARCH_USING_QWEN: NO
   - QWEN_PRODUCTION_RANKING_AUTHORITY: NONE
2. MATCHED SCIENTIFIC EVALUATION:
   - Deterministic and Qwen arms are evaluated against the EXACT same:
     * Preprocessing survivors
     * Available learner registry & hyperparameter contracts
     * ModelingCompatibilityCompiler
     * ModelingExecutor
     * Inner-CV folds and manifest
     * Complete OOF reconstruction & row verification
     * Metric contract and metric direction
     * Resource policy & timeouts
3. STRICT SPLIT CUSTODY:
   - Operates strictly on development data (outer_train).
   - outer_eval features, outer_eval labels, and holdout data NEVER enter shadow evaluation.
   - Hard scientific stop on any custody violation or data leakage attempt.
4. INFORMATION QUARANTINE:
   - Qwen NEVER sees deterministic OOF scores, deterministic winner, or protected empirical feedback.
   - Correction feedback remains strictly validation feedback (schema errors, missing keys, out-of-range bounds, duplicates).
5. SERVER-OWNED BUDGET:
   - ShadowEvaluationBudget is server-owned and frozen. Qwen cannot alter it.
   - Separate accounting for proposal budget, accepted-candidate budget, and physical-fit budget.
6. TWO SEPARATED COMPARISON VIEWS:
   - View A (End-to-End Efficiency): penalizes malformed outputs, duplicates, correction rounds, provider failures.
   - View B (Accepted-Candidate Quality): evaluates empirical OOF quality of valid candidates that compiled and executed.
7. EVIDENCE CAPTURE & FINE-TUNING SEPARATION:
   - Captures rich training evidence (accepted, rejected, duplicates, corrections) for future fine-tuning dataset creation.
   - Task/dataset level separation preserved to prevent data contamination across splits.
   - ZERO fine-tuning occurs in Foundation-5.5.
"""

from __future__ import annotations

import copy
import json
import math
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from .canonical import canonical_bytes, canonical_digest, to_primitive
from .contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from .dataset_processing_profile import DatasetProcessingProfile
from .modeling_agent_boundary import (
    AGENT_CONTEXT_SCHEMA_VERSION,
    MAX_AGENT_CORRECTION_ROUNDS,
    AgentProposalFeedback,
    AgentProposalLedger,
    AgentProposalRecord,
    FailureCategory,
    HardScientificStopError,
    ModelingAgentBoundaryOrchestrator,
    ModelingAgentContext,
    ModelingAgentProposal,
    ModelingProposalProvider,
    ModelComplexityPolicy,
    ProposalLedgerStatus,
    ProposalTranslator,
    ProposalValidator,
    SplitCustodyViolationError,
    VerificationRecoveryPolicy,
    parse_agent_proposal,
)
from .modeling_agent_identity import (
    DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    DEFAULT_DEVELOPMENT_MODEL_NAME,
    ModelingAgentGenerationBudget,
    ModelingAgentGenerationConfig,
    ModelingAgentRuntimeIdentity,
)
from .modeling_agent_prompt import (
    MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
    compile_modeling_agent_prompt,
)
from .modeling_compiler import (
    ModelingCompatibilityCompiler,
    ModelingCompilationResult,
    ModelingCompilationStatus,
)
from .modeling_executor import (
    FoldModelPredictionArtifact,
    FrozenModelingRecipe,
    ModelingExecutionError,
    ModelingExecutor,
    ModelingResourceLimitExceededError,
)
from .modeling_programs import ModelingProgram
from .modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityDescriptor,
    LearnerCapabilityRegistry,
)
from .modeling_search import (
    CandidateEvaluationRecord,
    DeterministicModelingCandidateGenerator,
    IncompleteOOFCoverageError,
    ModelCandidate,
    ModelingExperimentLedger,
    ModelingExperimentRecord,
    ModelingExperimentStatus,
    ModelingOOFArtifact,
    ModelingSearchBudget,
    ModelingSearchError,
    NonfiniteMetricError,
    compute_evaluation_digest,
    compute_inner_cv_manifest_digest,
    compute_metric_score,
    reconstruct_complete_oof,
)
from .preprocessing_executor import (
    MaterializedFeatureView,
    PreprocessingExecutor,
)
from .preprocessing_search import (
    DevelopmentOOFFold,
    SurvivorRecipeDescriptor,
    generate_development_folds,
)
from .qwen_modeling_proposal_provider import (
    ProviderDisposition,
    QwenModelingProposalProvider,
    compute_semantic_proposal_digest,
)

# ============================================================================
# Central Schema Versions & Sentinels
# ============================================================================

SHADOW_PROTOCOL_VERSION = "vixana.v6.modeling-agent-shadow/1.0"
SHADOW_BUDGET_SCHEMA_VERSION = "vixana.v6.modeling-agent-shadow-budget/1.0"
SHADOW_EFFICIENCY_SCHEMA_VERSION = "vixana.v6.modeling-agent-shadow-efficiency/1.0"
SHADOW_QUALITY_SCHEMA_VERSION = "vixana.v6.modeling-agent-shadow-quality/1.0"
SHADOW_COMPARISON_SCHEMA_VERSION = "vixana.v6.modeling-agent-shadow-comparison/1.0"
SHADOW_LEDGER_SCHEMA_VERSION = "vixana.v6.modeling-agent-shadow-ledger/1.0"
SHADOW_TRAINING_EVIDENCE_SCHEMA_VERSION = "vixana.v6.modeling-agent-training-evidence/1.0"
SHADOW_RESULT_SCHEMA_VERSION = "vixana.v6.modeling-agent-shadow-result/1.0"

# Explicit Foundation-5.5 Architecture Markers
SHADOW_EVALUATION_FRAMEWORK_COMPLETED: bool = True
AUTOML_SEARCH_USING_QWEN: bool = False
QWEN_PRODUCTION_RANKING_AUTHORITY: str = "NONE"


# ============================================================================
# 1. Candidate Source Enum & Server-Owned Budget
# ============================================================================

class ShadowCandidateSource(str, Enum):
    """Source arm that proposed a candidate in shadow evaluation."""

    DETERMINISTIC = "DETERMINISTIC"
    QWEN = "QWEN"


@dataclass(frozen=True, slots=True)
class ShadowEvaluationBudget:
    """Server-owned, frozen budget contract for fair shadow evaluation.

    Tracks separate budgets for proposals requested, accepted unique candidates,
    and physical model fits. Qwen has ZERO authority to alter or expand this budget.
    """

    max_proposals_requested: int = 10
    max_unique_valid_candidates: int = 10
    max_physical_evaluations: int = 10
    max_fits: int = 30
    max_qwen_requests: int = 15
    max_qwen_correction_rounds: int = 3  # MAX_AGENT_CORRECTION_ROUNDS
    per_fit_timeout_sec: float = 60.0
    memory_limit_bytes: int = 2 * 1024 * 1024 * 1024  # 2 GB
    schema_version: str = SHADOW_BUDGET_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.max_qwen_correction_rounds > 3:
            raise ValueError(
                f"max_qwen_correction_rounds ({self.max_qwen_correction_rounds}) cannot exceed 3"
            )
        if self.max_proposals_requested <= 0:
            raise ValueError("max_proposals_requested must be positive")
        if self.max_unique_valid_candidates <= 0:
            raise ValueError("max_unique_valid_candidates must be positive")
        if self.max_physical_evaluations <= 0:
            raise ValueError("max_physical_evaluations must be positive")
        if self.max_fits <= 0:
            raise ValueError("max_fits must be positive")

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_fits": self.max_fits,
            "max_physical_evaluations": self.max_physical_evaluations,
            "max_proposals_requested": self.max_proposals_requested,
            "max_qwen_correction_rounds": self.max_qwen_correction_rounds,
            "max_qwen_requests": self.max_qwen_requests,
            "max_unique_valid_candidates": self.max_unique_valid_candidates,
            "memory_limit_bytes": self.memory_limit_bytes,
            "per_fit_timeout_sec": self.per_fit_timeout_sec,
            "schema_version": self.schema_version,
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> ShadowEvaluationBudget:
        return cls(
            max_proposals_requested=int(d.get("max_proposals_requested", 10)),
            max_unique_valid_candidates=int(d.get("max_unique_valid_candidates", 10)),
            max_physical_evaluations=int(d.get("max_physical_evaluations", 10)),
            max_fits=int(d.get("max_fits", 30)),
            max_qwen_requests=int(d.get("max_qwen_requests", 15)),
            max_qwen_correction_rounds=int(d.get("max_qwen_correction_rounds", 3)),
            per_fit_timeout_sec=float(d.get("per_fit_timeout_sec", 60.0)),
            memory_limit_bytes=int(d.get("memory_limit_bytes", 2 * 1024 * 1024 * 1024)),
            schema_version=str(d.get("schema_version", SHADOW_BUDGET_SCHEMA_VERSION)),
        )


# ============================================================================
# 2. Deterministic Task Identity
# ============================================================================

def compute_shadow_evaluation_digest(
    *,
    dataset_fingerprint: str,
    outer_train_fingerprint: str,
    inner_cv_manifest_digest: str,
    survivors_digest: str,
    metric_name: str,
    metric_direction: MetricDirection | str,
    resource_policy_summary: Mapping[str, Any],
    deterministic_generator_version: str,
    qwen_runtime_identity_digest: str | None,
    prompt_protocol_version: str,
    shadow_protocol_version: str = SHADOW_PROTOCOL_VERSION,
    shadow_budget_dict: Mapping[str, Any] | None = None,
) -> str:
    """Computes deterministic scientific digest binding all shadow evaluation parameters.

    Strict Invariants:
    - Excludes wall-clock timestamps, PIDs, measured runtime, RSS, network latency.
    - Bound to dataset fingerprint, manifest digest, survivor digest, metric contract,
      resource policy, versions, and budget.
    """
    direction_val = (
        metric_direction.value
        if isinstance(metric_direction, MetricDirection)
        else str(metric_direction)
    )
    payload = {
        "dataset_fingerprint": str(dataset_fingerprint),
        "deterministic_generator_version": str(deterministic_generator_version),
        "inner_cv_manifest_digest": str(inner_cv_manifest_digest),
        "metric_direction": direction_val,
        "metric_name": str(metric_name),
        "outer_train_fingerprint": str(outer_train_fingerprint),
        "prompt_protocol_version": str(prompt_protocol_version),
        "qwen_runtime_identity_digest": str(qwen_runtime_identity_digest) if qwen_runtime_identity_digest else None,
        "resource_policy_summary": {
            str(k): to_primitive(v)
            for k, v in sorted((resource_policy_summary or {}).items())
        },
        "shadow_budget": {
            str(k): to_primitive(v)
            for k, v in sorted((shadow_budget_dict or {}).items())
        },
        "shadow_protocol_version": str(shadow_protocol_version),
        "survivors_digest": str(survivors_digest),
    }
    return canonical_digest(payload)


# ============================================================================
# 3. Two Comparison Views
# ============================================================================

@dataclass(frozen=True, slots=True)
class ShadowEfficiencyView:
    """View A: End-to-End Efficiency measuring from proposal generation onward.

    Penalizes invalid outputs, compiler rejections, duplicates, correction rounds,
    and provider errors.
    """

    proposals_requested: int
    responses_received: int
    parse_valid_rate: float
    schema_valid_rate: float
    validator_acceptance_rate: float
    compiler_admission_rate: float
    correction_rate: float
    successful_correction_rate: float
    correction_exhaustion_rate: float
    duplicate_rate: float
    unique_semantic_proposal_rate: float
    fallback_rate: float
    provider_failure_rate: float
    rejection_reason_counts: dict[str, int] = field(default_factory=dict)
    schema_version: str = SHADOW_EFFICIENCY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "compiler_admission_rate": self.compiler_admission_rate,
            "correction_exhaustion_rate": self.correction_exhaustion_rate,
            "correction_rate": self.correction_rate,
            "duplicate_rate": self.duplicate_rate,
            "fallback_rate": self.fallback_rate,
            "parse_valid_rate": self.parse_valid_rate,
            "proposals_requested": self.proposals_requested,
            "provider_failure_rate": self.provider_failure_rate,
            "rejection_reason_counts": dict(self.rejection_reason_counts),
            "responses_received": self.responses_received,
            "schema_valid_rate": self.schema_valid_rate,
            "schema_version": self.schema_version,
            "successful_correction_rate": self.successful_correction_rate,
            "unique_semantic_proposal_rate": self.unique_semantic_proposal_rate,
            "validator_acceptance_rate": self.validator_acceptance_rate,
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> ShadowEfficiencyView:
        return cls(
            proposals_requested=int(d.get("proposals_requested", 0)),
            responses_received=int(d.get("responses_received", 0)),
            parse_valid_rate=float(d.get("parse_valid_rate", 0.0)),
            schema_valid_rate=float(d.get("schema_valid_rate", 0.0)),
            validator_acceptance_rate=float(d.get("validator_acceptance_rate", 0.0)),
            compiler_admission_rate=float(d.get("compiler_admission_rate", 0.0)),
            correction_rate=float(d.get("correction_rate", 0.0)),
            successful_correction_rate=float(d.get("successful_correction_rate", 0.0)),
            correction_exhaustion_rate=float(d.get("correction_exhaustion_rate", 0.0)),
            duplicate_rate=float(d.get("duplicate_rate", 0.0)),
            unique_semantic_proposal_rate=float(d.get("unique_semantic_proposal_rate", 0.0)),
            fallback_rate=float(d.get("fallback_rate", 0.0)),
            provider_failure_rate=float(d.get("provider_failure_rate", 0.0)),
            rejection_reason_counts=dict(d.get("rejection_reason_counts", {})),
            schema_version=str(d.get("schema_version", SHADOW_EFFICIENCY_SCHEMA_VERSION)),
        )


@dataclass(frozen=True, slots=True)
class ShadowCandidateQualityView:
    """View B: Accepted-Candidate Quality comparing only valid unique candidates.

    Evaluates the empirical complete-OOF quality, fold stability, and search coverage
    of candidates that compiled and executed.
    """

    evaluated_candidates_count: int
    best_complete_oof_score: float | None
    median_complete_oof_score: float | None
    mean_complete_oof_score: float | None
    score_distribution: tuple[float, ...]
    fold_stability_mean_std: float | None
    best_candidate_per_learner: dict[str, float] = field(default_factory=dict)
    best_candidate_per_survivor: dict[str, float] = field(default_factory=dict)
    learner_family_coverage: dict[str, int] = field(default_factory=dict)
    preprocessing_survivor_coverage: dict[str, int] = field(default_factory=dict)
    learner_x_preprocessing_coverage: dict[str, int] = field(default_factory=dict)
    schema_version: str = SHADOW_QUALITY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "best_candidate_per_learner": dict(self.best_candidate_per_learner),
            "best_candidate_per_survivor": dict(self.best_candidate_per_survivor),
            "best_complete_oof_score": self.best_complete_oof_score,
            "evaluated_candidates_count": self.evaluated_candidates_count,
            "fold_stability_mean_std": self.fold_stability_mean_std,
            "learner_family_coverage": dict(self.learner_family_coverage),
            "learner_x_preprocessing_coverage": dict(self.learner_x_preprocessing_coverage),
            "mean_complete_oof_score": self.mean_complete_oof_score,
            "median_complete_oof_score": self.median_complete_oof_score,
            "preprocessing_survivor_coverage": dict(self.preprocessing_survivor_coverage),
            "schema_version": self.schema_version,
            "score_distribution": list(self.score_distribution),
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> ShadowCandidateQualityView:
        return cls(
            evaluated_candidates_count=int(d.get("evaluated_candidates_count", 0)),
            best_complete_oof_score=float(d["best_complete_oof_score"]) if d.get("best_complete_oof_score") is not None else None,
            median_complete_oof_score=float(d["median_complete_oof_score"]) if d.get("median_complete_oof_score") is not None else None,
            mean_complete_oof_score=float(d["mean_complete_oof_score"]) if d.get("mean_complete_oof_score") is not None else None,
            score_distribution=tuple(float(v) for v in d.get("score_distribution", ())),
            fold_stability_mean_std=float(d["fold_stability_mean_std"]) if d.get("fold_stability_mean_std") is not None else None,
            best_candidate_per_learner={str(k): float(v) for k, v in d.get("best_candidate_per_learner", {}).items()},
            best_candidate_per_survivor={str(k): float(v) for k, v in d.get("best_candidate_per_survivor", {}).items()},
            learner_family_coverage={str(k): int(v) for k, v in d.get("learner_family_coverage", {}).items()},
            preprocessing_survivor_coverage={str(k): int(v) for k, v in d.get("preprocessing_survivor_coverage", {}).items()},
            learner_x_preprocessing_coverage={str(k): int(v) for k, v in d.get("learner_x_preprocessing_coverage", {}).items()},
            schema_version=str(d.get("schema_version", SHADOW_QUALITY_SCHEMA_VERSION)),
        )


@dataclass(frozen=True, slots=True)
class ShadowComparisonSummary:
    """Descriptive comparative evidence between Deterministic and Qwen arms.

    CRITICAL RULE:
    Positive directional_best_score_delta ALWAYS means Qwen produced the stronger score.
    Negative means Deterministic produced the stronger score. Zero means tie.
    """

    qwen_best_score: float | None
    deterministic_best_score: float | None
    directional_best_score_delta: float | None
    shared_candidate_count: int
    deterministic_unique_count: int
    qwen_unique_count: int
    qwen_unique_compiled_count: int
    qwen_unique_executed_count: int
    qwen_unique_exceeded_deterministic_best: bool
    novel_learners_explored_by_qwen: tuple[str, ...] = ()
    novel_pairs_explored_by_qwen: tuple[str, ...] = ()
    schema_version: str = SHADOW_COMPARISON_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "deterministic_best_score": self.deterministic_best_score,
            "deterministic_unique_count": self.deterministic_unique_count,
            "directional_best_score_delta": self.directional_best_score_delta,
            "novel_learners_explored_by_qwen": list(self.novel_learners_explored_by_qwen),
            "novel_pairs_explored_by_qwen": list(self.novel_pairs_explored_by_qwen),
            "qwen_best_score": self.qwen_best_score,
            "qwen_unique_compiled_count": self.qwen_unique_compiled_count,
            "qwen_unique_count": self.qwen_unique_count,
            "qwen_unique_exceeded_deterministic_best": self.qwen_unique_exceeded_deterministic_best,
            "qwen_unique_executed_count": self.qwen_unique_executed_count,
            "schema_version": self.schema_version,
            "shared_candidate_count": self.shared_candidate_count,
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> ShadowComparisonSummary:
        return cls(
            qwen_best_score=float(d["qwen_best_score"]) if d.get("qwen_best_score") is not None else None,
            deterministic_best_score=float(d["deterministic_best_score"]) if d.get("deterministic_best_score") is not None else None,
            directional_best_score_delta=float(d["directional_best_score_delta"]) if d.get("directional_best_score_delta") is not None else None,
            shared_candidate_count=int(d.get("shared_candidate_count", 0)),
            deterministic_unique_count=int(d.get("deterministic_unique_count", 0)),
            qwen_unique_count=int(d.get("qwen_unique_count", 0)),
            qwen_unique_compiled_count=int(d.get("qwen_unique_compiled_count", 0)),
            qwen_unique_executed_count=int(d.get("qwen_unique_executed_count", 0)),
            qwen_unique_exceeded_deterministic_best=bool(d.get("qwen_unique_exceeded_deterministic_best", False)),
            novel_learners_explored_by_qwen=tuple(str(v) for v in d.get("novel_learners_explored_by_qwen", ())),
            novel_pairs_explored_by_qwen=tuple(str(v) for v in d.get("novel_pairs_explored_by_qwen", ())),
            schema_version=str(d.get("schema_version", SHADOW_COMPARISON_SCHEMA_VERSION)),
        )


# ============================================================================
# 4. Append-Only Shadow Ledger & Training Evidence Record
# ============================================================================

@dataclass(frozen=True, slots=True)
class ShadowLedgerEntry:
    """Immutable entry in the ModelingAgentShadowLedger.

    Preserves failures, rejections, compiler dispositions, and operational telemetry.
    """

    entry_id: str
    shadow_evaluation_digest: str
    source_arm: ShadowCandidateSource
    candidate_semantic_digest: str
    candidate_digest: str | None
    evaluation_digest: str | None
    prompt_digest: str | None
    runtime_identity_digest: str | None
    raw_response_digest: str | None
    validation_disposition: str
    compiler_disposition: str | None
    execution_disposition: str | None
    primary_oof_metric: float | None
    fold_stability: float | None
    declared_complexity: float | None
    rejection_failure_reason: str | None
    operational_telemetry: dict[str, Any] = field(default_factory=dict)
    schema_version: str = SHADOW_LEDGER_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_digest": self.candidate_digest,
            "candidate_semantic_digest": self.candidate_semantic_digest,
            "compiler_disposition": self.compiler_disposition,
            "declared_complexity": self.declared_complexity,
            "entry_id": self.entry_id,
            "evaluation_digest": self.evaluation_digest,
            "execution_disposition": self.execution_disposition,
            "fold_stability": self.fold_stability,
            "operational_telemetry": dict(self.operational_telemetry),
            "primary_oof_metric": self.primary_oof_metric,
            "prompt_digest": self.prompt_digest,
            "raw_response_digest": self.raw_response_digest,
            "rejection_failure_reason": self.rejection_failure_reason,
            "runtime_identity_digest": self.runtime_identity_digest,
            "schema_version": self.schema_version,
            "shadow_evaluation_digest": self.shadow_evaluation_digest,
            "source_arm": self.source_arm.value,
            "validation_disposition": self.validation_disposition,
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> ShadowLedgerEntry:
        return cls(
            entry_id=str(d["entry_id"]),
            shadow_evaluation_digest=str(d["shadow_evaluation_digest"]),
            source_arm=ShadowCandidateSource(str(d["source_arm"])),
            candidate_semantic_digest=str(d["candidate_semantic_digest"]),
            candidate_digest=str(d["candidate_digest"]) if d.get("candidate_digest") is not None else None,
            evaluation_digest=str(d["evaluation_digest"]) if d.get("evaluation_digest") is not None else None,
            prompt_digest=str(d["prompt_digest"]) if d.get("prompt_digest") is not None else None,
            runtime_identity_digest=str(d["runtime_identity_digest"]) if d.get("runtime_identity_digest") is not None else None,
            raw_response_digest=str(d["raw_response_digest"]) if d.get("raw_response_digest") is not None else None,
            validation_disposition=str(d["validation_disposition"]),
            compiler_disposition=str(d["compiler_disposition"]) if d.get("compiler_disposition") is not None else None,
            execution_disposition=str(d["execution_disposition"]) if d.get("execution_disposition") is not None else None,
            primary_oof_metric=float(d["primary_oof_metric"]) if d.get("primary_oof_metric") is not None else None,
            fold_stability=float(d["fold_stability"]) if d.get("fold_stability") is not None else None,
            declared_complexity=float(d["declared_complexity"]) if d.get("declared_complexity") is not None else None,
            rejection_failure_reason=str(d["rejection_failure_reason"]) if d.get("rejection_failure_reason") is not None else None,
            operational_telemetry=dict(d.get("operational_telemetry", {})),
            schema_version=str(d.get("schema_version", SHADOW_LEDGER_SCHEMA_VERSION)),
        )


@dataclass(frozen=True, slots=True)
class ModelingAgentShadowLedger:
    """Append-only logical ledger capturing all shadow evaluation events."""

    ledger_id: str
    entries: tuple[ShadowLedgerEntry, ...] = ()
    schema_version: str = SHADOW_LEDGER_SCHEMA_VERSION

    def append(self, entry: ShadowLedgerEntry) -> ModelingAgentShadowLedger:
        return ModelingAgentShadowLedger(
            ledger_id=self.ledger_id,
            entries=self.entries + (entry,),
            schema_version=self.schema_version,
        )

    @property
    def digest(self) -> str:
        return canonical_digest([e.to_dict() for e in self.entries])

    def to_dict(self) -> dict[str, Any]:
        return {
            "digest": self.digest,
            "entries": [e.to_dict() for e in self.entries],
            "ledger_id": self.ledger_id,
            "schema_version": self.schema_version,
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> ModelingAgentShadowLedger:
        return cls(
            ledger_id=str(d["ledger_id"]),
            entries=tuple(ShadowLedgerEntry.from_dict(e) for e in d.get("entries", ())),
            schema_version=str(d.get("schema_version", SHADOW_LEDGER_SCHEMA_VERSION)),
        )


@dataclass(frozen=True, slots=True)
class ModelingAgentTrainingEvidenceRecord:
    """Structured evidence export for future fine-tuning dataset generation.

    CRITICAL RULES:
    1. Preserves task_id / dataset_fingerprint for dataset-level separation.
    2. Preserves negative examples (rejections, schema errors, compiler rejections).
    3. Preserves positive / accepted examples.
    4. ZERO fine-tuning occurs in Foundation-5.5.
    """

    task_id: str
    dataset_fingerprint: str
    context_summary: dict[str, Any]
    proposal: dict[str, Any] | str
    proposal_semantic_digest: str
    validation_status: str
    validation_result: dict[str, Any] | None
    rejection_reason: str | None
    correction_trajectory: tuple[dict[str, Any], ...]
    compiler_status: str | None
    execution_status: str | None
    primary_oof_metric: float | None
    is_duplicate: bool
    source: ShadowCandidateSource
    prompt_digest: str | None = None
    raw_response_digest: str | None = None
    runtime_identity_digest: str | None = None
    schema_version: str = SHADOW_TRAINING_EVIDENCE_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "compiler_status": self.compiler_status,
            "context_summary": dict(self.context_summary),
            "correction_trajectory": list(self.correction_trajectory),
            "dataset_fingerprint": self.dataset_fingerprint,
            "execution_status": self.execution_status,
            "is_duplicate": self.is_duplicate,
            "primary_oof_metric": self.primary_oof_metric,
            "prompt_digest": self.prompt_digest,
            "proposal": self.proposal if isinstance(self.proposal, (dict, str)) else dict(self.proposal),
            "proposal_semantic_digest": self.proposal_semantic_digest,
            "raw_response_digest": self.raw_response_digest,
            "rejection_reason": self.rejection_reason,
            "runtime_identity_digest": self.runtime_identity_digest,
            "schema_version": self.schema_version,
            "source": self.source.value,
            "task_id": self.task_id,
            "validation_result": dict(self.validation_result) if self.validation_result else None,
            "validation_status": self.validation_status,
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> ModelingAgentTrainingEvidenceRecord:
        return cls(
            task_id=str(d["task_id"]),
            dataset_fingerprint=str(d["dataset_fingerprint"]),
            context_summary=dict(d.get("context_summary", {})),
            proposal=d.get("proposal", {}),
            proposal_semantic_digest=str(d["proposal_semantic_digest"]),
            validation_status=str(d["validation_status"]),
            validation_result=dict(d["validation_result"]) if d.get("validation_result") else None,
            rejection_reason=str(d["rejection_reason"]) if d.get("rejection_reason") is not None else None,
            correction_trajectory=tuple(dict(c) for c in d.get("correction_trajectory", ())),
            compiler_status=str(d["compiler_status"]) if d.get("compiler_status") is not None else None,
            execution_status=str(d["execution_status"]) if d.get("execution_status") is not None else None,
            primary_oof_metric=float(d["primary_oof_metric"]) if d.get("primary_oof_metric") is not None else None,
            is_duplicate=bool(d.get("is_duplicate", False)),
            source=ShadowCandidateSource(str(d["source"])),
            prompt_digest=str(d["prompt_digest"]) if d.get("prompt_digest") is not None else None,
            raw_response_digest=str(d["raw_response_digest"]) if d.get("raw_response_digest") is not None else None,
            runtime_identity_digest=str(d["runtime_identity_digest"]) if d.get("runtime_identity_digest") is not None else None,
            schema_version=str(d.get("schema_version", SHADOW_TRAINING_EVIDENCE_SCHEMA_VERSION)),
        )


# ============================================================================
# 5. Shadow Evaluation Result Artifact
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingAgentShadowEvaluationResult:
    """Authoritative development-only shadow evaluation result artifact."""

    shadow_evaluation_digest: str
    dataset_fingerprint: str
    outer_train_fingerprint: str
    inner_cv_manifest_digest: str
    metric_name: str
    metric_direction: MetricDirection
    budget: ShadowEvaluationBudget
    deterministic_efficiency: ShadowEfficiencyView
    qwen_efficiency: ShadowEfficiencyView
    deterministic_quality: ShadowCandidateQualityView
    qwen_quality: ShadowCandidateQualityView
    comparison_summary: ShadowComparisonSummary
    shadow_ledger: ModelingAgentShadowLedger
    training_evidence_records: tuple[ModelingAgentTrainingEvidenceRecord, ...]
    deterministic_evaluations: tuple[CandidateEvaluationRecord, ...]
    qwen_evaluations: tuple[CandidateEvaluationRecord, ...]
    operational_telemetry: dict[str, Any] = field(default_factory=dict)
    schema_version: str = SHADOW_RESULT_SCHEMA_VERSION

    @property
    def scientific_digest(self) -> str:
        return self.shadow_evaluation_digest

    def to_scientific_dict(self) -> dict[str, Any]:
        """Returns payload for scientific reproducibility, strictly excluding operational telemetry."""
        return {
            "budget": self.budget.to_dict(),
            "comparison_summary": self.comparison_summary.to_dict(),
            "dataset_fingerprint": self.dataset_fingerprint,
            "deterministic_efficiency": self.deterministic_efficiency.to_dict(),
            "deterministic_quality": self.deterministic_quality.to_dict(),
            "inner_cv_manifest_digest": self.inner_cv_manifest_digest,
            "metric_direction": self.metric_direction.value,
            "metric_name": self.metric_name,
            "outer_train_fingerprint": self.outer_train_fingerprint,
            "qwen_efficiency": self.qwen_efficiency.to_dict(),
            "qwen_quality": self.qwen_quality.to_dict(),
            "schema_version": self.schema_version,
            "shadow_evaluation_digest": self.shadow_evaluation_digest,
            "shadow_ledger_digest": self.shadow_ledger.digest,
        }

    def to_dict(self) -> dict[str, Any]:
        d = self.to_scientific_dict()
        d["deterministic_evaluations"] = [e.to_dict() for e in self.deterministic_evaluations]
        d["operational_telemetry"] = dict(self.operational_telemetry)
        d["qwen_evaluations"] = [e.to_dict() for e in self.qwen_evaluations]
        d["shadow_ledger"] = self.shadow_ledger.to_dict()
        d["training_evidence_records"] = [r.to_dict() for r in self.training_evidence_records]
        return d

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> ModelingAgentShadowEvaluationResult:
        det_evals = []
        for e in d.get("deterministic_evaluations", ()):
            c_dict = e["candidate"]
            cand = ModelCandidate(
                candidate_id=c_dict["candidate_id"],
                learner_id=c_dict["learner_id"],
                task_type=TaskType(c_dict["task_type"]),
                hyperparameters=c_dict["hyperparameters"],
                preprocessing_recipe_digest=c_dict["preprocessing_recipe_digest"],
                seed=c_dict["seed"],
                search_origin=c_dict.get("search_origin", "baseline"),
                search_round=c_dict.get("search_round", 0),
                resource_request=c_dict.get("resource_request", {}),
                declared_complexity=c_dict.get("declared_complexity", 0.0),
            )
            det_evals.append(
                CandidateEvaluationRecord(
                    candidate=cand,
                    candidate_digest=e["candidate_digest"],
                    evaluation_digest=e["evaluation_digest"],
                    status=ModelingExperimentStatus(e["status"]),
                    failure_reason=e.get("failure_reason"),
                    primary_oof_metric=e.get("primary_oof_metric"),
                    per_fold_metrics=tuple(e.get("per_fold_metrics", ())),
                    fold_metric_std=e.get("fold_metric_std"),
                    fold_metric_variance=e.get("fold_metric_variance"),
                    declared_complexity=e.get("declared_complexity", 0.0),
                    peak_rss_bytes=e.get("peak_rss_bytes", 0),
                    total_fit_duration_sec=e.get("total_fit_duration_sec", 0.0),
                    fold_results=(),
                    oof_artifact=None,
                )
            )

        q_evals = []
        for e in d.get("qwen_evaluations", ()):
            c_dict = e["candidate"]
            cand = ModelCandidate(
                candidate_id=c_dict["candidate_id"],
                learner_id=c_dict["learner_id"],
                task_type=TaskType(c_dict["task_type"]),
                hyperparameters=c_dict["hyperparameters"],
                preprocessing_recipe_digest=c_dict["preprocessing_recipe_digest"],
                seed=c_dict["seed"],
                search_origin=c_dict.get("search_origin", "agent"),
                search_round=c_dict.get("search_round", 0),
                resource_request=c_dict.get("resource_request", {}),
                declared_complexity=c_dict.get("declared_complexity", 0.0),
            )
            q_evals.append(
                CandidateEvaluationRecord(
                    candidate=cand,
                    candidate_digest=e["candidate_digest"],
                    evaluation_digest=e["evaluation_digest"],
                    status=ModelingExperimentStatus(e["status"]),
                    failure_reason=e.get("failure_reason"),
                    primary_oof_metric=e.get("primary_oof_metric"),
                    per_fold_metrics=tuple(e.get("per_fold_metrics", ())),
                    fold_metric_std=e.get("fold_metric_std"),
                    fold_metric_variance=e.get("fold_metric_variance"),
                    declared_complexity=e.get("declared_complexity", 0.0),
                    peak_rss_bytes=e.get("peak_rss_bytes", 0),
                    total_fit_duration_sec=e.get("total_fit_duration_sec", 0.0),
                    fold_results=(),
                    oof_artifact=None,
                )
            )

        return cls(
            shadow_evaluation_digest=str(d["shadow_evaluation_digest"]),
            dataset_fingerprint=str(d["dataset_fingerprint"]),
            outer_train_fingerprint=str(d["outer_train_fingerprint"]),
            inner_cv_manifest_digest=str(d["inner_cv_manifest_digest"]),
            metric_name=str(d["metric_name"]),
            metric_direction=MetricDirection(str(d["metric_direction"])),
            budget=ShadowEvaluationBudget.from_dict(d["budget"]),
            deterministic_efficiency=ShadowEfficiencyView.from_dict(d["deterministic_efficiency"]),
            qwen_efficiency=ShadowEfficiencyView.from_dict(d["qwen_efficiency"]),
            deterministic_quality=ShadowCandidateQualityView.from_dict(d["deterministic_quality"]),
            qwen_quality=ShadowCandidateQualityView.from_dict(d["qwen_quality"]),
            comparison_summary=ShadowComparisonSummary.from_dict(d["comparison_summary"]),
            shadow_ledger=ModelingAgentShadowLedger.from_dict(d["shadow_ledger"]),
            training_evidence_records=tuple(
                ModelingAgentTrainingEvidenceRecord.from_dict(r)
                for r in d.get("training_evidence_records", ())
            ),
            deterministic_evaluations=tuple(det_evals),
            qwen_evaluations=tuple(q_evals),
            operational_telemetry=dict(d.get("operational_telemetry", {})),
            schema_version=str(d.get("schema_version", SHADOW_RESULT_SCHEMA_VERSION)),
        )

    @classmethod
    def from_json(cls, s: str) -> ModelingAgentShadowEvaluationResult:
        return cls.from_dict(json.loads(s))


# ============================================================================
# 6. Shadow Evaluator Harness
# ============================================================================

class ModelingAgentShadowEvaluator:
    """Development-only shadow evaluation harness comparing Deterministic and Qwen arms.

    CRITICAL INVARIANTS:
    1. SHADOW ONLY: Does NOT modify or participate in production AutoML winner selection.
    2. STRICT CUSTODY: Only outer_train data enters; outer_eval and holdout data raise SplitCustodyViolationError.
    3. MATCHED INNER-CV: Both arms evaluated using the identical fold splits and complete OOF reconstruction.
    4. ZERO EMPIRICAL LEAKAGE TO QWEN: Qwen never sees deterministic OOF scores or winners.
    5. HARD STOPS HALT: Hard scientific stops immediately halt shadow evaluation with zero fallback.
    """

    @classmethod
    def evaluate(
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
        shadow_budget: ShadowEvaluationBudget | None = None,
        capability_registry: LearnerCapabilityRegistry | None = None,
        qwen_provider: Any | None = None,
        deterministic_generator: Any | None = None,
        seed: int = 42,
        work_dir: Path | str | None = None,
        isolate_worker: bool = True,
        resource_policy: Any | None = None,
        **quarantine_kwargs: Any,
    ) -> ModelingAgentShadowEvaluationResult:
        """Executes matched shadow evaluation comparing Deterministic vs Qwen candidate generation."""
        # --------------------------------------------------------------------
        # 1. Strict Custody & Holdout Quarantine Gate
        # --------------------------------------------------------------------
        for k in (
            "outer_eval",
            "outer_eval_data",
            "outer_eval_targets",
            "outer_eval_row_ids",
            "holdout",
            "holdout_data",
            "holdout_labels",
            "holdout_targets",
            "holdout_row_ids",
        ):
            if k in quarantine_kwargs and quarantine_kwargs[k] is not None:
                raise SplitCustodyViolationError(
                    f"SPLIT_CUSTODY_VIOLATION: {k} must NEVER enter shadow evaluation context"
                )

        canonical_row_ids = tuple(str(rid) for rid in outer_train_row_ids)
        targets_list = list(outer_train_targets)
        n_rows = len(canonical_row_ids)
        if n_rows != len(targets_list):
            raise ValueError(f"Row count mismatch: {n_rows} row IDs vs {len(targets_list)} targets")

        if not preprocessing_survivors:
            raise ValueError("Shadow evaluation requires at least one Preprocessing Survivor")

        registry = capability_registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY
        effective_budget = shadow_budget or ShadowEvaluationBudget()

        # --------------------------------------------------------------------
        # 2. Matched Inner-CV Folds & Manifest Digest
        # --------------------------------------------------------------------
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

        # Enforce split custody on folds
        valid_outer_train_ids = set(canonical_row_ids)
        for fold in folds:
            for rid in fold.fold_train_row_ids:
                if rid not in valid_outer_train_ids:
                    raise SplitCustodyViolationError(
                        f"Row {rid!r} in fold_train does not belong to outer_train"
                    )
            for rid in fold.fold_val_row_ids:
                if rid not in valid_outer_train_ids:
                    raise SplitCustodyViolationError(
                        f"Row {rid!r} in fold_val does not belong to outer_train"
                    )

        inner_cv_manifest_digest = compute_inner_cv_manifest_digest(folds)
        survivors_digest = canonical_digest([s.program_digest for s in preprocessing_survivors])

        metric_name = task_spec.metric.metric_id if task_spec.metric else "default_metric"
        metric_direction = (
            task_spec.metric.direction
            if task_spec.metric and isinstance(task_spec.metric.direction, MetricDirection)
            else (
                MetricDirection(str(task_spec.metric.direction))
                if task_spec.metric
                else MetricDirection.MAXIMIZE
            )
        )

        # Determine Qwen runtime identity digest if available
        qwen_runtime_digest = None
        if qwen_provider is not None:
            client = getattr(qwen_provider, "client", None)
            if client is not None:
                qwen_runtime_digest = getattr(client, "runtime_identity_digest", None)
            if qwen_runtime_digest is None:
                qwen_runtime_digest = getattr(qwen_provider, "runtime_identity_digest", None)

        shadow_eval_digest = compute_shadow_evaluation_digest(
            dataset_fingerprint=dataset_fingerprint,
            outer_train_fingerprint=outer_train_fingerprint,
            inner_cv_manifest_digest=inner_cv_manifest_digest,
            survivors_digest=survivors_digest,
            metric_name=metric_name,
            metric_direction=metric_direction,
            resource_policy_summary={
                "memory_limit_bytes": effective_budget.memory_limit_bytes,
                "per_fit_timeout_sec": effective_budget.per_fit_timeout_sec,
            },
            deterministic_generator_version="vixana.v6.modeling-candidate-generator/1.0",
            qwen_runtime_identity_digest=qwen_runtime_digest,
            prompt_protocol_version=MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
            shadow_protocol_version=SHADOW_PROTOCOL_VERSION,
            shadow_budget_dict=effective_budget.to_dict(),
        )

        survivor_map = {s.program_digest: s for s in preprocessing_survivors}
        survivor_prog_id_map = {s.program.program_id: s for s in preprocessing_survivors}
        row_id_to_idx = {rid: i for i, rid in enumerate(canonical_row_ids)}

        # Preprocessing fold feature view cache: (survivor_digest, fold_idx) -> (train_view, val_view, pipe_digest)
        fold_view_cache: dict[tuple[str, int], tuple[MaterializedFeatureView, MaterializedFeatureView, str]] = {}

        def get_fold_feature_views(
            survivor: SurvivorRecipeDescriptor,
            fold: DevelopmentOOFFold,
        ) -> tuple[MaterializedFeatureView, MaterializedFeatureView, str]:
            cache_key = (survivor.program_digest, fold.fold_idx)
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

        # Shared evaluation ledger across both arms for safe cache deduplication
        shared_eval_ledger = ModelingExperimentLedger(ledger_id=f"shared_shadow_{shadow_eval_digest[:8]}")
        shadow_ledger = ModelingAgentShadowLedger(ledger_id=f"shadow_ledger_{shadow_eval_digest[:8]}")
        training_records: list[ModelingAgentTrainingEvidenceRecord] = []

        total_fits_attempted = 0
        operational_stats: dict[str, Any] = {
            "deterministic_wall_clock_sec": 0.0,
            "qwen_wall_clock_sec": 0.0,
            "qwen_requests_count": 0,
            "qwen_correction_requests_count": 0,
            "peak_rss_bytes": 0,
        }

        # --------------------------------------------------------------------
        # 3. ARM 1: Deterministic Candidate Generation
        # --------------------------------------------------------------------
        t0_det = time.perf_counter()
        if deterministic_generator is not None:
            det_candidates = tuple(
                deterministic_generator(
                    survivors=preprocessing_survivors,
                    task_type=task_spec.task_type,
                    registry=registry,
                    seed=seed,
                    max_candidates=effective_budget.max_unique_valid_candidates,
                )
            )
        else:
            det_candidates = DeterministicModelingCandidateGenerator.generate_candidates(
                preprocessing_survivors,
                task_spec.task_type,
                registry=registry,
                seed=seed,
                max_candidates=effective_budget.max_unique_valid_candidates,
            )
        operational_stats["deterministic_wall_clock_sec"] = time.perf_counter() - t0_det

        # --------------------------------------------------------------------
        # 4. ARM 2: Qwen Proposal Generation
        # --------------------------------------------------------------------
        qwen_proposals_raw: list[Any] = []
        qwen_candidates: list[ModelCandidate] = []
        qwen_requests_count = 0
        qwen_correction_requests = 0
        qwen_parse_valid_count = 0
        qwen_schema_valid_count = 0
        qwen_validator_accepted_count = 0
        qwen_duplicate_count = 0
        qwen_correction_count = 0
        qwen_successful_correction_count = 0
        qwen_exhausted_count = 0
        qwen_fallback_count = 0
        qwen_provider_failure_count = 0
        qwen_rejection_reasons: dict[str, int] = {}
        seen_qwen_semantic_digests: set[str] = set()

        # Build sanitized ModelingAgentContext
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
        spaces_proj: dict[str, Any] = {}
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

        agent_context = ModelingAgentContext(
            dataset_profile={
                "features": list(outer_train_data.keys()),
                "n_rows": n_rows,
            },
            survivors=tuple(preprocessing_survivors),
            task_type=task_spec.task_type,
            target_name=task_spec.target_column,
            metric_name=metric_name,
            metric_direction=metric_direction.value,
            available_learners=avail_learners_proj,
            hyperparameter_spaces=spaces_proj,
            budget_summary={
                "max_candidates": effective_budget.max_unique_valid_candidates,
                "max_proposals": effective_budget.max_proposals_requested,
            },
        )

        active_survivor_ids = tuple(s.program.program_id for s in preprocessing_survivors)

        t0_qwen = time.perf_counter()
        if qwen_provider is not None:
            cycle_idx = 0
            while (
                len(qwen_candidates) < effective_budget.max_unique_valid_candidates
                and len(qwen_proposals_raw) < effective_budget.max_proposals_requested
                and cycle_idx < effective_budget.max_proposals_requested
                and qwen_requests_count < effective_budget.max_qwen_requests
            ):
                cycle_idx += 1
                try:
                    result = qwen_provider.run_proposal_cycle(
                        context=agent_context,
                        active_survivor_ids=active_survivor_ids,
                        dataset_fingerprint=dataset_fingerprint,
                        target_name=task_spec.target_column,
                        deterministic_fallback_generator=None,  # No silent fallback inside shadow evaluator
                        max_rounds=min(
                            effective_budget.max_qwen_correction_rounds,
                            effective_budget.max_qwen_requests - qwen_requests_count,
                        ),
                    )
                except HardScientificStopError:
                    # Enforce Gate BM & Gate BN: Hard scientific stop must halt immediately
                    raise
                except Exception as exc:
                    if VerificationRecoveryPolicy.is_hard_stop(exc):
                        raise
                    qwen_provider_failure_count += 1
                    qwen_rejection_reasons[f"PROVIDER_ERROR_{type(exc).__name__}"] = (
                        qwen_rejection_reasons.get(f"PROVIDER_ERROR_{type(exc).__name__}", 0) + 1
                    )
                    break

                qwen_requests_count += result.requests_attempted
                if result.rounds_attempted > 1:
                    qwen_correction_requests += (result.rounds_attempted - 1)
                    qwen_correction_count += 1

                # Check for Hard Scientific Stop disposition
                if result.disposition == ProviderDisposition.HARD_STOP:
                    raise HardScientificStopError("HARD_SCIENTIFIC_STOP encountered in Qwen proposal cycle")

                if result.disposition == ProviderDisposition.CORRECTION_EXHAUSTED:
                    qwen_exhausted_count += 1
                    qwen_rejection_reasons["CORRECTION_ROUNDS_EXHAUSTED_MAX_3"] = (
                        qwen_rejection_reasons.get("CORRECTION_ROUNDS_EXHAUSTED_MAX_3", 0) + 1
                    )

                if result.disposition == ProviderDisposition.FALLBACK_REQUIRED:
                    qwen_fallback_count += 1

                if result.accepted_proposal is not None:
                    prop = result.accepted_proposal
                    qwen_proposals_raw.append(prop)
                    qwen_parse_valid_count += 1
                    qwen_schema_valid_count += 1
                    qwen_validator_accepted_count += 1

                    if result.rounds_attempted > 1:
                        qwen_successful_correction_count += 1

                    # Compute semantic proposal digest
                    sem_digest = compute_semantic_proposal_digest(
                        learner_id=prop.learner_id,
                        preprocessing_program_id=prop.preprocessing_program_id,
                        hyperparameters=prop.hyperparameters,
                        deterministic_seed=prop.deterministic_seed,
                    )

                    if sem_digest in seen_qwen_semantic_digests:
                        qwen_duplicate_count += 1
                        qwen_rejection_reasons["DUPLICATE_SEMANTIC_PROPOSAL"] = (
                            qwen_rejection_reasons.get("DUPLICATE_SEMANTIC_PROPOSAL", 0) + 1
                        )
                        continue

                    seen_qwen_semantic_digests.add(sem_digest)

                    # Resolve survivor recipe digest
                    matched_surv = survivor_prog_id_map.get(prop.preprocessing_program_id)
                    surv_digest = matched_surv.program_digest if matched_surv else prop.preprocessing_program_id

                    survivor_digest_map = {
                        s.program.program_id: s.program_digest for s in preprocessing_survivors
                    }
                    for s in preprocessing_survivors:
                        survivor_digest_map[s.program_digest] = s.program_digest

                    # Translate to ModelCandidate with server-side complexity derived by policy
                    model_cand = ProposalTranslator.translate_to_candidate(
                        proposal=prop,
                        task_type=task_spec.task_type,
                        survivor_digest_map=survivor_digest_map,
                        default_seed=seed + len(qwen_candidates),
                    )
                    qwen_candidates.append(model_cand)

                # Capture training evidence records from provider ledger
                if result.ledger is not None:
                    for rec in result.ledger.records:
                        prompt_dig = getattr(rec, "prompt_digest", None)
                        raw_resp_dig = getattr(rec, "raw_response_digest", None)
                        # Each cycle preserves generated artifacts in round order.
                        # A rejected first attempt must never inherit the corrected
                        # response's provenance; transport failures have no artifact.
                        artifact_index = rec.round_number - 1
                        if 0 <= artifact_index < len(result.raw_artifacts):
                            art = result.raw_artifacts[artifact_index]
                            prompt_dig = prompt_dig or getattr(art, "prompt_digest", None)
                            raw_resp_dig = raw_resp_dig or getattr(art, "raw_response_sha256", None)

                        training_records.append(
                            ModelingAgentTrainingEvidenceRecord(
                                task_id=dataset_fingerprint,
                                dataset_fingerprint=dataset_fingerprint,
                                context_summary={"n_rows": n_rows, "target": task_spec.target_column},
                                proposal=rec.raw_proposal if isinstance(rec.raw_proposal, (dict, str)) else dict(rec.raw_proposal or {}),
                                proposal_semantic_digest=rec.candidate_digest or canonical_digest(str(rec.raw_proposal)),
                                validation_status=rec.status.value if hasattr(rec.status, "value") else str(rec.status),
                                validation_result={"rejection_code": rec.rejection_code} if rec.rejection_code else None,
                                rejection_reason=rec.rejection_reason,
                                correction_trajectory=tuple(
                                    {"round": fb.round_number, "contract": fb.expected_contract}
                                    for fb in result.feedback_history
                                ),
                                compiler_status=None,
                                execution_status=None,
                                primary_oof_metric=None,
                                is_duplicate=(rec.status == ProposalLedgerStatus.DUPLICATE_REUSED),
                                source=ShadowCandidateSource.QWEN,
                                prompt_digest=prompt_dig,
                                raw_response_digest=raw_resp_dig,
                                runtime_identity_digest=qwen_runtime_digest,
                            )
                        )

        operational_stats["qwen_wall_clock_sec"] = time.perf_counter() - t0_qwen
        operational_stats["qwen_requests_count"] = qwen_requests_count
        operational_stats["qwen_correction_requests_count"] = qwen_correction_requests

        # --------------------------------------------------------------------
        # 5. Matched Scientific Candidate Evaluation Pipeline
        # --------------------------------------------------------------------
        def evaluate_candidate_list(
            candidates: Sequence[ModelCandidate],
            source: ShadowCandidateSource,
        ) -> tuple[list[CandidateEvaluationRecord], int]:
            nonlocal total_fits_attempted, shared_eval_ledger, shadow_ledger
            records: list[CandidateEvaluationRecord] = []
            fits_done = 0

            for cand in candidates:
                if len(records) >= effective_budget.max_physical_evaluations:
                    break

                cand_digest = cand.candidate_digest
                eval_digest = compute_evaluation_digest(
                    cand_digest,
                    dataset_fingerprint,
                    outer_train_fingerprint,
                    inner_cv_manifest_digest,
                    metric_name,
                    metric_direction,
                )

                sem_digest = compute_semantic_proposal_digest(
                    learner_id=cand.learner_id,
                    preprocessing_program_id=cand.preprocessing_recipe_digest,
                    hyperparameters=cand.hyperparameters,
                    deterministic_seed=cand.seed,
                )

                # Check Shared Ledger Cache for Safe Deduplication
                cached_rec = shared_eval_ledger.lookup(eval_digest)
                if cached_rec is not None:
                    # Cache Hit: Attribution to both sources with ZERO new fits!
                    reused_eval = CandidateEvaluationRecord(
                        candidate=cand,
                        candidate_digest=cand_digest,
                        evaluation_digest=eval_digest,
                        status=ModelingExperimentStatus.DUPLICATE_REUSED,
                        failure_reason=None,
                        primary_oof_metric=cached_rec.primary_oof_metric,
                        per_fold_metrics=cached_rec.per_fold_metrics,
                        fold_metric_std=(
                            float(np.std(cached_rec.per_fold_metrics))
                            if cached_rec.per_fold_metrics
                            else 0.0
                        ),
                        fold_metric_variance=(
                            float(np.var(cached_rec.per_fold_metrics))
                            if cached_rec.per_fold_metrics
                            else 0.0
                        ),
                        declared_complexity=cand.declared_complexity,
                        peak_rss_bytes=0,
                        total_fit_duration_sec=0.0,
                        fold_results=(),
                        oof_artifact=None,
                    )
                    records.append(reused_eval)

                    shadow_ledger = shadow_ledger.append(
                        ShadowLedgerEntry(
                            entry_id=f"entry_{source.value}_{len(shadow_ledger.entries) + 1}",
                            shadow_evaluation_digest=shadow_eval_digest,
                            source_arm=source,
                            candidate_semantic_digest=sem_digest,
                            candidate_digest=cand_digest,
                            evaluation_digest=eval_digest,
                            prompt_digest=None,
                            runtime_identity_digest=qwen_runtime_digest if source == ShadowCandidateSource.QWEN else None,
                            raw_response_digest=None,
                            validation_disposition="ACCEPTED",
                            compiler_disposition="ADMITTED",
                            execution_disposition="DUPLICATE_REUSED",
                            primary_oof_metric=cached_rec.primary_oof_metric,
                            fold_stability=reused_eval.fold_metric_std,
                            declared_complexity=cand.declared_complexity,
                            rejection_failure_reason=None,
                            operational_telemetry={"cache_hit": True, "fits_avoided": len(folds)},
                        )
                    )
                    continue

                # Preprocessing survivor verification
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
                    records.append(comp_rej)
                    shadow_ledger = shadow_ledger.append(
                        ShadowLedgerEntry(
                            entry_id=f"entry_{source.value}_{len(shadow_ledger.entries) + 1}",
                            shadow_evaluation_digest=shadow_eval_digest,
                            source_arm=source,
                            candidate_semantic_digest=sem_digest,
                            candidate_digest=cand_digest,
                            evaluation_digest=eval_digest,
                            prompt_digest=None,
                            runtime_identity_digest=qwen_runtime_digest if source == ShadowCandidateSource.QWEN else None,
                            raw_response_digest=None,
                            validation_disposition="ACCEPTED",
                            compiler_disposition="REJECTED",
                            execution_disposition=None,
                            primary_oof_metric=None,
                            fold_stability=None,
                            declared_complexity=cand.declared_complexity,
                            rejection_failure_reason=comp_rej.failure_reason,
                            operational_telemetry={},
                        )
                    )
                    continue

                # Compiler Admission Gate
                compiler = ModelingCompatibilityCompiler(registry=registry)
                learner_desc = registry.get(cand.learner_id)
                if learner_desc.availability_status != LearnerAvailabilityStatus.AVAILABLE:
                    comp_rej = CandidateEvaluationRecord(
                        candidate=cand,
                        candidate_digest=cand_digest,
                        evaluation_digest=eval_digest,
                        status=ModelingExperimentStatus.COMPILER_REJECTED,
                        failure_reason=f"Learner {cand.learner_id!r} is not available (STUB/UNAVAILABLE)",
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
                    records.append(comp_rej)
                    shadow_ledger = shadow_ledger.append(
                        ShadowLedgerEntry(
                            entry_id=f"entry_{source.value}_{len(shadow_ledger.entries) + 1}",
                            shadow_evaluation_digest=shadow_eval_digest,
                            source_arm=source,
                            candidate_semantic_digest=sem_digest,
                            candidate_digest=cand_digest,
                            evaluation_digest=eval_digest,
                            prompt_digest=None,
                            runtime_identity_digest=qwen_runtime_digest if source == ShadowCandidateSource.QWEN else None,
                            raw_response_digest=None,
                            validation_disposition="ACCEPTED",
                            compiler_disposition="REJECTED",
                            execution_disposition=None,
                            primary_oof_metric=None,
                            fold_stability=None,
                            declared_complexity=cand.declared_complexity,
                            rejection_failure_reason=comp_rej.failure_reason,
                            operational_telemetry={},
                        )
                    )
                    continue

                space = registry.get_hyperparameter_space(cand.learner_id)
                try:
                    space.validate_parameters(cand.hyperparameters)
                except Exception as exc:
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
                    records.append(comp_rej)
                    shadow_ledger = shadow_ledger.append(
                        ShadowLedgerEntry(
                            entry_id=f"entry_{source.value}_{len(shadow_ledger.entries) + 1}",
                            shadow_evaluation_digest=shadow_eval_digest,
                            source_arm=source,
                            candidate_semantic_digest=sem_digest,
                            candidate_digest=cand_digest,
                            evaluation_digest=eval_digest,
                            prompt_digest=None,
                            runtime_identity_digest=qwen_runtime_digest if source == ShadowCandidateSource.QWEN else None,
                            raw_response_digest=None,
                            validation_disposition="ACCEPTED",
                            compiler_disposition="REJECTED",
                            execution_disposition=None,
                            primary_oof_metric=None,
                            fold_stability=None,
                            declared_complexity=cand.declared_complexity,
                            rejection_failure_reason=comp_rej.failure_reason,
                            operational_telemetry={},
                        )
                    )
                    continue

                # Program compilation
                prog = cand.to_modeling_program(metric_contract=metric_name)

                # Physical Model Fitting over Inner-CV Folds
                fold_artifacts: list[FoldModelPredictionArtifact] = []
                fold_metrics: list[float] = []
                cand_failed = False
                fail_status = ModelingExperimentStatus.COMPLETED
                fail_reason = None
                max_cand_rss = 0
                total_cand_fit_duration = 0.0

                for fold in folds:
                    if fits_done >= effective_budget.max_fits:
                        cand_failed = True
                        fail_status = ModelingExperimentStatus.RESOURCE_REJECTED
                        fail_reason = f"Max fits budget per source ({effective_budget.max_fits}) exceeded"
                        break

                    try:
                        train_view, val_view, pipe_digest = get_fold_feature_views(survivor, fold)
                    except Exception as exc:
                        cand_failed = True
                        fail_status = ModelingExperimentStatus.FIT_FAILED
                        fail_reason = f"Preprocessing fold failure: {exc}"
                        break

                    fold_train_y = [targets_list[row_id_to_idx[r]] for r in fold.fold_train_row_ids]
                    fold_val_y = [targets_list[row_id_to_idx[r]] for r in fold.fold_val_row_ids]

                    total_fits_attempted += 1
                    fits_done += 1
                    t0 = time.perf_counter()

                    try:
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
                        )
                        t_fit = time.perf_counter() - t0
                        total_cand_fit_duration += t_fit

                        fit_telemetry = fitted_model.execution_telemetry
                        fold_rss = fit_telemetry.get("peak_rss_bytes", 0)
                        if fold_rss > max_cand_rss:
                            max_cand_rss = fold_rss
                        if fold_rss > operational_stats["peak_rss_bytes"]:
                            operational_stats["peak_rss_bytes"] = fold_rss

                        if effective_budget.memory_limit_bytes > 0 and fold_rss > effective_budget.memory_limit_bytes:
                            cand_failed = True
                            fail_status = ModelingExperimentStatus.RESOURCE_REJECTED
                            fail_reason = f"Peak RSS ({fold_rss}B) exceeded limit ({effective_budget.memory_limit_bytes}B)"
                            break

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

                        if task_spec.task_type is TaskType.REGRESSION:
                            f_preds = np.array([p[0] for p in fold_art.predictions], dtype=np.float64)
                        else:
                            if metric_name == "roc_auc":
                                f_preds = np.array(
                                    [p[1] if len(p) >= 2 else p[0] for p in fold_art.predictions],
                                    dtype=np.float64,
                                )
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
                        cand_failed = True
                        fail_status = ModelingExperimentStatus.RESOURCE_REJECTED
                        fail_reason = str(exc)
                        break
                    except ModelingExecutionError as exc:
                        cand_failed = True
                        fail_status = ModelingExperimentStatus.FIT_FAILED
                        fail_reason = str(exc)
                        break
                    except Exception as exc:
                        cand_failed = True
                        fail_status = ModelingExperimentStatus.FIT_FAILED
                        fail_reason = f"Unexpected model fitting exception: {exc}"
                        break

                if cand_failed:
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
                    records.append(cand_eval)
                    shadow_ledger = shadow_ledger.append(
                        ShadowLedgerEntry(
                            entry_id=f"entry_{source.value}_{len(shadow_ledger.entries) + 1}",
                            shadow_evaluation_digest=shadow_eval_digest,
                            source_arm=source,
                            candidate_semantic_digest=sem_digest,
                            candidate_digest=cand_digest,
                            evaluation_digest=eval_digest,
                            prompt_digest=None,
                            runtime_identity_digest=qwen_runtime_digest if source == ShadowCandidateSource.QWEN else None,
                            raw_response_digest=None,
                            validation_disposition="ACCEPTED",
                            compiler_disposition="ADMITTED",
                            execution_disposition=fail_status.value,
                            primary_oof_metric=None,
                            fold_stability=None,
                            declared_complexity=cand.declared_complexity,
                            rejection_failure_reason=fail_reason,
                            operational_telemetry={"peak_rss_bytes": max_cand_rss, "duration_sec": total_cand_fit_duration},
                        )
                    )
                    continue

                # Reconstruct Complete Out-Of-Fold (OOF) Prediction Vector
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
                    records.append(cand_eval)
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
                    records.append(cand_eval)
                    continue

                fold_std = float(np.std(fold_metrics)) if fold_metrics else 0.0
                fold_var = float(np.var(fold_metrics)) if fold_metrics else 0.0

                success_eval = CandidateEvaluationRecord(
                    candidate=cand,
                    candidate_digest=cand_digest,
                    evaluation_digest=eval_digest,
                    status=ModelingExperimentStatus.COMPLETED,
                    failure_reason=None,
                    primary_oof_metric=primary_oof_metric,
                    per_fold_metrics=tuple(fold_metrics),
                    fold_metric_std=fold_std,
                    fold_metric_variance=fold_var,
                    declared_complexity=cand.declared_complexity,
                    peak_rss_bytes=max_cand_rss,
                    total_fit_duration_sec=total_cand_fit_duration,
                    fold_results=tuple(fold_artifacts),
                    oof_artifact=oof_art,
                )
                records.append(success_eval)

                # Store in shared ledger for deduplication
                exp_rec = ModelingExperimentRecord(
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
                    operational_telemetry={"peak_rss_bytes": max_cand_rss, "duration_sec": total_cand_fit_duration},
                )
                shared_eval_ledger = shared_eval_ledger.append(exp_rec)

                # Store in shadow ledger
                shadow_ledger = shadow_ledger.append(
                    ShadowLedgerEntry(
                        entry_id=f"entry_{source.value}_{len(shadow_ledger.entries) + 1}",
                        shadow_evaluation_digest=shadow_eval_digest,
                        source_arm=source,
                        candidate_semantic_digest=sem_digest,
                        candidate_digest=cand_digest,
                        evaluation_digest=eval_digest,
                        prompt_digest=None,
                        runtime_identity_digest=qwen_runtime_digest if source == ShadowCandidateSource.QWEN else None,
                        raw_response_digest=None,
                        validation_disposition="ACCEPTED",
                        compiler_disposition="ADMITTED",
                        execution_disposition="COMPLETED",
                        primary_oof_metric=primary_oof_metric,
                        fold_stability=fold_std,
                        declared_complexity=cand.declared_complexity,
                        rejection_failure_reason=None,
                        operational_telemetry={"peak_rss_bytes": max_cand_rss, "duration_sec": total_cand_fit_duration},
                    )
                )

            return records, fits_done

        # Evaluate Deterministic Candidates
        det_evaluations, det_fits = evaluate_candidate_list(det_candidates, ShadowCandidateSource.DETERMINISTIC)

        # Evaluate Qwen Candidates (leveraging shared cache for shared candidates)
        qwen_evaluations, qwen_fits = evaluate_candidate_list(qwen_candidates, ShadowCandidateSource.QWEN)

        # --------------------------------------------------------------------
        # 6. Compute View A: End-to-End Efficiency
        # --------------------------------------------------------------------
        # Deterministic View A:
        det_comp_admitted = sum(1 for e in det_evaluations if e.status in (ModelingExperimentStatus.COMPLETED, ModelingExperimentStatus.DUPLICATE_REUSED))
        det_efficiency = ShadowEfficiencyView(
            proposals_requested=len(det_candidates),
            responses_received=len(det_candidates),
            parse_valid_rate=1.0,
            schema_valid_rate=1.0,
            validator_acceptance_rate=1.0,
            compiler_admission_rate=float(det_comp_admitted / len(det_candidates)) if det_candidates else 1.0,
            correction_rate=0.0,
            successful_correction_rate=0.0,
            correction_exhaustion_rate=0.0,
            duplicate_rate=0.0,
            unique_semantic_proposal_rate=1.0,
            fallback_rate=0.0,
            provider_failure_rate=0.0,
            rejection_reason_counts={},
        )

        # Qwen View A:
        total_qwen_resp = len(qwen_proposals_raw)
        qwen_comp_admitted = sum(1 for e in qwen_evaluations if e.status in (ModelingExperimentStatus.COMPLETED, ModelingExperimentStatus.DUPLICATE_REUSED))
        qwen_efficiency = ShadowEfficiencyView(
            proposals_requested=max(1, len(qwen_proposals_raw)),
            responses_received=total_qwen_resp,
            parse_valid_rate=float(qwen_parse_valid_count / total_qwen_resp) if total_qwen_resp > 0 else 0.0,
            schema_valid_rate=float(qwen_schema_valid_count / total_qwen_resp) if total_qwen_resp > 0 else 0.0,
            validator_acceptance_rate=float(qwen_validator_accepted_count / total_qwen_resp) if total_qwen_resp > 0 else 0.0,
            compiler_admission_rate=float(qwen_comp_admitted / len(qwen_candidates)) if qwen_candidates else 0.0,
            correction_rate=float(qwen_correction_count / max(1, total_qwen_resp)),
            successful_correction_rate=float(qwen_successful_correction_count / max(1, qwen_correction_count)) if qwen_correction_count > 0 else 0.0,
            correction_exhaustion_rate=float(qwen_exhausted_count / max(1, qwen_correction_count)) if qwen_correction_count > 0 else 0.0,
            duplicate_rate=float(qwen_duplicate_count / max(1, total_qwen_resp)),
            unique_semantic_proposal_rate=float(len(seen_qwen_semantic_digests) / max(1, total_qwen_resp)),
            fallback_rate=float(qwen_fallback_count / max(1, total_qwen_resp)),
            provider_failure_rate=float(qwen_provider_failure_count / max(1, qwen_requests_count)) if qwen_requests_count > 0 else 0.0,
            rejection_reason_counts=qwen_rejection_reasons,
        )

        # --------------------------------------------------------------------
        # 7. Compute View B: Accepted-Candidate Quality
        # --------------------------------------------------------------------
        def compute_quality_view(
            evaluations: Sequence[CandidateEvaluationRecord],
        ) -> ShadowCandidateQualityView:
            valid_evals = [
                e for e in evaluations
                if e.primary_oof_metric is not None and math.isfinite(e.primary_oof_metric)
            ]
            if not valid_evals:
                return ShadowCandidateQualityView(
                    evaluated_candidates_count=len(evaluations),
                    best_complete_oof_score=None,
                    median_complete_oof_score=None,
                    mean_complete_oof_score=None,
                    score_distribution=(),
                    fold_stability_mean_std=None,
                    best_candidate_per_learner={},
                    best_candidate_per_survivor={},
                    learner_family_coverage={},
                    preprocessing_survivor_coverage={},
                    learner_x_preprocessing_coverage={},
                )

            scores = [e.primary_oof_metric for e in valid_evals if e.primary_oof_metric is not None]
            stds = [e.fold_metric_std for e in valid_evals if e.fold_metric_std is not None]

            if metric_direction == MetricDirection.MAXIMIZE:
                best_score = max(scores)
            else:
                best_score = min(scores)

            median_score = float(np.median(scores))
            mean_score = float(np.mean(scores))
            sorted_scores = tuple(sorted(scores, reverse=(metric_direction == MetricDirection.MAXIMIZE)))
            mean_std = float(np.mean(stds)) if stds else None

            best_per_learner: dict[str, float] = {}
            best_per_survivor: dict[str, float] = {}
            learner_cov: dict[str, int] = {}
            survivor_cov: dict[str, int] = {}
            pair_cov: dict[str, int] = {}

            for e in valid_evals:
                lid = e.candidate.learner_id
                sid = e.candidate.preprocessing_recipe_digest
                pair_key = f"{lid}::{sid[:16]}"
                s = e.primary_oof_metric

                learner_cov[lid] = learner_cov.get(lid, 0) + 1
                survivor_cov[sid] = survivor_cov.get(sid, 0) + 1
                pair_cov[pair_key] = pair_cov.get(pair_key, 0) + 1

                if s is not None:
                    if lid not in best_per_learner:
                        best_per_learner[lid] = s
                    else:
                        best_per_learner[lid] = (
                            max(best_per_learner[lid], s)
                            if metric_direction == MetricDirection.MAXIMIZE
                            else min(best_per_learner[lid], s)
                        )

                    if sid not in best_per_survivor:
                        best_per_survivor[sid] = s
                    else:
                        best_per_survivor[sid] = (
                            max(best_per_survivor[sid], s)
                            if metric_direction == MetricDirection.MAXIMIZE
                            else min(best_per_survivor[sid], s)
                        )

            return ShadowCandidateQualityView(
                evaluated_candidates_count=len(valid_evals),
                best_complete_oof_score=best_score,
                median_complete_oof_score=median_score,
                mean_complete_oof_score=mean_score,
                score_distribution=sorted_scores,
                fold_stability_mean_std=mean_std,
                best_candidate_per_learner=best_per_learner,
                best_candidate_per_survivor=best_per_survivor,
                learner_family_coverage=learner_cov,
                preprocessing_survivor_coverage=survivor_cov,
                learner_x_preprocessing_coverage=pair_cov,
            )

        det_quality = compute_quality_view(det_evaluations)
        qwen_quality = compute_quality_view(qwen_evaluations)

        # --------------------------------------------------------------------
        # 8. Unique Contribution Analysis & Comparative Summary
        # --------------------------------------------------------------------
        det_digests = {e.candidate_digest: e for e in det_evaluations}
        qwen_digests = {e.candidate_digest: e for e in qwen_evaluations}

        shared_keys = set(det_digests.keys()) & set(qwen_digests.keys())
        det_unique_keys = set(det_digests.keys()) - set(qwen_digests.keys())
        qwen_unique_keys = set(qwen_digests.keys()) - set(det_digests.keys())

        qwen_unique_evals = [qwen_digests[k] for k in qwen_unique_keys]
        qwen_unique_compiled = [
            e for e in qwen_unique_evals
            if e.status in (ModelingExperimentStatus.COMPLETED, ModelingExperimentStatus.DUPLICATE_REUSED)
        ]
        qwen_unique_executed = [
            e for e in qwen_unique_evals
            if e.primary_oof_metric is not None and math.isfinite(e.primary_oof_metric)
        ]

        # Compute Directional Best-Score Delta
        q_best = qwen_quality.best_complete_oof_score
        d_best = det_quality.best_complete_oof_score
        delta: float | None = None
        qwen_exceeded_best = False

        if q_best is not None and d_best is not None:
            if metric_direction == MetricDirection.MAXIMIZE:
                delta = q_best - d_best
            else:
                delta = d_best - q_best
            qwen_exceeded_best = delta > 0.0

        det_learners = {e.candidate.learner_id for e in det_evaluations}
        qwen_learners = {e.candidate.learner_id for e in qwen_evaluations}
        novel_learners = tuple(sorted(qwen_learners - det_learners))

        det_pairs = {
            f"{e.candidate.learner_id}::{e.candidate.preprocessing_recipe_digest[:16]}"
            for e in det_evaluations
        }
        qwen_pairs = {
            f"{e.candidate.learner_id}::{e.candidate.preprocessing_recipe_digest[:16]}"
            for e in qwen_evaluations
        }
        novel_pairs = tuple(sorted(qwen_pairs - det_pairs))

        comparison_summary = ShadowComparisonSummary(
            qwen_best_score=q_best,
            deterministic_best_score=d_best,
            directional_best_score_delta=delta,
            shared_candidate_count=len(shared_keys),
            deterministic_unique_count=len(det_unique_keys),
            qwen_unique_count=len(qwen_unique_keys),
            qwen_unique_compiled_count=len(qwen_unique_compiled),
            qwen_unique_executed_count=len(qwen_unique_executed),
            qwen_unique_exceeded_deterministic_best=qwen_exceeded_best,
            novel_learners_explored_by_qwen=novel_learners,
            novel_pairs_explored_by_qwen=novel_pairs,
        )

        return ModelingAgentShadowEvaluationResult(
            shadow_evaluation_digest=shadow_eval_digest,
            dataset_fingerprint=dataset_fingerprint,
            outer_train_fingerprint=outer_train_fingerprint,
            inner_cv_manifest_digest=inner_cv_manifest_digest,
            metric_name=metric_name,
            metric_direction=metric_direction,
            budget=effective_budget,
            deterministic_efficiency=det_efficiency,
            qwen_efficiency=qwen_efficiency,
            deterministic_quality=det_quality,
            qwen_quality=qwen_quality,
            comparison_summary=comparison_summary,
            shadow_ledger=shadow_ledger,
            training_evidence_records=tuple(training_records),
            deterministic_evaluations=tuple(det_evaluations),
            qwen_evaluations=tuple(qwen_evaluations),
            operational_telemetry=operational_stats,
        )
