from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import Any

import pytest
import shutil


@pytest.fixture(autouse=True)
def cleanup_authority_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


from backend.automl.v6.authorization import (
    AuthorizationRefused,
    ExecutionAuthorization,
    WorkloadKind,
)
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate6_authority import (
    AttemptOutcome,
    BatchStopRecord,
    BatchTimingRecord,
    ExecutionCommitment,
    FitAttemptReceipt,
    FitLaunchAbortedRecord,
    FitLaunchIntentRecord,
    FitReplayState,
    Gate6AuthorizationError,
    Gate6ExecutionAuthority,
    Gate6Receipt,
    Gate6ReceiptKind,
    Gate6ReceiptLedger,
    LinuxPhysicalWorkerIdentity,
    PlannedFit,
    ScriptedHarnessAuthorization,
    WorkloadAuthorization,
    WorkerReconciliationClassification,
    WorkerReconciliationObservation,
    WorkerReconciliationStatus,
    get_current_linux_boot_id,
)
from backend.automl.v6.gate6_resources import (
    MemoryEnforcementMode,
    MemoryMeasurementScope,
    ResourceExecutionPolicy,
)
from backend.automl.v6.gate6_types import (
    DatasetRole,
    ExperimentSpecification,
    ExperimentalTier,
    ProposalStatus,
    ProposedWorkload,
    ProtectedAccess,
    StopReason,
)


def _digest(label: str) -> str:
    return canonical_digest({"label": label})


def _valid_spec(
    *,
    experiment_id: str = "exp_01",
    tier: ExperimentalTier = ExperimentalTier.ADAPTER_RUNTIME_SMOKE,
    dataset_role: DatasetRole = DatasetRole.DEVELOPMENT,
) -> ExperimentSpecification:
    return ExperimentSpecification(
        experiment_id=experiment_id,
        specification_version="1.0.0",
        tier=tier,
        hypothesis="Harness authority boundary verification",
        dataset_role=dataset_role,
        task_manifest_ids=("task_manifest_1",),
        split_manifest_ids=("split_manifest_1",),
        architecture_identities=("v6_cpu_pipeline",),
        policy_identities=(("policy_a", "identity_a"),),
        statistical_plan_digest=_digest("stat_plan"),
        resource_policy_digest=_digest("res_policy"),
        permitted_claims=("OPERATIONAL_SMOKE_PASS",),
        forbidden_downstream_uses=("PRODUCTION_PROMOTION",),
        comparability_group="authority_group",
        scientific_evidence=False,
    )


def _valid_proposal(
    *,
    workload_id: str = "workload_smoke_01",
) -> ProposedWorkload:
    return ProposedWorkload(
        workload_id=workload_id,
        experiment_specification_digest=_digest("spec_01"),
        proposal_status=ProposalStatus.PROPOSED_UNAUTHORIZED,
        planned_fit_ids=("fit_1", "fit_2"),
        retry_slots=0,
        cpu_threads=2,
        process_tree_memory_threshold_mib=4096,
        per_fit_wall_seconds=30,
        batch_wall_seconds=60,
        network_allowed=False,
        protected_access=ProtectedAccess.NONE,
        scientific_evidence=False,
        deployable=False,
    )


def _valid_planned_fit(
    *,
    planned_fit_id: str = "fit_lr",
    learner_id: str = "logistic_regression",
    retry_of_fit_id: str | None = None,
) -> PlannedFit:
    return PlannedFit(
        planned_fit_id=planned_fit_id,
        learner_id=learner_id,
        adapter_contract_digest=_digest("adapter_contract"),
        task_manifest_digest=_digest("task_manifest"),
        split_manifest_digest=_digest("split_manifest"),
        estimator_configuration_digest=_digest("estimator_config"),
        seed=42,
        retry_of_fit_id=retry_of_fit_id,
    )


def _valid_workload_auth(
    *,
    authorization_id: str = "wauth_01",
    experiment_specification_digest: str | None = None,
    planned_fits: tuple[PlannedFit, ...] | None = None,
    user_authorized: bool = True,
    network_allowed: bool = False,
    live_ollama_digest: str | None = None,
    supersedes_digest: str | None = None,
) -> WorkloadAuthorization:
    fits = planned_fits if planned_fits is not None else (_valid_planned_fit(),)
    return WorkloadAuthorization(
        workload_authorization_id=authorization_id,
        experiment_specification_digest=experiment_specification_digest or _digest("spec_01"),
        planned_fits=fits,
        resource_execution_policy_digest=_digest("resource_policy"),
        protected_access=ProtectedAccess.NONE,
        network_allowed=network_allowed,
        live_ollama_capability_digest=live_ollama_digest,
        purpose="Bounded adapter testing",
        issuer="test_runner",
        user_authorized=user_authorized,
        evidence_ref="evidence_ref_01",
        supersedes_authorization_digest=supersedes_digest,
    )


def _valid_scripted_auth(
    *,
    authorization_id: str = "sauth_01",
    experiment_specification_digest: str | None = None,
    planned_actions: tuple[str, ...] = ("action_1", "action_2"),
) -> ScriptedHarnessAuthorization:
    return ScriptedHarnessAuthorization(
        authorization_id=authorization_id,
        experiment_specification_digest=experiment_specification_digest or _digest("spec_01"),
        planned_actions=planned_actions,
        evidence_ref="scripted_evidence_ref",
    )


def _base_auth(*, run_id: str = "run_gate6_test") -> ExecutionAuthorization:
    return ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_test_base",
        declared_run_id=run_id,
        scope_digest=canonical_digest({"scope": "gate6_test"}),
    )


# B. Proposal is not authorization
def test_proposed_workload_cannot_create_commitment_or_authority() -> None:
    authority = Gate6ExecutionAuthority()
    proposal = _valid_proposal()
    assert proposal.executable is False

    with pytest.raises(Gate6AuthorizationError, match="PROPOSED_UNAUTHORIZED workload cannot create an ExecutionCommitment"):
        authority.reject_proposal(proposal)


# C & D. PlannedFit Validation and Closed-Form Batch Membership
def test_planned_fit_validation_and_retry_constraints() -> None:
    fit1 = _valid_planned_fit(planned_fit_id="fit_1")
    assert len(fit1.digest) == 64
    assert fit1.schema_version == "vixana.v6.planned-fit/1.0"

    with pytest.raises(FrozenInstanceError):
        fit1.seed = 99  # type: ignore[misc]

    # Fit cannot retry itself
    with pytest.raises(ValueError, match="fit cannot retry itself"):
        _valid_planned_fit(planned_fit_id="fit_self", retry_of_fit_id="fit_self")


def test_workload_authorization_batch_membership_and_retries() -> None:
    fit_main = _valid_planned_fit(planned_fit_id="fit_main")
    fit_retry = _valid_planned_fit(planned_fit_id="fit_retry", retry_of_fit_id="fit_main")

    auth = _valid_workload_auth(planned_fits=(fit_main, fit_retry))
    assert len(auth.planned_fits) == 2
    assert len(auth.digest) == 64

    # Empty planned fits rejected
    with pytest.raises(ValueError, match="authorization requires an enumerated fit batch"):
        _valid_workload_auth(planned_fits=())

    # Duplicate planned fit IDs rejected
    with pytest.raises(ValueError, match="planned fit identities must be unique"):
        _valid_workload_auth(
            planned_fits=(
                _valid_planned_fit(planned_fit_id="fit_dup"),
                _valid_planned_fit(planned_fit_id="fit_dup"),
            )
        )

    # Retry slot referencing an unlisted fit ID rejected
    with pytest.raises(ValueError, match="retry slot must reference an enumerated planned fit"):
        _valid_workload_auth(
            planned_fits=(
                _valid_planned_fit(planned_fit_id="fit_orphan_retry", retry_of_fit_id="fit_nonexistent"),
            )
        )

    # Real workload authorization requires explicit user authority
    with pytest.raises(ValueError, match="real workload authorization requires explicit user authority"):
        _valid_workload_auth(user_authorized=False)

    # Live Ollama capability requires declared network scope
    with pytest.raises(ValueError, match="live Ollama capability requires declared network scope"):
        _valid_workload_auth(
            network_allowed=False,
            live_ollama_digest=_digest("ollama_cap"),
        )


def test_workload_authorization_supersession_and_identity() -> None:
    prior_digest = _digest("prior_wauth")
    auth = _valid_workload_auth(supersedes_digest=prior_digest)
    assert auth.supersedes_authorization_digest == prior_digest

    auth_no_super = _valid_workload_auth(supersedes_digest=None)
    assert auth.digest != auth_no_super.digest


# E. Scripted Harness Authorization
def test_scripted_harness_authorization_invariants() -> None:
    sauth = _valid_scripted_auth()
    assert len(sauth.digest) == 64

    with pytest.raises(ValueError, match="scripted authorization requires exact actions"):
        _valid_scripted_auth(planned_actions=())

    with pytest.raises(ValueError, match="planned_actions must be unique"):
        _valid_scripted_auth(planned_actions=("action_1", "action_1"))


# F & G. Execution Commitment Exactness and Guard
def test_execution_commitment_exactness_and_guard() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("step_1", "step_2"),
    )
    base = _base_auth(run_id="run_gate6_test")

    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=base,
        run_id="run_gate6_test",
        resource_execution_policy_digest=_digest("resource_policy"),
    )
    assert commitment.scripted is True
    assert commitment.protected_access is ProtectedAccess.NONE
    assert commitment.planned_attempt_ids == ("step_1", "step_2")
    assert commitment.experiment_specification_digest == spec.digest
    assert commitment.authorization_digest == sauth.digest
    assert commitment.base_authorization_decision_id.startswith("decision_")

    # Ledger recorded AUTHORIZATION_ACCEPTED and EXECUTION_COMMITTED
    receipts = authority.ledger.receipts
    assert len(receipts) == 2
    assert receipts[0].kind is Gate6ReceiptKind.AUTHORIZATION_ACCEPTED
    assert receipts[1].kind is Gate6ReceiptKind.EXECUTION_COMMITTED

    with pytest.raises(FrozenInstanceError):
        commitment.scripted = False  # type: ignore[misc]

    # Specification mismatch rejected
    spec_mismatch = _valid_spec(experiment_id="exp_different")
    with pytest.raises(Gate6AuthorizationError, match="scripted authorization/specification mismatch"):
        authority.commit_scripted(
            specification=spec_mismatch,
            authorization=sauth,
            base_authorization=base,
            run_id="run_gate6_test",
            resource_execution_policy_digest=_digest("resource_policy"),
        )

    # Wrong run_id rejected by ExecutionGuard
    with pytest.raises(AuthorizationRefused):
        authority.commit_scripted(
            specification=spec,
            authorization=sauth,
            base_authorization=base,
            run_id="run_wrong_run_id",
            resource_execution_policy_digest=_digest("resource_policy"),
        )


def test_execution_commitment_contract_negatives() -> None:
    with pytest.raises(ValueError, match="scripted commitment cannot request protected access"):
        ExecutionCommitment(
            commitment_id="comm_bad",
            experiment_specification_digest=_digest("spec"),
            authorization_digest=_digest("auth"),
            planned_attempt_ids=("action_1",),
            resource_execution_policy_digest=_digest("res"),
            protected_access=ProtectedAccess.PROMOTION,
            base_authorization_decision_id="decision_01",
            scripted=True,
        )

    with pytest.raises(ValueError, match="commitment requires a base authorization decision"):
        ExecutionCommitment(
            commitment_id="comm_bad",
            experiment_specification_digest=_digest("spec"),
            authorization_digest=_digest("auth"),
            planned_attempt_ids=("action_1",),
            resource_execution_policy_digest=_digest("res"),
            protected_access=ProtectedAccess.NONE,
            base_authorization_decision_id="invalid_decision_prefix",
            scripted=True,
        )


# H. Preflight Refusal Consumes No Fit Authority
def test_preflight_refusal_consumes_no_fit_authority() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec(experiment_id="exp_refused")
    sauth = _valid_scripted_auth(experiment_specification_digest=_digest("wrong_spec"))
    base = _base_auth()

    with pytest.raises(Gate6AuthorizationError, match="mismatch"):
        authority.commit_scripted(
            specification=spec,
            authorization=sauth,
            base_authorization=base,
            run_id="run_gate6_test",
            resource_execution_policy_digest=_digest("res"),
        )

    # Authority and ledger remain empty
    assert len(authority.ledger.receipts) == 0
    assert len(authority._started) == 0


# I & J. Fit-Attempt Launch Boundary and Receipt Chaining
def test_fit_attempt_launch_boundary_one_shot_consumption() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_alpha", "action_beta"),
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=_digest("res"),
    )

    # 1. First start succeeds
    receipt1 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_alpha",
        worker_identity="scripted_worker_v1",
    )
    assert receipt1.outcome is AttemptOutcome.STARTED
    assert receipt1.sequence == 0
    assert receipt1.planned_fit_id == "action_alpha"
    assert receipt1.previous_receipt_digest is None

    # 2. Same fit attempted second time raises
    with pytest.raises(Gate6AuthorizationError, match="planned attempt authority is already consumed"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_alpha",
            worker_identity="scripted_worker_v1",
        )

    # 3. Unlisted fit attempted raises
    with pytest.raises(Gate6AuthorizationError, match="attempt is absent from committed batch"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_unlisted",
            worker_identity="scripted_worker_v1",
        )

    # 4. Starting second listed action chains from first receipt
    receipt2 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_beta",
        worker_identity="scripted_worker_v1",
    )
    assert receipt2.sequence == 1
    assert receipt2.previous_receipt_digest == receipt1.digest


# K & L. Attempt Completion, Terminal Outcomes, and Contradictory Terminalization
def test_attempt_completion_terminal_outcomes_and_invariants() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("act_comp", "act_fail", "act_timeout", "act_cancel"),
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=_digest("res"),
    )

    started_comp = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="act_comp",
        worker_identity="worker_1",
    )

    # Non-terminal finish outcome rejected
    with pytest.raises(ValueError, match="finished attempt requires a terminal outcome"):
        authority.finish_attempt(
            started=started_comp,
            outcome=AttemptOutcome.STARTED,
            evidence={"status": "running"},
        )

    # Valid COMPLETED finish
    finished_comp = authority.finish_attempt(
        started=started_comp,
        outcome=AttemptOutcome.COMPLETED,
        evidence={"status": "done"},
    )
    assert finished_comp.outcome is AttemptOutcome.COMPLETED
    assert finished_comp.previous_receipt_digest == started_comp.digest

    # Completing an already-finished attempt rejected
    with pytest.raises(Gate6AuthorizationError, match="attempt already has a terminal receipt"):
        authority.finish_attempt(
            started=started_comp,
            outcome=AttemptOutcome.COMPLETED,
            evidence={"status": "done_again"},
        )

    # Test other terminal outcome types
    for act_id, outcome in (
        ("act_fail", AttemptOutcome.FIT_FAILED),
        ("act_timeout", AttemptOutcome.TIMED_OUT),
        ("act_cancel", AttemptOutcome.CANCELLED),
    ):
        s = authority.start_attempt(
            commitment=commitment,
            planned_fit_id=act_id,
            worker_identity="worker_1",
        )
        f = authority.finish_attempt(
            started=s,
            outcome=outcome,
            evidence={"status": outcome.value},
        )
        assert f.outcome is outcome


def test_failed_attempt_remains_consumed_and_non_reusable() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_failed",),
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=_digest("res"),
    )
    started = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_failed",
        worker_identity="worker_1",
    )
    authority.finish_attempt(
        started=started,
        outcome=AttemptOutcome.FIT_FAILED,
        evidence={"error": "learner error"},
    )

    # After failure, authority for that planned fit remains consumed
    with pytest.raises(Gate6AuthorizationError, match="planned attempt authority is already consumed"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_failed",
            worker_identity="worker_1",
        )


def test_finish_attempt_detached_from_start_custody() -> None:
    authority = Gate6ExecutionAuthority()
    fake_receipt = FitAttemptReceipt(
        attempt_id="attempt_fake",
        commitment_digest=_digest("fake_comm"),
        planned_fit_id="action_never_started",
        sequence=0,
        outcome=AttemptOutcome.STARTED,
        worker_identity="fake_worker",
        evidence_digest=_digest("fake_ev"),
        previous_receipt_digest=None,
    )
    with pytest.raises(Gate6AuthorizationError, match="attempt finish is detached from start custody"):
        authority.finish_attempt(
            started=fake_receipt,
            outcome=AttemptOutcome.COMPLETED,
            evidence={"fake": True},
        )


