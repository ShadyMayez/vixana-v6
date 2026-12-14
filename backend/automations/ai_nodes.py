"""AI nodes and the extra triggers.

- **AI Agent**: for each item, asks a chat model (the *Chat model* attached below it) to answer the item's prompt,
  letting it call the *Tools* attached below it (calculator, HTTP request, a Vixana model, Wikipedia, another
  automation) and remembering the conversation per session with a *Memory* attached below it.
- **Basic LLM chain**: one prompt per item, no tools.
- **Chat model** sub-nodes use the assistant's providers and keys (Settings › AI agents): Anthropic through the
  official SDK, and OpenRouter, OpenAI, xAI, Groq, Gemini, Ollama or any OpenAI-compatible address.
- Triggers: **Form** (a page Vixana serves), **Chat** (a chat window in the editor), **Error** (another automation
  failed), **Called by another workflow**.
"""

from __future__ import annotations

import json
import threading
from collections import deque
from typing import Any

import pandas as pd

from .core_nodes import items_of, table
from .nodes import NodeContext, NodeError, P, params_with_defaults
from .templating import ExpressionError, Scope, evaluate, render

MAX_TOOL_ROUNDS = 12
_MEMORY: dict[str, deque] = {}
_MEMORY_LOCK = threading.Lock()


# ------------------------------------------------------------------------------------------------ chat models
def chat(provider: str, model: str, system: str, messages: list[dict[str, Any]],
         tools: list[dict[str, Any]], call_tool: Any) -> str:
    """One answer, with tool calls run through ``call_tool(name, args) -> str`` until the model stops asking."""
    from backend.assistant.providers import PRESETS, api_key, provider_config

    if provider not in PRESETS:
        raise NodeError(f"unknown chat model provider {provider!r}")
    cfg = provider_config(provider)
    model = model or cfg.get("model") or ""
    if not model:
        raise NodeError(f"choose a model for {cfg['label']}")
    key = api_key(provider)
    if not key and not cfg.get("no_key"):
        raise NodeError(f"add your {cfg['label']} key in Settings › AI agents")
    if cfg["kind"] == "anthropic":
        return _anthropic(key, cfg, model, system, messages, tools, call_tool)
    return _openai(key, cfg, model, system, messages, tools, call_tool)


def _anthropic(key: str, cfg: dict, model: str, system: str, messages: list, tools: list, call_tool: Any) -> str:
    import anthropic

    from backend.assistant.loop import THINKING_MODELS

    client = anthropic.Anthropic(api_key=key or None)
    history = [{"role": m["role"], "content": m["content"]} for m in messages]
    defs = [{"name": t["name"], "description": t["description"], "input_schema": t["schema"]} for t in tools]
    extra: dict[str, Any] = {"thinking": {"type": "adaptive"}} if THINKING_MODELS.search(model) else {}
    for _ in range(MAX_TOOL_ROUNDS):
        try:
            response = client.messages.create(model=model, max_tokens=16000, messages=history,
                                              **({"system": system} if system else {}),
                                              **({"tools": defs} if defs else {}), **extra)
        except anthropic.APIStatusError as exc:
            raise NodeError(f"Anthropic answered {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise NodeError(f"Anthropic is not reachable: {exc}") from exc
        if response.stop_reason == "refusal":
            raise NodeError("the model declined this request")
        uses = [b for b in response.content if b.type == "tool_use"]
        history.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in response.content]})
        if not uses:
            return "".join(b.text for b in response.content if b.type == "text")
        history.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": b.id, "content": call_tool(b.name, b.input)} for b in uses]})
    raise NodeError(f"the agent used tools more than {MAX_TOOL_ROUNDS} times")


def _openai(key: str, cfg: dict, model: str, system: str, messages: list, tools: list, call_tool: Any) -> str:
    import httpx

    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})}
    history: list[dict[str, Any]] = ([{"role": "system", "content": system}] if system else []) + list(messages)
    defs = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["schema"]}} for t in tools]
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    with httpx.Client(timeout=httpx.Timeout(600, connect=20)) as client:
        for _ in range(MAX_TOOL_ROUNDS):
            body: dict[str, Any] = {"model": model, "messages": history}
            if defs:
                body["tools"] = defs
            try:
                response = client.post(url, headers=headers, json=body)
            except httpx.HTTPError as exc:
                raise NodeError(f"{cfg['label']} is not reachable: {exc}") from exc
            if response.status_code >= 400:
                raise NodeError(f"{cfg['label']} answered {response.status_code}: {response.text[:400]}")
            message = (response.json().get("choices") or [{}])[0].get("message") or {}
            calls = message.get("tool_calls") or []
            history.append({"role": "assistant", "content": message.get("content"),
                            **({"tool_calls": calls} if calls else {})})
            if not calls:
                return message.get("content") or ""
            for call in calls:
                try:
                    args = json.loads(call["function"].get("arguments") or "{}")
                except ValueError:
                    args = {}
                history.append({"role": "tool", "tool_call_id": call.get("id"),
                                "content": call_tool(call["function"]["name"], args)})
    raise NodeError(f"the agent used tools more than {MAX_TOOL_ROUNDS} times")


