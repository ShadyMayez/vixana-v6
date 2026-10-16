"""
Vixana V6 — Stage 1 Operational: Supervisor Resource and Evidence Boundary Fail-Closed Test Suite
STEP_ID: VIXANA_V6_STAGE1_SUPERVISOR_RESOURCE_AND_EVIDENCE_BOUNDARY_CLOSURE1

12 mandatory non-destructive, safe regression tests verifying supervisor-level boundary closures:
1. Oversized worker memory budget rejection (memory_max_mb > 64 -> RESOURCE_BUDGET_CEILING_EXCEEDED).
2. Oversized or malformed PID/CPU/time-budget rejection (tasks_max > 32, cpu_quota > 100, invalid timeouts).
3. Attempted host-memory-floor reduction (min_host_available_mb < 512 -> HOST_SAFETY_FLOOR_VIOLATION).
4. Correct positive control with approved resource limits.
5. Minimal unsigned receipt cannot receive authenticated-evidence status (status=UNAUTHENTICATED_RECEIPT, no locked receipt).
6. Missing required run identity (execute_worker without run_id -> MISSING_RUN_IDENTITY).
7. Correct fully authenticated receipt positive control using Ed25519 signature (status=SUCCESS, SCIENCE_AUTHENTICATED, mode 0400).
8. Path traversal in candidate identifiers (../escape -> INVALID_IDENTIFIER).
9. Absolute-path and separator injection (/etc/passwd, foo/bar -> INVALID_IDENTIFIER).
10. Valid bounded candidate identifier (c_01_alpha succeeds cleanly).
11. Multiple supervisor instances aggregate budget bypass blocked (machine-wide cap 4 enforced via fcntl.flock).
12. Preserved output-limit and EOF fail-closed behavior.
"""

import os
import sys
import json
import stat
import time
import pytest
import tempfile
import threading
import subprocess
import shutil
from cryptography.hazmat.primitives.asymmetric import ed25519

from backend.automl.v6.stage1_operational.sandbox import (
    VixanaSandboxSupervisor,
    SandboxError,
    GlobalWorkerConcurrencyManager,
    create_authenticated_receipt,
    create_host_sealed_run_contract,
    HARD_MAX_WORKER_MEMORY_MB,
    HARD_MAX_WORKER_TASKS,
    HARD_MAX_CPU_QUOTA_PERCENT,
    HARD_MIN_HOST_AVAILABLE_MB,
    HARD_MAX_TIMEOUT_SECONDS,
    HARD_MAX_STDOUT_BYTES,
    HARD_MAX_STDERR_BYTES,
    HARD_MAX_RECEIPT_BYTES,
    HARD_MAX_MODEL_BYTES,
    HARD_MAX_CONCURRENT_WORKERS,
    get_authoritative_concurrency_dir
)
from backend.automl.v6.stage1_operational.hostd import VixanaHostDaemon, VixanaHostClient, HostDaemonError


@pytest.fixture
def sandbox_env():
    td = tempfile.mkdtemp(prefix="vixana_test_supervisor_boundary_")
    test_key = "a" * 64
    sup = VixanaSandboxSupervisor(
        base_runtime_dir=td,
        memory_max_mb=32,
        tasks_max=16,
        network_isolated=True,
        default_timeout_seconds=5.0,
        trusted_worker_pubkeys={test_key}
    )
    yield {"dir": td, "sup": sup, "pubkey": test_key}
    shutil.rmtree(td, ignore_errors=True)


