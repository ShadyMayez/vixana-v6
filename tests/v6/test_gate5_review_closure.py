from __future__ import annotations

import asyncio
import io
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, UploadFile

import backend.main as main
from backend.automl.v6.authorization import WorkloadKind
from backend.automl.v6.canonical import canonical_digest, to_primitive
from backend.automl.v6.gate5_inputs import digest_path
from backend.automl.v6.gate5_types import (
    ArchitectureIntegrityError,
    ExecutionLocation,
    ExecutionRouteIdentity,
    InFlightRule,
    MigrationEventType,
    MigrationPolicy,
    MigrationPolicyAction,
    PolicyActivationCapability,
    RolloutState,
)


@pytest.fixture(autouse=True)
def _isolate_main_state(monkeypatch, tmp_path):
    saved_runs = dict(main.RUNS)
    saved_live = dict(main.RUN_LIVE_STATES)
    saved_stops = dict(main.STOP_EVENTS)
    output_dir = tmp_path / "outputs"
    output_dir.mkdir()
    monkeypatch.setattr(main, "OUTPUTS_DIR", output_dir)
    main.RUNS.clear()
    main.RUN_LIVE_STATES.clear()
    main.STOP_EVENTS.clear()
    yield
    main.RUNS.clear()
    main.RUNS.update(saved_runs)
    main.RUN_LIVE_STATES.clear()
    main.RUN_LIVE_STATES.update(saved_live)
    main.STOP_EVENTS.clear()
    main.STOP_EVENTS.update(saved_stops)
from backend.automl.v6.migration import MigrationAdmissionAuthority, MigrationAdmissionRequest
from backend.automl.v6.migration_ledger import MigrationEventLedger
from backend.automl.v6.production_dispatch import (
    AdapterRegistration,
    ArchitectureAdapterRegistry,
    ProductionDispatchAuthority,
    ProductionExecutionRequest,
    ScriptedV6ProductionAdapter,
)
from backend.session_containers import (
    SessionContainerError,
    SessionContainerManager,
    SessionProject,
    SessionRouteCustodyConflict,
    SessionRouteResolution,
)


def _authority(tmp_path, name: str = "migration") -> MigrationAdmissionAuthority:
    return MigrationAdmissionAuthority(
        ledger=MigrationEventLedger(
            tmp_path / name,
            clock=lambda: "2026-09-17T12:00:00Z",
        ),
        run_id_factory=lambda: "run_gate5_closure",
    )


def _registry() -> ArchitectureAdapterRegistry:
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
    return registry


