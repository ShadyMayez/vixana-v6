"""TAU-1 .. TAU-15, from docs/aip/P2_PRECOMMITMENT.md, written before the implementation.

The acceptance question for every one of these is the standing detection question: *what
legitimately satisfies this, outside tests?* An assertion that a stop happened is satisfied
by a loop that always stops, so TAU-14 -- the loop CONTINUING under a no-trigger condition
-- is the discrimination proof for the entire file, not an afterthought.
"""
from __future__ import annotations

import pytest

from backend.brain.v5.plan_schema import LoopOutcome
from backend.orchestration.tau_controller import (
    BudgetNotCommitted,
    CeilingEstimate,
    EvaluationOutcome,
    ModelRoutingCache,
    Observation,
    StudyBudget,
    TauController,
    TauError,
    derive_budget,
    run_with_timeout,
)


def _controller(**kwargs) -> TauController:
    budget = derive_budget(n_rows=748, n_features=4, task_type="binary")
    kwargs.setdefault("k_folds", 5)
    return TauController(budget, **kwargs)


def _feed(controller: TauController, values, start: int = 0):
    verdict = None
    for i, v in enumerate(values, start=start):
        verdict = controller.record(Observation(i, EvaluationOutcome.SCORED, float(v)))
    return verdict


# --- TAU-1 -----------------------------------------------------------------

def test_tau1_budget_exhaustion_fires_by_injection() -> None:
    budget = StudyBudget(3, 30.0, 748, 4, "binary", {}, digest="injected")
    controller = TauController(budget, k_folds=5, plateau_patience=99)
    verdict = _feed(controller, [0.60, 0.61, 0.62])
    assert verdict.should_stop
    assert verdict.outcome is LoopOutcome.RESOURCE_BUDGET_EXHAUSTED


# --- TAU-2 -----------------------------------------------------------------

def test_tau2_plateau_fires_when_improvement_is_below_mde() -> None:
    controller = _controller(plateau_patience=4)
    verdict = _feed(controller, [0.700, 0.690, 0.705, 0.698, 0.702, 0.699, 0.701])
    assert verdict.should_stop
    assert verdict.outcome is LoopOutcome.PLATEAU_STOP
    assert verdict.evidence["paired_mde"] > 0


def test_tau2b_plateau_uses_paired_mde_not_a_fixed_epsilon() -> None:
    """A volatile study still improving must NOT be called a plateau.

    This is the assertion a fixed epsilon fails: same absolute improvement, different noise.
    """
    controller = _controller(plateau_patience=4)
    verdict = _feed(controller, [0.50, 0.58, 0.63, 0.71, 0.78, 0.86])
    assert not verdict.should_stop, verdict.evidence


# --- TAU-3 -----------------------------------------------------------------

def test_tau3_futility_fires_below_floor_when_flat() -> None:
    controller = _controller(plateau_patience=4, futility_floor=0.70)
    verdict = _feed(controller, [0.510, 0.502, 0.515, 0.505, 0.512, 0.507])
    assert verdict.should_stop
    assert verdict.outcome is LoopOutcome.FUTILITY
    assert verdict.evidence["floor"] == 0.70


def test_tau3b_futility_does_not_fire_above_the_floor() -> None:
    """Flat but GOOD is a plateau, not futility. The two are different findings."""
    controller = _controller(plateau_patience=4, futility_floor=0.50)
    verdict = _feed(controller, [0.800, 0.790, 0.805, 0.798, 0.802, 0.799, 0.801])
    assert verdict.outcome is not LoopOutcome.FUTILITY


# --- TAU-4 -----------------------------------------------------------------

def test_tau4_ceiling_fires_within_mde_of_a_measured_ceiling() -> None:
    controller = _controller(
        plateau_patience=99,
        ceiling=CeilingEstimate(0.79, source="published Bayes-rate estimate", measured=True),
    )
    verdict = _feed(controller, [0.70, 0.74, 0.77, 0.789])
    assert verdict.should_stop
    assert verdict.outcome is LoopOutcome.CEILING_REACHED
    assert verdict.evidence["ceiling_source"]


