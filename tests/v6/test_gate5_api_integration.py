from __future__ import annotations

import asyncio
import io
import json

import pytest
from fastapi import UploadFile

import backend.main as main
from backend.automl.v6.authorization import WorkloadKind
from backend.automl.v6.migration import MigrationAdmissionAuthority
from backend.automl.v6.migration_ledger import MigrationEventLedger
from backend.automl.v6.gate5_types import MigrationEventType
from backend.automl.v6.production_dispatch import (
    AdapterRegistration,
    ArchitectureAdapterRegistry,
    ScriptedV6ProductionAdapter,
)


@pytest.fixture(autouse=True)
def _isolate_main_runtime(monkeypatch, tmp_path):
    saved_runs = dict(main.RUNS)
    saved_live = dict(main.RUN_LIVE_STATES)
    saved_stops = dict(main.STOP_EVENTS)
    main.RUNS.clear()
    main.RUN_LIVE_STATES.clear()
    main.STOP_EVENTS.clear()
    monkeypatch.setattr(main, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(main, "session_containers_active", lambda: False)
    yield
    main.RUNS.clear()
    main.RUNS.update(saved_runs)
    main.RUN_LIVE_STATES.clear()
    main.RUN_LIVE_STATES.update(saved_live)
    main.STOP_EVENTS.clear()
    main.STOP_EVENTS.update(saved_stops)


def _authority(tmp_path):
    ledger = MigrationEventLedger(
        tmp_path / "_migration",
        clock=lambda: "2026-09-17T12:00:00Z",
    )
    return MigrationAdmissionAuthority(
        ledger=ledger,
        run_id_factory=lambda: "run_gate5_api",
    )


def _upload() -> UploadFile:
    return UploadFile(
        filename="dataset.csv",
        file=io.BytesIO(b"x,target\n1,0\n2,1\n"),
    )


async def _start(mode: str | None):
    return await main.start_run(
        file=_upload(),
        target_col="target",
        goal_metric=0.9,
        max_minutes=15,
        architecture_mode=mode,
        migration_policy_digest=None,
        task_type="classification",
        project_id=None,
        governance_mode=None,
        governanceMode=None,
        brain_v2_governance_mode=None,
        enable_governance=None,
        final_test_file=None,
        metadata_file=None,
        notebook_file=None,
        supplementary_files=[],
    )


def test_refused_v6_has_no_run_side_effects_or_adapter_allocation(
    monkeypatch, tmp_path
):
    authority = _authority(tmp_path)
    allocations: list[str] = []
    registry = ArchitectureAdapterRegistry()
    registry.register(
        AdapterRegistration(
            architecture="v6_pipeline",
            adapter_identity="vixana.v6.production-adapter",
            contract_version="1.0.0",
            factory=lambda: allocations.append("allocated"),
            authorized_workloads=(),
            runtime_capable=True,
            supported_task_types=("classification",),
        )
    )
    scheduled: list[object] = []
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "GATE5_REQUEST_WORKLOAD", WorkloadKind.TRAINING_WORKER)
    monkeypatch.setattr(main.asyncio, "create_task", lambda value: scheduled.append(value))

    response = asyncio.run(_start("v6_pipeline"))
    payload = json.loads(response.body)

    assert response.status_code == 403
    assert payload["request_status"] == "REQUEST_REFUSED"
    assert payload["refusal_code"] == "REFUSED_AUTHORIZATION"
    assert "run_id" not in payload
    assert payload["architecture_contract"]["admitted"] is None
    assert payload["architecture_contract"]["executed"] is None
    assert payload["architecture_contract"]["reported"] is None
    assert main.RUNS == {}
    assert main.RUN_LIVE_STATES == {}
    assert main.STOP_EVENTS == {}
    assert scheduled == []
    assert allocations == []
    assert not any(path.name.startswith("run_") for path in tmp_path.iterdir())