def _committed(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    dataset = tmp_path / "dataset.csv"
    dataset.write_text("x,target\n1,0\n2,1\n", encoding="utf-8")
    authority = _authority(tmp_path)
    registry = _registry()
    request = MigrationAdmissionRequest(
        request_id="request_gate5_closure",
        architecture_mode="v6_pipeline",
        target_column="target",
        task_type="classification",
        filename=dataset.name,
        goal_metric=0.9,
        max_minutes=15,
        dataset_digest=digest_path(dataset),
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
    commitment = authority.admit(
        request,
        capabilities=registry.capabilities(
            policy=authority.policy,
            workload=WorkloadKind.SCRIPTED_TEST,
        ),
    )
    assert commitment.dispatch_plan is not None
    payload = {
        "run_id": "run_gate5_closure",
        "csv_path": dataset,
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
    execution = ProductionExecutionRequest(
        plan=commitment.dispatch_plan,
        receipt=commitment.receipt,
        payload=payload,
    )
    return authority, registry, commitment, execution


def _persist_committed_custody(commitment, execution):
    assert commitment.receipt.run_id is not None
    run_dir = main.OUTPUTS_DIR / commitment.receipt.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    return main._persist_gate5_run_custody(
        run_dir=run_dir,
        commitment=commitment,
        csv_path=execution.payload["csv_path"],
        final_test_path=execution.payload["final_test_path"],
        context_paths=execution.payload["context_input_paths"],
        forced_hypotheses=execution.payload["forced_hypotheses"],
        improvement_note=execution.payload["improvement_note"],
        governance_enabled=execution.payload["governance_enabled"],
    )


def _remote_container_payload(
    tmp_path,
    *,
    project_id: str = "project_gate5",
    run_id: str = "run_v5_worker",
):
    authority = MigrationAdmissionAuthority(
        ledger=MigrationEventLedger(
            tmp_path / "remote-ledger",
            clock=lambda: "2026-09-17T12:00:00Z",
        ),
        run_id_factory=lambda: run_id,
    )
    registry = ArchitectureAdapterRegistry()
    registry.register(
        AdapterRegistration(
            architecture="v5_pipeline",
            adapter_identity="backend.main._run_v5_pipeline",
            contract_version="legacy-v5_pipeline/1.0",
            factory=lambda: ScriptedV6ProductionAdapter(),
            authorized_workloads=(WorkloadKind.TRAINING_WORKER,),
            runtime_capable=True,
            supported_task_types=(),
        )
    )
    request = MigrationAdmissionRequest(
        request_id="request_remote_container",
        architecture_mode="v5_pipeline",
        target_column="target",
        task_type="classification",
        filename="dataset.csv",
        goal_metric=0.9,
        max_minutes=15,
        dataset_digest="a" * 64,
        execution_max_minutes=15,
        final_test_digest=None,
        context_inputs_digest=canonical_digest(()),
        forced_hypotheses_digest=canonical_digest(None),
        improvement_note_digest=canonical_digest(""),
        resource_policy_identity="gate5.resource-policy/1.0:test",
        split_input_policy_identity="gate5.split-input-policy/not-applicable",
        governance_enabled=True,
        execution_route=ExecutionRouteIdentity(
            location=ExecutionLocation.SESSION_CONTAINER,
            owner_identity=project_id,
        ),
        requested_policy_digest=None,
        workload=WorkloadKind.TRAINING_WORKER,
    )
    commitment = authority.admit(
        request,
        capabilities=registry.capabilities(
            policy=authority.policy,
            workload=WorkloadKind.TRAINING_WORKER,
        ),
    )
    assert commitment.dispatch_plan is not None
    return {
        "run_id": run_id,
        "architecture_mode": "v5_pipeline",
        "architecture_contract": main._admitted_architecture_contract(
            commitment
        ).to_dict(),
        "migration_receipt": to_primitive(commitment.receipt),
        "dispatch_plan": to_primitive(commitment.dispatch_plan),
    }


def _session_manager(tmp_path, monkeypatch) -> tuple[SessionContainerManager, SessionProject]:
    monkeypatch.setenv("VIXANA_BACKEND_ROLE", "orchestrator")
    monkeypatch.setenv("VIXANA_SESSION_CONTAINERS_ENABLED", "true")
    manager = SessionContainerManager(
        root_dir=tmp_path,
        db_path=tmp_path / "session-projects.db",
        workspace_root=tmp_path / "sessions",
    )
    project = SessionProject(
        project_id="project_gate5",
        container_name="vixana-project_gate5",
        host_port=18765,
        workspace_path=str(tmp_path / "sessions" / "project_gate5"),
        status="running",
        created_at="2026-09-17T12:00:00Z",
        updated_at="2026-09-17T12:00:00Z",
    )
    manager._upsert_project(project)
    return manager, project


def _persist_remote_handoff(
    manager: SessionContainerManager,
    project: SessionProject,
    tmp_path: Path,
    *,
    request_id: str,
):
    prepared = manager.prepare_run_handoff(
        orchestrator_request_id=request_id,
        project=project,
    )
    payload = _remote_container_payload(tmp_path)
    run_id, receipt, plan = main._validate_remote_container_admission(
        payload=payload,
        project=project,
    )
    remote = manager.record_remote_admission(
        prepared,
        run_id=run_id,
        admission_receipt_identity=receipt.receipt_id,
        admission_receipt_digest=receipt.digest,
        dispatch_plan_identity=plan.plan_id,
        dispatch_plan_digest=plan.digest,
        architecture=plan.architecture,
        migration_policy_identity=receipt.migration_policy_identity,
        admission_sequence=receipt.sequence,
        commitment_event_identity=receipt.commitment_event_id,
    )
    return run_id, receipt, plan, remote


def _write_remote_handoff_copy(
    manager: SessionContainerManager,
    handoff,
    *,
    filename: str,
) -> Path:
    payload = handoff.to_dict()
    payload["record_digest"] = handoff.digest
    path = manager.handoff_root / f"{filename}.remote_admitted.json"
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _v5_registry() -> ArchitectureAdapterRegistry:
    registry = ArchitectureAdapterRegistry()
    registry.register(
        AdapterRegistration(
            architecture="v5_pipeline",
            adapter_identity="backend.main._run_v5_pipeline",
            contract_version="legacy-v5_pipeline/1.0",
            factory=lambda: ScriptedV6ProductionAdapter(),
            authorized_workloads=(WorkloadKind.TRAINING_WORKER,),
            runtime_capable=True,
            supported_task_types=(),
        )
    )
    return registry


def test_dispatch_requires_authoritative_ledger_membership(tmp_path):
    authority, registry, commitment, execution = _committed(tmp_path)
    ProductionDispatchAuthority(registry, ledger=authority.ledger).verify(execution)

    absent = MigrationEventLedger(tmp_path / "absent")
    with pytest.raises(ArchitectureIntegrityError, match="committed migration custody"):
        ProductionDispatchAuthority(registry, ledger=absent).verify(execution)


def test_forged_matching_receipt_and_plan_are_rejected(tmp_path):
    _authority_source, registry, commitment, execution = _committed(tmp_path)
    forged_receipt = replace(
        commitment.receipt,
        run_id="run_gate5_forged",
        receipt_id="migration_receipt_forged",
    )
    forged_plan = replace(
        commitment.dispatch_plan,
        run_id="run_gate5_forged",
        plan_id="dispatch_plan_forged",
        admission_receipt_digest=forged_receipt.digest,
    )
    forged_payload = {**execution.payload, "run_id": "run_gate5_forged"}

    with pytest.raises(ArchitectureIntegrityError, match="committed migration custody"):
        ProductionDispatchAuthority(
            registry,
            ledger=MigrationEventLedger(tmp_path / "forged"),
        ).verify(
            ProductionExecutionRequest(
                plan=forged_plan,
                receipt=forged_receipt,
                payload=forged_payload,
            )
        )


@pytest.mark.parametrize(
    ("receipt_change", "message"),
    [
        ({"sequence": 99}, "sequence"),
        ({"commitment_event_id": "migration_event_wrong"}, "event identity"),
    ],
)
def test_wrong_commitment_position_or_identity_is_rejected(
    tmp_path, receipt_change, message
):
    authority, registry, commitment, execution = _committed(tmp_path)
    receipt = replace(commitment.receipt, **receipt_change)
    plan = replace(
        commitment.dispatch_plan,
        admission_receipt_digest=receipt.digest,
    )
    with pytest.raises(ArchitectureIntegrityError, match="committed migration custody"):
        ProductionDispatchAuthority(registry, ledger=authority.ledger).verify(
            replace(execution, receipt=receipt, plan=plan)
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("target_col", "other_target"),
        ("task_type_override", "regression"),
        ("goal_metric", 0.8),
        ("requested_max_minutes", 10),
        ("max_minutes", 10),
        ("improvement_note", "changed"),
        ("resource_policy_identity", "other-policy"),
        ("governance_enabled", False),
    ],
)
def test_execution_input_changes_fail_closed(tmp_path, field, value):
    authority, registry, _commitment, execution = _committed(tmp_path)
    changed = {**execution.payload, field: value}
    with pytest.raises(ArchitectureIntegrityError, match="execution input contract mismatch"):
        ProductionDispatchAuthority(registry, ledger=authority.ledger).verify(
            replace(execution, payload=changed)
        )


def test_changed_dataset_and_payload_shape_fail_closed(tmp_path):
    authority, registry, _commitment, execution = _committed(tmp_path)
    execution.payload["csv_path"].write_text("x,target\n9,1\n", encoding="utf-8")
    dispatcher = ProductionDispatchAuthority(registry, ledger=authority.ledger)
    with pytest.raises(ArchitectureIntegrityError, match="dataset_digest"):
        dispatcher.verify(execution)

    _authority2, registry2, _commitment2, execution2 = _committed(tmp_path / "second")
    extra = {**execution2.payload, "uncommitted_option": True}
    with pytest.raises(ArchitectureIntegrityError, match="payload fields"):
        ProductionDispatchAuthority(registry2, ledger=_authority2.ledger).verify(
            replace(execution2, payload=extra)
        )


def test_missing_execution_file_fails_as_architecture_integrity(tmp_path):
    authority, registry, _commitment, execution = _committed(tmp_path)
    execution.payload["csv_path"].unlink()

    with pytest.raises(ArchitectureIntegrityError, match="cannot be proven"):
        ProductionDispatchAuthority(registry, ledger=authority.ledger).verify(
            execution
        )

    assert [event.event_type for event in authority.ledger.events[-2:]] == [
        MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE,
        MigrationEventType.RUN_FAILED,
    ]


def _activation_capability(
    authority: MigrationAdmissionAuthority,
    proposed: MigrationPolicy,
    *,
    action: MigrationPolicyAction = MigrationPolicyAction.ROLLBACK,
    suffix: str = "closure",
) -> PolicyActivationCapability:
    return PolicyActivationCapability(
        capability_id=f"migration_capability_{suffix}",
        actor_identity="operator:gate5-test",
        issuer="gate5-scripted-authority",
        allowed_actions=(action,),
        expected_current_policy_identity=authority.policy.identity.value,
        proposed_policy_identity=proposed.identity.value,
        allowed_in_flight_rules=(InFlightRule.ALLOW_ADMITTED_TO_FINISH,),
        expected_next_sequence=authority.ledger.next_sequence,
        expected_previous_event_digest=authority.ledger.previous_digest,
        evidence_ref="gate5-review-closure",
    )


def test_policy_activation_requires_exact_typed_single_use_authority(tmp_path):
    authority = _authority(tmp_path)
    proposed = MigrationPolicy(
        rollout_state=RolloutState.V5_DEFAULT_V6_DISABLED,
        policy_version="1.0.1",
    )
    with pytest.raises(PermissionError, match="typed"):
        authority.activate_policy(  # type: ignore[arg-type]
            proposed,
            capability="operator:fake",
            action=MigrationPolicyAction.ROLLBACK,
            reason_code="TEST",
        )
    wrong_action = _activation_capability(
        authority,
        proposed,
        action=MigrationPolicyAction.ACTIVATE,
        suffix="wrong-action",
    )
    with pytest.raises(PermissionError, match="action"):
        authority.activate_policy(
            proposed,
            capability=wrong_action,
            action=MigrationPolicyAction.ROLLBACK,
            reason_code="TEST",
        )
    capability = _activation_capability(authority, proposed)
    authority.activate_policy(
        proposed,
        capability=capability,
        action=MigrationPolicyAction.ROLLBACK,
        reason_code="TEST",
    )
    assert authority.policy == proposed
    with pytest.raises(PermissionError, match="already consumed"):
        authority.activate_policy(
            proposed,
            capability=capability,
            action=MigrationPolicyAction.ROLLBACK,
            reason_code="REPLAY",
        )


def test_policy_activation_capability_binds_exact_ledger_context(tmp_path):
    authority = _authority(tmp_path)
    proposed = MigrationPolicy(
        rollout_state=RolloutState.V5_DEFAULT_V6_DISABLED,
        policy_version="1.0.1",
    )
    capability = _activation_capability(authority, proposed, suffix="stale-chain")
    authority.ledger.recommend_rollback(
        migration_policy_identity=authority.policy.identity.value,
        rule_identity="gate5.health-rule/1.0",
        evidence_refs=("scripted-health-evidence",),
        reason_code="SCRIPTED_THRESHOLD",
    )

    with pytest.raises(PermissionError, match="sequence is stale"):
        authority.activate_policy(
            proposed,
            capability=capability,
            action=MigrationPolicyAction.ROLLBACK,
            reason_code="STALE_CONTEXT",
        )

    assert authority.policy.rollout_state is RolloutState.V5_DEFAULT_V6_OPT_IN


def test_stale_admission_evaluation_cannot_commit_after_policy_change(tmp_path):
    authority, registry, _commitment, _execution = _committed(tmp_path)
    request = MigrationAdmissionRequest(
        request_id="request_stale_evaluation",
        architecture_mode="v6_pipeline",
        target_column="target",
        task_type="classification",
        filename="dataset.csv",
        goal_metric=0.9,
        max_minutes=15,
        dataset_digest="a" * 64,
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
    evaluation = authority.evaluate(
        request,
        capabilities=registry.capabilities(
            policy=authority.policy,
            workload=WorkloadKind.SCRIPTED_TEST,
        ),
    )
    proposed = MigrationPolicy(
        rollout_state=RolloutState.V6_DEFAULT_V5_AVAILABLE,
        policy_version="1.0.1",
    )
    authority.activate_policy(
        proposed,
        capability=_activation_capability(
            authority,
            proposed,
            action=MigrationPolicyAction.ACTIVATE,
            suffix="stale",
        ),
        action=MigrationPolicyAction.ACTIVATE,
        reason_code="TEST_POLICY_CHANGE",
    )
    with pytest.raises(ValueError, match="stale"):
        authority.commit(evaluation)


def test_observability_is_advisory_and_records_terminal_events(tmp_path):
    authority, registry, _commitment, execution = _committed(tmp_path)
    dispatcher = ProductionDispatchAuthority(registry, ledger=authority.ledger)
    dispatcher.execute(execution)
    prior_policy = authority.policy
    event = authority.ledger.recommend_rollback(
        migration_policy_identity=prior_policy.identity.value,
        rule_identity="gate5.health-rule/1.0",
        evidence_refs=("run_gate5_closure",),
        reason_code="SCRIPTED_THRESHOLD",
    )
    assert event.event_type is MigrationEventType.ROLLBACK_RECOMMENDED
    assert authority.policy == prior_policy
    health = authority.ledger.health_view()
    assert health["authoritative"] is False
    assert health["event_counts"]["RUN_COMPLETED"] == 0
    assert health["event_counts"]["RUN_INCOMPLETE_FINALIZATION"] == 1


def test_restart_reconstructs_original_custody_after_rollout_change(monkeypatch, tmp_path):
    authority, registry, commitment, execution = _committed(tmp_path)
    _persist_committed_custody(commitment, execution)
    state = {"resolution_source": "gate5_admission_receipt"}
    changed = MigrationPolicy(
        rollout_state=RolloutState.V6_DEFAULT_V5_AVAILABLE,
        policy_version="1.0.1",
    )
    authority.activate_policy(
        changed,
        capability=_activation_capability(
            authority,
            changed,
            action=MigrationPolicyAction.ACTIVATE,
            suffix="restart",
        ),
        action=MigrationPolicyAction.ACTIVATE,
        reason_code="DEFAULT_CHANGED",
    )
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)

    restored = main._restore_gate5_execution_request(
        run_id="run_gate5_closure",
        state=state,
    )

    assert restored is not None
    assert restored.plan.digest == commitment.dispatch_plan.digest
    assert restored.receipt.digest == commitment.receipt.digest
    assert state["dispatch_plan"] == to_primitive(commitment.dispatch_plan)
    assert state["migration_receipt"] == to_primitive(commitment.receipt)


def test_restart_missing_persisted_custody_fails_closed(monkeypatch, tmp_path):
    authority, registry, _commitment, _execution = _committed(tmp_path)
    state = {"resolution_source": "gate5_admission_receipt"}
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    with pytest.raises(ValueError, match="persisted Gate 5 custody is missing"):
        main._restore_gate5_execution_request(
            run_id="run_gate5_closure",
            state=state,
        )


@pytest.mark.parametrize(
    "failure_stage",
    [
        "RESUME_HYPOTHESIS_UPDATE",
        "RESUME_STATE_MUTATION",
        "RESUME_PAUSED_MARKER_REMOVAL",
        "RESUME_TASK_SCHEDULING",
    ],
)
def test_every_post_custody_resume_failure_is_an_admitted_run_failure(
    monkeypatch, tmp_path, failure_stage
):
    authority, registry, commitment, execution = _committed(tmp_path)
    _persist_committed_custody(commitment, execution)
    run_id = commitment.receipt.run_id
    assert run_id is not None
    run_dir = main.OUTPUTS_DIR / run_id
    custody_path = run_dir / main.GATE5_CUSTODY_FILENAME
    custody_before = custody_path.read_bytes()
    paused_file = run_dir / "paused_hypothesis.json"
    paused_file.write_text("{}", encoding="utf-8")
    state = {
        "resolution_source": "gate5_admission_receipt",
        "architecture_mode": "v6_pipeline",
        "migration_receipt": to_primitive(commitment.receipt),
        "dispatch_plan": to_primitive(commitment.dispatch_plan),
        "status": "paused_for_review",
        "stage": "paused_for_review",
    }
    main.RUNS[run_id] = state
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "_append_resumed_hypothesis", lambda **_kwargs: None)
    monkeypatch.setattr(main, "sync_run_fields", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(main, "push_message", lambda *_args, **_kwargs: None)
    v5_calls = []
    monkeypatch.setattr(
        main,
        "_run_v5_pipeline",
        lambda *_args, **_kwargs: v5_calls.append((_args, _kwargs)),
    )

    def fail_at_stage(stage):
        if stage == failure_stage:
            raise RuntimeError(f"injected {stage} failure")

    monkeypatch.setattr(main, "_gate5_resume_checkpoint", fail_at_stage)

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            main._resume_admitted_gate5_run(
                run_id=run_id,
                state=state,
                run_dir=run_dir,
                paused_file=paused_file,
                validated_plan=SimpleNamespace(model_dump=lambda: {}),
                paused_iteration=1,
                execution=execution,
            )
        )

    assert error.value.detail["failure_stage"] == failure_stage
    assert custody_path.read_bytes() == custody_before
    failures = [
        event
        for event in authority.ledger.events
        if event.run_id == run_id
        and event.event_type is MigrationEventType.RUN_FAILED
    ]
    assert len(failures) == 1
    assert failures[0].payload["failure_stage"] == failure_stage
    assert not any(
        event.event_type
        in {
            MigrationEventType.RUN_COMPLETED,
            MigrationEventType.RUN_COMPLETED_DEGRADED,
            MigrationEventType.RUN_INCOMPLETE_FINALIZATION,
        }
        for event in authority.ledger.events
    )
    assert state["architecture_mode"] == "v6_pipeline"
    assert state["dispatch_plan"] == to_primitive(commitment.dispatch_plan)
    assert state["status"] == "failed"
    assert v5_calls == []


@pytest.mark.parametrize("mutation", ["missing_plan", "tampered_plan"])
def test_restart_rejects_incomplete_or_tampered_persisted_plan(
    monkeypatch, tmp_path, mutation
):
    authority, registry, commitment, execution = _committed(tmp_path)
    _persist_committed_custody(commitment, execution)
    custody_path = (
        main.OUTPUTS_DIR / "run_gate5_closure" / main.GATE5_CUSTODY_FILENAME
    )
    raw = json.loads(custody_path.read_text(encoding="utf-8"))
    if mutation == "missing_plan":
        raw.pop("dispatch_plan")
    else:
        raw["dispatch_plan"]["plan_id"] = "dispatch_plan_tampered"
    custody_path.write_text(json.dumps(raw), encoding="utf-8")
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)

    with pytest.raises(ValueError):
        main._restore_gate5_execution_request(
            run_id="run_gate5_closure",
            state={"resolution_source": "gate5_admission_receipt"},
        )


