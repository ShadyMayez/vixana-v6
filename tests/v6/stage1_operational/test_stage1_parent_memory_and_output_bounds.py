"""
Vixana V6 — Stage 1 Parent-Process Memory and Output Bounds Test Suite
STEP_ID: VIXANA_V6_STAGE1_PARENT_MEMORY_AND_OUTPUT_BOUNDS_CLOSURE1

Non-destructive tests verifying:
1. A worker returning small stdout/stderr succeeds normally.
2. Excessive stdout is rejected without unbounded buffering.
3. Excessive stderr is rejected.
4. A worker exceeding its output cap cannot produce an accepted receipt.
5. An oversized receipt is rejected before parsing.
6. An oversized model artifact is rejected before parsing.
7. A missing receipt cannot produce evidential SUCCESS.
8. Invalid JSON cannot produce evidential SUCCESS.
9. Concurrency exceeding the approved budget is blocked or bounded.
10. Timeout and abnormal termination still clean up correctly.
11. All 12 accepted memory-containment regression tests remain passing.
12. OOM and fork-bomb tests remain deselected by default.
"""

import os
import sys
import time
import json
import pytest
import tempfile
import shutil
import threading
from typing import Dict, Any

from backend.automl.v6.stage1_operational.sandbox import (
    VixanaSandboxSupervisor,
    SandboxExecutionResult,
    SandboxError
)


@pytest.fixture
def sandbox_env():
    td = tempfile.mkdtemp(prefix="vixana_test_parent_bounds_")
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
# 12 MANDATORY NON-DESTRUCTIVE PARENT MEMORY & OUTPUT BOUND TESTS
# ============================================================================

def test_output_bound_01_small_stdout_stderr_succeeds(sandbox_env):
    """Test 1: A worker returning small stdout/stderr succeeds normally with evidential receipt."""
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt

    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    priv_hex = worker_priv.private_bytes_raw().hex()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    sup.register_trusted_worker_keys({worker_pub_hex})

    code = f"""
import os, sys, json
from cryptography.hazmat.primitives.asymmetric import ed25519
from backend.automl.v6.stage1_operational.sandbox import create_authenticated_receipt

sys.stdout.write("SMALL_STDOUT_LINE_1\\n")
sys.stderr.write("SMALL_STDERR_LINE_1\\n")
priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex("{priv_hex}"))
cid = os.environ["VIXANA_CANDIDATE_ID"]
run_id = os.environ["VIXANA_RUN_ID"]
receipt = create_authenticated_receipt(cid, run_id, priv, metric_value=0.88)
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
    script = create_worker_script(td, "w_small.py", code)
    res = sup.execute_worker("c_small", script, max_stdout_bytes=1024, max_stderr_bytes=1024, run_id="run_small")

    assert res.status == "SUCCESS"
    assert res.exit_code == 0
    assert res.evidence_status in ("SCIENCE_AUTHENTICATED", "WORKER_SIGNATURE_VALID_SYNTHETIC")
    assert res.is_worker_signature_valid is True
    assert "SMALL_STDOUT_LINE_1" in res.stdout
    assert "SMALL_STDERR_LINE_1" in res.stderr
    assert res.receipt is not None
    assert res.receipt["metric_value"] == 0.88
    assert res.locked_receipt_path is not None
    assert os.path.exists(res.locked_receipt_path)


def test_output_bound_02_excessive_stdout_rejected_without_unbounded_buffering(sandbox_env):
    """Test 2: Excessive stdout is rejected and bounded without accumulating unbounded parent memory."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]

    # Emits 20 KiB on stdout when budget is strictly 1024 bytes
    code = """
import sys, time
sys.stdout.write("A" * 20000)
sys.stdout.flush()
time.sleep(1)
"""
    script = create_worker_script(td, "w_excess_out.py", code)
    res = sup.execute_worker("c_excess_out", script, max_stdout_bytes=1024, require_receipt=False)

    assert res.status == "WORKER_OUTPUT_LIMIT_EXCEEDED"
    assert len(res.stdout.encode("utf-8")) <= 1024, f"Retained stdout ({len(res.stdout)}) exceeded 1024 budget"
    assert "WORKER_OUTPUT_LIMIT_EXCEEDED" in res.stderr
    assert res.receipt is None
    assert res.locked_receipt_path is None


