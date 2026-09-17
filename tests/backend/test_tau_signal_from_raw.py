"""The signal must come from the raw series, not the running-best envelope.

`d97f15b` fixed the NOISE side of tau's plateau predicate and its commit message stated the
defective design as the correction: "Improvement now comes from the running best, noise from
the raw scores." The first half is the bug. A running best is monotone and SATURATES on noise,
so for a volatile series its delta is near zero regardless of the underlying trend -- no
threshold can separate improving from flat using that statistic.

These fixtures use a signal SMALL RELATIVE TO ITS NOISE. The existing tau tests pass because
their signal was large enough to survive the envelope; a fix validated against those would be
validated by the same luck.
"""
from __future__ import annotations
import ast
import inspect
import textwrap

import numpy as np
import pytest
from backend.brain.v5.plan_schema import LoopOutcome
from backend.orchestration.tau_controller import (
    CeilingEstimate, EvaluationOutcome, Observation, TauController, derive_budget,
)

def _series(kind: str, n: int = 14, seed: int = 7) -> list[float]:
    r = np.random.default_rng(seed)
    if kind == "improving":  return [0.60 + 0.004 * i + r.normal(0, 0.02) for i in range(n)]
    if kind == "flat":       return [0.60 + r.normal(0, 0.02) for i in range(n)]
    raise ValueError(kind)

def _run(kind: str, **kw) -> object:
    c = TauController(derive_budget(n_rows=748, n_features=4, task_type="binary"),
                      k_folds=5, plateau_patience=6, **kw)
    v = None
    for i, s in enumerate(_series(kind)):
        v = c.record(Observation(i, EvaluationOutcome.SCORED, float(s)))
    return v

def test_plateau_does_not_fire_on_a_volatile_IMPROVING_study() -> None:
    """LOAD-BEARING. A genuinely improving volatile study must not be called a plateau."""
    v = _run("improving")
    assert v.outcome is not LoopOutcome.PLATEAU_STOP, (
        f"a study improving at +0.004/trial under sd=0.02 was called PLATEAU_STOP; "
        f"evidence={v.evidence}"
    )

def test_plateau_still_fires_on_a_volatile_FLAT_study() -> None:
    """The control for the above: without it, the first test passes on a detector
    that never fires."""
    v = _run("flat")
    assert v.outcome is LoopOutcome.PLATEAU_STOP, f"flat study not stopped; evidence={v.evidence}"

def test_futility_does_not_fire_on_a_volatile_IMPROVING_study_below_floor() -> None:
    """FUTILITY (L439) is a SEPARATE predicate sharing the same defect. Fixing plateau is
    not evidence about futility."""
    v = _run("improving", futility_floor=0.95)
    assert v.outcome is not LoopOutcome.FUTILITY, (
        f"an improving volatile study below the floor was called FUTILITY; evidence={v.evidence}"
    )

def test_futility_still_fires_on_a_volatile_FLAT_study_below_floor() -> None:
    v = _run("flat", futility_floor=0.95)
    assert v.outcome is LoopOutcome.FUTILITY, f"flat study below floor not FUTILITY; {v.evidence}"


def test_trend_statistic_and_both_predicates_use_raw_scored_series() -> None:
    """Structural guard: the trend signal may never regress to the best envelope."""
    trend_tree = ast.parse(textwrap.dedent(inspect.getsource(TauController._raw_half_difference)))
    trend_attributes = {
        node.attr for node in ast.walk(trend_tree) if isinstance(node, ast.Attribute)
    }
    assert "scored" in trend_attributes
    assert "_best_trajectory" not in trend_attributes

    evaluate_tree = ast.parse(textwrap.dedent(inspect.getsource(TauController.evaluate)))
    method_calls = [
        node.func.attr
        for node in ast.walk(evaluate_tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    ]
    assert method_calls.count("_raw_half_difference") == 2
    assert "_best_trajectory" not in method_calls
