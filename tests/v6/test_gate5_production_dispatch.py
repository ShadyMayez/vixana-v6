from __future__ import annotations

from dataclasses import replace

import pytest

from backend.automl.v6.authorization import WorkloadKind
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate5_inputs import digest_path
from backend.automl.v6.gate5_types import (
    ArchitectureIntegrityError,
    ExecutionLocation,
    ExecutionRouteIdentity,
    MigrationEventType,
)
from backend.automl.v6.migration import (
    MigrationAdmissionAuthority,
    MigrationAdmissionRequest,
    input_contract_digest,
)
from backend.automl.v6.migration_ledger import MigrationEventLedger
from backend.automl.v6.production_dispatch import (
    AdapterRegistration,
    ArchitectureAdapterRegistry,
    ProductionAdapterResult,
    ProductionDispatchAuthority,
    ProductionExecutionRequest,
    ScriptedV6ProductionAdapter,
)


def _setup(tmp_path):
    dataset_path = tmp_path / "dataset.csv"
    dataset_path.write_text("x,target\n1,0\n2,1\n", encoding="utf-8")
    ledger = MigrationEventLedger(
        tmp_path / "migration",
        clock=lambda: "2026-09-17T12:00:00Z",
    )
    authority = MigrationAdmissionAuthority(
        ledger=ledger,
        run_id_factory=lambda: "run_gate5_scripted",
    )
    allocations = []

    def factory():
        allocations.append("allocated")
        return ScriptedV6ProductionAdapter()

    registry = ArchitectureAdapterRegistry()
    registry.register(
        AdapterRegistration(
            architecture="v6_pipeline",
            adapter_identity=ScriptedV6ProductionAdapter.adapter_identity,
            contract_version=ScriptedV6ProductionAdapter.contract_version,
            factory=factory,
            authorized_workloads=(WorkloadKind.SCRIPTED_TEST,),
            runtime_capable=True,
            supported_task_types=("auto", "classification", "regression"),
        )
    )
    request = MigrationAdmissionRequest(
        request_id="request_gate5_dispatch",
        architecture_mode="v6_pipeline",
        target_column="target",
        task_type="classification",
        filename="dataset.csv",
        goal_metric=0.9,
        max_minutes=15,
        dataset_digest=digest_path(dataset_path),
        execution_max_minutes=15,
        final_test_digest=None,
        context_inputs_digest=canonical_digest(()),
        forced_hypotheses_digest=canonical_digest(None),
        improvement_note_digest=canonical_digest(""),
        resource_policy_identity="gate5.resource-policy/1.0:test",
        split_input_policy_identity="gate5.split-input-policy/not-applicable",
        governance_enabled=True,
        execution_route=ExecutionRouteIdentity(
            location=ExecutionLocation.LOCAL_BACKEND,
            owner_identity="backend:local",
        ),
        requested_policy_digest=None,
        workload=WorkloadKind.SCRIPTED_TEST,
    )
    capabilities = registry.capabilities(
        policy=authority.policy,
        workload=WorkloadKind.SCRIPTED_TEST,
    )
    commitment = authority.admit(request, capabilities=capabilities)
    payload = {
        "run_id": "run_gate5_scripted",
        "csv_path": dataset_path,
        "target_col": "target",
        "task_type_override": "classification",
        "goal_metric": 0.9,
        "requested_max_minutes": 15,
        "max_minutes": 15,
        "forced_hypotheses": None,
        "improvement_note": "",
        "final_test_path": None,
        "context_input_paths": (),
        "resource_policy_identity": "gate5.resource-policy/1.0:test",
        "split_input_policy_identity": "gate5.split-input-policy/not-applicable",
        "governance_enabled": True,
    }
    return ledger, registry, commitment, allocations, payload


