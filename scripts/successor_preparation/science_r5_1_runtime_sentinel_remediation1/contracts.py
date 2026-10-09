"""Contracts, data classes, and rejection codes for Science R5.1 Runtime Sentinel Guard.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_RUNTIME_SENTINEL_REMEDIATION1
Remediates categorical sentinel conflation, empty string erasure, and literal NaN collision
defects discovered in PreprocessingExecutor, establishing a fail-closed guard for the
synthetic safe subset while isolating authentic runtime execution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping


# Resource bounds for guarded synthetic execution
MAX_PERMITTED_ROWS: int = 128
MAX_PERMITTED_COLS: int = 8

# Reserved tokens that cause categorical semantic conflation in PreprocessingExecutor
RESERVED_SENTINEL_TOKENS: frozenset[str] = frozenset({"__MISSING__", "", "nan", "NaN", "NAN"})


class GuardRejectionCode(str, Enum):
    """Fail-closed rejection codes for RuntimeSentinelGuard."""
    UNSAFE_LITERAL_SENTINEL_DETECTED = "UNSAFE_LITERAL_SENTINEL_DETECTED"
    UNSAFE_EMPTY_STRING_DETECTED = "UNSAFE_EMPTY_STRING_DETECTED"
    UNSAFE_NAN_STRING_DETECTED = "UNSAFE_NAN_STRING_DETECTED"
    UNSUPPORTED_CATEGORICAL_TYPE = "UNSUPPORTED_CATEGORICAL_TYPE"
    DATA_PROFILE_SCHEMA_MISMATCH = "DATA_PROFILE_SCHEMA_MISMATCH"
    SPLIT_ISOLATION_VIOLATION = "SPLIT_ISOLATION_VIOLATION"
    RESOURCE_LIMIT_EXCEEDED = "RESOURCE_LIMIT_EXCEEDED"
    GUARD_BYPASS_ATTEMPT_DETECTED = "GUARD_BYPASS_ATTEMPT_DETECTED"
    PROFILE_DIGEST_MISMATCH = "PROFILE_DIGEST_MISMATCH"


class GuardStatus(str, Enum):
    """Lifecycle status emitted by RuntimeSentinelGuard."""
    PERMITTED_SAFE_SUBSET = "PERMITTED_SAFE_SUBSET"
    REJECTED_UNSAFE_SENTINEL = "REJECTED_UNSAFE_SENTINEL"
    REJECTED_EMPTY_STRING = "REJECTED_EMPTY_STRING"
    REJECTED_NAN_STRING = "REJECTED_NAN_STRING"
    REJECTED_SCHEMA_MISMATCH = "REJECTED_SCHEMA_MISMATCH"
    REJECTED_RESOURCE_LIMIT = "REJECTED_RESOURCE_LIMIT"
    REJECTED_GUARD_BYPASS = "REJECTED_GUARD_BYPASS"
    REJECTED_PROFILE_MISMATCH = "REJECTED_PROFILE_MISMATCH"


class RuntimeSentinelGuardError(Exception):
    """Raised when RuntimeSentinelGuard detects an unsafe categorical condition."""

    def __init__(
        self,
        message: str,
        rejection_code: GuardRejectionCode,
        details: Mapping[str, Any] | None = None,
    ):
        super().__init__(f"[{rejection_code.value}] {message}")
        self.message = message
        self.rejection_code = rejection_code
        self.details = dict(details or {})


@dataclass(frozen=True)
class GuardValidationResult:
    """Outcome of pre-fit tabular validation by RuntimeSentinelGuard."""
    is_valid: bool
    status: GuardStatus
    rejection_code: GuardRejectionCode | None = None
    error_message: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GuardedExecutionResult:
    """Outcome of guarded preprocessing execution."""
    is_valid: bool
    status: GuardStatus
    rejection_code: GuardRejectionCode | None = None
    error_message: str | None = None
    train_transformed: Any | None = None
    val_transformed: Any | None = None
    fitted_executor: Any | None = None
    details: Mapping[str, Any] = field(default_factory=dict)
