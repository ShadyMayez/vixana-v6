"""
External AutoML Adapter Interface & Capability Contracts.

Defines the generic adapter contract that all external AutoML integrations must
satisfy.  Every adapter declares its capabilities, resource requirements, and
failure modes.  The pipeline uses this contract to:

1. Filter adapters by task type, dataset size, and resource budget.
2. Fit models in a fold-safe OOF loop.
3. Collect predictions through a uniform interface.
4. Gracefully degrade when an optional dependency is missing.

No adapter may access holdout data, bypass fold assignments, or perform
unsandboxed filesystem writes.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Capability & resource contracts
# ---------------------------------------------------------------------------

class TaskType(str, Enum):
    BINARY = "binary"
    MULTICLASS = "multiclass"
    REGRESSION = "regression"


class CategoricalHandling(str, Enum):
    NATIVE = "native"                 # Model handles categories internally (CatBoost, LightGBM)
    REQUIRES_ENCODING = "requires_encoding"  # Must be label/one-hot encoded first
    REJECTED = "rejected"             # Cannot process categorical features at all


class MissingValueHandling(str, Enum):
    NATIVE = "native"
    REQUIRES_IMPUTATION = "requires_imputation"
    REJECTED = "rejected"


class LatencyClass(str, Enum):
    FAST = "fast"        # < 30 seconds
    MEDIUM = "medium"    # 30s – 5 min
    SLOW = "slow"        # > 5 min


class MemoryClass(str, Enum):
    LOW = "low"          # < 500 MB
    MEDIUM = "medium"    # 500 MB – 2 GB
    HIGH = "high"        # > 2 GB


@dataclass
class ModelCapabilities:
    """
    Typed capability declaration for an external adapter.

    Used by the pipeline to decide whether an adapter is suitable for a given
    dataset and resource budget *before* any fitting is attempted.
    """
    supported_task_types: list[TaskType] = field(
        default_factory=lambda: [TaskType.BINARY, TaskType.MULTICLASS, TaskType.REGRESSION]
    )
    categorical_handling: CategoricalHandling = CategoricalHandling.REQUIRES_ENCODING
    missing_value_handling: MissingValueHandling = MissingValueHandling.REQUIRES_IMPUTATION
    min_dataset_rows: int = 10
    max_dataset_rows: int = 10_000_000
    min_features: int = 1
    max_features: int = 10_000
    gpu_required: bool = False
    expected_latency: LatencyClass = LatencyClass.MEDIUM
    memory_class: MemoryClass = MemoryClass.MEDIUM
    supports_predict_proba: bool = True
    supports_feature_importance: bool = False
    safe_for_default_install: bool = False
    known_failure_modes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        # Convert enums to strings for serialization
        d["supported_task_types"] = [t.value for t in self.supported_task_types]
        d["categorical_handling"] = self.categorical_handling.value
        d["missing_value_handling"] = self.missing_value_handling.value
        d["expected_latency"] = self.expected_latency.value
        d["memory_class"] = self.memory_class.value
        return d


@dataclass
class ResourceEstimate:
    """Estimated resource cost for a single adapter fit."""
    memory_mb: float = 500.0
    wall_time_seconds: float = 60.0
    gpu_required: bool = False
    reason: str = ""


@dataclass
class SchemaProfile:
    """Dataset schema summary passed to adapters (no raw data)."""
    n_rows: int
    n_features: int
    task_type: TaskType
    n_classes: int = 0
    numeric_count: int = 0
    categorical_count: int = 0
    missing_rate: float = 0.0
    max_cardinality: int = 0


@dataclass
class ValidationResult:
    """Result of adapter schema validation."""
    valid: bool
    reason: str = ""
    warnings: list[str] = field(default_factory=list)


@dataclass
class Recipe:
    """Adapter-specific preprocessing + model configuration recipe."""
    adapter_name: str
    model_params: dict[str, Any] = field(default_factory=dict)
    preprocessing_steps: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class FittedModel:
    """Container for a fitted model returned by an adapter."""
    adapter_name: str
    model_object: Any = None
    training_score: float = 0.0
    fold_index: int = -1
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ArtifactManifest:
    """Manifest of artifacts exported by an adapter."""
    adapter_name: str
    files: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class FailureReport:
    """Structured failure report from an adapter."""
    adapter_name: str
    error_class: str  # "overfit", "underfit", "oom", "timeout", "dependency_missing", "schema_incompatible"
    message: str
    recoverable: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Abstract adapter interface
# ---------------------------------------------------------------------------

class ExternalAutoMLAdapter(ABC):
    """
    Generic adapter contract for external AutoML integrations.

    Every external model or AutoML system must implement this interface to be
    used inside Vixana's pipeline.  The interface guarantees:

    1. Schema validation before fitting.
    2. Resource estimation before allocation.
    3. Fold-safe OOF fitting.
    4. Uniform prediction interface.
    5. Structured failure reporting.
    6. Graceful degradation when dependencies are missing.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique adapter name (e.g., 'flaml', 'tabpfn', 'autogluon')."""
        ...

    @property
    @abstractmethod
    def version(self) -> str:
        """Adapter version string."""
        ...

    @property
    @abstractmethod
    def capabilities(self) -> ModelCapabilities:
        """Declared capability profile for this adapter."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Check whether the adapter's dependencies are importable."""
        ...

    @abstractmethod
    def validate_schema(self, profile: SchemaProfile) -> ValidationResult:
        """
        Validate that the adapter can handle the given dataset schema.
        Must NOT access raw data — only schema metadata.
        """
        ...

    @abstractmethod
    def estimate_resources(self, profile: SchemaProfile) -> ResourceEstimate:
        """Estimate memory and time cost for fitting on this dataset."""
        ...

    @abstractmethod
    def create_recipe(
        self,
        profile: SchemaProfile,
        stage_context: dict[str, Any] | None = None,
    ) -> Recipe:
        """
        Create a preprocessing + model configuration recipe for this dataset.
        The recipe must be serializable and reproducible.
        """
        ...

    @abstractmethod
    def fit_oof(
        self,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        recipe: Recipe,
        budget_seconds: float = 300.0,
    ) -> FittedModel:
        """
        Fit the model on training data and return a FittedModel.

        MUST use only the provided train/val split.  MUST NOT access holdout.
        All learned transformations must be fitted on X_train only.
        """
        ...

    @abstractmethod
    def predict(self, fitted_model: FittedModel, X: pd.DataFrame) -> np.ndarray:
        """Return class predictions (classification) or values (regression)."""
        ...

    @abstractmethod
    def predict_proba(self, fitted_model: FittedModel, X: pd.DataFrame) -> np.ndarray:
        """Return probability predictions.  Shape: (n_samples, n_classes)."""
        ...

    def export_artifacts(self, fitted_model: FittedModel, run_dir: Path) -> ArtifactManifest:
        """Export model artifacts to disk.  Default: no-op."""
        return ArtifactManifest(adapter_name=self.name)

    def explain_failure(self, error: Exception) -> FailureReport:
        """Classify and explain an error encountered during fitting."""
        error_class = "unknown"
        recoverable = True
        msg = str(error)

        if "memory" in msg.lower() or "oom" in msg.lower():
            error_class = "oom"
            recoverable = False
        elif "timeout" in msg.lower():
            error_class = "timeout"
        elif "import" in msg.lower() or "module" in msg.lower():
            error_class = "dependency_missing"
            recoverable = False

        return FailureReport(
            adapter_name=self.name,
            error_class=error_class,
            message=msg,
            recoverable=recoverable,
        )


