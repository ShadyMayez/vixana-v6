"""Subprocess-only Gate 6 coordinator shared by scripted and future real workers."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from contextvars import ContextVar
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import Enum
from functools import wraps
from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .contracts import (
    EvaluationScope,
    FitLineage,
    PredictionBlock,
    PredictionKind,
    TaskType,
)
from .gate6_authority import (
    AttemptOutcome,
    BatchStopRecord,
    BatchTimingRecord,
    ExecutionCommitment,
    FitAttemptReceipt,
    FitLaunchAbortedRecord,
    FitLaunchIntentRecord,
    FitReplayState,
    Gate6AuthorizationError,
    Gate6ExecutionAuthority,
    LinuxPhysicalWorkerIdentity,
    PlannedFit,
    WorkloadAuthorization,
    WorkerReconciliationClassification,
    WorkerReconciliationObservation,
    WorkerReconciliationStatus,
    get_current_linux_boot_id,
)
from .gate6_resources import (
    MemoryEnforcementMode,
    MemoryMeasurementScope,
    ResourceExecutionPolicy,
    ResourceObservation,
)
from .gate6_os_resources import (
    CgroupV2Attempt, Gate6SlotReservation, ResourceBoundaryUnavailable,
    active_slot_reservation, protected_worker_identity,
)
from .gate6_types import (
    DatasetRole,
    require_digest,
    require_identity,
    require_unique,
)
from .worker_reconstruction import WorkerControlReferenceBundle


class CoordinatorOutcomeDisposition(str, Enum):
    """Exhaustive classification of worker attempt outcomes for coordinator dispatch."""
    TASK_LOCAL_TREATMENT_EVENT = "TASK_LOCAL_TREATMENT_EVENT"
    TASK_LOCAL_OPERATIONAL_FAILURE = "TASK_LOCAL_OPERATIONAL_FAILURE"
    SYSTEMIC_INTEGRITY_FAILURE = "SYSTEMIC_INTEGRITY_FAILURE"


def classify_attempt_outcome(outcome: AttemptOutcome) -> CoordinatorOutcomeDisposition:
    """Deterministically maps every legal AttemptOutcome into exactly one disposition category."""
    if outcome is AttemptOutcome.COMPLETED:
        return CoordinatorOutcomeDisposition.TASK_LOCAL_TREATMENT_EVENT
    elif outcome in (
        AttemptOutcome.RESOURCE_LIMIT_EXCEEDED,
        AttemptOutcome.TIMED_OUT,
        AttemptOutcome.FIT_FAILED,
    ):
        return CoordinatorOutcomeDisposition.TASK_LOCAL_OPERATIONAL_FAILURE
    elif outcome in (
        AttemptOutcome.INTEGRITY_FAILED,
        AttemptOutcome.WORKER_LAUNCH_FAILED,
        AttemptOutcome.CANCELLED,
        AttemptOutcome.STARTED,
    ):
        return CoordinatorOutcomeDisposition.SYSTEMIC_INTEGRITY_FAILURE
    else:
        raise ValueError(f"Exhaustive check: unhandled AttemptOutcome {outcome}")


def _is_linux_procfs_available() -> bool:
    """Verifies that the Linux /proc filesystem is available and can provide process stat info."""
    if sys.platform != "linux":
        return False
    if not os.path.isdir("/proc"):
        return False
    try:
        with open("/proc/self/stat", "r", encoding="utf-8") as f:
            content = f.read()
        rparen = content.rfind(")")
        if rparen == -1:
            return False
        fields = content[rparen + 2 :].split()
        if len(fields) <= 21:
            return False
        int(fields[1])  # ppid
        int(fields[21])  # rss pages
        return True
    except Exception:
        return False


def _is_linux_boot_id_available() -> bool:
    """Verifies that Linux boot_id is readable."""
    try:
        boot_path = Path("/proc/sys/kernel/random/boot_id")
        return boot_path.is_file() and bool(boot_path.read_text(encoding="utf-8").strip())
    except Exception:
        return False


def _capture_linux_physical_identity(pid: int, launch_nonce: str) -> LinuxPhysicalWorkerIdentity:
    """Captures Linux physical process identity tokens from procfs and the system."""
    try:
        pgid = os.getpgid(pid)
    except Exception as exc:
        raise RuntimeError(f"failed to obtain pgid for worker {pid}: {exc}") from exc

    stat_path = Path(f"/proc/{pid}/stat")
    try:
        content = stat_path.read_text(encoding="utf-8")
        rparen = content.rfind(")")
        if rparen == -1:
            raise RuntimeError(f"malformed /proc/{pid}/stat content: missing ')'")
        fields = content[rparen + 2 :].split()
        starttime = int(fields[19])
    except Exception as exc:
        raise RuntimeError(f"failed to obtain starttime token from /proc/{pid}/stat: {exc}") from exc

    boot_path = Path("/proc/sys/kernel/random/boot_id")
    try:
        boot_id = boot_path.read_text(encoding="utf-8").strip()
        if not boot_id:
            raise RuntimeError("empty boot_id")
    except Exception as exc:
        raise RuntimeError(f"failed to read boot_id from /proc/sys/kernel/random/boot_id: {exc}") from exc

    return LinuxPhysicalWorkerIdentity(
        worker_pid=pid,
        worker_pgid=pgid,
        worker_start_token=starttime,
        boot_id=boot_id,
        launch_nonce=launch_nonce,
        identity_version="linux_procfs/1.0",
    )


def _isolated_namespace_worker_pid(launcher_pid: int) -> int:
    """Identify bubblewrap's namespace PID 2, not its transient host wrapper."""
    pgid = os.getpgid(launcher_pid)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        matches: list[int] = []
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            candidate = int(name)
            try:
                if os.getpgid(candidate) != pgid:
                    continue
                status = Path(f"/proc/{candidate}/status").read_text(encoding="utf-8")
                namespace_line = next((line for line in status.splitlines() if line.startswith("NSpid:")), "")
                namespace_ids = namespace_line.split()[1:]
                if len(namespace_ids) >= 2 and namespace_ids[-1] == "2":
                    matches.append(candidate)
            except (OSError, ProcessLookupError):
                continue
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise RuntimeError("multiple namespace PID 2 workers in one process group")
        time.sleep(0.01)
    raise RuntimeError("isolated namespace PID 2 worker unavailable")


def _probe_linux_process_identity(
    recorded: LinuxPhysicalWorkerIdentity,
    current_boot_id: str | None = None,
) -> tuple[WorkerReconciliationClassification, dict[str, Any]]:
    """Probes the Linux /proc filesystem for the exact recorded worker process.

    Returns a tuple of (WorkerReconciliationClassification, metadata_dict).
    """
    effective_boot = (
        current_boot_id
        if current_boot_id is not None
        else get_current_linux_boot_id()
    )
    if effective_boot is None:
        return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
            "error": "cannot determine current boot_id"
        }
    if effective_boot != recorded.boot_id:
        # Recorded boot ID differs from current boot ID; original process cannot survive
        return WorkerReconciliationClassification.DEFINITELY_ABSENT, {
            "reason": "boot_id_mismatch",
            "recorded_boot_id": recorded.boot_id,
            "current_boot_id": effective_boot,
            "pid": recorded.worker_pid,
        }

    proc_pid_dir = Path(f"/proc/{recorded.worker_pid}")
    if not proc_pid_dir.exists():
        # Case B: PID absent
        return WorkerReconciliationClassification.DEFINITELY_ABSENT, {
            "reason": "pid_not_found",
            "pid": recorded.worker_pid,
        }

    stat_path = proc_pid_dir / "stat"
    if not stat_path.exists():
        # If /proc/<pid> ceased to exist, process has exited (Case B)
        if not proc_pid_dir.exists():
            return WorkerReconciliationClassification.DEFINITELY_ABSENT, {
                "reason": "pid_not_found",
                "pid": recorded.worker_pid,
            }
        # Otherwise /proc/<pid> exists but stat is missing -> Case G: proc metadata unreadable
        return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
            "error": "stat_file_missing_while_pid_dir_exists",
            "pid": recorded.worker_pid,
        }

    try:
        content = stat_path.read_text(encoding="utf-8")
        rparen = content.rfind(")")
        if rparen == -1:
            # Case G: malformed stat content
            return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
                "error": "malformed stat content: missing ')'",
                "pid": recorded.worker_pid,
            }
        fields = content[rparen + 2 :].split()
        if len(fields) <= 19:
            # Case G: truncated stat fields
            return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
                "error": "truncated stat fields",
                "pid": recorded.worker_pid,
            }
        observed_pgid = int(fields[2])
        observed_starttime = int(fields[19])
    except (FileNotFoundError, ProcessLookupError):
        if not proc_pid_dir.exists():
            return WorkerReconciliationClassification.DEFINITELY_ABSENT, {
                "reason": "process_exited_during_stat",
                "pid": recorded.worker_pid,
            }
        return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
            "error": "stat_read_transient_error_while_pid_dir_exists",
            "pid": recorded.worker_pid,
        }
    except Exception as exc:
        # Case G: required proc metadata unreadable
        return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
            "error": f"stat read failed: {exc}",
            "pid": recorded.worker_pid,
        }

    if observed_starttime != recorded.worker_start_token:
        # Case C: starttime mismatch -> PID reused by different process incarnation
        return WorkerReconciliationClassification.DEFINITELY_ABSENT, {
            "reason": "pid_reused_starttime_mismatch",
            "pid": recorded.worker_pid,
            "recorded_start_token": recorded.worker_start_token,
            "observed_start_token": observed_starttime,
        }

    if observed_pgid != recorded.worker_pgid:
        # Case D: PGID mismatch while PID/starttime match -> IDENTITY_AMBIGUOUS
        return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
            "error": "pgid_mismatch",
            "recorded_pgid": recorded.worker_pgid,
            "observed_pgid": observed_pgid,
            "pid": recorded.worker_pid,
        }

    environ_path = proc_pid_dir / "environ"
    try:
        raw_environ = environ_path.read_bytes()
        env_vars: dict[str, str] = {}
        for item in raw_environ.split(b"\x00"):
            if b"=" in item:
                k, v = item.split(b"=", 1)
                env_vars[k.decode("utf-8", errors="replace")] = v.decode(
                    "utf-8", errors="replace"
                )
        observed_nonce = env_vars.get("VIXANA_GATE6_LAUNCH_NONCE")
        if observed_nonce is None:
            # Case E: launch nonce cannot be established in environ
            return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
                "error": "missing_launch_nonce_in_environ",
                "pid": recorded.worker_pid,
            }
        if observed_nonce != recorded.launch_nonce:
            # Case F: launch nonce mismatch -> IDENTITY_AMBIGUOUS
            return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
                "error": "launch_nonce_mismatch",
                "recorded_nonce": recorded.launch_nonce,
                "observed_nonce": observed_nonce,
                "pid": recorded.worker_pid,
            }
    except (FileNotFoundError, ProcessLookupError):
        if not proc_pid_dir.exists():
            return WorkerReconciliationClassification.DEFINITELY_ABSENT, {
                "reason": "process_exited_during_environ",
                "pid": recorded.worker_pid,
            }
        return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
            "error": "environ_file_missing_while_pid_dir_exists",
            "pid": recorded.worker_pid,
        }
    except Exception as exc:
        # Case E: permission denied, unreadable, or transient read failure
        return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {
            "error": f"environ read failed: {exc}",
            "pid": recorded.worker_pid,
        }

    # EXACT_WORKER_ALIVE: all six conditions verified
    return WorkerReconciliationClassification.EXACT_WORKER_ALIVE, {
        "pid": recorded.worker_pid,
        "pgid": observed_pgid,
        "starttime": observed_starttime,
        "boot_id": effective_boot,
        "launch_nonce": observed_nonce,
    }


