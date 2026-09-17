"""Phase 15 — the experiment ledger and promotion protocol.

Runs continuously alongside Phases 4-14 rather than after them.

Two jobs. First, make every experiment auditable: what was hypothesised before the run,
what specification produced it, which folds it used, and what the paired delta was against
a *named* comparator. Second, and more valuable in practice, make rejections permanent and
queryable so the same dead end is not re-run. Re-running rejected work is the largest
source of wasted compute in an iterative program.

The futility exit lives here too. If nothing beats the strong baseline by more than the
paired MDE, that is the result, and continuing past it is how a program produces a
+0.0009 and calls it progress.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

VERDICTS = ("promoted", "rejected", "inconclusive")
TIERS = ("screening", "survivors", "finalists", "hpo")
TIER_SCHEDULE = {
    "screening": {"folds": 5, "repeats": 1, "reaches": "every proposal"},
    "survivors": {"folds": 5, "repeats": 3, "reaches": "anything positive at screening"},
    "finalists": {"folds": 5, "repeats": 10, "reaches": "top survivors, plus a realistic split"},
    "hpo": {"folds": 3, "repeats": 1, "reaches": "finalists only; outer folds untouched"},
}


class LedgerError(ValueError):
    """The ledger cannot record or answer safely."""


class RejectionReRun(LedgerError):
    """A previously rejected specification was proposed again without a new reason."""


class ReservationError(LedgerError):
    """An experiment result was recorded without the pre-run reservation that owns it."""


def specification_hash(specification: Mapping[str, Any]) -> str:
    """Content hash of the full specification. Two identical experiments collide by design."""
    payload = json.dumps(specification, sort_keys=True, separators=(",", ":"), default=str)
    return sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class LedgerEntry:
    experiment_id: str
    phase: str
    hypothesis: str
    specification: Mapping[str, Any]
    fold_digest: str
    result: Mapping[str, Any]
    paired_delta: Mapping[str, Any]
    verdict: str
    reason: str
    tier: str = "screening"
    # A node's hypothesis and an experiment's hypothesis are plausibly the same
    # value stored twice, which is evidence the two types are related — but the
    # correct fix is for the ledger to REFERENCE the decision, not to duplicate
    # its content. This reference makes de-duplication possible later; do not
    # de-duplicate now.
    originating_decision_id: str | None = None
    label: str | None = None

    def __post_init__(self) -> None:
        if self.verdict not in VERDICTS:
            raise LedgerError(f"unknown verdict {self.verdict!r}; allowed {list(VERDICTS)}")
        if self.tier not in TIERS:
            raise LedgerError(f"unknown tier {self.tier!r}; allowed {list(TIERS)}")
        if not self.hypothesis.strip():
            raise LedgerError("hypothesis must be written before the run and cannot be empty")
        if not str(self.paired_delta.get("comparator", "")).strip():
            raise LedgerError("paired_delta must name its comparator")

    def to_dict(self) -> dict[str, Any]:
        return {
            "experiment_id": self.experiment_id,
            "phase": self.phase,
            "hypothesis": self.hypothesis,
            "specification": dict(self.specification),
            "fold_digest": self.fold_digest,
            "result": dict(self.result),
            "paired_delta": dict(self.paired_delta),
            "verdict": self.verdict,
            "reason": self.reason,
            "tier": self.tier,
            "originating_decision_id": self.originating_decision_id,
            "label": self.label,
        }


@dataclass(frozen=True)
class ExperimentReservation:
    """The immutable pre-run half of a ledger entry.

    A result may only be recorded through a reservation.  This makes the required
    ordering executable: the hypothesis, specification, folds and any reason for
    revisiting a rejected experiment exist before an evaluator can return a score.
    """

    experiment_id: str
    phase: str
    hypothesis: str
    specification: Mapping[str, Any]
    fold_digest: str
    tier: str = "screening"
    new_reason: str | None = None

    def __post_init__(self) -> None:
        if self.tier not in TIERS:
            raise LedgerError(f"unknown tier {self.tier!r}; allowed {list(TIERS)}")
        if not self.hypothesis.strip():
            raise LedgerError("hypothesis must be written before the run and cannot be empty")
        expected = specification_hash(self.specification)
        if self.experiment_id != expected:
            raise ReservationError(
                "reservation experiment_id must equal the content hash of its specification"
            )


class ExperimentLedger:
    """Append-only record, queryable by specification hash."""

    def __init__(self, entries: Iterable[LedgerEntry] = ()) -> None:
        self._entries: list[LedgerEntry] = list(entries)

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def entries(self) -> tuple[LedgerEntry, ...]:
        return tuple(self._entries)

    def begin(
        self,
        *,
        phase: str,
        hypothesis: str,
        specification: Mapping[str, Any],
        fold_digest: str,
        tier: str = "screening",
        new_reason: str | None = None,
    ) -> ExperimentReservation:
        """Reserve an experiment before it is evaluated.

        This is the required production entry point.  It performs the permanent-
        rejection query before any caller has an evaluation result to record.
        """
        self.assert_not_previously_rejected(specification, new_reason=new_reason)
        return ExperimentReservation(
            experiment_id=specification_hash(specification),
            phase=phase,
            hypothesis=hypothesis,
            specification=dict(specification),
            fold_digest=fold_digest,
            tier=tier,
            new_reason=new_reason,
        )

    def record(
        self, entry: LedgerEntry, *, new_reason: str | None = None
    ) -> LedgerEntry:
        """Append an entry while enforcing identity and rejection custody.

        ``begin``/``complete`` is preferred because it establishes the pre-run
        ordering.  This compatibility method still refuses an invalid identifier or
        an unreasoned rerun, so callers cannot accidentally bypass the core policy.
        """
        if entry.experiment_id != specification_hash(entry.specification):
            raise LedgerError("experiment_id must equal the content hash of specification")
        self.assert_not_previously_rejected(entry.specification, new_reason=new_reason)
        self._entries.append(entry)
        return entry

    def complete(
        self,
        reservation: ExperimentReservation,
        *,
        result: Mapping[str, Any],
        paired_delta: Mapping[str, Any],
        verdict: str,
        reason: str,
    ) -> LedgerEntry:
        """Record the post-run half of a previously reserved experiment."""
        entry = LedgerEntry(
            experiment_id=reservation.experiment_id,
            phase=reservation.phase,
            hypothesis=reservation.hypothesis,
            specification=reservation.specification,
            fold_digest=reservation.fold_digest,
            result=result,
            paired_delta=paired_delta,
            verdict=verdict,
            reason=reason,
            tier=reservation.tier,
        )
        return self.record(entry, new_reason=reservation.new_reason)

    def find(self, experiment_id: str) -> LedgerEntry | None:
        for entry in self._entries:
            if entry.experiment_id == experiment_id:
                return entry
        return None

    def rejections(self) -> tuple[LedgerEntry, ...]:
        return tuple(e for e in self._entries if e.verdict == "rejected")

    def assert_not_previously_rejected(
        self, specification: Mapping[str, Any], *, new_reason: str | None = None
    ) -> None:
        """Query before evaluating. This is the point of the ledger.

        A rejected specification may be re-run only with a stated new reason -- a changed
        comparator, a changed fixture, a defect found in the original measurement. Without
        one, the compute is being spent to re-learn something already known.
        """
        identifier = specification_hash(specification)
        prior = self.find(identifier)
        if prior is None or prior.verdict != "rejected":
            return
        if not (new_reason or "").strip():
            raise RejectionReRun(
                f"specification {identifier[:12]} was rejected in {prior.phase} "
                f"({prior.reason}); re-running requires a stated new reason"
            )

    def has_been_evaluated(self, specification: Mapping[str, Any], tier: str) -> LedgerEntry | None:
        """Query before every evaluation, at the fidelity the caller is about to spend.

        Unlike `assert_not_previously_rejected`, this checks every verdict, not just
        rejections -- a configuration already scored, promoted, or left inconclusive at a
        given tier is still a configuration this tier has already paid for. Tier is the
        closed fidelity label (`TIERS`); a caller passing anything else is a vocabulary
        bug, not a query result, so it raises rather than silently returning None.
        """
        if tier not in TIERS:
            raise LedgerError(f"unknown tier {tier!r}; allowed {list(TIERS)}")
        identifier = specification_hash(specification)
        for entry in self._entries:
            if entry.tier == tier and specification_hash(entry.specification) == identifier:
                return entry
        return None

    def promotion_decision(
        self, *, mean_delta: float, paired_mde: float, directional_consistency: float
    ) -> tuple[str, str]:
        """The single promotion rule, applied identically everywhere."""
        if abs(mean_delta) <= paired_mde:
            return "rejected", (
                f"paired delta {mean_delta:+.4f} within paired MDE {paired_mde:.4f}"
            )
        if mean_delta < 0:
            return "rejected", f"paired delta {mean_delta:+.4f} is negative"
        if directional_consistency < 0.70:
            return "rejected", (
                f"directional consistency {directional_consistency:.2f} below 0.70"
            )
        return "promoted", (
            f"paired delta {mean_delta:+.4f} exceeds paired MDE {paired_mde:.4f} "
            f"with consistency {directional_consistency:.2f}"
        )

    def futility_check(self, *, baseline_name: str) -> dict[str, Any]:
        """Has anything beaten the strong baseline by more than the paired MDE?

        A negative answer is a RESULT: the remaining lever is data, not modelling. It is
        recorded as one rather than treated as a reason to keep spending.
        """
        promoted = [e for e in self._entries if e.verdict == "promoted"]
        beating = [
            e for e in promoted
            if str(e.paired_delta.get("comparator")) == baseline_name
            and float(e.paired_delta.get("mean_delta", 0.0)) > 0.0
        ]
        return {
            "baseline": baseline_name,
            "n_experiments": len(self._entries),
            "n_promoted": len(promoted),
            "n_beating_baseline": len(beating),
            "futile": len(beating) == 0,
            "statement": (
                f"no configuration exceeded {baseline_name} by more than the paired MDE; "
                f"the remaining lever is data, not modelling"
                if not beating else
                f"{len(beating)} configuration(s) exceeded {baseline_name}"
            ),
        }

    def to_json(self) -> str:
        return json.dumps(
            {
                "schema_version": "vixana.accuracy.experiment-ledger.1",
                "tier_schedule": TIER_SCHEDULE,
                "entries": [e.to_dict() for e in self._entries],
            },
            indent=2,
            sort_keys=True,
            default=str,
        ) + "\n"

    def write(self, path: str | Path) -> bytes:
        data = self.to_json().encode()
        Path(path).write_bytes(data)
        return data

    @classmethod
    def load(cls, path: str | Path) -> "ExperimentLedger":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            LedgerEntry(
                experiment_id=e["experiment_id"], phase=e["phase"], hypothesis=e["hypothesis"],
                specification=e["specification"], fold_digest=e["fold_digest"],
                result=e["result"], paired_delta=e["paired_delta"], verdict=e["verdict"],
                reason=e["reason"], tier=e.get("tier", "screening"),
                originating_decision_id=e.get("originating_decision_id"),
            )
            for e in payload["entries"]
        )
