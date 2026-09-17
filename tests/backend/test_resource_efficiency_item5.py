"""P9-g (resource efficiency Item 5) — dead Stage3Preparation removal + dtype reduction.

Closed test list per docs/aip/P9G_STREAMING_FOLDS_DTYPE_PRECOMMITMENT.md (corrected
2026-09-02: the eager-materialization site was Stage3Preparation.prepare_all_folds, a
dead call with zero consumers in v5_pipeline.py, not a streaming conversion of a live
fold loop). Items 1-5 gated here; item 6 (full pipeline score parity) is ungated,
reported separately.
"""
from __future__ import annotations

import inspect

import numpy as np
import pandas as pd

from backend.brain.v5.dtype_reduction import reduce_dtypes
import backend.brain.v5.v5_pipeline as v5_pipeline_module


def _pipeline_source() -> str:
    return inspect.getsource(v5_pipeline_module)


def test_stage3_preparation_call_removed_from_pipeline():
    src = _pipeline_source()
    assert "Stage3Preparation" not in src
    assert "prepare_all_folds" not in src
    assert "CanonicalDataContract" not in src


def test_stage3_run_still_receives_same_args_after_removal():
    src = _pipeline_source()
    assert "s3_df = df_processed.copy()" in src
    assert (
        "s3_result = self.stage3.run(\n"
        "            s3_df, target_col, combined_hypo, self.target_metric,\n"
        "            fold_assignments=fold_mapping, n_folds=k, task_type=task_type\n"
        "        )"
    ) in src


def test_reduce_dtypes_preserves_values():
    df = pd.DataFrame(
        {
            "small_int": np.array([1, 2, 3, -4], dtype="int64"),
            "big_int": np.array([1, 2, 3, 2**40], dtype="int64"),
            "small_float": np.array([1.5, 2.25, -3.75, 4.0], dtype="float64"),
            "label": ["a", "b", "c", "d"],
        }
    )
    out = reduce_dtypes(df)
    pd.testing.assert_series_equal(
        out["small_int"].astype("int64"), df["small_int"], check_dtype=False
    )
    pd.testing.assert_series_equal(
        out["big_int"].astype("int64"), df["big_int"], check_dtype=False
    )
    np.testing.assert_allclose(
        out["small_float"].astype("float64").to_numpy(), df["small_float"].to_numpy()
    )
    assert (out["label"] == df["label"]).all()


def test_reduce_dtypes_changes_memory_footprint():
    n = 10_000
    df = pd.DataFrame(
        {
            "small_range": np.arange(n, dtype="int64") % 100,
            "wide_float": np.linspace(0, 1, n, dtype="float64"),
        }
    )
    out = reduce_dtypes(df)
    assert out.memory_usage(deep=True).sum() < df.memory_usage(deep=True).sum()

    out_of_range = pd.DataFrame({"exceeds_int16": np.array([40000, -40000, 0], dtype="int64")})
    reduced = reduce_dtypes(out_of_range)
    assert (reduced["exceeds_int16"].astype("int64") == out_of_range["exceeds_int16"]).all()
    assert reduced["exceeds_int16"].dtype != np.int8
    assert reduced["exceeds_int16"].dtype != np.int16


def test_reduce_dtypes_applied_once_before_stage1():
    src = _pipeline_source()
    assert src.count("reduce_dtypes(") == 1
    assert "df_train_reduced = reduce_dtypes(df_train)" in src
    assert src.count("self.stage1.run(df_train_reduced,") == 2