# ---------------------------------------------------------------------------
# Adapter registry
# ---------------------------------------------------------------------------

class AdapterRegistry:
    """
    Central registry for external adapters.

    Supports lazy registration — adapters are only instantiated when accessed.
    Unavailable adapters (missing dependencies) are silently filtered out.
    """

    def __init__(self) -> None:
        self._adapters: dict[str, ExternalAutoMLAdapter] = {}

    def __contains__(self, name: str) -> bool:
        return name in self._adapters

    def __iter__(self):
        return iter(self._adapters)

    def register(self, adapter: ExternalAutoMLAdapter) -> None:
        """Register an adapter instance."""
        if adapter.is_available():
            self._adapters[adapter.name] = adapter
            logger.info("[AdapterRegistry] Registered adapter '%s' v%s", adapter.name, adapter.version)
        else:
            logger.info(
                "[AdapterRegistry] Adapter '%s' not available (dependency missing). Skipped.",
                adapter.name,
            )

    def get(self, name: str) -> ExternalAutoMLAdapter | None:
        """Get a registered adapter by name."""
        return self._adapters.get(name)

    def list_available(self) -> list[str]:
        """List names of all available adapters."""
        return list(self._adapters.keys())

    def filter_by_task(self, task_type: TaskType) -> list[ExternalAutoMLAdapter]:
        """Return adapters that support the given task type."""
        return [a for a in self._adapters.values() if task_type in a.capabilities.supported_task_types]

    def filter_by_schema(self, profile: SchemaProfile) -> list[ExternalAutoMLAdapter]:
        """Return adapters that validate successfully for the given schema."""
        results = []
        for adapter in self._adapters.values():
            validation = adapter.validate_schema(profile)
            if validation.valid:
                results.append(adapter)
        return results


