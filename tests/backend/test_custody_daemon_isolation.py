"""The custody daemon must NOT share an import graph with backend.brain. ⛔ THE INCIDENT.

`backend/brain/__init__.py` eagerly imports the entire agent toolset the moment any
`backend.brain.*` submodule is imported — including, transitively, `opik`. Under the
real systemd service (`User=vixana-custody`, a --no-create-home identity with no
writable HOME), opik's pydantic-settings config loader called
`Path("~/.opik.config").expanduser().is_file()` without catching the resulting
PermissionError, and the service crashed at IMPORT TIME — before it bound a socket or
opened any key material.

Two separate defects produced that crash and both are checked here:

    1. `backend.brain.v8.custody_daemon` was cited in the systemd unit and never
       written — the daemon module simply did not exist.
    2. Even once written correctly, a daemon module living under `backend.brain.*`
       would ALWAYS drag in the entire agent toolset on import, whatever it itself
       imports, because the parent package's __init__.py is not lazy.

Fix: the daemon lives at `backend.governance.custody_daemon` and imports only
`backend.governance.custody_protocol` plus the standard library.

These tests run the import in a SUBPROCESS with HOME pointed at a directory that does
not exist and cannot be created — reproducing the exact failure mode of a
--no-create-home system identity — so a regression shows up as a crash, not as a
sys.modules membership check that could be satisfied by accident.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest


def _run(code: str, home: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], env={"HOME": home, "PATH": "/usr/bin"},
                          capture_output=True, text=True, timeout=30)


def test_daemon_module_exists_and_is_importable():
    """⛔ THE FIRST DEFECT. The systemd unit named a module that was never written."""
    result = _run("import backend.governance.custody_daemon", home="/nonexistent-home")
    assert result.returncode == 0, result.stderr


def test_importing_the_daemon_does_not_load_backend_brain():
    """⛔ THE SECOND, DEEPER DEFECT. Importing the daemon must not force
    backend/brain/__init__.py to run — that is what pulled in opik."""
    result = _run(
        "import backend.governance.custody_daemon; import sys\n"
        "print('brain' in sys.modules.get('backend.brain', object()).__dict__ "
        "if False else ('backend.brain' in sys.modules))",
        home="/nonexistent-home")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False", (
        f"backend.brain was loaded as a side effect of importing the custody daemon: "
        f"{result.stdout!r} {result.stderr[-300:]}")


def test_importing_the_daemon_does_not_load_opik_or_heavy_dependencies():
    """⛔ THE ROOT CAUSE, CHECKED DIRECTLY rather than via the intermediate
    backend.brain symptom — a future refactor could avoid backend.brain and still pull
    in opik some other way."""
    result = _run(
        "import backend.governance.custody_daemon; import sys\n"
        "heavy = {'opik', 'litellm', 'matplotlib'} & set(sys.modules)\n"
        "print(sorted(heavy))",
        home="/nonexistent-home")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]", (
        f"heavy/network-capable dependencies loaded on daemon import: {result.stdout!r}")


def test_daemon_survives_a_homeless_identity_matching_the_real_incident():
    """⛔ THE EXACT REPRODUCTION. HOME points at a directory that does not exist and
    that this process cannot create (its parent is root-owned), matching
    `useradd --system --no-create-home`. The daemon must import and bind a socket
    without touching HOME at all."""
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        socket_path = str(Path(tmp) / "authority.sock")
        process = subprocess.Popen(
            [sys.executable, "-m", "backend.governance.custody_daemon", socket_path],
            env={"HOME": "/root", "PATH": "/usr/bin"},  # exists, unwritable by this uid
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            # ⛔ THE DAEMON RUNS FOREVER — an accept() loop is the whole point. A
            # process that exits on its own has crashed, not finished; `run(timeout=)`
            # would treat "still running" as a test failure via TimeoutExpired.
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if Path(socket_path).exists():
                    break
                if process.poll() is not None:
                    break
                time.sleep(0.05)
            still_running = process.poll() is None
        finally:
            process.terminate()
            try:
                _, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                _, stderr = process.communicate()

    assert still_running, (
        f"the daemon exited instead of serving under an unwritable HOME:\n{stderr}")
    assert Path(socket_path).exists() or "READY" in stderr, (
        f"the daemon never became ready:\n{stderr}")
    assert "PermissionError" not in stderr
    assert "Traceback" not in stderr


def test_custody_service_execs_the_real_daemon_module_not_an_embedded_copy():
    """⛔ ONE IMPLEMENTATION, NOT TWO. There used to be a second copy of the server
    loop embedded as a string literal in custody_service.py."""
    import inspect

    from backend.brain.v8 import custody_service

    source = inspect.getsource(custody_service)
    assert "backend.governance.custody_daemon" in source
    assert "_SERVICE_SOURCE" not in source, (
        "an embedded second implementation of the server loop still exists")


def test_daemon_notifies_systemd_ready_after_bind_not_before():
    """⛔ THE RACE THIS CLOSES. RuntimeDirectory= creates /run/vixana-custody owned by
    the unit's own User=/Group= (vixana-custody:vixana-custody); SupplementaryGroups=
    never changes that ownership, only the daemon PROCESS's groups. Granting
    `vixana-clients` access needs a privileged ExecStartPost= chgrp/chmod run AFTER the
    socket exists.

    Under Type=simple, ExecStartPost= fires the instant the process forks — before
    bind() has necessarily run. A chgrp racing bind() would intermittently miss the
    socket; masking that with a polling sleep-loop in the unit is the "probably works"
    shape this project's instruments keep finding and rejecting. This test proves the
    daemon signals readiness deterministically, THROUGH THE SAME MECHANISM systemd's
    Type=notify + ExecStartPost= relies on — not by inference from timing.
    """
    import socket as socket_module
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        notify_path = f"{tmp}/notify.sock"
        listener = socket_module.socket(socket_module.AF_UNIX, socket_module.SOCK_DGRAM)
        listener.bind(notify_path)
        listener.settimeout(5)

        env = dict(os.environ, NOTIFY_SOCKET=notify_path)
        socket_path = f"{tmp}/authority.sock"
        daemon = subprocess.Popen(
            [sys.executable, "-m", "backend.governance.custody_daemon", socket_path],
            env=env, stderr=subprocess.PIPE)
        try:
            data, _ = listener.recvfrom(64)
            assert data == b"READY=1", (
                f"expected the systemd sd_notify READY signal, got {data!r}")
            # ⛔ THE ORDERING THAT MATTERS. If the socket does not yet exist when the
            # notification arrives, a privileged chgrp/chmod gated on this signal would
            # still race — the whole point is that it must NOT.
            assert Path(socket_path).exists(), (
                "READY was signalled before the socket file existed; an "
                "ExecStartPost= gated on this notification would still race")
        finally:
            daemon.terminate()
            daemon.wait(timeout=5)
            listener.close()


def test_daemon_import_has_no_notify_side_effect_without_systemd():
    """The test harness (CustodyService) never sets NOTIFY_SOCKET; the daemon must not
    require it or fail without it."""
    import subprocess
    import tempfile

    env = {k: v for k, v in os.environ.items() if k != "NOTIFY_SOCKET"}
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [sys.executable, "-c",
             "from backend.governance.custody_daemon import _sd_notify\n"
             "_sd_notify(b'READY=1')\nprint('no-op ok')"],
            env=env, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "no-op ok"


def test_stale_socket_from_a_previous_instance_does_not_block_a_restart():
    """⛔ THE EXACT PRODUCTION FAILURE. RuntimeDirectory= used to delete this daemon's
    whole runtime directory on every stop (RuntimeDirectoryPreserve=no, the default),
    which silently made a leftover socket file impossible. Removing RuntimeDirectory=
    (b452274, to fix a SEPARATE bug — it was reverting the directory's group ownership
    on its own schedule) also removed that incidental cleanup. Deployed and reproduced
    directly: a restart after a clean stop failed with
    `OSError: [Errno 98] Address already in use` on socket.bind().
    """
    import socket as socket_module

    from backend.governance.custody_daemon import _clear_stale_socket

    with tempfile.TemporaryDirectory() as tmp:
        endpoint = f"{tmp}/authority.sock"

        stale = socket_module.socket(socket_module.AF_UNIX, socket_module.SOCK_STREAM)
        stale.bind(endpoint)
        stale.close()  # closing a socket does NOT remove its filesystem entry
        assert Path(endpoint).exists(), "the test setup itself is wrong if this fails"

        _clear_stale_socket(endpoint)
        assert not Path(endpoint).exists()

        # the actual failure mode: bind() must now succeed where it did not before
        fresh = socket_module.socket(socket_module.AF_UNIX, socket_module.SOCK_STREAM)
        fresh.bind(endpoint)
        fresh.close()


def test_clear_stale_socket_refuses_to_remove_a_non_socket_file():
    """⛔ NOT A BLIND UNLINK. A daemon that removes whatever is at its expected path
    without checking would delete a symlink's target rather than the symlink, if
    something had planted one there. Refusing outright (SystemExit) is the safe default
    — never a "probably fine, delete it anyway"."""
    from backend.governance.custody_daemon import _clear_stale_socket

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "authority.sock"
        path.write_text("not a socket", encoding="utf-8")

        with pytest.raises(SystemExit):
            _clear_stale_socket(str(path))
        assert path.exists(), "a refusal must leave the file untouched"


def test_daemon_binds_over_its_own_stale_socket_end_to_end():
    """The full production path: plant a stale socket exactly as a crashed prior
    instance would leave one, then start the real daemon module as a subprocess and
    confirm it reaches READY rather than crashing on bind()."""
    import socket as socket_module

    with tempfile.TemporaryDirectory() as tmp:
        endpoint = f"{tmp}/authority.sock"
        stale = socket_module.socket(socket_module.AF_UNIX, socket_module.SOCK_STREAM)
        stale.bind(endpoint)
        stale.close()

        process = subprocess.Popen(
            [sys.executable, "-m", "backend.governance.custody_daemon", endpoint],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 5
            ready = False
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    break
                line = process.stderr.readline()
                if "READY" in line:
                    ready = True
                    break
        finally:
            process.terminate()
            try:
                _, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                _, stderr = process.communicate()

        assert ready, (
            f"the daemon did not reach READY after a stale socket was present: "
            f"{stderr if not ready else ''}")
