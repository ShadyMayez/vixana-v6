"""Targeted test suite for Science R5.1 Resource Sandbox Remediation 1.

STEP_ID: VIXANA_V6_CODEX_RESOURCE_SANDBOX_REMEDIATION1

Covers:
1. Normal clean exit with harmless probe.
2. Runtime imports (exact Modeling backend origin bd8905..., contracts, and Science bridge) in closed root without fit.
3. Strict policy validator (reject non-positive values, invalid swap != 0, excessive tmpfs > 250MB, timeout > 300s, non-512MB delta).
4. Request validation (reject external hosts, path traversal, bounded allocation/disk write clamping).
5. Missing host capabilities / honest preflight reporting (no false PASS).
6. Dynamic cgroup memory baseline + 512MiB cap enforcement and readback proof.
7. Finite bounded 80MiB allocation against 64MiB test cap with mandatory MemorySwapMax=0 and verified cgroup OOM proof.
8. Aggregate tmpfs disk capacity limits and write containment across /tmp, /dev, /run with ENOSPC proof.
9. Empirical namespace isolation (actual worker vs host namespace inode inequality for net and pid).
10. Hardware isolation: GPU device nodes and host user/system bus absence.
11. Supervisor timeout <= 300s, descendant process tree cleanup (child + grandchild PIDs verification).
12. Concurrency: multiple isolated scopes running concurrently without collisions.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

SCIENCE_PATH = Path(__file__).resolve().parents[2]
AUTOM_PATH = SCIENCE_PATH

if str(SCIENCE_PATH) not in sys.path:
    sys.path.insert(0, str(SCIENCE_PATH))
if str(AUTOM_PATH) not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH))

import pytest
from scripts.successor_preparation.unified_repo_binding_v1 import EXPECTED_SCIENCE_SOURCE_SHA256

from scripts.successor_preparation.science_r5_1_resource_sandbox_remediation1 import (
    ExecutionResult,
    PreflightReport,
    ProbeMode,
    ProbeRequest,
    RemediationOutcome,
    ResourceSandboxSupervisor,
    SandboxPolicy,
    SandboxValidator,
)


@pytest.fixture
def supervisor() -> ResourceSandboxSupervisor:
    return ResourceSandboxSupervisor()


def test_honest_preflight_and_capability_detection(supervisor: ResourceSandboxSupervisor) -> None:
    """Preflight must accurately inspect bwrap, systemd-run, cgroup v2 without claiming false pass."""
    report = SandboxValidator.check_preflight(supervisor.policy)
    assert isinstance(report, PreflightReport)
    assert report.bwrap_available is True
    assert report.systemd_run_available is True
    assert report.systemctl_available is True
    assert report.cgroup_v2_supported is True
    assert report.user_scope_supported is True
    assert report.python_venv_valid is True
    assert report.overall_ready is True
    assert len(report.reasons) == 0


def test_policy_validation_invariants() -> None:
    """Validator strictly rejects non-zero swap, excessive tmpfs, non-positive values, invalid timeouts, and invalid deltas."""
    # Reject non-zero swap
    with pytest.raises(ValueError, match="memory_swap_max_bytes must be 0"):
        SandboxPolicy(memory_swap_max_bytes=1024).validate()

    # Reject non-512MiB delta
    with pytest.raises(ValueError, match="memory_delta_bytes must be exactly 512MiB"):
        SandboxPolicy(memory_delta_bytes=256 * 1024 * 1024).validate()

    # Reject non-positive or excessive timeouts
    with pytest.raises(ValueError, match="timeout_seconds must be in"):
        SandboxPolicy(timeout_seconds=301.0).validate()
    with pytest.raises(ValueError, match="timeout_seconds must be in"):
        SandboxPolicy(timeout_seconds=-1.0).validate()

    # Reject non-positive tmpfs sizes
    with pytest.raises(ValueError, match="dev_tmpfs_bytes must be positive"):
        SandboxPolicy(dev_tmpfs_bytes=0).validate()
    with pytest.raises(ValueError, match="run_tmpfs_bytes must be positive"):
        SandboxPolicy(run_tmpfs_bytes=0).validate()
    with pytest.raises(ValueError, match="tmp_tmpfs_bytes must be positive"):
        SandboxPolicy(tmp_tmpfs_bytes=-100).validate()

    # Reject aggregate tmpfs > 250MB
    with pytest.raises(ValueError, match="exceeds maximum"):
        SandboxPolicy(tmp_tmpfs_bytes=260_000_000).validate()

    # Reject non-positive tasks_max
    with pytest.raises(ValueError, match="tasks_max must be positive"):
        SandboxPolicy(tasks_max=0).validate()


def test_request_validation_and_clamping() -> None:
    """ProbeRequest rejects path traversal, external network endpoints, and clamped bounds."""
    # Reject external network hosts
    with pytest.raises(ValueError, match="External network endpoints strictly forbidden"):
        ProbeRequest(mode=ProbeMode.NETWORK_CONNECT, params={"host": "8.8.8.8"}).validate()

    # Reject path traversal
    with pytest.raises(ValueError, match="Path traversal forbidden"):
        ProbeRequest(mode=ProbeMode.WRITE_TMP_BYTES, params={"target_path": "/tmp/../etc/passwd", "bytes": 100}).validate()

    # Reject arbitrary non-tmpfs destination
    with pytest.raises(ValueError, match="must be within /tmp, /run, or /dev/shm"):
        ProbeRequest(mode=ProbeMode.WRITE_TMP_BYTES, params={"target_path": "/usr/bin/evil", "bytes": 100}).validate()

    with pytest.raises(ValueError, match="must be within /tmp, /run, or /dev/shm"):
        ProbeRequest(mode=ProbeMode.WRITE_TMP_BYTES, params={"target_path": "/dev/zero", "bytes": 100}).validate()

    # Reject excessive allocation requests beyond safe clamp
    with pytest.raises(ValueError, match="clamped to max"):
        ProbeRequest(mode=ProbeMode.ALLOCATE_BYTES, params={"bytes": 500 * 1024 * 1024}).validate()

    # No caller can select an unreviewed learner worker through the fixed probe API.
    with pytest.raises(TypeError, match="Invalid probe mode type"):
        ProbeRequest(mode="learner_fit").validate()


def test_unreviewed_head_blocks_probe_before_launch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ResourceSandboxSupervisor, "_current_repo_head", lambda self: "0" * 40)
    res = ResourceSandboxSupervisor().run_probe(ProbeRequest(ProbeMode.NOOP), do_runtime_import=False)
    assert res.outcome == RemediationOutcome.SECURITY_REJECTED
    assert res.cleaned_up_cleanly is True
    assert "reviewed source identity" in (res.error_message or "")


def test_normal_exit_and_probe_lifecycle(supervisor: ResourceSandboxSupervisor) -> None:
    """Worker runs harmless NOOP probe, reads cgroup and exits 0 cleanly."""
    req = ProbeRequest(mode=ProbeMode.NOOP)
    res = supervisor.run_probe(req, do_runtime_import=False)

    assert res.outcome == RemediationOutcome.SUCCESS
    assert res.exit_code == 0
    assert res.cleaned_up_cleanly is True
    assert res.scope_evidence is not None
    assert res.scope_evidence.enforced_memory_swap_max == 0
    assert res.probe_output.get("status") == "OK"


def test_runtime_import_in_closed_root_with_exact_provenance(supervisor: ResourceSandboxSupervisor) -> None:
    """Worker imports exact Modeling backend and Science bridge with pinned file origins and SHA-256 hashes."""
    req = ProbeRequest(mode=ProbeMode.RUNTIME_IMPORT)
    res = supervisor.run_probe(req, do_runtime_import=True)

    assert res.outcome == RemediationOutcome.SUCCESS
    assert res.exit_code == 0
    assert res.sandbox_evidence is not None
    records = res.sandbox_evidence.imported_module_records

    # Check Modeling executor module origin and hash
    assert "backend.automl.v6.modeling_executor" in records
    me_rec = records["backend.automl.v6.modeling_executor"]
    assert str(AUTOM_PATH) in me_rec["path"]
    assert me_rec["sha256"] == "bd89058a42b7f1957fa89e374a260de84dd5118ba10603950c882ed2b26a2770"

    # Check Modeling contracts module origin and hash
    assert "backend.automl.v6.contracts" in records
    c_rec = records["backend.automl.v6.contracts"]
    assert str(AUTOM_PATH) in c_rec["path"]
    assert c_rec["sha256"] == "e71e3c550e4fc7632c5207bb00bb401acbb0fe9a277cde97050305e3c0884920"

    # Check Science bridge origin and hash
    assert "scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.bridge" in records
    br_rec = records["scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.bridge"]
    assert str(SCIENCE_PATH) in br_rec["path"]
    assert br_rec["sha256"] == EXPECTED_SCIENCE_SOURCE_SHA256[
        "scripts/successor_preparation/science_r5_1_execution_bridge_remediation1/bridge.py"
    ]


def test_cgroup_dynamic_baseline_plus_512m_cap(supervisor: ResourceSandboxSupervisor) -> None:
    """Verifies baseline memory measurement, setting baseline+512MiB and readback confirmation."""
    req = ProbeRequest(mode=ProbeMode.CGROUP_READ)
    res = supervisor.run_probe(req, do_runtime_import=True, enforce_delta=True)

    assert res.outcome == RemediationOutcome.SUCCESS
    assert res.scope_evidence is not None
    baseline = res.scope_evidence.baseline_memory_current
    enforced = res.scope_evidence.enforced_memory_max
    assert baseline is not None and baseline > 0
    assert enforced is not None
    assert enforced == baseline + (512 * 1024 * 1024)
    assert res.scope_evidence.enforced_memory_swap_max == 0


def test_bounded_finite_memory_allocation_and_oom_kill(supervisor: ResourceSandboxSupervisor) -> None:
    """Proves bounded finite 80MiB allocation against 64MiB cap with swap=0 triggers genuine kernel OOM."""
    req = ProbeRequest(
        mode=ProbeMode.ALLOCATE_BYTES,
        params={"bytes": 80 * 1024 * 1024}  # Bounded finite 80 MiB
    )
    res = supervisor.run_probe(
        req,
        do_runtime_import=False,
        initial_cap_override=64 * 1024 * 1024,
        enforce_delta=False,
    )

    # Must have genuine empirical OOM evidence from systemd / cgroup
    assert res.outcome == RemediationOutcome.OOM_KILLED
    assert res.scope_evidence is not None
    assert res.scope_evidence.oom_evidence_proven is True
    assert res.scope_evidence.cgroup_result == "oom-kill" or (res.scope_evidence.memory_events_oom_kill or 0) > 0
    assert res.cleaned_up_cleanly is True
    assert res.scope_evidence.cgroup_inode is not None
    assert res.scope_evidence.memory_events_initial is not None
    assert res.scope_evidence.memory_events_final is not None
    assert res.scope_evidence.memory_events_final["oom_kill"] > res.scope_evidence.memory_events_initial["oom_kill"]
    assert res.scope_evidence.scope_alive_at_worker_exit is True


def test_missing_initial_kernel_events_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ResourceSandboxSupervisor, "_read_memory_events_fd", staticmethod(lambda fd: {}))
    res = ResourceSandboxSupervisor().run_probe(ProbeRequest(ProbeMode.NOOP), do_runtime_import=False)
    assert res.outcome == RemediationOutcome.SECURITY_REJECTED
    assert res.cleaned_up_cleanly is True
    assert res.scope_evidence is not None
    assert res.scope_evidence.memory_events_initial is None


@pytest.mark.parametrize("systemd_result", ["success", "oom-kill"])
def test_missing_final_oom_evidence_stays_unverified(
    monkeypatch: pytest.MonkeyPatch, systemd_result: str,
) -> None:
    real_reader = ResourceSandboxSupervisor._read_memory_events_fd
    reads = 0

    def lose_final_counters(fd: int | None) -> dict[str, int]:
        nonlocal reads
        reads += 1
        return real_reader(fd) if reads == 1 else {}

    monkeypatch.setattr(ResourceSandboxSupervisor, "_read_memory_events_fd", staticmethod(lose_final_counters))
    monkeypatch.setattr(ResourceSandboxSupervisor, "_query_scope_cgroup_props",
                        lambda self, unit_name: {"Result": systemd_result, "OOMKills": "1"})
    res = ResourceSandboxSupervisor().run_probe(
        ProbeRequest(ProbeMode.ALLOCATE_BYTES, {"bytes": 80 * 1024 * 1024}),
        do_runtime_import=False, initial_cap_override=64 * 1024 * 1024, enforce_delta=False,
    )
    assert res.outcome == RemediationOutcome.UNVERIFIED
    assert res.scope_evidence is not None
    assert res.scope_evidence.oom_evidence_proven is False
    assert res.cleaned_up_cleanly is True


def test_keeper_holds_scope_through_delayed_systemd_readback(monkeypatch: pytest.MonkeyPatch) -> None:
    def delayed_success(self: ResourceSandboxSupervisor, unit_name: str) -> dict[str, str]:
        time.sleep(0.2)
        return {"Result": "success"}

    monkeypatch.setattr(ResourceSandboxSupervisor, "_query_scope_cgroup_props", delayed_success)
    res = ResourceSandboxSupervisor().run_probe(
        ProbeRequest(ProbeMode.ALLOCATE_BYTES, {"bytes": 80 * 1024 * 1024}),
        do_runtime_import=False, initial_cap_override=64 * 1024 * 1024, enforce_delta=False,
    )
    assert res.outcome == RemediationOutcome.OOM_KILLED
    assert res.scope_evidence is not None
    assert res.scope_evidence.memory_events_final is not None
    assert res.scope_evidence.memory_events_final["oom_kill"] > 0
    assert res.scope_evidence.scope_alive_at_worker_exit is True


@pytest.mark.parametrize("generation", ["child", "grandchild"])
def test_descendant_memory_in_same_cgroup_and_bounded_oom(generation: str) -> None:
    sup = ResourceSandboxSupervisor()
    request = ProbeRequest(ProbeMode.DESCENDANT_ALLOCATE_BYTES,
                           {"bytes": 80 * 1024 * 1024, "generation": generation})
    res = sup.run_probe(request, do_runtime_import=False,
                        initial_cap_override=64 * 1024 * 1024, enforce_delta=False)
    assert res.outcome == RemediationOutcome.OOM_KILLED
    assert res.cleaned_up_cleanly is True
    assert res.scope_evidence is not None
    assert res.scope_evidence.oom_evidence_proven is True
    assert res.scope_evidence.memory_events_initial is not None
    assert res.scope_evidence.memory_events_final is not None
    assert res.scope_evidence.memory_events_final["oom_kill"] > res.scope_evidence.memory_events_initial["oom_kill"]
    scope_name = res.scope_evidence.unit_name
    for role in ("worker", "child", "grandchild"):
        assert res.probe_output[f"{role}_cgroup"].endswith(scope_name)


@pytest.mark.parametrize("generation", ["child", "grandchild"])
def test_descendant_small_allocation_is_counted_without_oom(generation: str) -> None:
    res = ResourceSandboxSupervisor().run_probe(
        ProbeRequest(ProbeMode.DESCENDANT_ALLOCATE_BYTES,
                     {"bytes": 1024 * 1024, "generation": generation}),
        do_runtime_import=False,
    )
    assert res.outcome == RemediationOutcome.SUCCESS
    assert res.cleaned_up_cleanly is True
    assert res.probe_output["child_exit_code"] == 0
    assert res.scope_evidence is not None
    assert res.scope_evidence.memory_events_final is not None
    assert res.scope_evidence.memory_events_final["oom_kill"] == 0
    for role in ("worker", "child", "grandchild"):
        assert res.probe_output[f"{role}_cgroup"].endswith(res.scope_evidence.unit_name)


def test_tmpfs_aggregate_disk_capacity_and_write_containment(supervisor: ResourceSandboxSupervisor) -> None:
    """Proves private tmpfs mounts /tmp, /dev, /run have sum capacities <= 250MB and enforce ENOSPC."""
    req = ProbeRequest(mode=ProbeMode.TMPFS_INSPECT)
    res = supervisor.run_probe(req, do_runtime_import=False)
    assert res.outcome == RemediationOutcome.SUCCESS
    mounts = res.probe_output.get("tmpfs_stats", {})
    assert "/" in mounts
    assert "/tmp" in mounts
    assert "/dev" in mounts
    assert "/run" in mounts

    total_bytes = sum(m["total_bytes"] for m in mounts.values() if "total_bytes" in m)
    assert total_bytes <= 250_000_000, f"Aggregate tmpfs {total_bytes} exceeds 250MB"
    assert mounts["/dev"]["total_bytes"] <= 65536
    assert mounts["/"]["total_bytes"] <= supervisor.policy.root_tmpfs_bytes

    # Test write containment beyond limit in /tmp (50MB tmpfs -> write 60MB fails with ENOSPC)
    write_req = ProbeRequest(
        mode=ProbeMode.WRITE_TMP_BYTES,
        params={"target_path": "/tmp/test_overflow.dat", "bytes": 60 * 1024 * 1024}
    )
    write_res = supervisor.run_probe(write_req, do_runtime_import=False)
    assert write_res.outcome == RemediationOutcome.SUCCESS
    assert write_res.probe_output.get("status") == "OS_ERROR"
    assert write_res.probe_output.get("errno") == 28


def test_empirical_namespace_isolation(supervisor: ResourceSandboxSupervisor) -> None:
    """Empirically proves namespace isolation by verifying worker net & pid inodes differ from host."""
    req = ProbeRequest(mode=ProbeMode.NOOP)
    res = supervisor.run_probe(req, do_runtime_import=False)
    assert res.outcome == RemediationOutcome.SUCCESS
    assert res.sandbox_evidence is not None
    assert res.sandbox_evidence.unshare_net_proven is True
    assert res.sandbox_evidence.unshare_pid_proven is True
    assert res.sandbox_evidence.worker_net_ns != res.sandbox_evidence.supervisor_net_ns
    assert res.sandbox_evidence.worker_pid_ns != res.sandbox_evidence.supervisor_pid_ns


def test_network_loopback_isolation(supervisor: ResourceSandboxSupervisor) -> None:
    """Proves network connection within isolated network namespace fails even to local loopback."""
    req = ProbeRequest(
        mode=ProbeMode.NETWORK_CONNECT,
        params={"host": "127.0.0.1", "port": 80}
    )
    res = supervisor.run_probe(req, do_runtime_import=False)
    assert res.outcome == RemediationOutcome.SUCCESS
    assert res.probe_output.get("network_connected") is False


def test_hardware_and_bus_isolation(supervisor: ResourceSandboxSupervisor) -> None:
    """Proves GPU device nodes (nvidia, dri, kfd) and DBus host bus are absent."""
    req = ProbeRequest(mode=ProbeMode.INSPECT_DEVICES)
    res = supervisor.run_probe(req, do_runtime_import=False)
    assert res.outcome == RemediationOutcome.SUCCESS
    dev_info = res.probe_output.get("device_inspection", {})
    assert dev_info.get("gpu_present") is False
    assert dev_info.get("dbus_present") is False
    dev_entries = set(dev_info.get("dev_entries", []))
    assert dev_entries.issubset({"null", "zero", "random", "urandom"})


def test_timeout_and_descendant_process_tree_cleanup(supervisor: ResourceSandboxSupervisor) -> None:
    """Proves supervisor kills scope, child, and grandchild processes on timeout, verifying dead PIDs."""
    # Bounded 1.5s timeout with child and grandchild sleep
    custom_policy = SandboxPolicy(timeout_seconds=1.5, bootstrap_timeout_seconds=1.0)
    strict_sup = ResourceSandboxSupervisor(policy=custom_policy)

    req = ProbeRequest(
        mode=ProbeMode.DESCENDANT_SPAWN,
        params={"sleep_seconds": 5.0}
    )
    res = strict_sup.run_probe(req, do_runtime_import=False)

    assert res.outcome == RemediationOutcome.TIMEOUT_KILLED
    assert res.cleaned_up_cleanly is True
    assert res.scope_evidence is not None
    assert res.scope_evidence.descendant_pids_absent is True


def test_concurrent_scopes_isolation(supervisor: ResourceSandboxSupervisor) -> None:
    """A second scope cannot widen the experiment's aggregate disk allowance."""
    import concurrent.futures

    def run_worker(idx: int) -> ExecutionResult:
        req = ProbeRequest(
            mode=ProbeMode.DESCENDANT_SPAWN,
            params={"sleep_seconds": 2.0}
        )
        return supervisor.run_probe(req, do_runtime_import=False)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run_worker, i) for i in range(2)]
        results = [f.result() for f in futures]

    assert len(results) == 2
    assert sorted(r.outcome.value for r in results) == [
        RemediationOutcome.SECURITY_REJECTED.value, RemediationOutcome.SUCCESS.value
    ]
    assert all(r.cleaned_up_cleanly for r in results)


def test_reviewer_root_and_repo_write_challenge(supervisor: ResourceSandboxSupervisor) -> None:
    """The root itself is capped and read-only repo mounts reject writes."""
    code = """import os
for path in ('/vixana_review_probe', __REPO_PROBE__):
 try:
  with open(path, 'wb') as stream: stream.write(b'x' * 2097152)
  print(path, 'WRITE_OK')
 except OSError as exc: print(path, 'ERRNO', exc.errno)
print('ROOT_CAP', os.statvfs('/').f_blocks * os.statvfs('/').f_frsize)
""".replace("__REPO_PROBE__", repr(str(SCIENCE_PATH / "vixana_review_probe")))
    proc = subprocess.run(
        supervisor._build_bwrap_command(["/usr/bin/python3", "-c", code]),
        cwd=supervisor.policy.modeling_path, capture_output=True, text=True,
        close_fds=True, timeout=5,
    )
    assert proc.returncode == 0, proc.stderr
    assert "/vixana_review_probe ERRNO 28" in proc.stdout
    assert f"{SCIENCE_PATH}/vixana_review_probe ERRNO 30" in proc.stdout
    assert f"ROOT_CAP {supervisor.policy.root_tmpfs_bytes}" in proc.stdout
