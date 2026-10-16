#!/usr/bin/env python3
"""
Vixana V6 — Stage 1 Memory Containment Fail-Closed Adversarial Regressions
STEP_ID: VIXANA_V6_STAGE1_MEMORY_CONTAINMENT_FAIL_CLOSED_CLOSURE1

Safe, non-destructive mocked kernel-file regressions testing:
1. Valid bounded memory, zero swap, bounded PIDs and correct membership passes.
2. Missing memory.swap.max fails closed.
3. Nonzero or unlimited memory.swap.max fails closed.
4. Missing pids.max fails closed.
5. Unlimited pids.max ("max") fails closed.
6. Malformed pids.max fails closed.
7. Missing cgroup.procs fails closed.
8. Incorrect PID membership in cgroup.procs fails closed.
9. Missing, malformed, or unlimited memory.max fails closed.
10. Missing or malformed MemAvailable in /proc/meminfo fails closed.
11. Malformed or unavailable memory PSI in /proc/pressure/memory fails closed.
12. Attempted bypass of mandatory preflight (pre_verify_cgroup=False) strictly rejected.
"""

import os
import inspect
import pathlib
import pytest

from backend.automl.v6.stage1_operational.preflight_launcher import (
    verify_cgroup_containment,
    check_host_memory_floor
)
from backend.automl.v6.stage1_operational.sandbox import (
    check_host_memory_safety,
    VixanaSandboxSupervisor,
    SandboxError
)


def test_adv_01_valid_bounded_cgroup_passes(tmp_path):
    """Test 1: Valid bounded memory, zero swap, bounded PIDs, and correct PID membership passes."""
    cg_dir = tmp_path / "valid_scope"
    cg_dir.mkdir()
    (cg_dir / "cpu.max").write_text("100000 100000\n", encoding="utf-8")
    (cg_dir / "memory.max").write_text("33554432\n", encoding="utf-8")
    (cg_dir / "memory.swap.max").write_text("0\n", encoding="utf-8")
    (cg_dir / "pids.max").write_text("16\n", encoding="utf-8")
    (cg_dir / "cgroup.procs").write_text("12345\n67890\n", encoding="utf-8")

    ok, msg, p = verify_cgroup_containment(
        approved_mem_bytes=33554432,
        approved_tasks=16,
        cg_dir_override=cg_dir,
        current_pid_override=12345
    )
    assert ok is True
    assert "All limits verified" in msg
    assert p == cg_dir


def test_adv_02_missing_swap_controller_fails_closed(tmp_path):
    """Test 2: Missing memory.swap.max controller file strictly fails closed."""
    cg_dir = tmp_path / "no_swap_scope"
    cg_dir.mkdir()
    (cg_dir / "cpu.max").write_text("100000 100000\n", encoding="utf-8")
    (cg_dir / "memory.max").write_text("33554432\n", encoding="utf-8")
    # memory.swap.max is omitted
    (cg_dir / "pids.max").write_text("16\n", encoding="utf-8")
    (cg_dir / "cgroup.procs").write_text("12345\n", encoding="utf-8")

    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432,
        approved_tasks=16,
        cg_dir_override=cg_dir,
        current_pid_override=12345
    )
    assert ok is False
    assert "memory.swap.max not present" in msg


