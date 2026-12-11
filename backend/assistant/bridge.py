"""The model behind n8n's assistant: an OpenAI-compatible Chat Completions endpoint, answered by the agent the user
chose in Vixana (Antigravity, Claude Code, Codex, OpenCode, or an API key), with Vixana's knowledge added.

n8n's assistant (its "instance AI") talks to one model through ``N8N_INSTANCE_AI_MODEL_URL``. Vixana points that at
``/api/studio/assistant/bridge/v1`` when it starts n8n, so there is one assistant in the app, n8n's, and it runs on
the user's own accounts:

- **An API key** (OpenRouter, Anthropic, OpenAI, xAI, Groq, Gemini, Ollama, any OpenAI-compatible address): the
  request goes to that provider as it is (streamed), with Vixana's system text added.
- **An agent program** (signed in with the user's account): the program has no raw function-calling API, so each
  request becomes one prompt: the conversation, the tools n8n offers, and a strict JSON answer format. The answer is
  turned back into a Chat Completions reply (text and tool calls). Each turn starts the program once, so this is
  slower than an API key, and it uses the user's plan with that vendor.

n8n first tries the Responses API at a custom address and falls back to Chat Completions on 404: ``/responses``
answers 404 on purpose.
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import tempfile
import time
import uuid
from typing import Any, AsyncIterator

import httpx

from . import providers

MODEL_ID = "vixana"
VIXANA_SYSTEM = """\
You are the automation assistant of Vixana, a local-first AutoML desktop app. Automations in Vixana are n8n \
workflows on this computer, and Vixana adds its own nodes:
- "Vixana Model" (node type CUSTOM.vixanaModel): predicts with a model from Vixana's Data section, per item. \
Parameter "model" is the model id. Models are either trained in Vixana (ids like run_…; tabular AutoML models with a \
target and feature columns; they are never refitted) or uploaded (Hugging Face, ONNX, scikit-learn, .vixana). \
Hugging Face models need "textColumn" (the field with the text). It adds "prediction" and, for classification, \
one "p_<class>" field per class (option "prefix" puts a prefix before these names).
- "Vixana Data" (node type CUSTOM.vixanaData): operation "read" returns a dataset's rows as items (parameter \
"dataset" = dataset id, optional "sheet" for Excel, "limit"); operation "save" keeps the items as a dataset \
(parameters "name", "mode" new|replace|append, "format" csv|xlsx|parquet|json).
- "Vixana Data Preparation" (node type CUSTOM.vixanaDataPreparation): cleans items. Parameter "recipe" (the id of a \
version saved in the Data editor) and/or "steps", a collection keyed by step kind: filter_rows [{column, operator, \
value, keep}], add_column [{name, formula}], fill_missing [{column, method value|mean|median|mode, value}], set_type \
[{column, type}], drop_duplicates / drop_missing / keep_columns / drop_columns [{columns: "a, b"}], sort [{column, \
ascending}].
All three also work as tools for an AI Agent node.
Prefer Vixana's nodes when the user's own models or data are involved: pick the model the user named, or the \
best-scoring trained model for the target they mean, and say which. The rows reaching a Vixana Model node must have \
that model's feature columns. Credentials are the user's: never invent keys; leave them for the user to add.
"""
ENVELOPE = """\
You are answering as the language model behind an API. Reply with ONE JSON object and nothing else:
{"content": "<your message to the user, may be empty>", "tool_calls": [{"name": "<tool name>", "arguments": {...}}]}
Use "tool_calls" only with the tools listed below, with arguments that follow their JSON schema; use [] for none. \
Do not use any tools of your own: the caller runs the tools and sends you their results.
"""


class BridgeError(RuntimeError):
    """An error to give back to n8n as an OpenAI-style error."""


def vixana_context(library: Any, user: str) -> str:
    """Vixana's system text plus the user's models and datasets right now (short)."""
    parts = [VIXANA_SYSTEM]
    try:
        models = library.models(user)[:40]
        if models:
            lines = []
            for m in models:
                bits = [m.get("kind"), m.get("source"), m.get("task"), m.get("target") and f"target {m['target']}"]
                if m.get("score") is not None:
                    bits.append(f"{m.get('metric')} {m['score']:.4g}")
                feats = m.get("features") or []
                if feats:
                    bits.append(f"features: {', '.join(map(str, feats[:12]))}{' …' if len(feats) > 12 else ''}")
                if m.get("text_column"):
                    bits.append(f"text in {m['text_column']}")
                lines.append(f"- {m['id']}: {m.get('name')} ({'; '.join(str(b) for b in bits if b)})")
            parts.append("The user's models now:\n" + "\n".join(lines))
        datasets = library.datasets(user)[:40]
        if datasets:
            parts.append("The user's datasets now:\n" + "\n".join(
                f"- {d['id']}: {d.get('name')} ({d.get('rows', '?')} rows; {d.get('source')})" for d in datasets))
    except Exception:  # noqa: BLE001 - the context is a help, never a reason to fail
        pass
    return "\n\n".join(parts)


def with_context(messages: list[dict[str, Any]], context: str) -> list[dict[str, Any]]:
    """Vixana's text goes first in the system message (added, never replacing n8n's own)."""
    out = [dict(m) for m in messages]
    for m in out:
        if m.get("role") in ("system", "developer"):
            content = m.get("content")
            if isinstance(content, list):
                m["content"] = [{"type": "text", "text": context}, *content]
            else:
                m["content"] = f"{context}\n\n{content or ''}"
            return out
    return [{"role": "system", "content": context}, *out]


# ------------------------------------------------------------------------------------------------ which agent
def chosen_agent() -> tuple[str, str]:
    """(agent id, model) for n8n's assistant: the user's choice in Settings › AI agents, else the first ready."""
    data = providers.settings()
    agent = str(data.get("automation_agent") or "")
    model = str(data.get("automation_model") or "")
    avail = providers.available()
    ready = [a["id"] for a in avail["agents"] if a.get("available")] + \
            [f"api:{p['id']}" for p in avail["providers"] if p.get("ready")]
    if agent not in ready:
        if providers.unreachable_claude_server():  # automatic choice: skip an agent that cannot answer
            ready = [a for a in ready if a != "claude-code"]
        if not ready:
            raise BridgeError("No AI agent is set up for the assistant. In Vixana, open Settings › AI agents and "
                              "install and sign in to Antigravity, Claude Code or Codex, or add an API key.")
        agent = ready[0]
    return agent, model


# ------------------------------------------------------------------------------------------------ API keys
async def via_api(provider: str, model: str, body: dict[str, Any]) -> httpx.Response:
    cfg = providers.provider_config(provider)
    base = cfg["base_url"].rstrip("/")
    if cfg["kind"] == "anthropic":
        base = base + "/v1" if not base.endswith("/v1") else base  # Anthropic's OpenAI-compatible endpoint
    key = providers.api_key(provider)
    headers = {"content-type": "application/json"}
    if key:
        headers["authorization"] = f"Bearer {key}"
    payload = {**body, "model": model or cfg.get("model") or body.get("model")}
    client = httpx.AsyncClient(timeout=httpx.Timeout(30, read=600))
    request = client.build_request("POST", f"{base}/chat/completions", json=payload, headers=headers)
    response = await client.send(request, stream=True)
    response.extensions["vixana_client"] = client
    return response


# ------------------------------------------------------------------------------------------------ agent programs
def render_prompt(body: dict[str, Any]) -> tuple[str, str]:
    """(system, prompt) for an agent program: the conversation and the tools, as text."""
    system_parts, lines = [], []
    for m in body.get("messages") or []:
        role = m.get("role")
        content = m.get("content")
        if isinstance(content, list):
            content = "\n".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
        if role in ("system", "developer"):
            system_parts.append(str(content or ""))
        elif role == "tool":
            lines.append(f"[tool result for {m.get('tool_call_id', '')}]\n{content}")
        elif role == "assistant":
            calls = m.get("tool_calls") or []
            text = str(content or "")
            if calls:
                text += "\n[you called] " + json.dumps([{"id": c.get("id"), "name": c["function"]["name"],
                                                          "arguments": c["function"].get("arguments")} for c in calls])
            lines.append(f"[assistant]\n{text}")
        else:
            lines.append(f"[user]\n{content}")
    tools = body.get("tools") or []
    tool_text = "\n".join(
        f"- {t['function']['name']}: {t['function'].get('description', '')[:600]}\n  parameters: "
        f"{json.dumps(t['function'].get('parameters') or {}, separators=(',', ':'))[:3000]}"
        for t in tools if t.get("type") == "function")
    fmt = body.get("response_format") or {}
    schema_note = ""
    if fmt.get("type") == "json_schema":
        schema_note = ("\nThe user message must be a JSON value that matches this schema, given as the \"content\" "
                       "string: " + json.dumps((fmt.get("json_schema") or {}).get("schema") or {})[:6000])
    elif fmt.get("type") == "json_object":
        schema_note = "\nThe \"content\" string must itself be a JSON object."
    system = "\n\n".join(system_parts)
    prompt = (ENVELOPE + schema_note + "\n\nTools:\n" + (tool_text or "(none)") + "\n\nConversation so far:\n\n"
              + "\n\n".join(lines) + "\n\nNow reply with the JSON object.")
    return system, prompt


def parse_envelope(text: str) -> tuple[str, list[dict[str, Any]]]:
    """The agent's JSON answer -> (content, tool calls); plain text when it did not follow the format."""
    candidates = re.findall(r"\{.*\}", text, flags=re.S)
    for raw in sorted(candidates, key=len, reverse=True):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        if isinstance(data, dict) and ("content" in data or "tool_calls" in data):
            calls = []
            for c in data.get("tool_calls") or []:
                if isinstance(c, dict) and c.get("name"):
                    args = c.get("arguments", {})
                    calls.append({"id": f"call_{uuid.uuid4().hex[:12]}", "type": "function",
                                  "function": {"name": str(c["name"]),
                                               "arguments": args if isinstance(args, str) else json.dumps(args)}})
            content = data.get("content")
            return (content if isinstance(content, str) else json.dumps(content) if content else ""), calls
    return text.strip(), []


