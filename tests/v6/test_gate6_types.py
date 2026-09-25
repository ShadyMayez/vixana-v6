from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate6_types import (
    GATE6_SCHEMA_VERSION,
    ClaimScope,
    ContaminationState,
    DatasetRole,
    ExperimentLifecycleState,
    ExperimentResultStatus,
    ExperimentSpecification,
    ExperimentalTier,
    Gate6EngineeringState,
    Gate6OverallState,
    Gate6ProgramSpecification,
    ProgramQuestionRequirement,
    ProposalStatus,
    ProposedWorkload,
    ProtectedAccess,
    StopReason,
    TypedObjectiveOutcome,
    WorkloadValidity,
    require_digest,
    require_identity,
    require_unique,
)


def _digest(label: str) -> str:
    return canonical_digest({"label": label})


def _valid_spec(
    *,
    tier: ExperimentalTier = ExperimentalTier.ADAPTER_RUNTIME_SMOKE,
    hypothesis: str = "Verify runtime adapter boundary without fitting",
    dataset_role: DatasetRole = DatasetRole.DEVELOPMENT,
    scientific_evidence: bool = False,
    task_manifest_ids: tuple[str, ...] = ("task_manifest_1",),
    split_manifest_ids: tuple[str, ...] = ("split_manifest_1",),
    supersedes_digest: str | None = None,
    comparability_group: str = "comp_group_a",
) -> ExperimentSpecification:
    return ExperimentSpecification(
        experiment_id="exp_smoke_001",
        specification_version="1.0.0",
        tier=tier,
        hypothesis=hypothesis,
        dataset_role=dataset_role,
        task_manifest_ids=task_manifest_ids,
        split_manifest_ids=split_manifest_ids,
        architecture_identities=("v6_cpu_pipeline",),
        policy_identities=(("policy_a", "identity_a"),),
        statistical_plan_digest=_digest("stat_plan_001"),
        resource_policy_digest=_digest("resource_policy_001"),
        permitted_claims=("OPERATIONAL_SMOKE_PASS",),
        forbidden_downstream_uses=("PRODUCTION_PROMOTION",),
        comparability_group=comparability_group,
        scientific_evidence=scientific_evidence,
        supersedes_specification_digest=supersedes_digest,
    )


def _valid_proposal(
    *,
    workload_id: str = "workload_tier_a_smoke",
    planned_fit_ids: tuple[str, ...] = ("fit_lr", "fit_hgb"),
    cpu_threads: int = 2,
    process_tree_memory_threshold_mib: int = 4096,
    per_fit_wall_seconds: int = 60,
    batch_wall_seconds: int = 300,
) -> ProposedWorkload:
    return ProposedWorkload(
        workload_id=workload_id,
        experiment_specification_digest=_digest("spec_001"),
        proposal_status=ProposalStatus.PROPOSED_UNAUTHORIZED,
        planned_fit_ids=planned_fit_ids,
        retry_slots=1,
        cpu_threads=cpu_threads,
        process_tree_memory_threshold_mib=process_tree_memory_threshold_mib,
        per_fit_wall_seconds=per_fit_wall_seconds,
        batch_wall_seconds=batch_wall_seconds,
        network_allowed=False,
        protected_access=ProtectedAccess.NONE,
        scientific_evidence=False,
        deployable=False,
    )


# A. Experimental Tiers
def test_experimental_tiers_are_distinct_data_identities() -> None:
    expected = {
        "TIER_A": ExperimentalTier.ADAPTER_RUNTIME_SMOKE,
        "TIER_B": ExperimentalTier.DETERMINISTIC_DEVELOPMENT,
        "TIER_C": ExperimentalTier.FEATURE_SEARCH_ABLATION,
        "TIER_D": ExperimentalTier.HISTORICAL_REGRESSION,
        "TIER_E": ExperimentalTier.LOCKED_PROSPECTIVE,
    }
    assert {tier.value: tier for tier in ExperimentalTier} == expected
    for tier in ExperimentalTier:
        assert isinstance(tier.value, str)
        assert not hasattr(tier, "execute")
        assert not hasattr(tier, "grant_authority")


# B. Dataset Roles
def test_dataset_roles_are_exact_primary_roles() -> None:
    expected = {
        "PORTFOLIO_MINING",
        "DEVELOPMENT",
        "HISTORICAL_REGRESSION",
        "LOCKED_EVALUATION",
    }
    assert {role.value for role in DatasetRole} == expected


