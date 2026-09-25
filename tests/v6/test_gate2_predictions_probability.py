from __future__ import annotations

from dataclasses import replace

import pytest

from backend.automl.v6.contracts import EvaluationScope, PredictionKind
from backend.automl.v6.policies import ProbabilityPolicy
from backend.automl.v6.predictions import PredictionContext, PredictionStore
from backend.automl.v6.probability import ProbabilitySafety
from tests.v6.gate2_fixtures import prediction_block


def context() -> PredictionContext:
    return PredictionContext(
        row_ids=("r1", "r2", "r3"),
        prediction_kind=PredictionKind.PROBABILITY,
        class_order=("no", "yes"),
        evaluation_scope=EvaluationScope.SEARCH,
        partition_id="search-validation",
        fold_id="fold-0",
    )


def test_prediction_store_round_trip_preserves_indexed_lineage() -> None:
    block = prediction_block("roundtrip", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4)))
    store = PredictionStore(context())
    store.add(block)

    restored = PredictionStore.from_dict(store.to_dict())

    assert restored.digest == store.digest
    assert restored.get(block.block_id) == block
    assert restored.require_comparable((block.block_id,)) == (block,)


def test_prediction_store_rejects_incomplete_or_misaligned_evidence() -> None:
    store = PredictionStore(context())
    incomplete = prediction_block(
        "incomplete", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4)), complete=False
    )
    with pytest.raises(ValueError, match="incomplete"):
        store.add(incomplete)

    wrong_partition = replace(
        prediction_block("partition", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4))),
        partition_id="promotion",
    )
    with pytest.raises(ValueError, match="not comparable"):
        store.add(wrong_partition)


def test_prediction_store_requires_gate2_identity_and_lineage_agreement() -> None:
    block = prediction_block("identity", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4)))
    with pytest.raises(ValueError, match="identity fields"):
        PredictionStore(context()).add(replace(block, learner_id=None))
    with pytest.raises(ValueError, match="training partition disagrees"):
        PredictionStore(context()).add(
            replace(block, training_partition_digest="0" * 64)
        )


def test_probability_validation_occurs_before_optional_floor() -> None:
    invalid = prediction_block("invalid", ((0.8, 0.8), (0.3, 0.7), (0.6, 0.4)))
    safety = ProbabilitySafety(ProbabilityPolicy(numerical_floor=0.1))

    with pytest.raises(ValueError, match="sum to one"):
        safety.apply(invalid)


def test_probability_floor_is_disclosed_counted_and_renormalized() -> None:
    block = prediction_block("floor", ((1.0, 0.0), (0.01, 0.99), (0.6, 0.4)))
    result = ProbabilitySafety(ProbabilityPolicy(numerical_floor=0.05)).apply(block)

    assert result.floor_activation_count == 4
    assert result.total_probability_count == 6
    assert result.block.digest != block.digest
    assert result.block.parent_prediction_digests == (block.digest,)
    assert all(abs(sum(row) - 1.0) < 1e-12 for row in result.block.values)


def test_disabled_probability_floor_does_not_rewrite_valid_predictions() -> None:
    block = prediction_block("unchanged", ((0.8, 0.2), (0.3, 0.7), (0.6, 0.4)))
    result = ProbabilitySafety(ProbabilityPolicy()).apply(block)

    assert result.block is block
    assert result.floor_activation_count == 0