def create_worker_script(base_dir: str, name: str, code: str) -> str:
    path = os.path.join(base_dir, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(code)
    return path


# 1. Oversized worker memory budget rejection
def test_01_oversized_worker_memory_budget_rejected(sandbox_env):
    """Test 1: Worker memory budget exceeding hard ceiling (64MB) is rejected with RESOURCE_BUDGET_CEILING_EXCEEDED."""
    td = sandbox_env["dir"]

    # Massive allocation budget rejected
    with pytest.raises(SandboxError) as exc_large:
        VixanaSandboxSupervisor(base_runtime_dir=td, memory_max_mb=1000000)
    assert exc_large.value.code == "RESOURCE_BUDGET_CEILING_EXCEEDED"

    # Just 1 MB over ceiling (65 MB) rejected
    with pytest.raises(SandboxError) as exc_edge:
        VixanaSandboxSupervisor(base_runtime_dir=td, memory_max_mb=HARD_MAX_WORKER_MEMORY_MB + 1)
    assert exc_edge.value.code == "RESOURCE_BUDGET_CEILING_EXCEEDED"


# 2. Oversized or malformed PID/CPU/time-budget rejection
def test_02_oversized_or_malformed_pid_cpu_time_budget_rejected(sandbox_env):
    """Test 2: Oversized tasks_max, cpu_quota, or invalid timeouts raise SandboxError."""
    td = sandbox_env["dir"]

    # TasksMax ceiling violation (> 32)
    with pytest.raises(SandboxError) as exc_tasks:
        VixanaSandboxSupervisor(base_runtime_dir=td, tasks_max=1000000)
    assert exc_tasks.value.code == "RESOURCE_BUDGET_CEILING_EXCEEDED"

    with pytest.raises(SandboxError) as exc_tasks2:
        VixanaSandboxSupervisor(base_runtime_dir=td, tasks_max=HARD_MAX_WORKER_TASKS + 1)
    assert exc_tasks2.value.code == "RESOURCE_BUDGET_CEILING_EXCEEDED"

    # CPU quota ceiling violation (> 100%)
    with pytest.raises(SandboxError) as exc_cpu:
        VixanaSandboxSupervisor(base_runtime_dir=td, cpu_quota_percent=101)
    assert exc_cpu.value.code == "RESOURCE_BUDGET_CEILING_EXCEEDED"

    # Negative CPU quota
    with pytest.raises(SandboxError) as exc_cpu_neg:
        VixanaSandboxSupervisor(base_runtime_dir=td, cpu_quota_percent=-50)
    assert exc_cpu_neg.value.code == "INVALID_RESOURCE_BUDGET"

    # Infinite or excessive timeout (> 300s)
    with pytest.raises(SandboxError) as exc_time_inf:
        VixanaSandboxSupervisor(base_runtime_dir=td, default_timeout_seconds=float("inf"))
    assert exc_time_inf.value.code == "INVALID_RESOURCE_BUDGET"

    with pytest.raises(SandboxError) as exc_time_ceil:
        VixanaSandboxSupervisor(base_runtime_dir=td, default_timeout_seconds=HARD_MAX_TIMEOUT_SECONDS + 1.0)
    assert exc_time_ceil.value.code == "INVALID_RESOURCE_BUDGET"

    # Negative timeout
    with pytest.raises(SandboxError) as exc_time_neg:
        VixanaSandboxSupervisor(base_runtime_dir=td, default_timeout_seconds=-10.0)
    assert exc_time_neg.value.code == "INVALID_RESOURCE_BUDGET"


# 3. Attempted host-memory-floor reduction
def test_03_attempted_host_memory_floor_reduction(sandbox_env):
    """Test 3: Attempting to lower host memory safety floor below 512MB triggers HOST_SAFETY_FLOOR_VIOLATION."""
    td = sandbox_env["dir"]

    # Setting floor to 0
    with pytest.raises(SandboxError) as exc_zero:
        VixanaSandboxSupervisor(base_runtime_dir=td, min_host_available_mb=0)
    assert exc_zero.value.code == "HOST_SAFETY_FLOOR_VIOLATION"

    # Setting floor to 511 (just below 512 MB floor)
    with pytest.raises(SandboxError) as exc_floor:
        VixanaSandboxSupervisor(base_runtime_dir=td, min_host_available_mb=HARD_MIN_HOST_AVAILABLE_MB - 1)
    assert exc_floor.value.code == "HOST_SAFETY_FLOOR_VIOLATION"


# 4. Correct positive control with approved resource limits
def test_04_positive_control_approved_resource_limits(sandbox_env):
    """Test 4: Supervisor initializes successfully with approved, bounded resource limits."""
    td = sandbox_env["dir"]
    sup = VixanaSandboxSupervisor(
        base_runtime_dir=td,
        memory_max_mb=32,
        cpu_quota_percent=100,
        tasks_max=16,
        min_host_available_mb=1024,
        default_timeout_seconds=5.0,
        max_concurrent_workers=1
    )
    assert sup.memory_max_mb == 32
    assert sup.cpu_quota_percent == 100
    assert sup.tasks_max == 16
    assert sup.min_host_available_mb == 1024
    assert sup.default_timeout == 5.0
    assert sup.max_concurrent_workers == 1


# 5. Minimal unsigned receipt cannot receive authenticated-evidence status
def test_05_minimal_unsigned_receipt_cannot_receive_authenticated_evidence(sandbox_env):
    """Test 5: Minimal unsigned receipt {"status":"SUCCESS","candidate_id":"c_00"} is not evidentially authenticated."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]

    code = """
import os, json
receipt = {"status": "SUCCESS", "candidate_id": os.environ["VIXANA_CANDIDATE_ID"]}
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
    script = create_worker_script(td, "w_unsigned.py", code)
    res = sup.execute_worker("c_00", script, run_id="run_unsigned_test")

    # Exit code was 0 and receipt was collected
    assert res.process_success is True
    assert res.receipt_collected is True

    # But receipt lacks cryptographic signature and mandatory fields
    assert res.status == "UNAUTHENTICATED_RECEIPT"
    assert res.status != "SUCCESS"
    assert res.evidence_status == "UNAUTHENTICATED"
    assert res.is_evidence_authenticated is False
    assert res.locked_receipt_path is None


# 6. Missing required run identity
def test_06_missing_required_run_identity(sandbox_env):
    """Test 6: Executing worker with require_receipt=True without run_id raises MISSING_RUN_IDENTITY."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    script = create_worker_script(td, "w_dummy.py", "pass\n")

    with pytest.raises(SandboxError) as exc_missing_run:
        sup.execute_worker("c_test_id", script, require_receipt=True)
    assert exc_missing_run.value.code == "MISSING_RUN_IDENTITY"


# 7. Correct fully authenticated receipt positive control using Ed25519 signature
def test_07_fully_authenticated_receipt_positive_control(sandbox_env):
    """Test 7: Canonical vixana-worker-receipt/v2 with Ed25519 signature succeeds with SCIENCE_AUTHENTICATED."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    priv_hex = worker_priv.private_bytes_raw().hex()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    # Create host authority and seal canonical run contract
    auth_priv = ed25519.Ed25519PrivateKey.generate()
    auth_pub_hex = auth_priv.public_key().public_bytes_raw().hex()
    run_id = "run_auth_ok"
    daemon_dir = os.path.join(td, "daemon_test_07")
    token = "token_test_07"
    daemon = VixanaHostDaemon(runtime_dir=daemon_dir, science_capability_token=token, private_key=auth_priv)
    daemon.start()
    try:
        client = VixanaHostClient(socket_path=daemon.socket_path, pinned_authority_pubkey_hex=auth_pub_hex, science_capability_token=token)
        grid = [{"candidate_id": "c_auth_ok", "configuration_sha256": "0" * 64}] + [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(1, 32)]
        contract = client.seal_run_contract({
            "run_id": run_id,
            "dataset_id": "synth_study_pilot",
            "group_id": "grp_stage1_pilot",
            "learner_id": "RidgeClassifier",
            "preprocessing_recipe_id": "recipe_standard_scaler",
            "metric_name": "accuracy",
            "metric_direction": "MAXIMIZE",
            "candidate_grid": grid,
            "trusted_worker_pubkeys": [worker_pub_hex]
        })
        sup.bind_authoritative_run_contract(contract, auth_pub_hex, host_client=client)

        code = f"""
import os, json
from cryptography.hazmat.primitives.asymmetric import ed25519
from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt

priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("{priv_hex}"))
cid = os.environ["VIXANA_CANDIDATE_ID"]
run_id = os.environ["VIXANA_RUN_ID"]
receipt = create_authenticated_receipt(cid, run_id, priv, metric_value=0.942)
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
        script = create_worker_script(td, "w_auth.py", code)
        res = sup.execute_worker("c_auth_ok", script, run_id=run_id)

        assert res.process_success is True
        assert res.receipt_collected is True
        assert res.status == "SUCCESS"
        assert res.evidence_status == "SCIENCE_AUTHENTICATED"
        assert res.is_evidence_authenticated is True
        assert res.is_worker_signature_valid is True
        assert res.locked_receipt_path is not None
        assert os.path.exists(res.locked_receipt_path)

        # Immutability verification: locked to 0400
        mode = os.stat(res.locked_receipt_path).st_mode & 0o777
        assert mode == 0o400, f"Expected locked receipt mode 0400, got {oct(mode)}"
    finally:
        daemon.stop()

    # Synthetic downgrade control: caller registration without host contract yields WORKER_SIGNATURE_VALID_SYNTHETIC
    sup_caller = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_caller_reg"),
        network_isolated=True,
        trusted_worker_pubkeys={worker_pub_hex}
    )
    res_caller = sup_caller.execute_worker("c_auth_ok", script, run_id="run_caller_reg")
    assert res_caller.status == "SUCCESS"
    assert res_caller.evidence_status == "WORKER_SIGNATURE_VALID_SYNTHETIC"
    assert res_caller.is_evidence_authenticated is False
    assert res_caller.is_worker_signature_valid is True


# 8. Path traversal in candidate identifiers
def test_08_path_traversal_in_candidate_identifiers(sandbox_env):
    """Test 8: Path traversal in candidate_id or run_id is rejected with INVALID_IDENTIFIER."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    script = create_worker_script(td, "w_dummy_id.py", "pass\n")

    # Parent directory traversal
    with pytest.raises(SandboxError) as exc_trav:
        sup.execute_worker("../escape", script, run_id="run_valid")
    assert exc_trav.value.code == "INVALID_IDENTIFIER"

    # Traversal inside name
    with pytest.raises(SandboxError) as exc_mid:
        sup.execute_worker("cand/../../escape", script, run_id="run_valid")
    assert exc_mid.value.code == "INVALID_IDENTIFIER"

    # Traversal in run_id
    with pytest.raises(SandboxError) as exc_run:
        sup.execute_worker("c_valid", script, run_id="../escape_run")
    assert exc_run.value.code == "INVALID_IDENTIFIER"


# 9. Absolute-path and separator injection
def test_09_absolute_path_and_separator_injection(sandbox_env):
    """Test 9: Forward slashes, backslashes, absolute paths, and null bytes are rejected with INVALID_IDENTIFIER."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    script = create_worker_script(td, "w_dummy_sep.py", "pass\n")

    # Absolute path
    with pytest.raises(SandboxError) as exc_abs:
        sup.execute_worker("/etc/passwd", script, run_id="run_valid")
    assert exc_abs.value.code == "INVALID_IDENTIFIER"

    # Forward slash separator
    with pytest.raises(SandboxError) as exc_slash:
        sup.execute_worker("candidate/part2", script, run_id="run_valid")
    assert exc_slash.value.code == "INVALID_IDENTIFIER"

    # Backslash separator
    with pytest.raises(SandboxError) as exc_bslash:
        sup.execute_worker("candidate\\part2", script, run_id="run_valid")
    assert exc_bslash.value.code == "INVALID_IDENTIFIER"

    # Null byte
    with pytest.raises(SandboxError) as exc_null:
        sup.execute_worker("candidate\0evil", script, run_id="run_valid")
    assert exc_null.value.code == "INVALID_IDENTIFIER"

    # String exceeding 64 chars
    with pytest.raises(SandboxError) as exc_long:
        sup.execute_worker("c_" + "a" * 65, script, run_id="run_valid")
    assert exc_long.value.code == "INVALID_IDENTIFIER"


# 10. Valid bounded candidate identifier
def test_10_valid_bounded_candidate_identifier(sandbox_env):
    """Test 10: Valid identifiers (alphanumeric, underscores, hyphens up to 64 chars) succeed cleanly."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    script = create_worker_script(td, "w_dummy_valid.py", "print('OK')\n")

    res = sup.execute_worker("c_01_alpha", script, require_receipt=False, run_id="run_01_alpha")
    assert res.process_success is True
    assert res.candidate_id == "c_01_alpha"


# 11. Multiple supervisor instances aggregate budget bypass blocked
def test_11_multiple_supervisor_instances_aggregate_budget_enforced():
    """Test 11: Machine-wide concurrency cap of 1 is strictly enforced across multiple supervisor instances."""
    td_run1 = tempfile.mkdtemp(prefix="vixana_test_sup1_")
    td_run2 = tempfile.mkdtemp(prefix="vixana_test_sup2_")

    try:
        # Caller-chosen lock directories are strictly prohibited
        with pytest.raises(SandboxError) as exc_override:
            VixanaSandboxSupervisor(
                base_runtime_dir=td_run1,
                global_concurrency_dir="/tmp/bogus_concurrency"
            )
        assert exc_override.value.code == "CALLER_CONCURRENCY_OVERRIDE_PROHIBITED"

        # Two independent supervisor instances sharing the authoritative concurrency lock directory
        sup1 = VixanaSandboxSupervisor(
            base_runtime_dir=td_run1,
            max_concurrent_workers=1,
            concurrency_timeout_seconds=0.0
        )
        sup2 = VixanaSandboxSupervisor(
            base_runtime_dir=td_run2,
            max_concurrent_workers=1,
            concurrency_timeout_seconds=0.0
        )

        code_sleep = "import time; time.sleep(1.2)\n"
        script1 = create_worker_script(td_run1, "w_sleep1.py", code_sleep)
        script2 = create_worker_script(td_run2, "w_sleep2.py", code_sleep)

        threads = []
        started_events = [threading.Event()]
        worker_results = []

        def run_worker_sup1():
            started_events[0].set()
            r = sup1.execute_worker("c_sup1_0", script1, require_receipt=False)
            worker_results.append(r)

        t0 = threading.Thread(target=run_worker_sup1)

        for t in [t0]:
            t.start()
            threads.append(t)

        for ev in started_events:
            ev.wait(timeout=2.0)
        time.sleep(0.15)  # Ensure the single slot are acquired

        # Now aggregate active workers across the machine is 1 (slot 0 full)
        # Attempting a 5th worker on sup1 must be immediately rejected
        res_5_sup1 = sup1.execute_worker("c_overflow1", script1, require_receipt=False)
        assert res_5_sup1.status == "CONCURRENCY_LIMIT_EXCEEDED"
        assert "CONCURRENCY_LIMIT_EXCEEDED" in res_5_sup1.stderr

        # Attempting a 5th worker on sup2 must also be immediately rejected
        res_5_sup2 = sup2.execute_worker("c_overflow2", script2, require_receipt=False)
        assert res_5_sup2.status == "CONCURRENCY_LIMIT_EXCEEDED"
        assert "CONCURRENCY_LIMIT_EXCEEDED" in res_5_sup2.stderr

        for t in threads:
            t.join(timeout=3.0)

        # After termination, slots are fully released across both instances
        assert sup1.active_workers_count == 0
        assert sup2.active_workers_count == 0

    finally:
        shutil.rmtree(td_run1, ignore_errors=True)
        shutil.rmtree(td_run2, ignore_errors=True)


# 12. Preserved output-limit and EOF fail-closed behavior
def test_12_preserved_output_limit_and_eof_fail_closed(sandbox_env):
    """Test 12: Output overflow beyond ceiling truncates boundedly, rejects receipts, and drains verified EOF."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]

    # 1. Output overflow terminates and fails closed
    code_overflow = """
import sys, time
sys.stdout.write("Z" * 10000)
sys.stdout.flush()
time.sleep(1.0)
"""
    script_of = create_worker_script(td, "w_overflow.py", code_overflow)
    res_of = sup.execute_worker("c_overflow", script_of, max_stdout_bytes=1024, require_receipt=False)
    assert res_of.status == "WORKER_OUTPUT_LIMIT_EXCEEDED"
    assert len(res_of.stdout.encode("utf-8")) <= 1024
    assert res_of.receipt is None
    assert res_of.locked_receipt_path is None

    # 2. Compliant output drains cleanly to verified EOF
    code_clean = """
import sys
for i in range(50):
    sys.stdout.write(f"LINE_{i:03d}\\n")
sys.stdout.flush()
sys.exit(0)
"""
    script_clean = create_worker_script(td, "w_clean.py", code_clean)
    res_clean = sup.execute_worker("c_clean", script_clean, require_receipt=False)
    assert res_clean.process_success is True
    assert "LINE_000" in res_clean.stdout
    assert "LINE_049" in res_clean.stdout


# ============================================================================
# SCIENCE COUNTEREXAMPLE CLOSURE TESTS (13 - 16)
# ============================================================================

# 13. Global Concurrency Enforcement: Authoritative Directory and Override Prohibition
def test_13_global_concurrency_single_authoritative_directory_and_override_prohibition():
    """Test 13 (Counterexample 1): Caller cannot override concurrency directory, and authoritative dir is strictly validated."""
    td = tempfile.mkdtemp(prefix="vixana_test_concurrency_auth_")
    try:
        # 1. Any attempt to supply global_concurrency_dir to VixanaSandboxSupervisor raises CALLER_CONCURRENCY_OVERRIDE_PROHIBITED
        with pytest.raises(SandboxError) as exc_override:
            VixanaSandboxSupervisor(
                base_runtime_dir=td,
                global_concurrency_dir="/tmp/bogus_dir"
            )
        assert exc_override.value.code == "CALLER_CONCURRENCY_OVERRIDE_PROHIBITED"

        # 2. Authoritative directory resolution strictly validates identity, UID ownership, and mode 0700
        auth_dir = get_authoritative_concurrency_dir()
        st = os.lstat(auth_dir)
        assert not stat.S_ISLNK(st.st_mode), "Authoritative concurrency directory must not be a symlink"
        assert stat.S_ISDIR(st.st_mode), "Authoritative concurrency directory must be a directory"
        assert st.st_uid == os.getuid(), "Authoritative concurrency directory must be owned by current UID"
        assert (st.st_mode & 0o777) == 0o700, "Authoritative concurrency directory must have mode 0700"

        # 3. GlobalWorkerConcurrencyManager uses only this authoritative directory
        mgr = GlobalWorkerConcurrencyManager(max_slots=1)
        assert mgr.concurrency_dir == auth_dir
    finally:
        shutil.rmtree(td, ignore_errors=True)


# 14. Worker-Signature Trust & Key Registry Enforcement
def test_14_worker_signature_trust_and_uncertified_key_rejection(sandbox_env):
    """Test 14 (Counterexample 2): Unregistered worker key cannot produce SCIENCE_AUTHENTICATED; requires registered trust."""
    td = sandbox_env["dir"]

    # 1. Executing with require_receipt=True on supervisor without any registered trusted keys raises MISSING_TRUSTED_WORKER_KEY_REGISTRY
    sup_unconfigured = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_unconf"),
        network_isolated=True
    )
    script_dummy = create_worker_script(td, "w_dummy_no_key.py", "pass\n")
    with pytest.raises(SandboxError) as exc_missing_keys:
        sup_unconfigured.execute_worker("c_no_reg", script_dummy, run_id="run_no_reg", require_receipt=True)
    assert exc_missing_keys.value.code == "MISSING_TRUSTED_WORKER_KEY_REGISTRY"

    # 2. Worker generates a key NOT in supervisor's trusted registry
    uncertified_priv = ed25519.Ed25519PrivateKey.generate()
    uncertified_priv_hex = uncertified_priv.private_bytes_raw().hex()
    uncertified_pub_hex = uncertified_priv.public_key().public_bytes_raw().hex()

    code = f"""
import os, json
from cryptography.hazmat.primitives.asymmetric import ed25519
from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt

priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("{uncertified_priv_hex}"))
cid = os.environ["VIXANA_CANDIDATE_ID"]
run_id = os.environ["VIXANA_RUN_ID"]
receipt = create_authenticated_receipt(cid, run_id, priv, metric_value=0.85)
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
    script_self_signed = create_worker_script(td, "w_self_signed.py", code)

    # Supervisor has only trusted key "b"*64, so uncertified worker key is rejected
    sup_strict = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_strict"),
        network_isolated=True,
        trusted_worker_pubkeys={"b" * 64}
    )
    res_uncert = sup_strict.execute_worker("c_uncert", script_self_signed, run_id="run_uncert_test")
    assert res_uncert.process_success is True
    assert res_uncert.status == "UNAUTHENTICATED_RECEIPT"
    assert res_uncert.evidence_status == "UNAUTHENTICATED"
    assert res_uncert.is_evidence_authenticated is False
    assert res_uncert.locked_receipt_path is None
    assert "UNAUTHENTICATED_CANDIDATE_REJECTED" in res_uncert.stderr

    # 3. Caller-provided synthetic keys: registering worker key yields WORKER_SIGNATURE_VALID_SYNTHETIC
    sup_strict.register_trusted_worker_keys({uncertified_pub_hex})
    res_cert = sup_strict.execute_worker("c_cert_ok", script_self_signed, run_id="run_uncert_test")
    assert res_cert.process_success is True
    assert res_cert.status == "SUCCESS"
    assert res_cert.evidence_status == "WORKER_SIGNATURE_VALID_SYNTHETIC"
    assert res_cert.is_evidence_authenticated is False
    assert res_cert.is_worker_signature_valid is True
    assert res_cert.locked_receipt_path is not None

    # 4. Host-authorized contract positive control: yields SCIENCE_AUTHENTICATED
    auth_priv = ed25519.Ed25519PrivateKey.generate()
    auth_pub_hex = auth_priv.public_key().public_bytes_raw().hex()
    contract_run_id = "run_auth_host_ok"
    daemon_dir_14 = os.path.join(td, "daemon_test_14")
    token_14 = "token_test_14"
    daemon14 = VixanaHostDaemon(runtime_dir=daemon_dir_14, science_capability_token=token_14, private_key=auth_priv)
    daemon14.start()
    try:
        client14 = VixanaHostClient(socket_path=daemon14.socket_path, pinned_authority_pubkey_hex=auth_pub_hex, science_capability_token=token_14)
        grid14 = [{"candidate_id": "c_cert_ok", "configuration_sha256": "0" * 64}] + [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(1, 32)]
        auth_contract = client14.seal_run_contract({
            "run_id": contract_run_id,
            "dataset_id": "synth_study_pilot",
            "group_id": "grp_stage1_pilot",
            "learner_id": "RidgeClassifier",
            "preprocessing_recipe_id": "recipe_standard_scaler",
            "metric_name": "accuracy",
            "metric_direction": "MAXIMIZE",
            "candidate_grid": grid14,
            "trusted_worker_pubkeys": [uncertified_pub_hex]
        })
        sup_host = VixanaSandboxSupervisor(
            base_runtime_dir=os.path.join(td, "sub_host_auth"),
            network_isolated=True,
            pinned_authority_pubkey_hex=auth_pub_hex
        )
        sup_host.bind_authoritative_run_contract(auth_contract, auth_pub_hex, host_client=client14)
        res_host = sup_host.execute_worker("c_cert_ok", script_self_signed, run_id=contract_run_id)
        assert res_host.process_success is True
        assert res_host.status == "SUCCESS"
        assert res_host.evidence_status == "SCIENCE_AUTHENTICATED"
        assert res_host.is_evidence_authenticated is True
        assert res_host.is_worker_signature_valid is True
        assert res_host.locked_receipt_path is not None

        # 5. Prohibit runtime key substitution on contract-bound supervisor
        with pytest.raises(SandboxError) as exc_sub:
            sup_host.register_trusted_worker_keys({"f" * 64})
        assert exc_sub.value.code == "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED"

        # 6. Prohibit untrusted key injection through execute_worker arguments
        with pytest.raises(SandboxError) as exc_inj:
            sup_host.execute_worker("c_cert_ok", script_self_signed, run_id=contract_run_id, trusted_worker_pubkeys={"f" * 64})
        assert exc_inj.value.code == "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED"

        # 7. Uncommitted candidate rejection
        with pytest.raises(SandboxError) as exc_uncomm:
            sup_host.execute_worker("c_uncommitted_99", script_self_signed, run_id=contract_run_id)
        assert exc_uncomm.value.code == "UNCOMMITTED_CANDIDATE_REJECTED"

        # 8. Config hash mismatch rejection
        with pytest.raises(SandboxError) as exc_cfg:
            sup_host.execute_worker("c_cert_ok", script_self_signed, run_id=contract_run_id, expected_cfg_hash="1" * 64)
        assert exc_cfg.value.code == "CONFIG_HASH_MISMATCH"

        # 9. Group mismatch rejection
        with pytest.raises(SandboxError) as exc_grp:
            sup_host.execute_worker("c_cert_ok", script_self_signed, run_id=contract_run_id, expected_group_id="grp_other")
        assert exc_grp.value.code == "CONTRACT_GROUP_MISMATCH"

        # 10. Replay run_id mismatch rejection
        with pytest.raises(SandboxError) as exc_replay:
            sup_host.execute_worker("c_cert_ok", script_self_signed, run_id="run_replayed_id")
        assert exc_replay.value.code == "RUN_ID_MISMATCH_REPLAY"
    finally:
        daemon14.stop()


