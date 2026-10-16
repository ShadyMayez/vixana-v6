"""Deterministic Learner Capability Registry and capability descriptors for Vixana V6."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

from .canonical import canonical_digest, to_primitive
from .contracts import TaskType
from .modeling_programs import (
    CategoricalParameter,
    FloatParameter,
    HyperparameterSpace,
    IntegerParameter,
)


REGISTRY_SCHEMA_VERSION = "vixana.v6.learner-registry/1.0"


class LearnerAvailabilityStatus(str, Enum):
    """Execution readiness and availability of a learner in the V6 runtime."""

    AVAILABLE = "AVAILABLE"                      # Installed, active production adapter verified runtime-capable
    UNAVAILABLE = "UNAVAILABLE"                  # Package or dependency absent from environment
    OPTIONAL_DEPENDENCY = "OPTIONAL_DEPENDENCY"  # Optional acceleration or alternative backend
    STUB = "STUB"                                # Descriptor registered but adapter incomplete/stubbed
    UNSUPPORTED_TASK = "UNSUPPORTED_TASK"        # Available learner does not support requested task type


@dataclass(frozen=True, slots=True)
class LearnerResourceProfile:
    """Resource consumption multipliers and hardware characteristics of a learner."""

    memory_multiplier: float = 3.0
    expected_threads: int = 4
    supports_gpu: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "memory_multiplier": self.memory_multiplier,
            "expected_threads": self.expected_threads,
            "supports_gpu": self.supports_gpu,
        }


@dataclass(frozen=True, slots=True)
class LearnerCapabilityDescriptor:
    """Deterministic capability descriptor binding an empirical learner's capabilities and contracts."""

    learner_id: str
    display_name: str
    implementation_id: str
    implementation_version: str
    supported_task_types: tuple[TaskType, ...]
    supports_dense: bool
    supports_sparse: bool
    supports_native_categorical: bool
    supports_missing_values: bool
    requires_finite_values: bool
    probability_support: bool
    multiclass_support: bool
    regression_support: bool
    deterministic_seed_support: bool
    thread_control_support: bool
    resource_profile: LearnerResourceProfile
    availability_status: LearnerAvailabilityStatus
    hyperparameter_schema_version: str
    adapter_identity: str
    schema_version: str = REGISTRY_SCHEMA_VERSION

    def is_compatible_task(self, task_type: TaskType) -> bool:
        return task_type in self.supported_task_types

    @property
    def is_runtime_capable(self) -> bool:
        return self.availability_status == LearnerAvailabilityStatus.AVAILABLE

    def to_dict(self) -> dict[str, Any]:
        return {
            "learner_id": self.learner_id,
            "display_name": self.display_name,
            "implementation_id": self.implementation_id,
            "implementation_version": self.implementation_version,
            "supported_task_types": [t.value for t in self.supported_task_types],
            "supports_dense": self.supports_dense,
            "supports_sparse": self.supports_sparse,
            "supports_native_categorical": self.supports_native_categorical,
            "supports_missing_values": self.supports_missing_values,
            "requires_finite_values": self.requires_finite_values,
            "probability_support": self.probability_support,
            "multiclass_support": self.multiclass_support,
            "regression_support": self.regression_support,
            "deterministic_seed_support": self.deterministic_seed_support,
            "thread_control_support": self.thread_control_support,
            "resource_profile": self.resource_profile.to_dict(),
            "availability_status": self.availability_status.value,
            "hyperparameter_schema_version": self.hyperparameter_schema_version,
            "adapter_identity": self.adapter_identity,
            "schema_version": self.schema_version,
        }

    @property
    def digest(self) -> str:
        """Deterministic digest of scientific learner identity, excluding wall-clock timestamps."""
        return canonical_digest(self.to_dict())


def _safe_pkg_version(module_name: str) -> str:
    """Safely extracts package version if available without loading heavy C shared libraries."""
    dist_name = "scikit-learn" if module_name == "sklearn" else module_name
    try:
        import importlib.metadata
        return str(importlib.metadata.version(dist_name))
    except Exception:
        pass
    try:
        mod = sys.modules.get(module_name)
        if mod is not None:
            return str(getattr(mod, "__version__", "unknown"))
    except Exception:
        pass
    return "unavailable"


