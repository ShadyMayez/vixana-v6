"""
Vixana V6 — Fedora Worker Process Isolation Supervisor (vixana-sandbox)
STEP_ID: VIXANA_V6_STAGE1_SUPERVISOR_RESOURCE_AND_EVIDENCE_BOUNDARY_CLOSURE1

Implements memory-safe, fail-closed process isolation using:
- Fedora cgroups v2 transient scopes (systemd-run) with kernel preflight verification
- Trusted, immutable policy ceilings on worker memory (64 MiB), tasks (32), and CPU (100%)
- Immutable host memory safety floor (512 MiB minimum) and PSI headroom checks
- Narrow identifier validation preventing directory traversal and separator injection
- Runtime directory containment strictly beneath the approved Stage 1 workspace
- Kernel file-locked machine-wide aggregate concurrency management (4 workers max)
- Clean separation of process-level success, receipt collection, and Science-authenticated evidence
- Mandatory run identity and Ed25519 cryptographic receipt authentication (vixana-worker-receipt/v2)
- Atomic mode 0400 receipt locking with symlink rejection
"""

import os
import sys
import re
import time
import uuid
import json
import stat
import math
import shutil
import signal
import fcntl
import tempfile
import threading
import subprocess
import socket
import struct
from typing import Optional, Dict, Any, List, Tuple, Set
from pathlib import Path

import rfc8785
from cryptography.hazmat.primitives.asymmetric import ed25519

from backend.automl.v6.stage1_operational.hostd import VixanaHostClient

MAX_IPC_MSG_SIZE = 4 * 1024 * 1024  # 4 MiB frame ceiling


# Trusted, immutable Stage 1 policy ceilings
HARD_MAX_WORKER_MEMORY_MB = 64                  # 64 MiB hard ceiling (Stage 1 synthetic default is 32)
HARD_MAX_WORKER_TASKS = 16                      # 16 tasks hard ceiling
HARD_MAX_CPU_QUOTA_PERCENT = 100                # 100% CPU quota hard ceiling
HARD_MIN_HOST_AVAILABLE_MB = 1024                # 1024 MiB minimum host safety floor
HARD_MAX_HOST_AVAILABLE_MB = 16 * 1024          # 16 GiB host ceiling
HARD_MAX_TIMEOUT_SECONDS = 5.0                # 5.0s hard ceiling for timeout
HARD_MAX_STDOUT_BYTES = 2 * 1024 * 1024         # 2 MiB hard maximum stdout ceiling
HARD_MAX_STDERR_BYTES = 1 * 1024 * 1024         # 1 MiB hard maximum stderr ceiling
HARD_MAX_RECEIPT_BYTES = 1 * 1024 * 1024        # 1 MiB hard maximum receipt ceiling
HARD_MAX_MODEL_BYTES = 10 * 1024 * 1024         # 10 MiB hard maximum model parameters ceiling
HARD_MAX_CONCURRENT_WORKERS = 1                 # 1 worker hard ceiling in the cooperative single-UID scope

# Approved default budgets (conservative for workstation)
DEFAULT_MAX_STDOUT_BYTES = 1024 * 1024           # 1 MiB default stdout
DEFAULT_MAX_STDERR_BYTES = 512 * 1024            # 512 KiB default stderr
DEFAULT_MAX_RECEIPT_BYTES = 512 * 1024           # 512 KiB default receipt
DEFAULT_MAX_MODEL_BYTES = 5 * 1024 * 1024        # 5 MiB default model parameters
DEFAULT_MAX_CONCURRENT_WORKERS = 1               # 1 worker default concurrency


IDENTIFIER_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def validate_identifier(ident: Any, param_name: str) -> str:
    """
    Validates that an identifier (candidate_id, run_id, group_id) is safe:
    - Must be a non-empty string.
    - Length bounded (1 to 64 chars).
    - Contains strictly alphanumeric chars, hyphens, and underscores.
    - Excludes path separators ('/', '\\'), traversal ('..'), null bytes, and control characters.
    """
    if isinstance(ident, bool) or not isinstance(ident, str):
        raise SandboxError(
            "INVALID_IDENTIFIER",
            f"Parameter '{param_name}' must be a string, got {type(ident).__name__}"
        )
    ident_str = ident.strip()
    if not ident_str:
        raise SandboxError(
            "INVALID_IDENTIFIER",
            f"Parameter '{param_name}' cannot be empty"
        )
    if len(ident_str) > 64:
        raise SandboxError(
            "INVALID_IDENTIFIER",
            f"Parameter '{param_name}' length ({len(ident_str)}) exceeds maximum allowed (64 characters)"
        )
    if ".." in ident_str or "/" in ident_str or "\\" in ident_str or "\0" in ident_str:
        raise SandboxError(
            "INVALID_IDENTIFIER",
            f"Parameter '{param_name}' contains prohibited path traversal sequences"
        )
    if not IDENTIFIER_PATTERN.fullmatch(ident_str):
        raise SandboxError(
            "INVALID_IDENTIFIER",
            f"Parameter '{param_name}' contains invalid characters: '{ident}'"
        )
    return ident_str


def validate_resource_budget(
    val: Any,
    hard_max: int,
    param_name: str,
    allow_zero: bool = False
) -> int:
    """
    Validates a resource budget parameter against immutable ceilings.
    Rejects non-integers, booleans, negative values, zero (unless allowed),
    unlimited (float('inf')), and any value exceeding the hard ceiling.
    """
    if isinstance(val, bool):
        raise SandboxError(
            "INVALID_RESOURCE_BUDGET",
            f"Parameter '{param_name}' must be an integer, got bool ({val})"
        )
    if not isinstance(val, int):
        raise SandboxError(
            "INVALID_RESOURCE_BUDGET",
            f"Parameter '{param_name}' must be an integer, got {type(val).__name__} ({val})"
        )
    min_val = 0 if allow_zero else 1
    if val < min_val:
        raise SandboxError(
            "INVALID_RESOURCE_BUDGET",
            f"Parameter '{param_name}' must be >= {min_val}, got {val}"
        )
    if val > hard_max:
        raise SandboxError(
            "RESOURCE_BUDGET_CEILING_EXCEEDED",
            f"Parameter '{param_name}' ({val}) exceeds immutable maximum ceiling ({hard_max})"
        )
    return val


def check_host_memory_safety(
    min_available_mb: int = 1024,
    max_psi_some_avg10: float = 25.0,
    meminfo_path: Optional[str] = None,
    psi_path: Optional[str] = None
) -> Tuple[bool, str]:
    """
    Check if the host has adequate memory headroom before running a sandboxed worker.
    Fails closed if available RAM is low, kernel memory pressure is high, or
    mandatory memory evidence (/proc/meminfo, /proc/pressure/memory) cannot be obtained.
    """
    if min_available_mb < HARD_MIN_HOST_AVAILABLE_MB:
        return False, f"min_available_mb ({min_available_mb}) is below policy floor ({HARD_MIN_HOST_AVAILABLE_MB} MB)"

    m_path = meminfo_path or "/proc/meminfo"
    if not os.path.exists(m_path):
        return False, f"Host memory evidence unavailable: {m_path} not found"
    try:
        with open(m_path, "r", encoding="utf-8") as f:
            content = f.read()
        found_mem = False
        avail_kb = None
        for line in content.splitlines():
            if line.startswith("MemAvailable:"):
                parts = line.split()
                if len(parts) < 2:
                    return False, f"Malformed MemAvailable line in {m_path}"
                avail_kb = int(parts[1])
                found_mem = True
                break
        if not found_mem or avail_kb is None:
            return False, f"Mandatory field 'MemAvailable:' missing from {m_path}"
        if avail_kb < 0:
            return False, f"Negative MemAvailable ({avail_kb} kB) in {m_path}"
        if avail_kb < min_available_mb * 1024:
            return False, f"MemAvailable {avail_kb // 1024} MB is below safety floor {min_available_mb} MB"
    except ValueError as e:
        return False, f"Malformed numeric value in {m_path}: {e}"
    except Exception as e:
        return False, f"Failed to inspect {m_path}: {e}"

    p_path = psi_path or "/proc/pressure/memory"
    if not os.path.exists(p_path):
        return False, f"Host memory PSI evidence unavailable: {p_path} not found"
    try:
        with open(p_path, "r", encoding="utf-8") as f:
            psi_content = f.read()
        found_psi = False
        avg10 = None
        for line in psi_content.splitlines():
            if line.startswith("some"):
                for item in line.split():
                    if item.startswith("avg10="):
                        avg10_str = item.split("=")[1]
                        avg10 = float(avg10_str)
                        found_psi = True
                        break
                if found_psi:
                    break
        if not found_psi or avg10 is None:
            return False, f"Mandatory PSI metric 'some avg10=' missing from {p_path}"
        if avg10 < 0.0 or not (avg10 == avg10):
            return False, f"Invalid or non-finite PSI avg10 value ({avg10}) in {p_path}"
        if avg10 > max_psi_some_avg10:
            return False, f"Memory pressure some avg10 {avg10} exceeds threshold {max_psi_some_avg10}"
    except ValueError as e:
        return False, f"Malformed numeric value in PSI {p_path}: {e}"
    except Exception as e:
        return False, f"Failed to inspect PSI {p_path}: {e}"

    return True, "SAFE"


class SandboxError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


class SandboxExecutionResult:
    def __init__(
        self,
        candidate_id: str,
        status: str,
        exit_code: Optional[int],
        duration_seconds: float,
        stdout: str,
        stderr: str,
        receipt: Optional[Dict[str, Any]] = None,
        model_artifact: Optional[Dict[str, Any]] = None,
        locked_receipt_path: Optional[str] = None,
        process_success: bool = False,
        receipt_collected: bool = False,
        evidence_status: str = "NO_EVIDENCE",
    ):
        self.candidate_id = candidate_id
        self.status = status
        self.exit_code = exit_code
        self.duration_seconds = duration_seconds
        self.stdout = stdout
        self.stderr = stderr
        self.receipt = receipt
        self.model_artifact = model_artifact
        self.locked_receipt_path = locked_receipt_path
        self.process_success = process_success
        self.receipt_collected = receipt_collected
        self.evidence_status = evidence_status
        self.is_evidence_authenticated = (evidence_status == "SCIENCE_AUTHENTICATED")
        self.is_worker_signature_valid = evidence_status in (
            "SCIENCE_AUTHENTICATED",
            "AUTHENTICATED_FAILURE",
            "WORKER_SIGNATURE_VALID_SYNTHETIC",
            "WORKER_FAILURE_VALID_SYNTHETIC"
        )

    def __repr__(self) -> str:
        return (
            f"<SandboxExecutionResult cid={self.candidate_id} status={self.status} "
            f"ev={self.evidence_status} rc={self.exit_code} time={self.duration_seconds:.2f}s>"
        )


def _recv_exact_ipc(sock: socket.socket, num_bytes: int) -> bytes:
    data = bytearray()
    while len(data) < num_bytes:
        chunk = sock.recv(num_bytes - len(data))
        if not chunk:
            break
        data.extend(chunk)
    return bytes(data)


