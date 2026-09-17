from __future__ import annotations

import pandas as pd
from sklearn.linear_model import LogisticRegression

from backend.brain.v4.experiment import ExperimentResult
from backend.brain.v4.judge_agent import JudgeAgent
from backend.brain.v4.preprocessing_dispatcher import V4PreprocessingDispatcher


def _sports_raw_frames() -> tuple[pd.DataFrame, pd.Series, pd.DataFrame, pd.Series]:
    train = pd.DataFrame(
        {
            "Position": ["WR", "WR", "RB", "RB", "TE", "TE", "WR", "RB"],
            "Position_Type": ["offense"] * 8,
            "Player_Type": ["speed", "speed", "power", "power", "hybrid", "hybrid", "speed", "power"],
            "Sprint_40yd": [4.39, 4.42, 4.55, None, 4.70, None, 4.41, 4.51],
            "Vertical_Jump": [38, 37, 34, 33, 35, 34, 39, 32],
            "Weight": [188, 191, 214, 220, 245, 251, 186, 218],
            "drills_completed": [3, 3, 3, 2, 2, 1, 3, 2],
            "drill_completion_rate": [1.0, 1.0, 1.0, 0.67, 0.67, 0.33, 1.0, 0.67],
        }
    )
    y_train = pd.Series([1, 1, 1, 0, 1, 0, 1, 0])
    val = pd.DataFrame(
        {
            "Position": ["WR", "RB", "TE", "WR"],
            "Position_Type": ["offense"] * 4,
            "Player_Type": ["speed", "power", "hybrid", "speed"],
            "Sprint_40yd": [4.44, None, 4.69, 4.38],
            "Vertical_Jump": [36, 31, 33, 40],
            "Weight": [190, 222, 248, 184],
            "drills_completed": [3, 2, 2, 3],
            "drill_completion_rate": [1.0, 0.67, 0.67, 1.0],
        }
    )
    y_val = pd.Series([1, 0, 0, 1])
    return train, y_train, val, y_val


def test_judge_refits_preprocessing_per_fold_for_domain_branch() -> None:
    X_train_raw, y_train, X_val_raw, y_val = _sports_raw_frames()
    clues = {
        "high_cardinality_cols": [],
        "sports_combine_signals": True,
    }
    dispatcher = V4PreprocessingDispatcher(X_train_raw, X_val_raw, clues, y_train=y_train)
    branch = dispatcher.get("position_relative_athletic_linear_safe")
    model = LogisticRegression(max_iter=2000, solver="liblinear").fit(branch.X_train, y_train)
    result = ExperimentResult(
        experiment_id="exp-domain",
        experiment_name="domain-branch",
        model_name="LogisticRegression",
        score=0.75,
        preprocessing_branch="position_relative_athletic_linear_safe",
        model_object=model,
    )

    verdict = JudgeAgent().validate(
        result=result,
        X_train=branch.X_train,
        y_train=y_train,
        X_val=branch.X_val,
        y_val=y_val,
        task_type="classification",
        X_train_raw=X_train_raw,
        X_val_raw=X_val_raw,
        clues=clues,
    )

    assert verdict.validation_backend == "fold_local_branch_refit"
    assert verdict.validation_refit_per_fold is True
    assert verdict.validation_leakage_safe is True
    assert len(verdict.validation_fold_scores) >= 2
    noise_summary = verdict.validation_noise_summary
    assert noise_summary["noise_status"] == "trusted"
    assert noise_summary["trusted_validation_noise"] >= noise_summary["observed_fold_std"]


