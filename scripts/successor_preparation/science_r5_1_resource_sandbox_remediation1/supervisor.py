"""Launcher and supervisor for Science R5.1 Resource Sandbox Remediation 1.

STEP_ID: VIXANA_V6_CODEX_RESOURCE_SANDBOX_REMEDIATION1

Corrective Fixes:
1. Nonblocking I/O using selectors. Polls stdout/stderr with single absolute deadline
   from launch (including bootstrap). Bounds actual pipe reads and stored buffers.
2. Removes all unused pipe FDs.
3. Does not infer kernel OOM from returncode alone: queries actual cgroup v2
   Result/OOMKills/memory.events/events.local files; reports UNVERIFIED if unproven.
4. Enforces pinned Modeling origin and runtime source identity before BOOTSTRAP_DONE.
5. Captures host vs worker namespace inode evidence (/proc/self/ns/{net,pid}) and mountinfo/statvfs.
6. Handles descendant PIDs emitted by worker; verifies full tree cleanup and cgroup emptiness.
7. Only kills the unique transient scope unit on failure/timeout/cleanup.
"""

from __future__ import annotations

import json
import hashlib
import os
import re
import selectors
import socket
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from scripts.successor_preparation.unified_repo_binding_v1 import (
    EXPECTED_UNIFIED_GIT_HEAD, UNIFIED_REPO_ROOT, verify_science_source_files,
)
from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.contracts import EXPECTED_MODULE_SHA256

from .contracts import (
    ExecutionResult,
    ProbeMode,
    ProbeRequest,
    RemediationOutcome,
    SandboxEvidence,
    SandboxPolicy,
    ScopeEvidence,
)


FIT_PERMIT_DIR = UNIFIED_REPO_ROOT / "artifacts/runtime/guarded_ridge_fit_permits"


def get_host_namespace_inodes() -> Dict[str, str]:
    ns = {}
    for name in ["net", "pid", "ipc", "uts", "mnt", "user"]:
        link_path = f"/proc/self/ns/{name}"
        try:
            ns[name] = os.readlink(link_path)
        except Exception as e:
            ns[name] = f"err:{e}"
    return ns