# L. Gate6ReceiptLedger Replay and Verification
def test_gate6_receipt_ledger_append_only_and_replay_verification() -> None:
    ledger = Gate6ReceiptLedger()
    r0 = ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    assert r0.sequence == 0
    assert r0.previous_receipt_digest is None

    r1 = ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})
    assert r1.sequence == 1
    assert r1.previous_receipt_digest == r0.digest

    replayed = Gate6ReceiptLedger(ledger.receipts)
    assert len(replayed.receipts) == 2
    assert replayed.receipts[0].digest == r0.digest
    assert replayed.receipts[1].digest == r1.digest

    # Duplicate / gap sequence rejected
    r_bad_seq = Gate6Receipt(
        sequence=5,
        kind=Gate6ReceiptKind.TIER_ACHIEVEMENT,
        payload_digest=_digest("p"),
        previous_receipt_digest=r0.digest,
    )
    with pytest.raises(ValueError, match="Gate 6 receipt sequence is missing or duplicated"):
        Gate6ReceiptLedger([r0, r_bad_seq])

    # Broken chain rejected
    r_broken_chain = Gate6Receipt(
        sequence=1,
        kind=Gate6ReceiptKind.TIER_ACHIEVEMENT,
        payload_digest=_digest("p"),
        previous_receipt_digest=_digest("unrelated_digest"),
    )
    with pytest.raises(ValueError, match="Gate 6 receipt chain is broken"):
        Gate6ReceiptLedger([r0, r_broken_chain])

    # require_kinds passes when present, fails when absent
    replayed.require_kinds((Gate6ReceiptKind.TIER_ACHIEVEMENT, Gate6ReceiptKind.ROLLOUT_REVIEW))
    with pytest.raises(ValueError, match="Gate 6 replay is missing authority records: FIT_ATTEMPT_STARTED"):
        replayed.require_kinds((Gate6ReceiptKind.FIT_ATTEMPT_STARTED,))


# Q. Authority Does Not Imply Scientific Evidence
def test_authority_does_not_imply_scientific_evidence() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    assert spec.scientific_evidence is False

    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest)
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=_digest("res"),
    )
    assert commitment.scripted is True

    started = authority.start_attempt(
        commitment=commitment,
        planned_fit_id=sauth.planned_actions[0],
        worker_identity="worker_scripted",
    )
    finished = authority.finish_attempt(
        started=started,
        outcome=AttemptOutcome.COMPLETED,
        evidence={"status": "completed"},
    )
    # Receipts and commitments remain purely operational records
    assert finished.outcome is AttemptOutcome.COMPLETED
    assert not hasattr(finished, "scientific_evidence")
    assert not hasattr(commitment, "scientific_evidence")


# ---------------------------------------------------------------------------
# R. Authority Batch Clock Initialization (G6-S7C2B)
# ---------------------------------------------------------------------------

def _valid_test_policy(
    *,
    cpu_threads: int = 2,
    per_attempt_wall_seconds: float = 10.0,
    batch_wall_seconds: float = 60.0,
    cancellation_grace_seconds: float = 2.0,
    memory_threshold_bytes: int = 1024 * 1024 * 1024,
    memory_mode: MemoryEnforcementMode = MemoryEnforcementMode.MEASURE_ONLY,
    required_memory_scope: MemoryMeasurementScope = MemoryMeasurementScope.WORKER_PROCESS,
    max_artifact_bytes: int = 50 * 1024 * 1024,
    max_cache_bytes: int = 100 * 1024 * 1024,
    finalization_reserve_seconds: float = 5.0,
    thread_environment: tuple[tuple[str, str], ...] = (
        ("OMP_NUM_THREADS", "2"),
        ("OPENBLAS_NUM_THREADS", "2"),
    ),
) -> ResourceExecutionPolicy:
    return ResourceExecutionPolicy(
        cpu_threads=cpu_threads,
        per_attempt_wall_seconds=per_attempt_wall_seconds,
        batch_wall_seconds=batch_wall_seconds,
        cancellation_grace_seconds=cancellation_grace_seconds,
        memory_threshold_bytes=memory_threshold_bytes,
        memory_mode=memory_mode,
        required_memory_scope=required_memory_scope,
        max_artifact_bytes=max_artifact_bytes,
        max_cache_bytes=max_cache_bytes,
        finalization_reserve_seconds=finalization_reserve_seconds,
        thread_environment=thread_environment,
    )


def test_authorization_and_commitment_do_not_start_batch_clock() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    assert authority.get_batch_timing(commitment) is None
    assert authority.get_batch_timing(commitment.digest) is None
    kinds = [r.kind for r in authority.ledger.receipts]
    assert Gate6ReceiptKind.BATCH_STARTED not in kinds


def test_preflight_refusal_does_not_start_batch_clock() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1",),
    )
    policy = _valid_test_policy(
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_mode=MemoryEnforcementMode.OS_ENFORCED,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    with pytest.raises(RuntimeError, match="process-tree memory measurement is unavailable"):
        policy.require_capabilities(
            worker_measurement=True,
            process_tree_measurement=False,
            best_effort_termination=False,
            os_enforcement=False,
        )

    assert authority.get_batch_timing(commitment) is None
    kinds = [r.kind for r in authority.ledger.receipts]
    assert Gate6ReceiptKind.BATCH_STARTED not in kinds


def test_first_attempt_consumption_starts_batch_clock_with_exact_deadlines() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    injected_start = 1000.0
    started = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=injected_start,
    )
    assert started.outcome is AttemptOutcome.STARTED

    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    assert timing.commitment_digest == commitment.digest
    assert timing.resource_execution_policy_digest == policy.digest
    assert timing.batch_started_monotonic == 1000.0
    assert timing.batch_wall_seconds == 60.0
    assert timing.finalization_reserve_seconds == 10.0
    assert timing.per_attempt_wall_seconds == 20.0
    assert timing.batch_deadline_monotonic == 1060.0
    assert timing.usable_attempt_deadline_monotonic == 1050.0
    assert len(timing.digest) == 64

    receipts = authority.ledger.receipts
    assert len(receipts) == 4
    assert receipts[0].kind is Gate6ReceiptKind.AUTHORIZATION_ACCEPTED
    assert receipts[1].kind is Gate6ReceiptKind.EXECUTION_COMMITTED
    assert receipts[2].kind is Gate6ReceiptKind.BATCH_STARTED
    assert receipts[2].payload_digest == timing.digest
    assert receipts[3].kind is Gate6ReceiptKind.FIT_ATTEMPT_STARTED


def test_subsequent_attempt_does_not_reset_or_extend_batch_clock() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    started_1 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=100.0,
    )
    timing_after_first = authority.get_batch_timing(commitment)
    assert timing_after_first is not None
    assert timing_after_first.batch_started_monotonic == 100.0
    assert timing_after_first.batch_deadline_monotonic == 160.0
    assert timing_after_first.usable_attempt_deadline_monotonic == 150.0

    authority.finish_attempt(
        started=started_1,
        outcome=AttemptOutcome.COMPLETED,
        evidence={"status": "done"},
    )

    started_2 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_2",
        worker_identity="worker_02",
        monotonic_time=130.0,
    )
    assert started_2.outcome is AttemptOutcome.STARTED

    timing_after_second = authority.get_batch_timing(commitment)
    assert timing_after_second is timing_after_first
    assert timing_after_second.batch_started_monotonic == 100.0
    assert timing_after_second.batch_deadline_monotonic == 160.0
    assert timing_after_second.usable_attempt_deadline_monotonic == 150.0

    batch_started_receipts = [
        r for r in authority.ledger.receipts if r.kind is Gate6ReceiptKind.BATCH_STARTED
    ]
    assert len(batch_started_receipts) == 1


def test_worker_launch_failure_retains_intact_batch_clock() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_failed_launch",),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    started = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_failed_launch",
        worker_identity="worker_failed",
        monotonic_time=50.0,
    )
    authority.finish_attempt(
        started=started,
        outcome=AttemptOutcome.WORKER_LAUNCH_FAILED,
        evidence={"error": "subprocess spawn failed"},
    )

    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    assert timing.batch_started_monotonic == 50.0
    assert timing.batch_deadline_monotonic == 110.0


def test_separate_commitments_have_isolated_batch_clocks() -> None:
    authority = Gate6ExecutionAuthority()
    spec_a = _valid_spec(experiment_id="exp_a")
    spec_b = _valid_spec(experiment_id="exp_b")

    sauth_a = _valid_scripted_auth(
        authorization_id="sauth_a",
        experiment_specification_digest=spec_a.digest,
        planned_actions=("action_a1",),
    )
    sauth_b = _valid_scripted_auth(
        authorization_id="sauth_b",
        experiment_specification_digest=spec_b.digest,
        planned_actions=("action_b1",),
    )

    policy_a = _valid_test_policy(batch_wall_seconds=40.0, finalization_reserve_seconds=5.0)
    policy_b = _valid_test_policy(batch_wall_seconds=80.0, finalization_reserve_seconds=15.0)

    comm_a = authority.commit_scripted(
        specification=spec_a,
        authorization=sauth_a,
        base_authorization=_base_auth(run_id="run_a"),
        run_id="run_a",
        resource_execution_policy_digest=policy_a.digest,
        policy=policy_a,
    )
    comm_b = authority.commit_scripted(
        specification=spec_b,
        authorization=sauth_b,
        base_authorization=_base_auth(run_id="run_b"),
        run_id="run_b",
        resource_execution_policy_digest=policy_b.digest,
        policy=policy_b,
    )

    authority.start_attempt(
        commitment=comm_a,
        planned_fit_id="action_a1",
        worker_identity="worker_a",
        monotonic_time=100.0,
    )
    authority.start_attempt(
        commitment=comm_b,
        planned_fit_id="action_b1",
        worker_identity="worker_b",
        monotonic_time=200.0,
    )

    timing_a = authority.get_batch_timing(comm_a)
    timing_b = authority.get_batch_timing(comm_b)

    assert timing_a is not None and timing_b is not None
    assert timing_a.commitment_digest == comm_a.digest
    assert timing_b.commitment_digest == comm_b.digest
    assert timing_a.batch_started_monotonic == 100.0
    assert timing_b.batch_started_monotonic == 200.0
    assert timing_a.batch_deadline_monotonic == 140.0
    assert timing_b.batch_deadline_monotonic == 280.0
    assert timing_a.usable_attempt_deadline_monotonic == 135.0
    assert timing_b.usable_attempt_deadline_monotonic == 265.0


def test_batch_timing_record_immutability() -> None:
    policy = _valid_test_policy()
    record = BatchTimingRecord(
        commitment_digest=_digest("comm"),
        resource_execution_policy_digest=policy.digest,
        batch_started_monotonic=10.0,
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=5.0,
        per_attempt_wall_seconds=10.0,
        batch_deadline_monotonic=70.0,
        usable_attempt_deadline_monotonic=65.0,
    )
    with pytest.raises(FrozenInstanceError):
        record.batch_started_monotonic = 99.0  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        record.batch_deadline_monotonic = 99.0  # type: ignore[misc]


def test_timing_identity_binds_exact_commitment_and_policy() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1",),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )
    authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=10.0,
    )
    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    assert timing.commitment_digest == commitment.digest
    assert timing.resource_execution_policy_digest == commitment.resource_execution_policy_digest
    assert timing.resource_execution_policy_digest == policy.digest


def test_policy_digest_tamper_rejected_at_commit_and_start() -> None:
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1",),
    )
    policy = _valid_test_policy()
    tampered_policy = _valid_test_policy(batch_wall_seconds=120.0)

    with pytest.raises(Gate6AuthorizationError, match="resource execution policy does not match committed policy digest"):
        authority.commit_scripted(
            specification=spec,
            authorization=sauth,
            base_authorization=_base_auth(),
            run_id="run_gate6_test",
            resource_execution_policy_digest=policy.digest,
            policy=tampered_policy,
        )

    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
    )

    with pytest.raises(Gate6AuthorizationError, match="resource execution policy does not match committed policy digest"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_1",
            worker_identity="worker_01",
            policy=tampered_policy,
        )


def test_batch_timing_record_validation_negative_cases() -> None:
    policy = _valid_test_policy()
    # 1. Negative monotonic start
    with pytest.raises(ValueError, match="batch started monotonic cannot be negative"):
        BatchTimingRecord(
            commitment_digest=_digest("comm"),
            resource_execution_policy_digest=policy.digest,
            batch_started_monotonic=-1.0,
            batch_wall_seconds=60.0,
            finalization_reserve_seconds=5.0,
            per_attempt_wall_seconds=10.0,
            batch_deadline_monotonic=59.0,
            usable_attempt_deadline_monotonic=54.0,
        )

    # 2. Non-positive duration
    with pytest.raises(ValueError, match="timing durations must be positive"):
        BatchTimingRecord(
            commitment_digest=_digest("comm"),
            resource_execution_policy_digest=policy.digest,
            batch_started_monotonic=0.0,
            batch_wall_seconds=0.0,
            finalization_reserve_seconds=5.0,
            per_attempt_wall_seconds=10.0,
            batch_deadline_monotonic=0.0,
            usable_attempt_deadline_monotonic=-5.0,
        )

    # 3. Reserve >= batch_wall
    with pytest.raises(ValueError, match="finalization reserve must be strictly smaller than batch time"):
        BatchTimingRecord(
            commitment_digest=_digest("comm"),
            resource_execution_policy_digest=policy.digest,
            batch_started_monotonic=0.0,
            batch_wall_seconds=60.0,
            finalization_reserve_seconds=60.0,
            per_attempt_wall_seconds=10.0,
            batch_deadline_monotonic=60.0,
            usable_attempt_deadline_monotonic=0.0,
        )

    # 4. Batch deadline arithmetic mismatch
    with pytest.raises(ValueError, match="batch deadline does not match start \\+ batch_wall_seconds"):
        BatchTimingRecord(
            commitment_digest=_digest("comm"),
            resource_execution_policy_digest=policy.digest,
            batch_started_monotonic=10.0,
            batch_wall_seconds=60.0,
            finalization_reserve_seconds=5.0,
            per_attempt_wall_seconds=10.0,
            batch_deadline_monotonic=75.0,
            usable_attempt_deadline_monotonic=65.0,
        )

    # 5. Usable attempt deadline arithmetic mismatch
    with pytest.raises(ValueError, match="usable attempt deadline does not match batch deadline - finalization_reserve_seconds"):
        BatchTimingRecord(
            commitment_digest=_digest("comm"),
            resource_execution_policy_digest=policy.digest,
            batch_started_monotonic=10.0,
            batch_wall_seconds=60.0,
            finalization_reserve_seconds=5.0,
            per_attempt_wall_seconds=10.0,
            batch_deadline_monotonic=70.0,
            usable_attempt_deadline_monotonic=60.0,
        )

    # 6. Bad commitment digest format
    with pytest.raises(ValueError, match="commitment_digest must be a lowercase SHA-256 digest"):
        BatchTimingRecord(
            commitment_digest="bad_digest",
            resource_execution_policy_digest=policy.digest,
            batch_started_monotonic=10.0,
            batch_wall_seconds=60.0,
            finalization_reserve_seconds=5.0,
            per_attempt_wall_seconds=10.0,
            batch_deadline_monotonic=70.0,
            usable_attempt_deadline_monotonic=65.0,
        )


def test_clock_callable_injection_seam() -> None:
    simulated_time = 777.0
    authority = Gate6ExecutionAuthority(clock=lambda: simulated_time)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1",),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
    )
    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    assert timing.batch_started_monotonic == 777.0


def test_register_resource_policy_explicitly() -> None:
    authority = Gate6ExecutionAuthority()
    policy = _valid_test_policy()
    authority.register_resource_policy(policy)

    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1",),
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
    )
    authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=50.0,
    )
    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    assert timing.batch_started_monotonic == 50.0


# ---------------------------------------------------------------------------
# S. Authority Rule 2 Start Admission Guard (G6-S7C2C)
# ---------------------------------------------------------------------------

def test_rule2_first_attempt_starts_and_subsequent_with_enough_window_allowed() -> None:
    # 1. First attempt still starts and creates batch clock
    # 2. Second attempt with enough full window is allowed
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=100.0,
    )
    assert s1.outcome is AttemptOutcome.STARTED
    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    assert timing.batch_started_monotonic == 100.0
    assert timing.usable_attempt_deadline_monotonic == 150.0

    authority.finish_attempt(
        started=s1,
        outcome=AttemptOutcome.COMPLETED,
        evidence={"status": "done"},
    )

    s2 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_2",
        worker_identity="worker_02",
        monotonic_time=115.0,
    )
    assert s2.outcome is AttemptOutcome.STARTED
    assert s2.planned_fit_id == "action_2"


def test_rule2_equality_boundary_allowed() -> None:
    # 3. Equality boundary is allowed (current + per_attempt == usable_deadline)
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=100.0,
    )
    authority.finish_attempt(
        started=s1,
        outcome=AttemptOutcome.COMPLETED,
        evidence={"status": "done"},
    )

    s2 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_2",
        worker_identity="worker_02",
        monotonic_time=130.0,
    )
    assert s2.outcome is AttemptOutcome.STARTED
    assert s2.planned_fit_id == "action_2"


