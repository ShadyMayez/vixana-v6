"""Stage 2 operation-vector accounting for one supervisor-authorized fold attempt.

The launch budget charges the declared maximum even if a child crashes.  These
in-process counters are additional completion evidence, never a substitute for
the supervisor's durable launch/consumption ledger.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Iterator


KINDS = (
    "pipeline_fit",
    "preprocessing_state_stage",
    "feature_state_stage",
    "sklearn_preprocessor_fit",
    "estimator_fit",
)


@dataclass
class FitOperationAccountant:
    limits: dict[str, int]
    observed: dict[str, int] = field(default_factory=lambda: {kind: 0 for kind in KINDS})
    events: list[dict[str, str | int]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if set(self.limits) != set(KINDS):
            raise ValueError("Fit-operation limits must name every operation kind")
        if any(type(value) is not int or value < 0 for value in self.limits.values()):
            raise ValueError("Fit-operation limits must be nonnegative integers")

    def before(self, kind: str, identity: str) -> None:
        if kind not in self.limits or not identity:
            raise ValueError("Unknown fit-operation kind or missing identity")
        next_count = self.observed[kind] + 1
        if next_count > self.limits[kind]:
            raise PermissionError(f"Fit-operation budget exceeded for {kind}: {next_count} > {self.limits[kind]}")
        self.observed[kind] = next_count
        self.events.append({"kind": kind, "identity": identity, "ordinal": next_count})

    def receipt(self) -> dict[str, object]:
        return {
            "schema_version": "vixana.v6.stage2-fit-accounting/1",
            "limits": dict(self.limits),
            "observed": dict(self.observed),
            "events": list(self.events),
        }


_ACTIVE: ContextVar[FitOperationAccountant | None] = ContextVar("stage2_fit_accountant", default=None)


@contextmanager
def active_fit_accounting(accountant: FitOperationAccountant) -> Iterator[FitOperationAccountant]:
    token = _ACTIVE.set(accountant)
    try:
        yield accountant
    finally:
        _ACTIVE.reset(token)


def before_fit_operation(kind: str, identity: str) -> None:
    accountant = _ACTIVE.get()
    if accountant is None:
        raise PermissionError("Learned V6 operation requires the all-fit worker accounting context")
    accountant.before(kind, identity)


def require_active_fit_authority() -> None:
    if _ACTIVE.get() is None:
        raise PermissionError("Learned V6 operation requires the all-fit worker accounting context")
