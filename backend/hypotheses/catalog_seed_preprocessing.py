from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .schemas import (
    CalibrationStrategy,
    EnsembleStrategy,
    FeatureEngineeringStrategy,
    FeaturePolicy,
    FeatureSelectionStrategy,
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

PREPROCESSING_CATALOG_NAME = "preprocessing_feature_hypothesis_catalog"
PREPROCESSING_CATALOG_ARTIFACT = "hypothesis_catalog_preprocessing.json"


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


def build_preprocessing_hypotheses() -> list[HypothesisTemplate]:
    templates: list[HypothesisTemplate] = []

    # ==========================================
    # 1. MISSINGNESS HYPOTHESES
    # ==========================================
    templates.append(_template(
        hypothesis_id="numeric_median_impute",
        name="Numeric Median Imputation",
        description="Imputes missing values in numeric columns using the column median.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.MISSING_VALUES],
        preprocessing=PreprocessingPolicy(missing_strategy="median"),
        estimated_cost=1.0,
        expected_gain=0.1,
        recommended_if=["missing_ratio > 0.0", "missing_ratio < 0.5"],
    ))

    templates.append(_template(
        hypothesis_id="numeric_mean_impute",
        name="Numeric Mean Imputation",
        description="Imputes missing values in numeric columns using the column mean.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.MISSING_VALUES],
        preprocessing=PreprocessingPolicy(missing_strategy="mean"),
        estimated_cost=1.0,
        expected_gain=0.08,
        recommended_if=["missing_ratio > 0.0"],
    ))

    templates.append(_template(
        hypothesis_id="numeric_constant_zero_impute",
        name="Numeric Constant Zero Imputation",
        description="Imputes missing values in numeric columns with a constant zero.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.MISSING_VALUES],
        preprocessing=PreprocessingPolicy(missing_strategy="constant"),
        estimated_cost=1.0,
        expected_gain=0.05,
    ))

    templates.append(_template(
        hypothesis_id="numeric_missing_indicator_median",
        name="Numeric Median Impute with Indicator",
        description="Imputes missing values using median and appends binary indicator features.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.MISSING_VALUES],
        preprocessing=PreprocessingPolicy(missing_strategy="median"),
        estimated_cost=1.2,
        expected_gain=0.15,
        recommended_if=["missing_ratio > 0.05"],
    ))

    templates.append(_template(
        hypothesis_id="numeric_missing_indicator_mean",
        name="Numeric Mean Impute with Indicator",
        description="Imputes missing values using mean and appends binary indicator features.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.MISSING_VALUES],
        preprocessing=PreprocessingPolicy(missing_strategy="mean"),
        estimated_cost=1.2,
        expected_gain=0.13,
        recommended_if=["missing_ratio > 0.05"],
    ))

    templates.append(_template(
        hypothesis_id="numeric_high_missing_drop_columns",
        name="Drop High Missing Numeric Columns",
        description="Drops columns exceeding missing threshold; must respect Stage 1 leakage/data contract.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.HIGH_MISSINGNESS],
        preprocessing=PreprocessingPolicy(missing_strategy="drop"),
        estimated_cost=0.9,
        expected_gain=0.1,
        recommended_if=["missing_ratio >= 0.5"],
    ))

    templates.append(_template(
        hypothesis_id="numeric_iterative_impute_optional",
        name="Iterative MICE Imputation",
        description="Applies multivariate imputation by chained equations (MICE). Higher cost/risk.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        problem_signals=[ProblemSignal.MISSING_VALUES],
        preprocessing=PreprocessingPolicy(missing_strategy="impute"),
        estimated_cost=4.0,
        expected_gain=0.25,
        requires_optional_dependency=True,
        optional_dependencies=["scikit-learn-extra"],
        recommended_if=["missing_ratio > 0.1", "small_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="numeric_knn_impute_optional",
        name="K-Nearest Neighbors Imputation",
        description="Imputes missing values using neighbor averaging. Higher cost/risk.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        problem_signals=[ProblemSignal.MISSING_VALUES],
        preprocessing=PreprocessingPolicy(missing_strategy="impute"),
        estimated_cost=3.5,
        expected_gain=0.22,
        requires_optional_dependency=True,
        optional_dependencies=["scikit-learn"],
        recommended_if=["missing_ratio > 0.05", "small_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="categorical_most_frequent_impute",
        name="Categorical Most Frequent Imputation",
        description="Imputes categorical missing data using the most frequent category.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.MISSING_VALUES, ProblemSignal.CATEGORICAL_FEATURES],
        preprocessing=PreprocessingPolicy(impute_categorical="most_frequent"),
        estimated_cost=1.0,
        expected_gain=0.08,
    ))

    templates.append(_template(
        hypothesis_id="categorical_constant_unknown_impute",
        name="Categorical Unknown Constant Imputation",
        description="Imputes missing categories with a constant string value like 'unknown'.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.MISSING_VALUES, ProblemSignal.CATEGORICAL_FEATURES],
        preprocessing=PreprocessingPolicy(impute_categorical="constant"),
        estimated_cost=1.0,
        expected_gain=0.1,
    ))

    templates.append(_template(
        hypothesis_id="categorical_missing_indicator_unknown",
        name="Categorical Unknown Impute with Indicator",
        description="Imputes missing categories with 'unknown' and appends missingness flags.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.MISSING_VALUES, ProblemSignal.CATEGORICAL_FEATURES],
        preprocessing=PreprocessingPolicy(impute_categorical="constant"),
        estimated_cost=1.1,
        expected_gain=0.12,
        recommended_if=["missing_ratio > 0.05"],
    ))

    templates.append(_template(
        hypothesis_id="categorical_rare_label_then_unknown",
        name="Group Rare Labels then Impute Unknown",
        description="Collapses rare labels into 'other' and imputes missingness with 'unknown'.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.MISSING_VALUES, ProblemSignal.CATEGORICAL_FEATURES],
        preprocessing=PreprocessingPolicy(impute_categorical="constant"),
        estimated_cost=1.3,
        expected_gain=0.15,
        recommended_if=["high_cardinality"],
    ))

    templates.append(_template(
        hypothesis_id="categorical_high_missing_drop_columns",
        name="Drop High Missing Categorical Columns",
        description="Drops categorical columns exceeding missing threshold under Stage 1 contract.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.HIGH_MISSINGNESS, ProblemSignal.CATEGORICAL_FEATURES],
        preprocessing=PreprocessingPolicy(impute_categorical="drop"),
        estimated_cost=0.9,
        expected_gain=0.08,
        recommended_if=["missing_ratio >= 0.5"],
    ))

    templates.append(_template(
        hypothesis_id="mixed_simple_safe_impute",
        name="Mixed Mode Imputation",
        description="Safe baseline: median imputation for numeric, most frequent for categorical.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_0_FAST_BASELINE,
        problem_signals=[ProblemSignal.MISSING_VALUES],
        preprocessing=PreprocessingPolicy(missing_strategy="median", impute_categorical="most_frequent"),
        estimated_cost=1.0,
        expected_gain=0.1,
    ))

    templates.append(_template(
        hypothesis_id="mixed_missing_indicator_safe",
        name="Mixed Imputation with Indicators",
        description="Applies median/constant imputations and generates indicators for all missing values.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.MISSING_VALUES],
        preprocessing=PreprocessingPolicy(missing_strategy="median", impute_categorical="constant"),
        estimated_cost=1.3,
        expected_gain=0.16,
    ))

    templates.append(_template(
        hypothesis_id="mixed_high_missing_prune_then_impute",
        name="High Missingness Pruning and Imputation",
        description="Prunes features exceeding 60% missing values, then applies baseline imputation.",
        kind=HypothesisKind.MISSINGNESS,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.HIGH_MISSINGNESS],
        preprocessing=PreprocessingPolicy(missing_strategy="median", impute_categorical="constant"),
        estimated_cost=1.1,
        expected_gain=0.14,
    ))

    # ==========================================
    # 2. SCALING HYPOTHESES
    # ==========================================
    templates.append(_template(
        hypothesis_id="scaling_none_tree_safe",
        name="No Preprocessing Scaling (Tree Safe)",
        description="No scaling transformation applied. Recommended for tree-based architectures.",
        kind=HypothesisKind.SCALING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_0_FAST_BASELINE,
        preprocessing=PreprocessingPolicy(scaling_strategy="none"),
        estimated_cost=0.5,
        expected_gain=0.0,
    ))

    templates.append(_template(
        hypothesis_id="scaling_standard_linear_safe",
        name="Standard Scaling",
        description="Centers features to zero mean and unit variance. Recommeded for linear/SVM/KNN models.",
        kind=HypothesisKind.SCALING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        preprocessing=PreprocessingPolicy(scaling_strategy="standard"),
        estimated_cost=1.0,
        expected_gain=0.15,
        recommended_if=["not model_family == 'tree'"],
    ))

    templates.append(_template(
        hypothesis_id="scaling_robust_outlier_safe",
        name="Robust Outlier Scaling",
        description="Scales features using median and interquartile range (IQR) to reduce outlier impacts.",
        kind=HypothesisKind.SCALING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.OUTLIERS],
        preprocessing=PreprocessingPolicy(scaling_strategy="robust"),
        estimated_cost=1.1,
        expected_gain=0.18,
        recommended_if=["has_outliers"],
    ))

    templates.append(_template(
        hypothesis_id="scaling_minmax_nn_safe",
        name="MinMax Normalization",
        description="Translates features to the bounding range [0, 1]. Safe for neural networks.",
        kind=HypothesisKind.SCALING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        preprocessing=PreprocessingPolicy(scaling_strategy="minmax"),
        estimated_cost=1.0,
        expected_gain=0.12,
        recommended_if=["model_family == 'nn'"],
    ))

    templates.append(_template(
        hypothesis_id="scaling_power_transform_optional",
        name="Power Transform (Yeo-Johnson)",
        description="Applies power transform to stabilize variance and normalize distributions. Higher cost/risk.",
        kind=HypothesisKind.SCALING,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        problem_signals=[ProblemSignal.SKEWED_NUMERIC],
        preprocessing=PreprocessingPolicy(scaling_strategy="pca"),
        estimated_cost=2.5,
        expected_gain=0.2,
        recommended_if=["skewed_numeric"],
    ))

    templates.append(_template(
        hypothesis_id="scaling_quantile_transform_optional",
        name="Quantile Normalization Transform",
        description="Maps features to a uniform or normal distribution. Higher cost/risk.",
        kind=HypothesisKind.SCALING,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        preprocessing=PreprocessingPolicy(scaling_strategy="pca"),
        estimated_cost=2.8,
        expected_gain=0.22,
    ))

    # ==========================================
    # 3. CATEGORICAL ENCODING HYPOTHESES
    # ==========================================
    templates.append(_template(
        hypothesis_id="encoding_onehot_low_cardinality",
        name="One-Hot Encoding (Low Cardinality)",
        description="Applies one-hot encoding on categorical features with low cardinality.",
        kind=HypothesisKind.CATEGORICAL_ENCODING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.LOW_CARDINALITY],
        preprocessing=PreprocessingPolicy(encoding_strategy="onehot"),
        estimated_cost=1.0,
        expected_gain=0.15,
        recommended_if=["categorical_ratio > 0.0"],
    ))

    templates.append(_template(
        hypothesis_id="encoding_onehot_medium_cardinality_pruned",
        name="One-Hot Encoding with Pruning",
        description="One-hot encodes only top categories, collapsing remaining classes to 'other'.",
        kind=HypothesisKind.CATEGORICAL_ENCODING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES],
        preprocessing=PreprocessingPolicy(encoding_strategy="onehot"),
        estimated_cost=1.2,
        expected_gain=0.14,
    ))

    templates.append(_template(
        hypothesis_id="encoding_ordinal_tree_safe",
        name="Ordinal Category Encoding",
        description="Encodes categories to ascending integers. Safe and memory-efficient for trees.",
        kind=HypothesisKind.CATEGORICAL_ENCODING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES],
        preprocessing=PreprocessingPolicy(encoding_strategy="ordinal"),
        estimated_cost=0.8,
        expected_gain=0.12,
        recommended_if=["model_family == 'tree'"],
    ))

    templates.append(_template(
        hypothesis_id="encoding_frequency_high_cardinality",
        name="Frequency Category Encoding",
        description="Encodes categories to their corresponding representation frequencies.",
        kind=HypothesisKind.CATEGORICAL_ENCODING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.HIGH_CARDINALITY],
        preprocessing=PreprocessingPolicy(encoding_strategy="frequency"),
        estimated_cost=1.1,
        expected_gain=0.18,
        recommended_if=["high_cardinality"],
    ))

    templates.append(_template(
        hypothesis_id="encoding_count_high_cardinality",
        name="Occurrence Count Category Encoding",
        description="Encodes categories to their raw value counts.",
        kind=HypothesisKind.CATEGORICAL_ENCODING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.HIGH_CARDINALITY],
        preprocessing=PreprocessingPolicy(encoding_strategy="frequency"),
        estimated_cost=1.1,
        expected_gain=0.16,
        recommended_if=["high_cardinality"],
    ))

    templates.append(_template(
        hypothesis_id="encoding_hashing_high_cardinality_optional",
        name="Feature Hashing (Hash Trick)",
        description="Maps high-cardinality features to a bounded index space. Optional transform.",
        kind=HypothesisKind.CATEGORICAL_ENCODING,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.HIGH_CARDINALITY],
        preprocessing=PreprocessingPolicy(encoding_strategy="hash"),
        estimated_cost=1.8,
        expected_gain=0.15,
        recommended_if=["high_cardinality"],
    ))

    templates.append(_template(
        hypothesis_id="encoding_target_oof_classification_optional",
        name="Target Encoding Classification (OOF Safe)",
        description="Target encoding with strict out-of-fold partitions for classification tasks. Leakage-sensitive.",
        kind=HypothesisKind.CATEGORICAL_ENCODING,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.HIGH_CARDINALITY, ProblemSignal.LEAKAGE_RISK],
        preprocessing=PreprocessingPolicy(encoding_strategy="target"),
        estimated_cost=2.5,
        expected_gain=0.25,
        recommended_if=["high_cardinality", "not leakage_risk"],
    ))

    templates.append(_template(
        hypothesis_id="encoding_target_oof_regression_optional",
        name="Target Encoding Regression (OOF Safe)",
        description="Target encoding with strict out-of-fold partitions for regression tasks. Leakage-sensitive.",
        kind=HypothesisKind.CATEGORICAL_ENCODING,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        task_types=[TaskType.REGRESSION],
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.HIGH_CARDINALITY, ProblemSignal.LEAKAGE_RISK],
        preprocessing=PreprocessingPolicy(encoding_strategy="target"),
        estimated_cost=2.5,
        expected_gain=0.22,
        recommended_if=["high_cardinality", "not leakage_risk"],
    ))

    templates.append(_template(
        hypothesis_id="encoding_leave_one_out_oof_optional",
        name="Leave-One-Out Encoding (OOF Safe)",
        description="Similar to target encoding but computes mean excluding current row. Optional transform.",
        kind=HypothesisKind.CATEGORICAL_ENCODING,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.HIGH_CARDINALITY],
        preprocessing=PreprocessingPolicy(encoding_strategy="target"),
        estimated_cost=2.8,
        expected_gain=0.26,
    ))

    templates.append(_template(
        hypothesis_id="encoding_catboost_native_if_available",
        name="Native CatBoost Encoding Integration",
        description="Bypasses preprocessing encoders to leverage native CatBoost categorical processing.",
        kind=HypothesisKind.CATEGORICAL_ENCODING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES],
        preprocessing=PreprocessingPolicy(encoding_strategy="none"),
        estimated_cost=1.2,
        expected_gain=0.28,
        recommended_if=["model_family == 'gradient_boosting'"],
    ))

    # ==========================================
    # 4. FEATURE ENGINEERING HYPOTHESES
    # ==========================================
    templates.append(_template(
        hypothesis_id="datetime_parts_basic",
        name="Basic Datetime Decomposition",
        description="Extracts integer components (year, month, day, dayofweek, hour) from datetimes.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.DATETIME_FEATURES],
        feature_policy=FeaturePolicy(feature_engineering_strategy="datetime_parts"),
        estimated_cost=1.0,
        expected_gain=0.2,
        recommended_if=["has_datetime"],
    ))

    templates.append(_template(
        hypothesis_id="datetime_cyclical_month_day",
        name="Cyclical Datetime Encoding",
        description="Transforms cyclical fields (month, day) into sine/cosine components.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.DATETIME_FEATURES],
        feature_policy=FeaturePolicy(feature_engineering_strategy="datetime_parts"),
        estimated_cost=1.2,
        expected_gain=0.18,
        recommended_if=["has_datetime"],
    ))

    templates.append(_template(
        hypothesis_id="numeric_ratio_features",
        name="Bounded Numeric Ratios",
        description="Generates ratio interaction features between high-importance continuous columns.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.NUMERIC_FEATURES],
        feature_policy=FeaturePolicy(feature_engineering_strategy="interactions"),
        estimated_cost=1.5,
        expected_gain=0.15,
        recommended_if=["many_features == False"],
    ))

    templates.append(_template(
        hypothesis_id="numeric_difference_features",
        name="Numeric Differences",
        description="Computes differences between highly correlated numeric variables.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.NUMERIC_FEATURES],
        feature_policy=FeaturePolicy(feature_engineering_strategy="interactions"),
        estimated_cost=1.3,
        expected_gain=0.12,
    ))

    templates.append(_template(
        hypothesis_id="numeric_product_features",
        name="Numeric Products",
        description="Multiplies key numeric feature pairs. Bounded and pruned by Stage 1 indicators.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.NUMERIC_FEATURES],
        feature_policy=FeaturePolicy(feature_engineering_strategy="interactions"),
        estimated_cost=1.5,
        expected_gain=0.14,
    ))

    templates.append(_template(
        hypothesis_id="numeric_log_transform_skewed",
        name="Skewness Log Transformation",
        description="Applies natural log transform to heavily skewed numeric columns.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.SKEWED_NUMERIC],
        estimated_cost=0.8,
        expected_gain=0.12,
        recommended_if=["skewed_numeric"],
    ))

    templates.append(_template(
        hypothesis_id="numeric_clip_outliers_robust",
        name="Robust Outlier Clipping",
        description="Clips numeric feature extremes based on 1st and 99th percentiles.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.OUTLIERS],
        estimated_cost=0.9,
        expected_gain=0.1,
        recommended_if=["has_outliers"],
    ))

    templates.append(_template(
        hypothesis_id="numeric_bin_quantile",
        name="Quantile Numeric Binning",
        description="Discretizes continuous columns into uniform bins based on quantiles.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        problem_signals=[ProblemSignal.NUMERIC_FEATURES],
        estimated_cost=1.2,
        expected_gain=0.08,
    ))

    templates.append(_template(
        hypothesis_id="numeric_polynomial_degree2_linear_only",
        name="Degree 2 Polynomial Interactions",
        description="Computes degree-2 polynomial features. Linear-model-focused and limited.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        feature_policy=FeaturePolicy(feature_engineering_strategy="polynomial", allow_interactions=True),
        estimated_cost=3.0,
        expected_gain=0.25,
        recommended_if=["model_family == 'linear'", "many_features == False"],
    ))

    templates.append(_template(
        hypothesis_id="groupby_aggregate_categorical_numeric_optional",
        name="Groupby Aggregation Features",
        description="Aggregates numeric fields grouped by categoricals. Leakage-safe, never aggregates target.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.NUMERIC_FEATURES],
        estimated_cost=3.5,
        expected_gain=0.28,
        recommended_if=["not leakage_risk"],
    ))

    templates.append(_template(
        hypothesis_id="rare_category_grouping",
        name="Group Rare Categories",
        description="Groups categories with support below 1% into a generic 'rare_value' bucket.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.HIGH_CARDINALITY],
        estimated_cost=0.9,
        expected_gain=0.12,
        recommended_if=["high_cardinality"],
    ))

    templates.append(_template(
        hypothesis_id="text_length_basic_safe",
        name="Basic Text Length extraction",
        description="Calculates character/token count features from text-like columns. No NLP embedding yet.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        problem_signals=[ProblemSignal.TEXT_LIKE_FEATURES],
        feature_policy=FeaturePolicy(feature_engineering_strategy="text_vectorization"),
        estimated_cost=1.0,
        expected_gain=0.1,
        recommended_if=["has_text"],
    ))

    templates.append(_template(
        hypothesis_id="boolean_flag_normalization",
        name="Boolean Flag Normalization",
        description="Normalizes messy/inconsistent boolean expressions into clean 0/1 integers.",
        kind=HypothesisKind.FEATURE_ENGINEERING,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_0_FAST_BASELINE,
        estimated_cost=0.6,
        expected_gain=0.05,
    ))

    # ==========================================
    # 5. FEATURE SELECTION HYPOTHESES
    # ==========================================
    templates.append(_template(
        hypothesis_id="feature_selection_none",
        name="No Feature Selection",
        description="Retains all engineered features for training.",
        kind=HypothesisKind.FEATURE_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_0_FAST_BASELINE,
        feature_policy=FeaturePolicy(feature_selection_strategy="none"),
        estimated_cost=0.5,
        expected_gain=0.0,
    ))

    templates.append(_template(
        hypothesis_id="feature_selection_variance_threshold",
        name="Variance Threshold Selection",
        description="Removes features with variance lower than 1e-4.",
        kind=HypothesisKind.FEATURE_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        feature_policy=FeaturePolicy(feature_selection_strategy="variance_threshold"),
        estimated_cost=0.8,
        expected_gain=0.05,
    ))

    templates.append(_template(
        hypothesis_id="feature_selection_missingness_threshold",
        name="Missingness Pruning",
        description="Prunes features containing missingness above the designated threshold (e.g. 50%).",
        kind=HypothesisKind.FEATURE_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_1_STRONG_CLASSICAL,
        feature_policy=FeaturePolicy(feature_selection_strategy="variance_threshold"),
        estimated_cost=0.8,
        expected_gain=0.08,
    ))

    templates.append(_template(
        hypothesis_id="feature_selection_correlation_prune",
        name="Correlation-Based Pruning",
        description="Prunes collinear variables having pearson correlation coefficient > 0.95.",
        kind=HypothesisKind.FEATURE_SELECTION,
        stage=HypothesisStage.STAGE_2_MODELING,
        tier=HypothesisTier.TIER_2_EXTENDED_VARIATIONS,
        feature_policy=FeaturePolicy(feature_selection_strategy="variance_threshold"),
        estimated_cost=1.2,
        expected_gain=0.1,
    ))

    templates.append(_template(
        hypothesis_id="feature_selection_mutual_info_top_k_optional",
        name="Mutual Info Feature Selection",
        description="Keeps top-K features based on mutual information. Must be CV-safe.",
        kind=HypothesisKind.FEATURE_SELECTION,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        feature_policy=FeaturePolicy(feature_selection_strategy="univariate"),
        estimated_cost=2.0,
        expected_gain=0.15,
    ))

    templates.append(_template(
        hypothesis_id="feature_selection_model_importance_top_k_optional",
        name="Model-Based Importance Pruning",
        description="Prunes bottom features according to initial LightGBM/XGBoost feature importance.",
        kind=HypothesisKind.FEATURE_SELECTION,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_3_ADVANCED_HPO,
        feature_policy=FeaturePolicy(feature_selection_strategy="ablation"),
        estimated_cost=2.5,
        expected_gain=0.2,
    ))

    templates.append(_template(
        hypothesis_id="feature_selection_shap_top_k_optional",
        name="SHAP Feature Selection",
        description="Selects top features using average absolute SHAP values. Optional and evidence-gated.",
        kind=HypothesisKind.FEATURE_SELECTION,
        stage=HypothesisStage.STAGE_3_ADVANCED_LAB,
        tier=HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED,
        feature_policy=FeaturePolicy(feature_selection_strategy="ablation"),
        estimated_cost=4.5,
        expected_gain=0.25,
        requires_optional_dependency=True,
        optional_dependencies=["shap"],
    ))

    # Verification checks
    _validate_unique_ids(templates)
    for t in templates:
        w = validate_template_safety(t)
        if w:
            raise ValueError(f"Template safety check failed for {t.hypothesis_id}: {w}")

    return templates


def get_preprocessing_hypothesis_catalog() -> list[HypothesisTemplate]:
    return build_preprocessing_hypotheses()


def summarize_preprocessing_catalog() -> dict[str, Any]:
    templates = build_preprocessing_hypotheses()
    return _safe_catalog_summary(templates)


def export_preprocessing_catalog_json(output_path: str | Path) -> Path:
    templates = build_preprocessing_hypotheses()
    serializable = [t.to_dict() for t in templates]
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(serializable, f, indent=2)
    return p


__all__ = [
    "PREPROCESSING_CATALOG_NAME",
    "PREPROCESSING_CATALOG_ARTIFACT",
    "build_preprocessing_hypotheses",
    "get_preprocessing_hypothesis_catalog",
    "summarize_preprocessing_catalog",
    "export_preprocessing_catalog_json",
]
