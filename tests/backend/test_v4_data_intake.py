from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from backend.brain.v4.data_intake import (
    build_dependency_capability_report,
    run_v4_data_intake,
)
from backend.brain.v4.experiment import Experiment, ExperimentResult, ExperimentSource, V4RunState
from backend.brain.v4.judge_agent import JudgeVerdict
from backend.brain.v4.v4_pipeline import V4Pipeline


def test_corrupted_binary_target_is_repaired_before_training(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "feature": range(45),
            "Drafted": [1, 0] * 18 + list(range(36, 45)),
        }
    )

    result = run_v4_data_intake(df, "Drafted", tmp_path, requested_task_type="classification")

    assert result.blocked is False
    assert result.repair_applied is True
    assert result.task_subtype == "binary_classification"
    assert result.rows_before == 45
    assert result.rows_after == 36
    assert set(result.cleaned_df["Drafted"].unique()) == {0, 1}
    assert Path(result.artifacts["target_guard"]).exists()
    assert Path(result.artifacts["target_repair_report"]).exists()
    assert Path(result.artifacts["target_repair_bias_report"]).exists()
    assert Path(result.artifacts["duplicate_grouping_audit"]).exists()
    assert Path(result.artifacts["data_intake_contract"]).exists()


def test_real_multiclass_target_is_not_repaired(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "feature": range(12),
            "target": [0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2],
        }
    )

    result = run_v4_data_intake(df, "target", tmp_path, requested_task_type="classification")

    assert result.blocked is False
    assert result.repair_applied is False
    assert result.task_subtype == "multiclass_classification"
    assert result.rows_after == 12


def test_repair_bias_report_tracks_position_and_year_shifts(tmp_path: Path) -> None:
    drafted = [1, 0] * 18 + list(range(36, 45))
    df = pd.DataFrame(
        {
            "Position": ["WR"] * 20 + ["RB"] * 15 + ["TE"] * 10,
            "Year": [2019] * 10 + [2020] * 15 + [2021] * 20,
            "feature": range(45),
            "Drafted": drafted,
        }
    )

    result = run_v4_data_intake(df, "Drafted", tmp_path, requested_task_type="classification")

    report = result.target_repair_bias_report
    assert report["repair_applied"] is True
    assert report["dropped_rows"] == 9
    assert "Position" in report["distribution_shift"]
    assert "Year" in report["distribution_shift"]
    assert report["ceiling_confidence_hint"] in {"moderate", "guarded"}


def test_numeric_regression_target_is_not_classified(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "feature": range(60),
            "target": np.linspace(0.1, 0.9, 60),
        }
    )

    result = run_v4_data_intake(df, "target", tmp_path, requested_task_type=None)

    assert result.blocked is False
    assert result.repair_applied is False
    assert result.task_subtype == "regression"


def test_time_series_request_stays_out_of_classification_path(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "event_time": pd.date_range("2024-01-01", periods=24, freq="D"),
            "sales": np.linspace(100.0, 160.0, 24),
        }
    )

    result = run_v4_data_intake(df, "sales", tmp_path, requested_task_type="time_series")

    assert result.blocked is False
    assert result.repair_applied is False
    assert result.task_subtype == "time_series"
    assert result.rows_after == 24


def test_ambiguous_index_like_target_blocks_training(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "feature": range(20),
            "target": list(range(20)),
        }
    )

    result = run_v4_data_intake(df, "target", tmp_path, requested_task_type="classification")

    assert result.blocked is True
    assert result.task_subtype == "unknown_needs_review"
    contract = json.loads((tmp_path / "data_intake_contract.json").read_text(encoding="utf-8"))
    assert contract["blocked"] is True


def test_prepare_data_keeps_repaired_binary_target_binary(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "feature": range(45),
            "Drafted": [1, 0] * 18 + list(range(36, 45)),
        }
    )
    intake = run_v4_data_intake(df, "Drafted", tmp_path, requested_task_type="classification")
    pipeline = V4Pipeline(max_rounds=1, output_dir=str(tmp_path))
    clues = pipeline.sherlock.observe(intake.cleaned_df, "Drafted")

    _, y = pipeline._prepare_data(intake.cleaned_df, "Drafted", clues, "classification")

    assert set(y.unique()) == {0, 1}
    assert len(y) == 36


def test_prepare_data_keeps_raw_features_for_post_split_dispatcher(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "numeric": [1.0, None, 3.0, None, 5.0, 6.0],
            "team": ["a", "b", "c", "d", "e", None],
            "small_cat": ["x", "y", None, "x", "z", "y"],
            "Drafted": [1, 0, 1, 0, 1, 0],
        }
    )
    pipeline = V4Pipeline(max_rounds=1, output_dir=str(tmp_path))
    clues = pipeline.sherlock.observe(df, "Drafted")

    X, _ = pipeline._prepare_data(df, "Drafted", clues, "classification")

    assert list(X.columns) == ["numeric", "team", "small_cat"]
    assert "numeric__missing" not in X.columns
    assert "team__freq" not in X.columns
    assert X["numeric"].isna().sum() == 2
    assert X["team"].isna().sum() == 1