# ---------------------------------------------------------------------------
# Fake adapter for testing
# ---------------------------------------------------------------------------

class FakeAdapter(ExternalAutoMLAdapter):
    """
    Deterministic mock adapter for contract testing.

    Returns constant predictions and validates all schemas.  Used in unit tests
    to verify that the pipeline correctly wires adapters without requiring any
    external dependency.
    """

    @property
    def name(self) -> str:
        return "fake"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(
            safe_for_default_install=True,
            expected_latency=LatencyClass.FAST,
            memory_class=MemoryClass.LOW,
            supports_feature_importance=False,
        )

    def is_available(self) -> bool:
        return True

    def validate_schema(self, profile: SchemaProfile) -> ValidationResult:
        if profile.n_rows < 2:
            return ValidationResult(valid=False, reason="Need at least 2 rows")
        return ValidationResult(valid=True)

    def estimate_resources(self, profile: SchemaProfile) -> ResourceEstimate:
        return ResourceEstimate(memory_mb=10.0, wall_time_seconds=1.0)

    def create_recipe(self, profile: SchemaProfile, stage_context: dict[str, Any] | None = None) -> Recipe:
        return Recipe(adapter_name="fake", model_params={"strategy": "constant"})

    def fit_oof(
        self,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        recipe: Recipe,
        budget_seconds: float = 300.0,
    ) -> FittedModel:
        # Fit: just remember the most common class
        most_common = y_train.mode().iloc[0] if len(y_train) > 0 else 0
        return FittedModel(
            adapter_name="fake",
            model_object={"most_common": most_common, "n_classes": y_train.nunique()},
            training_score=0.5,
            metadata={"strategy": "most_frequent"},
        )

    def predict(self, fitted_model: FittedModel, X: pd.DataFrame) -> np.ndarray:
        most_common = fitted_model.model_object.get("most_common", 0)
        return np.full(len(X), most_common)

    def predict_proba(self, fitted_model: FittedModel, X: pd.DataFrame) -> np.ndarray:
        n_classes = fitted_model.model_object.get("n_classes", 2)
        n_samples = len(X)
        probs = np.zeros((n_samples, n_classes))
        # Assign 0.9 probability to the most common class
        most_common_idx = min(int(fitted_model.model_object.get("most_common", 0)), n_classes - 1)
        probs[:, most_common_idx] = 0.9
        remaining = 0.1 / max(n_classes - 1, 1)
        for c in range(n_classes):
            if c != most_common_idx:
                probs[:, c] = remaining
        return probs