def test_rule2_one_epsilon_beyond_boundary_refused_before_consumption() -> None:
    # 4. One value beyond boundary is refused
    # 5. Refusal creates no start receipt
    # 6. Refusal creates no finish receipt
    # 7. Refused attempt remains unconsumed
    # 8. Batch clock/deadlines do not change after refusal
    # 16. No batch-stop lifecycle is created
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=100.0,
    )
    authority.finish_attempt(
        started=s1,
        outcome=AttemptOutcome.COMPLETED,
        evidence={"status": "done"},
    )

    timing_before = authority.get_batch_timing(commitment)
    assert timing_before is not None
    receipts_before_count = len(authority.ledger.receipts)

    # 130.01 + 20.0 = 150.01 > 150.0 -> REFUSED
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_2",
            worker_identity="worker_02",
            monotonic_time=130.01,
        )

    # 5. No start receipt created for action_2
    assert len(authority.ledger.receipts) == receipts_before_count
    kinds = [r.kind for r in authority.ledger.receipts]
    assert kinds.count(Gate6ReceiptKind.FIT_ATTEMPT_STARTED) == 1

    # 6 & 7. action_2 remains unconsumed; no finish receipt possible
    assert "action_2" not in authority._started
    assert "action_2" not in authority._finished

    # 8. Batch timing and deadlines completely unchanged
    timing_after = authority.get_batch_timing(commitment)
    assert timing_after is timing_before
    assert timing_after.batch_started_monotonic == 100.0
    assert timing_after.batch_deadline_monotonic == 160.0
    assert timing_after.usable_attempt_deadline_monotonic == 150.0

    # 16. No batch-stop lifecycle is created
    assert not any(r.kind.value == "BATCH_STOPPED" for r in authority.ledger.receipts)


def test_rule2_unlisted_attempt_forbidden_after_timing_refusal() -> None:
    # 9. Unlisted attempt remains forbidden after a timing refusal
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=100.0,
    )
    authority.finish_attempt(
        started=s1,
        outcome=AttemptOutcome.COMPLETED,
        evidence={"status": "done"},
    )

    # Refuse action_2 due to deadline
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_2",
            worker_identity="worker_02",
            monotonic_time=140.0,
        )

    # Authority cannot transfer to an unlisted action_3
    with pytest.raises(Gate6AuthorizationError, match="attempt is absent from committed batch"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_unlisted",
            worker_identity="worker_03",
            monotonic_time=140.0,
        )


def test_rule2_explicitly_authorized_retry_obeys_start_guard() -> None:
    # 10. Explicitly authorized retry obeys Rule 2
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    fit_main = _valid_planned_fit(planned_fit_id="fit_main")
    fit_retry = _valid_planned_fit(planned_fit_id="fit_retry", retry_of_fit_id="fit_main")

    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    authority.register_resource_policy(policy)

    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_main", "fit_retry"),
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s_main = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="fit_main",
        worker_identity="worker_01",
        monotonic_time=100.0,
    )
    authority.finish_attempt(
        started=s_main,
        outcome=AttemptOutcome.FIT_FAILED,
        evidence={"error": "convergence failure"},
    )

    # fit_retry attempts to start at 135.0: 135.0 + 20.0 = 155.0 > 150.0 (usable deadline)
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="fit_retry",
            worker_identity="worker_02",
            monotonic_time=135.0,
        )

    assert "fit_retry" not in authority._started


def test_rule2_third_attempt_refused_after_earlier_valid_attempts() -> None:
    # 11. Third attempt can be refused after earlier valid attempts
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2", "action_3"),
    )
    # batch=60, reserve=10, per_attempt=15 -> usable deadline = 100 + 50 = 150
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=15.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    # Attempt 1: starts at 100.0, completes at 115.0
    s1 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=100.0,
    )
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={"a": 1})

    # Attempt 2: starts at 120.0 (120 + 15 = 135 <= 150 -> ALLOWED), completes at 138.0
    s2 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_2",
        worker_identity="worker_02",
        monotonic_time=120.0,
    )
    authority.finish_attempt(started=s2, outcome=AttemptOutcome.COMPLETED, evidence={"a": 2})

    # Attempt 3: tries to start at 138.0: 138.0 + 15.0 = 153.0 > 150.0 -> REFUSED
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_3",
            worker_identity="worker_03",
            monotonic_time=138.0,
        )

    assert "action_1" in authority._started
    assert "action_2" in authority._started
    assert "action_3" not in authority._started


def test_rule2_separate_commitments_timing_isolation() -> None:
    # 12. Separate commitment timing does not interfere
    authority = Gate6ExecutionAuthority()
    spec_a = _valid_spec(experiment_id="exp_a")
    spec_b = _valid_spec(experiment_id="exp_b")

    sauth_a = _valid_scripted_auth(
        authorization_id="sauth_a",
        experiment_specification_digest=spec_a.digest,
        planned_actions=("action_a1", "action_a2"),
    )
    sauth_b = _valid_scripted_auth(
        authorization_id="sauth_b",
        experiment_specification_digest=spec_b.digest,
        planned_actions=("action_b1", "action_b2"),
    )

    policy_a = _valid_test_policy(batch_wall_seconds=40.0, finalization_reserve_seconds=10.0, per_attempt_wall_seconds=15.0)
    policy_b = _valid_test_policy(batch_wall_seconds=80.0, finalization_reserve_seconds=10.0, per_attempt_wall_seconds=15.0)

    comm_a = authority.commit_scripted(
        specification=spec_a,
        authorization=sauth_a,
        base_authorization=_base_auth(run_id="run_a"),
        run_id="run_a",
        resource_execution_policy_digest=policy_a.digest,
        policy=policy_a,
    )
    comm_b = authority.commit_scripted(
        specification=spec_b,
        authorization=sauth_b,
        base_authorization=_base_auth(run_id="run_b"),
        run_id="run_b",
        resource_execution_policy_digest=policy_b.digest,
        policy=policy_b,
    )

    # Start comm_a at 100.0 (usable deadline 130.0)
    s_a1 = authority.start_attempt(
        commitment=comm_a,
        planned_fit_id="action_a1",
        worker_identity="worker_a",
        monotonic_time=100.0,
    )
    authority.finish_attempt(started=s_a1, outcome=AttemptOutcome.COMPLETED, evidence={})

    # Start comm_b at 110.0 (usable deadline 110 + 70 = 180.0)
    s_b1 = authority.start_attempt(
        commitment=comm_b,
        planned_fit_id="action_b1",
        worker_identity="worker_b",
        monotonic_time=110.0,
    )
    authority.finish_attempt(started=s_b1, outcome=AttemptOutcome.COMPLETED, evidence={})

    # At time 120.0:
    # comm_a attempt a2 requires 120.0 + 15.0 = 135.0 > 130.0 -> REFUSED
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(
            commitment=comm_a,
            planned_fit_id="action_a2",
            worker_identity="worker_a",
            monotonic_time=120.0,
        )

    # comm_b attempt b2 requires 120.0 + 15.0 = 135.0 <= 180.0 -> ALLOWED
    s_b2 = authority.start_attempt(
        commitment=comm_b,
        planned_fit_id="action_b2",
        worker_identity="worker_b",
        monotonic_time=120.0,
    )
    assert s_b2.outcome is AttemptOutcome.STARTED
    assert s_b2.planned_fit_id == "action_b2"


def test_rule2_current_time_before_batch_start_fails_closed() -> None:
    # 13. Current time before stored batch start fails closed
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=100.0,
    )
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    # Inconsistent / regressive clock time 90.0 < 100.0
    with pytest.raises(Gate6AuthorizationError, match="monotonic time cannot be earlier than batch start"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_2",
            worker_identity="worker_02",
            monotonic_time=90.0,
        )


def test_rule2_current_time_at_or_after_total_batch_deadline_refuses() -> None:
    # 14. Current time at/after total batch deadline refuses new start
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2", "action_3"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=100.0,
    )
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    # Exactly at total batch deadline (160.0) -> REFUSED
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_2",
            worker_identity="worker_02",
            monotonic_time=160.0,
        )

    # After total batch deadline (170.0) -> REFUSED
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="action_3",
            worker_identity="worker_03",
            monotonic_time=170.0,
        )


# ---------------------------------------------------------------------------
# T. Authority Batch Closure Lifecycle (G6-S7C2D)
# ---------------------------------------------------------------------------

def test_batch_does_not_close_while_attempt_is_still_running() -> None:
    # 1. Final started attempt does not close until it terminalizes
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_1",
        worker_identity="worker_01",
        monotonic_time=100.0,
    )
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    # action_2 started and is running
    s2 = authority.start_attempt(
        commitment=commitment,
        planned_fit_id="action_2",
        worker_identity="worker_02",
        monotonic_time=120.0,
    )

    # Cannot close batch while action_2 is still running
    assert authority.close_batch_if_ready(commitment=commitment) is None
    with pytest.raises(Gate6AuthorizationError, match="cannot close batch while attempts are still running"):
        authority.close_batch(commitment=commitment)

    assert authority.batch_stop_for(commitment) is None

    # Now terminalize action_2
    authority.finish_attempt(started=s2, outcome=AttemptOutcome.COMPLETED, evidence={})

    # Now ready to close
    record = authority.close_batch_if_ready(commitment=commitment, monotonic_time=130.0)
    assert record is not None
    assert record.stop_reason is StopReason.COMPLETED_PLANNED_WORK


def test_all_planned_attempts_terminalized_produces_completed_planned_work_closure() -> None:
    # 2. All planned attempts terminalized -> one COMPLETED_PLANNED_WORK closure
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    s2 = authority.start_attempt(commitment=commitment, planned_fit_id="action_2", worker_identity="w2", monotonic_time=110.0)
    authority.finish_attempt(started=s2, outcome=AttemptOutcome.COMPLETED, evidence={})

    record = authority.close_batch(commitment=commitment, monotonic_time=120.0)
    assert record.stop_reason is StopReason.COMPLETED_PLANNED_WORK
    assert record.all_planned_attempt_ids == ("action_1", "action_2")
    assert record.started_planned_attempt_ids == ("action_1", "action_2")
    assert record.terminalized_planned_attempt_ids == ("action_1", "action_2")
    assert record.unstarted_planned_attempt_ids == ()
    assert record.batch_stopped_monotonic == 120.0
    assert record.commitment_digest == commitment.digest

    # Exactly one BATCH_STOPPED receipt in ledger
    stopped_receipts = [r for r in authority.ledger.receipts if r.kind is Gate6ReceiptKind.BATCH_STOPPED]
    assert len(stopped_receipts) == 1
    assert stopped_receipts[0].payload_digest == record.digest
    assert authority.batch_stop_for(commitment) == record
    assert authority.get_batch_stop(commitment) == record


def test_fit_failed_among_fully_attempted_work_still_closes_completed_planned_work() -> None:
    # 3. One FIT_FAILED among fully attempted work still mechanically closes COMPLETED_PLANNED_WORK
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.FIT_FAILED, evidence={"err": "diverged"})

    s2 = authority.start_attempt(commitment=commitment, planned_fit_id="action_2", worker_identity="w2", monotonic_time=110.0)
    authority.finish_attempt(started=s2, outcome=AttemptOutcome.COMPLETED, evidence={})

    record = authority.close_batch(commitment=commitment, monotonic_time=120.0)
    assert record.stop_reason is StopReason.COMPLETED_PLANNED_WORK
    assert record.stop_reason is not StopReason.EXECUTION_FAILURE


def test_cancelled_attempt_among_fully_attempted_work_does_not_imply_batch_cancelled() -> None:
    # 4. One cancelled attempt among fully attempted work does not imply batch CANCELLED
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.CANCELLED, evidence={"reason": "sigint"})

    s2 = authority.start_attempt(commitment=commitment, planned_fit_id="action_2", worker_identity="w2", monotonic_time=110.0)
    authority.finish_attempt(started=s2, outcome=AttemptOutcome.COMPLETED, evidence={})

    record = authority.close_batch(commitment=commitment, monotonic_time=120.0)
    assert record.stop_reason is StopReason.COMPLETED_PLANNED_WORK
    assert record.stop_reason is not StopReason.CANCELLED


def test_duplicate_batch_closure_rejected() -> None:
    # 5. Duplicate batch closure is rejected
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1",),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    record = authority.close_batch(commitment=commitment, monotonic_time=110.0)
    assert record.stop_reason is StopReason.COMPLETED_PLANNED_WORK

    # Second closure fails closed
    with pytest.raises(Gate6AuthorizationError, match="batch is already closed"):
        authority.close_batch(commitment=commitment, monotonic_time=120.0)

    with pytest.raises(Gate6AuthorizationError, match="batch is already closed"):
        authority.close_batch_if_ready(commitment=commitment, monotonic_time=120.0)

    # Exactly one BATCH_STOPPED receipt in ledger
    stopped_receipts = [r for r in authority.ledger.receipts if r.kind is Gate6ReceiptKind.BATCH_STOPPED]
    assert len(stopped_receipts) == 1


def test_closed_commitment_cannot_start_another_attempt() -> None:
    # 6. Closed commitment cannot start another attempt
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    # Refuse action_2 by Rule 2 at 135.0
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(commitment=commitment, planned_fit_id="action_2", worker_identity="w2", monotonic_time=135.0)

    # Close batch with BUDGET_EXHAUSTED
    record = authority.close_batch(commitment=commitment, monotonic_time=135.0)
    assert record.stop_reason is StopReason.BUDGET_EXHAUSTED

    # Future attempt to start action_2 on closed commitment is forbidden
    with pytest.raises(Gate6AuthorizationError, match="batch is already closed; no further attempts may start"):
        authority.start_attempt(commitment=commitment, planned_fit_id="action_2", worker_identity="w2", monotonic_time=136.0)


def test_rule2_budget_refusal_produces_budget_exhausted() -> None:
    # 7. Rule 2 refused planned ID receives no attempt receipt
    # 8. Rule 2 budget refusal with no running attempts can produce BUDGET_EXHAUSTED
    # 11. Budget closure preserves exact unstarted planned IDs
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    # Rule 2 refusal on action_2
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(commitment=commitment, planned_fit_id="action_2", worker_identity="w2", monotonic_time=135.0)

    # 7. action_2 received no start receipt, no finish receipt
    assert "action_2" not in authority._started
    assert "action_2" not in authority._finished

    # 8. Close with BUDGET_EXHAUSTED
    record = authority.close_batch(commitment=commitment, monotonic_time=135.0)
    assert record.stop_reason is StopReason.BUDGET_EXHAUSTED

    # 11. Preserves exact unstarted planned IDs
    assert record.all_planned_attempt_ids == ("action_1", "action_2")
    assert record.started_planned_attempt_ids == ("action_1",)
    assert record.terminalized_planned_attempt_ids == ("action_1",)
    assert record.unstarted_planned_attempt_ids == ("action_2",)


def test_budget_refusal_while_prior_attempt_runs_does_not_close_until_terminalized() -> None:
    # 9. Budget refusal while prior attempt still runs does not close batch yet
    # 10. Once that running attempt terminalizes, batch can close BUDGET_EXHAUSTED
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    # action_1 starts and is still running
    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)

    # action_2 is refused by Rule 2 at 135.0
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(commitment=commitment, planned_fit_id="action_2", worker_identity="w2", monotonic_time=135.0)

    # 9. While action_1 is still running, batch cannot close yet
    assert authority.close_batch_if_ready(commitment=commitment) is None
    with pytest.raises(Gate6AuthorizationError, match="cannot close batch while attempts are still running"):
        authority.close_batch(commitment=commitment, monotonic_time=135.0)

    # action_1 now completes at 138.0
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    # 10. Now batch can close BUDGET_EXHAUSTED
    record = authority.close_batch_if_ready(commitment=commitment, monotonic_time=138.0)
    assert record is not None
    assert record.stop_reason is StopReason.BUDGET_EXHAUSTED
    assert record.unstarted_planned_attempt_ids == ("action_2",)


def test_unstarted_authority_not_transferred_after_closure() -> None:
    # 12. Unstarted authority is not transferred
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.start_attempt(commitment=commitment, planned_fit_id="action_2", worker_identity="w2", monotonic_time=135.0)

    authority.close_batch(commitment=commitment, monotonic_time=135.0)

    # Cannot transfer unused authority to unlisted action
    with pytest.raises(Gate6AuthorizationError, match="attempt is absent from committed batch"):
        authority.start_attempt(commitment=commitment, planned_fit_id="action_unlisted", worker_identity="w3", monotonic_time=136.0)


def test_batch_stop_evidence_binding_and_immutability() -> None:
    # 13. Batch-stop evidence binds exact commitment
    # 14. Batch-stop evidence binds exact resource-policy/timing identity
    # 15. Stop evidence is immutable
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1",),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    timing = authority.get_batch_timing(commitment)
    assert timing is not None

    record = authority.close_batch(commitment=commitment, monotonic_time=110.0)
    # 13 & 14. Binding
    assert record.commitment_digest == commitment.digest
    assert record.resource_execution_policy_digest == commitment.resource_execution_policy_digest
    assert record.batch_timing_record_digest == timing.digest

    # 15. Immutability
    with pytest.raises(FrozenInstanceError):
        record.batch_stopped_monotonic = 999.0  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        record.stop_reason = StopReason.CANCELLED  # type: ignore[misc]


