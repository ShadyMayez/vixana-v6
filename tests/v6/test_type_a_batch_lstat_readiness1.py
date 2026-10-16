"""Synthetic test suite for Type A batch lstat probe readiness.

STEP_ID: VIXANA_V6_FOUNDATION_5_10B_TYPE_A_BATCH_LSTAT_READINESS1
Strictly mock- and synthetic-only tests.
Under no circumstances are the historical batch paths accessed or queried.
"""

from __future__ import annotations

import builtins
import errno
import hashlib
import importlib.util
import io
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

PROBE_PATH = Path("/home/shady/VIXANA_V6_FOUNDATION_5_10B_TYPE_A_BATCH_LSTAT_READINESS1/batch_lstat_probe_v1.py")
EXPECTED_PROBE_SHA256 = "683bd17fd51e293fcbe20dc6021df46c1beb9beb5109cce38a9f2797a49ee3dd"

HISTORICAL_BATCH_PATHS = (
    "/home/shady/Vixana-V6-automl/artifacts/llm_finetune/foundation_5_10b/batches/46979/00352.json",
    "/home/shady/Vixana-V6-automl/artifacts/llm_finetune/foundation_5_10b/batches/46979/00416.json",
)


def _load_probe_module():
    spec = importlib.util.spec_from_file_location("batch_lstat_probe_v1", str(PROBE_PATH))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def guard_historical_batch_access(monkeypatch):
    """Enforce an absolute ban on accessing historical batch paths during synthetic tests."""
    original_lstat = os.lstat
    original_stat = os.stat
    original_open = builtins.open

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

    def guarded_open(file, *args, **kwargs):
        str_file = os.fspath(file) if isinstance(file, (str, Path, os.PathLike)) else str(file)
        if any(h_path in str_file for h_path in HISTORICAL_BATCH_PATHS) or "batches/46979" in str_file:
            raise AssertionError(f"SAFETY VIOLATION: Forbidden open on historical batch path: {str_file}")
        return original_open(file, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", guarded_lstat)
    monkeypatch.setattr(os, "stat", guarded_stat)
    monkeypatch.setattr(builtins, "open", guarded_open)


def run_probe_with_paths(probe_mod, synthetic_paths: tuple[str, ...]) -> tuple[int, dict[str, Any], str]:
    """Execute probe main() with injected synthetic paths, capturing stdout."""
    stdout_buf = io.StringIO()
    with mock.patch.object(probe_mod, "PATHS", synthetic_paths):
        with mock.patch("sys.stdout", stdout_buf):
            code = probe_mod.main()
    raw_output = stdout_buf.getvalue()
    parsed_json = json.loads(raw_output)
    return code, parsed_json, raw_output


def test_probe_source_integrity_and_hash():
    """Verify probe SHA-256 and literal path constants match the frozen specifications."""
    assert PROBE_PATH.exists(), f"Probe not found at {PROBE_PATH}"
    actual_hash = hashlib.sha256(PROBE_PATH.read_bytes()).hexdigest()
    assert actual_hash == EXPECTED_PROBE_SHA256, f"Hash mismatch: got {actual_hash}"

    probe_mod = _load_probe_module()
    assert hasattr(probe_mod, "PATHS")
    assert isinstance(probe_mod.PATHS, tuple)
    assert len(probe_mod.PATHS) == 2
    assert probe_mod.PATHS == HISTORICAL_BATCH_PATHS


def test_two_existing_regular_files(tmp_path):
    """Scenario 1: Two regular files exist; both should be observed and probe succeeds."""
    f1 = tmp_path / "00352.json"
    f2 = tmp_path / "00416.json"
    f1.write_bytes(b'{"mock": 1}')
    f2.write_bytes(b'{"mock": 2}')

    probe_mod = _load_probe_module()
    code, data, raw = run_probe_with_paths(probe_mod, (str(f1), str(f2)))

    assert code == 0
    assert data["version"] == "vixana.foundation-5.10b.type-a-batch-lstat/1"
    assert data["verdict"] == "TWO_REGULAR_LEAVES_OBSERVED"
    assert data["lstat_call_count"] == 2
    assert data["batch_content_bytes_read"] == 0
    assert len(data["observations"]) == 2

    for i, obs in enumerate(data["observations"]):
        assert obs["path"] == str(f1 if i == 0 else f2)
        assert obs["status"] == "OK"
        assert obs["file_type"] == "REGULAR"
        assert obs["size_bytes"] == len(b'{"mock": 1}')
        assert isinstance(obs["device"], int)
        assert isinstance(obs["inode"], int)
        assert isinstance(obs["link_count"], int)
        assert isinstance(obs["mtime_ns"], int)
        assert isinstance(obs["ctime_ns"], int)
        assert isinstance(obs["requested_utc_epoch_ns"], int)


def test_first_path_missing(tmp_path):
    """Scenario 2: First path is missing; halts immediately, second path is never touched."""
    f1 = tmp_path / "missing_00352.json"
    f2 = tmp_path / "existing_00416.json"
    f2.write_bytes(b'{"mock": 2}')

    probe_mod = _load_probe_module()
    with mock.patch("os.lstat", wraps=os.lstat) as mock_lstat:
        code, data, _ = run_probe_with_paths(probe_mod, (str(f1), str(f2)))
        assert mock_lstat.call_count == 1
        mock_lstat.assert_called_once_with(str(f1))

    assert code == 2
    assert data["verdict"] == "STOP"
    assert data["lstat_call_count"] == 1
    assert data["batch_content_bytes_read"] == 0
    assert len(data["observations"]) == 1
    obs = data["observations"][0]
    assert obs["path"] == str(f1)
    assert obs["status"] == "ERROR"
    assert obs["errno"] == errno.ENOENT


def test_second_path_missing(tmp_path):
    """Scenario 3: First path exists, second path missing; observes first OK, then halts on second."""
    f1 = tmp_path / "existing_00352.json"
    f1.write_bytes(b'{"mock": 1}')
    f2 = tmp_path / "missing_00416.json"

    probe_mod = _load_probe_module()
    with mock.patch("os.lstat", wraps=os.lstat) as mock_lstat:
        code, data, _ = run_probe_with_paths(probe_mod, (str(f1), str(f2)))
        assert mock_lstat.call_count == 2

    assert code == 2
    assert data["verdict"] == "STOP"
    assert data["lstat_call_count"] == 2
    assert len(data["observations"]) == 2
    assert data["observations"][0]["status"] == "OK"
    assert data["observations"][0]["file_type"] == "REGULAR"
    assert data["observations"][1]["path"] == str(f2)
    assert data["observations"][1]["status"] == "ERROR"
    assert data["observations"][1]["errno"] == errno.ENOENT


def test_symlink_first_path(tmp_path):
    """Scenario 4: First path is a symlink; detected as SYMLINK, halts without querying second path."""
    target = tmp_path / "target_file.json"
    target.write_bytes(b'{"mock": 1}')
    symlink_path = tmp_path / "symlink_00352.json"
    symlink_path.symlink_to(target)
    f2 = tmp_path / "regular_00416.json"
    f2.write_bytes(b'{"mock": 2}')

    probe_mod = _load_probe_module()
    with mock.patch("os.lstat", wraps=os.lstat) as mock_lstat:
        code, data, _ = run_probe_with_paths(probe_mod, (str(symlink_path), str(f2)))
        assert mock_lstat.call_count == 1
        mock_lstat.assert_called_once_with(str(symlink_path))

    assert code == 2
    assert data["verdict"] == "STOP"
    assert data["lstat_call_count"] == 1
    obs = data["observations"][0]
    assert obs["path"] == str(symlink_path)
    assert obs["status"] == "STOP_NONREGULAR"
    assert obs["file_type"] == "SYMLINK"


def test_symlink_second_path(tmp_path):
    """Scenario 5: First path regular, second is symlink; halts on second, does not report complete."""
    f1 = tmp_path / "regular_00352.json"
    f1.write_bytes(b'{"mock": 1}')
    target = tmp_path / "target_file.json"
    target.write_bytes(b'{"mock": 2}')
    symlink_path = tmp_path / "symlink_00416.json"
    symlink_path.symlink_to(target)

    probe_mod = _load_probe_module()
    with mock.patch("os.lstat", wraps=os.lstat) as mock_lstat:
        code, data, _ = run_probe_with_paths(probe_mod, (str(f1), str(symlink_path)))
        assert mock_lstat.call_count == 2

    assert code == 2
    assert data["verdict"] == "STOP"
    assert data["lstat_call_count"] == 2
    assert data["observations"][0]["status"] == "OK"
    assert data["observations"][1]["status"] == "STOP_NONREGULAR"
    assert data["observations"][1]["file_type"] == "SYMLINK"


def test_nonregular_file_directory_and_fifo(tmp_path):
    """Scenario 6: First path is non-regular (directory or FIFO); halts with OTHER."""
    dir_path = tmp_path / "directory_path"
    dir_path.mkdir()
    f2 = tmp_path / "regular_00416.json"
    f2.write_bytes(b'{"mock": 2}')

    probe_mod = _load_probe_module()
    with mock.patch("os.lstat", wraps=os.lstat) as mock_lstat:
        code, data, _ = run_probe_with_paths(probe_mod, (str(dir_path), str(f2)))
        assert mock_lstat.call_count == 1

    assert code == 2
    assert data["verdict"] == "STOP"
    assert data["lstat_call_count"] == 1
    obs = data["observations"][0]
    assert obs["status"] == "STOP_NONREGULAR"
    assert obs["file_type"] == "OTHER"

    # Also test FIFO if supported
    fifo_path = tmp_path / "test_fifo"
    try:
        os.mkfifo(str(fifo_path))
        with mock.patch("os.lstat", wraps=os.lstat) as mock_lstat_fifo:
            code_f, data_f, _ = run_probe_with_paths(probe_mod, (str(fifo_path), str(f2)))
            assert mock_lstat_fifo.call_count == 1
        assert code_f == 2
        assert data_f["observations"][0]["status"] == "STOP_NONREGULAR"
        assert data_f["observations"][0]["file_type"] == "OTHER"
    except OSError:
        pass


def test_permission_failure(tmp_path):
    """Scenario 7: Permission failure on first path; halts immediately and logs errno EACCES."""
    f1 = tmp_path / "perm_00352.json"
    f2 = tmp_path / "perm_00416.json"
    f2.write_bytes(b'{"mock": 2}')

    probe_mod = _load_probe_module()

    def mock_lstat_eacces(path):
        if path == str(f1):
            raise PermissionError(errno.EACCES, "Permission denied", str(f1))
        return os.lstat(path)

    with mock.patch("os.lstat", side_effect=mock_lstat_eacces) as mock_fn:
        code, data, _ = run_probe_with_paths(probe_mod, (str(f1), str(f2)))
        assert mock_fn.call_count == 1

    assert code == 2
    assert data["verdict"] == "STOP"
    assert data["lstat_call_count"] == 1
    obs = data["observations"][0]
    assert obs["status"] == "ERROR"
    assert obs["errno"] == errno.EACCES


def test_unexpected_filesystem_error(tmp_path):
    """Scenario 8: Unexpected OS error (e.g. EIO); halts cleanly and records errno EIO."""
    f1 = tmp_path / "eio_00352.json"
    f2 = tmp_path / "eio_00416.json"
    f2.write_bytes(b'{"mock": 2}')

    probe_mod = _load_probe_module()

    def mock_lstat_eio(path):
        raise OSError(errno.EIO, "Input/output error", str(f1))

    with mock.patch("os.lstat", side_effect=mock_lstat_eio) as mock_fn:
        code, data, _ = run_probe_with_paths(probe_mod, (str(f1), str(f2)))
        assert mock_fn.call_count == 1

    assert code == 2
    assert data["verdict"] == "STOP"
    assert data["lstat_call_count"] == 1
    obs = data["observations"][0]
    assert obs["status"] == "ERROR"
    assert obs["errno"] == errno.EIO


def test_correct_metadata_only_json_output(tmp_path):
    """Scenario 9: Validate exact output keys, sorting, compact format, and no payload leaks."""
    f1 = tmp_path / "file1.json"
    f2 = tmp_path / "file2.json"
    f1.write_bytes(b'1234567890')
    f2.write_bytes(b'abcdef')

    probe_mod = _load_probe_module()
    code, data, raw = run_probe_with_paths(probe_mod, (str(f1), str(f2)))

    assert code == 0
    # Verify strict root keys
    expected_root_keys = {"batch_content_bytes_read", "lstat_call_count", "observations", "verdict", "version"}
    assert set(data.keys()) == expected_root_keys
    assert data["batch_content_bytes_read"] == 0

    # Verify formatting: compact separators (",", ":") and newline at end
    assert raw.endswith("\n")
    assert ", " not in raw
    assert ": " not in raw

    # Verify observation keys
    expected_obs_keys = {
        "ctime_ns", "device", "file_type", "inode", "link_count",
        "mtime_ns", "path", "requested_utc_epoch_ns", "size_bytes", "status"
    }
    for obs in data["observations"]:
        assert set(obs.keys()) == expected_obs_keys
        # Ensure size matches file byte length
        if obs["path"] == str(f1):
            assert obs["size_bytes"] == 10
        elif obs["path"] == str(f2):
            assert obs["size_bytes"] == 6


@pytest.mark.parametrize("error_errno", [errno.ENOENT, errno.EACCES, errno.EIO, errno.ELOOP])
def test_correct_stop_after_first_failure_parameterized(tmp_path, error_errno):
    """Scenario 10: Parametric validation of immediate halting upon any first-path OSError."""
    f1 = tmp_path / "f1.json"
    f2 = tmp_path / "f2.json"
    f2.write_bytes(b'{"mock": 2}')

    probe_mod = _load_probe_module()

    def mock_lstat(path):
        if path == str(f1):
            raise OSError(error_errno, os.strerror(error_errno))
        return os.lstat(path)

    with mock.patch("os.lstat", side_effect=mock_lstat) as mock_fn:
        code, data, _ = run_probe_with_paths(probe_mod, (str(f1), str(f2)))
        assert mock_fn.call_count == 1

    assert code == 2
    assert data["verdict"] == "STOP"
    assert data["lstat_call_count"] == 1
    assert data["observations"][0]["errno"] == error_errno


def test_no_repeated_lstat_operations(tmp_path):
    """Scenario 11: Verify each path is probed at most once and no duplicate lstat calls occur."""
    f1 = tmp_path / "f1.json"
    f2 = tmp_path / "f2.json"
    f1.write_bytes(b'test1')
    f2.write_bytes(b'test2')

    probe_mod = _load_probe_module()
    with mock.patch("os.lstat", wraps=os.lstat) as mock_lstat:
        code, data, _ = run_probe_with_paths(probe_mod, (str(f1), str(f2)))
        assert mock_lstat.call_count == 2
        calls = [c.args[0] for c in mock_lstat.call_args_list]
        assert calls == [str(f1), str(f2)]

    assert code == 0


def test_no_file_content_reads(tmp_path):
    """Scenario 12: Verify that zero open/read filesystem operations are executed."""
    f1 = tmp_path / "f1.json"
    f2 = tmp_path / "f2.json"
    f1.write_bytes(b'{"content": "must_not_be_read"}')
    f2.write_bytes(b'{"content": "must_not_be_read"}')

    probe_mod = _load_probe_module()

    with mock.patch("builtins.open", wraps=builtins.open) as mock_open:
        with mock.patch("os.open", wraps=os.open) as mock_os_open:
            with mock.patch("os.read", wraps=os.read) as mock_os_read:
                code, data, _ = run_probe_with_paths(probe_mod, (str(f1), str(f2)))
                assert mock_open.call_count == 0
                assert mock_os_open.call_count == 0
                assert mock_os_read.call_count == 0

    assert code == 0
    assert data["batch_content_bytes_read"] == 0


def test_no_directory_enumeration(tmp_path):
    """Scenario 13: Verify that zero directory listing/enumeration functions are called."""
    f1 = tmp_path / "f1.json"
    f2 = tmp_path / "f2.json"
    f1.write_bytes(b'test1')
    f2.write_bytes(b'test2')

    probe_mod = _load_probe_module()

    with mock.patch("os.listdir") as mock_listdir:
        with mock.patch("os.scandir") as mock_scandir:
            with mock.patch("os.walk") as mock_walk:
                code, data, _ = run_probe_with_paths(probe_mod, (str(f1), str(f2)))
                assert mock_listdir.call_count == 0
                assert mock_scandir.call_count == 0
                assert mock_walk.call_count == 0

    assert code == 0


def test_fixed_path_integrity():
    """Scenario 14: Verify immutable constant paths in the probe source."""
    probe_mod = _load_probe_module()
    assert probe_mod.PATHS == (
        "/home/shady/Vixana-V6-automl/artifacts/llm_finetune/foundation_5_10b/batches/46979/00352.json",
        "/home/shady/Vixana-V6-automl/artifacts/llm_finetune/foundation_5_10b/batches/46979/00416.json",
    )
