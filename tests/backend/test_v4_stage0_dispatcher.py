from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from types import SimpleNamespace

from backend.brain.v4.domain_feature_engineer import engineer_combine_features
from backend.brain.v4.experiment import Experiment, ExperimentResult, ExperimentSource, V4RunState
from backend.brain.v4.experiment_templates import get_stage0_baseline_templates, get_template
from backend.brain.v4.preprocessing_dispatcher import V4PreprocessingDispatcher, build_legacy_shared_features
from backend.brain.v4.quick_baseline import QuickBaseline
from backend.brain.v4.v4_pipeline import V4Pipeline


def _sports_goal_loop_frames() -> tuple[pd.DataFrame, pd.Series, pd.DataFrame, pd.Series]:
    X_train_raw = pd.DataFrame(
        {
            "Position": ["WR", "WR", "RB", "RB", "TE", "TE", "WR", "RB", "LB", "LB"],
            "Position_Type": ["offense", "offense", "offense", "offense", "offense", "offense", "offense", "offense", "defense", "defense"],
            "Player_Type": ["speed", "speed", "power", "power", "hybrid", "hybrid", "speed", "power", "power", "power"],
            "Sprint_40yd": [4.39, 4.42, 4.55, 4.58, 4.70, 4.74, 4.41, 4.53, 4.63, 4.65],
            "Vertical_Jump": [38, 37, 34, 33, 35, 34, 39, 32, 33, 32],
            "Weight": [188, 191, 214, 220, 245, 251, 186, 218, 235, 238],
            "drills_completed": [3, 3, 3, 2, 2, 1, 3, 2, 2, 2],
            "drill_completion_rate": [1.0, 1.0, 1.0, 0.67, 0.67, 0.33, 1.0, 0.67, 0.67, 0.67],
        }
    )
    y_train = pd.Series([1, 1, 0, 0, 1, 0, 1, 0, 0, 0])
    X_val_raw = pd.DataFrame(
        {
            "Position": ["WR", "RB", "TE", "LB", "WR", "RB"],
            "Position_Type": ["offense", "offense", "offense", "defense", "offense", "offense"],
            "Player_Type": ["speed", "power", "hybrid", "power", "speed", "power"],
            "Sprint_40yd": [4.44, 4.60, 4.69, 4.66, 4.38, 4.56],
            "Vertical_Jump": [36, 31, 33, 32, 40, 34],
            "Weight": [190, 222, 248, 240, 184, 219],
            "drills_completed": [3, 2, 2, 2, 3, 3],
            "drill_completion_rate": [1.0, 0.67, 0.67, 0.67, 1.0, 1.0],
        }
    )
    y_val = pd.Series([1, 0, 0, 0, 1, 0])
    return X_train_raw, y_train, X_val_raw, y_val


def test_raw_cleaning_happens_before_split_and_dispatcher_fits_on_train_only() -> None:
    df = pd.DataFrame(
        {
            "row_id": [10, 11, 12, 13, 14, 15],
            "leak_col": [100, 101, 102, 103, 104, 105],
            "city": ["cairo", "giza", "alex", "cairo", "luxor", "aswan"],
            "value": [1.0, 2.0, np.nan, 4.0, 5.0, 6.0],
            "target": [0, 1, 0, 1, 0, 1],
        }
    )
    pipeline = V4Pipeline(max_rounds=1)
    X_raw, _ = pipeline._prepare_data(
        df,
        "target",
        clues={
            "column_policy": {"id_like_columns": ["row_id"]},
            "leakage_suspects": ["leak_col: suspicious correlation"],
        },
        task_type="classification",
    )

    assert list(X_raw.columns) == ["city", "value"]

    dispatcher = V4PreprocessingDispatcher(
        X_raw.iloc[:4].reset_index(drop=True),
        X_raw.iloc[4:].reset_index(drop=True),
        {"high_cardinality_cols": []},
    )
    linear_branch = dispatcher.get("linear_safe")

    assert "city_luxor" not in linear_branch.X_train.columns
    assert "city_luxor" not in linear_branch.X_val.columns
    assert "city_aswan" not in linear_branch.X_val.columns
    assert linear_branch.X_val.shape[1] == linear_branch.X_train.shape[1]


def test_linear_safe_does_not_emit_raw_count_features_and_scales_numeric() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "age": [10.0, np.nan, 30.0, 50.0, 70.0],
                "zip": ["a", "b", "c", "d", "e"],
            }
        ),
        pd.DataFrame(
            {
                "age": [20.0, np.nan],
                "zip": ["a", "z"],
            }
        ),
        {"high_cardinality_cols": ["zip"]},
    )

    branch = dispatcher.get("linear_safe")

    assert not any(col.endswith("__count") for col in branch.X_train.columns)
    assert "zip__freq" in branch.X_train.columns
    assert "zip__is_rare" in branch.X_train.columns
    assert branch.X_train["age"].isna().sum() == 0
    assert abs(float(branch.X_train["age"].mean())) < 1e-9
    assert branch.X_val["age"].isna().sum() == 0


def test_count_safe_tree_emits_high_cardinality_features() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "score": [1.0, np.nan, 2.0, 3.0],
                "team": ["a", "b", "c", "d"],
            }
        ),
        pd.DataFrame(
            {
                "score": [4.0, 5.0],
                "team": ["a", "z"],
            }
        ),
        {"high_cardinality_cols": ["team"]},
    )

    branch = dispatcher.get("count_safe_tree")

    assert "team__freq" in branch.X_train.columns
    assert "team__count" in branch.X_train.columns
    assert "team__is_rare" in branch.X_train.columns
    assert branch.X_train.isna().sum().sum() == 0
    assert branch.X_val.isna().sum().sum() == 0


