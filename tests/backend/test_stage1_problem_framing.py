import pandas as pd
import pytest

from backend.brain.v5.problem_framing import detect_problem_framing


def test_detect_problem_framing_temporal_split():
    df = pd.DataFrame({
        "Year": [2018, 2019, 2020, 2021, 2022],
        "feature1": [1.0, 2.0, 3.0, 4.0, 5.0],
        "target": [0, 1, 0, 1, 1],
    })

    framing = detect_problem_framing(df, target_col="target")
    assert framing["split_strategy"] == "time_aware"
    assert framing["temporal_column"] == "Year"


def test_detect_problem_framing_cost_asymmetry():
    df = pd.DataFrame({
        "feature1": [1.0, 2.0, 3.0, 4.0],
        "target": [0, 1, 0, 1],
    })

    framing = detect_problem_framing(df, target_col="target", cost_ratio=5.0)
    assert framing["cost_ratio"] == 5.0
    assert framing["is_cost_asymmetric"] is True
