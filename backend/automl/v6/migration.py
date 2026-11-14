"""Side-effect-free Gate 5 evaluation and explicit admission commitment."""

from __future__ import annotations

import math
import threading
import uuid
from dataclasses import dataclass
from typing import Callable, Mapping

from .authorization import WorkloadKind
from .canonical import canonical_digest, to_primitive
from .gate5_types import (
    AdmissionCommitment,
    AdmissionDecisionCode,
    AdmissionEvaluation,
    ArchitectureCapability,
    ArchitectureDispatchPlan,
    CanonicalArchitectureRequest,
    ExecutionLocation,
    ExecutionRouteIdentity,
    InputContractIdentity,
    MigrationEventType,
    MigrationPolicy,
    MigrationPolicyAction,
    MigrationReceipt,
    PolicyActivationCapability,
    RefusalCategory,
    RequestModeSource,
    RolloutState,
)
from .migration_ledger import MigrationEventLedger


_ARCHITECTURE_ALIASES = {
    "v4": "v4_pipeline",
    "v4_pipeline": "v4_pipeline",
    "pipeline_v4": "v4_pipeline",
    "v5": "v5_pipeline",
    "v5_pipeline": "v5_pipeline",
    "pipeline_v5": "v5_pipeline",
    "v6": "v6_pipeline",
    "v6_pipeline": "v6_pipeline",
    "pipeline_v6": "v6_pipeline",
    "core_v5_7": "core_v5_7",
    "v5_7": "core_v5_7",
    "vixana_core_v5_7": "core_v5_7",
    "g_final": "g_final",
    "vixana_g_final": "g_final",
}


@dataclass(frozen=True, slots=True)
class MigrationAdmissionRequest:
    request_id: str
    architecture_mode: str | None
    target_column: str
    task_type: str | None
    filename: str
    goal_metric: float
    max_minutes: int
    dataset_digest: str
    execution_max_minutes: int
    final_test_digest: str | None
    context_inputs_digest: str
    forced_hypotheses_digest: str
    improvement_note_digest: str
    resource_policy_identity: str
    split_input_policy_identity: str
    governance_enabled: bool
    execution_route: ExecutionRouteIdentity
    requested_policy_digest: str | None
    workload: WorkloadKind


