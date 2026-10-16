"""Vixana V6 Isolated Native cgroup v2 Worker Executor with Supervisor Watchdog.

STEP_ID: VIXANA_V6_D1_EMPIRICAL_CV_AND_SELECTION1
Architectural Guarantees:
- Kernel-Enforced Boundaries (Hard Linux Kernel Controls):
  * MemoryMax (e.g. 192 MiB): Hard kernel memory ceiling. Exceeding triggers kernel cgroup OOM killer.
  * MemorySwapMax = 0: Hard kernel swap disablement (zero paging to disk).
  * CPUQuota = 100%: Hard kernel CFS bandwidth throttling (strictly capped to 1.0 CPU core).
  * TasksMax = 16: Hard kernel PID controller ceiling (prevents thread/process fork-bombs).
- Supervisor-Sampled Safeguards (Application-Level Software Watchdogs):
  * Aggregate Memory Watchdog (e.g. 256 MiB): Polling supervisor thread samples supervisor resident
    set size (VmRSS) + worker cgroup memory.current every 50ms. Terminates worker if combined footprint
    exceeds ceiling. This is an application-level watchdog, NOT a hard kernel memory ceiling.
  * Worker Deadline Watchdog (e.g. 15.0s): Application-level wall-clock timeout watchdog.
  * Preflight PSI Safety: Host memory and CPU pressure telemetry sanity checks before worker launch.
- Explicitly sets threading environment variables to prevent multi-threaded thread oversubscription.
- Fails closed on any constraint violation, OOM, timeout, or non-zero exit code.
"""
 
import dataclasses
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import threading
import time
from typing import Any
import uuid

from .canonical import canonical_digest
from .trial_authority import AUTHORIZED_SCOPES, AUTHORIZED_STEP_IDS
from .bounded_improvement_controller import (
    TrustedSupervisorChannel,
    RealTrialAuthorityAdapter,
    SimulatedTrialAuthorityAdapter,
    TrustedSupervisorLaunchRecord,
    TrustedSupervisorCompletionRecord,
    WORKER_RECEIPT_SCHEMA_VERSION,
)

SUPERVISOR_LAUNCH_HANDLE_ENV = "VIXANA_SUPERVISOR_LAUNCH_HANDLE"


def _worker_execution_kind(request: dict[str, Any], response: dict[str, Any]) -> str:
    """Classify only an explicit, matching child outcome, before sealing its receipt."""
    sentinel = bool(request.get("non_fitting_sentinel") or request.get("dry_run"))
    if response.get("status") != "SUCCESS":
        raise RuntimeError("Worker did not report successful completion")
    if sentinel:
        if (response.get("outcome") != "SENTINEL_NON_FITTING_AUTHORIZATION_VERIFIED"
                or response.get("model_fitted") is not False or response.get("model_constructed") is not False):
            raise RuntimeError("Worker sentinel outcome contradicts its request")
        return "NON_FITTING_SENTINEL"
    if (response.get("outcome") != "SUCCESS" or response.get("model_fitted") is not True
            or response.get("model_constructed") is not True):
        raise RuntimeError("Worker response lacks explicit physical-fit completion")
    return "PHYSICAL_FIT"


def _worker_verification_environment(authority_adapter: Any, launch_grant: Any) -> dict[str, str]:
    """Transport distinct verification keys within the trusted process tree.

    The child receives HMAC secrets and is trusted; this is not a boundary against
    malicious worker code or another process with the same OS privileges.
    """
    if type(authority_adapter) not in (RealTrialAuthorityAdapter, SimulatedTrialAuthorityAdapter):
        raise PermissionError("Untrusted worker verification key source")
    token_authority = authority_adapter._authority if type(authority_adapter) is RealTrialAuthorityAdapter else authority_adapter
    token_key = token_authority._secret
    factory = authority_adapter._supervisor_factory
    grant_key = (factory._master_key if factory is not None else authority_adapter._supervisor_master_key).encode("utf-8")
    if not token_key or not grant_key or not launch_grant.verify(grant_key):
        raise PermissionError("Worker launch grant cannot be authenticated by its signing authority")
    return {
        "VIXANA_TRIAL_AUTHORITY_KEY_HEX": token_key.hex(),
        "VIXANA_SUPERVISOR_GRANT_KEY_HEX": grant_key.hex(),
    }


def check_host_safety_invariants(
    min_avail_mib: int = 1024,
    max_psi: float = 25.0,
    require_psi: bool = True,
) -> dict[str, Any]:
    """Checks host free-memory floor and PSI ceilings before worker launch.

    Fails closed if host MemAvailable is below floor, or if PSI exceeds max_psi.
    When require_psi=True (mandatory PSI telemetry), missing or unreadable PSI
    data raises RuntimeError rather than silently falling back to 0.0.
    """
    free_mib = 0
    avail_mib = 0
    with open("/proc/meminfo", "r") as f:
        for line in f:
            if line.startswith("MemFree:"):
                free_mib = int(line.split()[1]) // 1024
            elif line.startswith("MemAvailable:"):
                avail_mib = int(line.split()[1]) // 1024

    host_mem_ok = avail_mib >= min_avail_mib
    if not host_mem_ok:
        raise RuntimeError(
            f"Preflight host safety abort: MemAvailable {avail_mib} MiB is below the {min_avail_mib} MiB floor"
        )

    def get_psi(path: str) -> float:
        try:
            with open(path, "r") as f:
                for line in f:
                    if line.startswith("some"):
                        match = re.search(r"avg10=([0-9.]+)", line)
                        if match:
                            return float(match.group(1))
        except Exception as exc:
            if require_psi:
                raise RuntimeError(
                    f"Preflight host safety abort: PSI telemetry mandatory but unreadable from {path}: {exc}"
                ) from exc
            return 0.0

        if require_psi:
            raise RuntimeError(
                f"Preflight host safety abort: PSI telemetry mandatory but malformed or missing avg10 in {path}"
            )
        return 0.0

    mem_psi = get_psi("/proc/pressure/memory")
    cpu_psi = get_psi("/proc/pressure/cpu")

    psi_ok = mem_psi <= max_psi and cpu_psi <= max_psi
    if not psi_ok:
        raise RuntimeError(
            f"Preflight host safety abort: PSI ceiling exceeded (mem_psi={mem_psi}, cpu_psi={cpu_psi}, ceiling={max_psi})"
        )

    return {
        "mem_available_mib": avail_mib,
        "mem_free_mib": free_mib,
        "memory_psi_avg10": mem_psi,
        "cpu_psi_avg10": cpu_psi,
        "host_safety_verified": True,
        "psi_telemetry_mandatory": require_psi,
    }