# C. Claim Scopes
def test_claim_scopes_are_distinct_typed_values() -> None:
    expected = {
        "ENGINEERING_ONLY",
        "OPERATIONAL_RUNTIME",
        "DEVELOPMENT_ONLY",
        "HISTORICAL_REGRESSION",
        "PROTECTED_SCIENTIFIC",
        "ROLLOUT_REVIEW",
    }
    assert {scope.value for scope in ClaimScope} == expected
    assert ClaimScope.ENGINEERING_ONLY != ClaimScope.PROTECTED_SCIENTIFIC
    assert ClaimScope.OPERATIONAL_RUNTIME != ClaimScope.ROLLOUT_REVIEW


# D. Gate 6 Engineering and Overall States
def test_engineering_states_and_overall_states_are_distinct() -> None:
    expected_engineering = {
        "NOT_STARTED",
        "ARCHITECTURE_FROZEN",
        "HARNESS_IMPLEMENTED_UNVERIFIED",
        "HARNESS_VERIFIED_SCRIPTED",
    }
    assert {state.value for state in Gate6EngineeringState} == expected_engineering
    expected_overall = {"IN_PROGRESS", "VERIFIED"}
    assert {state.value for state in Gate6OverallState} == expected_overall
    assert Gate6EngineeringState.HARNESS_VERIFIED_SCRIPTED.value not in expected_overall


# E. Experiment Lifecycle and Terminal States
def test_experiment_lifecycle_and_terminal_states() -> None:
    expected_lifecycle = {
        "DRAFT",
        "PREREGISTERED",
        "AUTHORIZED",
        "COMMITTED",
        "RUNNING",
        "COMPLETED",
        "FAILED",
        "CANCELLED",
        "REQUEST_REFUSED",
    }
    assert {state.value for state in ExperimentLifecycleState} == expected_lifecycle

    expected_stops = {
        "COMPLETED_PLANNED_WORK",
        "COMPLETED_EARLY",
        "BUDGET_EXHAUSTED",
        "CANCELLED",
        "EXECUTION_FAILURE",
        "INTEGRITY_FAILURE",
    }
    assert {reason.value for reason in StopReason} == expected_stops
    assert ExperimentLifecycleState.REQUEST_REFUSED != ExperimentLifecycleState.COMPLETED


# F. Workload Validity vs Objective Outcome vs Claim Scope Independence
def test_validity_objective_outcome_and_claim_scope_independence() -> None:
    outcome = TypedObjectiveOutcome(
        experiment_class="tier_a_adapter_smoke",
        outcome_code="SMOKE_SUCCESS",
        evidence_digests=(_digest("evidence_1"),),
    )
    status = ExperimentResultStatus(
        lifecycle_state=ExperimentLifecycleState.COMPLETED,
        validity=WorkloadValidity.VALID,
        stop_reason=StopReason.COMPLETED_PLANNED_WORK,
        objective_outcome=outcome,
        claim_scope=ClaimScope.ENGINEERING_ONLY,
        scientific_evidence=False,
    )
    assert status.validity is WorkloadValidity.VALID
    assert status.claim_scope is ClaimScope.ENGINEERING_ONLY
    assert not status.scientific_evidence
    assert status.objective_outcome.outcome_code == "SMOKE_SUCCESS"

    running = ExperimentResultStatus(
        lifecycle_state=ExperimentLifecycleState.RUNNING,
        validity=None,
        stop_reason=None,
        objective_outcome=None,
        claim_scope=ClaimScope.OPERATIONAL_RUNTIME,
        scientific_evidence=False,
    )
    assert running.lifecycle_state is ExperimentLifecycleState.RUNNING
    assert running.validity is None


def test_experiment_result_status_terminal_negative_invariants() -> None:
    outcome = TypedObjectiveOutcome("smoke", "PASS", (_digest("ev"),))

    # Terminal without validity must fail
    with pytest.raises(ValueError, match="terminal experiment status requires validity"):
        ExperimentResultStatus(
            lifecycle_state=ExperimentLifecycleState.COMPLETED,
            validity=None,
            stop_reason=StopReason.COMPLETED_PLANNED_WORK,
            objective_outcome=outcome,
            claim_scope=ClaimScope.ENGINEERING_ONLY,
            scientific_evidence=False,
        )

    # Terminal without stop reason must fail
    with pytest.raises(ValueError, match="terminal experiment status requires validity"):
        ExperimentResultStatus(
            lifecycle_state=ExperimentLifecycleState.FAILED,
            validity=WorkloadValidity.INVALID,
            stop_reason=None,
            objective_outcome=None,
            claim_scope=ClaimScope.ENGINEERING_ONLY,
            scientific_evidence=False,
        )

    # Non-terminal carrying terminal fields must fail
    with pytest.raises(ValueError, match="non-terminal status cannot carry terminal result fields"):
        ExperimentResultStatus(
            lifecycle_state=ExperimentLifecycleState.RUNNING,
            validity=WorkloadValidity.VALID,
            stop_reason=None,
            objective_outcome=None,
            claim_scope=ClaimScope.ENGINEERING_ONLY,
            scientific_evidence=False,
        )


