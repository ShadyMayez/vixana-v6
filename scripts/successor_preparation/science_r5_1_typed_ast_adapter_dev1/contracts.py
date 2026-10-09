"""Contracts, data classes, and rejection codes for Science R5.1 Typed Preprocessing AST Adapter.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_TYPED_AST_ADAPTER_DEV1
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence


ADAPTER_VERSION = "1.0.0"
ADAPTER_SCHEMA_VERSION = "vixana.v6.science.r5_1_typed_adapter/1.0"

SUPPORTED_RECIPE_IDS: tuple[str, ...] = (
    "DEFAULT_SIMPLE_COMPAT_R5_1",
    "ROBUST_CATEGORICAL_COMPAT_R5_1",
)

LEGACY_RECIPE_IDS: tuple[str, ...] = (
    "DEFAULT_SIMPLE",
    "ROBUST_CATEGORICAL",
    "NO_ACTION",
)

EXPECTED_PORTFOLIO_SHA256 = "8883d9113ef52ef86188f5be3e321ac04d22b2cbe1c7982a68000fc0c57848eb"
EXPECTED_RECIPE_REGISTRY_SCHEMA = "vixana.v6.modeling.r5_1_recipe_registry/5.1"
EXPECTED_PLAN_SCHEMA = "JOINT_PREPROCESSING_MODEL_PLAN_R5_1"

SUPPORTED_TASK_TYPES: tuple[str, ...] = ("BINARY", "MULTICLASS", "REGRESSION")

SUPPORTED_PLANNER_POLICIES: tuple[str, ...] = (
    "POLICY_SIMPLE_BASELINE",
    "POLICY_FROZEN_PORTFOLIO",
    "POLICY_COMPATIBILITY_ONLY",
    "POLICY_COST_DIVERSITY_AWARE",
)

FORBIDDEN_ADVISORY_KEYS: frozenset[str] = frozenset({
    "llm_advisory",
    "advisory",
    "llm_recommendation",
    "candidate_scores",
    "llm_ordering",
    "llm_rank",
    "advisory_boost",
    "advisory_bonus",
    "external_rank_bonus",
    "llm_influence",
    "llm_priority",
    "agent_advice",
    "model_recommendation",
})


class AdapterRejectionCode(str, Enum):
    """Fail-closed rejection codes for Modeling -> Science adapter translation."""
    LEGACY_RECIPE_REJECTED = "LEGACY_RECIPE_REJECTED"
    UNKNOWN_RECIPE_ID = "UNKNOWN_RECIPE_ID"
    TAMPERED_PORTFOLIO_DIGEST = "TAMPERED_PORTFOLIO_DIGEST"
    TAMPERED_PROFILE_DIGEST = "TAMPERED_PROFILE_DIGEST"
    UNKNOWN_OPERATOR_ID = "UNKNOWN_OPERATOR_ID"
    UNSUPPORTED_OPERATOR_PARAMETERS = "UNSUPPORTED_OPERATOR_PARAMETERS"
    INCOMPATIBLE_TASK_TYPE = "INCOMPATIBLE_TASK_TYPE"
    MISSING_OR_INVALID_COLUMN_TARGETS = "MISSING_OR_INVALID_COLUMN_TARGETS"
    COLUMN_ORDER_INCONSISTENCY = "COLUMN_ORDER_INCONSISTENCY"
    SENTINEL_COLLISION_DETECTED = "SENTINEL_COLLISION_DETECTED"
    MISSINGNESS_CONFLATION_DETECTED = "MISSINGNESS_CONFLATION_DETECTED"
    UNAUTHORIZED_PROFILE_CUSTODY = "UNAUTHORIZED_PROFILE_CUSTODY"
    FABRICATED_EXECUTION_RECEIPT = "FABRICATED_EXECUTION_RECEIPT"
    UNSUPPORTED_PLANNER_POLICY = "UNSUPPORTED_PLANNER_POLICY"
    INVALID_BUDGET_SPECIFICATION = "INVALID_BUDGET_SPECIFICATION"
    FORBIDDEN_EXECUTABLE_PAYLOAD = "FORBIDDEN_EXECUTABLE_PAYLOAD"
    COMPILATION_VALIDATION_FAILED = "COMPILATION_VALIDATION_FAILED"
    FIT_TRANSFORM_ATTEMPT_FORBIDDEN = "FIT_TRANSFORM_ATTEMPT_FORBIDDEN"
    UNAUTHORIZED_PRODUCTION_ADMISSION = "UNAUTHORIZED_PRODUCTION_ADMISSION"
    REPRESENTATION_CONSTRAINTS_VIOLATED = "REPRESENTATION_CONSTRAINTS_VIOLATED"


class AdapterTranslationError(Exception):
    """Raised when adapter translation fails-closed on invariant violations."""

    def __init__(self, code: AdapterRejectionCode, message: str, details: Any | None = None) -> None:
        super().__init__(f"[{code.value}] {message}")
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class AdapterTranslationResult:
    """Deterministic result container returned by ScienceR5_1TypedAstAdapter."""
    is_valid: bool
    recipe_id: str
    program: Any | None = None
    compiler_result: Any | None = None
    rejection_code: AdapterRejectionCode | None = None
    error_message: str | None = None
    translation_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "is_valid": self.is_valid,
            "recipe_id": self.recipe_id,
            "rejection_code": self.rejection_code.value if self.rejection_code else None,
            "error_message": self.error_message,
            "translation_metadata": dict(self.translation_metadata),
        }
        if self.program is not None and hasattr(self.program, "to_dict"):
            d["program"] = self.program.to_dict()
        if self.compiler_result is not None and hasattr(self.compiler_result, "to_dict"):
            d["compiler_result"] = self.compiler_result.to_dict()
        return d
