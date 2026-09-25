from __future__ import annotations

from dataclasses import replace

import pytest

from backend.automl.v6.authorization import WorkloadKind
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate5_types import (
    AdmissionDecisionCode,
    ArchitectureCapability,
    ExecutionLocation,
    ExecutionRouteIdentity,
    InFlightRule,
    MigrationPolicy,
    RefusalCategory,
    RolloutState,
)
from backend.automl.v6.migration import (
    MigrationAdmissionAuthority,
    MigrationAdmissionRequest,
    input_contract_digest,
)
from backend.automl.v6.migration_ledger import MigrationEventLedger


def _request(
    *,
    mode: str | None = "v6_pipeline",
    task: str | None = "classification",
    workload: WorkloadKind = WorkloadKind.TRAINING_WORKER,
    policy_digest: str | None = None,
) -> MigrationAdmissionRequest:
    return MigrationAdmissionRequest(
        request_id="request_gate5_001",
        architecture_mode=mode,
        target_column="target",
        task_type=task,
        filename="dataset.csv",
        goal_metric=0.9,
        max_minutes=15,
        dataset_digest=canonical_digest({"dataset": "gate5"}),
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
        requested_policy_digest=policy_digest,
        workload=workload,
    )


def _capability(
    *,
    architecture: str = "v6_pipeline",
    authorized: bool = False,
    capable: bool = True,
    eligible: bool = True,
) -> ArchitectureCapability:
    return ArchitectureCapability(
        architecture=architecture,
        known=True,
        rollout_eligible=eligible,
        authorized=authorized,
        runtime_capable=capable,
        selectable=eligible and authorized and capable,
        adapter_identity=f"adapter.{architecture}",
        adapter_contract_version="1.0.0",
        supported_task_types=("auto", "classification", "regression"),
    )


def _authority(tmp_path, policy: MigrationPolicy | None = None):
    ledger = MigrationEventLedger(
        tmp_path / "migration",
        clock=lambda: "2026-09-17T12:00:00Z",
    )
    return MigrationAdmissionAuthority(
        policy=policy,
        ledger=ledger,
        run_id_factory=lambda: "run_gate5_scripted",
    )


def test_omitted_and_explicit_modes_have_distinct_request_identities(tmp_path):
    authority = _authority(tmp_path)

    omitted = authority.canonicalize(_request(mode=None))
    explicit = authority.canonicalize(_request(mode="v5_pipeline"))

    assert omitted.resolved_architecture == "v5_pipeline"
    assert explicit.resolved_architecture == "v5_pipeline"
    assert omitted.digest != explicit.digest
    assert omitted.mode_source.value == "OMITTED"
    assert explicit.mode_source.value == "EXPLICIT"


def test_unauthorized_v6_is_refused_without_run_lifecycle(tmp_path):
    authority = _authority(tmp_path)

    commitment = authority.admit(
        _request(), capabilities={"v6_pipeline": _capability()}
    )

    assert commitment.evaluation.decision is AdmissionDecisionCode.REFUSED_AUTHORIZATION
    assert commitment.evaluation.refusal_category is RefusalCategory.OPERATIONAL
    assert commitment.receipt.run_id is None
    assert commitment.dispatch_plan is None
    assert authority.ledger.events[-1].event_type.value == "REQUEST_REFUSED"


def test_scripted_v6_admission_commits_receipt_before_plan(tmp_path):
    authority = _authority(tmp_path)

    commitment = authority.admit(
        _request(workload=WorkloadKind.SCRIPTED_TEST),
        capabilities={"v6_pipeline": _capability(authorized=True)},
    )

    assert commitment.admitted is True
    assert commitment.receipt.run_id == "run_gate5_scripted"
    assert commitment.dispatch_plan is not None
    assert (
        commitment.dispatch_plan.admission_receipt_digest
        == commitment.receipt.digest
    )
    assert commitment.receipt.sequence == 1


@pytest.mark.parametrize(
    ("admission_request", "capability", "code"),
    [
        (_request(mode=""), _capability(authorized=True), AdmissionDecisionCode.REFUSED_INVALID_REQUEST),
        (_request(mode="unknown"), _capability(authorized=True), AdmissionDecisionCode.REFUSED_UNSUPPORTED_ARCHITECTURE),
        (_request(task="time_series"), _capability(authorized=True), AdmissionDecisionCode.REFUSED_UNSUPPORTED_TASK),
        (_request(), _capability(authorized=True, capable=False), AdmissionDecisionCode.REFUSED_CAPABILITY_UNAVAILABLE),
    ],
)
def test_typed_refusal_taxonomy(tmp_path, admission_request, capability, code):
    authority = _authority(tmp_path)

    evaluation = authority.evaluate(
        admission_request,
        capabilities={"v6_pipeline": capability},
    )

    assert evaluation.decision is code


def test_policy_mismatch_is_request_contract_refusal(tmp_path):
    authority = _authority(tmp_path)
    request = _request(policy_digest="0" * 64)

    evaluation = authority.evaluate(
        request,
        capabilities={"v6_pipeline": _capability(authorized=True)},
    )

    assert evaluation.decision is AdmissionDecisionCode.REFUSED_POLICY_MISMATCH
    assert evaluation.refusal_category is RefusalCategory.REQUEST_CONTRACT


def test_disabled_policy_blocks_only_new_v6_admission(tmp_path):
    disabled = MigrationPolicy(
        rollout_state=RolloutState.V5_DEFAULT_V6_DISABLED,
    )
    authority = _authority(tmp_path, disabled)

    evaluation = authority.evaluate(
        _request(workload=WorkloadKind.SCRIPTED_TEST),
        capabilities={"v6_pipeline": _capability(authorized=True)},
    )

    assert evaluation.decision is AdmissionDecisionCode.REFUSED_DISABLED


def test_gate5_does_not_implicitly_enable_cancel_admitted():
    with pytest.raises(ValueError, match="separate action"):
        MigrationPolicy(in_flight_rule=InFlightRule.CANCEL_ADMITTED)


def test_policy_digest_changes_with_rollout_state():
    initial = MigrationPolicy()
    disabled = replace(
        initial,
        rollout_state=RolloutState.V5_DEFAULT_V6_DISABLED,
    )

    assert initial.digest != disabled.digest