# G. Scientific Evidence vs Engineering Scopes
def test_scientific_evidence_cannot_be_claimed_by_engineering_or_runtime_scopes() -> None:
    outcome = TypedObjectiveOutcome("smoke", "PASS", (_digest("ev"),))
    with pytest.raises(ValueError, match="engineering/runtime results cannot claim scientific evidence"):
        ExperimentResultStatus(
            lifecycle_state=ExperimentLifecycleState.COMPLETED,
            validity=WorkloadValidity.VALID,
            stop_reason=StopReason.COMPLETED_PLANNED_WORK,
            objective_outcome=outcome,
            claim_scope=ClaimScope.ENGINEERING_ONLY,
            scientific_evidence=True,
        )

    with pytest.raises(ValueError, match="engineering/runtime results cannot claim scientific evidence"):
        ExperimentResultStatus(
            lifecycle_state=ExperimentLifecycleState.COMPLETED,
            validity=WorkloadValidity.VALID,
            stop_reason=StopReason.COMPLETED_PLANNED_WORK,
            objective_outcome=outcome,
            claim_scope=ClaimScope.OPERATIONAL_RUNTIME,
            scientific_evidence=True,
        )


def test_tier_a_smoke_cannot_claim_scientific_evidence_or_non_development_dataset() -> None:
    with pytest.raises(ValueError, match="Tier A smoke cannot be scientific evidence"):
        _valid_spec(
            tier=ExperimentalTier.ADAPTER_RUNTIME_SMOKE,
            dataset_role=DatasetRole.DEVELOPMENT,
            scientific_evidence=True,
        )

    with pytest.raises(ValueError, match="Tier A smoke requires a development-role dataset"):
        _valid_spec(
            tier=ExperimentalTier.ADAPTER_RUNTIME_SMOKE,
            dataset_role=DatasetRole.PORTFOLIO_MINING,
            scientific_evidence=False,
        )


def test_tier_e_and_locked_evaluation_role_binding_negatives() -> None:
    # Non-Tier E specifying LOCKED_EVALUATION must fail
    with pytest.raises(ValueError, match="only Tier E may name LOCKED_EVALUATION tasks"):
        _valid_spec(
            tier=ExperimentalTier.DETERMINISTIC_DEVELOPMENT,
            dataset_role=DatasetRole.LOCKED_EVALUATION,
            scientific_evidence=False,
        )

    # Tier E specifying non-LOCKED_EVALUATION must fail
    with pytest.raises(ValueError, match="Tier E requires LOCKED_EVALUATION role"):
        _valid_spec(
            tier=ExperimentalTier.LOCKED_PROSPECTIVE,
            dataset_role=DatasetRole.DEVELOPMENT,
            scientific_evidence=True,
        )

    # Positive Tier E construction
    spec_e = _valid_spec(
        tier=ExperimentalTier.LOCKED_PROSPECTIVE,
        dataset_role=DatasetRole.LOCKED_EVALUATION,
        scientific_evidence=True,
    )
    assert spec_e.tier is ExperimentalTier.LOCKED_PROSPECTIVE
    assert spec_e.dataset_role is DatasetRole.LOCKED_EVALUATION
    assert spec_e.scientific_evidence is True


def test_task_and_split_manifest_id_alignment_negatives() -> None:
    with pytest.raises(ValueError, match="each task requires one exact split manifest"):
        _valid_spec(
            task_manifest_ids=("task_1", "task_2"),
            split_manifest_ids=("split_1",),
        )

    with pytest.raises(ValueError, match="task_manifest_ids cannot be empty"):
        _valid_spec(
            task_manifest_ids=(),
            split_manifest_ids=(),
        )

    with pytest.raises(ValueError, match="task_manifest_ids must be unique"):
        _valid_spec(
            task_manifest_ids=("task_1", "task_1"),
            split_manifest_ids=("split_1", "split_2"),
        )


