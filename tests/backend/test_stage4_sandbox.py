"""
test_stage4_sandbox.py — Unit tests for Stage 4 Sandboxed Subprocess Executor.
"""

from __future__ import annotations

import pandas as pd
from backend.brain.v5.sandbox_executor import execute_candidate_in_sandbox


def test_sandbox_executor_runs_valid_feature_code() -> None:
    df = pd.DataFrame({
        "col_a": [10.0, 20.0, 30.0, 40.0],
        "col_b": [2.0, 4.0, 5.0, 10.0],
        "target": [0, 1, 0, 1],
    })

    code = """
def custom_feature(df):
    return df['col_a'] / df['col_b']
"""

    ok, series, err = execute_candidate_in_sandbox(code, df, target_col="target", timeout_sec=5.0)

    assert ok is True
    assert err is None
    assert series is not None
    assert len(series) == 4
    assert list(series.values) == [5.0, 5.0, 6.0, 4.0]


def test_sandbox_executor_fails_on_length_mismatch() -> None:
    df = pd.DataFrame({
        "col_a": [1.0, 2.0, 3.0],
        "target": [0, 1, 0],
    })

    code = """
def custom_feature(df):
    return pd.Series([1.0, 2.0])  # Length 2 instead of 3
"""

    ok, series, err = execute_candidate_in_sandbox(code, df, target_col="target", timeout_sec=5.0)

    assert ok is False
    assert series is None
    assert "Output length mismatch" in err or "expected 3" in err


def test_sandbox_executor_fails_on_runtime_exception() -> None:
    df = pd.DataFrame({
        "col_a": [1.0, 2.0, 3.0],
        "target": [0, 1, 0],
    })

    code = """
def custom_feature(df):
    return df['non_existent_column'] + 1
"""

    ok, series, err = execute_candidate_in_sandbox(code, df, target_col="target", timeout_sec=5.0)

    assert ok is False
    assert series is None
    assert "non_existent_column" in err or "KeyError" in err