def query_authoritative_host_daemon_ipc(
    socket_path: str,
    op: str,
    args: Optional[Dict[str, Any]] = None,
    timeout: float = 3.0
) -> Dict[str, Any]:
    """
    Supervisor-owned Unix domain socket IPC transport directly to vixana-hostd.
    Bypasses and rejects caller-supplied method overrides, in-memory mocks, and unserved sockets.
    Performs genuine OS-level IPC with strict file/socket inspection and fail-closed error handling.
    """
    if not socket_path or not isinstance(socket_path, str):
        raise SandboxError("HOST_DAEMON_UNAVAILABLE", "Invalid or missing host daemon socket path")

    clean_sock_path = os.path.abspath(socket_path)
    try:
        st = os.lstat(clean_sock_path)
    except (FileNotFoundError, OSError) as e:
        raise SandboxError("HOST_DAEMON_UNAVAILABLE", f"Host daemon socket '{clean_sock_path}' does not exist: {e}")

    if stat.S_ISLNK(st.st_mode):
        raise SandboxError("SUBSTITUTED_HOST_CLIENT_REJECTED", f"Host daemon socket '{clean_sock_path}' is a symlink")
    if not stat.S_ISSOCK(st.st_mode):
        raise SandboxError("HOST_DAEMON_UNAVAILABLE", f"Host daemon socket '{clean_sock_path}' is not a socket inode")
    if st.st_uid != os.getuid():
        raise SandboxError("SUBSTITUTED_HOST_CLIENT_REJECTED", f"Host daemon socket owned by UID {st.st_uid} != expected {os.getuid()}")

    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        try:
            s.connect(clean_sock_path)
        except (ConnectionRefusedError, socket.error, OSError) as e:
            raise SandboxError("HOST_DAEMON_UNAVAILABLE", f"Host daemon is unavailable on socket '{clean_sock_path}': {e}")

        req = {
            "request_id": str(uuid.uuid4()),
            "op": op,
            "capability_token": None,
            "args": args or {}
        }
        req_bytes = json.dumps(req).encode("utf-8")
        hdr = struct.pack(">I", len(req_bytes))
        s.sendall(hdr + req_bytes)

        raw_len = _recv_exact_ipc(s, 4)
        if not raw_len or len(raw_len) < 4:
            raise SandboxError("HOST_DAEMON_UNAVAILABLE", "Host daemon closed socket without response")
        resp_len = struct.unpack(">I", raw_len)[0]
        if resp_len > MAX_IPC_MSG_SIZE:
            raise SandboxError("HOST_DAEMON_UNAVAILABLE", f"Oversized IPC frame length {resp_len}")

        resp_bytes = _recv_exact_ipc(s, resp_len)
        if len(resp_bytes) < resp_len:
            raise SandboxError("HOST_DAEMON_UNAVAILABLE", f"Incomplete IPC response from daemon ({len(resp_bytes)}/{resp_len} bytes)")

        resp = json.loads(resp_bytes.decode("utf-8"))
        if not isinstance(resp, dict):
            raise SandboxError("HOST_DAEMON_UNAVAILABLE", "Malformed non-dictionary response from daemon")

        if resp.get("status") == "ERROR":
            err_code = resp.get("error_code", "HOST_DAEMON_ERROR")
            err_msg = resp.get("error_message", "Host daemon reported error")
            raise SandboxError(err_code, err_msg)

        return resp.get("result", {})
    except SandboxError:
        raise
    except (socket.timeout, TimeoutError):
        raise SandboxError("HOST_DAEMON_UNAVAILABLE", f"Host daemon timed out responding to '{op}'")
    except Exception as e:
        raise SandboxError("HOST_DAEMON_UNAVAILABLE", f"Host daemon IPC communication failure on '{op}': {e}")
    finally:
        try:
            s.close()
        except Exception:
            pass


def get_authoritative_concurrency_dir() -> str:
    """
    Returns the single canonical machine-wide concurrency lock directory.
    Callers cannot choose alternate lock directories.
    Verifies identity, ownership (must match current UID), and strict 0700 permissions.
    Fails closed if the authoritative directory cannot be securely established.
    """
    uid = os.getuid()
    run_user_dir = f"/run/user/{uid}"
    if os.path.exists(run_user_dir) and os.path.isdir(run_user_dir):
        target_dir = os.path.join(run_user_dir, "vixana_stage1_concurrency")
    else:
        target_dir = os.path.join(tempfile.gettempdir(), f"vixana_stage1_concurrency_{uid}")

    os.makedirs(target_dir, mode=0o700, exist_ok=True)
    st = os.lstat(target_dir)
    if stat.S_ISLNK(st.st_mode):
        raise SandboxError(
            "CONCURRENCY_SECURITY_VIOLATION",
            f"Authoritative concurrency dir {target_dir} is a symlink. Rejected."
        )
    if not stat.S_ISDIR(st.st_mode):
        raise SandboxError(
            "CONCURRENCY_SECURITY_VIOLATION",
            f"Authoritative concurrency dir {target_dir} is not a directory. Rejected."
        )
    if st.st_uid != uid:
        raise SandboxError(
            "CONCURRENCY_SECURITY_VIOLATION",
            f"Authoritative concurrency dir {target_dir} is owned by UID {st.st_uid}, expected {uid}. Rejected."
        )
    mode = st.st_mode & 0o777
    if mode != 0o700:
        try:
            os.chmod(target_dir, 0o700)
            st2 = os.lstat(target_dir)
            if (st2.st_mode & 0o777) != 0o700:
                raise SandboxError(
                    "CONCURRENCY_SECURITY_VIOLATION",
                    f"Authoritative concurrency dir mode {oct(st2.st_mode & 0o777)} != 0o700. Rejected."
                )
        except Exception as e:
            raise SandboxError(
                "CONCURRENCY_SECURITY_VIOLATION",
                f"Failed to secure authoritative concurrency dir: {e}"
            )
    return target_dir


class GlobalWorkerConcurrencyManager:
    """
    Machine-wide concurrency manager enforcing aggregate worker capacity.
    Uses kernel file locking (fcntl.flock) across lock token files in the single authoritative directory.
    Guarantees that across all VixanaSandboxSupervisor instances on this machine
    (in the same process or separate processes), no more than HARD_MAX_CONCURRENT_WORKERS
    can run simultaneously.
    """
    _process_lock = threading.Lock()

    def __init__(self, max_slots: int = HARD_MAX_CONCURRENT_WORKERS):
        self.lock_dir = get_authoritative_concurrency_dir()
        self.concurrency_dir = self.lock_dir
        self.max_slots = min(max_slots, HARD_MAX_CONCURRENT_WORKERS)
        self._held_slots: Dict[int, int] = {}

    def acquire_slot(self, timeout_seconds: float = 0.0) -> Optional[Tuple[int, int]]:
        start_time = time.time()
        timeout = max(0.0, timeout_seconds) if timeout_seconds is not None else 0.0

        while True:
            with self._process_lock:
                for slot_idx in range(self.max_slots):
                    if slot_idx in self._held_slots:
                        continue
                    lock_path = os.path.join(self.lock_dir, f"worker_slot_{slot_idx}.lock")
                    try:
                        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        self._held_slots[slot_idx] = fd
                        return slot_idx, fd
                    except (BlockingIOError, OSError):
                        try:
                            os.close(fd)
                        except Exception:
                            pass
                        continue

            if timeout <= 0.0 or (time.time() - start_time) >= timeout:
                return None
            time.sleep(0.02)

    def release_slot(self, token: Optional[Tuple[int, int]]):
        if token is None:
            return
        slot_idx, fd = token
        with self._process_lock:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                os.close(fd)
            except Exception:
                pass
            self._held_slots.pop(slot_idx, None)

    def count_active_slots(self) -> int:
        active = 0
        with self._process_lock:
            for slot_idx in range(self.max_slots):
                if slot_idx in self._held_slots:
                    active += 1
                else:
                    lock_path = os.path.join(self.lock_dir, f"worker_slot_{slot_idx}.lock")
                    if os.path.exists(lock_path):
                        try:
                            fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
                            try:
                                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                                fcntl.flock(fd, fcntl.LOCK_UN)
                            except (BlockingIOError, OSError):
                                active += 1
                            finally:
                                os.close(fd)
                        except Exception:
                            pass
        return active


def create_authenticated_receipt(
    candidate_id: str,
    run_id: str,
    worker_priv: ed25519.Ed25519PrivateKey,
    metric_value: Optional[float] = 0.90,
    metric_name: str = "accuracy",
    group_id: str = "grp_stage1_pilot",
    dataset_id: str = "synth_study_pilot",
    learner_id: str = "RidgeClassifier",
    preprocessing_recipe_id: str = "recipe_standard_scaler",
    configuration_sha256: str = "0" * 64,
    status: str = "SUCCESS"
) -> Dict[str, Any]:
    """Helper to generate a canonical, fully signed vixana-worker-receipt/v2 dictionary."""
    body = {
        "version": "vixana-worker-receipt/v2",
        "run_id": run_id,
        "candidate_id": candidate_id,
        "configuration_sha256": configuration_sha256,
        "dataset_id": dataset_id,
        "group_id": group_id,
        "learner_id": learner_id,
        "preprocessing_recipe_id": preprocessing_recipe_id,
        "status": status,
        "metric_name": metric_name,
        "metric_value": metric_value if status == "SUCCESS" else None
    }
    sig_bytes = worker_priv.sign(rfc8785.dumps(body))
    receipt = dict(body)
    receipt["worker_pubkey_hex"] = worker_priv.public_key().public_bytes_raw().hex()
    receipt["worker_signature_hex"] = sig_bytes.hex()
    return receipt


def create_host_sealed_run_contract(
    run_id: str,
    authority_priv: ed25519.Ed25519PrivateKey,
    candidate_grid: List[Dict[str, str]],
    trusted_worker_pubkeys: List[str],
    dataset_id: str = "synth_study_pilot",
    group_id: str = "grp_stage1_pilot",
    learner_id: str = "RidgeClassifier",
    preprocessing_recipe_id: str = "recipe_standard_scaler",
    metric_name: str = "accuracy",
    metric_direction: str = "MAXIMIZE"
) -> Dict[str, Any]:
    """
    Constructs and signs an authoritative canonical vixana-run-contract/v1 using the host daemon authority key.
    Ensures candidate_grid entries have candidate_id and configuration_sha256.
    """
    clean_keys = sorted([str(k).strip().lower() for k in trusted_worker_pubkeys])
    body = {
        "version": "vixana-run-contract/v1",
        "run_id": run_id,
        "dataset_id": dataset_id,
        "group_id": group_id,
        "learner_id": learner_id,
        "preprocessing_recipe_id": preprocessing_recipe_id,
        "metric_name": metric_name,
        "metric_direction": metric_direction,
        "expected_population_size": len(candidate_grid),
        "minimum_success_threshold": len(candidate_grid) // 2,
        "candidate_grid": candidate_grid,
        "trusted_worker_pubkeys": clean_keys,
    }
    authority_pub_hex = authority_priv.public_key().public_bytes_raw().hex()
    body_to_sign = dict(body)
    sig_bytes = authority_priv.sign(rfc8785.dumps(body_to_sign))
    body["authority_pubkey_hex"] = authority_pub_hex
    body["signature_hex"] = sig_bytes.hex()
    return body