def test_adv_03_nonzero_or_unlimited_swap_fails_closed(tmp_path):
    """Test 3: Nonzero, unlimited ('max'), or malformed swap allowance strictly fails closed."""
    cg_dir = tmp_path / "swap_scope"
    cg_dir.mkdir()
    (cg_dir / "cpu.max").write_text("100000 100000\n", encoding="utf-8")
    (cg_dir / "memory.max").write_text("33554432\n", encoding="utf-8")
    (cg_dir / "pids.max").write_text("16\n", encoding="utf-8")
    (cg_dir / "cgroup.procs").write_text("12345\n", encoding="utf-8")

    # 3a. Unlimited swap
    (cg_dir / "memory.swap.max").write_text("max\n", encoding="utf-8")
    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432, approved_tasks=16,
        cg_dir_override=cg_dir, current_pid_override=12345
    )
    assert ok is False
    assert "memory.swap.max is 'max', expected '0'" in msg

    # 3b. Nonzero swap allowance
    (cg_dir / "memory.swap.max").write_text("1048576\n", encoding="utf-8")
    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432, approved_tasks=16,
        cg_dir_override=cg_dir, current_pid_override=12345
    )
    assert ok is False
    assert "memory.swap.max is '1048576', expected '0'" in msg

    # 3c. Malformed swap
    (cg_dir / "memory.swap.max").write_text("unlimited\n", encoding="utf-8")
    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432, approved_tasks=16,
        cg_dir_override=cg_dir, current_pid_override=12345
    )
    assert ok is False
    assert "expected '0'" in msg


def test_adv_04_missing_pid_controller_fails_closed(tmp_path):
    """Test 4: Missing pids.max controller file strictly fails closed."""
    cg_dir = tmp_path / "no_pids_scope"
    cg_dir.mkdir()
    (cg_dir / "cpu.max").write_text("100000 100000\n", encoding="utf-8")
    (cg_dir / "memory.max").write_text("33554432\n", encoding="utf-8")
    (cg_dir / "memory.swap.max").write_text("0\n", encoding="utf-8")
    # pids.max is omitted
    (cg_dir / "cgroup.procs").write_text("12345\n", encoding="utf-8")

    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432,
        approved_tasks=16,
        cg_dir_override=cg_dir,
        current_pid_override=12345
    )
    assert ok is False
    assert "pids.max not present" in msg


def test_adv_05_unlimited_pid_controller_fails_closed(tmp_path):
    """Test 5: Unlimited pids.max ('max') strictly fails closed."""
    cg_dir = tmp_path / "unlimited_pids_scope"
    cg_dir.mkdir()
    (cg_dir / "cpu.max").write_text("100000 100000\n", encoding="utf-8")
    (cg_dir / "memory.max").write_text("33554432\n", encoding="utf-8")
    (cg_dir / "memory.swap.max").write_text("0\n", encoding="utf-8")
    (cg_dir / "pids.max").write_text("max\n", encoding="utf-8")
    (cg_dir / "cgroup.procs").write_text("12345\n", encoding="utf-8")

    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432,
        approved_tasks=16,
        cg_dir_override=cg_dir,
        current_pid_override=12345
    )
    assert ok is False
    assert "pids.max is unrestricted ('max')" in msg


def test_adv_06_malformed_pid_controller_fails_closed(tmp_path):
    """Test 6: Malformed or non-integer pids.max value strictly fails closed."""
    cg_dir = tmp_path / "malformed_pids_scope"
    cg_dir.mkdir()
    (cg_dir / "cpu.max").write_text("100000 100000\n", encoding="utf-8")
    (cg_dir / "memory.max").write_text("33554432\n", encoding="utf-8")
    (cg_dir / "memory.swap.max").write_text("0\n", encoding="utf-8")
    (cg_dir / "pids.max").write_text("sixteen_processes\n", encoding="utf-8")
    (cg_dir / "cgroup.procs").write_text("12345\n", encoding="utf-8")

    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432,
        approved_tasks=16,
        cg_dir_override=cg_dir,
        current_pid_override=12345
    )
    assert ok is False
    assert "Invalid pids.max value" in msg


def test_adv_07_missing_membership_file_fails_closed(tmp_path):
    """Test 7: Missing cgroup.procs membership file strictly fails closed."""
    cg_dir = tmp_path / "no_procs_scope"
    cg_dir.mkdir()
    (cg_dir / "cpu.max").write_text("100000 100000\n", encoding="utf-8")
    (cg_dir / "memory.max").write_text("33554432\n", encoding="utf-8")
    (cg_dir / "memory.swap.max").write_text("0\n", encoding="utf-8")
    (cg_dir / "pids.max").write_text("16\n", encoding="utf-8")
    # cgroup.procs is omitted

    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432,
        approved_tasks=16,
        cg_dir_override=cg_dir,
        current_pid_override=12345
    )
    assert ok is False
    assert "cgroup.procs not present" in msg


