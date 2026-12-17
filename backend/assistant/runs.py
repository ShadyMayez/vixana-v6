"""A chat turn in progress, its events, approvals and the saved conversation (thread).

Every agent goes through ``ChatRun.use_tool``: the built-in loop calls it directly, and agent programs reach it
through Vixana's MCP server (which posts to the backend with this run's token). So tool events and approvals look the
same in the panel whichever agent works.

Events (what the panel draws), in order, each with a ``seq``:

    {"type": "text", "delta"}                 the agent's answer, streamed
    {"type": "thinking", "delta"}             a reasoning summary, streamed (when the agent shares one)
    {"type": "tool", "id", "name", "title", "input", "risk", "state": "running|waiting|done|error|denied",
     "result"?, "changed"?}                   one tool call; the same id is sent again as it changes
    {"type": "approval", "id", "name", "title", "input"}   waiting for Approve / Deny
    {"type": "info", "text"}                  a line about the agent itself (started, model, session)
    {"type": "error", "text"}
    {"type": "done", "status": "ok|error|cancelled"}
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import time
import uuid
from pathlib import Path
from typing import Any

from .tools import RUN, TOOLS, ToolContext, ToolError, call_tool

THREAD_KEEP_MESSAGES = 400
# what an approval asks, in the present tense (tool titles describe what was done)
ASK = {
    "run_cells": lambda a: f"Run {len(a.get('cell_ids') or [])} cell(s) in this notebook",
    "run_notebook_cells": lambda a: f"Run {len(a.get('cell_ids') or [])} cell(s) in {a.get('path')}",
    "inspect": lambda a: "Run a piece of code in the notebook's Python",
    "predict_with_model": lambda a: f"Run predictions with model {a.get('model_id')}",
    "test_run": lambda a: "Test-run the automation (it reads and writes files and calls URLs as set up)",
    "run_command": lambda a: f"Run in the project: {str(a.get('command', ''))[:300]}",
    "add_dataset_from_url": lambda a: f"Download data into your library from {a.get('url')}" + (f" ({a['why']})" if a.get("why") else ""),
    "start_experiment": lambda a: f"Start an experiment on {a.get('dataset')} to predict {a.get('target')}, up to {a.get('minutes') or 5} min",
    "delete_file": lambda a: f"Delete {a.get('path')}",
    "set_active": lambda a: "Switch the automation on" if a.get("on") else "Switch the automation off",
    "deploy_repository": lambda a: f"Deploy {a.get('repo')} ({a.get('branch') or 'main'}) via Coolify",
    "redeploy_application": lambda a: f"Redeploy Coolify application {a.get('app_uuid')}",
}


class ChatRun:
    def __init__(self, ctx: ToolContext, thread: "Thread", agent: str, model: str, mode: str) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.ctx, self.thread, self.agent, self.model, self.mode = ctx, thread, agent, model, mode
        ctx.run = self
        ctx.agent = agent  # Data Center buckets can be limited to some agents (backend/library/datacenter.py)
        self.token = secrets.token_urlsafe(32)  # for Vixana's MCP server, valid for this run only
        self.events: list[dict[str, Any]] = []
        self.changed = asyncio.Event()
        self.status = "running"
        self.task: asyncio.Task | None = None
        self.proc: Any = None  # an agent program's process, so Stop can end it
        self.approvals: dict[str, asyncio.Future] = {}
        self.always: set[str] = set()  # tools the user allowed for the rest of this chat
        self.answer: list[str] = []
        self.tool_log: list[dict[str, Any]] = []
        self.started = time.time()

    # ---------------------------------------------------------------- events
    def emit(self, event: dict[str, Any]) -> None:
        event = {**event, "seq": len(self.events)}
        self.events.append(event)
        if event["type"] == "text":
            self.answer.append(event["delta"])
        self.changed.set()
        self.changed = asyncio.Event()

    async def wait_events(self, after: int, timeout: float = 25.0) -> list[dict[str, Any]]:
        if len(self.events) <= after and self.status == "running":
            waiter = self.changed
            try:
                await asyncio.wait_for(waiter.wait(), timeout)
            except asyncio.TimeoutError:
                pass
        return self.events[after:]

    # ---------------------------------------------------------------- tools and approvals
    async def use_tool(self, name: str, args: Any, call_id: str | None = None, role: str = "") -> tuple[bool, str]:
        """Run one Vixana tool for the agent: show it, ask when needed, run it, show the result."""
        call_id = call_id or uuid.uuid4().hex[:10]
        tool = TOOLS.get(name)
        safe_args = args if isinstance(args, dict) else {}
        title = tool.title(safe_args) if tool else name
        if role:  # a role agent's step: say whose
            title = f"[{role}] {title}"
        base = {"type": "tool", "id": call_id, "name": name, "title": title or name,
                "input": safe_args, "risk": tool.risk if tool else "read"}
        question = ASK[name](safe_args) if name in ASK else base["title"]
        if tool is not None and tool.risk == RUN and not await self.approve(call_id, name, question, safe_args):
            self.emit({**base, "state": "denied"})
            self.tool_log.append({"name": name, "title": base["title"], "state": "denied"})
            return False, "The user declined this. Do not retry it unchanged; explain or try another way."
        self.emit({**base, "state": "running"})
        try:
            text = await call_tool(self.ctx, name, args)
            ok = True
        except ToolError as exc:
            text, ok = f"Error: {exc}", False
        except Exception as exc:  # noqa: BLE001 - keep the chat alive and tell the model
            text, ok = f"Error: {type(exc).__name__}: {exc}", False
        changed = tool is not None and tool.risk != "read" and ok
        self.emit({**base, "state": "done" if ok else "error", "result": text[:4000], "changed": changed})
        self.tool_log.append({"name": name, "title": base["title"], "state": "done" if ok else "error"})
        return ok, text

    async def approve(self, call_id: str, name: str, title: str, args: dict[str, Any]) -> bool:
        if self.mode == "auto" or name in self.always:
            return True
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self.approvals[call_id] = future
        self.emit({"type": "approval", "id": call_id, "name": name, "title": title, "input": args})
        try:
            decision = await future
        finally:
            self.approvals.pop(call_id, None)
        if decision == "always":  # Vixana's run tools: all of them for the rest of the chat; an agent's own: that one
            self.always.update({t.name for t in TOOLS.values() if t.risk == RUN} if name in TOOLS else {name})
        return decision in ("allow", "always")

    def decide(self, call_id: str, decision: str) -> bool:
        future = self.approvals.get(call_id)
        if future is None or future.done():
            return False
        future.set_result(decision)
        self.emit({"type": "decision", "id": call_id, "decision": decision})
        return True

    # ---------------------------------------------------------------- end
    def finish(self, status: str, error: str | None = None) -> None:
        if self.status != "running":
            return
        if error:
            self.emit({"type": "error", "text": error})
        for future in self.approvals.values():
            if not future.done():
                future.set_result("deny")
        self.status = status
        self.emit({"type": "done", "status": status})
        self.thread.add_assistant("".join(self.answer), self.tool_log, status, error)
        self.thread.save()

    async def cancel(self) -> None:
        if self.proc is not None and self.proc.returncode is None:
            try:
                self.proc.terminate()
            except ProcessLookupError:
                pass
        if self.task is not None and not self.task.done():
            self.task.cancel()
        self.finish("cancelled")


class Thread:
    """One conversation about one notebook or automation, kept on disk."""

    def __init__(self, path: Path, data: dict[str, Any]) -> None:
        self.path, self.data = path, data

    @classmethod
    def open(cls, root: Path, user: str, kind: str, target: str, thread_id: str | None) -> "Thread":
        folder = root / re.sub(r"[^\w\-]", "_", user) / kind
        folder.mkdir(parents=True, exist_ok=True)
        if thread_id:
            if not re.fullmatch(r"[a-f0-9]{12}", thread_id):
                raise KeyError(thread_id)
            path = folder / f"{thread_id}.json"
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise KeyError(thread_id) from exc
            if data.get("target") != target:
                raise KeyError(thread_id)
            return cls(path, data)
        tid = uuid.uuid4().hex[:12]
        return cls(folder / f"{tid}.json", {"id": tid, "kind": kind, "target": target, "created": time.time(),
                                            "messages": [], "state": {}})

    @staticmethod
    def listing(root: Path, user: str, kind: str, target: str) -> list[dict[str, Any]]:
        folder = root / re.sub(r"[^\w\-]", "_", user) / kind
        out = []
        for p in folder.glob("*.json") if folder.exists() else []:
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if d.get("target") != target:
                continue
            first = next((m["text"] for m in d.get("messages", []) if m.get("role") == "user"), "")
            out.append({"id": d["id"], "title": first[:80] or "New chat", "updated": d.get("updated", d["created"]),
                        "agent": d.get("agent"), "messages": len(d.get("messages", []))})
        return sorted(out, key=lambda t: -t["updated"])

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def state(self) -> dict[str, Any]:
        return self.data.setdefault("state", {})

    def add_user(self, text: str, agent: str, model: str) -> None:
        self.data["agent"], self.data["model"] = agent, model
        self.data["messages"].append({"role": "user", "text": text, "at": time.time()})

    def add_assistant(self, text: str, tools: list[dict[str, Any]], status: str, error: str | None) -> None:
        self.data["messages"].append({"role": "assistant", "text": text, "tools": tools, "status": status,
                                      "error": error, "at": time.time()})
        self.data["messages"] = self.data["messages"][-THREAD_KEEP_MESSAGES:]

    def save(self) -> None:
        self.data["updated"] = time.time()
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, default=str), encoding="utf-8")
        os.replace(tmp, self.path)
