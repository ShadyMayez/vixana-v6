import logging

import numpy as np
import pandas as pd

from backend.brain.v5.data_transforms import DataTransformExecutor


def test_group_rank_features_are_reachable_and_replay_training_statistics(caplog) -> None:
    """Pct/z synthesis must run on the normal path and replay train-only state."""
    train = pd.DataFrame(
        {
            "Position": ["QB", "QB", "WR", "WR"],
            "Weight": [200.0, 220.0, 180.0, 190.0],
            "target": [0, 1, 0, 1],
        }
    )
    val = pd.DataFrame(
        {
            "Position": ["QB", "QB", "WR", "WR"],
            "Weight": [10_000.0, 20_000.0, 30_000.0, 40_000.0],
            "target": [0, 1, 0, 1],
        }
    )

    caplog.set_level(logging.WARNING, logger="backend.brain.v5.data_transforms")
    executor = DataTransformExecutor(train, target_col="target", plan={})
    fitted = executor.engineer_features_global()

    pct_feature = "Weight_pct_by_Position"
    z_feature = "Weight_z_by_Position"
    assert pct_feature in fitted.columns
    assert z_feature in fitted.columns
    assert "Non-fatal error during group min-max synthesis" not in caplog.text

    transformed = executor.transform_validation(val)
    assert list(transformed.columns) == executor.fitted_feature_names_

    grouped_train = train.groupby("Position")["Weight"]
    expected_z = (val["Weight"] - val["Position"].map(grouped_train.mean())) / val[
        "Position"
    ].map(grouped_train.std().replace(0.0, 1.0))
    expected_pct = val.apply(
        lambda row: np.searchsorted(
            np.sort(grouped_train.get_group(row["Position"]).to_numpy()),
            row["Weight"],
            side="right",
        )
        / len(grouped_train.get_group(row["Position"])),
        axis=1,
    )

    np.testing.assert_allclose(
        transformed[z_feature].to_numpy(), expected_z.to_numpy(), rtol=0.0, atol=1e-12
    )
    np.testing.assert_allclose(
        transformed[pct_feature].to_numpy(), expected_pct.to_numpy(), rtol=0.0, atol=1e-12
    )

    validation_z = (val["Weight"] - val.groupby("Position")["Weight"].transform("mean")) / val.groupby(
        "Position"
    )["Weight"].transform("std").replace(0.0, 1.0)
    validation_pct = val.groupby("Position")["Weight"].transform(lambda values: values.rank(pct=True))
    assert not np.allclose(transformed[z_feature].to_numpy(), validation_z.to_numpy())
    assert not np.allclose(transformed[pct_feature].to_numpy(), validation_pct.to_numpy())