def test_batch_stop_cannot_predate_batch_start() -> None:
    # 16. Batch stop cannot predate batch start
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1",),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    # Inconsistent stop time earlier than batch start (90.0 < 100.0)
    with pytest.raises(Gate6AuthorizationError, match="batch stop monotonic cannot be earlier than batch start monotonic"):
        authority.close_batch(commitment=commitment, monotonic_time=90.0)


def test_cannot_close_batch_when_unstarted_attempts_remain_and_budget_not_exhausted() -> None:
    # Negative: attempts remain unstarted and usable time fits -> close rejected
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1", "action_2"),
    )
    policy = _valid_test_policy(
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=10.0,
        per_attempt_wall_seconds=20.0,
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    s1 = authority.start_attempt(commitment=commitment, planned_fit_id="action_1", worker_identity="w1", monotonic_time=100.0)
    authority.finish_attempt(started=s1, outcome=AttemptOutcome.COMPLETED, evidence={})

    # At 110.0, usable deadline is 150.0, per_attempt is 20.0 (110 + 20 = 130 <= 150)
    assert authority.close_batch_if_ready(commitment=commitment, monotonic_time=110.0) is None
    with pytest.raises(Gate6AuthorizationError, match="cannot close batch: unstarted attempts remain and usable batch time is not exhausted"):
        authority.close_batch(commitment=commitment, monotonic_time=110.0)


def test_cannot_close_batch_before_clock_starts() -> None:
    # Negative: cannot close batch before batch clock was started
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("action_1",),
    )
    policy = _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    assert authority.close_batch_if_ready(commitment=commitment) is None
    with pytest.raises(Gate6AuthorizationError, match="cannot close batch: batch clock was never started"):
        authority.close_batch(commitment=commitment)


def test_batch_stop_record_validation_negative_cases() -> None:
    # Negative validation tests for BatchStopRecord invariants
    comm_d = _digest("comm")
    pol_d = _digest("pol")
    time_d = _digest("time")

    # 1. Bad commitment digest
    with pytest.raises(ValueError, match="commitment_digest must be a lowercase SHA-256 digest"):
        BatchStopRecord(
            commitment_digest="bad",
            resource_execution_policy_digest=pol_d,
            batch_timing_record_digest=time_d,
            stop_reason=StopReason.COMPLETED_PLANNED_WORK,
            batch_stopped_monotonic=100.0,
            all_planned_attempt_ids=("a1",),
            started_planned_attempt_ids=("a1",),
            terminalized_planned_attempt_ids=("a1",),
            unstarted_planned_attempt_ids=(),
        )

    # 2. Bad stop reason type
    with pytest.raises(ValueError, match="stop_reason must be an instance of StopReason"):
        BatchStopRecord(
            commitment_digest=comm_d,
            resource_execution_policy_digest=pol_d,
            batch_timing_record_digest=time_d,
            stop_reason="NOT_A_STOP_REASON",  # type: ignore[arg-type]
            batch_stopped_monotonic=100.0,
            all_planned_attempt_ids=("a1",),
            started_planned_attempt_ids=("a1",),
            terminalized_planned_attempt_ids=("a1",),
            unstarted_planned_attempt_ids=(),
        )

    # 3. Negative monotonic stop
    with pytest.raises(ValueError, match="batch stopped monotonic cannot be negative"):
        BatchStopRecord(
            commitment_digest=comm_d,
            resource_execution_policy_digest=pol_d,
            batch_timing_record_digest=time_d,
            stop_reason=StopReason.COMPLETED_PLANNED_WORK,
            batch_stopped_monotonic=-1.0,
            all_planned_attempt_ids=("a1",),
            started_planned_attempt_ids=("a1",),
            terminalized_planned_attempt_ids=("a1",),
            unstarted_planned_attempt_ids=(),
        )

    # 4. Empty planned attempts
    with pytest.raises(ValueError, match="all_planned_attempt_ids cannot be empty"):
        BatchStopRecord(
            commitment_digest=comm_d,
            resource_execution_policy_digest=pol_d,
            batch_timing_record_digest=time_d,
            stop_reason=StopReason.COMPLETED_PLANNED_WORK,
            batch_stopped_monotonic=100.0,
            all_planned_attempt_ids=(),
            started_planned_attempt_ids=(),
            terminalized_planned_attempt_ids=(),
            unstarted_planned_attempt_ids=(),
        )

    # 5. Started not subset of all planned
    with pytest.raises(ValueError, match="started attempts must be a subset of all planned attempts"):
        BatchStopRecord(
            commitment_digest=comm_d,
            resource_execution_policy_digest=pol_d,
            batch_timing_record_digest=time_d,
            stop_reason=StopReason.COMPLETED_PLANNED_WORK,
            batch_stopped_monotonic=100.0,
            all_planned_attempt_ids=("a1",),
            started_planned_attempt_ids=("a1", "a2"),
            terminalized_planned_attempt_ids=("a1",),
            unstarted_planned_attempt_ids=(),
        )

    # 6. Terminalized not subset of started
    with pytest.raises(ValueError, match="terminalized attempts must be a subset of started attempts"):
        BatchStopRecord(
            commitment_digest=comm_d,
            resource_execution_policy_digest=pol_d,
            batch_timing_record_digest=time_d,
            stop_reason=StopReason.COMPLETED_PLANNED_WORK,
            batch_stopped_monotonic=100.0,
            all_planned_attempt_ids=("a1", "a2"),
            started_planned_attempt_ids=("a1",),
            terminalized_planned_attempt_ids=("a1", "a2"),
            unstarted_planned_attempt_ids=("a2",),
        )

    # 7. Started and unstarted not disjoint
    with pytest.raises(ValueError, match="started and unstarted attempt sets must be disjoint"):
        BatchStopRecord(
            commitment_digest=comm_d,
            resource_execution_policy_digest=pol_d,
            batch_timing_record_digest=time_d,
            stop_reason=StopReason.COMPLETED_PLANNED_WORK,
            batch_stopped_monotonic=100.0,
            all_planned_attempt_ids=("a1",),
            started_planned_attempt_ids=("a1",),
            terminalized_planned_attempt_ids=("a1",),
            unstarted_planned_attempt_ids=("a1",),
        )


# R. Step G6-S9B1: Durable Directory-Backed Gate6ReceiptLedger Tests

def test_durable_ledger_in_memory_compatibility() -> None:
    """1. Prove current in-memory ledger behavior still works without durable path."""
    ledger = Gate6ReceiptLedger()
    assert ledger.directory is None
    assert len(ledger.receipts) == 0

    r0 = ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    r1 = ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})
    assert len(ledger.receipts) == 2
    assert r0.sequence == 0
    assert r1.sequence == 1
    assert r1.previous_receipt_digest == r0.digest

    replayed = Gate6ReceiptLedger(ledger.receipts)
    assert len(replayed.receipts) == 2
    assert replayed.receipts[0].digest == r0.digest
    assert replayed.receipts[1].digest == r1.digest


def test_durable_ledger_starts_empty(tmp_path: Path) -> None:
    """2. Prove durable ledger starts empty and creates assigned directory."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)

    assert ledger.directory == ledger_dir.resolve()
    assert ledger_dir.exists()
    assert len(ledger.receipts) == 0
    assert list(ledger_dir.iterdir()) == []


def test_one_append_creates_exactly_one_durable_receipt_file(tmp_path: Path) -> None:
    """3. Prove one append creates exactly one durable receipt file with matching content."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)

    payload = {"tier": "TIER_A"}
    r0 = ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, payload)

    files = list(ledger_dir.iterdir())
    assert len(files) == 1
    receipt_file = files[0]
    assert receipt_file.name == "000000_tier_achievement.json"

    raw = json.loads(receipt_file.read_text(encoding="utf-8"))
    assert raw["sequence"] == 0
    assert raw["kind"] == "TIER_ACHIEVEMENT"
    assert raw["payload"] == payload
    assert raw["payload_digest"] == r0.payload_digest
    assert raw["previous_receipt_digest"] is None
    assert raw["schema_version"] == "vixana.v6.gate6-receipt/1.0"
    assert raw["receipt_digest"] == r0.digest


def test_receipt_survives_reconstruction_of_ledger_object(tmp_path: Path) -> None:
    """4. Prove receipt survives reconstruction of ledger object."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    r0 = ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})

    # Reconstruct new ledger object from same directory
    reloaded = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    assert len(reloaded.receipts) == 1
    assert reloaded.receipts[0].digest == r0.digest
    assert reloaded.receipts[0].sequence == 0
    assert reloaded.receipts[0].kind is Gate6ReceiptKind.TIER_ACHIEVEMENT
    assert reloaded.receipts[0].payload_digest == r0.payload_digest
    assert reloaded.receipts[0].previous_receipt_digest is None
    assert reloaded.payload_for(0) == {"tier": "TIER_A"}
    assert reloaded.payload_for(reloaded.receipts[0]) == {"tier": "TIER_A"}


def test_multiple_receipts_reload_in_exact_sequence(tmp_path: Path) -> None:
    """5. Prove multiple receipts reload in exact sequence."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)

    r0 = ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    r1 = ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})
    r2 = ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_STARTED, {"attempt_id": "att_1"})

    reloaded = Gate6ReceiptLedger.load(ledger_dir)
    assert len(reloaded.receipts) == 3
    for i in range(3):
        assert reloaded.receipts[i].sequence == i
    assert reloaded.receipts[0].digest == r0.digest
    assert reloaded.receipts[1].digest == r1.digest
    assert reloaded.receipts[2].digest == r2.digest
    assert reloaded.receipts[1].previous_receipt_digest == r0.digest
    assert reloaded.receipts[2].previous_receipt_digest == r1.digest


def test_append_after_reload_continues_exact_chain(tmp_path: Path) -> None:
    """6. Prove append after reload continues the exact chain."""
    ledger_dir = tmp_path / "ledger"
    ledger1 = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    r0 = ledger1.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    r1 = ledger1.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})

    # Second ledger loads existing receipts and appends
    ledger2 = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    assert len(ledger2.receipts) == 2
    r2 = ledger2.append(Gate6ReceiptKind.FIT_ATTEMPT_STARTED, {"attempt_id": "att_1"})
    assert r2.sequence == 2
    assert r2.previous_receipt_digest == r1.digest
    assert (ledger_dir / "000002_fit_attempt_started.json").exists()

    # Third ledger loads all 3 receipts and verifies chain
    ledger3 = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    assert len(ledger3.receipts) == 3
    assert [r.digest for r in ledger3.receipts] == [r0.digest, r1.digest, r2.digest]


def test_historical_files_remain_byte_identical_after_later_append(tmp_path: Path) -> None:
    """7. Prove historical files remain byte-identical after later append."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})

    f0 = ledger_dir / "000000_tier_achievement.json"
    f1 = ledger_dir / "000001_rollout_review.json"
    f0_bytes_before = f0.read_bytes()
    f1_bytes_before = f1.read_bytes()

    # Append further receipts
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_STARTED, {"attempt_id": "att_1"})
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_FINISHED, {"attempt_id": "att_1", "status": "COMPLETED"})

    assert f0.read_bytes() == f0_bytes_before
    assert f1.read_bytes() == f1_bytes_before


def test_payload_corruption_fails_closed(tmp_path: Path) -> None:
    """8. Prove payload corruption fails closed on reload."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})

    # Tamper with payload inside 000001_rollout_review.json
    f1 = ledger_dir / "000001_rollout_review.json"
    raw = json.loads(f1.read_text(encoding="utf-8"))
    raw["payload"]["status"] = "TAMPERED_STATUS"
    f1.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="Gate 6 receipt payload does not match payload_digest"):
        Gate6ReceiptLedger(receipt_directory=ledger_dir)


def test_previous_digest_corruption_fails_closed(tmp_path: Path) -> None:
    """9. Prove previous-digest corruption fails closed."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})

    f1 = ledger_dir / "000001_rollout_review.json"
    raw = json.loads(f1.read_text(encoding="utf-8"))
    raw["previous_receipt_digest"] = "0" * 64
    f1.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="digest does not match its content"):
        Gate6ReceiptLedger(receipt_directory=ledger_dir)


def test_sequence_gap_fails_closed(tmp_path: Path) -> None:
    """10. Prove sequence gap fails closed."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_STARTED, {"attempt_id": "att_1"})

    # Remove sequence 1 from the middle
    (ledger_dir / "000001_rollout_review.json").unlink()

    with pytest.raises(ValueError, match="Gate 6 receipt sequence is not contiguous"):
        Gate6ReceiptLedger(receipt_directory=ledger_dir)


def test_filename_sequence_mismatch_fails_closed(tmp_path: Path) -> None:
    """11. Prove filename/content sequence mismatch fails closed."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})

    # Rename sequence 1 file to sequence 5
    f1 = ledger_dir / "000001_rollout_review.json"
    f1.rename(ledger_dir / "000005_rollout_review.json")

    with pytest.raises(ValueError):
        Gate6ReceiptLedger(receipt_directory=ledger_dir)


def test_filename_kind_mismatch_fails_closed(tmp_path: Path) -> None:
    """12. Prove filename/content kind mismatch fails closed."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})

    # Rename kind in filename from rollout_review to tier_achievement
    f1 = ledger_dir / "000001_rollout_review.json"
    f1.rename(ledger_dir / "000001_tier_achievement.json")

    with pytest.raises(ValueError, match="Gate 6 receipt filename does not match content"):
        Gate6ReceiptLedger(receipt_directory=ledger_dir)


def test_unsupported_schema_fails_closed(tmp_path: Path) -> None:
    """13. Prove unsupported schema version fails closed."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})

    f0 = ledger_dir / "000000_tier_achievement.json"
    raw = json.loads(f0.read_text(encoding="utf-8"))
    raw["schema_version"] = "vixana.v6.gate6-receipt/9.9"
    f0.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError, match="unsupported Gate 6 receipt schema version"):
        Gate6ReceiptLedger(receipt_directory=ledger_dir)


def test_durable_append_collision_fails_closed(tmp_path: Path) -> None:
    """14. Prove durable append collision fails closed without overwrite."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})

    # Pre-create conflicting sequence 1 file
    f1 = ledger_dir / "000001_rollout_review.json"
    f1.write_text('{"fake": true}', encoding="utf-8")

    with pytest.raises(FileExistsError):
        ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})

    # Ensure pre-existing file was NOT overwritten
    assert f1.read_text(encoding="utf-8") == '{"fake": true}'


def test_durable_append_failure_does_not_mutate_in_memory_state(tmp_path: Path) -> None:
    """15. Prove durable append failure does not mutate in-memory ledger state."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    r0 = ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})

    # Pre-create conflicting file to cause FileExistsError
    f1 = ledger_dir / "000001_rollout_review.json"
    f1.write_text('{"collision": true}', encoding="utf-8")

    with pytest.raises(FileExistsError):
        ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})

    # Verify in-memory state remained completely unchanged
    assert len(ledger.receipts) == 1
    assert ledger.receipts[0] == r0
    assert ledger.payload_for(0) == {"tier": "TIER_A"}
    assert ledger.payload_for(1) is None


def test_corrupt_ledger_not_partially_exposed_as_valid(tmp_path: Path) -> None:
    """16. Prove no corrupt ledger is partially exposed as valid."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})
    ledger.append(Gate6ReceiptKind.ROLLOUT_REVIEW, {"status": "reviewed"})
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_STARTED, {"attempt_id": "att_1"})

    # Corrupt 3rd file
    f2 = ledger_dir / "000002_fit_attempt_started.json"
    f2.write_text("NOT_VALID_JSON", encoding="utf-8")

    with pytest.raises(ValueError, match="malformed Gate 6 receipt JSON"):
        Gate6ReceiptLedger(receipt_directory=ledger_dir)


def test_unexpected_non_receipt_entry_fails_closed(tmp_path: Path) -> None:
    """Prove unexpected files or subdirectories in receipt directory fail closed."""
    ledger_dir = tmp_path / "ledger"
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    ledger.append(Gate6ReceiptKind.TIER_ACHIEVEMENT, {"tier": "TIER_A"})

    # Add unrelated text file
    (ledger_dir / "foreign.txt").write_text("hello", encoding="utf-8")

    with pytest.raises(ValueError, match="unexpected non-receipt entry"):
        Gate6ReceiptLedger(receipt_directory=ledger_dir)