def test_threshold_tuning_skips_multiclass_tasks(tmp_path: Path) -> None:
    class DummyModel:
        def predict_proba(self, X):
            return np.ones((len(X), 3)) / 3

    state = V4RunState(
        run_id="test",
        target_col="target",
        target_score=0.9,
        task_type="classification",
        task_subtype="multiclass_classification",
        run_dir=str(tmp_path),
    )
    result = ExperimentResult(
        experiment_id="r1",
        experiment_name="baseline",
        model_name="Dummy",
        score=0.5,
        model_object=DummyModel(),
    )
    state.all_results.append(result)

    tuned = V4Pipeline(max_rounds=1, output_dir=str(tmp_path))._threshold_tune_best_model(
        state,
        pd.DataFrame({"x": [1, 2, 3]}),
        pd.Series([0, 1, 2]),
        pd.DataFrame({"x": [4, 5, 6]}),
        pd.Series([0, 1, 2]),
        str(tmp_path),
    )

    assert tuned is result
    assert any(event["event"] == "threshold_tuning_skipped" for event in state.trace_events)


def test_threshold_tuning_updates_binary_best_result_once(tmp_path: Path) -> None:
    class DummyModel:
        def predict_proba(self, X):
            probs = np.array([0.2, 0.4, 0.6, 0.8], dtype=float)
            return np.column_stack([1.0 - probs, probs])

    state = V4RunState(
        run_id="binary-threshold",
        target_col="target",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        run_dir=str(tmp_path),
        best_score=0.5,
        best_model_name="Dummy",
        best_experiment_id="exp1",
    )
    result = ExperimentResult(
        experiment_id="exp1",
        experiment_name="baseline",
        model_name="Dummy",
        score=0.5,
        model_object=DummyModel(),
    )
    state.all_results.append(result)

    tuned = V4Pipeline(max_rounds=1, output_dir=str(tmp_path))._threshold_tune_best_model(
        state,
        pd.DataFrame({"x": [0, 1, 2, 3]}),
        pd.Series([0, 0, 1, 1]),
        pd.DataFrame({"x": [4, 5, 6, 7]}),
        pd.Series([0, 0, 1, 1]),
        str(tmp_path),
    )

    assert tuned is result
    assert state.best_score >= 0.75
    assert state.best_threshold is not None
    assert state.threshold_tuned_experiment_id == "exp1"

    tuned_again = V4Pipeline(max_rounds=1, output_dir=str(tmp_path))._threshold_tune_best_model(
        state,
        pd.DataFrame({"x": [0, 1, 2, 3]}),
        pd.Series([0, 0, 1, 1]),
        pd.DataFrame({"x": [4, 5, 6, 7]}),
        pd.Series([0, 0, 1, 1]),
        str(tmp_path),
    )

    assert tuned_again is result


def test_smote_skips_tiny_minority_class() -> None:
    pipeline = V4Pipeline(max_rounds=1)
    X = pd.DataFrame({"x": [1, 2, 3, 4]})
    y = pd.Series([0, 0, 0, 1])

    X_res, y_res = pipeline._apply_smote(X, y)

    assert len(X_res) == 4
    assert y_res.tolist() == [0, 0, 0, 1]


def test_dependency_capability_report_uses_gateway_policy(tmp_path: Path) -> None:
    report = build_dependency_capability_report(tmp_path)

    assert report["raw_pip_allowed"] is False
    assert report["gateway_chain"] == [
        "LocalEnvironmentAuditTool",
        "DependencyInstallationPlannerTool",
        "DependencyInstallationGatewayTool",
    ]
    assert any(item["package_name"] == "imbalanced-learn" for item in report["dependency_needs"])
    assert (tmp_path / "dependency_capability_report.json").exists()


def test_selection_score_penalizes_overfit_and_changes_best_choice() -> None:
    pipeline = V4Pipeline(max_rounds=1)
    state = V4RunState(run_id="sel", target_col="target", target_score=0.9)

    stable = ExperimentResult(
        experiment_id="stable",
        experiment_name="stable",
        model_name="RandomForest",
        score=0.79,
        overfitting_gap=0.01,
        selection_score=pipeline._selection_score_from_values(0.79, 0.01),
    )
    overfit = ExperimentResult(
        experiment_id="overfit",
        experiment_name="overfit",
        model_name="HistGradientBoosting",
        score=0.82,
        overfitting_gap=0.20,
        selection_score=pipeline._selection_score_from_values(0.82, 0.20),
    )

    assert state.update_best(overfit) is True
    assert state.update_best(stable) is True
    assert state.best_experiment_id == "stable"
    assert overfit.selection_score < stable.selection_score


