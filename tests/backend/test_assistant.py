"""The assistant (backend/assistant): notebook edits and runs on a real kernel, automation building, approvals, the
built-in loop against a fake OpenAI-compatible stream and a fake Anthropic client, the agent-program event parsers,
Vixana's MCP server, and a whole chat through the HTTP API with an ACP agent that uses the real MCP bridge."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import stat
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.assistant import agents as A
from backend.assistant import loop as L
from backend.assistant import providers as P
from backend.assistant.notebook_ops import NotebookWorkspace, outputs_text
from backend.assistant.runs import ChatRun, Thread
from backend.assistant.tools import ToolContext, ToolError, call_tool, check_input, TOOLS
from backend.automations.service import Automations
from backend.notebooks import KernelPool, NotebookFiles, new_notebook

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("VIXANA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("VIXANA_AUTOMATIONS", "1")
    return tmp_path


def make_notebook(files: NotebookFiles, user: str = "local") -> str:
    root = files.user_root(user)
    nb = new_notebook("Churn")
    (root / "work.ipynb").write_text(json.dumps(nb))
    return "notebooks/work.ipynb"


def run_async(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------------------------------------ notebook
def test_notebook_edit_insert_run_inspect_on_a_real_kernel(home):
    async def scenario():
        files = NotebookFiles(home / "outputs", home / "ws")
        rel = make_notebook(files)
        pool = KernelPool()
        ws = NotebookWorkspace(files, pool, "local", rel)
        try:
            over = ws.overview()
            assert [c["type"] for c in over["cells"]] == ["markdown", "code"] and all(c["id"] for c in over["cells"])
            code_id = over["cells"][1]["id"]
            await ws.edit(code_id, "import pandas as pd\nx = 21")
            new = await ws.insert("print(x * 2)\ndf = pd.DataFrame({'a': [1, 2]})\ndf", after=code_id)
            # an open editor is subscribed to the kernel session: it gets the outputs and the new cells
            session = await pool.get(ws.key, ws.path.parent)
            editor: asyncio.Queue = asyncio.Queue()
            session.subscribers.add(editor)
            results = await ws.run([code_id, new["id"]])
            assert [r["status"] for r in results] == ["ok", "ok"]
            assert "42" in results[1]["output"] and "a" in results[1]["output"]
            seen = [editor.get_nowait()["type"] for _ in range(editor.qsize())]
            assert "output" in seen and "cells" in seen
            saved = json.loads(ws.path.read_text())
            cell = next(c for c in saved["cells"] if c["id"] == new["id"])
            assert cell["execution_count"] and any(o.get("output_type") == "stream" for o in cell["outputs"])
            failing = await ws.insert("1/0")
            bad = await ws.run([failing["id"], new["id"]])
            assert len(bad) == 1 and bad[0]["status"] == "error" and "ZeroDivisionError" in bad[0]["output"]
            assert "x = 21" in (await ws.inspect("print(open('/dev/null').read() or 'x = 21')"))["output"]
            await ws.move(failing["id"], None)
            assert ws.overview()["cells"][0]["id"] == failing["id"]
            await ws.delete(failing["id"])
            assert all(c["id"] != failing["id"] for c in ws.overview()["cells"])
        finally:
            await pool.shutdown_all()

    run_async(scenario())


def test_outputs_become_text_for_the_model():
    outs = [{"output_type": "stream", "name": "stdout", "text": ["a\x1b[31mb\n"]},
            {"output_type": "execute_result", "data": {"text/plain": "   a\n0  1",
                                                       "text/html": "<table><tr><th>a</th></tr><tr><td>1</td></tr></table>"}},
            {"output_type": "display_data", "data": {"image/png": "QUJD" * 1000}},
            {"output_type": "error", "ename": "KeyError", "evalue": "'x'", "traceback": ["\x1b[0;31mKeyError\x1b[0m: 'x'"]}]
    text = outputs_text(outs)
    assert "ab" in text and "a\t" in text and "image/png image" in text and "KeyError: 'x'" in text
    assert len(outputs_text([{"output_type": "stream", "text": "y" * 50000}], limit=1000)) < 1100


def test_experiment_facts_in_the_overview(home):
    files = NotebookFiles(home / "outputs", home / "ws")
    run_dir = home / "outputs" / "run_abc"
    run_dir.mkdir(parents=True)
    (run_dir / "core_v5_7_summary.json").write_text(json.dumps({"system": "Vixana Core V5.7.1", "task_type": "BINARY",
                                                                "target_col": "churned", "metric_id": "roc_auc",
                                                                "oof_metrics": {"roc_auc": 0.78}}))
    (run_dir / "metrics.json").write_text(json.dumps({"oof": {"roc_auc": 0.78}}))
    (run_dir / "churn.csv").write_text("a,churned\n1,No\n")
    (run_dir / "setup.ipynb").write_text(json.dumps(new_notebook()))
    ws = NotebookWorkspace(files, KernelPool(), "local", "jobs/run_abc/setup.ipynb")
    facts = ws.overview()["experiment"]
    assert facts["target"] == "churned" and facts["oof_metrics"]["roc_auc"] == 0.78 and facts["data_files"] == ["churn.csv"]


# ------------------------------------------------------------------------------------------------ automation
def test_building_and_testing_an_automation_with_the_tools(home):
    service = Automations(home / "studio", home / "outputs")
    wf = service.store.save("local", {"id": "wbuild", "name": "x", "active": False, "secret": "s", "nodes": [],
                                      "edges": []})
    ctx = ToolContext("automation", "local", wf["id"], automations=service, outputs_dir=home / "outputs")

    async def scenario():
        catalog = json.loads(await call_tool(ctx, "list_node_types", {}))
        assert any(n["type"] == "model.predict" for n in catalog) and "params" not in catalog[0]
        detail = json.loads(await call_tool(ctx, "list_node_types", {"types": ["flow.if"]}))
        assert detail[0]["params"][0]["key"] == "conditions"
        await call_tool(ctx, "add_node", {"type": "trigger.manual", "name": "Start"})
        rows = json.dumps([{"name": "a", "score": 1}, {"name": "b", "score": 5}])
        out = json.loads(await call_tool(ctx, "add_node", {"type": "data.rows", "params": {"rows": rows},
                                                           "after_node_id": "manual1"}))
        assert out["added"] == "rows1"
        await call_tool(ctx, "add_node", {"type": "transform.filter", "name": "High", "after_node_id": "rows1",
                                          "params": {"column": "score", "operator": ">", "value": "2"}})
        await call_tool(ctx, "add_node", {"type": "output.respond", "after_node_id": "filter1"})
        assert json.loads(await call_tool(ctx, "validate", {}))["check"] == "valid"
        result = json.loads(await call_tool(ctx, "test_run", {}))
        assert result["status"] == "success" and result["nodes"]["filter1"]["rows_out"] == 1
        with pytest.raises(ToolError, match="loop"):
            await call_tool(ctx, "connect", {"from_node_id": "filter1", "to_node_id": "rows1"})
        with pytest.raises(ToolError, match="already has a trigger"):
            await call_tool(ctx, "add_node", {"type": "trigger.schedule"})
        with pytest.raises(ToolError, match="Manual trigger"):
            await call_tool(ctx, "set_active", {"on": True})
        await call_tool(ctx, "update_node", {"node_id": "filter1", "params": {"value": "0"}})
        assert json.loads(await call_tool(ctx, "test_run", {}))["nodes"]["filter1"]["rows_out"] == 2
        await call_tool(ctx, "remove_node", {"node_id": "filter1"})
        assert "nothing connected" in json.loads(await call_tool(ctx, "validate", {}))["check"]

    run_async(scenario())
    assert {n["id"] for n in service.store.get("local", "wbuild")["nodes"]} == {"manual1", "rows1", "respond1"}


def test_tool_inputs_are_checked():
    tool = TOOLS["edit_cell"]
    with pytest.raises(ToolError, match="missing"):
        check_input(tool, {"cell_id": "a"})
    with pytest.raises(ToolError, match="unknown argument"):
        check_input(tool, {"cell_id": "a", "source": "x", "path": "/etc/passwd"})
    with pytest.raises(ToolError, match="must be a string"):
        check_input(tool, {"cell_id": 3, "source": "x"})
    with pytest.raises(ToolError, match="JSON object"):
        check_input(tool, ["a"])


# ------------------------------------------------------------------------------------------------ runs and approvals
def _run(home, kind="automation", mode="ask"):
    service = Automations(home / "studio", home / "outputs")
    service.store.save("local", {"id": "wr", "name": "r", "active": False, "secret": "s", "edges": [],
                                 "nodes": [{"id": "t", "type": "trigger.manual", "name": "t", "x": 0, "y": 0,
                                            "params": {}}]})
    ctx = ToolContext("automation", "local", "wr", automations=service, outputs_dir=home / "outputs")
    thread = Thread.open(home / "threads", "local", kind, "wr", None)
    return ChatRun(ctx, thread, "api:custom", "m", mode)


def test_run_tools_wait_for_approval_in_ask_mode(home):
    async def scenario():
        run = _run(home)
        read_ok, _ = await run.use_tool("validate", {})
        assert read_ok
        task = asyncio.create_task(run.use_tool("test_run", {}, "c1"))
        await asyncio.sleep(0.05)
        assert run.events[-1]["type"] == "approval" and run.events[-1]["id"] == "c1"
        assert run.decide("c1", "deny")
        ok, text = await task
        assert not ok and "declined" in text and run.events[-1]["state"] == "denied"
        task = asyncio.create_task(run.use_tool("test_run", {}, "c2"))
        await asyncio.sleep(0.05)
        run.decide("c2", "always")
        ok, _ = await task
        assert ok
        assert "set_active" in run.always  # "always" covers every Vixana run tool for the rest of the chat
        ok, _ = await run.use_tool("test_run", {}, "c3")
        assert ok and not any(e["type"] == "approval" and e["id"] == "c3" for e in run.events)
        run.finish("ok")
        assert run.thread.data["messages"][-1]["tools"][0]["state"] == "done"

    run_async(scenario())


# ------------------------------------------------------------------------------------------------ providers
def test_keys_are_private_and_never_listed(home):
    P.set_api_key("openrouter", "sk-or-v1-secret-abcd1234")
    path = P._secrets_path()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    listed = next(p for p in P.available()["providers"] if p["id"] == "openrouter")
    assert listed["key_set"] and listed["key_tail"] == "1234" and "secret" not in json.dumps(P.available())
    ollama = lambda: next(p for p in P.available()["providers"] if p["id"] == "ollama")  # noqa: E731
    assert not ollama()["ready"]  # a local model runs only after the user chose one in the settings
    P.save_settings({"providers": {"ollama": {"model": "llama3"}}})
    assert ollama()["ready"]
    assert P.available()["agents"][0]["id"] == "antigravity"


def test_openai_compatible_loop_runs_tools(home, monkeypatch):
    import httpx

    P.set_api_key("custom", "k")
    data = P.settings()
    data["providers"] = {"custom": {"base_url": "http://llm.test/v1", "model": "m1"}}
    P.save_settings(data)
    turns = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        turns.append(body)
        assert request.headers["authorization"] == "Bearer k" and body["tools"][0]["type"] == "function"
        if len(turns) == 1:
            chunks = [{"choices": [{"delta": {"reasoning": "look first"}}]},
                      {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "function": {
                          "name": "automation_overview", "arguments": ""}}]}}]},
                      {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{}"}}]},
                                    "finish_reason": "tool_calls"}]}]
        else:
            assert body["messages"][-1]["role"] == "tool" and "wr" in body["messages"][-1]["content"]
            chunks = [{"choices": [{"delta": {"content": "It has one "}}]},
                      {"choices": [{"delta": {"content": "trigger."}, "finish_reason": "stop"}]}]
        sse = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))

    async def scenario():
        run = _run(home)
        await L.run_api(run, "custom", "What is in it?")
        return run

    run = run_async(scenario())
    kinds = [e["type"] for e in run.events]
    assert "thinking" in kinds and "tool" in kinds and "".join(run.answer) == "It has one trigger."
    assert turns[0]["messages"][0]["role"] == "system" and "[Vixana" in turns[0]["messages"][1]["content"]
    assert len(run.thread.state["api"]["custom"]) == 5  # system, user, assistant+call, tool, assistant


def test_anthropic_loop_with_a_fake_sdk_client(home, monkeypatch):
    import anthropic
    from anthropic.types import Message

    calls = []

    def message(content, stop):
        return Message.model_validate({"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
                                       "content": content, "stop_reason": stop, "stop_sequence": None,
                                       "usage": {"input_tokens": 1, "output_tokens": 1}})

    replies = [message([{"type": "tool_use", "id": "tu1", "name": "validate", "input": {}}], "tool_use"),
               message([{"type": "text", "text": "Valid."}], "end_turn")]

    class Stream:
        def __init__(self, msg):
            self.msg = msg

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def __aiter__(self):
            async def gen():
                for block in self.msg.content:
                    if block.type == "text":
                        yield SimpleNamespace(type="text", text=block.text)
            return gen()

        async def get_final_message(self):
            return self.msg

    class Messages:
        def stream(self, **kw):
            calls.append(kw)
            return Stream(replies[len(calls) - 1])

    class Fake:
        def __init__(self, **kw):
            self.messages = Messages()
            self.beta = SimpleNamespace(messages=self.messages)

    monkeypatch.setattr(anthropic, "AsyncAnthropic", Fake)
    P.set_api_key("anthropic", "sk-ant-test-0000")

    async def scenario():
        run = _run(home)
        run.model = "claude-opus-5-5"
        await L.run_api(run, "anthropic", "Check it")
        return run

    run = run_async(scenario())
    assert "".join(run.answer) == "Valid."
    first = calls[0]
    assert first["thinking"] == {"type": "adaptive", "display": "summarized"} and first["output_config"]["effort"] == "high"
    assert first["fallbacks"] == "default" and first["betas"] == [L.FALLBACK_BETA]
    assert all(t["eager_input_streaming"] for t in first["tools"]) and "tool_choice" not in first
    history = calls[1]["messages"]  # the same list the loop keeps appending to
    assert [m["role"] for m in history] == ["user", "assistant", "user", "assistant"]
    assert history[2]["content"][0]["type"] == "tool_result" and history[2]["content"][0]["tool_use_id"] == "tu1"


# ------------------------------------------------------------------------------------------------ agent programs
def test_claude_code_command_and_stream(home):
    run = _run(home)
    args = A.claude_args(run, ["claude"], "hello", "http://127.0.0.1:1/api")
    config = json.loads(args[args.index("--mcp-config") + 1])
    assert config["mcpServers"]["vixana"]["env"]["VIXANA_ASSISTANT_TOKEN"] == run.token
    assert "--strict-mcp-config" in args and "Bash" in args[args.index("--disallowedTools"):]
    streamed = [False]
    A.claude_event(run, {"type": "system", "subtype": "init", "session_id": "S", "model": "claude-opus-5-5"}, streamed)
    A.claude_event(run, {"type": "stream_event", "event": {"type": "content_block_delta",
                                                           "delta": {"type": "text_delta", "text": "Hi"}}}, streamed)
    A.claude_event(run, {"type": "assistant", "message": {"content": [{"type": "text", "text": "Hi"}]}}, streamed)
    assert "".join(run.answer) == "Hi" and run.thread.state["claude_session"] == "S"
    assert "--resume" in A.claude_args(run, ["claude"], "again", "http://x")
    with pytest.raises(RuntimeError, match="boom"):
        A.claude_event(run, {"type": "result", "is_error": True, "result": "boom"}, streamed)


def test_codex_command_and_events(home):
    run = _run(home)
    args = A.codex_args(run, ["codex"], "hello", "http://127.0.0.1:1/api", Path("/tmp"))
    assert args[1] == "exec" and "--json" in args and "read-only" in args
    assert any(a.startswith("mcp_servers.vixana.env={") and run.token in a for a in args)
    A.codex_event(run, {"type": "thread.started", "thread_id": "T"})
    A.codex_event(run, {"type": "item.completed", "item": {"type": "agent_message", "text": "Done"}})
    assert run.thread.state["codex_session"] == "T" and "Done" in "".join(run.answer)
    assert A.codex_args(run, ["codex"], "again", "http://x", Path("/tmp"))[-3:-1] == ["resume", "T"]
    with pytest.raises(RuntimeError, match="quota"):
        A.codex_event(run, {"type": "turn.failed", "error": {"message": "quota"}})
    with pytest.raises(RuntimeError, match="^Codex failed$"):
        A.codex_event(run, {"type": "error"})  # no message: never "None"
    assert "codex login" in A.sign_in_hint("Codex", "codex login", "error_code: refresh_token_invalidated")


def test_child_environment_drops_session_markers(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("PYTHONHOME", "/x")
    env = A.child_env()
    assert "CLAUDECODE" not in env and "PYTHONHOME" not in env


# ------------------------------------------------------------------------------------------------ MCP server
def test_mcp_server_answers_the_protocol(monkeypatch):
    from backend.assistant import mcp_server as M

    monkeypatch.setattr(M, "_backend", lambda path, body=None, timeout=30: {
        "instructions": {"text": "hi"}, "tools": {"tools": [{"name": "x", "inputSchema": {}}]},
        "call": {"ok": False, "text": "nope"}}[path])
    assert M.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
                    )["result"]["protocolVersion"] == "2025-03-26"
    assert M.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert M.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"][0]["name"] == "x"
    out = M.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "x"}})["result"]
    assert out == {"content": [{"type": "text", "text": "nope"}], "isError": True}
    assert M.handle({"jsonrpc": "2.0", "id": 4, "method": "nope"})["error"]["code"] == -32601


# ------------------------------------------------------------------------------------------------ whole chat
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live_app(home, monkeypatch):
    """The assistant API on a real port (Vixana's MCP server calls back over HTTP), auth off."""
    import uvicorn
    from fastapi import FastAPI

    from backend import auth
    from backend.assistant.router import build_assistant_router

    monkeypatch.setenv("VIXANA_AUTH_MODE", "off")
    auth.reset()
    app = FastAPI()
    auth.install(app)
    service = Automations(home / "studio", home / "outputs")
    service.store.save("local", {"id": "wchat", "name": "Chat test", "active": False, "secret": "s", "edges": [],
                                 "nodes": [{"id": "t", "type": "trigger.manual", "name": "t", "x": 0, "y": 0,
                                            "params": {}}]})
    pool = KernelPool()
    router, runs = build_assistant_router(home / "studio", home / "outputs", pool, service)
    app.include_router(router, prefix="/api")
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/api", runs
    server.should_exit = True
    thread.join(5)
    auth.reset()


def test_a_whole_chat_with_an_acp_agent_using_the_mcp_bridge(live_app):
    import httpx

    base, runs = live_app
    data = P.settings()
    data["acp_agents"] = [{"name": "Fake", "command": sys.executable, "args": [str(FIXTURES / "fake_acp_agent.py")]}]
    P.save_settings(data)
    with httpx.Client(base_url=base, timeout=30) as client:
        agents = client.get("/studio/assistant/agents").json()["agents"]
        assert any(a["id"] == "acp:Fake" and a["available"] for a in agents)
        started = client.post("/studio/assistant/chat", json={"kind": "automation", "target": "wchat",
                                                              "agent": "acp:Fake", "mode": "ask", "text": "Look"}).json()
        seen = []
        with client.stream("GET", f"/studio/assistant/runs/{started['run_id']}/events") as response:
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue
                event = json.loads(line[5:])
                seen.append(event)
                if event["type"] == "approval":  # the agent's own file edit: the user says no
                    client.post(f"/studio/assistant/runs/{started['run_id']}/approvals/{event['id']}",
                                json={"decision": "deny"})
                if event["type"] == "done":
                    break
        answer = "".join(e.get("delta", "") for e in seen if e["type"] == "text")
        assert "first=automation_overview" in answer and "error=False" in answer and "permission=no" in answer
        tool = [e for e in seen if e["type"] == "tool" and e["state"] == "done"]
        assert tool and tool[0]["name"] == "automation_overview" and "Chat test" in tool[0]["result"]
        assert seen[-1] == {**seen[-1], "type": "done", "status": "ok"}
        thread = client.get(f"/studio/assistant/threads/automation/{started['thread_id']}",
                            params={"target": "wchat"}).json()
        assert [m["role"] for m in thread["messages"]] == ["user", "assistant"] and thread["agent_models"] == ["fake-1"]
        # the MCP endpoints refuse a finished chat's token
        assert client.get("/studio/assistant/mcp/tools", headers={"X-Vixana-Assistant-Token": "x"}).status_code == 403


def test_chat_refuses_unknown_agents_and_missing_keys(live_app):
    import httpx

    base, _ = live_app
    with httpx.Client(base_url=base) as client:
        body = {"kind": "automation", "target": "wchat", "mode": "ask", "text": "hi"}
        assert client.post("/studio/assistant/chat", json={**body, "agent": "nope"}).status_code == 422
        assert "key" in client.post("/studio/assistant/chat", json={**body, "agent": "api:openrouter"}).json()["detail"]
        assert client.post("/studio/assistant/chat", json={**body, "target": "wnone", "agent": "api:ollama"}
                           ).status_code == 404


# ------------------------------------------------------------------------------------------------ agent setup
def test_installers_are_the_vendors_own():
    from backend.assistant import setup as SU

    posix = {a: " ".join(SU.INSTALL[a]["posix"]) for a in SU.INSTALL}
    assert "https://claude.ai/install.sh" in posix["claude-code"]
    assert "https://chatgpt.com/codex/install.sh" in posix["codex"]
    assert "https://antigravity.google/cli/install.sh" in posix["antigravity"]
    assert SU.INSTALL["opencode"]["windows"] is None


def test_a_sign_in_job_shows_links_and_takes_a_code(home):
    from backend.assistant import setup as SU

    async def scenario():
        job = SU.SetupJob("codex", "login")
        script = "import sys; print('Open https://auth.example.com/device?x=1 to sign in'); " \
                 "code = sys.stdin.readline().strip(); print('got', len(code)); sys.exit(0 if code == '1234' else 3)"
        task = asyncio.create_task(SU._stream(job, [sys.executable, "-c", script], "Signed in."))
        while not job.urls:
            await asyncio.sleep(0.05)
        assert job.urls == ["https://auth.example.com/device?x=1"]
        await job.send("1234")
        await task
        return job

    job = run_async(scenario())
    assert job.status == "ok" and "got 4" in job.lines and "1234" not in " ".join(job.lines[1:])  # [0] is the command


def test_status_of_a_missing_program(home, monkeypatch):
    from backend.assistant import setup as SU

    monkeypatch.setattr(SU, "_cli", lambda command: None)
    assert run_async(SU.status("codex")) == {"installed": False, "signed_in": False, "detail": "Not installed"}
    with pytest.raises(KeyError):
        run_async(SU.status("nope"))