def test_authority_with_durable_receipt_directory(tmp_path: Path) -> None:
    """Prove authority initialized with receipt_directory persists all authority receipts."""
    receipt_dir = tmp_path / "auth_receipts"
    authority = Gate6ExecutionAuthority(receipt_directory=receipt_dir)

    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_01",),
    )
    bauth = _base_auth(run_id="run_durable_01")
    policy = _valid_test_policy()

    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=bauth,
        run_id="run_durable_01",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )
    started = authority.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="test_worker/1.0",
        monotonic_time=100.0,
    )
    finished = authority.finish_attempt(
        started=started,
        outcome=AttemptOutcome.COMPLETED,
        evidence={"result": "ok"},
    )
    stopped = authority.close_batch(
        commitment=comm,
        monotonic_time=110.0,
    )

    # Authority has 6 receipts: AUTHORIZATION_ACCEPTED, EXECUTION_COMMITTED, BATCH_STARTED,
    # FIT_ATTEMPT_STARTED, FIT_ATTEMPT_FINISHED, BATCH_STOPPED
    assert len(authority.ledger.receipts) == 6

    # Reload receipt ledger from disk independently
    reloaded_ledger = Gate6ReceiptLedger.load(receipt_dir)
    assert len(reloaded_ledger.receipts) == 6
    assert [r.kind for r in reloaded_ledger.receipts] == [
        Gate6ReceiptKind.AUTHORIZATION_ACCEPTED,
        Gate6ReceiptKind.EXECUTION_COMMITTED,
        Gate6ReceiptKind.BATCH_STARTED,
        Gate6ReceiptKind.FIT_ATTEMPT_STARTED,
        Gate6ReceiptKind.FIT_ATTEMPT_FINISHED,
        Gate6ReceiptKind.BATCH_STOPPED,
    ]
    for i in range(6):
        assert reloaded_ledger.receipts[i].digest == authority.ledger.receipts[i].digest


def test_cannot_provide_both_receipts_and_directory(tmp_path: Path) -> None:
    """Prove initializing ledger with both explicit receipts and directory raises ValueError."""
    r0 = Gate6Receipt(
        sequence=0,
        kind=Gate6ReceiptKind.TIER_ACHIEVEMENT,
        payload_digest=_digest("p"),
        previous_receipt_digest=None,
    )
    with pytest.raises(ValueError, match="cannot pass both receipts and a durable receipt_directory"):
        Gate6ReceiptLedger(receipts=[r0], receipt_directory=tmp_path)


def test_authority_cannot_provide_both_ledger_and_directory(tmp_path: Path) -> None:
    """Prove authority cannot specify both ledger and receipt_directory."""
    with pytest.raises(ValueError, match="cannot specify both ledger and receipt_directory"):
        Gate6ExecutionAuthority(ledger=Gate6ReceiptLedger(), receipt_directory=tmp_path)


# ---------------------------------------------------------------------------
# G6-S9B2B: Two-Phase Gated Worker-Launch Authority Tests
# ---------------------------------------------------------------------------


def test_launch_intent_is_durable_before_popen_and_does_not_consume_or_start_batch(tmp_path: Path) -> None:
    """1, 2, 3: Launch intent is durable before launch and does not consume attempt or start batch clock."""
    receipt_dir = tmp_path / "receipts"
    authority = Gate6ExecutionAuthority(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_01",),
    )
    bauth = _base_auth(run_id="run_intent_01")
    policy = _valid_test_policy()

    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=bauth,
        run_id="run_intent_01",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    intent = authority.prepare_launch_intent(
        commitment=comm,
        planned_fit_id="fit_01",
        policy=policy,
        monotonic_time=100.0,
    )

    assert isinstance(intent, FitLaunchIntentRecord)
    assert intent.planned_fit_id == "fit_01"
    assert intent.commitment_digest == comm.digest
    assert len(intent.launch_nonce) == 32
    assert intent.intent_monotonic == 100.0

    # 1. Durable before Popen: receipt written to disk
    intent_files = list(receipt_dir.glob("*_fit_launch_intent.json"))
    assert len(intent_files) == 1

    # 2. Does NOT consume attempt
    assert "fit_01" not in authority._started
    assert authority.get_launch_intent("fit_01") == intent
    assert not authority.is_intent_aborted("fit_01")

    # 3. Does NOT start batch clock
    assert authority.get_batch_timing(comm) is None


def test_duplicate_unresolved_launch_intent_is_rejected() -> None:
    """4. Duplicate unresolved intent for the same planned attempt is rejected."""
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_01",),
    )
    bauth = _base_auth(run_id="run_dup_intent")
    policy = _valid_test_policy()

    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=bauth,
        run_id="run_dup_intent",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    authority.prepare_launch_intent(
        commitment=comm,
        planned_fit_id="fit_01",
        policy=policy,
        monotonic_time=100.0,
    )

    with pytest.raises(Gate6AuthorizationError, match="duplicate unresolved launch intent"):
        authority.prepare_launch_intent(
            commitment=comm,
            planned_fit_id="fit_01",
            policy=policy,
            monotonic_time=101.0,
        )


def test_check_rule2_at_boundary_equality_boundary_permits_launch() -> None:
    """5, 9: Final Rule 2 check at boundary permits equality and rejects strictly beyond."""
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_01", "fit_02"),
    )
    bauth = _base_auth(run_id="run_boundary_rule2")
    policy = ResourceExecutionPolicy(
        cpu_threads=1,
        per_attempt_wall_seconds=50.0,
        batch_wall_seconds=200.0,
        finalization_reserve_seconds=50.0,
        cancellation_grace_seconds=1.0,
        memory_threshold_bytes=100 * 1024 * 1024,
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
        required_memory_scope=MemoryMeasurementScope.WORKER_PROCESS,
        max_artifact_bytes=10 * 1024 * 1024,
        max_cache_bytes=10 * 1024 * 1024,
        thread_environment=(("OMP_NUM_THREADS", "1"),),
    )

    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=bauth,
        run_id="run_boundary_rule2",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    # First attempt: batch clock not started yet, boundary check returns True
    assert authority.check_rule2_at_boundary(comm, 100.0) is True

    # Start first attempt at 100.0 -> usable deadline is 100.0 + 200.0 - 50.0 = 250.0
    authority.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="w1",
        launch_boundary_monotonic=100.0,
    )

    # For second attempt: per_attempt is 50.0. Usable deadline is 250.0.
    # At 200.0: 200.0 + 50.0 = 250.0 == 250.0 -> EQUALITY boundary permitted!
    assert authority.check_rule2_at_boundary(comm, 200.0) is True

    # At 199.9: strictly inside -> permitted
    assert authority.check_rule2_at_boundary(comm, 199.9) is True

    # At 200.1: 200.1 + 50.0 = 250.1 > 250.0 -> rejected
    assert authority.check_rule2_at_boundary(comm, 200.1) is False


def test_failed_boundary_check_produces_fit_launch_aborted_and_remains_unconsumed(tmp_path: Path) -> None:
    """6, 7, 8: Failed final Rule 2 boundary check produces FIT_LAUNCH_ABORTED and attempt remains unconsumed."""
    receipt_dir = tmp_path / "receipts"
    authority = Gate6ExecutionAuthority(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_01", "fit_02"),
    )
    bauth = _base_auth(run_id="run_abort_01")
    policy = ResourceExecutionPolicy(
        cpu_threads=1,
        per_attempt_wall_seconds=50.0,
        batch_wall_seconds=200.0,
        finalization_reserve_seconds=50.0,
        cancellation_grace_seconds=1.0,
        memory_threshold_bytes=100 * 1024 * 1024,
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
        required_memory_scope=MemoryMeasurementScope.WORKER_PROCESS,
        max_artifact_bytes=10 * 1024 * 1024,
        max_cache_bytes=10 * 1024 * 1024,
        thread_environment=(("OMP_NUM_THREADS", "1"),),
    )

    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=bauth,
        run_id="run_abort_01",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    # First attempt starts at 100.0 and finishes
    started1 = authority.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="w1",
        launch_boundary_monotonic=100.0,
    )
    authority.finish_attempt(started=started1, outcome=AttemptOutcome.COMPLETED, evidence={"ok": True})

    # Prepare intent for fit_02 at 180.0
    intent2 = authority.prepare_launch_intent(
        commitment=comm,
        planned_fit_id="fit_02",
        policy=policy,
        monotonic_time=180.0,
    )

    # Boundary check at 210.0 fails (210.0 + 50.0 = 260.0 > 250.0 usable deadline)
    assert authority.check_rule2_at_boundary(comm, 210.0) is False

    # Abort launch intent
    aborted_rec = authority.abort_launch_intent(
        intent=intent2,
        reason_code="RULE2_USABLE_DEADLINE_EXCEEDED",
        monotonic_time=210.0,
    )

    assert isinstance(aborted_rec, FitLaunchAbortedRecord)
    assert aborted_rec.planned_fit_id == "fit_02"
    assert aborted_rec.launch_intent_digest == intent2.digest
    assert aborted_rec.launch_nonce == intent2.launch_nonce
    assert aborted_rec.reason_code == "RULE2_USABLE_DEADLINE_EXCEEDED"

    # Receipt is durable on disk
    aborted_files = list(receipt_dir.glob("*_fit_launch_aborted.json"))
    assert len(aborted_files) == 1

    # Attempt remains unconsumed
    assert "fit_02" not in authority._started
    assert authority.is_intent_aborted("fit_02") is True

    # Starting aborted attempt fails closed
    with pytest.raises(Gate6AuthorizationError, match="cannot start aborted launch intent"):
        authority.start_attempt(
            commitment=comm,
            planned_fit_id="fit_02",
            worker_identity="w2",
            intent=intent2,
            launch_boundary_monotonic=210.0,
        )

    # Batch closes with BUDGET_EXHAUSTED and fit_02 is unstarted
    stop_rec = authority.close_batch(commitment=comm, monotonic_time=215.0)
    assert stop_rec.stop_reason is StopReason.BUDGET_EXHAUSTED
    assert stop_rec.unstarted_planned_attempt_ids == ("fit_02",)


def test_cannot_close_batch_with_unresolved_launch_intent() -> None:
    """Proves batch cannot close while an unresolved launch intent exists."""
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_01", "fit_02"),
    )
    bauth = _base_auth(run_id="run_unres_close")
    policy = _valid_test_policy()

    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=bauth,
        run_id="run_unres_close",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    # Start and finish fit_01
    started1 = authority.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="w1",
        launch_boundary_monotonic=100.0,
    )
    authority.finish_attempt(started=started1, outcome=AttemptOutcome.COMPLETED, evidence={"ok": True})

    # Prepare intent for fit_02 but do not abort or start it (unresolved)
    authority.prepare_launch_intent(
        commitment=comm,
        planned_fit_id="fit_02",
        policy=policy,
        monotonic_time=110.0,
    )

    with pytest.raises(Gate6AuthorizationError, match="cannot close batch with unresolved launch intent"):
        authority.close_batch(commitment=comm, monotonic_time=120.0)

    assert authority.close_batch_if_ready(commitment=comm, monotonic_time=120.0) is None


def test_successful_first_launch_records_batch_started_before_started(tmp_path: Path) -> None:
    """14, 15, 16: First launch records BATCH_STARTED at boundary time before FIT_ATTEMPT_STARTED."""
    receipt_dir = tmp_path / "receipts"
    authority = Gate6ExecutionAuthority(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_01",),
    )
    bauth = _base_auth(run_id="run_first_order")
    policy = _valid_test_policy(batch_wall_seconds=500.0, per_attempt_wall_seconds=100.0, finalization_reserve_seconds=50.0)

    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=bauth,
        run_id="run_first_order",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    intent = authority.prepare_launch_intent(
        commitment=comm,
        planned_fit_id="fit_01",
        policy=policy,
        monotonic_time=100.0,
    )

    ident = LinuxPhysicalWorkerIdentity(
        worker_pid=4242,
        worker_pgid=4242,
        worker_start_token=8888,
        boot_id="boot-uuid-1",
        launch_nonce=intent.launch_nonce,
    )

    started = authority.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="gate6_scripted_worker_child/1.0",
        launch_boundary_monotonic=105.0,
        intent=intent,
        physical_identity=ident,
        process_created=True,
    )

    timing = authority.get_batch_timing(comm)
    assert timing is not None
    assert timing.batch_started_monotonic == 105.0
    assert timing.usable_attempt_deadline_monotonic == 105.0 + 500.0 - 50.0

    # Receipts order:
    # 0: AUTHORIZATION_ACCEPTED
    # 1: EXECUTION_COMMITTED
    # 2: FIT_LAUNCH_INTENT
    # 3: BATCH_STARTED
    # 4: FIT_ATTEMPT_STARTED
    receipts = authority.ledger.receipts
    assert len(receipts) == 5
    assert receipts[2].kind is Gate6ReceiptKind.FIT_LAUNCH_INTENT
    assert receipts[3].kind is Gate6ReceiptKind.BATCH_STARTED
    assert receipts[4].kind is Gate6ReceiptKind.FIT_ATTEMPT_STARTED

    assert started.launch_intent_digest == intent.digest
    assert started.launch_nonce == intent.launch_nonce
    assert started.launch_boundary_monotonic == 105.0
    assert started.physical_identity == ident
    assert started.process_created is True


def test_first_attempt_popen_failure_records_batch_started_and_started_and_finished() -> None:
    """18, 19, 20: First attempt Popen failure starts batch clock, records STARTED with process_created=False, and FINISHED."""
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_01",),
    )
    bauth = _base_auth(run_id="run_popen_fail")
    policy = _valid_test_policy()

    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=bauth,
        run_id="run_popen_fail",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    intent = authority.prepare_launch_intent(
        commitment=comm,
        planned_fit_id="fit_01",
        policy=policy,
        monotonic_time=100.0,
    )

    # Boundary time captured immediately before Popen
    boundary_time = 102.5

    # Popen raises, start_attempt called with process_created=False
    started = authority.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="gate6_scripted_worker_child/1.0",
        policy=policy,
        launch_boundary_monotonic=boundary_time,
        intent=intent,
        process_created=False,
        launch_error="OSError: execve failed",
    )

    # 18. First attempt Popen failure still starts batch clock at boundary time
    timing = authority.get_batch_timing(comm)
    assert timing is not None
    assert timing.batch_started_monotonic == boundary_time

    assert started.process_created is False
    assert started.launch_boundary_monotonic == boundary_time
    assert started.launch_intent_digest == intent.digest

    # 19, 20: Finished receipt with WORKER_LAUNCH_FAILED
    finished = authority.finish_attempt(
        started=started,
        outcome=AttemptOutcome.WORKER_LAUNCH_FAILED,
        evidence={"error": "execve failed"},
    )
    assert finished.outcome is AttemptOutcome.WORKER_LAUNCH_FAILED

    # Attempt is consumed
    assert "fit_01" in authority._started
    assert "fit_01" in authority._finished

    # Re-running fails closed
    with pytest.raises(Gate6AuthorizationError, match="planned attempt authority is already consumed"):
        authority.prepare_launch_intent(
            commitment=comm,
            planned_fit_id="fit_01",
            policy=policy,
        )


def test_later_attempt_popen_failure_does_not_reset_batch_timing() -> None:
    """21. Later attempt Popen failure does not reset or duplicate batch timing."""
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_01", "fit_02"),
    )
    bauth = _base_auth(run_id="run_later_fail")
    policy = _valid_test_policy()

    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=bauth,
        run_id="run_later_fail",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    # Fit 1 starts at 100.0
    started1 = authority.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="w1",
        launch_boundary_monotonic=100.0,
    )
    authority.finish_attempt(started=started1, outcome=AttemptOutcome.COMPLETED, evidence={"ok": True})

    # Fit 2 launch fails at 120.0
    intent2 = authority.prepare_launch_intent(
        commitment=comm,
        planned_fit_id="fit_02",
        policy=policy,
        monotonic_time=120.0,
    )
    started2 = authority.start_attempt(
        commitment=comm,
        planned_fit_id="fit_02",
        worker_identity="w2",
        launch_boundary_monotonic=120.0,
        intent=intent2,
        process_created=False,
        launch_error="OSError",
    )
    authority.finish_attempt(started=started2, outcome=AttemptOutcome.WORKER_LAUNCH_FAILED, evidence={})

    # Timing unchanged: batch started monotonic remains 100.0
    timing = authority.get_batch_timing(comm)
    assert timing is not None
    assert timing.batch_started_monotonic == 100.0

    # Exactly one BATCH_STARTED receipt
    batch_started_receipts = [r for r in authority.ledger.receipts if r.kind is Gate6ReceiptKind.BATCH_STARTED]
    assert len(batch_started_receipts) == 1