def test_scripted_dispatch_proves_exact_end_to_end_identity(tmp_path):
    ledger, registry, commitment, allocations, payload = _setup(tmp_path)
    assert commitment.dispatch_plan is not None
    dispatcher = ProductionDispatchAuthority(registry, ledger=ledger)

    result, status = dispatcher.execute(
        ProductionExecutionRequest(
            plan=commitment.dispatch_plan,
            receipt=commitment.receipt,
            payload=payload,
        )
    )

    assert allocations == ["allocated"]
    assert result.deployable is False
    assert result.scientific_evidence is False
    assert {
        status.requested,
        status.admitted,
        status.executed,
        status.reported,
    } == {"v6_pipeline"}
    assert status.admission_receipt_digest == commitment.receipt.digest
    assert status.dispatch_plan_digest == commitment.dispatch_plan.digest


def test_detached_dispatch_plan_is_rejected_before_adapter_allocation(tmp_path):
    ledger, registry, commitment, allocations, payload = _setup(tmp_path)
    assert commitment.dispatch_plan is not None
    detached = replace(
        commitment.dispatch_plan,
        admission_receipt_digest="0" * 64,
    )

    with pytest.raises(ArchitectureIntegrityError, match="detached"):
        ProductionDispatchAuthority(registry, ledger=ledger).execute(
            ProductionExecutionRequest(
                plan=detached,
                receipt=commitment.receipt,
                payload=payload,
            )
        )

    assert allocations == []
    assert [event.event_type.value for event in ledger.events[-2:]] == [
        "ARCHITECTURE_INTEGRITY_FAILURE",
        "RUN_FAILED",
    ]


def test_registry_lookup_has_no_alias_or_nearest_match(tmp_path):
    ledger, registry, commitment, allocations, payload = _setup(tmp_path)
    assert commitment.dispatch_plan is not None

    with pytest.raises(ArchitectureIntegrityError):
        registry.exact("v6")

    assert allocations == []


def _replacement_registry(
    factory,
    *,
    adapter_identity=ScriptedV6ProductionAdapter.adapter_identity,
    contract_version=ScriptedV6ProductionAdapter.contract_version,
    runtime_capable=True,
):
    registry = ArchitectureAdapterRegistry()
    registry.register(
        AdapterRegistration(
            architecture="v6_pipeline",
            adapter_identity=adapter_identity,
            contract_version=contract_version,
            factory=factory,
            authorized_workloads=(WorkloadKind.SCRIPTED_TEST,),
            runtime_capable=runtime_capable,
            supported_task_types=("classification",),
        )
    )
    return registry


class _WrongIdentityAdapter:
    adapter_identity = "vixana.v6.wrong-adapter"
    contract_version = ScriptedV6ProductionAdapter.contract_version

    def execute(self, request):  # pragma: no cover - identity blocks execution
        raise AssertionError("wrong adapter must not execute")


class _StartFailureAdapter:
    adapter_identity = ScriptedV6ProductionAdapter.adapter_identity
    contract_version = ScriptedV6ProductionAdapter.contract_version

    def start(self):
        raise RuntimeError("scripted adapter start failure")

    def execute(self, request):  # pragma: no cover - start blocks execution
        raise AssertionError("adapter must not execute after start failure")