def test_target_met_tracks_raw_target_even_when_selection_score_loses() -> None:
    pipeline = V4Pipeline(max_rounds=1)
    state = V4RunState(run_id="goal", target_col="target", target_score=0.8)

    stable = ExperimentResult(
        experiment_id="stable",
        experiment_name="stable",
        model_name="RandomForest",
        score=0.79,
        overfitting_gap=0.01,
        selection_score=pipeline._selection_score_from_values(0.79, 0.01),
    )
    overfit_but_high = ExperimentResult(
        experiment_id="high",
        experiment_name="high",
        model_name="HistGradientBoosting",
        score=0.83,
        overfitting_gap=0.20,
        selection_score=pipeline._selection_score_from_values(0.83, 0.20),
    )

    assert state.update_best(stable) is True
    assert state.update_best(overfit_but_high) is False
    assert state.best_experiment_id == "stable"
    assert state.target_met is True


def test_judge_overfit_retry_is_scheduled_once_for_hgb(tmp_path: Path) -> None:
    pipeline = V4Pipeline(max_rounds=1, output_dir=str(tmp_path))
    state = V4RunState(run_id="retry", target_col="target", target_score=0.9, run_dir=str(tmp_path))
    best = ExperimentResult(
        experiment_id="best1",
        experiment_name="baseline_hist",
        model_name="HistGradientBoosting",
        score=0.79,
        overfitting_gap=0.19,
        preprocessing="native_categorical_hgb",
        preprocessing_branch="native_categorical_hgb",
        balancing="none",
        template_id="stage2_histgbm_native_categorical_hpo",
        selection_score=pipeline._selection_score_from_values(0.79, 0.19),
    )
    state.all_results.append(best)
    verdict = JudgeVerdict(
        approved=False,
        score=best.score,
        cv_score=0.75,
        cv_std=0.02,
        leakage_risk="low",
        shap_available=False,
        shap_top_features=[],
        rejection_reasons=["Severe overfitting: train-val gap = 0.190"],
        recommendations=["Add regularization or reduce model complexity"],
    )

    scheduled = pipeline._maybe_schedule_judge_overfit_retry(state, verdict, best)

    assert scheduled is True
    assert state.judge_retry_count == 1
    queued = state.experiment_queue.experiments[-1]
    assert queued.retry_kind == "judge_overfit_retry"
    assert queued.model_name == "HistGradientBoosting"
    assert queued.template_id == "stage2_histgbm_native_categorical_hpo"
    assert queued.preprocessing_branch == "native_categorical_hgb"
    assert queued.hpo_space["max_leaf_nodes"] == {"low": 7, "high": 15}

    scheduled_again = pipeline._maybe_schedule_judge_overfit_retry(state, verdict, best)
    assert scheduled_again is False


def test_judge_overfit_retry_skips_non_hgb(tmp_path: Path) -> None:
    pipeline = V4Pipeline(max_rounds=1, output_dir=str(tmp_path))
    state = V4RunState(run_id="retry2", target_col="target", target_score=0.9, run_dir=str(tmp_path))
    best = ExperimentResult(
        experiment_id="best2",
        experiment_name="rf",
        model_name="RandomForest",
        score=0.78,
        overfitting_gap=0.18,
        preprocessing_branch="count_safe_tree",
        template_id="stage2_rf_count_safe_hpo",
        selection_score=pipeline._selection_score_from_values(0.78, 0.18),
    )
    verdict = JudgeVerdict(
        approved=False,
        score=best.score,
        cv_score=0.74,
        cv_std=0.03,
        leakage_risk="low",
        shap_available=False,
        shap_top_features=[],
        rejection_reasons=["Severe overfitting: train-val gap = 0.180"],
        recommendations=["Add regularization or reduce model complexity"],
    )

    assert pipeline._maybe_schedule_judge_overfit_retry(state, verdict, best) is False
    assert state.experiment_queue.pending_count == 0


def test_finalize_occurs_normally_if_retry_is_not_scheduled(tmp_path: Path) -> None:
    pipeline = V4Pipeline(max_rounds=1, output_dir=str(tmp_path))
    state = V4RunState(
        run_id="final",
        target_col="target",
        target_score=0.9,
        run_dir=str(tmp_path),
        best_score=0.77,
        best_selection_score=0.76,
        best_model_name="RandomForest",
        best_experiment_id="exp-final",
        current_round=1,
    )
    result = ExperimentResult(
        experiment_id="exp-final",
        experiment_name="final",
        model_name="RandomForest",
        score=0.77,
        selection_score=0.76,
    )
    state.all_results.append(result)
    verdict = JudgeVerdict(
        approved=False,
        score=0.77,
        cv_score=0.75,
        cv_std=0.01,
        leakage_risk="low",
        shap_available=False,
        shap_top_features=[],
        rejection_reasons=["Severe overfitting: train-val gap = 0.180"],
        recommendations=["regularize"],
    )

    summary = pipeline._finalize(state, verdict, str(tmp_path))

    assert summary["status"] == "completed"
    assert summary["judge_verdict"]["approved"] is False
    assert summary["validation_backend"] == ""
    assert summary["validation_leakage_safe"] is False


