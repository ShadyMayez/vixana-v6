"""Disposable, bounded, no-fit cgroup and reservation qualification."""

from __future__ import annotations

import os
import json
from dataclasses import replace
from pathlib import Path
import signal
import subprocess
import sys
from types import SimpleNamespace

import pytest

from backend.automl.v6.gate6_authority import (
    AttemptOutcome, Gate6AuthorizationError, Gate6ExecutionAuthority,
    Gate6ReceiptLedger, WorkloadAuthorization, get_current_linux_boot_id,
)
from backend.automl.v6.gate6_os_resources import (
    CgroupV2Attempt, Gate6SlotReservation, ResourceBoundaryUnavailable, protected_worker_identity,
)
from backend.automl.v6 import gate6_os_resources as os_resources
from backend.automl.v6.gate6_resources import MemoryEnforcementMode, MemoryMeasurementScope
from backend.automl.v6.gate6_worker import ScriptedSubprocessCoordinator
from tests.v6.test_gate6_worker import _setup_coordinator, _setup_real_coordinator, _valid_policy


def _delegated_parent() -> Path:
    mount = Path("/sys/fs/cgroup")
    line = next((line for line in Path("/proc/self/cgroup").read_text().splitlines()
                 if line.startswith("0::")), None)
    if line is None:
        pytest.skip("cgroup v2 is unavailable")
    parent = (mount / line[3:].lstrip("/")).parent
    if not os.access(parent, os.W_OK):
        pytest.skip("disposable user cgroup is not delegated")
    if not {"cpu", "memory", "pids"}.issubset(
        set((parent / "cgroup.subtree_control").read_text().split())
    ):
        pytest.skip("required user cgroup controllers are not delegated")
    return parent


def _coordinator(tmp_path: Path, *, memory_mb: int = 128,
                 wall_seconds: float = 3.0):
    policy = _valid_policy(
        cpu_threads=1, memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=memory_mb * 1024**2,
        per_attempt_wall_seconds=wall_seconds,
        batch_wall_seconds=max(12.0, wall_seconds * 3),
    )
    _, commitment, authority, _ = _setup_coordinator(
        planned_actions=("no_fit_probe",), policy=policy,
    )
    coordinator = ScriptedSubprocessCoordinator(
        authority=authority, policy=policy,
        os_cgroup_parent=_delegated_parent(), slot_reservation_directory=tmp_path,
    )
    return coordinator, commitment


def _pids_policy(limit: int):
    return replace(
        _valid_policy(
            memory_mode=MemoryEnforcementMode.OS_ENFORCED,
            required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        ),
        pids_max=limit,
        max_input_materialization_bytes=1024 * 1024,
        max_control_bundle_bytes=32 * 1024 * 1024,
        policy_version="3.0.0",
        schema_version="vixana.v6.resource-execution-policy/3.0",
    )


def test_delegated_controller_enablement_is_scoped_and_read_back(tmp_path: Path, monkeypatch):
    parent = tmp_path / "delegated"
    parent.mkdir()
    (parent / "cgroup.controllers").write_text("cpu memory pids cpuset")
    (parent / "cgroup.subtree_control").write_text("memory")
    requested = []

    def emulate_kernel_write(path: Path, value: str) -> None:
        requested.append((path, value))
        enabled = set(path.read_text().split())
        enabled.update(token[1:] for token in value.split() if token.startswith("+"))
        path.write_text(" ".join(sorted(enabled)))

    monkeypatch.setattr(os_resources, "_write_control", emulate_kernel_write)
    enabled = os_resources._ensure_delegated_controllers(parent, enable_missing=True)
    assert enabled == frozenset({"cpu", "memory", "pids"})
    assert requested == [(parent / "cgroup.subtree_control", "+cpu +pids")]


def test_delegated_controller_enablement_fails_closed_without_authority_or_availability(
    tmp_path: Path, monkeypatch,
):
    parent = tmp_path / "delegated"
    parent.mkdir()
    (parent / "cgroup.controllers").write_text("cpu memory pids")
    (parent / "cgroup.subtree_control").write_text("")
    with pytest.raises(ResourceBoundaryUnavailable, match="available but not enabled"):
        os_resources._ensure_delegated_controllers(parent, enable_missing=False)

    (parent / "cgroup.controllers").write_text("cpu memory")
    with pytest.raises(ResourceBoundaryUnavailable, match="not available"):
        os_resources._ensure_delegated_controllers(parent, enable_missing=True)

    (parent / "cgroup.controllers").write_text("cpu memory pids")

    def reject_kernel_write(_path: Path, _value: str) -> None:
        raise PermissionError("synthetic delegated write rejection")

    monkeypatch.setattr(os_resources, "_write_control", reject_kernel_write)
    with pytest.raises(ResourceBoundaryUnavailable, match="empty manager parent"):
        os_resources._ensure_delegated_controllers(parent, enable_missing=True)