async def _run(argv: list[str], timeout: float = 900) -> tuple[int, str, str]:
    from .agents import child_env

    proc = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.DEVNULL, env=child_env(),
                                                cwd=tempfile.gettempdir(), stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise BridgeError("the agent did not answer in time") from None
    return proc.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")


async def agent_complete(agent: str, model: str, system: str, prompt: str) -> str:
    """One answer from an agent program, with its own tools off where the program allows."""
    from .agents import AcpClient, sign_in_hint

    spec, argv = providers.agent_command(agent)
    if spec["kind"] == "claude":
        args = [*argv, "-p", prompt, "--output-format", "json", "--tools", "", "--system-prompt", system,
                "--no-session-persistence", "--strict-mcp-config", "--mcp-config", '{"mcpServers": {}}']
        if model:
            args += ["--model", model]
        code, out, err = await _run(args)
        if code != 0:
            raise BridgeError(sign_in_hint("Claude Code", "claude auth login", out + err) or f"Claude Code: {(err or out)[-500:]}")
        try:
            return str(json.loads(out).get("result") or "")
        except ValueError:
            return out
    if spec["kind"] == "codex":
        args = [*argv, "exec", "--json", "--skip-git-repo-check", "-s", "read-only", "-C", tempfile.gettempdir(),
                "-c", 'approval_policy="never"']
        if model:
            args += ["-m", model]
        code, out, err = await _run([*args, f"{system}\n\n{prompt}"])
        if not model and providers.codex_model_refused(out + err):  # without the model in the user's settings
            args.insert(args.index("exec") + 1, "--ignore-user-config")
            code, out, err = await _run([*args, f"{system}\n\n{prompt}"])
        texts = []
        for raw in out.splitlines():
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            item = line.get("item") or {}
            if line.get("type") == "item.completed" and (item.get("type") or item.get("item_type")) in (
                    "agent_message", "assistant_message"):
                texts.append(item.get("text") or "")
            if line.get("type") in ("turn.failed", "error"):
                e = line.get("error")
                msg = (e.get("message") if isinstance(e, dict) else e) or line.get("message") or "Codex failed"
                if "model_not_found" in str(msg) or "is not supported" in str(msg):
                    raise BridgeError(f"Codex: your account cannot use the model Codex asks for. Type a model it can use "
                                      f"in Vixana's Settings › Automations, or change \"model\" in ~/.codex/config.toml. "
                                      f"({str(msg)[:200]})")
                raise BridgeError(sign_in_hint("Codex", "codex login", str(msg)) or f"Codex: {msg}")
        if code != 0 and not texts:
            raise BridgeError(sign_in_hint("Codex", "codex login", err) or f"Codex: {err[-500:]}")
        return texts[-1] if texts else ""
    # ACP (Antigravity, OpenCode): one session, one prompt; the agent's own tools are refused
    from .agents import child_env

    proc = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.PIPE, cwd=tempfile.gettempdir(),
                                                env=child_env())
    chunks: list[str] = []

    async def on_update(msg: dict[str, Any]) -> None:
        update = (msg.get("params") or {}).get("update") or {}
        content = update.get("content") or {}
        if update.get("sessionUpdate") == "agent_message_chunk" and content.get("type") == "text":
            chunks.append(content.get("text", ""))

    async def on_request(method: str, params: dict[str, Any]) -> Any:
        options = params.get("options") or []
        reject = next((o for o in options if str(o.get("kind", "")).startswith("reject")), None)
        return {"outcome": {"outcome": "selected", "optionId": reject["optionId"]}} if reject else \
            {"outcome": {"outcome": "cancelled"}}

    client = AcpClient(proc, on_update, on_request)
    try:
        await asyncio.wait_for(client.request("initialize", {
            "protocolVersion": 1, "clientInfo": {"name": "vixana", "title": "Vixana", "version": "6.5"},
            "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}}), 60)
        created = await client.request("session/new", {"cwd": tempfile.gettempdir(), "mcpServers": []})
        session = created["sessionId"]
        if model:
            try:
                await client.request("session/set_model", {"sessionId": session, "modelId": model})
            except RuntimeError:
                pass
        await asyncio.wait_for(client.request("session/prompt", {"sessionId": session, "prompt": [
            {"type": "text", "text": f"{system}\n\n{prompt}"}]}), 900)
    except (RuntimeError, asyncio.TimeoutError) as exc:
        raise BridgeError(f"{spec['label']}: {exc}") from exc
    finally:
        client.reader.cancel()
        if proc.returncode is None:
            proc.terminate()
    return "".join(chunks)


def completion(content: str, calls: list[dict[str, Any]], model: str) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": content or (None if calls else "")}
    if calls:
        message["tool_calls"] = calls
    return {"id": f"chatcmpl-{uuid.uuid4().hex[:16]}", "object": "chat.completion", "created": int(time.time()),
            "model": model, "choices": [{"index": 0, "message": message,
                                         "finish_reason": "tool_calls" if calls else "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}


async def stream_of(result: dict[str, Any]) -> AsyncIterator[bytes]:
    """A finished completion as Chat Completions stream chunks."""
    cid, created, model = result["id"], result["created"], result["model"]
    choice = result["choices"][0]
    msg = choice["message"]

    def chunk(delta: dict[str, Any], finish: str | None = None) -> bytes:
        data = {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
        return f"data: {json.dumps(data)}\n\n".encode()

    yield chunk({"role": "assistant", "content": ""})
    if msg.get("content"):
        yield chunk({"content": msg["content"]})
    for i, call in enumerate(msg.get("tool_calls") or []):
        yield chunk({"tool_calls": [{"index": i, "id": call["id"], "type": "function",
                                     "function": {"name": call["function"]["name"],
                                                  "arguments": call["function"]["arguments"]}}]})
    yield chunk({}, choice["finish_reason"])
    usage = {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [],
             "usage": result["usage"]}
    yield f"data: {json.dumps(usage)}\n\n".encode()
    yield b"data: [DONE]\n\n"


def new_token() -> str:
    return secrets.token_urlsafe(32)
