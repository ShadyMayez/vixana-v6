"""n8n's assistant inside Vixana: the model bridge (an agent's JSON answer to Chat Completions, tool calls, the
stream, Vixana's context), Vixana's MCP tools, and the local code sandbox (n8n's sandbox protocol: commands, the
NDJSON stream, files kept inside, the key)."""

from __future__ import annotations

import asyncio
import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.assistant import bridge
from backend.n8n import vixana_mcp
from backend.n8n.sandbox import LocalSandboxes, build_sandbox_router


def test_the_agents_json_answer_becomes_a_chat_completion() -> None:
    content, calls = bridge.parse_envelope('Sure.\n{"content": "Looking", "tool_calls": [{"name": "search_nodes", '
                                           '"arguments": {"query": "vixana"}}]}\nthanks')
    assert content == "Looking" and calls[0]["function"]["name"] == "search_nodes"
    assert json.loads(calls[0]["function"]["arguments"]) == {"query": "vixana"}
    assert bridge.parse_envelope("plain words only") == ("plain words only", [])
    result = bridge.completion(content, calls, "vixana")
    assert result["choices"][0]["finish_reason"] == "tool_calls"

    async def collect():
        return [c async for c in bridge.stream_of(result)]

    chunks = asyncio.run(collect())
    assert chunks[-1] == b"data: [DONE]\n\n"
    deltas = [json.loads(c[6:]) for c in chunks[:-1]]
    assert deltas[0]["choices"][0]["delta"]["role"] == "assistant"
    assert any("tool_calls" in d["choices"][0]["delta"] for d in deltas if d["choices"])
    assert [d["choices"][0]["finish_reason"] for d in deltas if d["choices"]][-1] == "tool_calls"


def test_the_prompt_carries_the_conversation_tools_and_format() -> None:
    body = {"messages": [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hi"},
                         {"role": "assistant", "content": None, "tool_calls": [
                             {"id": "c1", "function": {"name": "t", "arguments": "{}"}}]},
                         {"role": "tool", "tool_call_id": "c1", "content": "42"}],
            "tools": [{"type": "function", "function": {"name": "t", "description": "a tool",
                                                         "parameters": {"type": "object"}}}],
            "response_format": {"type": "json_schema", "json_schema": {"schema": {"type": "object"}}}}
    system, prompt = bridge.render_prompt(body)
    assert system == "Be brief."
    assert "- t: a tool" in prompt and "[tool result for c1]\n42" in prompt and "matches this schema" in prompt
    with_ctx = bridge.with_context(body["messages"], "VIXANA")
    assert with_ctx[0]["content"].startswith("VIXANA") and body["messages"][0]["content"] == "Be brief."
    assert bridge.with_context([{"role": "user", "content": "x"}], "V")[0] == {"role": "system", "content": "V"}


