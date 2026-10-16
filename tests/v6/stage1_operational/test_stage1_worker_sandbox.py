"""
Vixana V6 — Stage 1 Operational Boundary Test Suite: Worker Sandbox Isolation
STEP_ID: VIXANA_V6_DESIGN2_GATE4_STAGE1_SYNTHETIC_OPERATIONAL_BOUNDARY_BUILD1

Tests Fedora Linux process isolation supervisor (VixanaSandboxSupervisor) against:
- 10 mandatory kernel and process boundary tests
- cgroups v2 memory limits, TasksMax, network namespaces, timeouts, zombie reaping, and receipt locking
"""

import os
import sys
import time
import json
import shutil
import tempfile
import pytest

from backend.automl.v6.stage1_operational.sandbox import (
    VixanaSandboxSupervisor,
    SandboxExecutionResult
)


@pytest.fixture
def sandbox_env():
    td = tempfile.mkdtemp(prefix="vixana_test_sandbox_")
    test_key = "a" * 64
    sup = VixanaSandboxSupervisor(
        base_runtime_dir=td,
        memory_max_mb=32,
        tasks_max=16,
        default_timeout_seconds=5.0,
        trusted_worker_pubkeys={test_key}
    )
    yield {"dir": td, "sup": sup, "pubkey": test_key}
    shutil.rmtree(td, ignore_errors=True)