# ============================================================================
# 2. Curated Bounded Hyperparameter Spaces
# ============================================================================

def build_logistic_regression_space() -> HyperparameterSpace:
    return HyperparameterSpace(
        learner_id="logistic_regression",
        parameters=(
            FloatParameter(name="C", min_val=0.001, max_val=100.0, default=1.0, log_scale=True, description="Inverse L2 regularization strength"),
            IntegerParameter(name="max_iter", min_val=50, max_val=1000, default=200, step=50, description="Maximum solver iterations"),
            CategoricalParameter(name="solver", allowed_values=("lbfgs", "saga"), default="lbfgs", description="Optimization solver"),
            CategoricalParameter(name="penalty", allowed_values=("l2",), default="l2", description="Regularization penalty"),
        ),
    )


def build_ridge_regression_space() -> HyperparameterSpace:
    return HyperparameterSpace(
        learner_id="ridge_regression",
        parameters=(
            FloatParameter(name="alpha", min_val=0.001, max_val=100.0, default=1.0, log_scale=True, description="L2 regularization strength"),
            CategoricalParameter(name="solver", allowed_values=("auto", "saga"), default="auto", description="Optimization solver"),
        ),
    )


def build_hist_gbdt_space() -> HyperparameterSpace:
    return HyperparameterSpace(
        learner_id="hist_gradient_boosting",
        parameters=(
            IntegerParameter(name="max_iter", min_val=20, max_val=200, default=100, step=10, description="Boosting iterations"),
            IntegerParameter(name="max_depth", min_val=3, max_val=12, default=6, description="Max tree depth"),
            FloatParameter(name="learning_rate", min_val=0.01, max_val=0.3, default=0.1, log_scale=True, description="Shrinkage learning rate"),
            IntegerParameter(name="min_samples_leaf", min_val=5, max_val=50, default=20, description="Minimum samples per leaf"),
            FloatParameter(name="l2_regularization", min_val=0.0, max_val=10.0, default=0.0, description="L2 regularization"),
        ),
    )


def build_extra_trees_space() -> HyperparameterSpace:
    return HyperparameterSpace(
        learner_id="extra_trees",
        parameters=(
            IntegerParameter(name="n_estimators", min_val=20, max_val=150, default=100, step=10, description="Number of randomized trees"),
            IntegerParameter(name="max_depth", min_val=3, max_val=20, default=10, description="Maximum tree depth"),
            IntegerParameter(name="min_samples_split", min_val=2, max_val=20, default=2, description="Min samples to split an internal node"),
            IntegerParameter(name="min_samples_leaf", min_val=1, max_val=10, default=1, description="Min samples per leaf"),
            CategoricalParameter(name="max_features", allowed_values=("sqrt", "log2"), default="sqrt", description="Number of features per split"),
        ),
    )


def build_catboost_space() -> HyperparameterSpace:
    return HyperparameterSpace(
        learner_id="catboost",
        parameters=(
            IntegerParameter(name="iterations", min_val=30, max_val=300, default=100, step=10, description="Boosting iterations"),
            IntegerParameter(name="depth", min_val=3, max_val=8, default=6, description="Oblivious tree depth"),
            FloatParameter(name="learning_rate", min_val=0.01, max_val=0.3, default=0.08, log_scale=True, description="Learning rate"),
            FloatParameter(name="l2_leaf_reg", min_val=1.0, max_val=10.0, default=3.0, description="L2 regularization on leaf values"),
        ),
    )


def build_decision_tree_space() -> HyperparameterSpace:
    return HyperparameterSpace(
        learner_id="decision_tree",
        parameters=(
            IntegerParameter(name="max_depth", min_val=1, max_val=20, default=5, description="Maximum tree depth"),
            IntegerParameter(name="min_samples_split", min_val=2, max_val=20, default=2, description="Min samples to split an internal node"),
            IntegerParameter(name="min_samples_leaf", min_val=1, max_val=10, default=1, description="Min samples per leaf"),
            CategoricalParameter(name="criterion", allowed_values=("gini", "entropy", "log_loss"), default="gini", description="Split quality criterion"),
        ),
    )