def reconcile_worker_process(
    recorded: LinuxPhysicalWorkerIdentity,
    *,
    planned_fit_id: str,
    original_attempt_id: str,
    current_boot_id: str | None = None,
    timeout_seconds: float = 3.0,
    poll_interval: float = 0.05,
    probe_fn: Callable[[LinuxPhysicalWorkerIdentity, str | None], tuple[WorkerReconciliationClassification, dict[str, Any]]] | None = None,
    killpg_fn: Callable[[int, int], None] | None = None,
) -> WorkerReconciliationObservation:
    """Safely inspects and, if proven exact, contains an orphaned worker process tree.

    Does NOT call os.waitpid.
    Does NOT signal unrelated or ambiguous processes.
    """
    effective_boot = (
        current_boot_id
        if current_boot_id is not None
        else (get_current_linux_boot_id() or "unknown_boot")
    )
    probe = probe_fn if probe_fn is not None else _probe_linux_process_identity
    kill = killpg_fn if killpg_fn is not None else os.killpg

    classification, meta = probe(recorded, current_boot_id)

    if classification is WorkerReconciliationClassification.DEFINITELY_ABSENT:
        return WorkerReconciliationObservation(
            planned_fit_id=planned_fit_id,
            original_attempt_id=original_attempt_id,
            physical_identity_digest=recorded.digest,
            classification=WorkerReconciliationClassification.DEFINITELY_ABSENT,
            current_boot_id=effective_boot,
            resolved=True,
            status=WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT,
            observed_pid=meta.get("pid"),
            observed_start_token=meta.get("observed_start_token"),
            observed_pgid=None,
            signal_sent=False,
            signal_type=None,
            disappearance_verified=True,
            reason_code="COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST",
            detail=meta.get("reason", "absent"),
        )

    if classification is WorkerReconciliationClassification.IDENTITY_AMBIGUOUS:
        return WorkerReconciliationObservation(
            planned_fit_id=planned_fit_id,
            original_attempt_id=original_attempt_id,
            physical_identity_digest=recorded.digest,
            classification=WorkerReconciliationClassification.IDENTITY_AMBIGUOUS,
            current_boot_id=effective_boot,
            resolved=False,
            status=WorkerReconciliationStatus.IDENTITY_AMBIGUOUS,
            observed_pid=meta.get("pid"),
            observed_start_token=None,
            observed_pgid=None,
            signal_sent=False,
            signal_type=None,
            disappearance_verified=False,
            reason_code=None,
            detail=meta.get("error", "identity_ambiguous"),
        )

    # EXACT_WORKER_ALIVE:
    # 2. Immediately before signaling, re-read/revalidate critical identity (Section H step 2)
    pre_class, pre_meta = probe(recorded, current_boot_id)
    if pre_class is not WorkerReconciliationClassification.EXACT_WORKER_ALIVE:
        # Worker exited or PID was reused right before signal! Do NOT signal!
        if pre_class is WorkerReconciliationClassification.DEFINITELY_ABSENT:
            return WorkerReconciliationObservation(
                planned_fit_id=planned_fit_id,
                original_attempt_id=original_attempt_id,
                physical_identity_digest=recorded.digest,
                classification=WorkerReconciliationClassification.DEFINITELY_ABSENT,
                current_boot_id=effective_boot,
                resolved=True,
                status=WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT,
                observed_pid=pre_meta.get("pid"),
                observed_start_token=pre_meta.get("observed_start_token"),
                observed_pgid=None,
                signal_sent=False,
                signal_type=None,
                disappearance_verified=True,
                reason_code="COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST",
                detail="exited_or_reused_immediately_before_signal",
            )
        return WorkerReconciliationObservation(
            planned_fit_id=planned_fit_id,
            original_attempt_id=original_attempt_id,
            physical_identity_digest=recorded.digest,
            classification=WorkerReconciliationClassification.IDENTITY_AMBIGUOUS,
            current_boot_id=effective_boot,
            resolved=False,
            status=WorkerReconciliationStatus.IDENTITY_AMBIGUOUS,
            observed_pid=pre_meta.get("pid"),
            observed_start_token=None,
            observed_pgid=None,
            signal_sent=False,
            signal_type=None,
            disappearance_verified=False,
            reason_code=None,
            detail=pre_meta.get("error", "identity_became_ambiguous_before_signal"),
        )

    # Issue killpg(recorded.worker_pgid, SIGKILL)
    signal_sent = False
    try:
        kill(recorded.worker_pgid, signal.SIGKILL)
        signal_sent = True
    except (ProcessLookupError, PermissionError) as exc:
        post_class, post_meta = probe(recorded, current_boot_id)
        if post_class is WorkerReconciliationClassification.DEFINITELY_ABSENT:
            return WorkerReconciliationObservation(
                planned_fit_id=planned_fit_id,
                original_attempt_id=original_attempt_id,
                physical_identity_digest=recorded.digest,
                classification=WorkerReconciliationClassification.DEFINITELY_ABSENT,
                current_boot_id=effective_boot,
                resolved=True,
                status=WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT,
                observed_pid=recorded.worker_pid,
                observed_start_token=recorded.worker_start_token,
                observed_pgid=recorded.worker_pgid,
                signal_sent=False,
                signal_type=None,
                disappearance_verified=True,
                reason_code="COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST",
                detail=f"exited_at_signal_boundary: {exc}",
            )
        return WorkerReconciliationObservation(
            planned_fit_id=planned_fit_id,
            original_attempt_id=original_attempt_id,
            physical_identity_digest=recorded.digest,
            classification=WorkerReconciliationClassification.IDENTITY_AMBIGUOUS,
            current_boot_id=effective_boot,
            resolved=False,
            status=WorkerReconciliationStatus.IDENTITY_AMBIGUOUS,
            observed_pid=recorded.worker_pid,
            observed_start_token=recorded.worker_start_token,
            observed_pgid=recorded.worker_pgid,
            signal_sent=False,
            signal_type=None,
            disappearance_verified=False,
            reason_code=None,
            detail=f"signal_dispatch_failed: {exc}",
        )

    # 6. Observe until disappearance or timeout expires
    deadline = time.monotonic() + max(0.1, timeout_seconds)
    disappeared = False
    while time.monotonic() < deadline:
        poll_class, _ = probe(recorded, current_boot_id)
        if poll_class is WorkerReconciliationClassification.DEFINITELY_ABSENT:
            disappeared = True
            break
        time.sleep(poll_interval)

    if disappeared:
        return WorkerReconciliationObservation(
            planned_fit_id=planned_fit_id,
            original_attempt_id=original_attempt_id,
            physical_identity_digest=recorded.digest,
            classification=WorkerReconciliationClassification.EXACT_WORKER_ALIVE,
            current_boot_id=effective_boot,
            resolved=True,
            status=WorkerReconciliationStatus.ORPHAN_CONTAINED_DISAPPEARED,
            observed_pid=recorded.worker_pid,
            observed_start_token=recorded.worker_start_token,
            observed_pgid=recorded.worker_pgid,
            signal_sent=True,
            signal_type="SIGKILL",
            disappearance_verified=True,
            reason_code="COORDINATOR_RESTART_ORPHAN_TERMINATED",
            detail="exact_orphan_terminated_and_disappeared",
        )

    return WorkerReconciliationObservation(
        planned_fit_id=planned_fit_id,
        original_attempt_id=original_attempt_id,
        physical_identity_digest=recorded.digest,
        classification=WorkerReconciliationClassification.EXACT_WORKER_ALIVE,
        current_boot_id=effective_boot,
        resolved=False,
        status=WorkerReconciliationStatus.RECONCILIATION_UNRESOLVED,
        observed_pid=recorded.worker_pid,
        observed_start_token=recorded.worker_start_token,
        observed_pgid=recorded.worker_pgid,
        signal_sent=True,
        signal_type="SIGKILL",
        disappearance_verified=False,
        reason_code=None,
        detail="bounded_reconciliation_timeout_expired_without_disappearance",
    )


class Gate6WorkerReconciler:
    """Service that inspects and contains orphaned worker processes after restart."""

    def __init__(
        self,
        *,
        current_boot_id: str | None = None,
        timeout_seconds: float = 3.0,
        poll_interval: float = 0.05,
        probe_fn: Callable[[LinuxPhysicalWorkerIdentity, str | None], tuple[WorkerReconciliationClassification, dict[str, Any]]] | None = None,
        killpg_fn: Callable[[int, int], None] | None = None,
    ) -> None:
        self._current_boot_id = current_boot_id
        self._timeout_seconds = timeout_seconds
        self._poll_interval = poll_interval
        self._probe_fn = probe_fn
        self._killpg_fn = killpg_fn

    def reconcile_attempt(
        self,
        authority: Gate6ExecutionAuthority,
        commitment: ExecutionCommitment | str,
        planned_fit_id: str,
    ) -> tuple[WorkerReconciliationObservation, FitAttemptReceipt | None]:
        """Reconciles a replayed consumed-unfinished attempt and, if resolved, terminalizes it."""
        comm = authority.get_commitment(commitment)
        if comm is None:
            raise Gate6AuthorizationError(f"unknown commitment: {commitment}")
        if planned_fit_id not in comm.planned_attempt_ids:
            raise Gate6AuthorizationError(f"attempt {planned_fit_id} is absent from commitment")

        # Ineligible states fail closed
        replay_state = authority.get_attempt_replay_state(planned_fit_id)
        if replay_state is not FitReplayState.CONSUMED_UNFINISHED:
            raise Gate6AuthorizationError(
                f"only CONSUMED_UNFINISHED attempts are eligible for physical reconciliation; "
                f"attempt {planned_fit_id} is in state {replay_state.value}"
            )

        started = authority._started.get(planned_fit_id)
        if started is None or started.physical_identity is None:
            raise Gate6AuthorizationError(
                f"cannot reconcile attempt {planned_fit_id} without durable physical worker identity"
            )

        observation = reconcile_worker_process(
            started.physical_identity,
            planned_fit_id=planned_fit_id,
            original_attempt_id=started.attempt_id,
            current_boot_id=self._current_boot_id,
            timeout_seconds=self._timeout_seconds,
            poll_interval=self._poll_interval,
            probe_fn=self._probe_fn,
            killpg_fn=self._killpg_fn,
        )

        receipt: FitAttemptReceipt | None = None
        if observation.resolved:
            receipt = authority.finish_reconciled_attempt(
                commitment=comm,
                planned_fit_id=planned_fit_id,
                reconciliation_observation=observation,
            )

        return observation, receipt


def _sample_process_tree_rss(root_pid: int) -> tuple[bool, int, tuple[int, ...]]:
    """Samples aggregate RSS bytes for root_pid and all live transitive descendants from /proc."""
    if not _is_linux_procfs_available():
        return False, 0, ()
    try:
        entries = os.listdir("/proc")
    except Exception:
        return False, 0, ()

    pid_to_ppid: dict[int, int] = {}
    pid_to_rss: dict[int, int] = {}
    try:
        page_size = os.sysconf("SC_PAGE_SIZE")
    except Exception:
        page_size = 4096

    for entry in entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            with open(f"/proc/{pid}/stat", "r", encoding="utf-8") as f:
                content = f.read()
            rparen = content.rfind(")")
            if rparen == -1:
                continue
            fields = content[rparen + 2 :].split()
            if len(fields) <= 21:
                continue
            pid_to_ppid[pid] = int(fields[1])
            pid_to_rss[pid] = max(0, int(fields[21]) * page_size)
        except (FileNotFoundError, ProcessLookupError, PermissionError, ValueError, IndexError):
            continue

    if root_pid not in pid_to_rss and root_pid not in pid_to_ppid:
        return False, 0, ()

    ppid_to_children: dict[int, list[int]] = {}
    for pid, ppid in pid_to_ppid.items():
        ppid_to_children.setdefault(ppid, []).append(pid)

    descendants: set[int] = {root_pid}
    queue = [root_pid]
    while queue:
        curr = queue.pop()
        for child in ppid_to_children.get(curr, ()):
            if child not in descendants:
                descendants.add(child)
                queue.append(child)

    total_rss = sum(pid_to_rss.get(p, 0) for p in descendants)
    return True, total_rss, tuple(sorted(descendants))


def _measure_cache_bytes(
    work_dir: Path,
    artifact_path: Path | None = None,
    *,
    excluded_paths: tuple[Path, ...] = (),
) -> int:
    """Measure transient regular files, excluding explicitly sealed inputs."""
    if not work_dir.is_dir():
        return 0
    resolved_work_dir = work_dir.resolve()
    excluded: set[Path] = set()
    for candidate in excluded_paths:
        path = Path(candidate).absolute()
        if not path.is_relative_to(resolved_work_dir):
            raise ValueError("excluded input outside work directory")
        if path.is_symlink() or not path.is_file():
            raise ValueError("excluded input is not a regular file")
        excluded.add(path.resolve(strict=True))
    resolved_artifact: Path | None = None
    if artifact_path is not None:
        try:
            if artifact_path.is_file() or os.path.islink(artifact_path):
                resolved_artifact = artifact_path.resolve()
        except Exception:
            pass

    total_bytes = 0
    for root, _dirs, files in os.walk(work_dir, followlinks=False):
        root_path = Path(root)
        try:
            resolved_root = root_path.resolve()
            if not resolved_root.is_relative_to(resolved_work_dir):
                continue
        except Exception:
            continue
        for file_name in files:
            file_path = root_path / file_name
            if os.path.islink(file_path):
                continue
            try:
                resolved_file = file_path.resolve()
                if not resolved_file.is_relative_to(resolved_work_dir):
                    continue
                if resolved_artifact is not None and resolved_file == resolved_artifact:
                    continue
                if resolved_file in excluded:
                    continue
                if file_path.is_file():
                    total_bytes += file_path.stat().st_size
            except (FileNotFoundError, PermissionError):
                continue
    return total_bytes


class WorkerExecutionMode(str, Enum):
    SCRIPTED = "SCRIPTED"
    REAL_FIT = "REAL_FIT"


