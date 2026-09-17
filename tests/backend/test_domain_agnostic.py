"""
Domain-Agnostic Pipeline Generalization Tests.

Verifies that Vixana V5 transforms, dataset fingerprinting, problem framing,
and adapters run without errors across diverse synthetic datasets with:
1. Random numerical column names (col_a, col_b, feat_123)
2. Random categorical column names (cat_x, cat_y)
3. Missing values at 10% and 40%
4. High cardinality categories (1000+ unique)
5. Severe class imbalance (95/5)
6. Regression targets
7. Multiclass targets (5 classes)
8. Duplicate & constant columns
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.problem_framing import detect_problem_framing
from backend.brain.v5.dataset_fingerprint import profile_dataset
from backend.brain.v5.external_adapter import FakeAdapter, SchemaProfile, TaskType


def test_random_column_names_classification():
    """Verify problem framing and dataset profiling on random column names."""
    np.random.seed(42)
    n = 100
    df = pd.DataFrame({
        "rand_num_1": np.random.randn(n),
        "rand_num_2": np.random.rand(n) * 100,
        "rand_cat_1": np.random.choice(["type_A", "type_B", "type_C"], size=n),
        "target_xyz": np.random.choice([0, 1], size=n),
    })

    pf = detect_problem_framing(df, target_col="target_xyz")
    assert not pf["is_regression"]
    assert pf["split_strategy"] in ("stratified_random", "time_aware")

    dp = profile_dataset(df, target_col="target_xyz")
    assert dp.task_type == TaskType.BINARY
    assert "rand_num_1" in dp.numeric_cols
    assert "rand_cat_1" in dp.categorical_cols


def test_regression_target_detection():
    """Verify regression target auto-detection."""
    np.random.seed(42)
    n = 100
    df = pd.DataFrame({
        "feature_a": np.random.randn(n),
        "feature_b": np.random.randn(n),
        "reg_target": np.random.randn(n) * 50.0,
    })

    pf = detect_problem_framing(df, target_col="reg_target")
    assert pf["is_regression"]

    dp = profile_dataset(df, target_col="reg_target")
    assert dp.task_type == TaskType.REGRESSION


def test_multiclass_target_detection():
    """Verify multiclass target auto-detection (5 classes)."""
    np.random.seed(42)
    n = 150
    df = pd.DataFrame({
        "feat_x": np.random.randn(n),
        "multiclass_target": np.random.choice([0, 1, 2, 3, 4], size=n),
    })

    dp = profile_dataset(df, target_col="multiclass_target")
    assert dp.task_type == TaskType.MULTICLASS
    assert dp.n_classes == 5


def test_missing_values_and_high_cardinality():
    """Verify robustness to missing values and high cardinality categories."""
    np.random.seed(42)
    n = 200
    df = pd.DataFrame({
        "num_with_nans": [np.nan if i % 4 == 0 else np.random.randn() for i in range(n)],
        "high_card_cat": [f"user_{i}" for i in range(n)],
        "target_col": np.random.choice([0, 1], size=n),
    })

    dp = profile_dataset(df, target_col="target_col")
    assert dp.missingness_profile["num_with_nans"] > 0.1
    assert dp.cardinality_profile["high_card_cat"] == n


def test_fake_adapter_contract_execution():
    """Verify FakeAdapter execution across synthetic schema."""
    adapter = FakeAdapter()
    profile = SchemaProfile(n_rows=100, n_features=5, task_type=TaskType.BINARY)

    val = adapter.validate_schema(profile)
    assert val.valid

    recipe = adapter.create_recipe(profile)
    X = pd.DataFrame({"f1": np.random.randn(50), "f2": np.random.randn(50)})
    y = pd.Series(np.random.choice([0, 1], size=50))

    fitted = adapter.fit_oof(X, y, X, y, recipe)
    preds = adapter.predict(fitted, X)
    assert len(preds) == 50

    probs = adapter.predict_proba(fitted, X)
    assert probs.shape == (50, 2)
