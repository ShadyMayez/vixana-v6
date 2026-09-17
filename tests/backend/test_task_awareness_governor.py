from pathlib import Path

from backend.awareness.task_awareness_governor import run_task_awareness_governor


def _base_context() -> dict:
    return {
        "run_id": "awareness_smoke",
        "stage": "stage_2_modeling",
        "task_type": "classification",
        "target_metric": "weighted_f1",
        "target_score": 0.9,
        "dataset_profile": {
            "n_rows": 2781,
            "n_features": 15,
            "missingness_ratio": 0.18,
            "class_imbalance_ratio": 4.8,
            "categorical_feature_count": 5,
            "high_cardinality_feature_count": 1,
        },
        "current_anchor": {
            "model_family": "logistic_regression",
            "model_name": "calibrated_logistic_regression",
            "metric_name": "weighted_f1",
            "score": 0.8463,
            "threshold": 0.6,
            "calibrated": True,
            "is_strong_anchor": True,
            "validation_strategy": "holdout",
        },
        "model_history": [
            {"family": "logistic_regression", "score": 0.8463, "status": "strong_anchor"},
            {"family": "tree_boosting", "score": 0.82, "status": "candidate"},
        ],
        "current_round": 1,
        "max_rounds": 12,
    }


def test_strong_anchor_prefers_anchor_first_or_calibration(tmp_path: Path) -> None:
    report = run_task_awareness_governor(_base_context(), output_dir=tmp_path)
    assert report.decision.strategy_mode in {"anchor_first", "calibration_first"}
    assert (tmp_path / "task_awareness_report.json").exists()


def test_weighted_f1_without_threshold_result_requires_threshold_tuning(tmp_path: Path) -> None:
    report = run_task_awareness_governor(_base_context(), output_dir=tmp_path)
    assert report.decision.threshold_tuning_required is True
    assert report.decision.next_best_action in {"tune_threshold", "exploit_anchor"}


def test_high_cardinality_profile_surfaces_safe_categorical_strategy(tmp_path: Path) -> None:
    report = run_task_awareness_governor(_base_context(), output_dir=tmp_path)
    assert any("high_cardinality_catboost_native" == item["skill_id"] for item in report.skill_recommendations)


def test_stage3_is_recommended_but_not_entered_directly(tmp_path: Path) -> None:
    context = _base_context()
    context["stage3_evidence"] = {"plateau_evidence": True, "requested": True, "gate_unlocked": False}
    context["best_score"] = 0.82
    context["target_score"] = 0.9
    context["current_round"] = 8
    report = run_task_awareness_governor(context, output_dir=tmp_path)
    assert report.decision.decision != "enter_stage3_if_traffic_allows"
    assert report.decision.stage3_gate_recommended is True or report.decision.decision == "request_stage3_gate"