def test_legacy_shared_uses_train_only_high_cardinality_statistics() -> None:
    X_train, X_val = build_legacy_shared_features(
        pd.DataFrame(
            {
                "score": [1.0, 2.0, 3.0, 4.0],
                "school": ["A", "A", "B", "C"],
            }
        ),
        pd.DataFrame(
            {
                "score": [5.0, 6.0],
                "school": ["A", "Z"],
            }
        ),
        {"high_cardinality_cols": ["school"]},
    )

    assert list(X_train["school__count"]) == [2.0, 2.0, 1.0, 1.0]
    assert list(X_train["school__freq"]) == [0.5, 0.5, 0.25, 0.25]
    assert float(X_val.loc[1, "school__count"]) == 0.0
    assert float(X_val.loc[1, "school__freq"]) == 0.0
    assert float(X_val.loc[1, "school__is_rare"]) == 1.0


def test_native_categorical_hgb_preserves_categories_and_nans() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "amount": [1.0, np.nan, 3.0],
                "club": ["red", "blue", None],
            }
        ),
        pd.DataFrame(
            {
                "amount": [np.nan, 5.0],
                "club": ["red", "green"],
            }
        ),
        {"high_cardinality_cols": []},
    )

    branch = dispatcher.get("native_categorical_hgb")

    assert str(branch.X_train["club"].dtype) == "category"
    assert str(branch.X_val["club"].dtype) == "category"
    assert branch.X_train["amount"].isna().sum() == 1
    assert branch.X_val["amount"].isna().sum() == 1


def test_same_raw_split_produces_different_branch_feature_spaces() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "age": [20.0, np.nan, 40.0, 60.0],
                "team": ["a", "b", "c", "d"],
            }
        ),
        pd.DataFrame(
            {
                "age": [30.0, 50.0],
                "team": ["a", "z"],
            }
        ),
        {"high_cardinality_cols": ["team"]},
    )

    linear_branch = dispatcher.get("linear_safe")
    tree_branch = dispatcher.get("count_safe_tree")

    assert set(linear_branch.X_train.columns) != set(tree_branch.X_train.columns)
    assert "team__count" not in linear_branch.X_train.columns
    assert "team__count" in tree_branch.X_train.columns


def test_target_encoder_branch_is_fit_on_train_only() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "score": [10.0, 20.0, 30.0, 40.0, np.nan],
                "school": ["a", "b", "c", "a", "b"],
            }
        ),
        pd.DataFrame(
            {
                "score": [15.0, 25.0],
                "school": ["a", "z"],
            }
        ),
        {"high_cardinality_cols": ["school"]},
        y_train=pd.Series([0, 1, 1, 0, 1]),
    )

    branch = dispatcher.get("target_encoder_linear_safe")

    assert "school__target" in branch.X_train.columns
    assert "school__target" in branch.X_val.columns
    assert "school__count" not in branch.X_train.columns
    assert branch.X_train.isna().sum().sum() == 0
    assert branch.X_val.isna().sum().sum() == 0
    assert branch.X_train.shape[1] == branch.X_val.shape[1]


def test_robust_linear_safe_uses_outlier_resistant_scaling() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "income": [10.0, 12.0, 13.0, 14.0, 5000.0],
                "team": ["a", "b", "a", "c", "d"],
            }
        ),
        pd.DataFrame(
            {
                "income": [11.0, 6000.0],
                "team": ["a", "z"],
            }
        ),
        {"high_cardinality_cols": []},
    )

    branch = dispatcher.get("robust_linear_safe")

    assert "team_a" in branch.X_train.columns
    assert branch.X_train["income"].isna().sum() == 0
    assert branch.metadata["scaler"] == "robust"


def test_quantile_target_encoder_linear_safe_is_split_aware() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "score": [5.0, 10.0, 15.0, 20.0, 25.0],
                "school": ["a", "b", "c", "a", "b"],
            }
        ),
        pd.DataFrame(
            {
                "score": [7.0, 30.0],
                "school": ["a", "z"],
            }
        ),
        {"high_cardinality_cols": ["school"]},
        y_train=pd.Series([0, 1, 1, 0, 1]),
    )

    branch = dispatcher.get("quantile_target_encoder_linear_safe")

    assert "school__target" in branch.X_train.columns
    assert branch.metadata["scaler"] == "quantile"
    assert branch.X_train.isna().sum().sum() == 0
    assert branch.X_val.isna().sum().sum() == 0


def test_ordinal_frequency_tree_keeps_tree_safe_compact_features() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "score": [1.0, np.nan, 2.0, 3.0],
                "team": ["a", "b", "c", "d"],
                "division": ["east", "west", "east", "north"],
            }
        ),
        pd.DataFrame(
            {
                "score": [4.0, 5.0],
                "team": ["a", "z"],
                "division": ["east", "south"],
            }
        ),
        {"high_cardinality_cols": ["team"]},
    )

    branch = dispatcher.get("ordinal_frequency_tree")

    assert "team__freq" in branch.X_train.columns
    assert "team__count" in branch.X_train.columns
    assert "division__ordinal" in branch.X_train.columns
    assert "division_east" not in branch.X_train.columns


def test_missingness_augmented_linear_safe_adds_row_missingness_meta() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "age": [10.0, np.nan, 30.0, np.nan],
                "team": ["a", "b", "a", "c"],
                "city": ["x", None, "y", "z"],
            }
        ),
        pd.DataFrame(
            {
                "age": [20.0, np.nan],
                "team": ["a", "z"],
                "city": [None, "z"],
            }
        ),
        {"high_cardinality_cols": []},
    )

    branch = dispatcher.get("missingness_augmented_linear_safe")

    assert "__row_missing_count" in branch.X_train.columns
    assert "__row_missing_ratio" in branch.X_train.columns
    assert "__row_complete" in branch.X_train.columns
    assert branch.metadata["row_missingness_meta"] is True


