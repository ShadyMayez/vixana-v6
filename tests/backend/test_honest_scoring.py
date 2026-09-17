"""Benchmark scoring: selection and estimation may not share a partition.

HS-1 is the contract enforced. HS-3 is the one that matters structurally: the scoring
function takes ONE candidate and has no argument through which a set could be passed, so
max-over-candidates is unavailable rather than merely discouraged.

HS-5 is the defect that made a crash indistinguishable from a useless model.
"""
from __future__ import annotations

import numpy as np
import pytest

from backend.benchmark import honest_scoring as HS


class _Inconclusive(Exception):
    """Stands in for ConfirmationFailedError."""


def test_hs1_overlapping_selection_and_estimation_rows_are_refused() -> None:
    with pytest.raises(HS.SelectionEstimationOverlap, match="winner's-curse"):
        HS.assert_disjoint(["r1", "r2", "r3"], ["r3", "r4"])


def test_hs2_disjoint_partitions_pass_and_equal_sizes_are_not_enough() -> None:
    HS.assert_disjoint(["r1", "r2"], ["r3", "r4"])
    with pytest.raises(HS.SelectionEstimationOverlap):
        HS.assert_disjoint(["r1", "r2"], ["r1", "r2"])  # same size, total overlap


def test_hs3_the_scorer_cannot_take_a_set_of_candidates() -> None:
    """STRUCTURAL. There is no argument through which max-over-candidates could be
    computed, so the original defect is unavailable rather than discouraged."""
    import inspect

    params = list(inspect.signature(HS.score_candidate_out_of_fold).parameters)
    assert params == ["fit_predict", "truth", "folds", "metric"]
    assert not any("candidates" in p for p in params)


def test_hs4_out_of_fold_scoring_covers_every_row_exactly_once() -> None:
    y = [0, 1] * 10
    folds = [(list(range(10, 20)), list(range(0, 10))),
             (list(range(0, 10)), list(range(10, 20)))]
    seen: list[int] = []

    def fit_predict(train, valid):
        seen.extend(valid)
        return [float(y[i]) for i in valid]

    score = HS.score_candidate_out_of_fold(
        fit_predict, y, folds, lambda t, p: float(np.mean(np.asarray(t) == np.round(p)))
    )
    assert score == pytest.approx(1.0)
    assert sorted(seen) == list(range(20))


def test_hs4b_a_row_never_scored_out_of_fold_is_refused() -> None:
    y = [0, 1] * 10
    partial = [(list(range(10, 20)), list(range(0, 5)))]  # rows 5-19 never scored
    with pytest.raises(HS.ScoringError, match="never scored out-of-fold"):
        HS.score_candidate_out_of_fold(
            lambda train, valid: [0.0] * len(valid), y, partial, lambda t, p: 0.0
        )


def test_hs5_a_crashed_seed_is_a_recorded_failure_not_a_zero() -> None:
    """THE DEFECT. `seed_acc_scores.append(0.0)` made a crash look like a bad model."""
    def explode(seed):
        raise RuntimeError("fit blew up")

    result = HS.run_seed(3, explode)
    assert result.outcome is HS.SeedOutcome.CRASHED
    assert result.score is None
    assert "fit blew up" in result.detail


def test_hs6_a_non_score_cannot_carry_a_number() -> None:
    """Enforced at construction, so a crash cannot be smuggled in as a value."""
    with pytest.raises(HS.ScoringError, match="how a crash became 0.0"):
        HS.SeedResult(1, HS.SeedOutcome.CRASHED, 0.0)


def test_hs7_inconclusive_is_distinct_from_crashed() -> None:
    """'the criterion could not be evaluated' and 'the fit raised' are different
    statements. `except ConfirmationFailedError: pass` erased the difference."""
    def inconclusive(seed):
        raise _Inconclusive("CONFIRMATION_UNCOMPUTABLE")

    result = HS.run_seed(1, inconclusive, inconclusive_exceptions=(_Inconclusive,))
    assert result.outcome is HS.SeedOutcome.INCONCLUSIVE
    assert "CONFIRMATION_UNCOMPUTABLE" in result.detail


def test_hs8_a_non_finite_score_is_a_crash_not_a_score() -> None:
    assert HS.run_seed(1, lambda s: float("nan")).outcome is HS.SeedOutcome.CRASHED
    assert HS.run_seed(1, lambda s: float("-inf")).outcome is HS.SeedOutcome.CRASHED


def test_hs9_crashed_seeds_are_excluded_from_the_aggregate() -> None:
    seeds = (HS.SeedResult(1, HS.SeedOutcome.SCORED, 0.70),
             HS.SeedResult(2, HS.SeedOutcome.CRASHED, None, "boom"),
             HS.SeedResult(3, HS.SeedOutcome.SCORED, 0.74))
    score = HS.DatasetScore("d", "roc_auc", seeds)
    assert score.mean == pytest.approx(0.72)   # NOT (0.70+0+0.74)/3 = 0.48
    assert score.n_scored == 2 and score.n_crashed == 1


def test_hs10_a_dataset_where_everything_crashed_reports_no_score() -> None:
    """Not 0.0. A mean over zero scores is not an estimate of anything."""
    seeds = tuple(HS.SeedResult(i, HS.SeedOutcome.CRASHED, None, "x") for i in range(3))
    score = HS.DatasetScore("d", "roc_auc", seeds)
    assert score.mean is None
    assert score.to_dict()["no_score_reason"]


def test_hs11_the_aggregate_reports_what_it_was_computed_over() -> None:
    seeds = (HS.SeedResult(1, HS.SeedOutcome.SCORED, 0.70),
             HS.SeedResult(2, HS.SeedOutcome.INCONCLUSIVE, None, "x"))
    payload = HS.DatasetScore("d", "roc_auc", seeds).to_dict()
    for key in ("n_seeds_scored", "n_seeds_crashed", "n_seeds_inconclusive", "sd"):
        assert key in payload
    assert payload["n_seeds_scored"] == 1 and payload["n_seeds_inconclusive"] == 1


def test_hs12_supersession_covers_all_nineteen_not_seven() -> None:
    """The twelve with correct data had an incorrect statistic. Independently
    disqualifying."""
    out = HS.supersede_previous_report({f"d{i}": {"auc": 0.5} for i in range(19)})
    assert out["superseded"] is True
    assert out["n_superseded"] == 19
    assert "winner's-curse" in out["reason"]
    assert "twelve" in out["reason"]