# H. ProposedWorkload Invariants
def test_proposed_workload_is_non_executable_and_strictly_unauthorized() -> None:
    proposal = _valid_proposal()
    assert proposal.executable is False
    assert proposal.proposal_status is ProposalStatus.PROPOSED_UNAUTHORIZED
    assert proposal.network_allowed is False
    assert proposal.protected_access is ProtectedAccess.NONE
    assert proposal.scientific_evidence is False
    assert proposal.deployable is False


def test_proposed_workload_negative_constraints() -> None:
    with pytest.raises(ValueError, match="initial Tier A proposal forbids network and protected access"):
        ProposedWorkload(
            workload_id="workload_bad",
            experiment_specification_digest=_digest("spec"),
            proposal_status=ProposalStatus.PROPOSED_UNAUTHORIZED,
            planned_fit_ids=("fit_1",),
            retry_slots=0,
            cpu_threads=1,
            process_tree_memory_threshold_mib=1024,
            per_fit_wall_seconds=30,
            batch_wall_seconds=60,
            network_allowed=True,
            protected_access=ProtectedAccess.NONE,
            scientific_evidence=False,
            deployable=False,
        )

    with pytest.raises(ValueError, match="initial Tier A proposal forbids network and protected access"):
        ProposedWorkload(
            workload_id="workload_bad",
            experiment_specification_digest=_digest("spec"),
            proposal_status=ProposalStatus.PROPOSED_UNAUTHORIZED,
            planned_fit_ids=("fit_1",),
            retry_slots=0,
            cpu_threads=1,
            process_tree_memory_threshold_mib=1024,
            per_fit_wall_seconds=30,
            batch_wall_seconds=60,
            network_allowed=False,
            protected_access=ProtectedAccess.PROMOTION,
            scientific_evidence=False,
            deployable=False,
        )

    with pytest.raises(ValueError, match="Tier A proposal is non-scientific and non-deployable"):
        ProposedWorkload(
            workload_id="workload_bad",
            experiment_specification_digest=_digest("spec"),
            proposal_status=ProposalStatus.PROPOSED_UNAUTHORIZED,
            planned_fit_ids=("fit_1",),
            retry_slots=0,
            cpu_threads=1,
            process_tree_memory_threshold_mib=1024,
            per_fit_wall_seconds=30,
            batch_wall_seconds=60,
            network_allowed=False,
            protected_access=ProtectedAccess.NONE,
            scientific_evidence=True,
            deployable=False,
        )


def test_proposed_workload_resource_negatives() -> None:
    with pytest.raises(ValueError, match="proposed workload resources must be positive"):
        _valid_proposal(cpu_threads=0)

    with pytest.raises(ValueError, match="proposed workload resources must be positive"):
        _valid_proposal(per_fit_wall_seconds=-1)

    with pytest.raises(ValueError, match="batch wall time cannot be smaller than one fit limit"):
        _valid_proposal(per_fit_wall_seconds=100, batch_wall_seconds=50)


# I. Contract Immutability
def test_contract_immutability_enforced_by_frozen_dataclasses() -> None:
    spec = _valid_spec()
    with pytest.raises(FrozenInstanceError):
        spec.hypothesis = "Mutated"  # type: ignore[misc]

    proposal = _valid_proposal()
    with pytest.raises(FrozenInstanceError):
        proposal.cpu_threads = 8  # type: ignore[misc]

    outcome = TypedObjectiveOutcome("tier_a", "PASS", (_digest("ev"),))
    with pytest.raises(FrozenInstanceError):
        outcome.outcome_code = "FAIL"  # type: ignore[misc]

    status = ExperimentResultStatus(
        lifecycle_state=ExperimentLifecycleState.RUNNING,
        validity=None,
        stop_reason=None,
        objective_outcome=None,
        claim_scope=ClaimScope.ENGINEERING_ONLY,
        scientific_evidence=False,
    )
    with pytest.raises(FrozenInstanceError):
        status.lifecycle_state = ExperimentLifecycleState.COMPLETED  # type: ignore[misc]

    program = Gate6ProgramSpecification(
        program_id="gate6_prog",
        program_version="1.0.0",
        required_tiers=(ExperimentalTier.ADAPTER_RUNTIME_SMOKE,),
        required_experiment_digests=(_digest("exp_1"),),
        live_ollama_requirement=ProgramQuestionRequirement.EXPLICITLY_OUT_OF_SCOPE,
        rollout_transition=("v5_default", "v6_opt_in"),
        closure_review_version="v1",
        permitted_final_claims=("FINAL_CLAIM",),
    )
    with pytest.raises(FrozenInstanceError):
        program.program_id = "mutated"  # type: ignore[misc]