def test_missingness_frequency_tree_adds_row_missingness_meta() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "score": [1.0, np.nan, 2.0, 3.0],
                "team": ["a", "b", "c", "d"],
                "city": ["x", None, "y", "z"],
            }
        ),
        pd.DataFrame(
            {
                "score": [4.0, 5.0],
                "team": ["a", "z"],
                "city": [None, "z"],
            }
        ),
        {"high_cardinality_cols": ["team"]},
    )

    branch = dispatcher.get("missingness_frequency_tree")

    assert "__row_missing_count" in branch.X_train.columns
    assert "__row_missing_ratio" in branch.X_train.columns
    assert "team__freq" in branch.X_train.columns
    assert branch.metadata["row_missingness_meta"] is True


def test_position_relative_athletic_branch_uses_domain_feature_subset() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "Position": ["WR", "RB", "TE", "WR"],
                "Position_Type": ["offense"] * 4,
                "Player_Type": ["speed", "power", "hybrid", "speed"],
                "Height": [72.0, 70.0, 76.0, 73.0],
                "Weight": [188.0, 220.0, 248.0, 190.0],
                "Sprint_40yd": [4.39, 4.52, 4.71, 4.41],
                "Vertical_Jump": [39.0, 34.0, 32.0, 38.0],
                "Bench_Press_Reps": [11.0, 20.0, 24.0, 10.0],
                "Broad_Jump": [129.0, 118.0, 111.0, 127.0],
                "School": ["A", "B", "C", "D"],
            }
        ),
        pd.DataFrame(
            {
                "Position": ["WR", "RB"],
                "Position_Type": ["offense", "offense"],
                "Player_Type": ["speed", "power"],
                "Height": [72.0, 71.0],
                "Weight": [192.0, 225.0],
                "Sprint_40yd": [4.43, 4.56],
                "Vertical_Jump": [37.0, 31.0],
                "Bench_Press_Reps": [12.0, 19.0],
                "Broad_Jump": [126.0, 115.0],
                "School": ["E", "F"],
            }
        ),
        {"high_cardinality_cols": [], "sports_combine_signals": True},
    )

    branch = dispatcher.get("position_relative_athletic_linear_safe")

    assert branch.metadata["domain_first"] is True
    assert branch.metadata["domain_strategy"] == "position_relative_athletic"
    assert branch.metadata["domain_feature_set"] == "sports_combine_position_relative_compact_v2"
    assert branch.metadata["position_group_mode"]
    assert "School" not in branch.metadata["selected_categorical_columns"]
    assert any(col.endswith("__pos_z") for col in branch.X_train.columns)
    assert "composite_athleticism__pos_z" in branch.X_train.columns
    assert len(branch.X_train.columns) < 40


def test_position_missingness_strategy_branch_creates_position_missing_interactions() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "Position": ["WR", "RB", "TE", "WR"],
                "Position_Type": ["offense"] * 4,
                "Player_Type": ["speed", "power", "hybrid", "speed"],
                "Height": [72.0, 70.0, 76.0, 73.0],
                "Weight": [188.0, 220.0, 248.0, 190.0],
                "Sprint_40yd": [4.39, None, 4.71, 4.41],
                "Vertical_Jump": [38, 34, None, 39],
                "drills_completed": [2, 1, 1, 2],
                "drill_completion_rate": [1.0, 0.5, 0.5, 1.0],
            }
        ),
        pd.DataFrame(
            {
                "Position": ["WR", "RB"],
                "Position_Type": ["offense", "offense"],
                "Player_Type": ["speed", "power"],
                "Height": [72.0, 71.0],
                "Weight": [189.0, 224.0],
                "Sprint_40yd": [None, 4.56],
                "Vertical_Jump": [37, 32],
                "drills_completed": [1, 2],
                "drill_completion_rate": [0.5, 1.0],
            }
        ),
        {"high_cardinality_cols": [], "sports_combine_signals": True},
    )

    branch = dispatcher.get("position_missingness_strategy_tree")

    assert branch.metadata["domain_first"] is True
    assert branch.metadata["domain_strategy"] == "position_missingness_strategy"
    assert branch.metadata["interaction_columns"]
    assert branch.metadata["domain_feature_set"] == "sports_combine_missingness_position_v2"
    assert any("missing_x_posgroup" in col for col in branch.metadata["interaction_columns"])
    assert any("missing_x_posgroup" in col for col in branch.X_train.columns)


def test_position_relative_branch_falls_back_to_global_when_groups_are_too_small() -> None:
    dispatcher = V4PreprocessingDispatcher(
        pd.DataFrame(
            {
                "Position": ["WR", "RB", "TE", "LB"],
                "Position_Type": ["offense", "offense", "offense", "defense"],
                "Player_Type": ["speed", "power", "hybrid", "power"],
                "Height": [72.0, 70.0, 76.0, 74.0],
                "Weight": [188.0, 220.0, 248.0, 236.0],
                "Sprint_40yd": [4.39, 4.52, 4.71, 4.63],
                "Vertical_Jump": [39.0, 34.0, 32.0, 33.0],
            }
        ),
        pd.DataFrame(
            {
                "Position": ["WR", "RB"],
                "Position_Type": ["offense", "offense"],
                "Player_Type": ["speed", "power"],
                "Height": [72.0, 71.0],
                "Weight": [190.0, 224.0],
                "Sprint_40yd": [4.44, 4.56],
                "Vertical_Jump": [37.0, 32.0],
            }
        ),
        {"high_cardinality_cols": [], "sports_combine_signals": True},
    )

    branch = dispatcher.get("position_relative_athletic_linear_safe")

    assert branch.metadata["position_group_mode"] in {"global", "mixed_fallback"}
    assert branch.metadata["position_group_fallback_counts"]["global"] > 0


