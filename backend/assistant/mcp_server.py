"""Vixana's MCP server: gives an agent program (Claude Code, Codex, Antigravity, OpenCode, Cursor, …) the assistant's
tools for one notebook or automation.

    python -m backend.assistant.mcp_server

It speaks MCP over stdio (newline-delimited JSON-RPC 2.0: ``initialize``, ``tools/list``, ``tools/call``, ``ping``)
and forwards every call to the running Vixana backend, which shows it in the assistant panel, asks the user when the
tool runs code, and runs it. It needs two environment variables, set by Vixana when it starts the agent (or copied
from Settings › AI agents for an agent you run yourself):

- ``VIXANA_ASSISTANT_URL``   the backend's address, e.g. ``http://127.0.0.1:47321/api``
- ``VIXANA_ASSISTANT_TOKEN`` the token for one chat (or for an external connection)

Only the standard library is used, so it starts in a fraction of a second in any Python 3.10+.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

PROTOCOL = "2025-06-18"
CALL_TIMEOUT = 3600  # a tool may wait for the user's Approve, or run a long cell


def _backend(path: str, body: dict[str, Any] | None = None, timeout: float = 30) -> Any:
    url = os.environ["VIXANA_ASSISTANT_URL"].rstrip("/") + "/studio/assistant/mcp/" + path
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method="POST" if data else "GET", headers={
        "Content-Type": "application/json", "X-Vixana-Assistant-Token": os.environ.get("VIXANA_ASSISTANT_TOKEN", "")})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode() or "null")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:500]
        raise RuntimeError(f"Vixana answered {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Vixana is not reachable ({exc.reason}); is the app open?") from exc


def handle(message: dict[str, Any]) -> dict[str, Any] | None:
    method, mid = message.get("method"), message.get("id")
    if mid is None:  # a notification (initialized, cancelled, …): nothing to answer
        return None
    try:
        if method == "initialize":
            asked = (message.get("params") or {}).get("protocolVersion") or PROTOCOL
            result: Any = {"protocolVersion": asked, "capabilities": {"tools": {"listChanged": False}},
                           "serverInfo": {"name": "vixana", "title": "Vixana", "version": "6.4"},
                           "instructions": _backend("instructions").get("text", "")}
        elif method == "tools/list":
            result = {"tools": _backend("tools")["tools"]}
        elif method == "tools/call":
            params = message.get("params") or {}
            out = _backend("call", {"name": params.get("name"), "arguments": params.get("arguments") or {}},
                           timeout=CALL_TIMEOUT)
            result = {"content": [{"type": "text", "text": out.get("text", "")}], "isError": not out.get("ok", False)}
        elif method == "ping":
            result = {}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}}
    except Exception as exc:  # noqa: BLE001 - every failure goes back to the agent as text
        if method == "tools/call":
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": f"Error: {exc}"}],
                                                             "isError": True}}
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(exc)}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        replies = [handle(m) for m in message] if isinstance(message, list) else [handle(message)]
        for reply in replies:
            if reply is not None:
                sys.stdout.write(json.dumps(reply) + "\n")
                sys.stdout.flush()


if __name__ == "__main__":
    main()
