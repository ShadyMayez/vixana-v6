import pytest

from backend.orchestration.run_state import (
    DerivedRunStageError,
    LegacyTerminalStageError,
    LiveRunState,
    RunStage,
    UnknownRunStageError,
    validate_run_stage,
)


CANONICAL_PRODUCTION_STAGES = {
    "blocked",
    "blocked_before_training",
    "brain_v2_planning",
    "cancelled",
    "completed",
    "deep_tournament",
    "evaluate",
    "failed",
    "fast_tournament",
    "features",
    "finalist_training",
    "finalizing",
    "hpo",
    "hypothesis_generation",
    "memory_recall",
    "paused_for_review",
    "physics_math",
    "profile",
    "queued",
    "reflection",
    "report",
    "search",
    "sherlock",
    "skill_injection",
    "stage_1_data_reasoning",
    "stage_2_modeling",
    "stage_3_advanced_lab",
    "supervisor",
    "supervisor_finalist",
    "target_guard",
    "timeseries",
}

STAGE_ALIASES = {
    "stage 1 data reasoning": "stage_1_data_reasoning",
    "stage 2 model council": "stage_2_modeling",
    "stage 3 advanced lab": "stage_3_advanced_lab",
}


def test_u1_every_currently_used_production_stage_is_accepted() -> None:
    assert {stage.value for stage in RunStage} == CANONICAL_PRODUCTION_STAGES
    for stage in CANONICAL_PRODUCTION_STAGES:
        assert validate_run_stage(stage) == stage
    for alias, canonical in STAGE_ALIASES.items():
        assert validate_run_stage(alias) == canonical


def test_u2_stage_is_not_writable_outside_a_machine_transition() -> None:
    state = LiveRunState(run_id="run-1")

    with pytest.raises(DerivedRunStageError):
        state.update(stage="not_a_real_stage")

    assert state.stage == "queued"


@pytest.mark.parametrize("stage", ["failed", "blocked", "cancelled"])
def test_u2b_legacy_projection_refuses_machine_only_terminals(stage: str) -> None:
    state = LiveRunState(run_id=f"legacy-{stage}")

    with pytest.raises(LegacyTerminalStageError):
        state._apply_validated_stage(stage)


def test_u2c_machine_projection_can_write_terminal_and_progress_stays_writable() -> None:
    from backend.brain.v5.run_state import RunState

    state = LiveRunState(run_id="machine-projection")
    state.apply_transition(RunState.S_BLOCKED)
    state.update(best_score=0.5)

    assert state.stage == "blocked"
    assert state.best_score == 0.5


def test_u3_arbitrary_callback_event_cannot_become_a_run_stage() -> None:
    from backend import main

    run_id = "run-stage-event-rejection"
    main.RUNS[run_id] = main.init_run_state(run_id)
    try:
        with pytest.raises(UnknownRunStageError, match="arbitrary_event"):
            main.sync_run_fields(run_id, stage="arbitrary_event")

        assert main.RUNS[run_id]["stage"] == "queued"
    finally:
        main.RUNS.pop(run_id, None)
        main.RUN_LIVE_STATES.pop(run_id, None)
        main.RUN_STATE_MACHINES.pop(run_id, None)
        main.STOP_EVENTS.pop(run_id, None)


@pytest.mark.parametrize(
    ("requested_stage", "formal_state"),
    [("failed", "s_failed"), ("blocked", "s_blocked")],
)
def test_u3b_terminal_set_stage_routes_through_machine(
    requested_stage: str,
    formal_state: str,
) -> None:
    from backend import main

    run_id = f"terminal-{requested_stage}"
    main.RUNS[run_id] = main.init_run_state(run_id)
    try:
        main.set_stage(run_id, requested_stage, active_agents=0)

        assert main.RUNS[run_id]["formal_state"] == formal_state
        assert main.RUNS[run_id]["stage"] == requested_stage
        assert main.RUN_LIVE_STATES[run_id].stage == requested_stage
    finally:
        main.RUNS.pop(run_id, None)
        main.RUN_LIVE_STATES.pop(run_id, None)
        main.RUN_STATE_MACHINES.pop(run_id, None)
        main.STOP_EVENTS.pop(run_id, None)


def test_u4_all_stage_aliases_resolve_to_one_canonical_form() -> None:
    enum_values = {stage.value for stage in RunStage}

    for alias, canonical in STAGE_ALIASES.items():
        assert validate_run_stage(alias) == canonical
        assert alias not in enum_values
        assert canonical in enum_values


def test_u5_vocabulary_is_closed_to_enum_members_and_aliases() -> None:
    accepted_inputs = {stage.value for stage in RunStage} | set(STAGE_ALIASES)
    assert len(accepted_inputs) == len(RunStage) + len(STAGE_ALIASES)

    with pytest.raises(UnknownRunStageError):
        validate_run_stage("new_stage_requires_enum_edit")