def test_engineer_combine_features_adds_rowwise_physics_only_when_inputs_exist() -> None:
    enriched = engineer_combine_features(
        pd.DataFrame(
            {
                "Height": [72.0, 74.0],
                "Weight": [190.0, 225.0],
                "Sprint_40yd": [4.41, 4.58],
                "Split_10yd": [1.54, 1.63],
                "Vertical_Jump": [39.0, 33.0],
                "Bench_Press_Reps": [12.0, 24.0],
                "Broad_Jump": [127.0, 113.0],
            }
        )
    )

    assert "BMI" in enriched.columns
    assert "Bench_Reps__allo" in enriched.columns
    assert "Vert_Power__est" in enriched.columns
    assert "Broad_Power__est" in enriched.columns
    assert "Accel_Phase__speed" in enriched.columns
    assert "TopEnd_Phase__speed" in enriched.columns
    assert not any(col.endswith("_pos_zscore") for col in enriched.columns)


def test_quick_baseline_records_template_and_branch_metadata() -> None:
    X_train = pd.DataFrame(
        {
            "num": np.tile([0.0, 1.0], 15),
            "cat": np.tile(["a", "b", "c"], 10),
        }
    )
    y_train = pd.Series(np.tile([0, 1], 15))
    X_val = pd.DataFrame(
        {
            "num": np.tile([0.0, 1.0], 6),
            "cat": np.tile(["a", "b", "c"], 4),
        }
    )
    y_val = pd.Series(np.tile([0, 1], 6))
    dispatcher = V4PreprocessingDispatcher(X_train, X_val, {"high_cardinality_cols": []})

    results = QuickBaseline().run(X_train, y_train, X_val, y_val, dispatcher=dispatcher)

    expected_templates = {template.template_id for template in get_stage0_baseline_templates("classification")}
    assert expected_templates.issubset({result.template_id for result in results})
    assert all(result.preprocessing_branch for result in results)


def test_quick_baseline_includes_domain_first_stage0_templates_for_sports_combine() -> None:
    X_train = pd.DataFrame(
        {
            "Position": ["WR", "WR", "RB", "RB", "TE", "TE", "WR", "RB", "TE", "WR"],
            "Position_Type": ["offense"] * 10,
            "Player_Type": ["speed", "speed", "power", "power", "hybrid", "hybrid", "speed", "power", "hybrid", "speed"],
            "Height": [72.0, 73.0, 70.0, 70.0, 76.0, 76.0, 72.0, 71.0, 77.0, 72.0],
            "Weight": [188.0, 191.0, 214.0, 220.0, 245.0, 251.0, 186.0, 218.0, 248.0, 184.0],
            "Sprint_40yd": [4.39, 4.42, 4.55, 4.58, 4.70, 4.74, 4.41, 4.53, 4.73, 4.38],
            "Vertical_Jump": [38.0, 37.0, 34.0, 33.0, 35.0, 34.0, 39.0, 32.0, 33.0, 40.0],
            "drills_completed": [3, 3, 2, 2, 2, 1, 3, 2, 1, 3],
        }
    )
    y_train = pd.Series([1, 1, 0, 0, 1, 0, 1, 0, 0, 1])
    X_val = X_train.iloc[:4].reset_index(drop=True).copy()
    y_val = pd.Series([1, 0, 1, 0])
    dispatcher = V4PreprocessingDispatcher(
        X_train,
        X_val,
        {"high_cardinality_cols": [], "sports_combine_signals": True},
        y_train=y_train,
    )

    results = QuickBaseline().run(X_train, y_train, X_val, y_val, dispatcher=dispatcher)

    template_ids = {result.template_id for result in results}
    assert "stage0_logreg_position_relative_domain" in template_ids
    assert "stage0_rf_position_missingness_strategy" in template_ids


def test_hgb_templates_enable_explicit_early_stopping_defaults() -> None:
    templates = {
        template.template_id: template
        for template in get_stage0_baseline_templates("classification")
        if template.model_name == "HistGradientBoosting"
    }

    native = templates["stage0_histgbm_native_categorical"]
    assert native.estimator_params["early_stopping"] is True
    assert native.estimator_params["validation_fraction"] == 0.15
    assert native.estimator_params["n_iter_no_change"] == 15
    assert native.estimator_params["max_iter"] == 150


def test_native_hgb_degrades_to_count_safe_when_primary_template_fails(monkeypatch) -> None:
    from backend.brain.v4 import quick_baseline as quick_baseline_module

    original_build_estimator = quick_baseline_module.build_estimator

    def fake_build_estimator(model_name: str, task_type: str, params: dict[str, object]):
        if model_name == "HistGradientBoosting" and params.get("categorical_features") == "from_dtype":
            raise ValueError("native categorical unsupported in this environment")
        if model_name == "HistGradientBoosting":
            return DummyClassifier(strategy="most_frequent")
        return original_build_estimator(model_name, task_type, params)

    monkeypatch.setattr(quick_baseline_module, "build_estimator", fake_build_estimator)

    X_train = pd.DataFrame(
        {
            "num": np.tile([0.0, 1.0], 12),
            "cat": np.tile(["a", "b", "c"], 8),
        }
    )
    y_train = pd.Series(np.tile([0, 1], 12))
    X_val = pd.DataFrame(
        {
            "num": np.tile([0.0, 1.0], 4),
            "cat": np.tile(["a", "b", "c", "d"], 2),
        }
    )
    y_val = pd.Series(np.tile([0, 1], 4))
    dispatcher = V4PreprocessingDispatcher(X_train, X_val, {"high_cardinality_cols": []})

    results = QuickBaseline().run(X_train, y_train, X_val, y_val, dispatcher=dispatcher)
    hist_result = next(result for result in results if result.model_name == "HistGradientBoosting")

    assert hist_result.template_id == "stage0_histgbm_count_safe"
    assert hist_result.preprocessing_branch == "count_safe_tree"