def test_output_bound_03_excessive_stderr_rejected(sandbox_env):
    """Test 3: Excessive stderr is rejected and bounded."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]

    # Emits 20 KiB on stderr when budget is strictly 1024 bytes
    code = """
import sys, time
sys.stderr.write("E" * 20000)
sys.stderr.flush()
time.sleep(1)
"""
    script = create_worker_script(td, "w_excess_err.py", code)
    res = sup.execute_worker("c_excess_err", script, max_stderr_bytes=1024, require_receipt=False)

    assert res.status == "WORKER_OUTPUT_LIMIT_EXCEEDED"
    assert "WORKER_OUTPUT_LIMIT_EXCEEDED" in res.stderr
    assert res.receipt is None
    assert res.locked_receipt_path is None


def test_output_bound_04_exceeded_output_cap_cannot_produce_accepted_receipt(sandbox_env):
    """Test 4: A worker exceeding its output cap cannot produce an accepted receipt even if written first."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]

    # Writes a valid receipt on disk first, then bursts stdout past limit
    code = """
import os, sys, json, time
receipt = {"status": "SUCCESS", "metric_value": 0.99}
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
sys.stdout.write("B" * 25000)
sys.stdout.flush()
time.sleep(1)
"""
    script = create_worker_script(td, "w_burst_receipt.py", code)
    res = sup.execute_worker("c_burst_receipt", script, max_stdout_bytes=1024, run_id="run_burst")

    assert res.status == "WORKER_OUTPUT_LIMIT_EXCEEDED"
    assert res.receipt is None, "Receipt must NOT be admitted when output cap is exceeded"
    assert res.locked_receipt_path is None


def test_output_bound_05_oversized_receipt_rejected_before_parsing(sandbox_env):
    """Test 5: An oversized receipt file is rejected before loading into parent memory."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]

    # Writes 5000 bytes receipt when limit is 512 bytes
    code = """
import os, json
receipt = {"status": "SUCCESS", "padding": "X" * 5000}
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
"""
    script = create_worker_script(td, "w_big_receipt.py", code)
    res = sup.execute_worker("c_big_receipt", script, max_receipt_bytes=512, run_id="run_big_rec")

    assert res.status == "FAILED"
    assert "ARTIFACT_SIZE_LIMIT_EXCEEDED" in res.stderr
    assert res.receipt is None
    assert res.locked_receipt_path is None


def test_output_bound_06_oversized_model_artifact_rejected_before_parsing(sandbox_env):
    """Test 6: An oversized model artifact is rejected before loading into memory and fails the run."""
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
run_id = os.environ["VIXANA_RUN_ID"]
receipt = create_authenticated_receipt(cid, run_id, priv, metric_value=0.90)
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    json.dump(receipt, f)
model = {{"weights": [0.1] * 2000}}
with open(os.environ["VIXANA_OUTPUT_MODEL"], "w") as f:
    json.dump(model, f)
"""
    script = create_worker_script(td, "w_big_model.py", code)
    res = sup.execute_worker("c_big_model", script, max_model_bytes=512, run_id="run_big_mod")

    assert res.status == "FAILED"
    assert "ARTIFACT_SIZE_LIMIT_EXCEEDED" in res.stderr
    assert res.model_artifact is None


def test_output_bound_07_missing_receipt_cannot_produce_evidential_success(sandbox_env):
    """Test 7: A worker exiting with code 0 but missing receipt cannot produce evidential SUCCESS."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]

    # Exits with 0 without writing any receipt
    code = """
import sys
print("COMPLETED_WITHOUT_RECEIPT")
sys.exit(0)
"""
    script = create_worker_script(td, "w_no_receipt.py", code)
    res = sup.execute_worker("c_no_receipt", script, run_id="run_no_rec")

    assert res.status == "FAILED"
    assert "MISSING_REQUIRED_RECEIPT" in res.stderr
    assert res.receipt is None
    assert res.locked_receipt_path is None


def test_output_bound_08_invalid_json_cannot_produce_evidential_success(sandbox_env):
    """Test 8: Invalid or malformed JSON receipt cannot produce evidential SUCCESS."""
    td = sandbox_env["dir"]
    sup = sandbox_env["sup"]

    code = """
import os
with open(os.environ["VIXANA_OUTPUT_RECEIPT"], "w") as f:
    f.write("{invalid_json: unterminated_string")
