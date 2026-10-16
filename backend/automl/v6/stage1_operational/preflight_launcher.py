#!/usr/bin/env python3
"""
Vixana V6 — Pre-Execution Cgroup Verification Launcher
STEP_ID: VIXANA_V6_STAGE1_MEMORY_CONTAINMENT_FAIL_CLOSED_CLOSURE1

Dedicated bootstrap launcher executed inside systemd transient scopes.
Inspects the Linux kernel cgroups v2 sysfs tree BEFORE allowing any worker
script to execute. Guarantees fail-closed behavior on missing, unverified,
unrestricted, or malformed resource parameters.
"""

import os
import sys
import pathlib
import argparse
from typing import Tuple, Optional

# Trusted, immutable Stage 1 policy ceilings
HARD_MAX_WORKER_MEMORY_BYTES = 64 * 1024 * 1024  # 64 MiB hard ceiling
HARD_MAX_WORKER_TASKS = 16                      # 16 tasks hard ceiling
# Owner-selected stricter Stage 1 desktop floor.
HARD_MIN_HOST_AVAILABLE_MB = 1024                # 1024 MiB minimum host safety floor


def check_host_memory_floor(
    min_available_mb: int,
    meminfo_path: Optional[pathlib.Path] = None
) -> Tuple[bool, str]:
    """
    Check that host MemAvailable meets the minimum safety floor.
    Strictly fails closed if /proc/meminfo is missing, MemAvailable is absent,
    malformed, negative, or below the required floor.
    """
    if min_available_mb < HARD_MIN_HOST_AVAILABLE_MB:
        return False, f"Requested host floor {min_available_mb} MB violates immutable policy safety floor ({HARD_MIN_HOST_AVAILABLE_MB} MB)"

    path = meminfo_path if meminfo_path is not None else pathlib.Path("/proc/meminfo")
    if not path.exists():
        return False, f"Host memory evidence unavailable: {path} not found"
    try:
        content = path.read_text(encoding="utf-8")
        found = False
        avail_kb = None
        for line in content.splitlines():
            if line.startswith("MemAvailable:"):
                parts = line.split()
                if len(parts) < 2:
                    return False, f"Malformed MemAvailable field in {path}"
                avail_kb = int(parts[1])
                found = True
                break
        if not found or avail_kb is None:
            return False, f"Mandatory field 'MemAvailable:' missing from {path}"
        if avail_kb < 0:
            return False, f"Negative MemAvailable value ({avail_kb} kB) in {path}"
        if avail_kb < min_available_mb * 1024:
            return False, f"MemAvailable {avail_kb // 1024} MB is below safety floor {min_available_mb} MB"
        return True, f"MemAvailable {avail_kb // 1024} MB OK"
    except ValueError as e:
        return False, f"Malformed MemAvailable numeric value in {path}: {e}"
    except Exception as e:
        return False, f"Failed to inspect {path}: {e}"