def test_persistence_failure_quarantine_prevents_authority_reuse() -> None:
    """24. Persistence failure during start_attempt quarantines authority and prevents reuse."""
    authority = Gate6ExecutionAuthority()
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=("fit_01",),
    )
    bauth = _base_auth(run_id="run_persist_fail")
    policy = _valid_test_policy()

    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=bauth,
        run_id="run_persist_fail",
        resource_execution_policy_digest=policy.digest,
        policy=policy,
    )

    intent = authority.prepare_launch_intent(
        commitment=comm,
        planned_fit_id="fit_01",
        policy=policy,
        monotonic_time=100.0,
    )

    # Simulate ledger append failure during start_attempt
    original_append = authority.ledger.append

    def _broken_append(kind: Gate6ReceiptKind, payload: object) -> Gate6Receipt:
        if kind is Gate6ReceiptKind.FIT_ATTEMPT_STARTED:
            raise OSError("Disk write failed during FIT_ATTEMPT_STARTED")
        return original_append(kind, payload)

    authority.ledger.append = _broken_append  # type: ignore[method-assign]

    with pytest.raises(OSError, match="Disk write failed"):
        authority.start_attempt(
            commitment=comm,
            planned_fit_id="fit_01",
            worker_identity="w1",
            launch_boundary_monotonic=100.0,
            intent=intent,
        )

    # Attempt is quarantined in _failed_starts
    assert "fit_01" in authority._failed_starts
    assert "fit_01" not in authority._started

    # Subsequent start_attempt fails closed
    with pytest.raises(Gate6AuthorizationError, match="persistence failure quarantine"):
        authority.start_attempt(
            commitment=comm,
            planned_fit_id="fit_01",
            worker_identity="w1",
            launch_boundary_monotonic=101.0,
            intent=intent,
        )


def test_new_receipt_kinds_round_trip_through_durable_ledger_reload(tmp_path: Path) -> None:
    """25. FIT_LAUNCH_INTENT and FIT_LAUNCH_ABORTED round-trip through durable ledger reload."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    dummy_digest = "a" * 64

    intent = FitLaunchIntentRecord(
        commitment_digest=dummy_digest,
        planned_fit_id="fit_01",
        attempt_id="attempt_01",
        resource_execution_policy_digest=dummy_digest,
        launch_nonce="nonce_test_01",
        intent_monotonic=100.0,
    )
    r0 = ledger.append(Gate6ReceiptKind.FIT_LAUNCH_INTENT, intent)

    aborted = FitLaunchAbortedRecord(
        commitment_digest=dummy_digest,
        planned_fit_id="fit_01",
        attempt_id="attempt_01",
        launch_intent_digest=intent.digest,
        launch_nonce="nonce_test_01",
        reason_code="RULE2_USABLE_DEADLINE_EXCEEDED",
        aborted_monotonic=101.0,
        previous_receipt_digest=r0.digest,
    )
    r1 = ledger.append(Gate6ReceiptKind.FIT_LAUNCH_ABORTED, aborted)

    # Reload from disk
    reloaded = Gate6ReceiptLedger.load(receipt_dir)
    assert len(reloaded.receipts) == 2
    assert reloaded.receipts[0].kind is Gate6ReceiptKind.FIT_LAUNCH_INTENT
    assert reloaded.receipts[0].digest == r0.digest
    assert reloaded.receipts[1].kind is Gate6ReceiptKind.FIT_LAUNCH_ABORTED
    assert reloaded.receipts[1].digest == r1.digest
    assert reloaded.receipts[1].previous_receipt_digest == r0.digest


# ==============================================================================
# G6-S9C1: Deterministic Gate 6 Authority Reconstruction from Durable Ledger
# ==============================================================================

def _setup_scripted_replay_env(
    tmp_path: Path,
    *,
    planned_actions: tuple[str, ...] = ("fit_01", "fit_02"),
    policy: ResourceExecutionPolicy | None = None,
    clock_start: float = 100.0,
    runtime_boot_id: str = "boot_test_fixed_1234",
) -> tuple[Gate6ReceiptLedger, ResourceExecutionPolicy, ExperimentSpecification, ScriptedHarnessAuthorization, ExecutionCommitment, Gate6ExecutionAuthority]:
    receipt_dir = tmp_path / "receipts"
    authority = Gate6ExecutionAuthority(receipt_directory=receipt_dir, clock=lambda: clock_start)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(
        experiment_specification_digest=spec.digest,
        planned_actions=planned_actions,
    )
    pol = policy if policy is not None else _valid_test_policy()
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=pol.digest,
    )
    authority.register_resource_policy(pol)
    return authority.ledger, pol, spec, sauth, commitment, authority


def _run_attempt(
    authority: Gate6ExecutionAuthority,
    commitment: ExecutionCommitment,
    planned_fit_id: str,
    *,
    policy: ResourceExecutionPolicy,
    start_mono: float,
    finish_mono: float | None = None,
    outcome: AttemptOutcome = AttemptOutcome.COMPLETED,
    runtime_boot_id: str = "boot_test_fixed_1234",
    artifacts: tuple[str, ...] = (),
) -> tuple[FitLaunchIntentRecord, FitAttemptReceipt, FitAttemptReceipt | None]:
    intent = authority.create_launch_intent(
        commitment=commitment,
        planned_fit_id=planned_fit_id,
        monotonic_time=start_mono,
    )
    started = authority.start_attempt(
        commitment=commitment,
        planned_fit_id=planned_fit_id,
        worker_identity=f"worker_{planned_fit_id}",
        policy=policy,
        monotonic_time=start_mono,
        intent=intent,
        runtime_boot_id=runtime_boot_id,
    )
    finished = None
    if finish_mono is not None:
        finished = authority.finish_attempt(
            started=started,
            outcome=outcome,
            evidence={"artifacts": artifacts},
        )
    return intent, started, finished


def test_deterministic_replay_identical_state_digests(tmp_path: Path) -> None:
    """1. Pure deterministic replay: reconstruct twice from same ledger -> identical state digests."""
    ledger, pol, spec, sauth, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    auth1 = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    auth2 = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )

    assert [c.digest for c in auth1.get_commitments()] == [c.digest for c in auth2.get_commitments()]
    t1 = auth1.get_batch_timing(comm)
    t2 = auth2.get_batch_timing(comm)
    assert t1 is not None and t2 is not None
    assert t1.digest == t2.digest
    assert auth1.get_attempt_replay_state("fit_01") == auth2.get_attempt_replay_state("fit_01") == FitReplayState.FINISHED
    assert auth1.get_attempt_replay_state("fit_02") == auth2.get_attempt_replay_state("fit_02") == FitReplayState.UNSTARTED
    assert auth1.can_continue_commitment(comm, current_boot_id="boot_test_fixed_1234", monotonic_time=110.0) == auth2.can_continue_commitment(comm, current_boot_id="boot_test_fixed_1234", monotonic_time=110.0)


def test_replay_receipt_immutability_does_not_alter_ledger_or_append(tmp_path: Path) -> None:
    """2. Receipt immutability: replay does not alter ledger files or append receipts."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)
    orig_receipts = tuple(ledger.receipts)
    orig_count = len(orig_receipts)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )

    assert len(ledger.receipts) == orig_count
    assert tuple(ledger.receipts) == orig_receipts
    assert len(reconstructed.ledger.receipts) == orig_count


def test_file_byte_identity_before_and_after_replay(tmp_path: Path) -> None:
    """3. File byte identity: ledger file hashes before/after replay are bit-identical."""
    receipt_dir = tmp_path / "receipts"
    authority = Gate6ExecutionAuthority(receipt_directory=receipt_dir, clock=lambda: 100.0)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("fit_01",))
    pol = _valid_test_policy()
    comm = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=pol.digest,
    )
    _run_attempt(authority, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    # Compute sha256 of all files
    before_hashes = {}
    for f in receipt_dir.glob("*"):
        if f.is_file():
            before_hashes[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()

    reloaded_ledger = Gate6ReceiptLedger.load(receipt_dir)
    _ = Gate6ExecutionAuthority.from_ledger(reloaded_ledger, policies_by_digest={pol.digest: pol})

    after_hashes = {}
    for f in receipt_dir.glob("*"):
        if f.is_file():
            after_hashes[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()

    assert before_hashes == after_hashes


def test_exact_identity_reconstruction(tmp_path: Path) -> None:
    """4. Exact identity reconstruction: planned fit IDs, authorization digests, commitment IDs match."""
    ledger, pol, spec, sauth, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    reloaded_comm = reconstructed.get_commitment(comm.digest)
    assert reloaded_comm is not None
    assert reloaded_comm.commitment_id == comm.commitment_id
    assert reloaded_comm.authorization_digest == sauth.digest
    assert reloaded_comm.experiment_specification_digest == spec.digest
    assert reloaded_comm.resource_execution_policy_digest == pol.digest
    assert reloaded_comm.planned_attempt_ids == ("fit_01", "fit_02")


def test_timing_reconstruction(tmp_path: Path) -> None:
    """5. Timing reconstruction: batch start, usable deadline, batch deadline match original values."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    orig_timing = auth.get_batch_timing(comm)
    assert orig_timing is not None

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    rec_timing = reconstructed.get_batch_timing(comm)
    assert rec_timing is not None
    assert rec_timing.batch_started_monotonic == orig_timing.batch_started_monotonic == 100.0
    assert rec_timing.usable_attempt_deadline_monotonic == orig_timing.usable_attempt_deadline_monotonic
    assert rec_timing.batch_deadline_monotonic == orig_timing.batch_deadline_monotonic
    assert rec_timing.runtime_boot_id == orig_timing.runtime_boot_id == "boot_test_fixed_1234"
    assert rec_timing.schema_version == "vixana.v6.batch-timing-record/1.1"


def test_finished_attempt_reconstruction(tmp_path: Path) -> None:
    """6. Finished attempt reconstruction: completed attempts have exact outcome, artifacts, duration."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(
        auth,
        comm,
        "fit_01",
        policy=pol,
        start_mono=100.0,
        finish_mono=107.5,
        outcome=AttemptOutcome.COMPLETED,
        artifacts=("art_digest_1", "art_digest_2"),
    )

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.get_attempt_replay_state("fit_01") is FitReplayState.FINISHED
    assert reconstructed.is_attempt_consumed("fit_01") is True
    assert reconstructed.is_attempt_consumed_unfinished("fit_01") is False
    assert reconstructed.is_attempt_ambiguous("fit_01") is False


def test_ambiguous_quarantine_intent_without_abort_or_start(tmp_path: Path) -> None:
    """7. Ambiguous quarantine: FIT_LAUNCH_INTENT without abort/start -> AMBIGUOUS_LAUNCH_QUARANTINE."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    # fit_02 gets intent only (simulating crash before Popen / start)
    auth.create_launch_intent(commitment=comm, planned_fit_id="fit_02", monotonic_time=110.0)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.get_attempt_replay_state("fit_02") is FitReplayState.AMBIGUOUS_LAUNCH_QUARANTINE
    assert reconstructed.is_attempt_ambiguous("fit_02") is True
    assert reconstructed.is_attempt_consumed("fit_02") is False
    assert reconstructed.is_attempt_available("fit_02") is False


def test_ambiguous_cannot_start_unstarted_attempt(tmp_path: Path) -> None:
    """8. Ambiguous cannot start: unstarted attempt after ambiguous intent cannot be started."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(
        tmp_path, planned_actions=("fit_01", "fit_02", "fit_03")
    )
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)
    auth.create_launch_intent(commitment=comm, planned_fit_id="fit_02", monotonic_time=110.0)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.get_attempt_replay_state("fit_03") is FitReplayState.UNSTARTED
    assert reconstructed.is_attempt_available("fit_03") is False
    assert reconstructed.is_continuation_allowed(comm) is False

    with pytest.raises(Gate6AuthorizationError, match="continuation blocked: attempt fit_02 is in AMBIGUOUS_LAUNCH_QUARANTINE"):
        reconstructed.start_attempt(
            commitment=comm,
            planned_fit_id="fit_03",
            worker_identity="worker_03",
            policy=pol,
            monotonic_time=115.0,
        )


def test_ambiguous_cannot_retry(tmp_path: Path) -> None:
    """9. Ambiguous cannot retry: ambiguous attempt cannot be retried."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)
    auth.create_launch_intent(commitment=comm, planned_fit_id="fit_02", monotonic_time=110.0)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    with pytest.raises(Gate6AuthorizationError, match="planned attempt is in AMBIGUOUS_LAUNCH_QUARANTINE: fit_02"):
        reconstructed.start_attempt(
            commitment=comm,
            planned_fit_id="fit_02",
            worker_identity="worker_02",
            policy=pol,
            monotonic_time=115.0,
        )


def test_ambiguous_cannot_transfer(tmp_path: Path) -> None:
    """10. Ambiguous cannot transfer: authority refuse cannot reallocate attempt ID."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.is_attempt_available("fit_01") is False
    allowed, reason = reconstructed.can_continue_commitment(comm)
    assert not allowed
    assert reason is not None and "AMBIGUOUS_LAUNCH_QUARANTINE" in reason


def test_consumed_unfinished_from_intent_and_batch_started_without_started(tmp_path: Path) -> None:
    """11. Consumed-unfinished from intent + BATCH_STARTED without STARTED."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("fit_01", "fit_02"))
    pol = _valid_test_policy()
    auth = Gate6ExecutionAuthority(ledger=ledger)
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=pol.digest,
    )
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    timing = BatchTimingRecord(
        commitment_digest=comm.digest,
        resource_execution_policy_digest=pol.digest,
        batch_started_monotonic=100.0,
        batch_wall_seconds=pol.batch_wall_seconds,
        finalization_reserve_seconds=pol.finalization_reserve_seconds,
        per_attempt_wall_seconds=pol.per_attempt_wall_seconds,
        batch_deadline_monotonic=160.0,
        usable_attempt_deadline_monotonic=155.0,
        runtime_boot_id="boot_test_fixed_1234",
        schema_version="vixana.v6.batch-timing-record/1.1",
    )
    ledger.append(Gate6ReceiptKind.BATCH_STARTED, timing)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.get_attempt_replay_state("fit_01") is FitReplayState.CONSUMED_UNFINISHED
    assert reconstructed.is_attempt_consumed("fit_01") is True
    assert reconstructed.is_attempt_consumed_unfinished("fit_01") is True
    assert reconstructed.is_attempt_ambiguous("fit_01") is False


def test_consumed_unfinished_from_started_without_finished(tmp_path: Path) -> None:
    """12. Consumed-unfinished from STARTED without FINISHED."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    auth.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent,
        runtime_boot_id="boot_test_fixed_1234",
    )

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.get_attempt_replay_state("fit_01") is FitReplayState.CONSUMED_UNFINISHED
    assert reconstructed.is_attempt_consumed("fit_01") is True
    assert reconstructed.is_attempt_consumed_unfinished("fit_01") is True
    assert reconstructed.is_attempt_ambiguous("fit_01") is False


def test_consumed_unfinished_blocks_continuation(tmp_path: Path) -> None:
    """13. Consumed-unfinished blocks continuation until custody resolved."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    auth.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent,
        runtime_boot_id="boot_test_fixed_1234",
    )

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.is_attempt_available("fit_02") is False
    assert reconstructed.is_continuation_allowed(comm) is False

    with pytest.raises(Gate6AuthorizationError, match="continuation blocked: attempt fit_01 is CONSUMED_UNFINISHED"):
        reconstructed.start_attempt(
            commitment=comm,
            planned_fit_id="fit_02",
            worker_identity="worker_02",
            policy=pol,
            monotonic_time=110.0,
        )


def test_batch_stop_reconstruction(tmp_path: Path) -> None:
    """14. Batch stop reconstruction: stopped batch reflects exact terminalized and unstarted sets."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)
    _run_attempt(auth, comm, "fit_02", policy=pol, start_mono=106.0, finish_mono=111.0)
    stop_rec = auth.close_batch(commitment=comm, monotonic_time=112.0)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    rec_stop = reconstructed.get_batch_stop(comm)
    assert rec_stop is not None
    assert rec_stop.stop_reason is StopReason.COMPLETED_PLANNED_WORK
    assert rec_stop.terminalized_planned_attempt_ids == ("fit_01", "fit_02")
    assert rec_stop.unstarted_planned_attempt_ids == ()
    assert rec_stop.started_planned_attempt_ids == ("fit_01", "fit_02")
    assert rec_stop.digest == stop_rec.digest


def test_closed_batch_immutability(tmp_path: Path) -> None:
    """15. Closed batch immutability: closed batch cannot accept new starts post-replay."""
    pol = _valid_test_policy(
        batch_wall_seconds=60.0,
        per_attempt_wall_seconds=30.0,
        finalization_reserve_seconds=10.0,
    )
    ledger, _, _, _, comm, auth = _setup_scripted_replay_env(
        tmp_path,
        planned_actions=("fit_01", "fit_02"),
        policy=pol,
    )
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=125.0)
    auth.close_batch(commitment=comm, monotonic_time=125.0)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    allowed, reason = reconstructed.can_continue_commitment(comm)
    assert not allowed
    assert reason == "batch is already closed; no further attempts may start"

    with pytest.raises(Gate6AuthorizationError, match="batch is already closed; no further attempts may start"):
        reconstructed.start_attempt(
            commitment=comm,
            planned_fit_id="fit_02",
            worker_identity="worker_02",
            policy=pol,
            monotonic_time=130.0,
        )