class MigrationAdmissionAuthority:
    """The sole authority turning architecture requests into admitted identities."""

    def __init__(
        self,
        *,
        policy: MigrationPolicy | None = None,
        ledger: MigrationEventLedger | None = None,
        run_id_factory: Callable[[], str] | None = None,
    ) -> None:
        initial = policy or MigrationPolicy()
        self.ledger = ledger or MigrationEventLedger()
        self.policy = self.ledger.replay_policy(initial)
        self._run_id_factory = run_id_factory or (
            lambda: f"run_{uuid.uuid4().hex[:12]}"
        )
        self._lock = threading.RLock()

    def canonicalize(self, request: MigrationAdmissionRequest) -> CanonicalArchitectureRequest:
        supplied = request.architecture_mode is not None
        raw = request.architecture_mode if supplied else None
        normalized_raw = str(raw).strip().lower().replace("-", "_") if supplied else None
        canonical = _ARCHITECTURE_ALIASES.get(normalized_raw or "") if supplied else None
        resolved = canonical if supplied else self.policy.default_architecture
        task = str(request.task_type or "auto").strip().lower() or "auto"
        input_contract = self._input_contract(
            request,
            mode_source=RequestModeSource.EXPLICIT if supplied else RequestModeSource.OMITTED,
            raw_architecture=raw,
            resolved_architecture=resolved or "UNRESOLVED",
            task_type=task,
        )
        return CanonicalArchitectureRequest(
            request_id=request.request_id,
            mode_source=RequestModeSource.EXPLICIT if supplied else RequestModeSource.OMITTED,
            raw_architecture=raw,
            canonical_architecture=canonical,
            resolved_architecture=resolved,
            migration_policy_identity=self.policy.identity.value,
            task_type=task,
            input_contract_digest=input_contract.digest,
            requested_policy_digest=request.requested_policy_digest,
        )

    def evaluate(
        self,
        request: MigrationAdmissionRequest,
        *,
        capabilities: Mapping[str, ArchitectureCapability],
    ) -> AdmissionEvaluation:
        canonical = self.canonicalize(request)
        input_contract = self._input_contract(
            request,
            mode_source=canonical.mode_source,
            raw_architecture=canonical.raw_architecture,
            resolved_architecture=canonical.resolved_architecture or "UNRESOLVED",
            task_type=canonical.task_type,
        )
        if canonical.mode_source is RequestModeSource.EXPLICIT and (
            canonical.raw_architecture is None or not canonical.raw_architecture.strip()
        ):
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_INVALID_REQUEST, "architecture mode was explicitly supplied but blank")
        architecture = canonical.resolved_architecture
        if architecture is None or (
            canonical.canonical_architecture is None
            and canonical.mode_source is RequestModeSource.EXPLICIT
        ):
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_UNSUPPORTED_ARCHITECTURE, "explicit architecture is not recognized")
        if architecture not in self.policy.known_architectures:
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_UNSUPPORTED_ARCHITECTURE, "architecture is outside the migration policy")
        capability = capabilities.get(architecture)
        if capability is None or not capability.known:
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_UNSUPPORTED_ARCHITECTURE, "no exact architecture registration exists")
        if architecture == "v6_pipeline" and self.policy.rollout_state is RolloutState.V5_DEFAULT_V6_DISABLED:
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_DISABLED, "V6 admissions are disabled by migration policy", capability)
        if not capability.rollout_eligible:
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_DISABLED, "architecture is not rollout eligible", capability)
        if architecture == "v6_pipeline":
            invalid = self._validate_v6_request(request, canonical, input_contract, capability)
            if invalid is not None:
                return invalid
        if request.requested_policy_digest is not None and request.requested_policy_digest != self.policy.digest:
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_POLICY_MISMATCH, "requested migration policy differs from the active policy", capability)
        if not capability.authorized:
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_AUTHORIZATION, "requested workload is not authorized", capability)
        if not capability.runtime_capable:
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_CAPABILITY_UNAVAILABLE, "required runtime capability is unavailable", capability)
        return AdmissionEvaluation(
            request=canonical,
            input_contract=input_contract,
            decision=AdmissionDecisionCode.ADMITTED,
            refusal_category=RefusalCategory.NONE,
            admitted_architecture=architecture,
            capability_digest=capability.digest,
            adapter_identity=capability.adapter_identity,
            adapter_contract_version=capability.adapter_contract_version,
            diagnostic="architecture admitted",
            workload=request.workload,
        )

    def commit(self, evaluation: AdmissionEvaluation) -> AdmissionCommitment:
        with self._lock:
            if evaluation.request.migration_policy_identity != self.policy.identity.value:
                raise ValueError("admission evaluation is stale under the active migration policy")
            sequence = self.ledger.next_sequence
            timestamp = self.ledger.timestamp()
            previous = self.ledger.previous_digest
            run_id = self._run_id_factory() if evaluation.decision is AdmissionDecisionCode.ADMITTED else None
            commitment_seed = {
                "sequence": sequence,
                "timestamp": timestamp,
                "previous_event_digest": previous,
                "evaluation_digest": evaluation.digest,
                "migration_policy_identity": self.policy.identity.value,
            }
            commitment_event_id = f"migration_event_{canonical_digest(commitment_seed)[:24]}"
            receipt_body = {
                **commitment_seed,
                "run_id": run_id,
                "commitment_event_id": commitment_event_id,
                "input_contract_digest": evaluation.input_contract.digest,
            }
            receipt = MigrationReceipt(
                receipt_id=f"migration_receipt_{canonical_digest(receipt_body)[:24]}",
                sequence=sequence,
                timestamp=timestamp,
                request_digest=evaluation.request.digest,
                decision_digest=evaluation.digest,
                decision=evaluation.decision,
                refusal_category=evaluation.refusal_category,
                requested_architecture=evaluation.request.resolved_architecture,
                admitted_architecture=evaluation.admitted_architecture,
                run_id=run_id,
                migration_policy_identity=self.policy.identity.value,
                migration_policy_digest=self.policy.digest,
                input_contract_digest=evaluation.input_contract.digest,
                execution_route_digest=evaluation.input_contract.execution_route.digest,
                commitment_event_id=commitment_event_id,
                in_flight_rule=self.policy.in_flight_rule,
                adapter_identity=evaluation.adapter_identity,
                adapter_contract_version=evaluation.adapter_contract_version,
                workload=evaluation.workload,
                previous_event_digest=previous,
            )
            plan = None
            if run_id is not None:
                plan_body = {
                    "run_id": run_id,
                    "architecture": evaluation.admitted_architecture,
                    "adapter_identity": evaluation.adapter_identity,
                    "adapter_contract_version": evaluation.adapter_contract_version,
                    "admission_receipt_digest": receipt.digest,
                    "migration_policy_identity": self.policy.identity.value,
                    "migration_policy_digest": self.policy.digest,
                    "input_contract_digest": evaluation.input_contract.digest,
                    "workload": evaluation.workload.value,
                }
                plan = ArchitectureDispatchPlan(
                    plan_id=f"dispatch_plan_{canonical_digest(plan_body)[:24]}",
                    run_id=run_id,
                    architecture=str(evaluation.admitted_architecture),
                    adapter_identity=str(evaluation.adapter_identity),
                    adapter_contract_version=str(evaluation.adapter_contract_version),
                    admission_receipt_digest=receipt.digest,
                    migration_policy_identity=self.policy.identity.value,
                    migration_policy_digest=self.policy.digest,
                    input_contract=evaluation.input_contract,
                    workload=evaluation.workload,
                )
            self.ledger.append_commitment(receipt, plan=plan, request_id=evaluation.request.request_id)
            return AdmissionCommitment(evaluation=evaluation, receipt=receipt, dispatch_plan=plan)

    def admit(
        self,
        request: MigrationAdmissionRequest,
        *,
        capabilities: Mapping[str, ArchitectureCapability] | None = None,
        capability_resolver: (
            Callable[[MigrationPolicy], Mapping[str, ArchitectureCapability]] | None
        ) = None,
    ) -> AdmissionCommitment:
        with self._lock:
            if (capabilities is None) == (capability_resolver is None):
                raise ValueError(
                    "admission requires exactly one capability source"
                )
            resolved_capabilities = (
                capability_resolver(self.policy)
                if capability_resolver is not None
                else capabilities
            )
            assert resolved_capabilities is not None
            return self.commit(
                self.evaluate(request, capabilities=resolved_capabilities)
            )

    def activate_policy(
        self,
        policy: MigrationPolicy,
        *,
        capability: PolicyActivationCapability,
        action: MigrationPolicyAction,
        reason_code: str,
    ) -> None:
        with self._lock:
            if not isinstance(capability, PolicyActivationCapability):
                raise PermissionError("typed migration activation capability is required")
            if not isinstance(action, MigrationPolicyAction):
                raise PermissionError("typed migration policy action is required")
            if not reason_code.strip():
                raise ValueError("policy activation requires a typed reason")
            prior = self.policy
            if action not in capability.allowed_actions:
                raise PermissionError("migration capability does not authorize this action")
            if capability.single_use and self.ledger.has_consumed_policy_capability(capability.digest):
                raise PermissionError("migration capability was already consumed")
            if capability.expected_current_policy_identity != prior.identity.value:
                raise PermissionError("migration capability expects another active policy")
            if capability.proposed_policy_identity != policy.identity.value:
                raise PermissionError("migration capability does not authorize the proposed policy")
            if policy.in_flight_rule not in capability.allowed_in_flight_rules:
                raise PermissionError("migration capability does not authorize the in-flight rule")
            if capability.expected_next_sequence != self.ledger.next_sequence:
                raise PermissionError("migration capability ledger sequence is stale")
            if (
                capability.expected_previous_event_digest
                != self.ledger.previous_digest
            ):
                raise PermissionError("migration capability chain context is stale")
            self.ledger.append(
                event_type=MigrationEventType.POLICY_ACTIVATED,
                request_id=None,
                run_id=None,
                migration_policy_identity=policy.identity.value,
                evidence_refs=(capability.capability_id, capability.evidence_ref),
                payload={
                    "prior_policy_identity": prior.identity.value,
                    "policy": to_primitive(policy),
                    "capability_digest": capability.digest,
                    "actor_identity": capability.actor_identity,
                    "issuer": capability.issuer,
                    "action": action.value,
                    "reason_code": reason_code,
                    "in_flight_rule": policy.in_flight_rule.value,
                },
                expected_sequence=capability.expected_next_sequence,
                expected_previous_digest=capability.expected_previous_event_digest,
            )
            self.policy = policy

    def _validate_v6_request(self, request: MigrationAdmissionRequest, canonical: CanonicalArchitectureRequest, input_contract: InputContractIdentity, capability: ArchitectureCapability) -> AdmissionEvaluation | None:
        if not request.target_column.strip() or not math.isfinite(request.goal_metric):
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_INVALID_REQUEST, "target and finite goal metric are required", capability)
        if request.max_minutes <= 0 or not request.filename.lower().endswith(".csv"):
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_INCOMPATIBLE_INPUT, "V6 requires a CSV input and positive time budget", capability)
        if capability.supported_task_types and canonical.task_type not in capability.supported_task_types:
            return self._refuse(canonical, input_contract, request.workload, AdmissionDecisionCode.REFUSED_UNSUPPORTED_TASK, "task type is outside the V6 adapter contract", capability)
        return None

    @staticmethod
    def _refuse(request: CanonicalArchitectureRequest, input_contract: InputContractIdentity, workload: WorkloadKind, code: AdmissionDecisionCode, diagnostic: str, capability: ArchitectureCapability | None = None) -> AdmissionEvaluation:
        operational = {
            AdmissionDecisionCode.REFUSED_AUTHORIZATION,
            AdmissionDecisionCode.REFUSED_CAPABILITY_UNAVAILABLE,
            AdmissionDecisionCode.REFUSED_DISABLED,
            AdmissionDecisionCode.REFUSED_NOT_OPTED_IN,
        }
        return AdmissionEvaluation(
            request=request,
            input_contract=input_contract,
            decision=code,
            refusal_category=RefusalCategory.OPERATIONAL if code in operational else RefusalCategory.REQUEST_CONTRACT,
            admitted_architecture=None,
            capability_digest=capability.digest if capability is not None else None,
            adapter_identity=capability.adapter_identity if capability is not None else None,
            adapter_contract_version=capability.adapter_contract_version if capability is not None else None,
            diagnostic=diagnostic,
            workload=workload,
        )

    @staticmethod
    def _input_contract(request: MigrationAdmissionRequest, *, mode_source: RequestModeSource, raw_architecture: str | None, resolved_architecture: str, task_type: str) -> InputContractIdentity:
        return InputContractIdentity(
            dataset_digest=request.dataset_digest,
            dataset_filename=request.filename,
            target_column=request.target_column,
            task_type=task_type,
            goal_metric=request.goal_metric,
            requested_max_minutes=request.max_minutes,
            execution_max_minutes=request.execution_max_minutes,
            request_mode_source=mode_source,
            raw_architecture=raw_architecture,
            resolved_architecture=resolved_architecture,
            final_test_digest=request.final_test_digest,
            context_inputs_digest=request.context_inputs_digest,
            forced_hypotheses_digest=request.forced_hypotheses_digest,
            improvement_note_digest=request.improvement_note_digest,
            resource_policy_identity=request.resource_policy_identity,
            split_input_policy_identity=request.split_input_policy_identity,
            governance_enabled=request.governance_enabled,
            execution_route=request.execution_route,
        )