def test_tau4b_an_assumed_ceiling_is_refused_at_construction() -> None:
    """A stop reason that is an assumption reads as a finding. Refuse rather than record."""
    with pytest.raises(TauError, match="MEASURED"):
        _controller(ceiling=CeilingEstimate(0.9, source="guess", measured=False))


# --- TAU-5 -----------------------------------------------------------------

def test_tau5_each_trigger_produces_a_distinct_outcome() -> None:
    """'budget ran out' != 'problem solved'."""
    budget = StudyBudget(4, 30.0, 748, 4, "binary", {}, digest="injected")
    exhausted = TauController(budget, k_folds=5, plateau_patience=99)
    _feed(exhausted, [0.6, 0.6, 0.6, 0.6])

    plateau = _controller(plateau_patience=4)
    _feed(plateau, [0.700, 0.690, 0.705, 0.698, 0.702, 0.699, 0.701])

    futility = _controller(plateau_patience=4, futility_floor=0.70)
    _feed(futility, [0.510, 0.502, 0.515, 0.505, 0.512, 0.507])

    ceiling = _controller(
        plateau_patience=99, ceiling=CeilingEstimate(0.79, "measured", True)
    )
    _feed(ceiling, [0.70, 0.74, 0.77, 0.789])

    outcomes = [c.evaluate().outcome for c in (exhausted, plateau, futility, ceiling)]
    assert len(set(outcomes)) == 4, outcomes


# --- TAU-6 -----------------------------------------------------------------

def test_tau6_a_stop_reports_which_trigger_fired_and_its_evidence() -> None:
    controller = _controller(plateau_patience=4)
    _feed(controller, [0.700, 0.690, 0.705, 0.698, 0.702, 0.699, 0.701])
    report = controller.report()
    assert report["verdict"]["outcome"] == "PLATEAU_STOP"
    assert report["verdict"]["trigger"] == "plateau"
    assert report["verdict"]["evidence"]["paired_mde"] > 0
    assert len(report["observations"]) == 7
    # Readable from the artifact WITHOUT inference: the outcome is a string in the JSON.
    import json
    assert "PLATEAU_STOP" in json.dumps(report)


# --- TAU-7 -----------------------------------------------------------------

def test_tau7_intractable_is_terminal_and_distinct_from_failure() -> None:
    budget = StudyBudget(3, 30.0, 748, 4, "binary", {}, digest="injected")
    controller = TauController(budget, k_folds=5)
    for i in range(3):
        verdict = controller.record(Observation(i, EvaluationOutcome.CRASHED, None, 1.0, "boom"))
    assert verdict.should_stop
    assert verdict.outcome is LoopOutcome.STUDY_INCONCLUSIVE_INTRACTABLE
    assert verdict.outcome is not LoopOutcome.BLOCKED
    assert controller.best_fitness is None, "a study with no score must report NO score"


# --- TAU-8 / TAU-9 ---------------------------------------------------------

def test_tau8_a_hung_evaluation_is_recorded_not_lost() -> None:
    times = iter([0.0, 500.0])
    observation = run_with_timeout(
        7, lambda: 0.9, seconds=30.0, clock=lambda: next(times)
    )
    assert observation.outcome is EvaluationOutcome.TIMED_OUT
    assert observation.fitness is None
    assert "over the" in observation.detail


def test_tau9_a_timeout_is_an_observation_not_a_study_ending_exception() -> None:
    def hang() -> float:
        raise TimeoutError("evaluation exceeded its cap")

    times = iter([0.0, 31.0])
    observation = run_with_timeout(3, hang, seconds=30.0, clock=lambda: next(times))
    assert observation.outcome is EvaluationOutcome.TIMED_OUT

    controller = _controller()
    verdict = controller.record(observation)
    assert not verdict.should_stop, "one timeout must not end the study"
    assert verdict.evidence["n_timed_out"] == 1