def test_restart_rejects_dispatch_mismatch_broken_ledger_and_missing_adapter(
    monkeypatch, tmp_path
):
    authority, registry, commitment, execution = _committed(tmp_path)
    _persist_committed_custody(commitment, execution)
    base_state = {
        "resolution_source": "gate5_admission_receipt",
        "migration_receipt": to_primitive(commitment.receipt),
        "dispatch_plan": to_primitive(commitment.dispatch_plan),
        "source_csv_path": str(execution.payload["csv_path"]),
        "target_col": "target",
        "task_type_override": "classification",
        "goal_metric": 0.9,
        "requested_max_minutes": 15,
        "max_minutes": 15,
        "gate5_forced_hypotheses": None,
        "gate5_improvement_note": "",
        "final_test_csv_path": "",
        "context_input_paths": [],
        "gate5_resource_policy_identity": "gate5.resource-policy/1.0:test",
    }
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)

    mismatched = {**base_state, "dispatch_plan": dict(base_state["dispatch_plan"])}
    mismatched["dispatch_plan"]["plan_id"] = "dispatch_plan_mismatched"
    with pytest.raises(ValueError, match="dispatch plan differs"):
        main._restore_gate5_execution_request(
            run_id="run_gate5_closure",
            state=mismatched,
        )

    empty_authority = _authority(tmp_path, "empty-ledger")
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", empty_authority)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    with pytest.raises(ArchitectureIntegrityError, match="committed migration custody"):
        main._restore_gate5_execution_request(
            run_id="run_gate5_closure",
            state=dict(base_state),
        )

    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", ArchitectureAdapterRegistry())
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    with pytest.raises(ArchitectureIntegrityError, match="no exact adapter"):
        main._restore_gate5_execution_request(
            run_id="run_gate5_closure",
            state=dict(base_state),
        )