# 15. Failed-Worker Authentication Ordering and Custody Preservation
def test_15_failed_worker_authentication_ordering_and_custody_preservation(sandbox_env):
    """Test 15 (Counterexample 3): Forged failures return UNAUTHENTICATED; certified failures return AUTHENTICATED_FAILURE."""
    td = sandbox_env["dir"]

    trusted_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_priv_hex = trusted_priv.private_bytes_raw().hex()
    trusted_pub_hex = trusted_priv.public_key().public_bytes_raw().hex()

    sup = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_order"),
        network_isolated=True,
        trusted_worker_pubkeys={trusted_pub_hex}
    )

    # Case A: Failed receipt with invalid / forged signature -> UNAUTHENTICATED_RECEIPT (NOT AUTHENTICATED_FAILURE)
    code_forged_failure = f"""
import os, json
from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt
from cryptography.hazmat.primitives.asymmetric import ed25519

priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("{trusted_priv_hex}"))
cid = os.environ["VIXANA_CANDIDATE_ID"]
run_id = os.environ["VIXANA_RUN_ID"]
receipt = create_authenticated_receipt(cid, run_id, priv, status="FAILED")
receipt["worker_signature_hex"] = "00" * 64  # Tampered / forged signature
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
    script_forged_fail = create_worker_script(td, "w_forged_fail.py", code_forged_failure)
    res_forged = sup.execute_worker("c_forged_fail", script_forged_fail, run_id="run_order_test")
    assert res_forged.process_success is True
    assert res_forged.status == "UNAUTHENTICATED_RECEIPT"
    assert res_forged.evidence_status == "UNAUTHENTICATED"
    assert res_forged.evidence_status != "AUTHENTICATED_FAILURE"
    assert res_forged.locked_receipt_path is None

    # Case B: Failed receipt with uncertified worker key -> UNAUTHENTICATED_RECEIPT (NOT AUTHENTICATED_FAILURE)
    uncert_priv = ed25519.Ed25519PrivateKey.generate()
    uncert_priv_hex = uncert_priv.private_bytes_raw().hex()
    code_uncert_failure = f"""