def test_adv_08_incorrect_process_membership_fails_closed(tmp_path):
    """Test 8: Current process PID absent from cgroup.procs strictly fails closed."""
    cg_dir = tmp_path / "wrong_pid_scope"
    cg_dir.mkdir()
    (cg_dir / "cpu.max").write_text("100000 100000\n", encoding="utf-8")
    (cg_dir / "memory.max").write_text("33554432\n", encoding="utf-8")
    (cg_dir / "memory.swap.max").write_text("0\n", encoding="utf-8")
    (cg_dir / "pids.max").write_text("16\n", encoding="utf-8")
    (cg_dir / "cgroup.procs").write_text("99991\n99992\n", encoding="utf-8")

    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432,
        approved_tasks=16,
        cg_dir_override=cg_dir,
        current_pid_override=12345
    )
    assert ok is False
    assert "Current PID 12345 not in cgroup.procs" in msg


def test_adv_09_missing_or_unlimited_memory_ceiling_fails_closed(tmp_path):
    """Test 9: Missing, unlimited ('max'), malformed, or excessive memory.max strictly fails closed."""
    cg_dir = tmp_path / "mem_scope"
    cg_dir.mkdir()
    (cg_dir / "cpu.max").write_text("100000 100000\n", encoding="utf-8")
    (cg_dir / "memory.swap.max").write_text("0\n", encoding="utf-8")
    (cg_dir / "pids.max").write_text("16\n", encoding="utf-8")
    (cg_dir / "cgroup.procs").write_text("12345\n", encoding="utf-8")

    # 9a. Missing memory.max
    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432, approved_tasks=16,
        cg_dir_override=cg_dir, current_pid_override=12345
    )
    assert ok is False
    assert "memory.max not present" in msg

    # 9b. Unlimited memory ('max')
    (cg_dir / "memory.max").write_text("max\n", encoding="utf-8")
    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432, approved_tasks=16,
        cg_dir_override=cg_dir, current_pid_override=12345
    )
    assert ok is False
    assert "memory.max is unrestricted ('max')" in msg

    # 9c. Malformed memory
    (cg_dir / "memory.max").write_text("unbounded\n", encoding="utf-8")
    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432, approved_tasks=16,
        cg_dir_override=cg_dir, current_pid_override=12345
    )
    assert ok is False
    assert "Invalid memory.max value" in msg

    # 9d. Exceeds approved budget (64M vs 32M approved)
    (cg_dir / "memory.max").write_text("67108864\n", encoding="utf-8")
    ok, msg, _ = verify_cgroup_containment(
        approved_mem_bytes=33554432, approved_tasks=16,
        cg_dir_override=cg_dir, current_pid_override=12345
    )
    assert ok is False
    assert "exceeds approved budget" in msg


def test_adv_10_missing_memavailable_fails_closed(tmp_path):
    """Test 10: Missing, absent file, or malformed MemAvailable strictly fails closed."""
    # 10a. File exists but MemAvailable field is completely absent
    meminfo_file = tmp_path / "meminfo_missing_avail"
    meminfo_file.write_text("MemTotal:       16141144 kB\nMemFree:          450000 kB\n", encoding="utf-8")
    
    ok, msg = check_host_memory_floor(min_available_mb=1024, meminfo_path=meminfo_file)
    assert ok is False
    assert "Mandatory field 'MemAvailable:' missing" in msg

    ok_safe, msg_safe = check_host_memory_safety(min_available_mb=1024, meminfo_path=str(meminfo_file))
    assert ok_safe is False
    assert "Mandatory field 'MemAvailable:' missing" in msg_safe

    # 10b. File does not exist
    non_existent = tmp_path / "does_not_exist"
    ok, msg = check_host_memory_floor(min_available_mb=1024, meminfo_path=non_existent)
    assert ok is False
    assert "unavailable" in msg

    # 10c. Malformed numeric value
    meminfo_malformed = tmp_path / "meminfo_malformed"
    meminfo_malformed.write_text("MemAvailable:   invalid_number kB\n", encoding="utf-8")
    ok, msg = check_host_memory_floor(min_available_mb=1024, meminfo_path=meminfo_malformed)
    assert ok is False
    assert "Malformed MemAvailable" in msg