def test_scripted_v6_uses_real_api_and_worker_surface_without_training(
    monkeypatch, tmp_path
):
    authority = _authority(tmp_path)
    registry = ArchitectureAdapterRegistry()
    registry.register(
        AdapterRegistration(
            architecture="v6_pipeline",
            adapter_identity=ScriptedV6ProductionAdapter.adapter_identity,
            contract_version=ScriptedV6ProductionAdapter.contract_version,
            factory=ScriptedV6ProductionAdapter,
            authorized_workloads=(WorkloadKind.SCRIPTED_TEST,),
            runtime_capable=True,
            supported_task_types=("classification",),
        )
    )
    scheduled = []

    def capture(coroutine):
        scheduled.append(coroutine)
        return object()

    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "GATE5_REQUEST_WORKLOAD", WorkloadKind.SCRIPTED_TEST)
    monkeypatch.setattr(main.asyncio, "create_task", capture)

    response = asyncio.run(_start("v6_pipeline"))

    assert response["run_id"] == "run_gate5_api"
    assert response["architecture_contract"]["executed"] is None
    assert len(scheduled) == 1
    asyncio.run(scheduled.pop())
    status = main.RUNS["run_gate5_api"]["architecture_contract"]
    assert status["requested"] == "v6_pipeline"
    assert status["admitted"] == "v6_pipeline"
    assert status["executed"] == "v6_pipeline"
    assert status["reported"] == "v6_pipeline"
    assert main.RUNS["run_gate5_api"]["v6"]["scientific_evidence"] is False
    assert main.RUNS["run_gate5_api"]["v6"]["deployable"] is False
    assert main.RUNS["run_gate5_api"]["status"] == "failed"
    assert main.RUNS["run_gate5_api"]["stage"] == "failed"
    assert authority.ledger.events[-1].event_type is MigrationEventType.RUN_INCOMPLETE_FINALIZATION
    assert authority.ledger.events[-1].payload["completion_state"] == "INCOMPLETE_FINALIZATION"
    assert main.RUNS["run_gate5_api"]["v6"]["completion_state"] == "INCOMPLETE_FINALIZATION"


def test_default_governance_mode_is_canonical_in_admitted_custody(
    monkeypatch, tmp_path
):
    authority = _authority(tmp_path)
    registry = ArchitectureAdapterRegistry()
    registry.register(
        AdapterRegistration(
            architecture="v6_pipeline",
            adapter_identity=ScriptedV6ProductionAdapter.adapter_identity,
            contract_version=ScriptedV6ProductionAdapter.contract_version,
            factory=ScriptedV6ProductionAdapter,
            authorized_workloads=(WorkloadKind.SCRIPTED_TEST,),
            runtime_capable=True,
            supported_task_types=("classification",),
        )
    )
    scheduled = []
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "GATE5_REQUEST_WORKLOAD", WorkloadKind.SCRIPTED_TEST)
    monkeypatch.setattr(main.asyncio, "create_task", lambda value: scheduled.append(value))

    response = asyncio.run(_start("v6_pipeline"))

    try:
        state = main.RUNS[response["run_id"]]
        assert state["governance_mode"] is True
        assert state["_dispatch_plan"].input_contract.governance_enabled is True
        assert state["_dispatch_plan"].input_contract.digest == state["_dispatch_plan"].input_contract_digest
    finally:
        for coroutine in scheduled:
            coroutine.close()


def test_v5_request_response_and_runner_arguments_remain_observationally_stable(
    monkeypatch, tmp_path
):
    authority = _authority(tmp_path)
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", None)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "GATE5_REQUEST_WORKLOAD", WorkloadKind.TRAINING_WORKER)
    calls = []

    def fake_v5(run_id, csv_path, target_col, goal_metric, task_type_override=None):
        calls.append(
            {
                "run_id": run_id,
                "filename": csv_path.name,
                "target_col": target_col,
                "goal_metric": goal_metric,
                "task_type_override": task_type_override,
            }
        )
        main.RUNS[run_id]["stage"] = "completed"
        main.RUNS[run_id]["status"] = "completed"

    scheduled = []

    def capture(coroutine):
        scheduled.append(coroutine)
        return object()

    monkeypatch.setattr(main, "_run_v5_pipeline", fake_v5)
    monkeypatch.setattr(main.asyncio, "create_task", capture)

    response = asyncio.run(_start("v5_pipeline"))
    legacy_snapshot = {
        key: response[key]
        for key in (
            "run_id",
            "final_test_locked",
            "task_type_override",
            "governance_mode",
            "governance_mode_label",
            "architecture_mode",
            "architecture_version",
            "hybrid_v3_active",
        )
    }
    assert legacy_snapshot == {
        "run_id": "run_gate5_api",
        "final_test_locked": False,
        "task_type_override": "classification",
        "governance_mode": True,
        "governance_mode_label": "On",
        "architecture_mode": "v5_pipeline",
        "architecture_version": "v5_pipeline",
        "hybrid_v3_active": False,
    }
    asyncio.run(scheduled.pop())
    assert calls == [
        {
            "run_id": "run_gate5_api",
            "filename": "dataset.csv",
            "target_col": "target",
            "goal_metric": 0.9,
            "task_type_override": "classification",
        }
    ]


def test_capabilities_are_descriptive_and_server_derived(monkeypatch, tmp_path):
    authority = _authority(tmp_path)
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", None)

    payload = asyncio.run(main.get_architecture_capabilities())

    assert payload["descriptive_only"] is True
    assert payload["default_architecture"] == "v5_pipeline"
    assert payload["rollout_state"] == "V5_DEFAULT_V6_OPT_IN"
    assert payload["v6_real_execution_authorized"] is False
    assert payload["v6_runtime_capable"] is False
    assert "v5_pipeline" in payload["selectable_architectures"]
    assert "v6_pipeline" not in payload["selectable_architectures"]
