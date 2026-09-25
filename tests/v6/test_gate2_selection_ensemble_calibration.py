from __future__ import annotations

import math
from dataclasses import replace

import pytest

from backend.automl.v6.calibration import (
    CalibrationLineage,
    CalibrationState,
    CalibratorKind,
    ScriptedCalibrator,
)
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, MetricSpec
from backend.automl.v6.ensemble import GreedyWeightedEnsemble
from backend.automl.v6.metrics import TargetBlock, score_predictions
from backend.automl.v6.lineage import RowSetIdentity
from backend.automl.v6.policies import ShortlistPolicy
from backend.automl.v6.selection import CandidateEvidence, SelectionAuthority
from tests.v6.gate2_fixtures import binary_task, digest, prediction_block


def evidence(
    name: str,
    score: float,
    *,
    standard_error: float | None = 0.05,
    signature: tuple[float, ...] = (0.0, 0.0),
    incumbent: bool = False,
    comparable: str = "same",
) -> CandidateEvidence:
    return CandidateEvidence(
        candidate_id=name,
        learner_id=name,
        recipe_digest=digest(f"{name}-recipe"),
        prediction_block_digest=digest(f"{name}-predictions"),
        comparison_key_digest=digest(comparable),
        metric_id="log_loss",
        score=score,
        standard_error=standard_error,
        fidelity_id="full-search-fidelity",
        complexity_units=10,
        resource_units=10,
        diversity_signature=signature,
        incumbent=incumbent,
    )


def test_selection_rejects_missing_dispersion_and_noncomparable_evidence() -> None:
    shortlist = SelectionAuthority().freeze(
        candidates=(
            evidence("best", 0.20),
            evidence("no_dispersion", 0.21, standard_error=None),
            evidence("wrong_rows", 0.19, comparable="other"),
        ),
        metric=binary_task().metric,
        policy=ShortlistPolicy(),
    )

    rejected = {item.candidate_id: item.reason_code for item in shortlist.rejected}
    assert shortlist.candidate_ids == ("best",)
    assert rejected["no_dispersion"] == "MISSING_REQUIRED_DISPERSION"
    assert rejected["wrong_rows"] == "NONCOMPARABLE_EVIDENCE"


def test_selection_preserves_incumbent_and_uses_declared_diversity() -> None:
    shortlist = SelectionAuthority().freeze(
        candidates=(
            evidence("best", 0.20, signature=(0.0, 0.0)),
            evidence("second", 0.21, signature=(0.01, 0.01)),
            evidence("diverse", 0.23, signature=(10.0, 10.0)),
            evidence("incumbent", 0.24, signature=(0.02, 0.02), incumbent=True),
        ),
        metric=binary_task().metric,
        policy=ShortlistPolicy(max_distinct_pipelines=3),
    )

    assert shortlist.candidate_ids == ("best", "incumbent", "diverse")
    assert "second" not in shortlist.candidate_ids


def test_selection_obeys_metric_direction_without_metric_name_heuristics() -> None:
    maximize = MetricSpec("custom", MetricDirection.MAXIMIZE, "custom", "Custom")
    candidates = (
        replace(evidence("low", 0.2), metric_id="custom", standard_error=0.0),
        replace(evidence("high", 0.8), metric_id="custom", standard_error=0.0),
    )
    shortlist = SelectionAuthority().freeze(
        candidates=candidates,
        metric=maximize,
        policy=ShortlistPolicy(max_distinct_pipelines=1),
    )
    assert shortlist.candidate_ids == ("high",)


def test_greedy_ensemble_scores_averaged_predictions_and_beats_individuals() -> None:
    first = prediction_block(
        "a", ((0.99, 0.01), (0.01, 0.99), (0.90, 0.10)), learner_id="catboost"
    )
    second = prediction_block(
        "b", ((0.10, 0.90), (0.01, 0.99), (0.01, 0.99)), learner_id="lightgbm"
    )
    targets = TargetBlock(("r1", "r2", "r3"), ("no", "yes", "yes"))
    result = GreedyWeightedEnsemble(max_members=6).build(
        blocks=(first, second), targets=targets, metric=binary_task().metric
    )

    assert result.selection_sequence == ("pred_a", "pred_b")
    assert result.weights == (("pred_a", 0.5), ("pred_b", 0.5))
    assert result.score < result.best_individual_score
    assert result.score == pytest.approx(
        score_predictions(binary_task().metric, targets, result.prediction_block)
    )
    assert result.prediction_block.parent_prediction_digests == (
        first.digest,
        second.digest,
    )


@pytest.mark.parametrize(
    "kind,parameters",
    [
        (CalibratorKind.IDENTITY, ()),
        (CalibratorKind.TEMPERATURE, (("temperature", 2.0),)),
        (CalibratorKind.BINARY_SIGMOID, (("slope", 0.8), ("intercept", 0.1))),
    ],
)
def test_scripted_calibration_candidates_are_complete_and_lineaged(
    kind: CalibratorKind,
    parameters: tuple[tuple[str, float], ...],
) -> None:
    block = prediction_block("calibration", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4)))
    state = CalibrationState(
        calibration_id=f"calibration_{kind.value.lower()}",
        kind=kind,
        parameters=parameters,
        lineage=CalibrationLineage(
            training_membership_digest=digest("calibration-training"),
            evaluated_rows=RowSetIdentity.from_rows(block.row_ids),
            calibrator_exclusion_evidence=None,
            cross_fitted=False,
        ),
        source_prediction_digest=block.digest,
    )
    result = ScriptedCalibrator().apply(block, state)

    assert result.is_complete
    assert result.parent_prediction_digests == (block.digest,)
    assert result.fit_lineage.configuration_digest == state.digest
    assert all(math.isclose(sum(row), 1.0) for row in result.values)
