"""
T-072: physics composite features and physics_unit_policy must take their columns from
plan config (`physics_columns`), never by guessing from DataFrame column spelling.
Same class, same ruling as T-070 (GroupStatTransformer's `group_col`/`residual_predictor_cols`).
"""
import pandas as pd
from backend.brain.v5.data_transforms import DataTransformExecutor


def _guessable_df():
    # Column names that satisfy the OLD normalized/substring match on purpose.
    return pd.DataFrame({
        "_row_id": list(range(6)),
        "_exclude_from_oof": [False] * 6,
        "Height": [72.0, 70.0, 74.0, 71.0, 73.0, 69.0],
        "Weight": [210.0, 195.0, 230.0, 205.0, 220.0, 190.0],
        "40yd": [4.5, 4.6, 4.7, 4.55, 4.65, 4.8],
        "Vertical": [35.0, 33.0, 37.0, 34.0, 36.0, 32.0],
        "Broad": [120.0, 115.0, 125.0, 118.0, 122.0, 112.0],
        "Bench": [20, 18, 22, 19, 21, 17],
        "Drafted": [1, 0, 1, 0, 1, 0],
    })


def _unguessable_df():
    # Same values, columns renamed so no normalized/substring match on "height"/"weight"/etc.
    return pd.DataFrame({
        "_row_id": list(range(6)),
        "_exclude_from_oof": [False] * 6,
        "Ht_cm": [72.0, 70.0, 74.0, 71.0, 73.0, 69.0],
        "Wt_kg": [210.0, 195.0, 230.0, 205.0, 220.0, 190.0],
        "Sprint40": [4.5, 4.6, 4.7, 4.55, 4.65, 4.8],
        "VertJump": [35.0, 33.0, 37.0, 34.0, 36.0, 32.0],
        "BroadJ": [120.0, 115.0, 125.0, 118.0, 122.0, 112.0],
        "BenchR": [20, 18, 22, 19, 21, 17],
        "Drafted": [1, 0, 1, 0, 1, 0],
    })


COMPOSITE_COLS = [
    "composite_explosiveness_index",
    "composite_momentum_index",
    "composite_strength_density",
]


def test_composite_features_absent_without_config():
    df = _guessable_df()
    executor = DataTransformExecutor(df, target_col="Drafted", plan={})
    out = executor.engineer_features_global()
    for col in COMPOSITE_COLS:
        assert col not in out.columns, (
            f"{col} appeared without plan.physics_columns — selection is still guessing "
            f"from column spelling, not sourced from config."
        )


def test_composite_features_present_from_config():
    df = _unguessable_df()
    plan = {
        "physics_columns": {
            "height": "Ht_cm",
            "weight": "Wt_kg",
            "sprint_time": "Sprint40",
            "vertical": "VertJump",
            "broad": "BroadJ",
            "bench": "BenchR",
        }
    }
    executor = DataTransformExecutor(df, target_col="Drafted", plan=plan)
    out = executor.engineer_features_global()
    for col in COMPOSITE_COLS:
        assert col in out.columns, f"{col} missing even though plan.physics_columns named its inputs explicitly."

    eps = 1e-6
    row = 0
    expected_explosiveness = (df["VertJump"][row] * df["BroadJ"][row]) / (df["Sprint40"][row] ** 2 + eps)
    expected_momentum = df["Wt_kg"][row] / (df["Sprint40"][row] + eps)
    expected_strength = df["BenchR"][row] / (df["Ht_cm"][row] * df["Wt_kg"][row] + eps)
    assert out["composite_explosiveness_index"].iloc[row] == expected_explosiveness
    assert out["composite_momentum_index"].iloc[row] == expected_momentum
    assert out["composite_strength_density"].iloc[row] == expected_strength


def test_unit_policy_absent_without_config():
    df = _guessable_df()
    executor = DataTransformExecutor(df, target_col="Drafted", plan={})
    state = executor._capture_fitted_transform_state(df)
    assert state["physics_unit_policy"] == {}, (
        "physics_unit_policy was populated without plan.physics_columns — still substring-matching "
        "fit_input's own column names."
    )


def test_unit_policy_present_from_config():
    df = _unguessable_df()
    plan = {"physics_columns": {"height": "Ht_cm", "weight": "Wt_kg"}}
    executor = DataTransformExecutor(df, target_col="Drafted", plan=plan)
    state = executor._capture_fitted_transform_state(df)
    assert state["physics_unit_policy"] == {
        "height_in_inches": bool(df["Ht_cm"].mean() > 10),
        "weight_in_pounds": bool(df["Wt_kg"].mean() > 50),
    }
