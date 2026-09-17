from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


@dataclass(frozen=True)
class ExperimentTemplate:
    template_id: str
    stage: int
    model_name: str
    preprocessing_branch: str
    feature_strategy: str = "pass_through"
    default_balancing: str = "none"
    default_hpo_trials: int = 20
    task_subtypes: tuple[str, ...] = ()
    requires_high_cardinality: bool = False
    requires_binary_target: bool = False
    dependency_requirements: tuple[str, ...] = ()
    degrade_to_template_id: str = ""
    supports_threshold_tuning: bool = False
    selector_tags: tuple[str, ...] = ()
    validation_rule: str = "holdout"
    estimator_params: dict[str, Any] = field(default_factory=dict)


STAGE0_TEMPLATES: dict[str, ExperimentTemplate] = {
    "stage0_rf_count_safe": ExperimentTemplate(
        template_id="stage0_rf_count_safe",
        stage=0,
        model_name="RandomForest",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_balancing="class_weight",
        default_hpo_trials=20,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("tree_baseline", "count_safe"),
    ),
    "stage0_histgbm_native_categorical": ExperimentTemplate(
        template_id="stage0_histgbm_native_categorical",
        stage=0,
        model_name="HistGradientBoosting",
        preprocessing_branch="native_categorical_hgb",
        feature_strategy="pass_through",
        default_hpo_trials=20,
        task_subtypes=("binary_classification", "multiclass_classification"),
        degrade_to_template_id="stage0_histgbm_count_safe",
        supports_threshold_tuning=True,
        selector_tags=("native_categorical", "categorical_baseline"),
        estimator_params={
            "categorical_features": "from_dtype",
            "early_stopping": True,
            "validation_fraction": 0.15,
            "n_iter_no_change": 15,
            "max_iter": 150,
            "max_leaf_nodes": 31,
            "min_samples_leaf": 20,
            "l2_regularization": 0.1,
            "learning_rate": 0.05,
        },
    ),
    "stage0_histgbm_count_safe": ExperimentTemplate(
        template_id="stage0_histgbm_count_safe",
        stage=0,
        model_name="HistGradientBoosting",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_hpo_trials=20,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("count_safe", "categorical_fallback"),
        estimator_params={
            "early_stopping": True,
            "validation_fraction": 0.15,
            "n_iter_no_change": 15,
            "max_iter": 150,
            "max_leaf_nodes": 31,
            "min_samples_leaf": 20,
            "l2_regularization": 0.1,
            "learning_rate": 0.05,
        },
    ),
    "stage0_logreg_linear_safe": ExperimentTemplate(
        template_id="stage0_logreg_linear_safe",
        stage=0,
        model_name="LogisticRegression",
        preprocessing_branch="linear_safe",
        feature_strategy="pass_through",
        default_balancing="class_weight",
        default_hpo_trials=25,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("linear_baseline", "safe_linear"),
    ),
    "stage0_logreg_position_relative_domain": ExperimentTemplate(
        template_id="stage0_logreg_position_relative_domain",
        stage=0,
        model_name="LogisticRegression",
        preprocessing_branch="position_relative_athletic_linear_safe",
        feature_strategy="position_relative_athletic",
        default_balancing="class_weight",
        default_hpo_trials=20,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("linear_baseline", "domain_first", "position_aware_normalization", "sports_combine"),
    ),
    "stage0_rf_position_missingness_strategy": ExperimentTemplate(
        template_id="stage0_rf_position_missingness_strategy",
        stage=0,
        model_name="RandomForest",
        preprocessing_branch="position_missingness_strategy_tree",
        feature_strategy="position_missingness_strategy",
        default_balancing="class_weight",
        default_hpo_trials=20,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("tree_baseline", "domain_first", "missingness_strategy", "sports_combine"),
    ),
    "stage2_histgbm_native_categorical_hpo": ExperimentTemplate(
        template_id="stage2_histgbm_native_categorical_hpo",
        stage=2,
        model_name="HistGradientBoosting",
        preprocessing_branch="native_categorical_hgb",
        feature_strategy="pass_through",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        requires_high_cardinality=True,
        degrade_to_template_id="stage2_histgbm_count_safe_hpo",
        supports_threshold_tuning=True,
        selector_tags=("stage2", "native_categorical", "high_cardinality"),
        estimator_params={
            "categorical_features": "from_dtype",
            "early_stopping": True,
            "validation_fraction": 0.15,
            "n_iter_no_change": 15,
        },
    ),
    "stage2_histgbm_count_safe_hpo": ExperimentTemplate(
        template_id="stage2_histgbm_count_safe_hpo",
        stage=2,
        model_name="HistGradientBoosting",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        requires_high_cardinality=False,
        supports_threshold_tuning=True,
        selector_tags=("stage2", "count_safe", "high_cardinality"),
        estimator_params={
            "early_stopping": True,
            "validation_fraction": 0.15,
            "n_iter_no_change": 15,
            "max_leaf_nodes": 31,
            "min_samples_leaf": 15,
            "l2_regularization": 0.1,
        },
    ),
    "stage2_logreg_target_encoder_safe": ExperimentTemplate(
        template_id="stage2_logreg_target_encoder_safe",
        stage=2,
        model_name="LogisticRegression",
        preprocessing_branch="target_encoder_linear_safe",
        feature_strategy="target_encode_categoricals",
        default_balancing="class_weight",
        default_hpo_trials=35,
        task_subtypes=("binary_classification", "multiclass_classification"),
        requires_high_cardinality=False,
        supports_threshold_tuning=True,
        selector_tags=("stage2", "target_encoding", "linear_probe"),
    ),
    "stage2_logreg_robust_linear_safe": ExperimentTemplate(
        template_id="stage2_logreg_robust_linear_safe",
        stage=2,
        model_name="LogisticRegression",
        preprocessing_branch="robust_linear_safe",
        feature_strategy="robust_scale_categoricals",
        default_balancing="class_weight",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "robust_linear", "weak_accuracy_recovery"),
    ),
    "stage2_logreg_quantile_target_encoder_safe": ExperimentTemplate(
        template_id="stage2_logreg_quantile_target_encoder_safe",
        stage=2,
        model_name="LogisticRegression",
        preprocessing_branch="quantile_target_encoder_linear_safe",
        feature_strategy="target_encode_categoricals",
        default_balancing="class_weight",
        default_hpo_trials=35,
        task_subtypes=("binary_classification", "multiclass_classification"),
        requires_high_cardinality=False,
        supports_threshold_tuning=True,
        selector_tags=("stage2", "target_encoding", "quantile", "weak_accuracy_recovery"),
    ),
    "stage2_logreg_missingness_augmented_safe": ExperimentTemplate(
        template_id="stage2_logreg_missingness_augmented_safe",
        stage=2,
        model_name="LogisticRegression",
        preprocessing_branch="missingness_augmented_linear_safe",
        feature_strategy="missingness_augmented_linear",
        default_balancing="class_weight",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "missingness_recovery", "robust_linear", "weak_accuracy_recovery"),
    ),
    "stage2_logreg_position_relative_domain_hpo": ExperimentTemplate(
        template_id="stage2_logreg_position_relative_domain_hpo",
        stage=2,
        model_name="LogisticRegression",
        preprocessing_branch="position_relative_athletic_linear_safe",
        feature_strategy="position_relative_athletic",
        default_balancing="class_weight",
        default_hpo_trials=32,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "domain_first", "position_aware_normalization", "sports_combine", "weak_accuracy_recovery"),
    ),
    "stage2_histgbm_position_relative_domain_hpo": ExperimentTemplate(
        template_id="stage2_histgbm_position_relative_domain_hpo",
        stage=2,
        model_name="HistGradientBoosting",
        preprocessing_branch="position_relative_athletic_linear_safe",
        feature_strategy="position_relative_athletic",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "domain_first", "position_aware_normalization", "sports_combine", "weak_accuracy_recovery", "histgbm"),
        estimator_params={
            "early_stopping": True,
            "validation_fraction": 0.15,
            "n_iter_no_change": 15,
            "max_leaf_nodes": 31,
            "min_samples_leaf": 15,
            "l2_regularization": 0.1,
        },
    ),
    "stage2_rf_position_missingness_strategy_hpo": ExperimentTemplate(
        template_id="stage2_rf_position_missingness_strategy_hpo",
        stage=2,
        model_name="RandomForest",
        preprocessing_branch="position_missingness_strategy_tree",
        feature_strategy="position_missingness_strategy",
        default_balancing="class_weight",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "domain_first", "missingness_strategy", "sports_combine", "weak_accuracy_recovery", "tree_ensemble"),
    ),
    "stage2_rf_count_safe_hpo": ExperimentTemplate(
        template_id="stage2_rf_count_safe_hpo",
        stage=2,
        model_name="RandomForest",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_balancing="class_weight",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        requires_high_cardinality=False,
        supports_threshold_tuning=True,
        selector_tags=("stage2", "tree_ensemble", "count_safe"),
    ),
    "stage2_rf_ordinal_frequency_hpo": ExperimentTemplate(
        template_id="stage2_rf_ordinal_frequency_hpo",
        stage=2,
        model_name="RandomForest",
        preprocessing_branch="ordinal_frequency_tree",
        feature_strategy="ordinal_frequency_categoricals",
        default_balancing="class_weight",
        default_hpo_trials=32,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "tree_ensemble", "ordinal_frequency", "weak_accuracy_recovery"),
    ),
    "stage2_rf_missingness_frequency_hpo": ExperimentTemplate(
        template_id="stage2_rf_missingness_frequency_hpo",
        stage=2,
        model_name="RandomForest",
        preprocessing_branch="missingness_frequency_tree",
        feature_strategy="missingness_frequency_tree",
        default_balancing="class_weight",
        default_hpo_trials=32,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "tree_ensemble", "missingness_recovery", "weak_accuracy_recovery"),
    ),
    "stage2_histgbm_ordinal_frequency_hpo": ExperimentTemplate(
        template_id="stage2_histgbm_ordinal_frequency_hpo",
        stage=2,
        model_name="HistGradientBoosting",
        preprocessing_branch="ordinal_frequency_tree",
        feature_strategy="ordinal_frequency_categoricals",
        default_hpo_trials=32,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "ordinal_frequency", "weak_accuracy_recovery"),
        estimator_params={
            "early_stopping": True,
            "validation_fraction": 0.15,
            "n_iter_no_change": 15,
        },
    ),
    "stage2_catboost_native_if_available": ExperimentTemplate(
        template_id="stage2_catboost_native_if_available",
        stage=2,
        model_name="CatBoost",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_hpo_trials=35,
        task_subtypes=("binary_classification", "multiclass_classification"),
        requires_high_cardinality=True,
        dependency_requirements=("catboost",),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "catboost_native", "optional_dependency"),
    ),
    "stage2_catboost_count_safe_hpo": ExperimentTemplate(
        template_id="stage2_catboost_count_safe_hpo",
        stage=2,
        model_name="CatBoost",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_hpo_trials=35,
        task_subtypes=("binary_classification", "multiclass_classification"),
        requires_high_cardinality=False,
        dependency_requirements=("catboost",),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "catboost", "optional_dependency"),
    ),
    "stage2_xgboost_count_safe_hpo": ExperimentTemplate(
        template_id="stage2_xgboost_count_safe_hpo",
        stage=2,
        model_name="XGBoost",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_hpo_trials=35,
        task_subtypes=("binary_classification", "multiclass_classification"),
        requires_high_cardinality=False,
        dependency_requirements=("xgboost",),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "xgboost", "optional_dependency"),
    ),
    "stage2_lightgbm_count_safe_hpo": ExperimentTemplate(
        template_id="stage2_lightgbm_count_safe_hpo",
        stage=2,
        model_name="LightGBM",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_hpo_trials=35,
        task_subtypes=("binary_classification", "multiclass_classification"),
        requires_high_cardinality=False,
        dependency_requirements=("lightgbm",),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "lightgbm", "optional_dependency"),
    ),
    # ── GradientBoosting templates ──
    "stage2_gradientboosting_count_safe_hpo": ExperimentTemplate(
        template_id="stage2_gradientboosting_count_safe_hpo",
        stage=2,
        model_name="GradientBoosting",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "gradient_boosting", "sklearn_native"),
        estimator_params={"random_state": 42},
    ),
    "stage2_gradientboosting_knn_impute_hpo": ExperimentTemplate(
        template_id="stage2_gradientboosting_knn_impute_hpo",
        stage=2,
        model_name="GradientBoosting",
        preprocessing_branch="knn_impute_tree",
        feature_strategy="pass_through",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "gradient_boosting", "knn_impute"),
        estimator_params={"random_state": 42},
    ),
    # ── ExtraTrees templates ──
    "stage2_extratrees_count_safe_hpo": ExperimentTemplate(
        template_id="stage2_extratrees_count_safe_hpo",
        stage=2,
        model_name="ExtraTrees",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_balancing="class_weight",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "extra_trees", "tree_ensemble"),
    ),
    "stage2_extratrees_polynomial_hpo": ExperimentTemplate(
        template_id="stage2_extratrees_polynomial_hpo",
        stage=2,
        model_name="ExtraTrees",
        preprocessing_branch="polynomial_interaction_tree",
        feature_strategy="pass_through",
        default_balancing="class_weight",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "extra_trees", "polynomial_interactions"),
    ),
    # ── SVC template ──
    "stage2_svc_linear_safe_hpo": ExperimentTemplate(
        template_id="stage2_svc_linear_safe_hpo",
        stage=2,
        model_name="SVC",
        preprocessing_branch="linear_safe",
        feature_strategy="pass_through",
        default_hpo_trials=25,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "svc", "kernel_method"),
        estimator_params={"probability": True, "random_state": 42},
    ),
    # ── KNN templates ──
    "stage2_knn_linear_safe_hpo": ExperimentTemplate(
        template_id="stage2_knn_linear_safe_hpo",
        stage=2,
        model_name="KNeighborsClassifier",
        preprocessing_branch="linear_safe",
        feature_strategy="pass_through",
        default_hpo_trials=20,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "knn", "distance_based"),
    ),
    "stage2_knn_iterative_impute_hpo": ExperimentTemplate(
        template_id="stage2_knn_iterative_impute_hpo",
        stage=2,
        model_name="KNeighborsClassifier",
        preprocessing_branch="iterative_impute_linear",
        feature_strategy="pass_through",
        default_hpo_trials=20,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "knn", "iterative_impute"),
    ),
    # ── MLP Neural Network template ──
    "stage2_mlp_linear_safe_hpo": ExperimentTemplate(
        template_id="stage2_mlp_linear_safe_hpo",
        stage=2,
        model_name="MLPClassifier",
        preprocessing_branch="linear_safe",
        feature_strategy="pass_through",
        default_hpo_trials=25,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "neural_network", "mlp"),
        estimator_params={"max_iter": 1000, "random_state": 42, "early_stopping": True, "validation_fraction": 0.15},
    ),
    # ── AdaBoost template ──
    "stage2_adaboost_count_safe_hpo": ExperimentTemplate(
        template_id="stage2_adaboost_count_safe_hpo",
        stage=2,
        model_name="AdaBoost",
        preprocessing_branch="count_safe_tree",
        feature_strategy="pass_through",
        default_hpo_trials=25,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "adaboost", "boosting"),
        estimator_params={"random_state": 42},
    ),
    # ── GaussianNB template ──
    "stage2_gaussiannb_linear_safe_hpo": ExperimentTemplate(
        template_id="stage2_gaussiannb_linear_safe_hpo",
        stage=2,
        model_name="GaussianNB",
        preprocessing_branch="linear_safe",
        feature_strategy="pass_through",
        default_hpo_trials=10,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "naive_bayes", "probabilistic"),
    ),
    # ── RidgeClassifier template ──
    "stage2_ridgeclassifier_linear_safe_hpo": ExperimentTemplate(
        template_id="stage2_ridgeclassifier_linear_safe_hpo",
        stage=2,
        model_name="RidgeClassifier",
        preprocessing_branch="linear_safe",
        feature_strategy="pass_through",
        default_hpo_trials=15,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=False,
        selector_tags=("stage2", "ridge", "linear"),
        estimator_params={"random_state": 42},
    ),
    # ── VixanaTabularNN template ──
    "stage2_vixana_nn_linear_safe_hpo": ExperimentTemplate(
        template_id="stage2_vixana_nn_linear_safe_hpo",
        stage=2,
        model_name="VixanaTabularNNClassifier",
        preprocessing_branch="linear_safe",
        feature_strategy="pass_through",
        default_hpo_trials=8,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "neural_network", "vixana_nn"),
    ),
    # ── KNN-imputed tree variants ──
    "stage2_histgbm_knn_impute_hpo": ExperimentTemplate(
        template_id="stage2_histgbm_knn_impute_hpo",
        stage=2,
        model_name="HistGradientBoosting",
        preprocessing_branch="knn_impute_tree",
        feature_strategy="pass_through",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "histgbm", "knn_impute"),
        estimator_params={
            "early_stopping": True,
            "validation_fraction": 0.15,
            "n_iter_no_change": 15,
        },
    ),
    "stage2_rf_knn_impute_hpo": ExperimentTemplate(
        template_id="stage2_rf_knn_impute_hpo",
        stage=2,
        model_name="RandomForest",
        preprocessing_branch="knn_impute_tree",
        feature_strategy="pass_through",
        default_balancing="class_weight",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "tree_ensemble", "knn_impute"),
    ),
    # ── Iterative impute linear variants ──
    "stage2_logreg_iterative_impute_hpo": ExperimentTemplate(
        template_id="stage2_logreg_iterative_impute_hpo",
        stage=2,
        model_name="LogisticRegression",
        preprocessing_branch="iterative_impute_linear",
        feature_strategy="pass_through",
        default_balancing="class_weight",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "linear", "iterative_impute"),
    ),
    # ── Polynomial interaction tree variants ──
    "stage2_rf_polynomial_hpo": ExperimentTemplate(
        template_id="stage2_rf_polynomial_hpo",
        stage=2,
        model_name="RandomForest",
        preprocessing_branch="polynomial_interaction_tree",
        feature_strategy="pass_through",
        default_balancing="class_weight",
        default_hpo_trials=30,
        task_subtypes=("binary_classification", "multiclass_classification"),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "tree_ensemble", "polynomial_interactions"),
    ),
    "stage2_xgboost_polynomial_hpo": ExperimentTemplate(
        template_id="stage2_xgboost_polynomial_hpo",
        stage=2,
        model_name="XGBoost",
        preprocessing_branch="polynomial_interaction_tree",
        feature_strategy="pass_through",
        default_hpo_trials=35,
        task_subtypes=("binary_classification", "multiclass_classification"),
        dependency_requirements=("xgboost",),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "xgboost", "polynomial_interactions"),
    ),
    "stage2_xgboost_knn_impute_hpo": ExperimentTemplate(
        template_id="stage2_xgboost_knn_impute_hpo",
        stage=2,
        model_name="XGBoost",
        preprocessing_branch="knn_impute_tree",
        feature_strategy="pass_through",
        default_hpo_trials=35,
        task_subtypes=("binary_classification", "multiclass_classification"),
        dependency_requirements=("xgboost",),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "xgboost", "knn_impute"),
    ),
    "stage2_lightgbm_knn_impute_hpo": ExperimentTemplate(
        template_id="stage2_lightgbm_knn_impute_hpo",
        stage=2,
        model_name="LightGBM",
        preprocessing_branch="knn_impute_tree",
        feature_strategy="pass_through",
        default_hpo_trials=35,
        task_subtypes=("binary_classification", "multiclass_classification"),
        dependency_requirements=("lightgbm",),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "lightgbm", "knn_impute"),
    ),
    "stage2_catboost_knn_impute_hpo": ExperimentTemplate(
        template_id="stage2_catboost_knn_impute_hpo",
        stage=2,
        model_name="CatBoost",
        preprocessing_branch="knn_impute_tree",
        feature_strategy="pass_through",
        default_hpo_trials=35,
        task_subtypes=("binary_classification", "multiclass_classification"),
        dependency_requirements=("catboost",),
        supports_threshold_tuning=True,
        selector_tags=("stage2", "catboost", "knn_impute"),
    ),
}


