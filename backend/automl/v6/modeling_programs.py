"""Typed closed schema for Vixana V6 Modeling Programs and bounded Hyperparameter Contracts."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

from .canonical import canonical_digest, to_primitive
from .contracts import TaskType


MODELING_PROGRAM_SCHEMA_VERSION = "vixana.v6.modeling-program/1.0"
HYPERPARAMETER_SPACE_SCHEMA_VERSION = "vixana.v6.hyperparameter-space/1.0"


class ParameterType(str, Enum):
    INTEGER = "INTEGER"
    FLOAT = "FLOAT"
    CATEGORICAL = "CATEGORICAL"
    BOOLEAN = "BOOLEAN"


class HyperparameterValidationError(ValueError):
    """Raised when a hyperparameter value violates type, bound, or finiteness contracts."""


# ============================================================================
# 1. Bounded Hyperparameter Parameter Descriptors
# ============================================================================

@dataclass(frozen=True, slots=True)
class HyperparameterParameter:
    """Base descriptor for a bounded, deterministic hyperparameter."""

    name: str
    param_type: ParameterType = ParameterType.INTEGER
    default: Any = None
    description: str = ""

    def validate(self, value: Any) -> Any:
        raise NotImplementedError


@dataclass(frozen=True, slots=True)
class IntegerParameter(HyperparameterParameter):
    """Bounded integer parameter descriptor."""

    min_val: int = 0
    max_val: int = 100
    step: int = 1
    log_scale: bool = False
    param_type: ParameterType = ParameterType.INTEGER
    default: Any = 0

    def __post_init__(self) -> None:
        if self.min_val > self.max_val:
            raise ValueError(f"min_val ({self.min_val}) cannot exceed max_val ({self.max_val})")
        if self.step <= 0:
            raise ValueError(f"step must be positive, got {self.step}")
        if not (self.min_val <= self.default <= self.max_val):
            raise ValueError(f"default ({self.default}) out of bounds [{self.min_val}, {self.max_val}]")

    def validate(self, value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise HyperparameterValidationError(
                f"Parameter {self.name!r} expected int, got {type(value).__name__}: {value!r}"
            )
        if value < self.min_val or value > self.max_val:
            raise HyperparameterValidationError(
                f"Parameter {self.name!r} value {value} out of bounds [{self.min_val}, {self.max_val}]"
            )
        return int(value)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.param_type.value,
            "min_val": self.min_val,
            "max_val": self.max_val,
            "step": self.step,
            "log_scale": self.log_scale,
            "default": self.default,
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class FloatParameter(HyperparameterParameter):
    """Bounded float parameter descriptor."""

    min_val: float = 0.0
    max_val: float = 1.0
    step: float | None = None
    log_scale: bool = False
    param_type: ParameterType = ParameterType.FLOAT
    default: Any = 0.0

    def __post_init__(self) -> None:
        if self.min_val > self.max_val:
            raise ValueError(f"min_val ({self.min_val}) cannot exceed max_val ({self.max_val})")
        if math.isnan(self.min_val) or math.isinf(self.min_val) or math.isnan(self.max_val) or math.isinf(self.max_val):
            raise ValueError("Parameter bounds cannot be NaN or Inf")
        if not (self.min_val <= self.default <= self.max_val):
            raise ValueError(f"default ({self.default}) out of bounds [{self.min_val}, {self.max_val}]")

    def validate(self, value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise HyperparameterValidationError(
                f"Parameter {self.name!r} expected float, got {type(value).__name__}: {value!r}"
            )
        if math.isnan(value) or math.isinf(value):
            raise HyperparameterValidationError(
                f"Parameter {self.name!r} cannot be non-finite (NaN or Inf), got: {value}"
            )
        val_f = float(value)
        if val_f < self.min_val or val_f > self.max_val:
            raise HyperparameterValidationError(
                f"Parameter {self.name!r} value {val_f} out of bounds [{self.min_val}, {self.max_val}]"
            )
        return val_f

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.param_type.value,
            "min_val": self.min_val,
            "max_val": self.max_val,
            "step": self.step,
            "log_scale": self.log_scale,
            "default": self.default,
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class CategoricalParameter(HyperparameterParameter):
    """Categorical parameter descriptor with discrete choices."""

    allowed_values: tuple[str, ...] = ()
    param_type: ParameterType = ParameterType.CATEGORICAL
    default: Any = ""

    def __post_init__(self) -> None:
        if not self.allowed_values:
            raise ValueError(f"Categorical parameter {self.name!r} must have at least one allowed value")
        if self.default not in self.allowed_values:
            raise ValueError(
                f"default ({self.default!r}) not in allowed_values: {self.allowed_values}"
            )

    def validate(self, value: Any) -> str:
        if not isinstance(value, str):
            raise HyperparameterValidationError(
                f"Parameter {self.name!r} expected str, got {type(value).__name__}: {value!r}"
            )
        if value not in self.allowed_values:
            raise HyperparameterValidationError(
                f"Parameter {self.name!r} value {value!r} not in allowed choices: {self.allowed_values}"
            )
        return str(value)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.param_type.value,
            "allowed_values": list(self.allowed_values),
            "default": self.default,
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class BooleanParameter(HyperparameterParameter):
    """Boolean parameter descriptor."""

    param_type: ParameterType = ParameterType.BOOLEAN
    default: Any = False

    def __post_init__(self) -> None:
        if not isinstance(self.default, bool):
            raise ValueError(f"default must be bool, got {type(self.default)}")

    def validate(self, value: Any) -> bool:
        if not isinstance(value, bool):
            raise HyperparameterValidationError(
                f"Parameter {self.name!r} expected bool, got {type(value).__name__}: {value!r}"
            )
        return bool(value)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.param_type.value,
            "default": self.default,
            "description": self.description,
        }



# ============================================================================
# 2. Hyperparameter Space Container
# ============================================================================

@dataclass(frozen=True, slots=True)
class HyperparameterSpace:
    """Curated bounded hyperparameter search space for a specific learner family."""

    learner_id: str
    parameters: tuple[HyperparameterParameter, ...]
    schema_version: str = HYPERPARAMETER_SPACE_SCHEMA_VERSION

    @property
    def parameter_names(self) -> tuple[str, ...]:
        return tuple(p.name for p in self.parameters)

    def get_parameter(self, name: str) -> HyperparameterParameter | None:
        for p in self.parameters:
            if p.name == name:
                return p
        return None

    def default_parameters(self) -> dict[str, Any]:
        return {p.name: p.default for p in self.parameters}

    def validate_parameters(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Validates all provided parameters against declared bounds and returns canonical dict."""
        validated: dict[str, Any] = {}
        for k, v in params.items():
            param_desc = self.get_parameter(k)
            if param_desc is None:
                raise HyperparameterValidationError(
                    f"Unknown hyperparameter {k!r} for learner {self.learner_id!r}. "
                    f"Supported parameters: {self.parameter_names}"
                )
            validated[k] = param_desc.validate(v)
        return validated

    def to_dict(self) -> dict[str, Any]:
        return {
            "learner_id": self.learner_id,
            "parameters": [
                p.to_dict() if hasattr(p, "to_dict") else to_primitive(p)
                for p in self.parameters
            ],
            "schema_version": self.schema_version,
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())