def _run_gated_no_fit(boundary: CgroupV2Attempt, code: str) -> tuple[int, str, dict[str, int | str]]:
    read_fd, write_fd = os.pipe()
    gate = ("import os,sys; fd=int(sys.argv[1]); os.read(fd,1); os.close(fd); "
            "os.execv(sys.argv[2],sys.argv[2:])")
    process = subprocess.Popen(
        [sys.executable, "-I", "-S", "-c", gate, str(read_fd), sys.executable, "-c", code],
        pass_fds=(read_fd,), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, start_new_session=True,
    )
    os.close(read_fd)
    try:
        boundary.attach_waiting_process(process.pid)
        os.write(write_fd, b"x")
        os.close(write_fd)
        write_fd = -1
        stdout, stderr = process.communicate(timeout=5.0)
        observation = boundary.snapshot()
        return process.returncode, stdout + stderr, observation
    finally:
        if write_fd >= 0:
            os.close(write_fd)
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate(timeout=2.0)
        boundary.close()


def test_cpu_quota_and_process_tree_task_peak_are_observed():
    policy = _valid_policy(
        cpu_threads=1, memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=128 * 1024**2,
    )
    boundary = CgroupV2Attempt(_delegated_parent(), policy, protected=False)
    code = (
        "import subprocess,sys; "
        "work='import time\\nt=time.monotonic()+0.8\\nwhile time.monotonic()<t: pass'; "
        "ps=[subprocess.Popen([sys.executable,'-c',work]) for _ in range(4)]; "
        "[p.wait(timeout=3) for p in ps]"
    )
    exit_code, output, observation = _run_gated_no_fit(boundary, code)
    if exit_code != 0:
        pytest.fail(f"no-fit CPU probe failed: {output}")
    if int(observation["cpu_nr_throttled"]) < 1:
        pytest.fail("kernel did not report CPU quota throttling")
    if int(observation["pids_peak"]) < 5:
        pytest.fail("kernel task peak omitted descendants")


def test_thread_peak_is_observed_without_conflating_it_with_core_quota():
    policy = _valid_policy(
        cpu_threads=1, memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=128 * 1024**2,
    )
    boundary = CgroupV2Attempt(_delegated_parent(), policy, protected=False)
    code = ("import threading,time; "
            "ts=[threading.Thread(target=time.sleep,args=(0.3,)) for _ in range(4)]; "
            "[t.start() for t in ts]; [t.join() for t in ts]")
    exit_code, output, observation = _run_gated_no_fit(boundary, code)
    if exit_code != 0:
        pytest.fail(f"no-fit thread probe failed: {output}")
    if int(observation["pids_peak"]) < 5:
        pytest.fail("kernel task peak omitted worker threads")
    if int(observation["cpu_quota_us"]) != 100000:
        pytest.fail("one-core quota was altered by extra threads")


def test_os_enforced_no_fit_normal_observation_and_cleanup(tmp_path: Path):
    coordinator, commitment = _coordinator(tmp_path)
    evidence = coordinator.execute(
        commitment=commitment, planned_action_id="no_fit_probe",
        action="NO_FIT_MEMORY_PROBE", allocate_mb=8,
        artifact_path=tmp_path / "normal.bin", work_dir=tmp_path,
    )
    if evidence.outcome is not AttemptOutcome.COMPLETED:
        pytest.fail(f"normal no-fit probe failed: {evidence.reason_code}")
    observation = evidence.resource_observation
    kernel = evidence.os_boundary_observation
    if (kernel is None or kernel.get("tree_empty_after_kill") != 1
            or kernel.get("memory_max_bytes") != 128 * 1024**2
            or kernel.get("swap_peak_bytes") != 0):
        pytest.fail("normal termination lacks verified kernel limits and empty tree")
    if (observation.memory_scope is not MemoryMeasurementScope.PROCESS_TREE
            or observation.measurement_method != "LINUX_CGROUP_V2_CPU_MEMORY_PIDS"
            or observation.cpu_seconds is None or observation.cpu_seconds <= 0
            or observation.peak_rss_bytes is None or observation.peak_rss_bytes <= 0
            or observation.observed_max_threads is None or observation.observed_max_threads < 1):
        pytest.fail("kernel resource observation is incomplete")