def test_legacy_quick_baseline_passes_explicit_hgb_early_stopping(monkeypatch) -> None:
    from backend.brain.v4 import quick_baseline as quick_baseline_module

    seen: dict[str, object] = {}
    original_build_estimator = quick_baseline_module.build_estimator

    def fake_build_estimator(model_name: str, task_type: str, params: dict[str, object]):
        if model_name == "HistGradientBoosting":
            seen.update(params)
        return original_build_estimator(model_name, task_type, params)

    monkeypatch.setattr(quick_baseline_module, "build_estimator", fake_build_estimator)

    X_train = pd.DataFrame({"num": np.tile([0.0, 1.0], 10), "cat": np.tile(["a", "b"], 10)})
    y_train = pd.Series(np.tile([0, 1], 10))
    X_val = pd.DataFrame({"num": np.tile([0.0, 1.0], 4), "cat": np.tile(["a", "b"], 4)})
    y_val = pd.Series(np.tile([0, 1], 4))

    QuickBaseline()._run_legacy(X_train, y_train, X_val, y_val, "classification")

    assert seen["early_stopping"] is True
    assert seen["validation_fraction"] == 0.15
    assert seen["n_iter_no_change"] == 15
    assert seen["max_iter"] == 150


def test_selector_profile_marks_weak_accuracy_for_processing_pivots() -> None:
    pipeline = V4Pipeline(max_rounds=4)
    state = V4RunState(
        run_id="run",
        target_col="target",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        best_score=0.71,
        baseline_score=0.70,
        current_round=3,
        rounds_without_improvement=2,
        profile={
            "n_rows": 2781,
            "n_cols": 16,
            "task_type": "classification",
            "imbalance_ratio": 1.6,
            "high_cardinality_cols": ["school", "team"],
        },
        sherlock_clues={},
        sherlock_deduction={},
        data_intake={"blocked": False, "repair_applied": False, "target_status": "clean"},
    )

    selector_profile = pipeline._build_selector_profile(
        state,
        clues={
            "missing_pct": {"age": 10.0},
            "datetime_cols": [],
            "numeric_cols": ["age", "score"],
            "categorical_cols": ["school", "team"],
            "text_like_cols": [],
            "n_cols": 16,
            "leakage_suspects": [],
            "high_cardinality_cols": ["school", "team"],
        },
        deduction={"data_pathologies": ["high-cardinality categorical features"]},
    )

    assert selector_profile["weak_accuracy_detected"] is True
    assert selector_profile["preprocessing_pivot_needed"] is True
    assert selector_profile["goal_loop_enabled"] is True
    assert selector_profile["effective_round_limit"] == state.max_rounds


def test_goal_loop_replenishes_queue_with_safe_recovery_templates() -> None:
    pipeline = V4Pipeline(max_rounds=6)
    state = V4RunState(
        run_id="run",
        target_col="target",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        best_score=0.71,
        baseline_score=0.70,
        current_round=3,
        rounds_without_improvement=2,
        profile={
            "n_rows": 2781,
            "n_cols": 16,
            "task_type": "classification",
            "imbalance_ratio": 1.6,
            "high_cardinality_cols": ["school", "team"],
        },
        sherlock_clues={},
        sherlock_deduction={},
        data_intake={"blocked": False, "repair_applied": False, "target_status": "clean"},
    )

    replenished = pipeline._maybe_replenish_goal_loop_queue(
        state=state,
        clues={
            "missing_pct": {"age": 10.0},
            "datetime_cols": [],
            "numeric_cols": ["age", "score"],
            "categorical_cols": ["school", "team"],
            "text_like_cols": [],
            "n_cols": 16,
            "leakage_suspects": [],
            "high_cardinality_cols": ["school", "team"],
        },
        deduction={"data_pathologies": ["high-cardinality categorical features"]},
        awareness_report={},
        dependency_report={"dependency_needs": []},
    )

    assert replenished > 0
    queued_templates = [item.template_id for item in state.experiment_queue.experiments]
    assert queued_templates
    assert state.goal_recovery_count == 1
    assert state.goal_round_extension_budget > 0
    assert pipeline._loop_round_limit(state) > state.max_rounds
    assert any(item.retry_kind == "goal_loop_recovery" for item in state.experiment_queue.experiments)


def test_protected_domain_retry_is_injected_before_generic_goal_loop_replenishment() -> None:
    pipeline = V4Pipeline(max_rounds=6)
    X_train_raw, y_train, X_val_raw, y_val = _sports_goal_loop_frames()
    clues = {
        "missing_pct": {},
        "datetime_cols": [],
        "numeric_cols": ["Sprint_40yd", "Vertical_Jump", "Weight"],
        "categorical_cols": ["Position", "Position_Type", "Player_Type"],
        "text_like_cols": [],
        "n_cols": len(X_train_raw.columns) + 1,
        "leakage_suspects": [],
        "high_cardinality_cols": [],
        "sports_combine_signals": True,
    }
    dispatcher = V4PreprocessingDispatcher(X_train_raw, X_val_raw, clues, y_train=y_train)
    branch = dispatcher.get("position_relative_athletic_linear_safe")
    model = LogisticRegression(max_iter=2000, solver="liblinear").fit(branch.X_train, y_train)
    state = V4RunState(
        run_id="protected-run",
        target_col="Drafted",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        best_score=0.79,
        best_selection_score=0.79,
        baseline_score=0.76,
        current_round=10,
        rounds_without_improvement=2,
        best_experiment_id="best-domain",
        profile={
            "n_rows": len(X_train_raw) + len(X_val_raw),
            "n_cols": len(X_train_raw.columns) + 1,
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "imbalance_ratio": 1.8,
            "sports_combine_signals": True,
        },
        data_intake={
            "blocked": False,
            "repair_applied": False,
            "target_status": "clean",
            "duplicate_grouping_audit": {"suspicious_grouping": False},
        },
    )
    state.all_results.append(
        ExperimentResult(
            experiment_id="best-domain",
            experiment_name="stage2_logreg_position_relative_domain_hpo",
            model_name="LogisticRegression",
            score=0.79,
            selection_score=0.79,
            preprocessing_branch="position_relative_athletic_linear_safe",
            template_id="stage2_logreg_position_relative_domain_hpo",
            model_object=model,
        )
    )

    replenished = pipeline._maybe_replenish_goal_loop_queue(
        state=state,
        clues=clues,
        deduction={},
        awareness_report={},
        dependency_report={"dependency_needs": []},
        X_train=branch.X_train,
        y_train=y_train,
        X_val=branch.X_val,
        y_val=y_val,
        dispatcher=dispatcher,
        X_train_raw=X_train_raw,
        X_val_raw=X_val_raw,
    )

    assert replenished == 1
    queued = [item for item in state.experiment_queue.experiments if item.status.value == "pending"]
    assert queued[0].retry_kind == "protected_domain:position_relative_composite_only"
    assert state.goal_recovery_count == 0
    assert state.protected_goal_round_extension_budget == 1