def test_no_agent_means_a_clear_error(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("VIXANA_HOME", str(tmp_path))
    monkeypatch.setattr(bridge.providers, "available", lambda: {"agents": [], "providers": []})
    with pytest.raises(bridge.BridgeError, match="Settings › AI agents"):
        bridge.chosen_agent()


class FakeLibrary:
    def models(self, user):
        return [{"id": "run_a", "name": "Churn", "kind": "vixana", "source": "trained", "task": "BINARY",
                 "target": "churned", "metric": "roc_auc", "score": 0.83, "features": ["age", "plan"]}]

    def datasets(self, user):
        return [{"id": "cust-1", "name": "customers.csv", "rows": 6, "source": "uploaded"}]


def test_vixana_context_and_mcp_tools() -> None:
    text = bridge.vixana_context(FakeLibrary(), "u")
    assert "CUSTOM.vixanaModel" in text and "run_a: Churn" in text and "cust-1: customers.csv" in text

    async def scenario():
        init = await vixana_mcp.handle(FakeLibrary(), "u", {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        listed = await vixana_mcp.handle(FakeLibrary(), "u", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        called = await vixana_mcp.handle(FakeLibrary(), "u", {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                                              "params": {"name": "vixana_models", "arguments": {}}})
        note = await vixana_mcp.handle(FakeLibrary(), "u", {"jsonrpc": "2.0", "method": "notifications/initialized"})
        bad = await vixana_mcp.handle(FakeLibrary(), "u", {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                                           "params": {"name": "nope"}})
        return init, listed, called, note, bad

    init, listed, called, note, bad = asyncio.run(scenario())
    assert init["result"]["serverInfo"]["name"] == "vixana"
    assert {t["name"] for t in listed["result"]["tools"]} >= {"vixana_models", "vixana_predict"}
    assert json.loads(called["result"]["content"][0]["text"])[0]["id"] == "run_a"
    assert note is None and bad["result"]["isError"]


@pytest.fixture
def sandbox(tmp_path):
    node = shutil.which("node")
    boxes = LocalSandboxes(tmp_path / "sandboxes", lambda: Path(node).parent if node else None)
    app = FastAPI()
    app.include_router(build_sandbox_router(boxes), prefix="/api/studio/n8n")
    client = TestClient(app)
    client.headers["x-api-key"] = boxes.key
    client.boxes = boxes  # type: ignore[attr-defined]
    return client


@pytest.mark.skipif(sys.platform == "win32", reason="the sandbox runs bash")
def test_the_sandbox_runs_commands_and_keeps_files_inside(sandbox) -> None:
    base = "/api/studio/n8n/sandbox/sandboxes"
    assert sandbox.post(base, json={"id": "s1"}).json()["id"] == "s1"
    put = sandbox.put(f"{base}/s1/files", params={"path": "/home/user/workspace/a.txt"}, content=b"hello")
    assert put.status_code == 204
    out = sandbox.post(f"{base}/s1/executions", json={"command": "cat a.txt; echo; echo $HOME; exit 3",
                                                       "timeout_ms": 30000})
    events = [json.loads(line) for line in out.text.splitlines() if line.strip()]
    assert events[0]["type"] == "started" and events[-1]["type"] == "exit" and events[-1]["exit_code"] == 3
    stdout = "".join(e["data"] for e in events if e["type"] == "stdout")
    assert "hello" in stdout
    if sandbox.boxes.bwrap:  # isolated: the sandbox is /home/user and the host's home is not there
        assert "/home/user" in stdout
        leak = sandbox.post(f"{base}/s1/executions", json={"command": f"ls {Path.home()}/Documents 2>&1 | head -1"})
        assert "No such file" in leak.text or "cannot access" in leak.text
    assert sandbox.get(f"{base}/s1/files/content", params={"path": "/etc/passwd"}).status_code == 400
    assert sandbox.get(f"{base}/s1/files/content", params={"path": "/home/user/../../x"}).status_code == 400
    listing = sandbox.get(f"{base}/s1/files", params={"path": "/home/user/workspace"}).json()
    assert [f["name"] for f in listing] == ["a.txt"]
    timed = sandbox.post(f"{base}/s1/executions", json={"command": "sleep 5", "timeout_ms": 300})
    assert [json.loads(x) for x in timed.text.splitlines()][-1]["timed_out"] is True
    assert sandbox.delete(f"{base}/s1").status_code == 204
    sandbox.headers["x-api-key"] = "wrong"
    assert sandbox.post(base, json={}).status_code == 401


def test_unreachable_claude_server_is_reported_at_once(monkeypatch, tmp_path) -> None:
    from backend.assistant import providers

    monkeypatch.setattr(providers.Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": "http://127.0.0.1:1"}}))
    assert "127.0.0.1:1" in providers.unreachable_claude_server()
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps({"env": {}}))
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    assert providers.unreachable_claude_server() is None


def test_a_dead_local_server_does_not_block_a_signed_in_claude(monkeypatch) -> None:
    from backend.assistant import agents, providers

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:1")
    monkeypatch.setattr(providers, "unreachable_claude_server", lambda: "not running")
    assert providers.claude_account_args() == ["--setting-sources", "project,local"]
    assert "ANTHROPIC_BASE_URL" not in agents.child_env()
    assert providers.codex_model_refused("The 'x' model is not supported ... model_not_found")
