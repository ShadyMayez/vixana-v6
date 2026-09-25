"""Immutable Gate 6 experiment, evidence, and program contracts.

This module grants no execution authority.  It defines the identities that the
Gate 6 authorization and evidence layers validate before any future real work.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from .canonical import canonical_digest


GATE6_SCHEMA_VERSION = "vixana.v6.gate6/1.0"
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


def require_digest(value: str, field_name: str) -> None:
    if _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


def require_identity(value: str, field_name: str) -> None:
    if not value.strip():
        raise ValueError(f"{field_name} is required")


def require_unique(values: tuple[object, ...], field_name: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"{field_name} must be unique")


class ExperimentalTier(str, Enum):
    ADAPTER_RUNTIME_SMOKE = "TIER_A"
    DETERMINISTIC_DEVELOPMENT = "TIER_B"
    FEATURE_SEARCH_ABLATION = "TIER_C"
    HISTORICAL_REGRESSION = "TIER_D"
    LOCKED_PROSPECTIVE = "TIER_E"


class DatasetRole(str, Enum):
    PORTFOLIO_MINING = "PORTFOLIO_MINING"
    DEVELOPMENT = "DEVELOPMENT"
    HISTORICAL_REGRESSION = "HISTORICAL_REGRESSION"
    LOCKED_EVALUATION = "LOCKED_EVALUATION"


class ContaminationState(str, Enum):
    PRISTINE = "PRISTINE"
    METADATA_EXPOSED = "METADATA_EXPOSED"
    DEVELOPMENT_EXPOSED = "DEVELOPMENT_EXPOSED"
    PROTECTED_ACCESSED = "PROTECTED_ACCESSED"
    CONTAMINATED = "CONTAMINATED"


CONTAMINATION_ORDER = {
    ContaminationState.PRISTINE: 0,
    ContaminationState.METADATA_EXPOSED: 1,
    ContaminationState.DEVELOPMENT_EXPOSED: 2,
    ContaminationState.PROTECTED_ACCESSED: 3,
    ContaminationState.CONTAMINATED: 4,
}


class ClaimScope(str, Enum):
    ENGINEERING_ONLY = "ENGINEERING_ONLY"
    OPERATIONAL_RUNTIME = "OPERATIONAL_RUNTIME"
    DEVELOPMENT_ONLY = "DEVELOPMENT_ONLY"
    HISTORICAL_REGRESSION = "HISTORICAL_REGRESSION"
    PROTECTED_SCIENTIFIC = "PROTECTED_SCIENTIFIC"
    ROLLOUT_REVIEW = "ROLLOUT_REVIEW"


class Gate6EngineeringState(str, Enum):
    NOT_STARTED = "NOT_STARTED"
    ARCHITECTURE_FROZEN = "ARCHITECTURE_FROZEN"
    HARNESS_IMPLEMENTED_UNVERIFIED = "HARNESS_IMPLEMENTED_UNVERIFIED"
    HARNESS_VERIFIED_SCRIPTED = "HARNESS_VERIFIED_SCRIPTED"


class Gate6OverallState(str, Enum):
    IN_PROGRESS = "IN_PROGRESS"
    VERIFIED = "VERIFIED"


class ExperimentLifecycleState(str, Enum):
    DRAFT = "DRAFT"
    PREREGISTERED = "PREREGISTERED"
    AUTHORIZED = "AUTHORIZED"
    COMMITTED = "COMMITTED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    REQUEST_REFUSED = "REQUEST_REFUSED"


class WorkloadValidity(str, Enum):
    VALID = "VALID"
    PARTIAL_VALID = "PARTIAL_VALID"
    INVALID = "INVALID"


class StopReason(str, Enum):
    COMPLETED_PLANNED_WORK = "COMPLETED_PLANNED_WORK"
    COMPLETED_EARLY = "COMPLETED_EARLY"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    CANCELLED = "CANCELLED"
    EXECUTION_FAILURE = "EXECUTION_FAILURE"
    INTEGRITY_FAILURE = "INTEGRITY_FAILURE"


class ProtectedAccess(str, Enum):
    NONE = "NONE"
    PROMOTION = "PROMOTION"
    TERMINAL = "TERMINAL"


class ProgramQuestionRequirement(str, Enum):
    REQUIRED = "REQUIRED"
    REQUIRED_SEPARATE_AUTHORIZATION = "REQUIRED_SEPARATE_AUTHORIZATION"
    EXPLICITLY_OUT_OF_SCOPE = "EXPLICITLY_OUT_OF_SCOPE"


class ProposalStatus(str, Enum):
    PROPOSED_UNAUTHORIZED = "PROPOSED_UNAUTHORIZED"


@dataclass(frozen=True, slots=True)
class ExperimentSpecification:
    experiment_id: str
    specification_version: str
    tier: ExperimentalTier
    hypothesis: str
    dataset_role: DatasetRole
    task_manifest_ids: tuple[str, ...]
    split_manifest_ids: tuple[str, ...]
    architecture_identities: tuple[str, ...]
    policy_identities: tuple[tuple[str, str], ...]
    statistical_plan_digest: str
    resource_policy_digest: str
    permitted_claims: tuple[str, ...]
    forbidden_downstream_uses: tuple[str, ...]
    comparability_group: str
    scientific_evidence: bool
    supersedes_specification_digest: str | None = None
    comparability_break: bool = False
    schema_version: str = GATE6_SCHEMA_VERSION

    def __post_init__(self) -> None:
        for value, name in (
            (self.experiment_id, "experiment_id"),
            (self.specification_version, "specification_version"),
            (self.hypothesis, "hypothesis"),
            (self.comparability_group, "comparability_group"),
        ):
            require_identity(value, name)
        for values, name in (
            (self.task_manifest_ids, "task_manifest_ids"),
            (self.split_manifest_ids, "split_manifest_ids"),
            (self.architecture_identities, "architecture_identities"),
            (self.permitted_claims, "permitted_claims"),
            (self.forbidden_downstream_uses, "forbidden_downstream_uses"),
        ):
            if not values:
                raise ValueError(f"{name} cannot be empty")
            require_unique(values, name)
        if len(self.task_manifest_ids) != len(self.split_manifest_ids):
            raise ValueError("each task requires one exact split manifest")
        policy_names = tuple(name for name, _identity in self.policy_identities)
        require_unique(policy_names, "policy names")
        for _name, identity in self.policy_identities:
            require_identity(identity, "policy identity")
        require_digest(self.statistical_plan_digest, "statistical_plan_digest")
        require_digest(self.resource_policy_digest, "resource_policy_digest")
        if self.supersedes_specification_digest is not None:
            require_digest(
                self.supersedes_specification_digest,
                "supersedes_specification_digest",
            )
        if self.tier is ExperimentalTier.ADAPTER_RUNTIME_SMOKE:
            if self.scientific_evidence:
                raise ValueError("Tier A smoke cannot be scientific evidence")
            if self.dataset_role is not DatasetRole.DEVELOPMENT:
                raise ValueError("Tier A smoke requires a development-role dataset")
        if self.tier is ExperimentalTier.LOCKED_PROSPECTIVE:
            if self.dataset_role is not DatasetRole.LOCKED_EVALUATION:
                raise ValueError("Tier E requires LOCKED_EVALUATION role")
        elif self.dataset_role is DatasetRole.LOCKED_EVALUATION:
            raise ValueError("only Tier E may name LOCKED_EVALUATION tasks")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class Gate6ProgramSpecification:
    program_id: str
    program_version: str
    required_tiers: tuple[ExperimentalTier, ...]
    required_experiment_digests: tuple[str, ...]
    live_ollama_requirement: ProgramQuestionRequirement
    rollout_transition: tuple[str, str]
    closure_review_version: str
    permitted_final_claims: tuple[str, ...]
    supersedes_program_digest: str | None = None
    supersession_reason: str | None = None
    schema_version: str = "vixana.v6.gate6-program/1.0"

    def __post_init__(self) -> None:
        require_identity(self.program_id, "program_id")
        require_identity(self.program_version, "program_version")
        require_identity(self.closure_review_version, "closure_review_version")
        if not self.required_tiers:
            raise ValueError("Gate 6 program must require at least one tier")
        require_unique(self.required_tiers, "required_tiers")
        for digest in self.required_experiment_digests:
            require_digest(digest, "required_experiment_digest")
        require_unique(self.required_experiment_digests, "required experiments")
        if len(self.rollout_transition) != 2 or any(
            not value.strip() for value in self.rollout_transition
        ):
            raise ValueError("rollout transition requires exact from/to identities")
        if not self.permitted_final_claims:
            raise ValueError("program must bind permitted final claims")
        require_unique(self.permitted_final_claims, "permitted_final_claims")
        if self.supersedes_program_digest is None:
            if self.supersession_reason is not None:
                raise ValueError("initial program cannot carry a supersession reason")
        else:
            require_digest(self.supersedes_program_digest, "supersedes_program_digest")
            require_identity(self.supersession_reason or "", "supersession_reason")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class TypedObjectiveOutcome:
    experiment_class: str
    outcome_code: str
    evidence_digests: tuple[str, ...]

    def __post_init__(self) -> None:
        require_identity(self.experiment_class, "experiment_class")
        require_identity(self.outcome_code, "outcome_code")
        for digest in self.evidence_digests:
            require_digest(digest, "objective evidence digest")


@dataclass(frozen=True, slots=True)
class ExperimentResultStatus:
    lifecycle_state: ExperimentLifecycleState
    validity: WorkloadValidity | None
    stop_reason: StopReason | None
    objective_outcome: TypedObjectiveOutcome | None
    claim_scope: ClaimScope
    scientific_evidence: bool

    def __post_init__(self) -> None:
        terminal = self.lifecycle_state in {
            ExperimentLifecycleState.COMPLETED,
            ExperimentLifecycleState.FAILED,
            ExperimentLifecycleState.CANCELLED,
        }
        if terminal and (self.validity is None or self.stop_reason is None):
            raise ValueError("terminal experiment status requires validity and stop reason")
        if not terminal and any(
            value is not None
            for value in (self.validity, self.stop_reason, self.objective_outcome)
        ):
            raise ValueError("non-terminal status cannot carry terminal result fields")
        if self.claim_scope in {
            ClaimScope.ENGINEERING_ONLY,
            ClaimScope.OPERATIONAL_RUNTIME,
        } and self.scientific_evidence:
            raise ValueError("engineering/runtime results cannot claim scientific evidence")


@dataclass(frozen=True, slots=True)
class ProposedWorkload:
    workload_id: str
    experiment_specification_digest: str
    proposal_status: ProposalStatus
    planned_fit_ids: tuple[str, ...]
    retry_slots: int
    cpu_threads: int
    process_tree_memory_threshold_mib: int
    per_fit_wall_seconds: int
    batch_wall_seconds: int
    network_allowed: bool
    protected_access: ProtectedAccess
    scientific_evidence: bool
    deployable: bool
    schema_version: str = "vixana.v6.proposed-workload/1.0"

    def __post_init__(self) -> None:
        require_identity(self.workload_id, "workload_id")
        require_digest(
            self.experiment_specification_digest,
            "experiment_specification_digest",
        )
        if not self.planned_fit_ids:
            raise ValueError("proposed workload requires exact planned fits")
        require_unique(self.planned_fit_ids, "planned_fit_ids")
        if self.retry_slots < 0:
            raise ValueError("retry slots cannot be negative")
        if min(
            self.cpu_threads,
            self.process_tree_memory_threshold_mib,
            self.per_fit_wall_seconds,
            self.batch_wall_seconds,
        ) <= 0:
            raise ValueError("proposed workload resources must be positive")
        if self.batch_wall_seconds < self.per_fit_wall_seconds:
            raise ValueError("batch wall time cannot be smaller than one fit limit")
        if self.proposal_status is not ProposalStatus.PROPOSED_UNAUTHORIZED:
            raise ValueError("Gate 6 proposals are non-executable by construction")
        if self.network_allowed or self.protected_access is not ProtectedAccess.NONE:
            raise ValueError("initial Tier A proposal forbids network and protected access")
        if self.scientific_evidence or self.deployable:
            raise ValueError("Tier A proposal is non-scientific and non-deployable")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    @property
    def executable(self) -> bool:
        return False
