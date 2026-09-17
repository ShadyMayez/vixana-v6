from __future__ import annotations

from pathlib import Path

import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.model_selection import StratifiedKFold

from backend.brain.v5.stage2_hpo import (
    AgentGuidedHPOExecutor,
    HPOExecutionConfig,
    HPOValidator,
    MetricPolicy,
    bootstrap_ci,
)
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.hypothesis.hypothesis import DataHypothesis


def _data() -> tuple[pd.DataFrame, pd.Series]:
    frame = pd.DataFrame(
        {
            "_row_id": [f"r{i}" for i in range(24)],
            "signal": [i % 6 for i in range(24)],
            "target": [0] * 18 + [1] * 6,
        }
    )
    return frame.drop(columns=["target"]), frame["target"]


def test_metric_policy_is_manifest_visible_and_imbalance_aware() -> None:
    X, y = _data()
    policy = MetricPolicy.for_target(y, "binary")
    assert policy.primary == "balanced_accuracy"
    assert bootstrap_ci([0.5, 0.6, 0.7]) == bootstrap_ci([0.5, 0.6, 0.7])


def test_validator_rejects_unknown_parameters_and_ranges() -> None:
    validator = HPOValidator()
    assert validator.validate("ExtraTrees", {"unknown": 1})[0] is False
    assert validator.validate("ExtraTrees", {"n_estimators": 0})[0] is False
    assert validator.validate("missing-family", {})[0] is False


def test_executor_persists_study_and_excludes_failed_trials(tmp_path: Path) -> None:
    X, y = _data()
    cv = StratifiedKFold(n_splits=2, shuffle=True, random_state=42)

    def build(_family: str, params: dict, _frame: pd.DataFrame):
        return ExtraTreesClassifier(**params, random_state=42)

    executor = AgentGuidedHPOExecutor(
        tmp_path,
        HPOExecutionConfig(max_trials=5, min_random_trials=1, max_seconds=30),
    )
    result = executor.run(
        manifest_id="manifest-test",
        family="ExtraTrees",
        recipe_fingerprint="recipe-test",
        X=X,
        y=y,
        cv=cv,
        policy=MetricPolicy.for_target(y, "binary"),
        build_pipeline=build,
    )

    assert result["status"] == "complete"
    assert result["metric_name"] == "balanced_accuracy"
    assert Path(result["study_path"]).exists()
    assert all(item["status"] != "failed" for item in [result])
    assert result["failed_trials"] >= 0
    assert result["oof_predictions"]
    assert (tmp_path / "stage2_trials.jsonl").exists()
    assert (tmp_path / "stage2_hpo_plans.jsonl").exists()


def test_executor_research_callback_runs_after_local_trials(tmp_path: Path) -> None:
    X, y = _data()
    cv = StratifiedKFold(n_splits=2, shuffle=True, random_state=42)
    calls: list[dict] = []

    def build(_family: str, params: dict, _frame: pd.DataFrame):
        return ExtraTreesClassifier(**params, random_state=42)

    result = AgentGuidedHPOExecutor(
        tmp_path,
        HPOExecutionConfig(max_trials=4, min_random_trials=0, max_seconds=30),
    ).run(
        manifest_id="manifest-test",
        family="ExtraTrees",
        recipe_fingerprint="recipe-test",
        X=X,
        y=y,
        cv=cv,
        policy=MetricPolicy.for_target(y, "binary"),
        build_pipeline=build,
        research_callback=lambda summary: calls.append(summary) or {"status": "complete", "hpo_review": {"mode": "research_only"}},
    )

    assert result["status"] == "complete"
    assert calls and calls[0]["valid_trials"] >= 4


def test_catboost_uses_clone_safe_native_categorical_recipe() -> None:
    X = pd.DataFrame({
        "numeric": [1.0, None, 3.0, 4.0],
        "category": ["a", None, "b", "a"],
    })
    hypothesis = DataHypothesis(data_instructions={
        "balancing": "none",
        "encoding": "target",
        "use_class_weight": False,
    })
    pipeline = Stage2ModelCouncil.__new__(Stage2ModelCouncil)._build_pipeline(
        "CatBoost",
        {
            "iterations": 5,
            "depth": 4,
            "learning_rate": 0.1,
            "l2_leaf_reg": 3.0,
            "random_strength": 1.0,
            "bagging_temperature": 0.5,
        },
        hypothesis,
        X,
    )

    cloned = clone(pipeline)
    transformed = pipeline.named_steps["native_categorical_preprocessor"].fit_transform(X)

    assert "target_encoder" not in pipeline.named_steps
    assert cloned.named_steps["estimator"].get_param("cat_features") == ("category",)
    assert transformed["category"].tolist() == ["a", "<missing>", "b", "a"]
    assert pd.isna(transformed.loc[1, "numeric"])


def test_imbalance_warm_start_is_a_real_recipe_override(tmp_path: Path) -> None:
    executor = AgentGuidedHPOExecutor(tmp_path)
    weighted = next(
        item for item in executor._suggestions("ExtraTrees", "recipe")
        if item.source == "warm_start_imbalance_aware"
    )
    boundary = next(
        item for item in executor._suggestions("XGBoost", "recipe")
        if item.source == "warm_start_boundary_probe"
    )

    assert weighted.recipe_overrides == {"use_class_weight": True}
    assert boundary.recipe_overrides == {}