def test_transition_validation_duplicate_authorization(tmp_path: Path) -> None:
    """16. Transition validation: duplicate authorization -> ValueError."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    auth_obj = _valid_scripted_auth()
    ledger.append(Gate6ReceiptKind.AUTHORIZATION_ACCEPTED, auth_obj)
    ledger.append(Gate6ReceiptKind.AUTHORIZATION_ACCEPTED, auth_obj)

    with pytest.raises(ValueError, match="duplicate authorization identity"):
        Gate6ExecutionAuthority.reconstruct(ledger)


def test_transition_validation_unknown_specification(tmp_path: Path) -> None:
    """17. Transition validation: authorization references unknown specification -> ValueError."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest)
    ledger.append(Gate6ReceiptKind.AUTHORIZATION_ACCEPTED, sauth)

    comm = ExecutionCommitment(
        commitment_id="comm_01",
        authorization_digest=sauth.digest,
        experiment_specification_digest="0" * 64,
        resource_execution_policy_digest=_digest("pol"),
        planned_attempt_ids=("fit_01",),
        protected_access=ProtectedAccess.NONE,
        base_authorization_decision_id="decision_test_01",
        scripted=True,
    )
    ledger.append(Gate6ReceiptKind.EXECUTION_COMMITTED, comm)

    with pytest.raises(ValueError, match="commitment referencing unknown specification"):
        Gate6ExecutionAuthority.reconstruct(ledger)


def test_transition_validation_duplicate_commitment(tmp_path: Path) -> None:
    """18. Transition validation: duplicate commitment -> ValueError."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    auth = Gate6ExecutionAuthority(ledger=ledger)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest)
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=_digest("pol"),
    )
    ledger.append(Gate6ReceiptKind.EXECUTION_COMMITTED, comm)

    with pytest.raises(ValueError, match="duplicate commitment"):
        Gate6ExecutionAuthority.reconstruct(ledger)


def test_transition_validation_aborted_without_intent(tmp_path: Path) -> None:
    """19. Transition validation: ABORTED without intent -> ValueError."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    auth = Gate6ExecutionAuthority(ledger=ledger)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest)
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=_digest("pol"),
    )

    ab = FitLaunchAbortedRecord(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id="attempt_01",
        launch_intent_digest=_digest("missing_intent"),
        launch_nonce="nonce_missing",
        reason_code="RULE2_USABLE_DEADLINE_EXCEEDED",
        aborted_monotonic=101.0,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_LAUNCH_ABORTED, ab)

    with pytest.raises(ValueError, match="FIT_LAUNCH_ABORTED without matching intent"):
        Gate6ExecutionAuthority.reconstruct(ledger)


def test_transition_validation_started_without_intent(tmp_path: Path) -> None:
    """20. Transition validation: STARTED without intent -> ValueError."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    auth = Gate6ExecutionAuthority(ledger=ledger)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("fit_01", "fit_02"))
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=_digest("pol"),
    )

    intent1 = FitLaunchIntentRecord(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id="attempt_01",
        resource_execution_policy_digest=comm.resource_execution_policy_digest,
        launch_nonce="nonce_01",
        intent_monotonic=100.0,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_LAUNCH_INTENT, intent1)

    st2 = FitAttemptReceipt(
        commitment_digest=comm.digest,
        planned_fit_id="fit_02",
        attempt_id="attempt_02",
        worker_identity="worker_02",
        sequence=0,
        outcome=AttemptOutcome.STARTED,
        evidence_digest=_digest("started_evidence"),
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_STARTED, st2)

    with pytest.raises(ValueError, match="STARTED without matching launch intent"):
        Gate6ExecutionAuthority.reconstruct(ledger)


def test_transition_validation_started_after_aborted(tmp_path: Path) -> None:
    """21. Transition validation: STARTED after ABORTED -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    auth.abort_launch_intent(intent=intent, monotonic_time=101.0)

    st = FitAttemptReceipt(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id=intent.attempt_id,
        worker_identity="worker_01",
        sequence=0,
        outcome=AttemptOutcome.STARTED,
        evidence_digest=_digest("started_evidence"),
        launch_intent_digest=intent.digest,
        launch_nonce=intent.launch_nonce,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_STARTED, st)

    with pytest.raises(ValueError, match="STARTED after ABORTED"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_aborted_after_started(tmp_path: Path) -> None:
    """22. Transition validation: ABORTED after STARTED -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    auth.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent,
    )

    ab = FitLaunchAbortedRecord(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id=intent.attempt_id,
        launch_intent_digest=intent.digest,
        launch_nonce=intent.launch_nonce,
        reason_code="RULE2_USABLE_DEADLINE_EXCEEDED",
        aborted_monotonic=105.0,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_LAUNCH_ABORTED, ab)

    with pytest.raises(ValueError, match="ABORTED after STARTED"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_duplicate_intent(tmp_path: Path) -> None:
    """23. Transition validation: duplicate intent -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)

    intent2 = FitLaunchIntentRecord(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id="attempt_01_dup",
        resource_execution_policy_digest=comm.resource_execution_policy_digest,
        launch_nonce="nonce_dup",
        intent_monotonic=101.0,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_LAUNCH_INTENT, intent2)

    with pytest.raises(ValueError, match="duplicate unresolved intent"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_duplicate_started(tmp_path: Path) -> None:
    """24. Transition validation: duplicate STARTED -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    st = auth.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent,
    )
    st_dup = FitAttemptReceipt(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id=st.attempt_id,
        worker_identity=st.worker_identity,
        sequence=st.sequence,
        outcome=AttemptOutcome.STARTED,
        evidence_digest=st.evidence_digest,
        launch_intent_digest=intent.digest,
        launch_nonce=intent.launch_nonce,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_STARTED, st_dup)

    with pytest.raises(ValueError, match="duplicate STARTED"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_finished_without_started(tmp_path: Path) -> None:
    """25. Transition validation: FINISHED without STARTED -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    fn = FitAttemptReceipt(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id="attempt_never_started",
        worker_identity="worker_01",
        sequence=0,
        outcome=AttemptOutcome.COMPLETED,
        evidence_digest=_digest("finished_evidence"),
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_FINISHED, fn)

    with pytest.raises(ValueError, match="FINISHED without STARTED"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_duplicate_finished(tmp_path: Path) -> None:
    """26. Transition validation: duplicate FINISHED -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _, _, fn = _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)
    assert fn is not None

    fn_dup = FitAttemptReceipt(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id=fn.attempt_id,
        worker_identity=fn.worker_identity,
        sequence=fn.sequence,
        outcome=AttemptOutcome.COMPLETED,
        evidence_digest=_digest("dup_evidence"),
        launch_intent_digest=fn.launch_intent_digest,
        launch_nonce=fn.launch_nonce,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_FINISHED, fn_dup)

    with pytest.raises(ValueError, match="duplicate FINISHED"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_duplicate_batch_started(tmp_path: Path) -> None:
    """27. Transition validation: duplicate BATCH_STARTED -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    timing = auth.get_batch_timing(comm)
    assert timing is not None
    timing_dup = BatchTimingRecord(
        commitment_digest=comm.digest,
        resource_execution_policy_digest=pol.digest,
        batch_started_monotonic=106.0,
        batch_wall_seconds=pol.batch_wall_seconds,
        finalization_reserve_seconds=pol.finalization_reserve_seconds,
        per_attempt_wall_seconds=pol.per_attempt_wall_seconds,
        batch_deadline_monotonic=166.0,
        usable_attempt_deadline_monotonic=161.0,
        runtime_boot_id="boot_test_fixed_1234",
    )
    ledger.append(Gate6ReceiptKind.BATCH_STARTED, timing_dup)

    with pytest.raises(ValueError, match="BATCH_STARTED more than once"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_invalid_first_attempt_ordering_batch_started_after_started(tmp_path: Path) -> None:
    """28. Transition validation: invalid first-attempt ordering (BATCH_STARTED after attempt started) -> ValueError."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("fit_01",))
    pol = _valid_test_policy()
    auth = Gate6ExecutionAuthority(ledger=ledger)
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=pol.digest,
    )
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)

    st = FitAttemptReceipt(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id=intent.attempt_id,
        worker_identity="worker_01",
        sequence=0,
        outcome=AttemptOutcome.STARTED,
        evidence_digest=_digest("started_evidence"),
        launch_intent_digest=intent.digest,
        launch_nonce=intent.launch_nonce,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_STARTED, st)

    timing = BatchTimingRecord(
        commitment_digest=comm.digest,
        resource_execution_policy_digest=pol.digest,
        batch_started_monotonic=100.0,
        batch_wall_seconds=pol.batch_wall_seconds,
        finalization_reserve_seconds=pol.finalization_reserve_seconds,
        per_attempt_wall_seconds=pol.per_attempt_wall_seconds,
        batch_deadline_monotonic=160.0,
        usable_attempt_deadline_monotonic=155.0,
        runtime_boot_id="boot_test_fixed_1234",
    )
    ledger.append(Gate6ReceiptKind.BATCH_STARTED, timing)

    with pytest.raises(ValueError, match="invalid first-attempt BATCH_STARTED ordering: BATCH_STARTED after attempt started"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_duplicate_batch_stopped(tmp_path: Path) -> None:
    """29. Transition validation: duplicate BATCH_STOPPED -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)
    _run_attempt(auth, comm, "fit_02", policy=pol, start_mono=106.0, finish_mono=111.0)
    stop_rec = auth.close_batch(commitment=comm, monotonic_time=112.0)

    stop_dup = BatchStopRecord(
        commitment_digest=comm.digest,
        resource_execution_policy_digest=comm.resource_execution_policy_digest,
        batch_timing_record_digest=stop_rec.batch_timing_record_digest,
        stop_reason=StopReason.COMPLETED_PLANNED_WORK,
        batch_stopped_monotonic=113.0,
        all_planned_attempt_ids=stop_rec.all_planned_attempt_ids,
        started_planned_attempt_ids=stop_rec.started_planned_attempt_ids,
        terminalized_planned_attempt_ids=stop_rec.terminalized_planned_attempt_ids,
        unstarted_planned_attempt_ids=stop_rec.unstarted_planned_attempt_ids,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.BATCH_STOPPED, stop_dup)

    with pytest.raises(ValueError, match="BATCH_STOPPED twice"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_attempt_start_after_batch_stop(tmp_path: Path) -> None:
    """30. Transition validation: attempt start after batch stop -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)
    _run_attempt(auth, comm, "fit_02", policy=pol, start_mono=106.0, finish_mono=111.0)
    auth.close_batch(commitment=comm, monotonic_time=112.0)

    post_intent = FitLaunchIntentRecord(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id="attempt_post_stop",
        resource_execution_policy_digest=comm.resource_execution_policy_digest,
        launch_nonce="nonce_post",
        intent_monotonic=115.0,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_LAUNCH_INTENT, post_intent)

    with pytest.raises(ValueError, match="attempt start after batch stop: FIT_LAUNCH_INTENT after BATCH_STOPPED"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_finish_receipt_identity_mismatch(tmp_path: Path) -> None:
    """31. Transition validation: finish receipt identity mismatch -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    st = auth.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent,
    )
    fn_corrupt = FitAttemptReceipt(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id="corrupted_attempt_id",
        worker_identity=st.worker_identity,
        sequence=st.sequence,
        outcome=AttemptOutcome.COMPLETED,
        evidence_digest=_digest("corrupt_evidence"),
        launch_intent_digest=st.launch_intent_digest,
        launch_nonce=st.launch_nonce,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_FINISHED, fn_corrupt)

    with pytest.raises(ValueError, match="finish receipt identity mismatch: attempt_id"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_changed_policy_digest_mid_batch(tmp_path: Path) -> None:
    """32. Transition validation: changed policy digest mid-batch -> ValueError."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("fit_01",))
    pol = _valid_test_policy()
    auth = Gate6ExecutionAuthority(ledger=ledger)
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=pol.digest,
    )
    bad_policy_digest = _digest("different_policy")
    intent = FitLaunchIntentRecord(
        commitment_digest=comm.digest,
        planned_fit_id="fit_01",
        attempt_id="attempt_01",
        resource_execution_policy_digest=bad_policy_digest,
        launch_nonce="nonce_01",
        intent_monotonic=100.0,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_LAUNCH_INTENT, intent)

    with pytest.raises(ValueError, match="changed resource-policy digest in FIT_LAUNCH_INTENT"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_batch_stop_lists_inconsistent(tmp_path: Path) -> None:
    """33. Transition validation: batch stop lists inconsistent with planned IDs -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path)
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)
    _run_attempt(auth, comm, "fit_02", policy=pol, start_mono=106.0, finish_mono=111.0)
    timing = auth.get_batch_timing(comm)
    assert timing is not None

    corrupted_stop = BatchStopRecord(
        commitment_digest=comm.digest,
        resource_execution_policy_digest=comm.resource_execution_policy_digest,
        batch_timing_record_digest=timing.digest,
        stop_reason=StopReason.COMPLETED_PLANNED_WORK,
        batch_stopped_monotonic=112.0,
        all_planned_attempt_ids=("fit_01", "fit_02", "fit_extra"),
        started_planned_attempt_ids=("fit_01", "fit_02"),
        terminalized_planned_attempt_ids=("fit_01", "fit_02"),
        unstarted_planned_attempt_ids=("fit_extra",),
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.BATCH_STOPPED, corrupted_stop)

    with pytest.raises(ValueError, match="batch stop lists inconsistent with planned IDs"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_corrupt_impossible_attempt_ids(tmp_path: Path) -> None:
    """34. Transition validation: corrupt impossible attempt IDs -> ValueError."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path, planned_actions=("fit_01",))
    ghost_intent = FitLaunchIntentRecord(
        commitment_digest=comm.digest,
        planned_fit_id="ghost_fit_42",
        attempt_id="attempt_ghost",
        resource_execution_policy_digest=comm.resource_execution_policy_digest,
        launch_nonce="nonce_ghost",
        intent_monotonic=100.0,
        previous_receipt_digest=ledger.receipts[-1].digest,
    )
    ledger.append(Gate6ReceiptKind.FIT_LAUNCH_INTENT, ghost_intent)

    with pytest.raises(ValueError, match="corrupt impossible attempt IDs: ghost_fit_42 not in commitment"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol})


def test_transition_validation_wrong_policy_digest_in_reconstruct_registration(tmp_path: Path) -> None:
    """35. Transition validation: wrong policy digest in reconstruct registration -> ValueError."""
    ledger, pol, _, _, _, _ = _setup_scripted_replay_env(tmp_path)
    wrong_key = "f" * 64

    with pytest.raises(ValueError, match="policy digest mismatch in policies_by_digest"):
        Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={wrong_key: pol})


def test_same_boot_monotonic_continuation_allows_unstarted(tmp_path: Path) -> None:
    """36. Same-boot monotonic continuation: valid replay + matching boot ID + policy registered allows start of unstarted attempt."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path, planned_actions=("fit_01", "fit_02"))
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
        clock=lambda: 110.0,
    )
    allowed, reason = reconstructed.can_continue_commitment(
        comm,
        current_boot_id="boot_test_fixed_1234",
        monotonic_time=110.0,
    )
    assert allowed is True
    assert reason is None
    assert reconstructed.is_attempt_available("fit_02") is True

    intent2 = reconstructed.create_launch_intent(commitment=comm, planned_fit_id="fit_02", monotonic_time=110.0)
    receipt2 = reconstructed.start_attempt(
        commitment=comm,
        planned_fit_id="fit_02",
        worker_identity="worker_02",
        policy=pol,
        monotonic_time=110.0,
        intent=intent2,
    )
    assert receipt2.outcome is AttemptOutcome.STARTED
    assert receipt2.planned_fit_id == "fit_02"


def test_rule2_near_deadline_prevents_continuation(tmp_path: Path) -> None:
    """37. Rule 2 near deadline: usable deadline passed -> can_continue_commitment() is False."""
    pol = _valid_test_policy(batch_wall_seconds=60.0, per_attempt_wall_seconds=10.0, finalization_reserve_seconds=5.0)
    ledger, _, _, _, comm, auth = _setup_scripted_replay_env(
        tmp_path,
        planned_actions=("fit_01", "fit_02"),
        policy=pol,
    )
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    allowed, reason = reconstructed.can_continue_commitment(
        comm,
        current_boot_id="boot_test_fixed_1234",
        monotonic_time=148.0,
    )
    assert allowed is False
    assert reason == "BATCH_USABLE_DEADLINE_INSUFFICIENT: attempt cannot complete before usable deadline"
    assert reconstructed.is_attempt_available("fit_02") is False


def test_boot_id_mismatch_triggers_timing_epoch_quarantine(tmp_path: Path) -> None:
    """38. Boot ID mismatch quarantine: boot ID mismatch sets TIMING_EPOCH_QUARANTINE, blocks start without budget reset."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path, planned_actions=("fit_01", "fit_02"))
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0, runtime_boot_id="boot_machine_A")

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_machine_B",
    )
    assert reconstructed.is_timing_epoch_quarantined(comm) is True
    allowed, reason = reconstructed.can_continue_commitment(comm, current_boot_id="boot_machine_B")
    assert allowed is False
    assert reason == "commitment is in TIMING_EPOCH_QUARANTINE"

    timing = reconstructed.get_batch_timing(comm)
    assert timing is not None
    assert timing.runtime_boot_id == "boot_machine_A"
    assert timing.batch_started_monotonic == 100.0

    with pytest.raises(Gate6AuthorizationError, match="continuation blocked: commitment is in TIMING_EPOCH_QUARANTINE"):
        reconstructed.create_launch_intent(commitment=comm, planned_fit_id="fit_02", monotonic_time=110.0)


def test_missing_runtime_epoch_triggers_timing_quarantine(tmp_path: Path) -> None:
    """39. Missing runtime epoch: batch timing record lacking runtime_boot_id triggers timing quarantine."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("fit_01", "fit_02"))
    pol = _valid_test_policy()
    auth = Gate6ExecutionAuthority(ledger=ledger)
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=pol.digest,
    )
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    timing_v1 = BatchTimingRecord(
        commitment_digest=comm.digest,
        resource_execution_policy_digest=pol.digest,
        batch_started_monotonic=100.0,
        batch_wall_seconds=pol.batch_wall_seconds,
        finalization_reserve_seconds=pol.finalization_reserve_seconds,
        per_attempt_wall_seconds=pol.per_attempt_wall_seconds,
        batch_deadline_monotonic=160.0,
        usable_attempt_deadline_monotonic=155.0,
        runtime_boot_id=None,
        schema_version="vixana.v6.batch-timing-record/1.0",
    )
    ledger.append(Gate6ReceiptKind.BATCH_STARTED, timing_v1)
    auth._batch_timings[comm.digest] = timing_v1

    st = auth.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent,
    )
    auth.finish_attempt(
        started=st,
        outcome=AttemptOutcome.COMPLETED,
        evidence={"status": "done"},
    )

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.is_timing_epoch_quarantined(comm) is True
    allowed, reason = reconstructed.can_continue_commitment(comm)
    assert allowed is False
    assert reason == "commitment is in TIMING_EPOCH_QUARANTINE"


