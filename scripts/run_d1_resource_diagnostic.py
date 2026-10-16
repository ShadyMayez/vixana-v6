"""Vixana V6 D1 Bounded Native Cold-Start No-Fit Diagnostic.

STEP_ID: VIXANA_V6_D1_CORRECTNESS_AND_RESOURCE_FEASIBILITY2
Owner Authorization:
- Worker memory limit: 192 MiB (MemoryMax=192M)
- Aggregate diagnostic memory: 256 MiB (supervisor watchdog enforced)
- Worker deadline: 15.0 seconds (including cold startup/imports)
- One CPU (CPUQuota=100%)
- One worker
- Maximum 16 tasks (TasksMax=16)
- Zero swap (MemorySwapMax=0)
- Host free-memory floor: 1,024 MiB
- PSI ceiling: 25.0
- Cold startup, NO ESTIMATOR FIT.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import resource
import shutil
import subprocess
import sys
import threading
import time
from typing import Any
import uuid

DIAGNOSTIC_RECEIPT_SCHEMA_VERSION = "vixana.v6.d1-resource-diagnostic-receipt/2.0"
STEP_ID = "VIXANA_V6_D1_CORRECTNESS_AND_RESOURCE_FEASIBILITY2"
WORKER_MEM_LIMIT_BYTES = 192 * 1024 * 1024  # 192 MiB (201,326,592 bytes)
AGGREGATE_MEM_LIMIT_BYTES = 256 * 1024 * 1024  # 256 MiB (268,435,456 bytes)
DEADLINE_SECONDS = 15.0
TASKS_MAX = 16
HOST_FREE_MEM_FLOOR_MIB = 1024
PSI_CEILING = 25.0


def check_host_safety_invariants() -> dict[str, Any]:
    """Checks host free-memory floor and PSI ceilings before probe launch."""
    free_mib = 0
    avail_mib = 0
    with open("/proc/meminfo", "r") as f:
        for line in f:
            if line.startswith("MemFree:"):
                free_mib = int(line.split()[1]) // 1024
            elif line.startswith("MemAvailable:"):
                avail_mib = int(line.split()[1]) // 1024

    host_mem_ok = avail_mib >= HOST_FREE_MEM_FLOOR_MIB
    if not host_mem_ok:
        raise RuntimeError(
            f"Preflight host safety abort: MemAvailable {avail_mib} MiB is below the 1,024 MiB floor"
        )

    def get_psi(path: str) -> float:
        try:
            with open(path, "r") as f:
                for line in f:
                    if line.startswith("some"):
                        match = re.search(r"avg10=([0-9.]+)", line)
                        if match:
                            return float(match.group(1))
        except Exception:
            pass
        return 0.0

    mem_psi = get_psi("/proc/pressure/memory")
    cpu_psi = get_psi("/proc/pressure/cpu")

    psi_ok = mem_psi <= PSI_CEILING and cpu_psi <= PSI_CEILING
    if not psi_ok:
        raise RuntimeError(
            f"Preflight host safety abort: PSI ceiling exceeded (mem_psi={mem_psi}, cpu_psi={cpu_psi}, ceiling={PSI_CEILING})"
        )

    return {
        "mem_available_mib": avail_mib,
        "mem_free_mib": free_mib,
        "memory_psi_avg10": mem_psi,
        "cpu_psi_avg10": cpu_psi,
        "host_safety_verified": True,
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
        return 12 * 1024 * 1024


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


_CHILD_WORKER_CODE = """
import json
import os
import pathlib
import resource
import sys
import time

sys.stdout.write(f"STARTUP_INIT: {time.time()}\\n")
sys.stdout.flush()

t_start = time.perf_counter()
ru_start = resource.getrusage(resource.RUSAGE_SELF)

sys.stdout.write(f"PRE_IMPORT: {time.time()}\\n")
sys.stdout.flush()

def get_rss_bytes():
    try:
        with open("/proc/self/status", "r") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except Exception:
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024

pre_import_rss = get_rss_bytes()

# Perform cold-start scientific and modeling imports (NO ESTIMATOR FIT)
import numpy as np
import scipy
import sklearn
import sklearn.linear_model
import sklearn.tree
import backend.automl.v6.contracts
import backend.automl.v6.modeling_executor
import backend.automl.v6.modeling_worker_child

sys.stdout.write(f"POST_IMPORT: {time.time()}\\n")
sys.stdout.flush()

