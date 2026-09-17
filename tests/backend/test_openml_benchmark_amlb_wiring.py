from __future__ import annotations
import numpy as np
import pandas as pd
import pytest

from backend.benchmark.aml_benchmark_contract import BENCHMARK_19_SUITE, AMLBTaskSpec, evaluate_canonical_metric
from scripts.run_openml_benchmark import (
    BENCHMARK_SUITE,
    derive_preregistered_confirmation_floor,
    fetch_openml_task_splits,
    format_amlb_score,
)


def test_benchmark_suite_size_and_specs() -> None:
    """Ensure exactly 19 datasets are configured and match AMLBTaskSpec."""
    assert len(BENCHMARK_SUITE) == 19
    assert len(BENCHMARK_19_SUITE) == 19

    # Verify task types distribution: 7 binary, 6 multiclass, 6 regression
    binary_tasks = [t for t in BENCHMARK_19_SUITE if t.task_type == "binary"]
    multiclass_tasks = [t for t in BENCHMARK_19_SUITE if t.task_type == "multiclass"]
    regression_tasks = [t for t in BENCHMARK_19_SUITE if t.task_type == "regression"]

    assert len(binary_tasks) == 7
    assert len(multiclass_tasks) == 6
    assert len(regression_tasks) == 6

    # Verify canonical metric assignments
    for task in binary_tasks:
        assert task.canonical_metric == "roc_auc"
    for task in multiclass_tasks:
        assert task.canonical_metric == "log_loss"
    for task in regression_tasks:
        assert task.canonical_metric == "rmse"


def test_format_amlb_score() -> None:
    """Verify format_amlb_score renders standard mean(std) format matching paper."""
    assert format_amlb_score(0.7962, 0.0412, "roc_auc") == "0.796(0.041)"
    assert format_amlb_score(0.0612, 0.0194, "log_loss") == "0.061(0.019)"
    assert format_amlb_score(21.4, 0.87, "rmse") == "21.40(0.87)"
    assert format_amlb_score(None, None, "roc_auc") == "-"


def test_task_splits_fallback() -> None:
    """Verify split loader creates 10 disjoint folds deterministically."""
    df = pd.DataFrame({
        "feat1": list(range(100)),
        "target": [0, 1] * 50,
    })
    spec = AMLBTaskSpec(
        name="test_task",
        openml_task_id=None,
        openml_dataset_id=999,
        target_column="target",
        task_type="binary",
        canonical_metric="roc_auc",
        n_folds=10,
        seed=42,
    )
    splits = fetch_openml_task_splits(spec, df)
    assert len(splits) == 10
    for fold_str, fold_data in splits.items():
        assert len(fold_data["train"]) == 90
        assert len(fold_data["test"]) == 10
        # Ensure disjoint train and test
        assert set(fold_data["train"]).isdisjoint(set(fold_data["test"]))


def test_preregistered_floors() -> None:
    """Verify confirmation floors derive for all 3 task types."""
    df_bin = pd.DataFrame({"target": [0, 1] * 50, "x": range(100)})
    floor_bin = derive_preregistered_confirmation_floor(df_bin, "target", "binary", "roc_auc")
    assert 0.5 <= floor_bin <= 1.0

    df_mc = pd.DataFrame({"target": [0, 1, 2] * 33, "x": range(99)})
    floor_mc = derive_preregistered_confirmation_floor(df_mc, "target", "multiclass", "log_loss")
    assert floor_mc > 0.0

    df_reg = pd.DataFrame({"target": [float(i) for i in range(100)], "x": range(100)})
    floor_reg = derive_preregistered_confirmation_floor(df_reg, "target", "regression", "rmse")
    assert floor_reg > 0.0
