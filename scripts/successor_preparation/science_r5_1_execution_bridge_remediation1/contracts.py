"""Contracts, types, and status codes for the Science R5.1 Guarded Execution Bridge.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_EXECUTION_BRIDGE_REMEDIATION1
Authoritative, fail-closed contracts for:
- Pinned runtime source identity and manifest checksums
- Loaded runtime module verification (module.__file__ resolved paths beneath pinned repo and file hashes)
- Frozen candidate & recipe bindings with comprehensive field verification
- Honest host control preflight inspection (no fake sandbox certification)
- Non-executing, record-only learner boundary with exact object identity tracking
- Rejection of any user-provided callable or method dispatch
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

from scripts.successor_preparation.unified_repo_binding_v1 import (
    EXPECTED_UNIFIED_GIT_HEAD,
    UNIFIED_REPO_ROOT,
)

# Authoritative Pinned Checksums and Identities
FROZEN_CANDIDATE_ID = "p1_f1ec28120beea78d68"
FROZEN_RECIPE_ID = "DEFAULT_SIMPLE_COMPAT_R5_1"
EXPECTED_PORTFOLIO_CONTRACT_SHA256 = "8883d9113ef52ef86188f5be3e321ac04d22b2cbe1c7982a68000fc0c57848eb"
EXPECTED_CANDIDATE_MANIFEST_SHA256 = "c4a014e57591f08e1b11b0ff33bc971bb2b7057b7320b3385ef9ddc9e382449f"
EXPECTED_RECIPE_REGISTRY_SHA256 = "c72de4ae833b7433630e413e2ba0485065b77102028dc30c4510a798978e7a0f"

# Pinned Modeling Runtime Checkout Integrity
EXPECTED_MODELING_GIT_HEAD = EXPECTED_UNIFIED_GIT_HEAD

# Expected on-disk and loaded-module SHA256 hashes
EXPECTED_MODULE_SHA256 = {
    "backend.automl.v6.contracts": "e71e3c550e4fc7632c5207bb00bb401acbb0fe9a277cde97050305e3c0884920",
    "backend.automl.v6.dataset_processing_profile": "675465465cdca6c7ee5f5a2e56e80fd9fb913594e6c2989fea2cdf5ffb2e1b36",
    "backend.automl.v6.preprocessing_compiler": "823099acdcf4b2025f37e5a75e4534469d81ef10e30c046c721f818a7db30708",
    "backend.automl.v6.preprocessing_executor": "17bfc08cf5cf800e2f49f3801e2559bfc31eb6a31cc713847e0aadbe04383b9c",
    "backend.automl.v6.preprocessing_programs": "2b7490db6913c912d4782ecefb6fb4d06d226e5f7061edf635554205f8c0d6af",
    "backend.automl.v6.modeling_programs": "cff57506ad55052ffeb7d01fbeac6f819a33f32d81487fba8c13293e848b566b",
    "backend.automl.v6.modeling_compiler": "ef01005408066b3898e6059b7fe541b5023c61e882628e0351ef300543da1607",
    "backend.automl.v6.modeling_registry": "6a7f046475f263cb513d0fa5e8e6e6e6c089bc674ad00ebda2157b4057eb68aa",
    "backend.automl.v6.modeling_executor": "bd89058a42b7f1957fa89e374a260de84dd5118ba10603950c882ed2b26a2770",
    "backend.automl.v6.modeling_worker_child": "c273ad5feb87ad6301e092df68f45543b704e7b4d0eecb663a025d3146017ff6",
}


class BridgeStatus(str, Enum):
    PROBE_SUCCESS = "PROBE_SUCCESS"
    REJECTED_UNAUTHORIZED_FIT = "REJECTED_UNAUTHORIZED_FIT"
    REJECTED_CALLABLE_FORBIDDEN = "REJECTED_CALLABLE_FORBIDDEN"
    REJECTED_MOCK_PARAMETER_NOT_NONE = "REJECTED_MOCK_PARAMETER_NOT_NONE"
    REJECTED_UNSAFE_SOURCE_IDENTITY = "REJECTED_UNSAFE_SOURCE_IDENTITY"
    REJECTED_LOADED_MODULE_MISMATCH = "REJECTED_LOADED_MODULE_MISMATCH"
    REJECTED_MANIFEST_HASH_MISMATCH = "REJECTED_MANIFEST_HASH_MISMATCH"
    REJECTED_UNAUTHORIZED_CANDIDATE = "REJECTED_UNAUTHORIZED_CANDIDATE"
    REJECTED_UNAUTHORIZED_RECIPE = "REJECTED_UNAUTHORIZED_RECIPE"
    REJECTED_PROVENANCE_MISMATCH = "REJECTED_PROVENANCE_MISMATCH"
    REJECTED_GUARD_FAILURE = "REJECTED_GUARD_FAILURE"
    REJECTED_COMPILER_FAILURE = "REJECTED_COMPILER_FAILURE"
    REJECTED_BUDGET_EXCEEDED = "REJECTED_BUDGET_EXCEEDED"


class ExecutionBridgeError(Exception):
    """Base exception for bridge rejections."""

    def __init__(self, message: str, status: BridgeStatus, details: Mapping[str, Any] | None = None):
        super().__init__(f"[{status.value}] {message}")
        self.message = message
        self.status = status
        self.details = dict(details or {})


@dataclass(frozen=True)
class HostSandboxControlsReport:
    """Honest host resource and isolation capability report.

    Distinguishes strictly demonstrable controls (e.g. bwrap network unshare)
    from unverified or un-enforceable limits on the current host.
    """
    bwrap_available: bool
    bwrap_unshare_net_demonstrable: bool
    cgroup_writable: bool
    hard_memory_ceiling_enforceable: bool  # False if /sys/fs/cgroup is not writable
    hard_disk_quota_enforceable: bool      # False if host filesystem has no active quota
    probe_count_limit_mode: str            # "INTERCEPTED_PROBE_ONLY"
    elapsed_time_limit_mode: str           # "PROCESS_WATCHDOG_ONLY"
    genuine_fit_admitted: bool = False     # Always False in this phase
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExecutionBridgeConfig:
    """Configuration and ceilings for the execution bridge."""
    max_probes: int = 2
    max_elapsed_seconds: float = 300.0
    max_additional_memory_bytes: int = 512 * 1024 * 1024  # 512 MiB
    max_disk_bytes: int = 250 * 1024 * 1024               # 250 MB
    modeling_repo_path: Path = UNIFIED_REPO_ROOT
    allow_genuine_fit: bool = False                       # Strictly False; genuine fit forbidden


@dataclass(frozen=True)
class NonExecutingLearnerBoundaryRecord:
    """Immutable, concrete record of bounded learner interaction.

    Constructed internally without invoking any callable or external method.
    Tracks exact object identity of the guarded train/val views.
    """
    probe_index: int
    program_id: str
    learner_id: str
    task_type: str
    hyperparameters: Mapping[str, Any]
    train_view_id: int
    train_row_count: int
    train_feature_count: int
    train_is_sparse: bool
    val_view_id: int | None
    val_row_count: int | None
    val_feature_count: int | None
    val_is_sparse: bool | None
    raw_tables_exposed: bool = False       # Strictly False
    genuine_fit_invoked: bool = False      # Strictly False


@dataclass(frozen=True)
class BridgeExecutionResult:
    """Comprehensive outcome of execution bridge probe."""
    is_valid: bool
    status: BridgeStatus
    candidate_id: str
    program: Any | None = None
    compilation_result: Any | None = None
    train_feature_view: Any | None = None
    val_feature_view: Any | None = None
    boundary_record: NonExecutingLearnerBoundaryRecord | None = None
    sandbox_preflight: HostSandboxControlsReport | None = None
    error_message: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)
