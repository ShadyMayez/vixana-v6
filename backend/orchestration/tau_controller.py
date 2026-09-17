"""τ — the study termination predicate. The first code in this repo that emits `LoopOutcome`.

`LoopOutcome` has existed with nine members and **zero emit sites**. That is the entire
explanation for the six-hour `blood-transfusion` run: it is not that τ stopped late or chose
badly, it is that no code path could decide to stop at all. A green test asserting the nine
names exist certified the vocabulary while the capability was absent.

So this module COMPLETES τ rather than building it. A parallel termination vocabulary would
leave the existing one unreachable and add a second declaration of the same thing -- the
defect family this project keeps hitting.

Four triggers, four distinct outcomes:

    RESOURCE_BUDGET_EXHAUSTED   we ran out of evaluations
    PLATEAU_STOP                improvement stalled below what we could detect
    FUTILITY                    the best result is under the floor and not trending up
    CEILING_REACHED             we are within noise of a MEASURED ceiling

"Budget ran out" and "problem solved" are different scientific statements and must never
collapse into one stop reason. Each verdict carries the evidence that produced it, so a
reader of the artifact never has to infer which fired.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping, Sequence

from backend.brain.v5.plan_schema import LoopOutcome
from backend.orchestration.raw_score_statistics import raw_half_difference, raw_noise_mde


class TauError(ValueError):
    """τ cannot be evaluated."""


class BudgetNotCommitted(TauError):
    """A budget was read before it was committed, or after results existed."""


# ---------------------------------------------------------------------------
# Observations
# ---------------------------------------------------------------------------


class EvaluationOutcome(str, Enum):
    """What one evaluation did. A timeout is a RESULT, not an absence of one."""

    SCORED = "scored"
    TIMED_OUT = "timed_out"
    CRASHED = "crashed"
    MODEL_UNAVAILABLE = "model_unavailable"


@dataclass(frozen=True)
class Observation:
    """One evaluation. Only SCORED may carry a number.

    Refusing at construction is the same guard as `SeedResult` in `honest_scoring`: a
    non-score recorded as a number is how a crash became 0.0 and got averaged in. A
    timed-out evaluation that silently contributes 0.0 depresses the trend, which makes
    FUTILITY fire on a harness defect.
    """

    index: int
    outcome: EvaluationOutcome
    fitness: float | None = None
    seconds: float | None = None
    detail: str = ""

    def __post_init__(self) -> None:
        if self.outcome is EvaluationOutcome.SCORED and self.fitness is None:
            raise TauError(f"evaluation {self.index} is SCORED but carries no fitness")
        if self.outcome is not EvaluationOutcome.SCORED and self.fitness is not None:
            raise TauError(
                f"evaluation {self.index} is {self.outcome.value} and must not carry a "
                f"fitness; a non-score recorded as a number is how a hang becomes a trend"
            )


def run_with_timeout(
    index: int,
    evaluate: Callable[[], float],
    *,
    seconds: float,
    clock: Callable[[], float],
) -> Observation:
    """Run one evaluation under a wall-clock cap, and record what happened.

    A hung evaluation becomes ``Observation(outcome=TIMED_OUT)`` and the study continues.
    It is neither an exception that ends the study nor a swallowed error that vanishes --
    the six-hour run had no record of what it was doing, which is why it took a human to
    notice it at all.

    ``clock`` is injected so the timeout is testable without waiting for one.
    """
    started = clock()
    try:
        value = evaluate()
    except TimeoutError as exc:
        return Observation(index, EvaluationOutcome.TIMED_OUT, None, clock() - started,
                           f"TimeoutError: {exc}")
    except Exception as exc:  # noqa: BLE001 - classification is the point
        return Observation(index, EvaluationOutcome.CRASHED, None, clock() - started,
                           f"{type(exc).__name__}: {exc}")
    elapsed = clock() - started
    if elapsed > seconds:
        # It returned, but over budget. Recorded as TIMED_OUT rather than accepted,
        # because a result that took 40x its cap will not be reproducible under the cap.
        return Observation(index, EvaluationOutcome.TIMED_OUT, None, elapsed,
                           f"completed in {elapsed:.1f}s, over the {seconds:.1f}s cap")
    return Observation(index, EvaluationOutcome.SCORED, float(value), elapsed)


# ---------------------------------------------------------------------------
# Budget — derived, committed before results, digest-bound
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StudyBudget:
    """How many evaluations this study gets, derived from the problem and frozen.

    Derived from n x p and task type rather than fixed, because a fixed budget is either
    wasteful on a 748-row dataset or useless on a 45,000-row one -- and the six-hour run was
    a small dataset given unbounded time.

    The digest binds the derivation inputs. Recomputing a budget after seeing results is a
    fitted budget, and the digest makes that detectable rather than merely discouraged.
    """

    max_evaluations: int
    per_evaluation_seconds: float
    n_rows: int
    n_features: int
    task_type: str
    derivation: dict[str, Any] = field(default_factory=dict)
    digest: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_evaluations": self.max_evaluations,
            "per_evaluation_seconds": self.per_evaluation_seconds,
            "n_rows": self.n_rows,
            "n_features": self.n_features,
            "task_type": self.task_type,
            "derivation": dict(self.derivation),
            "digest": self.digest,
        }


def derive_budget(
    *, n_rows: int, n_features: int, task_type: str,
    floor: int = 20, cap: int = 200,
) -> StudyBudget:
    """Compute and commit the budget. Call this BEFORE the first evaluation.

    Scale is log in n x p: problem difficulty does not grow linearly with cell count, and a
    linear rule hands 45,000 x 16 a budget no wall clock survives.
    """
    import math

    if n_rows <= 0 or n_features <= 0:
        raise TauError("budget derivation needs a non-empty dataset")
    cells = n_rows * n_features
    scale = math.log10(max(cells, 10))
    base = int(round(floor + 12.0 * scale))
    # Multiclass and regression search a larger operating space per candidate.
    multiplier = {"binary": 1.0, "multiclass": 1.35, "regression": 1.25}.get(task_type, 1.0)
    max_evaluations = int(max(floor, min(cap, round(base * multiplier))))
    per_evaluation_seconds = float(min(600.0, max(20.0, 5.0 * scale**2)))
    derivation = {
        "cells": cells,
        "log10_cells": round(scale, 4),
        "base": base,
        "task_multiplier": multiplier,
        "floor": floor,
        "cap": cap,
        "rule": "floor + 12*log10(n*p), scaled by task type, clipped to [floor, cap]",
    }
    payload = json.dumps(
        {"n_rows": n_rows, "n_features": n_features, "task_type": task_type,
         "derivation": derivation, "max_evaluations": max_evaluations,
         "per_evaluation_seconds": per_evaluation_seconds},
        sort_keys=True,
    )
    return StudyBudget(
        max_evaluations=max_evaluations,
        per_evaluation_seconds=per_evaluation_seconds,
        n_rows=int(n_rows),
        n_features=int(n_features),
        task_type=str(task_type),
        derivation=derivation,
        digest=hashlib.sha256(payload.encode()).hexdigest(),
    )


# ---------------------------------------------------------------------------
# Model routing — probe once, never retry UNAVAILABLE
# ---------------------------------------------------------------------------


class ModelRoutingCache:
    """Probe each model once per process. An UNAVAILABLE model is never retried.

    The six-hour run re-probed an unreachable endpoint on every evaluation, each attempt
    paying the full connection timeout. Retrying a model that is not installed cannot
    succeed, so the retries were pure wall clock.

    An unavailable model produces a recorded `Observation`, not a log line -- a log line is
    not readable from the artifact, and the artifact is what anyone reviewing the run sees.
    """

    def __init__(self, probe: Callable[[str], bool]) -> None:
        self._probe = probe
        self._available: dict[str, bool] = {}
        self.probe_calls: dict[str, int] = {}

    def is_available(self, model: str) -> bool:
        if model in self._available:
            return self._available[model]
        self.probe_calls[model] = self.probe_calls.get(model, 0) + 1
        try:
            ok = bool(self._probe(model))
        except Exception:  # noqa: BLE001 - an unreachable probe means unavailable
            ok = False
        self._available[model] = ok
        return ok

    def observe_unavailable(self, index: int, model: str) -> Observation:
        return Observation(
            index, EvaluationOutcome.MODEL_UNAVAILABLE, None, 0.0,
            f"model {model!r} probed UNAVAILABLE once and will not be retried this run",
        )

    def snapshot(self) -> dict[str, Any]:
        return {"availability": dict(self._available), "probe_calls": dict(self.probe_calls)}


# ---------------------------------------------------------------------------
# τ
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TauVerdict:
    """A stop, or an explicit continue. Both carry their evidence."""

    should_stop: bool
    outcome: LoopOutcome | None
    trigger: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "should_stop": self.should_stop,
            # The recorded outcome is the enum's VALUE, so an artifact reader sees
            # "PLATEAU_STOP" and never has to infer which of four triggers fired.
            "outcome": self.outcome.value if self.outcome else None,
            "trigger": self.trigger,
            "evidence": dict(self.evidence),
        }


@dataclass(frozen=True)
class CeilingEstimate:
    """A MEASURED ceiling. `source` must say how it was measured.

    A hardcoded ceiling would make CEILING_REACHED fire on an assumption -- and a stop
    reason that is an assumption is worse than no stop reason, because it reads as a finding.
    """

    value: float
    source: str
    measured: bool = True


class TauController:
    """Decide, after each evaluation, whether the study stops -- and say why.

    Order is deliberate: budget first (it is a fact, not an inference), then ceiling, then
    futility, then plateau. Checking plateau first would report a stalled-but-solved study
    as PLATEAU_STOP.
    """

    def __init__(
        self,
        budget: StudyBudget,
        *,
        k_folds: int,
        plateau_patience: int = 5,
        futility_floor: float | None = None,
        ceiling: CeilingEstimate | None = None,
        target: float | None = None,
    ) -> None:
        if not budget.digest:
            raise BudgetNotCommitted(
                "the budget carries no digest; derive_budget() must be called before the "
                "first evaluation so the budget cannot be fitted to the results"
            )
        if ceiling is not None and not ceiling.measured:
            raise TauError(
                "CEILING_REACHED may only fire against a MEASURED ceiling; an assumed "
                "ceiling turns a stop into a finding that was never observed"
            )
        self.budget = budget
        self.k_folds = int(k_folds)
        self.plateau_patience = int(plateau_patience)
        self.futility_floor = futility_floor
        self.ceiling = ceiling
        self.target = target
        self.observations: list[Observation] = []

    # -- accounting ---------------------------------------------------------

    @property
    def scored(self) -> list[Observation]:
        return [o for o in self.observations if o.outcome is EvaluationOutcome.SCORED]

    @property
    def best_fitness(self) -> float | None:
        values = [o.fitness for o in self.scored if o.fitness is not None]
        return max(values) if values else None

    def _best_trajectory(self) -> list[float]:
        """Running best after each SCORED evaluation."""
        best: list[float] = []
        current = float("-inf")
        for observation in self.scored:
            current = max(current, float(observation.fitness or float("-inf")))
            best.append(current)
        return best

    def _noise_mde(self, window: int | None = None) -> float | None:
        """Paired MDE for this study's own noise scale, not a fixed epsilon.

        A fixed epsilon declares a plateau at a threshold unrelated to the study's noise,
        so one rule is trigger-happy on a stable problem and never fires on a volatile one.
        The Nadeau-Bengio correction applies for the reason it does everywhere else in this
        program: these evaluations share training data, and the naive `sd/sqrt(n)` treats
        correlated observations as independent.

        ⛔ THE NOISE SCALE COMES FROM THE RAW SCORES, NOT THE RUNNING-BEST TRAJECTORY.

        The first implementation of this method took deltas of the running best. A running
        best is monotone non-decreasing, so every delta is >= 0 and its dispersion measures
        the envelope rather than the study. That estimator collapses toward zero exactly
        when the study goes flat -- which is when the predicate is meant to fire -- so
        PLATEAU could not trigger on a genuinely stalled run. The improvement is a property
        of the best; the noise is a property of the raw scores; they are not the same series.
        """
        raw = [float(o.fitness) for o in self.scored if o.fitness is not None]
        if window is not None:
            raw = raw[-window:]
        return raw_noise_mde(raw, k_folds=self.k_folds)

    def _raw_half_difference(self) -> float | None:
        """Return the later-half mean minus the earlier-half mean of raw scores.

        This is the trend signal for FUTILITY and PLATEAU_STOP.  It deliberately uses
        every SCORED result rather than the running-best envelope: an early lucky score
        can make that envelope flat while the raw series is still improving.  With fewer
        than two raw scores there are not two halves to compare, so no trend is claimed.
        """
        raw = [float(o.fitness) for o in self.scored if o.fitness is not None]
        return raw_half_difference(raw)

    # -- τ ------------------------------------------------------------------

    def record(self, observation: Observation) -> TauVerdict:
        self.observations.append(observation)
        return self.evaluate()

    def evaluate(self) -> TauVerdict:
        n_used = len(self.observations)
        best = self.best_fitness

        common = {
            "evaluations_used": n_used,
            "max_evaluations": self.budget.max_evaluations,
            "budget_digest": self.budget.digest,
            "best_fitness": best,
            "n_scored": len(self.scored),
            "n_timed_out": sum(
                1 for o in self.observations if o.outcome is EvaluationOutcome.TIMED_OUT
            ),
            "n_crashed": sum(
                1 for o in self.observations if o.outcome is EvaluationOutcome.CRASHED
            ),
            "n_model_unavailable": sum(
                1 for o in self.observations
                if o.outcome is EvaluationOutcome.MODEL_UNAVAILABLE
            ),
        }

        # A study that spent its whole budget without ever scoring is not a plateau and not
        # a failure -- it is intractable under this harness, and that is a real finding.
        if n_used >= self.budget.max_evaluations and not self.scored:
            return TauVerdict(
                True, LoopOutcome.STUDY_INCONCLUSIVE_INTRACTABLE, "no_admissible_evaluation",
                {**common, "why": (
                    "the budget is spent and not one evaluation produced a score; this is "
                    "terminal and DISTINCT from failure -- nothing was learned, and "
                    "reporting it as a low score would be reporting a harness defect as a "
                    "result"
                )},
            )

        if self.target is not None and best is not None and best >= self.target:
            return TauVerdict(True, LoopOutcome.TARGET_REACHED, "target",
                              {**common, "target": self.target})

        if n_used >= self.budget.max_evaluations:
            return TauVerdict(
                True, LoopOutcome.RESOURCE_BUDGET_EXHAUSTED, "budget",
                {**common, "why": (
                    "the evaluation budget is spent. This is NOT evidence the problem is "
                    "solved or that a ceiling was reached -- it is only that we stopped "
                    "looking."
                )},
            )

        if self.ceiling is not None and best is not None:
            mde = self._noise_mde()
            gap = self.ceiling.value - best
            if mde is not None and gap <= mde:
                return TauVerdict(
                    True, LoopOutcome.CEILING_REACHED, "ceiling",
                    {**common, "ceiling": self.ceiling.value,
                     "ceiling_source": self.ceiling.source, "gap": gap, "paired_mde": mde},
                )

        if (
            self.futility_floor is not None
            and best is not None
            and len(self.scored) >= self.plateau_patience
            and best < self.futility_floor
        ):
            improvement = self._raw_half_difference()
            mde = self._noise_mde()
            if improvement is not None and mde is not None and improvement <= mde:
                return TauVerdict(
                    True, LoopOutcome.FUTILITY, "futility",
                    {**common, "floor": self.futility_floor,
                     "window_improvement": improvement, "paired_mde": mde,
                     "why": ("best fitness is below the usefulness floor AND flat; "
                             "continuing spends budget on a study that will not clear "
                             "the floor")},
                )

        if len(self.scored) >= self.plateau_patience + 1:
            improvement = self._raw_half_difference()
            mde = self._noise_mde()
            if improvement is not None and mde is not None and improvement <= mde:
                return TauVerdict(
                    True, LoopOutcome.PLATEAU_STOP, "plateau",
                    {**common, "patience": self.plateau_patience,
                     "window_improvement": improvement, "paired_mde": mde,
                     "why": ("improvement over the patience window is below what this "
                             "study could detect; a fixed epsilon here would fire on a "
                             "stable problem and never fire on a volatile one")},
                )

        # NO TRIGGER SATISFIED. This is an explicit CONTINUE, not a missing stop.
        # τ must be able to say "keep going" as a decision -- the absence of a stop and a
        # decision not to stop are different things, and only one of them is readable from
        # an artifact.
        return TauVerdict(
            False, LoopOutcome.CONTINUE_STAGE2_HPO_LOOP, "no_trigger",
            {**common, "why": "no termination trigger is satisfied; the loop continues"},
        )

    def report(self) -> dict[str, Any]:
        """The artifact. A reader sees WHICH trigger fired and its evidence, no inference."""
        verdict = self.evaluate()
        return {
            "budget": self.budget.to_dict(),
            "verdict": verdict.to_dict(),
            "observations": [
                {"index": o.index, "outcome": o.outcome.value, "fitness": o.fitness,
                 "seconds": o.seconds, "detail": o.detail}
                for o in self.observations
            ],
        }


def blocked(reason: str) -> TauVerdict:
    """A precondition failure. Distinct from every measured outcome above."""
    return TauVerdict(True, LoopOutcome.BLOCKED, "blocked", {"reason": reason})


def audit_repair_required(finding: str) -> TauVerdict:
    """Stage 5a returned INVALID_COMPARISON; route back to Stage 1 repair."""
    return TauVerdict(True, LoopOutcome.AUDIT_REPAIR_REQUIRED, "audit", {"finding": finding})


def escalate(reason: str) -> TauVerdict:
    return TauVerdict(False, LoopOutcome.ESCALATE_STAGE3, "escalate", {"reason": reason})


def research_required(gap: str) -> TauVerdict:
    return TauVerdict(False, LoopOutcome.RESEARCH_REQUIRED, "research", {"gap": gap})


def continue_feature_loop(reason: str) -> TauVerdict:
    return TauVerdict(
        False, LoopOutcome.CONTINUE_STAGE1_FEATURE_LOOP, "feature_loop", {"reason": reason}
    )