def test_tampered_admission_commitment_fails_after_restart(tmp_path):
    authority, _registry_value, _commitment, _execution = _committed(tmp_path)
    event_path = tmp_path / "migration" / "event_00000001.json"
    raw = json.loads(event_path.read_text(encoding="utf-8"))
    raw["payload"]["dispatch_plan"]["adapter_identity"] = "forged.adapter"
    event_path.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="digest"):
        MigrationEventLedger(tmp_path / "migration")


def _upload() -> UploadFile:
    return UploadFile(filename="dataset.csv", file=io.BytesIO(b"x,target\n1,0\n2,1\n"))


async def _start_v6():
    return await _start_mode("v6_pipeline")


async def _start_mode(mode: str):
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


def _configure_scripted_start(monkeypatch, tmp_path):
    authority = _authority(tmp_path)
    registry = _registry()
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "GATE5_REQUEST_WORKLOAD", WorkloadKind.SCRIPTED_TEST)
    return authority, registry


@pytest.mark.parametrize(
    "failure_stage",
    [
        "RUN_STATE_CREATION",
        "RUNTIME_ALLOCATION",
        "DIRECTORY_SETUP",
        "UPLOAD_INPUT_PREPARATION",
        "CUSTODY_PERSISTENCE",
        "INPUT_PARSING",
        "RUN_METADATA_CREATION",
        "BACKGROUND_TASK_SCHEDULING",
    ],
)
def test_every_post_admission_setup_stage_records_run_failure(
    monkeypatch, tmp_path, failure_stage
):
    authority, _registry_value = _configure_scripted_start(monkeypatch, tmp_path)

    def fail_at_stage(stage):
        if stage == failure_stage:
            raise RuntimeError(f"injected {stage} failure")

    monkeypatch.setattr(main, "_gate5_setup_checkpoint", fail_at_stage)

    with pytest.raises(HTTPException) as error:
        asyncio.run(_start_v6())

    assert error.value.status_code == 500
    assert error.value.detail["failure_stage"] == failure_stage
    event_types = [event.event_type for event in authority.ledger.events]
    assert MigrationEventType.ADMISSION_COMMITTED in event_types
    assert event_types[-1] is MigrationEventType.RUN_FAILED
    assert authority.ledger.events[-1].payload["failure_stage"] == failure_stage
    assert not any(
        event_type
        in {
            MigrationEventType.RUN_COMPLETED,
            MigrationEventType.RUN_COMPLETED_DEGRADED,
            MigrationEventType.RUN_INCOMPLETE_FINALIZATION,
        }
        for event_type in event_types
    )
    assert MigrationEventType.ADAPTER_STARTED not in event_types


def test_improvement_child_setup_uses_the_same_failure_boundary(
    monkeypatch, tmp_path
):
    authority, registry, commitment, execution = _committed(tmp_path)
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)

    def fail_at_metadata(stage):
        if stage == "RUN_METADATA_CREATION":
            raise RuntimeError("injected child metadata failure")

    monkeypatch.setattr(main, "_gate5_setup_checkpoint", fail_at_metadata)

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            main._setup_admitted_gate5_improvement_run(
                parent_run_id="run_parent",
                parent_state={"task_type_override": "classification"},
                commitment=commitment,
                source_csv_path=execution.payload["csv_path"],
                target_col="target",
                goal_metric=0.9,
                child_run_minutes=15,
                forced_hypotheses=None,
                improvement_note="",
                final_test_path=None,
                context_paths=(),
                resource_policy_identity="gate5.resource-policy/1.0:test",
                governance_enabled=True,
            )
        )

    assert error.value.detail["failure_stage"] == "RUN_METADATA_CREATION"
    assert authority.ledger.events[-1].event_type is MigrationEventType.RUN_FAILED
    assert authority.ledger.events[-1].payload["failure_stage"] == "RUN_METADATA_CREATION"


def test_async_failure_before_dispatch_authority_still_records_run_failure(
    monkeypatch, tmp_path
):
    authority, _registry_value = _configure_scripted_start(monkeypatch, tmp_path)
    scheduled = []
    monkeypatch.setattr(
        main.asyncio,
        "create_task",
        lambda coroutine: scheduled.append(coroutine),
    )
    response = asyncio.run(_start_v6())
    monkeypatch.setattr(
        main,
        "_get_gate5_dispatch_authority",
        lambda: (_ for _ in ()).throw(RuntimeError("dispatcher unavailable")),
    )

    asyncio.run(scheduled.pop())

    state = main.RUNS[response["run_id"]]
    assert state["stage"] == "failed"
    assert state["error"] == "dispatcher unavailable"
    assert authority.ledger.events[-1].event_type is MigrationEventType.RUN_FAILED
    assert authority.ledger.events[-1].payload["failure_stage"] == "ASYNC_PIPELINE_EXECUTION"


def test_local_v6_lifecycle_routes_ignore_current_container_configuration(
    monkeypatch, tmp_path
):
    _authority_value, _registry_value = _configure_scripted_start(
        monkeypatch, tmp_path
    )
    scheduled = []
    proxy_calls = []
    container_enabled = {"value": True}
    monkeypatch.setattr(
        main,
        "session_containers_active",
        lambda: container_enabled["value"],
    )
    monkeypatch.setattr(
        main,
        "_proxy_json_to_worker",
        lambda *args, **kwargs: proxy_calls.append((args, kwargs)),
    )
    monkeypatch.setattr(
        main.asyncio,
        "create_task",
        lambda coroutine: scheduled.append(coroutine),
    )

    response = asyncio.run(_start_v6())
    run_id = response["run_id"]
    try:
        assert main._proxy_project_for_run(run_id) is None
        status = asyncio.run(main.get_status(run_id))
        assert status["architecture_mode"] == "v6_pipeline"

        with pytest.raises(HTTPException, match="not in paused state"):
            asyncio.run(main.resume_run(run_id, {}))

        stop = asyncio.run(main._request_stop(run_id))
        assert stop["run_id"] == run_id
        assert stop["status"] == "finalizing"
        container_enabled["value"] = False
        assert main._proxy_project_for_run(run_id) is None
        container_enabled["value"] = True
        assert main._proxy_project_for_run(run_id) is None
        assert proxy_calls == []
    finally:
        for coroutine in scheduled:
            coroutine.close()