def test_os_enforced_no_fit_memory_oom_is_resource_failure(tmp_path: Path):
    coordinator, commitment = _coordinator(tmp_path, memory_mb=64)
    evidence = coordinator.execute(
        commitment=commitment, planned_action_id="no_fit_probe",
        action="NO_FIT_MEMORY_PROBE", allocate_mb=128,
        artifact_path=tmp_path / "oom.bin", work_dir=tmp_path,
    )
    if (evidence.outcome is not AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
            or evidence.reason_code != "CGROUP_MEMORY_OOM_KILLED"):
        pytest.fail(f"kernel OOM was not classified: {evidence.outcome}, {evidence.reason_code}")
    if (evidence.os_boundary_observation is None
            or evidence.os_boundary_observation.get("oom_kill_count", 0) < 1
            or evidence.os_boundary_observation.get("tree_empty_after_kill") != 1):
        pytest.fail("forced memory termination lacks kernel OOM and cleanup evidence")


def test_os_enforced_no_fit_descendant_memory_is_group_limited(tmp_path: Path):
    coordinator, commitment = _coordinator(tmp_path, memory_mb=64)
    evidence = coordinator.execute(
        commitment=commitment, planned_action_id="no_fit_probe",
        action="NO_FIT_DESCENDANT_MEMORY_PROBE", allocate_mb=128,
        artifact_path=tmp_path / "descendant.bin", work_dir=tmp_path,
    )
    if (evidence.outcome is not AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
            or evidence.reason_code != "CGROUP_MEMORY_OOM_KILLED"):
        pytest.fail("descendant memory was not limited as a process tree")


def test_os_enforced_no_fit_timeout_and_orphan_cleanup(tmp_path: Path):
    coordinator, commitment = _coordinator(tmp_path, wall_seconds=0.6)
    evidence = coordinator.execute(
        commitment=commitment, planned_action_id="no_fit_probe",
        action="SLEEP", sleep_seconds=5,
        artifact_path=tmp_path / "timeout.bin", work_dir=tmp_path,
    )
    if evidence.outcome is not AttemptOutcome.TIMED_OUT:
        pytest.fail(f"wall-time control did not terminate probe: {evidence.outcome}")
    if (evidence.os_boundary_observation is None
            or evidence.os_boundary_observation.get("tree_empty_after_kill") != 1):
        pytest.fail("timeout left an uncleared cgroup process tree")
    coordinator2, commitment2 = _coordinator(tmp_path / "second", wall_seconds=3.0)
    (tmp_path / "second").mkdir(exist_ok=True)
    evidence2 = coordinator2.execute(
        commitment=commitment2, planned_action_id="no_fit_probe",
        action="NO_FIT_ORPHAN_PROBE", artifact_path=tmp_path / "second" / "orphan.bin",
        work_dir=tmp_path / "second",
    )
    if evidence2.outcome is not AttemptOutcome.COMPLETED:
        pytest.fail(f"orphan probe failed: {evidence2.reason_code}")
    descendant_pid = int((tmp_path / "second" / "descendant_pid.txt").read_text())
    status = Path(f"/proc/{descendant_pid}/stat")
    if status.exists() and status.read_text().split(")", 1)[1].split()[0] != "Z":
        pytest.fail("descendant remained alive after cgroup cleanup")


def test_real_fit_refuses_unprotected_cgroup_parent():
    parent = _delegated_parent()
    policy = _pids_policy(8)
    with pytest.raises(ResourceBoundaryUnavailable, match="protected root-owned"):
        CgroupV2Attempt(parent, policy, protected=True)


def test_protected_boundary_refuses_legacy_unbounded_policy():
    with pytest.raises(ResourceBoundaryUnavailable, match="bound pids.max"):
        CgroupV2Attempt(_delegated_parent(), _valid_policy(), protected=True)


def test_mount_root_delegation_requires_protected_alternate_mount():
    with pytest.raises(ResourceBoundaryUnavailable, match="mount-root delegation"):
        CgroupV2Attempt(
            os_resources._cgroup_mount(), _pids_policy(6),
            protected=True, allow_mount_root=True,
        )


def test_protected_boundary_refuses_conflicting_ancestor_limit(tmp_path: Path, monkeypatch):
    mount = tmp_path / "cgroup"
    parent = mount / "manager"
    parent.mkdir(parents=True)
    (mount / "cgroup.controllers").write_text("cpu memory pids")
    (parent / "pids.max").write_text("2")
    monkeypatch.setattr(os_resources, "_cgroup_mount", lambda: mount)
    original_stat = Path.stat

    def root_owned_parent(path, *args, **kwargs):
        if path == parent:
            return SimpleNamespace(st_uid=0, st_mode=0o700)
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", root_owned_parent)
    with pytest.raises(ResourceBoundaryUnavailable, match="ancestor pids.max conflicts"):
        CgroupV2Attempt(parent, _pids_policy(3), protected=True)


