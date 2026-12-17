"""The bridge extension inside Vixana's VS Code (backend/vscode/bridge.py): what it is built from, that it only runs a
few fixed commands, and how Vixana asks it to open Claude Code's or Codex's own panel."""

from __future__ import annotations

import http.server
import json
import shutil
import socketserver
import subprocess
import threading
import zipfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.vscode import bridge
from backend.vscode.router import build_vscode_router
from backend.vscode.runtime import VsCode


def test_the_extension_package_runs_only_fixed_commands(tmp_path: Path) -> None:
    vsix = bridge.build_vsix(tmp_path / "b.vsix")
    with zipfile.ZipFile(vsix) as z:
        names = set(z.namelist())
        assert {"[Content_Types].xml", "extension.vsixmanifest", "extension/package.json", "extension/extension.js"} <= names
        package = json.loads(z.read("extension/package.json"))
        source = z.read("extension/extension.js").decode()
    assert package["publisher"] == "vixana" and package["main"] == "./extension.js"
    assert package["activationEvents"] == ["onStartupFinished"]
    # the whitelist the extension enforces is the one Python knows, and holds only agent panels and closing editors
    assert json.dumps(bridge.ALLOWED) in source
    assert set(bridge.ALLOWED) == {"claude-vscode.editor.openLast", "chatgpt.openSidebar", "workbench.action.closeAllEditors"}
    assert "process.env.VX_BRIDGE_SOCKET" in source and "0o600" in source  # private socket, mode 600
    assert "eval(" not in source and "child_process" not in source


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_extension_source_is_valid_javascript(tmp_path: Path) -> None:
    (tmp_path / "e.js").write_text(bridge.SOURCE)
    done = subprocess.run(["node", "--check", str(tmp_path / "e.js")], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


class _Handler(http.server.BaseHTTPRequestHandler):
    seen: list[str] = []

    def log_message(self, *args: object) -> None:  # quiet
        pass

    def address_string(self) -> str:
        return "unix"

    def do_GET(self) -> None:  # noqa: N802
        self._send(200, {"agents": {"claude-code": True, "codex": False}})

    def do_POST(self) -> None:  # noqa: N802
        command = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)))["command"]
        self.seen.append(command)
        self._send(200 if command in bridge.ALLOWED else 403, {"ok": True})

    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class _Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):  # type: ignore[no-untyped-def]
        request, _ = super().get_request()
        return request, ("unix", 0)


@pytest.fixture()
def fake_bridge(tmp_path: Path):
    sock = str(tmp_path / "b")
    _Handler.seen = []
    server = _Server(sock, _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield sock, _Handler.seen
    server.shutdown()
    server.server_close()


def test_vixana_opens_an_agents_own_panel_through_the_bridge(tmp_path: Path, fake_bridge) -> None:
    sock, seen = fake_bridge
    code = VsCode(tmp_path / "vscode")
    assert code.command("claude-code") is False and code.agents() == {}  # no bridge yet
    code.bridge_socket = sock
    assert code.command("claude-code") is True and seen == ["claude-vscode.editor.openLast"]
    assert code.command("codex") is True and seen[-1] == "chatgpt.openSidebar"
    assert code.command("antigravity") is False  # no panel of its own: nothing is sent
    assert len(seen) == 2
    assert code.agents() == {"claude-code": True, "codex": False}


def test_the_agent_route_is_local_and_only_for_agents_with_a_panel(tmp_path: Path, monkeypatch, fake_bridge) -> None:
    monkeypatch.setenv("VIXANA_AUTOMATIONS", "1")
    router, code = build_vscode_router(tmp_path, library=None, n8n=None, client=None, deploy=None)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.post("/studio/vscode/agent", json={"agent": "antigravity"}).status_code == 422
    assert client.post("/studio/vscode/agent", json={"agent": "codex"}).status_code == 409  # Code is not open
    assert client.get("/studio/vscode/agents").json() == {"agents": {}, "running": False}
    other_site = TestClient(app, base_url="http://example.com")
    assert other_site.post("/studio/vscode/agent", json={"agent": "codex"}).status_code == 403
    sock, seen = fake_bridge
    code.bridge_socket = sock
    code.proc = type("P", (), {"poll": lambda self: None})()  # running
    assert client.post("/studio/vscode/agent", json={"agent": "codex"}).json() == {"opened": True}
    assert seen == ["chatgpt.openSidebar"]
    assert client.get("/studio/vscode/agents").json()["agents"]["claude-code"] is True
