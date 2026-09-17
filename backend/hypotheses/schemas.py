from __future__ import annotations

import dataclasses
import hashlib
import json
from enum import Enum
from typing import Any

# Enums
class HypothesisStage(str, Enum):
    STAGE_1_DATA_REASONING = "stage_1_data_reasoning"
    STAGE_2_MODELING = "stage_2_modeling"
    STAGE_3_ADVANCED_LAB = "stage_3_advanced_lab"
    CROSS_STAGE = "cross_stage"


class HypothesisTier(str, Enum):
    TIER_0_FAST_BASELINE = "tier_0_fast_baseline"
    TIER_1_STRONG_CLASSICAL = "tier_1_strong_classical"
    TIER_2_EXTENDED_VARIATIONS = "tier_2_extended_variations"
    TIER_3_ADVANCED_HPO = "tier_3_advanced_hpo"
    TIER_4_STAGE_3_NEURAL_ADVANCED = "tier_4_stage_3_neural_advanced"


class TaskType(str, Enum):
    BINARY_CLASSIFICATION = "binary_classification"
    MULTICLASS_CLASSIFICATION = "multiclass_classification"
    REGRESSION = "regression"
    TIME_SERIES_FORECASTING = "time_series_forecasting"


class ProblemSignal(str, Enum):
    HIGH_CARDINALITY = "high_cardinality"
    MISSING_VALUES = "missing_values"
    IMBALANCED_TARGET = "imbalanced_target"
    OUTLIERS = "outliers"
    TIME_SERIES = "time_series"
    DATETIME_FEATURES = "datetime_features"
    TEXT_FEATURES = "text_features"
    HIGH_DIMENSIONALITY = "high_dimensionality"
    HIGH_MISSINGNESS = "high_missingness"
    CATEGORICAL_FEATURES = "categorical_features"
    LOW_CARDINALITY = "low_cardinality"
    NUMERIC_FEATURES = "numeric_features"
    SKEWED_NUMERIC = "skewed_numeric"
    TEXT_LIKE_FEATURES = "text_like_features"
    CLASS_IMBALANCE = "class_imbalance"
    SMALL_DATASET = "small_dataset"
    LARGE_DATASET = "large_dataset"
    MANY_FEATURES = "many_features"
    SPARSE_FEATURES = "sparse_features"
    LEAKAGE_RISK = "leakage_risk"
    PLATEAU = "plateau"


class HypothesisKind(str, Enum):
    PREPROCESSING = "preprocessing"
    MISSINGNESS = "missingness"
    CATEGORICAL_ENCODING = "categorical_encoding"
    SCALING = "scaling"
    FEATURE_ENGINEERING = "feature_engineering"
    FEATURE_SELECTION = "feature_selection"
    MODEL_SELECTION = "model_selection"
    HPO_SPACE = "hpo_space"
    CALIBRATION = "calibration"
    THRESHOLD_TUNING = "threshold_tuning"
    ENSEMBLE = "ensemble"
    NEURAL_ARCHITECTURE = "neural_architecture"
    NEURAL_TRAINING = "neural_training"
    STAGE_3_ADVANCED = "stage_3_advanced"


class PreprocessingFamily(str, Enum):
    STANDARD = "standard"
    ROBUST = "robust"
    NONE = "none"


class MissingnessStrategy(str, Enum):
    DROP = "drop"
    MEAN = "mean"
    MEDIAN = "median"
    MODE = "mode"
    CONSTANT = "constant"
    IMPUTE = "impute"


class CategoricalEncodingStrategy(str, Enum):
    ONEHOT = "onehot"
    ORDINAL = "ordinal"
    TARGET = "target"
    FREQUENCY = "frequency"
    HASH = "hash"
    NONE = "none"


class ScalingStrategy(str, Enum):
    NONE = "none"
    STANDARD = "standard"
    MINMAX = "minmax"
    ROBUST = "robust"
    PCA = "pca"


class FeatureEngineeringStrategy(str, Enum):
    NONE = "none"
    INTERACTIONS = "interactions"
    POLYNOMIAL = "polynomial"
    DATETIME_PARTS = "datetime_parts"
    TEXT_VECTORIZATION = "text_vectorization"