def test_pids_limit_counts_descendants_and_records_denial():
    boundary = CgroupV2Attempt(_delegated_parent(), _pids_policy(3), protected=False)
    code = (
        "import subprocess,sys,time; ps=[]; blocked=False; "
        "exec('for i in range(5):\\n try:\\n  ps.append(subprocess.Popen([sys.executable,\"-c\",\"import time;time.sleep(0.5)\"]))\\n except OSError:\\n  blocked=True;break'); "
        "print('BLOCKED' if blocked else 'UNBOUNDED',flush=True); "
        "[p.wait(timeout=2) for p in ps]"
    )
    exit_code, output, observation = _run_gated_no_fit(boundary, code)
    assert exit_code == 0, output
    assert "BLOCKED" in output
    assert observation["pids_max"] == 3
    assert 1 < int(observation["pids_peak"]) <= 3
    assert int(observation["pids_events_max"]) >= 1
    assert int(observation["pids_current"]) >= 0


def test_pids_limit_tampering_is_refused_and_cleaned():
    boundary = CgroupV2Attempt(_delegated_parent(), _pids_policy(4), protected=False)
    try:
        (boundary.path / "pids.max").write_text("5")
        with pytest.raises(ResourceBoundaryUnavailable, match="differ"):
            boundary.require_limits()
        with pytest.raises(ResourceBoundaryUnavailable, match="changed before cleanup"):
            boundary.close()
        assert boundary.is_closed and not boundary.path.exists()
    finally:
        if not boundary.is_closed:
            boundary.close()


def test_scripted_terminal_classifies_pids_limit_violation(tmp_path: Path):
    policy = _pids_policy(1)
    _, commitment, authority, _ = _setup_coordinator(
        planned_actions=("no_fit_probe",), policy=policy,
    )
    coordinator = ScriptedSubprocessCoordinator(
        authority=authority, policy=policy, os_cgroup_parent=_delegated_parent(),
        slot_reservation_directory=tmp_path,
    )
    evidence = coordinator.execute(
        commitment=commitment, planned_action_id="no_fit_probe",
        action="SPAWN_DESCENDANT", artifact_path=tmp_path / "never.bin", work_dir=tmp_path,
    )
    assert evidence.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    assert evidence.reason_code == "CGROUP_PIDS_MAX_EXCEEDED"
    assert evidence.fit_called is False
    assert evidence.os_boundary_observation is not None
    assert evidence.os_boundary_observation["pids_max"] == 1
    assert int(evidence.os_boundary_observation["pids_events_max"]) >= 1
    assert evidence.os_boundary_observation["tree_empty_after_kill"] == 1


def test_protected_worker_requires_separate_unprivileged_identity(monkeypatch):
    # Pure validation fixtures only; no credentials are changed and no child runs.
    monkeypatch.setattr(os_resources.os, "geteuid", lambda: 0)
    monkeypatch.setattr(os_resources, "_process_status", lambda _pid: {
        "NoNewPrivs": "1", "CapEff": "0",
    })
    with pytest.raises(ResourceBoundaryUnavailable, match="credential drop"):
        protected_worker_identity()
    monkeypatch.setattr(os_resources, "_process_status", lambda _pid: {
        "NoNewPrivs": "1", "CapEff": "c0",
    })
    monkeypatch.setattr(os_resources.pwd, "getpwnam", lambda _name: SimpleNamespace(pw_uid=61002, pw_gid=61002))
    assert protected_worker_identity() == (61002, 61002)


def test_worker_with_coordinator_credentials_is_rejected_before_attachment(monkeypatch):
    boundary = CgroupV2Attempt(_delegated_parent(), _valid_policy(), protected=False)
    boundary.worker_identity = (61002, 61002)
    try:
        monkeypatch.setattr(os_resources, "_process_status", lambda _pid: {
            "Uid": "0 0 0 0", "Gid": "0 0 0 0", "Groups": "",
            "NoNewPrivs": "1", "CapInh": "0", "CapPrm": "0", "CapEff": "0", "CapAmb": "0",
        })
        with pytest.raises(ResourceBoundaryUnavailable, match="coordinator privileges"):
            boundary.attach_waiting_process(99999999)
    finally:
        boundary.close()