def test_subgroup_retry_skips_and_advances_to_domain_tree_boosted_retry() -> None:
    pipeline = V4Pipeline(max_rounds=6)
    X_train_raw, y_train, X_val_raw, y_val = _sports_goal_loop_frames()
    clues = {
        "missing_pct": {},
        "datetime_cols": [],
        "numeric_cols": ["Sprint_40yd", "Vertical_Jump", "Weight"],
        "categorical_cols": ["Position", "Position_Type", "Player_Type"],
        "text_like_cols": [],
        "n_cols": len(X_train_raw.columns) + 1,
        "leakage_suspects": [],
        "high_cardinality_cols": [],
        "sports_combine_signals": True,
    }
    dispatcher = V4PreprocessingDispatcher(X_train_raw, X_val_raw, clues, y_train=y_train)
    branch = dispatcher.get("position_relative_athletic_linear_safe")
    model = LogisticRegression(max_iter=2000, solver="liblinear").fit(branch.X_train, y_train)
    state = V4RunState(
        run_id="protected-skip",
        target_col="Drafted",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        best_score=0.79,
        best_selection_score=0.79,
        baseline_score=0.76,
        current_round=11,
        rounds_without_improvement=2,
        best_experiment_id="best-domain",
        profile={
            "n_rows": len(X_train_raw) + len(X_val_raw),
            "n_cols": len(X_train_raw.columns) + 1,
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "imbalance_ratio": 1.8,
            "sports_combine_signals": True,
        },
        data_intake={
            "blocked": False,
            "repair_applied": False,
            "target_status": "clean",
            "duplicate_grouping_audit": {"suspicious_grouping": False},
        },
    )
    state.all_results.append(
        ExperimentResult(
            experiment_id="best-domain",
            experiment_name="stage2_logreg_position_relative_domain_hpo",
            model_name="LogisticRegression",
            score=0.79,
            selection_score=0.79,
            preprocessing_branch="position_relative_athletic_linear_safe",
            template_id="stage2_logreg_position_relative_domain_hpo",
            model_object=model,
        )
    )
    entries = pipeline._ensure_protected_retry_state(state)
    entries["position_relative_composite_only"]["status"] = "completed"
    entries["missingness_position_interaction"]["status"] = "completed"

    replenished = pipeline._maybe_replenish_goal_loop_queue(
        state=state,
        clues=clues,
        deduction={},
        awareness_report={},
        dependency_report={"dependency_needs": []},
        X_train=branch.X_train,
        y_train=y_train,
        X_val=branch.X_val,
        y_val=y_val,
        dispatcher=dispatcher,
        X_train_raw=X_train_raw,
        X_val_raw=X_val_raw,
    )

    assert replenished == 1
    assert state.protected_retry_status["subgroup_error_slice_retry"]["status"] == "skipped_insufficient_slice_support"
    assert state.experiment_queue.experiments[0].template_id == "stage2_histgbm_position_relative_domain_hpo"


def test_plateau_stop_waits_for_protected_domain_retries() -> None:
    pipeline = V4Pipeline(max_rounds=15)
    state = V4RunState(
        run_id="plateau-protected",
        target_col="Drafted",
        target_score=0.935,
        best_score=0.7989,
        best_selection_score=0.797,
        raw_best_score=0.8007,
        current_round=12,
        rounds_without_improvement=2,
        profile={"rows_after_intake": 2781, "sports_combine_signals": True},
        task_type="classification",
        task_subtype="binary_classification",
        hpo_history=[{"best_cv_score": 0.8084, "status": "completed"}],
    )
    state.experiment_queue.add(
        Experiment(
            name="late_catboost",
            model_name="CatBoost",
            reason="late heavy candidate",
            template_id="regularized_catboost",
        )
    )

    assert pipeline._should_stop_for_evidence_plateau(state) is False


def test_plateau_stop_resumes_after_protected_domain_retries_are_exhausted() -> None:
    pipeline = V4Pipeline(max_rounds=15)
    state = V4RunState(
        run_id="plateau-protected-finished",
        target_col="Drafted",
        target_score=0.935,
        best_score=0.7989,
        best_selection_score=0.797,
        raw_best_score=0.8007,
        current_round=12,
        rounds_without_improvement=2,
        profile={"rows_after_intake": 2781, "sports_combine_signals": True},
        task_type="classification",
        task_subtype="binary_classification",
        hpo_history=[{"best_cv_score": 0.8084, "status": "completed"}],
    )
    state.all_results.append(
        ExperimentResult(
            experiment_id="domain-finished",
            experiment_name="stage2_logreg_position_relative_domain_hpo",
            model_name="LogisticRegression",
            score=0.792,
            selection_score=0.792,
            preprocessing_branch="position_relative_athletic_linear_safe",
            template_id="stage2_logreg_position_relative_domain_hpo",
        )
    )
    entries = pipeline._ensure_protected_retry_state(state)
    for retry_name in entries:
        entries[retry_name]["status"] = "completed"
    state.experiment_queue.add(
        Experiment(
            name="late_catboost",
            model_name="CatBoost",
            reason="late heavy candidate",
            template_id="regularized_catboost",
        )
    )

    assert pipeline._should_stop_for_evidence_plateau(state) is True


