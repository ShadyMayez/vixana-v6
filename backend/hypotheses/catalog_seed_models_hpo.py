from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .schemas import (
    CalibrationStrategy,
    EnsembleStrategy,
    FeaturePolicy,
    HPOSearchSpace,
    HypothesisKind,
    HypothesisStage,
    HypothesisStatus,
    HypothesisTemplate,
    HypothesisTier,
    ModelPolicy,
    NeuralPolicy,
    PreprocessingPolicy,
    ProblemSignal,
    TaskType,
    ThresholdStrategy,
    validate_template_safety,
)

MODEL_HPO_CATALOG_NAME = "classical_model_hpo_hypothesis_catalog"
MODEL_HPO_CATALOG_ARTIFACT = "hypothesis_catalog_models_hpo.json"


def _template(
    hypothesis_id: str,
    name: str,
    description: str,
    kind: HypothesisKind,
    stage: HypothesisStage,
    tier: HypothesisTier,
    task_types: list[TaskType] = None,
    problem_signals: list[ProblemSignal] = None,
    preprocessing: PreprocessingPolicy = None,
    feature_policy: FeaturePolicy = None,
    model_policy: ModelPolicy = None,
    hpo_space: HPOSearchSpace = None,
    neural_policy: NeuralPolicy = None,
    calibration: CalibrationStrategy = CalibrationStrategy.NONE,
    thresholding: ThresholdStrategy = ThresholdStrategy.NONE,
    ensemble: EnsembleStrategy = EnsembleStrategy.NONE,
    estimated_cost: float = 1.0,
    expected_gain: float = 0.0,
    risk_level: str = "safe",
    requires_stage_3_gate: bool = False,
    requires_gpu: bool = False,
    requires_optional_dependency: bool = False,
    optional_dependencies: list[str] = None,
    blocked_if: list[str] = None,
    recommended_if: list[str] = None,
    status: HypothesisStatus = HypothesisStatus.ACTIVE,
) -> HypothesisTemplate:
    # Auto-adjust requires_stage_3_gate for Stage 3
    if stage == HypothesisStage.STAGE_3_ADVANCED_LAB:
        requires_stage_3_gate = True

    # Auto-adjust GPU optional/advanced requirement
    if requires_gpu:
        requires_optional_dependency = True
        tier = HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED
        if not optional_dependencies:
            optional_dependencies = ["cuda-toolkit"]

    return HypothesisTemplate(
        hypothesis_id=hypothesis_id,
        name=name,
        description=description,
        kind=kind,
        stage=stage,
        tier=tier,
        task_types=task_types or [TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION, TaskType.REGRESSION],
        problem_signals=problem_signals or [],
        preprocessing=preprocessing or PreprocessingPolicy(),
        feature_policy=feature_policy or FeaturePolicy(),
        model_policy=model_policy or ModelPolicy(),
        hpo_space=hpo_space or HPOSearchSpace(),
        neural_policy=neural_policy or NeuralPolicy(),
        calibration=calibration,
        thresholding=thresholding,
        ensemble=ensemble,
        estimated_cost=estimated_cost,
        expected_gain=expected_gain,
        risk_level=risk_level,
        requires_stage_3_gate=requires_stage_3_gate,
        requires_gpu=requires_gpu,
        requires_optional_dependency=requires_optional_dependency,
        optional_dependencies=optional_dependencies or [],
        blocked_if=blocked_if or [],
        recommended_if=recommended_if or [],
        status=status,
        keeper_rule="BestModelKeeper only",
        privacy_rule="No raw rows, targets, predictions, private paths, secrets, or unredacted logs",
        execution_authority="scheduler_only",
    )


def _hpo_space(hpo_space_id: str, search_strategy: str, param_grids: dict[str, Any]) -> HPOSearchSpace:
    return HPOSearchSpace(
        hpo_space_id=hpo_space_id,
        search_strategy=search_strategy,
        param_grids=param_grids,
    )


def _validate_unique_ids(templates: list[HypothesisTemplate]) -> None:
    ids = [t.hypothesis_id for t in templates]
    duplicates = set(x for x in ids if ids.count(x) > 1)
    if duplicates:
        raise ValueError(f"Duplicate hypothesis IDs found in catalog: {duplicates}")


def _safe_catalog_summary(templates: list[HypothesisTemplate]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "total_count": len(templates),
        "by_tier": {},
        "by_kind": {},
        "by_stage": {},
    }
    for t in templates:
        summary["by_tier"][t.tier.value] = summary["by_tier"].get(t.tier.value, 0) + 1
        summary["by_kind"][t.kind.value] = summary["by_kind"].get(t.kind.value, 0) + 1
        summary["by_stage"][t.stage.value] = summary["by_stage"].get(t.stage.value, 0) + 1
    return summary


