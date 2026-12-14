"""A tiny ACP agent for tests: on each prompt it starts the MCP servers Vixana gave it, lists their tools, calls the
first one, asks Vixana for permission to "edit a file", and answers with what it saw. Standard library only."""

import json
import subprocess
import sys

servers = []
pending = {}


def send(message):
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def read():
    line = sys.stdin.readline()
    return json.loads(line) if line.strip() else None


def mcp_call(server, calls):
    env = {item["name"]: item["value"] for item in server.get("env", [])}
    import os
    proc = subprocess.Popen([server["command"], *server["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, env={**os.environ, **env})
    out = []
    for i, (method, params) in enumerate(calls, 1):
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n")
        proc.stdin.flush()
        out.append(json.loads(proc.stdout.readline()))
    proc.stdin.close()
    proc.wait(timeout=10)
    return out


while True:
    msg = read()
    if msg is None:
        break
    method, mid = msg.get("method"), msg.get("id")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": 1, "agentCapabilities": {"loadSession": False},
                                                       "agentInfo": {"name": "fake"}}})
    elif method == "session/new":
        servers = msg["params"]["mcpServers"]
        send({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "s1", "models": {"availableModels": [
            {"modelId": "fake-1", "name": "Fake 1"}]}}})
    elif method == "session/prompt":
        replies = mcp_call(servers[0], [("initialize", {"protocolVersion": "2025-06-18"}), ("tools/list", {})])
        tools = [t["name"] for t in replies[1]["result"]["tools"]]
        called = mcp_call(servers[0], [("tools/call", {"name": tools[0], "arguments": {}})])[0]["result"]
        send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": {
            "sessionUpdate": "tool_call", "toolCallId": "t1", "title": "Edit notes.txt", "kind": "edit"}}})
        send({"jsonrpc": "2.0", "id": 900, "method": "session/request_permission", "params": {
            "sessionId": "s1", "toolCall": {"toolCallId": "t1", "title": "Edit notes.txt"},
            "options": [{"optionId": "yes", "name": "Allow", "kind": "allow_once"},
                        {"optionId": "no", "name": "Reject", "kind": "reject_once"}]}})
        answer = read()
        outcome = answer["result"]["outcome"].get("optionId", "cancelled")
        text = f"tools={len(tools)} first={tools[0]} error={called['isError']} permission={outcome}"
        send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}})
        send({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}})
