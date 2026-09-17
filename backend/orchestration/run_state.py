from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from backend.brain.v5.run_state import RunState


class RunStage(StrEnum):
    """Closed vocabulary for stages exposed by the live run status."""

    BLOCKED = "blocked"
    BLOCKED_BEFORE_TRAINING = "blocked_before_training"
    BRAIN_V2_PLANNING = "brain_v2_planning"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    DEEP_TOURNAMENT = "deep_tournament"
    EVALUATE = "evaluate"
    FAILED = "failed"
    FAST_TOURNAMENT = "fast_tournament"
    FEATURES = "features"
    FINALIST_TRAINING = "finalist_training"
    FINALIZING = "finalizing"
    HPO = "hpo"
    HYPOTHESIS_GENERATION = "hypothesis_generation"
    MEMORY_RECALL = "memory_recall"
    PAUSED_FOR_REVIEW = "paused_for_review"
    PHYSICS_MATH = "physics_math"
    PROFILE = "profile"
    QUEUED = "queued"
    REFLECTION = "reflection"
    REPORT = "report"
    SEARCH = "search"
    SHERLOCK = "sherlock"
    SKILL_INJECTION = "skill_injection"
    STAGE_1_DATA_REASONING = "stage_1_data_reasoning"
    STAGE_2_MODELING = "stage_2_modeling"
    STAGE_3_ADVANCED_LAB = "stage_3_advanced_lab"
    SUPERVISOR = "supervisor"
    SUPERVISOR_FINALIST = "supervisor_finalist"
    TARGET_GUARD = "target_guard"
    TIMESERIES = "timeseries"


class UnknownRunStageError(ValueError):
    """Raised when a live run stage is outside the closed vocabulary."""

    def __init__(self, value: object) -> None:
        self.value = value
        super().__init__(f"Unknown live run stage: {value!r}")


class DerivedRunStageError(RuntimeError):
    """Raised when code tries to write the machine-derived stage directly."""


class LegacyTerminalStageError(DerivedRunStageError):
    """Raised when a legacy projection attempts a machine-only terminal label."""


_STAGE_ALIASES: dict[str, RunStage] = {
    "stage 1 data reasoning": RunStage.STAGE_1_DATA_REASONING,
    "stage 2 model council": RunStage.STAGE_2_MODELING,
    "stage 3 advanced lab": RunStage.STAGE_3_ADVANCED_LAB,
}


def validate_run_stage(value: object) -> str:
    """Return the canonical stage string or reject unknown values fail-closed."""

    if isinstance(value, RunStage):
        return value.value
    if not isinstance(value, str):
        raise UnknownRunStageError(value)
    if value in _STAGE_ALIASES:
        return _STAGE_ALIASES[value].value
    try:
        return RunStage(value).value
    except ValueError as exc:
        raise UnknownRunStageError(value) from exc