def build_model_hpo_hypotheses() -> list[HypothesisTemplate]:
    templates: list[HypothesisTemplate] = []

    # ==========================================
    # 1. FAST BASELINE HYPOTHESES (12 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="baseline_logistic_l2_binary",
        name="Baseline L2 Logistic Regression Binary",
        description="Low cost Ridge-regularized logistic regression for fast baseline class prediction.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_0_FAST_BASELINE,
        task_types=[TaskType.BINARY_CLASSIFICATION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="logistic_regression"),
        estimated_cost=0.5,
        expected_gain=0.1,
    ))

    templates.append(_template(
        hypothesis_id="baseline_logistic_l2_multiclass",
        name="Baseline L2 Logistic Regression Multiclass",
        description="Low cost multinomial Ridge-regularized logistic regression baseline.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_0_FAST_BASELINE,
        task_types=[TaskType.MULTICLASS_CLASSIFICATION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="logistic_regression"),
        estimated_cost=0.6,
        expected_gain=0.08,
    ))

    templates.append(_template(
        hypothesis_id="baseline_ridge_regression",
        name="Baseline Ridge Regression",
        description="Simple regularized linear regression baseline.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_0_FAST_BASELINE,
        task_types=[TaskType.REGRESSION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="ridge_classifier"),
        estimated_cost=0.4,
        expected_gain=0.08,
    ))

    templates.append(_template(
        hypothesis_id="baseline_hist_gradient_boosting_classification",
        name="Baseline HistGradientBoosting Classifier",
        description="Fast histogram-based gradient boosting classifier with default hyperparams.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="hist_gradient_boosting"),
        estimated_cost=1.0,
        expected_gain=0.25,
    ))

    templates.append(_template(
        hypothesis_id="baseline_hist_gradient_boosting_regression",
        name="Baseline HistGradientBoosting Regressor",
        description="Fast histogram-based gradient boosting regressor with default hyperparams.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="hist_gradient_boosting"),
        estimated_cost=1.0,
        expected_gain=0.22,
    ))

    templates.append(_template(
        hypothesis_id="baseline_random_forest_small_classification",
        name="Small RandomForest Classifier Baseline",
        description="Low tree-count Random Forest classifier for fast initial cycle diversity.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="random_forest_classifier"),
        estimated_cost=1.1,
        expected_gain=0.18,
    ))

    templates.append(_template(
        hypothesis_id="baseline_random_forest_small_regression",
        name="Small RandomForest Regressor Baseline",
        description="Low tree-count Random Forest regressor for fast initial cycle diversity.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="random_forest_classifier"),
        estimated_cost=1.1,
        expected_gain=0.16,
    ))

    templates.append(_template(
        hypothesis_id="baseline_extra_trees_small_classification",
        name="Small ExtraTrees Classifier Baseline",
        description="Fast extra-trees ensemble classifier with high variance.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="extra_trees_classifier"),
        estimated_cost=1.0,
        expected_gain=0.2,
    ))

    templates.append(_template(
        hypothesis_id="baseline_extra_trees_small_regression",
        name="Small ExtraTrees Regressor Baseline",
        description="Fast extra-trees ensemble regressor with high variance.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="extra_trees_classifier"),
        estimated_cost=1.0,
        expected_gain=0.18,
    ))

    templates.append(_template(
        hypothesis_id="baseline_gaussian_nb_classification",
        name="Gaussian Naive Bayes Classifier",
        description="Low cost probabilistic baseline classifier using gaussian density approximations.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_0_FAST_BASELINE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="naive_bayes", model_type="ridge_classifier"),
        estimated_cost=0.3,
        expected_gain=0.05,
    ))

    templates.append(_template(
        hypothesis_id="baseline_knn_small_classification",
        name="Small KNN Classifier Baseline",
        description="K-Nearest Neighbors baseline classifier (default k=5, standard scaled).",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="knn", model_type="ridge_classifier"),
        estimated_cost=0.8,
        expected_gain=0.1,
        recommended_if=["small_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="baseline_knn_small_regression",
        name="Small KNN Regressor Baseline",
        description="K-Nearest Neighbors baseline regressor (default k=5, standard scaled).",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="knn", model_type="ridge_classifier"),
        estimated_cost=0.8,
        expected_gain=0.08,
        recommended_if=["small_dataset"],
    ))

    # ==========================================
    # 2. LIGHTGBM HYPOTHESES (13 templates)
    # ==========================================
    lgbm_default_grid = {
        "strategy": "none",
        "params": {
            "n_estimators": {"type": "int", "default": 100},
            "learning_rate": {"type": "float", "default": 0.1},
        }
    }
    lgbm_small_grid = {
        "strategy": "bounded_grid",
        "max_trials": 6,
        "params": {
            "n_estimators": {"type": "choice", "values": [100, 200]},
            "learning_rate": {"type": "choice", "values": [0.05, 0.1]},
            "num_leaves": {"type": "choice", "values": [31, 63]},
        }
    }
    lgbm_flaml_grid = {
        "strategy": "flaml_bounded",
        "time_budget_seconds": 60,
        "params": {
            "n_estimators": {"type": "int", "low": 50, "high": 500},
            "learning_rate": {"type": "float_log", "low": 0.01, "high": 0.2},
            "num_leaves": {"type": "int", "low": 15, "high": 127},
            "max_depth": {"type": "choice", "values": [3, 5, 7, -1]},
            "min_child_samples": {"type": "int", "low": 10, "high": 100},
            "subsample": {"type": "float", "low": 0.6, "high": 1.0},
            "colsample_bytree": {"type": "float", "low": 0.6, "high": 1.0},
        }
    }
    lgbm_optuna_grid = {
        "strategy": "optuna_bounded",
        "max_trials": 12,
        "params": {
            **lgbm_flaml_grid["params"],
            "reg_alpha": {"type": "float_log", "low": 1e-3, "high": 10.0},
            "reg_lambda": {"type": "float_log", "low": 1e-3, "high": 10.0},
        }
    }

    templates.append(_template(
        hypothesis_id="lgbm_fast_default_classification",
        name="LightGBM Default Classifier",
        description="Fast LightGBM classification baseline using standard parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        hpo_space=_hpo_space("lgbm_default", "default", lgbm_default_grid),
        estimated_cost=1.2,
        expected_gain=0.3,
        requires_optional_dependency=True,
        optional_dependencies=["lightgbm"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_fast_default_regression",
        name="LightGBM Default Regressor",
        description="Fast LightGBM regression baseline using standard parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        hpo_space=_hpo_space("lgbm_default", "default", lgbm_default_grid),
        estimated_cost=1.2,
        expected_gain=0.28,
        requires_optional_dependency=True,
        optional_dependencies=["lightgbm"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_small_hpo_classification",
        name="LightGBM Small Grid Classifier",
        description="LightGBM classifier with a minor search grid over estimators and leaf counts.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        hpo_space=_hpo_space("lgbm_small", "grid", lgbm_small_grid),
        estimated_cost=1.8,
        expected_gain=0.33,
        requires_optional_dependency=True,
        optional_dependencies=["lightgbm"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_small_hpo_regression",
        name="LightGBM Small Grid Regressor",
        description="LightGBM regressor with a minor search grid over estimators and leaf counts.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        hpo_space=_hpo_space("lgbm_small", "grid", lgbm_small_grid),
        estimated_cost=1.8,
        expected_gain=0.3,
        requires_optional_dependency=True,
        optional_dependencies=["lightgbm"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_low_learning_rate_more_trees",
        name="LightGBM Low Learning Rate Classifier",
        description="Uses n_estimators=1000 and learning_rate=0.01 with early stopping to prevent overfit.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        estimated_cost=2.0,
        expected_gain=0.35,
        requires_optional_dependency=True,
        optional_dependencies=["lightgbm"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_regularized_high_cardinality",
        name="LightGBM High Cardinality Regularization",
        description="Tunes min_child_samples=50 and L2 penalty for high-cardinality targets.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.HIGH_CARDINALITY],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        estimated_cost=1.5,
        expected_gain=0.32,
        requires_optional_dependency=True,
        optional_dependencies=["lightgbm"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_imbalanced_classification",
        name="LightGBM Imbalanced Target Class Weight",
        description="Applies target class weighting for imbalanced classification tasks.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CLASS_IMBALANCE],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        estimated_cost=1.3,
        expected_gain=0.34,
        requires_optional_dependency=True,
        optional_dependencies=["lightgbm"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_large_dataset_fast",
        name="LightGBM Large Dataset Fast Config",
        description="Optimized parameter bounds for quick tree building on datasets with >100k rows.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.LARGE_DATASET],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        estimated_cost=1.5,
        expected_gain=0.3,
        requires_optional_dependency=True,
        optional_dependencies=["lightgbm"],
        recommended_if=["large_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_many_features_colsample",
        name="LightGBM Column Subsample",
        description="Forces colsample_bytree=0.6 to improve diversity when features count is high.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.MANY_FEATURES],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        estimated_cost=1.2,
        expected_gain=0.31,
        requires_optional_dependency=True,
        optional_dependencies=["lightgbm"],
        recommended_if=["many_features"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_flaml_bounded_classification",
        name="LightGBM FLAML Bounded Classifier",
        description="Runs time-budgeted grid search for LightGBM classification using FLAML default spaces.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        hpo_space=_hpo_space("lgbm_flaml", "flaml_bounded", lgbm_flaml_grid),
        estimated_cost=3.0,
        expected_gain=0.38,
        requires_optional_dependency=True,
        optional_dependencies=["flaml", "lightgbm"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_flaml_bounded_regression",
        name="LightGBM FLAML Bounded Regressor",
        description="Runs time-budgeted grid search for LightGBM regression using FLAML default spaces.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        hpo_space=_hpo_space("lgbm_flaml", "flaml_bounded", lgbm_flaml_grid),
        estimated_cost=3.0,
        expected_gain=0.36,
        requires_optional_dependency=True,
        optional_dependencies=["flaml", "lightgbm"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_optuna_bounded_classification",
        name="LightGBM Optuna Bayesian Classifier",
        description="Advanced Optuna hyperparameter optimization for LightGBM classifier. Heavy compute.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        hpo_space=_hpo_space("lgbm_optuna", "optuna_bounded", lgbm_optuna_grid),
        estimated_cost=5.0,
        expected_gain=0.42,
        requires_optional_dependency=True,
        optional_dependencies=["optuna", "lightgbm"],
    ))

    templates.append(_template(
        hypothesis_id="lgbm_optuna_bounded_regression",
        name="LightGBM Optuna Bayesian Regressor",
        description="Advanced Optuna hyperparameter optimization for LightGBM regressor. Heavy compute.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="lightgbm"),
        hpo_space=_hpo_space("lgbm_optuna", "optuna_bounded", lgbm_optuna_grid),
        estimated_cost=5.0,
        expected_gain=0.4,
        requires_optional_dependency=True,
        optional_dependencies=["optuna", "lightgbm"],
    ))

    # ==========================================
    # 3. XGBOOST HYPOTHESES (10 templates)
    # ==========================================
    xgb_default_grid = {
        "strategy": "none",
        "params": {
            "n_estimators": {"type": "int", "default": 100},
            "learning_rate": {"type": "float", "default": 0.1},
        }
    }
    xgb_small_grid = {
        "strategy": "bounded_grid",
        "max_trials": 6,
        "params": {
            "n_estimators": {"type": "choice", "values": [100, 200]},
            "learning_rate": {"type": "choice", "values": [0.05, 0.1]},
            "max_depth": {"type": "choice", "values": [3, 6]},
        }
    }
    xgb_optuna_grid = {
        "strategy": "optuna_bounded",
        "max_trials": 12,
        "params": {
            "n_estimators": {"type": "int", "low": 50, "high": 500},
            "learning_rate": {"type": "float_log", "low": 0.01, "high": 0.2},
            "max_depth": {"type": "int", "low": 3, "high": 9},
            "min_child_weight": {"type": "int", "low": 1, "high": 10},
            "subsample": {"type": "float", "low": 0.6, "high": 1.0},
            "colsample_bytree": {"type": "float", "low": 0.6, "high": 1.0},
            "gamma": {"type": "float", "low": 0.0, "high": 5.0},
            "reg_alpha": {"type": "float_log", "low": 1e-3, "high": 10.0},
            "reg_lambda": {"type": "float_log", "low": 1e-3, "high": 10.0},
        }
    }

    templates.append(_template(
        hypothesis_id="xgb_fast_default_classification",
        name="XGBoost Default Classifier",
        description="Fast XGBoost classification baseline using standard parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="xgboost"),
        hpo_space=_hpo_space("xgb_default", "default", xgb_default_grid),
        estimated_cost=1.5,
        expected_gain=0.32,
        requires_optional_dependency=True,
        optional_dependencies=["xgboost"],
    ))

    templates.append(_template(
        hypothesis_id="xgb_fast_default_regression",
        name="XGBoost Default Regressor",
        description="Fast XGBoost regression baseline using standard parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="xgboost"),
        hpo_space=_hpo_space("xgb_default", "default", xgb_default_grid),
        estimated_cost=1.5,
        expected_gain=0.3,
        requires_optional_dependency=True,
        optional_dependencies=["xgboost"],
    ))

    templates.append(_template(
        hypothesis_id="xgb_small_hpo_classification",
        name="XGBoost Small Grid Classifier",
        description="XGBoost classifier with a minor search grid over estimators and depth.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="xgboost"),
        hpo_space=_hpo_space("xgb_small", "grid", xgb_small_grid),
        estimated_cost=2.2,
        expected_gain=0.35,
        requires_optional_dependency=True,
        optional_dependencies=["xgboost"],
    ))

    templates.append(_template(
        hypothesis_id="xgb_small_hpo_regression",
        name="XGBoost Small Grid Regressor",
        description="XGBoost regressor with a minor search grid over estimators and depth.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="xgboost"),
        hpo_space=_hpo_space("xgb_small", "grid", xgb_small_grid),
        estimated_cost=2.2,
        expected_gain=0.33,
        requires_optional_dependency=True,
        optional_dependencies=["xgboost"],
    ))

    templates.append(_template(
        hypothesis_id="xgb_regularized_classification",
        name="XGBoost Regularized Classifier",
        description="Classifier with high gamma and L1/L2 penalties to prevent overfitting.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="xgboost"),
        estimated_cost=1.8,
        expected_gain=0.34,
        requires_optional_dependency=True,
        optional_dependencies=["xgboost"],
    ))

    templates.append(_template(
        hypothesis_id="xgb_regularized_regression",
        name="XGBoost Regularized Regressor",
        description="Regressor with high gamma and L1/L2 penalties to prevent overfitting.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="xgboost"),
        estimated_cost=1.8,
        expected_gain=0.32,
        requires_optional_dependency=True,
        optional_dependencies=["xgboost"],
    ))

    templates.append(_template(
        hypothesis_id="xgb_imbalanced_classification",
        name="XGBoost Imbalanced Scale Weight",
        description="Sets scale_pos_weight based on target positive ratio.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION],
        problem_signals=[ProblemSignal.CLASS_IMBALANCE],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="xgboost"),
        estimated_cost=1.6,
        expected_gain=0.35,
        requires_optional_dependency=True,
        optional_dependencies=["xgboost"],
    ))

    templates.append(_template(
        hypothesis_id="xgb_many_features_colsample",
        name="XGBoost Column Sampling",
        description="Reduces column sampling by tree to 0.5 to prevent noise in feature rich datasets.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.MANY_FEATURES],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="xgboost"),
        estimated_cost=1.5,
        expected_gain=0.33,
        requires_optional_dependency=True,
        optional_dependencies=["xgboost"],
        recommended_if=["many_features"],
    ))

    templates.append(_template(
        hypothesis_id="xgb_optuna_bounded_classification",
        name="XGBoost Optuna Bayesian Classifier",
        description="Bayesian optimization search over estimators, depth, and regularizers using Optuna.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="xgboost"),
        hpo_space=_hpo_space("xgb_optuna", "optuna_bounded", xgb_optuna_grid),
        estimated_cost=5.5,
        expected_gain=0.43,
        requires_optional_dependency=True,
        optional_dependencies=["optuna", "xgboost"],
    ))

    templates.append(_template(
        hypothesis_id="xgb_optuna_bounded_regression",
        name="XGBoost Optuna Bayesian Regressor",
        description="Bayesian optimization search over estimators, depth, and regularizers using Optuna.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="xgboost"),
        hpo_space=_hpo_space("xgb_optuna", "optuna_bounded", xgb_optuna_grid),
        estimated_cost=5.5,
        expected_gain=0.41,
        requires_optional_dependency=True,
        optional_dependencies=["optuna", "xgboost"],
    ))

    # ==========================================
    # 4. CATBOOST HYPOTHESES (10 templates)
    # ==========================================
    cat_default_grid = {
        "strategy": "none",
        "params": {
            "iterations": {"type": "int", "default": 200},
            "learning_rate": {"type": "float", "default": 0.05},
        }
    }
    cat_small_grid = {
        "strategy": "bounded_grid",
        "max_trials": 4,
        "params": {
            "iterations": {"type": "choice", "values": [200, 400]},
            "depth": {"type": "choice", "values": [4, 6]},
        }
    }
    cat_optuna_grid = {
        "strategy": "optuna_bounded",
        "max_trials": 10,
        "params": {
            "iterations": {"type": "int", "low": 100, "high": 600},
            "learning_rate": {"type": "float_log", "low": 0.01, "high": 0.15},
            "depth": {"type": "int", "low": 4, "high": 8},
            "l2_leaf_reg": {"type": "float_log", "low": 1.0, "high": 10.0},
            "random_strength": {"type": "float", "low": 1e-9, "high": 10.0},
            "border_count": {"type": "choice", "values": [32, 128, 254]},
        }
    }

    templates.append(_template(
        hypothesis_id="catboost_fast_default_classification",
        name="CatBoost Default Classifier",
        description="Fast CatBoost classification baseline using standard parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="catboost"),
        hpo_space=_hpo_space("catboost_default", "default", cat_default_grid),
        estimated_cost=1.6,
        expected_gain=0.34,
        requires_optional_dependency=True,
        optional_dependencies=["catboost"],
    ))

    templates.append(_template(
        hypothesis_id="catboost_fast_default_regression",
        name="CatBoost Default Regressor",
        description="Fast CatBoost regression baseline using standard parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="catboost"),
        hpo_space=_hpo_space("catboost_default", "default", cat_default_grid),
        estimated_cost=1.6,
        expected_gain=0.32,
        requires_optional_dependency=True,
        optional_dependencies=["catboost"],
    ))

    templates.append(_template(
        hypothesis_id="catboost_native_categorical_classification",
        name="CatBoost Native Categorical Classifier",
        description="Leverages native CatBoost categorical encoders. Bypasses target encoding.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES],
        preprocessing=PreprocessingPolicy(encoding_strategy="none"),
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="catboost"),
        estimated_cost=2.0,
        expected_gain=0.38,
        requires_optional_dependency=True,
        optional_dependencies=["catboost"],
        recommended_if=["categorical_ratio > 0.1"],
    ))

    templates.append(_template(
        hypothesis_id="catboost_native_categorical_regression",
        name="CatBoost Native Categorical Regressor",
        description="Leverages native CatBoost categorical encoders. Bypasses target encoding.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES],
        preprocessing=PreprocessingPolicy(encoding_strategy="none"),
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="catboost"),
        estimated_cost=2.0,
        expected_gain=0.36,
        requires_optional_dependency=True,
        optional_dependencies=["catboost"],
        recommended_if=["categorical_ratio > 0.1"],
    ))

    templates.append(_template(
        hypothesis_id="catboost_small_hpo_classification",
        name="CatBoost Small Grid Classifier",
        description="CatBoost classifier with a minor search grid over estimators and depth.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="catboost"),
        hpo_space=_hpo_space("catboost_small", "grid", cat_small_grid),
        estimated_cost=2.2,
        expected_gain=0.37,
        requires_optional_dependency=True,
        optional_dependencies=["catboost"],
    ))

    templates.append(_template(
        hypothesis_id="catboost_small_hpo_regression",
        name="CatBoost Small Grid Regressor",
        description="CatBoost regressor with a minor search grid over estimators and depth.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="catboost"),
        hpo_space=_hpo_space("catboost_small", "grid", cat_small_grid),
        estimated_cost=2.2,
        expected_gain=0.35,
        requires_optional_dependency=True,
        optional_dependencies=["catboost"],
    ))

    templates.append(_template(
        hypothesis_id="catboost_imbalanced_classification",
        name="CatBoost Imbalanced Class Weights",
        description="Applies native class weighting for imbalanced classification tasks.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CLASS_IMBALANCE],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="catboost"),
        estimated_cost=1.8,
        expected_gain=0.36,
        requires_optional_dependency=True,
        optional_dependencies=["catboost"],
    ))

    templates.append(_template(
        hypothesis_id="catboost_high_cardinality_native",
        name="CatBoost Native High Cardinality",
        description="Optimized native CatBoost configs for high-cardinality categorical features.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.HIGH_CARDINALITY],
        preprocessing=PreprocessingPolicy(encoding_strategy="none"),
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="catboost"),
        estimated_cost=2.4,
        expected_gain=0.38,
        requires_optional_dependency=True,
        optional_dependencies=["catboost"],
        recommended_if=["high_cardinality"],
    ))

    templates.append(_template(
        hypothesis_id="catboost_optuna_bounded_classification",
        name="CatBoost Optuna Bayesian Classifier",
        description="Bayesian optimization search over iterations, depth, and borders using Optuna. Heavy compute.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="catboost"),
        hpo_space=_hpo_space("catboost_optuna", "optuna_bounded", cat_optuna_grid),
        estimated_cost=6.0,
        expected_gain=0.44,
        requires_optional_dependency=True,
        optional_dependencies=["optuna", "catboost"],
    ))

    templates.append(_template(
        hypothesis_id="catboost_optuna_bounded_regression",
        name="CatBoost Optuna Bayesian Regressor",
        description="Bayesian optimization search over iterations, depth, and borders using Optuna. Heavy compute.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="catboost"),
        hpo_space=_hpo_space("catboost_optuna", "optuna_bounded", cat_optuna_grid),
        estimated_cost=6.0,
        expected_gain=0.42,
        requires_optional_dependency=True,
        optional_dependencies=["optuna", "catboost"],
    ))

    # ==========================================
    # 5. RANDOMFOREST / EXTRATREES (11 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="rf_fast_classification",
        name="RandomForest Classifier Baseline",
        description="Standard scikit-learn Random Forest classifier with default parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="random_forest_classifier"),
        estimated_cost=1.2,
        expected_gain=0.22,
    ))

    templates.append(_template(
        hypothesis_id="rf_fast_regression",
        name="RandomForest Regressor Baseline",
        description="Standard scikit-learn Random Forest regressor with default parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="random_forest_classifier"),
        estimated_cost=1.2,
        expected_gain=0.2,
    ))

    templates.append(_template(
        hypothesis_id="rf_balanced_classification",
        name="RandomForest Balanced Weights",
        description="Random Forest classifier utilizing balanced class weights for imbalanced data.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CLASS_IMBALANCE],
        model_policy=ModelPolicy(model_family="random_forest", model_type="random_forest_classifier"),
        estimated_cost=1.3,
        expected_gain=0.25,
    ))

    templates.append(_template(
        hypothesis_id="rf_small_hpo_classification",
        name="RandomForest Grid Classifier",
        description="Grid search over estimators and depth for RandomForest classifier.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="random_forest_classifier"),
        estimated_cost=2.0,
        expected_gain=0.26,
    ))

    templates.append(_template(
        hypothesis_id="rf_small_hpo_regression",
        name="RandomForest Grid Regressor",
        description="Grid search over estimators and depth for RandomForest regressor.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="random_forest_classifier"),
        estimated_cost=2.0,
        expected_gain=0.24,
    ))

    templates.append(_template(
        hypothesis_id="rf_many_features_sqrt",
        name="RandomForest Subsample Features",
        description="Sets max_features='sqrt' to increase variance in high dimensional datasets.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.MANY_FEATURES],
        model_policy=ModelPolicy(model_family="random_forest", model_type="random_forest_classifier"),
        estimated_cost=1.2,
        expected_gain=0.23,
        recommended_if=["many_features"],
    ))

    templates.append(_template(
        hypothesis_id="extra_trees_fast_classification",
        name="ExtraTrees Classifier Baseline",
        description="Standard scikit-learn ExtraTrees classifier with default parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="extra_trees_classifier"),
        estimated_cost=1.1,
        expected_gain=0.23,
    ))

    templates.append(_template(
        hypothesis_id="extra_trees_fast_regression",
        name="ExtraTrees Regressor Baseline",
        description="Standard scikit-learn ExtraTrees regressor with default parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="extra_trees_classifier"),
        estimated_cost=1.1,
        expected_gain=0.21,
    ))

    templates.append(_template(
        hypothesis_id="extra_trees_small_hpo_classification",
        name="ExtraTrees Grid Classifier",
        description="Grid search over estimators and depth for ExtraTrees classifier.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="extra_trees_classifier"),
        estimated_cost=1.8,
        expected_gain=0.25,
    ))

    templates.append(_template(
        hypothesis_id="extra_trees_small_hpo_regression",
        name="ExtraTrees Grid Regressor",
        description="Grid search over estimators and depth for ExtraTrees regressor.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="random_forest", model_type="extra_trees_classifier"),
        estimated_cost=1.8,
        expected_gain=0.23,
    ))

    templates.append(_template(
        hypothesis_id="extra_trees_many_features",
        name="ExtraTrees Subsample Features",
        description="Sets max_features='sqrt' to increase variance in high dimensional datasets.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.MANY_FEATURES],
        model_policy=ModelPolicy(model_family="random_forest", model_type="extra_trees_classifier"),
        estimated_cost=1.1,
        expected_gain=0.24,
        recommended_if=["many_features"],
    ))

    # ==========================================
    # 6. HISTGRADIENTBOOSTING (6 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="hgb_fast_classification",
        name="HistGradientBoosting Classifier Baseline",
        description="Histogram-based gradient boosting classifier with default parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="hist_gradient_boosting"),
        estimated_cost=1.1,
        expected_gain=0.26,
    ))

    templates.append(_template(
        hypothesis_id="hgb_fast_regression",
        name="HistGradientBoosting Regressor Baseline",
        description="Histogram-based gradient boosting regressor with default parameters.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="hist_gradient_boosting"),
        estimated_cost=1.1,
        expected_gain=0.24,
    ))

    templates.append(_template(
        hypothesis_id="hgb_small_hpo_classification",
        name="HistGradientBoosting Grid Classifier",
        description="Grid search over estimators and depth for HistGradientBoosting classifier.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="hist_gradient_boosting"),
        estimated_cost=1.8,
        expected_gain=0.28,
    ))

    templates.append(_template(
        hypothesis_id="hgb_small_hpo_regression",
        name="HistGradientBoosting Grid Regressor",
        description="Grid search over estimators and depth for HistGradientBoosting regressor.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="hist_gradient_boosting"),
        estimated_cost=1.8,
        expected_gain=0.26,
    ))

    templates.append(_template(
        hypothesis_id="hgb_missing_values_native",
        name="HistGradientBoosting Native Missingness",
        description="Leverages native missing-value support in HistGradientBoosting. No imputation.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.MISSING_VALUES],
        preprocessing=PreprocessingPolicy(missing_strategy="none"),
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="hist_gradient_boosting"),
        estimated_cost=1.1,
        expected_gain=0.28,
        recommended_if=["missing_ratio > 0.05"],
    ))

    templates.append(_template(
        hypothesis_id="hgb_monotonic_optional",
        name="HistGradientBoosting Monotonic Constraints",
        description="HistGradientBoosting with monotonic constraints to force safe bounds.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        model_policy=ModelPolicy(model_family="gradient_boosting", model_type="hist_gradient_boosting"),
        estimated_cost=2.2,
        expected_gain=0.25,
    ))

    # ==========================================
    # 7. LINEAR / REGULARIZED (11 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="logistic_l2_standard_scaled",
        name="Logistic Regression L2 Scaled",
        description="Ridge regularized logistic regression. Recommended standard scaled preprocessing.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="logistic_regression"),
        estimated_cost=0.8,
        expected_gain=0.15,
    ))

    templates.append(_template(
        hypothesis_id="logistic_l1_sparse_selection",
        name="Logistic Regression L1 Sparse Selection",
        description="Lasso regularized logistic regression. Good for feature pruning and sparse models.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="logistic_regression"),
        estimated_cost=1.2,
        expected_gain=0.18,
        recommended_if=["many_features"],
    ))

    templates.append(_template(
        hypothesis_id="logistic_elasticnet_saga",
        name="Logistic Regression ElasticNet SAGA",
        description="ElasticNet regularization trained with SAGA optimizer. Standard scaled.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="logistic_regression"),
        estimated_cost=1.5,
        expected_gain=0.2,
    ))

    templates.append(_template(
        hypothesis_id="logistic_balanced_class_weight",
        name="Logistic Regression Balanced Weights",
        description="Logistic regression utilizing balanced class weights to offset target imbalance.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CLASS_IMBALANCE],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="logistic_regression"),
        estimated_cost=0.9,
        expected_gain=0.18,
    ))

    templates.append(_template(
        hypothesis_id="linear_sgd_classifier_fast",
        name="SGDClassifier Fast Linear Classifier",
        description="Fast stochastic gradient descent linear classifier for massive datasets.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="logistic_regression"),
        estimated_cost=0.6,
        expected_gain=0.14,
        recommended_if=["large_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="ridge_regression_scaled",
        name="Ridge Regression Standard Scaled",
        description="L2-regularized linear regression baseline. Scaling required.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="ridge_classifier"),
        estimated_cost=0.5,
        expected_gain=0.12,
    ))

    templates.append(_template(
        hypothesis_id="lasso_regression_sparse_selection",
        name="Lasso Regression Scaled",
        description="L1-regularized linear regression for sparse regression tasks.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="ridge_classifier"),
        estimated_cost=0.8,
        expected_gain=0.14,
        recommended_if=["many_features"],
    ))

    templates.append(_template(
        hypothesis_id="elasticnet_regression_scaled",
        name="ElasticNet Regression Scaled",
        description="L1 + L2 regularized linear regression. Scaling required.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="ridge_classifier"),
        estimated_cost=1.0,
        expected_gain=0.16,
    ))

    templates.append(_template(
        hypothesis_id="sgd_regressor_fast",
        name="SGDRegressor Fast Linear Regressor",
        description="Fast stochastic gradient descent linear regressor for massive datasets.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="linear", model_type="ridge_classifier"),
        estimated_cost=0.5,
        expected_gain=0.12,
        recommended_if=["large_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="linear_svm_classification_scaled",
        name="Linear SVM Classifier Scaled",
        description="Linear Support Vector Machine classifier with standard scaling.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="svm", model_type="ridge_classifier"),
        estimated_cost=1.2,
        expected_gain=0.18,
        recommended_if=["small_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="linear_svr_regression_scaled",
        name="Linear SVM Regressor Scaled",
        description="Linear Support Vector Regression with standard scaling.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="svm", model_type="ridge_classifier"),
        estimated_cost=1.2,
        expected_gain=0.16,
        recommended_if=["small_dataset"],
    ))

    # ==========================================
    # 8. KNN / NAIVE BAYES (7 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="knn_scaled_small_dataset_classification",
        name="KNN Classifier Scaled Small Dataset",
        description="K-Nearest Neighbors classifier. Scaling required, small dataset recommended.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.SMALL_DATASET],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="knn", model_type="ridge_classifier"),
        estimated_cost=1.0,
        expected_gain=0.15,
        recommended_if=["small_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="knn_scaled_small_dataset_regression",
        name="KNN Regressor Scaled Small Dataset",
        description="K-Nearest Neighbors regressor. Scaling required, small dataset recommended.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        task_types=[TaskType.REGRESSION],
        problem_signals=[ProblemSignal.SMALL_DATASET],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="knn", model_type="ridge_classifier"),
        estimated_cost=1.0,
        expected_gain=0.13,
        recommended_if=["small_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="knn_distance_weighted_classification",
        name="KNN Distance Weighted Classifier",
        description="K-Nearest Neighbors with distance-based weights to prioritize close neighbors.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="knn", model_type="ridge_classifier"),
        estimated_cost=1.2,
        expected_gain=0.18,
        recommended_if=["small_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="knn_distance_weighted_regression",
        name="KNN Distance Weighted Regressor",
        description="K-Nearest Neighbors with distance-based weights to prioritize close neighbors.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.REGRESSION],
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        model_policy=ModelPolicy(model_family="knn", model_type="ridge_classifier"),
        estimated_cost=1.2,
        expected_gain=0.16,
        recommended_if=["small_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="gaussian_nb_fast_classification",
        name="Gaussian NB Classifier Baseline",
        description="Low cost baseline using Gaussian Naive Bayes classification.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_0_FAST_BASELINE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="naive_bayes", model_type="ridge_classifier"),
        estimated_cost=0.3,
        expected_gain=0.08,
    ))

    templates.append(_template(
        hypothesis_id="bernoulli_nb_sparse_binary_features",
        name="Bernoulli NB Sparse Binary Classifier",
        description="Bernoulli Naive Bayes. Recommended when features are sparse and binary-like.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.SPARSE_FEATURES],
        model_policy=ModelPolicy(model_family="naive_bayes", model_type="ridge_classifier"),
        estimated_cost=0.6,
        expected_gain=0.12,
        recommended_if=["sparse_features"],
    ))

    templates.append(_template(
        hypothesis_id="multinomial_nb_count_features",
        name="Multinomial NB Count Classifier",
        description="Multinomial Naive Bayes. Recommended when features are non-negative counts.",
        kind=HypothesisKind.MODEL_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        model_policy=ModelPolicy(model_family="naive_bayes", model_type="ridge_classifier"),
        estimated_cost=0.6,
        expected_gain=0.12,
    ))

    # ==========================================
    # 9. CALIBRATION HYPOTHESES (5 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="calibration_sigmoid_oof_tree_model",
        name="Platt Sigmoid Calibration Tree Model",
        description="Applies sigmoid calibration using out-of-fold predictions on tree-based models.",
        kind=HypothesisKind.CALIBRATION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        calibration=CalibrationStrategy.SIGMOID,
        estimated_cost=1.8,
        expected_gain=0.1,
    ))

    templates.append(_template(
        hypothesis_id="calibration_isotonic_oof_tree_model",
        name="Isotonic Calibration Tree Model",
        description="Applies isotonic regression calibration using OOF predictions on tree-based models.",
        kind=HypothesisKind.CALIBRATION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        calibration=CalibrationStrategy.ISOTONIC,
        estimated_cost=2.0,
        expected_gain=0.12,
    ))

    templates.append(_template(
        hypothesis_id="calibration_sigmoid_oof_linear_model",
        name="Platt Sigmoid Calibration Linear Model",
        description="Applies sigmoid calibration using out-of-fold predictions on linear models.",
        kind=HypothesisKind.CALIBRATION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        calibration=CalibrationStrategy.SIGMOID,
        estimated_cost=1.4,
        expected_gain=0.08,
    ))

    templates.append(_template(
        hypothesis_id="calibration_isotonic_oof_linear_model",
        name="Isotonic Calibration Linear Model",
        description="Applies isotonic regression calibration using OOF predictions on linear models.",
        kind=HypothesisKind.CALIBRATION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        calibration=CalibrationStrategy.ISOTONIC,
        estimated_cost=1.6,
        expected_gain=0.1,
    ))

    templates.append(_template(
        hypothesis_id="calibration_sigmoid_imbalanced_classification",
        name="Sigmoid Calibration for Imbalanced Data",
        description="Calibrates probabilities under high target class imbalance.",
        kind=HypothesisKind.CALIBRATION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION],
        problem_signals=[ProblemSignal.CLASS_IMBALANCE],
        calibration=CalibrationStrategy.SIGMOID,
        estimated_cost=1.5,
        expected_gain=0.15,
        recommended_if=["class_imbalance"],
    ))

    # ==========================================
    # 10. THRESHOLD TUNING HYPOTHESES (5 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="threshold_tuning_f1_binary",
        name="F1 Optimal Threshold Tuning",
        description="Optimizes binary decision thresholds to maximize validation F1 score.",
        kind=HypothesisKind.THRESHOLD_TUNING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION],
        thresholding=ThresholdStrategy.F1_OPTIMIZED,
        estimated_cost=0.8,
        expected_gain=0.18,
    ))

    templates.append(_template(
        hypothesis_id="threshold_tuning_precision_binary",
        name="Precision Optimal Threshold Tuning",
        description="Optimizes binary decision thresholds to maximize validation precision.",
        kind=HypothesisKind.THRESHOLD_TUNING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION],
        thresholding=ThresholdStrategy.ROC_AUC,
        estimated_cost=0.8,
        expected_gain=0.1,
    ))

    templates.append(_template(
        hypothesis_id="threshold_tuning_recall_binary",
        name="Recall Optimal Threshold Tuning",
        description="Optimizes binary decision thresholds to maximize validation recall.",
        kind=HypothesisKind.THRESHOLD_TUNING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION],
        thresholding=ThresholdStrategy.ROC_AUC,
        estimated_cost=0.8,
        expected_gain=0.12,
    ))

    templates.append(_template(
        hypothesis_id="threshold_tuning_balanced_accuracy_binary",
        name="Balanced Accuracy Optimal Threshold Tuning",
        description="Optimizes binary decision thresholds to maximize balanced accuracy.",
        kind=HypothesisKind.THRESHOLD_TUNING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION],
        thresholding=ThresholdStrategy.BALANCED,
        estimated_cost=0.8,
        expected_gain=0.14,
    ))

    templates.append(_template(
        hypothesis_id="threshold_tuning_profit_or_custom_metric_binary",
        name="Utility Optimal Threshold Tuning",
        description="Optimizes binary decision thresholds based on custom task utility constraints.",
        kind=HypothesisKind.THRESHOLD_TUNING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        task_types=[TaskType.BINARY_CLASSIFICATION],
        thresholding=ThresholdStrategy.F1_OPTIMIZED,
        estimated_cost=1.0,
        expected_gain=0.2,
    ))

    # ==========================================
    # 11. LIGHTWEIGHT ENSEMBLE (7 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="ensemble_soft_voting_top2_classification",
        name="Soft Voting Ensemble Top 2 Classifiers",
        description="Combines probability predictions of the top 2 trained classifiers. Requires base models.",
        kind=HypothesisKind.ENSEMBLE,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        ensemble=EnsembleStrategy.VOTING,
        estimated_cost=2.0,
        expected_gain=0.15,
    ))

    templates.append(_template(
        hypothesis_id="ensemble_soft_voting_top3_classification",
        name="Soft Voting Ensemble Top 3 Classifiers",
        description="Combines probability predictions of the top 3 trained classifiers. Requires base models.",
        kind=HypothesisKind.ENSEMBLE,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        ensemble=EnsembleStrategy.VOTING,
        estimated_cost=2.2,
        expected_gain=0.18,
    ))

    templates.append(_template(
        hypothesis_id="ensemble_average_top2_regression",
        name="Average Ensemble Top 2 Regressors",
        description="Averages numeric predictions from the top 2 trained regressors. Requires base models.",
        kind=HypothesisKind.ENSEMBLE,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        task_types=[TaskType.REGRESSION],
        ensemble=EnsembleStrategy.VOTING,
        estimated_cost=2.0,
        expected_gain=0.13,
    ))

    templates.append(_template(
        hypothesis_id="ensemble_average_top3_regression",
        name="Average Ensemble Top 3 Regressors",
        description="Averages numeric predictions from the top 3 trained regressors. Requires base models.",
        kind=HypothesisKind.ENSEMBLE,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        task_types=[TaskType.REGRESSION],
        ensemble=EnsembleStrategy.VOTING,
        estimated_cost=2.2,
        expected_gain=0.16,
    ))

    templates.append(_template(
        hypothesis_id="ensemble_weighted_average_validation_weighted",
        name="Validation Weighted average Ensemble",
        description="Computes average weighted by validation performance scores.",
        kind=HypothesisKind.ENSEMBLE,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        ensemble=EnsembleStrategy.VOTING,
        estimated_cost=2.5,
        expected_gain=0.2,
    ))

    templates.append(_template(
        hypothesis_id="ensemble_stacking_linear_meta_safe",
        name="Ensemble Stacking Linear Meta Model",
        description="Fits a linear/logistic meta-regressor over base predictions. Advanced ensemble.",
        kind=HypothesisKind.ENSEMBLE,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        ensemble=EnsembleStrategy.STACKING,
        estimated_cost=3.5,
        expected_gain=0.25,
        recommended_if=["not small_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="ensemble_blending_holdout_safe",
        name="Ensemble Blending Holdout Safe",
        description="Fits a blending meta-model on an out-of-fold validation set. Advanced ensemble.",
        kind=HypothesisKind.ENSEMBLE,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        ensemble=EnsembleStrategy.STACKING,
        estimated_cost=3.2,
        expected_gain=0.23,
    ))

    # Verification checks
    _validate_unique_ids(templates)
    for t in templates:
        w = validate_template_safety(t)
        if w:
            raise ValueError(f"Template safety check failed for {t.hypothesis_id}: {w}")

    return templates


def get_model_hpo_hypothesis_catalog() -> list[HypothesisTemplate]:
    return build_model_hpo_hypotheses()


def summarize_model_hpo_catalog() -> dict[str, Any]:
    templates = build_model_hpo_hypotheses()
    return _safe_catalog_summary(templates)


def export_model_hpo_catalog_json(output_path: str | Path) -> Path:
    templates = build_model_hpo_hypotheses()
    serializable = [t.to_dict() for t in templates]
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(serializable, f, indent=2)
    return p