def test_tau9b_a_timeout_may_not_carry_a_fitness() -> None:
    """A timed-out evaluation contributing 0.0 depresses the trend and fires FUTILITY on a
    harness defect."""
    with pytest.raises(TauError, match="must not carry a fitness"):
        Observation(1, EvaluationOutcome.TIMED_OUT, 0.0)


# --- TAU-10 / TAU-11 -------------------------------------------------------

def test_tau10_budget_is_derived_from_n_by_p_and_task_type() -> None:
    small = derive_budget(n_rows=748, n_features=4, task_type="binary")
    large = derive_budget(n_rows=45211, n_features=16, task_type="binary")
    assert large.max_evaluations > small.max_evaluations
    multi = derive_budget(n_rows=748, n_features=4, task_type="multiclass")
    assert multi.max_evaluations > small.max_evaluations
    assert small.derivation["cells"] == 748 * 4


def test_tau11_budget_is_digest_bound_and_required_before_results() -> None:
    a = derive_budget(n_rows=748, n_features=4, task_type="binary")
    b = derive_budget(n_rows=748, n_features=4, task_type="binary")
    c = derive_budget(n_rows=748, n_features=5, task_type="binary")
    assert a.digest == b.digest and a.digest != c.digest
    uncommitted = StudyBudget(50, 30.0, 748, 4, "binary", {}, digest="")
    with pytest.raises(BudgetNotCommitted):
        TauController(uncommitted, k_folds=5)


# --- TAU-12 / TAU-13 -------------------------------------------------------

def test_tau12_an_unavailable_model_is_never_retried_within_a_run() -> None:
    calls: list[str] = []

    def probe(model: str) -> bool:
        calls.append(model)
        return False

    cache = ModelRoutingCache(probe)
    for _ in range(50):
        assert cache.is_available("qwen3:32b") is False
    assert len(calls) == 1, f"probed {len(calls)} times; retrying an absent model is pure wall clock"


def test_tau13_a_routing_failure_is_a_recorded_outcome_not_a_log_line() -> None:
    cache = ModelRoutingCache(lambda m: False)
    cache.is_available("absent")
    observation = cache.observe_unavailable(0, "absent")
    assert observation.outcome is EvaluationOutcome.MODEL_UNAVAILABLE

    controller = _controller()
    verdict = controller.record(observation)
    assert verdict.evidence["n_model_unavailable"] == 1
    assert observation.outcome.value in str(controller.report())


# --- TAU-14: THE DISCRIMINATION PROOF --------------------------------------

def test_tau14_tau_does_not_stop_when_no_trigger_is_satisfied() -> None:
    """Absence of a stop is not a stop, and every other test here is satisfied by a
    controller that always stops. This one is what makes them mean anything."""
    controller = _controller(plateau_patience=5, futility_floor=0.40,
                             ceiling=CeilingEstimate(0.95, "measured", True), target=0.99)
    verdict = _feed(controller, [0.50, 0.57, 0.62, 0.69, 0.75, 0.81])
    assert not verdict.should_stop
    assert verdict.trigger == "no_trigger"
    # A CONTINUE is a DECISION, recorded as such -- not a missing stop.
    assert verdict.outcome is LoopOutcome.CONTINUE_STAGE2_HPO_LOOP
    assert controller.report()["verdict"]["should_stop"] is False


def test_tau14b_the_loop_continues_across_many_evaluations_under_budget() -> None:
    controller = _controller(plateau_patience=5)
    for i in range(10):
        verdict = controller.record(
            Observation(i, EvaluationOutcome.SCORED, 0.50 + 0.03 * i)
        )
        assert not verdict.should_stop, f"stopped at evaluation {i} with no trigger"


# --- TAU-15 ----------------------------------------------------------------

def test_tau15_loop_outcome_now_has_emit_sites() -> None:
    from pathlib import Path
    from backend.orchestration.outcome_reachability import scan_emit_sites

    backend = Path(__file__).resolve().parents[2] / "backend"
    report = scan_emit_sites([backend])
    assert report.emitted, "the enum still has zero emit sites"
    assert report.is_reachable("PLATEAU_STOP")
    assert report.is_reachable("FUTILITY")