# ------------------------------------------------------------------------------------------------ tools
def _tool_defs(ctx: NodeContext, subs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    defs, handlers = [], {}
    for sub in subs:
        p = params_with_defaults(sub)
        kind = sub["type"]
        name = (sub.get("name") or kind).lower().replace(" ", "_")[:60]
        desc = str(p.get("description") or "")
        if kind == "tool.calculator":
            defs.append({"name": name, "description": desc or "Evaluate arithmetic, e.g. 12.5 * (3 + 4).",
                         "schema": {"type": "object", "properties": {"expression": {"type": "string"}},
                                    "required": ["expression"]}})
            handlers[name] = lambda a: str(evaluate(str(a.get("expression", "")), Scope({})))
        elif kind == "tool.http":
            def http(a: dict, p=p) -> str:
                from .nodes import _http

                url = str(p.get("url") or a.get("url") or "")
                status, data = _http(p.get("method") or "GET", url.replace("{query}", str(a.get("query", ""))), {},
                                     None, 30)
                return data.decode("utf-8", errors="replace")[:8000]
            defs.append({"name": name, "description": desc or "Fetch a web address and read the answer.",
                         "schema": {"type": "object", "properties": {"url": {"type": "string"},
                                                                     "query": {"type": "string"}}}})
            handlers[name] = http
        elif kind == "tool.wikipedia":
            def wiki(a: dict) -> str:
                from urllib.parse import quote

                from .nodes import _http

                q = quote(str(a.get("query", "")))
                _, data = _http("GET", f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}"
                                       "&format=json&srlimit=3", {}, None, 20)
                hits = json.loads(data).get("query", {}).get("search", [])
                return "\n".join(f"{h['title']}: {h['snippet']}" for h in hits) or "nothing found"
            defs.append({"name": name, "description": desc or "Search Wikipedia.",
                         "schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}})
            handlers[name] = wiki
        elif kind == "tool.vixana_model":
            def predict(a: dict, p=p) -> str:
                run_id = str(p.get("run_id") or "")
                if not run_id:
                    return "Error: this tool has no experiment chosen"
                model = ctx.models.load(ctx.models.experiment_model(run_id))
                rows = a.get("rows") or []
                frame = pd.DataFrame(rows if isinstance(rows, list) else [rows])
                if frame.empty:
                    return "Error: give at least one row"
                with ctx.models.predicting(model):
                    labels = model.predict(frame)
                    proba = model.predict_proba(frame) if model.task_type != "REGRESSION" else None
                out = []
                for i, lab in enumerate(labels):
                    item: dict[str, Any] = {"prediction": lab.item() if hasattr(lab, "item") else lab}
                    if proba is not None:
                        item["probabilities"] = {str(c): round(float(proba[i][j]), 4) for j, c in enumerate(model.class_order)}
                    out.append(item)
                return json.dumps(out, default=str)
            features = []
            try:
                from pathlib import Path
                art = Path(ctx.models.outputs_dir) / str(p.get("run_id")) / "model_bundle" / "artifact.json"
                features = json.loads(art.read_text()).get("raw_feature_columns") or []
            except (OSError, ValueError):
                pass
            defs.append({"name": name, "description": (desc or "Predict with a trained Vixana model.") +
                         (f" Each row needs these fields: {', '.join(features[:40])}." if features else ""),
                         "schema": {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object"}}},
                                    "required": ["rows"]}})
            handlers[name] = predict
        elif kind == "tool.workflow":
            def sub_workflow(a: dict, p=p) -> str:
                runner = ctx.services.get("run_workflow")
                if runner is None:
                    return "Error: not available"
                record, answer = runner(str(p.get("workflow_id") or ""), [a])
                if record.get("status") != "success":
                    return f"Error: {record.get('error')}"
                from .nodes import records
                return json.dumps(records(answer) if answer is not None else [], default=str)[:8000]
            defs.append({"name": name, "description": desc or "Run another automation with the given fields.",
                         "schema": {"type": "object", "properties": {}, "additionalProperties": True}})
            handlers[name] = sub_workflow
    return defs, handlers


def _call(handlers: dict[str, Any], name: str, args: Any) -> str:
    fn = handlers.get(name)
    if fn is None:
        return f"Error: no tool named {name}"
    try:
        return str(fn(args if isinstance(args, dict) else {}))
    except (NodeError, ExpressionError, ValueError, OSError) as exc:
        return f"Error: {exc}"


def _model(ctx: NodeContext, node: dict[str, Any]) -> tuple[str, str]:
    subs = (ctx.attachments.get(node["id"]) or {}).get("model") or []
    if not subs:
        raise NodeError("attach a chat model below this node")
    p = params_with_defaults(subs[0])
    return str(p.get("provider") or ""), str(p.get("model") or "")


def run_agent(node, params, inputs, ctx) -> dict[str, pd.DataFrame]:
    provider, model = _model(ctx, node)
    attached = ctx.attachments.get(node["id"]) or {}
    defs, handlers = _tool_defs(ctx, attached.get("tool") or [])
    memory = (attached.get("memory") or [None])[0]
    rows = items_of(inputs) or [{}]
    out = []
    for i, row in enumerate(rows):
        scope = ctx.scope(row, i)
        try:
            prompt = str(render(params.get("prompt") or "", scope))
            system = str(render(params.get("system") or "", scope))
        except ExpressionError as exc:
            raise NodeError(f"item {i}: {exc}") from exc
        if not prompt.strip():
            raise NodeError("the prompt is empty for this item (set it, or send a chatInput field)")
        history: deque | None = None
        if memory is not None:
            mp = params_with_defaults(memory)
            session = str(render(mp.get("session_key") or "", scope) or "default")
            with _MEMORY_LOCK:
                history = _MEMORY.setdefault(f"{ctx.workflow.get('id')}:{session}",
                                             deque(maxlen=max(2, int(mp.get("window") or 10)) * 2))
        messages = list(history or []) + [{"role": "user", "content": prompt}]
        answer = chat(provider, model, system, messages, defs, lambda n, a: _call(handlers, n, a))
        if history is not None:
            with _MEMORY_LOCK:
                history.append({"role": "user", "content": prompt})
                history.append({"role": "assistant", "content": answer})
        out.append({**({} if params.get("output_only") else row), "output": answer})
    return {"main": table(out)}


def run_chain(node, params, inputs, ctx) -> dict[str, pd.DataFrame]:
    provider, model = _model(ctx, node)
    rows = items_of(inputs) or [{}]
    out = []
    for i, row in enumerate(rows):
        scope = ctx.scope(row, i)
        prompt = str(render(params.get("prompt") or "", scope))
        system = str(render(params.get("system") or "", scope))
        out.append({**row, "text": chat(provider, model, system, [{"role": "user", "content": prompt}], [], lambda n, a: "")})
    return {"main": table(out)}


def run_sub(node, params, inputs, ctx) -> dict[str, pd.DataFrame]:
    raise NodeError("this sub-node runs only attached to an AI node")


def run_trigger_rows(node, params, inputs, ctx) -> dict[str, pd.DataFrame]:
    if ctx.trigger_rows is not None:
        return {"main": ctx.trigger_rows.copy()}
    return {"main": pd.DataFrame([{"triggered_at": pd.Timestamp.now().isoformat(timespec="seconds"),
                                   "trigger": ctx.trigger}])}


PROVIDERS = ["anthropic", "openrouter", "openai", "xai", "groq", "gemini", "ollama", "custom"]

AI_CATALOG: list[dict[str, Any]] = [
    # triggers
    {"type": "trigger.form", "label": "On form submission", "group": "Triggers", "icon": "form", "inputs": [],
     "outputs": ["main"], "description": "A form page this computer serves; each submission starts a run.",
     "params": [P("title", "Form title", "text", "Contact us"), P("description", "Description", "textarea", ""),
                P("fields", "Fields", "formfields", [{"label": "Name", "name": "name", "type": "text", "required": True}]),
                P("done", "Message after sending", "text", "Thank you. We received it.")]},
    {"type": "trigger.chat", "label": "When chat message received", "group": "Triggers", "icon": "chat", "inputs": [],
     "outputs": ["main"], "description": "Starts when someone writes in the automation's chat window.",
     "params": [P("welcome", "Welcome message", "text", "Hi! How can I help?")]},
    {"type": "trigger.error", "label": "Error trigger", "group": "Triggers", "icon": "alert", "inputs": [],
     "outputs": ["main"], "description": "Starts when another automation's run fails (switch this one on).",
     "params": []},
    {"type": "trigger.called", "label": "When called by another workflow", "group": "Triggers", "icon": "workflow",
     "inputs": [], "outputs": ["main"], "description": "Starts when another automation runs this one.", "params": []},
    # AI root nodes
    {"type": "ai.agent", "label": "AI Agent", "group": "AI", "icon": "bot", "inputs": ["in"], "outputs": ["main"],
     "ai_inputs": ["model", "memory", "tool"], "ai_required": ["model"], "wide": True,
     "description": "An AI that answers each item, using the tools attached below it.",
     "params": [P("prompt", "Prompt", "textarea", "{{ $json.chatInput }}",
                  help="What the agent gets for each item; expressions allowed."),
                P("system", "System message", "textarea", "You are a helpful assistant."),
                P("output_only", "Output only the answer", "bool", True)]},
    {"type": "ai.chain", "label": "Basic LLM chain", "group": "AI", "icon": "link", "inputs": ["in"], "outputs": ["main"],
     "ai_inputs": ["model"], "ai_required": ["model"], "wide": True,
     "description": "One prompt to a chat model per item.",
     "params": [P("prompt", "Prompt", "textarea", "{{ $json.text }}"), P("system", "System message", "textarea", "")]},
    # sub-nodes
    {"type": "model.chat", "label": "Chat model", "group": "AI", "icon": "brain", "inputs": [], "outputs": ["ai"],
     "sub": "model", "description": "The language model an AI node uses (keys in Settings › AI agents).",
     "params": [P("provider", "Provider", "select", "anthropic", options=PROVIDERS),
                P("model", "Model", "text", "", placeholder="the provider's default")]},
    {"type": "memory.window", "label": "Simple memory", "group": "AI", "icon": "database", "inputs": [], "outputs": ["ai"],
     "sub": "memory", "description": "Remembers the last messages per chat session.",
     "params": [P("session_key", "Session key", "text", "{{ $json.sessionId }}"),
                P("window", "Messages to remember (pairs)", "integer", 10)]},
    {"type": "tool.calculator", "label": "Calculator", "group": "AI", "icon": "calculator", "inputs": [],
     "outputs": ["ai"], "sub": "tool", "description": "Lets the agent do arithmetic.", "params": []},
    {"type": "tool.http", "label": "HTTP request tool", "group": "AI", "icon": "globe", "inputs": [], "outputs": ["ai"],
     "sub": "tool", "description": "Lets the agent call a web address.",
     "params": [P("description", "What it is for (the agent reads this)", "text", ""),
                P("method", "Method", "select", "GET", options=["GET", "POST"]),
                P("url", "URL ({query} is filled by the agent)", "text", "")]},
    {"type": "tool.vixana_model", "label": "Vixana model tool", "group": "AI", "icon": "vixana", "inputs": [],
     "outputs": ["ai"], "sub": "tool", "description": "Lets the agent predict with one of your trained models.",
     "params": [P("run_id", "Experiment", "model", ""),
                P("description", "What it predicts (the agent reads this)", "text", "")]},
    {"type": "tool.wikipedia", "label": "Wikipedia", "group": "AI", "icon": "book", "inputs": [], "outputs": ["ai"],
     "sub": "tool", "description": "Lets the agent search Wikipedia.", "params": []},
    {"type": "tool.workflow", "label": "Call workflow tool", "group": "AI", "icon": "workflow", "inputs": [],
     "outputs": ["ai"], "sub": "tool", "description": "Lets the agent run another automation.",
     "params": [P("workflow_id", "Automation", "workflow", ""),
                P("description", "What it does (the agent reads this)", "text", "")]},
]

AI_RUNNERS = {
    "trigger.form": run_trigger_rows, "trigger.chat": run_trigger_rows, "trigger.error": run_trigger_rows,
    "trigger.called": run_trigger_rows, "ai.agent": run_agent, "ai.chain": run_chain,
    **{s["type"]: run_sub for s in AI_CATALOG if s.get("sub")},
}
