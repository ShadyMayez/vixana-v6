"""AF-3R proofs that must execute inside the installed runner namespace."""
from __future__ import annotations

import builtins
import errno
import json
import os
from pathlib import Path
import pwd
import socket
from typing import Any, Callable

import pytest

from backend.accuracy import phase0_run
from backend.awareness.awareness_sanitizer import sanitize_awareness_value
from backend.runner.runner import digest_tree


LOGICAL_ROOT = Path("/srv/vixana")
SOURCE_ROOT = Path("/opt/vixana-runner/source")
CUSTODY_PATHS = (Path("/var/lib/vixana-custody"), Path("/run/vixana-custody"))


def _inside_installed_runner_namespace() -> bool:
    try:
        effective_user = pwd.getpwuid(os.geteuid()).pw_name
    except KeyError:
        return False
    return (
        effective_user == "vixana-agent"
        and Path.cwd() == LOGICAL_ROOT
        and (SOURCE_ROOT / "backend/runner/runner.py").is_file()
        and LOGICAL_ROOT.stat().st_ino != SOURCE_ROOT.stat().st_ino
    )


pytestmark = pytest.mark.skipif(
    not _inside_installed_runner_namespace(),
    reason="pending owner reinstall/restart of the AF-3R runner namespace",
)


def test_af3r_1_write_lands_in_snapshot_and_source_is_read_only() -> None:
    marker_name = ".af3r-private-snapshot-probe"
    logical_marker = LOGICAL_ROOT / marker_name
    source_marker = SOURCE_ROOT / marker_name
    logical_marker.write_text("snapshot only\n", encoding="utf-8")
    try:
        assert logical_marker.read_text(encoding="utf-8") == "snapshot only\n"
        assert not source_marker.exists()
        with pytest.raises(OSError) as refusal:
            source_marker.write_text("must fail\n", encoding="utf-8")
        assert refusal.value.errno in {errno.EROFS, errno.EACCES, errno.EPERM}
    finally:
        logical_marker.unlink(missing_ok=True)


def test_af3r_2_code_observes_canonical_execution_root() -> None:
    assert Path.cwd() == LOGICAL_ROOT
    assert os.environ["PYTHONPATH"] == str(LOGICAL_ROOT)
    assert Path(os.environ["PYTHONPATH"]) != Path("/var/lib/vixana-runner/work")


# INVALIDATED: the former AF3R-3 asserted only a historical owner-home path and
# never exercised the configured runtime root.  The successor clauses below
# replace that false proxy rather than preserving its result as evidence.


def _configured_runtime_root() -> Path:
    configured_entries = os.environ["PYTHONPATH"].split(os.pathsep)
    assert configured_entries[0]
    configured_root = Path(configured_entries[0]).resolve()
    assert Path.cwd().resolve() == configured_root
    return configured_root


def test_af3r_3_successor_redacts_configured_runtime_root() -> None:
    configured_root = _configured_runtime_root()
    sanitized = sanitize_awareness_value(
        {
            "path": str(configured_root / "backend/outputs/trace.jsonl"),
            "nested": [f"artifact={configured_root / 'docs/accuracy/receipt.json'}"],
        }
    )
    rendered = json.dumps(sanitized, sort_keys=True)

    assert str(configured_root) not in rendered
    assert sanitized["path"].startswith("[REDACTED_PATH]/")
    assert "[REDACTED_PATH]/" in sanitized["nested"][0]


def test_af3r_3_successor_phase0_avoids_legacy_home_filesystem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configured_runtime_root()
    legacy_home = Path("/home") / "shady"

    def reject_legacy_probe(operation: str, original: Callable[..., Any]) -> Callable[..., Any]:
        def checked(path: Any = ".", *args: Any, **kwargs: Any) -> Any:
            if not isinstance(path, int):
                raw_path = os.fsdecode(os.fspath(path))
                if raw_path == str(legacy_home) or raw_path.startswith(f"{legacy_home}{os.sep}"):
                    pytest.fail(
                        "Phase-0 harness attempted forbidden legacy-home filesystem "
                        f"probe via {operation}: {raw_path}"
                    )
            return original(path, *args, **kwargs)

        return checked

    for owner, name in (
        (os, "access"),
        (os, "listdir"),
        (os, "lstat"),
        (os, "open"),
        (os, "scandir"),
        (os, "stat"),
        (builtins, "open"),
    ):
        original = getattr(owner, name)
        monkeypatch.setattr(owner, name, reject_legacy_probe(name, original))

    identity = phase0_run._require_deployed_identity()

    assert Path(identity["project_root"]) == _configured_runtime_root()


def test_af3r_3_successor_runner_job_leaves_source_clone_unchanged() -> None:
    configured_root = _configured_runtime_root()
    marker_name = ".af3r-successor-source-integrity-probe"
    logical_marker = configured_root / marker_name
    source_marker = SOURCE_ROOT / marker_name
    source_digest_before = digest_tree(
        SOURCE_ROOT,
        apply_source_digest_excludes=True,
    )

    logical_marker.write_text("snapshot only\n", encoding="utf-8")
    try:
        assert logical_marker.read_text(encoding="utf-8") == "snapshot only\n"
        assert not source_marker.exists()
        assert digest_tree(
            SOURCE_ROOT,
            apply_source_digest_excludes=True,
        ) == source_digest_before
    finally:
        logical_marker.unlink(missing_ok=True)


def test_af3r_4_phase0_root_and_cwd_pass_canonical_identity_check() -> None:
    assert pwd.getpwuid(os.geteuid()).pw_name == "vixana-agent"
    assert phase0_run.PROJECT_ROOT.resolve() == LOGICAL_ROOT
    assert Path.cwd().resolve() == LOGICAL_ROOT
    assert Path(phase0_run.sys.executable).absolute().is_relative_to(LOGICAL_ROOT)
    assert Path(phase0_run.sys.prefix).resolve().is_relative_to(LOGICAL_ROOT)


def test_af3r_5_inet_socket_creation_is_allowed() -> None:
    for family in (socket.AF_INET, socket.AF_INET6):
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            assert probe.family == family


def test_af3r_6_external_network_is_unreachable() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        result = probe.connect_ex(("192.0.2.1", 9))
    assert result in {
        errno.ENETUNREACH,
        errno.EHOSTUNREACH,
        errno.EACCES,
        errno.EPERM,
    }


def test_af3r_7_custody_paths_are_unavailable() -> None:
    for path in CUSTODY_PATHS:
        assert not os.access(path, os.R_OK | os.X_OK, effective_ids=True)
        with pytest.raises(OSError):
            os.listdir(path)