def test_judge_rejects_branch_when_raw_features_are_missing() -> None:
    X_train_raw, y_train, X_val_raw, y_val = _sports_raw_frames()
    clues = {
        "high_cardinality_cols": [],
        "sports_combine_signals": True,
    }
    dispatcher = V4PreprocessingDispatcher(X_train_raw, X_val_raw, clues, y_train=y_train)
    branch = dispatcher.get("target_encoder_linear_safe")
    model = LogisticRegression(max_iter=2000, solver="liblinear").fit(branch.X_train, y_train)
    result = ExperimentResult(
        experiment_id="exp-target-encoder",
        experiment_name="target-encoder",
        model_name="LogisticRegression",
        score=0.75,
        preprocessing_branch="target_encoder_linear_safe",
        model_object=model,
    )

    verdict = JudgeAgent().validate(
        result=result,
        X_train=branch.X_train,
        y_train=y_train,
        X_val=branch.X_val,
        y_val=y_val,
        task_type="classification",
    )

    assert verdict.approved is False
    assert verdict.validation_leakage_safe is False
    assert verdict.validation_backend == "leakage_safe_validation_unavailable"
    assert any("Leakage-safe validation" in reason for reason in verdict.rejection_reasons)


def test_judge_prefers_group_aware_split_when_duplicate_entity_key_exists() -> None:
    X_train_raw = pd.DataFrame(
        {
            "Player": ["A", "A", "B", "B", "C", "C", "D", "D"],
            "Position": ["WR", "WR", "RB", "RB", "TE", "TE", "WR", "WR"],
            "Position_Type": ["offense"] * 8,
            "Player_Type": ["speed", "speed", "power", "power", "hybrid", "hybrid", "speed", "speed"],
            "Sprint_40yd": [4.39, 4.40, 4.55, 4.56, 4.70, 4.71, 4.44, 4.45],
            "Vertical_Jump": [38, 38, 34, 34, 35, 35, 37, 37],
            "Weight": [188, 188, 214, 214, 245, 245, 190, 190],
            "drills_completed": [3, 3, 3, 3, 2, 2, 3, 3],
            "drill_completion_rate": [1.0, 1.0, 1.0, 1.0, 0.67, 0.67, 1.0, 1.0],
        }
    )
    y_train = pd.Series([1, 1, 0, 0, 1, 1, 0, 0])
    X_val_raw = pd.DataFrame(
        {
            "Player": ["E", "E", "F", "F"],
            "Position": ["WR", "WR", "RB", "RB"],
            "Position_Type": ["offense"] * 4,
            "Player_Type": ["speed", "speed", "power", "power"],
            "Sprint_40yd": [4.37, 4.38, 4.58, 4.59],
            "Vertical_Jump": [39, 39, 33, 33],
            "Weight": [184, 184, 220, 220],
            "drills_completed": [3, 3, 2, 2],
            "drill_completion_rate": [1.0, 1.0, 0.67, 0.67],
        }
    )
    y_val = pd.Series([1, 1, 0, 0])
    clues = {"high_cardinality_cols": [], "sports_combine_signals": True}
    dispatcher = V4PreprocessingDispatcher(X_train_raw, X_val_raw, clues, y_train=y_train)
    branch = dispatcher.get("position_relative_athletic_linear_safe")
    model = LogisticRegression(max_iter=2000, solver="liblinear").fit(branch.X_train, y_train)
    result = ExperimentResult(
        experiment_id="exp-grouped",
        experiment_name="grouped-domain-branch",
        model_name="LogisticRegression",
        score=0.75,
        preprocessing_branch="position_relative_athletic_linear_safe",
        model_object=model,
    )

    verdict = JudgeAgent().validate(
        result=result,
        X_train=branch.X_train,
        y_train=y_train,
        X_val=branch.X_val,
        y_val=y_val,
        task_type="classification",
        X_train_raw=X_train_raw,
        X_val_raw=X_val_raw,
        clues=clues,
        duplicate_grouping_audit={"suspicious_grouping": True},
    )

    assert verdict.validation_noise_summary["group_split_used"] is True
    assert verdict.validation_noise_summary["group_split_key"] == "Player"
    assert verdict.validation_noise_summary["noise_status"] == "trusted"


