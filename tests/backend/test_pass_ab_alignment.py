import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.data_transforms import (
    DataTransformExecutor,
    UnfittedTransformError,
)


def test_validation_group_statistics_replay_training_rows_only() -> None:
    train = pd.DataFrame(
        {
            "group": ["a", "a", "b", "b"],
            "score": [8.0, 12.0, 18.0, 22.0],
            "target": [0, 1, 0, 1],
        }
    )
    val = pd.DataFrame(
        {
            "group": ["a", "a", "b", "b"],
            "score": [10_000.0, 20_000.0, 30_000.0, 40_000.0],
            "target": [0, 1, 0, 1],
        }
    )

    executor = DataTransformExecutor(train, target_col="target", plan={})
    executor.engineer_features_global()
    transformed = executor.transform_validation(val)

    # Use minmax rather than z/pct: the z/pct block is currently unreachable,
    # so asserting against it would be a 0-BLIND vacuous proof.
    feature = "score_minmax_pos_by_group"
    train_min = train.groupby("group")["score"].min()
    train_max = train.groupby("group")["score"].max()
    expected = (val["score"] - val["group"].map(train_min)) / (
        val["group"].map(train_max) - val["group"].map(train_min)
    )

    # Row-identity assertion: each validation row uses only the independently
    # computed minima/maxima from its training-fold group.
    np.testing.assert_allclose(
        transformed[feature].to_numpy(), expected.to_numpy(), rtol=0.0, atol=1e-12
    )

    validation_recomputed = (
        val["score"] - val.groupby("group")["score"].transform("min")
    ) / (
        val.groupby("group")["score"].transform("max")
        - val.groupby("group")["score"].transform("min")
    )
    assert not np.allclose(
        transformed[feature].to_numpy(), validation_recomputed.to_numpy()
    )
    print(
        "negative control: training-only minmax="
        f"{transformed[feature].tolist()} validation-recomputed minmax="
        f"{validation_recomputed.tolist()}"
    )


def test_transform_validation_requires_fitted_state() -> None:
    frame = pd.DataFrame(
        {"group": ["a", "b"], "score": [1.0, 2.0], "target": [0, 1]}
    )

    with pytest.raises(UnfittedTransformError):
        DataTransformExecutor(
            frame, target_col="target", plan={}
        ).transform_validation(frame)