def test_admitted_cancellation_failure_is_contained_as_run_failure(
    monkeypatch, tmp_path
):
    authority, registry, commitment, execution = _committed(tmp_path)
    _persist_committed_custody(commitment, execution)
    run_id = commitment.receipt.run_id
    assert run_id is not None
    main.RUNS[run_id] = {
        "resolution_source": "gate5_admission_receipt",
        "architecture_mode": "v6_pipeline",
        "migration_receipt": to_primitive(commitment.receipt),
        "dispatch_plan": to_primitive(commitment.dispatch_plan),
        "execution_route": to_primitive(commitment.dispatch_plan.execution_route),
        "status": "running",
        "stage": "running",
        "agent_messages": [],
    }
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(
        main,
        "sync_run_fields",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("injected cancellation persistence failure")
        ),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(main._request_stop(run_id))

    assert error.value.detail["failure_stage"] == "CANCELLATION_LOCAL_MUTATION"
    failures = [
        event
        for event in authority.ledger.events
        if event.run_id == run_id
        and event.event_type is MigrationEventType.RUN_FAILED
    ]
    assert len(failures) == 1
    assert failures[0].payload["reason_code"] == "CANCELLATION_REQUEST_FAILED"
    assert main.RUNS[run_id]["architecture_mode"] == "v6_pipeline"
    assert main.RUNS[run_id]["status"] == "failed"


def test_global_cancellation_contains_admitted_run_failure(monkeypatch, tmp_path):
    authority, registry, commitment, execution = _committed(tmp_path)
    _persist_committed_custody(commitment, execution)
    run_id = commitment.receipt.run_id
    assert run_id is not None
    main.RUNS[run_id] = {
        "resolution_source": "gate5_admission_receipt",
        "architecture_mode": "v6_pipeline",
        "migration_receipt": to_primitive(commitment.receipt),
        "dispatch_plan": to_primitive(commitment.dispatch_plan),
        "status": "running",
        "stage": "running",
    }
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "transition_run_state", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        main,
        "sync_run_fields",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("injected global cancellation failure")
        ),
    )

    response = asyncio.run(main.stop_all_runs())

    assert response["status"] == "partial_failure"
    assert response["failed_run_ids"] == [run_id]
    failures = [
        event
        for event in authority.ledger.events
        if event.run_id == run_id
        and event.event_type is MigrationEventType.RUN_FAILED
    ]
    assert len(failures) == 1
    assert failures[0].payload["failure_stage"] == "GLOBAL_CANCELLATION_REQUEST"
    assert main.RUNS[run_id]["status"] == "failed"


def test_wrong_or_missing_committed_route_custody_fails_closed(
    monkeypatch, tmp_path
):
    _authority_value, _registry_value = _configure_scripted_start(
        monkeypatch, tmp_path
    )
    scheduled = []
    monkeypatch.setattr(main, "session_containers_active", lambda: True)
    monkeypatch.setattr(
        main.asyncio,
        "create_task",
        lambda coroutine: scheduled.append(coroutine),
    )
    response = asyncio.run(_start_v6())
    run_id = response["run_id"]
    try:
        state = main.RUNS[run_id]
        state["execution_route"] = to_primitive(
            ExecutionRouteIdentity(
                location=ExecutionLocation.SESSION_CONTAINER,
                owner_identity="project_wrong",
            )
        )
        with pytest.raises(HTTPException) as wrong:
            main._proxy_project_for_run(run_id)
        assert wrong.value.status_code == 409

        state.pop("execution_route")
        state.pop("dispatch_plan")
        custody_path = main.OUTPUTS_DIR / run_id / main.GATE5_CUSTODY_FILENAME
        custody_path.unlink()
        with pytest.raises(HTTPException) as missing:
            main._proxy_project_for_run(run_id)
        assert missing.value.status_code == 409
    finally:
        for coroutine in scheduled:
            coroutine.close()


def test_committed_container_mapping_survives_global_configuration_change(
    monkeypatch,
):
    project = SimpleNamespace(project_id="project_committed")
    manager = SimpleNamespace(
        role="orchestrator",
        resolve_run_route=lambda run_id: SessionRouteResolution(
            run_id=run_id,
            project=project if run_id == "run_container" else None,
            custody=None,
        ),
    )
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)
    monkeypatch.setattr(main, "session_containers_active", lambda: False)

    assert main._proxy_project_for_run("run_container") == "project_committed"


def test_container_v6_refusal_precedes_project_side_effects(monkeypatch, tmp_path):
    authority = _authority(tmp_path)
    registry = ArchitectureAdapterRegistry()
    registry.register(
        AdapterRegistration(
            architecture="v6_pipeline",
            adapter_identity="vixana.v6.production-adapter",
            contract_version="1.0.0",
            factory=lambda: ScriptedV6ProductionAdapter(),
            authorized_workloads=(),
            runtime_capable=False,
            supported_task_types=("classification",),
        )
    )
    projects = []
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "GATE5_REQUEST_WORKLOAD", WorkloadKind.TRAINING_WORKER)
    monkeypatch.setattr(main, "session_containers_active", lambda: True)
    monkeypatch.setattr(
        main.SESSION_CONTAINERS,
        "create_or_get_project",
        lambda *_args, **_kwargs: projects.append("created"),
    )
    response = asyncio.run(_start_v6())
    assert response.status_code in {403, 503}
    assert projects == []
    assert main.RUNS == {}


def test_container_enabled_scripted_v6_commits_once_and_keeps_original_receipt(
    monkeypatch, tmp_path
):
    authority = _authority(tmp_path)
    registry = _registry()
    projects = []
    scheduled = []
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "GATE5_REQUEST_WORKLOAD", WorkloadKind.SCRIPTED_TEST)
    monkeypatch.setattr(main, "session_containers_active", lambda: True)
    monkeypatch.setattr(
        main.SESSION_CONTAINERS,
        "create_or_get_project",
        lambda *_args, **_kwargs: projects.append("created"),
    )
    monkeypatch.setattr(main.asyncio, "create_task", lambda coroutine: scheduled.append(coroutine))
    try:
        response = asyncio.run(_start_v6())
        admissions = [
            event
            for event in authority.ledger.events
            if event.event_type is MigrationEventType.ADMISSION_COMMITTED
        ]
        assert len(admissions) == 1
        assert projects == []
        receipt_digest = response["architecture_contract"]["admission_receipt_digest"]
        asyncio.run(scheduled.pop())
        assert main.RUNS[response["run_id"]]["architecture_contract"]["admission_receipt_digest"] == receipt_digest
    finally:
        for coroutine in scheduled:
            coroutine.close()


def test_v5_container_proxy_behavior_remains_observationally_unchanged(
    monkeypatch, tmp_path
):
    authority = _authority(tmp_path)
    manager, project = _session_manager(tmp_path, monkeypatch)
    remote_payload = _remote_container_payload(tmp_path)
    proxied = []
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", _v5_registry())
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "GATE5_REQUEST_WORKLOAD", WorkloadKind.TRAINING_WORKER)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)
    monkeypatch.setattr(main, "session_containers_active", lambda: True)
    monkeypatch.setattr(
        manager,
        "create_or_get_project",
        lambda project_id=None: project,
    )
    monkeypatch.setattr(
        main,
        "_proxy_json_to_worker",
        lambda method, project_id, path, **kwargs: proxied.append(
            (method, project_id, path, kwargs)
        )
        or dict(remote_payload),
    )

    response = asyncio.run(_start_mode("v5_pipeline"))

    assert response["run_id"] == "run_v5_worker"
    assert proxied[0][:3] == ("POST", "project_gate5", "/run")
    assert proxied[0][3]["data"]["architecture_mode"] == "v5_pipeline"
    assert manager.project_for_run("run_v5_worker").project_id == "project_gate5"
    assert not any(
        event.event_type is MigrationEventType.ADMISSION_COMMITTED
        for event in authority.ledger.events
    )