def test_judge_marks_noise_uncertain_when_grouping_is_suspicious_but_no_safe_key_exists() -> None:
    X_train_raw, y_train, X_val_raw, y_val = _sports_raw_frames()
    clues = {
        "high_cardinality_cols": [],
        "sports_combine_signals": True,
    }
    dispatcher = V4PreprocessingDispatcher(X_train_raw, X_val_raw, clues, y_train=y_train)
    branch = dispatcher.get("position_relative_athletic_linear_safe")
    model = LogisticRegression(max_iter=2000, solver="liblinear").fit(branch.X_train, y_train)
    result = ExperimentResult(
        experiment_id="exp-uncertain-noise",
        experiment_name="uncertain-noise",
        model_name="LogisticRegression",
        score=0.75,
        preprocessing_branch="position_relative_athletic_linear_safe",
        model_object=model,
    )

    verdict = JudgeAgent().validate(
        result=result,
        X_train=branch.X_train,
        y_train=y_train,
        X_val=branch.X_val,
        y_val=y_val,
        task_type="classification",
        X_train_raw=X_train_raw,
        X_val_raw=X_val_raw,
        clues=clues,
        duplicate_grouping_audit={"suspicious_grouping": True},
    )

    assert verdict.validation_noise_summary["group_split_used"] is False
    assert verdict.validation_noise_summary["noise_status"] == "uncertain"
    assert verdict.validation_noise_summary["trusted_validation_noise"] == verdict.validation_noise_summary["observed_fold_std"]


def test_judge_fold_local_refit_keeps_count_statistics_train_only(monkeypatch) -> None:
    X_train_raw = pd.DataFrame(
        {
            "School": ["A", "A", "B", "C", "D", "E", "F", "G"],
            "Score": [1.0, 2.0, 1.5, 2.4, 3.2, 3.8, 4.1, 4.5],
        }
    )
    y_train = pd.Series([0, 0, 0, 1, 1, 1, 0, 1])
    X_val_raw = pd.DataFrame(
        {
            "School": ["A", "H", "I", "B"],
            "Score": [1.8, 4.7, 4.9, 2.0],
        }
    )
    y_val = pd.Series([0, 1, 1, 0])
    clues = {"high_cardinality_cols": ["School"]}
    dispatcher = V4PreprocessingDispatcher(X_train_raw, X_val_raw, clues, y_train=y_train)
    branch = dispatcher.get("count_safe_tree")
    model = LogisticRegression(max_iter=2000, solver="liblinear").fit(branch.X_train, y_train)
    result = ExperimentResult(
        experiment_id="exp-count-safe",
        experiment_name="count-safe",
        model_name="LogisticRegression",
        score=0.75,
        preprocessing_branch="count_safe_tree",
        model_object=model,
    )

    captured_unknown_rows: list[tuple[float, float]] = []
    original = V4PreprocessingDispatcher._count_safe_category_features

    def spy_count_safe_category_features(self, train_series, val_series, prefix):
        train_frame, val_frame = original(self, train_series, val_series, prefix)
        if prefix == "School":
            train_labels = set(train_series.astype("string").fillna("__MISSING__").tolist())
            val_labels = val_series.astype("string").fillna("__MISSING__").tolist()
            for idx, label in enumerate(val_labels):
                if label not in train_labels:
                    captured_unknown_rows.append(
                        (
                            float(val_frame.iloc[idx][f"{prefix}__freq"]),
                            float(val_frame.iloc[idx][f"{prefix}__count"]),
                        )
                    )
        return train_frame, val_frame

    monkeypatch.setattr(V4PreprocessingDispatcher, "_count_safe_category_features", spy_count_safe_category_features)

    verdict = JudgeAgent().validate(
        result=result,
        X_train=branch.X_train,
        y_train=y_train,
        X_val=branch.X_val,
        y_val=y_val,
        task_type="classification",
        X_train_raw=X_train_raw,
        X_val_raw=X_val_raw,
        clues=clues,
    )

    assert verdict.validation_backend == "fold_local_branch_refit"
    assert captured_unknown_rows
    assert all(freq == 0.0 and count == 0.0 for freq, count in captured_unknown_rows)
