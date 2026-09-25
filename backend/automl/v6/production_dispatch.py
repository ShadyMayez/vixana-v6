"""Exact Gate 5 adapter registry and receipt-bound production dispatch."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from .authorization import WorkloadKind
from .canonical import canonical_digest, to_primitive
from .gate5_types import (
    ArchitectureCapability,
    ArchitectureDispatchPlan,
    ArchitectureIntegrityError,
    ArchitectureStatusEnvelope,
    MigrationEventType,
    MigrationPolicy,
    MigrationReceipt,
)
from .migration_ledger import MigrationEventLedger
from .gate5_inputs import context_paths_digest, digest_path


PRODUCTION_ADAPTER_RESULT_SCHEMA_VERSION = "vixana.v6.production-adapter-result/1.0"

_COMPLETION_CLASSIFICATION = {
    "COMPLETED": (MigrationEventType.RUN_COMPLETED, "completed"),
    "COMPLETED_DEGRADED": (
        MigrationEventType.RUN_COMPLETED_DEGRADED,
        "completed",
    ),
    "CANCELLED": (MigrationEventType.RUN_CANCELLED, "cancelled"),
    "FAILED": (MigrationEventType.RUN_FAILED, "failed"),
    "ERROR": (MigrationEventType.RUN_FAILED, "failed"),
    "INCOMPLETE_FINALIZATION": (
        MigrationEventType.RUN_INCOMPLETE_FINALIZATION,
        "failed",
    ),
    "BLOCKED": (MigrationEventType.RUN_BLOCKED, "blocked"),
    "PAUSED_FOR_REVIEW": (MigrationEventType.RUN_PAUSED, "paused_for_review"),
}


def classify_production_completion_state(
    state: str,
) -> tuple[MigrationEventType, str]:
    normalized = str(state).strip().upper()
    try:
        return _COMPLETION_CLASSIFICATION[normalized]
    except KeyError as exc:
        raise ValueError(f"unsupported adapter completion state: {state!r}") from exc


@dataclass(frozen=True, slots=True)
class ProductionAdapterResult:
    run_id: str
    executed_architecture: str
    reported_architecture: str
    completion_state: str
    deployable: bool
    scientific_evidence: bool
    result_identity: str
    payload: dict[str, Any]
    schema_version: str = PRODUCTION_ADAPTER_RESULT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.run_id.startswith("run_") or not self.result_identity.strip():
            raise ValueError("adapter result identities are required")
        if self.scientific_evidence and not self.deployable:
            raise ValueError("non-deployable scripted result cannot claim science")


@dataclass(frozen=True, slots=True)
class ProductionExecutionRequest:
    plan: ArchitectureDispatchPlan
    receipt: MigrationReceipt
    payload: Mapping[str, Any]


class ProductionArchitectureAdapter(Protocol):
    adapter_identity: str
    contract_version: str

    def execute(self, request: ProductionExecutionRequest) -> ProductionAdapterResult:
        ...


@dataclass(frozen=True, slots=True)
class AdapterRegistration:
    architecture: str
    adapter_identity: str
    contract_version: str
    factory: Callable[[], ProductionArchitectureAdapter]
    authorized_workloads: tuple[WorkloadKind, ...]
    runtime_capable: bool
    supported_task_types: tuple[str, ...]

    def capability(
        self,
        *,
        policy: MigrationPolicy,
        workload: WorkloadKind,
    ) -> ArchitectureCapability:
        rollout_eligible = not (
            self.architecture == "v6_pipeline"
            and policy.rollout_state.value == "V5_DEFAULT_V6_DISABLED"
        )
        authorized = workload in self.authorized_workloads
        selectable = rollout_eligible and authorized and self.runtime_capable
        return ArchitectureCapability(
            architecture=self.architecture,
            known=True,
            rollout_eligible=rollout_eligible,
            authorized=authorized,
            runtime_capable=self.runtime_capable,
            selectable=selectable,
            adapter_identity=self.adapter_identity,
            adapter_contract_version=self.contract_version,
            supported_task_types=self.supported_task_types,
        )


class ArchitectureAdapterRegistry:
    def __init__(self) -> None:
        self._registrations: dict[str, AdapterRegistration] = {}

    def register(self, registration: AdapterRegistration) -> None:
        if registration.architecture in self._registrations:
            raise ValueError("architecture adapter is already registered")
        self._registrations[registration.architecture] = registration

    def exact(self, architecture: str) -> AdapterRegistration:
        try:
            return self._registrations[architecture]
        except KeyError as exc:
            raise ArchitectureIntegrityError(
                f"no exact adapter registration for {architecture!r}"
            ) from exc

    def capabilities(
        self,
        *,
        policy: MigrationPolicy,
        workload: WorkloadKind,
    ) -> dict[str, ArchitectureCapability]:
        return {
            architecture: registration.capability(policy=policy, workload=workload)
            for architecture, registration in self._registrations.items()
        }


class ProductionDispatchAuthority:
    def __init__(
        self,
        registry: ArchitectureAdapterRegistry,
        *,
        ledger: MigrationEventLedger,
    ) -> None:
        self._registry = registry
        self._ledger = ledger

    def execute(self, request: ProductionExecutionRequest) -> tuple[ProductionAdapterResult, ArchitectureStatusEnvelope]:
        plan = request.plan
        receipt = request.receipt
        stage = "CUSTODY_VERIFICATION"
        try:
            self._verify_custody(plan, receipt)
            stage = "INPUT_CONTRACT_VERIFICATION"
            self._verify_execution_inputs(request)
            stage = "REGISTRY_LOOKUP"
            try:
                registration = self._registry.exact(plan.architecture)
            except ArchitectureIntegrityError as exc:
                self._integrity_failure(plan, receipt, str(exc))
            if (
                registration.adapter_identity != plan.adapter_identity
                or registration.contract_version != plan.adapter_contract_version
                or plan.workload not in registration.authorized_workloads
                or not registration.runtime_capable
            ):
                self._integrity_failure(
                    plan,
                    receipt,
                    "registered adapter capability differs from dispatch plan",
                )
            self._ledger.append(
                MigrationEventType.DISPATCH_VERIFIED,
                request_id=None,
                run_id=plan.run_id,
                migration_policy_identity=plan.migration_policy_identity,
                evidence_refs=(receipt.receipt_id, plan.plan_id),
                payload={"dispatch_plan_digest": plan.digest},
            )
            stage = "ADAPTER_CONSTRUCTION"
            adapter = registration.factory()
            if (
                adapter.adapter_identity != plan.adapter_identity
                or adapter.contract_version != plan.adapter_contract_version
            ):
                self._integrity_failure(
                    plan,
                    receipt,
                    "adapter instance identity differs from plan",
                )
            stage = "ADAPTER_START"
            start = getattr(adapter, "start", None)
            if callable(start):
                start()
            self._ledger.append(
                MigrationEventType.ADAPTER_STARTED,
                request_id=None,
                run_id=plan.run_id,
                migration_policy_identity=plan.migration_policy_identity,
                evidence_refs=(receipt.receipt_id, plan.plan_id),
                payload={
                    "adapter_identity": adapter.adapter_identity,
                    "adapter_contract_version": adapter.contract_version,
                },
            )
            stage = "ADAPTER_EXECUTION"
            result = adapter.execute(request)
            stage = "RESULT_CLASSIFICATION"
            if (
                result.run_id != plan.run_id
                or result.executed_architecture != plan.architecture
                or result.reported_architecture != plan.architecture
            ):
                self._integrity_failure(
                    plan,
                    receipt,
                    "adapter reported an architecture substitution",
                )
            event_type = self._event_for_completion_state(result.completion_state)
            status = ArchitectureStatusEnvelope(
                requested=receipt.requested_architecture,
                admitted=receipt.admitted_architecture,
                executed=result.executed_architecture,
                reported=result.reported_architecture,
                admission_decision=receipt.decision,
                migration_policy_identity=receipt.migration_policy_identity,
                admission_receipt_identity=receipt.receipt_id,
                admission_receipt_digest=receipt.digest,
                dispatch_plan_identity=plan.plan_id,
                dispatch_plan_digest=plan.digest,
                adapter_identity=plan.adapter_identity,
                adapter_contract_version=plan.adapter_contract_version,
            )
            self._ledger.append(
                event_type,
                request_id=None,
                run_id=plan.run_id,
                migration_policy_identity=plan.migration_policy_identity,
                evidence_refs=(receipt.receipt_id, plan.plan_id, result.result_identity),
                payload={
                    "completion_state": result.completion_state,
                    "scientific_evidence": result.scientific_evidence,
                    "deployable": result.deployable,
                },
            )
            return result, status
        except Exception as exc:
            self._append_run_failure(plan, receipt, stage=stage, exc=exc)
            raise

    def verify(self, request: ProductionExecutionRequest) -> None:
        """Verify restart/dispatch custody without allocating an adapter."""

        stage = "RESTART_CUSTODY_VERIFICATION"
        try:
            self._verify_custody(request.plan, request.receipt)
            stage = "RESTART_INPUT_CONTRACT_VERIFICATION"
            self._verify_execution_inputs(request)
            stage = "RESTART_REGISTRY_LOOKUP"
            try:
                registration = self._registry.exact(request.plan.architecture)
            except ArchitectureIntegrityError as exc:
                self._integrity_failure(request.plan, request.receipt, str(exc))
            if (
                registration.adapter_identity != request.plan.adapter_identity
                or registration.contract_version != request.plan.adapter_contract_version
                or request.plan.workload not in registration.authorized_workloads
                or not registration.runtime_capable
            ):
                self._integrity_failure(
                    request.plan,
                    request.receipt,
                    "registered adapter capability differs from dispatch plan",
                )
        except Exception as exc:
            self._append_run_failure(
                request.plan,
                request.receipt,
                stage=stage,
                exc=exc,
            )
            raise

    @staticmethod
    def _event_for_completion_state(state: str) -> MigrationEventType:
        return classify_production_completion_state(state)[0]

    def _append_run_failure(
        self,
        plan: ArchitectureDispatchPlan,
        receipt: MigrationReceipt,
        *,
        stage: str,
        exc: Exception,
    ) -> None:
        self._ledger.append(
            MigrationEventType.RUN_FAILED,
            request_id=None,
            run_id=plan.run_id,
            migration_policy_identity=plan.migration_policy_identity,
            evidence_refs=(receipt.receipt_id, plan.plan_id),
            payload={
                "reason_code": "PRODUCTION_DISPATCH_FAILED",
                "failure_stage": stage,
                "error_type": type(exc).__name__,
            },
        )

    def _verify_custody(
        self, plan: ArchitectureDispatchPlan, receipt: MigrationReceipt
    ) -> None:
        if (
            receipt.run_id != plan.run_id
            or receipt.admitted_architecture != plan.architecture
            or receipt.digest != plan.admission_receipt_digest
            or receipt.migration_policy_identity != plan.migration_policy_identity
            or receipt.migration_policy_digest != plan.migration_policy_digest
            or receipt.input_contract_digest != plan.input_contract_digest
            or receipt.execution_route_digest != plan.execution_route_digest
            or receipt.adapter_identity != plan.adapter_identity
            or receipt.adapter_contract_version != plan.adapter_contract_version
            or receipt.workload is not plan.workload
        ):
            self._integrity_failure(plan, receipt, "dispatch plan is detached from admission")
        try:
            self._ledger.verify_committed_admission(receipt, plan)
        except (ValueError, KeyError) as exc:
            self._integrity_failure(
                plan,
                receipt,
                f"dispatch lacks committed migration custody: {exc}",
            )

    def _verify_execution_inputs(self, request: ProductionExecutionRequest) -> None:
        payload = request.payload
        plan = request.plan
        contract = plan.input_contract
        expected_keys = {
            "run_id",
            "csv_path",
            "target_col",
            "task_type_override",
            "goal_metric",
            "requested_max_minutes",
            "max_minutes",
            "forced_hypotheses",
            "improvement_note",
            "final_test_path",
            "context_input_paths",
            "resource_policy_identity",
            "split_input_policy_identity",
            "governance_enabled",
        }
        if set(payload) != expected_keys:
            self._integrity_failure(
                plan,
                request.receipt,
                "execution payload fields differ from the admitted contract",
            )
        try:
            if not isinstance(payload["csv_path"], Path):
                raise TypeError("csv_path must be a resolved Path")
            csv_path = payload["csv_path"]
            if payload["final_test_path"] is not None and not isinstance(
                payload["final_test_path"], Path
            ):
                raise TypeError("final_test_path must be a resolved Path or null")
            final_path = payload["final_test_path"]
            raw_context_paths = payload["context_input_paths"]
            if not isinstance(raw_context_paths, tuple) or not all(
                isinstance(path, Path) for path in raw_context_paths
            ):
                raise TypeError("context_input_paths must be a tuple of resolved Paths")
            context_paths = raw_context_paths
            if not isinstance(payload["target_col"], str):
                raise TypeError("target_col must be a string")
            if payload["task_type_override"] is not None and not isinstance(
                payload["task_type_override"], str
            ):
                raise TypeError("task_type_override must be a string or null")
            if not isinstance(payload["goal_metric"], (int, float)) or isinstance(
                payload["goal_metric"], bool
            ):
                raise TypeError("goal_metric must be numeric")
            goal_metric = float(payload["goal_metric"])
            if not math.isfinite(goal_metric):
                raise ValueError("goal_metric must be finite")
            for budget_name in ("requested_max_minutes", "max_minutes"):
                if not isinstance(payload[budget_name], int) or isinstance(
                    payload[budget_name], bool
                ):
                    raise TypeError(f"{budget_name} must be an integer")
            if not isinstance(payload["improvement_note"], str):
                raise TypeError("improvement_note must be a string")
            if not isinstance(payload["resource_policy_identity"], str) or not isinstance(
                payload["split_input_policy_identity"], str
            ):
                raise TypeError("execution policy identities must be strings")
            if not isinstance(payload["governance_enabled"], bool):
                raise TypeError("governance_enabled must be a canonical boolean")
            task = str(payload["task_type_override"] or "auto").strip().lower() or "auto"
            dataset_digest = digest_path(csv_path)
            final_test_digest = (
                None if final_path is None else digest_path(final_path)
            )
            context_inputs_digest = context_paths_digest(context_paths)
        except (OSError, TypeError, ValueError) as exc:
            self._integrity_failure(
                plan,
                request.receipt,
                f"execution input contract cannot be proven: {exc}",
            )
        mismatches = {
            "run_id": str(payload["run_id"]) != plan.run_id,
            "dataset_digest": dataset_digest != contract.dataset_digest,
            "dataset_filename": csv_path.name != contract.dataset_filename,
            "target": str(payload["target_col"]) != contract.target_column,
            "task": task != contract.task_type,
            "goal": goal_metric != contract.goal_metric,
            "requested_budget": payload["requested_max_minutes"] != contract.requested_max_minutes,
            "execution_budget": payload["max_minutes"] != contract.execution_max_minutes,
            "forced_hypotheses": canonical_digest(payload["forced_hypotheses"]) != contract.forced_hypotheses_digest,
            "improvement_note": canonical_digest(payload["improvement_note"]) != contract.improvement_note_digest,
            "final_test": final_test_digest != contract.final_test_digest,
            "context_inputs": context_inputs_digest != contract.context_inputs_digest,
            "resource_policy": payload["resource_policy_identity"] != contract.resource_policy_identity,
            "split_input_policy": payload["split_input_policy_identity"] != contract.split_input_policy_identity,
            "governance": payload["governance_enabled"] is not contract.governance_enabled,
        }
        failed = sorted(name for name, mismatched in mismatches.items() if mismatched)
        if failed:
            self._integrity_failure(
                plan,
                request.receipt,
                f"execution input contract mismatch: {', '.join(failed)}",
            )

    def _integrity_failure(
        self,
        plan: ArchitectureDispatchPlan,
        receipt: MigrationReceipt,
        detail: str,
    ) -> None:
        self._ledger.append(
            MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE,
            request_id=None,
            run_id=plan.run_id,
            migration_policy_identity=plan.migration_policy_identity,
            evidence_refs=(receipt.receipt_id, plan.plan_id),
            payload={"reason_code": "ARCHITECTURE_IDENTITY_MISMATCH", "detail": detail},
        )
        raise ArchitectureIntegrityError(detail)


class ScriptedV6ProductionAdapter:
    """Non-training adapter used only to prove the production dispatch surface."""

    adapter_identity = "vixana.v6.scripted-production-adapter"
    contract_version = "1.0.0"

    def execute(self, request: ProductionExecutionRequest) -> ProductionAdapterResult:
        body = {
            "run_id": request.plan.run_id,
            "plan_digest": request.plan.digest,
            "receipt_digest": request.receipt.digest,
            "scientific_evidence": False,
            "deployable": False,
        }
        return ProductionAdapterResult(
            run_id=request.plan.run_id,
            executed_architecture="v6_pipeline",
            reported_architecture="v6_pipeline",
            completion_state="INCOMPLETE_FINALIZATION",
            deployable=False,
            scientific_evidence=False,
            result_identity=f"scripted_result_{canonical_digest(body)[:24]}",
            payload={**body, "evidence_scope": "SCRIPTED"},
        )


def refusal_envelope(commitment: Any) -> dict[str, Any]:
    """Stable response for requests that never acquired a run lifecycle."""

    if commitment.admitted:
        raise ValueError("admitted request is not a refusal")
    evaluation = commitment.evaluation
    receipt = commitment.receipt
    status = ArchitectureStatusEnvelope(
        requested=evaluation.request.resolved_architecture,
        admitted=None,
        executed=None,
        reported=None,
        admission_decision=evaluation.decision,
        migration_policy_identity=receipt.migration_policy_identity,
        admission_receipt_identity=receipt.receipt_id,
        admission_receipt_digest=receipt.digest,
        dispatch_plan_identity=None,
        dispatch_plan_digest=None,
        adapter_identity=receipt.adapter_identity,
        adapter_contract_version=receipt.adapter_contract_version,
    )
    return {
        "request_status": "REQUEST_REFUSED",
        "refusal_code": evaluation.decision.value,
        "refusal_category": evaluation.refusal_category.value,
        "diagnostic": evaluation.diagnostic,
        "architecture_contract": status.to_dict(),
    }