def test_remote_admission_survives_route_registration_failure_and_restart(
    monkeypatch, tmp_path
):
    authority = _authority(tmp_path)
    manager, project = _session_manager(tmp_path, monkeypatch)
    remote_payload = _remote_container_payload(tmp_path)
    proxy_calls = []
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", _v5_registry())
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "GATE5_REQUEST_WORKLOAD", WorkloadKind.TRAINING_WORKER)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)
    monkeypatch.setattr(main, "session_containers_active", lambda: True)
    monkeypatch.setattr(manager, "create_or_get_project", lambda _project=None: project)
    monkeypatch.setattr(
        main,
        "_proxy_json_to_worker",
        lambda *_args, **_kwargs: proxy_calls.append((_args, _kwargs))
        or dict(remote_payload),
    )
    original_record_run = manager.record_run
    monkeypatch.setattr(
        manager,
        "record_run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError("injected session_runs persistence failure")
        ),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(_start_mode("v5_pipeline"))

    assert error.value.status_code == 503
    assert error.value.detail["reason_code"] == "ROUTE_REGISTRATION_FAILED"
    assert error.value.detail["remote_admission_preserved"] is True
    assert len(proxy_calls) == 1
    assert manager.project_for_run("run_v5_worker") is None
    event_types = [event.event_type for event in authority.ledger.events]
    assert event_types[-2:] == [
        MigrationEventType.ROUTE_REGISTRATION_FAILED,
        MigrationEventType.RUN_FAILED,
    ]
    route_event = authority.ledger.events[-2]
    assert route_event.payload["remote_run_id"] == "run_v5_worker"
    assert route_event.payload["route_owner_identity"] == "project_gate5"

    monkeypatch.setattr(manager, "record_run", original_record_run)
    restarted = SessionContainerManager(
        root_dir=tmp_path,
        db_path=tmp_path / "session-projects.db",
        workspace_root=tmp_path / "sessions",
    )
    recovered = restarted.recover_run_route("run_v5_worker")
    assert recovered is not None
    assert recovered.project_id == "project_gate5"
    assert restarted.project_for_run("run_v5_worker").project_id == "project_gate5"
    assert len(proxy_calls) == 1

    monkeypatch.setattr(main, "SESSION_CONTAINERS", restarted)
    assert main._proxy_project_for_run("run_v5_worker") == "project_gate5"
    assert len(proxy_calls) == 1


def test_stale_container_mapping_fails_closed_during_handoff_recovery(
    monkeypatch, tmp_path
):
    manager, project = _session_manager(tmp_path, monkeypatch)
    prepared = manager.prepare_run_handoff(
        orchestrator_request_id="request_stale_mapping",
        project=project,
    )
    remote_payload = _remote_container_payload(tmp_path)
    run_id, receipt, plan = main._validate_remote_container_admission(
        payload=remote_payload,
        project=project,
    )
    manager.record_remote_admission(
        prepared,
        run_id=run_id,
        admission_receipt_identity=receipt.receipt_id,
        admission_receipt_digest=receipt.digest,
        dispatch_plan_identity=plan.plan_id,
        dispatch_plan_digest=plan.digest,
        architecture=plan.architecture,
        migration_policy_identity=receipt.migration_policy_identity,
        admission_sequence=receipt.sequence,
        commitment_event_identity=receipt.commitment_event_id,
    )
    wrong_project = replace(
        project,
        project_id="project_wrong",
        container_name="vixana-project_wrong",
    )
    manager._upsert_project(wrong_project)
    manager.record_run(run_id, wrong_project.project_id)

    authority = _authority(tmp_path, "stale-mapping-ledger")
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)

    assert main._proxy_project_for_run(run_id) == project.project_id
    assert manager.project_for_run(run_id).project_id == project.project_id
    assert any(
        event.event_type is MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE
        and event.payload["reason_code"] == "STALE_ROUTE_MAPPING"
        and event.payload["recovered"] is True
        for event in authority.ledger.events
    )
    with manager._connect() as conn:
        quarantine = conn.execute(
            "SELECT * FROM session_run_mapping_quarantine WHERE run_id = ?",
            (run_id,),
        ).fetchone()
    assert quarantine["stale_project_id"] == "project_wrong"
    assert quarantine["authoritative_project_id"] == project.project_id

    restarted = SessionContainerManager(
        root_dir=tmp_path,
        db_path=tmp_path / "session-projects.db",
        workspace_root=tmp_path / "sessions",
    )
    monkeypatch.setattr(main, "SESSION_CONTAINERS", restarted)
    assert main._proxy_project_for_run(run_id) == project.project_id


def test_mapping_without_durable_handoff_fails_closed_and_is_quarantined(
    monkeypatch, tmp_path
):
    manager, project = _session_manager(tmp_path, monkeypatch)
    authority = _authority(tmp_path, "missing-handoff-ledger")
    manager.record_run("run_mapping_only", project.project_id)
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)

    with pytest.raises(HTTPException) as error:
        main._proxy_project_for_run("run_mapping_only")

    assert error.value.status_code == 409
    assert manager.project_for_run("run_mapping_only") is None
    assert [event.event_type for event in authority.ledger.events[-2:]] == [
        MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE,
        MigrationEventType.RUN_FAILED,
    ]
    assert authority.ledger.events[-1].payload["reason_code"] == (
        "MISSING_DURABLE_HANDOFF"
    )
    with manager._connect() as conn:
        quarantine = conn.execute(
            "SELECT * FROM session_run_mapping_quarantine WHERE run_id = ?",
            ("run_mapping_only",),
        ).fetchone()
    assert quarantine["reason"] == "MISSING_DURABLE_HANDOFF"


def test_exact_mapping_and_durable_handoff_proxy_success(monkeypatch, tmp_path):
    manager, project = _session_manager(tmp_path, monkeypatch)
    run_id, _receipt, _plan, remote = _persist_remote_handoff(
        manager,
        project,
        tmp_path,
        request_id="request_exact_mapping",
    )
    manager.record_run(run_id, project.project_id, custody=remote)
    manager.mark_handoff_committed(remote)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)

    assert main._proxy_project_for_run(run_id) == project.project_id
    assert manager.project_for_run(run_id).project_id == project.project_id


def test_exact_duplicate_durable_handoff_records_coalesce_safely(
    monkeypatch, tmp_path
):
    manager, project = _session_manager(tmp_path, monkeypatch)
    run_id, _receipt, _plan, remote = _persist_remote_handoff(
        manager,
        project,
        tmp_path,
        request_id="request_exact_duplicate",
    )
    _write_remote_handoff_copy(
        manager,
        remote,
        filename="exact-duplicate-copy",
    )

    authoritative = manager.authoritative_handoff_for_run(run_id)

    assert authoritative is not None
    assert authoritative.digest == remote.digest
    assert authoritative.handoff_id == remote.handoff_id
    assert authoritative.orchestrator_request_id == remote.orchestrator_request_id


@pytest.mark.parametrize(
    ("case", "changes"),
    (
        (
            "handoff_id",
            {"handoff_id": "route_handoff_conflicting_identity"},
        ),
        (
            "orchestrator_request_id",
            {"orchestrator_request_id": "request_conflicting_identity"},
        ),
        (
            "container_identity",
            {"container_identity": "vixana-project_conflicting_container"},
        ),
        (
            "handoff_status",
            {
                "status": "ROUTE_REGISTRATION_FAILED",
                "failure_type": "InjectedConflict",
            },
        ),
        (
            "migration_policy_identity",
            {
                "remote_migration_policy_identity": (
                    "migration:conflicting-policy:1.0"
                )
            },
        ),
        (
            "admission_sequence",
            {"remote_admission_sequence": 999},
        ),
    ),
)
def test_semantically_different_durable_handoffs_fail_closed(
    monkeypatch, tmp_path, case, changes
):
    manager, project = _session_manager(tmp_path, monkeypatch)
    run_id, _receipt, _plan, remote = _persist_remote_handoff(
        manager,
        project,
        tmp_path,
        request_id=f"request_conflict_base_{case}",
    )
    conflicting = replace(remote, **changes)
    _write_remote_handoff_copy(
        manager,
        conflicting,
        filename=f"conflicting-{case}",
    )

    with pytest.raises(
        SessionRouteCustodyConflict,
        match="conflicting durable route custody",
    ):
        manager.authoritative_handoff_for_run(run_id)