@dataclass(frozen=True, slots=True)
class ChildMilestoneTelemetry:
    child_start_monotonic: float | None = None
    request_validated_monotonic: float | None = None
    backend_import_complete_monotonic: float | None = None
    fit_start_monotonic: float | None = None
    fit_end_monotonic: float | None = None
    predict_end_monotonic: float | None = None
    serialize_end_monotonic: float | None = None
    reload_end_monotonic: float | None = None
    reload_predict_end_monotonic: float | None = None

    def __post_init__(self) -> None:
        for name in (
            "child_start_monotonic",
            "request_validated_monotonic",
            "backend_import_complete_monotonic",
            "fit_start_monotonic",
            "fit_end_monotonic",
            "predict_end_monotonic",
            "serialize_end_monotonic",
            "reload_end_monotonic",
            "reload_predict_end_monotonic",
        ):
            val = getattr(self, name)
            if val is not None and val <= 0:
                raise ValueError(f"milestone {name} must be strictly positive or None, got {val}")

    def to_dict(self) -> dict[str, float | None]:
        return {
            "child_start_monotonic": self.child_start_monotonic,
            "request_validated_monotonic": self.request_validated_monotonic,
            "backend_import_complete_monotonic": self.backend_import_complete_monotonic,
            "fit_start_monotonic": self.fit_start_monotonic,
            "fit_end_monotonic": self.fit_end_monotonic,
            "predict_end_monotonic": self.predict_end_monotonic,
            "serialize_end_monotonic": self.serialize_end_monotonic,
            "reload_end_monotonic": self.reload_end_monotonic,
            "reload_predict_end_monotonic": self.reload_predict_end_monotonic,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChildMilestoneTelemetry:
        return cls(
            child_start_monotonic=(
                float(data["child_start_monotonic"])
                if data.get("child_start_monotonic") is not None
                else None
            ),
            request_validated_monotonic=(
                float(data["request_validated_monotonic"])
                if data.get("request_validated_monotonic") is not None
                else None
            ),
            backend_import_complete_monotonic=(
                float(data["backend_import_complete_monotonic"])
                if data.get("backend_import_complete_monotonic") is not None
                else None
            ),
            fit_start_monotonic=(
                float(data["fit_start_monotonic"])
                if data.get("fit_start_monotonic") is not None
                else None
            ),
            fit_end_monotonic=(
                float(data["fit_end_monotonic"])
                if data.get("fit_end_monotonic") is not None
                else None
            ),
            predict_end_monotonic=(
                float(data["predict_end_monotonic"])
                if data.get("predict_end_monotonic") is not None
                else None
            ),
            serialize_end_monotonic=(
                float(data["serialize_end_monotonic"])
                if data.get("serialize_end_monotonic") is not None
                else None
            ),
            reload_end_monotonic=(
                float(data["reload_end_monotonic"])
                if data.get("reload_end_monotonic") is not None
                else None
            ),
            reload_predict_end_monotonic=(
                float(data["reload_predict_end_monotonic"])
                if data.get("reload_predict_end_monotonic") is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class WorkerInputBundle:
    bundle_id: str
    dataset_role: DatasetRole
    train_row_ids: tuple[str, ...]
    train_features: tuple[tuple[float, ...], ...]
    train_targets: tuple[int | str | float, ...]
    eval_row_ids: tuple[str, ...]
    eval_features: tuple[tuple[float, ...], ...]
    feature_names: tuple[str, ...]
    task_type: TaskType = TaskType.BINARY
    schema_version: str = "vixana.v6.worker-input-bundle/1.0"

    def __post_init__(self) -> None:
        require_identity(self.bundle_id, "bundle_id")
        if self.dataset_role is DatasetRole.LOCKED_EVALUATION:
            raise ValueError("LOCKED_EVALUATION dataset role is forbidden for worker input bundle")
        if not self.train_row_ids:
            raise ValueError("worker input bundle requires non-empty train_row_ids")
        if not self.eval_row_ids:
            raise ValueError("worker input bundle requires non-empty eval_row_ids")
        if len(self.train_row_ids) != len(self.train_features):
            raise ValueError("train_row_ids and train_features length mismatch")
        if len(self.train_row_ids) != len(self.train_targets):
            raise ValueError("train_row_ids and train_targets length mismatch")
        if self.task_type is not TaskType.REGRESSION and any(
            type(value) not in (int, str) or (type(value) is str and not value)
            for value in self.train_targets
        ):
            raise ValueError("classification targets must be nonempty source labels or integers")
        if len(self.eval_row_ids) != len(self.eval_features):
            raise ValueError("eval_row_ids and eval_features length mismatch")
        width = len(self.feature_names)
        if width == 0:
            raise ValueError("feature_names cannot be empty")
        for row in self.train_features:
            if len(row) != width:
                raise ValueError("train_features row width mismatch with feature_names")
        for row in self.eval_features:
            if len(row) != width:
                raise ValueError("eval_features row width mismatch with feature_names")
        require_unique(self.train_row_ids, "train_row_ids")
        require_unique(self.eval_row_ids, "eval_row_ids")

    @property
    def evaluation_row_ids_digest(self) -> str:
        return hashlib.sha256(json.dumps(list(self.eval_row_ids)).encode("utf-8")).hexdigest()

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_file(self, path: Path) -> str:
        data = {
            "bundle_id": self.bundle_id,
            "dataset_role": self.dataset_role.value,
            "train_row_ids": list(self.train_row_ids),
            "train_features": [list(row) for row in self.train_features],
            "train_targets": list(self.train_targets),
            "eval_row_ids": list(self.eval_row_ids),
            "eval_features": [list(row) for row in self.eval_features],
            "feature_names": list(self.feature_names),
            "task_type": self.task_type.value,
            "schema_version": self.schema_version,
        }
        encoded = json.dumps(data, indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encoded)
        return hashlib.sha256(encoded).hexdigest()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkerInputBundle:
        task_type = TaskType(data.get("task_type", TaskType.BINARY.value))
        if task_type is TaskType.REGRESSION:
            train_targets = tuple(float(y) for y in data["train_targets"])
        else:
            train_targets = tuple(
                y if type(y) is str else int(y) for y in data["train_targets"]
            )
        return cls(
            bundle_id=str(data["bundle_id"]),
            dataset_role=DatasetRole(data["dataset_role"]),
            train_row_ids=tuple(str(x) for x in data["train_row_ids"]),
            train_features=tuple(tuple(float(v) for v in row) for row in data["train_features"]),
            train_targets=train_targets,
            eval_row_ids=tuple(str(x) for x in data["eval_row_ids"]),
            eval_features=tuple(tuple(float(v) for v in row) for row in data["eval_features"]),
            feature_names=tuple(str(n) for n in data["feature_names"]),
            task_type=task_type,
            schema_version=str(data.get("schema_version", "vixana.v6.worker-input-bundle/1.0")),
        )

    @classmethod
    def from_file(cls, path: Path) -> WorkerInputBundle:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls.from_dict(data)


@dataclass(frozen=True, slots=True)
class WorkerPredictionPayload:
    evaluation_row_ids: tuple[str, ...]
    prediction_kind: PredictionKind
    values: tuple[tuple[float, ...], ...]
    class_order: tuple[str, ...]
    task_manifest_digest: str
    split_manifest_digest: str
    execution_commitment_digest: str
    schema_version: str = "vixana.v6.worker-prediction-payload/1.0"

    def __post_init__(self) -> None:
        if not self.evaluation_row_ids:
            raise ValueError("evaluation_row_ids cannot be empty")
        require_unique(self.evaluation_row_ids, "evaluation_row_ids")
        if len(self.evaluation_row_ids) != len(self.values):
            raise ValueError("evaluation_row_ids and values length mismatch")
        width = len(self.class_order) if self.class_order else 1
        for row in self.values:
            if len(row) != width:
                raise ValueError("prediction value width mismatch with class_order")
        require_digest(self.task_manifest_digest, "task_manifest_digest")
        require_digest(self.split_manifest_digest, "split_manifest_digest")
        require_digest(self.execution_commitment_digest, "execution_commitment_digest")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_file(self, path: Path) -> str:
        data = {
            "evaluation_row_ids": list(self.evaluation_row_ids),
            "prediction_kind": self.prediction_kind.value,
            "values": [list(row) for row in self.values],
            "class_order": list(self.class_order),
            "task_manifest_digest": self.task_manifest_digest,
            "split_manifest_digest": self.split_manifest_digest,
            "execution_commitment_digest": self.execution_commitment_digest,
            "schema_version": self.schema_version,
        }
        encoded = json.dumps(data, indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encoded)
        return hashlib.sha256(encoded).hexdigest()

    @classmethod
    def from_file(cls, path: Path) -> WorkerPredictionPayload:
        data = json.loads(path.read_text(encoding="utf-8"))
        required = {
            "evaluation_row_ids", "prediction_kind", "values", "class_order",
            "task_manifest_digest", "split_manifest_digest",
            "execution_commitment_digest", "schema_version",
        }
        if type(data) is not dict or set(data) != required:
            raise ValueError("worker prediction artifact requires exact fields and no labels")
        return cls(
            evaluation_row_ids=tuple(str(x) for x in data["evaluation_row_ids"]),
            prediction_kind=PredictionKind(data["prediction_kind"]),
            values=tuple(tuple(float(v) for v in row) for row in data["values"]),
            class_order=tuple(str(c) for c in data["class_order"]),
            task_manifest_digest=str(data["task_manifest_digest"]),
            split_manifest_digest=str(data["split_manifest_digest"]),
            execution_commitment_digest=str(data["execution_commitment_digest"]),
            schema_version=str(data.get("schema_version", "vixana.v6.worker-prediction-payload/1.0")),
        )


def align_probability_columns(
    values: tuple[tuple[float, ...], ...],
    native_class_order: tuple[str, ...],
    source_class_order: tuple[str, ...],
) -> tuple[tuple[float, ...], ...]:
    """Map estimator-native probability columns to authenticated source order."""
    if (not source_class_order or len(set(source_class_order)) != len(source_class_order)
            or len(native_class_order) != len(source_class_order)
            or set(native_class_order) != set(source_class_order)):
        raise ValueError("native class domain differs from requested source class domain")
    indices = tuple(native_class_order.index(label) for label in source_class_order)
    if any(len(row) != len(native_class_order) for row in values):
        raise ValueError("native probability width differs from native class order")
    return tuple(tuple(row[index] for index in indices) for row in values)


@dataclass(frozen=True, slots=True)
class ReloadVerificationRecord:
    artifact_digest: str
    original_prediction_payload_digest: str
    reload_prediction_digest: str
    comparison_method_id: str = "EXACT_BITWISE_EQUALITY_V1"
    comparison_passed: bool = False
    class_order: tuple[str, ...] = ()
    evaluation_row_ids_digest: str = ""
    schema_version: str = "vixana.v6.reload-verification/1.0"

    def __post_init__(self) -> None:
        require_digest(self.artifact_digest, "artifact_digest")
        require_digest(self.original_prediction_payload_digest, "original_prediction_payload_digest")
        require_digest(self.reload_prediction_digest, "reload_prediction_digest")
        if self.evaluation_row_ids_digest:
            require_digest(self.evaluation_row_ids_digest, "evaluation_row_ids_digest")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return {
            "artifact_digest": self.artifact_digest,
            "original_prediction_payload_digest": self.original_prediction_payload_digest,
            "reload_prediction_digest": self.reload_prediction_digest,
            "comparison_method_id": self.comparison_method_id,
            "comparison_passed": self.comparison_passed,
            "class_order": list(self.class_order),
            "evaluation_row_ids_digest": self.evaluation_row_ids_digest,
            "schema_version": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReloadVerificationRecord:
        return cls(
            artifact_digest=str(data["artifact_digest"]),
            original_prediction_payload_digest=str(data["original_prediction_payload_digest"]),
            reload_prediction_digest=str(data["reload_prediction_digest"]),
            comparison_method_id=str(data.get("comparison_method_id", "EXACT_BITWISE_EQUALITY_V1")),
            comparison_passed=bool(data["comparison_passed"]),
            class_order=tuple(str(c) for c in data["class_order"]),
            evaluation_row_ids_digest=str(data.get("evaluation_row_ids_digest", "")),
            schema_version=str(data.get("schema_version", "vixana.v6.reload-verification/1.0")),
        )


@dataclass(frozen=True, slots=True)
class RealWorkerFitRequest:
    attempt_id: str
    planned_fit_id: str
    execution_commitment_digest: str
    learner_id: str
    adapter_contract_digest: str
    estimator_configuration: dict[str, object]
    estimator_configuration_digest: str
    task_manifest_digest: str
    split_manifest_digest: str
    seed: int
    thread_limit: int
    input_bundle_path: str
    input_bundle_digest: str
    output_artifact_path: str
    prediction_output_path: str
    expected_prediction_kind: PredictionKind
    expected_class_order: tuple[str, ...]
    evaluation_row_ids_digest: str
    launch_nonce: str
    work_dir: str | None = None
    schema_version: str = "vixana.v6.real-worker-request/1.0"

    def __post_init__(self) -> None:
        require_identity(self.attempt_id, "attempt_id")
        require_identity(self.planned_fit_id, "planned_fit_id")
        require_identity(self.learner_id, "learner_id")
        require_digest(self.execution_commitment_digest, "execution_commitment_digest")
        require_digest(self.adapter_contract_digest, "adapter_contract_digest")
        require_digest(self.estimator_configuration_digest, "estimator_configuration_digest")
        require_digest(self.task_manifest_digest, "task_manifest_digest")
        require_digest(self.split_manifest_digest, "split_manifest_digest")
        require_digest(self.input_bundle_digest, "input_bundle_digest")
        require_digest(self.evaluation_row_ids_digest, "evaluation_row_ids_digest")
        if self.seed < 0:
            raise ValueError("seed must be non-negative")
        if self.thread_limit <= 0:
            raise ValueError("thread_limit must be positive")
        if self.expected_prediction_kind is PredictionKind.PROBABILITY:
            if not self.expected_class_order:
                raise ValueError("expected_class_order cannot be empty for PROBABILITY prediction kind")
            require_unique(self.expected_class_order, "expected_class_order")
        else:
            if self.expected_class_order:
                require_unique(self.expected_class_order, "expected_class_order")
        if not self.output_artifact_path.strip():
            raise ValueError("output_artifact_path cannot be empty")
        if not self.prediction_output_path.strip():
            raise ValueError("prediction_output_path cannot be empty")
        expected_config_digest = canonical_digest(self.estimator_configuration)
        if self.estimator_configuration_digest != expected_config_digest:
            raise ValueError(
                f"estimator_configuration_digest mismatch: expected {expected_config_digest}, got {self.estimator_configuration_digest}"
            )

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return {
            "attempt_id": self.attempt_id,
            "planned_fit_id": self.planned_fit_id,
            "execution_commitment_digest": self.execution_commitment_digest,
            "learner_id": self.learner_id,
            "adapter_contract_digest": self.adapter_contract_digest,
            "estimator_configuration": self.estimator_configuration,
            "estimator_configuration_digest": self.estimator_configuration_digest,
            "task_manifest_digest": self.task_manifest_digest,
            "split_manifest_digest": self.split_manifest_digest,
            "seed": self.seed,
            "thread_limit": self.thread_limit,
            "input_bundle_path": self.input_bundle_path,
            "input_bundle_digest": self.input_bundle_digest,
            "output_artifact_path": self.output_artifact_path,
            "prediction_output_path": self.prediction_output_path,
            "expected_prediction_kind": self.expected_prediction_kind.value,
            "expected_class_order": list(self.expected_class_order),
            "evaluation_row_ids_digest": self.evaluation_row_ids_digest,
            "launch_nonce": self.launch_nonce,
            "work_dir": self.work_dir,
            "schema_version": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RealWorkerFitRequest:
        return cls(
            attempt_id=str(data["attempt_id"]),
            planned_fit_id=str(data["planned_fit_id"]),
            execution_commitment_digest=str(data["execution_commitment_digest"]),
            learner_id=str(data["learner_id"]),
            adapter_contract_digest=str(data["adapter_contract_digest"]),
            estimator_configuration=dict(data["estimator_configuration"]),
            estimator_configuration_digest=str(data["estimator_configuration_digest"]),
            task_manifest_digest=str(data["task_manifest_digest"]),
            split_manifest_digest=str(data["split_manifest_digest"]),
            seed=int(data["seed"]),
            thread_limit=int(data["thread_limit"]),
            input_bundle_path=str(data["input_bundle_path"]),
            input_bundle_digest=str(data["input_bundle_digest"]),
            output_artifact_path=str(data["output_artifact_path"]),
            prediction_output_path=str(data["prediction_output_path"]),
            expected_prediction_kind=PredictionKind(data["expected_prediction_kind"]),
            expected_class_order=tuple(str(c) for c in data["expected_class_order"]),
            evaluation_row_ids_digest=str(data["evaluation_row_ids_digest"]),
            launch_nonce=str(data.get("launch_nonce", "")),
            work_dir=str(data["work_dir"]) if data.get("work_dir") else None,
            schema_version=str(data.get("schema_version", "vixana.v6.real-worker-request/1.0")),
        )


@dataclass(frozen=True, slots=True)
class RealWorkerFitResponse:
    status: str
    reason_code: str
    fit_called: bool
    artifact_path: str | None = None
    artifact_digest: str | None = None
    artifact_bytes: int | None = None
    prediction_output_path: str | None = None
    prediction_payload_digest: str | None = None
    class_order: tuple[str, ...] = ()
    reload_verification: ReloadVerificationRecord | None = None
    milestones: ChildMilestoneTelemetry | None = None
    peak_rss_bytes: int = 0
    cache_bytes: int | None = None
    schema_version: str = "vixana.v6.real-worker-response/1.0"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason_code": self.reason_code,
            "fit_called": self.fit_called,
            "artifact_path": self.artifact_path,
            "artifact_digest": self.artifact_digest,
            "artifact_bytes": self.artifact_bytes,
            "prediction_output_path": self.prediction_output_path,
            "prediction_payload_digest": self.prediction_payload_digest,
            "class_order": list(self.class_order),
            "reload_verification": (
                self.reload_verification.to_dict()
                if self.reload_verification is not None
                else None
            ),
            "milestones": self.milestones.to_dict() if self.milestones is not None else None,
            "peak_rss_bytes": self.peak_rss_bytes,
            "cache_bytes": self.cache_bytes,
            "schema_version": self.schema_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RealWorkerFitResponse:
        reload_dict = data.get("reload_verification")
        reload_rec = (
            ReloadVerificationRecord.from_dict(reload_dict)
            if reload_dict is not None
            else None
        )
        milestones_dict = data.get("milestones")
        milestones = (
            ChildMilestoneTelemetry.from_dict(milestones_dict)
            if milestones_dict is not None
            else None
        )
        return cls(
            status=str(data["status"]),
            reason_code=str(data["reason_code"]),
            fit_called=bool(data.get("fit_called", False)),
            artifact_path=str(data["artifact_path"]) if data.get("artifact_path") else None,
            artifact_digest=str(data["artifact_digest"]) if data.get("artifact_digest") else None,
            artifact_bytes=int(data["artifact_bytes"]) if data.get("artifact_bytes") is not None else None,
            prediction_output_path=(
                str(data["prediction_output_path"])
                if data.get("prediction_output_path")
                else None
            ),
            prediction_payload_digest=(
                str(data["prediction_payload_digest"])
                if data.get("prediction_payload_digest")
                else None
            ),
            class_order=tuple(str(c) for c in data.get("class_order", ())),
            reload_verification=reload_rec,
            milestones=milestones,
            peak_rss_bytes=int(data.get("peak_rss_bytes", 0)),
            cache_bytes=int(data["cache_bytes"]) if data.get("cache_bytes") is not None else None,
            schema_version=str(data.get("schema_version", "vixana.v6.real-worker-response/1.0")),
        )


def construct_prediction_block_from_payload(
    payload: WorkerPredictionPayload,
    *,
    attempt_id: str,
    planned_fit: PlannedFit,
    artifact_digest: str,
    evaluation_scope: EvaluationScope = EvaluationScope.SEARCH,
) -> PredictionBlock:
    """Coordinator-side constructor for immutable PredictionBlock from verified worker payload.

    Crucially, this executes without importing learner backends or loading fitted models.
    """
    fit_lineage = FitLineage(
        training_membership_digest=planned_fit.task_manifest_digest,
        preprocessing_state_digest=planned_fit.split_manifest_digest,
        learner_fit_digest=artifact_digest,
        dataset_digest=planned_fit.task_manifest_digest,
        task_digest=planned_fit.task_manifest_digest,
        configuration_digest=planned_fit.estimator_configuration_digest,
        training_partition_id=None,
        learner_id=planned_fit.learner_id,
        random_seed=planned_fit.seed,
    )
    return PredictionBlock(
        block_id=f"pred_block_{attempt_id}",
        row_ids=payload.evaluation_row_ids,
        values=payload.values,
        class_order=payload.class_order,
        completeness_mask=tuple(True for _ in payload.evaluation_row_ids),
        evaluation_scope=evaluation_scope,
        fit_lineage=fit_lineage,
        prediction_kind=payload.prediction_kind,
        learner_id=planned_fit.learner_id,
    )


@dataclass
class _ActiveWorkerHandle:
    attempt_id: str
    planned_action_id: str
    started: FitAttemptReceipt
    started_at: float
    process: subprocess.Popen[str]
    work_dir: Path | None = None
    artifact_path: Path | None = None
    sealed_input_paths: tuple[Path, ...] = ()
    batch_deadline_is_tighter: bool = False
    cancelled: bool = False
    memory_exceeded: bool = False
    peak_tree_rss_bytes: int = 0
    tree_samples_count: int = 0
    stop_monitoring: threading.Event = field(default_factory=threading.Event)
    monitoring_thread: threading.Thread | None = None
    evidence: WorkerExecutionEvidence | None = None
    lock: threading.RLock = field(default_factory=threading.RLock)
    completion_event: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True, slots=True)
class WorkerExecutionEvidence:
    started_receipt: FitAttemptReceipt
    finished_receipt: FitAttemptReceipt
    outcome: AttemptOutcome
    reason_code: str
    resource_observation: ResourceObservation
    artifact_digest: str | None
    artifact_path: str | None
    worker_exit_code: int | None
    fit_called: bool
    work_dir: str | None = None
    prediction_block: PredictionBlock | None = None
    prediction_path: str | None = None
    prediction_digest: str | None = None
    reload_verification: ReloadVerificationRecord | None = None
    milestones: ChildMilestoneTelemetry | None = None
    os_boundary_observation: dict[str, int | str] | None = None


_ACTIVE_OS_BOUNDARY: ContextVar[CgroupV2Attempt | None] = ContextVar(
    "gate6_active_os_boundary", default=None,
)
_B0_PROTECTED_SLOT_DIRECTORY = Path("/var/lib/vixana-stage2/runs")


def _enforced_execution(method: Callable[..., WorkerExecutionEvidence]) -> Callable[..., WorkerExecutionEvidence]:
    """Hold kernel controls and the slot through every worker return path."""
    @wraps(method)
    def run(self: ScriptedSubprocessCoordinator, *args: object, **kwargs: object) -> WorkerExecutionEvidence:
        if self._policy.memory_mode is not MemoryEnforcementMode.OS_ENFORCED:
            return method(self, *args, **kwargs)
        commitment = kwargs.get("commitment")
        planned_action_id = kwargs.get("planned_action_id")
        if type(commitment) is not ExecutionCommitment or type(planned_action_id) is not str:
            raise Gate6AuthorizationError("OS-enforced execution requires an exact commitment and fit")
        real = not commitment.scripted
        if real:
            authorization = self._authority.get_authorization(commitment.authorization_digest)
            if type(authorization) is not WorkloadAuthorization:
                raise Gate6AuthorizationError("OS-enforced real execution lacks registered authority")
            self._authority.require_registered_real_handoff(
                authorization=authorization, commitment=commitment,
                policy=self._policy, planned_fit_id=planned_action_id,
            )
        if (self._os_cgroup_parent is None
                or (real and self._slot_reservation_directory != _B0_PROTECTED_SLOT_DIRECTORY)):
            raise Gate6AuthorizationError("OS memory enforcement is unavailable without explicit resource and slot parents")
        reservation: Gate6SlotReservation | None = None
        boundary: CgroupV2Attempt | None = None
        token = None
        try:
            inherited = active_slot_reservation()
            if inherited is not None:
                if (inherited.fd < 0 or inherited.commitment_digest != commitment.digest
                        or inherited.protected != real
                        or self._slot_reservation_directory is None
                        or inherited.path.parent != self._slot_reservation_directory.resolve()):
                    raise Gate6AuthorizationError("active execution slot differs from registered workload")
            elif self._slot_reservation_directory is not None:
                reservation = Gate6SlotReservation(
                    self._slot_reservation_directory,
                    commitment_digest=commitment.digest, protected=real,
                )
                reservation.__enter__()
            boundary = CgroupV2Attempt(self._os_cgroup_parent, self._policy, protected=real)
            active_reservation = reservation or inherited
            if active_reservation is not None:
                active_reservation.bind_cgroup(boundary.path)
            token = _ACTIVE_OS_BOUNDARY.set(boundary)
            result = method(self, *args, **kwargs)
            closed = boundary.close()
            boundary = None
            result = replace(result, os_boundary_observation=closed)
            with self._lock:
                self._terminal_evidences[result.started_receipt.attempt_id] = result
                self._terminal_evidences[result.started_receipt.planned_fit_id] = result
            return result
        except ResourceBoundaryUnavailable as exc:
            raise Gate6AuthorizationError(f"OS resource boundary unavailable: {exc}") from exc
        finally:
            if token is not None:
                _ACTIVE_OS_BOUNDARY.reset(token)
            try:
                if boundary is not None and not boundary.is_closed:
                    boundary.close()
            except Exception:
                active_reservation = reservation or active_slot_reservation()
                if active_reservation is not None:
                    active_reservation.mark_unsafe()
                raise
            finally:
                if reservation is not None:
                    reservation.__exit__(None, None, None)
    return run


class ScriptedSubprocessCoordinator:
    """Exercises the production-shaped IPC boundary without learner code."""

    def __init__(
        self,
        *,
        authority: Gate6ExecutionAuthority,
        policy: ResourceExecutionPolicy,
        clock: Callable[[], float] | None = None,
        cache_measurer: Callable[[Path, Path | None], int] | None = None,
        os_cgroup_parent: Path | None = None,
        slot_reservation_directory: Path | None = None,
    ) -> None:
        self._authority = authority
        self._policy = policy
        self._authority.register_resource_policy(policy)
        self._clock: Callable[[], float] = (
            clock if clock is not None else getattr(authority, "_clock", time.monotonic)
        )
        self._cache_measurer = cache_measurer
        self._os_cgroup_parent = os_cgroup_parent
        self._slot_reservation_directory = slot_reservation_directory
        self._lock = threading.RLock()
        self._active_by_attempt_id: dict[str, _ActiveWorkerHandle] = {}
        self._active_by_planned_id: dict[str, _ActiveWorkerHandle] = {}
        self._terminal_evidences: dict[str, WorkerExecutionEvidence] = {}
        self._last_handle: _ActiveWorkerHandle | None = None

    @property
    def authority(self) -> Gate6ExecutionAuthority:
        return self._authority

    @property
    def policy(self) -> ResourceExecutionPolicy:
        return self._policy

    def reserve_serial_slot(self, commitment: ExecutionCommitment) -> Gate6SlotReservation:
        """Reserve the B0 slot after checking its registered real authority."""
        if (self._policy.memory_mode is not MemoryEnforcementMode.OS_ENFORCED
                or self._slot_reservation_directory is None
                or self._slot_reservation_directory != _B0_PROTECTED_SLOT_DIRECTORY):
            raise Gate6AuthorizationError("protected serial slot is unavailable")
        authorization = self._authority.get_authorization(commitment.authorization_digest)
        if type(authorization) is not WorkloadAuthorization:
            raise Gate6AuthorizationError("protected serial slot requires registered real authority")
        self._authority.require_registered_real_handoff(
            authorization=authorization, commitment=commitment, policy=self._policy,
        )
        try:
            protected_worker_identity()
        except ResourceBoundaryUnavailable as exc:
            raise Gate6AuthorizationError(f"protected serial slot is unavailable: {exc}") from exc
        return Gate6SlotReservation(
            self._slot_reservation_directory,
            commitment_digest=commitment.digest, protected=True,
        )

    def close_batch(
        self,
        *,
        commitment: ExecutionCommitment,
        monotonic_time: float | None = None,
    ) -> BatchStopRecord:
        return self._authority.close_batch(
            commitment=commitment,
            monotonic_time=monotonic_time,
        )

    def close_batch_if_ready(
        self,
        *,
        commitment: ExecutionCommitment,
        monotonic_time: float | None = None,
    ) -> BatchStopRecord | None:
        return self._authority.close_batch_if_ready(
            commitment=commitment,
            monotonic_time=monotonic_time,
        )

    def reconcile_replayed_attempt(
        self,
        commitment: ExecutionCommitment | str,
        planned_fit_id: str,
        *,
        current_boot_id: str | None = None,
        timeout_seconds: float = 3.0,
        poll_interval: float = 0.05,
        probe_fn: Any = None,
        killpg_fn: Any = None,
    ) -> tuple[WorkerReconciliationObservation, FitAttemptReceipt | None]:
        reconciler = Gate6WorkerReconciler(
            current_boot_id=current_boot_id,
            timeout_seconds=timeout_seconds,
            poll_interval=poll_interval,
            probe_fn=probe_fn,
            killpg_fn=killpg_fn,
        )
        return reconciler.reconcile_attempt(self._authority, commitment, planned_fit_id)

    @property
    def _is_tree_monitoring_required(self) -> bool:
        return (
            self._policy.required_memory_scope is MemoryMeasurementScope.PROCESS_TREE
            or self._policy.memory_mode is MemoryEnforcementMode.BEST_EFFORT_LIMIT
        )

    def create_attempt_work_dir(
        self,
        base_dir: Path,
        *,
        attempt_id: str,
    ) -> Path:
        """Creates an isolated dedicated work directory for a specific attempt."""
        work_dir = (base_dir / f"work_{attempt_id}").resolve()
        work_dir.mkdir(parents=True, exist_ok=True)
        return work_dir

    def cleanup_attempt(
        self,
        evidence_or_identity: WorkerExecutionEvidence | str,
        *,
        preserve_artifact: bool = True,
    ) -> bool:
        """Cleans up attempt-local temporary/cache files.

        If preserve_artifact is True, the accepted artifact is preserved.
        Returns True if cleanup succeeded, False if an error occurred.
        """
        evidence: WorkerExecutionEvidence | None = None
        if isinstance(evidence_or_identity, WorkerExecutionEvidence):
            evidence = evidence_or_identity
        else:
            with self._lock:
                evidence = self._terminal_evidences.get(evidence_or_identity)

        if evidence is None or evidence.work_dir is None:
            return True

        work_dir = Path(evidence.work_dir)
        if not work_dir.is_dir():
            return True

        preserved_resolved: Path | None = None
        if preserve_artifact and evidence.artifact_path is not None:
            p = Path(evidence.artifact_path)
            try:
                if p.is_file() or os.path.islink(p):
                    preserved_resolved = p.resolve()
            except Exception:
                pass

        success = True
        try:
            for root, dirs, files in os.walk(work_dir, topdown=False, followlinks=False):
                for file_name in files:
                    file_path = Path(root) / file_name
                    try:
                        resolved_f = file_path.resolve()
                        if preserved_resolved is not None and resolved_f == preserved_resolved:
                            continue
                        if os.path.islink(file_path) or file_path.is_file():
                            file_path.unlink()
                    except Exception:
                        success = False
                for dir_name in dirs:
                    dir_path = Path(root) / dir_name
                    try:
                        resolved_d = dir_path.resolve()
                        if preserved_resolved is not None and (
                            preserved_resolved == resolved_d
                            or preserved_resolved.is_relative_to(resolved_d)
                        ):
                            continue
                        dir_path.rmdir()
                    except Exception:
                        pass
        except Exception:
            success = False
        return success

    def _measure_cache(
        self, work_dir: Path, artifact_path: Path | None = None,
        *, sealed_input_paths: tuple[Path, ...] = (),
    ) -> int:
        if self._cache_measurer is not None and not sealed_input_paths:
            return self._cache_measurer(work_dir, artifact_path)
        return _measure_cache_bytes(
            work_dir, artifact_path, excluded_paths=sealed_input_paths,
        )

    def _safe_measure_cache(
        self, work_dir: Path | None, artifact_path: Path | None = None,
        *, sealed_input_paths: tuple[Path, ...] = (),
    ) -> int | None:
        if work_dir is None or not work_dir.is_dir():
            return None
        try:
            return self._measure_cache(
                work_dir, artifact_path, sealed_input_paths=sealed_input_paths,
            )
        except Exception:
            return None

    @_enforced_execution
    def execute(
        self,
        *,
        commitment: ExecutionCommitment,
        planned_action_id: str,
        action: str = "SUCCESS",
        artifact_path: Path,
        work_dir: Path | None = None,
        cache_files: list[dict[str, object]] | None = None,
        artifact_payload: str | None = None,
        sleep_seconds: float = 0.0,
        monotonic_time: float | None = None,
        mode: WorkerExecutionMode | str | None = None,
        real_request: RealWorkerFitRequest | dict[str, object] | None = None,
        isolated_search_workspace: Path | None = None,
        isolation_readiness_path: Path | None = None,
        expected_isolation_readiness_digest: str | None = None,
        planned_fit: PlannedFit | None = None,
        **extra_request_kwargs: object,
    ) -> WorkerExecutionEvidence:
        has_procfs = _is_linux_procfs_available()
        has_boot_id = _is_linux_boot_id_available()
        try:
            self._policy.require_capabilities(
                worker_measurement=True,
                process_tree_measurement=has_procfs,
                best_effort_termination=has_procfs,
                os_enforcement=_ACTIVE_OS_BOUNDARY.get() is not None,
            )
        except RuntimeError as exc:
            raise Gate6AuthorizationError(f"Resource capability refusal: {exc}") from exc

        if self._authority.ledger.directory is not None:
            if not has_procfs or not has_boot_id:
                raise Gate6AuthorizationError(
                    "Durable Gate 6 ledger requires Linux physical worker identity capability (procfs and boot_id)"
                )

        if mode is not None:
            resolved_mode = WorkerExecutionMode(mode)
        else:
            resolved_mode = (
                WorkerExecutionMode.SCRIPTED
                if commitment.scripted
                else WorkerExecutionMode.REAL_FIT
            )

        if commitment.scripted and resolved_mode is WorkerExecutionMode.REAL_FIT:
            raise Gate6AuthorizationError(
                "Commitment is scripted; cannot dispatch REAL_FIT mode"
            )
        if not commitment.scripted and resolved_mode is WorkerExecutionMode.SCRIPTED:
            raise Gate6AuthorizationError(
                "Commitment is real-fit; cannot dispatch SCRIPTED mode"
            )

        if work_dir is not None:
            designated_work_dir = Path(work_dir).resolve()
        else:
            designated_work_dir = artifact_path.parent.resolve()
        designated_work_dir.mkdir(parents=True, exist_ok=True)

        if artifact_path.is_absolute():
            effective_artifact_path = artifact_path
        else:
            effective_artifact_path = designated_work_dir / artifact_path
        sealed_input_paths: tuple[Path, ...] = ()

        real_req_obj: RealWorkerFitRequest | None = None
        if resolved_mode is WorkerExecutionMode.SCRIPTED:
            worker_module = "backend.automl.v6.gate6_worker_child"
            worker_identity = "gate6_scripted_worker_child/1.0"
            request_payload: dict[str, object] = {
                "action": action,
                "artifact_path": str(effective_artifact_path),
                "work_dir": str(designated_work_dir),
                "sleep_seconds": sleep_seconds,
            }
            if cache_files is not None:
                request_payload["cache_files"] = cache_files
            if artifact_payload is not None:
                request_payload["artifact_payload"] = artifact_payload
            if extra_request_kwargs:
                request_payload.update(extra_request_kwargs)
        else:
            worker_module = "backend.automl.v6.gate6_real_worker_child"
            worker_identity = "gate6_real_worker_child/1.0"
            if real_request is None:
                raise Gate6AuthorizationError("REAL_FIT mode requires real_request")
            if isinstance(real_request, RealWorkerFitRequest):
                req_dict = real_request.to_dict()
                real_req_obj = real_request
            elif isinstance(real_request, dict):
                req_dict = dict(real_request)
                if "work_dir" not in req_dict or not req_dict["work_dir"]:
                    req_dict["work_dir"] = str(designated_work_dir)
                if "output_artifact_path" not in req_dict:
                    req_dict["output_artifact_path"] = str(effective_artifact_path)
                real_req_obj = RealWorkerFitRequest.from_dict(req_dict)
            else:
                raise Gate6AuthorizationError("Invalid real_request type")
            registered_authorization = self._authority.get_authorization(commitment.authorization_digest)
            if (type(registered_authorization) is not WorkloadAuthorization
                    or planned_fit is None
                    or planned_fit not in registered_authorization.planned_fits
                    or planned_fit.planned_fit_id != planned_action_id
                    or real_req_obj.planned_fit_id != planned_action_id
                    or real_req_obj.execution_commitment_digest != commitment.digest
                    or real_req_obj.learner_id != planned_fit.learner_id
                    or real_req_obj.adapter_contract_digest != planned_fit.adapter_contract_digest
                    or real_req_obj.estimator_configuration_digest != planned_fit.estimator_configuration_digest
                    or real_req_obj.task_manifest_digest != planned_fit.task_manifest_digest
                    or real_req_obj.split_manifest_digest != planned_fit.split_manifest_digest
                    or real_req_obj.seed != planned_fit.seed
                    or real_req_obj.thread_limit != self._policy.cpu_threads
                    or commitment.resource_execution_policy_digest != self._policy.digest):
                raise Gate6AuthorizationError("real worker request differs from registered fit or resource policy")
            self._authority.require_registered_real_handoff(
                authorization=registered_authorization, commitment=commitment,
                policy=self._policy, planned_fit_id=planned_action_id,
            )
            request_payload = req_dict

        launch_argv = [sys.executable, "-m", worker_module]
        if resolved_mode is WorkerExecutionMode.REAL_FIT and real_req_obj is not None:
            candidate_bundle = Path(real_req_obj.input_bundle_path)
            if candidate_bundle.is_file() and candidate_bundle.stat().st_size <= 32 * 1024 * 1024:
                candidate_raw = json.loads(candidate_bundle.read_text(encoding="utf-8"))
                if (candidate_raw.get("schema_version") == "vixana.v6.worker-control-reference-bundle/2.0"
                        and candidate_raw.get("evaluation_scope") == "SEARCH"
                        and isolated_search_workspace is None):
                    raise Gate6AuthorizationError("successor scoped search requires OS isolation")
        if isolated_search_workspace is not None:
            if isolation_readiness_path is None or expected_isolation_readiness_digest is None:
                raise Gate6AuthorizationError("successor search requires sealed pre-run isolation readiness")
            from .successor_isolation import isolated_search_argv, verify_isolation_readiness
            readiness = verify_isolation_readiness(
                isolation_readiness_path, expected_isolation_readiness_digest,
                repeat_probe=True,
            )
            if resolved_mode is not WorkerExecutionMode.REAL_FIT or real_req_obj is None:
                raise Gate6AuthorizationError("isolated search requires a real-fit request")
            search_root = Path(isolated_search_workspace).absolute()
            if search_root != designated_work_dir:
                raise Gate6AuthorizationError("isolated search workspace differs from work directory")
            if Path(real_req_obj.work_dir).resolve() != search_root or Path(real_req_obj.output_artifact_path).resolve() != effective_artifact_path.resolve():
                raise Gate6AuthorizationError("isolated search request and coordinator custody paths differ")
            for path_value in (
                real_req_obj.input_bundle_path,
                real_req_obj.output_artifact_path,
                real_req_obj.prediction_output_path,
            ):
                path = Path(path_value)
                if ".." in path.parts or not path.is_absolute() or not path.resolve().is_relative_to(search_root):
                    raise Gate6AuthorizationError("isolated search request path escapes workspace")
            bundle_path = Path(real_req_obj.input_bundle_path)
            if bundle_path.name != "input_bundle.json" or not bundle_path.is_file():
                raise Gate6AuthorizationError("isolated search input bundle missing")
            if (self._policy.max_control_bundle_bytes is None
                    or bundle_path.stat().st_size > self._policy.max_control_bundle_bytes):
                raise Gate6AuthorizationError("isolated search input bundle exceeds structured limit")
            bundle_bytes = bundle_path.read_bytes()
            if hashlib.sha256(bundle_bytes).hexdigest() != real_req_obj.input_bundle_digest:
                raise Gate6AuthorizationError("isolated search input bundle digest mismatch")
            raw_bundle = json.loads(bundle_bytes)
            if (raw_bundle.get("schema_version") != "vixana.v6.worker-control-reference-bundle/2.0"
                    or raw_bundle.get("search_scope_proof_path") != "/work/scope_proof.json"
                    or raw_bundle.get("search_scope_proof_digest") is None
                    or raw_bundle.get("feature_identity_map_dict") is None
                    or raw_bundle.get("feature_identity_map_digest") is None
                    or raw_bundle.get("evaluation_scope") != "SEARCH"):
                raise Gate6AuthorizationError("isolated search requires scoped /2.0 worker reference")
            sealed_input_paths = tuple(search_root / name for name in (
                "search.arrow", "search_split.json", "search_manifest.json",
                "scope_proof.json", "input_bundle.json",
            ))
            if self._policy.max_input_materialization_bytes is None:
                raise Gate6AuthorizationError("INPUT_MATERIALIZATION_CEILING_REQUIRED")
            scoped_arrow = sealed_input_paths[0]
            if scoped_arrow.is_symlink() or not scoped_arrow.is_file():
                raise Gate6AuthorizationError("isolated search Arrow input missing or unsafe")
            if scoped_arrow.stat().st_size > self._policy.max_input_materialization_bytes:
                raise Gate6AuthorizationError("INPUT_MATERIALIZATION_SIZE_EXCEEDED")
            for sealed_path in sealed_input_paths:
                if sealed_path.is_symlink() or not sealed_path.is_file():
                    raise Gate6AuthorizationError("isolated search sealed input missing or unsafe")
            launch_argv = isolated_search_argv(
                search_root,
                launch_argv,
                allowed_files=(
                    "search.arrow", "search_split.json", "search_manifest.json",
                    "scope_proof.json", "input_bundle.json",
                ),
                mount_at_host_path=True,
                readiness=readiness,
                thread_environment=self._policy.thread_environment,
            )
            worker_identity = "gate6_real_worker_child_isolated_search/1.0"

        environment = os.environ.copy()
        environment.pop("_VIXANA_PRIVATE_RESOLVER_HOOK", None)
        environment.update(dict(self._policy.thread_environment))

        intent = self._authority.prepare_launch_intent(
            commitment=commitment,
            planned_fit_id=planned_action_id,
            policy=self._policy,
            monotonic_time=monotonic_time,
        )

        launch_boundary_monotonic = (
            monotonic_time if monotonic_time is not None else self._clock()
        )

        admissible = self._authority.check_rule2_at_boundary(
            commitment, launch_boundary_monotonic
        )
        if not admissible:
            self._authority.abort_launch_intent(
                intent=intent,
                reason_code="RULE2_USABLE_DEADLINE_EXCEEDED",
                monotonic_time=launch_boundary_monotonic,
            )
            raise Gate6AuthorizationError(
                "BATCH_USABLE_DEADLINE_INSUFFICIENT: attempt cannot complete before usable deadline"
            )

        environment["VIXANA_GATE6_LAUNCH_NONCE"] = intent.launch_nonce
        request_payload["launch_nonce"] = intent.launch_nonce
        if resolved_mode is WorkerExecutionMode.REAL_FIT:
            # The ledger allocates the authoritative attempt ID at launch intent.
            # Send that same ID to the child so its request digest, physical
            # proof, and started/terminal receipts describe one attempt.
            request_payload["attempt_id"] = intent.attempt_id
        if isolated_search_workspace is not None:
            extra_bwrap_args: list[str] = [
                "--setenv", "VIXANA_GATE6_LAUNCH_NONCE", intent.launch_nonce,
            ]
            from .physical_fit_execution_root_registry import (
                ENV_EXECUTION_ROOT_REGISTRY,
                active_registry_ledger_path,
            )
            ledger_path = active_registry_ledger_path()
            if ledger_path is not None and ledger_path.is_file():
                ledger_resolved = ledger_path.resolve(strict=False)
                for parent in reversed(ledger_resolved.parents):
                    if parent != Path("/") and str(parent) not in {"/home", str(Path.home())}:
                        extra_bwrap_args.extend(("--dir", str(parent)))
                extra_bwrap_args.extend((
                    "--ro-bind", str(ledger_resolved), str(ledger_resolved),
                    "--setenv", ENV_EXECUTION_ROOT_REGISTRY, str(ledger_resolved),
                ))
            option_end = launch_argv.index("--")
            launch_argv[option_end:option_end] = extra_bwrap_args

        boundary = _ACTIVE_OS_BOUNDARY.get()
        slot_reservation = active_slot_reservation()
        launch_credentials: dict[str, Any] = {}
        if boundary is not None and boundary.worker_identity is not None:
            launch_credentials = {
                "user": boundary.worker_identity[0], "group": boundary.worker_identity[1],
                "extra_groups": (),
            }
        gate_read: int | None = None
        gate_write: int | None = None
        if boundary is not None:
            # Only this tiny launcher runs before the parent installs the
            # worker PID in the cgroup. It cannot read a fit request.
            gate_read, gate_write = os.pipe()
            gate_code = (
                "import os,sys; fd=int(sys.argv[1]); "
                "signal=os.read(fd,1); os.close(fd); "
                "sys.exit(125) if signal != b'x' else None; "
                "os.execv(sys.argv[2],sys.argv[2:])"
            )
            launch_argv = [sys.executable, "-I", "-S", "-c", gate_code,
                           str(gate_read), *launch_argv]
        process: subprocess.Popen[str] | None = None
        handle: _ActiveWorkerHandle | None = None
        try:
            process = subprocess.Popen(
                launch_argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=environment,
                start_new_session=True,
                pass_fds=tuple(fd for fd in (
                    gate_read,
                    slot_reservation.fd if slot_reservation is not None and not launch_credentials else None,
                ) if fd is not None),
                **launch_credentials,
            )
            if gate_read is not None:
                os.close(gate_read)
                gate_read = None
            if boundary is not None:
                try:
                    boundary.attach_waiting_process(process.pid)
                    os.write(gate_write, b"x")
                except Exception:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.communicate(timeout=2.0)
                    raise
                finally:
                    os.close(gate_write)
                    gate_write = None
        except Exception as popen_exc:
            if gate_read is not None:
                os.close(gate_read)
            if gate_write is not None:
                os.close(gate_write)
            started = self._authority.start_attempt(
                commitment=commitment,
                planned_fit_id=planned_action_id,
                worker_identity=worker_identity,
                policy=self._policy,
                monotonic_time=launch_boundary_monotonic,
                launch_boundary_monotonic=launch_boundary_monotonic,
                intent=intent,
                process_created=False,
                launch_error=str(popen_exc),
            )
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.WORKER_LAUNCH_FAILED,
                reason_code=f"WORKER_LAUNCH_FAILED:{type(popen_exc).__name__}",
                started_at=launch_boundary_monotonic,
                exit_code=None,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(None, evidence)
            return evidence

        physical_identity: LinuxPhysicalWorkerIdentity | None = None
        if has_procfs and has_boot_id:
            try:
                identity_pid = (_isolated_namespace_worker_pid(process.pid)
                                if isolated_search_workspace is not None else process.pid)
                physical_identity = _capture_linux_physical_identity(
                    identity_pid, intent.launch_nonce
                )
            except Exception as ident_exc:
                if self._authority.ledger.directory is not None:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except Exception:
                        process.kill()
                    process.communicate()
                    raise RuntimeError(
                        f"failed to capture physical identity: {ident_exc}"
                    ) from ident_exc

        try:
            started = self._authority.start_attempt(
                commitment=commitment,
                planned_fit_id=planned_action_id,
                worker_identity=worker_identity,
                policy=self._policy,
                monotonic_time=launch_boundary_monotonic,
                launch_boundary_monotonic=launch_boundary_monotonic,
                intent=intent,
                physical_identity=physical_identity,
                process_created=True,
            )
        except Exception as started_exc:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass
            try:
                process.communicate(timeout=2.0)
            except Exception:
                pass
            raise started_exc

        if resolved_mode is WorkerExecutionMode.REAL_FIT:
            from .physical_fit_provenance import PROOF_SCHEMA, gate6_proof_path
            from .manifest import write_json_exclusive
            import uuid
            try:
                effective_request = RealWorkerFitRequest.from_dict(request_payload)
                registered_authorization = self._authority.get_authorization(commitment.authorization_digest)
                if registered_authorization is None:
                    raise Gate6AuthorizationError("registered Gate6 authorization required for physical fit proof")
                proof = {
                    "schema_version": PROOF_SCHEMA,
                    "provenance_class": "GATE6_AUTHORIZED_FIT",
                    "fit_identity": uuid.uuid4().hex,
                    "nonce": effective_request.launch_nonce,
                    "request_identity": effective_request.digest,
                    "input_identity": effective_request.input_bundle_digest,
                    "learner_identity": effective_request.learner_id,
                    "model_configuration_identity": effective_request.estimator_configuration_digest,
                    "work_dir_identity": str(designated_work_dir),
                    "gate6_started_receipt_digest": started.digest,
                    "planned_fit_id": effective_request.planned_fit_id,
                    "attempt_id": started.attempt_id,
                    "commitment_digest": effective_request.execution_commitment_digest,
                    "purpose": registered_authorization.purpose,
                }
                write_json_exclusive(gate6_proof_path(designated_work_dir, effective_request.launch_nonce), proof)
            except Exception as provenance_exc:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except Exception:
                    process.kill()
                try:
                    process.communicate(timeout=2.0)
                except Exception:
                    pass
                evidence = self._finish_failure(
                    started=started, outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code=f"FIT_PROVENANCE_WRITE_FAILED:{type(provenance_exc).__name__}",
                    started_at=launch_boundary_monotonic, exit_code=process.returncode,
                    work_dir=str(designated_work_dir), fit_called=False,
                )
                self._record_terminal(None, evidence)
                return evidence

        timing = self._authority.get_batch_timing(commitment)
        per_attempt_timeout = self._policy.per_attempt_wall_seconds
        batch_deadline_is_tighter = False
        effective_timeout = per_attempt_timeout

        if timing is not None:
            now_mono = self._clock()
            remaining_usable = timing.usable_attempt_deadline_monotonic - now_mono
            if remaining_usable <= per_attempt_timeout:
                effective_timeout = max(0.0, remaining_usable)
                batch_deadline_is_tighter = True

        handle = _ActiveWorkerHandle(
            attempt_id=started.attempt_id,
            planned_action_id=planned_action_id,
            started=started,
            started_at=launch_boundary_monotonic,
            process=process,
            work_dir=designated_work_dir,
            artifact_path=effective_artifact_path,
            sealed_input_paths=sealed_input_paths,
            batch_deadline_is_tighter=batch_deadline_is_tighter,
        )
        with self._lock:
            self._active_by_attempt_id[started.attempt_id] = handle
            self._active_by_planned_id[planned_action_id] = handle
            self._last_handle = handle

        if self._is_tree_monitoring_required:
            handle.monitoring_thread = threading.Thread(
                target=self._run_memory_monitor,
                args=(handle,),
                daemon=True,
            )
            handle.monitoring_thread.start()

        stdout = ""
        stderr = ""
        exit_code: int | None = None
        started_at = launch_boundary_monotonic
        try:
            stdout, stderr = process.communicate(
                json.dumps(request_payload),
                timeout=effective_timeout,
            )
            exit_code = process.returncode
        except subprocess.TimeoutExpired:
            self._stop_monitor(handle)
            if handle is not None:
                with handle.lock:
                    if handle.cancelled:
                        return self._finalize_cancellation(handle)
                    if handle.memory_exceeded:
                        return self._finalize_memory_exceeded(handle, exit_code)
            if process is not None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                stdout, stderr = process.communicate()
                exit_code = process.returncode
            if effective_artifact_path.is_file() or os.path.islink(effective_artifact_path):
                try:
                    effective_artifact_path.unlink()
                except Exception:
                    pass
            tree_mon = self._is_tree_monitoring_required
            peak_rss = (
                handle.peak_tree_rss_bytes
                if (handle is not None and handle.peak_tree_rss_bytes > 0)
                else None
            )
            timeout_reason = (
                "BATCH_USABLE_DEADLINE_EXCEEDED"
                if (handle is not None and handle.batch_deadline_is_tighter)
                else "WORKER_WALL_CLOCK_EXCEEDED"
            )
            measured_cache = self._safe_measure_cache(designated_work_dir, effective_artifact_path, sealed_input_paths=sealed_input_paths)
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.TIMED_OUT,
                reason_code=timeout_reason,
                started_at=started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                cache_bytes=measured_cache,
                tree_monitored=tree_mon,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence
        except Exception as exc:
            self._stop_monitor(handle)
            if handle is not None:
                with handle.lock:
                    if handle.cancelled:
                        return self._finalize_cancellation(handle)
                    if handle.memory_exceeded:
                        return self._finalize_memory_exceeded(handle, exit_code)
            if process is not None and process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=self._policy.cancellation_grace_seconds)
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.FIT_FAILED,
                reason_code=f"WORKER_COMMUNICATION_FAILED:{type(exc).__name__}",
                started_at=started_at,
                exit_code=exit_code,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence

        if handle is not None:
            self._stop_monitor(handle)
            with handle.lock:
                if handle.cancelled:
                    return self._finalize_cancellation(handle)
                if handle.memory_exceeded:
                    return self._finalize_memory_exceeded(handle, exit_code)

        now_mono = self._clock()
        if timing is not None and now_mono > timing.usable_attempt_deadline_monotonic:
            if effective_artifact_path.is_file() or os.path.islink(effective_artifact_path):
                try:
                    effective_artifact_path.unlink()
                except Exception:
                    pass
            tree_mon = self._is_tree_monitoring_required
            peak_rss = (
                handle.peak_tree_rss_bytes
                if (handle is not None and handle.peak_tree_rss_bytes > 0)
                else None
            )
            measured_cache = self._safe_measure_cache(designated_work_dir, effective_artifact_path, sealed_input_paths=sealed_input_paths)
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.TIMED_OUT,
                reason_code="BATCH_USABLE_DEADLINE_EXCEEDED",
                started_at=started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                cache_bytes=measured_cache,
                tree_monitored=tree_mon,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence

        elapsed = max(0.0, self._clock() - started_at)
        pids_limited = boundary is not None and int(boundary.snapshot()["pids_events_max"]) > 0
        if pids_limited:
            if effective_artifact_path.is_file() or os.path.islink(effective_artifact_path):
                try:
                    effective_artifact_path.unlink()
                except Exception:
                    pass
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.RESOURCE_LIMIT_EXCEEDED,
                reason_code="CGROUP_PIDS_MAX_EXCEEDED",
                started_at=started_at,
                exit_code=exit_code,
                tree_monitored=True,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence
        if exit_code != 0:
            if effective_artifact_path.is_file() or os.path.islink(effective_artifact_path):
                try:
                    effective_artifact_path.unlink()
                except Exception:
                    pass
            peak_rss = handle.peak_tree_rss_bytes if (handle is not None and handle.peak_tree_rss_bytes > 0) else None
            measured_cache = self._safe_measure_cache(designated_work_dir, effective_artifact_path, sealed_input_paths=sealed_input_paths)
            oom_killed = boundary is not None and boundary.snapshot()["oom_kill_count"] > 0
            if oom_killed:
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.RESOURCE_LIMIT_EXCEEDED,
                    reason_code="CGROUP_MEMORY_OOM_KILLED",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    cache_bytes=measured_cache,
                    tree_monitored=True,
                    work_dir=str(designated_work_dir),
                )
            elif exit_code == 3:
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code="WORKER_LAUNCH_NONCE_MISMATCH",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    cache_bytes=measured_cache,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                )
            else:
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.FIT_FAILED,
                    reason_code=f"WORKER_EXIT_{exit_code}:{stderr[:120]}",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    cache_bytes=measured_cache,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                )
            self._record_terminal(handle, evidence)
            return evidence
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            if effective_artifact_path.is_file() or os.path.islink(effective_artifact_path):
                try:
                    effective_artifact_path.unlink()
                except Exception:
                    pass
            measured_cache = self._safe_measure_cache(designated_work_dir, effective_artifact_path, sealed_input_paths=sealed_input_paths)
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.INTEGRITY_FAILED,
                reason_code="MALFORMED_WORKER_IPC",
                started_at=started_at,
                exit_code=exit_code,
                cache_bytes=measured_cache,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence

        status = str(payload.get("status", ""))
        if status == "FIT_FAILED":
            if effective_artifact_path.is_file() or os.path.islink(effective_artifact_path):
                try:
                    effective_artifact_path.unlink()
                except Exception:
                    pass
            if self._is_tree_monitoring_required:
                peak_rss = handle.peak_tree_rss_bytes if (handle is not None and handle.peak_tree_rss_bytes > 0) else int(payload["peak_rss_bytes"])
            else:
                peak_rss = int(payload["peak_rss_bytes"])
            measured_cache = self._safe_measure_cache(designated_work_dir, effective_artifact_path, sealed_input_paths=sealed_input_paths)
            raw_milestones = payload.get("milestones")
            parsed_milestones = (
                ChildMilestoneTelemetry.from_dict(raw_milestones)
                if isinstance(raw_milestones, dict)
                else None
            )
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.FIT_FAILED,
                reason_code=str(payload.get("reason_code", "FIT_FAILED")),
                started_at=started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                cache_bytes=measured_cache,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
                fit_called=bool(payload.get("fit_called", True)),
                milestones=parsed_milestones,
            )
            self._record_terminal(handle, evidence)
            return evidence
        if status != "COMPLETED":
            if effective_artifact_path.is_file() or os.path.islink(effective_artifact_path):
                try:
                    effective_artifact_path.unlink()
                except Exception:
                    pass
            measured_cache = self._safe_measure_cache(designated_work_dir, effective_artifact_path, sealed_input_paths=sealed_input_paths)
            raw_milestones = payload.get("milestones")
            parsed_milestones = (
                ChildMilestoneTelemetry.from_dict(raw_milestones)
                if isinstance(raw_milestones, dict)
                else None
            )
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.INTEGRITY_FAILED,
                reason_code=str(payload.get("reason_code") or "UNEXPECTED_WORKER_STATUS"),
                started_at=started_at,
                exit_code=exit_code,
                cache_bytes=measured_cache,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
                fit_called=bool(payload.get("fit_called", False)),
                milestones=parsed_milestones,
            )
            self._record_terminal(handle, evidence)
            return evidence

        if self._is_tree_monitoring_required:
            peak_rss = handle.peak_tree_rss_bytes if (handle is not None and handle.peak_tree_rss_bytes > 0) else int(payload["peak_rss_bytes"])
        else:
            peak_rss = int(payload["peak_rss_bytes"])

        # Tier 1: Artifact integrity & custody validation
        if os.path.islink(effective_artifact_path):
            try:
                effective_artifact_path.unlink()
            except Exception:
                pass
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.INTEGRITY_FAILED,
                reason_code="ARTIFACT_PATH_OUTSIDE_CUSTODY",
                started_at=started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence

        try:
            resolved_art = effective_artifact_path.resolve()
            resolved_work = designated_work_dir.resolve()
            inside_custody = resolved_art.is_relative_to(resolved_work) and resolved_art != resolved_work
        except Exception:
            inside_custody = False

        if not inside_custody:
            if effective_artifact_path.is_file() or os.path.islink(effective_artifact_path):
                try:
                    effective_artifact_path.unlink()
                except Exception:
                    pass
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.INTEGRITY_FAILED,
                reason_code="ARTIFACT_PATH_OUTSIDE_CUSTODY",
                started_at=started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence

        if "artifact_path" in payload:
            reported_p = Path(str(payload["artifact_path"]))
            try:
                reported_resolved = reported_p.resolve()
                if reported_resolved != resolved_art or not reported_resolved.is_relative_to(resolved_work):
                    if effective_artifact_path.is_file():
                        try:
                            effective_artifact_path.unlink()
                        except Exception:
                            pass
                    evidence = self._finish_failure(
                        started=started,
                        outcome=AttemptOutcome.INTEGRITY_FAILED,
                        reason_code="ARTIFACT_PATH_OUTSIDE_CUSTODY",
                        started_at=started_at,
                        exit_code=exit_code,
                        peak_rss_bytes=peak_rss,
                        tree_monitored=self._is_tree_monitoring_required,
                        work_dir=str(designated_work_dir),
                    )
                    self._record_terminal(handle, evidence)
                    return evidence
            except Exception:
                pass

        if not effective_artifact_path.is_file():
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.INTEGRITY_FAILED,
                reason_code="ARTIFACT_MISSING_AFTER_WORKER_EXIT",
                started_at=started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence

        artifact_bytes = effective_artifact_path.read_bytes()
        artifact_digest = hashlib.sha256(artifact_bytes).hexdigest()
        if artifact_digest != payload.get("artifact_digest"):
            try:
                effective_artifact_path.unlink()
            except Exception:
                pass
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.INTEGRITY_FAILED,
                reason_code="ARTIFACT_DIGEST_MISMATCH",
                started_at=started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence

        # Tier 2: Artifact size limit validation
        if len(artifact_bytes) > self._policy.max_artifact_bytes:
            try:
                effective_artifact_path.unlink()
            except Exception:
                pass
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.RESOURCE_LIMIT_EXCEEDED,
                reason_code="ARTIFACT_SIZE_EXCEEDED",
                started_at=started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence

        # Tier 3: Cache / temp footprint measurement & limit validation
        try:
            cache_bytes = self._measure_cache(designated_work_dir, effective_artifact_path, sealed_input_paths=sealed_input_paths)
        except Exception:
            cache_bytes = None

        if cache_bytes is None:
            try:
                effective_artifact_path.unlink()
            except Exception:
                pass
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.INTEGRITY_FAILED,
                reason_code="CACHE_MEASUREMENT_FAILED",
                started_at=started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                cache_bytes=None,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence

        if cache_bytes > self._policy.max_cache_bytes:
            try:
                effective_artifact_path.unlink()
            except Exception:
                pass
            evidence = self._finish_failure(
                started=started,
                outcome=AttemptOutcome.RESOURCE_LIMIT_EXCEEDED,
                reason_code="CACHE_SIZE_EXCEEDED",
                started_at=started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                cache_bytes=cache_bytes,
                tree_monitored=self._is_tree_monitoring_required,
                work_dir=str(designated_work_dir),
            )
            self._record_terminal(handle, evidence)
            return evidence

        reload_rec: ReloadVerificationRecord | None = None
        prediction_block: PredictionBlock | None = None
        pred_path_resolved: Path | None = None
        pred_digest: str | None = None

        if resolved_mode is WorkerExecutionMode.REAL_FIT:
            reload_dict = payload.get("reload_verification")
            if not reload_dict or not isinstance(reload_dict, dict):
                if effective_artifact_path.is_file():
                    try:
                        effective_artifact_path.unlink()
                    except Exception:
                        pass
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code="RELOAD_VERIFICATION_MISSING",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                    fit_called=bool(payload.get("fit_called", False)),
                )
                self._record_terminal(handle, evidence)
                return evidence

            try:
                reload_rec = ReloadVerificationRecord.from_dict(reload_dict)
            except Exception as exc:
                if effective_artifact_path.is_file():
                    try:
                        effective_artifact_path.unlink()
                    except Exception:
                        pass
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code=f"RELOAD_VERIFICATION_MALFORMED:{type(exc).__name__}",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                    fit_called=bool(payload.get("fit_called", False)),
                )
                self._record_terminal(handle, evidence)
                return evidence

            if not reload_rec.comparison_passed:
                if effective_artifact_path.is_file():
                    try:
                        effective_artifact_path.unlink()
                    except Exception:
                        pass
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code="RELOAD_VERIFICATION_FAILED",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                    fit_called=bool(payload.get("fit_called", False)),
                )
                self._record_terminal(handle, evidence)
                return evidence

            if reload_rec.artifact_digest != artifact_digest:
                if effective_artifact_path.is_file():
                    try:
                        effective_artifact_path.unlink()
                    except Exception:
                        pass
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code="RELOAD_ARTIFACT_DIGEST_MISMATCH",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                    fit_called=bool(payload.get("fit_called", False)),
                )
                self._record_terminal(handle, evidence)
                return evidence

            # Prediction output validation
            pred_path_str = payload.get("prediction_output_path")
            if not pred_path_str:
                if effective_artifact_path.is_file():
                    try:
                        effective_artifact_path.unlink()
                    except Exception:
                        pass
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code="PREDICTION_PATH_MISSING",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                    fit_called=bool(payload.get("fit_called", False)),
                )
                self._record_terminal(handle, evidence)
                return evidence

            pred_path_resolved = Path(str(pred_path_str))
            try:
                resolved_pred = pred_path_resolved.resolve()
                resolved_work = designated_work_dir.resolve()
                inside_custody_pred = (
                    resolved_pred.is_relative_to(resolved_work)
                    and resolved_pred != resolved_work
                )
            except Exception:
                inside_custody_pred = False

            if not inside_custody_pred or os.path.islink(pred_path_resolved) or not pred_path_resolved.is_file():
                if effective_artifact_path.is_file():
                    try:
                        effective_artifact_path.unlink()
                    except Exception:
                        pass
                if pred_path_resolved.is_file() or os.path.islink(pred_path_resolved):
                    try:
                        pred_path_resolved.unlink()
                    except Exception:
                        pass
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code="PREDICTION_PATH_OUTSIDE_CUSTODY",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                    fit_called=bool(payload.get("fit_called", False)),
                )
                self._record_terminal(handle, evidence)
                return evidence

            pred_bytes = pred_path_resolved.read_bytes()
            pred_digest = hashlib.sha256(pred_bytes).hexdigest()
            if pred_digest != payload.get("prediction_payload_digest"):
                if effective_artifact_path.is_file():
                    try:
                        effective_artifact_path.unlink()
                    except Exception:
                        pass
                try:
                    pred_path_resolved.unlink()
                except Exception:
                    pass
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code="PREDICTION_PAYLOAD_DIGEST_MISMATCH",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                    fit_called=bool(payload.get("fit_called", False)),
                )
                self._record_terminal(handle, evidence)
                return evidence

            try:
                worker_pred_payload = WorkerPredictionPayload.from_file(pred_path_resolved)
            except Exception as exc:
                if effective_artifact_path.is_file():
                    try:
                        effective_artifact_path.unlink()
                    except Exception:
                        pass
                try:
                    pred_path_resolved.unlink()
                except Exception:
                    pass
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code=f"PREDICTION_PAYLOAD_MALFORMED:{type(exc).__name__}",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                    fit_called=bool(payload.get("fit_called", False)),
                )
                self._record_terminal(handle, evidence)
                return evidence

            # Validate class order against request
            if real_req_obj is not None and tuple(worker_pred_payload.class_order) != tuple(real_req_obj.expected_class_order):
                if effective_artifact_path.is_file():
                    try:
                        effective_artifact_path.unlink()
                    except Exception:
                        pass
                try:
                    pred_path_resolved.unlink()
                except Exception:
                    pass
                evidence = self._finish_failure(
                    started=started,
                    outcome=AttemptOutcome.INTEGRITY_FAILED,
                    reason_code="CLASS_ORDER_MISMATCH",
                    started_at=started_at,
                    exit_code=exit_code,
                    peak_rss_bytes=peak_rss,
                    tree_monitored=self._is_tree_monitoring_required,
                    work_dir=str(designated_work_dir),
                    fit_called=bool(payload.get("fit_called", False)),
                )
                self._record_terminal(handle, evidence)
                return evidence

            # Validate evaluation row IDs against request
            if real_req_obj is not None:
                eval_row_digest = hashlib.sha256(
                    json.dumps(list(worker_pred_payload.evaluation_row_ids)).encode("utf-8")
                ).hexdigest()
                if eval_row_digest != real_req_obj.evaluation_row_ids_digest:
                    if effective_artifact_path.is_file():
                        try:
                            effective_artifact_path.unlink()
                        except Exception:
                            pass
                    try:
                        pred_path_resolved.unlink()
                    except Exception:
                        pass
                    evidence = self._finish_failure(
                        started=started,
                        outcome=AttemptOutcome.INTEGRITY_FAILED,
                        reason_code="EVALUATION_ROW_IDS_MISMATCH",
                        started_at=started_at,
                        exit_code=exit_code,
                        peak_rss_bytes=peak_rss,
                        tree_monitored=self._is_tree_monitoring_required,
                        work_dir=str(designated_work_dir),
                        fit_called=bool(payload.get("fit_called", False)),
                    )
                    self._record_terminal(handle, evidence)
                    return evidence

            # Construct immutable PredictionBlock
            if planned_fit is not None:
                prediction_block = construct_prediction_block_from_payload(
                    worker_pred_payload,
                    attempt_id=started.attempt_id,
                    planned_fit=planned_fit,
                    artifact_digest=artifact_digest,
                    evaluation_scope=EvaluationScope.SEARCH,
                )
            else:
                learner_id_val = (
                    real_req_obj.learner_id
                    if real_req_obj
                    else str(payload.get("learner_id", "logistic_regression"))
                )
                cfg_digest_val = (
                    real_req_obj.estimator_configuration_digest
                    if real_req_obj
                    else ""
                )
                task_digest_val = (
                    real_req_obj.task_manifest_digest
                    if real_req_obj
                    else worker_pred_payload.task_manifest_digest
                )
                split_digest_val = (
                    real_req_obj.split_manifest_digest
                    if real_req_obj
                    else worker_pred_payload.split_manifest_digest
                )
                seed_val = real_req_obj.seed if real_req_obj else 0
                fit_lineage_val = FitLineage(
                    training_membership_digest=task_digest_val,
                    preprocessing_state_digest=split_digest_val,
                    learner_fit_digest=artifact_digest,
                    dataset_digest=task_digest_val,
                    task_digest=task_digest_val,
                    configuration_digest=cfg_digest_val,
                    training_partition_id=None,
                    learner_id=learner_id_val,
                    random_seed=seed_val,
                )
                prediction_block = PredictionBlock(
                    block_id=f"pred_block_{started.attempt_id}",
                    row_ids=worker_pred_payload.evaluation_row_ids,
                    values=worker_pred_payload.values,
                    class_order=worker_pred_payload.class_order,
                    completeness_mask=tuple(True for _ in worker_pred_payload.evaluation_row_ids),
                    evaluation_scope=EvaluationScope.SEARCH,
                    fit_lineage=fit_lineage_val,
                    prediction_kind=worker_pred_payload.prediction_kind,
                    learner_id=learner_id_val,
                )

        observation = self._observation(
            worker_identity=started.worker_identity,
            elapsed=elapsed,
            peak_rss_bytes=peak_rss,
            artifact_bytes=len(artifact_bytes),
            cache_bytes=cache_bytes,
            complete=True,
            tree_monitored=self._is_tree_monitoring_required,
        )
        evidence_dict = {
            "payload": payload,
            "resource_observation": observation.digest,
            "artifact_digest": artifact_digest,
            "accepted_after_exit": True,
        }
        if handle is not None:
            with handle.lock:
                if handle.cancelled:
                    return self._finalize_cancellation(handle)
                if handle.memory_exceeded:
                    return self._finalize_memory_exceeded(handle, exit_code)
        finished = self._authority.finish_attempt(
            started=started,
            outcome=AttemptOutcome.COMPLETED,
            evidence=evidence_dict,
        )
        milestones_dict = payload.get("milestones")
        milestones_obj = (
            ChildMilestoneTelemetry.from_dict(milestones_dict)
            if milestones_dict
            else None
        )
        completed_evidence = WorkerExecutionEvidence(
            started_receipt=started,
            finished_receipt=finished,
            outcome=AttemptOutcome.COMPLETED,
            reason_code=(
                "REAL_FIT_SUCCESS"
                if resolved_mode is WorkerExecutionMode.REAL_FIT
                else "SCRIPTED_SUCCESS"
            ),
            resource_observation=observation,
            artifact_digest=artifact_digest,
            artifact_path=str(effective_artifact_path),
            worker_exit_code=exit_code,
            fit_called=bool(payload.get("fit_called")),
            work_dir=str(designated_work_dir),
            prediction_block=prediction_block,
            prediction_path=str(pred_path_resolved) if pred_path_resolved else None,
            prediction_digest=pred_digest,
            reload_verification=reload_rec,
            milestones=milestones_obj,
        )
        self._record_terminal(handle, completed_evidence)
        return completed_evidence

    def cancel(
        self,
        *,
        attempt_id: str | None = None,
        planned_action_id: str | None = None,
    ) -> WorkerExecutionEvidence:
        if attempt_id is None and planned_action_id is None:
            raise ValueError("cancellation requires attempt_id or planned_action_id")

        lookup_key = attempt_id or planned_action_id
        handle: _ActiveWorkerHandle | None = None
        with self._lock:
            if attempt_id is not None:
                handle = self._active_by_attempt_id.get(attempt_id)
            elif planned_action_id is not None:
                handle = self._active_by_planned_id.get(planned_action_id)

            if handle is None:
                if lookup_key in self._terminal_evidences:
                    raise Gate6AuthorizationError("attempt already has a terminal receipt")
                if planned_action_id and planned_action_id in self._authority._finished:
                    raise Gate6AuthorizationError("attempt already has a terminal receipt")
                raise Gate6AuthorizationError(f"no active worker running for identity '{lookup_key}'")

        with handle.lock:
            if handle.evidence is not None:
                raise Gate6AuthorizationError("attempt already has a terminal receipt")
            if handle.memory_exceeded:
                return self._finalize_memory_exceeded(handle, handle.process.poll())
            handle.cancelled = True
            if handle.process.poll() is None:
                try:
                    os.killpg(handle.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

        handle.completion_event.wait(timeout=max(self._policy.cancellation_grace_seconds, 5.0))
        with handle.lock:
            if handle.evidence is None:
                return self._finalize_cancellation(handle)
            return handle.evidence

    def is_running(self, identity: str) -> bool:
        with self._lock:
            return identity in self._active_by_attempt_id or identity in self._active_by_planned_id

    @property
    def active_attempt_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._active_by_attempt_id.keys())

    def _run_memory_monitor(self, handle: _ActiveWorkerHandle) -> None:
        sampling_interval = 0.02
        while not handle.stop_monitoring.is_set():
            if handle.process.poll() is not None:
                try:
                    success, final_rss, _ = _sample_process_tree_rss(handle.process.pid)
                    if success:
                        with handle.lock:
                            handle.tree_samples_count += 1
                            if final_rss > handle.peak_tree_rss_bytes:
                                handle.peak_tree_rss_bytes = final_rss
                except Exception:
                    pass
                break
            success, current_rss, _ = _sample_process_tree_rss(handle.process.pid)
            if success:
                with handle.lock:
                    handle.tree_samples_count += 1
                    if current_rss > handle.peak_tree_rss_bytes:
                        handle.peak_tree_rss_bytes = current_rss
                    if (
                        self._policy.memory_mode is MemoryEnforcementMode.BEST_EFFORT_LIMIT
                        and current_rss > self._policy.memory_threshold_bytes
                        and not handle.memory_exceeded
                        and not handle.cancelled
                        and handle.evidence is None
                    ):
                        handle.memory_exceeded = True
                        try:
                            os.killpg(handle.process.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        break
            handle.stop_monitoring.wait(timeout=sampling_interval)

    def _stop_monitor(self, handle: _ActiveWorkerHandle | None) -> None:
        if handle is None:
            return
        handle.stop_monitoring.set()
        if handle.monitoring_thread is not None and handle.monitoring_thread.is_alive():
            handle.monitoring_thread.join(timeout=2.0)

    def _finalize_memory_exceeded(
        self,
        handle: _ActiveWorkerHandle,
        exit_code: int | None,
    ) -> WorkerExecutionEvidence:
        with handle.lock:
            if handle.evidence is not None:
                return handle.evidence
            self._stop_monitor(handle)
            if handle.process.poll() is None:
                try:
                    os.killpg(handle.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    handle.process.wait(timeout=self._policy.cancellation_grace_seconds)
                except Exception:
                    pass
            reaped_exit_code = handle.process.poll() if exit_code is None else exit_code
            peak_rss = (
                handle.peak_tree_rss_bytes
                if handle.peak_tree_rss_bytes > 0
                else self._policy.memory_threshold_bytes
            )
            measured_cache = self._safe_measure_cache(handle.work_dir, handle.artifact_path, sealed_input_paths=handle.sealed_input_paths)
            evidence = self._finish_failure(
                started=handle.started,
                outcome=AttemptOutcome.RESOURCE_LIMIT_EXCEEDED,
                reason_code="PROCESS_TREE_MEMORY_EXCEEDED",
                started_at=handle.started_at,
                exit_code=reaped_exit_code,
                peak_rss_bytes=peak_rss,
                cache_bytes=measured_cache,
                tree_monitored=True,
                work_dir=str(handle.work_dir) if handle.work_dir else None,
            )
            handle.evidence = evidence
            self._record_terminal(handle, evidence)
            handle.completion_event.set()
            return evidence

    def _finalize_cancellation(self, handle: _ActiveWorkerHandle) -> WorkerExecutionEvidence:
        with handle.lock:
            if handle.evidence is not None:
                return handle.evidence
            self._stop_monitor(handle)
            if handle.process.poll() is None:
                try:
                    os.killpg(handle.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            try:
                handle.process.wait(timeout=self._policy.cancellation_grace_seconds)
            except Exception:
                pass
            exit_code = handle.process.poll()
            tree_mon = self._is_tree_monitoring_required
            peak_rss = handle.peak_tree_rss_bytes if handle.peak_tree_rss_bytes > 0 else None
            measured_cache = self._safe_measure_cache(handle.work_dir, handle.artifact_path, sealed_input_paths=handle.sealed_input_paths)
            evidence = self._finish_failure(
                started=handle.started,
                outcome=AttemptOutcome.CANCELLED,
                reason_code="WORKER_CANCELLED",
                started_at=handle.started_at,
                exit_code=exit_code,
                peak_rss_bytes=peak_rss,
                cache_bytes=measured_cache,
                tree_monitored=tree_mon,
                work_dir=str(handle.work_dir) if handle.work_dir else None,
            )
            handle.evidence = evidence
            self._record_terminal(handle, evidence)
            handle.completion_event.set()
            return evidence

    def _record_terminal(
        self,
        handle: _ActiveWorkerHandle | None,
        evidence: WorkerExecutionEvidence,
    ) -> None:
        if handle is not None:
            self._stop_monitor(handle)
        with self._lock:
            if handle is not None:
                self._active_by_attempt_id.pop(handle.attempt_id, None)
                self._active_by_planned_id.pop(handle.planned_action_id, None)
                handle.completion_event.set()
            self._terminal_evidences[evidence.started_receipt.attempt_id] = evidence
            self._terminal_evidences[evidence.started_receipt.planned_fit_id] = evidence

    def verify_reload(self, artifact_path: Path) -> dict[str, object]:
        if os.path.islink(artifact_path):
            raise RuntimeError("reload verification requires an existing regular file artifact")
        request = {"action": "RELOAD_VERIFY", "artifact_path": str(artifact_path)}
        process = subprocess.run(
            [sys.executable, "-m", "backend.automl.v6.gate6_worker_child"],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            timeout=self._policy.per_attempt_wall_seconds,
            check=False,
            env={**os.environ, **dict(self._policy.thread_environment)},
            start_new_session=True,
        )
        if process.returncode != 0:
            raise RuntimeError("reload verification worker failed")
        payload = json.loads(process.stdout)
        if payload.get("status") != "RELOAD_VERIFIED" or payload.get("fit_called"):
            raise RuntimeError("reload verification attempted fitting or returned invalid IPC")
        digest = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
        if payload.get("artifact_digest") != digest:
            raise RuntimeError("reload verification artifact identity changed")
        return payload

    def _finish_failure(
        self,
        *,
        started: FitAttemptReceipt,
        outcome: AttemptOutcome,
        reason_code: str,
        started_at: float,
        exit_code: int | None,
        peak_rss_bytes: int | None = None,
        cache_bytes: int | None = None,
        tree_monitored: bool = False,
        work_dir: str | None = None,
        fit_called: bool = False,
        milestones: ChildMilestoneTelemetry | None = None,
    ) -> WorkerExecutionEvidence:
        observation = self._observation(
            worker_identity=started.worker_identity,
            elapsed=max(0.0, self._clock() - started_at),
            peak_rss_bytes=peak_rss_bytes,
            artifact_bytes=None,
            cache_bytes=cache_bytes,
            complete=False,
            tree_monitored=tree_monitored,
        )
        evidence = {
            "reason_code": reason_code,
            "resource_observation": observation.digest,
            "worker_exit_code": exit_code,
            "fit_called": fit_called,
        }
        finished = self._authority.finish_attempt(
            started=started,
            outcome=outcome,
            evidence=evidence,
        )
        return WorkerExecutionEvidence(
            started_receipt=started,
            finished_receipt=finished,
            outcome=outcome,
            reason_code=reason_code,
            resource_observation=observation,
            artifact_digest=None,
            artifact_path=None,
            worker_exit_code=exit_code,
            fit_called=fit_called,
            work_dir=work_dir,
            milestones=milestones,
        )

    def _observation(
        self,
        *,
        worker_identity: str,
        elapsed: float,
        peak_rss_bytes: int | None,
        artifact_bytes: int | None,
        cache_bytes: int | None = None,
        complete: bool,
        tree_monitored: bool = False,
    ) -> ResourceObservation:
        boundary = _ACTIVE_OS_BOUNDARY.get()
        cpu_seconds: float | None = None
        observed_max_threads: int | None = None
        if boundary is not None:
            kernel = boundary.snapshot()
            peak_rss_bytes = int(kernel["memory_peak_bytes"])
            cpu_seconds = int(kernel["cpu_usage_usec"]) / 1_000_000.0
            observed_max_threads = int(kernel["pids_peak"])
            scope = MemoryMeasurementScope.PROCESS_TREE
            method = "LINUX_CGROUP_V2_CPU_MEMORY_PIDS"
        elif peak_rss_bytes is None:
            scope = MemoryMeasurementScope.UNAVAILABLE
            method = "LINUX_PROCFS_PROCESS_TREE_RSS" if tree_monitored else "SCRIPTED_CHILD_RUSAGE_SELF"
        elif tree_monitored:
            scope = MemoryMeasurementScope.PROCESS_TREE
            method = "LINUX_PROCFS_PROCESS_TREE_RSS"
        else:
            scope = MemoryMeasurementScope.WORKER_PROCESS
            method = "SCRIPTED_CHILD_RUSAGE_SELF"

        return ResourceObservation(
            worker_identity=worker_identity,
            wall_seconds=elapsed,
            cpu_seconds=cpu_seconds,
            peak_rss_bytes=peak_rss_bytes,
            memory_scope=scope,
            configured_threads=self._policy.cpu_threads,
            observed_max_threads=observed_max_threads,
            prediction_latency_seconds=None,
            artifact_bytes=artifact_bytes,
            cache_bytes=cache_bytes,
            measurement_method=method,
            complete=complete,
        )