import os, json
from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt
from cryptography.hazmat.primitives.asymmetric import ed25519

priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("{uncert_priv_hex}"))
cid = os.environ["VIXANA_CANDIDATE_ID"]
run_id = os.environ["VIXANA_RUN_ID"]
receipt = create_authenticated_receipt(cid, run_id, priv, status="FAILED")
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
    script_uncert_fail = create_worker_script(td, "w_uncert_fail.py", code_uncert_failure)
    res_uncert_fail = sup.execute_worker("c_uncert_fail", script_uncert_fail, run_id="run_order_test")
    assert res_uncert_fail.process_success is True
    assert res_uncert_fail.status == "UNAUTHENTICATED_RECEIPT"
    assert res_uncert_fail.evidence_status == "UNAUTHENTICATED"
    assert res_uncert_fail.evidence_status != "AUTHENTICATED_FAILURE"
    assert res_uncert_fail.locked_receipt_path is None

    # Case C: Failed receipt with non-null metric_value -> UNAUTHENTICATED_RECEIPT (NON_NULL_FAILURE_METRIC)
    code_metric_failure = f"""
import os, json, rfc8785
from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt
from cryptography.hazmat.primitives.asymmetric import ed25519

priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("{trusted_priv_hex}"))
cid = os.environ["VIXANA_CANDIDATE_ID"]
run_id = os.environ["VIXANA_RUN_ID"]
body = {{
    "version": "vixana-worker-receipt/v2",
    "run_id": run_id,
    "candidate_id": cid,
    "configuration_sha256": "0" * 64,
    "dataset_id": "ds0",
    "group_id": "grp0",
    "learner_id": "lrn0",
    "preprocessing_recipe_id": "rcp0",
    "status": "FAILED",
    "metric_name": "accuracy",
    "metric_value": 0.99
}}
sig = priv.sign(rfc8785.dumps(body))
receipt = dict(body)
receipt["worker_pubkey_hex"] = priv.public_key().public_bytes_raw().hex()
receipt["worker_signature_hex"] = sig.hex()
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
    script_metric_fail = create_worker_script(td, "w_metric_fail.py", code_metric_failure)
    res_metric_fail = sup.execute_worker("c_metric_fail", script_metric_fail, run_id="run_order_test")
    assert res_metric_fail.status == "UNAUTHENTICATED_RECEIPT"
    assert res_metric_fail.evidence_status == "UNAUTHENTICATED"

    # Case D: Certified worker failure without host contract -> WORKER_FAILURE_VALID_SYNTHETIC
    code_valid_failure = f"""