class ResourceSandboxSupervisor:
    """Orchestrates secure scoped execution and empirical boundary enforcement."""

    def __init__(self, policy: Optional[SandboxPolicy] = None):
        self.policy = policy or SandboxPolicy()
        self.policy.validate()

    def _current_repo_head(self) -> str:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.policy.modeling_path,
            capture_output=True, text=True, timeout=5,
        )
        return result.stdout.strip() if result.returncode == 0 else ""

    def _claim_single_fit(self, request: dict[str, Any], authorization_id: str) -> dict[str, Any]:
        """Verify owner approval and consume the exact subject before child launch."""
        from .ridge_authorization import build_subject, claim_once
        subject = build_subject(request, authorization_id, self.policy)
        claim_once(subject, FIT_PERMIT_DIR, UNIFIED_REPO_ROOT / "artifacts")
        return subject

    def _build_bwrap_command(self, worker_args: list[str]) -> list[str]:
        """Constructs closed-root bwrap argument list with pinned cwd."""
        cmd = [
            "bwrap",
            "--size", str(self.policy.root_tmpfs_bytes), "--tmpfs", "/",
            # Standard root layout symlinks
            "--symlink", "usr/lib", "/lib",
            "--symlink", "usr/lib64", "/lib64",
            "--symlink", "usr/bin", "/bin",
            # Read-only root system and environment
            "--ro-bind", "/usr", "/usr",
            "--ro-bind", "/etc", "/etc",
            "--ro-bind", str(self.policy.python_bin.parent.parent), str(self.policy.python_bin.parent.parent),
            "--ro-bind", str(self.policy.modeling_path), str(self.policy.modeling_path),
            # Isolated proc, net, pid
            "--proc", "/proc",
            "--unshare-net",
            "--unshare-pid",
            # Tiny /dev tmpfs without --dev /dev bypass
            "--size", str(self.policy.dev_tmpfs_bytes), "--tmpfs", "/dev",
            "--dev-bind", "/dev/null", "/dev/null",
            "--dev-bind", "/dev/zero", "/dev/zero",
            "--dev-bind", "/dev/random", "/dev/random",
            "--dev-bind", "/dev/urandom", "/dev/urandom",
            # Dedicated size-limited tmpfs mounts
            "--size", str(self.policy.run_tmpfs_bytes), "--tmpfs", "/run",
            "--size", str(self.policy.tmp_tmpfs_bytes), "--tmpfs", "/tmp",
            # Sanitized environment
            "--clearenv",
            "--setenv", "HOME", "/tmp",
            "--setenv", "TMPDIR", "/tmp",
            "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
            "--setenv", "PYTHONPATH", str(self.policy.modeling_path),
            "--chdir", str(self.policy.modeling_path),
        ]
        cmd.extend(worker_args)
        return cmd

    def _query_scope_property(self, unit_name: str, prop: str) -> Optional[str]:
        try:
            res = subprocess.run(
                ["systemctl", "--user", "show", "-p", prop, unit_name],
                capture_output=True,
                text=True,
                timeout=5.0
            )
            if res.returncode == 0:
                line = res.stdout.strip()
                if "=" in line:
                    return line.split("=", 1)[1]
        except Exception:
            pass
        return None

    def _query_scope_cgroup_props(self, unit_name: str) -> Dict[str, Any]:
        """Queries systemctl properties for memory and OOM results."""
        names = ("ControlGroup", "MemoryCurrent", "MemoryMax", "MemorySwapMax",
                 "MemoryPeak", "Result", "OOMKills", "ActiveState")
        try:
            completed = subprocess.run(
                ["systemctl", "--user", "show", *(arg for name in names for arg in ("-p", name)), unit_name],
                capture_output=True, text=True, timeout=5.0,
            )
            if completed.returncode != 0:
                return {}
            return {key: value for line in completed.stdout.splitlines()
                    if "=" in line for key, value in (line.split("=", 1),)
                    if key in names and value != "[not set]"}
        except Exception:
            return {}

    def _scope_cgroup_path(self, unit_name: str) -> Path:
        relative = self._query_scope_property(unit_name, "ControlGroup")
        if not relative or not relative.startswith("/user.slice/") or ".." in Path(relative).parts:
            raise RuntimeError("Transient scope has no trusted cgroup path")
        path = Path("/sys/fs/cgroup") / relative.lstrip("/")
        if not path.is_dir():
            raise RuntimeError("Transient scope cgroup is unavailable")
        return path

    @staticmethod
    def _read_cgroup_integer(path: Path, filename: str) -> int:
        value = (path / filename).read_text(encoding="ascii").strip()
        if not value.isdigit():
            raise RuntimeError(f"Missing numeric cgroup control: {filename}")
        return int(value)

    @staticmethod
    def _memory_events(path: Path | None) -> dict[str, int]:
        if path is None:
            return {}
        try:
            return {parts[0]: int(parts[1]) for line in (path / "memory.events").read_text().splitlines()
                    if len(parts := line.split()) == 2 and parts[1].isdigit()}
        except OSError:
            return {}

    @staticmethod
    def _read_memory_events_fd(fd: int | None) -> dict[str, int]:
        """Read kernel counters while the keeper holds the scope alive."""
        if fd is None:
            return {}
        try:
            raw = os.pread(fd, 4096, 0).decode("ascii")
            result = {}
            for line in raw.splitlines():
                parts = line.split()
                if len(parts) != 2 or not parts[1].isdigit():
                    return {}
                result[parts[0]] = int(parts[1])
            return result if "oom_kill" in result else {}
        except (OSError, UnicodeError):
            return {}

    @staticmethod
    def _host_pids(path: Path | None) -> set[int]:
        if path is None:
            return set()
        try:
            return {int(pid) for pid in (path / "cgroup.procs").read_text().split()}
        except OSError:
            return set()

    def run_probe(
        self,
        probe_req: ProbeRequest,
        do_runtime_import: bool = True,
        initial_cap_override: Optional[int] = None,
        enforce_delta: bool = True,
        fit_authorization_id: Optional[str] = None,
    ) -> ExecutionResult:
        """Run one fixed harmless probe under a measured, kernel-enforced scope."""
        self.policy.validate()
        probe_req.validate()
        if probe_req.mode in (ProbeMode.NO_FIT_ATTESTATION, ProbeMode.GUARDED_RIDGE_DRY_RUN,
                              ProbeMode.GUARDED_RIDGE_FIT):
            if not do_runtime_import or initial_cap_override is not None or not enforce_delta:
                raise ValueError("authentic worker attestation requires the full verified sandbox policy")
        if probe_req.mode is ProbeMode.GUARDED_RIDGE_FIT:
            if fit_authorization_id is None:
                raise PermissionError("guarded Ridge fit requires fresh single-use authorization")
        elif fit_authorization_id is not None:
            raise ValueError("fit authorization cannot be attached to a no-fit probe")
        if initial_cap_override is not None:
            if not 32 * 1024 * 1024 <= initial_cap_override <= self.policy.initial_conservative_cap_bytes:
                raise ValueError("initial_cap_override exceeds the bounded probe range")
        if not enforce_delta and not (
            initial_cap_override is not None and probe_req.mode in (
                ProbeMode.ALLOCATE_BYTES, ProbeMode.DESCENDANT_ALLOCATE_BYTES)
        ):
            raise ValueError("fixed-cap mode is reserved for a bounded allocation probe")

        host_ns = get_host_namespace_inodes()
        unit_id = f"vixana-probe-{uuid.uuid4().hex[:12]}"
        unit_name = f"{unit_id}.scope"
        initial_cap = initial_cap_override if initial_cap_override is not None else self.policy.initial_conservative_cap_bytes
        worker_script = self.policy.science_path / "scripts/successor_preparation/science_r5_1_resource_sandbox_remediation1/probe_worker.py"
        keeper_script = self.policy.science_path / "scripts/successor_preparation/science_r5_1_resource_sandbox_remediation1/scope_keeper.sh"
        command = [
            "systemd-run", "--user", "--scope", f"--unit={unit_id}",
            "-p", "MemoryAccounting=yes", "-p", f"MemoryMax={initial_cap}",
            "-p", "MemorySwapMax=0", "-p", f"TasksMax={self.policy.tasks_max}",
            "-p", "OOMPolicy=continue",
        ] + self._build_bwrap_command(["/usr/bin/sh", str(keeper_script),
                                      str(self.policy.python_bin), str(worker_script)])

        # Reserve time inside the 300-second envelope for property readback and
        # scope/tree cleanup, rather than allowing a full 300-second worker run.
        deadline = time.monotonic() + min(self.policy.timeout_seconds, 270.0)
        bootstrap_deadline = min(deadline, time.monotonic() + self.policy.bootstrap_timeout_seconds)
        proc: Optional[subprocess.Popen] = None
        cgroup_path: Optional[Path] = None
        cgroup_inode: Optional[int] = None
        events_fd: Optional[int] = None
        kernel_events_initial: dict[str, int] = {}
        baseline: Optional[int] = None
        enforced_max: Optional[int] = None
        enforced_swap: Optional[int] = None
        handshake: Optional[dict[str, Any]] = None
        probe_output: dict[str, Any] = {}
        tracked_host_pids: set[int] = set()
        descendants_announced = False
        kernel_events: dict[str, int] = {}
        systemd_result: Optional[str] = None
        systemd_oom_kills: Optional[int] = None
        worker_exit_code: Optional[int] = None
        scope_alive_at_worker_exit: Optional[bool] = None
        outcome = RemediationOutcome.FAILED
        authorized_subject: Optional[dict[str, Any]] = None
        error: Optional[str] = None
        cleaned_up = False
        captured = {"stdout": bytearray(), "stderr": bytearray()}
        line_buffer = bytearray()
        selector = selectors.DefaultSelector()
        aggregate_guard = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)

        def pump(timeout: float) -> None:
            nonlocal handshake, probe_output, descendants_announced, worker_exit_code
            for key, _ in selector.select(max(0.0, timeout)):
                name = key.data
                chunk = os.read(key.fileobj.fileno(), 4096)
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                if len(captured[name]) + len(chunk) > self.policy.max_output_capture_bytes:
                    raise RuntimeError(f"{name} capture limit exceeded")
                captured[name].extend(chunk)
                if name != "stdout":
                    continue
                line_buffer.extend(chunk)
                if len(line_buffer) > self.policy.max_output_capture_bytes:
                    raise RuntimeError("worker control line limit exceeded")
                while b"\n" in line_buffer:
                    raw, _, remainder = line_buffer.partition(b"\n")
                    line_buffer[:] = remainder
                    try:
                        item = json.loads(raw)
                    except (ValueError, UnicodeError):
                        continue
                    if not isinstance(item, dict):
                        continue
                    if item.get("status") == "BOOTSTRAP_DONE":
                        handshake = item
                    elif item.get("event") == "DESCENDANTS_SPAWNED":
                        descendants_announced = True
                        tracked_host_pids.update(self._host_pids(cgroup_path))
                    elif item.get("event") == "WORKER_EXIT" and type(item.get("code")) is int:
                        worker_exit_code = item["code"]
                    elif "mode" in item:
                        probe_output = item

        try:
            # An abstract Unix socket reserves one machine-wide experiment slot
            # without creating a writable host file or persistent service.
            aggregate_guard.bind("\0vixana-v6-resource-sandbox-remediation1")
            if self._current_repo_head() != EXPECTED_UNIFIED_GIT_HEAD:
                raise RuntimeError("Unified repository HEAD is not the reviewed source identity")
            source_ok, source_reason = verify_science_source_files()
            if not source_ok:
                raise RuntimeError(source_reason)
            if probe_req.mode in (ProbeMode.GUARDED_RIDGE_DRY_RUN, ProbeMode.GUARDED_RIDGE_FIT):
                from scripts.successor_preparation.science_r5_1_guarded_ridge_smoke_handoff1.handoff import claim_prepared_request
                claim_prepared_request(probe_req.params["request"])
            if probe_req.mode is ProbeMode.GUARDED_RIDGE_FIT:
                worker_path = self.policy.modeling_path / "backend/automl/v6/modeling_worker_child.py"
                if hashlib.sha256(worker_path.read_bytes()).hexdigest() != EXPECTED_MODULE_SHA256[
                    "backend.automl.v6.modeling_worker_child"
                ]:
                    raise RuntimeError("authentic worker hash changed before fit authorization")
                authorized_subject = self._claim_single_fit(
                    probe_req.params["request"], fit_authorization_id,
                )
            proc = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, close_fds=True,
            )
            assert proc.stdin and proc.stdout and proc.stderr
            for name, stream in (("stdout", proc.stdout), ("stderr", proc.stderr)):
                os.set_blocking(stream.fileno(), False)
                selector.register(stream, selectors.EVENT_READ, name)
            wire_params = dict(probe_req.params)
            if authorized_subject is not None:
                wire_params["_expected_worker_request_sha256"] = authorized_subject["worker_request_sha256"]
            request = {"mode": probe_req.mode.value, "params": wire_params,
                       "do_runtime_import": do_runtime_import}
            proc.stdin.write((json.dumps(request, allow_nan=False) + "\n").encode())
            proc.stdin.flush()

            while handshake is None and time.monotonic() < bootstrap_deadline:
                pump(min(0.05, bootstrap_deadline - time.monotonic()))
                if proc.poll() is not None and not selector.get_map():
                    break
            if handshake is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError("overall deadline expired during bootstrap")
                raise RuntimeError("bootstrap failed or timed out")
            if do_runtime_import and not handshake.get("module_records", {}).get("backend.automl.v6.modeling_executor"):
                raise RuntimeError("pinned Modeling runtime import was not attested")

            cgroup_path = self._scope_cgroup_path(unit_name)
            cgroup_inode = cgroup_path.stat().st_ino
            events_fd = os.open(cgroup_path / "memory.events", os.O_RDONLY | os.O_CLOEXEC)
            kernel_events_initial = self._read_memory_events_fd(events_fd)
            if not kernel_events_initial:
                raise RuntimeError("initial scope memory.events counters unavailable")
            baseline = self._read_cgroup_integer(cgroup_path, "memory.current")
            if baseline <= 0:
                raise RuntimeError("cgroup baseline memory is unavailable")
            if self._read_cgroup_integer(cgroup_path, "memory.max") != initial_cap:
                raise RuntimeError("initial kernel memory cap was not applied")
            if self._read_cgroup_integer(cgroup_path, "memory.swap.max") != 0:
                raise RuntimeError("kernel swap cap was not zero")
            if self._read_cgroup_integer(cgroup_path, "pids.max") > self.policy.tasks_max:
                raise RuntimeError("kernel task cap exceeds policy")
            target = baseline + self.policy.memory_delta_bytes if enforce_delta else initial_cap
            changed = subprocess.run(
                ["systemctl", "--user", "set-property", "--runtime", unit_name,
                 f"MemoryMax={target}"], capture_output=True, text=True, timeout=5,
            )
            if changed.returncode != 0:
                raise RuntimeError("failed to set dynamic kernel memory cap")
            enforced_max = self._read_cgroup_integer(cgroup_path, "memory.max")
            enforced_swap = self._read_cgroup_integer(cgroup_path, "memory.swap.max")
            if enforced_max != target or enforced_swap != 0:
                raise RuntimeError("dynamic kernel memory or swap cap readback mismatch")
            if probe_req.mode in (ProbeMode.GUARDED_RIDGE_DRY_RUN, ProbeMode.GUARDED_RIDGE_FIT):
                worker_ns = handshake.get("ns_inodes", {})
                if (not host_ns.get("net") or not host_ns.get("pid")
                        or not str(worker_ns.get("net", "")).startswith("net:[")
                        or not str(worker_ns.get("pid", "")).startswith("pid:[")
                        or worker_ns.get("net") in (None, host_ns["net"])
                        or worker_ns.get("pid") in (None, host_ns["pid"])):
                    raise RuntimeError("network or PID isolation is unverified before worker launch")
            if authorized_subject is not None:
                from .ridge_authorization import build_subject, subject_digest
                current_subject = build_subject(
                    probe_req.params["request"], fit_authorization_id, self.policy,
                )
                if subject_digest(current_subject) != subject_digest(authorized_subject):
                    raise RuntimeError("approved Ridge subject changed before worker release")
            proc.stdin.write(b"PROCEED\n")
            proc.stdin.flush()

            while time.monotonic() < deadline:
                pump(min(0.05, deadline - time.monotonic()))
                latest_events = self._read_memory_events_fd(events_fd)
                if latest_events:
                    kernel_events = latest_events
                if worker_exit_code is not None:
                    break
                if proc.poll() is not None:
                    for _ in range(10):
                        if not selector.get_map():
                            break
                        pump(0.01)
                    break
            if worker_exit_code is None and proc.poll() is None:
                outcome = RemediationOutcome.TIMEOUT_KILLED
                error = "overall supervisor deadline reached"
            else:
                if worker_exit_code is not None:
                    try:
                        scope_alive_at_worker_exit = (
                            cgroup_path is not None and cgroup_path.stat().st_ino == cgroup_inode)
                    except OSError:
                        scope_alive_at_worker_exit = False
                kernel_events = self._read_memory_events_fd(events_fd) or kernel_events
                props = self._query_scope_cgroup_props(unit_name)
                systemd_result = props.get("Result")
                raw_kills = props.get("OOMKills")
                if raw_kills and str(raw_kills).isdigit() and int(raw_kills) < (1 << 32):
                    systemd_oom_kills = int(raw_kills)
                oom_proven = kernel_events.get("oom_kill", 0) > kernel_events_initial.get("oom_kill", 0)
                if oom_proven:
                    outcome = RemediationOutcome.OOM_KILLED
                elif (worker_exit_code == 0 and probe_output.get("mode") == probe_req.mode.value
                      and (probe_req.mode not in (ProbeMode.NO_FIT_ATTESTATION, ProbeMode.GUARDED_RIDGE_DRY_RUN) or (
                          probe_output.get("status") == "OK"
                          and probe_output.get("authentic_worker_exit_code") == 0
                          and probe_output.get("authentic_worker_report", {}).get("status") == "NO_FIT_OBSERVED_TEST_ONLY"
                          and probe_output.get("authentic_worker_report", {}).get("cgroup") == probe_output.get("worker_cgroup")
                          and probe_output.get("authentic_worker_report", {}).get("namespaces", {}).get("net")
                              == (handshake or {}).get("ns_inodes", {}).get("net")
                          and probe_output.get("authentic_worker_report", {}).get("namespaces", {}).get("pid")
                              == (handshake or {}).get("ns_inodes", {}).get("pid")
                          and probe_output.get("authentic_worker_report", {}).get("namespaces", {}).get("mnt")
                              == (handshake or {}).get("ns_inodes", {}).get("mnt")
                      ))
                      and (probe_req.mode is not ProbeMode.DESCENDANT_ALLOCATE_BYTES
                           or probe_output.get("child_exit_code") == 0)):
                    outcome = RemediationOutcome.SUCCESS
                elif worker_exit_code in (-9, 137) or proc.returncode in (-9, 137):
                    outcome = RemediationOutcome.UNVERIFIED
                else:
                    outcome = RemediationOutcome.FAILED
        except TimeoutError as exc:
            outcome = RemediationOutcome.TIMEOUT_KILLED
            error = str(exc)
        except Exception as exc:
            outcome = RemediationOutcome.SECURITY_REJECTED
            error = str(exc)
        finally:
            if cgroup_path is not None:
                kernel_events = self._read_memory_events_fd(events_fd) or kernel_events
                tracked_host_pids.update(self._host_pids(cgroup_path))
            if worker_exit_code is not None and proc and proc.poll() is None and proc.stdin:
                try:
                    proc.stdin.write(b"RELEASE\n")
                    proc.stdin.flush()
                    proc.wait(timeout=0.5)
                except (BrokenPipeError, OSError, subprocess.TimeoutExpired):
                    pass
            self._kill_scope(unit_name)
            if proc and proc.poll() is None:
                proc.kill()
            if proc:
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream:
                        stream.close()
            selector.close()
            cleaned_up = (True if proc is None else self._verify_scope_dead(
                unit_name, cgroup_path, tracked_host_pids,
                require_pids=probe_req.mode in (ProbeMode.DESCENDANT_SPAWN, ProbeMode.DESCENDANT_ALLOCATE_BYTES)))
            if proc is not None and probe_req.mode in (ProbeMode.DESCENDANT_SPAWN, ProbeMode.DESCENDANT_ALLOCATE_BYTES) and not descendants_announced:
                cleaned_up = False
            if events_fd is not None:
                os.close(events_fd)
            aggregate_guard.close()

        if outcome is RemediationOutcome.OOM_KILLED and not (
            kernel_events.get("oom_kill", 0) > kernel_events_initial.get("oom_kill", 0)
        ):
            outcome = RemediationOutcome.UNVERIFIED
        sandbox_evidence = self._extract_sandbox_evidence(probe_output, handshake, host_ns,
                                                           (handshake or {}).get("ns_inodes", {}))
        if probe_req.mode in (ProbeMode.NO_FIT_ATTESTATION, ProbeMode.GUARDED_RIDGE_DRY_RUN) and outcome is RemediationOutcome.SUCCESS:
            report = probe_output["authentic_worker_report"]
            expected = (probe_req.params["attestation"] if probe_req.mode is ProbeMode.NO_FIT_ATTESTATION
                        else probe_req.params["request"]["attestation"])
            mount_caps = {
                "/": self.policy.root_tmpfs_bytes,
                "/tmp": self.policy.tmp_tmpfs_bytes,
                "/dev": self.policy.dev_tmpfs_bytes,
                "/run": self.policy.run_tmpfs_bytes,
            }
            if (not cleaned_up or not sandbox_evidence.unshare_net_proven
                    or not sandbox_evidence.unshare_pid_proven
                    or not sandbox_evidence.gpu_devices_absent or not sandbox_evidence.dbus_absent
                    or any(not 0 < sandbox_evidence.tmpfs_mount_sizes.get(path, 0) <= cap + 4096
                           for path, cap in mount_caps.items())
                    or not sandbox_evidence.modeling_backend_imported
                    or not report.get("cgroup", "").endswith("/" + unit_name)
                    or cgroup_path is None or cgroup_path.name != unit_name
                    or report.get("candidate_id") != expected["candidate_id"]
                    or report.get("profile_digest") != expected["profile_digest"]
                    or report.get("program_digest") != expected["program"]["canonical_digest"]
                    or report.get("train_view_digest") != expected["train_view"]["digest"]
                    or report.get("val_view_digest") != expected["val_view"]["digest"]
                    or report.get("estimator_constructed") is not False
                    or report.get("fit_invoked") is not False
                    or report.get("predictions_generated") is not False
                    or report.get("gpu_devices_absent") is not True):
                outcome = RemediationOutcome.UNVERIFIED
            if (probe_req.mode is ProbeMode.GUARDED_RIDGE_DRY_RUN
                    and (probe_output.get("worker_request_contract_validated") is not True
                         or probe_output.get("worker_cgroup") != report.get("cgroup"))):
                outcome = RemediationOutcome.UNVERIFIED
            if (report.get("worker_source_sha256") != EXPECTED_MODULE_SHA256["backend.automl.v6.modeling_worker_child"]
                    or report.get("worker_source_path") != str(self.policy.modeling_path / "backend/automl/v6/modeling_worker_child.py")):
                outcome = RemediationOutcome.UNVERIFIED
        if probe_req.mode is ProbeMode.GUARDED_RIDGE_FIT and outcome is RemediationOutcome.SUCCESS:
            if (not cleaned_up or probe_output.get("status") != "OK"
                    or authorized_subject is None
                    or probe_output.get("worker_request_sha256") != authorized_subject["worker_request_sha256"]
                    or probe_output.get("authentic_worker_exit_code") != 0
                    or probe_output.get("fit_count") != 1
                    or probe_output.get("worker_request_contract_validated") is not True
                    or not probe_output.get("worker_cgroup", "").endswith("/" + unit_name)
                    or not sandbox_evidence.unshare_net_proven or not sandbox_evidence.unshare_pid_proven
                    or not sandbox_evidence.gpu_devices_absent or not sandbox_evidence.dbus_absent):
                outcome = RemediationOutcome.UNVERIFIED
        scope_evidence = ScopeEvidence(
            unit_name=unit_name, scope_path=str(cgroup_path) if cgroup_path else None,
            initial_memory_max=initial_cap, baseline_memory_current=baseline,
            enforced_memory_max=enforced_max, enforced_memory_swap_max=enforced_swap,
            memory_events_oom=kernel_events.get("oom"),
            memory_events_oom_kill=kernel_events.get("oom_kill"),
            cgroup_result=systemd_result,
            oom_evidence_proven=kernel_events.get("oom_kill", 0) > kernel_events_initial.get("oom_kill", 0),
            tasks_max=self.policy.tasks_max, descendant_pids_absent=cleaned_up,
            cgroup_inode=cgroup_inode,
            memory_events_initial=kernel_events_initial or None,
            memory_events_final=kernel_events or None,
            scope_alive_at_worker_exit=scope_alive_at_worker_exit,
        )
        return ExecutionResult(
            outcome=outcome, exit_code=worker_exit_code if worker_exit_code is not None else (proc.returncode if proc else None),
            scope_evidence=scope_evidence, sandbox_evidence=sandbox_evidence,
            probe_output=probe_output,
            stdout_captured=captured["stdout"].decode("utf-8", errors="replace"),
            stderr_captured=captured["stderr"].decode("utf-8", errors="replace"),
            cleaned_up_cleanly=cleaned_up, error_message=error,
        )

    def _extract_sandbox_evidence(
        self,
        probe_output: Dict[str, Any],
        handshake_data: Optional[Dict[str, Any]],
        host_ns: Dict[str, str],
        worker_ns: Dict[str, str],
    ) -> SandboxEvidence:
        dev_info = probe_output.get("device_inspection") or probe_output.get("mount_details") or {}
        
        imported_records = (handshake_data or {}).get("module_records", {})
        if not imported_records and "module_records" in probe_output:
            imported_records = probe_output["module_records"]

        tmpfs_stats = probe_output.get("tmpfs_stats", {})
        mount_sizes = {}
        for m, s in tmpfs_stats.items():
            if isinstance(s, dict) and "total_bytes" in s:
                mount_sizes[m] = s["total_bytes"]

        sup_net_ns = host_ns.get("net", "")
        wrk_net_ns = worker_ns.get("net", "")
        sup_pid_ns = host_ns.get("pid", "")
        wrk_pid_ns = worker_ns.get("pid", "")

        # Strict empirical inequality of namespace inodes
        unshare_net = bool(sup_net_ns and wrk_net_ns and sup_net_ns != wrk_net_ns and not wrk_net_ns.startswith("err"))
        unshare_pid = bool(sup_pid_ns and wrk_pid_ns and sup_pid_ns != wrk_pid_ns and not wrk_pid_ns.startswith("err"))

        return SandboxEvidence(
            unshare_net_proven=unshare_net,
            unshare_pid_proven=unshare_pid,
            worker_net_ns=wrk_net_ns,
            supervisor_net_ns=sup_net_ns,
            worker_pid_ns=wrk_pid_ns,
            supervisor_pid_ns=sup_pid_ns,
            tmpfs_mount_sizes=mount_sizes,
            gpu_devices_absent=dev_info.get("gpu_present") is False,
            dbus_absent=dev_info.get("dbus_present") is False,
            modeling_backend_imported=bool("backend.automl.v6.modeling_executor" in imported_records),
            imported_module_records=imported_records,
        )

    def _kill_scope(self, unit_name: str) -> None:
        try:
            subprocess.run(
                ["systemctl", "--user", "kill", "--kill-whom=all", unit_name],
                capture_output=True,
                text=True,
                timeout=5.0
            )
        except Exception:
            pass

    def _verify_scope_dead(self, unit_name: str, cgroup_path: Path | None,
                           host_pids: Set[int], *, require_pids: bool = False) -> bool:
        """Require the known cgroup to be empty/removed and observed host PIDs gone."""
        if cgroup_path is None or (require_pids and len(host_pids) < 3):
            return False
        end = time.monotonic() + 2.0
        while time.monotonic() < end:
            state = self._query_scope_property(unit_name, "ActiveState")
            inactive = state in (None, "inactive", "failed", "")
            if cgroup_path.exists():
                try:
                    events = dict(line.split() for line in (cgroup_path / "cgroup.events").read_text().splitlines())
                    empty = events.get("populated") == "0" and not self._host_pids(cgroup_path)
                except (OSError, ValueError):
                    empty = False
            else:
                empty = True
            live_pids = [pid for pid in host_pids if Path(f"/proc/{pid}").exists()]
            if inactive and empty and not live_pids:
                return True
            time.sleep(0.05)
        return False
