"""Development-only qualification of the pre-run SEARCH isolation gate."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def cleanup_isolation_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

from backend.automl.v6 import successor_isolation as isolation
from backend.automl.v6.successor_isolation import isolated_search_argv


def qualify_isolation_readiness(path: Path):
    return isolation.qualify_isolation_readiness(path)


def verify_isolation_readiness(path: Path, digest: str, *, repeat_probe: bool = False):
    return isolation.verify_isolation_readiness(path, digest, repeat_probe=repeat_probe)


def test_real_isolation_probe_seals_and_rechecks_exact_executable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    binary = shutil.which("bwrap")
    if binary is None:
        pytest.skip("bubblewrap unavailable on this host")
    receipt_path = tmp_path / "isolation_readiness.json"
    receipt = qualify_isolation_readiness(receipt_path)
    assert receipt.primitive_identity["resolved_path"] == str(Path(binary).resolve())
    assert receipt.primitive_identity["raw_sha256"] == hashlib.sha256(Path(binary).read_bytes()).hexdigest()
    assert set(receipt.passed_checks) >= {
        "NAMESPACE_CREATED", "READONLY_BIND", "INNER_VISIBLE", "OUTER_DENIED",
        "SCRATCH_WRITABLE", "HOST_PATH_DENIED", "NETWORK_ISOLATED",
        "ENVIRONMENT_SCRUBBED", "CHILD_EXITED_ZERO",
    }
    assert verify_isolation_readiness(receipt_path, receipt.digest, repeat_probe=True).digest == receipt.digest
    workspace = tmp_path / "search"
    workspace.mkdir()
    (workspace / "inner.txt").write_text("inner")
    monkeypatch.setattr("backend.automl.v6.successor_isolation.shutil.which", lambda _: "/not/the/qualified/bwrap")
    argv = isolated_search_argv(
        workspace, [sys.executable, "-c", "pass"],
        allowed_files=("inner.txt",), readiness=receipt,
    )
    assert argv[0] == receipt.primitive_identity["resolved_path"]


def test_fake_bwrap_fails_before_attestation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = tmp_path / "bwrap"
    invoked = tmp_path / "fake_argv.json"
    fake.write_text(
        "#!/usr/bin/python\n"
        "import json, sys\n"
        f"open({str(invoked)!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
        "if '--version' in sys.argv:\n"
        "    print('bubblewrap 0.11.0')\n"
        "    sys.exit(0)\n"
        "sys.exit(71)\n"
    )
    fake.chmod(0o755)
    monkeypatch.setattr("backend.automl.v6.successor_isolation.shutil.which", lambda _: str(fake))
    receipt_path = tmp_path / "readiness.json"
    with pytest.raises((RuntimeError, ValueError)):
        qualify_isolation_readiness(receipt_path)
    assert not receipt_path.exists()
    assert "--unshare-all" in json.loads(invoked.read_text())


def test_missing_binary_fails_before_attestation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("backend.automl.v6.successor_isolation.shutil.which", lambda _: None)
    path = tmp_path / "readiness.json"
    with pytest.raises(RuntimeError, match="ISOLATION"):
        qualify_isolation_readiness(path)
    assert not path.exists()


def test_attestation_tamper_and_boot_change_fail_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if shutil.which("bwrap") is None:
        pytest.skip("bubblewrap unavailable on this host")
    path = tmp_path / "readiness.json"
    receipt = qualify_isolation_readiness(path)
    monkeypatch.setattr("backend.automl.v6.successor_isolation.get_current_linux_boot_id", lambda: "changed_boot")
    with pytest.raises((RuntimeError, ValueError), match="boot|identity|host"):
        verify_isolation_readiness(path, receipt.digest)
    monkeypatch.undo()
    raw = json.loads(path.read_text())
    raw["passed_checks"] = []
    path.write_text(json.dumps(raw))
    with pytest.raises((RuntimeError, ValueError), match="digest|tamper"):
        verify_isolation_readiness(path, receipt.digest)


def test_executable_change_and_policy_drift_fail_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    binary = shutil.which("bwrap")
    if binary is None:
        pytest.skip("bubblewrap unavailable on this host")
    copied = tmp_path / "bwrap"
    shutil.copy2(binary, copied)
    copied.chmod(0o755)
    monkeypatch.setattr("backend.automl.v6.successor_isolation.shutil.which", lambda _: str(copied))
    path = tmp_path / "readiness.json"
    receipt = qualify_isolation_readiness(path)
    copied.write_bytes(copied.read_bytes() + b"\n")
    with pytest.raises((RuntimeError, ValueError), match="executable|identity|digest"):
        verify_isolation_readiness(path, receipt.digest)
    shutil.copy2(binary, copied)
    monkeypatch.setattr("backend.automl.v6.successor_isolation.SEARCH_ISOLATION_POLICY_SCHEMA", "drifted-policy")
    with pytest.raises((RuntimeError, ValueError), match="policy|source|identity"):
        verify_isolation_readiness(path, receipt.digest)


@pytest.mark.parametrize("mode", ["bad_version", "namespace_refusal", "host_passthrough"])
def test_nonqualifying_executable_never_seals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    fake = tmp_path / "bwrap"
    fake.write_text(
        "#!/usr/bin/python\n"
        "import subprocess, sys\n"
        f"mode = {mode!r}\n"
        "if '--version' in sys.argv:\n"
        "    print('wrong tool' if mode == 'bad_version' else 'bubblewrap 0.11.0')\n"
        "    sys.exit(0)\n"
        "if mode == 'namespace_refusal':\n"
        "    sys.exit(71)\n"
        "child = sys.argv[sys.argv.index('--') + 1:]\n"
        "sys.exit(subprocess.run(child, check=False).returncode)\n"
    )
    fake.chmod(0o755)
    monkeypatch.setattr("backend.automl.v6.successor_isolation.shutil.which", lambda _: str(fake))
    path = tmp_path / "readiness.json"
    with pytest.raises((RuntimeError, ValueError)):
        qualify_isolation_readiness(path)
    assert not path.exists()


def test_permission_denied_and_symlink_substitution_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = tmp_path / "bwrap"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o644)
    monkeypatch.setattr("backend.automl.v6.successor_isolation.shutil.which", lambda _: str(fake))
    with pytest.raises(RuntimeError, match="permission"):
        qualify_isolation_readiness(tmp_path / "denied.json")
    assert not (tmp_path / "denied.json").exists()
    monkeypatch.undo()
    actual = shutil.which("bwrap")
    if actual is None:
        pytest.skip("bubblewrap unavailable on this host")
    fake.unlink()
    shutil.copy2(actual, fake)
    fake.chmod(0o755)
    monkeypatch.setattr("backend.automl.v6.successor_isolation.shutil.which", lambda _: str(fake))
    receipt = qualify_isolation_readiness(tmp_path / "qualified.json")
    fake.unlink()
    fake.symlink_to(actual)
    with pytest.raises(ValueError, match="symlink"):
        verify_isolation_readiness(tmp_path / "qualified.json", receipt.digest)


@pytest.mark.parametrize("defect", ["readonly_bind", "scratch_mount", "inner_file", "network_namespace"])
def test_probe_detects_policy_capability_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, defect: str,
) -> None:
    if shutil.which("bwrap") is None:
        pytest.skip("bubblewrap unavailable on this host")
    original = isolation._search_argv

    def damaged_argv(*args, **kwargs):
        argv = original(*args, **kwargs)
        if defect == "readonly_bind":
            position = argv.index("--ro-bind")
            del argv[position:position + 3]
        elif defect == "scratch_mount":
            position = argv.index("--bind")
            argv[position] = "--ro-bind"
        elif defect == "inner_file":
            position = argv.index("--bind")
            argv[position + 1] = str(tmp_path)
        else:
            argv.remove("--unshare-all")
        return argv

    monkeypatch.setattr(isolation, "_search_argv", damaged_argv)
    with pytest.raises((RuntimeError, ValueError, FileNotFoundError)):
        qualify_isolation_readiness(tmp_path / "readiness.json")
    assert not (tmp_path / "readiness.json").exists()


def test_probe_timeout_fails_without_attestation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if shutil.which("bwrap") is None:
        pytest.skip("bubblewrap unavailable on this host")
    original = isolation.subprocess.run

    def timeout_probe(argv, *args, **kwargs):
        if "--version" not in argv:
            raise subprocess.TimeoutExpired(argv, 10)
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(isolation.subprocess, "run", timeout_probe)
    with pytest.raises(RuntimeError, match="timeout"):
        qualify_isolation_readiness(tmp_path / "readiness.json")
    assert not (tmp_path / "readiness.json").exists()