@pytest.mark.parametrize(
    ("registry_factory", "expected_stage"),
    [
        (lambda: ArchitectureAdapterRegistry(), "REGISTRY_LOOKUP"),
        (
            lambda: _replacement_registry(
                ScriptedV6ProductionAdapter,
                adapter_identity="vixana.v6.wrong-registration",
            ),
            "REGISTRY_LOOKUP",
        ),
        (
            lambda: _replacement_registry(
                lambda: (_ for _ in ()).throw(RuntimeError("factory failed"))
            ),
            "ADAPTER_CONSTRUCTION",
        ),
        (
            lambda: _replacement_registry(
                ScriptedV6ProductionAdapter,
                runtime_capable=False,
            ),
            "REGISTRY_LOOKUP",
        ),
        (
            lambda: _replacement_registry(_WrongIdentityAdapter),
            "ADAPTER_CONSTRUCTION",
        ),
        (
            lambda: _replacement_registry(_StartFailureAdapter),
            "ADAPTER_START",
        ),
    ],
)
def test_every_dispatch_allocation_failure_is_an_admitted_run_failure(
    tmp_path, registry_factory, expected_stage
):
    ledger, _registry, commitment, _allocations, payload = _setup(tmp_path)
    assert commitment.dispatch_plan is not None
    request = ProductionExecutionRequest(
        plan=commitment.dispatch_plan,
        receipt=commitment.receipt,
        payload=payload,
    )

    with pytest.raises((ArchitectureIntegrityError, RuntimeError)):
        ProductionDispatchAuthority(
            registry_factory(),
            ledger=ledger,
        ).execute(request)

    failure = ledger.events[-1]
    assert failure.event_type is MigrationEventType.RUN_FAILED
    assert failure.payload["failure_stage"] == expected_stage
    assert not any(
        event.event_type is MigrationEventType.RUN_COMPLETED
        for event in ledger.events
    )


class _CompletionAdapter:
    adapter_identity = ScriptedV6ProductionAdapter.adapter_identity
    contract_version = ScriptedV6ProductionAdapter.contract_version

    def __init__(self, completion_state: str) -> None:
        self.completion_state = completion_state

    def execute(self, request):
        return ProductionAdapterResult(
            run_id=request.plan.run_id,
            executed_architecture="v6_pipeline",
            reported_architecture="v6_pipeline",
            completion_state=self.completion_state,
            deployable=False,
            scientific_evidence=False,
            result_identity=f"result_{self.completion_state.lower()}",
            payload={"evidence_scope": "SCRIPTED"},
        )


@pytest.mark.parametrize(
    ("completion_state", "event_type"),
    [
        ("COMPLETED", MigrationEventType.RUN_COMPLETED),
        ("COMPLETED_DEGRADED", MigrationEventType.RUN_COMPLETED_DEGRADED),
        ("CANCELLED", MigrationEventType.RUN_CANCELLED),
        ("FAILED", MigrationEventType.RUN_FAILED),
        ("ERROR", MigrationEventType.RUN_FAILED),
        (
            "INCOMPLETE_FINALIZATION",
            MigrationEventType.RUN_INCOMPLETE_FINALIZATION,
        ),
        ("BLOCKED", MigrationEventType.RUN_BLOCKED),
        ("PAUSED_FOR_REVIEW", MigrationEventType.RUN_PAUSED),
    ],
)
def test_adapter_completion_state_controls_the_terminal_event(
    tmp_path, completion_state, event_type
):
    ledger, _registry, commitment, _allocations, payload = _setup(tmp_path)
    assert commitment.dispatch_plan is not None
    registry = _replacement_registry(lambda: _CompletionAdapter(completion_state))

    result, _status = ProductionDispatchAuthority(
        registry,
        ledger=ledger,
    ).execute(
        ProductionExecutionRequest(
            plan=commitment.dispatch_plan,
            receipt=commitment.receipt,
            payload=payload,
        )
    )

    assert result.completion_state == completion_state
    assert ledger.events[-1].event_type is event_type


def test_unknown_completion_state_fails_instead_of_becoming_completed(tmp_path):
    ledger, _registry, commitment, _allocations, payload = _setup(tmp_path)
    assert commitment.dispatch_plan is not None
    registry = _replacement_registry(lambda: _CompletionAdapter("UNKNOWN"))

    with pytest.raises(ValueError, match="unsupported adapter completion state"):
        ProductionDispatchAuthority(registry, ledger=ledger).execute(
            ProductionExecutionRequest(
                plan=commitment.dispatch_plan,
                receipt=commitment.receipt,
                payload=payload,
            )
        )

    assert ledger.events[-1].event_type is MigrationEventType.RUN_FAILED
    assert ledger.events[-1].payload["failure_stage"] == "RESULT_CLASSIFICATION"