def test_stale_mapping_and_ambiguous_handoffs_fail_closed_across_restart(
    monkeypatch, tmp_path
):
    manager, project = _session_manager(tmp_path, monkeypatch)
    authority = _authority(tmp_path, "ambiguous-handoff-ledger")
    run_id, _receipt, _plan, remote = _persist_remote_handoff(
        manager,
        project,
        tmp_path,
        request_id="request_ambiguous_base",
    )
    conflicting = replace(
        remote,
        handoff_id="route_handoff_ambiguous_second",
        orchestrator_request_id="request_ambiguous_second",
    )
    _write_remote_handoff_copy(
        manager,
        conflicting,
        filename="ambiguous-second",
    )
    wrong_project = replace(
        project,
        project_id="project_ambiguous_stale",
        container_name="vixana-project_ambiguous_stale",
    )
    manager._upsert_project(wrong_project)
    manager.record_run(run_id, wrong_project.project_id)
    proxy_calls = []
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)
    monkeypatch.setattr(
        main,
        "_proxy_json_to_worker",
        lambda *_args, **_kwargs: proxy_calls.append((_args, _kwargs)),
    )

    with pytest.raises(HTTPException) as error:
        main._proxy_project_for_run(run_id)

    assert error.value.status_code == 409
    assert proxy_calls == []
    assert main.RUNS == {}
    assert manager.project_for_run(run_id) is None
    assert [event.event_type for event in authority.ledger.events[-2:]] == [
        MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE,
        MigrationEventType.RUN_FAILED,
    ]
    assert authority.ledger.events[-1].payload["reason_code"] == (
        "AMBIGUOUS_DURABLE_HANDOFF"
    )
    with manager._connect() as conn:
        quarantine = conn.execute(
            "SELECT * FROM session_run_mapping_quarantine WHERE run_id = ?",
            (run_id,),
        ).fetchone()
    assert quarantine["reason"] == "AMBIGUOUS_DURABLE_HANDOFF"

    restarted = SessionContainerManager(
        root_dir=tmp_path,
        db_path=tmp_path / "session-projects.db",
        workspace_root=tmp_path / "sessions",
    )
    with pytest.raises(SessionRouteCustodyConflict):
        restarted.authoritative_handoff_for_run(run_id)
    with pytest.raises(SessionContainerError):
        restarted.recover_run_route(run_id)
    assert restarted.project_for_run(run_id) is None
    assert proxy_calls == []


def test_mapping_with_stale_receipt_linkage_is_quarantined_and_rebuilt(
    monkeypatch, tmp_path
):
    manager, project = _session_manager(tmp_path, monkeypatch)
    authority = _authority(tmp_path, "stale-linkage-ledger")
    run_id, _receipt, _plan, remote = _persist_remote_handoff(
        manager,
        project,
        tmp_path,
        request_id="request_stale_linkage",
    )
    manager.record_run(run_id, project.project_id, custody=remote)
    with manager._connect() as conn:
        conn.execute(
            """
            UPDATE session_runs
            SET remote_admission_receipt_digest = ?
            WHERE run_id = ?
            """,
            ("f" * 64, run_id),
        )
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)

    assert main._proxy_project_for_run(run_id) == project.project_id
    with manager._connect() as conn:
        restored = conn.execute(
            "SELECT * FROM session_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
    assert restored["remote_admission_receipt_digest"] == (
        remote.remote_admission_receipt_digest
    )
    assert any(
        event.event_type is MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE
        and event.payload["reason_code"] == "STALE_ROUTE_MAPPING"
        for event in authority.ledger.events
    )


def test_primary_remote_handoff_persistence_failure_leaves_recoverable_orphan(
    monkeypatch, tmp_path
):
    authority = _authority(tmp_path, "primary-handoff-failure-ledger")
    manager, project = _session_manager(tmp_path, monkeypatch)
    remote_payload = _remote_container_payload(tmp_path)
    proxy_calls = []
    registration_calls = []
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", _v5_registry())
    monkeypatch.setattr(main, "GATE5_DISPATCH_AUTHORITY", None)
    monkeypatch.setattr(main, "GATE5_REQUEST_WORKLOAD", WorkloadKind.TRAINING_WORKER)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)
    monkeypatch.setattr(main, "session_containers_active", lambda: True)
    monkeypatch.setattr(manager, "create_or_get_project", lambda _project=None: project)
    monkeypatch.setattr(
        main,
        "_proxy_json_to_worker",
        lambda *_args, **_kwargs: proxy_calls.append((_args, _kwargs))
        or dict(remote_payload),
    )
    monkeypatch.setattr(
        manager,
        "record_remote_admission",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError("injected primary handoff persistence failure")
        ),
    )
    original_record_run = manager.record_run
    monkeypatch.setattr(
        manager,
        "record_run",
        lambda *_args, **_kwargs: registration_calls.append((_args, _kwargs)),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(_start_mode("v5_pipeline"))

    assert error.value.status_code == 503
    assert error.value.detail["failure_stage"] == (
        "REMOTE_ADMISSION_HANDOFF_PERSISTENCE"
    )
    assert error.value.detail["remote_admission_preserved"] is True
    assert len(proxy_calls) == 1
    assert registration_calls == []
    assert main.RUNS == {}
    orphan = manager.authoritative_handoff_for_run("run_v5_worker")
    assert orphan is not None
    assert orphan.status == "ORPHANED_REMOTE_ADMISSION"
    assert orphan.remote_run_id == "run_v5_worker"
    assert orphan.project_id == project.project_id
    assert authority.ledger.events[-2].payload["orphan_recovery_persisted"] is True

    monkeypatch.setattr(manager, "record_run", original_record_run)
    restarted = SessionContainerManager(
        root_dir=tmp_path,
        db_path=tmp_path / "session-projects.db",
        workspace_root=tmp_path / "sessions",
    )
    assert restarted.recover_run_route("run_v5_worker").project_id == project.project_id
    assert restarted.recover_run_route("run_v5_worker").project_id == project.project_id
    assert restarted.project_for_run("run_v5_worker").project_id == project.project_id
    assert len(proxy_calls) == 1


def test_cancellation_missing_local_custody_is_typed_and_contained(
    monkeypatch, tmp_path
):
    authority, registry, commitment, execution = _committed(tmp_path)
    _persist_committed_custody(commitment, execution)
    run_id = commitment.receipt.run_id
    assert run_id is not None
    state = {
        "resolution_source": "gate5_admission_receipt",
        "architecture_mode": "v6_pipeline",
        "migration_receipt": to_primitive(commitment.receipt),
        "dispatch_plan": to_primitive(commitment.dispatch_plan),
        "execution_route": to_primitive(commitment.dispatch_plan.execution_route),
        "status": "running",
        "stage": "running",
    }
    main.RUNS[run_id] = state
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    custody_path = main.OUTPUTS_DIR / run_id / main.GATE5_CUSTODY_FILENAME
    custody_path.unlink()

    with pytest.raises(HTTPException) as error:
        asyncio.run(main._request_stop(run_id))

    assert error.value.status_code == 409
    events = [event for event in authority.ledger.events if event.run_id == run_id]
    assert [event.event_type for event in events[-2:]] == [
        MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE,
        MigrationEventType.RUN_FAILED,
    ]
    assert events[-1].payload["failure_stage"] == "CANCELLATION_ROUTE_RESOLUTION"
    assert state["architecture_mode"] == "v6_pipeline"


def test_cancellation_corrupt_projected_receipt_preserves_persisted_admission(
    monkeypatch, tmp_path
):
    authority, registry, commitment, execution = _committed(tmp_path)
    _persist_committed_custody(commitment, execution)
    run_id = commitment.receipt.run_id
    assert run_id is not None
    custody_path = main.OUTPUTS_DIR / run_id / main.GATE5_CUSTODY_FILENAME
    original_custody = custody_path.read_text(encoding="utf-8")
    state = {
        "resolution_source": "gate5_admission_receipt",
        "architecture_mode": "v6_pipeline",
        "migration_receipt": to_primitive(commitment.receipt),
        "dispatch_plan": to_primitive(commitment.dispatch_plan),
        "execution_route": to_primitive(commitment.dispatch_plan.execution_route),
        "status": "running",
        "stage": "running",
        "agent_messages": [],
    }
    state["migration_receipt"]["receipt_id"] = "migration_receipt_corrupt"
    main.RUNS[run_id] = state
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)

    with pytest.raises(HTTPException) as error:
        asyncio.run(main._request_stop(run_id))

    assert error.value.status_code == 409
    assert error.value.detail["failure_stage"] == "CANCELLATION_CUSTODY_VERIFICATION"
    assert custody_path.read_text(encoding="utf-8") == original_custody
    failures = [
        event
        for event in authority.ledger.events
        if event.run_id == run_id
        and event.event_type is MigrationEventType.RUN_FAILED
    ]
    assert failures[-1].payload["reason_code"] == "CANCELLATION_CUSTODY_INVALID"