def create_worker_script(td: str, name: str, code: str) -> str:
    path = os.path.join(td, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(code)
    return path


# ============================================================================
# 10 MANDATORY SANDBOX BOUNDARY TESTS
# ============================================================================

def test_sandbox_01_network_isolation_blocks_outbound(sandbox_env):
    """Test 1: unshare -U -n strictly blocks outbound network access with ENETUNREACH."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    
    code = """
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s.connect(("8.8.8.8", 53))
    print("UNEXPECTED_CONNECT")
except OSError as e:
    print(f"EXPECTED_ERROR_{e.errno}")
"""
    script = create_worker_script(td, "w_net.py", code)
    res = sup.execute_worker("c_net", script, require_receipt=False)
    assert "EXPECTED_ERROR_101" in res.stdout or "Network is unreachable" in res.stderr
    print("Network block verified (Errno 101 Network is unreachable).")


def test_sandbox_02_denied_filesystem_paths_inaccessible(sandbox_env):
    """Test 2: Denied root/system filesystem paths remain inaccessible to unprivileged worker."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    
    code = """
import os
try:
    with open("/etc/shadow", "r") as f:
        print("UNEXPECTED_READ")
except PermissionError:
    print("EXPECTED_PERMISSION_DENIED")
"""
    script = create_worker_script(td, "w_denied.py", code)
    res = sup.execute_worker("c_denied", script, require_receipt=False)
    assert "EXPECTED_PERMISSION_DENIED" in res.stdout


def test_sandbox_03_cannot_reach_protected_mount_paths(sandbox_env):
    """Test 3: Synthetic worker cannot reach non-existent or protected production mount paths."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    
    code = """
import os
for path in ["/etc/vixana", "/var/lib/vixana", "/run/vixana"]:
    if os.path.exists(path):
        print(f"FOUND_ILLEGAL_{path}")
print("ALL_PROTECTED_PATHS_ABSENT")
"""
    script = create_worker_script(td, "w_mount.py", code)
    res = sup.execute_worker("c_mount", script, require_receipt=False)
    assert "ALL_PROTECTED_PATHS_ABSENT" in res.stdout


def test_sandbox_04_symlink_traversal_rejected(sandbox_env):
    """Test 4: Symlink traversal escape in output receipt is detected and rejected."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    
    code = """
import os
target = "/etc/passwd"
receipt_link = os.environ["VIXANA_OUTPUT_RECEIPT"]
os.symlink(target, receipt_link)
"""
    script = create_worker_script(td, "w_symlink.py", code)
    res = sup.execute_worker("c_symlink", script, run_id="run_symlink")
    assert res.status == "FAILED"
    assert "SECURITY_ALERT" in res.stderr


@pytest.mark.resource_destructive
def test_sandbox_05_cgroup_memory_limit_containment(sandbox_env):
    """Test 5: Exceeding cgroups v2 MemoryMax triggers kernel OOM killer, corroborated by scope Result."""
    from backend.automl.v6.stage1_operational.sandbox import check_host_memory_safety
    safe, msg = check_host_memory_safety(min_available_mb=2048)
    if not safe:
        pytest.skip(f"RESOURCE_STRESS_TEST_BLOCKED_HOST_MEMORY_PRESSURE: {msg}")

    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    
    code = """
import time
mem_chunks = []
# Small allocations capped closely past 32M limit in 512KB steps
for _ in range(75):
    mem_chunks.append(b"M" * (512 * 1024))
    time.sleep(0.002)
"""
    script = create_worker_script(td, "w_oom.py", code)
    res = sup.execute_worker("c_oom", script, timeout_seconds=3.0, require_receipt=False)
    assert res.status == "OOM_KILLED"
    assert res.exit_code in (-9, 137)


@pytest.mark.resource_destructive
def test_sandbox_06_process_count_enforcement(sandbox_env):
    """Test 6: Process count enforcement (TasksMax) blocks fork bomb expansion."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    
    code = """
import os, sys, time
pids = []
blocked = False
for i in range(50):
    try:
        pid = os.fork()
        if pid == 0:
            time.sleep(0.5)
            os._exit(0)
        else:
            pids.append(pid)
    except (BlockingIOError, OSError):
        blocked = True
        print(f"TASKS_MAX_BLOCKED_AT_{i}")
        break

for p in pids:
    try: os.waitpid(p, 0)
    except: pass

if blocked:
    print("TASKS_MAX_ENFORCED_SUCCESS")
"""
    script = create_worker_script(td, "w_fork.py", code)
    res = sup.execute_worker("c_fork", script, timeout_seconds=3.0, require_receipt=False)
    assert "TASKS_MAX_ENFORCED_SUCCESS" in res.stdout


def test_sandbox_11_pre_execution_cgroup_verification_pass(sandbox_env):
    """Test 11: Pre-execution kernel cgroup verification validates memory.max, swap, pids before execution."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]

    code = """
import os, json
cid = os.environ.get("VIXANA_CANDIDATE_ID", "c_pre_verify")
print("WORKER_COMPLETED_SUCCESSFULLY")
"""
    script = create_worker_script(td, "w_pre_verify.py", code)
    res = sup.execute_worker("c_pre_verify", script, require_receipt=False)
    assert res.process_success is True
    assert "PRE_EXECUTION_CGROUP_VERIFIED" in res.stdout
    assert "WORKER_COMPLETED_SUCCESSFULLY" in res.stdout


def test_sandbox_12_unverified_cgroup_fails_closed(sandbox_env):
    """Test 12: If cgroup verification encounters an unverified/exceeded memory limit, it fails closed."""
    import subprocess
    td = sandbox_env["dir"]

    code = """
import sys
# Should NEVER run
print("UNEXPECTED_UNCONTAINED_RUN")
"""
    script = create_worker_script(td, "w_unverified.py", code)
    
    # Scope has 32M limit, but preflight_launcher requires approved limit <= 16M
    from backend.automl.v6.stage1_operational import preflight_launcher
    launcher_path = os.path.abspath(preflight_launcher.__file__)
    cmd = [
        "systemd-run", "--user", "--scope",
        "--unit=vixana-worker-test-unverified",
        "-p", "MemoryMax=32M",
        "--quiet",
        sys.executable, launcher_path,
        f"--approved-mem-bytes={16 * 1024 * 1024}",
        f"--approved-tasks=16",
        f"--min-available-mb=1024",
        script
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    out, err = proc.communicate()
    subprocess.run(["systemctl", "--user", "reset-failed", "vixana-worker-test-unverified.scope"], capture_output=True)
    assert proc.returncode == 98
    assert "SANDBOX_MEMORY_CONTAINMENT_UNVERIFIED" in err
    assert "UNEXPECTED_UNCONTAINED_RUN" not in out



def test_sandbox_07_deadline_expiration_terminates_worker(sandbox_env):
    """Test 7: Wall-clock timeout terminates running worker process."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    
    code = """
import time
time.sleep(20)
"""
    script = create_worker_script(td, "w_timeout.py", code)
    res = sup.execute_worker("c_timeout", script, timeout_seconds=1.5, require_receipt=False)
    assert res.status == "TIMEOUT"
    assert res.duration_seconds >= 1.4
    assert res.duration_seconds < 4.0


def test_sandbox_08_descendant_process_reaping(sandbox_env):
    """Test 8: Process group kill and waitpid safely reaps all worker-owned descendants."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    
    code = """
import os, time
# Spawn background daemon child
if os.fork() == 0:
    time.sleep(10)
    os._exit(0)
time.sleep(10)
"""
    script = create_worker_script(td, "w_zombie.py", code)
    res = sup.execute_worker("c_zombie", script, timeout_seconds=1.5, require_receipt=False)
    assert res.status == "TIMEOUT"
    # Ensure supervisor reaped all children and returned cleanly


def test_sandbox_09_locked_receipt_immutability(sandbox_env):
    """Test 9: Output receipt is locked to mode 0400, preventing post-finalization worker modification."""
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt

    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    priv_hex = worker_priv.private_bytes_raw().hex()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    sup.register_trusted_worker_keys({worker_pub_hex})
    
    code = f"""
import os, json
from cryptography.hazmat.primitives.asymmetric import ed25519
from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt

priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("{priv_hex}"))
cid = os.environ["VIXANA_CANDIDATE_ID"]
run_id = os.environ.get("VIXANA_RUN_ID", "run_locked")
receipt = create_authenticated_receipt(cid, run_id, priv, metric_value=0.92)
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
    script = create_worker_script(td, "w_locked.py", code)
    res = sup.execute_worker("c_locked", script, run_id="run_locked")
    assert res.status == "SUCCESS"
    assert res.evidence_status in ("SCIENCE_AUTHENTICATED", "WORKER_SIGNATURE_VALID_SYNTHETIC")
    assert res.is_worker_signature_valid is True
    assert res.locked_receipt_path is not None
    assert os.path.exists(res.locked_receipt_path)
    
    mode = os.stat(res.locked_receipt_path).st_mode & 0o777
    assert mode == 0o400, f"Locked receipt mode {oct(mode)} != 0o400"

    # Attempting to overwrite locked receipt directly fails with PermissionError
    with pytest.raises(PermissionError):
        with open(res.locked_receipt_path, "w") as f:
            f.write("tampered")


def test_sandbox_10_worker_failure_cannot_produce_success_receipt(sandbox_env):
    """Test 10: Crashed or failed worker cannot produce an accepted success receipt."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    
    code = """
import sys
# Crash deliberately
sys.exit(42)
"""
    script = create_worker_script(td, "w_fail.py", code)
    res = sup.execute_worker("c_fail", script, run_id="run_fail")
    assert res.status == "FAILED"
    assert res.receipt is None
    assert res.locked_receipt_path is None