def template_dispatcher_enabled() -> bool:
    if "PYTEST_CURRENT_TEST" in os.environ:
        return _env_flag("VIXANA_USE_TEMPLATE_DISPATCHER", True)
    return _env_flag("VIXANA_USE_TEMPLATE_DISPATCHER", True)


def get_stage0_baseline_templates(task_type: str, *, sports_combine_signals: bool = False) -> list[ExperimentTemplate]:
    if task_type != "classification":
        return []
    templates = [
        STAGE0_TEMPLATES["stage0_rf_count_safe"],
        STAGE0_TEMPLATES["stage0_histgbm_native_categorical"],
        STAGE0_TEMPLATES["stage0_logreg_linear_safe"],
    ]
    if sports_combine_signals:
        templates = [
            STAGE0_TEMPLATES["stage0_logreg_position_relative_domain"],
            STAGE0_TEMPLATES["stage0_rf_position_missingness_strategy"],
            *templates,
        ]
    return templates


def get_template(template_id: str) -> ExperimentTemplate | None:
    return STAGE0_TEMPLATES.get(template_id)


def get_stage2_candidate_templates(task_type: str) -> list[ExperimentTemplate]:
    if task_type != "classification":
        return []
    return [
        STAGE0_TEMPLATES["stage2_logreg_position_relative_domain_hpo"],
        STAGE0_TEMPLATES["stage2_histgbm_position_relative_domain_hpo"],
        STAGE0_TEMPLATES["stage2_rf_position_missingness_strategy_hpo"],
        STAGE0_TEMPLATES["stage2_histgbm_native_categorical_hpo"],
        STAGE0_TEMPLATES["stage2_histgbm_count_safe_hpo"],
        STAGE0_TEMPLATES["stage2_logreg_target_encoder_safe"],
        STAGE0_TEMPLATES["stage2_logreg_robust_linear_safe"],
        STAGE0_TEMPLATES["stage2_logreg_quantile_target_encoder_safe"],
        STAGE0_TEMPLATES["stage2_logreg_missingness_augmented_safe"],
        STAGE0_TEMPLATES["stage2_rf_count_safe_hpo"],
        STAGE0_TEMPLATES["stage2_rf_ordinal_frequency_hpo"],
        STAGE0_TEMPLATES["stage2_rf_missingness_frequency_hpo"],
        STAGE0_TEMPLATES["stage2_histgbm_ordinal_frequency_hpo"],
        STAGE0_TEMPLATES["stage2_catboost_native_if_available"],
        STAGE0_TEMPLATES["stage2_catboost_count_safe_hpo"],
        STAGE0_TEMPLATES["stage2_xgboost_count_safe_hpo"],
        STAGE0_TEMPLATES["stage2_lightgbm_count_safe_hpo"],
        # New model family templates
        STAGE0_TEMPLATES["stage2_gradientboosting_count_safe_hpo"],
        STAGE0_TEMPLATES["stage2_gradientboosting_knn_impute_hpo"],
        STAGE0_TEMPLATES["stage2_extratrees_count_safe_hpo"],
        STAGE0_TEMPLATES["stage2_extratrees_polynomial_hpo"],
        STAGE0_TEMPLATES["stage2_svc_linear_safe_hpo"],
        STAGE0_TEMPLATES["stage2_knn_linear_safe_hpo"],
        STAGE0_TEMPLATES["stage2_knn_iterative_impute_hpo"],
        STAGE0_TEMPLATES["stage2_mlp_linear_safe_hpo"],
        STAGE0_TEMPLATES["stage2_adaboost_count_safe_hpo"],
        STAGE0_TEMPLATES["stage2_gaussiannb_linear_safe_hpo"],
        STAGE0_TEMPLATES["stage2_ridgeclassifier_linear_safe_hpo"],
        STAGE0_TEMPLATES["stage2_vixana_nn_linear_safe_hpo"],
        # New preprocessing branch templates
        STAGE0_TEMPLATES["stage2_histgbm_knn_impute_hpo"],
        STAGE0_TEMPLATES["stage2_rf_knn_impute_hpo"],
        STAGE0_TEMPLATES["stage2_logreg_iterative_impute_hpo"],
        STAGE0_TEMPLATES["stage2_rf_polynomial_hpo"],
        STAGE0_TEMPLATES["stage2_xgboost_polynomial_hpo"],
        STAGE0_TEMPLATES["stage2_xgboost_knn_impute_hpo"],
        STAGE0_TEMPLATES["stage2_lightgbm_knn_impute_hpo"],
        STAGE0_TEMPLATES["stage2_catboost_knn_impute_hpo"],
    ]