def test_protected_goal_round_budget_can_cover_all_four_retries() -> None:
    pipeline = V4Pipeline(max_rounds=6)
    state = V4RunState(
        run_id="protected-budget",
        target_col="Drafted",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        profile={"sports_combine_signals": True},
    )

    granted = pipeline._grant_protected_goal_round_extensions(
        state=state,
        requested=10,
        retry_names=["a", "b", "c", "d"],
    )

    assert granted == 4
    assert state.protected_goal_round_extension_budget == 4
    assert pipeline._loop_round_limit(state) == state.max_rounds + 4


def test_protected_retry_records_trusted_snapshot_and_writes_digest(tmp_path) -> None:
    pipeline = V4Pipeline(max_rounds=6, output_dir=str(tmp_path))
    X_train_raw, y_train, X_val_raw, y_val = _sports_goal_loop_frames()
    clues = {
        "missing_pct": {},
        "datetime_cols": [],
        "numeric_cols": ["Sprint_40yd", "Vertical_Jump", "Weight"],
        "categorical_cols": ["Position", "Position_Type", "Player_Type"],
        "text_like_cols": [],
        "n_cols": len(X_train_raw.columns) + 1,
        "leakage_suspects": [],
        "high_cardinality_cols": [],
        "sports_combine_signals": True,
    }
    dispatcher = V4PreprocessingDispatcher(X_train_raw, X_val_raw, clues, y_train=y_train)
    branch = dispatcher.get("position_relative_athletic_linear_safe")
    model = LogisticRegression(max_iter=2000, solver="liblinear").fit(branch.X_train, y_train)
    state = V4RunState(
        run_id="protected-digest",
        target_col="Drafted",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        best_score=0.79,
        best_selection_score=0.79,
        baseline_score=0.76,
        current_round=10,
        best_experiment_id="best-domain",
        profile={
            "n_rows": len(X_train_raw) + len(X_val_raw),
            "n_cols": len(X_train_raw.columns) + 1,
            "task_type": "classification",
            "task_subtype": "binary_classification",
            "sports_combine_signals": True,
        },
        data_intake={"duplicate_grouping_audit": {"suspicious_grouping": False}},
    )
    best_result = ExperimentResult(
        experiment_id="best-domain",
        experiment_name="stage2_logreg_position_relative_domain_hpo",
        model_name="LogisticRegression",
        score=0.79,
        selection_score=0.79,
        preprocessing_branch="position_relative_athletic_linear_safe",
        template_id="stage2_logreg_position_relative_domain_hpo",
        model_object=model,
    )
    state.all_results.append(best_result)
    captured = pipeline._capture_protected_retry_anchor(
        state=state,
        X_train=branch.X_train,
        y_train=y_train,
        X_val=branch.X_val,
        y_val=y_val,
        dispatcher=dispatcher,
        X_train_raw=X_train_raw,
        X_val_raw=X_val_raw,
        clues=clues,
    )
    experiment = pipeline._build_template_experiment(
        get_template("stage2_logreg_position_relative_domain_hpo"),
        reason="protected rerun",
        source=ExperimentSource.ADAPT,
        priority=0.9,
        retry_kind="protected_domain:position_relative_composite_only",
    )
    best_result.experiment_name = experiment.name

    pipeline._record_protected_retry_outcome(
        state=state,
        experiment=experiment,
        result=best_result,
        X_train=branch.X_train,
        y_train=y_train,
        X_val=branch.X_val,
        y_val=y_val,
        dispatcher=dispatcher,
        X_train_raw=X_train_raw,
        X_val_raw=X_val_raw,
        clues=clues,
    )
    digest_path = pipeline._write_protected_retry_digest(state, str(tmp_path))

    assert captured is True
    entry = state.protected_retry_status["position_relative_composite_only"]
    assert entry["trusted_snapshot"]["validation_noise_summary"]
    assert entry["trusted_snapshot"]["branch_metadata"]["position_group_mode"]
    assert entry["trusted_snapshot"]["branch_metadata"]["domain_feature_set"] == "sports_combine_position_relative_compact_v2"
    assert Path(digest_path).exists()


def test_goal_loop_replenishment_respects_disable_flag() -> None:
    pipeline = V4Pipeline(max_rounds=6)
    state = V4RunState(
        run_id="run",
        target_col="target",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        best_score=0.71,
        baseline_score=0.70,
        current_round=3,
        rounds_without_improvement=2,
        goal_loop_enabled=False,
        profile={
            "n_rows": 2781,
            "n_cols": 16,
            "task_type": "classification",
            "imbalance_ratio": 1.6,
            "high_cardinality_cols": ["school", "team"],
        },
        sherlock_clues={},
        sherlock_deduction={},
        data_intake={"blocked": False, "repair_applied": False, "target_status": "clean"},
    )

    replenished = pipeline._maybe_replenish_goal_loop_queue(
        state=state,
        clues={
            "missing_pct": {"age": 10.0},
            "datetime_cols": [],
            "numeric_cols": ["age", "score"],
            "categorical_cols": ["school", "team"],
            "text_like_cols": [],
            "n_cols": 16,
            "leakage_suspects": [],
            "high_cardinality_cols": ["school", "team"],
        },
        deduction={"data_pathologies": ["high-cardinality categorical features"]},
        awareness_report={},
        dependency_report={"dependency_needs": []},
    )

    assert replenished == 0
    assert state.experiment_queue.pending_count == 0