def test_finalize_writes_preprocessing_branch_report(tmp_path: Path) -> None:
    pipeline = V4Pipeline(max_rounds=1, output_dir=str(tmp_path))
    state = V4RunState(
        run_id="branch-report",
        target_col="target",
        target_score=0.9,
        run_dir=str(tmp_path),
        best_score=0.78,
        baseline_score=0.70,
        best_selection_score=0.77,
        best_model_name="LogisticRegression",
        best_experiment_id="best-exp",
        current_round=2,
        processing_pivot_count=1,
        goal_recovery_count=1,
    )
    state.all_results.extend(
        [
            ExperimentResult(
                experiment_id="weak-1",
                experiment_name="rf_count_1",
                model_name="RandomForest",
                score=0.68,
                selection_score=0.68,
                preprocessing_branch="count_safe_tree",
                template_id="stage2_rf_count_safe_hpo",
            ),
            ExperimentResult(
                experiment_id="weak-2",
                experiment_name="rf_count_2",
                model_name="RandomForest",
                score=0.69,
                selection_score=0.69,
                preprocessing_branch="count_safe_tree",
                template_id="stage2_rf_count_safe_hpo",
            ),
            ExperimentResult(
                experiment_id="best-exp",
                experiment_name="logreg_target",
                model_name="LogisticRegression",
                score=0.78,
                selection_score=0.77,
                preprocessing_branch="target_encoder_linear_safe",
                template_id="stage2_logreg_target_encoder_safe",
            ),
        ]
    )
    verdict = JudgeVerdict(
        approved=True,
        score=0.78,
        cv_score=0.76,
        cv_std=0.01,
        leakage_risk="low",
        shap_available=False,
        shap_top_features=[],
        rejection_reasons=[],
        recommendations=[],
    )

    summary = pipeline._finalize(state, verdict, str(tmp_path))

    report_path = Path(summary["preprocessing_branch_report_path"])
    assert report_path.exists()
    assert Path(summary["domain_branch_comparison_path"]).exists()
    assert Path(summary["ceiling_assessment_path"]).exists()
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["goal_recovery_count"] == 1
    assert "count_safe_tree" in payload["weak_preprocessing_branches"]
    assert "target_encoder_linear_safe" in payload["promising_preprocessing_branches"]
    assert payload["branch_summary"]["count_safe_tree"]["run_count"] == 2


def test_second_judge_pass_uses_current_best_after_retry(tmp_path: Path, monkeypatch) -> None:
    pipeline = V4Pipeline(max_rounds=1, output_dir=str(tmp_path))
    state = V4RunState(run_id="judge-pass", target_col="target", target_score=0.9, run_dir=str(tmp_path))
    stable = ExperimentResult(
        experiment_id="stable",
        experiment_name="stable",
        model_name="RandomForest",
        score=0.79,
        overfitting_gap=0.01,
        selection_score=0.785,
    )
    retry_result = ExperimentResult(
        experiment_id="retry",
        experiment_name="judge_overfit_retry_stage2_histgbm_native_categorical_hpo",
        model_name="HistGradientBoosting",
        score=0.80,
        overfitting_gap=0.20,
        selection_score=0.70,
    )
    state.all_results.extend([stable, retry_result])

    seen_ids: list[str] = []

    def fake_validate(**kwargs):
        seen_ids.append(kwargs["result"].experiment_id)
        return JudgeVerdict(
            approved=False,
            score=kwargs["result"].score,
            cv_score=0.75,
            cv_std=0.01,
            leakage_risk="low",
            shap_available=False,
            shap_top_features=[],
            rejection_reasons=["Severe overfitting"],
            recommendations=["regularize"],
        )

    monkeypatch.setattr(pipeline.judge, "validate", fake_validate)

    best_after_retry = max(
        [r for r in state.all_results if r.is_successful],
        key=lambda r: r.selection_score,
    )
    verdict = pipeline._run_judge(
        state,
        pd.DataFrame({"x": [1, 2]}),
        pd.Series([0, 1]),
        pd.DataFrame({"x": [3, 4]}),
        pd.Series([0, 1]),
        best_result_override=best_after_retry,
    )

    assert seen_ids == ["stable"]
    assert verdict.score == stable.score