# ============================================================================
# 3. Typed Closed Modeling Program Schema
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingProgram:
    """Typed, closed declarative representation of a model invocation.

    Cryptographically binds the preprocessing recipe it consumes.
    Rejects callables, arbitrary Python objects, executable strings, and non-primitives by construction.
    """

    program_id: str
    learner_id: str
    preprocessing_program_digest: str
    hyperparameters: dict[str, Any]
    seed: int
    task_type: TaskType
    metric_contract: str
    resource_contract_version: str = "vixana.v6.resource-contract/1.0"
    schema_version: str = MODELING_PROGRAM_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.program_id or not isinstance(self.program_id, str):
            raise ValueError("program_id must be a non-empty string")
        if not self.learner_id or not isinstance(self.learner_id, str):
            raise ValueError("learner_id must be a non-empty string")
        if not isinstance(self.preprocessing_program_digest, str) or len(self.preprocessing_program_digest) != 64:
            raise ValueError(
                f"preprocessing_program_digest must be a 64-character hex SHA-256 string, "
                f"got {self.preprocessing_program_digest!r}"
            )
        try:
            int(self.preprocessing_program_digest, 16)
        except ValueError:
            raise ValueError("preprocessing_program_digest must be hexadecimal")

        if not isinstance(self.seed, int) or isinstance(self.seed, bool) or self.seed < 0:
            raise ValueError(f"seed must be a non-negative integer, got {self.seed!r}")
        if not isinstance(self.task_type, TaskType):
            raise ValueError(f"task_type must be a valid TaskType enum, got {self.task_type!r}")
        if not self.metric_contract or not isinstance(self.metric_contract, str):
            raise ValueError("metric_contract must be a non-empty string")

        # Structural Safety: Closed schema validation
        if not isinstance(self.hyperparameters, dict):
            raise ValueError("hyperparameters must be a dict")

        for k, v in self.hyperparameters.items():
            if not isinstance(k, str) or not k.strip():
                raise ValueError(f"hyperparameter name must be non-empty str, got {k!r}")
            # Reject callables, lambdas, code objects, modules
            if callable(v) or hasattr(v, "__code__") or hasattr(v, "__call__"):
                raise ValueError(f"arbitrary callable/executable object not permitted in hyperparameter: {k}")
            # Ensure primitive values only
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if math.isnan(v) or math.isinf(v):
                    raise ValueError(f"hyperparameter {k} cannot be NaN or Inf, got: {v}")
            elif not isinstance(v, (str, bool)):
                raise ValueError(
                    f"unsupported hyperparameter value type for {k}: {type(v).__name__} ({v!r})"
                )

    @property
    def canonical_digest(self) -> str:
        """Deterministic cryptographic SHA-256 digest of the semantic modeling program.

        Strictly excludes timestamps, durations, process IDs, and machine-specific paths.
        """
        deterministic_dict = {
            "learner_id": self.learner_id,
            "preprocessing_program_digest": self.preprocessing_program_digest,
            "hyperparameters": {k: self.hyperparameters[k] for k in sorted(self.hyperparameters.keys())},
            "seed": self.seed,
            "task_type": self.task_type.value,
            "metric_contract": self.metric_contract,
            "resource_contract_version": self.resource_contract_version,
            "schema_version": self.schema_version,
        }
        return canonical_digest(deterministic_dict)

    @property
    def digest(self) -> str:
        """Alias for canonical_digest."""
        return self.canonical_digest

    def to_dict(self) -> dict[str, Any]:
        return {
            "program_id": self.program_id,
            "learner_id": self.learner_id,
            "preprocessing_program_digest": self.preprocessing_program_digest,
            "hyperparameters": dict(self.hyperparameters),
            "seed": self.seed,
            "task_type": self.task_type.value,
            "metric_contract": self.metric_contract,
            "resource_contract_version": self.resource_contract_version,
            "schema_version": self.schema_version,
            "canonical_digest": self.canonical_digest,
        }
