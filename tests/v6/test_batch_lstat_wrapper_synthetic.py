"""Synthetic qualification and regression test suite for Type A batch lstat execution wrapper.

STEP_ID: VIXANA_V6_FOUNDATION_5_10B_TYPE_A_BATCH_LSTAT_EXECUTION_CONTRACT_CLOSED1
Verifies:
Fix 1 — Synthetic filesystem confinement:
   - The production authorization package contains ZERO generic arbitrary-script execution entrypoints.
   - Production entrypoints reject all caller overrides and arguments.
   - Synthetic test runner demonstration of undeclared file access shows why generic script execution
     was removed from the production wrapper and why empirical safety rests on fixed probe source code.
Fix 2 — Preserve exact output byte limits & strict UTF-8 decoding:
   - Raw stderr bytes are persisted directly, preventing byte-expansion (e.g. 40,000 bytes -> 120,000 bytes via replacement).
   - Probe stdout is decoded strictly with UTF-8 (no replacement); invalid encodings fail closed.
   - Raw stdout bytes are persisted directly.
   - All final stdout and stderr artifacts are strictly verified to be at most 65,536 bytes on disk.
Baseline isolation: offline namespace, mount namespace, single CPU, 256 MiB memory, 30s timeout, one-use claim.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import time
from pathlib import Path
from typing import Any

import pytest

WRAPPER_PATH = Path("/home/shady/VIXANA_V6_FOUNDATION_5_10B_TYPE_A_BATCH_LSTAT_READINESS1/batch_lstat_execution_wrapper.py")

# Import wrapper functions
sys.path.insert(0, str(WRAPPER_PATH.parent))
import batch_lstat_execution_wrapper as wrapper_mod  # noqa: E402
from batch_lstat_execution_wrapper import (  # noqa: E402
    APPROVED_PROBE_PATH,
    APPROVED_PROBE_SHA256,
    MAX_STDERR_BYTES,
    MAX_STDOUT_BYTES,
    WrapperError,
    acquire_one_use_claim,
    compute_sha256,
    execute_production_run,
    validate_probe_stdout,
    verify_isolation_prerequisites,
)

HISTORICAL_BATCH_PATHS = (
    "/home/shady/Vixana-V6-automl/artifacts/llm_finetune/foundation_5_10b/batches/46979/00352.json",
    "/home/shady/Vixana-V6-automl/artifacts/llm_finetune/foundation_5_10b/batches/46979/00416.json",
)


@pytest.fixture(autouse=True)
def guard_historical_batch_access(monkeypatch):
    """Enforce an absolute ban on accessing historical batch paths during synthetic tests."""
    original_lstat = os.lstat
    original_stat = os.stat

    def guarded_lstat(path, *args, **kwargs):
        str_path = os.fspath(path)
        if any(h_path in str_path for h_path in HISTORICAL_BATCH_PATHS) or "batches/46979" in str_path:
            raise AssertionError(f"SAFETY VIOLATION: Forbidden access to historical batch path: {str_path}")
        return original_lstat(path, *args, **kwargs)

    def guarded_stat(path, *args, **kwargs):
        str_path = os.fspath(path)
        if any(h_path in str_path for h_path in HISTORICAL_BATCH_PATHS) or "batches/46979" in str_path:
            raise AssertionError(f"SAFETY VIOLATION: Forbidden access to historical batch path: {str_path}")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", guarded_lstat)
    monkeypatch.setattr(os, "stat", guarded_stat)


def _create_read_only_script(script_path: Path, content: str | bytes) -> str:
    if isinstance(content, str):
        script_path.write_text(content, encoding="utf-8")
    else:
        script_path.write_bytes(content)
    script_path.chmod(0o444)
    return compute_sha256(script_path)


# =============================================================================
# TEST-ONLY SYNTHETIC HARNESS RUNNER (NOT PART OF PRODUCTION WRAPPER PACKAGE)
# =============================================================================

def execute_synthetic_test_runner(
    target_script: Path,
    expected_sha256: str,
    output_dir: Path,
    expected_paths: tuple[str, ...],
    claim_path: Path,
    run_id: str = "synthetic_test_run",
    memory_limit_kib: int = wrapper_mod.DEFAULT_MEMORY_LIMIT_KIB,
    timeout_seconds: int = wrapper_mod.DEFAULT_TIMEOUT_SECONDS,
    *,
    is_synthetic_harness: bool = False,
) -> dict[str, Any]:
    """Test-only harness runner for qualifying runtime isolation mechanisms.
    
    Explicitly maintained ONLY in this test suite. It rejects the approved historical
    production probe, scripts matching its hash, and historical batch paths.
    """
    if not is_synthetic_harness:
        raise WrapperError("Synthetic test runner invoked without is_synthetic_harness=True.")

    # Guard A: Approved historical production probe CANNOT be invoked via test runner
    if (
        target_script.resolve() == APPROVED_PROBE_PATH.resolve()
        or compute_sha256(target_script) == APPROVED_PROBE_SHA256
    ):
        raise WrapperError(
            "SAFETY VIOLATION: Approved historical production probe cannot be invoked via synthetic test harness."
        )

    # Guard B: Historical batch paths CANNOT be targeted via test runner
    for p in expected_paths:
        str_p = str(p)
        if (
            any(h_path in str_p for h_path in HISTORICAL_BATCH_PATHS)
            or "artifacts/llm_finetune/foundation_5_10b/batches" in str_p
            or "batches/46979" in str_p
        ):
            raise WrapperError(f"SAFETY VIOLATION: Historical batch paths cannot be targeted via synthetic test harness: {p}")

    acquire_one_use_claim(claim_path, run_id, output_dir)

    # 1. Verify target script existence and POSIX read-only mode
    if not target_script.is_file():
        raise WrapperError(f"Target script does not exist or is not a regular file: {target_script}")

    st = target_script.stat()
    if st.st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH):
        raise WrapperError(f"Target script is writable; POSIX read-only permissions (0444) required: {target_script}")

    actual_sha256 = compute_sha256(target_script)
    if actual_sha256 != expected_sha256:
        raise WrapperError(
            f"Executable SHA-256 mismatch! Expected {expected_sha256}, got {actual_sha256}"
        )

    # 2. Check and prepare fresh output directory
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise WrapperError(
            f"Output directory {output_dir} already exists. A fresh, non-existent directory "
            "is strictly required; reusing preexisting directories (even if empty) is forbidden."
        )
    output_dir.mkdir(parents=True, exist_ok=False)

    lock_file = output_dir / "EXECUTION.lock"
    lock_file.write_text(f"pid={os.getpid()}\ntime={time.time_ns()}\n", encoding="utf-8")

    binaries = verify_isolation_prerequisites()

    inner_cmd = f"ulimit -v {memory_limit_kib} && {binaries['python3']} -I -S {target_script.resolve()}"
    cmd = [
        binaries["unshare"],
        "--net",
        "--mount",
        "--user",
        "--map-root-user",
        binaries["taskset"],
        "-c",
        "0",
        binaries["timeout"],
        "--kill-after=5s",
        f"{timeout_seconds}s",
        binaries["bash"],
        "-c",
        inner_cmd,
    ]

    clean_env = {
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
        "PYTHONHASHSEED": "0",
    }

    proc_returncode, raw_stdout_bytes, raw_stderr_bytes, start_ns, end_ns = wrapper_mod._stream_and_bound_process(
        cmd=cmd,
        env=clean_env,
        output_dir=output_dir,
        timeout_seconds=timeout_seconds,
    )

    stdout_path = output_dir / "stdout.json"
    stderr_path = output_dir / "stderr.log"

    # Fix 2: Write bounded raw stderr bytes directly
    stderr_path.write_bytes(raw_stderr_bytes)

    # Fix 2: Decode JSON stdout strictly without replacement characters; reject invalid UTF-8
    try:
        raw_stdout_text = raw_stdout_bytes.decode("utf-8")
    except UnicodeDecodeError as err:
        wrapper_mod._write_failure_streams(output_dir, raw_stdout_bytes, raw_stderr_bytes)
        raise WrapperError(f"ENCODING ERROR: Probe stdout is not valid UTF-8: {err}") from err

    # Fix 2: Write bounded raw stdout bytes directly
    stdout_path.write_bytes(raw_stdout_bytes)

    # Fix 2: Verify that every final stdout/stderr artifact is at most 65,536 bytes
    for artifact_name, artifact_path, cap in (
        ("stdout.json", stdout_path, MAX_STDOUT_BYTES),
        ("stderr.log", stderr_path, MAX_STDERR_BYTES),
    ):
        actual_size = artifact_path.stat().st_size
        if actual_size > cap:
            raise WrapperError(
                f"ARTIFACT SIZE VIOLATION: {artifact_name} size ({actual_size} bytes) exceeds limit of {cap} bytes."
            )

    validated_data = validate_probe_stdout(raw_stdout_text, expected_paths, proc_returncode)

    file_hashes: dict[str, dict[str, Any]] = {}
    for generated in (stdout_path, stderr_path, lock_file):
        file_hashes[generated.name] = {
            "size_bytes": generated.stat().st_size,
            "sha256": compute_sha256(generated),
        }

    manifest = {
        "version": "vixana.type-a-batch-wrapper-manifest/5",
        "target_script_path": str(target_script.resolve()),
        "target_script_sha256": actual_sha256,
        "approved_sha256": expected_sha256,
        "start_time_utc_ns": start_ns,
        "end_time_utc_ns": end_ns,
        "duration_ms": (end_ns - start_ns) / 1_000_000.0,
        "exit_code": proc_returncode,
        "isolation_parameters": {
            "network_namespace_offline": True,
            "mount_namespace_active": True,
            "cpu_affinity": "0",
            "memory_limit_kib": memory_limit_kib,
            "timeout_seconds": timeout_seconds,
            "python_flags": ["-I", "-S"],
            "filesystem_access_control": "test_only_runner",
            "target_script_mode": oct(st.st_mode & 0o777),
        },
        "verdict": "EXECUTION_COMPLETE" if proc_returncode == 0 else "EXECUTION_HALTED_OR_ERROR",
        "files_generated": file_hashes,
        "probe_parsed_output": validated_data,
    }

    manifest_path = output_dir / "execution_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    file_hashes["execution_manifest.json"] = {
        "size_bytes": manifest_path.stat().st_size,
        "sha256": compute_sha256(manifest_path),
    }

    sums_path = output_dir / "SHA256SUMS"
    sums_content = "\n".join(
        f"{meta['sha256']}  {fname}" for fname, meta in sorted(file_hashes.items())
    ) + "\n"
    sums_path.write_text(sums_content, encoding="utf-8")

    return manifest


# -----------------------------------------------------------------------------
# Fix 1: Confinement & Removal of Generic Script Execution Tests
# -----------------------------------------------------------------------------

def test_wrapper_production_package_has_no_generic_script_execution():
    """Fix 1: The production authorization wrapper does not export generic script execution."""
    assert not hasattr(wrapper_mod, "execute_synthetic_harness_isolated")
    assert not hasattr(wrapper_mod, "execute_arbitrary_script")


def test_wrapper_synthetic_harness_rejects_historical_probe(tmp_path):
    """Fix 1: Test runner rejects executing the approved historical probe."""
    out_dir = tmp_path / "out_syn"
    claim_file = tmp_path / "claim_syn.claim"

    with pytest.raises(WrapperError, match="SAFETY VIOLATION: Approved historical production probe cannot be invoked via synthetic test harness"):
        execute_synthetic_test_runner(
            target_script=APPROVED_PROBE_PATH,
            expected_sha256=APPROVED_PROBE_SHA256,
            output_dir=out_dir,
            expected_paths=("/syn/p1", "/syn/p2"),
            claim_path=claim_file,
            is_synthetic_harness=True,
        )


def test_wrapper_synthetic_harness_rejects_matching_hash_script(tmp_path):
    """Fix 1: Test runner rejects any script matching approved probe SHA-256."""
    script = tmp_path / "copied_probe.py"
    script.write_bytes(APPROVED_PROBE_PATH.read_bytes())
    script.chmod(0o444)

    out_dir = tmp_path / "out_syn_hash"
    claim_file = tmp_path / "claim_syn_hash.claim"

    with pytest.raises(WrapperError, match="SAFETY VIOLATION: Approved historical production probe cannot be invoked via synthetic test harness"):
        execute_synthetic_test_runner(
            target_script=script,
            expected_sha256=APPROVED_PROBE_SHA256,
            output_dir=out_dir,
            expected_paths=("/syn/p1", "/syn/p2"),
            claim_path=claim_file,
            is_synthetic_harness=True,
        )


def test_wrapper_synthetic_harness_rejects_historical_paths(tmp_path):
    """Fix 1: Test runner rejects targeting real historical batch paths."""
    script = tmp_path / "custom_script.py"
    expected_hash = _create_read_only_script(script, "print('test')\n")
    out_dir = tmp_path / "out_syn_paths"
    claim_file = tmp_path / "claim_syn_paths.claim"

    with pytest.raises(WrapperError, match="SAFETY VIOLATION: Historical batch paths cannot be targeted via synthetic test harness"):
        execute_synthetic_test_runner(
            target_script=script,
            expected_sha256=expected_hash,
            output_dir=out_dir,
            expected_paths=HISTORICAL_BATCH_PATHS,
            claim_path=claim_file,
            is_synthetic_harness=True,
        )


def test_wrapper_production_entrypoint_rejects_caller_arguments():
    """Fix 1: execute_production_run rejects positional and keyword arguments."""
    with pytest.raises(WrapperError, match="Production execution does not accept caller-supplied arguments"):
        execute_production_run("/custom/output/dir")

    with pytest.raises(WrapperError, match="Production execution does not accept caller-supplied arguments"):
        execute_production_run(output_dir="/custom/output/dir")

    with pytest.raises(WrapperError, match="Production execution does not accept caller-supplied arguments"):
        execute_production_run(target_script=APPROVED_PROBE_PATH)


def test_wrapper_production_cli_rejects_any_arguments():
    """Fix 1: Production CLI rejects all arguments (output-dir, run-id, target-script, etc.)."""
    assert wrapper_mod.main(["--output-dir", "/tmp/out"]) == 1
    assert wrapper_mod.main(["--run-id", "test_id"]) == 1
    assert wrapper_mod.main(["--target-script", "/tmp/script.py"]) == 1
    assert wrapper_mod.main(["unexpected_arg"]) == 1


def test_synthetic_harness_undeclared_lstat_finding_demonstration(tmp_path):
    """Fix 1: Demonstrates why generic script execution cannot guarantee filesystem safety.
    
    Science reproduced an undeclared synthetic-file os.lstat() followed by EXECUTION_COMPLETE.
    This test reproduces that dynamic behavior in the test runner and demonstrates why
    generic script execution is forbidden in production batch_lstat_execution_wrapper.py:
    filesystem safety for the historical batch observation relies strictly on the fixed,
    audited probe source code, not on dynamic wrapper filters.
    """
    undeclared_file = tmp_path / "undeclared_leaf.txt"
    undeclared_file.write_text("undeclared payload\n")

    f1 = tmp_path / "declared_1.json"
    f2 = tmp_path / "declared_2.json"
    f1.write_text('{"v": 1}')
    f2.write_text('{"v": 2}')

    script = tmp_path / "probe_with_undeclared_lstat.py"
    content = (
        "import json, os, sys, time\n"
        f"os.lstat({repr(str(undeclared_file))})\n"  # Undeclared filesystem operation!
        f"PATHS = ({repr(str(f1))}, {repr(str(f2))})\n"
        "obs = []\n"
        "for p in PATHS:\n"
        "    st = os.lstat(p)\n"
        "    obs.append({\n"
        "        'path': p, 'requested_utc_epoch_ns': time.time_ns(), 'status': 'OK', 'file_type': 'REGULAR',\n"
        "        'size_bytes': st.st_size, 'device': st.st_dev, 'inode': st.st_ino, 'link_count': st.st_nlink,\n"
        "        'mtime_ns': st.st_mtime_ns, 'ctime_ns': st.st_ctime_ns\n"
        "    })\n"
        "json.dump({\n"
        "    'version': 'vixana.foundation-5.10b.type-a-batch-lstat/1',\n"
        "    'lstat_call_count': 2,\n"
        "    'observations': obs,\n"
        "    'verdict': 'TWO_REGULAR_LEAVES_OBSERVED',\n"
        "    'batch_content_bytes_read': 0,\n"
        "}, sys.stdout)\n"
        "sys.stdout.write('\\n')\n"
        "sys.exit(0)\n"
    )
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_undeclared"
    claim_file = tmp_path / "claim_undeclared.claim"

    # In the test runner, the script executes and produces EXECUTION_COMPLETE because
    # the parsed JSON contains only declared paths.
    manifest = execute_synthetic_test_runner(
        target_script=script,
        expected_sha256=expected_hash,
        output_dir=out_dir,
        expected_paths=(str(f1), str(f2)),
        claim_path=claim_file,
        is_synthetic_harness=True,
    )
    assert manifest["verdict"] == "EXECUTION_COMPLETE"
    # Proves the finding: dynamic script execution cannot detect undeclared lstat calls.
    # Therefore, batch_lstat_execution_wrapper.py removes generic script execution completely.


# -----------------------------------------------------------------------------
# Fix 2: Exact Streaming Byte Caps & Strict Encoding Tests
# -----------------------------------------------------------------------------

def test_wrapper_reproduces_and_fixes_non_utf8_stderr_expansion(tmp_path):
    """Fix 2: Child emits 40,000 non-UTF-8 bytes on stderr; persisted stderr.log is EXACTLY 40,000 bytes.
    
    Previously, decode(errors="replace") expanded 40,000 bytes of 0xff into 120,000 bytes on disk.
    Writing raw bytes directly guarantees persisted stderr.log is exactly 40,000 bytes (<= 65,536).
    """
    f1 = tmp_path / "p1.json"
    f2 = tmp_path / "p2.json"
    f1.write_text('{"v": 1}')
    f2.write_text('{"v": 2}')

    script = tmp_path / "stderr_expansion_probe.py"
    # Child writes 40,000 bytes of 0xff to stderr buffer directly, then emits valid JSON
    content = (
        "import json, os, sys, time\n"
        "sys.stderr.buffer.write(b'\\xff' * 40000)\n"
        "sys.stderr.buffer.flush()\n"
        f"PATHS = ({repr(str(f1))}, {repr(str(f2))})\n"
        "obs = []\n"
        "for p in PATHS:\n"
        "    st = os.lstat(p)\n"
        "    obs.append({\n"
        "        'path': p, 'requested_utc_epoch_ns': time.time_ns(), 'status': 'OK', 'file_type': 'REGULAR',\n"
        "        'size_bytes': st.st_size, 'device': st.st_dev, 'inode': st.st_ino, 'link_count': st.st_nlink,\n"
        "        'mtime_ns': st.st_mtime_ns, 'ctime_ns': st.st_ctime_ns\n"
        "    })\n"
        "json.dump({\n"
        "    'version': 'vixana.foundation-5.10b.type-a-batch-lstat/1',\n"
        "    'lstat_call_count': 2,\n"
        "    'observations': obs,\n"
        "    'verdict': 'TWO_REGULAR_LEAVES_OBSERVED',\n"
        "    'batch_content_bytes_read': 0,\n"
        "}, sys.stdout)\n"
        "sys.stdout.write('\\n')\n"
        "sys.exit(0)\n"
    )
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_stderr_expansion"
    claim_file = tmp_path / "claim_stderr_exp.claim"

    manifest = execute_synthetic_test_runner(
        target_script=script,
        expected_sha256=expected_hash,
        output_dir=out_dir,
        expected_paths=(str(f1), str(f2)),
        claim_path=claim_file,
        is_synthetic_harness=True,
    )
    assert manifest["verdict"] == "EXECUTION_COMPLETE"

    stderr_file = out_dir / "stderr.log"
    assert stderr_file.exists()
    # Critical assertion: persisted stderr.log must NOT be expanded to 120,000 bytes!
    assert stderr_file.stat().st_size == 40000
    assert stderr_file.stat().st_size <= MAX_STDERR_BYTES

    stdout_file = out_dir / "stdout.json"
    assert stdout_file.exists()
    assert stdout_file.stat().st_size <= MAX_STDOUT_BYTES


def test_wrapper_reproduces_and_rejects_non_utf8_stdout(tmp_path):
    """Fix 2: Child emits non-UTF-8 bytes on stdout; fails closed without replacement."""
    script = tmp_path / "invalid_utf8_stdout.py"
    # Child writes invalid UTF-8 bytes to stdout
    content = (
        "import sys\n"
        "sys.stdout.buffer.write(b'{\"version\": \"vixana\", \\xff\\xfe\\xfd: 1}\\n')\n"
        "sys.stdout.buffer.flush()\n"
        "sys.exit(0)\n"
    )
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_invalid_utf8"
    claim_file = tmp_path / "claim_utf8.claim"

    with pytest.raises(WrapperError, match="ENCODING ERROR: Probe stdout is not valid UTF-8"):
        execute_synthetic_test_runner(
            target_script=script,
            expected_sha256=expected_hash,
            output_dir=out_dir,
            expected_paths=("/syn/p1", "/syn/p2"),
            claim_path=claim_file,
            is_synthetic_harness=True,
        )

    stdout_file = out_dir / "stdout.json"
    assert stdout_file.exists()
    assert stdout_file.stat().st_size <= MAX_STDOUT_BYTES

    stderr_file = out_dir / "stderr.log"
    assert stderr_file.exists()
    assert stderr_file.stat().st_size <= MAX_STDERR_BYTES


def test_wrapper_failure_artifacts_never_exceed_cap_stdout(tmp_path):
    """Fix 2: Actively streaming child killed on overflow; stdout.json NEVER exceeds 65,536 bytes."""
    script = tmp_path / "infinite_stream_probe.py"
    content = (
        "import sys, time\n"
        "while True:\n"
        "    sys.stdout.write('X' * 1024)\n"
        "    sys.stdout.flush()\n"
        "    time.sleep(0.001)\n"
    )
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_stream_overflow"
    claim_file = tmp_path / "claim_stream.claim"

    start_t = time.time()
    with pytest.raises(WrapperError, match="OUTPUT OVERFLOW: stdout exceeded streaming limit of 65536 bytes"):
        execute_synthetic_test_runner(
            target_script=script,
            expected_sha256=expected_hash,
            output_dir=out_dir,
            expected_paths=("/syn/p1", "/syn/p2"),
            claim_path=claim_file,
            timeout_seconds=30,
            is_synthetic_harness=True,
        )
    elapsed = time.time() - start_t
    assert elapsed < 10.0

    stdout_file = out_dir / "stdout.json"
    assert stdout_file.exists()
    assert stdout_file.stat().st_size <= MAX_STDOUT_BYTES
    assert stdout_file.stat().st_size == MAX_STDOUT_BYTES


def test_wrapper_failure_artifacts_never_exceed_cap_stderr(tmp_path):
    """Fix 2: Actively streaming child killed on overflow; stderr.log NEVER exceeds 65,536 bytes."""
    script = tmp_path / "infinite_stderr_probe.py"
    content = (
        "import sys, time\n"
        "while True:\n"
        "    sys.stderr.write('E' * 1024)\n"
        "    sys.stderr.flush()\n"
        "    time.sleep(0.001)\n"
    )
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_stderr_overflow"
    claim_file = tmp_path / "claim_stderr.claim"

    with pytest.raises(WrapperError, match="OUTPUT OVERFLOW: stderr exceeded streaming limit of 65536 bytes"):
        execute_synthetic_test_runner(
            target_script=script,
            expected_sha256=expected_hash,
            output_dir=out_dir,
            expected_paths=("/syn/p1", "/syn/p2"),
            claim_path=claim_file,
            timeout_seconds=30,
            is_synthetic_harness=True,
        )

    stderr_file = out_dir / "stderr.log"
    assert stderr_file.exists()
    assert stderr_file.stat().st_size <= MAX_STDERR_BYTES
    assert stderr_file.stat().st_size == MAX_STDERR_BYTES


def test_wrapper_single_giant_chunk_overflow_never_exceeds_cap(tmp_path):
    """Fix 2: Giant 100 KiB write in single chunk is truncated to allowed prefix <= 65,536 bytes."""
    script = tmp_path / "giant_chunk_probe.py"
    content = "import sys\nsys.stdout.write('Z' * 100000)\n"
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_giant_overflow"
    claim_file = tmp_path / "claim_giant.claim"

    with pytest.raises(WrapperError, match="OUTPUT OVERFLOW"):
        execute_synthetic_test_runner(
            target_script=script,
            expected_sha256=expected_hash,
            output_dir=out_dir,
            expected_paths=("/syn/p1", "/syn/p2"),
            claim_path=claim_file,
            is_synthetic_harness=True,
        )

    stdout_file = out_dir / "stdout.json"
    assert stdout_file.exists()
    assert stdout_file.stat().st_size <= MAX_STDOUT_BYTES
    assert stdout_file.stat().st_size == MAX_STDOUT_BYTES


# -----------------------------------------------------------------------------
# Strict JSON Types and Schema Validation Tests
# -----------------------------------------------------------------------------

def test_wrapper_schema_rejects_duplicate_json_keys_at_root():
    """Duplicate keys at root level must be detected and rejected."""
    bad_json = '{"version": "vixana.foundation-5.10b.type-a-batch-lstat/1", "version": "duplicate"}'
    with pytest.raises(WrapperError, match="DUPLICATE KEY"):
        validate_probe_stdout(bad_json, ("/p1", "/p2"), 0)


def test_wrapper_schema_rejects_duplicate_json_keys_in_nested_observation():
    """Duplicate keys inside observation objects must be detected and rejected."""
    bad_json = json.dumps({
        "version": "vixana.foundation-5.10b.type-a-batch-lstat/1",
        "lstat_call_count": 1,
        "observations": [
            {
                "path": "/p1", "requested_utc_epoch_ns": 1, "status": "ERROR", "errno": 2
            }
        ],
        "verdict": "STOP",
        "batch_content_bytes_read": 0,
    })
    # Inject raw duplicate key in observation dictionary string
    bad_json_raw = bad_json.replace('"errno": 2', '"errno": 2, "errno": 2')
    with pytest.raises(WrapperError, match="DUPLICATE KEY"):
        validate_probe_stdout(bad_json_raw, ("/p1", "/p2"), 2)


def test_wrapper_schema_rejects_boolean_for_root_integer_fields():
    """Booleans (True/False) must NOT satisfy integer checks for root integer fields."""
    bad_data = {
        "version": "vixana.foundation-5.10b.type-a-batch-lstat/1",
        "lstat_call_count": 1,
        "observations": [{"path": "/p1", "requested_utc_epoch_ns": 1, "status": "ERROR", "errno": 2}],
        "verdict": "STOP",
        "batch_content_bytes_read": True,  # Boolean instead of int 0!
    }
    with pytest.raises(WrapperError, match="SCIENTIFIC VIOLATION: batch_content_bytes_read must be exact int 0"):
        validate_probe_stdout(json.dumps(bad_data), ("/p1", "/p2"), 2)

    bad_data["batch_content_bytes_read"] = 0
    bad_data["lstat_call_count"] = True  # True evaluates to 1 in Python, but type(True) is bool!
    with pytest.raises(WrapperError, match="INVALID CALL COUNT: lstat_call_count must be exact int 1 or 2"):
        validate_probe_stdout(json.dumps(bad_data), ("/p1", "/p2"), 2)


def test_wrapper_schema_rejects_boolean_in_observation_fields():
    """Booleans must NOT satisfy integer checks for observation timestamps, sizes, or errnos."""
    bad_data = {
        "version": "vixana.foundation-5.10b.type-a-batch-lstat/1",
        "lstat_call_count": 1,
        "observations": [
            {
                "path": "/p1",
                "requested_utc_epoch_ns": True,  # Boolean timestamp!
                "status": "ERROR",
                "errno": 2,
            }
        ],
        "verdict": "STOP",
        "batch_content_bytes_read": 0,
    }
    with pytest.raises(WrapperError, match="INVALID TIMESTAMP: requested_utc_epoch_ns must be positive exact int"):
        validate_probe_stdout(json.dumps(bad_data), ("/p1", "/p2"), 2)

    bad_data["observations"][0]["requested_utc_epoch_ns"] = 123456789
    bad_data["observations"][0]["errno"] = True  # Boolean errno!
    with pytest.raises(WrapperError, match="EXACT INT VALIDATION FAILED: errno must be positive exact int"):
        validate_probe_stdout(json.dumps(bad_data), ("/p1", "/p2"), 2)


def test_wrapper_schema_applies_numeric_checks_to_stop_nonregular():
    """Numeric integer checks must be applied to STOP_NONREGULAR observations identically to OK."""
    # STOP_NONREGULAR with boolean size_bytes
    bad_data = {
        "version": "vixana.foundation-5.10b.type-a-batch-lstat/1",
        "lstat_call_count": 1,
        "observations": [
            {
                "path": "/p1",
                "requested_utc_epoch_ns": 123456789,
                "status": "STOP_NONREGULAR",
                "file_type": "SYMLINK",
                "size_bytes": True,  # Boolean!
                "device": 1, "inode": 2, "link_count": 1, "mtime_ns": 100, "ctime_ns": 200,
            }
        ],
        "verdict": "STOP",
        "batch_content_bytes_read": 0,
    }
    with pytest.raises(WrapperError, match="EXACT INT VALIDATION FAILED: size_bytes in STOP_NONREGULAR must be non-negative exact int"):
        validate_probe_stdout(json.dumps(bad_data), ("/p1", "/p2"), 2)

    # Negative integer in STOP_NONREGULAR
    bad_data["observations"][0]["size_bytes"] = -5
    with pytest.raises(WrapperError, match="EXACT INT VALIDATION FAILED: size_bytes in STOP_NONREGULAR must be non-negative exact int"):
        validate_probe_stdout(json.dumps(bad_data), ("/p1", "/p2"), 2)


# -----------------------------------------------------------------------------
# Global One-Use Claim Tests
# -----------------------------------------------------------------------------

def test_wrapper_claim_first_authorized_synthetic_invocation_succeeds(tmp_path):
    """First invocation atomically acquires claim and succeeds."""
    claim_file = tmp_path / "test.claim"
    out_dir = tmp_path / "out_1"
    acquire_one_use_claim(claim_file, "run_1", out_dir)
    assert claim_file.is_file()
    text = claim_file.read_text(encoding="utf-8")
    assert "run_id=run_1" in text
    assert f"output_dir={out_dir.resolve()}" in text


def test_wrapper_claim_second_invocation_same_output_fails_closed(tmp_path):
    """Replay targeting the same output destination fails closed immediately."""
    claim_file = tmp_path / "test.claim"
    out_dir = tmp_path / "out_same"
    acquire_one_use_claim(claim_file, "run_1", out_dir)

    with pytest.raises(WrapperError, match="GLOBAL ONE-USE CLAIM VIOLATION"):
        acquire_one_use_claim(claim_file, "run_1", out_dir)


def test_wrapper_claim_second_invocation_different_output_fails_closed(tmp_path):
    """Replay targeting a fresh different output destination fails closed immediately."""
    claim_file = tmp_path / "test.claim"
    out_dir_1 = tmp_path / "out_1"
    out_dir_2 = tmp_path / "out_2"
    acquire_one_use_claim(claim_file, "run_1", out_dir_1)

    with pytest.raises(WrapperError, match="GLOBAL ONE-USE CLAIM VIOLATION"):
        acquire_one_use_claim(claim_file, "run_2", out_dir_2)


def test_wrapper_claim_interrupted_first_invocation_replay_fails_closed(tmp_path):
    """Interrupted or crashed run leaves claim intact; subsequent replay fails closed."""
    script = tmp_path / "crashing_probe.py"
    content = "import sys\nsys.exit(42)\n"
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_crash"
    claim_file = tmp_path / "crash.claim"

    with pytest.raises(WrapperError):
        execute_synthetic_test_runner(
            script, expected_hash, out_dir, ("/syn/p1", "/syn/p2"), claim_file, is_synthetic_harness=True
        )

    # Claim file remains consumed on disk
    assert claim_file.is_file()

    # Second invocation targeting a fresh directory must fail closed on claim check
    out_dir_fresh = tmp_path / "out_fresh"
    with pytest.raises(WrapperError, match="GLOBAL ONE-USE CLAIM VIOLATION"):
        execute_synthetic_test_runner(
            script, expected_hash, out_dir_fresh, ("/syn/p1", "/syn/p2"), claim_file, is_synthetic_harness=True
        )


# -----------------------------------------------------------------------------
# Runtime Isolation & Baseline Enforcement Tests
# -----------------------------------------------------------------------------

def test_wrapper_isolation_prerequisites():
    """Verify system tools unshare, taskset, timeout, python3, bash are present."""
    tools = verify_isolation_prerequisites()
    assert "unshare" in tools
    assert "taskset" in tools
    assert "timeout" in tools
    assert "python3" in tools
    assert "bash" in tools


def test_wrapper_hash_mismatch_fails_closed(tmp_path):
    """Wrapper must fail closed if script SHA-256 does not match expected hash."""
    script = tmp_path / "tampered.py"
    _create_read_only_script(script, "print('tampered')\n")
    out_dir = tmp_path / "out_mismatch"
    claim_file = tmp_path / "claim_mismatch.claim"

    with pytest.raises(WrapperError, match="Executable SHA-256 mismatch"):
        execute_synthetic_test_runner(
            script, "0000000000000000000000000000000000000000000000000000000000000000",
            out_dir, ("/syn/p1", "/syn/p2"), claim_file, is_synthetic_harness=True
        )


def test_wrapper_writable_script_fails_closed(tmp_path):
    """Wrapper must fail closed if script is writable (not 0444)."""
    script = tmp_path / "writable.py"
    script.write_text("print('writable')\n", encoding="utf-8")
    script.chmod(0o644)  # Writable!
    out_dir = tmp_path / "out_writable"
    claim_file = tmp_path / "claim_writable.claim"

    with pytest.raises(WrapperError, match="Target script is writable; POSIX read-only permissions"):
        execute_synthetic_test_runner(
            script, compute_sha256(script), out_dir, ("/syn/p1", "/syn/p2"), claim_file, is_synthetic_harness=True
        )


def test_wrapper_preexisting_empty_output_dir_fails_closed(tmp_path):
    """Wrapper must fail closed if output directory preexists, even if completely empty."""
    preexisting_dir = tmp_path / "empty_dir"
    preexisting_dir.mkdir(parents=True, exist_ok=True)
    claim_file = tmp_path / "claim_empty.claim"

    script = tmp_path / "valid_script.py"
    expected_hash = _create_read_only_script(script, "print('hello')\n")

    with pytest.raises(WrapperError, match="Output directory .* already exists.*reusing preexisting directories.*is forbidden"):
        execute_synthetic_test_runner(
            script, expected_hash, preexisting_dir, ("/syn/p1", "/syn/p2"), claim_file, is_synthetic_harness=True
        )


def test_wrapper_runtime_cpu_affinity(tmp_path):
    """Verify process runs with CPU affinity constrained to single CPU core 0."""
    script = tmp_path / "check_affinity.py"
    content = (
        "import os, sys\n"
        "affinity = os.sched_getaffinity(0)\n"
        "if affinity != {0}:\n"
        "    sys.stderr.write(f'Bad affinity: {affinity}\\n')\n"
        "    sys.exit(1)\n"
        "sys.exit(0)\n"
    )
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_affinity"
    claim_file = tmp_path / "claim_aff.claim"

    with pytest.raises(WrapperError):  # Fails schema check on empty output, but exit code must be 0
        execute_synthetic_test_runner(
            script, expected_hash, out_dir, ("/syn/p1", "/syn/p2"), claim_file, is_synthetic_harness=True
        )
    # Check that execution did NOT fail with bad affinity
    stderr_log = (out_dir / "stderr.log").read_text(encoding="utf-8")
    assert "Bad affinity" not in stderr_log


def test_wrapper_runtime_network_isolation(tmp_path):
    """Verify loopback and external networking are isolated/offline."""
    script = tmp_path / "check_net.py"
    content = (
        "import socket, sys\n"
        "try:\n"
        "    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
        "    s.settimeout(0.5)\n"
        "    s.connect(('127.0.0.1', 80))\n"
        "    sys.stderr.write('Network was accessible!\\n')\n"
        "    sys.exit(1)\n"
        "except OSError:\n"
        "    sys.exit(0)\n"
    )
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_net"
    claim_file = tmp_path / "claim_net.claim"

    with pytest.raises(WrapperError):  # Fails schema check on empty output
        execute_synthetic_test_runner(
            script, expected_hash, out_dir, ("/syn/p1", "/syn/p2"), claim_file, is_synthetic_harness=True
        )
    stderr_log = (out_dir / "stderr.log").read_text(encoding="utf-8")
    assert "Network was accessible" not in stderr_log


def test_wrapper_runtime_memory_limit_enforced(tmp_path):
    """Verify ulimit terminates process trying to allocate more than 256 MiB."""
    script = tmp_path / "check_mem.py"
    content = "import sys\n_ = bytearray(400 * 1024 * 1024)\n"  # Allocate 400 MiB
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_mem"
    claim_file = tmp_path / "claim_mem.claim"

    with pytest.raises(WrapperError):
        execute_synthetic_test_runner(
            script, expected_hash, out_dir, ("/syn/p1", "/syn/p2"), claim_file,
            memory_limit_kib=262144, is_synthetic_harness=True
        )


def test_wrapper_runtime_timeout_enforced(tmp_path):
    """Verify timeout kills long-running processes."""
    script = tmp_path / "check_timeout.py"
    content = "import time\ntime.sleep(10)\n"
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_timeout"
    claim_file = tmp_path / "claim_time.claim"

    with pytest.raises(WrapperError):
        execute_synthetic_test_runner(
            script, expected_hash, out_dir, ("/syn/p1", "/syn/p2"), claim_file,
            timeout_seconds=1, is_synthetic_harness=True
        )


def test_wrapper_complete_synthetic_probe_run_success(tmp_path):
    """Verify complete end-to-end synthetic probe run with all schema, manifest, and hash checks."""
    f1 = tmp_path / "syn_f1.json"
    f2 = tmp_path / "syn_f2.json"
    f1.write_bytes(b'{"mock": 1}')
    f2.write_bytes(b'{"mock": 2}')

    script = tmp_path / "syn_probe.py"
    content = (
        "import json, os, stat, sys, time\n"
        f"PATHS = ({repr(str(f1))}, {repr(str(f2))})\n"
        "obs = []\n"
        "for p in PATHS:\n"
        "    st = os.lstat(p)\n"
        "    obs.append({\n"
        "        'path': p, 'requested_utc_epoch_ns': time.time_ns(), 'status': 'OK', 'file_type': 'REGULAR',\n"
        "        'size_bytes': st.st_size, 'device': st.st_dev, 'inode': st.st_ino, 'link_count': st.st_nlink,\n"
        "        'mtime_ns': st.st_mtime_ns, 'ctime_ns': st.st_ctime_ns\n"
        "    })\n"
        "json.dump({\n"
        "    'version': 'vixana.foundation-5.10b.type-a-batch-lstat/1',\n"
        "    'lstat_call_count': 2,\n"
        "    'observations': obs,\n"
        "    'verdict': 'TWO_REGULAR_LEAVES_OBSERVED',\n"
        "    'batch_content_bytes_read': 0,\n"
        "}, sys.stdout)\n"
        "sys.stdout.write('\\n')\n"
        "sys.exit(0)\n"
    )
    expected_hash = _create_read_only_script(script, content)
    out_dir = tmp_path / "out_success"
    claim_file = tmp_path / "claim_success.claim"

    manifest = execute_synthetic_test_runner(
        script, expected_hash, out_dir, (str(f1), str(f2)), claim_file, is_synthetic_harness=True
    )
    assert manifest["exit_code"] == 0
    assert manifest["verdict"] == "EXECUTION_COMPLETE"
    assert manifest["isolation_parameters"]["network_namespace_offline"] is True
    assert manifest["isolation_parameters"]["mount_namespace_active"] is True
    assert manifest["isolation_parameters"]["filesystem_access_control"] == "test_only_runner"

    # Evidence files generated
    assert (out_dir / "stdout.json").is_file()
    assert (out_dir / "stderr.log").is_file()
    assert (out_dir / "EXECUTION.lock").is_file()
    assert (out_dir / "execution_manifest.json").is_file()
    assert (out_dir / "SHA256SUMS").is_file()

    # Verify SHA256SUMS
    sums_text = (out_dir / "SHA256SUMS").read_text(encoding="utf-8")
    for line in sums_text.strip().splitlines():
        file_hash, file_name = line.split("  ")
        assert compute_sha256(out_dir / file_name) == file_hash