def get_process_rss_bytes() -> int:
    """Reads accurate resident set size (VmRSS) from /proc/self/status."""
    try:
        with open("/proc/self/status", "r") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except Exception:
        pass
    try:
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    except Exception:
        return 16 * 1024 * 1024


def find_user_scope_cgroup(unit_name: str) -> Path | None:
    """Discovers the cgroup v2 directory for a systemd user transient scope."""
    uid = os.getuid()
    primary = Path(
        f"/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/{unit_name}"
    )
    if primary.exists():
        return primary

    secondary = Path(
        f"/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service/{unit_name}"
    )
    if secondary.exists():
        return secondary

    user_slice = Path(f"/sys/fs/cgroup/user.slice/user-{uid}.slice")
    if user_slice.exists():
        for p in user_slice.rglob(unit_name):
            if p.is_dir():
                return p
    return None


def verify_native_scope_observation(*, scope_path: Path | None,
                                    worker_peak_bytes: int,
                                    worker_pids_peak: int,
                                    memory_events: dict[str, int],
                                    cpu_stat: dict[str, int]) -> None:
    """Refuse to seal a native receipt when kernel scope evidence was not observed.

    This is a receipt gate, not a substitute for systemd's pre-exec limit setup.
    Test seams use separate simulated evidence and never satisfy native custody.
    """
    if (scope_path is None or worker_peak_bytes <= 0 or worker_pids_peak <= 0
            or not memory_events or not cpu_stat):
        raise RuntimeError("Native worker scope telemetry missing; physical completion cannot be verified")
    if memory_events.get("oom", 0) or memory_events.get("oom_kill", 0):
        raise RuntimeError("Native worker scope reported OOM; physical completion cannot be verified")


def _cleanup_worker(proc: Any, unit_name: str, *, native: bool) -> None:
    """Best-effort bounded teardown; success is not proof of kernel containment.

    Stop the scope as well as its launcher. A failed journal append must never
    leave the executor believing it owns no process. Do not synthesize completion
    evidence when teardown or recording fails; recovery retains unknown status.
    """
    if native:
        try:
            subprocess.run(["systemctl", "--user", "kill", "--signal=SIGKILL", unit_name],
                           capture_output=True, timeout=1.0)
        except Exception:
            pass
    try:
        proc.terminate()
    except Exception:
        pass
    try:
        proc.communicate(timeout=1.0)
        return
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.communicate(timeout=1.0)
    except Exception:
        pass


