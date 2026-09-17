"""
V6 Run State Machine
=====================
Typed state machine governing pipeline flow.
Enforces legal transitions — no code outside this class may change
the run state directly.

States match the corrected topology from the V6 governance spec §A:
  S_INTAKE → S_SEARCH → S_STABILITY_CHECK → S_FINALIST_SELECT
  → S_FINALIST_FROZEN → S_CONFIRMATION → S_TERMINAL_ELIGIBLE
  → S_TERMINAL_EVAL → S_REPORT_FROZEN → S_END

Budget and operational-terminal paths are defined by the controlling
state-transition table.  In particular, confirmation failure exits to
``S_END`` and can never resume search.
"""

from __future__ import annotations

import json
import logging
import time
from enum import Enum
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)


class RunState(str, Enum):
    """Pipeline run states from the V6 governance spec."""
    S_INTAKE = "s_intake"
    S_SEARCH = "s_search"
    S_STABILITY_CHECK = "s_stability_check"
    S_FINALIST_SELECT = "s_finalist_select"
    S_FINALIST_FROZEN = "s_finalist_frozen"
    S_CONFIRMATION = "s_confirmation"
    S_TERMINAL_ELIGIBLE = "s_terminal_eligible"
    S_TERMINAL_EVAL = "s_terminal_eval"
    S_REPORT_FROZEN = "s_report_frozen"
    S_END = "s_end"
    S_END_UNGOVERNED = "s_end_ungoverned"
    S_STOP_BUDGET = "s_stop_budget"
    S_FAILED = "s_failed"
    S_CANCELLED = "s_cancelled"
    S_BLOCKED = "s_blocked"
    S_PAUSED_FOR_REVIEW = "s_paused_for_review"


@dataclass
class StateTransitionRecord:
    """Immutable record of a single state transition."""
    from_state: str
    to_state: str
    timestamp: float
    reason: str = ""
    reason_code: str | None = None
    confirmation_outcome: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class IllegalStateTransition(RuntimeError):
    """Raised when a state transition violates the legal transition table."""

    def __init__(self, from_state: RunState, to_state: RunState) -> None:
        super().__init__(
            f"[RunStateMachine] Illegal transition: {from_state.value} → {to_state.value}"
        )
        self.from_state = from_state
        self.to_state = to_state


# Required reason codes for the three distinct operational terminals.
OPERATIONAL_TERMINAL_REASON_CODES: dict[RunState, str] = {
    RunState.S_FAILED: "RUN_FAILED",
    RunState.S_CANCELLED: "RUN_CANCELLED",
    RunState.S_BLOCKED: "RUN_BLOCKED",
}

UNGOVERNED_COMPLETION_REASON_CODE = "RUN_COMPLETED_UNGOVERNED"

TERMINAL_STATES = frozenset({
    RunState.S_END,
    RunState.S_END_UNGOVERNED,
    *OPERATIONAL_TERMINAL_REASON_CODES,
})


# ── Legal transition table ──
# Each key maps to the set of states it may transition TO.  The three
# operational terminals are legal from every non-terminal state, matching the
# table's "Any non-terminal state" rows.
LEGAL_TRANSITIONS: dict[RunState, set[RunState]] = {
    RunState.S_INTAKE: {
        RunState.S_SEARCH,
        RunState.S_END_UNGOVERNED,
    },
    RunState.S_SEARCH: {
        RunState.S_STABILITY_CHECK,
        RunState.S_STOP_BUDGET,
    },
    RunState.S_STABILITY_CHECK: {
        RunState.S_FINALIST_SELECT,
    },
    RunState.S_FINALIST_SELECT: {
        RunState.S_FINALIST_FROZEN,
        RunState.S_END,
    },
    RunState.S_FINALIST_FROZEN: {
        RunState.S_CONFIRMATION,
    },
    RunState.S_CONFIRMATION: {
        RunState.S_TERMINAL_ELIGIBLE,  # PASS
        RunState.S_END,                # FAIL or INCONCLUSIVE
    },
    RunState.S_TERMINAL_ELIGIBLE: {
        RunState.S_TERMINAL_EVAL,
    },
    RunState.S_TERMINAL_EVAL: {
        RunState.S_REPORT_FROZEN,
    },
    RunState.S_REPORT_FROZEN: {
        RunState.S_END,
    },
    RunState.S_STOP_BUDGET: {
        RunState.S_END,
    },
    RunState.S_PAUSED_FOR_REVIEW: {
        RunState.S_SEARCH,
    },
    # Terminal states — no outgoing transitions.
    RunState.S_END: set(),
    RunState.S_END_UNGOVERNED: set(),
    RunState.S_FAILED: set(),
    RunState.S_CANCELLED: set(),
    RunState.S_BLOCKED: set(),
}

# Review may suspend only the table's explicitly listed running states.
_PAUSABLE_STATES = frozenset({
    RunState.S_INTAKE,
    RunState.S_SEARCH,
    RunState.S_STABILITY_CHECK,
    RunState.S_FINALIST_SELECT,
    RunState.S_FINALIST_FROZEN,
    RunState.S_CONFIRMATION,
    RunState.S_TERMINAL_ELIGIBLE,
    RunState.S_TERMINAL_EVAL,
    RunState.S_REPORT_FROZEN,
})
for _state in _PAUSABLE_STATES:
    LEGAL_TRANSITIONS[_state].add(RunState.S_PAUSED_FOR_REVIEW)

for _state in RunState:
    if _state not in TERMINAL_STATES:
        LEGAL_TRANSITIONS[_state].update(OPERATIONAL_TERMINAL_REASON_CODES)