def test_processing_pivot_grants_bounded_round_extensions() -> None:
    pipeline = V4Pipeline(max_rounds=4)
    state = V4RunState(
        run_id="run",
        target_col="target",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        best_score=0.71,
        baseline_score=0.70,
        current_round=3,
        rounds_without_improvement=2,
        profile={
            "n_rows": 2781,
            "n_cols": 16,
            "task_type": "classification",
            "imbalance_ratio": 1.6,
            "high_cardinality_cols": ["school", "team"],
        },
        sherlock_clues={},
        sherlock_deduction={},
        data_intake={"blocked": False, "repair_applied": False, "target_status": "clean"},
    )

    queued = pipeline._maybe_queue_processing_pivot_experiments(
        state=state,
        clues={
            "missing_pct": {"age": 10.0},
            "datetime_cols": [],
            "numeric_cols": ["age", "score"],
            "categorical_cols": ["school", "team"],
            "text_like_cols": [],
            "n_cols": 16,
            "leakage_suspects": [],
            "high_cardinality_cols": ["school", "team"],
        },
        deduction={"data_pathologies": ["high-cardinality categorical features"]},
        awareness_report={},
        dependency_report={"dependency_needs": []},
    )

    assert queued > 0
    assert state.goal_round_extension_budget > 0
    assert pipeline._loop_round_limit(state) == state.max_rounds + state.goal_round_extension_budget
    assert state.goal_round_extension_budget <= state.max_goal_round_extensions


def test_processing_pivot_skips_slow_polynomial_tree_retry_after_strong_anchor() -> None:
    pipeline = V4Pipeline(max_rounds=6)
    state = V4RunState(
        run_id="run",
        target_col="target",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        best_score=0.7989,
        baseline_score=0.77,
        current_round=4,
        rounds_without_improvement=2,
        profile={
            "n_rows": 2781,
            "n_cols": 16,
            "task_type": "classification",
            "imbalance_ratio": 1.6,
            "high_cardinality_cols": ["school"],
        },
        sherlock_clues={},
        sherlock_deduction={},
        data_intake={"blocked": False, "repair_applied": False, "target_status": "clean"},
    )

    queued = pipeline._maybe_queue_processing_pivot_experiments(
        state=state,
        clues={
            "missing_pct": {"age": 10.0},
            "datetime_cols": [],
            "numeric_cols": ["age", "score"],
            "categorical_cols": ["school", "team"],
            "text_like_cols": [],
            "n_cols": 16,
            "leakage_suspects": [],
            "high_cardinality_cols": ["school"],
        },
        deduction={"data_pathologies": ["high-cardinality categorical features"]},
        awareness_report={},
        dependency_report={"dependency_needs": []},
    )

    queued_names = [item.template_id for item in state.experiment_queue.experiments]

    assert queued >= 1
    assert "stage2_extratrees_polynomial_hpo" not in queued_names


def test_awareness_stop_budget_exhausted_is_honored() -> None:
    pipeline = V4Pipeline(max_rounds=6)
    state = V4RunState(
        run_id="run",
        target_col="target",
        target_score=0.9,
        best_score=0.8007,
        current_round=12,
    )
    report = SimpleNamespace(
        decision=SimpleNamespace(
            decision="stop_budget_exhausted",
            stop_recommended=True,
            reasons=["Budget is exhausted."],
        )
    )

    stop = pipeline._should_honor_awareness_stop(state, report)

    assert stop is True
    assert state.trace_events[-1]["event"] == "awareness_stop_honored"
    assert state.trace_events[-1]["decision"] == "stop_budget_exhausted"


def test_pending_safe_queue_can_extend_goal_round_budget_at_cap() -> None:
    pipeline = V4Pipeline(max_rounds=4)
    state = V4RunState(
        run_id="run",
        target_col="target",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        max_rounds=4,
        current_round=4,
    )
    state.experiment_queue.add(
        [
            pipeline._build_template_experiment(
                get_stage0_baseline_templates("classification")[0],
                reason="safe pending template",
                priority=0.8,
                source="adapt",
                retry_kind="goal_loop_recovery",
            ),
        ]
    )

    granted = pipeline._maybe_extend_for_pending_safe_moves(state)

    assert granted == 1
    assert state.goal_round_extension_budget == 1
    assert pipeline._loop_round_limit(state) == 5


def test_branch_signal_lists_mark_weak_and_promising_preprocessing_families() -> None:
    pipeline = V4Pipeline(max_rounds=6)
    state = V4RunState(
        run_id="run",
        target_col="target",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        best_score=0.78,
        baseline_score=0.70,
        best_experiment_id="best",
    )
    state.all_results.extend(
        [
            ExperimentResult(
                experiment_id="a1",
                experiment_name="rf_count_1",
                model_name="RandomForest",
                score=0.68,
                selection_score=0.68,
                preprocessing_branch="count_safe_tree",
                template_id="stage2_rf_count_safe_hpo",
            ),
            ExperimentResult(
                experiment_id="a2",
                experiment_name="rf_count_2",
                model_name="RandomForest",
                score=0.69,
                selection_score=0.69,
                preprocessing_branch="count_safe_tree",
                template_id="stage2_rf_count_safe_hpo",
            ),
            ExperimentResult(
                experiment_id="best",
                experiment_name="logreg_target",
                model_name="LogisticRegression",
                score=0.78,
                selection_score=0.78,
                preprocessing_branch="target_encoder_linear_safe",
                template_id="stage2_logreg_target_encoder_safe",
            ),
        ]
    )

    weak, promising, summary = pipeline._branch_signal_lists(state)

    assert "count_safe_tree" in weak
    assert "target_encoder_linear_safe" in promising
    assert summary["count_safe_tree"]["run_count"] == 2
    assert summary["target_encoder_linear_safe"]["best_score"] == 0.78