class FeatureSelectionStrategy(str, Enum):
    NONE = "none"
    VARIANCE_THRESHOLD = "variance_threshold"
    UNIVARIATE = "univariate"
    ABLATION = "ablation"


class ModelFamily(str, Enum):
    TREE = "tree"
    LINEAR = "linear"
    KNN = "knn"
    BAYES = "bayes"
    SVM = "svm"
    NN = "nn"
    GRADIENT_BOOSTING = "gradient_boosting"
    RANDOM_FOREST = "random_forest"


class ModelType(str, Enum):
    LIGHTGBM = "lightgbm"
    XGBOOST = "xgboost"
    CATBOOST = "catboost"
    HIST_GRADIENT_BOOSTING = "hist_gradient_boosting"
    LOGISTIC_REGRESSION = "logistic_regression"
    RIDGE_CLASSIFIER = "ridge_classifier"
    RANDOM_FOREST_CLASSIFIER = "random_forest_classifier"
    EXTRA_TREES_CLASSIFIER = "extra_trees_classifier"
    VIXANA_TABULAR_NN = "vixana_tabular_nn"


class HPOStrategy(str, Enum):
    GRID = "grid"
    RANDOM = "random"
    BAYESIAN = "bayesian"
    DEFAULT = "default"


class CalibrationStrategy(str, Enum):
    NONE = "none"
    SIGMOID = "sigmoid"
    ISOTONIC = "isotonic"


class ThresholdStrategy(str, Enum):
    NONE = "none"
    ROC_AUC = "roc_auc"
    F1_OPTIMIZED = "f1_optimized"
    BALANCED = "balanced"


class EnsembleStrategy(str, Enum):
    NONE = "none"
    VOTING = "voting"
    STACKING = "stacking"


class NeuralArchitectureFamily(str, Enum):
    MLP = "mlp"
    TABNET = "tabnet"
    FT_TRANSFORMER = "ft_transformer"
    NONE = "none"


class NeuralTrainingStrategy(str, Enum):
    STANDARD = "standard"
    COSINE_ANNEALING = "cosine_annealing"
    REDUCE_ON_PLATEAU = "reduce_on_plateau"
    NONE = "none"


class HypothesisStatus(str, Enum):
    ACTIVE = "active"
    DEPRECATED = "deprecated"
    EXPERIMENTAL = "experimental"


class CompatibilityDecision(str, Enum):
    COMPATIBLE = "compatible"
    INCOMPATIBLE = "incompatible"
    CONDITIONALLY_COMPATIBLE = "conditionally_compatible"


