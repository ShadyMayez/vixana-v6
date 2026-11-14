"""Immutable Gate 5 migration, admission, and architecture identity contracts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, ClassVar, Mapping

from .authorization import WorkloadKind
from .canonical import canonical_digest, to_primitive
from .policies import VersionedPolicy


GATE5_SCHEMA_VERSION = "vixana.v6.gate5/1.0"
ARCHITECTURE_STATUS_SCHEMA_VERSION = "vixana.architecture-status/1.0"
V6_STATUS_SCHEMA_VERSION = "vixana.v6.status/1.0"
DISPATCH_PLAN_SCHEMA_VERSION = "vixana.v6.dispatch-plan/1.0"
MIGRATION_RECEIPT_SCHEMA_VERSION = "vixana.v6.migration-receipt/1.0"
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


def _validate_policy_custody(identity: str, digest: str) -> None:
    if not identity.startswith("migration:"):
        raise ValueError("migration policy identity is malformed")
    if _SHA256_RE.fullmatch(digest) is None:
        raise ValueError("migration policy digest is malformed")
    if identity.rsplit(":", 1)[-1] != digest:
        raise ValueError("migration policy identity and digest differ")


class RolloutState(str, Enum):
    V5_DEFAULT_V6_DISABLED = "V5_DEFAULT_V6_DISABLED"
    V5_DEFAULT_V6_OPT_IN = "V5_DEFAULT_V6_OPT_IN"
    V6_DEFAULT_V5_AVAILABLE = "V6_DEFAULT_V5_AVAILABLE"


class InFlightRule(str, Enum):
    ALLOW_ADMITTED_TO_FINISH = "ALLOW_ADMITTED_TO_FINISH"
    CANCEL_ADMITTED = "CANCEL_ADMITTED"


class RequestModeSource(str, Enum):
    OMITTED = "OMITTED"
    EXPLICIT = "EXPLICIT"


class ExecutionLocation(str, Enum):
    LOCAL_BACKEND = "LOCAL_BACKEND"
    SESSION_CONTAINER = "SESSION_CONTAINER"


class AdmissionDecisionCode(str, Enum):
    ADMITTED = "ADMITTED"
    REFUSED_INVALID_REQUEST = "REFUSED_INVALID_REQUEST"
    REFUSED_DISABLED = "REFUSED_DISABLED"
    REFUSED_NOT_OPTED_IN = "REFUSED_NOT_OPTED_IN"
    REFUSED_UNSUPPORTED_ARCHITECTURE = "REFUSED_UNSUPPORTED_ARCHITECTURE"
    REFUSED_UNSUPPORTED_TASK = "REFUSED_UNSUPPORTED_TASK"
    REFUSED_INCOMPATIBLE_INPUT = "REFUSED_INCOMPATIBLE_INPUT"
    REFUSED_POLICY_MISMATCH = "REFUSED_POLICY_MISMATCH"
    REFUSED_AUTHORIZATION = "REFUSED_AUTHORIZATION"
    REFUSED_CAPABILITY_UNAVAILABLE = "REFUSED_CAPABILITY_UNAVAILABLE"


class RefusalCategory(str, Enum):
    NONE = "NONE"
    REQUEST_CONTRACT = "REQUEST_CONTRACT"
    OPERATIONAL = "OPERATIONAL"


class MigrationEventType(str, Enum):
    REQUEST_REFUSED = "REQUEST_REFUSED"
    ADMISSION_COMMITTED = "ADMISSION_COMMITTED"
    DISPATCH_VERIFIED = "DISPATCH_VERIFIED"
    ADAPTER_STARTED = "ADAPTER_STARTED"
    RUN_FAILED = "RUN_FAILED"
    RUN_COMPLETED = "RUN_COMPLETED"
    RUN_COMPLETED_DEGRADED = "RUN_COMPLETED_DEGRADED"
    RUN_INCOMPLETE_FINALIZATION = "RUN_INCOMPLETE_FINALIZATION"
    RUN_BLOCKED = "RUN_BLOCKED"
    RUN_PAUSED = "RUN_PAUSED"
    RUN_CANCELLED = "RUN_CANCELLED"
    ROUTE_REGISTRATION_FAILED = "ROUTE_REGISTRATION_FAILED"
    ARCHITECTURE_INTEGRITY_FAILURE = "ARCHITECTURE_INTEGRITY_FAILURE"
    POLICY_ACTIVATED = "POLICY_ACTIVATED"
    ROLLBACK_RECOMMENDED = "ROLLBACK_RECOMMENDED"


class MigrationPolicyAction(str, Enum):
    ACTIVATE = "ACTIVATE"
    ROLLBACK = "ROLLBACK"


class ArchitectureIntegrityError(RuntimeError):
    """Architecture custody changed or became detached after admission."""


@dataclass(frozen=True, slots=True)
class ExecutionRouteIdentity:
    location: ExecutionLocation
    owner_identity: str
    route_contract_version: str = "1.0.0"
    schema_version: str = "vixana.v6.execution-route/1.0"

    def __post_init__(self) -> None:
        if self.schema_version != "vixana.v6.execution-route/1.0":
            raise ValueError("unsupported execution-route schema")
        if not self.owner_identity.strip() or not self.route_contract_version.strip():
            raise ValueError("execution route requires owner and contract identities")
        if (
            self.location is ExecutionLocation.SESSION_CONTAINER
            and not self.owner_identity.startswith("project_")
        ):
            raise ValueError("session-container route requires an exact project owner")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class InputContractIdentity:
    """Closed identity of every execution-affecting input admitted by Gate 5."""

    dataset_digest: str
    dataset_filename: str
    target_column: str
    task_type: str
    goal_metric: float
    requested_max_minutes: int
    execution_max_minutes: int
    request_mode_source: RequestModeSource
    raw_architecture: str | None
    resolved_architecture: str
    final_test_digest: str | None
    context_inputs_digest: str
    forced_hypotheses_digest: str
    improvement_note_digest: str
    resource_policy_identity: str
    split_input_policy_identity: str
    governance_enabled: bool
    execution_route: ExecutionRouteIdentity
    schema_version: str = "vixana.v6.input-contract/1.0"

    def __post_init__(self) -> None:
        if self.schema_version != "vixana.v6.input-contract/1.0":
            raise ValueError("unsupported input contract schema")
        for value in (
            self.dataset_digest,
            self.context_inputs_digest,
            self.forced_hypotheses_digest,
            self.improvement_note_digest,
        ):
            if _SHA256_RE.fullmatch(value) is None:
                raise ValueError("input-contract custody fields must be SHA-256 digests")
        if self.final_test_digest is not None and _SHA256_RE.fullmatch(
            self.final_test_digest
        ) is None:
            raise ValueError("final-test identity must be a SHA-256 digest")
        if not self.dataset_filename.strip() or not self.target_column.strip():
            raise ValueError("dataset filename and target identity are required")
        if not self.task_type.strip() or not self.resolved_architecture.strip():
            raise ValueError("task and resolved architecture identities are required")
        if self.requested_max_minutes <= 0 or self.execution_max_minutes <= 0:
            raise ValueError("input contract requires positive resource budgets")
        if not self.resource_policy_identity.strip() or not self.split_input_policy_identity.strip():
            raise ValueError("input and resource policy identities are required")
        if not isinstance(self.governance_enabled, bool):
            raise ValueError("governance mode must be a canonical boolean")
        if self.request_mode_source is RequestModeSource.OMITTED:
            if self.raw_architecture is not None:
                raise ValueError("omitted architecture cannot carry a raw value")
        elif self.raw_architecture is None:
            raise ValueError("explicit architecture must preserve its raw value")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class PolicyActivationCapability:
    capability_id: str
    actor_identity: str
    issuer: str
    allowed_actions: tuple[MigrationPolicyAction, ...]
    expected_current_policy_identity: str
    proposed_policy_identity: str
    allowed_in_flight_rules: tuple[InFlightRule, ...]
    expected_next_sequence: int
    expected_previous_event_digest: str | None
    evidence_ref: str
    single_use: bool = True
    schema_version: str = "vixana.v6.migration-policy-capability/1.0"

    def __post_init__(self) -> None:
        if self.schema_version != "vixana.v6.migration-policy-capability/1.0":
            raise ValueError("unsupported migration capability schema")
        if not self.capability_id.startswith("migration_capability_"):
            raise ValueError("migration capability identity is malformed")
        if not self.actor_identity.strip() or not self.issuer.strip() or not self.evidence_ref.strip():
            raise ValueError("migration capability requires actor, issuer, and evidence")
        if not self.allowed_actions or len(set(self.allowed_actions)) != len(self.allowed_actions):
            raise ValueError("migration capability actions must be non-empty and unique")
        if not self.allowed_in_flight_rules:
            raise ValueError("migration capability must authorize an in-flight rule")
        if self.expected_next_sequence <= 0:
            raise ValueError("migration capability requires a positive ledger sequence")
        if (
            self.expected_previous_event_digest is not None
            and _SHA256_RE.fullmatch(self.expected_previous_event_digest) is None
        ):
            raise ValueError("migration capability previous event must be a digest")
        for identity in (
            self.expected_current_policy_identity,
            self.proposed_policy_identity,
        ):
            if not identity.startswith("migration:"):
                raise ValueError("migration capability policy identity is malformed")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class MigrationPolicy(VersionedPolicy):
    POLICY_TYPE: ClassVar[str] = "migration"

    rollout_state: RolloutState = RolloutState.V5_DEFAULT_V6_OPT_IN
    in_flight_rule: InFlightRule = InFlightRule.ALLOW_ADMITTED_TO_FINISH
    known_architectures: tuple[str, ...] = (
        "v4_pipeline",
        "v5_pipeline",
        "v6_pipeline",
        "core_v5_7",
        "g_final",
    )
    policy_version: str = "1.2.0"

    def __post_init__(self) -> None:
        if len(set(self.known_architectures)) != len(self.known_architectures):
            raise ValueError("known architectures must be unique")
        if "v5_pipeline" not in self.known_architectures:
            raise ValueError("V5 must remain a known architecture")
        if "v6_pipeline" not in self.known_architectures:
            raise ValueError("migration policy must know the V6 route")
        if self.in_flight_rule is InFlightRule.CANCEL_ADMITTED:
            raise ValueError(
                "Gate 5 does not authorize CANCEL_ADMITTED without a separate action"
            )

    @property
    def default_architecture(self) -> str:
        if self.rollout_state is RolloutState.V6_DEFAULT_V5_AVAILABLE:
            return "v6_pipeline"
        return "v5_pipeline"


@dataclass(frozen=True, slots=True)
class CanonicalArchitectureRequest:
    request_id: str
    mode_source: RequestModeSource
    raw_architecture: str | None
    canonical_architecture: str | None
    resolved_architecture: str | None
    migration_policy_identity: str
    task_type: str
    input_contract_digest: str
    requested_policy_digest: str | None = None
    schema_version: str = GATE5_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.request_id.startswith("request_"):
            raise ValueError("migration request IDs must start with request_")
        if self.mode_source is RequestModeSource.OMITTED:
            if self.raw_architecture is not None or self.canonical_architecture is not None:
                raise ValueError("omitted mode cannot carry an explicit architecture")
        elif self.raw_architecture is None:
            raise ValueError("explicit mode must preserve the raw architecture")
        if _SHA256_RE.fullmatch(self.input_contract_digest) is None:
            raise ValueError("input contract identity must be a SHA-256 digest")
        if self.requested_policy_digest is not None and _SHA256_RE.fullmatch(
            self.requested_policy_digest
        ) is None:
            raise ValueError("requested policy identity must be a SHA-256 digest")
        if not self.migration_policy_identity.startswith("migration:"):
            raise ValueError("request must bind a migration policy identity")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ArchitectureCapability:
    architecture: str
    known: bool
    rollout_eligible: bool
    authorized: bool
    runtime_capable: bool
    selectable: bool
    adapter_identity: str | None
    adapter_contract_version: str | None
    supported_task_types: tuple[str, ...] = ()
    schema_version: str = GATE5_SCHEMA_VERSION

    def __post_init__(self) -> None:
        derived = (
            self.known
            and self.rollout_eligible
            and self.authorized
            and self.runtime_capable
        )
        if self.selectable is not derived:
            raise ValueError("selectable must be derived from server capability state")
        if self.runtime_capable and (
            not self.adapter_identity or not self.adapter_contract_version
        ):
            raise ValueError("runtime-capable architecture requires exact adapter identity")
        if len(set(self.supported_task_types)) != len(self.supported_task_types):
            raise ValueError("supported task types must be unique")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class AdmissionEvaluation:
    request: CanonicalArchitectureRequest
    input_contract: InputContractIdentity
    decision: AdmissionDecisionCode
    refusal_category: RefusalCategory
    admitted_architecture: str | None
    capability_digest: str | None
    adapter_identity: str | None
    adapter_contract_version: str | None
    diagnostic: str
    workload: WorkloadKind
    schema_version: str = GATE5_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.input_contract.digest != self.request.input_contract_digest:
            raise ValueError("admission input contract differs from canonical request")
        admitted = self.decision is AdmissionDecisionCode.ADMITTED
        if admitted != (self.admitted_architecture is not None):
            raise ValueError("only admitted evaluations may name an architecture")
        if admitted and self.refusal_category is not RefusalCategory.NONE:
            raise ValueError("admitted evaluations cannot carry a refusal category")
        if not admitted and self.refusal_category is RefusalCategory.NONE:
            raise ValueError("refusals require a typed category")
        if admitted and (
            not self.adapter_identity or not self.adapter_contract_version
        ):
            raise ValueError("admission must bind the exact adapter contract")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class MigrationReceipt:
    receipt_id: str
    sequence: int
    timestamp: str
    request_digest: str
    decision_digest: str
    decision: AdmissionDecisionCode
    refusal_category: RefusalCategory
    requested_architecture: str | None
    admitted_architecture: str | None
    run_id: str | None
    migration_policy_identity: str
    migration_policy_digest: str
    input_contract_digest: str
    execution_route_digest: str
    commitment_event_id: str
    in_flight_rule: InFlightRule
    adapter_identity: str | None
    adapter_contract_version: str | None
    workload: WorkloadKind
    previous_event_digest: str | None
    schema_version: str = MIGRATION_RECEIPT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != MIGRATION_RECEIPT_SCHEMA_VERSION:
            raise ValueError("unsupported migration receipt schema")
        if not self.receipt_id.startswith("migration_receipt_"):
            raise ValueError("migration receipt identity is malformed")
        if self.sequence <= 0 or not self.timestamp.strip():
            raise ValueError("migration receipts require ordered time evidence")
        for value in (
            self.request_digest,
            self.decision_digest,
            self.migration_policy_digest,
            self.input_contract_digest,
            self.execution_route_digest,
        ):
            if _SHA256_RE.fullmatch(value) is None:
                raise ValueError("migration receipt custody fields must be digests")
        if not self.commitment_event_id.startswith("migration_event_"):
            raise ValueError("migration receipt requires a commitment event identity")
        _validate_policy_custody(
            self.migration_policy_identity,
            self.migration_policy_digest,
        )
        if self.previous_event_digest is not None and _SHA256_RE.fullmatch(
            self.previous_event_digest
        ) is None:
            raise ValueError("previous migration event identity must be a digest")
        admitted = self.decision is AdmissionDecisionCode.ADMITTED
        if admitted != (self.run_id is not None):
            raise ValueError("refusals cannot acquire a run identity")
        if admitted != (self.admitted_architecture is not None):
            raise ValueError("receipt admission identity is inconsistent")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ArchitectureDispatchPlan:
    plan_id: str
    run_id: str
    architecture: str
    adapter_identity: str
    adapter_contract_version: str
    admission_receipt_digest: str
    migration_policy_identity: str
    migration_policy_digest: str
    input_contract: InputContractIdentity
    workload: WorkloadKind
    schema_version: str = DISPATCH_PLAN_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != DISPATCH_PLAN_SCHEMA_VERSION:
            raise ValueError("unsupported dispatch plan schema")
        if not self.plan_id.startswith("dispatch_plan_"):
            raise ValueError("dispatch plan identity is malformed")
        if not self.run_id.startswith("run_"):
            raise ValueError("dispatch plan requires an admitted run")
        if not self.architecture.strip() or not self.adapter_identity.strip():
            raise ValueError("dispatch plan identities cannot be blank")
        if not self.adapter_contract_version.strip():
            raise ValueError("dispatch plan requires an adapter contract version")
        for value in (self.admission_receipt_digest, self.migration_policy_digest):
            if _SHA256_RE.fullmatch(value) is None:
                raise ValueError("dispatch plan custody fields must be SHA-256 digests")
        _validate_policy_custody(
            self.migration_policy_identity,
            self.migration_policy_digest,
        )
        if self.input_contract.resolved_architecture != self.architecture:
            raise ValueError("dispatch architecture differs from admitted input contract")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    @property
    def input_contract_digest(self) -> str:
        return self.input_contract.digest

    @property
    def execution_route(self) -> ExecutionRouteIdentity:
        return self.input_contract.execution_route

    @property
    def execution_route_digest(self) -> str:
        return self.execution_route.digest


@dataclass(frozen=True, slots=True)
class ArchitectureArtifactIdentity:
    architecture: str
    artifact_type: str
    artifact_schema_identity: str
    payload_digest: str
    adapter_contract_version: str
    schema_version: str = "vixana.architecture-artifact/1.0"

    def __post_init__(self) -> None:
        if not self.architecture.strip() or not self.artifact_type.strip():
            raise ValueError("artifact architecture and type are required")
        if not self.artifact_schema_identity.strip():
            raise ValueError("artifact schema identity is required")
        if _SHA256_RE.fullmatch(self.payload_digest) is None:
            raise ValueError("artifact payload identity must be a SHA-256 digest")
        if not self.adapter_contract_version.strip():
            raise ValueError("artifact must bind its adapter contract")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class AdmissionCommitment:
    evaluation: AdmissionEvaluation
    receipt: MigrationReceipt
    dispatch_plan: ArchitectureDispatchPlan | None

    def __post_init__(self) -> None:
        admitted = self.evaluation.decision is AdmissionDecisionCode.ADMITTED
        if admitted != (self.dispatch_plan is not None):
            raise ValueError("only admitted requests receive a dispatch plan")
        if self.receipt.decision is not self.evaluation.decision:
            raise ValueError("receipt and evaluation decisions differ")
        if (
            self.receipt.request_digest != self.evaluation.request.digest
            or self.receipt.decision_digest != self.evaluation.digest
            or self.receipt.input_contract_digest != self.evaluation.input_contract.digest
            or self.receipt.requested_architecture
            != self.evaluation.request.resolved_architecture
            or self.receipt.admitted_architecture
            != self.evaluation.admitted_architecture
            or self.receipt.adapter_identity != self.evaluation.adapter_identity
            or self.receipt.adapter_contract_version
            != self.evaluation.adapter_contract_version
            or self.receipt.workload is not self.evaluation.workload
        ):
            raise ValueError("admission commitment is detached from its evaluation")
        if self.dispatch_plan is not None and (
            self.dispatch_plan.admission_receipt_digest != self.receipt.digest
            or self.dispatch_plan.run_id != self.receipt.run_id
            or self.dispatch_plan.architecture != self.receipt.admitted_architecture
            or self.dispatch_plan.adapter_identity != self.receipt.adapter_identity
            or self.dispatch_plan.adapter_contract_version
            != self.receipt.adapter_contract_version
            or self.dispatch_plan.migration_policy_identity
            != self.receipt.migration_policy_identity
            or self.dispatch_plan.migration_policy_digest
            != self.receipt.migration_policy_digest
            or self.dispatch_plan.input_contract_digest
            != self.receipt.input_contract_digest
            or self.dispatch_plan.execution_route_digest
            != self.receipt.execution_route_digest
            or self.dispatch_plan.workload is not self.receipt.workload
        ):
            raise ValueError("dispatch plan is detached from its admission receipt")

    @property
    def admitted(self) -> bool:
        return self.evaluation.decision is AdmissionDecisionCode.ADMITTED


@dataclass(frozen=True, slots=True)
class ArchitectureStatusEnvelope:
    requested: str | None
    admitted: str | None
    executed: str | None
    reported: str | None
    admission_decision: AdmissionDecisionCode
    migration_policy_identity: str
    admission_receipt_identity: str
    admission_receipt_digest: str
    dispatch_plan_identity: str | None
    dispatch_plan_digest: str | None
    adapter_identity: str | None
    adapter_contract_version: str | None
    schema_version: str = ARCHITECTURE_STATUS_SCHEMA_VERSION

    def __post_init__(self) -> None:
        refused = self.admission_decision is not AdmissionDecisionCode.ADMITTED
        if refused and any(
            value is not None for value in (self.admitted, self.executed, self.reported)
        ):
            raise ArchitectureIntegrityError(
                "refused architecture request cannot acquire lifecycle identities"
            )
        if not refused:
            if self.requested is None or self.admitted is None:
                raise ArchitectureIntegrityError(
                    "admitted architecture status requires request and admission identities"
                )
            if self.requested != self.admitted:
                raise ArchitectureIntegrityError("requested and admitted architecture differ")
            if self.executed is not None and self.executed != self.admitted:
                raise ArchitectureIntegrityError("executed architecture differs from admission")
            if self.reported is not None and self.reported != self.admitted:
                raise ArchitectureIntegrityError("reported architecture differs from admission")
            if self.reported is not None and self.executed is None:
                raise ArchitectureIntegrityError("architecture cannot be reported before execution")
            if not self.dispatch_plan_identity or not self.dispatch_plan_digest:
                raise ArchitectureIntegrityError(
                    "admitted architecture status requires dispatch custody"
                )

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


def input_contract_from_dict(raw: Mapping[str, Any]) -> InputContractIdentity:
    route_raw = raw.get("execution_route")
    if not isinstance(route_raw, Mapping):
        raise ValueError("input contract lacks execution-route custody")
    governance_enabled = raw.get("governance_enabled")
    if not isinstance(governance_enabled, bool):
        raise ValueError("input contract governance mode is not canonical")
    return InputContractIdentity(
        dataset_digest=str(raw["dataset_digest"]),
        dataset_filename=str(raw["dataset_filename"]),
        target_column=str(raw["target_column"]),
        task_type=str(raw["task_type"]),
        goal_metric=float(raw["goal_metric"]),
        requested_max_minutes=int(raw["requested_max_minutes"]),
        execution_max_minutes=int(raw["execution_max_minutes"]),
        request_mode_source=RequestModeSource(str(raw["request_mode_source"])),
        raw_architecture=(
            None if raw.get("raw_architecture") is None else str(raw["raw_architecture"])
        ),
        resolved_architecture=str(raw["resolved_architecture"]),
        final_test_digest=(
            None if raw.get("final_test_digest") is None else str(raw["final_test_digest"])
        ),
        context_inputs_digest=str(raw["context_inputs_digest"]),
        forced_hypotheses_digest=str(raw["forced_hypotheses_digest"]),
        improvement_note_digest=str(raw["improvement_note_digest"]),
        resource_policy_identity=str(raw["resource_policy_identity"]),
        split_input_policy_identity=str(raw["split_input_policy_identity"]),
        governance_enabled=governance_enabled,
        execution_route=ExecutionRouteIdentity(
            location=ExecutionLocation(str(route_raw["location"])),
            owner_identity=str(route_raw["owner_identity"]),
            route_contract_version=str(route_raw["route_contract_version"]),
            schema_version=str(route_raw.get("schema_version", "")),
        ),
        schema_version=str(raw.get("schema_version", "vixana.v6.input-contract/1.0")),
    )


def execution_route_from_dict(raw: Mapping[str, Any]) -> ExecutionRouteIdentity:
    return ExecutionRouteIdentity(
        location=ExecutionLocation(str(raw["location"])),
        owner_identity=str(raw["owner_identity"]),
        route_contract_version=str(raw["route_contract_version"]),
        schema_version=str(raw.get("schema_version", "")),
    )


def migration_receipt_from_dict(raw: Mapping[str, Any]) -> MigrationReceipt:
    return MigrationReceipt(
        receipt_id=str(raw["receipt_id"]),
        sequence=int(raw["sequence"]),
        timestamp=str(raw["timestamp"]),
        request_digest=str(raw["request_digest"]),
        decision_digest=str(raw["decision_digest"]),
        decision=AdmissionDecisionCode(str(raw["decision"])),
        refusal_category=RefusalCategory(str(raw["refusal_category"])),
        requested_architecture=(
            None if raw.get("requested_architecture") is None else str(raw["requested_architecture"])
        ),
        admitted_architecture=(
            None if raw.get("admitted_architecture") is None else str(raw["admitted_architecture"])
        ),
        run_id=None if raw.get("run_id") is None else str(raw["run_id"]),
        migration_policy_identity=str(raw["migration_policy_identity"]),
        migration_policy_digest=str(raw["migration_policy_digest"]),
        input_contract_digest=str(raw["input_contract_digest"]),
        execution_route_digest=str(raw["execution_route_digest"]),
        commitment_event_id=str(raw["commitment_event_id"]),
        in_flight_rule=InFlightRule(str(raw["in_flight_rule"])),
        adapter_identity=(
            None if raw.get("adapter_identity") is None else str(raw["adapter_identity"])
        ),
        adapter_contract_version=(
            None
            if raw.get("adapter_contract_version") is None
            else str(raw["adapter_contract_version"])
        ),
        workload=WorkloadKind(str(raw["workload"])),
        previous_event_digest=(
            None
            if raw.get("previous_event_digest") is None
            else str(raw["previous_event_digest"])
        ),
        schema_version=str(raw.get("schema_version", MIGRATION_RECEIPT_SCHEMA_VERSION)),
    )


def dispatch_plan_from_dict(raw: Mapping[str, Any]) -> ArchitectureDispatchPlan:
    contract_raw = raw.get("input_contract")
    if not isinstance(contract_raw, Mapping):
        raise ValueError("dispatch plan lacks its immutable input contract")
    return ArchitectureDispatchPlan(
        plan_id=str(raw["plan_id"]),
        run_id=str(raw["run_id"]),
        architecture=str(raw["architecture"]),
        adapter_identity=str(raw["adapter_identity"]),
        adapter_contract_version=str(raw["adapter_contract_version"]),
        admission_receipt_digest=str(raw["admission_receipt_digest"]),
        migration_policy_identity=str(raw["migration_policy_identity"]),
        migration_policy_digest=str(raw["migration_policy_digest"]),
        input_contract=input_contract_from_dict(contract_raw),
        workload=WorkloadKind(str(raw["workload"])),
        schema_version=str(raw.get("schema_version", DISPATCH_PLAN_SCHEMA_VERSION)),
    )