def test_adv_11_malformed_or_unavailable_memory_psi_fails_closed(tmp_path):
    """Test 11: Missing, malformed, or excessive memory PSI pressure strictly fails closed."""
    # Valid meminfo
    meminfo_file = tmp_path / "meminfo_ok"
    meminfo_file.write_text("MemAvailable:   4194304 kB\n", encoding="utf-8")

    # 11a. PSI file does not exist
    psi_nonexistent = tmp_path / "psi_missing"
    ok, msg = check_host_memory_safety(min_available_mb=1024, meminfo_path=str(meminfo_file), psi_path=str(psi_nonexistent))
    assert ok is False
    assert "Host memory PSI evidence unavailable" in msg

    # 11b. PSI file missing 'some avg10='
    psi_no_avg10 = tmp_path / "psi_no_avg10"
    psi_no_avg10.write_text("full avg10=0.00 avg60=0.00 avg300=0.00 total=100\n", encoding="utf-8")
    ok, msg = check_host_memory_safety(min_available_mb=1024, meminfo_path=str(meminfo_file), psi_path=str(psi_no_avg10))
    assert ok is False
    assert "Mandatory PSI metric 'some avg10=' missing" in msg

    # 11c. Malformed numeric PSI value
    psi_malformed = tmp_path / "psi_malformed"
    psi_malformed.write_text("some avg10=corrupted avg60=0.00 avg300=0.00 total=100\n", encoding="utf-8")
    ok, msg = check_host_memory_safety(min_available_mb=1024, meminfo_path=str(meminfo_file), psi_path=str(psi_malformed))
    assert ok is False
    assert "Malformed numeric value in PSI" in msg

    # 11d. Excessive memory pressure (exceeds threshold 25.0)
    psi_high = tmp_path / "psi_high"
    psi_high.write_text("some avg10=38.45 avg60=22.10 avg300=10.05 total=50000\n", encoding="utf-8")
    ok, msg = check_host_memory_safety(min_available_mb=1024, max_psi_some_avg10=25.0, meminfo_path=str(meminfo_file), psi_path=str(psi_high))
    assert ok is False
    assert "exceeds threshold 25.0" in msg

    # 11e. Valid PSI below threshold passes
    psi_ok = tmp_path / "psi_ok"
    psi_ok.write_text("some avg10=0.00 avg60=0.02 avg300=0.05 total=1000\n", encoding="utf-8")
    ok, msg = check_host_memory_safety(min_available_mb=1024, max_psi_some_avg10=25.0, meminfo_path=str(meminfo_file), psi_path=str(psi_ok))
    assert ok is True
    assert msg == "SAFE"


def test_adv_12_attempted_bypass_of_mandatory_preflight_rejected(tmp_path):
    """Test 12: Ordinary callers attempting to pass pre_verify_cgroup=False are strictly rejected."""
    sup = VixanaSandboxSupervisor(base_runtime_dir=str(tmp_path))

    # 12a. Verify public signature does NOT offer pre_verify_cgroup parameter
    sig = inspect.signature(sup.execute_worker)
    assert "pre_verify_cgroup" not in sig.parameters

    # 12b. Verify passing pre_verify_cgroup=False raises SandboxError
    dummy_script = tmp_path / "dummy.py"
    dummy_script.write_text("print('SHOULD_NOT_RUN')\n", encoding="utf-8")

    with pytest.raises(SandboxError) as exc_info:
        sup.execute_worker("c_bypass_attempt", str(dummy_script), pre_verify_cgroup=False)
    
    assert exc_info.value.code == "PRE_VERIFICATION_BYPASS_PROHIBITED"
    assert "Mandatory preflight cgroup verification cannot be disabled" in exc_info.value.message