def build_stub_space(learner_id: str) -> HyperparameterSpace:
    return HyperparameterSpace(
        learner_id=learner_id,
        parameters=(
            IntegerParameter(name="n_estimators", min_val=20, max_val=200, default=100, description="Placeholder tree count"),
            FloatParameter(name="learning_rate", min_val=0.01, max_val=0.3, default=0.1, description="Placeholder learning rate"),
        ),
    )


# ============================================================================
# 3. Learner Capability Registry Implementation
# ============================================================================

class LearnerCapabilityRegistry:
    """Immutable, deterministic registry of learner capabilities, resource profiles, and hyperparameter spaces."""

    def __init__(
        self,
        descriptors: Sequence[LearnerCapabilityDescriptor] = (),
        spaces: Sequence[HyperparameterSpace] = (),
    ) -> None:
        self._descriptors: dict[str, LearnerCapabilityDescriptor] = {}
        self._spaces: dict[str, HyperparameterSpace] = {}

        for desc in descriptors:
            if desc.learner_id in self._descriptors:
                raise ValueError(f"Duplicate learner_id registration: {desc.learner_id!r}")
            self._descriptors[desc.learner_id] = desc

        for sp in spaces:
            self._spaces[sp.learner_id] = sp

    def get(self, learner_id: str) -> LearnerCapabilityDescriptor:
        if learner_id not in self._descriptors:
            raise KeyError(f"Unknown learner_id: {learner_id!r}. Registered: {tuple(self._descriptors.keys())}")
        return self._descriptors[learner_id]

    def is_available(self, learner_id: str) -> bool:
        try:
            desc = self.get(learner_id)
            return desc.availability_status == LearnerAvailabilityStatus.AVAILABLE
        except KeyError:
            return False

    def get_hyperparameter_space(self, learner_id: str) -> HyperparameterSpace:
        if learner_id not in self._spaces:
            raise KeyError(f"No hyperparameter space declared for learner_id: {learner_id!r}")
        return self._spaces[learner_id]

    def available_learners(self, task_type: TaskType | None = None) -> tuple[LearnerCapabilityDescriptor, ...]:
        result = []
        for desc in self._descriptors.values():
            if desc.availability_status == LearnerAvailabilityStatus.AVAILABLE:
                if task_type is None or task_type in desc.supported_task_types:
                    result.append(desc)
        return tuple(result)

    def all_learners(self) -> tuple[LearnerCapabilityDescriptor, ...]:
        return tuple(self._descriptors.values())

    @property
    def digest(self) -> str:
        items = [d.to_dict() for d in self.all_learners()]
        return canonical_digest(items)


