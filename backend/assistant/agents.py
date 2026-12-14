"""Agent programs on this computer, run by Vixana with its tools attached through Vixana's MCP server.

- **Claude Code** (``claude -p … --output-format stream-json``), with ``--mcp-config`` and ``--strict-mcp-config``;
  only Vixana's tools and reading files are allowed, its own shell and file editing are not.
- **Codex** (``codex exec --json``), with the MCP server set through ``-c mcp_servers.vixana…``, in its read-only
  sandbox.
- **ACP agents** (Agent Client Protocol, as in Zed): Antigravity (``agy acp``), OpenCode (``opencode acp``), or any
  ACP command. Vixana is the client: it opens (or reloads) a session with its MCP server, sends the prompt, streams
  the agent's messages, and answers the agent's permission requests through the assistant panel.

Each program uses its own sign-in. The session id each one returns is kept in the thread, so the next message
continues the same conversation.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from .prompts import PROMPTS
from . import providers
from .providers import agent_command
from .runs import ChatRun
from .tools import TOOLS

APP_ROOT = Path(__file__).resolve().parents[2]
STREAM_LIMIT = 16 * 1024 * 1024  # one JSON line from an agent can be large (a whole file it read)


def child_env() -> dict[str, str]:
    """The environment for an agent program: ours, minus what would confuse it (an AppImage's Python paths, and a
    surrounding Claude Code session's markers, which make ``claude`` refuse to start)."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CLAUDECODE", "CLAUDE_CODE_", "VIXANA_ASSISTANT_")) and k not in ("PYTHONHOME",)}
    env.pop("PYTHONPATH", None)
    if providers.unreachable_claude_server():  # a dead local proxy must not shadow the signed-in account
        env.pop("ANTHROPIC_BASE_URL", None)
        env.pop("ANTHROPIC_AUTH_TOKEN", None)
    return env


def mcp_env(run: ChatRun, base_url: str) -> dict[str, str]:
    return {"VIXANA_ASSISTANT_URL": base_url, "VIXANA_ASSISTANT_TOKEN": run.token, "PYTHONPATH": str(APP_ROOT)}


def mcp_command() -> list[str]:
    return [sys.executable, "-m", "backend.assistant.mcp_server"]


def work_dir(run: ChatRun) -> Path:
    if run.ctx.kind in ("code", "studio") and run.ctx.workspace is not None:
        return Path(run.ctx.workspace)
    if run.ctx.kind == "notebook" and run.ctx.notebook is not None:
        return run.ctx.notebook.path.parent
    return run.ctx.automations.store.files_dir(run.ctx.user)


def first_prompt(run: ChatRun, text: str, resumed: bool) -> str:
    if resumed:
        return text
    if run.ctx.kind == "studio":
        ws = f"Attached project folder: {run.ctx.workspace}." if run.ctx.workspace else "No project folder is attached yet."
        return (f"{PROMPTS['studio']}\n\n{ws} Use the tools of the MCP server named 'vixana' to inspect and work across "
                f"experiments, datasets, models, notebooks, automations, code, GitHub, and Deploy.\n\nThe user's request:\n{text}")
    note = (f"You work on the notebook {run.ctx.target}" if run.ctx.kind == "notebook"
            else f"You work in the project folder {run.ctx.target}" if run.ctx.kind == "code"
            else f"You work on the automation {run.ctx.target}")
    if run.ctx.kind == "code":
        return (f"{PROMPTS['code']}\n\n{note}. Use your own file and shell tools there; the MCP server named "
                f"'vixana' offers the same tools if you want them.\n\nThe user's request:\n{text}")
    return (f"{PROMPTS[run.ctx.kind]}\n\n{note} through the tools of the MCP server named 'vixana' (they show "
            "your work to the user live). Change the notebook or automation only with those tools, never by editing "
            f"its file.\n\nThe user's request:\n{text}")


def is_vixana_tool(title: str) -> bool:
    title = (title or "").lower()
    return "vixana" in title or any(name in title for name in TOOLS)


async def _spawn(run: ChatRun, argv: list[str], cwd: Path, stdin: bool = False) -> asyncio.subprocess.Process:
    proc = await asyncio.create_subprocess_exec(
        *argv, cwd=str(cwd), env=child_env(), limit=STREAM_LIMIT,
        stdin=asyncio.subprocess.PIPE if stdin else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    run.proc = proc
    return proc


async def _tail(stream: Any, keep: list[str]) -> None:
    async for line in stream:
        keep.append(line.decode(errors="replace"))
        del keep[:-40]


async def run_agent(run: ChatRun, agent_id: str, text: str, base_url: str) -> None:
    spec, argv = agent_command(agent_id)
    if spec["kind"] == "claude":
        await _claude(run, argv, text, base_url)
    elif spec["kind"] == "codex":
        await _codex(run, argv, text, base_url)
    else:
        await _acp(run, spec, argv, text, base_url)


# ------------------------------------------------------------------------------------------------ Claude Code
def claude_args(run: ChatRun, argv: list[str], text: str, base_url: str) -> list[str]:
    config = {"mcpServers": {"vixana": {"command": mcp_command()[0], "args": mcp_command()[1:],
                                        "env": mcp_env(run, base_url)}}}
    session = run.thread.state.get("claude_session")
    args = [*argv, "-p", first_prompt(run, text, bool(session)), "--output-format", "stream-json", "--verbose",
            "--include-partial-messages", "--mcp-config", json.dumps(config), "--strict-mcp-config",
            "--allowedTools", "mcp__vixana", "Read", "Grep", "Glob",
            "--disallowedTools", "Bash", "Edit", "Write", "NotebookEdit", "MultiEdit", "WebFetch"]
    if run.model:
        args += ["--model", run.model]
    if session:
        args += ["--resume", session]
    return args


def claude_event(run: ChatRun, line: dict[str, Any], streamed: list[bool]) -> None:
    kind = line.get("type")
    if kind == "system" and line.get("subtype") == "init":
        run.thread.state["claude_session"] = line.get("session_id")
        run.emit({"type": "info", "text": f"Claude Code · {line.get('model', '')}".strip(" ·")})
    elif kind == "stream_event":
        event = line.get("event") or {}
        delta = event.get("delta") or {}
        if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
            streamed[0] = True
            run.emit({"type": "text", "delta": delta.get("text", "")})
        elif event.get("type") == "content_block_delta" and delta.get("type") == "thinking_delta":
            run.emit({"type": "thinking", "delta": delta.get("thinking", "")})
    elif kind == "assistant":
        for block in (line.get("message") or {}).get("content") or []:
            if block.get("type") == "text" and not streamed[0]:
                run.emit({"type": "text", "delta": block.get("text", "")})
            elif block.get("type") == "tool_use" and not str(block.get("name", "")).startswith("mcp__vixana"):
                run.emit({"type": "info", "text": f"Claude Code used {block.get('name')}"})
        streamed[0] = False
    elif kind == "result":
        if line.get("session_id"):
            run.thread.state["claude_session"] = line["session_id"]
        if line.get("is_error"):
            text = str(line.get("result") or line.get("subtype") or "Claude Code failed")
            if any(k in text for k in ("ECONNREFUSED", "Connection refused", "Not logged in", "/login")):
                text += (" — Claude Code could not reach its model. Check that `claude -p \"hello\"` works in a terminal "
                         "(its settings may point to a proxy that is not running, or it needs `claude /login`).")
            raise RuntimeError(text)


async def _claude(run: ChatRun, argv: list[str], text: str, base_url: str) -> None:
    proc = await _spawn(run, claude_args(run, argv, text, base_url), work_dir(run))
    errors: list[str] = []
    tail = asyncio.create_task(_tail(proc.stderr, errors))
    streamed = [False]
    async for raw in proc.stdout:
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        claude_event(run, line, streamed)
    code = await proc.wait()
    await tail
    if code != 0 and run.status == "running":
        raise RuntimeError(f"Claude Code stopped ({code}): {''.join(errors)[-600:].strip()}")


# ------------------------------------------------------------------------------------------------ Codex
def codex_args(run: ChatRun, argv: list[str], text: str, base_url: str, cwd: Path) -> list[str]:
    env = ", ".join(f'{k}={json.dumps(v)}' for k, v in mcp_env(run, base_url).items())
    session = run.thread.state.get("codex_session")
    args = [*argv, "exec", "--json", "--skip-git-repo-check", "-s", "read-only", "-C", str(cwd),
            "-c", f"mcp_servers.vixana.command={json.dumps(mcp_command()[0])}",
            "-c", f"mcp_servers.vixana.args={json.dumps(mcp_command()[1:])}",
            "-c", f"mcp_servers.vixana.env={{{env}}}",
            "-c", "mcp_servers.vixana.tool_timeout_sec=3600",
            "-c", 'approval_policy="never"']
    if run.model:
        args += ["-m", run.model]
    prompt = first_prompt(run, text, bool(session))
    return [*args, "resume", session, prompt] if session else [*args, prompt]


def codex_event(run: ChatRun, line: dict[str, Any]) -> None:
    kind = line.get("type")
    if kind == "thread.started":
        run.thread.state["codex_session"] = line.get("thread_id")
        run.emit({"type": "info", "text": "Codex"})
    elif kind in ("item.completed",):
        item = line.get("item") or {}
        itype = item.get("type") or item.get("item_type")
        if itype in ("agent_message", "assistant_message"):
            run.emit({"type": "text", "delta": (item.get("text") or "") + "\n"})
        elif itype == "reasoning":
            run.emit({"type": "thinking", "delta": (item.get("text") or "") + "\n"})
        elif itype == "command_execution":
            run.emit({"type": "info", "text": f"Codex ran {str(item.get('command', ''))[:120]}"})
        elif itype == "error":
            run.emit({"type": "info", "text": f"Codex: {item.get('message', '')}"})
    elif kind in ("turn.failed", "error"):
        err = line.get("error")
        message = (err.get("message") if isinstance(err, dict) else err) or line.get("message") or "Codex failed"
        raise RuntimeError(str(message))


SIGN_IN_HINTS = ("/login", "refresh_token_invalidated", "log in again", "Please log out and sign in again", "token_revoke",
                 "Not logged in", "not logged in")


def sign_in_hint(label: str, command: str, text: str) -> str | None:
    if any(h in text for h in SIGN_IN_HINTS):
        return (f"{label} needs you to sign in: press Sign in under Settings › AI agents (or run `{command}` in a "
                "terminal), then send your message again.")
    return None


async def _codex(run: ChatRun, argv: list[str], text: str, base_url: str) -> None:
    cwd = work_dir(run)
    for extra in ([], ["--ignore-user-config"]):  # the second try: without a model the account cannot use
        args = codex_args(run, argv, text, base_url, cwd)
        args[args.index("exec") + 1:args.index("exec") + 1] = extra
        proc = await _spawn(run, args, cwd)
        errors: list[str] = []
        tail = asyncio.create_task(_tail(proc.stderr, errors))
        try:
            async for raw in proc.stdout:
                try:
                    line = json.loads(raw)
                except ValueError:
                    continue
                codex_event(run, line)
            code = await proc.wait()
        except RuntimeError as exc:
            await proc.wait()
            await tail
            said = "".join(errors) + str(exc)
            if not extra and not run.model and providers.codex_model_refused(said):
                run.thread.state.pop("codex_session", None)
                continue
            raise RuntimeError(sign_in_hint("Codex", "codex login", said) or str(exc)) from exc
        await tail
        if code != 0 and run.status == "running":
            stderr = "".join(errors)
            raise RuntimeError(sign_in_hint("Codex", "codex login", stderr)
                               or f"Codex stopped ({code}): {stderr[-600:].strip()}")
        return


# ------------------------------------------------------------------------------------------------ ACP
class AcpClient:
    """The client side of the Agent Client Protocol (JSON-RPC 2.0, one message per line, over the agent's stdio)."""

    def __init__(self, proc: asyncio.subprocess.Process, on_update: Any, on_request: Any) -> None:
        self.proc, self.on_update, self.on_request = proc, on_update, on_request
        self.pending: dict[int, asyncio.Future] = {}
        self.next_id = 0
        self.reader = asyncio.create_task(self._read())

    async def _write(self, message: dict[str, Any]) -> None:
        self.proc.stdin.write((json.dumps(message) + "\n").encode())
        await self.proc.stdin.drain()

    async def request(self, method: str, params: dict[str, Any]) -> Any:
        self.next_id += 1
        mid = self.next_id
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self.pending[mid] = future
        await self._write({"jsonrpc": "2.0", "id": mid, "method": method, "params": params})
        return await future

    async def notify(self, method: str, params: dict[str, Any]) -> None:
        await self._write({"jsonrpc": "2.0", "method": method, "params": params})

    async def _read(self) -> None:
        try:
            async for raw in self.proc.stdout:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if "method" in msg and "id" in msg:  # the agent asks us something
                    asyncio.create_task(self._answer(msg))
                elif "method" in msg:
                    await self.on_update(msg)
                elif msg.get("id") in self.pending:
                    future = self.pending.pop(msg["id"])
                    if not future.done():
                        if "error" in msg:
                            future.set_exception(RuntimeError(str(msg["error"].get("message", msg["error"]))))
                        else:
                            future.set_result(msg.get("result"))
        finally:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(RuntimeError("the agent stopped"))

    async def _answer(self, msg: dict[str, Any]) -> None:
        try:
            result = await self.on_request(msg["method"], msg.get("params") or {})
            await self._write({"jsonrpc": "2.0", "id": msg["id"], "result": result})
        except Exception as exc:  # noqa: BLE001 - tell the agent, keep going
            await self._write({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32603, "message": str(exc)}})


def acp_update(run: ChatRun, update: dict[str, Any], tools: dict[str, str]) -> None:
    kind = update.get("sessionUpdate")
    content = update.get("content") or {}
    if kind == "agent_message_chunk" and content.get("type") == "text":
        run.emit({"type": "text", "delta": content.get("text", "")})
    elif kind == "agent_thought_chunk" and content.get("type") == "text":
        run.emit({"type": "thinking", "delta": content.get("text", "")})
    elif kind == "tool_call":
        title = update.get("title") or update.get("kind") or "a tool"
        tools[update.get("toolCallId", "")] = title
        if not is_vixana_tool(title):
            run.emit({"type": "info", "text": f"The agent: {title}"})
    elif kind == "plan":
        steps = [e.get("content", "") for e in update.get("entries") or []]
        if steps:
            run.emit({"type": "info", "text": "Plan: " + " · ".join(steps[:8])})


async def _acp(run: ChatRun, spec: dict[str, Any], argv: list[str], text: str, base_url: str) -> None:
    cwd = work_dir(run)
    proc = await _spawn(run, argv, cwd, stdin=True)
    errors: list[str] = []
    tail = asyncio.create_task(_tail(proc.stderr, errors))
    tools: dict[str, str] = {}
    loading = [False]

    async def on_update(msg: dict[str, Any]) -> None:
        if msg.get("method") == "session/update" and not loading[0]:
            acp_update(run, (msg.get("params") or {}).get("update") or {}, tools)

    async def on_request(method: str, params: dict[str, Any]) -> Any:
        if method != "session/request_permission":
            raise RuntimeError(f"Vixana does not offer {method}")
        call = params.get("toolCall") or {}
        title = call.get("title") or tools.get(call.get("toolCallId", ""), "a tool")
        options = params.get("options") or []
        allow = next((o for o in options if o.get("kind") == "allow_once"), None) or next(
            (o for o in options if str(o.get("kind", "")).startswith("allow")), None)
        reject = next((o for o in options if str(o.get("kind", "")).startswith("reject")), None)
        if is_vixana_tool(title):  # Vixana's own tool: it asks the user itself when it runs code
            ok = True
        else:
            ok = await run.approve(call.get("toolCallId") or title, "agent_tool", f"{spec['label']}: {title}",
                                   call.get("rawInput") if isinstance(call.get("rawInput"), dict) else {})
        chosen = allow if ok else reject
        if chosen is None:
            return {"outcome": {"outcome": "cancelled"}}
        return {"outcome": {"outcome": "selected", "optionId": chosen["optionId"]}}

    client = AcpClient(proc, on_update, on_request)
    try:
        init = await asyncio.wait_for(client.request("initialize", {
            "protocolVersion": 1, "clientInfo": {"name": "vixana", "title": "Vixana", "version": "6.4"},
            "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}}), 60)
        caps = (init or {}).get("agentCapabilities") or {}
        servers = [{"name": "vixana", "command": mcp_command()[0], "args": mcp_command()[1:],
                    "env": [{"name": k, "value": v} for k, v in mcp_env(run, base_url).items()]}]
        session = run.thread.state.get("acp_session", {}).get(spec["label"])
        resumed = False
        if session and caps.get("loadSession"):
            loading[0] = True
            try:
                await client.request("session/load", {"sessionId": session, "cwd": str(cwd), "mcpServers": servers})
                resumed = True
            except RuntimeError:
                session = None
            finally:
                loading[0] = False
        if not resumed:
            created = await client.request("session/new", {"cwd": str(cwd), "mcpServers": servers})
            session = created["sessionId"]
            models = ((created.get("models") or {}).get("availableModels") or [])
            run.thread.state["acp_models"] = [m.get("modelId") for m in models][:60]
        run.thread.state.setdefault("acp_session", {})[spec["label"]] = session
        if run.model:
            try:
                await client.request("session/set_model", {"sessionId": session, "modelId": run.model})
            except RuntimeError as exc:
                run.emit({"type": "info", "text": f"Model not changed: {exc}"})
        run.emit({"type": "info", "text": f"{spec['label']}{' · ' + run.model if run.model else ''}"})
        result = await client.request("session/prompt", {"sessionId": session, "prompt": [
            {"type": "text", "text": first_prompt(run, text, resumed)}]})
        reason = (result or {}).get("stopReason")
        if reason not in (None, "end_turn", "max_turn_requests", "cancelled"):
            run.emit({"type": "info", "text": f"The agent stopped: {reason}"})
    except RuntimeError as exc:
        raise RuntimeError(f"{spec['label']}: {exc}. {''.join(errors)[-400:].strip()}") from exc
    finally:
        client.reader.cancel()
        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except asyncio.TimeoutError:
                proc.kill()
        tail.cancel()