import os, json
from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt
from cryptography.hazmat.primitives.asymmetric import ed25519

priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("{trusted_priv_hex}"))
cid = os.environ["VIXANA_CANDIDATE_ID"]
run_id = os.environ["VIXANA_RUN_ID"]
receipt = create_authenticated_receipt(cid, run_id, priv, status="FAILED")
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
    script_valid_fail = create_worker_script(td, "w_valid_fail.py", code_valid_failure)
    res_valid_fail = sup.execute_worker("c_valid_fail", script_valid_fail, run_id="run_order_test")
    assert res_valid_fail.process_success is True
    assert res_valid_fail.status == "FAILED"
    assert res_valid_fail.evidence_status == "WORKER_FAILURE_VALID_SYNTHETIC"
    assert res_valid_fail.is_evidence_authenticated is False
    assert res_valid_fail.is_worker_signature_valid is True
    assert res_valid_fail.locked_receipt_path is not None
    assert os.path.exists(res_valid_fail.locked_receipt_path)

    # Case D2: Host-sealed authoritative contract failure -> AUTHENTICATED_FAILURE
    auth_priv = ed25519.Ed25519PrivateKey.generate()
    auth_pub_hex = auth_priv.public_key().public_bytes_raw().hex()
    fail_run_id = "run_fail_auth"
    daemon_dir_15 = os.path.join(td, "daemon_test_15")
    token_15 = "token_test_15"
    daemon15 = VixanaHostDaemon(runtime_dir=daemon_dir_15, science_capability_token=token_15, private_key=auth_priv)
    daemon15.start()
    try:
        client15 = VixanaHostClient(socket_path=daemon15.socket_path, pinned_authority_pubkey_hex=auth_pub_hex, science_capability_token=token_15)
        grid15 = [{"candidate_id": "c_valid_fail", "configuration_sha256": "0" * 64}] + [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "0"*62} for i in range(1, 32)]
        contract_fail = client15.seal_run_contract({
            "run_id": fail_run_id,
            "dataset_id": "synth_study_pilot",
            "group_id": "grp_stage1_pilot",
            "learner_id": "RidgeClassifier",
            "preprocessing_recipe_id": "recipe_standard_scaler",
            "metric_name": "accuracy",
            "metric_direction": "MAXIMIZE",
            "candidate_grid": grid15,
            "trusted_worker_pubkeys": [trusted_pub_hex]
        })
        sup_auth_fail = VixanaSandboxSupervisor(
            base_runtime_dir=os.path.join(td, "sub_auth_fail"),
            network_isolated=True,
            pinned_authority_pubkey_hex=auth_pub_hex
        )
        sup_auth_fail.bind_authoritative_run_contract(contract_fail, auth_pub_hex, host_client=client15)
        res_auth_fail = sup_auth_fail.execute_worker("c_valid_fail", script_valid_fail, run_id=fail_run_id)
        assert res_auth_fail.process_success is True
        assert res_auth_fail.status == "FAILED"
        assert res_auth_fail.evidence_status == "AUTHENTICATED_FAILURE"
        assert res_auth_fail.is_evidence_authenticated is False
        assert res_auth_fail.is_worker_signature_valid is True
        assert res_auth_fail.locked_receipt_path is not None
        assert os.path.exists(res_auth_fail.locked_receipt_path)
    finally:
        daemon15.stop()

    # Case E: Process crash preserves supervisor custody (NO_EVIDENCE, process_success=False)
    code_crash = "import sys; sys.exit(77)\n"
    script_crash = create_worker_script(td, "w_crash.py", code_crash)
    res_crash = sup.execute_worker("c_crash", script_crash, run_id="run_order_test")
    assert res_crash.process_success is False
    assert res_crash.status == "FAILED"
    assert res_crash.evidence_status == "NO_EVIDENCE"
    assert res_crash.receipt is None
    assert res_crash.locked_receipt_path is None


