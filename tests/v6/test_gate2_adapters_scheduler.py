from __future__ import annotations

import pytest

from backend.automl.v6.learner_adapters import (
    AdapterPreparationStatus,
    CpuLearnerRegistry,
    ResourceRequest,
)
from backend.automl.v6.contracts import TaskType
from backend.automl.v6.policies import ResourcePolicy
from backend.automl.v6.scheduler import (
    BoundedScheduler,
    CandidateExecutionStatus,
    CandidateSpec,
    SchedulerMode,
)
from tests.v6.gate2_fixtures import digest


def candidate(
    name: str,
    *,
    work: int = 2,
    stage: int = 0,
    parent: str | None = None,
    incumbent: bool = False,
    available: bool = True,
) -> CandidateSpec:
    return CandidateSpec(
        candidate_id=name,
        learner_id=name.split("_")[0],
        recipe_digest=digest(f"{name}-recipe"),
        fidelity_id=f"stage-{stage}",
        stage=stage,
        request=ResourceRequest(1, 128, work),
        incumbent=incumbent,
        available=available,
        parent_candidate_id=parent,
    )


def test_registry_contains_exact_gate2_learner_set_and_cpu_plans() -> None:
    registry = CpuLearnerRegistry(
        availability_overrides={name: True for name in CpuLearnerRegistry().learner_ids}
    )

    assert registry.learner_ids == (
        "catboost",
        "lightgbm",
        "xgboost",
        "extra_trees",
        "random_forest",
        "hist_gradient_boosting",
        "logistic_regression",
        "ridge",
    )
    for learner_id in registry.learner_ids:
        prepared = registry.prepare(learner_id, TaskType.BINARY)
        assert prepared.status is AdapterPreparationStatus.READY
        assert prepared.actual_learner_id == learner_id
        assert "gpu" not in str(prepared.cpu_parameters).lower()
        assert "cuda" not in str(prepared.cpu_parameters).lower()


def test_unavailable_backend_is_observable_and_never_substituted() -> None:
    registry = CpuLearnerRegistry(availability_overrides={"catboost": False})
    prepared = registry.prepare("catboost", TaskType.BINARY)

    assert prepared.status is AdapterPreparationStatus.SKIPPED_UNAVAILABLE
    assert prepared.actual_learner_id is None
    assert prepared.backend_identity is None
    assert prepared.reason_code == "OPTIONAL_BACKEND_UNAVAILABLE"


def test_task_incompatibility_is_a_skip_not_a_different_estimator() -> None:
    registry = CpuLearnerRegistry(availability_overrides={"logistic_regression": True})
    prepared = registry.prepare("logistic_regression", TaskType.REGRESSION)

    assert prepared.status is AdapterPreparationStatus.SKIPPED_INCOMPATIBLE_TASK
    assert prepared.actual_learner_id is None


def test_fixed_work_scheduler_runs_incumbent_first_and_protects_reserve() -> None:
    policy = ResourcePolicy(deadline_seconds=10, finalization_reserve_fraction=0.2)
    scheduler = BoundedScheduler(
        policy=policy,
        candidates=(
            candidate("challenger_0", work=6),
            candidate("incumbent_0", work=3, incumbent=True),
        ),
        mode=SchedulerMode.FIXED_WORK,
        fixed_work_budget=10,
    )

    first = scheduler.next_candidate()
    assert first is not None and first.candidate_id == "incumbent_0"
    scheduler.complete(first.candidate_id, consumed_work_units=3)
    assert scheduler.next_candidate() is None
    states = {state.spec.candidate_id: state.status for state in scheduler.states}
    assert states["challenger_0"] is CandidateExecutionStatus.EXHAUSTED
    assert scheduler.finalization_reserve == 2


def test_successive_stage_waits_for_compatible_parent_completion() -> None:
    first = candidate("tree_0", stage=0)
    second = candidate("tree_1", stage=1, parent="tree_0")
    scheduler = BoundedScheduler(
        policy=ResourcePolicy(deadline_seconds=20),
        candidates=(second, first),
        fixed_work_budget=20,
    )

    selected = scheduler.next_candidate()
    assert selected is not None and selected.candidate_id == "tree_0"
    scheduler.complete("tree_0", consumed_work_units=2)
    assert scheduler.next_candidate() == second


def test_failed_predecessor_cancels_later_fidelity_without_running_it() -> None:
    first = candidate("tree_0", stage=0)
    second = candidate("tree_1", stage=1, parent="tree_0")
    scheduler = BoundedScheduler(
        policy=ResourcePolicy(deadline_seconds=20),
        candidates=(first, second),
        fixed_work_budget=20,
    )
    assert scheduler.next_candidate() == first
    scheduler.fail("tree_0", consumed_work_units=1, reason_code="SCRIPTED_FAILURE")

    assert scheduler.next_candidate() is None
    state = {item.spec.candidate_id: item for item in scheduler.states}["tree_1"]
    assert state.status is CandidateExecutionStatus.CANCELLED
    assert state.reason_code == "PREDECESSOR_NOT_COMPLETED"


def test_scheduler_rejects_candidate_above_declared_worker_resources() -> None:
    oversized = CandidateSpec(
        candidate_id="large",
        learner_id="tree",
        recipe_digest=digest("large-recipe"),
        fidelity_id="stage-0",
        stage=0,
        request=ResourceRequest(99, 128, 1),
    )
    with pytest.raises(ValueError, match="CPU request exceeds"):
        BoundedScheduler(
            policy=ResourcePolicy(cpu_threads_per_worker=2),
            candidates=(oversized,),
        )