class VixanaSandboxSupervisor:
    def __init__(
        self,
        base_runtime_dir: str,
        memory_max_mb: int = 32,
        cpu_quota_percent: int = 100,
        tasks_max: int = 16,
        network_isolated: bool = True,
        default_timeout_seconds: float = 5.0,
        min_host_available_mb: int = 1024,
        max_stdout_bytes: int = DEFAULT_MAX_STDOUT_BYTES,
        max_stderr_bytes: int = DEFAULT_MAX_STDERR_BYTES,
        max_receipt_bytes: int = DEFAULT_MAX_RECEIPT_BYTES,
        max_model_bytes: int = DEFAULT_MAX_MODEL_BYTES,
        max_concurrent_workers: int = DEFAULT_MAX_CONCURRENT_WORKERS,
        concurrency_timeout_seconds: float = 0.0,
        trusted_worker_pubkeys: Optional[Set[str]] = None,
        pinned_authority_pubkey_hex: Optional[str] = None,
        global_concurrency_dir: Optional[str] = None,
        host_client: Optional[Any] = None,
        host_socket_path: Optional[str] = None,
        allow_synthetic_mock: bool = False
    ):
        self.base_runtime_dir = os.path.realpath(os.path.abspath(base_runtime_dir))
        os.makedirs(self.base_runtime_dir, mode=0o700, exist_ok=True)

        self.memory_max_mb = validate_resource_budget(memory_max_mb, HARD_MAX_WORKER_MEMORY_MB, "memory_max_mb")
        self.cpu_quota_percent = validate_resource_budget(cpu_quota_percent, HARD_MAX_CPU_QUOTA_PERCENT, "cpu_quota_percent")
        self.tasks_max = validate_resource_budget(tasks_max, HARD_MAX_WORKER_TASKS, "tasks_max")
        self.network_isolated = network_isolated

        if (
            isinstance(default_timeout_seconds, bool)
            or not isinstance(default_timeout_seconds, (int, float))
            or default_timeout_seconds < 0.1
            or default_timeout_seconds > HARD_MAX_TIMEOUT_SECONDS
            or not (default_timeout_seconds == default_timeout_seconds)
        ):
            raise SandboxError(
                "INVALID_RESOURCE_BUDGET",
                f"Parameter 'default_timeout_seconds' ({default_timeout_seconds}) must be between 0.1 and {HARD_MAX_TIMEOUT_SECONDS}s"
            )
        self.default_timeout = float(default_timeout_seconds)

        if isinstance(min_host_available_mb, bool) or not isinstance(min_host_available_mb, int):
            raise SandboxError(
                "INVALID_RESOURCE_BUDGET",
                f"Parameter 'min_host_available_mb' must be an integer, got {type(min_host_available_mb).__name__}"
            )
        if min_host_available_mb < HARD_MIN_HOST_AVAILABLE_MB:
            raise SandboxError(
                "HOST_SAFETY_FLOOR_VIOLATION",
                f"min_host_available_mb ({min_host_available_mb}) cannot be set below hard safety floor ({HARD_MIN_HOST_AVAILABLE_MB} MB)"
            )
        if min_host_available_mb > HARD_MAX_HOST_AVAILABLE_MB:
            raise SandboxError(
                "RESOURCE_BUDGET_CEILING_EXCEEDED",
                f"min_host_available_mb ({min_host_available_mb}) exceeds maximum ceiling ({HARD_MAX_HOST_AVAILABLE_MB} MB)"
            )
        self.min_host_available_mb = min_host_available_mb

        self.max_stdout_bytes = validate_resource_budget(max_stdout_bytes, HARD_MAX_STDOUT_BYTES, "max_stdout_bytes")
        self.max_stderr_bytes = validate_resource_budget(max_stderr_bytes, HARD_MAX_STDERR_BYTES, "max_stderr_bytes")
        self.max_receipt_bytes = validate_resource_budget(max_receipt_bytes, HARD_MAX_RECEIPT_BYTES, "max_receipt_bytes")
        self.max_model_bytes = validate_resource_budget(max_model_bytes, HARD_MAX_MODEL_BYTES, "max_model_bytes")
        self.max_concurrent_workers = validate_resource_budget(max_concurrent_workers, HARD_MAX_CONCURRENT_WORKERS, "max_concurrent_workers")

        if (
            isinstance(concurrency_timeout_seconds, bool)
            or not isinstance(concurrency_timeout_seconds, (int, float))
            or concurrency_timeout_seconds < 0.0
            or not (concurrency_timeout_seconds == concurrency_timeout_seconds)
        ):
            raise SandboxError(
                "INVALID_RESOURCE_BUDGET",
                f"Parameter 'concurrency_timeout_seconds' must be non-negative number, got {concurrency_timeout_seconds}"
            )
        self.concurrency_timeout_seconds = float(concurrency_timeout_seconds)

        if global_concurrency_dir is not None:
            raise SandboxError(
                "CALLER_CONCURRENCY_OVERRIDE_PROHIBITED",
                "Callers cannot select alternate concurrency lock directories; single authoritative concurrency authority is mandatory"
            )
        self._global_concurrency = GlobalWorkerConcurrencyManager(
            max_slots=self.max_concurrent_workers
        )
        self._bound_contract: Optional[Dict[str, Any]] = None
        self._committed_grid: Optional[Dict[str, str]] = None
        self._science_trusted_worker_keys: Optional[Set[str]] = None
        self._allow_synthetic_mock: bool = allow_synthetic_mock
        if host_client is not None:
            if type(host_client) is not VixanaHostClient:
                if not allow_synthetic_mock:
                    raise SandboxError(
                        "SUBSTITUTED_HOST_CLIENT_REJECTED",
                        f"Authoritative Science custody requires an exact VixanaHostClient instance, got {type(host_client).__name__}"
                    )
            elif not allow_synthetic_mock:
                for attr in ("health_ping", "get_run_commitment", "get_active_snapshot", "_call"):
                    if attr in host_client.__dict__:
                        raise SandboxError(
                            "SUBSTITUTED_HOST_CLIENT_REJECTED",
                            f"Caller-supplied method override '{attr}' rejected for evidence-bearing execution"
                        )
        self._host_client: Optional[Any] = host_client
        self._host_socket_path: Optional[str] = host_socket_path or (getattr(host_client, "socket_path", None) if host_client else None)
        self._durable_precommitment_verified: bool = False
        self._bound_host_epoch: int = 0
        if pinned_authority_pubkey_hex is not None:
            clean_auth = str(pinned_authority_pubkey_hex).strip().lower()
            if len(clean_auth) != 64 or not all(c in "0123456789abcdef" for c in clean_auth):
                raise SandboxError(
                    "INVALID_AUTHORITY_KEY",
                    f"Pinned authority public key '{clean_auth}' must be 64 hexadecimal characters"
                )
            self._pinned_authority_pubkey_hex = clean_auth
        else:
            self._pinned_authority_pubkey_hex = None

        if trusted_worker_pubkeys is not None:
            clean_keys = set()
            for k in trusted_worker_pubkeys:
                k_str = str(k).strip().lower()
                if len(k_str) != 64 or not all(c in "0123456789abcdef" for c in k_str):
                    raise SandboxError(
                        "INVALID_KEY_SYNTAX",
                        f"Trusted worker key '{k_str}' must be 64 hexadecimal characters"
                    )
                clean_keys.add(k_str)
            self.trusted_worker_pubkeys = clean_keys
        else:
            self.trusted_worker_pubkeys = set()

    def bind_authoritative_run_contract(
        self,
        contract: Dict[str, Any],
        pinned_authority_pubkey_hex: Optional[str] = None,
        host_client: Optional[Any] = None,
        host_socket_path: Optional[str] = None,
        allow_synthetic_mock: bool = False
    ) -> None:
        """
        Binds a host-authenticated, precommitted Science run contract.
        Verifies contract schema, authority Ed25519 signature over RFC 8785 canonical JSON,
        and extracts committed grid identities and Science-trusted worker public keys.
        Once an authoritative contract is bound, runtime key substitution is strictly prohibited.
        """
        if not isinstance(contract, dict):
            raise SandboxError("INVALID_RUN_CONTRACT_SCHEMA", "Run contract must be a dictionary")
        if contract.get("version") != "vixana-run-contract/v1":
            raise SandboxError("INVALID_RUN_CONTRACT_SCHEMA", f"Invalid contract version: {contract.get('version')}")

        auth_pub_hex = str(contract.get("authority_pubkey_hex", "")).strip().lower()
        sig_hex = str(contract.get("signature_hex", "")).strip().lower()
        if len(auth_pub_hex) != 64 or len(sig_hex) != 128:
            raise SandboxError("INVALID_AUTHORITY_SIGNATURE", "Malformed authority pubkey or signature format")

        # Independent pinning enforcement: evidence submitter cannot self-certify authority key
        if self._pinned_authority_pubkey_hex is not None:
            if pinned_authority_pubkey_hex is not None:
                clean_pinned = str(pinned_authority_pubkey_hex).strip().lower()
                if clean_pinned != self._pinned_authority_pubkey_hex:
                    raise SandboxError(
                        "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED",
                        f"Cannot substitute pinned authority key '{self._pinned_authority_pubkey_hex}' with '{clean_pinned}'"
                    )
            effective_pinned = self._pinned_authority_pubkey_hex
        else:
            if pinned_authority_pubkey_hex is None:
                raise SandboxError(
                    "MISSING_PINNED_AUTHORITY_KEY",
                    "Authoritative Science contract binding requires an independently pinned authority public key. Evidence submitter cannot self-certify authority key."
                )
            clean_pinned = str(pinned_authority_pubkey_hex).strip().lower()
            if len(clean_pinned) != 64 or not all(c in "0123456789abcdef" for c in clean_pinned):
                raise SandboxError("INVALID_AUTHORITY_KEY", f"Pinned authority key must be 64 hexadecimal characters")
            self._pinned_authority_pubkey_hex = clean_pinned
            effective_pinned = clean_pinned

        if auth_pub_hex != effective_pinned:
            raise SandboxError(
                "AUTHORITY_PINNING_MISMATCH",
                f"Contract authority {auth_pub_hex} does not match pinned {effective_pinned}"
            )

        body_to_verify = {k: v for k, v in contract.items() if k not in ("authority_pubkey_hex", "signature_hex")}
        try:
            body_bytes = rfc8785.dumps(body_to_verify)
            pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(auth_pub_hex))
            pk.verify(bytes.fromhex(sig_hex), body_bytes)
        except Exception as e:
            raise SandboxError("UNAUTHENTICATED_CONTRACT_REJECTED", f"Authority signature verification failed: {e}")

        # Durable precommitment verification against authoritative host daemon
        eff_client = host_client if host_client is not None else self._host_client
        eff_sock = host_socket_path or (getattr(eff_client, "socket_path", None) if eff_client is not None else self._host_socket_path)
        effective_allow_mock = allow_synthetic_mock or getattr(self, "_allow_synthetic_mock", False)
        if eff_client is None and eff_sock is None:
            # host_client=None and no socket: A valid Ed25519 signature alone NEVER establishes durable precommitment.
            # Synthetic diagnostic operation may remain available, but SCIENCE_AUTHENTICATED is impossible.
            self._host_client = None
            self._host_socket_path = None
            self._durable_precommitment_verified = False
        else:
            # 1. Provenance validation: Must be exact VixanaHostClient instance (reject subclasses, overrides, duck-typed mocks)
            if eff_client is not None and type(eff_client) is not VixanaHostClient:
                if not effective_allow_mock:
                    raise SandboxError(
                        "SUBSTITUTED_HOST_CLIENT_REJECTED",
                        f"Arbitrary or subclassed host client rejected for authoritative Science contract binding. Exact VixanaHostClient required, got {type(eff_client).__name__}"
                    )
                # Mock client explicitly designated for non-evidential synthetic testing
                self._host_client = eff_client
                self._host_socket_path = None
                self._durable_precommitment_verified = False
            else:
                if eff_client is not None:
                    # Reject caller-supplied method overrides in instance __dict__
                    for attr in ("health_ping", "get_run_commitment", "get_active_snapshot", "_call"):
                        if attr in eff_client.__dict__:
                            raise SandboxError(
                                "SUBSTITUTED_HOST_CLIENT_REJECTED",
                                f"Caller-supplied method override '{attr}' rejected for evidence-bearing execution"
                            )

                # 2. Extract and inspect socket path (WAL connection alive)
                sock_path = eff_sock or getattr(eff_client, "socket_path", None)
                if not sock_path or not isinstance(sock_path, str):
                    raise SandboxError(
                        "SUBSTITUTED_HOST_CLIENT_REJECTED",
                        "Host client is missing valid socket_path (no WAL connection)"
                    )
                clean_sock_path = os.path.abspath(sock_path)

                # 3. Pinned key validation on host client (reject caller-controlled substitute client)
                if eff_client is not None:
                    client_pinned = getattr(eff_client, "pinned_pubkey", None)
                    if client_pinned is None:
                        raise SandboxError("SUBSTITUTED_HOST_CLIENT_REJECTED", "Host client must have independently pinned authority public key")
                    clean_client_pinned = str(client_pinned).strip().lower()
                    if clean_client_pinned != effective_pinned:
                        raise SandboxError(
                            "SUBSTITUTED_HOST_CLIENT_REJECTED",
                            f"Host client pinned key '{clean_client_pinned}' does not match supervisor pinned key '{effective_pinned}'"
                        )

                # 4. Host daemon availability check via supervisor-owned live socket IPC (reject unavailable host service)
                try:
                    ping_res = query_authoritative_host_daemon_ipc(clean_sock_path, "HEALTH_PING")
                except SandboxError:
                    raise
                except Exception as e:
                    raise SandboxError("HOST_DAEMON_UNAVAILABLE", f"Authoritative host daemon is unavailable: {e}")

                if not isinstance(ping_res, dict):
                    raise SandboxError("HOST_DAEMON_UNAVAILABLE", "Health ping did not return a valid dictionary response")

                daemon_key = str(ping_res.get("authority_pubkey_hex", "")).strip().lower()
                if daemon_key != effective_pinned:
                    raise SandboxError(
                        "AUTHORITY_PINNING_MISMATCH",
                        f"Host daemon authority key '{daemon_key}' does not match pinned key '{effective_pinned}'"
                    )

                # 5. Durable run commitment verification against host daemon WAL via supervisor-owned IPC
                run_id = contract.get("run_id")
                try:
                    committed_contract = query_authoritative_host_daemon_ipc(clean_sock_path, "GET_RUN_COMMITMENT", {"run_id": run_id})
                except SandboxError as e:
                    if e.code == "MISSING_SEALED_RUN_COMMITMENT":
                        raise SandboxError(
                            "UNCOMMITTED_RUN_ADMISSION_REJECTED",
                            f"Run '{run_id}' has not been durably committed in host daemon WAL: {e.message}"
                        )
                    raise
                except Exception as e:
                    raise SandboxError(
                        "UNCOMMITTED_RUN_ADMISSION_REJECTED",
                        f"Run '{run_id}' has not been durably committed in host daemon WAL: {e}"
                    )

                if not isinstance(committed_contract, dict):
                    raise SandboxError("UNCOMMITTED_RUN_ADMISSION_REJECTED", "Host commitment must be a dictionary")

                # Authenticate commitment signature against pinned authority key
                comm_auth = str(committed_contract.get("authority_pubkey_hex", "")).strip().lower()
                comm_sig = str(committed_contract.get("signature_hex", "")).strip().lower()
                if comm_auth != effective_pinned:
                    raise SandboxError(
                        "AUTHORITY_PINNING_MISMATCH",
                        f"Committed contract authority '{comm_auth}' does not match pinned '{effective_pinned}'"
                    )
                if len(comm_sig) != 128 or not all(c in "0123456789abcdef" for c in comm_sig):
                    raise SandboxError("UNAUTHENTICATED_CONTRACT_REJECTED", "Committed contract has invalid signature format")

                comm_body = {k: v for k, v in committed_contract.items() if k not in ("authority_pubkey_hex", "signature_hex")}
                try:
                    comm_bytes = rfc8785.dumps(comm_body)
                    pk_comm = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(effective_pinned))
                    pk_comm.verify(bytes.fromhex(comm_sig), comm_bytes)
                except Exception as e:
                    raise SandboxError("UNAUTHENTICATED_CONTRACT_REJECTED", f"Host commitment signature verification failed: {e}")

                # Exact contract match (reject mismatched contracts)
                if rfc8785.dumps(contract) != rfc8785.dumps(committed_contract):
                    raise SandboxError(
                        "UNCOMMITTED_RUN_ADMISSION_REJECTED",
                        "Bound contract does not match durable host daemon commitment in WAL"
                    )

                # 6. Active signed snapshot verification via supervisor-owned IPC
                try:
                    snapshot = query_authoritative_host_daemon_ipc(clean_sock_path, "GET_ACTIVE_SNAPSHOT")
                except SandboxError:
                    raise
                except Exception as e:
                    raise SandboxError("HOST_DAEMON_UNAVAILABLE", f"Failed to retrieve active host snapshot: {e}")

                if not isinstance(snapshot, dict):
                    raise SandboxError("INVALID_SNAPSHOT_SCHEMA", "Host snapshot must be a dictionary")

                snap_body = snapshot.get("body")
                if not isinstance(snap_body, dict):
                    raise SandboxError("INVALID_SNAPSHOT_SCHEMA", "Host snapshot missing body dictionary")

                snap_sig = snapshot.get("signature_hex")
                if not snap_sig or not isinstance(snap_sig, str) or len(snap_sig) != 128 or not all(c in "0123456789abcdef" for c in snap_sig):
                    raise SandboxError("INVALID_SNAPSHOT_SIGNATURE", "Host snapshot missing mandatory 128-char signature_hex (unsigned snapshot rejected)")

                snap_auth = str(snap_body.get("authority_pubkey_hex", "")).strip().lower()
                if snap_auth != effective_pinned:
                    raise SandboxError(
                        "AUTHORITY_PINNING_MISMATCH",
                        f"Host snapshot authority '{snap_auth}' does not match pinned '{effective_pinned}'"
                    )

                # Cryptographically verify snapshot signature over RFC 8785 canonical bytes
                try:
                    snap_bytes = rfc8785.dumps(snap_body)
                    pk_snap = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(effective_pinned))
                    pk_snap.verify(bytes.fromhex(snap_sig), snap_bytes)
                except Exception as e:
                    raise SandboxError("INVALID_SNAPSHOT_SIGNATURE", f"Host snapshot signature verification failed: {e}")

                sealed_ids = snap_body.get("sealed_run_ids", [])
                if run_id not in sealed_ids:
                    raise SandboxError(
                        "STALE_OR_UNCOMMITTED_SNAPSHOT_REJECTED",
                        f"Run '{run_id}' is not present in active host daemon snapshot sealed_run_ids"
                    )
                snap_epoch = snap_body.get("epoch", 0)
                if snap_epoch < 1:
                    raise SandboxError(
                        "STALE_OR_UNCOMMITTED_SNAPSHOT_REJECTED",
                        "Host daemon snapshot indicates uncommitted or rolled-back epoch"
                    )
                self._bound_host_epoch = snap_epoch

                self._host_client = eff_client
                self._host_socket_path = clean_sock_path
                self._durable_precommitment_verified = True

        # Extract committed grid
        grid = contract.get("candidate_grid")
        if not isinstance(grid, list):
            raise SandboxError("INVALID_RUN_CONTRACT_GRID", "candidate_grid must be a list")
        grid_map = {}
        for item in grid:
            if not isinstance(item, dict):
                raise SandboxError("INVALID_RUN_CONTRACT_GRID", "grid items must be dictionaries")
            cid = item.get("candidate_id")
            cfg = item.get("configuration_sha256")
            if not cid or not cfg:
                raise SandboxError("INVALID_RUN_CONTRACT_GRID", "grid items must have candidate_id and configuration_sha256")
            grid_map[cid] = cfg

        trusted_keys = set()
        for k in contract.get("trusted_worker_pubkeys", []):
            k_clean = str(k).strip().lower()
            if len(k_clean) == 64 and all(c in "0123456789abcdef" for c in k_clean):
                trusted_keys.add(k_clean)

        if not trusted_keys:
            raise SandboxError(
                "MISSING_TRUSTED_WORKER_KEY_REGISTRY",
                "Authoritative contract must declare non-empty trusted_worker_pubkeys"
            )

        if self._bound_contract is not None:
            if self._bound_contract == contract:
                return
            raise SandboxError(
                "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED",
                "Authoritative run contract is already bound and cannot be substituted"
            )

        self._bound_contract = contract
        self._committed_grid = grid_map
        self._science_trusted_worker_keys = trusted_keys
        self._pinned_authority_pubkey_hex = auth_pub_hex
        self.trusted_worker_pubkeys = set(trusted_keys)

    def register_trusted_worker_keys(self, keys: Set[str]) -> None:
        """Register provisioned trusted worker Ed25519 public keys."""
        if self._bound_contract is not None:
            raise SandboxError(
                "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED",
                "Runtime key registration prohibited: authoritative run contract is already bound"
            )
        for k in keys:
            k_str = str(k).strip().lower()
            if len(k_str) != 64 or not all(c in "0123456789abcdef" for c in k_str):
                raise SandboxError(
                    "INVALID_KEY_SYNTAX",
                    f"Trusted worker key '{k_str}' must be 64 hexadecimal characters"
                )
            self.trusted_worker_pubkeys.add(k_str)

    @property
    def active_workers_count(self) -> int:
        return self._global_concurrency.count_active_slots()

    def execute_worker(
        self,
        candidate_id: str,
        worker_script_path: str,
        worker_args: List[str] = None,
        timeout_seconds: Optional[float] = None,
        env_vars: Optional[Dict[str, str]] = None,
        max_stdout_bytes: Optional[int] = None,
        max_stderr_bytes: Optional[int] = None,
        max_receipt_bytes: Optional[int] = None,
        max_model_bytes: Optional[int] = None,
        require_receipt: bool = True,
        run_id: Optional[str] = None,
        expected_group_id: Optional[str] = None,
        expected_cfg_hash: Optional[str] = None,
        trusted_worker_pubkeys: Optional[Set[str]] = None,
        **kwargs
    ) -> SandboxExecutionResult:
        if "pre_verify_cgroup" in kwargs and not kwargs["pre_verify_cgroup"]:
            raise SandboxError(
                "PRE_VERIFICATION_BYPASS_PROHIBITED",
                "Mandatory preflight cgroup verification cannot be disabled in Stage 1 execution"
            )

        # 0. Check for passed run_contract
        contract_arg = kwargs.get("run_contract") or kwargs.get("sealed_run_contract")
        if contract_arg is not None:
            if self._bound_contract is None:
                self.bind_authoritative_run_contract(
                    contract_arg,
                    pinned_authority_pubkey_hex=kwargs.get("pinned_authority_pubkey_hex"),
                    host_client=kwargs.get("host_client")
                )
            elif self._bound_contract != contract_arg:
                raise SandboxError(
                    "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED",
                    "Authoritative run contract is already bound and cannot be substituted"
                )

        # Check for attempted host_client substitution
        if "host_client" in kwargs and kwargs["host_client"] is not None:
            if self._host_client is not None and kwargs["host_client"] != self._host_client:
                raise SandboxError(
                    "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED",
                    "Cannot substitute host_client on contract-bound supervisor"
                )

        if kwargs.get("require_science_custody", False):
            if not (
                self._bound_contract is not None
                and getattr(self, "_durable_precommitment_verified", False) is True
                and getattr(self, "_host_socket_path", None) is not None
                and getattr(self, "_host_client", None) is not None
                and type(self._host_client) is VixanaHostClient
            ):
                raise SandboxError(
                    "MISSING_DURABLE_HOST_PRECOMMITMENT",
                    "Evidential Science custody execution requires verified durable precommitment in host daemon WAL"
                )

        # 1. Identifier and identity validation
        clean_cid = validate_identifier(candidate_id, "candidate_id")

        # 2. Network isolation requirement for evidence-bearing execution
        if require_receipt and not self.network_isolated:
            raise SandboxError(
                "EVIDENTIAL_NETWORK_ISOLATION_MANDATORY",
                "Evidence-bearing worker execution strictly requires network_isolated=True"
            )

        # 3. Trusted worker registry resolution and runtime substitution enforcement
        if self._bound_contract is not None:
            if trusted_worker_pubkeys is not None:
                for k in trusted_worker_pubkeys:
                    k_clean = str(k).strip().lower()
                    if k_clean not in self._science_trusted_worker_keys:
                        raise SandboxError(
                            "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED",
                            f"Caller cannot inject uncertified worker key '{k_clean}' into contract-bound supervisor"
                        )
            if "trusted_worker_pubkeys" in kwargs and kwargs["trusted_worker_pubkeys"] is not None:
                for k in kwargs["trusted_worker_pubkeys"]:
                    k_clean = str(k).strip().lower()
                    if k_clean not in self._science_trusted_worker_keys:
                        raise SandboxError(
                            "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED",
                            f"Caller cannot inject uncertified worker key '{k_clean}' into contract-bound supervisor"
                        )
            eff_trusted_keys = set(self._science_trusted_worker_keys)
        else:
            eff_trusted_keys = set(self.trusted_worker_pubkeys)
            if trusted_worker_pubkeys is not None:
                for k in trusted_worker_pubkeys:
                    k_clean = str(k).strip().lower()
                    if len(k_clean) != 64 or not all(c in "0123456789abcdef" for c in k_clean):
                        raise SandboxError("INVALID_KEY_SYNTAX", f"Trusted worker key '{k_clean}' must be 64 hexadecimal characters")
                    eff_trusted_keys.add(k_clean)
            if "trusted_worker_pubkeys" in kwargs and kwargs["trusted_worker_pubkeys"] is not None:
                for k in kwargs["trusted_worker_pubkeys"]:
                    k_clean = str(k).strip().lower()
                    if len(k_clean) != 64 or not all(c in "0123456789abcdef" for c in k_clean):
                        raise SandboxError("INVALID_KEY_SYNTAX", f"Trusted worker key '{k_clean}' must be 64 hexadecimal characters")
                    eff_trusted_keys.add(k_clean)

        if require_receipt:
            eff_run_id = run_id or kwargs.get("run_id") or (env_vars.get("VIXANA_RUN_ID") if env_vars else None)
            if self._bound_contract is not None:
                contract_run_id = self._bound_contract.get("run_id")
                if not eff_run_id:
                    eff_run_id = contract_run_id
                elif eff_run_id != contract_run_id:
                    raise SandboxError(
                        "RUN_ID_MISMATCH_REPLAY",
                        f"run_id '{eff_run_id}' does not match bound contract run_id '{contract_run_id}'"
                    )
                if clean_cid not in self._committed_grid:
                    raise SandboxError(
                        "UNCOMMITTED_CANDIDATE_REJECTED",
                        f"Candidate '{clean_cid}' is not in committed contract grid"
                    )
                committed_cfg = self._committed_grid[clean_cid]
                if expected_cfg_hash is None:
                    expected_cfg_hash = committed_cfg
                elif expected_cfg_hash != committed_cfg:
                    raise SandboxError(
                        "CONFIG_HASH_MISMATCH",
                        f"expected_cfg_hash '{expected_cfg_hash}' != committed '{committed_cfg}'"
                    )
                committed_grp = self._bound_contract.get("group_id")
                if expected_group_id is None:
                    expected_group_id = committed_grp
                elif committed_grp and expected_group_id != committed_grp:
                    raise SandboxError(
                        "CONTRACT_GROUP_MISMATCH",
                        f"expected_group_id '{expected_group_id}' != committed '{committed_grp}'"
                    )

            if not eff_run_id:
                raise SandboxError(
                    "MISSING_RUN_IDENTITY",
                    "Parameter 'run_id' is mandatory for evidence-bearing worker execution (require_receipt=True)"
                )
            clean_run_id = validate_identifier(eff_run_id, "run_id")
            clean_group_id = validate_identifier(expected_group_id, "expected_group_id") if expected_group_id else None
            if not eff_trusted_keys:
                raise SandboxError(
                    "MISSING_TRUSTED_WORKER_KEY_REGISTRY",
                    "Evidence-bearing worker execution (require_receipt=True) strictly requires a non-empty trusted worker key registry"
                )
        else:
            eff_run_id = run_id or kwargs.get("run_id") or (env_vars.get("VIXANA_RUN_ID") if env_vars else None)
            clean_run_id = validate_identifier(eff_run_id, "run_id") if eff_run_id else f"diag_{clean_cid}"
            clean_group_id = validate_identifier(expected_group_id, "expected_group_id") if expected_group_id else None

        # 4. Timeout and resource budget ceilings
        eff_timeout = timeout_seconds if timeout_seconds is not None else self.default_timeout
        if (
            isinstance(eff_timeout, bool)
            or not isinstance(eff_timeout, (int, float))
            or eff_timeout < 0.1
            or eff_timeout > HARD_MAX_TIMEOUT_SECONDS
            or not (eff_timeout == eff_timeout)
        ):
            raise SandboxError(
                "INVALID_RESOURCE_BUDGET",
                f"Parameter 'timeout_seconds' ({eff_timeout}) is invalid or exceeds ceiling ({HARD_MAX_TIMEOUT_SECONDS}s)"
            )

        eff_stdout = validate_resource_budget(
            max_stdout_bytes if max_stdout_bytes is not None else self.max_stdout_bytes,
            HARD_MAX_STDOUT_BYTES,
            "max_stdout_bytes"
        )
        eff_stderr = validate_resource_budget(
            max_stderr_bytes if max_stderr_bytes is not None else self.max_stderr_bytes,
            HARD_MAX_STDERR_BYTES,
            "max_stderr_bytes"
        )
        eff_receipt = validate_resource_budget(
            max_receipt_bytes if max_receipt_bytes is not None else self.max_receipt_bytes,
            HARD_MAX_RECEIPT_BYTES,
            "max_receipt_bytes"
        )
        eff_model = validate_resource_budget(
            max_model_bytes if max_model_bytes is not None else self.max_model_bytes,
            HARD_MAX_MODEL_BYTES,
            "max_model_bytes"
        )

        # 5. Machine-wide global worker slot acquisition
        concurrency_timeout = kwargs.get("concurrency_timeout_seconds", self.concurrency_timeout_seconds)
        if (
            isinstance(concurrency_timeout, bool)
            or not isinstance(concurrency_timeout, (int, float))
            or concurrency_timeout < 0.0
            or not (concurrency_timeout == concurrency_timeout)
        ):
            raise SandboxError(
                "INVALID_RESOURCE_BUDGET",
                f"concurrency_timeout_seconds must be a non-negative number, got {concurrency_timeout}"
            )
        slot_token = self._global_concurrency.acquire_slot(timeout_seconds=concurrency_timeout)
        if slot_token is None:
            return SandboxExecutionResult(
                candidate_id=clean_cid,
                status="CONCURRENCY_LIMIT_EXCEEDED",
                exit_code=-1,
                duration_seconds=0.0,
                stdout="",
                stderr=(
                    f"CONCURRENCY_LIMIT_EXCEEDED: Machine-wide active worker budget reached "
                    f"({self._global_concurrency.max_slots} max concurrent workers across all supervisors)"
                ),
                process_success=False,
                receipt_collected=False,
                evidence_status="NO_EVIDENCE"
            )

        try:
            return self._execute_worker_internal(
                candidate_id=clean_cid,
                run_id=clean_run_id,
                worker_script_path=worker_script_path,
                worker_args=worker_args,
                timeout=eff_timeout,
                env_vars=env_vars,
                max_stdout_bytes=eff_stdout,
                max_stderr_bytes=eff_stderr,
                max_receipt_bytes=eff_receipt,
                max_model_bytes=eff_model,
                require_receipt=require_receipt,
                expected_group_id=clean_group_id,
                expected_cfg_hash=expected_cfg_hash,
                trusted_worker_pubkeys=eff_trusted_keys,
                **kwargs
            )
        finally:
            self._global_concurrency.release_slot(slot_token)

    def _execute_worker_internal(
        self,
        candidate_id: str,
        run_id: str,
        worker_script_path: str,
        worker_args: List[str] = None,
        timeout: float = 5.0,
        env_vars: Optional[Dict[str, str]] = None,
        max_stdout_bytes: int = DEFAULT_MAX_STDOUT_BYTES,
        max_stderr_bytes: int = DEFAULT_MAX_STDERR_BYTES,
        max_receipt_bytes: int = DEFAULT_MAX_RECEIPT_BYTES,
        max_model_bytes: int = DEFAULT_MAX_MODEL_BYTES,
        require_receipt: bool = True,
        expected_group_id: Optional[str] = None,
        expected_cfg_hash: Optional[str] = None,
        trusted_worker_pubkeys: Optional[Set[str]] = None,
        **kwargs
    ) -> SandboxExecutionResult:
        sandbox_id = f"worker_{candidate_id}_{uuid.uuid4().hex[:8]}"
        workspace_dir = os.path.realpath(os.path.abspath(os.path.join(self.base_runtime_dir, sandbox_id)))
        base_resolved = os.path.realpath(os.path.abspath(self.base_runtime_dir))
        if not (workspace_dir == base_resolved or workspace_dir.startswith(base_resolved + os.sep)):
            raise SandboxError(
                "RUNTIME_DIR_ESCAPED",
                f"Resolved workspace dir '{workspace_dir}' escapes base runtime dir '{base_resolved}'"
            )
        os.makedirs(workspace_dir, mode=0o700, exist_ok=True)

        scratch_dir = os.path.join(workspace_dir, "scratch")
        os.makedirs(scratch_dir, mode=0o700, exist_ok=True)

        output_receipt_path = os.path.join(scratch_dir, "receipt.json")
        output_model_path = os.path.join(scratch_dir, "model_parameters.json")

        # 1. Host Memory Safety Pre-Check
        is_safe, safety_msg = check_host_memory_safety(min_available_mb=self.min_host_available_mb)
        if not is_safe:
            return SandboxExecutionResult(
                candidate_id=candidate_id,
                status="RESOURCE_STRESS_TEST_BLOCKED_HOST_MEMORY_PRESSURE",
                exit_code=-1,
                duration_seconds=0.0,
                stdout="",
                stderr=f"RESOURCE_STRESS_TEST_BLOCKED_HOST_MEMORY_PRESSURE: {safety_msg}",
                process_success=False,
                receipt_collected=False,
                evidence_status="NO_EVIDENCE"
            )

        # 2. Build command with transient systemd scope, network isolation, and preflight launcher
        scope_name = f"vixana-{sandbox_id}"
        approved_mem_bytes = self.memory_max_mb * 1024 * 1024
        approved_tasks = self.tasks_max

        cmd = [
            "systemd-run", "--user", "--scope",
            f"--unit={scope_name}",
            f"-p", f"MemoryMax={self.memory_max_mb}M",
            f"-p", f"MemorySwapMax=0",
            f"-p", f"TasksMax={self.tasks_max}",
            f"-p", f"CPUQuota={self.cpu_quota_percent}%",
            "--quiet"
        ]

        if self.network_isolated:
            cmd.extend(["unshare", "-U", "-n"])

        launcher_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "preflight_launcher.py")
        )
        cmd.extend([
            sys.executable, launcher_path,
            f"--approved-mem-bytes={approved_mem_bytes}",
            f"--approved-tasks={approved_tasks}",
            f"--approved-cpu-percent={self.cpu_quota_percent}",
            f"--min-available-mb={self.min_host_available_mb}",
            worker_script_path
        ])

        if worker_args:
            cmd.extend(worker_args)

        env = os.environ.copy()
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../.."))
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{repo_root}:{existing_pp}" if existing_pp else repo_root
        env["VIXANA_CANDIDATE_ID"] = candidate_id
        env["VIXANA_RUN_ID"] = run_id
        env["VIXANA_SCRATCH_DIR"] = scratch_dir
        env["VIXANA_OUTPUT_RECEIPT"] = output_receipt_path
        env["VIXANA_OUTPUT_MODEL"] = output_model_path
        if env_vars:
            env.update(env_vars)

        start_time = time.time()
        proc = None
        stdout_data, stderr_data = "", ""
        status = "FAILED"
        exit_code = None
        process_success = False

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=workspace_dir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=False,
                preexec_fn=os.setsid
            )

            stdout_data, stderr_data, exit_code, output_limit_exceeded, timed_out, reader_error, incomplete_eof = (
                self._collect_bounded_streams(
                    proc=proc,
                    timeout=timeout,
                    max_stdout=max_stdout_bytes,
                    max_stderr=max_stderr_bytes,
                    scope_name=scope_name
                )
            )
            duration = time.time() - start_time

            if output_limit_exceeded:
                status = "WORKER_OUTPUT_LIMIT_EXCEEDED"
            elif timed_out:
                status = "TIMEOUT"
            elif reader_error:
                status = "FAILED"
                stderr_data = (stderr_data + "\nSTREAM_READER_ERROR: Exception in pipe reader thread").strip()
            elif incomplete_eof:
                status = "FAILED"
                stderr_data = (stderr_data + "\nINCOMPLETE_STREAM_EOF: Output streams did not reach verified EOF").strip()
            elif exit_code == 0:
                process_success = True
                status = "SUCCESS"
            elif exit_code == 98 or "SANDBOX_MEMORY_CONTAINMENT_UNVERIFIED" in stderr_data:
                status = "SANDBOX_MEMORY_CONTAINMENT_UNVERIFIED"
            elif exit_code == 97 or "RESOURCE_STRESS_TEST_BLOCKED_HOST_MEMORY_PRESSURE" in stderr_data:
                status = "RESOURCE_STRESS_TEST_BLOCKED_HOST_MEMORY_PRESSURE"
            elif exit_code in (-9, 137):
                if self._verify_kernel_oom(scope_name):
                    status = "OOM_KILLED"
                else:
                    status = "KILLED"
            else:
                status = "FAILED"

        except Exception as e:
            duration = time.time() - start_time
            self._cleanup_scope(scope_name)
            return SandboxExecutionResult(
                candidate_id=candidate_id,
                status="SANDBOX_ERROR",
                exit_code=-1,
                duration_seconds=duration,
                stdout="",
                stderr=str(e),
                process_success=False,
                receipt_collected=False,
                evidence_status="NO_EVIDENCE"
            )

        # Post-execution verification and receipt locking
        receipt = None
        model_artifact = None
        locked_receipt_path = None
        receipt_collected = False
        evidence_status = "NO_EVIDENCE"

        if process_success:
            eff_keys = trusted_worker_pubkeys
            status, receipt, model_artifact, locked_receipt_path, err_msg, receipt_collected, evidence_status = (
                self._validate_and_lock_artifacts(
                    candidate_id=candidate_id,
                    run_id=run_id,
                    output_receipt_path=output_receipt_path,
                    output_model_path=output_model_path,
                    sandbox_id=sandbox_id,
                    max_receipt_bytes=max_receipt_bytes,
                    max_model_bytes=max_model_bytes,
                    require_receipt=require_receipt,
                    expected_group_id=expected_group_id,
                    expected_cfg_hash=expected_cfg_hash,
                    trusted_worker_pubkeys=eff_keys
                )
            )
            if err_msg:
                stderr_data = (stderr_data + "\n" + err_msg).strip()
        elif not require_receipt:
            evidence_status = "NON_EVIDENTIAL"

        self._cleanup_scope(scope_name)

        return SandboxExecutionResult(
            candidate_id=candidate_id,
            status=status,
            exit_code=exit_code,
            duration_seconds=duration,
            stdout=stdout_data,
            stderr=stderr_data,
            receipt=receipt,
            model_artifact=model_artifact,
            locked_receipt_path=locked_receipt_path,
            process_success=process_success,
            receipt_collected=receipt_collected,
            evidence_status=evidence_status
        )

    def _collect_bounded_streams(
        self,
        proc: subprocess.Popen,
        timeout: float,
        max_stdout: int,
        max_stderr: int,
        scope_name: Optional[str] = None
    ) -> Tuple[str, str, Optional[int], bool, bool, bool, bool]:
        """
        Continuously drain stdout and stderr using concurrent daemon reader threads.
        Ensures pipes never deadlock and in-memory buffers NEVER exceed maximum allowances.
        Waits for verified EOF on both streams before allowing normal exit.
        Terminates the worker immediately if either stream exceeds its budget.
        Returns: (stdout_str, stderr_str, exit_code, limit_exceeded, timed_out, reader_error, incomplete_eof)
        """
        if proc.stdout is None and proc.stderr is None:
            try:
                out, err = proc.communicate(timeout=timeout)
                out_bytes = out.encode("utf-8", "replace") if isinstance(out, str) else (out or b"")
                err_bytes = err.encode("utf-8", "replace") if isinstance(err, str) else (err or b"")
                limit_exceeded = False
                reasons = []
                if len(out_bytes) > max_stdout:
                    limit_exceeded = True
                    reasons.append(f"WORKER_OUTPUT_LIMIT_EXCEEDED: stdout ({len(out_bytes)} bytes) exceeded ceiling ({max_stdout} bytes)")
                    out_bytes = out_bytes[:max_stdout]
                if len(err_bytes) > max_stderr:
                    limit_exceeded = True
                    reasons.append(f"WORKER_OUTPUT_LIMIT_EXCEEDED: stderr ({len(err_bytes)} bytes) exceeded ceiling ({max_stderr} bytes)")
                    err_bytes = err_bytes[:max_stderr]
                out_str = out_bytes.decode("utf-8", "replace")
                err_str = err_bytes.decode("utf-8", "replace")
                if reasons:
                    err_str = (err_str + "\n" + "\n".join(reasons)).strip()
                return out_str, err_str, getattr(proc, "returncode", -1), limit_exceeded, False, False, False
            except subprocess.TimeoutExpired:
                return "", "", None, False, True, False, False

        stdout_chunks = []
        stderr_chunks = []
        stdout_total = [0]
        stderr_total = [0]
        stdout_eof = threading.Event()
        stderr_eof = threading.Event()
        stdout_exc = [None]
        stderr_exc = [None]
        exceeded_event = threading.Event()
        limit_reasons = []

        def reader(stream, max_bytes, name, chunks_list, total_tracker, eof_event, exc_tracker):
            try:
                while True:
                    if exceeded_event.is_set():
                        break
                    chunk = stream.read(4096)
                    if not chunk:
                        eof_event.set()
                        break
                    chunk_bytes = chunk.encode("utf-8", "replace") if isinstance(chunk, str) else chunk
                    chunk_len = len(chunk_bytes)
                    total_tracker[0] += chunk_len
                    
                    if total_tracker[0] > max_bytes:
                        limit_reasons.append(
                            f"WORKER_OUTPUT_LIMIT_EXCEEDED: {name} ({total_tracker[0]} bytes) "
                            f"exceeded ceiling ({max_bytes} bytes)"
                        )
                        exceeded_event.set()
                        allowed = chunk_len - (total_tracker[0] - max_bytes)
                        if allowed > 0:
                            chunks_list.append(chunk_bytes[:allowed])
                        break
                    chunks_list.append(chunk_bytes)
            except Exception as exc:
                exc_tracker[0] = exc
            finally:
                try:
                    stream.close()
                except Exception:
                    pass

        t_out = None
        t_err = None
        if proc.stdout is not None:
            t_out = threading.Thread(
                target=reader,
                args=(proc.stdout, max_stdout, "stdout", stdout_chunks, stdout_total, stdout_eof, stdout_exc),
                daemon=True
            )
            t_out.start()
        else:
            stdout_eof.set()

        if proc.stderr is not None:
            t_err = threading.Thread(
                target=reader,
                args=(proc.stderr, max_stderr, "stderr", stderr_chunks, stderr_total, stderr_eof, stderr_exc),
                daemon=True
            )
            t_err.start()
        else:
            stderr_eof.set()

        start = time.time()
        timed_out = False
        limit_exceeded = False
        drain_start = None
        DRAIN_GRACE_PERIOD = 2.0

        while True:
            if exceeded_event.is_set():
                limit_exceeded = True
                break

            now = time.time()
            if now - start >= timeout:
                timed_out = True
                break

            proc_poll = proc.poll()
            if proc_poll is not None:
                both_eof = stdout_eof.is_set() and stderr_eof.is_set()
                both_stopped = (t_out is None or not t_out.is_alive()) and (t_err is None or not t_err.is_alive())
                if both_eof or both_stopped:
                    break
                if drain_start is None:
                    drain_start = now
                elif now - drain_start >= DRAIN_GRACE_PERIOD:
                    break

            time.sleep(0.01)

        if limit_exceeded:
            self._terminate_process_tree(proc, scope_name)
            if t_out: t_out.join(timeout=0.5)
            if t_err: t_err.join(timeout=0.5)
        elif timed_out:
            self._terminate_process_tree(proc, scope_name)
            if t_out: t_out.join(timeout=0.5)
            if t_err: t_err.join(timeout=0.5)
        else:
            if t_out: t_out.join(timeout=1.0)
            if t_err: t_err.join(timeout=1.0)
            if exceeded_event.is_set():
                limit_exceeded = True
                self._terminate_process_tree(proc, scope_name)

        reader_error = (stdout_exc[0] is not None) or (stderr_exc[0] is not None)
        incomplete_eof = False

        if not limit_exceeded and not timed_out:
            if proc.poll() is not None and getattr(proc, "returncode", -1) == 0:
                if not stdout_eof.is_set() or not stderr_eof.is_set():
                    incomplete_eof = True
                    self._terminate_process_tree(proc, scope_name)

        out_str = b"".join(stdout_chunks).decode("utf-8", errors="replace")
        err_str = b"".join(stderr_chunks).decode("utf-8", errors="replace")
        if limit_reasons:
            err_str = (err_str + "\n" + "\n".join(limit_reasons)).strip()
        if stdout_exc[0] is not None:
            err_str = (err_str + f"\nREADER_EXCEPTION_STDOUT: {stdout_exc[0]}").strip()
        if stderr_exc[0] is not None:
            err_str = (err_str + f"\nREADER_EXCEPTION_STDERR: {stderr_exc[0]}").strip()

        return out_str, err_str, proc.returncode, limit_exceeded, timed_out, reader_error, incomplete_eof

    def _validate_and_lock_artifacts(
        self,
        candidate_id: str,
        run_id: str,
        output_receipt_path: str,
        output_model_path: str,
        sandbox_id: str,
        max_receipt_bytes: int,
        max_model_bytes: int,
        require_receipt: bool = True,
        expected_group_id: Optional[str] = None,
        expected_cfg_hash: Optional[str] = None,
        trusted_worker_pubkeys: Optional[Set[str]] = None
    ) -> Tuple[str, Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[str], str, bool, str]:
        """
        Validates worker-produced artifacts with strict fail-closed security:
        - Rejects require_receipt=False admission bypass (returns DIAGNOSTIC_NON_EVIDENTIAL).
        - Rejects missing receipts.
        - Enforces explicit file size ceilings before reading.
        - Rejects symlinks and non-regular files using lstat (no symlink traversal).
        - Rejects empty receipts ({}) and missing mandatory schema fields.
        - Rejects incomplete or unsigned receipts without authenticated evidence status.
        - Enforces Ed25519 digital signature verification over RFC 8785 canonical JSON.
        - Rejects candidate_id or run_id mismatches.
        - Atomically locks accepted receipts to mode 0400 in locked_receipts/.
        Returns: (status, receipt_dict, model_dict, locked_receipt_path, error_msg, receipt_collected, evidence_status)
        """
        if not require_receipt:
            return (
                "DIAGNOSTIC_NON_EVIDENTIAL",
                None,
                None,
                None,
                "NON_EVIDENTIAL_EXECUTION: require_receipt=False execution cannot produce admissible evidential artifacts",
                False,
                "NON_EVIDENTIAL"
            )

        try:
            receipt_stat = os.lstat(output_receipt_path)
        except (FileNotFoundError, OSError):
            receipt_stat = None

        if receipt_stat is None:
            return (
                "FAILED",
                None,
                None,
                None,
                f"MISSING_REQUIRED_RECEIPT: Expected receipt at {output_receipt_path} was not produced",
                False,
                "MISSING_RECEIPT"
            )

        if stat.S_ISLNK(receipt_stat.st_mode):
            return "FAILED", None, None, None, "SECURITY_ALERT: Receipt file is a symbolic link. Rejected.", False, "SECURITY_VIOLATION"
        if not stat.S_ISREG(receipt_stat.st_mode):
            return "FAILED", None, None, None, "SECURITY_ALERT: Receipt file is not a regular file. Rejected.", False, "SECURITY_VIOLATION"
        if receipt_stat.st_size == 0:
            return "FAILED", None, None, None, "EMPTY_RECEIPT: receipt.json is empty (0 bytes)", False, "EMPTY_RECEIPT"
        if receipt_stat.st_size > max_receipt_bytes:
            return "FAILED", None, None, None, f"ARTIFACT_SIZE_LIMIT_EXCEEDED: receipt.json ({receipt_stat.st_size} bytes) exceeds ceiling ({max_receipt_bytes} bytes)", False, "LIMIT_EXCEEDED"

        try:
            with open(output_receipt_path, "r", encoding="utf-8") as f:
                raw_receipt = f.read(max_receipt_bytes + 1)
            if len(raw_receipt.encode("utf-8")) > max_receipt_bytes:
                return "FAILED", None, None, None, f"ARTIFACT_SIZE_LIMIT_EXCEEDED: receipt.json exceeds ceiling ({max_receipt_bytes} bytes)", False, "LIMIT_EXCEEDED"
            receipt = json.loads(raw_receipt)
            if not isinstance(receipt, dict):
                return "FAILED", None, None, None, "MALFORMED_RECEIPT: receipt.json root must be a JSON object", False, "MALFORMED_RECEIPT"
        except json.JSONDecodeError as e:
            return "FAILED", None, None, None, f"MALFORMED_RECEIPT: Invalid JSON in receipt: {e}", False, "MALFORMED_RECEIPT"
        except Exception as e:
            return "FAILED", None, None, None, f"RECEIPT_READ_ERROR: {e}", False, "READ_ERROR"

        if not receipt:
            return "FAILED", None, None, None, "EMPTY_RECEIPT: receipt.json contains an empty JSON object {}", False, "EMPTY_RECEIPT"

        # Receipt was successfully collected and parsed as valid JSON
        receipt_collected = True

        # Check for mandatory cryptographic evidence fields according to frozen Gate 3 contract
        required_fields = [
            "version", "run_id", "candidate_id", "group_id", "status",
            "metric_name", "metric_value", "worker_pubkey_hex", "worker_signature_hex"
        ]
        missing_fields = [f for f in required_fields if f not in receipt]
        if missing_fields:
            return (
                "UNAUTHENTICATED_RECEIPT",
                receipt,
                None,
                None,
                f"UNAUTHENTICATED_RECEIPT: Receipt missing mandatory cryptographic evidence fields: {missing_fields}",
                receipt_collected,
                "UNAUTHENTICATED"
            )

        null_fields = [
            f for f in ["version", "run_id", "candidate_id", "group_id", "status", "worker_pubkey_hex", "worker_signature_hex"]
            if receipt.get(f) is None
        ]
        if null_fields:
            return (
                "UNAUTHENTICATED_RECEIPT",
                receipt,
                None,
                None,
                f"UNAUTHENTICATED_RECEIPT: Mandatory evidence fields cannot be null: {null_fields}",
                receipt_collected,
                "UNAUTHENTICATED"
            )

        # Validate schema version
        if receipt["version"] != "vixana-worker-receipt/v2":
            return (
                "UNAUTHENTICATED_RECEIPT",
                receipt,
                None,
                None,
                f"SCHEMA_VERSION_MISMATCH: Expected 'vixana-worker-receipt/v2', got '{receipt['version']}'",
                receipt_collected,
                "UNAUTHENTICATED"
            )

        # Validate evidence identity
        if str(receipt["run_id"]) != str(run_id):
            return (
                "UNAUTHENTICATED_RECEIPT",
                receipt,
                None,
                None,
                f"EVIDENCE_IDENTITY_MISMATCH: Receipt run_id '{receipt['run_id']}' != expected '{run_id}'",
                receipt_collected,
                "UNAUTHENTICATED"
            )

        if str(receipt["candidate_id"]) != str(candidate_id):
            return (
                "UNAUTHENTICATED_RECEIPT",
                receipt,
                None,
                None,
                f"EVIDENCE_IDENTITY_MISMATCH: Receipt candidate_id '{receipt['candidate_id']}' != expected '{candidate_id}'",
                receipt_collected,
                "UNAUTHENTICATED"
            )

        if expected_group_id is not None and str(receipt["group_id"]) != str(expected_group_id):
            return (
                "UNAUTHENTICATED_RECEIPT",
                receipt,
                None,
                None,
                f"CONTRACT_GROUP_MISMATCH: Receipt group_id '{receipt['group_id']}' != expected '{expected_group_id}'",
                receipt_collected,
                "UNAUTHENTICATED"
            )

        if expected_cfg_hash is not None and str(receipt.get("configuration_sha256")) != str(expected_cfg_hash):
            return (
                "UNAUTHENTICATED_RECEIPT",
                receipt,
                None,
                None,
                f"CONFIG_HASH_MISMATCH: Receipt configuration_sha256 != expected",
                receipt_collected,
                "UNAUTHENTICATED"
            )

        # Metric value validation
        if receipt["status"] == "SUCCESS":
            m_val = receipt.get("metric_value")
            if (
                m_val is None
                or isinstance(m_val, bool)
                or not isinstance(m_val, (int, float))
                or not (m_val == m_val)
                or abs(m_val) == float("inf")
            ):
                return (
                    "UNAUTHENTICATED_RECEIPT",
                    receipt,
                    None,
                    None,
                    f"NON_FINITE_METRIC: Metric value {m_val} is invalid or non-finite",
                    receipt_collected,
                    "UNAUTHENTICATED"
                )
        else:
            m_val = receipt.get("metric_value")
            if m_val is not None:
                return (
                    "UNAUTHENTICATED_RECEIPT",
                    receipt,
                    None,
                    None,
                    f"NON_NULL_FAILURE_METRIC: Non-success receipt status '{receipt['status']}' must have null metric_value, got {m_val}",
                    receipt_collected,
                    "UNAUTHENTICATED"
                )

        # Worker key syntax validation
        pubkey_hex = str(receipt["worker_pubkey_hex"]).strip().lower()
        sig_hex = str(receipt["worker_signature_hex"]).strip().lower()
        if (
            len(pubkey_hex) != 64
            or len(sig_hex) != 128
            or not all(c in "0123456789abcdef" for c in pubkey_hex)
            or not all(c in "0123456789abcdef" for c in sig_hex)
        ):
            return (
                "UNAUTHENTICATED_RECEIPT",
                receipt,
                None,
                None,
                "INVALID_KEY_SYNTAX: worker_pubkey_hex must be 64 hex chars, worker_signature_hex 128 hex chars",
                receipt_collected,
                "UNAUTHENTICATED"
            )

        # Trusted worker key registry enforcement
        clean_trusted = {k.strip().lower() for k in trusted_worker_pubkeys} if trusted_worker_pubkeys is not None else None
        if clean_trusted is not None and pubkey_hex not in clean_trusted:
            return (
                "UNAUTHENTICATED_RECEIPT",
                receipt,
                None,
                None,
                f"UNAUTHENTICATED_CANDIDATE_REJECTED: Worker key {pubkey_hex} is uncertified",
                receipt_collected,
                "UNAUTHENTICATED"
            )

        # Cryptographic Ed25519 verification over RFC 8785 canonical JSON
        canonical_body = {
            "version": receipt.get("version"),
            "run_id": receipt.get("run_id"),
            "candidate_id": receipt.get("candidate_id"),
            "configuration_sha256": receipt.get("configuration_sha256"),
            "dataset_id": receipt.get("dataset_id"),
            "group_id": receipt.get("group_id"),
            "learner_id": receipt.get("learner_id"),
            "preprocessing_recipe_id": receipt.get("preprocessing_recipe_id"),
            "status": receipt.get("status"),
            "metric_name": receipt.get("metric_name"),
            "metric_value": receipt.get("metric_value")
        }
        try:
            body_bytes = rfc8785.dumps(canonical_body)
            pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))
            pk.verify(bytes.fromhex(sig_hex), body_bytes)
        except Exception as e:
            return (
                "UNAUTHENTICATED_RECEIPT",
                receipt,
                None,
                None,
                f"UNAUTHENTICATED_CANDIDATE_REJECTED: Worker signature verification failed: {e}",
                receipt_collected,
                "UNAUTHENTICATED"
            )

        # Safely lock receipt to mode 0400 in locked_receipts directory
        locked_dir = os.path.realpath(os.path.abspath(os.path.join(self.base_runtime_dir, "locked_receipts")))
        base_resolved = os.path.realpath(os.path.abspath(self.base_runtime_dir))
        if not (locked_dir == base_resolved or locked_dir.startswith(base_resolved + os.sep)):
            return "FAILED", None, None, None, f"RUNTIME_DIR_ESCAPED: Locked dir {locked_dir} escapes base", receipt_collected, "SECURITY_VIOLATION"

        os.makedirs(locked_dir, mode=0o700, exist_ok=True)
        locked_receipt_path = os.path.join(locked_dir, f"{sandbox_id}_receipt.json")
        try:
            if os.path.lexists(locked_receipt_path):
                if os.path.islink(locked_receipt_path):
                    os.unlink(locked_receipt_path)
                else:
                    os.chmod(locked_receipt_path, 0o600)
                    os.remove(locked_receipt_path)
            fd = os.open(locked_receipt_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
            with open(fd, "w", encoding="utf-8") as f:
                f.write(raw_receipt)
        except Exception as e:
            return "FAILED", None, None, None, f"RECEIPT_LOCK_ERROR: Failed to write locked receipt: {e}", receipt_collected, "LOCK_ERROR"

        # Strict validation against authoritative run contract when bound
        if self._bound_contract is not None:
            if candidate_id not in self._committed_grid:
                return (
                    "UNAUTHENTICATED_RECEIPT",
                    receipt,
                    None,
                    None,
                    f"UNCOMMITTED_CANDIDATE_REJECTED: Candidate '{candidate_id}' is not in committed contract grid",
                    receipt_collected,
                    "UNAUTHENTICATED"
                )
            committed_cfg = self._committed_grid[candidate_id]
            if receipt.get("configuration_sha256") != committed_cfg:
                return (
                    "UNAUTHENTICATED_RECEIPT",
                    receipt,
                    None,
                    None,
                    f"CONFIG_HASH_MISMATCH: Configuration hash '{receipt.get('configuration_sha256')}' != committed '{committed_cfg}'",
                    receipt_collected,
                    "UNAUTHENTICATED"
                )
            if self._bound_contract.get("group_id") and receipt.get("group_id") != self._bound_contract.get("group_id"):
                return (
                    "UNAUTHENTICATED_RECEIPT",
                    receipt,
                    None,
                    None,
                    f"CONTRACT_GROUP_MISMATCH: Group '{receipt.get('group_id')}' != committed '{self._bound_contract.get('group_id')}'",
                    receipt_collected,
                    "UNAUTHENTICATED"
                )
            if self._bound_contract.get("dataset_id") and receipt.get("dataset_id") != self._bound_contract.get("dataset_id"):
                return (
                    "UNAUTHENTICATED_RECEIPT",
                    receipt,
                    None,
                    None,
                    f"CONTRACT_DATASET_MISMATCH: Dataset '{receipt.get('dataset_id')}' != committed '{self._bound_contract.get('dataset_id')}'",
                    receipt_collected,
                    "UNAUTHENTICATED"
                )
            if self._bound_contract.get("learner_id") and receipt.get("learner_id") != self._bound_contract.get("learner_id"):
                return (
                    "UNAUTHENTICATED_RECEIPT",
                    receipt,
                    None,
                    None,
                    f"CONTRACT_LEARNER_MISMATCH: Learner '{receipt.get('learner_id')}' != committed '{self._bound_contract.get('learner_id')}'",
                    receipt_collected,
                    "UNAUTHENTICATED"
                )
            if self._bound_contract.get("preprocessing_recipe_id") and receipt.get("preprocessing_recipe_id") != self._bound_contract.get("preprocessing_recipe_id"):
                return (
                    "UNAUTHENTICATED_RECEIPT",
                    receipt,
                    None,
                    None,
                    f"CONTRACT_RECIPE_MISMATCH: Recipe '{receipt.get('preprocessing_recipe_id')}' != committed '{self._bound_contract.get('preprocessing_recipe_id')}'",
                    receipt_collected,
                    "UNAUTHENTICATED"
                )
            if self._bound_contract.get("metric_name") and receipt.get("metric_name") != self._bound_contract.get("metric_name"):
                return (
                    "UNAUTHENTICATED_RECEIPT",
                    receipt,
                    None,
                    None,
                    f"CONTRACT_METRIC_NAME_MISMATCH: Metric '{receipt.get('metric_name')}' != committed '{self._bound_contract.get('metric_name')}'",
                    receipt_collected,
                    "UNAUTHENTICATED"
                )
            if pubkey_hex not in self._science_trusted_worker_keys:
                return (
                    "UNAUTHENTICATED_RECEIPT",
                    receipt,
                    None,
                    None,
                    f"UNAUTHENTICATED_CANDIDATE_REJECTED: Worker key {pubkey_hex} is not in authoritative contract",
                    receipt_collected,
                    "UNAUTHENTICATED"
                )

        # Determine evidence status:
        # SCIENCE_AUTHENTICATED strictly requires:
        # 1. Authoritative contract is bound
        # 2. Host client connection is present
        # 3. Durable precommitment was verified against host daemon WAL
        # 4. Host client connection remains alive and re-verifies commitment at admission time via supervisor-owned IPC
        is_science_custody = False
        if (
            self._bound_contract is not None
            and getattr(self, "_durable_precommitment_verified", False) is True
            and getattr(self, "_host_socket_path", None) is not None
        ):
            try:
                sock_path = self._host_socket_path
                # 1. Provenance re-check at admission time
                if getattr(self, "_host_client", None) is not None:
                    if type(self._host_client) is not VixanaHostClient:
                        raise SandboxError("SUBSTITUTED_HOST_CLIENT_REJECTED", "Host client is not an authentic VixanaHostClient")
                    for attr in ("health_ping", "get_run_commitment", "get_active_snapshot", "_call"):
                        if attr in self._host_client.__dict__:
                            raise SandboxError("SUBSTITUTED_HOST_CLIENT_REJECTED", f"Host client method '{attr}' overridden")

                # 2. Re-verify daemon health and authority key via supervisor-owned IPC
                ping = query_authoritative_host_daemon_ipc(sock_path, "HEALTH_PING")
                if str(ping.get("authority_pubkey_hex", "")).strip().lower() != self._pinned_authority_pubkey_hex:
                    raise SandboxError("AUTHORITY_PINNING_MISMATCH", "Daemon key changed at admission time")

                # 3. Re-verify commitment from host daemon WAL via supervisor-owned IPC
                run_id = self._bound_contract.get("run_id")
                recheck = query_authoritative_host_daemon_ipc(sock_path, "GET_RUN_COMMITMENT", {"run_id": run_id})
                if rfc8785.dumps(self._bound_contract) != rfc8785.dumps(recheck):
                    raise SandboxError("HOST_COMMITMENT_CONTRACT_MISMATCH", "Commitment mismatch at admission time")

                # 4. Re-verify active snapshot signature and sealed status at admission time via supervisor-owned IPC
                snap = query_authoritative_host_daemon_ipc(sock_path, "GET_ACTIVE_SNAPSHOT")
                snap_body = snap.get("body", {})
                snap_sig = snap.get("signature_hex", "")
                if not snap_sig or not isinstance(snap_sig, str) or len(snap_sig) != 128:
                    raise SandboxError("INVALID_SNAPSHOT_SIGNATURE", "Unsigned snapshot at admission time")
                if run_id not in snap_body.get("sealed_run_ids", []):
                    raise SandboxError("STALE_OR_UNCOMMITTED_SNAPSHOT_REJECTED", "Run not in active snapshot at admission time")
                pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(self._pinned_authority_pubkey_hex))
                pk.verify(bytes.fromhex(snap_sig), rfc8785.dumps(snap_body))

                snap_epoch = snap_body.get("epoch")
                if type(snap_epoch) is not int or snap_epoch < self._bound_host_epoch:
                    raise SandboxError("STALE_OR_UNCOMMITTED_SNAPSHOT_REJECTED", "Snapshot epoch rolled back at admission")
                self._bound_host_epoch = snap_epoch
                is_science_custody = True
            except Exception:
                # Daemon stopped, communication error, or commitment altered: fail closed
                is_science_custody = False

        # If receipt status is non-success, return failure evidence
        if receipt["status"] != "SUCCESS":
            failure_ev_status = "AUTHENTICATED_FAILURE" if is_science_custody else "WORKER_FAILURE_VALID_SYNTHETIC"
            return (
                receipt["status"],
                receipt,
                None,
                locked_receipt_path,
                f"RECEIPT_NON_SUCCESS: Receipt status indicates non-success: {receipt['status']}",
                receipt_collected,
                failure_ev_status
            )

        # Inspect model parameters if present
        model_artifact = None
        try:
            model_stat = os.lstat(output_model_path)
        except (FileNotFoundError, OSError):
            model_stat = None

        if model_stat is not None:
            if stat.S_ISLNK(model_stat.st_mode):
                return "FAILED", None, None, None, "SECURITY_ALERT: model_parameters.json is a symbolic link. Rejected.", receipt_collected, "SECURITY_VIOLATION"
            if not stat.S_ISREG(model_stat.st_mode):
                return "FAILED", None, None, None, "SECURITY_ALERT: model_parameters.json is not a regular file. Rejected.", receipt_collected, "SECURITY_VIOLATION"
            if model_stat.st_size > max_model_bytes:
                return "FAILED", None, None, None, f"ARTIFACT_SIZE_LIMIT_EXCEEDED: model_parameters.json ({model_stat.st_size} bytes) exceeds ceiling ({max_model_bytes} bytes)", receipt_collected, "LIMIT_EXCEEDED"
            try:
                with open(output_model_path, "r", encoding="utf-8") as f:
                    raw_model = f.read(max_model_bytes + 1)
                if len(raw_model.encode("utf-8")) > max_model_bytes:
                    return "FAILED", None, None, None, f"ARTIFACT_SIZE_LIMIT_EXCEEDED: model_parameters.json exceeds ceiling ({max_model_bytes} bytes)", receipt_collected, "LIMIT_EXCEEDED"
                model_artifact = json.loads(raw_model)
                if not isinstance(model_artifact, dict):
                    return "FAILED", None, None, None, "MALFORMED_MODEL_ARTIFACT: model_parameters.json root must be a JSON object", receipt_collected, "MALFORMED_MODEL"
            except json.JSONDecodeError as e:
                return "FAILED", None, None, None, f"MALFORMED_MODEL_ARTIFACT: Invalid JSON in model_parameters.json: {e}", receipt_collected, "MALFORMED_MODEL"
            except Exception as e:
                return "FAILED", None, None, None, f"MODEL_ARTIFACT_READ_ERROR: {e}", receipt_collected, "READ_ERROR"

        success_ev_status = "SCIENCE_AUTHENTICATED" if is_science_custody else "WORKER_SIGNATURE_VALID_SYNTHETIC"
        return "SUCCESS", receipt, model_artifact, locked_receipt_path, "", receipt_collected, success_ev_status

    def _verify_kernel_oom(self, scope_name: str) -> bool:
        """Corroborate kernel OOM from systemd scope Result property."""
        try:
            res = subprocess.run(
                ["systemctl", "--user", "show", f"{scope_name}.scope", "-p", "Result"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=2.0
            )
            if res.returncode == 0 and "Result=oom-kill" in res.stdout:
                return True
        except Exception:
            pass
        return False

    def _cleanup_scope(self, scope_name: str):
        """Clean up scope and reset failed status so no transient units leak."""
        try:
            subprocess.run(
                ["systemctl", "--user", "stop", f"{scope_name}.scope"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5
            )
        except Exception:
            pass
        try:
            subprocess.run(
                ["systemctl", "--user", "reset-failed", f"{scope_name}.scope"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5
            )
        except Exception:
            pass

    def _terminate_process_tree(self, proc: subprocess.Popen, scope_name: Optional[str] = None):
        """Safely kill the entire process group and reap all descendants."""
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, OSError):
            pass
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(timeout=1.0)
        except Exception:
            pass

        if scope_name:
            self._cleanup_scope(scope_name)