# 16. Evidential Network Isolation Mandatory
def test_16_evidential_network_isolation_mandatory(sandbox_env):
    """Test 16 (Counterexample 4): Evidence-bearing execution strictly requires network_isolated=True."""
    td = sandbox_env["dir"]
    script_dummy = create_worker_script(td, "w_net_dummy.py", "pass\n")

    # 1. Non-isolated supervisor with require_receipt=True raises EVIDENTIAL_NETWORK_ISOLATION_MANDATORY
    sup_non_isolated = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_net_open"),
        network_isolated=False,
        trusted_worker_pubkeys={"c" * 64}
    )
    with pytest.raises(SandboxError) as exc_net:
        sup_non_isolated.execute_worker("c_net_fail", script_dummy, run_id="run_net_test", require_receipt=True)
    assert exc_net.value.code == "EVIDENTIAL_NETWORK_ISOLATION_MANDATORY"

    # 2. Diagnostic non-isolated execution with require_receipt=False succeeds as NON_EVIDENTIAL
    res_diag = sup_non_isolated.execute_worker("c_net_diag", script_dummy, require_receipt=False)
    assert res_diag.process_success is True
    assert res_diag.status == "DIAGNOSTIC_NON_EVIDENTIAL"
    assert res_diag.evidence_status == "NON_EVIDENTIAL"
    assert res_diag.is_evidence_authenticated is False
    assert res_diag.receipt is None
    assert res_diag.locked_receipt_path is None