def input_contract_digest(*, filename: str, target_column: str, task_type: str | None, goal_metric: float, max_minutes: int, dataset_digest: str | None = None, architecture_mode: str | None = "v6_pipeline") -> str:
    """Compatibility helper for deterministic test contract identities."""

    return InputContractIdentity(
        dataset_digest=dataset_digest or canonical_digest({"filename": filename}),
        dataset_filename=filename,
        target_column=target_column,
        task_type=str(task_type or "auto"),
        goal_metric=goal_metric,
        requested_max_minutes=max_minutes,
        execution_max_minutes=max_minutes,
        request_mode_source=RequestModeSource.EXPLICIT if architecture_mode is not None else RequestModeSource.OMITTED,
        raw_architecture=architecture_mode,
        resolved_architecture=architecture_mode or "v5_pipeline",
        final_test_digest=None,
        context_inputs_digest=canonical_digest(()),
        forced_hypotheses_digest=canonical_digest(None),
        improvement_note_digest=canonical_digest(""),
        resource_policy_identity="gate5.resource-policy/1.0",
        split_input_policy_identity="gate5.split-input-policy/not-applicable",
        governance_enabled=True,
        execution_route=ExecutionRouteIdentity(
            location=ExecutionLocation.LOCAL_BACKEND,
            owner_identity="backend:local",
        ),
    ).digest
