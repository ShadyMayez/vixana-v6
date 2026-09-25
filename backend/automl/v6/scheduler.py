"""Deterministic, bounded scheduler state machine for V6 Search."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Mapping

from .canonical import canonical_digest, to_primitive
from .learner_adapters import ResourceRequest
from .policies import ResourcePolicy


SCHEDULER_SCHEMA_VERSION = "vixana.v6.scheduler/1.0"


class SchedulerMode(str, Enum):
    FIXED_WORK = "FIXED_WORK"
    DEADLINE = "DEADLINE"


class CandidateExecutionStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    EXHAUSTED = "EXHAUSTED"
    SKIPPED_UNAVAILABLE = "SKIPPED_UNAVAILABLE"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class CandidateSpec:
    candidate_id: str
    learner_id: str
    recipe_digest: str
    fidelity_id: str
    stage: int
    request: ResourceRequest
    incumbent: bool = False
    available: bool = True
    parent_candidate_id: str | None = None

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (
                self.candidate_id,
                self.learner_id,
                self.recipe_digest,
                self.fidelity_id,
            )
        ):
            raise ValueError("scheduler candidate identities are required")
        if self.stage < 0:
            raise ValueError("scheduler stage must be non-negative")
        if self.stage == 0 and self.parent_candidate_id is not None:
            raise ValueError("stage-zero candidates cannot have parents")
        if self.stage > 0 and not self.parent_candidate_id:
            raise ValueError("staged candidates require a predecessor")


@dataclass(frozen=True, slots=True)
class ResourceUsage:
    consumed_work_units: int = 0
    completed_candidates: int = 0
    failed_candidates: int = 0

    def __post_init__(self) -> None:
        if min(
            self.consumed_work_units,
            self.completed_candidates,
            self.failed_candidates,
        ) < 0:
            raise ValueError("resource usage cannot be negative")


@dataclass(frozen=True, slots=True)
class CandidateState:
    spec: CandidateSpec
    status: CandidateExecutionStatus
    consumed_work_units: int = 0
    reason_code: str | None = None


class BoundedScheduler:
    """Selects work; it never constructs or runs an estimator."""

    def __init__(
        self,
        *,
        policy: ResourcePolicy,
        candidates: tuple[CandidateSpec, ...],
        mode: SchedulerMode = SchedulerMode.FIXED_WORK,
        fixed_work_budget: int | None = None,
    ) -> None:
        if not candidates:
            raise ValueError("scheduler requires at least one candidate")
        ids = [candidate.candidate_id for candidate in candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("scheduler candidate IDs must be unique")
        by_id = {candidate.candidate_id: candidate for candidate in candidates}
        for candidate in candidates:
            if candidate.request.cpu_threads > policy.cpu_threads_per_worker:
                raise ValueError("candidate CPU request exceeds worker policy")
            if candidate.request.memory_mib > policy.worker_memory_mib:
                raise ValueError("candidate memory request exceeds worker policy")
            if candidate.parent_candidate_id is not None:
                parent = by_id.get(candidate.parent_candidate_id)
                if parent is None:
                    raise ValueError("staged candidate parent is missing")
                if parent.learner_id != candidate.learner_id:
                    raise ValueError("successive-fidelity stages must keep learner identity")
                if parent.stage >= candidate.stage:
                    raise ValueError("successive-fidelity stage must increase")
        if fixed_work_budget is None:
            fixed_work_budget = policy.deadline_seconds
        if fixed_work_budget <= 0:
            raise ValueError("fixed-work budget must be positive")

        self._policy = policy
        self._mode = mode
        self._budget = fixed_work_budget
        self._reserve = max(1, math.ceil(fixed_work_budget * policy.finalization_reserve_fraction))
        self._states = {
            candidate.candidate_id: CandidateState(
                candidate,
                CandidateExecutionStatus.PENDING
                if candidate.available
                else CandidateExecutionStatus.SKIPPED_UNAVAILABLE,
                reason_code=None if candidate.available else "LEARNER_UNAVAILABLE",
            )
            for candidate in candidates
        }
        self._usage = ResourceUsage()

    @property
    def usage(self) -> ResourceUsage:
        return self._usage

    @property
    def finalization_reserve(self) -> int:
        return self._reserve

    @property
    def states(self) -> tuple[CandidateState, ...]:
        return tuple(self._states[candidate_id] for candidate_id in sorted(self._states))

    def next_candidate(self, *, elapsed_seconds: float = 0.0) -> CandidateSpec | None:
        if elapsed_seconds < 0.0:
            raise ValueError("elapsed time cannot be negative")
        if any(state.status is CandidateExecutionStatus.RUNNING for state in self._states.values()):
            raise RuntimeError("the single V6 ML worker is already occupied")
        self._cancel_impossible_children()

        ordered = sorted(
            self._states.values(),
            key=lambda state: (
                not state.spec.incumbent,
                state.spec.stage,
                state.spec.candidate_id,
            ),
        )
        for state in ordered:
            if state.status is not CandidateExecutionStatus.PENDING:
                continue
            if not self._parent_completed(state.spec):
                continue
            if not self._fits_search_budget(state.spec, elapsed_seconds):
                self._states[state.spec.candidate_id] = replace(
                    state,
                    status=CandidateExecutionStatus.EXHAUSTED,
                    reason_code="FINALIZATION_RESERVE_PROTECTED",
                )
                continue
            self._states[state.spec.candidate_id] = replace(
                state, status=CandidateExecutionStatus.RUNNING
            )
            return state.spec
        return None

    def complete(self, candidate_id: str, *, consumed_work_units: int) -> None:
        self._finish(
            candidate_id,
            CandidateExecutionStatus.COMPLETED,
            consumed_work_units,
            "COMPLETED",
        )

    def fail(
        self,
        candidate_id: str,
        *,
        consumed_work_units: int,
        reason_code: str,
    ) -> None:
        if not reason_code.strip():
            raise ValueError("failed work requires a reason code")
        self._finish(
            candidate_id,
            CandidateExecutionStatus.FAILED,
            consumed_work_units,
            reason_code,
        )

    def cancel_pending(self, *, reason_code: str) -> None:
        if not reason_code.strip():
            raise ValueError("cancellation requires a reason code")
        for candidate_id, state in tuple(self._states.items()):
            if state.status is CandidateExecutionStatus.PENDING:
                self._states[candidate_id] = replace(
                    state,
                    status=CandidateExecutionStatus.CANCELLED,
                    reason_code=reason_code,
                )

    def _finish(
        self,
        candidate_id: str,
        status: CandidateExecutionStatus,
        consumed_work_units: int,
        reason_code: str,
    ) -> None:
        state = self._state(candidate_id)
        if state.status is not CandidateExecutionStatus.RUNNING:
            raise ValueError("only running scheduler work can finish")
        if consumed_work_units < 0:
            raise ValueError("consumed work cannot be negative")
        self._states[candidate_id] = replace(
            state,
            status=status,
            consumed_work_units=consumed_work_units,
            reason_code=reason_code,
        )
        self._usage = ResourceUsage(
            consumed_work_units=self._usage.consumed_work_units + consumed_work_units,
            completed_candidates=self._usage.completed_candidates
            + int(status is CandidateExecutionStatus.COMPLETED),
            failed_candidates=self._usage.failed_candidates
            + int(status is CandidateExecutionStatus.FAILED),
        )

    def _state(self, candidate_id: str) -> CandidateState:
        try:
            return self._states[candidate_id]
        except KeyError as exc:
            raise KeyError(f"unknown scheduled candidate: {candidate_id}") from exc

    def _parent_completed(self, spec: CandidateSpec) -> bool:
        if spec.parent_candidate_id is None:
            return True
        return (
            self._states[spec.parent_candidate_id].status
            is CandidateExecutionStatus.COMPLETED
        )

    def _cancel_impossible_children(self) -> None:
        terminal_parent_states = {
            CandidateExecutionStatus.CANCELLED,
            CandidateExecutionStatus.EXHAUSTED,
            CandidateExecutionStatus.SKIPPED_UNAVAILABLE,
            CandidateExecutionStatus.FAILED,
        }
        for candidate_id, state in tuple(self._states.items()):
            parent_id = state.spec.parent_candidate_id
            if state.status is CandidateExecutionStatus.PENDING and parent_id:
                if self._states[parent_id].status in terminal_parent_states:
                    self._states[candidate_id] = replace(
                        state,
                        status=CandidateExecutionStatus.CANCELLED,
                        reason_code="PREDECESSOR_NOT_COMPLETED",
                    )

    def _fits_search_budget(self, spec: CandidateSpec, elapsed_seconds: float) -> bool:
        if self._mode is SchedulerMode.DEADLINE:
            consumed = math.ceil(elapsed_seconds)
            expected = spec.request.expected_work_units
            return consumed + expected <= self._policy.deadline_seconds - self._reserve
        return (
            self._usage.consumed_work_units + spec.request.expected_work_units
            <= self._budget - self._reserve
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEDULER_SCHEMA_VERSION,
            "policy_digest": self._policy.digest,
            "mode": self._mode.value,
            "budget": self._budget,
            "finalization_reserve": self._reserve,
            "usage": to_primitive(self._usage),
            "states": [to_primitive(state) for state in self.states],
        }