# 17. Machine-Wide Global Concurrency Enforcement Across Genuinely Separate Processes
def test_17_cross_process_global_concurrency_enforcement(sandbox_env):
    """
    Test 17: Verifies strict machine-wide 1-worker aggregate concurrency limit
    across genuinely separate operating system processes using subprocess.Popen.
    Cooperative, single-UID session limit backed by kernel fcntl.flock on /run/user/<uid>.
    """
    td = sandbox_env["dir"]
    sub_script_path = os.path.join(td, "concurrency_process.py")

    code_child = """
import sys, time
from backend.automl.v6.stage1_operational.sandbox import GlobalWorkerConcurrencyManager

mgr = GlobalWorkerConcurrencyManager(max_slots=1)
token = mgr.acquire_slot(timeout_seconds=2.0)
if token is None:
    print("FAILED_NO_SLOT", flush=True)
    sys.exit(1)

slot_idx, fd = token
print(f"ACQUIRED_{slot_idx}", flush=True)

try:
    time.sleep(1.2)
finally:
    mgr.release_slot(token)
    print("RELEASED", flush=True)
"""
    with open(sub_script_path, "w", encoding="utf-8") as f:
        f.write(code_child)

    child_env = dict(os.environ)
    child_env["PYTHONPATH"] = os.getcwd()

    processes = []
    try:
        for _ in range(1):
            p = subprocess.Popen(
                [sys.executable, sub_script_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=os.getcwd(),
                env=child_env
            )
            processes.append(p)

        # Wait for the child process to report ACQUIRED
        slots_acquired = []
        for p in processes:
            line = p.stdout.readline().strip()
            assert line.startswith("ACQUIRED_"), f"Child process failed to acquire slot: {line}"
            slots_acquired.append(line)

        assert len(slots_acquired) == 1, f"Expected 1 active slot, got {len(slots_acquired)}"

        # Second separate process attempting to acquire slot with slot timeout_seconds=0.0 fails closed.
        # CLARIFICATION ON SUBPROCESS TIMEOUT VS SLOT LOCK TIMEOUT:
        # The test runner invokes subprocess.run(..., timeout=5.0) which grants up to 5.0s of clock time
        # for the separate OS process to execute. Inside the child process, GlobalWorkerConcurrencyManager.acquire_slot
        # is called with timeout_seconds=0.0 (a non-blocking check on kernel locks).
        # Because slot 0 is held by the background worker process, the non-blocking check
        # immediately returns None, printing CONCURRENCY_LIMIT_EXCEEDED and exiting with code 42.
        # The test runner's subprocess.run finishes in milliseconds, cleanly observing returncode 42.
        code_fifth = """
import sys
from backend.automl.v6.stage1_operational.sandbox import GlobalWorkerConcurrencyManager

mgr = GlobalWorkerConcurrencyManager(max_slots=1)
token = mgr.acquire_slot(timeout_seconds=0.0)
if token is None:
    print("CONCURRENCY_LIMIT_EXCEEDED", flush=True)
    sys.exit(42)
else:
    mgr.release_slot(token)
    print("UNEXPECTED_ACQUISITION", flush=True)
    sys.exit(0)
"""
        p5 = subprocess.run(
            [sys.executable, "-c", code_fifth],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5.0,
            cwd=os.getcwd(),
            env=child_env
        )
        assert p5.returncode == 42
        assert "CONCURRENCY_LIMIT_EXCEEDED" in p5.stdout

        # Also verify from supervisor execute_worker: 5th worker returns CONCURRENCY_LIMIT_EXCEEDED
        dummy_script = create_worker_script(td, "w_dummy_concurrent.py", "pass\n")
        sup5 = VixanaSandboxSupervisor(
            base_runtime_dir=os.path.join(td, "sub_concurrency_fifth"),
            max_concurrent_workers=1,
            concurrency_timeout_seconds=0.0
        )
        res_fifth = sup5.execute_worker("c_fifth", dummy_script, require_receipt=False)
        assert res_fifth.status == "CONCURRENCY_LIMIT_EXCEEDED"
        assert "CONCURRENCY_LIMIT_EXCEEDED" in res_fifth.stderr

    finally:
        for p in processes:
            p.wait(timeout=5.0)

    # Concurrency capacity restored: subsequent acquisition succeeds cleanly
    p_after = subprocess.run(
        [sys.executable, "-c", """
import sys
from backend.automl.v6.stage1_operational.sandbox import GlobalWorkerConcurrencyManager
mgr = GlobalWorkerConcurrencyManager(max_slots=1)
token = mgr.acquire_slot(timeout_seconds=0.0)
assert token is not None
mgr.release_slot(token)
print("SUCCESS")
"""],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=5.0,
        cwd=os.getcwd(),
        env=child_env
    )
    assert p_after.returncode == 0
    assert "SUCCESS" in p_after.stdout


# 18. Host authority pinning, substitution prevention, and durable precommitment invariants
def test_18_host_authority_pinning_and_precommitment_invariants(sandbox_env):
    """Test 18: Demonstrates that the trusted host public key cannot be substituted by the evidence submitter,
    that self-certification without pinning fails closed, and that host precommitment is strictly enforced."""
    td = sandbox_env["dir"]
    from backend.automl.v6.stage1_operational.hostd import VixanaHostDaemon, VixanaHostClient, HostDaemonError

    legit_priv = ed25519.Ed25519PrivateKey.generate()
    legit_pub_hex = legit_priv.public_key().public_bytes_raw().hex()

    attacker_priv = ed25519.Ed25519PrivateKey.generate()
    attacker_pub_hex = attacker_priv.public_key().public_bytes_raw().hex()

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()

    attacker_contract = create_host_sealed_run_contract(
        run_id="run_attacker_01",
        authority_priv=attacker_priv,
        candidate_grid=[{"candidate_id": "c_00", "configuration_sha256": "0" * 64}],
        trusted_worker_pubkeys=[worker_pub_hex]
    )

    # Invariant 1: Caller cannot self-certify authority key (missing pinning fails closed)
    sup_unpinned = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_unpinned"),
        network_isolated=True
    )
    with pytest.raises(SandboxError) as exc_missing_pin:
        sup_unpinned.bind_authoritative_run_contract(attacker_contract, pinned_authority_pubkey_hex=None)
    assert exc_missing_pin.value.code == "MISSING_PINNED_AUTHORITY_KEY"

    # Invariant 2: Host authority key cannot be substituted by evidence submitter
    sup_pinned = VixanaSandboxSupervisor(
        base_runtime_dir=os.path.join(td, "sub_pinned_legit"),
        network_isolated=True,
        pinned_authority_pubkey_hex=legit_pub_hex
    )
    # Attacker presents contract signed by attacker key
    with pytest.raises(SandboxError) as exc_mismatch:
        sup_pinned.bind_authoritative_run_contract(attacker_contract)
    assert exc_mismatch.value.code == "AUTHORITY_PINNING_MISMATCH"

    # Invariant 3: Pinned authority key cannot be overridden or substituted at runtime
    with pytest.raises(SandboxError) as exc_sub:
        sup_pinned.bind_authoritative_run_contract(attacker_contract, pinned_authority_pubkey_hex=attacker_pub_hex)
    assert exc_sub.value.code == "RUNTIME_KEY_REGISTRY_SUBSTITUTION_PROHIBITED"

    # Invariant 4: Precommitment in durable host daemon WAL is strictly enforced when host_client is attached
    daemon_dir = os.path.join(td, "daemon_test_18")
    token = "test_token_18"
    daemon = VixanaHostDaemon(runtime_dir=daemon_dir, science_capability_token=token, private_key=legit_priv)
    daemon.start()
    try:
        client = VixanaHostClient(
            socket_path=daemon.socket_path,
            pinned_authority_pubkey_hex=legit_pub_hex,
            science_capability_token=token
        )

        # A legitimate contract signed by legit_priv, but NEVER committed to the host daemon
        uncommitted_contract = create_host_sealed_run_contract(
            run_id="run_never_committed",
            authority_priv=legit_priv,
            candidate_grid=[{"candidate_id": "c_00", "configuration_sha256": "0" * 64}],
            trusted_worker_pubkeys=[worker_pub_hex]
        )
        sup_precommit_check = VixanaSandboxSupervisor(
            base_runtime_dir=os.path.join(td, "sub_precommit_check"),
            network_isolated=True,
            pinned_authority_pubkey_hex=legit_pub_hex
        )
        with pytest.raises(SandboxError) as exc_uncommitted:
            sup_precommit_check.bind_authoritative_run_contract(
                uncommitted_contract,
                host_client=client
            )
        assert exc_uncommitted.value.code == "UNCOMMITTED_RUN_ADMISSION_REJECTED"

        # Now properly seal and commit via host daemon into durable WAL
        grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": f"{i:02d}" + "a" * 62} for i in range(32)]
        committed_contract = client.seal_run_contract({
            "run_id": "run_committed_ok",
            "dataset_id": "synth_study_pilot",
            "group_id": "grp_stage1_pilot",
            "learner_id": "RidgeClassifier",
            "preprocessing_recipe_id": "recipe_standard_scaler",
            "metric_name": "accuracy",
            "metric_direction": "MAXIMIZE",
            "candidate_grid": grid,
            "trusted_worker_pubkeys": [worker_pub_hex]
        })

        # Binding the genuinely precommitted contract with host_client verification succeeds
        sup_precommit_check.bind_authoritative_run_contract(
            committed_contract,
            host_client=client
        )
        assert sup_precommit_check._bound_contract["run_id"] == "run_committed_ok"
    finally:
        daemon.stop()