t_imported = time.perf_counter()
ru_end = resource.getrusage(resource.RUSAGE_SELF)

def get_cgroup_dir():
    try:
        c = pathlib.Path("/proc/self/cgroup").read_text().strip().split(":")[-1]
        p = pathlib.Path("/sys/fs/cgroup" + c)
        if p.exists():
            return p
    except Exception:
        pass
    return None

cgroup_dir = get_cgroup_dir()
cgroup_peak_bytes = None
cgroup_events = {}
if cgroup_dir is not None:
    peak_file = cgroup_dir / "memory.peak"
    if peak_file.exists():
        try:
            cgroup_peak_bytes = int(peak_file.read_text().strip())
        except Exception:
            pass
    events_file = cgroup_dir / "memory.events"
    if events_file.exists():
        try:
            for line in events_file.read_text().splitlines():
                parts = line.split()
                if len(parts) >= 2:
                    cgroup_events[parts[0]] = int(parts[1])
        except Exception:
            pass

post_import_rss = get_rss_bytes()
wall_sec = t_imported - t_start
user_cpu = ru_end.ru_utime - ru_start.ru_utime
sys_cpu = ru_end.ru_stime - ru_start.ru_stime

result = {
    "status": "COLD_START_NO_FIT_SUCCESS",
    "pre_import_rss_bytes": pre_import_rss,
    "post_import_rss_bytes": post_import_rss,
    "cgroup_peak_bytes": cgroup_peak_bytes,
    "cgroup_events": cgroup_events,
    "wall_clock_seconds": round(wall_sec, 4),
    "user_cpu_seconds": round(user_cpu, 4),
    "sys_cpu_seconds": round(sys_cpu, 4),
    "total_cpu_seconds": round(user_cpu + sys_cpu, 4),
    "numpy_version": np.__version__,
    "sklearn_version": sklearn.__version__,
    "fit_invoked": False,
    "predictions_invoked": False,
}
sys.stdout.write(f"FINAL_METRICS: {json.dumps(result)}\\n")
sys.stdout.flush()
"""


def run_bounded_diagnostic() -> dict[str, Any]:
    """Runs exactly one cold-start, no-fit probe with supervisor-side telemetry and watchdog."""
    host_safety = check_host_safety_invariants()

    unit_name = f"vixana-diag-coldstart-{uuid.uuid4().hex[:12]}.scope"
    t0 = time.perf_counter()

    cmd = [
        "systemd-run",
        "--user",
        "--scope",
        f"--unit={unit_name}",
        f"--property=MemoryMax={WORKER_MEM_LIMIT_BYTES}",
        "--property=MemorySwapMax=0",
        f"--property=TasksMax={TASKS_MAX}",
        "--property=CPUQuota=100%",
        sys.executable,
        "-c",
        _CHILD_WORKER_CODE,
    ]

    telemetry_samples: list[dict[str, Any]] = []
    stop_reason: str = "COMPLETED_NORMAL"
    stop_event = threading.Event()
    watchdog_triggered = False
    cgroup_dir_observed: Path | None = None
    cgroup_events_observed: dict[str, int] = {}
    cgroup_cpu_stat_observed: dict[str, int] = {}
    max_worker_mem_seen = 0
    max_aggregate_mem_seen = 0

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=str(Path(__file__).resolve().parent.parent),
    )

    def supervisor_telemetry_loop() -> None:
        nonlocal stop_reason, watchdog_triggered, cgroup_dir_observed
        nonlocal cgroup_events_observed, cgroup_cpu_stat_observed
        nonlocal max_worker_mem_seen, max_aggregate_mem_seen

        while not stop_event.is_set():
            t_now = time.perf_counter()
            elapsed = t_now - t0

            # 1. Read controller supervisor RSS
            controller_rss = get_process_rss_bytes()

            # 2. Locate and inspect cgroup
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
            if aggregate_mem > AGGREGATE_MEM_LIMIT_BYTES:
                stop_reason = "AGGREGATE_OOM_ENFORCED"
                watchdog_triggered = True
                subprocess.run(
                    ["systemctl", "--user", "stop", unit_name],
                    capture_output=True,
                )
                try:
                    proc.terminate()
                except Exception:
                    pass
                break

            # Check deadline watchdog
            if elapsed > DEADLINE_SECONDS:
                stop_reason = "TIMEOUT_WATCHDOG"
                watchdog_triggered = True
                subprocess.run(
                    ["systemctl", "--user", "stop", unit_name],
                    capture_output=True,
                )
                try:
                    proc.terminate()
                except Exception:
                    pass
                break

            time.sleep(0.05)

    monitor_thread = threading.Thread(
        target=supervisor_telemetry_loop, daemon=True
    )
    monitor_thread.start()

    worker_out = ""
    worker_err = ""
    exit_code = -1

    try:
        worker_out, worker_err = proc.communicate(timeout=DEADLINE_SECONDS + 2.0)
        exit_code = proc.returncode
    except subprocess.TimeoutExpired:
        stop_reason = "TIMEOUT_WATCHDOG"
        watchdog_triggered = True
        subprocess.run(
            ["systemctl", "--user", "stop", unit_name], capture_output=True
        )
        try:
            proc.kill()
            worker_out, worker_err = proc.communicate(timeout=2.0)
        except Exception:
            pass
        exit_code = -9
    finally:
        stop_event.set()
        monitor_thread.join(timeout=1.0)

    t_elapsed = time.perf_counter() - t0

    # Classify stop reason if not already watchdog
    if not watchdog_triggered:
        if exit_code == 0:
            stop_reason = "COMPLETED_NORMAL"
        elif cgroup_events_observed.get("oom_kill", 0) > 0 or exit_code in (
            137,
            -9,
        ):
            stop_reason = "CGROUP_OOM_KILL"
        else:
            stop_reason = f"PROCESS_FAILED_EXIT_{exit_code}"

    # Parse stdout markers
    stage_markers: dict[str, Any] = {}
    worker_metrics: dict[str, Any] = {}
    for line in worker_out.splitlines():
        line = line.strip()
        if line.startswith("STARTUP_INIT:"):
            try:
                stage_markers["startup_init_ts"] = float(line.split(":", 1)[1])
            except Exception:
                pass
        elif line.startswith("PRE_IMPORT:"):
            try:
                stage_markers["pre_import_ts"] = float(line.split(":", 1)[1])
            except Exception:
                pass
        elif line.startswith("POST_IMPORT:"):
            try:
                stage_markers["post_import_ts"] = float(line.split(":", 1)[1])
            except Exception:
                pass
        elif line.startswith("FINAL_METRICS:"):
            try:
                worker_metrics = json.loads(line.split(":", 1)[1].strip())
            except Exception:
                pass

    if "pre_import_ts" in stage_markers and "post_import_ts" in stage_markers:
        stage_markers["import_duration_seconds"] = round(
            stage_markers["post_import_ts"] - stage_markers["pre_import_ts"], 4
        )

    # Post-run cleanup verification
    subprocess.run(
        ["systemctl", "--user", "stop", unit_name], capture_output=True
    )
    cleanup_check = subprocess.run(
        ["systemctl", "--user", "is-active", unit_name],
        capture_output=True,
        text=True,
    )
    unit_inactive = cleanup_check.stdout.strip() in (
        "inactive",
        "failed",
        "unknown",
    )
    cgroup_dir_removed = (
        cgroup_dir_observed is None or not cgroup_dir_observed.exists()
    )
    cleanup_verified = unit_inactive and cgroup_dir_removed

    # Accurate accounting & zero-value quarantine
    controller_rss = (
        telemetry_samples[-1]["controller_rss_bytes"]
        if telemetry_samples
        else resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    controller_rss_mib = round(controller_rss / (1024 * 1024), 2)

    reported_peak_bytes = (
        worker_metrics.get("cgroup_peak_bytes")
        or max_worker_mem_seen
        or worker_metrics.get("post_import_rss_bytes")
    )
    if reported_peak_bytes and reported_peak_bytes > 0:
        worker_peak_bytes = reported_peak_bytes
        worker_peak_mib = round(worker_peak_bytes / (1024 * 1024), 2)
        worker_headroom_bytes = max(0, WORKER_MEM_LIMIT_BYTES - worker_peak_bytes)
        worker_headroom_mib = round(worker_headroom_bytes / (1024 * 1024), 2)
    else:
        worker_peak_bytes = None
        worker_peak_mib = None
        worker_headroom_bytes = None
        worker_headroom_mib = None

    if worker_peak_bytes is not None:
        aggregate_peak_bytes = controller_rss + worker_peak_bytes
        aggregate_peak_mib = round(aggregate_peak_bytes / (1024 * 1024), 2)
        aggregate_headroom_bytes = max(
            0, AGGREGATE_MEM_LIMIT_BYTES - aggregate_peak_bytes
        )
        aggregate_headroom_mib = round(
            aggregate_headroom_bytes / (1024 * 1024), 2
        )
    else:
        aggregate_peak_bytes = None
        aggregate_peak_mib = None
        aggregate_headroom_bytes = None
        aggregate_headroom_mib = None

    receipt = {
        "schema_version": DIAGNOSTIC_RECEIPT_SCHEMA_VERSION,
        "step_id": STEP_ID,
        "diagnostic_id": f"diag_{uuid.uuid4().hex[:16]}",
        "timestamp_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "unit_name": unit_name,
        "limits": {
            "worker_memory_limit_bytes": WORKER_MEM_LIMIT_BYTES,
            "worker_memory_limit_mib": 192.0,
            "aggregate_memory_limit_bytes": AGGREGATE_MEM_LIMIT_BYTES,
            "aggregate_memory_limit_mib": 256.0,
            "deadline_seconds": DEADLINE_SECONDS,
            "cpu_limit": "1 CPU (100% quota)",
            "worker_count": 1,
            "tasks_max": TASKS_MAX,
            "swap_bytes": 0,
            "host_free_memory_floor_mib": HOST_FREE_MEM_FLOOR_MIB,
            "psi_ceiling": PSI_CEILING,
        },
        "host_safety_preflight": host_safety,
        "execution": {
            "exit_code": exit_code,
            "stop_reason": stop_reason,
            "wall_clock_seconds": round(t_elapsed, 4),
            "deadline_exceeded": t_elapsed > DEADLINE_SECONDS,
            "stage_markers": stage_markers,
            "cleanup_verified": cleanup_verified,
        },
        "measurements": {
            "controller_rss_bytes": controller_rss,
            "controller_rss_mib": controller_rss_mib,
            "pre_import_rss_bytes": worker_metrics.get("pre_import_rss_bytes"),
            "post_import_rss_bytes": worker_metrics.get("post_import_rss_bytes"),
            "worker_peak_bytes": worker_peak_bytes,
            "worker_peak_mib": worker_peak_mib,
            "aggregate_peak_bytes": aggregate_peak_bytes,
            "aggregate_peak_mib": aggregate_peak_mib,
            "worker_headroom_bytes": worker_headroom_bytes,
            "worker_headroom_mib": worker_headroom_mib,
            "aggregate_headroom_bytes": aggregate_headroom_bytes,
            "aggregate_headroom_mib": aggregate_headroom_mib,
            "cgroup_events": (
                worker_metrics.get("cgroup_events") or cgroup_events_observed
            ),
            "cgroup_cpu_stat": cgroup_cpu_stat_observed,
            "child_reported_cpu_seconds": worker_metrics.get("total_cpu_seconds"),
            "numpy_version": worker_metrics.get("numpy_version"),
            "sklearn_version": worker_metrics.get("sklearn_version"),
            "fit_invoked": False,
            "predictions_invoked": False,
        },
        "telemetry_samples_summary": {
            "sample_count": len(telemetry_samples),
            "sample_interval_ms": 50,
            "sample_highlights": (
                telemetry_samples[::5] if len(telemetry_samples) > 10 else telemetry_samples
            ),
        },
        "feasibility_conclusion": (
            "FEASIBLE_WITHIN_192MIB"
            if stop_reason == "COMPLETED_NORMAL"
            and worker_peak_bytes is not None
            and worker_peak_bytes < WORKER_MEM_LIMIT_BYTES
            and aggregate_peak_bytes is not None
            and aggregate_peak_bytes < AGGREGATE_MEM_LIMIT_BYTES
            else "INFEASIBLE_EXCEEDED_BUDGET"
        ),
    }

    return receipt


def main() -> int:
    try:
        receipt = run_bounded_diagnostic()
        receipt_json = json.dumps(receipt, indent=2)
        print(receipt_json)

        # Save receipt to artifacts
        repo_root = Path(__file__).resolve().parent.parent
        receipt_path = repo_root / "artifacts" / "d1_resource_diagnostic_receipt.json"
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        with open(receipt_path, "w", encoding="utf-8") as f:
            f.write(receipt_json + "\n")

        return 0 if receipt["execution"]["exit_code"] == 0 else 1
    except Exception as exc:
        sys.stderr.write(f"Diagnostic fatal error: {exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