def test_remote_cancellation_reconciles_stale_route_before_proxy(monkeypatch, tmp_path):
    manager, project = _session_manager(tmp_path, monkeypatch)
    authority = _authority(tmp_path, "cancel-stale-route-ledger")
    run_id, _receipt, _plan, _remote = _persist_remote_handoff(
        manager,
        project,
        tmp_path,
        request_id="request_cancel_stale",
    )
    wrong_project = replace(
        project,
        project_id="project_cancel_wrong",
        container_name="vixana-project_cancel_wrong",
    )
    manager._upsert_project(wrong_project)
    manager.record_run(run_id, wrong_project.project_id)
    calls = []
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)
    monkeypatch.setattr(
        main,
        "_proxy_json_to_worker",
        lambda method, project_id, path, **kwargs: calls.append(
            (method, project_id, path)
        )
        or {"run_id": run_id, "status": "finalizing"},
    )

    response = asyncio.run(main._request_stop(run_id))

    assert response["run_id"] == run_id
    assert calls == [("POST", project.project_id, f"/run/{run_id}/stop")]
    assert manager.project_for_run(run_id).project_id == project.project_id
    assert any(
        event.event_type is MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE
        and event.payload["reason_code"] == "STALE_ROUTE_MAPPING"
        for event in authority.ledger.events
    )
    assert not any(
        event.event_type is MigrationEventType.RUN_FAILED
        for event in authority.ledger.events
        if event.run_id == run_id
    )


def test_remote_cancellation_route_reconstruction_failure_is_receipted(
    monkeypatch, tmp_path
):
    manager, project = _session_manager(tmp_path, monkeypatch)
    authority = _authority(tmp_path, "cancel-route-failure-ledger")
    manager.record_run("run_cancel_missing_handoff", project.project_id)
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)

    with pytest.raises(HTTPException) as error:
        asyncio.run(main._request_stop("run_cancel_missing_handoff"))

    assert error.value.status_code == 409
    assert authority.ledger.events[-1].event_type is MigrationEventType.RUN_FAILED
    assert authority.ledger.events[-1].payload["failure_stage"] == (
        "CANCELLATION_ROUTE_RESOLUTION"
    )
    assert manager.project_for_run("run_cancel_missing_handoff") is None


def test_remote_cancellation_transport_failure_is_typed(monkeypatch, tmp_path):
    manager, project = _session_manager(tmp_path, monkeypatch)
    authority = _authority(tmp_path, "cancel-transport-ledger")
    run_id, _receipt, _plan, remote = _persist_remote_handoff(
        manager,
        project,
        tmp_path,
        request_id="request_cancel_transport",
    )
    manager.record_run(run_id, project.project_id, custody=remote)
    manager.mark_handoff_committed(remote)
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)
    monkeypatch.setattr(
        main,
        "_proxy_json_to_worker",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            HTTPException(status_code=502, detail="worker unavailable")
        ),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(main._request_stop(run_id))

    assert error.value.status_code == 502
    failure = authority.ledger.events[-1]
    assert failure.event_type is MigrationEventType.RUN_FAILED
    assert failure.payload["reason_code"] == "CANCELLATION_REMOTE_REQUEST_FAILED"
    assert failure.payload["failure_stage"] == "CANCELLATION_REMOTE_REQUEST"
    assert manager.project_for_run(run_id).project_id == project.project_id


def test_remote_cancellation_target_mismatch_fails_integrity(monkeypatch, tmp_path):
    manager, project = _session_manager(tmp_path, monkeypatch)
    authority = _authority(tmp_path, "cancel-target-ledger")
    run_id, _receipt, _plan, remote = _persist_remote_handoff(
        manager,
        project,
        tmp_path,
        request_id="request_cancel_target",
    )
    manager.record_run(run_id, project.project_id, custody=remote)
    manager.mark_handoff_committed(remote)
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)
    monkeypatch.setattr(
        main,
        "_proxy_json_to_worker",
        lambda *_args, **_kwargs: {
            "run_id": "run_wrong_target",
            "status": "finalizing",
        },
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(main._request_stop(run_id))

    assert error.value.status_code == 409
    assert error.value.detail["failure_stage"] == (
        "CANCELLATION_TARGET_IDENTITY_VERIFICATION"
    )
    assert [event.event_type for event in authority.ledger.events[-2:]] == [
        MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE,
        MigrationEventType.RUN_FAILED,
    ]


def test_valid_local_and_remote_cancellation_keep_exact_architecture(
    monkeypatch, tmp_path
):
    authority, registry, commitment, execution = _committed(tmp_path / "local")
    _persist_committed_custody(commitment, execution)
    local_run_id = commitment.receipt.run_id
    assert local_run_id is not None
    main.RUNS[local_run_id] = {
        "resolution_source": "gate5_admission_receipt",
        "architecture_mode": "v6_pipeline",
        "migration_receipt": to_primitive(commitment.receipt),
        "dispatch_plan": to_primitive(commitment.dispatch_plan),
        "execution_route": to_primitive(commitment.dispatch_plan.execution_route),
        "status": "running",
        "stage": "running",
        "agent_messages": [],
    }
    monkeypatch.setattr(main, "GATE5_MIGRATION_AUTHORITY", authority)
    monkeypatch.setattr(main, "GATE5_ADAPTER_REGISTRY", registry)
    monkeypatch.setattr(main, "push_message", lambda *_args, **_kwargs: None)
    local = asyncio.run(main._request_stop(local_run_id))
    assert local == {"run_id": local_run_id, "status": "finalizing"}
    assert main.RUNS[local_run_id]["architecture_mode"] == "v6_pipeline"

    manager, project = _session_manager(tmp_path / "remote", monkeypatch)
    remote_run_id, _receipt, _plan, remote = _persist_remote_handoff(
        manager,
        project,
        tmp_path / "remote",
        request_id="request_valid_remote_cancel",
    )
    manager.record_run(remote_run_id, project.project_id, custody=remote)
    manager.mark_handoff_committed(remote)
    monkeypatch.setattr(main, "SESSION_CONTAINERS", manager)
    monkeypatch.setattr(
        main,
        "_proxy_json_to_worker",
        lambda *_args, **_kwargs: {
            "run_id": remote_run_id,
            "status": "finalizing",
        },
    )
    remote_result = asyncio.run(main._request_stop(remote_run_id))
    assert remote_result == {"run_id": remote_run_id, "status": "finalizing"}