def test_kernel_limit_change_is_detected(tmp_path: Path):
    parent = _delegated_parent()
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
    )
    boundary = CgroupV2Attempt(parent, policy, protected=False)
    try:
        (boundary.path / "memory.max").write_text(str(policy.memory_threshold_bytes + 4096))
        with pytest.raises(ResourceBoundaryUnavailable, match="differ"):
            boundary.require_limits()
        with pytest.raises(ResourceBoundaryUnavailable, match="changed before cleanup"):
            boundary.close()
        assert boundary.is_closed and not boundary.path.exists()
    finally:
        if not boundary.is_closed:
            boundary.close()


def test_cross_process_slot_reservation_crash_releases_lock(tmp_path: Path):
    digest = "a" * 64
    code = (
        "import sys,time; from pathlib import Path; "
        "from backend.automl.v6.gate6_os_resources import Gate6SlotReservation; "
        "r=Gate6SlotReservation(Path(sys.argv[1]),commitment_digest=sys.argv[2],protected=False); "
        "print('READY',flush=True); time.sleep(5)"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path), digest],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True,
    )
    try:
        if holder.stdout is None or holder.stdout.readline().strip() != "READY":
            pytest.fail("first reservation did not start")
        with pytest.raises(ResourceBoundaryUnavailable, match="already reserved"):
            Gate6SlotReservation(tmp_path, commitment_digest=digest, protected=False)
        holder.kill()
        holder.communicate(timeout=2.0)
        with Gate6SlotReservation(tmp_path, commitment_digest=digest, protected=False):
            pass
    finally:
        if holder.poll() is None:
            holder.kill()
            holder.communicate(timeout=2.0)


def test_stale_slot_with_live_cgroup_is_refused(tmp_path: Path):
    current = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().strip().split("::", 1)[1].lstrip("/")
    (tmp_path / "gate6-core-b0-slot.lock").write_text(json.dumps({
        "commitment_digest": "a" * 64, "pid": 1, "cgroup_path": str(current),
    }))
    with pytest.raises(ResourceBoundaryUnavailable, match="already reserved or unavailable"):
        Gate6SlotReservation(tmp_path, commitment_digest="a" * 64, protected=False)


def test_stale_slot_with_different_commitment_is_refused(tmp_path: Path):
    (tmp_path / "gate6-core-b0-slot.lock").write_text(json.dumps({
        "commitment_digest": "a" * 64, "pid": 1, "cgroup_path": None,
    }))
    with pytest.raises(ResourceBoundaryUnavailable, match="already reserved or unavailable"):
        Gate6SlotReservation(tmp_path, commitment_digest="b" * 64, protected=False)


def test_missing_os_parent_fails_before_attempt(tmp_path: Path):
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("no_fit_probe",), policy=policy,
    )
    with pytest.raises(Gate6AuthorizationError, match="OS memory enforcement is unavailable"):
        coordinator.execute(
            commitment=commitment, planned_action_id="no_fit_probe",
            action="SUCCESS", artifact_path=tmp_path / "never.bin",
        )
    if "no_fit_probe" in authority._started:
        pytest.fail("refused resource boundary consumed an attempt")


def test_complete_slot_clock_starts_before_first_fit_and_replays(tmp_path: Path):
    policy = _valid_policy(
        per_attempt_wall_seconds=10.0, batch_wall_seconds=30.0,
        finalization_reserve_seconds=5.0,
    )
    ledger = Gate6ReceiptLedger(receipt_directory=tmp_path / "receipts")
    _, commitment, authority, _ = _setup_real_coordinator(
        planned_actions=("synthetic_no_fit_1", "synthetic_no_fit_2"),
        policy=policy, clock=lambda: 100.0, ledger=ledger,
    )
    authorization = authority.get_authorization(commitment.authorization_digest)
    if type(authorization) is not WorkloadAuthorization:
        pytest.fail("synthetic fixture lacks a typed authorization")
    timing = authority.begin_registered_batch(
        authorization=authorization, commitment=commitment, policy=policy,
    )
    if (timing.schema_version != "vixana.v6.batch-timing-record/1.2"
            or timing.batch_started_monotonic != 100.0
            or timing.batch_deadline_monotonic != 130.0
            or timing.usable_attempt_deadline_monotonic != 125.0):
        pytest.fail("pre-intake complete-slot timing is wrong")
    replay = Gate6ExecutionAuthority.reconstruct(
        Gate6ReceiptLedger.load(ledger.directory),
        clock=lambda: 100.0,
        policies_by_digest={policy.digest: policy},
        current_boot_id=get_current_linux_boot_id(),
    )
    if replay.get_batch_timing(commitment) != timing:
        pytest.fail("durable pre-intake timing did not replay")
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        authority.prepare_launch_intent(
            commitment=commitment, planned_fit_id="synthetic_no_fit_1",
            policy=policy, monotonic_time=116.0,
        )
