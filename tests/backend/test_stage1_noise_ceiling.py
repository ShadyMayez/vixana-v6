import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.noise_ceiling import estimate_near_duplicate_noise_ceiling


def test_noise_ceiling_clean_classification():
    # Synthetic clean dataset: identical features always have identical labels
    df = pd.DataFrame({
        "feature1": [1.0, 1.01, 10.0, 10.02, 50.0, 50.01],
        "feature2": [2.0, 2.01, 20.0, 20.01, 100.0, 100.02],
        "target": [1, 1, 0, 0, 1, 1],
    })

    res = estimate_near_duplicate_noise_ceiling(df, target_col="target", k_neighbors=2, distance_threshold_quantile=0.50)
    assert res["conflicting_pairs_count"] == 0
    assert res["label_conflict_rate"] == 0.0
    assert res["noise_ceiling_estimate"] == 1.0
    assert res["noise_ceiling_type"] == "accuracy"


def test_noise_ceiling_noisy_conflicting_classification():
    # Similar-but-distinct rows can disagree locally, but that disagreement is
    # not a mathematical ceiling on the whole dataset.
    df = pd.DataFrame({
        "feature1": [1.0, 1.0001, 1.0002, 10.0, 10.0001, 10.0002],
        "feature2": [2.0, 2.0001, 2.0002, 20.0, 20.0001, 20.0002],
        "target": [1, 0, 1, 0, 1, 0],
    })

    res = estimate_near_duplicate_noise_ceiling(df, target_col="target", k_neighbors=2, distance_threshold_quantile=0.50)
    assert res["conflicting_pairs_count"] > 0
    assert res["label_conflict_rate"] > 0.0
    assert res["noise_ceiling_estimate"] == 1.0
    assert res["is_actionable_ceiling"] is False
    assert res["near_neighbor_conflict_is_informational"] is True


def test_exact_duplicate_conflicts_create_an_actionable_reference():
    df = pd.DataFrame({
        "feature1": [1.0, 1.0, 2.0, 3.0, 4.0, 5.0],
        "feature2": [4.0, 4.0, 5.0, 6.0, 7.0, 8.0],
        "target": [0, 1, 1, 0, 1, 0],
    })

    res = estimate_near_duplicate_noise_ceiling(df, target_col="target", k_neighbors=2)

    assert res["exact_conflicting_groups_count"] == 1
    assert res["is_actionable_ceiling"] is True
    assert res["noise_ceiling_estimate"] == 0.8333


def test_noise_ceiling_regression():
    # Regression continuous target
    df = pd.DataFrame({
        "feature1": [1.0, 1.01, 10.0, 10.02, 50.0, 50.01],
        "feature2": [2.0, 2.01, 20.0, 20.01, 100.0, 100.02],
        "target": [10.5, 10.7, 50.2, 50.1, 100.0, 100.3],
    })

    res = estimate_near_duplicate_noise_ceiling(df, target_col="target", k_neighbors=2, distance_threshold_quantile=0.50)
    assert res["noise_ceiling_type"] == "rmse"
    assert res["noise_ceiling_estimate"] >= 0.0
