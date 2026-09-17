"""Benchmark scoring that does not report the statistic that chose the candidate.

The contract, from `docs/aip/P1_SCORING_CONTRACT.md`:

    A reported score must be an out-of-fold estimate on data that was not used to select
    the candidate. Selection and estimation may not share a partition.

The 19-dataset benchmark reported ``max(candidate.val_score)`` -- a maximum over candidates
of a *validation* score, which estimates the best candidate's performance on the partition
that chose it. Its expected value exceeds the truth by an amount that grows with the number
of candidates, so it is wrong on every dataset, including the nine whose data was correct.

Two smaller defects lived in the same path and are fixed here so the change is measured
once: a crashed seed was recorded as ``0.0`` and averaged in, making a crash
indistinguishable from a useless model; and an INCONCLUSIVE confirmation was swallowed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping, Sequence

import numpy as np


class ScoringError(ValueError):
    """A score cannot be produced honestly."""


class SelectionEstimationOverlap(ScoringError):
    """The rows that chose the candidate are also the rows scoring it."""


class SeedOutcome(str, Enum):
    """A seed produced a score, failed, or was inconclusive. Three states, not one number."""

    SCORED = "scored"
    CRASHED = "crashed"
    INCONCLUSIVE = "inconclusive"


@dataclass(frozen=True)
class SeedResult:
    """One seed's outcome. A crash carries its exception rather than becoming a 0.0."""

    seed: int
    outcome: SeedOutcome
    score: float | None = None
    detail: str = ""

    def __post_init__(self) -> None:
        if self.outcome is SeedOutcome.SCORED and self.score is None:
            raise ScoringError(f"seed {self.seed} is SCORED but carries no score")
        if self.outcome is not SeedOutcome.SCORED and self.score is not None:
            raise ScoringError(
                f"seed {self.seed} is {self.outcome.value} and must not carry a score; "
                f"a non-score recorded as a number is how a crash became 0.0"
            )


@dataclass(frozen=True)
class DatasetScore:
    """An aggregate that reports what it was computed over, or reports nothing."""

    dataset: str
    metric: str
    seeds: tuple[SeedResult, ...]
    estimation_partition: str = "held_out_from_selection"
    notes: dict[str, Any] = field(default_factory=dict)

    @property
    def scored(self) -> tuple[SeedResult, ...]:
        return tuple(s for s in self.seeds if s.outcome is SeedOutcome.SCORED)

    @property
    def n_scored(self) -> int:
        return len(self.scored)

    @property
    def n_crashed(self) -> int:
        return sum(1 for s in self.seeds if s.outcome is SeedOutcome.CRASHED)

    @property
    def n_inconclusive(self) -> int:
        return sum(1 for s in self.seeds if s.outcome is SeedOutcome.INCONCLUSIVE)

    @property
    def mean(self) -> float | None:
        """None when nothing was scored. A dataset where every seed crashed has NO score."""
        if not self.scored:
            return None
        return float(np.mean([s.score for s in self.scored]))

    @property
    def sd(self) -> float | None:
        if len(self.scored) < 2:
            return None
        return float(np.std([s.score for s in self.scored], ddof=1))

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": self.dataset,
            "metric": self.metric,
            "estimation_partition": self.estimation_partition,
            "mean": self.mean,
            "sd": self.sd,
            "n_seeds_scored": self.n_scored,
            "n_seeds_crashed": self.n_crashed,
            "n_seeds_inconclusive": self.n_inconclusive,
            "no_score_reason": (
                None if self.scored
                else "every seed failed; a mean over zero scores is not an estimate"
            ),
            "seeds": [
                {"seed": s.seed, "outcome": s.outcome.value, "score": s.score,
                 "detail": s.detail}
                for s in self.seeds
            ],
            "notes": dict(self.notes),
        }


def assert_disjoint(selection_rows: Sequence[Any], estimation_rows: Sequence[Any]) -> None:
    """Refuse when the rows that chose the candidate are also scoring it.

    This is the contract, enforced. Checked on identities rather than counts, because two
    partitions of the same size can still overlap entirely.
    """
    overlap = set(map(str, selection_rows)) & set(map(str, estimation_rows))
    if overlap:
        raise SelectionEstimationOverlap(
            f"{len(overlap)} rows are in both the selection and estimation partitions "
            f"(first: {sorted(overlap)[:3]}). A score on rows that chose the candidate is "
            f"the winner's-curse statistic, not an estimate."
        )


def score_candidate_out_of_fold(
    fit_predict: Callable[[Sequence[int], Sequence[int]], Sequence[float]],
    truth: Sequence[int],
    folds: Sequence[tuple[Sequence[int], Sequence[int]]],
    metric: Callable[[Sequence[int], Sequence[float]], float],
) -> float:
    """Score ONE already-chosen candidate out-of-fold.

    Deliberately takes a single candidate. There is no argument through which a set of
    candidates could be passed, so this function cannot compute a maximum over them --
    the defect is unavailable rather than discouraged.
    """
    y = np.asarray(truth)
    predictions = np.full(len(y), np.nan, dtype=float)
    for train_idx, valid_idx in folds:
        overlap = set(map(int, train_idx)) & set(map(int, valid_idx))
        if overlap:
            raise SelectionEstimationOverlap(
                f"fold has {len(overlap)} rows in both train and validation"
            )
        predictions[list(valid_idx)] = np.asarray(
            fit_predict(list(train_idx), list(valid_idx)), dtype=float
        )
    if np.isnan(predictions).any():
        raise ScoringError(
            f"{int(np.isnan(predictions).sum())} rows were never scored out-of-fold"
        )
    return float(metric(y, predictions))


def run_seed(
    seed: int, run: Callable[[int], float],
    *,
    inconclusive_exceptions: tuple[type[BaseException], ...] = (),
) -> SeedResult:
    """Execute one seed and classify the outcome. A crash never becomes a number.

    ``inconclusive_exceptions`` names the failures that mean "the governed path could not
    rule" -- previously swallowed by ``except ConfirmationFailedError: pass``. They are a
    distinct outcome from a crash, because "the criterion could not be evaluated" and "the
    fit raised" are different scientific statements.
    """
    try:
        value = run(seed)
    except inconclusive_exceptions as exc:  # type: ignore[misc]
        return SeedResult(seed, SeedOutcome.INCONCLUSIVE, None,
                          f"{type(exc).__name__}: {exc}")
    except Exception as exc:  # noqa: BLE001 - the classification is the point
        return SeedResult(seed, SeedOutcome.CRASHED, None, f"{type(exc).__name__}: {exc}")
    if value is None or not np.isfinite(value):
        return SeedResult(seed, SeedOutcome.CRASHED, None,
                          f"non-finite score {value!r}")
    return SeedResult(seed, SeedOutcome.SCORED, float(value))


def supersede_previous_report(previous: Mapping[str, Any]) -> dict[str, Any]:
    """Mark every prior figure superseded, and say why for each.

    All nineteen, not the seven with wrong data. The twelve with correct data were scored
    with an incorrect statistic; the two failures are independent and each is disqualifying.
    """
    return {
        "superseded": True,
        "reason": (
            "Every figure is superseded. Seven datasets were scored on different data "
            "(wrong OpenML ids). The remaining twelve had correct data but were scored "
            "with max(candidate val_score) -- the winner's-curse statistic, which "
            "estimates performance on the partition that chose the candidate. The two "
            "failures are independent and each is disqualifying on its own."
        ),
        "n_superseded": len(previous),
        "previous": dict(previous),
    }
