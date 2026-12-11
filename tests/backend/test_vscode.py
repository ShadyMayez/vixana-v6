"""VS Code inside Vixana (backend/vscode): who may reach it, what the coding agents can do, and what is written into
a project."""

from __future__ import annotations

import asyncio
import json
import stat
from types import SimpleNamespace

import pytest

from backend.vscode.proxy import COOKIE, allowed
from backend.vscode.tools import CodeTools, github_webhook


def test_only_the_apps_window_reaches_the_editor() -> None:
    ok = {"host": "127.0.0.1:47321", "origin": "http://127.0.0.1:47321", "cookie": f"a=1; {COOKIE}=key"}
    assert allowed(ok, "key", websocket=True)
    assert allowed({k: v for k, v in ok.items() if k != "origin"}, "key", websocket=False)
    assert not allowed({k: v for k, v in ok.items() if k != "origin"}, "key", websocket=True)
    assert not allowed({**ok, "origin": "http://127.0.0.1:3000"}, "key", websocket=True)  # another local site
    assert not allowed({**ok, "host": "evil.example:47321", "origin": "http://evil.example:47321"}, "key", websocket=True)
    assert not allowed({**ok, "cookie": f"{COOKIE}=wrong"}, "key", websocket=False)
    assert not allowed({k: v for k, v in ok.items() if k != "cookie"}, "key", websocket=False)


class Client:
    def workflows(self):
        return [{"id": "w1", "name": "Score new rows!"}]

    def workflow(self, wid):
        return {"id": wid, "name": "Score new rows!", "active": False, "nodes": [], "connections": {}, "settings": {}}


def make(tmp_path):
    library = SimpleNamespace(models=lambda user: [{"id": "m1", "name": "churn"}])
    return CodeTools(tmp_path / "vscode", library=library, n8n=SimpleNamespace(user="u"), client=Client())


def test_agents_are_plugged_in_without_secrets(tmp_path) -> None:
    tools = make(tmp_path)
    tools.connect("http://localhost:47321")
    assert stat.S_IMODE((tmp_path / "vscode" / "mcp.json").stat().st_mode) == 0o600
    token = tools.token()
    tools.connect("http://127.0.0.1:50000")
    assert tools.token() == token and tools.wrapper.is_file()

    project = tmp_path / "project"
    (project / ".codex").mkdir(parents=True)
    (project / ".mcp.json").write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}))
    (project / ".codex" / "config.toml").write_text('model = "a"\n')
    assert tools.plug(project) == [".mcp.json", ".codex/config.toml"]
    assert tools.plug(project) == []
    claude = json.loads((project / ".mcp.json").read_text())["mcpServers"]
    assert set(claude) == {"other", "vixana"}
    codex = (project / ".codex" / "config.toml").read_text()
    assert 'model = "a"' in codex and "[mcp_servers.vixana]" in codex
    assert token not in codex + (project / ".mcp.json").read_text()

    (project / ".codex" / "config.toml").write_text('[mcp_servers.vixana]\ncommand = "old"\nargs = []\n[other]\nx = 1\n')
    assert tools.plug(project) == [".codex/config.toml"]
    codex = (project / ".codex" / "config.toml").read_text()
    assert "old" not in codex and "[other]\nx = 1" in codex and codex.count("[mcp_servers.vixana]") == 1

    (project / ".mcp.json").write_text("{ not json")
    with pytest.raises(RuntimeError):
        tools.plug(project)
    assert tools.export(project) == ["automations/score-new-rows-w1.json"]
    assert json.loads((project / "automations" / "score-new-rows-w1.json").read_text())["name"] == "Score new rows!"


def test_tools_over_mcp(tmp_path) -> None:
    tools = make(tmp_path)

    def ask(method, **params):
        return asyncio.run(tools.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}))

    names = [t["name"] for t in ask("tools/list")["result"]["tools"]]
    assert {"vixana_models", "vixana_save_workflow", "vixana_executions", "vixana_prepare_dataset"} <= set(names)
    said = ask("tools/call", name="vixana_workflows", arguments={})["result"]["content"][0]["text"]
    assert "Score new rows" in said
    assert "churn" in ask("tools/call", name="vixana_models", arguments={})["result"]["content"][0]["text"]
    assert ask("tools/call", name="vixana_workflow", arguments={"id": "../x"})["result"]["isError"]


def test_github_webhook_needs_a_reachable_address() -> None:
    calls = []

    def gh(*args):
        calls.append(args)
        return '{"id": 7}'

    with pytest.raises(RuntimeError, match="cannot reach"):
        github_webhook(gh, "a/b", "http://127.0.0.1:47321/n8n/webhook/x")
    assert github_webhook(gh, "a/b", "https://n8n.example.com/webhook/x")["id"] == 7
    assert "repos/a/b/hooks" in calls[0] and "config[url]=https://n8n.example.com/webhook/x" in calls[0]
