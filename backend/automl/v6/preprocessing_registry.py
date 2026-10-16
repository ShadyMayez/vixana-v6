"""Versioned, immutable PreprocessingOperatorRegistry for Vixana V6.

Declares static execution contracts, phases, input/output types,
sparse/dense behaviors, ordering constraints, and resource classes
for the initial 13 preprocessing operators.
Operators are immutable and cannot be registered dynamically by LLM agents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping

from .canonical import canonical_digest, to_primitive
from .type_inference import InferredType


REGISTRY_SCHEMA_VERSION = "vixana.v6.preprocessing-operator-registry/1.0"


class OperatorPhase(str, Enum):
    STRUCTURAL = "STRUCTURAL"
    IMPUTATION = "IMPUTATION"
    ENCODING = "ENCODING"
    SCALING = "SCALING"
    DIMENSIONALITY_REDUCTION = "DIMENSIONALITY_REDUCTION"
    PASSTHROUGH = "PASSTHROUGH"


class BranchKind(str, Enum):
    NUMERIC = "numeric"
    CATEGORICAL = "categorical"
    TEXT = "text"
    GLOBAL = "global"


class FitScope(str, Enum):
    NONE = "NONE"
    TRAIN_FOLD_ONLY = "TRAIN_FOLD_ONLY"
    FULL_SEARCH_PARTITION = "FULL_SEARCH_PARTITION"


class SparseBehavior(str, Enum):
    PRESERVES_SPARSE = "PRESERVES_SPARSE"
    REQUIRES_DENSE = "REQUIRES_DENSE"
    PRODUCES_SPARSE = "PRODUCES_SPARSE"
    PRODUCES_DENSE = "PRODUCES_DENSE"


class DenseBehavior(str, Enum):
    PRESERVES_DENSE = "PRESERVES_DENSE"
    REQUIRES_SPARSE = "REQUIRES_SPARSE"
    PRODUCES_DENSE = "PRODUCES_DENSE"


class ResourceClass(str, Enum):
    CONSTANT = "CONSTANT"
    LINEAR_ROWS = "LINEAR_ROWS"
    LINEAR_FEATURES = "LINEAR_FEATURES"
    QUADRATIC_FEATURES = "QUADRATIC_FEATURES"
    SVD_FACTORIZATION = "SVD_FACTORIZATION"


@dataclass(frozen=True, slots=True)
class ParameterProfileDescriptor:
    profile_id: str
    description: str
    parameter_defaults: dict[str, Any]
    allowed_overrides: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class PreprocessingOperatorDescriptor:
    operator_id: str
    version: str
    phase: OperatorPhase
    branch_affinity: tuple[BranchKind, ...]
    uses_target: bool
    fit_scope: FitScope
    stochastic: bool
    seed_required: bool
    input_types: tuple[InferredType, ...]
    output_type: InferredType
    allowed_parameter_profiles: tuple[ParameterProfileDescriptor, ...]
    sparse_behavior: SparseBehavior
    dense_behavior: DenseBehavior
    resource_class: ResourceClass
    supported_learner_families: tuple[str, ...]
    ordering_constraints: tuple[str, ...]  # e.g. "MUST_FOLLOW:IMPUTATION", "CANNOT_PRECEDE:SCALING"
    forbidden_combinations: tuple[str, ...]
    implementation_identity: str
    schema_version: str = REGISTRY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @property
    def digest(self) -> str:
        return canonical_digest(self)


# Built-in frozen definitions of the 13 required operators
_NUMERIC_TYPES = (InferredType.NUMERIC_FLOAT, InferredType.NUMERIC_INTEGER)
_CATEGORICAL_TYPES = (InferredType.CATEGORICAL, InferredType.BOOLEAN)

BUILTIN_PREPROCESSING_OPERATORS: tuple[PreprocessingOperatorDescriptor, ...] = (
    # 1. NOOP
    PreprocessingOperatorDescriptor(
        operator_id="NOOP",
        version="1.0.0",
        phase=OperatorPhase.PASSTHROUGH,
        branch_affinity=(BranchKind.NUMERIC, BranchKind.CATEGORICAL, BranchKind.TEXT, BranchKind.GLOBAL),
        uses_target=False,
        fit_scope=FitScope.NONE,
        stochastic=False,
        seed_required=False,
        input_types=tuple(InferredType),
        output_type=InferredType.NUMERIC_FLOAT,  # Identity output
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("default", "Identity pass-through", {}),
        ),
        sparse_behavior=SparseBehavior.PRESERVES_SPARSE,
        dense_behavior=DenseBehavior.PRESERVES_DENSE,
        resource_class=ResourceClass.CONSTANT,
        supported_learner_families=("catboost", "hist_gradient_boosting", "extra_trees", "logistic_regression", "ridge_regression"),
        ordering_constraints=(),
        forbidden_combinations=(),
        implementation_identity="vixana.v6.preprocessing.ops.noop:1.0.0",
    ),
    # 2. STRUCTURAL_DROP_CONSTANT
    PreprocessingOperatorDescriptor(
        operator_id="STRUCTURAL_DROP_CONSTANT",
        version="1.0.0",
        phase=OperatorPhase.STRUCTURAL,
        branch_affinity=(BranchKind.NUMERIC, BranchKind.CATEGORICAL, BranchKind.TEXT, BranchKind.GLOBAL),
        uses_target=False,
        fit_scope=FitScope.TRAIN_FOLD_ONLY,
        stochastic=False,
        seed_required=False,
        input_types=tuple(InferredType),
        output_type=InferredType.NUMERIC_FLOAT,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("default", "Drops constant zero-variance features", {}),
        ),
        sparse_behavior=SparseBehavior.PRESERVES_SPARSE,
        dense_behavior=DenseBehavior.PRESERVES_DENSE,
        resource_class=ResourceClass.LINEAR_FEATURES,
        supported_learner_families=("catboost", "hist_gradient_boosting", "extra_trees", "logistic_regression", "ridge_regression"),
        ordering_constraints=("CANNOT_FOLLOW:SCALING", "CANNOT_FOLLOW:ENCODING"),
        forbidden_combinations=(),
        implementation_identity="vixana.v6.preprocessing.ops.drop_constant:1.0.0",
    ),
    # 3. STRUCTURAL_DROP_ALL_MISSING
    PreprocessingOperatorDescriptor(
        operator_id="STRUCTURAL_DROP_ALL_MISSING",
        version="1.0.0",
        phase=OperatorPhase.STRUCTURAL,
        branch_affinity=(BranchKind.NUMERIC, BranchKind.CATEGORICAL, BranchKind.TEXT, BranchKind.GLOBAL),
        uses_target=False,
        fit_scope=FitScope.NONE,
        stochastic=False,
        seed_required=False,
        input_types=tuple(InferredType),
        output_type=InferredType.NUMERIC_FLOAT,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("default", "Drops features with 100% missing values", {}),
        ),
        sparse_behavior=SparseBehavior.PRESERVES_SPARSE,
        dense_behavior=DenseBehavior.PRESERVES_DENSE,
        resource_class=ResourceClass.LINEAR_FEATURES,
        supported_learner_families=("catboost", "hist_gradient_boosting", "extra_trees", "logistic_regression", "ridge_regression"),
        ordering_constraints=("CANNOT_FOLLOW:SCALING", "CANNOT_FOLLOW:ENCODING"),
        forbidden_combinations=(),
        implementation_identity="vixana.v6.preprocessing.ops.drop_all_missing:1.0.0",
    ),
    # 4. NUMERIC_IMPUTE_MEDIAN
    PreprocessingOperatorDescriptor(
        operator_id="NUMERIC_IMPUTE_MEDIAN",
        version="1.0.0",
        phase=OperatorPhase.IMPUTATION,
        branch_affinity=(BranchKind.NUMERIC,),
        uses_target=False,
        fit_scope=FitScope.TRAIN_FOLD_ONLY,
        stochastic=False,
        seed_required=False,
        input_types=_NUMERIC_TYPES,
        output_type=InferredType.NUMERIC_FLOAT,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("default", "Median imputation with optional missing indicator", {"add_indicator": False}, ("add_indicator",)),
            ParameterProfileDescriptor("with_indicator", "Median imputation with missing indicator", {"add_indicator": True}),
        ),
        sparse_behavior=SparseBehavior.REQUIRES_DENSE,
        dense_behavior=DenseBehavior.PRESERVES_DENSE,
        resource_class=ResourceClass.LINEAR_ROWS,
        supported_learner_families=("catboost", "hist_gradient_boosting", "extra_trees", "logistic_regression", "ridge_regression"),
        ordering_constraints=("MUST_PRECEDE:SCALING",),
        forbidden_combinations=("NUMERIC_IMPUTE_MEAN",),
        implementation_identity="vixana.v6.preprocessing.ops.impute_median:1.0.0",
    ),
    # 5. NUMERIC_IMPUTE_MEAN
    PreprocessingOperatorDescriptor(
        operator_id="NUMERIC_IMPUTE_MEAN",
        version="1.0.0",
        phase=OperatorPhase.IMPUTATION,
        branch_affinity=(BranchKind.NUMERIC,),
        uses_target=False,
        fit_scope=FitScope.TRAIN_FOLD_ONLY,
        stochastic=False,
        seed_required=False,
        input_types=_NUMERIC_TYPES,
        output_type=InferredType.NUMERIC_FLOAT,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("default", "Mean imputation with optional missing indicator", {"add_indicator": False}, ("add_indicator",)),
            ParameterProfileDescriptor("with_indicator", "Mean imputation with missing indicator", {"add_indicator": True}),
        ),
        sparse_behavior=SparseBehavior.REQUIRES_DENSE,
        dense_behavior=DenseBehavior.PRESERVES_DENSE,
        resource_class=ResourceClass.LINEAR_ROWS,
        supported_learner_families=("catboost", "hist_gradient_boosting", "extra_trees", "logistic_regression", "ridge_regression"),
        ordering_constraints=("MUST_PRECEDE:SCALING",),
        forbidden_combinations=("NUMERIC_IMPUTE_MEDIAN",),
        implementation_identity="vixana.v6.preprocessing.ops.impute_mean:1.0.0",
    ),
    # 6. NUMERIC_STANDARD_SCALE
    PreprocessingOperatorDescriptor(
        operator_id="NUMERIC_STANDARD_SCALE",
        version="1.0.0",
        phase=OperatorPhase.SCALING,
        branch_affinity=(BranchKind.NUMERIC,),
        uses_target=False,
        fit_scope=FitScope.TRAIN_FOLD_ONLY,
        stochastic=False,
        seed_required=False,
        input_types=_NUMERIC_TYPES,
        output_type=InferredType.NUMERIC_FLOAT,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("default", "Standard Z-score scaling (zero mean, unit variance)", {"with_mean": True, "with_std": True}),
            ParameterProfileDescriptor("no_mean", "Unit variance scaling preserving sparsity", {"with_mean": False, "with_std": True}),
        ),
        sparse_behavior=SparseBehavior.REQUIRES_DENSE,
        dense_behavior=DenseBehavior.PRESERVES_DENSE,
        resource_class=ResourceClass.LINEAR_ROWS,
        supported_learner_families=("logistic_regression", "ridge_regression", "extra_trees"),
        ordering_constraints=("CANNOT_PRECEDE:IMPUTATION",),
        forbidden_combinations=("NUMERIC_ROBUST_SCALE",),
        implementation_identity="vixana.v6.preprocessing.ops.standard_scale:1.0.0",
    ),
    # 7. NUMERIC_ROBUST_SCALE
    PreprocessingOperatorDescriptor(
        operator_id="NUMERIC_ROBUST_SCALE",
        version="1.0.0",
        phase=OperatorPhase.SCALING,
        branch_affinity=(BranchKind.NUMERIC,),
        uses_target=False,
        fit_scope=FitScope.TRAIN_FOLD_ONLY,
        stochastic=False,
        seed_required=False,
        input_types=_NUMERIC_TYPES,
        output_type=InferredType.NUMERIC_FLOAT,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("default", "Robust quantile/IQR scaling", {"quantile_range": (25.0, 75.0)}),
        ),
        sparse_behavior=SparseBehavior.REQUIRES_DENSE,
        dense_behavior=DenseBehavior.PRESERVES_DENSE,
        resource_class=ResourceClass.LINEAR_ROWS,
        supported_learner_families=("logistic_regression", "ridge_regression"),
        ordering_constraints=("CANNOT_PRECEDE:IMPUTATION",),
        forbidden_combinations=("NUMERIC_STANDARD_SCALE",),
        implementation_identity="vixana.v6.preprocessing.ops.robust_scale:1.0.0",
    ),
    # 8. CATEGORICAL_IMPUTE_MISSING_TOKEN
    PreprocessingOperatorDescriptor(
        operator_id="CATEGORICAL_IMPUTE_MISSING_TOKEN",
        version="1.0.0",
        phase=OperatorPhase.IMPUTATION,
        branch_affinity=(BranchKind.CATEGORICAL,),
        uses_target=False,
        fit_scope=FitScope.NONE,
        stochastic=False,
        seed_required=False,
        input_types=_CATEGORICAL_TYPES,
        output_type=InferredType.CATEGORICAL,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("default", "Replaces null with constant __MISSING__ token", {"token": "__MISSING__"}),
        ),
        sparse_behavior=SparseBehavior.PRESERVES_SPARSE,
        dense_behavior=DenseBehavior.PRESERVES_DENSE,
        resource_class=ResourceClass.CONSTANT,
        supported_learner_families=("catboost", "hist_gradient_boosting", "extra_trees", "logistic_regression", "ridge_regression"),
        ordering_constraints=("MUST_PRECEDE:ENCODING",),
        forbidden_combinations=(),
        implementation_identity="vixana.v6.preprocessing.ops.impute_cat_token:1.0.0",
    ),
    # 9. CATEGORICAL_ONE_HOT
    PreprocessingOperatorDescriptor(
        operator_id="CATEGORICAL_ONE_HOT",
        version="1.0.0",
        phase=OperatorPhase.ENCODING,
        branch_affinity=(BranchKind.CATEGORICAL,),
        uses_target=False,
        fit_scope=FitScope.TRAIN_FOLD_ONLY,
        stochastic=False,
        seed_required=False,
        input_types=_CATEGORICAL_TYPES,
        output_type=InferredType.NUMERIC_FLOAT,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("sparse_default", "Sparse one-hot encoding with unknown handling", {"handle_unknown": "ignore", "drop": "first", "min_frequency": 1, "rare_token": "__RARE__"}, ("handle_unknown", "drop", "min_frequency", "rare_token")),
            ParameterProfileDescriptor("dense_all", "Dense one-hot encoding preserving all levels", {"handle_unknown": "ignore", "drop": None, "min_frequency": 1, "rare_token": "__RARE__"}, ("handle_unknown", "drop", "min_frequency", "rare_token")),
            ParameterProfileDescriptor("rare_pooled", "One-hot encoding with rare category pooling", {"handle_unknown": "ignore", "drop": "first", "min_frequency": 5, "rare_token": "__RARE__"}, ("handle_unknown", "drop", "min_frequency", "rare_token")),
        ),
        sparse_behavior=SparseBehavior.PRODUCES_SPARSE,
        dense_behavior=DenseBehavior.PRODUCES_DENSE,
        resource_class=ResourceClass.QUADRATIC_FEATURES,
        supported_learner_families=("logistic_regression", "ridge_regression"),
        ordering_constraints=("CANNOT_PRECEDE:IMPUTATION",),
        forbidden_combinations=("CATEGORICAL_ORDINAL", "NATIVE_CATEGORICAL_PASSTHROUGH"),
        implementation_identity="vixana.v6.preprocessing.ops.one_hot:1.0.0",
    ),
    # 10. CATEGORICAL_ORDINAL
    PreprocessingOperatorDescriptor(
        operator_id="CATEGORICAL_ORDINAL",
        version="1.0.0",
        phase=OperatorPhase.ENCODING,
        branch_affinity=(BranchKind.CATEGORICAL,),
        uses_target=False,
        fit_scope=FitScope.TRAIN_FOLD_ONLY,
        stochastic=False,
        seed_required=False,
        input_types=_CATEGORICAL_TYPES,
        output_type=InferredType.NUMERIC_FLOAT,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("default", "Deterministic ordinal encoding mapping unseen to -1", {"unknown_value": -1, "min_frequency": 1, "rare_token": "__RARE__"}, ("unknown_value", "min_frequency", "rare_token")),
            ParameterProfileDescriptor("rare_pooled", "Deterministic ordinal encoding with rare category pooling", {"unknown_value": -1, "min_frequency": 5, "rare_token": "__RARE__"}, ("unknown_value", "min_frequency", "rare_token")),
        ),
        sparse_behavior=SparseBehavior.PRESERVES_SPARSE,
        dense_behavior=DenseBehavior.PRESERVES_DENSE,
        resource_class=ResourceClass.LINEAR_ROWS,
        supported_learner_families=("hist_gradient_boosting", "extra_trees", "catboost"),
        ordering_constraints=("CANNOT_PRECEDE:IMPUTATION",),
        forbidden_combinations=("CATEGORICAL_ONE_HOT", "NATIVE_CATEGORICAL_PASSTHROUGH"),
        implementation_identity="vixana.v6.preprocessing.ops.ordinal:1.0.0",
    ),
    # 11. NATIVE_CATEGORICAL_PASSTHROUGH
    PreprocessingOperatorDescriptor(
        operator_id="NATIVE_CATEGORICAL_PASSTHROUGH",
        version="1.0.0",
        phase=OperatorPhase.PASSTHROUGH,
        branch_affinity=(BranchKind.CATEGORICAL,),
        uses_target=False,
        fit_scope=FitScope.NONE,
        stochastic=False,
        seed_required=False,
        input_types=_CATEGORICAL_TYPES,
        output_type=InferredType.CATEGORICAL,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("default", "Passes raw categoricals directly to native tree backend", {}),
        ),
        sparse_behavior=SparseBehavior.PRESERVES_SPARSE,
        dense_behavior=DenseBehavior.PRESERVES_DENSE,
        resource_class=ResourceClass.CONSTANT,
        supported_learner_families=("catboost", "hist_gradient_boosting"),
        ordering_constraints=("CANNOT_PRECEDE:IMPUTATION",),
        forbidden_combinations=("CATEGORICAL_ONE_HOT", "CATEGORICAL_ORDINAL"),
        implementation_identity="vixana.v6.preprocessing.ops.native_categorical:1.0.0",
    ),
    # 12. PCA_VAR_95
    PreprocessingOperatorDescriptor(
        operator_id="PCA_VAR_95",
        version="1.0.0",
        phase=OperatorPhase.DIMENSIONALITY_REDUCTION,
        branch_affinity=(BranchKind.GLOBAL,),
        uses_target=False,
        fit_scope=FitScope.TRAIN_FOLD_ONLY,
        stochastic=True,
        seed_required=True,
        input_types=_NUMERIC_TYPES,
        output_type=InferredType.NUMERIC_FLOAT,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("var_95", "PCA retaining 95% variance", {"n_components": 0.95, "svd_solver": "full"}, ("seed",)),
        ),
        sparse_behavior=SparseBehavior.REQUIRES_DENSE,
        dense_behavior=DenseBehavior.PRODUCES_DENSE,
        resource_class=ResourceClass.SVD_FACTORIZATION,
        supported_learner_families=("logistic_regression", "ridge_regression"),
        ordering_constraints=("MUST_FOLLOW:SCALING",),
        forbidden_combinations=("TRUNCATED_SVD_128",),
        implementation_identity="vixana.v6.preprocessing.ops.pca:1.0.0",
    ),
    # 13. TRUNCATED_SVD_128
    PreprocessingOperatorDescriptor(
        operator_id="TRUNCATED_SVD_128",
        version="1.0.0",
        phase=OperatorPhase.DIMENSIONALITY_REDUCTION,
        branch_affinity=(BranchKind.GLOBAL,),
        uses_target=False,
        fit_scope=FitScope.TRAIN_FOLD_ONLY,
        stochastic=True,
        seed_required=True,
        input_types=_NUMERIC_TYPES,
        output_type=InferredType.NUMERIC_FLOAT,
        allowed_parameter_profiles=(
            ParameterProfileDescriptor("svd_128", "Truncated SVD reducing to min(128, features)", {"n_components": 128, "algorithm": "randomized"}, ("seed",)),
        ),
        sparse_behavior=SparseBehavior.PRESERVES_SPARSE,
        dense_behavior=DenseBehavior.PRODUCES_DENSE,
        resource_class=ResourceClass.SVD_FACTORIZATION,
        supported_learner_families=("logistic_regression", "ridge_regression"),
        ordering_constraints=("CANNOT_PRECEDE:IMPUTATION",),
        forbidden_combinations=("PCA_VAR_95",),
        implementation_identity="vixana.v6.preprocessing.ops.truncated_svd:1.0.0",
    ),
)


class PreprocessingOperatorRegistry:
    """Immutable, versioned registry of authorized preprocessing operators.

    Guarantees that LLM agents cannot dynamically add or alter operators.
    """

    def __init__(
        self,
        operators: tuple[PreprocessingOperatorDescriptor, ...] | None = None,
    ) -> None:
        ops = operators or BUILTIN_PREPROCESSING_OPERATORS
        self._operators: dict[str, PreprocessingOperatorDescriptor] = {
            op.operator_id: op for op in ops
        }
        if len(self._operators) != len(ops):
            raise ValueError("Operator IDs in registry must be strictly unique")

    @property
    def operator_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._operators.keys()))

    def get(self, operator_id: str) -> PreprocessingOperatorDescriptor:
        if operator_id not in self._operators:
            raise KeyError(f"Unknown operator ID: {operator_id!r}")
        return self._operators[operator_id]

    def has(self, operator_id: str) -> bool:
        return operator_id in self._operators

    @property
    def digest(self) -> str:
        return canonical_digest([self._operators[k].to_dict() for k in sorted(self._operators)])


DEFAULT_OPERATOR_REGISTRY = PreprocessingOperatorRegistry()