"""
    script = create_worker_script(td, "w_bad_json.py", code)
    res = sup.execute_worker("c_bad_json", script, run_id="run_bad_json")

    assert res.status == "FAILED"
    assert "MALFORMED_RECEIPT" in res.stderr
    assert res.receipt is None
    assert res.locked_receipt_path is None


def test_output_bound_09_concurrency_exceeding_budget_blocked(sandbox_env):
    """Test 9: Concurrency exceeding the approved budget is blocked or bounded."""
    td = sandbox_env["dir"]
    sup = VixanaSandboxSupervisor(
        base_runtime_dir=td,
        max_concurrent_workers=1,
        concurrency_timeout_seconds=0.0
    )

    code_sleep = """
import time
time.sleep(0.8)
"""
    script_sleep = create_worker_script(td, "w_sleep.py", code_sleep)

    started = threading.Event()
    results = []

    def run_worker_1():
        started.set()
        res = sup.execute_worker("c_worker_1", script_sleep, require_receipt=False)
        results.append(res)

    t1 = threading.Thread(target=run_worker_1)
    t1.start()
    started.wait(timeout=1.0)
    time.sleep(0.1)  # Ensure worker 1 has acquired the concurrency slot

    # Worker 2 attempts execution while slot is saturated
    res2 = sup.execute_worker("c_worker_2", script_sleep, require_receipt=False)
    assert res2.status == "CONCURRENCY_LIMIT_EXCEEDED"
    assert "CONCURRENCY_LIMIT_EXCEEDED" in res2.stderr

    t1.join(timeout=3.0)
    assert sup.active_workers_count == 0

    # After worker 1 finishes, capacity is available again
    code_quick = """
print("QUICK_PASS")
"""
    script_quick = create_worker_script(td, "w_quick.py", code_quick)
    res3 = sup.execute_worker("c_worker_3", script_quick, require_receipt=False)
    assert res3.process_success is True
    assert sup.active_workers_count == 0


def test_output_bound_10_timeout_and_abnormal_termination_clean_up_concurrency(sandbox_env):
    """Test 10: Timeout and abnormal termination correctly clean up and release concurrency capacity."""
    td = sandbox_env["dir"]
    sup = VixanaSandboxSupervisor(
        base_runtime_dir=td,
        max_concurrent_workers=1
    )

    code_timeout = """
import time
time.sleep(15.0)
"""
    script_timeout = create_worker_script(td, "w_timeout_c.py", code_timeout)
    res = sup.execute_worker("c_timeout_c", script_timeout, timeout_seconds=0.8, require_receipt=False)

    assert res.status == "TIMEOUT"
    assert sup.active_workers_count == 0

    # Ensure slot was released and subsequent worker can execute immediately
    code_quick = """
print("QUICK_AFTER_PASS")
"""
    script_quick = create_worker_script(td, "w_quick_after.py", code_quick)
    res2 = sup.execute_worker("c_quick_after", script_quick, require_receipt=False)
    assert res2.process_success is True
    assert sup.active_workers_count == 0


def test_output_bound_11_all_12_memory_containment_regressions_preserved():
    """Test 11: All 12 accepted memory-containment regression tests remain present and preserved."""
    import tests.v6.stage1_operational.test_stage1_memory_containment_fail_closed as mc
    adv_funcs = [attr for attr in dir(mc) if attr.startswith("test_adv_")]
    assert len(adv_funcs) == 12, f"Expected 12 regression tests, found {len(adv_funcs)}: {adv_funcs}"


def test_output_bound_12_oom_and_fork_bomb_tests_remain_deselected_by_default():
    """Test 12: OOM and fork-bomb tests remain marked resource_destructive and deselected by default."""
    import tests.v6.stage1_operational.test_stage1_worker_sandbox as ws
    fn5 = getattr(ws, "test_sandbox_05_cgroup_memory_limit_containment")
    fn6 = getattr(ws, "test_sandbox_06_process_count_enforcement")
    
    assert hasattr(fn5, "pytestmark"), "test_sandbox_05 missing pytestmark"
    assert any(m.name == "resource_destructive" for m in fn5.pytestmark)
    
    assert hasattr(fn6, "pytestmark"), "test_sandbox_06 missing pytestmark"
    assert any(m.name == "resource_destructive" for m in fn6.pytestmark)