@dataclass
class LiveRunState:
    run_id: str
    stage: str = "queued"
    scientific_cycle: int = 0
    current_family: str = ""
    current_trial: int = 0
    family_trials_used: int = 0
    families_tried: list[str] = field(default_factory=list)
    best_score: float = 0.0
    best_family: str = ""
    best_selection_score: float = 0.0
    trusted_best_score: float = 0.0
    trusted_best_model: str = ""
    raw_best_score: float = 0.0
    raw_best_model: str = ""
    raw_best_experiment_id: str = ""
    lean_tabular_mode: bool = False
    current_debate_phase: str = ""
    current_debate_winner: str = ""
    evaluated_finalists: int = 0
    total_finalists: int = 0
    elapsed_seconds: int = 0
    stop_reason: str = ""
    active_agent_count: int = 0
    agent_messages: list[str] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _stage_is_derived: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "stage", validate_run_stage(self.stage))
        object.__setattr__(self, "_stage_is_derived", True)

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "stage" and getattr(self, "_stage_is_derived", False):
            raise DerivedRunStageError("LiveRunState.stage is derived from RunStateMachine")
        object.__setattr__(self, name, value)

    def update(self, **kwargs: Any) -> None:
        if "stage" in kwargs:
            raise DerivedRunStageError("LiveRunState.update() cannot set derived stage")
        with self._lock:
            for key, value in kwargs.items():
                if hasattr(self, key):
                    setattr(self, key, value)

    def apply_transition(
        self,
        state: RunState,
        *,
        confirmation_outcome: str | None = None,
    ) -> None:
        """Project a formal state transition onto the operator-visible vocabulary."""
        stage_by_state = {
            RunState.S_INTAKE: RunStage.STAGE_1_DATA_REASONING,
            RunState.S_SEARCH: RunStage.SEARCH,
            RunState.S_STABILITY_CHECK: RunStage.EVALUATE,
            RunState.S_FINALIST_SELECT: RunStage.FINALIST_TRAINING,
            RunState.S_FINALIST_FROZEN: RunStage.FINALIST_TRAINING,
            RunState.S_CONFIRMATION: RunStage.EVALUATE,
            RunState.S_TERMINAL_ELIGIBLE: RunStage.FINALIZING,
            RunState.S_TERMINAL_EVAL: RunStage.EVALUATE,
            RunState.S_REPORT_FROZEN: RunStage.REPORT,
            RunState.S_STOP_BUDGET: RunStage.FINALIZING,
            RunState.S_END_UNGOVERNED: RunStage.COMPLETED,
            RunState.S_FAILED: RunStage.FAILED,
            RunState.S_CANCELLED: RunStage.CANCELLED,
            RunState.S_BLOCKED: RunStage.BLOCKED,
            RunState.S_PAUSED_FOR_REVIEW: RunStage.PAUSED_FOR_REVIEW,
        }
        if state == RunState.S_END:
            stage = RunStage.COMPLETED if confirmation_outcome == "PASS" else RunStage.FAILED
        else:
            try:
                stage = stage_by_state[state]
            except KeyError as exc:
                raise UnknownRunStageError(state) from exc
        with self._lock:
            object.__setattr__(self, "stage", stage.value)

    def _apply_validated_stage(self, stage: str) -> None:
        """Compatibility projection for legacy progress stages outside the formal flow."""
        stage = validate_run_stage(stage)
        if stage in {"completed", "failed", "blocked", "cancelled"}:
            raise LegacyTerminalStageError(
                f"{stage!r} is machine-only and cannot be set by a legacy stage projection"
            )
        with self._lock:
            object.__setattr__(self, "stage", stage)

    def push_message(self, message: str) -> None:
        with self._lock:
            self.agent_messages.append(message)
            if len(self.agent_messages) > 200:
                self.agent_messages = self.agent_messages[-200:]

    def append_family(self, family: str) -> None:
        with self._lock:
            if family and family not in self.families_tried:
                self.families_tried.append(family)

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "run_id": self.run_id,
                "stage": self.stage,
                "scientific_cycle": self.scientific_cycle,
                "current_family": self.current_family,
                "current_trial": self.current_trial,
                "family_trials_used": self.family_trials_used,
                "families_tried": list(self.families_tried),
                "best_score": self.best_score,
                "best_family": self.best_family,
                "best_selection_score": self.best_selection_score,
                "trusted_best_score": self.trusted_best_score,
                "trusted_best_model": self.trusted_best_model,
                "raw_best_score": self.raw_best_score,
                "raw_best_model": self.raw_best_model,
                "raw_best_experiment_id": self.raw_best_experiment_id,
                "lean_tabular_mode": self.lean_tabular_mode,
                "current_debate_phase": self.current_debate_phase,
                "current_debate_winner": self.current_debate_winner,
                "evaluated_finalists": self.evaluated_finalists,
                "total_finalists": self.total_finalists,
                "elapsed_seconds": self.elapsed_seconds,
                "stop_reason": self.stop_reason,
                "active_agent_count": self.active_agent_count,
                "agent_messages": list(self.agent_messages[-20:]),
            }