def execute_native_worker_in_cgroup(
    *,
    unit_name: str,
    request_path: Path | str,
    response_path: Path | str,
    repo_root: Path | str,
    memory_max_bytes: int = 192 * 1024 * 1024,
    aggregate_ceiling_bytes: int = 256 * 1024 * 1024,
    deadline_seconds: float = 15.0,
    tasks_max: int = 16,
    cpu_quota: str = "100%",
    thread_limit: int = 1,
    isolated_supervisor: bool = True,
    expected_worker_request_digest: str | None = None,
    token_id: str | None = None,
    candidate_digest: str | None = None,
    fold_idx: int | None = None,
    binding_digest: str | None = None,
    supervisor_channel: Any | None = None,
    authority_adapter: Any | None = None,
    supervisor_origin: str = "vixana.v6.cgroup-executor",
    popen_factory: Any | None = None,
    worker_module: str = "backend.automl.v6.modeling_worker_child",
    cancellation_event: Any | None = None,
    stage2_signing_key: Any | None = None,
) -> dict[str, Any]:
    """Launches modeling_worker_child under systemd-run with active supervisor watchdog."""
    for name, value, ceiling in (
        ("memory_max_bytes", memory_max_bytes, 192 * 1024 * 1024),
        ("aggregate_ceiling_bytes", aggregate_ceiling_bytes, 256 * 1024 * 1024),
        ("tasks_max", tasks_max, 16),
        ("thread_limit", thread_limit, 1),
    ):
        if type(value) is not int or not 0 < value <= ceiling:
            raise PermissionError(f"Invalid resource limit {name}: expected positive integer <= {ceiling}")
    if (type(deadline_seconds) not in (int, float) or not math.isfinite(deadline_seconds)
            or not 0 < deadline_seconds <= 15.0):
        raise PermissionError("Invalid resource deadline: expected finite value in (0, 15]")
    if aggregate_ceiling_bytes < memory_max_bytes:
        raise PermissionError("Invalid resource limits: aggregate ceiling below worker ceiling")
    if (not isinstance(cpu_quota, str) or re.fullmatch(r"[0-9]+(?:\.[0-9]+)?%", cpu_quota) is None
            or not 0 < float(cpu_quota[:-1]) <= 100):
        raise PermissionError("Invalid resource CPU quota: expected percentage in (0, 100]")

    repo_path = Path(repo_root).resolve()
    req_path = Path(request_path).resolve()
    resp_path = Path(response_path).resolve()

    # Pre-launch cryptographic request integrity verification
    if not req_path.exists():
        raise RuntimeError(f"Worker request file does not exist: {req_path}")
    with open(req_path, "r", encoding="utf-8") as f:
        req_data = json.load(f)
    req_digest = req_data.get("worker_request_digest")
    if not req_digest:
        raise RuntimeError("Worker request file missing mandatory worker_request_digest")
    computed_req_digest = canonical_digest({k: v for k, v in req_data.items() if k not in ("worker_request_digest", "authorization_token")})
    if computed_req_digest != req_digest:
        raise RuntimeError(
            f"Pre-launch request digest tampering detected: expected {req_digest}, computed {computed_req_digest}"
        )
    permitted_modules = {
        "backend.automl.v6.modeling_worker_child",
        "backend.automl.v6.stage2_worker_child",
    }
    if worker_module not in permitted_modules:
        raise PermissionError("Unknown native worker module")
    if worker_module.endswith("stage2_worker_child"):
        from .stage2_execution_contract import Stage2ExecutionPlan, validate_frozen_native_qualification_plan
        plan = Stage2ExecutionPlan.from_dict(req_data["stage2_plan"])
        validate_frozen_native_qualification_plan(plan)
        if req_data.get("stage2_plan_digest") != plan.digest:
            raise PermissionError("Stage 2 plan digest mismatch before spawn")
        if (req_data.get("candidate_digest") != plan.candidate_digest
                or req_data.get("fold_idx") != plan.fold_idx):
            raise PermissionError("Stage 2 request candidate/fold mismatch before spawn")
    elif "stage2_plan" in req_data:
        raise PermissionError("Stage 2 plan cannot be sent to the legacy worker")
    if expected_worker_request_digest and expected_worker_request_digest != req_digest:
        raise RuntimeError(
            f"Pre-launch token request digest mismatch: expected {expected_worker_request_digest}, request had {req_digest}"
        )

    # FAIL-BEFORE-SPAWN TRUST BOUNDARY (Gate B):
    # 1. TrustedSupervisorChannel Mandatory
    eff_channel = supervisor_channel
    if eff_channel is None:
        raise PermissionError(
            "Untrusted native worker execution: missing TrustedSupervisorChannel capability. "
            "Executor cannot self-certify."
        )

    # 2. Authority Adapter Mandatory
    if authority_adapter is None:
        raise PermissionError(
            "Untrusted native worker execution: missing authority_adapter. "
            "Executor requires an active trusted authority before process launch."
        )

    # Concrete internal ownership check prevents accidental duck-typed substitution.
    # This is not isolation against hostile code in the same Python interpreter.
    if type(authority_adapter) not in (RealTrialAuthorityAdapter, SimulatedTrialAuthorityAdapter):
        raise PermissionError("Executor requires a trusted concrete authority adapter")
    if type(authority_adapter) is RealTrialAuthorityAdapter:
        from .trial_authority import SyntheticTrialAuthority
        if type(authority_adapter._authority) is not SyntheticTrialAuthority:
            raise PermissionError("Production adapter requires the concrete trial authority")
    if authority_adapter.is_test_authority and popen_factory is None:
        raise PermissionError("Test authority cannot dispatch a native process")

    if not hasattr(authority_adapter, "is_valid_supervisor_channel") or not authority_adapter.is_valid_supervisor_channel(eff_channel):
        raise PermissionError(
            f"Untrusted native worker execution: supervisor channel {getattr(eff_channel, 'channel_id', 'UNKNOWN')} "
            f"failed origin authenticity verification against authority. Evaluators/executors cannot self-certify."
        )
    supervisor_origin = eff_channel.supervisor_origin

    # 3. Authorization Token Mandatory (Cannot fall through)
    auth_tok = req_data.get("authorization_token")
    if not auth_tok or not isinstance(auth_tok, dict):
        raise PermissionError(
            "Untrusted native worker execution: missing mandatory authorization_token in request file before launch. "
            "Unauthenticated worker requests cannot be dispatched."
        )

    # 4. Mandatory Token Fields
    for req_f in (
        "token_id",
        "step_id",
        "scope",
        "signature",
        "candidate_digest",
        "worker_request_digest",
        "expires_at",
    ):
        if not auth_tok.get(req_f):
            raise PermissionError(f"Authorization token missing mandatory permit field {req_f!r} before launch.")

    # 5. Cryptographic Permit Signature Verification (mandatory, no fallback)
    if not hasattr(authority_adapter, "verify_token") or not authority_adapter.verify_token(auth_tok):
        raise PermissionError(
            f"Pre-launch token cryptographic verification failed: signature {auth_tok.get('signature')!r} "
            f"is invalid or forged for token {auth_tok.get('token_id')!r}."
        )


    # 6. Permit Expiry Check
    token_expiry = float(auth_tok.get("expires_at", 0.0))
    if time.time() > token_expiry:
        raise PermissionError(
            f"Pre-launch token expired: token {auth_tok.get('token_id')!r} expired at {token_expiry} (now {time.time()})."
        )

    # 7. Scope & Step Allowlist Check
    if auth_tok["scope"] not in AUTHORIZED_SCOPES:
        raise PermissionError(f"Pre-launch token scope violation: {auth_tok['scope']!r} not in {AUTHORIZED_SCOPES}")
    if auth_tok["step_id"] not in AUTHORIZED_STEP_IDS:
        raise PermissionError(f"Pre-launch token step violation: {auth_tok['step_id']!r} not in {AUTHORIZED_STEP_IDS}")

    # 7b. Approved Resource Limits Verification (Gate B)
    MAX_PERMITTED_WORKER_MEMORY = 192 * 1024 * 1024
    MAX_PERMITTED_AGGREGATE_MEMORY = 256 * 1024 * 1024
    MAX_PERMITTED_DEADLINE = 15.0

    if memory_max_bytes > MAX_PERMITTED_WORKER_MEMORY:
        raise PermissionError(
            f"Pre-launch resource limit violation: memory_max_bytes {memory_max_bytes} exceeds approved ceiling {MAX_PERMITTED_WORKER_MEMORY}"
        )
    if aggregate_ceiling_bytes > MAX_PERMITTED_AGGREGATE_MEMORY:
        raise PermissionError(
            f"Pre-launch resource limit violation: aggregate_ceiling_bytes {aggregate_ceiling_bytes} exceeds approved ceiling {MAX_PERMITTED_AGGREGATE_MEMORY}"
        )
    if deadline_seconds > MAX_PERMITTED_DEADLINE:
        raise PermissionError(
            f"Pre-launch resource limit violation: deadline_seconds {deadline_seconds} exceeds approved ceiling {MAX_PERMITTED_DEADLINE}"
        )
    if "max_worker_memory_bytes" in auth_tok and memory_max_bytes > int(auth_tok["max_worker_memory_bytes"]):
        raise PermissionError(
            f"Pre-launch resource limit violation: memory_max_bytes {memory_max_bytes} exceeds token limit {auth_tok['max_worker_memory_bytes']}"
        )
    if "aggregate_memory_ceiling_bytes" in auth_tok and aggregate_ceiling_bytes > int(auth_tok["aggregate_memory_ceiling_bytes"]):
        raise PermissionError(
            f"Pre-launch resource limit violation: aggregate_ceiling_bytes {aggregate_ceiling_bytes} exceeds token limit {auth_tok['aggregate_memory_ceiling_bytes']}"
        )
    if "deadline_seconds" in auth_tok and deadline_seconds > float(auth_tok["deadline_seconds"]):
        raise PermissionError(
            f"Pre-launch resource limit violation: deadline_seconds {deadline_seconds} exceeds token limit {auth_tok['deadline_seconds']}"
        )

    # 8. Request Digest Alignment
    if auth_tok["worker_request_digest"] != req_digest:
        raise PermissionError(
            f"Pre-launch token worker_request_digest mismatch against request payload: "
            f"token={auth_tok['worker_request_digest']!r}, request={req_digest!r}"
        )

    # 9. Candidate / Proposal Digest Alignment
    valid_cands = (req_data.get("candidate_digest"), req_data.get("proposal_digest"))
    if auth_tok["candidate_digest"] not in valid_cands:
        raise PermissionError(
            f"Pre-launch token candidate digest mismatch: token={auth_tok['candidate_digest']!r}, "
            f"request candidate={req_data.get('candidate_digest')!r}, proposal={req_data.get('proposal_digest')!r}"
        )

    # 10. Fold Index Alignment
    if int(auth_tok.get("fold_idx", 0)) != int(req_data.get("fold_idx", 0)):
        raise PermissionError(
            f"Pre-launch token fold_idx mismatch: token={auth_tok.get('fold_idx')}, request={req_data.get('fold_idx')}"
        )

    # 11. Pre-launch Execution Identity Binding Verification
    eff_cand_lookup = req_data.get("proposal_digest") or req_data.get("candidate_digest")
    if hasattr(authority_adapter, "get_execution_binding_for_proposal"):
        binding = authority_adapter.get_execution_binding_for_proposal(str(eff_cand_lookup), int(req_data.get("fold_idx", 0)))
        if binding is None and hasattr(authority_adapter, "get_execution_binding"):
            binding = authority_adapter.get_execution_binding(str(binding_digest or req_data.get("binding_digest", "")))
        if binding is None:
            raise PermissionError(
                f"Pre-launch execution binding missing for candidate {eff_cand_lookup!r} fold {req_data.get('fold_idx', 0)}."
            )
        binding.verify()
        if req_data.get("proposal_digest") and binding.proposal_digest != req_data.get("proposal_digest"):
            raise PermissionError(
                f"Pre-launch execution binding proposal_digest mismatch: binding={binding.proposal_digest!r}, "
                f"request={req_data.get('proposal_digest')!r}"
            )
        if req_data.get("candidate_digest") and binding.executable_candidate_digest != req_data.get("candidate_digest"):
            raise PermissionError(
                f"Pre-launch execution binding candidate_digest mismatch: binding={binding.executable_candidate_digest!r}, "
                f"request={req_data.get('candidate_digest')!r}"
            )

    # 11b. Consumed-Token Status Verification (Gate B: token must be validated and consumed)
    if not hasattr(authority_adapter, "is_token_consumed") or not authority_adapter.is_token_consumed(auth_tok["token_id"]):
        raise PermissionError(
            f"Pre-launch token status verification failed: token {auth_tok.get('token_id')!r} is unconsumed or missing valid consumed status in authority records."
        )

    # 12. Testing Seam Authorization Gate (Gate B)
    is_test_auth = getattr(authority_adapter, "is_test_authority", False)
    if popen_factory is not None and not is_test_auth:
        raise PermissionError(
            "Untrusted testing seam invocation: popen_factory is permitted ONLY under explicit non-fitting test authority."
        )

    # 13. Pre-launch host safety and PSI telemetry verification (Unconditional - never bypassed by popen_factory)
    check_host_safety_invariants(require_psi=True)

    eff_token_id = str(token_id or auth_tok["token_id"])
    eff_cand_digest = str(candidate_digest or req_data.get("candidate_digest", ""))
    eff_fold_idx = int(fold_idx if fold_idx is not None else req_data.get("fold_idx", 0))
    eff_binding_digest = str(binding_digest or req_data.get("binding_digest", ""))

    if isolated_supervisor and authority_adapter is None and popen_factory is None and get_process_rss_bytes() > 64 * 1024 * 1024:
        result_path = req_path.parent / f"cgroup_exec_res_{uuid.uuid4().hex[:8]}.json"
        cmd = [
            sys.executable,
            "-m",
            "backend.automl.v6.cgroup_executor",
            "--unit-name",
            unit_name,
            "--request-path",
            str(req_path),
            "--response-path",
            str(resp_path),
            "--result-path",
            str(result_path),
            "--repo-root",
            str(repo_path),
            "--memory-max-bytes",
            str(memory_max_bytes),
            "--aggregate-ceiling-bytes",
            str(aggregate_ceiling_bytes),
            "--deadline-seconds",
            str(deadline_seconds),
            "--tasks-max",
            str(tasks_max),
            "--cpu-quota",
            str(cpu_quota),
            "--thread-limit",
            str(thread_limit),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(repo_path))
        if proc.returncode != 0:
            err_msg = proc.stderr.strip() or f"Supervisor exited with code {proc.returncode}"
            raise RuntimeError(f"Native worker execution failed: {err_msg}")
        if not result_path.exists():
            raise RuntimeError(f"Supervisor did not write result file: {proc.stderr}")
        with open(result_path, "r", encoding="utf-8") as f:
            return json.load(f)

    cmd = [
        "systemd-run",
        "--user",
        "--scope",
        f"--unit={unit_name}",
        f"--property=MemoryMax={memory_max_bytes}",
        "--property=MemorySwapMax=0",
        f"--property=TasksMax={tasks_max}",
        f"--property=CPUQuota={cpu_quota}",
        "env",
        f"PYTHONPATH={repo_path}",
        "PYTHONNOUSERSITE=1",
        f"OPENBLAS_NUM_THREADS={thread_limit}",
        f"OMP_NUM_THREADS={thread_limit}",
        f"MKL_NUM_THREADS={thread_limit}",
        f"NUMEXPR_NUM_THREADS={thread_limit}",
        f"VECLIB_MAXIMUM_THREADS={thread_limit}",
        f"BLIS_NUM_THREADS={thread_limit}",
        f"JOBLIB_NUM_THREADS={thread_limit}",
        sys.executable,
        "-m",
        worker_module,
        "--request-path",
        str(req_path),
        "--response-path",
        str(resp_path),
    ]

    worker_env = dict(os.environ)
    worker_env["PYTHONPATH"] = str(repo_path)
    worker_env["PYTHONNOUSERSITE"] = "1"
    worker_env["OPENBLAS_NUM_THREADS"] = str(thread_limit)
    worker_env["OMP_NUM_THREADS"] = str(thread_limit)
    worker_env["MKL_NUM_THREADS"] = str(thread_limit)
    worker_env["NUMEXPR_NUM_THREADS"] = str(thread_limit)
    worker_env["VECLIB_MAXIMUM_THREADS"] = str(thread_limit)
    worker_env["BLIS_NUM_THREADS"] = str(thread_limit)
    worker_env["JOBLIB_NUM_THREADS"] = str(thread_limit)
    worker_env["VIXANA_SUPERVISOR_LAUNCH_HANDLE"] = f"launch_{eff_token_id}_{uuid.uuid4().hex[:16]}"
    if hasattr(authority_adapter, "mint_launch_grant"):
        launch_grant = authority_adapter.mint_launch_grant(
            channel=eff_channel,
            token_id=eff_token_id,
            worker_request_digest=req_digest,
            candidate_digest=eff_cand_digest,
            fold_idx=eff_fold_idx,
            unit_name=unit_name,
        )
        worker_env["VIXANA_SUPERVISOR_LAUNCH_GRANT"] = json.dumps(launch_grant.to_dict())

    stage2_gate = None
    if worker_module.endswith("stage2_worker_child"):
        # The Stage 2 child must never inherit token/grant minting secrets.
        # Its one-use supervisor gate is unconfigured in this dormant source.
        if popen_factory is not None or is_test_auth:
            raise PermissionError("Stage 2 native launch cannot use a simulated authority or process")
        from .stage2_supervisor_gate import OneUsePrefitGate, STAGE2_PUBLIC_KEY_HEX
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        if launch_grant is None:
            raise PermissionError("Stage 2 supervisor launch grant missing")
        factory = authority_adapter._supervisor_factory
        grant_key = factory._master_key.encode("utf-8")
        if not launch_grant.verify(grant_key):
            raise PermissionError("Stage 2 supervisor grant authentication failed")
        if (not isinstance(stage2_signing_key, Ed25519PrivateKey)
                or stage2_signing_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
                != STAGE2_PUBLIC_KEY_HEX):
            raise PermissionError("Stage 2 supervisor-only signing key is absent or not pinned")
        gate_path = req_path.parent / f"stage2-gate-{uuid.uuid4().hex[:12]}.sock"
        stage2_gate = OneUsePrefitGate(
            socket_path=gate_path, key=stage2_signing_key, request_digest=req_digest,
            token_id=eff_token_id, grant_digest=canonical_digest(launch_grant.to_dict()),
            unit_name=unit_name, memory_max_bytes=memory_max_bytes,
            tasks_max=tasks_max, cpu_quota=cpu_quota,
            timeout_seconds=min(15.0, deadline_seconds),
        )
        stage2_gate.start()
        for secret_name in ("VIXANA_TRIAL_AUTHORITY_KEY_HEX", "VIXANA_SUPERVISOR_GRANT_KEY_HEX"):
            worker_env.pop(secret_name, None)
        worker_env["VIXANA_STAGE2_PREFIT_GATE_SOCKET"] = str(gate_path)
    else:
        worker_env.update(_worker_verification_environment(authority_adapter, launch_grant))

    t0 = time.perf_counter()
    telemetry_samples: list[dict[str, Any]] = []
    stop_reason = "COMPLETED_NORMAL"
    stop_event = threading.Event()
    cgroup_dir_observed: Path | None = None
    cgroup_events_observed: dict[str, int] = {}
    cgroup_cpu_stat_observed: dict[str, int] = {}
    max_worker_mem_seen = 0
    max_aggregate_mem_seen = 0
    max_worker_pids_seen = 0
    prefit_observation: dict[str, Any] | None = None

    try:
        if popen_factory is not None:
            proc = popen_factory(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, cwd=str(repo_path), env=worker_env,
            )
        else:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, cwd=str(repo_path), env=worker_env,
            )
    except BaseException:
        if stage2_gate is not None:
            stage2_gate.close()
        raise

    try:
        launched_at = time.time()
        exec_id = f"exec_{eff_token_id or uuid.uuid4().hex[:12]}_{int(launched_at * 1000)}"

        launch_rec: TrustedSupervisorLaunchRecord | None = None
        if authority_adapter is not None and eff_channel is not None:
            launch_rec = TrustedSupervisorLaunchRecord(
                execution_id=exec_id,
                supervisor_origin=supervisor_origin,
                token_id=eff_token_id,
                candidate_digest=eff_cand_digest,
                fold_idx=eff_fold_idx,
                worker_request_digest=req_digest,
                binding_digest=eff_binding_digest,
                unit_name=unit_name,
                launched_at_utc=launched_at,
            )
            authority_adapter.record_supervisor_launch(launch_rec, channel=eff_channel)
            authority_adapter.record_worker_launch(
                token_id=eff_token_id,
                candidate_digest=eff_cand_digest,
                fold_idx=eff_fold_idx,
                worker_request_digest=req_digest,
                launch_event={
                    "execution_id": exec_id,
                    "token_id": eff_token_id,
                    "candidate_digest": eff_cand_digest,
                    "fold_idx": eff_fold_idx,
                    "worker_request_digest": req_digest,
                    "binding_digest": eff_binding_digest,
                    "unit_name": unit_name,
                    "launched_at_utc": launched_at,
                    "supervisor_origin": supervisor_origin,
                },
                binding_digest=eff_binding_digest,
                proposal_digest=eff_cand_digest,
            )
        if stage2_gate is not None:
            stage2_gate.arm()

        def supervisor_watchdog_loop() -> None:
            nonlocal stop_reason, cgroup_dir_observed
            nonlocal cgroup_events_observed, cgroup_cpu_stat_observed
            nonlocal max_worker_mem_seen, max_aggregate_mem_seen, max_worker_pids_seen

            while not stop_event.is_set():
                t_now = time.perf_counter()
                elapsed = t_now - t0

                if cancellation_event is not None and cancellation_event.is_set():
                    stop_reason = "CANCELLED_BY_SUPERVISOR"
                    stop_event.set()
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    break

                controller_rss = get_process_rss_bytes()

                if cgroup_dir_observed is None or not cgroup_dir_observed.exists():
                    cgroup_dir_observed = find_user_scope_cgroup(unit_name)

                worker_current = 0
                worker_peak = 0
                worker_pids = 0

                if cgroup_dir_observed and cgroup_dir_observed.exists():
                    try:
                        curr_file = cgroup_dir_observed / "memory.current"
                        if curr_file.exists():
                            worker_current = int(curr_file.read_text().strip())
                    except Exception:
                        pass
                    try:
                        peak_file = cgroup_dir_observed / "memory.peak"
                        if peak_file.exists():
                            worker_peak = int(peak_file.read_text().strip())
                    except Exception:
                        pass
                    try:
                        pids_file = cgroup_dir_observed / "pids.current"
                        if pids_file.exists():
                            worker_pids = int(pids_file.read_text().strip())
                    except Exception:
                        pass
                    try:
                        events_file = cgroup_dir_observed / "memory.events"
                        if events_file.exists():
                            for line in events_file.read_text().splitlines():
                                parts = line.split()
                                if len(parts) >= 2:
                                    cgroup_events_observed[parts[0]] = int(parts[1])
                    except Exception:
                        pass
                    try:
                        cpu_file = cgroup_dir_observed / "cpu.stat"
                        if cpu_file.exists():
                            for line in cpu_file.read_text().splitlines():
                                parts = line.split()
                                if len(parts) >= 2:
                                    cgroup_cpu_stat_observed[parts[0]] = int(parts[1])
                    except Exception:
                        pass

                if worker_current > max_worker_mem_seen:
                    max_worker_mem_seen = worker_current
                if worker_peak > max_worker_mem_seen:
                    max_worker_mem_seen = worker_peak
                if worker_pids > max_worker_pids_seen:
                    max_worker_pids_seen = worker_pids

                aggregate_mem = controller_rss + worker_current
                if aggregate_mem > max_aggregate_mem_seen:
                    max_aggregate_mem_seen = aggregate_mem

                telemetry_samples.append({
                    "time_offset_sec": round(elapsed, 4),
                    "worker_mem_current_bytes": worker_current,
                    "worker_mem_peak_bytes": worker_peak,
                    "worker_pids": worker_pids,
                    "controller_rss_bytes": controller_rss,
                    "aggregate_mem_bytes": aggregate_mem,
                })

                # Check aggregate limit enforcement
                if popen_factory is None and aggregate_mem > aggregate_ceiling_bytes:
                    stop_reason = "AGGREGATE_OOM_ENFORCED"
                    stop_event.set()
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    break

                # Check deadline watchdog
                if elapsed > deadline_seconds:
                    stop_reason = "DEADLINE_EXCEEDED"
                    stop_event.set()
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    break

                time.sleep(0.05)

        watchdog_thread = threading.Thread(target=supervisor_watchdog_loop, daemon=True)
        watchdog_thread.start()

        try:
            stdout_raw, stderr_raw = proc.communicate(timeout=deadline_seconds + 2.0)
        except subprocess.TimeoutExpired:
            stop_reason = "SUBPROCESS_COMMUNICATE_TIMEOUT"
            _cleanup_worker(proc, unit_name, native=popen_factory is None)
            raise RuntimeError("Worker exceeded bounded communication deadline")
        finally:
            stop_event.set()
            watchdog_thread.join(timeout=1.0)

        if stage2_gate is not None:
            prefit_observation = stage2_gate.finish()
            cgroup_dir_observed = Path(prefit_observation["scope_path"])

        t_end = time.perf_counter()
        wall_clock = t_end - t0
        exit_code = proc.returncode

        if exit_code != 0:
            eff_stop_reason = stop_reason if stop_reason != "COMPLETED_NORMAL" else "WORKER_NONZERO_EXIT"
            if authority_adapter is not None and eff_channel is not None:
                comp_rec = TrustedSupervisorCompletionRecord(
                    execution_id=exec_id,
                    supervisor_origin=supervisor_origin,
                    token_id=eff_token_id,
                    candidate_digest=eff_cand_digest,
                    fold_idx=eff_fold_idx,
                    worker_request_digest=req_digest,
                    binding_digest=eff_binding_digest,
                    exit_code=int(exit_code),
                    stop_reason=eff_stop_reason,
                    wall_clock_seconds=round(wall_clock, 6),
                    worker_peak_bytes=int(max_worker_mem_seen),
                    prediction_artifact_path="",
                    prediction_artifact_hash="",
                    worker_receipt_digest="",
                    worker_receipt={"exit_code": int(exit_code), "stop_reason": stop_reason},
                    completed_at_utc=round(time.time(), 6),
                )
                authority_adapter.record_supervisor_completion(comp_rec, channel=eff_channel)
            err_msg = stderr_raw.strip() or f"Process exited with code {exit_code}"
            raise RuntimeError(
                f"Native worker execution failed (exit_code={exit_code}, stop_reason={stop_reason}): {err_msg}"
            )

        if popen_factory is None:
            verify_native_scope_observation(
                scope_path=cgroup_dir_observed,
                worker_peak_bytes=max_worker_mem_seen,
                worker_pids_peak=max_worker_pids_seen,
                memory_events=cgroup_events_observed,
                cpu_stat=cgroup_cpu_stat_observed,
            )

        if stop_reason != "COMPLETED_NORMAL":
            raise RuntimeError(f"Worker stopped by supervisor: {stop_reason}")

        if not resp_path.exists():
            raise RuntimeError("Child worker did not produce response payload file")

        with open(resp_path, "r", encoding="utf-8") as f:
            worker_resp = json.load(f)

        execution_kind = _worker_execution_kind(req_data, worker_resp)
        if worker_module.endswith("stage2_worker_child"):
            from .stage2_execution_contract import verify_stage2_completion
            stage2_prediction_path = Path(str(worker_resp.get("prediction_artifact_path", "")))
            if stage2_prediction_path.is_symlink() or not stage2_prediction_path.is_file():
                raise RuntimeError("Stage 2 child did not preserve prediction artifact bytes")
            stage2_pred_bytes = stage2_prediction_path.read_bytes()
            stage2_state_path = Path(str(req_data.get("learned_state_artifact_path", "")))
            if stage2_state_path.is_symlink() or not stage2_state_path.is_file():
                raise RuntimeError("Stage 2 child did not preserve learned-state artifact bytes")
            stage2_state_bytes = stage2_state_path.read_bytes()
            verify_stage2_completion(plan, worker_resp.get("stage2_completion", {}),
                                     stage2_pred_bytes, stage2_state_bytes)
            from .prediction_contracts import verify_prediction_payload
            stage2_pred_payload = json.loads(stage2_pred_bytes)
            verify_prediction_payload(
                stage2_pred_payload, y_pred=stage2_pred_payload["y_pred"],
                y_proba=worker_resp.get("predictions"), labels=plan.class_order,
            )

        pred_path_str = (
            worker_resp.get("prediction_artifact_path")
            or worker_resp.get("artifact_path")
            or req_data.get("prediction_artifact_path", "")
            or worker_resp.get("output_artifact_path")
            or req_data.get("output_artifact_path", "")
        )
        if not pred_path_str or not Path(pred_path_str).is_file():
            if (req_path.parent / "eval_predictions.npy").is_file():
                pred_path_str = str(req_path.parent / "eval_predictions.npy")
            elif (resp_path.parent / "eval_predictions.npy").is_file():
                pred_path_str = str(resp_path.parent / "eval_predictions.npy")
            elif not pred_path_str:
                raise RuntimeError("Child worker did not produce prediction_artifact_path or output_artifact_path")

        pred_file = Path(pred_path_str)
        if not pred_file.is_file() or pred_file.is_symlink():
            raise RuntimeError(f"Prediction artifact file {pred_path_str} is missing, not a regular file, or is a symlink")

        with open(pred_file, "rb") as af:
            art_sha = hashlib.sha256(af.read()).hexdigest()

        if not art_sha:
            raise RuntimeError("Failed to compute SHA-256 digest of prediction artifact file")

        art_path_str = str(pred_path_str)

        completed_at = round(time.time(), 6)
        worker_rcpt_payload = {
            "schema_version": WORKER_RECEIPT_SCHEMA_VERSION,
            "execution_kind": execution_kind,
            "model_fitted": execution_kind == "PHYSICAL_FIT",
            "execution_id": exec_id,
            "token_id": eff_token_id,
            "candidate_digest": eff_cand_digest,
            "fold_idx": eff_fold_idx,
            "worker_request_digest": req_digest,
            "binding_digest": eff_binding_digest,
            "exit_code": 0,
            "stop_reason": stop_reason,
            "wall_clock_seconds": round(wall_clock, 6),
            "max_worker_pids": max_worker_pids_seen,
            "worker_peak_bytes": max_worker_mem_seen,
            "worker_peak_mib": round(max_worker_mem_seen / (1024 * 1024), 2),
            "aggregate_peak_bytes": max_aggregate_mem_seen,
            "aggregate_peak_mib": round(max_aggregate_mem_seen / (1024 * 1024), 2),
            "prediction_artifact_path": str(art_path_str),
            "prediction_artifact_hash": str(art_sha),
            "accounting_method": "CGROUP_V2_POLL_AND_MEMORY_CURRENT_PEAK",
            "completed_at_utc": completed_at,
        }
        worker_rcpt_digest = canonical_digest(worker_rcpt_payload)
        worker_rcpt_payload["worker_receipt_digest"] = worker_rcpt_digest

        comp_rec: TrustedSupervisorCompletionRecord | None = None
        if authority_adapter is not None and eff_channel is not None:
            comp_rec = TrustedSupervisorCompletionRecord(
                execution_id=exec_id,
                supervisor_origin=supervisor_origin,
                token_id=eff_token_id,
                candidate_digest=eff_cand_digest,
                fold_idx=eff_fold_idx,
                worker_request_digest=req_digest,
                binding_digest=eff_binding_digest,
                exit_code=0,
                stop_reason=stop_reason,
                wall_clock_seconds=round(wall_clock, 6),
                worker_peak_bytes=int(max_worker_mem_seen),
                prediction_artifact_path=str(art_path_str),
                prediction_artifact_hash=str(art_sha),
                worker_receipt_digest=worker_rcpt_digest,
                worker_receipt=worker_rcpt_payload,
                completed_at_utc=completed_at,
            )
            authority_adapter.record_supervisor_completion(comp_rec, channel=eff_channel)
            authority_adapter.record_worker_receipt(
                worker_receipt_digest=worker_rcpt_digest,
                token_id=eff_token_id,
                candidate_digest=eff_cand_digest,
                fold_idx=eff_fold_idx,
                worker_receipt=worker_rcpt_payload,
                binding_digest=eff_binding_digest,
            )

        return {
            "exit_code": exit_code,
            "stop_reason": stop_reason,
            "wall_clock_seconds": round(wall_clock, 4),
            "max_worker_pids": max_worker_pids_seen,
            "tasks_headroom": tasks_max - max_worker_pids_seen,
            "worker_peak_bytes": max_worker_mem_seen,
            "worker_peak_mib": round(max_worker_mem_seen / (1024 * 1024), 2),
            "worker_headroom_mib": round((memory_max_bytes - max_worker_mem_seen) / (1024 * 1024), 2),
            "aggregate_peak_bytes": max_aggregate_mem_seen,
            "aggregate_peak_mib": round(max_aggregate_mem_seen / (1024 * 1024), 2),
            "aggregate_headroom_mib": round((aggregate_ceiling_bytes - max_aggregate_mem_seen) / (1024 * 1024), 2),
            "cgroup_events": cgroup_events_observed,
            "cgroup_cpu_stat": cgroup_cpu_stat_observed,
            "worker_response": worker_resp,
            "worker_receipt": worker_rcpt_payload,
            "worker_receipt_digest": worker_rcpt_digest,
            "prediction_artifact_path": str(art_path_str),
            "prediction_artifact_hash": str(art_sha),
            "execution_id": exec_id,
            "supervisor_launch_digest": launch_rec.launch_digest if launch_rec else "",
            "supervisor_completion_digest": comp_rec.completion_digest if comp_rec else "",
            "telemetry_samples_count": len(telemetry_samples),
            "stage2_prefit_scope_observation": prefit_observation,
            "stage2_prefit_attestation_path": str(stage2_gate.evidence_path) if stage2_gate else "",
            "stage2_prefit_attestation_sha256": stage2_gate.attestation_sha256 if stage2_gate else "",
        }
    except BaseException:
        stop_event.set()
        _cleanup_worker(proc, unit_name, native=popen_factory is None)
        raise
    finally:
        if stage2_gate is not None:
            stage2_gate.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Standalone lean supervisor for cgroup worker execution")
    parser.add_argument("--unit-name", required=True)
    parser.add_argument("--request-path", required=True)
    parser.add_argument("--response-path", required=True)
    parser.add_argument("--result-path", required=True)
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--memory-max-bytes", type=int, default=192 * 1024 * 1024)
    parser.add_argument("--aggregate-ceiling-bytes", type=int, default=256 * 1024 * 1024)
    parser.add_argument("--deadline-seconds", type=float, default=15.0)
    parser.add_argument("--tasks-max", type=int, default=16)
    parser.add_argument("--cpu-quota", default="100%")
    parser.add_argument("--thread-limit", type=int, default=1)
    args = parser.parse_args()

    exec_result = execute_native_worker_in_cgroup(
        unit_name=args.unit_name,
        request_path=Path(args.request_path),
        response_path=Path(args.response_path),
        repo_root=Path(args.repo_root),
        memory_max_bytes=args.memory_max_bytes,
        aggregate_ceiling_bytes=args.aggregate_ceiling_bytes,
        deadline_seconds=args.deadline_seconds,
        tasks_max=args.tasks_max,
        cpu_quota=args.cpu_quota,
        thread_limit=args.thread_limit,
        isolated_supervisor=False,
    )
    with open(args.result_path, "w", encoding="utf-8") as f:
        json.dump(exec_result, f, indent=2)