class CandidatePriority(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# Helper Functions
def to_json_safe(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if dataclasses.is_dataclass(value):
        return {k: to_json_safe(getattr(value, k)) for k in value.__dataclass_fields__}
    if isinstance(value, dict):
        return {str(k): to_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_json_safe(v) for v in value]
    return value


def canonical_json(value: Any) -> str:
    safe_val = to_json_safe(value)
    return json.dumps(safe_val, sort_keys=True, separators=(",", ":"))


def stable_hash(value: Any) -> str:
    json_str = canonical_json(value)
    return hashlib.sha256(json_str.encode("utf-8")).hexdigest()


# Dataclasses
@dataclasses.dataclass
class DatasetProfileSignals:
    task_type: str = ""
    n_rows: int = 0
    n_features: int = 0
    categorical_ratio: float = 0.0
    has_high_cardinality: bool = False
    missing_ratio: float = 0.0
    is_imbalanced: bool = False
    has_outliers: bool = False
    has_datetime: bool = False
    has_text: bool = False

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


@dataclasses.dataclass
class PreprocessingPolicy:
    missing_strategy: str = "median"
    impute_categorical: str = "most_frequent"
    scaling_strategy: str = "none"
    encoding_strategy: str = "onehot"

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


@dataclasses.dataclass
class FeaturePolicy:
    feature_engineering_strategy: str = "none"
    feature_selection_strategy: str = "none"
    allow_interactions: bool = False

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


@dataclasses.dataclass
class ModelPolicy:
    model_family: str = "tree"
    model_type: str = "lightgbm"

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


@dataclasses.dataclass
class HPOSearchSpace:
    hpo_space_id: str = "default"
    search_strategy: str = "grid"
    param_grids: dict[str, Any] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


@dataclasses.dataclass
class NeuralPolicy:
    architecture_family: str = "none"
    training_strategy: str = "none"
    hidden_layers: list[int] = dataclasses.field(default_factory=list)
    protected_candidate: bool = True
    adapter_type: str = ""
    metadata: dict[str, Any] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


@dataclasses.dataclass
class HypothesisTemplate:
    hypothesis_id: str
    name: str
    description: str
    kind: HypothesisKind
    stage: HypothesisStage
    tier: HypothesisTier
    task_types: list[TaskType]
    problem_signals: list[ProblemSignal] = dataclasses.field(default_factory=list)
    preprocessing: PreprocessingPolicy = dataclasses.field(default_factory=PreprocessingPolicy)
    feature_policy: FeaturePolicy = dataclasses.field(default_factory=FeaturePolicy)
    model_policy: ModelPolicy = dataclasses.field(default_factory=ModelPolicy)
    hpo_space: HPOSearchSpace = dataclasses.field(default_factory=HPOSearchSpace)
    neural_policy: NeuralPolicy = dataclasses.field(default_factory=NeuralPolicy)
    calibration: CalibrationStrategy = CalibrationStrategy.NONE
    thresholding: ThresholdStrategy = ThresholdStrategy.NONE
    ensemble: EnsembleStrategy = EnsembleStrategy.NONE
    estimated_cost: float = 1.0
    expected_gain: float = 0.0
    risk_level: str = "safe"
    requires_stage_3_gate: bool = False
    requires_gpu: bool = False
    requires_optional_dependency: bool = False
    optional_dependencies: list[str] = dataclasses.field(default_factory=list)
    blocked_if: list[str] = dataclasses.field(default_factory=list)
    recommended_if: list[str] = dataclasses.field(default_factory=list)
    status: HypothesisStatus = HypothesisStatus.ACTIVE
    keeper_rule: str = "BestModelKeeper only"
    privacy_rule: str = "No raw rows, targets, predictions, private paths, secrets, or unredacted logs"
    execution_authority: str = "scheduler_only"

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


@dataclasses.dataclass
class HypothesisCompatibilityResult:
    hypothesis_id: str
    compatible: bool
    decision: CompatibilityDecision
    reason: str
    adjusted_priority: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


@dataclasses.dataclass
class CandidateSignature:
    candidate_signature_id: str
    hypothesis_id: str
    stage: str
    tier: str
    task_type: str
    model_family: str
    model_type: str
    preprocessing_signature: str
    feature_signature: str
    hpo_space_id: str
    validation_strategy_id: str
    prepared_data_contract_version: str
    feature_contract_hash: str
    signature_hash: str

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


@dataclasses.dataclass
class CandidatePlan:
    plan_id: str
    signature: CandidateSignature
    priority: CandidatePriority
    estimated_duration_seconds: float = 10.0
    status: str = "queued"

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


@dataclasses.dataclass
class HypothesisSelectionReport:
    run_id: str
    dataset_profile_hash: str
    selected_hypotheses: list[str] = dataclasses.field(default_factory=list)
    blocked_hypotheses: list[str] = dataclasses.field(default_factory=list)
    timestamp: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return to_json_safe(self)


# Helper Hashing & Building Functions
def build_candidate_signature(
    template: HypothesisTemplate,
    contract_version: str,
    feature_contract_hash: str,
    validation_strategy_id: str,
) -> CandidateSignature:
    preprocessing_signature = stable_hash(template.preprocessing.to_dict())
    feature_signature = stable_hash(template.feature_policy.to_dict())

    sig_dict = {
        "hypothesis_id": template.hypothesis_id,
        "stage": template.stage.value if hasattr(template.stage, "value") else str(template.stage),
        "tier": template.tier.value if hasattr(template.tier, "value") else str(template.tier),
        "preprocessing_signature": preprocessing_signature,
        "feature_signature": feature_signature,
        "hpo_space_id": template.hpo_space.hpo_space_id,
        "validation_strategy_id": validation_strategy_id,
        "prepared_data_contract_version": contract_version,
        "feature_contract_hash": feature_contract_hash,
    }

    sig_hash = stable_hash(sig_dict)
    candidate_signature_id = f"sig_{sig_hash[:16]}"

    # Choose a single primary task type for task_type
    primary_task_type = (
        template.task_types[0].value
        if template.task_types
        else "unknown"
    )

    return CandidateSignature(
        candidate_signature_id=candidate_signature_id,
        hypothesis_id=template.hypothesis_id,
        stage=template.stage.value if hasattr(template.stage, "value") else str(template.stage),
        tier=template.tier.value if hasattr(template.tier, "value") else str(template.tier),
        task_type=primary_task_type,
        model_family=template.model_policy.model_family,
        model_type=template.model_policy.model_type,
        preprocessing_signature=preprocessing_signature,
        feature_signature=feature_signature,
        hpo_space_id=template.hpo_space.hpo_space_id,
        validation_strategy_id=validation_strategy_id,
        prepared_data_contract_version=contract_version,
        feature_contract_hash=feature_contract_hash,
        signature_hash=sig_hash,
    )


def validate_template_safety(template: HypothesisTemplate) -> list[str]:
    warnings: list[str] = []

    # 1. Stage 3 template does not require Stage 3 gate
    if template.stage == HypothesisStage.STAGE_3_ADVANCED_LAB and not template.requires_stage_3_gate:
        warnings.append("Stage 3 template does not require Stage 3 gate")

    # 2. Template claims it can promote/export
    if template.keeper_rule != "BestModelKeeper only":
        warnings.append("template claims it can promote/export")

    # 3. Privacy rule is missing
    if not template.privacy_rule or template.privacy_rule != "No raw rows, targets, predictions, private paths, secrets, or unredacted logs":
        warnings.append("privacy rule is missing")

    # 4. Keeper rule is missing
    if not template.keeper_rule:
        warnings.append("keeper rule is missing")

    # 5. GPU required but not marked optional/advanced
    if template.requires_gpu and (not template.requires_optional_dependency or template.tier != HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED):
        warnings.append("GPU required but not marked optional/advanced")

    # 6. Optional dependency missing from optional_dependencies
    if template.requires_optional_dependency and not template.optional_dependencies:
        warnings.append("optional dependency missing from optional_dependencies")

    # 7. Execution authority must be scheduler_only
    if template.execution_authority != "scheduler_only":
        warnings.append("execution authority is not equal to 'scheduler_only'")

    return warnings


# Module-level constants
CATALOG_ARTIFACT_NAME = "hypothesis_catalog.json"
SIGNATURE_REGISTRY_ARTIFACT_NAME = "candidate_signature_registry.json"
CANDIDATE_QUEUE_ARTIFACT_NAME = "candidate_queue.json"
SELECTION_TRACE_ARTIFACT_NAME = "hypothesis_selection_trace.jsonl"

__all__ = [
    "HypothesisStage",
    "HypothesisTier",
    "TaskType",
    "ProblemSignal",
    "HypothesisKind",
    "PreprocessingFamily",
    "MissingnessStrategy",
    "CategoricalEncodingStrategy",
    "ScalingStrategy",
    "FeatureEngineeringStrategy",
    "FeatureSelectionStrategy",
    "ModelFamily",
    "ModelType",
    "HPOStrategy",
    "CalibrationStrategy",
    "ThresholdStrategy",
    "EnsembleStrategy",
    "NeuralArchitectureFamily",
    "NeuralTrainingStrategy",
    "HypothesisStatus",
    "CompatibilityDecision",
    "CandidatePriority",
    "to_json_safe",
    "canonical_json",
    "stable_hash",
    "DatasetProfileSignals",
    "PreprocessingPolicy",
    "FeaturePolicy",
    "ModelPolicy",
    "HPOSearchSpace",
    "NeuralPolicy",
    "HypothesisTemplate",
    "HypothesisCompatibilityResult",
    "CandidateSignature",
    "CandidatePlan",
    "HypothesisSelectionReport",
    "build_candidate_signature",
    "validate_template_safety",
    "CATALOG_ARTIFACT_NAME",
    "SIGNATURE_REGISTRY_ARTIFACT_NAME",
    "CANDIDATE_QUEUE_ARTIFACT_NAME",
    "SELECTION_TRACE_ARTIFACT_NAME",
]
