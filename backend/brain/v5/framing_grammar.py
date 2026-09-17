"""The framing grammar: a closed vocabulary with an open parameterisation.

A framing is a triple — target transform, subpopulation restriction, metric. All
three are PARSED AND VALIDATED; none is executed. No agent-authored string reaches
`eval`, a shell, or an import.

⛔ THE CROSS-TYPE GUARD IS THE POINT OF THIS MODULE. `binarize_at(t)` on a
regression target changes the task type, which changes the legal metric set. A
framing that silently converts a regression study into a classification one and
then reports a better-looking number is the most likely way the framing experiment
would fool itself. Comparing scores across task types RAISES here — it is an
error, not a filtered case — so the failure cannot be absorbed by a caller that
forgot to check.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import random
from typing import Any

import numpy as np
import pandas as pd

GRAMMAR_VERSION = "v9.framing.2.0.0"

# ⛔ `rank` IS GONE, AND THAT IS A REAL NARROWING OF THE GRAMMAR, NOT A TIDY-UP.
# Under v2 every transform must be INVERTIBLE, because a prediction made on a
# transformed target is mapped back before scoring. Ranking destroys the target's
# scale irrecoverably: there is no function from a predicted rank to a predicted
# value. The grammar can no longer express "predict the ordering", and any later
# claim about what framings were searched must say so.
_TRANSFORMS = ("identity", "log1p", "winsorize", "binarize_at")
_OPERATORS = (">=", "<=", "==", "!=")
_CLASSIFICATION_METRICS = ("balanced_accuracy",)
_REGRESSION_METRICS = ("rmse",)
_MAX_PREDICATES = 2
# A restriction that keeps too little data is not a framing, it is a subsample.
_MIN_RETAINED_FRACTION = 0.5


class FramingError(ValueError):
    """A framing is not expressible in the grammar, or is being misused."""


class IncomparableTaskType(FramingError):
    """⛔ RAISED, NEVER RETURNED AS A FLAG.

    Two framings that induce different task types have scores on different scales
    with different directions. A caller comparing them is not making a weaker
    comparison, it is making a meaningless one, and returning False here would let
    it continue.
    """


@dataclass(frozen=True)
class Predicate:
    column: str
    operator: str
    value: Any

    def describe(self) -> str:
        return f"{self.column} {self.operator} {self.value!r}"


@dataclass(frozen=True)
class Framing:
    """A parsed, validated framing. Construction does not touch data."""

    transform: str
    transform_param: float | None = None
    restriction: tuple[Predicate, ...] = ()
    metric: str = ""
    # Recorded for post-hoc audit. ⛔ NEVER drives a verdict: a stated reason is a
    # claim about why, and the experiment measures what happened.
    rationale: str = ""

    def induced_task_type(self, base_task_type: str) -> str:
        # Only binarization changes the task. Every other transform is a
        # TRAINING-TIME DEVICE whose prediction is mapped back before scoring, so
        # it cannot change what is being measured.
        if self.transform == "binarize_at":
            return "binary"
        return base_task_type

    def describe(self) -> str:
        parameter = "" if self.transform_param is None else f"({self.transform_param:g})"
        where = " & ".join(p.describe() for p in self.restriction) or "all rows"
        return f"{self.transform}{parameter} | {where} | {self.metric}"

    def digest_payload(self) -> dict[str, Any]:
        return {
            "grammar": GRAMMAR_VERSION,
            "transform": self.transform,
            "transform_param": self.transform_param,
            "restriction": [(p.column, p.operator, str(p.value)) for p in self.restriction],
            "metric": self.metric,
        }


def legal_metrics(task_type: str) -> tuple[str, ...]:
    if task_type in ("binary", "multiclass"):
        return _CLASSIFICATION_METRICS
    if task_type == "regression":
        return _REGRESSION_METRICS
    raise FramingError(f"no legal metric set for task type {task_type!r}")


def validate(framing: Framing, frame: pd.DataFrame, target: str,
             base_task_type: str) -> Framing:
    """Reject anything the grammar does not admit. Never repairs silently."""
    if framing.transform not in _TRANSFORMS:
        raise FramingError(f"transform {framing.transform!r} is outside the grammar")
    if framing.transform in ("winsorize", "binarize_at"):
        if framing.transform_param is None:
            raise FramingError(f"{framing.transform} requires a parameter")
    if framing.transform == "winsorize" and not 0.0 < float(framing.transform_param) < 0.5:
        raise FramingError("winsorize proportion must lie in (0, 0.5)")
    if len(framing.restriction) > _MAX_PREDICATES:
        raise FramingError(f"at most {_MAX_PREDICATES} predicates are admitted")
    for predicate in framing.restriction:
        if predicate.column not in frame.columns:
            raise FramingError(f"unknown column {predicate.column!r}")
        if predicate.column == target:
            # ⛔ Restricting on the TARGET is selection on the outcome. It would
            # produce a spectacular score and mean nothing.
            raise FramingError("a restriction may not reference the target")
        if predicate.operator not in _OPERATORS:
            raise FramingError(f"operator {predicate.operator!r} is outside the grammar")
    # ⛔ A CONTINUOUS TRANSFORM IS NOT ADMISSIBLE ON A CLASSIFICATION STUDY. Under
    # v2 a transform is a training-time device, so `log1p` or `winsorize` on a
    # binary target would require fitting a REGRESSOR and then scoring its
    # continuous output with a classification metric. sklearn rejects it outright
    # ("Unknown label type: continuous"), and the combination is genuinely
    # meaningless rather than merely unsupported.
    #
    # ⛔ THIS NARROWS THE CLASSIFICATION GRAMMAR TO `identity` PLUS RESTRICTIONS,
    # because binarize_at on an already-binary target is a no-op. That is a real and
    # small space, and it must be reported as the REASON for whatever classification
    # win-rate follows — not discovered afterwards as a surprise.
    if base_task_type in ("binary", "multiclass") and framing.transform in ("log1p", "winsorize"):
        raise FramingError(
            f"{framing.transform!r} produces a continuous target, which a {base_task_type} "
            f"study cannot train or score; only identity and binarize_at are admissible here")
    induced = framing.induced_task_type(base_task_type)
    if framing.metric not in legal_metrics(induced):
        raise FramingError(
            f"metric {framing.metric!r} is not legal for induced task type {induced!r}; "
            f"legal: {legal_metrics(induced)}")
    return framing


def training_view(framing: Framing, frame: pd.DataFrame,
                  target: str) -> tuple[pd.DataFrame, pd.Series]:
    """The rows and target a framing TRAINS on. Evaluation never uses this view.

    ⛔ v2: A FRAMING GOVERNS TRAINING ONLY. Evaluation is always on the full
    committed row set, against the untransformed target, under the study's
    committed metric. v1 let a framing change what was being measured and the
    pre-check duly reported a 54% "improvement" that was a compressed target —
    a smaller ruler, not a better model.

    The same defect was present a second time and would have shipped: a
    RESTRICTION shrinks the evaluated row set, so an easier subpopulation scores
    better for free, exactly as a compressed target did. Both are fixed the same
    way, by making the framing a training-time device.

        WHEN A GUARD KEEPS GETTING WALKED AROUND, ELIMINATE THE GAP IT GUARDS
        RATHER THAN WIDENING THE GUARD.

    This is that lesson applied: v1 policed comparability with `assert_comparable`
    and was walked around three times. v2 makes framings comparable BY
    CONSTRUCTION, and the guard now has only one job left — the genuine
    task-type change that `binarize_at` performs.
    """
    working = frame
    for predicate in framing.restriction:
        column = working[predicate.column]
        if predicate.operator == ">=":
            mask = column >= predicate.value
        elif predicate.operator == "<=":
            mask = column <= predicate.value
        elif predicate.operator == "==":
            mask = column == predicate.value
        else:
            mask = column != predicate.value
        working = working[mask]
    if len(working) < _MIN_RETAINED_FRACTION * len(frame):
        raise FramingError(
            f"restriction retains {len(working)}/{len(frame)} training rows, below the "
            f"{_MIN_RETAINED_FRACTION:.0%} floor; that is a subsample, not a framing")
    y = working[target]
    if framing.transform == "log1p":
        if (y < 0).any():
            raise FramingError("log1p requires a non-negative target")
        y = np.log1p(y)
    elif framing.transform == "winsorize":
        low = y.quantile(framing.transform_param)
        high = y.quantile(1 - framing.transform_param)
        y = y.clip(low, high)
    elif framing.transform == "binarize_at":
        y = (y >= framing.transform_param).astype(int)
    if y.nunique() < 2:
        raise FramingError(f"{framing.transform} left a single-valued training target")
    return working, y


def invert(framing: Framing, predictions):
    """Map a prediction made on the transformed target back to the original scale.

    ⛔ EVERY TRANSFORM IN v2 MUST IMPLEMENT THIS. That requirement is what removed
    `rank` from the grammar: a predicted rank has no inverse.
    """
    if framing.transform == "log1p":
        return np.expm1(predictions)
    if framing.transform in ("identity", "winsorize"):
        # Winsorizing clipped the TRAINING target only; the prediction is already
        # on the original scale and must not be clipped again.
        return predictions
    raise FramingError(f"transform {framing.transform!r} is not invertible")


def assert_target_consistent(y: pd.Series, metric: str) -> None:
    """⛔ THE DECLARED METRIC MUST MATCH THE TARGET THAT WAS ACTUALLY PRODUCED.

    `induced_task_type` is computed from the transform NAME alone, before any data
    exists, so it cannot see what the transform did to a particular target. Applying
    `rank` to a binary column yields a continuous target; applying `log1p` yields two
    non-integer class labels. Declaring one and materialising the other is how a
    framing scores itself under a metric that does not apply to it.
    """
    if metric in _CLASSIFICATION_METRICS:
        as_numeric = pd.to_numeric(y, errors="coerce")
        looks_discrete = (y.nunique() <= 20
                          and bool(np.allclose(as_numeric.dropna() % 1, 0)))
        if not looks_discrete:
            raise FramingError(
                f"metric {metric!r} is a classification metric but the materialised target has "
                f"{y.nunique()} distinct, non-integral values")
    elif metric in _REGRESSION_METRICS:
        if not pd.api.types.is_numeric_dtype(y):
            raise FramingError(f"metric {metric!r} requires a numeric target")


def assert_comparable(left: Framing, right: Framing, base_task_type: str) -> None:
    """⛔ RAISES on a cross-type comparison. Called before any score is compared.

    Returning a boolean here would make the guard optional in practice: a caller
    that forgets to check gets a meaningless comparison and no signal that it
    happened. The failure must be impossible to ignore.
    """
    left_type = left.induced_task_type(base_task_type)
    right_type = right.induced_task_type(base_task_type)
    if left_type != right_type:
        raise IncomparableTaskType(
            f"cannot compare a {left_type} framing with a {right_type} one: "
            f"{left.describe()!r} vs {right.describe()!r}. Their metrics differ in scale and "
            f"direction. A task-type change is legal and must be declared, but its score "
            f"belongs to a different comparison."
        )


def sample(rng: random.Random, frame: pd.DataFrame, target: str,
           base_task_type: str) -> Framing:
    """Draw one framing. Blind — no data statistic informs the draw except column dtypes.

    The sampler is the RANDOM CONTROL. If it consulted the target to place a
    threshold it would be doing the agent's job, and the control would no longer
    be blind.
    """
    transform = rng.choice(_TRANSFORMS)
    parameter = None
    if transform == "winsorize":
        parameter = round(rng.uniform(0.01, 0.2), 4)
    elif transform == "binarize_at":
        # Placed from the target's own quantiles: a threshold outside the observed
        # range yields a single class and is not a framing at all. This is
        # distributional, not predictive — it does not consult features.
        parameter = float(frame[target].quantile(rng.uniform(0.25, 0.75)))
    restriction: list[Predicate] = []
    candidates = [c for c in frame.columns if c not in (target, "_row_id")]
    for _ in range(rng.randint(0, _MAX_PREDICATES)):
        column = rng.choice(candidates)
        series = frame[column].dropna()
        if series.empty:
            continue
        if pd.api.types.is_numeric_dtype(series):
            restriction.append(Predicate(column, rng.choice((">=", "<=")),
                                         float(series.quantile(rng.uniform(0.05, 0.4)))))
        else:
            restriction.append(Predicate(column, rng.choice(("==", "!=")),
                                         str(rng.choice(series.unique().tolist()))))
    induced = Framing(transform, parameter, tuple(restriction)).induced_task_type(base_task_type)
    return Framing(transform, parameter, tuple(restriction), legal_metrics(induced)[0],
                   rationale="blind random draw")


def default_framing(base_task_type: str) -> Framing:
    """The framing every study currently uses: no transform, no restriction."""
    return Framing("identity", None, (), legal_metrics(base_task_type)[0],
                   rationale="the study as committed")


__all__ = ["Framing", "FramingError", "GRAMMAR_VERSION", "IncomparableTaskType",
           "Predicate", "assert_comparable", "assert_target_consistent", "default_framing",
           "invert", "legal_metrics", "sample", "training_view", "validate"]