def verify_cgroup_containment(
    approved_mem_bytes: int,
    approved_tasks: int,
    cg_dir_override: Optional[pathlib.Path] = None,
    current_pid_override: Optional[int] = None,
    approved_cpu_percent: int = 100
) -> Tuple[bool, str, pathlib.Path]:
    """
    Directly inspect the Linux kernel cgroups v2 sysfs directory.
    Validates memory.max, memory.swap.max, pids.max, and cgroup.procs.
    Strictly fails closed on missing, malformed, non-positive, or unrestricted limits.
    """
    # 1. Resolve relative cgroup path from /proc/self/cgroup or override
    if cg_dir_override is not None:
        cg_dir = pathlib.Path(cg_dir_override)
        if not cg_dir.exists():
            return False, f"Cgroup sysfs directory does not exist: {cg_dir}", cg_dir
    else:
        try:
            self_cgroup = pathlib.Path("/proc/self/cgroup")
            if not self_cgroup.exists():
                return False, "Cannot read /proc/self/cgroup (file missing)", pathlib.Path()
            
            raw_cgroup = self_cgroup.read_text(encoding="utf-8").strip()
            if not raw_cgroup:
                return False, "/proc/self/cgroup is empty", pathlib.Path()
            cg_rel = raw_cgroup.split(":")[-1].lstrip("/")
            cg_dir = pathlib.Path("/sys/fs/cgroup") / cg_rel
            if not cg_dir.exists():
                return False, f"Cgroup sysfs directory does not exist: {cg_dir}", cg_dir
        except Exception as e:
            return False, f"Failed resolving cgroup path: {e}", pathlib.Path()

    # 2. Verify memory.max controller (mandatory hard ceiling)
    mem_max_file = cg_dir / "memory.max"
    if not mem_max_file.exists():
        return False, f"memory.max not present in {cg_dir}", cg_dir
    
    try:
        mem_str = mem_max_file.read_text(encoding="utf-8").strip()
    except Exception as e:
        return False, f"Failed reading memory.max: {e}", cg_dir

    if not mem_str:
        return False, "memory.max is empty", cg_dir
    if mem_str == "max":
        return False, "memory.max is unrestricted ('max')", cg_dir
    
    try:
        mem_val = int(mem_str)
        if mem_val <= 0:
            return False, f"memory.max ({mem_val} bytes) must be positive", cg_dir
        if mem_val > approved_mem_bytes:
            return False, f"memory.max ({mem_val} bytes) exceeds approved budget ({approved_mem_bytes} bytes)", cg_dir
    except ValueError:
        return False, f"Invalid memory.max value: '{mem_str}'", cg_dir

    # 3. Verify memory.swap.max controller (mandatory swap containment, must be strictly '0')
    swap_max_file = cg_dir / "memory.swap.max"
    if not swap_max_file.exists():
        return False, f"memory.swap.max not present in {cg_dir}", cg_dir
    
    try:
        swap_str = swap_max_file.read_text(encoding="utf-8").strip()
    except Exception as e:
        return False, f"Failed reading memory.swap.max: {e}", cg_dir

    if not swap_str:
        return False, "memory.swap.max is empty", cg_dir
    if swap_str != "0":
        return False, f"memory.swap.max is '{swap_str}', expected '0'", cg_dir

    # 4. Verify pids.max controller (mandatory task containment, cannot be 'max' or missing)
    pids_max_file = cg_dir / "pids.max"
    if not pids_max_file.exists():
        return False, f"pids.max not present in {cg_dir}", cg_dir
    
    try:
        pids_str = pids_max_file.read_text(encoding="utf-8").strip()
    except Exception as e:
        return False, f"Failed reading pids.max: {e}", cg_dir

    if not pids_str:
        return False, "pids.max is empty", cg_dir
    if pids_str == "max":
        return False, "pids.max is unrestricted ('max')", cg_dir
    
    try:
        pids_val = int(pids_str)
        if pids_val <= 0:
            return False, f"pids.max ({pids_val}) must be positive", cg_dir
        if pids_val > approved_tasks:
            return False, f"pids.max ({pids_val}) exceeds approved tasks ({approved_tasks})", cg_dir
    except ValueError:
        return False, f"Invalid pids.max value: '{pids_str}'", cg_dir

    # 5. Verify process accounting in cgroup.procs (mandatory membership check)
    procs_file = cg_dir / "cgroup.procs"
    if not procs_file.exists():
        return False, f"cgroup.procs not present in {cg_dir}", cg_dir
    
    try:
        procs = procs_file.read_text(encoding="utf-8").split()
    except Exception as e:
        return False, f"Failed reading cgroup.procs: {e}", cg_dir

    target_pid = current_pid_override if current_pid_override is not None else os.getpid()
    if str(target_pid) not in procs:
        return False, f"Current PID {target_pid} not in cgroup.procs", cg_dir

    # Verify effective CPU control, not merely the requested systemd property.
    try:
        quota_text, period_text = (cg_dir / "cpu.max").read_text(encoding="utf-8").split()
        quota, period = int(quota_text), int(period_text)
        if not 0 < approved_cpu_percent <= 100 or quota <= 0 or period <= 0:
            raise ValueError("non-positive or unsupported CPU budget")
        if quota * 100 > period * approved_cpu_percent:
            raise ValueError("effective quota exceeds approved CPU budget")
    except (OSError, ValueError) as exc:
        return False, f"cpu.max containment unverified: {exc}", cg_dir

    return True, f"All limits verified (mem={mem_val}, swap=0, tasks={pids_val}<={approved_tasks})", cg_dir


def main():
    parser = argparse.ArgumentParser(description="Vixana Cgroups v2 Preflight Launcher")
    parser.add_argument("--approved-mem-bytes", type=int, default=32 * 1024 * 1024)
    parser.add_argument("--approved-cpu-percent", type=int, default=100)
    parser.add_argument("--approved-tasks", type=int, default=16)
    parser.add_argument("--min-available-mb", type=int, default=1024)
    parser.add_argument("target_script", help="Target worker Python script")
    parser.add_argument("target_args", nargs="*", help="Arguments for target script")
    args = parser.parse_args()

    # Step A0: Independent Policy Ceiling Verification
    if args.approved_mem_bytes > HARD_MAX_WORKER_MEMORY_BYTES or args.approved_mem_bytes <= 0:
        sys.stderr.write(
            f"SANDBOX_MEMORY_CONTAINMENT_UNVERIFIED: approved_mem_bytes ({args.approved_mem_bytes}) "
            f"violates immutable policy ceiling ({HARD_MAX_WORKER_MEMORY_BYTES})\n"
        )
        sys.exit(98)

    if args.approved_tasks > HARD_MAX_WORKER_TASKS or args.approved_tasks <= 0:
        sys.stderr.write(
            f"SANDBOX_MEMORY_CONTAINMENT_UNVERIFIED: approved_tasks ({args.approved_tasks}) "
            f"violates immutable policy ceiling ({HARD_MAX_WORKER_TASKS})\n"
        )
        sys.exit(98)

    # Step A: Host Memory Safety Floor
    host_ok, host_msg = check_host_memory_floor(args.min_available_mb)
    if not host_ok:
        sys.stderr.write(f"RESOURCE_STRESS_TEST_BLOCKED_HOST_MEMORY_PRESSURE: {host_msg}\n")
        sys.exit(97)

    # Step B: Kernel Cgroups v2 Enforcement Verification
    cg_ok, cg_msg, cg_dir = verify_cgroup_containment(
        approved_mem_bytes=args.approved_mem_bytes,
        approved_tasks=args.approved_tasks,
        approved_cpu_percent=args.approved_cpu_percent
    )
    if not cg_ok:
        sys.stderr.write(f"SANDBOX_MEMORY_CONTAINMENT_UNVERIFIED: {cg_msg}\n")
        sys.exit(98)

    # Step C: Containment Verified — Release Workload via execv
    sys.stdout.write(f"PRE_EXECUTION_CGROUP_VERIFIED: {cg_dir} ({cg_msg})\n")
    sys.stdout.flush()

    os.execv(sys.executable, [sys.executable, args.target_script] + args.target_args)


if __name__ == "__main__":
    main()
