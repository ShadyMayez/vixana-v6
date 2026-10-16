"""Contracts and policy definitions for Science R5.1 Resource Sandbox Remediation 1.

STEP_ID: VIXANA_V6_CODEX_RESOURCE_SANDBOX_REMEDIATION1
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from scripts.successor_preparation.unified_repo_binding_v1 import UNIFIED_REPO_ROOT
from typing import Any, Dict, List, Optional


class ProbeMode(str, Enum):
    """Fixed sandbox modes; Ridge fitting additionally requires a single-use permit."""
    NOOP = "noop"
    RUNTIME_IMPORT = "runtime_import"
    CGROUP_READ = "cgroup_read"
    TMPFS_INSPECT = "tmpfs_inspect"
    ALLOCATE_BYTES = "allocate_bytes"
    WRITE_TMP_BYTES = "write_tmp_bytes"
    NETWORK_CONNECT = "network_connect"
    INSPECT_DEVICES = "inspect_devices"
    DESCENDANT_SPAWN = "descendant_spawn"
    DESCENDANT_ALLOCATE_BYTES = "descendant_allocate_bytes"
    NO_FIT_ATTESTATION = "no_fit_attestation"
    GUARDED_RIDGE_DRY_RUN = "guarded_ridge_dry_run"
    GUARDED_RIDGE_FIT = "guarded_ridge_fit"


class RemediationOutcome(str, Enum):
    SUCCESS = "SUCCESS"
    OOM_KILLED = "OOM_KILLED"
    TIMEOUT_KILLED = "TIMEOUT_KILLED"
    DISK_FULL = "DISK_FULL"
    NETWORK_BLOCKED = "NETWORK_BLOCKED"
    SECURITY_REJECTED = "SECURITY_REJECTED"
    UNVERIFIED = "UNVERIFIED"
    FAILED = "FAILED"


# Hard caps on probe requests to avoid unbounded resource consumption
MAX_SAFE_ALLOCATION_BYTES = 256 * 1024 * 1024  # Max 256 MiB bounded allocation
MAX_SAFE_DISK_WRITE_BYTES = 60 * 1024 * 1024   # Max 60 MiB disk write probe


@dataclass(frozen=True)
class SandboxPolicy:
    """Declarative, strictly validated sandbox specification."""
    # Memory limits (in bytes)
    initial_conservative_cap_bytes: int = 1536 * 1024 * 1024  # 1.5 GiB for bootstrap/import
    memory_delta_bytes: int = 512 * 1024 * 1024               # +512 MiB over baseline
    memory_swap_max_bytes: int = 0                            # Zero swap is mandatory

    # Task/PID limit (must be positive)
    tasks_max: int = 128

    # Tmpfs mount size limits (in bytes - must all be strictly positive)
    root_tmpfs_bytes: int = 1024 * 1024                     # Private root is writable; cap it too
    dev_tmpfs_bytes: int = 8192                               # 8 KiB tiny /dev
    run_tmpfs_bytes: int = 10 * 1024 * 1024                   # 10 MiB /run
    tmp_tmpfs_bytes: int = 50 * 1024 * 1024                   # 50 MiB /tmp
    max_aggregate_tmpfs_bytes: int = 250_000_000              # Must be <= 250,000,000 bytes

    # Timeouts (in seconds - must be strictly positive)
    timeout_seconds: float = 300.0                            # Supervisor hard timeout <= 300s
    bootstrap_timeout_seconds: float = 60.0

    # Paths (canonical, pinned checkouts)
    python_bin: Path = Path("/srv/vixana/backend/.venv312/bin/python3")
    science_path: Path = UNIFIED_REPO_ROOT
    modeling_path: Path = UNIFIED_REPO_ROOT

    # Output capture bounds (must be positive)
    max_output_capture_bytes: int = 100 * 1024                # 100 KiB max capture

    def validate(self) -> None:
        """Strict validation of policy invariants. Rejects any unsafe values."""
        if self.initial_conservative_cap_bytes <= 0:
            raise ValueError(f"initial_conservative_cap_bytes must be positive, got {self.initial_conservative_cap_bytes}")
        if self.initial_conservative_cap_bytes > 1536 * 1024 * 1024:
            raise ValueError("initial_conservative_cap_bytes exceeds the approved bootstrap ceiling")
        if self.memory_swap_max_bytes != 0:
            raise ValueError(f"memory_swap_max_bytes must be 0, got {self.memory_swap_max_bytes}")
        if self.memory_delta_bytes != 512 * 1024 * 1024:
            raise ValueError(f"memory_delta_bytes must be exactly 512MiB, got {self.memory_delta_bytes}")
        if self.tasks_max <= 0:
            raise ValueError(f"tasks_max must be positive, got {self.tasks_max}")
        if self.tasks_max > 128:
            raise ValueError("tasks_max exceeds the approved process ceiling")
        if self.timeout_seconds <= 0 or self.timeout_seconds > 300.0:
            raise ValueError(f"timeout_seconds must be in (0, 300], got {self.timeout_seconds}")
        if self.bootstrap_timeout_seconds <= 0 or self.bootstrap_timeout_seconds > self.timeout_seconds:
            raise ValueError(f"bootstrap_timeout_seconds must be in (0, timeout_seconds], got {self.bootstrap_timeout_seconds}")
        if self.max_output_capture_bytes <= 0:
            raise ValueError(f"max_output_capture_bytes must be positive, got {self.max_output_capture_bytes}")
        if self.max_output_capture_bytes > 100 * 1024:
            raise ValueError("max_output_capture_bytes exceeds the approved capture ceiling")

        # Tmpfs mount validations
        if self.root_tmpfs_bytes <= 0 or self.root_tmpfs_bytes > 4 * 1024 * 1024:
            raise ValueError("root_tmpfs_bytes must be in (0, 4MiB]")
        if self.dev_tmpfs_bytes <= 0 or self.dev_tmpfs_bytes > 65536:
            raise ValueError(f"dev_tmpfs_bytes must be positive and minimal (<=64KB), got {self.dev_tmpfs_bytes}")
        if self.run_tmpfs_bytes <= 0:
            raise ValueError(f"run_tmpfs_bytes must be positive, got {self.run_tmpfs_bytes}")
        if self.tmp_tmpfs_bytes <= 0:
            raise ValueError(f"tmp_tmpfs_bytes must be positive, got {self.tmp_tmpfs_bytes}")

        sum_tmpfs = self.root_tmpfs_bytes + self.dev_tmpfs_bytes + self.run_tmpfs_bytes + self.tmp_tmpfs_bytes
        if sum_tmpfs > self.max_aggregate_tmpfs_bytes:
            raise ValueError(
                f"Sum of tmpfs mounts ({sum_tmpfs} bytes) exceeds maximum "
                f"allowable limit ({self.max_aggregate_tmpfs_bytes} bytes)"
            )
        if self.max_aggregate_tmpfs_bytes > 250_000_000:
            raise ValueError(
                f"max_aggregate_tmpfs_bytes cannot exceed 250,000,000 bytes, got {self.max_aggregate_tmpfs_bytes}"
            )

        # Path checks
        if not self.python_bin.exists():
            raise FileNotFoundError(f"Python interpreter not found at {self.python_bin}")
        if not self.science_path.exists():
            raise FileNotFoundError(f"Science path not found at {self.science_path}")
        if not self.modeling_path.exists():
            raise FileNotFoundError(f"Modeling path not found at {self.modeling_path}")
        if self.python_bin != Path("/srv/vixana/backend/.venv312/bin/python3"):
            raise ValueError("python_bin must be the pinned probe interpreter")
        if self.science_path.resolve() != UNIFIED_REPO_ROOT:
            raise ValueError("science_path must be the reviewed unified checkout")
        if self.modeling_path.resolve() != UNIFIED_REPO_ROOT:
            raise ValueError("modeling_path must be the reviewed unified checkout")


@dataclass(frozen=True)
class ProbeRequest:
    """Request payload sent to harmless probe worker."""
    mode: ProbeMode
    params: Dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not isinstance(self.mode, ProbeMode):
            raise TypeError(f"Invalid probe mode type: {type(self.mode)}")
        if not isinstance(self.params, dict):
            raise TypeError("probe params must be a dict")
        import json
        try:
            encoded = json.dumps(self.params, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("probe params must be finite JSON primitives") from exc
        request_ceiling = 65536 if self.mode in (
            ProbeMode.GUARDED_RIDGE_DRY_RUN, ProbeMode.GUARDED_RIDGE_FIT,
        ) else 4096
        if len(encoded.encode("utf-8")) > request_ceiling:
            raise ValueError("probe params exceed the bounded request size")
        allowed = {
            ProbeMode.ALLOCATE_BYTES: {"bytes"},
            ProbeMode.WRITE_TMP_BYTES: {"target_path", "bytes"},
            ProbeMode.NETWORK_CONNECT: {"host", "port"},
            ProbeMode.DESCENDANT_SPAWN: {"sleep_seconds"},
            ProbeMode.DESCENDANT_ALLOCATE_BYTES: {"bytes", "generation"},
            ProbeMode.NO_FIT_ATTESTATION: {"attestation"},
            ProbeMode.GUARDED_RIDGE_DRY_RUN: {"request"},
            ProbeMode.GUARDED_RIDGE_FIT: {"request"},
        }.get(self.mode, set())
        if set(self.params) - allowed:
            raise ValueError("unexpected parameters for fixed probe mode")
        
        # Verify params are strictly safe/constrained and clamp to bounded values
        if self.mode == ProbeMode.ALLOCATE_BYTES:
            n_bytes = self.params.get("bytes", 0)
            if type(n_bytes) is not int or n_bytes <= 0:
                raise ValueError("ALLOCATE_BYTES requires positive int 'bytes'")
            if n_bytes > MAX_SAFE_ALLOCATION_BYTES:
                raise ValueError(f"ALLOCATE_BYTES clamped to max {MAX_SAFE_ALLOCATION_BYTES} bytes, got {n_bytes}")
        elif self.mode == ProbeMode.WRITE_TMP_BYTES:
            target = self.params.get("target_path", "/tmp/test.dat")
            if not isinstance(target, str):
                raise ValueError("WRITE_TMP_BYTES target_path must be string")
            # Forbid path traversal, symlink tricks, or arbitrary locations
            target_p = Path(target)
            if any(part == ".." for part in target_p.parts):
                raise ValueError(f"Path traversal forbidden: {target}")
            if not (target.startswith("/tmp/") or target.startswith("/run/") or target.startswith("/dev/shm/")):
                raise ValueError(f"WRITE_TMP_BYTES target_path must be within /tmp, /run, or /dev/shm, got {target}")
            if target_p.name in ("", ".", ".."):
                raise ValueError("WRITE_TMP_BYTES requires a regular file name")
            n_bytes = self.params.get("bytes", 0)
            if type(n_bytes) is not int or n_bytes <= 0:
                raise ValueError("WRITE_TMP_BYTES requires positive int 'bytes'")
            if n_bytes > MAX_SAFE_DISK_WRITE_BYTES:
                raise ValueError(f"WRITE_TMP_BYTES clamped to max {MAX_SAFE_DISK_WRITE_BYTES} bytes, got {n_bytes}")
        elif self.mode == ProbeMode.NETWORK_CONNECT:
            host = self.params.get("host", "127.0.0.1")
            if host not in ("127.0.0.1", "::1", "localhost"):
                raise ValueError(f"External network endpoints strictly forbidden: {host}")
            port = self.params.get("port", 80)
            if type(port) is not int or port <= 0 or port > 65535:
                raise ValueError("NETWORK_CONNECT invalid port")
        elif self.mode == ProbeMode.DESCENDANT_SPAWN:
            sleep_sec = self.params.get("sleep_seconds", 5.0)
            if isinstance(sleep_sec, bool) or not isinstance(sleep_sec, (int, float)) or sleep_sec <= 0 or sleep_sec > 5.0:
                raise ValueError("DESCENDANT_SPAWN sleep_seconds must be in (0, 5]")
        elif self.mode == ProbeMode.DESCENDANT_ALLOCATE_BYTES:
            n_bytes = self.params.get("bytes", 0)
            if type(n_bytes) is not int or not 0 < n_bytes <= 80 * 1024 * 1024:
                raise ValueError("DESCENDANT_ALLOCATE_BYTES requires bytes in (0, 80MiB]")
            if self.params.get("generation") not in ("child", "grandchild"):
                raise ValueError("DESCENDANT_ALLOCATE_BYTES requires child or grandchild generation")
        elif self.mode == ProbeMode.NO_FIT_ATTESTATION:
            from scripts.successor_preparation.science_r5_1_worker_attestation1 import validate_attestation_envelope
            if set(self.params) != {"attestation"}:
                raise ValueError("NO_FIT_ATTESTATION requires one closed attestation envelope")
            validate_attestation_envelope(self.params["attestation"])
        elif self.mode in (ProbeMode.GUARDED_RIDGE_DRY_RUN, ProbeMode.GUARDED_RIDGE_FIT):
            from scripts.successor_preparation.science_r5_1_guarded_ridge_smoke_handoff1 import validate_guarded_ridge_request
            if set(self.params) != {"request"}:
                raise ValueError("guarded Ridge mode requires one closed request")
            validate_guarded_ridge_request(self.params["request"])


@dataclass(frozen=True)
class ScopeEvidence:
    """Deterministic evidence collected regarding cgroup v2 scope."""
    unit_name: str
    scope_path: Optional[str]
    initial_memory_max: Optional[int]
    baseline_memory_current: Optional[int]
    enforced_memory_max: Optional[int]
    enforced_memory_swap_max: Optional[int]
    memory_events_oom: Optional[int]
    memory_events_oom_kill: Optional[int]
    cgroup_result: Optional[str]
    oom_evidence_proven: bool
    tasks_max: Optional[int]
    descendant_pids_absent: Optional[bool]
    cgroup_inode: Optional[int] = None
    memory_events_initial: Optional[Dict[str, int]] = None
    memory_events_final: Optional[Dict[str, int]] = None
    scope_alive_at_worker_exit: Optional[bool] = None


@dataclass(frozen=True)
class SandboxEvidence:
    """Deterministic empirical evidence collected regarding mounts, namespaces, and security."""
    unshare_net_proven: bool
    unshare_pid_proven: bool
    worker_net_ns: str
    supervisor_net_ns: str
    worker_pid_ns: str
    supervisor_pid_ns: str
    tmpfs_mount_sizes: Dict[str, int]
    gpu_devices_absent: bool
    dbus_absent: bool
    modeling_backend_imported: bool
    imported_module_records: Dict[str, Dict[str, str]]


@dataclass(frozen=True)
class ExecutionResult:
    """Typed, fail-closed result from launcher/supervisor."""
    outcome: RemediationOutcome
    exit_code: Optional[int]
    scope_evidence: Optional[ScopeEvidence]
    sandbox_evidence: Optional[SandboxEvidence]
    probe_output: Dict[str, Any]
    stdout_captured: str
    stderr_captured: str
    cleaned_up_cleanly: bool
    error_message: Optional[str] = None
