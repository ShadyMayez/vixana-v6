"""Contracts, data classes, and rejection codes for Science R5.1 Typed AST Adapter (Remediated).

STEP_ID: VIXANA_V6_SCIENCE_R5_1_TYPED_AST_ADAPTER_TRUST_ANCHOR_REMEDIATION1
Remediates DEF-TRUST-01: Candidate authorization and portfolio digest bypass.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence


ADAPTER_VERSION = "1.1.0-remediated"
ADAPTER_SCHEMA_VERSION = "vixana.v6.science.r5_1_typed_adapter/1.1"

# Authoritative Pinned Checksums of Frozen Modeling R5.1 Manifests
EXPECTED_PORTFOLIO_SHA256 = "8883d9113ef52ef86188f5be3e321ac04d22b2cbe1c7982a68000fc0c57848eb"
EXPECTED_CANDIDATE_MANIFEST_SHA256 = "c4a014e57591f08e1b11b0ff33bc971bb2b7057b7320b3385ef9ddc9e382449f"
EXPECTED_CANDIDATE_BINDING_SHA256 = EXPECTED_CANDIDATE_MANIFEST_SHA256
EXPECTED_RECIPE_REGISTRY_SHA256 = "c72de4ae833b7433630e413e2ba0485065b77102028dc30c4510a798978e7a0f"

SUPPORTED_RECIPE_IDS: tuple[str, ...] = (
    "DEFAULT_SIMPLE_COMPAT_R5_1",
    "ROBUST_CATEGORICAL_COMPAT_R5_1",
)

LEGACY_RECIPE_IDS: tuple[str, ...] = (
    "DEFAULT_SIMPLE",
    "ROBUST_CATEGORICAL",
    "NO_ACTION",
)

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
    # Remediated Trust Anchor Codes
    UNKNOWN_CANDIDATE_ID = "UNKNOWN_CANDIDATE_ID"
    MISSING_REQUIRED_CANDIDATE_BINDING = "MISSING_REQUIRED_CANDIDATE_BINDING"
    UNAUTHORIZED_CANDIDATE_TASK = "UNAUTHORIZED_CANDIDATE_TASK"
    UNAUTHORIZED_CANDIDATE_RECIPE = "UNAUTHORIZED_CANDIDATE_RECIPE"
    CONFLICTING_DIGEST_CLAIMS = "CONFLICTING_DIGEST_CLAIMS"
    UNTRUSTED_MANIFEST_SUBSTITUTION = "UNTRUSTED_MANIFEST_SUBSTITUTION"


class AdapterTranslationError(Exception):
    """Raised when adapter translation fails-closed on invariant violations."""

    def __init__(self, code: AdapterRejectionCode, message: str, details: Any | None = None) -> None:
        super().__init__(f"[{code.value}] {message}")
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class ApprovedCandidateRecord:
    """Immutable record of an approved candidate from the frozen R5.1 manifest."""
    model_candidate_id: str
    learner_family_id: str
    supported_tasks: tuple[str, ...]
    portfolio_contract_sha256: str
    estimator_class: str
    science_admission_status: str
    random_seed_policy: str
    default_runtime_median_seconds: float


@dataclass(frozen=True, slots=True)
class AdapterTranslationResult:
    """Deterministic result container returned by ScienceR5_1TypedAstAdapter."""
    is_valid: bool
    recipe_id: str
    program: Any | None = None
    compiler_result: Any | None = None
    rejection_code: AdapterRejectionCode | None = None
    error_message: str | None = None
    is_candidate_authorized: bool = False
    candidate_id: str | None = None
    portfolio_contract_sha256: str | None = None
    mode: str = "AUTHORIZED_CANDIDATE_PROPOSAL"
    translation_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "is_valid": self.is_valid,
            "recipe_id": self.recipe_id,
            "rejection_code": self.rejection_code.value if self.rejection_code else None,
            "error_message": self.error_message,
            "is_candidate_authorized": self.is_candidate_authorized,
            "candidate_id": self.candidate_id,
            "portfolio_contract_sha256": self.portfolio_contract_sha256,
            "mode": self.mode,
            "translation_metadata": dict(self.translation_metadata),
        }
        if self.program is not None and hasattr(self.program, "to_dict"):
            d["program"] = self.program.to_dict()
        if self.compiler_result is not None and hasattr(self.compiler_result, "to_dict"):
            d["compiler_result"] = self.compiler_result.to_dict()
        return d