def resolve_template_for_model(model_name: str, task_type: str, template_id: str = "") -> ExperimentTemplate | None:
    if task_type != "classification":
        return None
    if template_id:
        template = get_template(template_id)
        if template is not None:
            return template

    normalized = (model_name or "").strip().lower()
    if normalized in {"randomforest", "catboost", "xgboost", "lightgbm"}:
        return STAGE0_TEMPLATES["stage0_rf_count_safe"]
    if normalized in {"histgradientboosting", "histgbm"}:
        return STAGE0_TEMPLATES["stage0_histgbm_native_categorical"]
    if normalized in {"logisticregression", "ridgeclassifier", "linearsvc"}:
        return STAGE0_TEMPLATES["stage0_logreg_linear_safe"]
    # New model families route to their dedicated templates
    if normalized == "gradientboosting":
        return STAGE0_TEMPLATES.get("stage2_gradientboosting_count_safe_hpo", STAGE0_TEMPLATES["stage0_rf_count_safe"])
    if normalized == "extratrees":
        return STAGE0_TEMPLATES.get("stage2_extratrees_count_safe_hpo", STAGE0_TEMPLATES["stage0_rf_count_safe"])
    if normalized == "adaboost":
        return STAGE0_TEMPLATES.get("stage2_adaboost_count_safe_hpo", STAGE0_TEMPLATES["stage0_rf_count_safe"])
    if normalized in {"svc", "linearsvc"}:
        return STAGE0_TEMPLATES.get("stage2_svc_linear_safe_hpo", STAGE0_TEMPLATES["stage0_logreg_linear_safe"])
    if normalized in {"kneighborsclassifier", "kneighbors"}:
        return STAGE0_TEMPLATES.get("stage2_knn_linear_safe_hpo", STAGE0_TEMPLATES["stage0_logreg_linear_safe"])
    if normalized in {"mlpclassifier", "mlp"}:
        return STAGE0_TEMPLATES.get("stage2_mlp_linear_safe_hpo", STAGE0_TEMPLATES["stage0_logreg_linear_safe"])
    if normalized == "gaussiannb":
        return STAGE0_TEMPLATES.get("stage2_gaussiannb_linear_safe_hpo", STAGE0_TEMPLATES["stage0_logreg_linear_safe"])
    if normalized == "vixanatabularnncllassifier":
        return STAGE0_TEMPLATES.get("stage2_vixana_nn_linear_safe_hpo", STAGE0_TEMPLATES["stage0_logreg_linear_safe"])
    return None


def resolve_degraded_template(template: ExperimentTemplate | None) -> ExperimentTemplate | None:
    if template is None or not template.degrade_to_template_id:
        return None
    return get_template(template.degrade_to_template_id)
