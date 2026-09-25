"""Synthetic real-commitment registration tests; no learner is launched."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from backend.automl.v6.authorization import ExecutionAuthorization, ExecutionGuard, WorkloadKind
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate6_authority import (
    ExecutionCommitment,
    Gate6AuthorizationError,
    Gate6ExecutionAuthority,
    PlannedFit,
    WorkloadAuthorization,
)
from backend.automl.v6.gate6_resources import ResourceExecutionPolicy
from backend.automl.v6.gate6_types import (
    DatasetRole,
    ExperimentSpecification,
    ExperimentalTier,
    ProtectedAccess,
)


def _synthetic_contract() -> tuple[ExperimentSpecification, WorkloadAuthorization, ExecutionCommitment, ExecutionAuthorization, ResourceExecutionPolicy]:
    policy = ResourceExecutionPolicy.default_policy()
    task_digest = canonical_digest({"synthetic_task": 1})
    split_digest = canonical_digest({"synthetic_split": 1})
    spec = ExperimentSpecification(
        experiment_id="synthetic_pre1", specification_version="1.0.0",
        tier=ExperimentalTier.ADAPTER_RUNTIME_SMOKE,
        hypothesis="Synthetic authority boundary", dataset_role=DatasetRole.DEVELOPMENT,
        task_manifest_ids=("openml_task_1",), split_manifest_ids=("split_1",),
        architecture_identities=("v6_synthetic",), policy_identities=(("runner", "synthetic"),),
        statistical_plan_digest=canonical_digest({"synthetic": "stat"}),
        resource_policy_digest=policy.digest,
        permitted_claims=("OPERATIONAL_TEST",),
        forbidden_downstream_uses=("CONFIRMATORY_INFERENCE",),
        comparability_group="synthetic", scientific_evidence=False,
    )
    fits = tuple(
        PlannedFit(
            planned_fit_id=f"synthetic_fit_{i}", learner_id="logistic_regression",
            adapter_contract_digest=canonical_digest({"adapter": 1}),
            task_manifest_digest=task_digest, split_manifest_digest=split_digest,
            estimator_configuration_digest=canonical_digest({"config": 1}), seed=i,
        )
        for i in range(2)
    )
    auth = WorkloadAuthorization(
        workload_authorization_id="synthetic_auth", experiment_specification_digest=spec.digest,
        planned_fits=fits, resource_execution_policy_digest=policy.digest,
        protected_access=ProtectedAccess.NONE, network_allowed=False,
        live_ollama_capability_digest=None, purpose="synthetic PRE1 test",
        issuer="test", user_authorized=True, evidence_ref="synthetic-only",
    )
    base = ExecutionAuthorization(
        authorization_id="auth_v6_synthetic_pre1", declared_run_id="synthetic_run",
        issuer="test", scope_digest=spec.digest,
        allowed_workloads=(WorkloadKind.REAL_FIT,), user_authorized=True,
        evidence_ref="synthetic-only",
    )
    decision = ExecutionGuard().require(WorkloadKind.REAL_FIT, base, run_id="synthetic_run", scope_digest=spec.digest)
    commitment = ExecutionCommitment(
        commitment_id="synthetic_commitment", experiment_specification_digest=spec.digest,
        authorization_digest=auth.digest, planned_attempt_ids=tuple(f.planned_fit_id for f in fits),
        resource_execution_policy_digest=policy.digest, protected_access=ProtectedAccess.NONE,
        base_authorization_decision_id=decision.decision_id, scripted=False,
    )
    return spec, auth, commitment, base, policy


def test_public_real_commitment_registration_is_durable_and_exact(tmp_path: Path) -> None:
    spec, auth, commitment, base, policy = _synthetic_contract()
    authority = Gate6ExecutionAuthority(receipt_directory=tmp_path / "ledger")
    result = authority.register_execution_commitment(
        specification=spec, authorization=auth, commitment=commitment,
        base_authorization=base, policy=policy, run_id="synthetic_run",
        task_id=1, task_manifest_digest=auth.planned_fits[0].task_manifest_digest,
    )
    assert result.digest == commitment.digest
    assert authority.can_continue_commitment(commitment)[0]
    assert len(tuple((tmp_path / "ledger").glob("*.json"))) == 2


@pytest.mark.parametrize("attempt_ids", [
    ("synthetic_fit_0", "wrong_fit"),
    ("synthetic_fit_0",),
    ("synthetic_fit_0", "synthetic_fit_1", "extra"),
    ("synthetic_fit_1", "synthetic_fit_0"),
])
def test_real_commitment_rejects_wrong_coordinates(attempt_ids: tuple[str, ...]) -> None:
    spec, auth, commitment, base, policy = _synthetic_contract()
    changed = replace(commitment, planned_attempt_ids=attempt_ids)
    authority = Gate6ExecutionAuthority()
    with pytest.raises(Gate6AuthorizationError, match="planned attempt"):
        authority.register_execution_commitment(
            specification=spec, authorization=auth, commitment=changed,
            base_authorization=base, policy=policy, run_id="synthetic_run",
            task_id=1, task_manifest_digest=auth.planned_fits[0].task_manifest_digest,
        )


def test_real_commitment_rejects_wrong_task_and_forged_object() -> None:
    spec, auth, commitment, base, policy = _synthetic_contract()
    authority = Gate6ExecutionAuthority()
    with pytest.raises(Gate6AuthorizationError, match="task"):
        authority.register_execution_commitment(
            specification=spec, authorization=auth, commitment=commitment,
            base_authorization=base, policy=policy, run_id="synthetic_run",
            task_id=2, task_manifest_digest=auth.planned_fits[0].task_manifest_digest,
        )
    assert authority.can_continue_commitment(commitment) == (False, f"unknown commitment digest: {commitment.digest}")
