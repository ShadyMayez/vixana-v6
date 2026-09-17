import numpy as np
import pandas as pd
import pytest
from unittest.mock import MagicMock

from backend.brain.v5.stage1_data_council import BalanceAgent
from backend.brain.v5.data_transforms import (
    GaussianNoiseAugmenter,
    SafeSMOTENC,
    build_pipeline_steps,
)
from imblearn.pipeline import Pipeline as ImblearnPipeline


def test_balance_agent_proposes_smotenc():
    mock_brain = MagicMock()
    mock_brain.reason.return_value = {
        "evidence": [{"column": "dataset", "stat": "min_class_ratio", "value": "0.10"}],
        "claim": "Severe class imbalance detected on mixed dataset",
        "recommendation": {
            "balancing": "smotenc",
            "smote_k": 5,
            "use_class_weight": True,
        },
    }

    agent = BalanceAgent(brain=mock_brain)

    df = pd.DataFrame({
        "age": [25, 30, 45, 50, 60, 22, 28, 35, 40, 55],
        "city": ["NY", "SF", "NY", "LA", "SF", "NY", "LA", "NY", "SF", "LA"],
        "target": [0, 0, 0, 0, 0, 0, 0, 0, 1, 1],  # 8 vs 2 (min_class_ratio = 0.20)
    })

    res = agent.propose(context="Mixed dataset briefing", df=df, target_col="target")

    rec = res.get("recommendation", {})
    assert rec.get("balancing") == "smotenc"
    assert rec.get("smote_k") == 5


def test_safesmotenc_execution_and_categorical_immunity():
    # Mixed dataset with small minority class (3 samples) to test dynamic k_neighbors clamping
    df = pd.DataFrame({
        "num_feature": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 1.5, 2.5],
        "cat_feature": ["A", "B", "A", "B", "A", "B", "A", "B", "A", "B", "A", "A"],
        "target": [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1],  # 9 vs 3
    })

    plan = {
        "balancing": "smotenc",
        "smote_k": 5,  # Proposed k=5 is larger than minority count - 1 (2), so SafeSMOTENC must auto-clamp
        "scaling": "standard",
        "encoding": "ordinal",
        "missing_strategy": "median",
    }

    numeric_cols = ["num_feature"]
    categorical_cols = ["cat_feature"]

    steps = build_pipeline_steps(
        plan=plan,
        numeric_cols=numeric_cols,
        categorical_cols=categorical_cols,
        target_col="target",
        n_samples=len(df),
    )

    # Verify balancer step is SafeSMOTENC
    balancer_step = dict(steps).get("balancer")
    assert isinstance(balancer_step, SafeSMOTENC)

    pipeline = ImblearnPipeline(steps[:3])
    X = df.drop(columns=["target"])
    y = df["target"]

    X_res, y_res = pipeline.fit_resample(X, y)

    # Oversampling should balance minority class (equal counts of 0 and 1)
    assert len(X_res) > len(X)
    assert (y_res == 1).sum() == (y_res == 0).sum()


def test_gaussian_noise_augmenter_bounds_clamping_and_immunity():
    df = pd.DataFrame({
        "num_col": [10.0, 20.0, 30.0, 40.0, 50.0],
        "cat_col": ["A", "B", "A", "B", "A"],
        "_was_missing_col": [0, 1, 0, 0, 1],
    })
    y = pd.Series([0, 1, 0, 1, 0])

    augmenter = GaussianNoiseAugmenter(
        multiplier=2,
        noise_std=0.5,
        categorical_cols=["cat_col"],
    )

    X_res, y_res = augmenter.fit_resample(df, y)

    assert len(X_res) == 10  # 5 original + 5 augmented
    assert "_was_missing_col" in X_res.columns
    assert "cat_col" in X_res.columns

    # Categorical and indicator columns must remain unpolluted
    assert (X_res["_was_missing_col"].isin([0, 1])).all()
    assert (X_res["cat_col"].isin(["A", "B"])).all()

    # Continuous column must respect original min (10.0) and max (50.0) bounds
    assert X_res["num_col"].min() >= 10.0
    assert X_res["num_col"].max() <= 50.0
