from __future__ import annotations

import numpy as np
import pandas as pd

from backend.accuracy import p9_confirmation_floor as floor_mod
from backend.brain.v5.split_policy import generate_three_way_split
from backend.governance.operator_criterion import (
    MDE_AT_CONFIRMATION_N,
    PREREGISTERED_FLOOR,
    RAW_BASELINE,
    build_operator_criterion,
)


def _synthetic_frame(rows: int = 400) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    return pd.DataFrame({
        "f1": rng.normal(size=rows),
        "f2": rng.integers(0, 5, size=rows),
        "Class": rng.integers(0, 2, size=rows),
    })


def _imbalanced_frame(rows: int = 600, positive_rate: float = 0.15) -> pd.DataFrame:
    rng = np.random.default_rng(11)
    n_pos = int(rows * positive_rate)
    labels = np.array([1] * n_pos + [0] * (rows - n_pos))
    rng.shuffle(labels)
    return pd.DataFrame({
        "f1": rng.normal(size=rows) + labels * 0.6,
        "f2": rng.integers(0, 5, size=rows),
        "Class": labels,
    })


def test_derive_confirmation_floor_reproduces_the_pipelines_own_partition_size() -> None:
    frame = _synthetic_frame()
    result = floor_mod.derive_confirmation_floor(frame, "Class", seed=42)

    split = generate_three_way_split(frame, target_col="Class", seed=42)
    assert result["confirmation_n"] == len(split.confirmation_df)
    assert result["search_n"] == len(split.search_df)


def test_mde_at_n_is_the_superseded_worst_case_formula_kept_only_as_history() -> None:
    """Historical record of what bank-marketing's original 0.7473 registration computed --
    not used by derive_confirmation_floor, which uses mde_from_variance instead."""
    assert abs(floor_mod.mde_at_n(445) - MDE_AT_CONFIRMATION_N) < 0.001


def test_floor_is_the_probe_plus_mde_and_reports_trivial_floor_ordering() -> None:
    frame = _synthetic_frame()
    result = floor_mod.derive_confirmation_floor(frame, "Class", seed=42)
    expected = result["raw_pre_transform_baseline_mean"] + result["mde"]
    assert abs(result["threshold_value"] - expected) < 1e-9
    # metric_id is "accuracy" for this near-balanced frame, so the trivial floor is the
    # majority-class rate directly.
    assert result["metric_id"] == "accuracy"
    assert result["trivial_floor_majority_class"] == frame["Class"].value_counts(normalize=True).max()
    assert result["clears_trivial_floor"] == (result["threshold_value"] > result["trivial_floor_majority_class"])


def test_trivial_floor_is_stated_under_the_same_metric_as_the_registered_floor() -> None:
    """A constant predictor's balanced_accuracy is always exactly 0.5 -- comparing a
    balanced_accuracy floor against the majority-class RATE (an accuracy-scale number)
    would be the same accuracy-vs-balanced_accuracy mismatch this module exists to fix,
    just relocated into the ordering check."""
    frame = _imbalanced_frame()
    result = floor_mod.derive_confirmation_floor(frame, "Class", seed=42)
    assert result["metric_id"] == "balanced_accuracy"
    assert result["trivial_floor_majority_class"] == 0.5
    assert result["majority_class_rate"] > 0.5  # the accuracy-scale number differs, as expected
    assert result["clears_trivial_floor"] == (result["threshold_value"] > 0.5)


def test_near_balanced_target_uses_accuracy_and_the_observed_baseline_variance() -> None:
    frame = _synthetic_frame()
    result = floor_mod.derive_confirmation_floor(frame, "Class", seed=42)
    assert result["metric_id"] == "accuracy"
    baseline = result["raw_pre_transform_baseline_mean"]
    expected_variance = baseline * (1 - baseline) / result["confirmation_n"]
    assert abs(result["variance"] - expected_variance) < 1e-12
    # Not the superseded worst-case constant, unless the baseline happens to be ~0.5.
    worst_case_variance = 0.25 / result["confirmation_n"]
    if abs(baseline - 0.5) > 0.05:
        assert result["variance"] != worst_case_variance


def test_imbalanced_target_uses_balanced_accuracy_and_minority_driven_variance() -> None:
    frame = _imbalanced_frame()
    result = floor_mod.derive_confirmation_floor(frame, "Class", seed=42)
    assert result["metric_id"] == "balanced_accuracy"
    sens, spec = result["sensitivity_mean"], result["specificity_mean"]
    expected_variance = 0.25 * (
        sens * (1 - sens) / result["confirmation_n_pos"]
        + spec * (1 - spec) / result["confirmation_n_neg"]
    )
    assert abs(result["variance"] - expected_variance) < 1e-12
    assert result["raw_pre_transform_baseline_mean"] == result["balanced_accuracy_mean"]
    # The minority class's count, not confirmation_n, dominates the variance.
    assert result["confirmation_n_pos"] < result["confirmation_n_neg"]


def test_mde_from_variance_matches_the_z_sum_times_sqrt_relationship() -> None:
    variance = 0.01
    expected = floor_mod.Z_975_PLUS_Z_80 * (variance ** 0.5)
    assert abs(floor_mod.mde_from_variance(variance) - expected) < 1e-12


def test_build_operator_criterion_default_is_unchanged_for_existing_callers() -> None:
    criterion = build_operator_criterion(metric_id="balanced_accuracy", study_digest="abc123")
    assert criterion["threshold_value"] == PREREGISTERED_FLOOR
    assert f"raw_pre_transform_baseline={RAW_BASELINE}" in criterion["evidence_ids"]


def test_build_operator_criterion_accepts_a_per_dataset_floor() -> None:
    criterion = build_operator_criterion(
        metric_id="balanced_accuracy", study_digest="abc123",
        threshold_value=0.5123, evidence_ids=("custom-evidence",),
    )
    assert criterion["threshold_value"] == 0.5123
    assert criterion["evidence_ids"] == ("custom-evidence",)


def test_variance_for_roc_auc_hanley_mcneil() -> None:
    # Under theta = 0.50, Hanley-McNeil variance simplifies to (n_pos + n_neg + 1)/(12*n_pos*n_neg)
    n_pos, n_neg = 48, 112
    var = floor_mod.variance_for_roc_auc(0.50, n_pos, n_neg)
    expected = (n_pos + n_neg + 1) / (12.0 * n_pos * n_neg)
    assert abs(var - expected) < 1e-9


def test_derive_metric_aware_confirmation_floor_roc_auc() -> None:
    frame = _imbalanced_frame(rows=1000, positive_rate=0.30)
    res = floor_mod.derive_metric_aware_confirmation_floor(
        frame, "Class", metric_id="roc_auc", task_type="binary"
    )
    assert res["metric_id"] == "roc_auc"
    assert res["direction"] == "MAXIMIZE"
    assert res["trivial_baseline"] == 0.50
    # Expected floor should be in realistic statistical range, not 0.88
    assert 0.55 <= res["threshold_value"] <= 0.75
    assert res["threshold_value"] > 0.50


def test_derive_metric_aware_confirmation_floor_regression_rmse() -> None:
    rng = np.random.default_rng(42)
    frame = pd.DataFrame({"x": rng.normal(size=500), "target": rng.normal(loc=10.0, scale=2.0, size=500)})
    res = floor_mod.derive_metric_aware_confirmation_floor(
        frame, "target", metric_id="rmse", task_type="regression"
    )
    assert res["metric_id"] == "rmse"
    assert res["direction"] == "MINIMIZE"
    assert res["threshold_value"] < res["trivial_baseline"]