# J. Canonical Digests and Identity
def test_canonical_digests_deterministic_and_sensitive_to_changes() -> None:
    spec1 = _valid_spec(hypothesis="Hypothesis A")
    spec2 = _valid_spec(hypothesis="Hypothesis A")
    spec3 = _valid_spec(hypothesis="Hypothesis B")

    assert spec1.digest == spec2.digest
    assert spec1.digest != spec3.digest
    assert len(spec1.digest) == 64

    prop1 = _valid_proposal(workload_id="wl_1")
    prop2 = _valid_proposal(workload_id="wl_1")
    prop3 = _valid_proposal(workload_id="wl_2")

    assert prop1.digest == prop2.digest
    assert prop1.digest != prop3.digest


# K. Supersession, Comparability, and Program Invariants
def test_supersession_and_comparability_positive() -> None:
    prior_digest = _digest("prior_spec")
    spec = _valid_spec(
        supersedes_digest=prior_digest,
        comparability_group="comp_group_v2",
    )
    assert spec.supersedes_specification_digest == prior_digest
    assert spec.comparability_group == "comp_group_v2"
    assert spec.schema_version == GATE6_SCHEMA_VERSION

    program = Gate6ProgramSpecification(
        program_id="prog_v2",
        program_version="2.0.0",
        required_tiers=(ExperimentalTier.ADAPTER_RUNTIME_SMOKE, ExperimentalTier.DETERMINISTIC_DEVELOPMENT),
        required_experiment_digests=(_digest("e1"), _digest("e2")),
        live_ollama_requirement=ProgramQuestionRequirement.REQUIRED_SEPARATE_AUTHORIZATION,
        rollout_transition=("v5_default", "v6_opt_in"),
        closure_review_version="closure_2.0",
        permitted_final_claims=("CLAIM_1", "CLAIM_2"),
        supersedes_program_digest=_digest("prog_v1"),
        supersession_reason="Upgraded tier requirements",
    )
    assert program.supersedes_program_digest == _digest("prog_v1")
    assert program.supersession_reason == "Upgraded tier requirements"


def test_program_supersession_negative_invariants() -> None:
    with pytest.raises(ValueError, match="initial program cannot carry a supersession reason"):
        Gate6ProgramSpecification(
            program_id="prog_v1",
            program_version="1.0.0",
            required_tiers=(ExperimentalTier.ADAPTER_RUNTIME_SMOKE,),
            required_experiment_digests=(_digest("e1"),),
            live_ollama_requirement=ProgramQuestionRequirement.EXPLICITLY_OUT_OF_SCOPE,
            rollout_transition=("v5_default", "v6_opt_in"),
            closure_review_version="closure_1.0",
            permitted_final_claims=("CLAIM_1",),
            supersedes_program_digest=None,
            supersession_reason="Cannot have reason without prior digest",
        )

    with pytest.raises(ValueError, match="supersession_reason is required"):
        Gate6ProgramSpecification(
            program_id="prog_v2",
            program_version="2.0.0",
            required_tiers=(ExperimentalTier.ADAPTER_RUNTIME_SMOKE,),
            required_experiment_digests=(_digest("e1"),),
            live_ollama_requirement=ProgramQuestionRequirement.EXPLICITLY_OUT_OF_SCOPE,
            rollout_transition=("v5_default", "v6_opt_in"),
            closure_review_version="closure_2.0",
            permitted_final_claims=("CLAIM_1",),
            supersedes_program_digest=_digest("prog_v1"),
            supersession_reason="",
        )


# Helper Validators Negative Invariants
def test_helper_validators_negative_invariants() -> None:
    # require_digest
    require_digest("a" * 64, "test_digest")
    with pytest.raises(ValueError, match="must be a lowercase SHA-256 digest"):
        require_digest("A" * 64, "test_digest")
    with pytest.raises(ValueError, match="must be a lowercase SHA-256 digest"):
        require_digest("short", "test_digest")
    with pytest.raises(ValueError, match="must be a lowercase SHA-256 digest"):
        require_digest("z" * 64, "test_digest")

    # require_identity
    require_identity("valid_id", "test_id")
    with pytest.raises(ValueError, match="test_id is required"):
        require_identity("", "test_id")
    with pytest.raises(ValueError, match="test_id is required"):
        require_identity("   ", "test_id")

    # require_unique
    require_unique(("a", "b", "c"), "test_unique")
    with pytest.raises(ValueError, match="test_unique must be unique"):
        require_unique(("a", "b", "a"), "test_unique")