def can_resume_to_search(pre_suspension_state: RunState | None) -> bool:
    """Return whether the recorded suspension provenance permits a resume."""
    return pre_suspension_state in {RunState.S_INTAKE, RunState.S_SEARCH}


class RunStateMachine:
    """Enforces legal state transitions for a single pipeline run.

    Usage:
        sm = RunStateMachine(run_dir="/path/to/run")
        sm.transition(RunState.S_SEARCH, reason="Manifest frozen")
        sm.transition(RunState.S_STABILITY_CHECK, reason="Shortlist ready")
        ...
    """

    def __init__(self, run_dir: str | None = None) -> None:
        self._state: RunState = RunState.S_INTAKE
        self._history: list[StateTransitionRecord] = []
        self._run_dir = Path(run_dir) if run_dir else None
        self._pre_suspension_state: RunState | None = None
        # None is materially different from a recorded INCONCLUSIVE outcome:
        # the former means confirmation has not been recorded at all.
        self._confirmation_outcome: str | None = None
        self._transition_listeners: list[Callable[["RunStateMachine", StateTransitionRecord], None]] = []

    @property
    def state(self) -> RunState:
        return self._state

    @property
    def history(self) -> list[StateTransitionRecord]:
        return list(self._history)

    @property
    def pre_suspension_state(self) -> RunState | None:
        """State recorded when the current/most-recent review pause began."""
        return self._pre_suspension_state

    @property
    def confirmation_outcome(self) -> str | None:
        """The recorded confirmation value, if confirmation has occurred."""
        return self._confirmation_outcome

    def record_confirmation(self, outcome: str) -> None:
        """Record the value that selects the confirmation transition.

        Terminal eligibility is deliberately guarded by this stored value rather
        than by whether a caller returned without raising an exception.
        """
        if outcome not in {"PASS", "FAIL", "INCONCLUSIVE"}:
            raise ValueError("confirmation outcome must be PASS, FAIL, or INCONCLUSIVE")
        self._confirmation_outcome = outcome

    def add_transition_listener(
        self,
        listener: Callable[["RunStateMachine", StateTransitionRecord], None],
    ) -> None:
        """Register a best-effort observer for derived runtime projections."""
        self._transition_listeners.append(listener)

    def transition(
        self,
        to: RunState,
        *,
        reason: str = "",
        reason_code: str | None = None,
    ) -> None:
        """Transition to a new state.  Raises IllegalStateTransition if invalid."""
        legal = LEGAL_TRANSITIONS.get(self._state, set())
        is_invalid_resume = (
            self._state == RunState.S_PAUSED_FOR_REVIEW
            and to == RunState.S_SEARCH
            and not can_resume_to_search(self._pre_suspension_state)
        )
        if (
            self._state == RunState.S_CONFIRMATION
            and to == RunState.S_TERMINAL_ELIGIBLE
            and self._confirmation_outcome != "PASS"
        ):
            raise IllegalStateTransition(self._state, to)
        if (
            self._state == RunState.S_CONFIRMATION
            and to == RunState.S_END
            and self._confirmation_outcome not in {"FAIL", "INCONCLUSIVE"}
        ):
            raise IllegalStateTransition(self._state, to)
        if (
            self._state == RunState.S_REPORT_FROZEN
            and to == RunState.S_END
            and self._confirmation_outcome != "PASS"
        ):
            raise IllegalStateTransition(self._state, to)
        if to not in legal or is_invalid_resume:
            raise IllegalStateTransition(self._state, to)

        required_reason_code = OPERATIONAL_TERMINAL_REASON_CODES.get(to)
        if to == RunState.S_END_UNGOVERNED:
            required_reason_code = UNGOVERNED_COMPLETION_REASON_CODE
        if required_reason_code is not None and reason_code != required_reason_code:
            raise ValueError(
                f"[RunStateMachine] {to.name} requires reason_code={required_reason_code}"
            )

        record = StateTransitionRecord(
            from_state=self._state.value,
            to_state=to.value,
            timestamp=time.time(),
            reason=reason,
            reason_code=reason_code,
            confirmation_outcome=self._confirmation_outcome,
        )
        self._history.append(record)

        logger.info(
            "[RunStateMachine] %s → %s  (reason: %s)",
            self._state.value, to.value, reason or "—",
        )
        if to == RunState.S_PAUSED_FOR_REVIEW:
            self._pre_suspension_state = self._state
        self._state = to

        # Persist transition log if run_dir is set
        if self._run_dir is not None:
            self._persist_transition(record)
        for listener in list(self._transition_listeners):
            try:
                listener(self, record)
            except Exception as exc:
                logger.warning("[RunStateMachine] Transition listener failed: %s", exc)

    def is_terminal(self) -> bool:
        """Returns True if the current state has no outgoing transitions."""
        return len(LEGAL_TRANSITIONS.get(self._state, set())) == 0

    def can_transition_to(self, to: RunState) -> bool:
        """Check if a transition is legal without performing it."""
        return to in LEGAL_TRANSITIONS.get(self._state, set())

    def _persist_transition(self, record: StateTransitionRecord) -> None:
        """Append transition to the run's state_transitions.jsonl."""
        try:
            self._run_dir.mkdir(parents=True, exist_ok=True)
            log_file = self._run_dir / "state_transitions.jsonl"
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(record.to_dict(), default=str) + "\n")
        except Exception as exc:
            logger.warning("[RunStateMachine] Failed to persist transition: %s", exc)

    def to_dict(self) -> dict[str, Any]:
        return {
            "current_state": self._state.value,
            "transition_count": len(self._history),
            "pre_suspension_state": (
                self._pre_suspension_state.value if self._pre_suspension_state else None
            ),
            "confirmation_outcome": self._confirmation_outcome,
            "history": [r.to_dict() for r in self._history],
        }