def build_default_learner_registry() -> LearnerCapabilityRegistry:
    """Constructs the canonical V6 Learner Capability Registry binding verified adapters and stubs."""
    sklearn_version = _safe_pkg_version("sklearn")
    catboost_version = _safe_pkg_version("catboost")

    descriptors = (
        # 1. Logistic Regression (Classification)
        LearnerCapabilityDescriptor(
            learner_id="logistic_regression",
            display_name="Logistic Regression",
            implementation_id="sklearn.linear_model.LogisticRegression",
            implementation_version=sklearn_version,
            supported_task_types=(TaskType.BINARY, TaskType.MULTICLASS),
            supports_dense=True,
            supports_sparse=True,
            supports_native_categorical=False,
            supports_missing_values=False,
            requires_finite_values=True,
            probability_support=True,
            multiclass_support=True,
            regression_support=False,
            deterministic_seed_support=True,
            thread_control_support=True,
            resource_profile=LearnerResourceProfile(memory_multiplier=2.0, expected_threads=4),
            availability_status=LearnerAvailabilityStatus.AVAILABLE,
            hyperparameter_schema_version="vixana.v6.hp.logistic-regression/1.0",
            adapter_identity="backend.automl.v6.learner_adapters.LogisticRegressionLearnerAdapter",
        ),
        # 2. Ridge Regression (Regression)
        LearnerCapabilityDescriptor(
            learner_id="ridge_regression",
            display_name="Ridge Regression",
            implementation_id="sklearn.linear_model.Ridge",
            implementation_version=sklearn_version,
            supported_task_types=(TaskType.REGRESSION,),
            supports_dense=True,
            supports_sparse=True,
            supports_native_categorical=False,
            supports_missing_values=False,
            requires_finite_values=True,
            probability_support=False,
            multiclass_support=False,
            regression_support=True,
            deterministic_seed_support=True,
            thread_control_support=True,
            resource_profile=LearnerResourceProfile(memory_multiplier=2.0, expected_threads=4),
            availability_status=LearnerAvailabilityStatus.AVAILABLE,
            hyperparameter_schema_version="vixana.v6.hp.ridge-regression/1.0",
            adapter_identity="backend.automl.v6.learner_adapters.LogisticRegressionLearnerAdapter",
        ),
        # 3. Histogram Gradient Boosting (Classification & Regression)
        LearnerCapabilityDescriptor(
            learner_id="hist_gradient_boosting",
            display_name="Histogram Gradient Boosting",
            implementation_id="sklearn.ensemble.HistGradientBoostingClassifier / Regressor",
            implementation_version=sklearn_version,
            supported_task_types=(TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION),
            supports_dense=True,
            supports_sparse=False,
            supports_native_categorical=True,
            supports_missing_values=True,
            requires_finite_values=False,
            probability_support=True,
            multiclass_support=True,
            regression_support=True,
            deterministic_seed_support=True,
            thread_control_support=False,
            resource_profile=LearnerResourceProfile(memory_multiplier=3.0, expected_threads=4),
            availability_status=LearnerAvailabilityStatus.AVAILABLE,
            hyperparameter_schema_version="vixana.v6.hp.hist-gradient-boosting/1.0",
            adapter_identity="backend.automl.v6.learner_adapters.HistGradientBoostingLearnerAdapter",
        ),
        # 4. Extra Trees (Classification & Regression)
        LearnerCapabilityDescriptor(
            learner_id="extra_trees",
            display_name="Extra Trees",
            implementation_id="sklearn.ensemble.ExtraTreesClassifier / Regressor",
            implementation_version=sklearn_version,
            supported_task_types=(TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION),
            supports_dense=True,
            supports_sparse=False,
            supports_native_categorical=False,
            supports_missing_values=False,
            requires_finite_values=True,
            probability_support=True,
            multiclass_support=True,
            regression_support=True,
            deterministic_seed_support=True,
            thread_control_support=True,
            resource_profile=LearnerResourceProfile(memory_multiplier=4.0, expected_threads=4),
            availability_status=LearnerAvailabilityStatus.AVAILABLE,
            hyperparameter_schema_version="vixana.v6.hp.extra-trees/1.0",
            adapter_identity="backend.automl.v6.learner_adapters.ExtraTreesLearnerAdapter",
        ),
        # 5. CatBoost (Classification & Regression)
        LearnerCapabilityDescriptor(
            learner_id="catboost",
            display_name="CatBoost",
            implementation_id="catboost.CatBoostClassifier / Regressor",
            implementation_version=catboost_version,
            supported_task_types=(TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION),
            supports_dense=True,
            supports_sparse=False,
            supports_native_categorical=True,
            supports_missing_values=True,
            requires_finite_values=False,
            probability_support=True,
            multiclass_support=True,
            regression_support=True,
            deterministic_seed_support=True,
            thread_control_support=True,
            resource_profile=LearnerResourceProfile(memory_multiplier=4.0, expected_threads=4),
            availability_status=LearnerAvailabilityStatus.AVAILABLE,
            hyperparameter_schema_version="vixana.v6.hp.catboost/1.0",
            adapter_identity="backend.automl.v6.learner_adapters.CatBoostLearnerAdapter",
        ),
        # 6. LightGBM (STUB: Descriptor registered in legacy census, adapter missing in V6)
        LearnerCapabilityDescriptor(
            learner_id="lightgbm",
            display_name="LightGBM",
            implementation_id="lightgbm.LGBMClassifier / Regressor",
            implementation_version="STUB",
            supported_task_types=(TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION),
            supports_dense=True,
            supports_sparse=True,
            supports_native_categorical=True,
            supports_missing_values=True,
            requires_finite_values=False,
            probability_support=True,
            multiclass_support=True,
            regression_support=True,
            deterministic_seed_support=True,
            thread_control_support=True,
            resource_profile=LearnerResourceProfile(memory_multiplier=3.5, expected_threads=4),
            availability_status=LearnerAvailabilityStatus.STUB,
            hyperparameter_schema_version="vixana.v6.hp.lightgbm/1.0",
            adapter_identity="STUB_NO_ADAPTER",
        ),
        # 7. XGBoost (STUB: Descriptor registered in legacy census, adapter missing in V6)
        LearnerCapabilityDescriptor(
            learner_id="xgboost",
            display_name="XGBoost",
            implementation_id="xgboost.XGBClassifier / Regressor",
            implementation_version="STUB",
            supported_task_types=(TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION),
            supports_dense=True,
            supports_sparse=True,
            supports_native_categorical=True,
            supports_missing_values=True,
            requires_finite_values=False,
            probability_support=True,
            multiclass_support=True,
            regression_support=True,
            deterministic_seed_support=True,
            thread_control_support=True,
            resource_profile=LearnerResourceProfile(memory_multiplier=4.0, expected_threads=4),
            availability_status=LearnerAvailabilityStatus.STUB,
            hyperparameter_schema_version="vixana.v6.hp.xgboost/1.0",
            adapter_identity="STUB_NO_ADAPTER",
        ),
        # 8. Random Forest (STUB: Descriptor registered in legacy census, adapter missing in V6)
        LearnerCapabilityDescriptor(
            learner_id="random_forest",
            display_name="Random Forest",
            implementation_id="sklearn.ensemble.RandomForestClassifier / Regressor",
            implementation_version="STUB",
            supported_task_types=(TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION),
            supports_dense=True,
            supports_sparse=False,
            supports_native_categorical=False,
            supports_missing_values=False,
            requires_finite_values=True,
            probability_support=True,
            multiclass_support=True,
            regression_support=True,
            deterministic_seed_support=True,
            thread_control_support=True,
            resource_profile=LearnerResourceProfile(memory_multiplier=4.0, expected_threads=4),
            availability_status=LearnerAvailabilityStatus.STUB,
            hyperparameter_schema_version="vixana.v6.hp.random-forest/1.0",
            adapter_identity="STUB_NO_ADAPTER",
        ),
        # 9. Decision Tree (Admitted Empirical Tree Baseline)
        LearnerCapabilityDescriptor(
            learner_id="decision_tree",
            display_name="Decision Tree",
            implementation_id="sklearn.tree.DecisionTreeClassifier",
            implementation_version=sklearn_version,
            supported_task_types=(TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION),
            supports_dense=True,
            supports_sparse=True,
            supports_native_categorical=False,
            supports_missing_values=False,
            requires_finite_values=True,
            probability_support=True,
            multiclass_support=True,
            regression_support=True,
            deterministic_seed_support=True,
            thread_control_support=False,
            resource_profile=LearnerResourceProfile(memory_multiplier=2.0, expected_threads=1),
            availability_status=LearnerAvailabilityStatus.AVAILABLE,
            hyperparameter_schema_version="vixana.v6.hp.decision-tree/1.0",
            adapter_identity="backend.automl.v6.learner_adapters.DecisionTreeLearnerAdapter",
        ),
    )

    spaces = (
        build_logistic_regression_space(),
        build_ridge_regression_space(),
        build_hist_gbdt_space(),
        build_extra_trees_space(),
        build_catboost_space(),
        build_decision_tree_space(),
        build_stub_space("lightgbm"),
        build_stub_space("xgboost"),
        build_stub_space("random_forest"),
    )

    return LearnerCapabilityRegistry(descriptors=descriptors, spaces=spaces)


DEFAULT_LEARNER_CAPABILITY_REGISTRY = build_default_learner_registry()