def test_idempotence_multiple_replays_produce_identical_state(tmp_path: Path) -> None:
    """40. Idempotence: replaying multiple times produces identical authority state."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path, planned_actions=("fit_01", "fit_02"))
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    auth_a = Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol}, current_boot_id="boot_test_fixed_1234")
    auth_b = Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol}, current_boot_id="boot_test_fixed_1234")
    auth_c = Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={pol.digest: pol}, current_boot_id="boot_test_fixed_1234")

    for instance in (auth_a, auth_b, auth_c):
        assert instance.get_attempt_replay_state("fit_01") is FitReplayState.FINISHED
        assert instance.get_attempt_replay_state("fit_02") is FitReplayState.UNSTARTED
        assert instance.is_attempt_consumed("fit_01") is True
        assert instance.is_attempt_consumed("fit_02") is False
        assert instance.can_continue_commitment(comm, current_boot_id="boot_test_fixed_1234", monotonic_time=110.0)[0] is True


def test_zero_worker_launches_during_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """41. Zero worker launches: zero child processes created during replay."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path, planned_actions=("fit_01", "fit_02"))
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    def _forbidden_popen(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("Worker process launch during replay is strictly forbidden")

    monkeypatch.setattr(subprocess, "Popen", _forbidden_popen)
    monkeypatch.setattr(subprocess, "run", _forbidden_popen)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.get_attempt_replay_state("fit_01") is FitReplayState.FINISHED


def test_zero_os_signals_during_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """42. Zero OS signals: zero os.kill or signal calls during replay."""
    ledger, pol, _, _, comm, auth = _setup_scripted_replay_env(tmp_path, planned_actions=("fit_01", "fit_02"))
    _run_attempt(auth, comm, "fit_01", policy=pol, start_mono=100.0, finish_mono=105.0)

    def _forbidden_kill(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("os.kill during replay is strictly forbidden")

    monkeypatch.setattr(os, "kill", _forbidden_kill)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.get_attempt_replay_state("fit_01") is FitReplayState.FINISHED


def _setup_consumed_unfinished_for_reconciliation(
    tmp_path: Path,
    planned_actions: tuple[str, ...] = ("fit_01",),
) -> tuple[Gate6ReceiptLedger, ExecutionCommitment, Gate6ExecutionAuthority, LinuxPhysicalWorkerIdentity, FitAttemptReceipt]:
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=planned_actions)
    pol = _valid_test_policy()
    auth = Gate6ExecutionAuthority(ledger=ledger, current_boot_id="boot_test_fixed_1234")
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    phys_ident = LinuxPhysicalWorkerIdentity(
        worker_pid=99991,
        worker_pgid=99991,
        worker_start_token=1234567,
        boot_id="boot_test_fixed_1234",
        launch_nonce=intent.launch_nonce,
    )
    st = auth.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent,
        physical_identity=phys_ident,
    )
    # Simulate restart by reconstructing authority from durable ledger
    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    return ledger, comm, reconstructed, phys_ident, st


def test_finish_reconciled_attempt_rejects_ineligible_unstarted(tmp_path: Path) -> None:
    """1. Ineligible states: UNSTARTED attempt rejected by finish_reconciled_attempt."""
    _, comm, reconstructed, phys_ident, st = _setup_consumed_unfinished_for_reconciliation(
        tmp_path, planned_actions=("fit_01", "fit_02")
    )
    obs = WorkerReconciliationObservation(
        planned_fit_id="fit_02",
        original_attempt_id="attempt_dummy",
        physical_identity_digest=phys_ident.digest,
        classification=WorkerReconciliationClassification.DEFINITELY_ABSENT,
        current_boot_id="boot_test_fixed_1234",
        resolved=True,
        status=WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT,
        reason_code="COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST",
    )
    with pytest.raises(Gate6AuthorizationError, match="only CONSUMED_UNFINISHED attempts are eligible"):
        reconstructed.finish_reconciled_attempt(
            commitment=comm,
            planned_fit_id="fit_02",
            reconciliation_observation=obs,
        )


def test_finish_reconciled_attempt_rejects_ineligible_aborted(tmp_path: Path) -> None:
    """2. Ineligible states: ABORTED_UNCONSUMED attempt rejected by finish_reconciled_attempt."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("fit_01",))
    pol = _valid_test_policy()
    auth = Gate6ExecutionAuthority(ledger=ledger, current_boot_id="boot_test_fixed_1234")
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )
    intent = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    auth.abort_launch_intent(intent=intent, monotonic_time=101.0)
    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    obs = WorkerReconciliationObservation(
        planned_fit_id="fit_01",
        original_attempt_id=intent.attempt_id,
        physical_identity_digest=_digest("fake_phys"),
        classification=WorkerReconciliationClassification.DEFINITELY_ABSENT,
        current_boot_id="boot_test_fixed_1234",
        resolved=True,
        status=WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT,
        reason_code="COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST",
    )
    with pytest.raises(Gate6AuthorizationError, match="only CONSUMED_UNFINISHED attempts are eligible"):
        reconstructed.finish_reconciled_attempt(
            commitment=comm,
            planned_fit_id="fit_01",
            reconciliation_observation=obs,
        )


def test_finish_reconciled_attempt_rejects_ineligible_ambiguous_quarantine(tmp_path: Path) -> None:
    """3. Ineligible states: AMBIGUOUS_LAUNCH_QUARANTINE rejected by finish_reconciled_attempt."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("fit_01", "fit_02"))
    pol = _valid_test_policy()
    auth = Gate6ExecutionAuthority(ledger=ledger, current_boot_id="boot_test_fixed_1234")
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_gate6_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )
    _ = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    st = auth.start_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
    )
    auth.finish_attempt(started=st, outcome=AttemptOutcome.COMPLETED, evidence={"status": "done"})
    intent2 = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_02", monotonic_time=105.0)

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed.get_attempt_replay_state("fit_02") is FitReplayState.AMBIGUOUS_LAUNCH_QUARANTINE

    obs = WorkerReconciliationObservation(
        planned_fit_id="fit_02",
        original_attempt_id=intent2.attempt_id,
        physical_identity_digest=_digest("fake_phys"),
        classification=WorkerReconciliationClassification.DEFINITELY_ABSENT,
        current_boot_id="boot_test_fixed_1234",
        resolved=True,
        status=WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT,
        reason_code="COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST",
    )
    with pytest.raises(Gate6AuthorizationError, match="only CONSUMED_UNFINISHED attempts are eligible"):
        reconstructed.finish_reconciled_attempt(
            commitment=comm,
            planned_fit_id="fit_02",
            reconciliation_observation=obs,
        )


def test_finish_reconciled_attempt_rejects_already_finished(tmp_path: Path) -> None:
    """4. Ineligible states: already FINISHED attempt rejected by finish_reconciled_attempt."""
    _, comm, reconstructed, phys_ident, st = _setup_consumed_unfinished_for_reconciliation(tmp_path)
    obs = WorkerReconciliationObservation(
        planned_fit_id="fit_01",
        original_attempt_id=st.attempt_id,
        physical_identity_digest=phys_ident.digest,
        classification=WorkerReconciliationClassification.EXACT_WORKER_ALIVE,
        current_boot_id="boot_test_fixed_1234",
        resolved=True,
        status=WorkerReconciliationStatus.ORPHAN_CONTAINED_DISAPPEARED,
        signal_sent=True,
        signal_type="SIGKILL",
        disappearance_verified=True,
        reason_code="COORDINATOR_RESTART_ORPHAN_TERMINATED",
    )
    reconstructed.finish_reconciled_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        reconciliation_observation=obs,
    )
    assert reconstructed.get_attempt_replay_state("fit_01") is FitReplayState.FINISHED

    with pytest.raises(Gate6AuthorizationError, match="only CONSUMED_UNFINISHED attempts are eligible"):
        reconstructed.finish_reconciled_attempt(
            commitment=comm,
            planned_fit_id="fit_01",
            reconciliation_observation=obs,
        )


def test_finish_reconciled_attempt_rejects_unresolved_observation(tmp_path: Path) -> None:
    """5. Rejection: unresolved observation cannot terminalize attempt."""
    _, comm, reconstructed, phys_ident, st = _setup_consumed_unfinished_for_reconciliation(tmp_path)
    obs = WorkerReconciliationObservation(
        planned_fit_id="fit_01",
        original_attempt_id=st.attempt_id,
        physical_identity_digest=phys_ident.digest,
        classification=WorkerReconciliationClassification.EXACT_WORKER_ALIVE,
        current_boot_id="boot_test_fixed_1234",
        resolved=False,
        status=WorkerReconciliationStatus.RECONCILIATION_UNRESOLVED,
        signal_sent=True,
        signal_type="SIGKILL",
        disappearance_verified=False,
        reason_code=None,
    )
    with pytest.raises(Gate6AuthorizationError, match="cannot terminalize unresolved reconciliation observation"):
        reconstructed.finish_reconciled_attempt(
            commitment=comm,
            planned_fit_id="fit_01",
            reconciliation_observation=obs,
        )


def test_finish_reconciled_attempt_rejects_ambiguous_classification(tmp_path: Path) -> None:
    """6. Rejection: ambiguous classification cannot terminalize attempt."""
    _, comm, reconstructed, phys_ident, st = _setup_consumed_unfinished_for_reconciliation(tmp_path)
    obs = WorkerReconciliationObservation(
        planned_fit_id="fit_01",
        original_attempt_id=st.attempt_id,
        physical_identity_digest=phys_ident.digest,
        classification=WorkerReconciliationClassification.IDENTITY_AMBIGUOUS,
        current_boot_id="boot_test_fixed_1234",
        resolved=False,
        status=WorkerReconciliationStatus.IDENTITY_AMBIGUOUS,
        signal_sent=False,
        disappearance_verified=False,
        reason_code=None,
    )
    with pytest.raises(Gate6AuthorizationError, match="cannot terminalize unresolved reconciliation observation"):
        reconstructed.finish_reconciled_attempt(
            commitment=comm,
            planned_fit_id="fit_01",
            reconciliation_observation=obs,
        )


def test_finish_reconciled_attempt_rejects_identity_mismatch(tmp_path: Path) -> None:
    """7. Rejection: mismatched original physical identity is rejected."""
    _, comm, reconstructed, phys_ident, st = _setup_consumed_unfinished_for_reconciliation(tmp_path)
    wrong_digest = _digest("wrong_physical_identity")
    obs = WorkerReconciliationObservation(
        planned_fit_id="fit_01",
        original_attempt_id=st.attempt_id,
        physical_identity_digest=wrong_digest,
        classification=WorkerReconciliationClassification.DEFINITELY_ABSENT,
        current_boot_id="boot_test_fixed_1234",
        resolved=True,
        status=WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT,
        reason_code="COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST",
    )
    with pytest.raises(Gate6AuthorizationError, match="reconciliation observation physical_identity_digest mismatch"):
        reconstructed.finish_reconciled_attempt(
            commitment=comm,
            planned_fit_id="fit_01",
            reconciliation_observation=obs,
        )


def test_finish_reconciled_attempt_rejects_invalid_reason_codes(tmp_path: Path) -> None:
    """8. Rejection: invalid reason codes (e.g. FIT_FAILED, SCRIPTED_SUCCESS) rejected."""
    _, comm, reconstructed, phys_ident, st = _setup_consumed_unfinished_for_reconciliation(tmp_path)
    obs = WorkerReconciliationObservation(
        planned_fit_id="fit_01",
        original_attempt_id=st.attempt_id,
        physical_identity_digest=phys_ident.digest,
        classification=WorkerReconciliationClassification.DEFINITELY_ABSENT,
        current_boot_id="boot_test_fixed_1234",
        resolved=True,
        status=WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT,
        reason_code="FIT_FAILED",
    )
    with pytest.raises(Gate6AuthorizationError, match="invalid reconciliation reason_code: FIT_FAILED"):
        reconstructed.finish_reconciled_attempt(
            commitment=comm,
            planned_fit_id="fit_01",
            reconciliation_observation=obs,
        )


def test_finish_reconciled_attempt_terminalizes_with_integrity_failed(tmp_path: Path) -> None:
    """9. Terminal outcome: reconciled attempt ends with INTEGRITY_FAILED and binds observation."""
    ledger, comm, reconstructed, phys_ident, st = _setup_consumed_unfinished_for_reconciliation(tmp_path)
    obs = WorkerReconciliationObservation(
        planned_fit_id="fit_01",
        original_attempt_id=st.attempt_id,
        physical_identity_digest=phys_ident.digest,
        classification=WorkerReconciliationClassification.EXACT_WORKER_ALIVE,
        current_boot_id="boot_test_fixed_1234",
        resolved=True,
        status=WorkerReconciliationStatus.ORPHAN_CONTAINED_DISAPPEARED,
        observed_pid=phys_ident.worker_pid,
        observed_start_token=phys_ident.worker_start_token,
        observed_pgid=phys_ident.worker_pgid,
        signal_sent=True,
        signal_type="SIGKILL",
        disappearance_verified=True,
        reason_code="COORDINATOR_RESTART_ORPHAN_TERMINATED",
    )
    receipt = reconstructed.finish_reconciled_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        reconciliation_observation=obs,
    )
    assert receipt.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert receipt.previous_receipt_digest == st.digest
    assert receipt.physical_identity == phys_ident
    assert reconstructed.get_reconciliation_observation("fit_01") == obs
    assert reconstructed.get_attempt_replay_state("fit_01") is FitReplayState.FINISHED
    assert reconstructed.is_attempt_consumed("fit_01") is True
    assert reconstructed.is_attempt_consumed_unfinished("fit_01") is False

    # Second replay from durable ledger projects FINISHED
    reconstructed2 = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={comm.resource_execution_policy_digest: _valid_test_policy()},
        current_boot_id="boot_test_fixed_1234",
    )
    assert reconstructed2.get_attempt_replay_state("fit_01") is FitReplayState.FINISHED


def test_finish_reconciled_attempt_batch_stop_completed_planned_work(tmp_path: Path) -> None:
    """10. Batch mechanics: attempt INTEGRITY_FAILED does NOT automatically become batch INTEGRITY_FAILURE."""
    _, comm, reconstructed, phys_ident, st = _setup_consumed_unfinished_for_reconciliation(
        tmp_path, planned_actions=("fit_01",)
    )
    obs = WorkerReconciliationObservation(
        planned_fit_id="fit_01",
        original_attempt_id=st.attempt_id,
        physical_identity_digest=phys_ident.digest,
        classification=WorkerReconciliationClassification.DEFINITELY_ABSENT,
        current_boot_id="boot_test_fixed_1234",
        resolved=True,
        status=WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT,
        reason_code="COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST",
    )
    reconstructed.finish_reconciled_attempt(
        commitment=comm,
        planned_fit_id="fit_01",
        reconciliation_observation=obs,
    )
    stop = reconstructed.close_batch(commitment=comm, monotonic_time=110.0)
    assert stop.stop_reason is StopReason.COMPLETED_PLANNED_WORK
    assert "fit_01" in stop.started_planned_attempt_ids
    assert "fit_01" in stop.terminalized_planned_attempt_ids



