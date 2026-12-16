"""Vixana's own agent loop, for API providers: stream the model, run the tools it asks for, send the results back,
until it answers.

- Anthropic: the official ``anthropic`` SDK. Adaptive thinking with a summarized display and ``effort`` on models
  that take them; tools with ``eager_input_streaming``; inputs checked before a tool runs (``tools.check_input``);
  ``tool_choice`` left on auto; on the newest models the server-side refusal fallback (``fallbacks: "default"``).
- Everything else: the OpenAI-compatible chat-completions API (OpenRouter, OpenAI, xAI, Groq, Gemini, Ollama, …).

The conversation for each provider is kept in its own format in the thread (``state["api"]``), so a chat
continues where it stopped.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .prompts import PROMPTS
from .providers import api_key, provider_config
from .runs import ChatRun
from .tools import tools_for

MAX_ROUNDS = 60
ANTHROPIC_MAX_TOKENS = 64000
THINKING_MODELS = re.compile(r"claude-(opus|sonnet|fable|mythos|haiku)-(4-[6-9]|5)")
FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def context_note(run: ChatRun) -> str:
    ctx = run.ctx
    if ctx.kind == "notebook":
        return f"[Vixana: you are working on the notebook {ctx.target}.]"
    if ctx.kind == "code":
        return f"[Vixana: you are working in the project folder {ctx.target}.]"
    return f"[Vixana: you are working on the automation {ctx.target}.]"


async def run_api(run: ChatRun, provider: str, text: str) -> None:
    cfg = provider_config(provider)
    model = run.model or cfg.get("model") or ""
    if not model:
        raise RuntimeError("choose a model for this provider")
    history = run.thread.state.setdefault("api", {}).setdefault(provider, [])
    first = not history
    content = f"{context_note(run)}\n\n{text}" if first else text
    if cfg["kind"] == "anthropic":
        await _anthropic(run, cfg, model, history, content)
    else:
        await _openai(run, cfg, model, history, content)


# ------------------------------------------------------------------------------------------------ Anthropic
def _tools_of(run: ChatRun) -> list:
    """The tools of this chat; a role agent has only those of its role."""
    allowed = getattr(run, "allowed", None)
    return [t for t in tools_for(run.ctx.kind) if allowed is None or t.name in allowed]


def _system_of(run: ChatRun) -> str:
    return getattr(run, "system_prompt", None) or PROMPTS[run.ctx.kind]


def _anthropic_tools(run: ChatRun) -> list[dict[str, Any]]:
    return [{"name": t.name, "description": t.description, "input_schema": t.schema, "eager_input_streaming": True}
            for t in _tools_of(run)]


async def _anthropic(run: ChatRun, cfg: dict, model: str, history: list, content: str) -> None:
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=api_key("anthropic") or None,
                                      base_url=cfg["base_url"] if cfg["base_url"] != "https://api.anthropic.com" else None)
    history.append({"role": "user", "content": content})
    system = [{"type": "text", "text": _system_of(run), "cache_control": {"type": "ephemeral"}}]
    tools = _anthropic_tools(run)
    extra: dict[str, Any] = {}
    if THINKING_MODELS.search(model):
        extra["thinking"] = {"type": "adaptive", "display": "summarized"}
        extra["output_config"] = {"effort": "high"}
    beta = model in FALLBACK_MODELS
    json_retries = 0
    run.emit({"type": "info", "text": f"Anthropic · {model}"})
    for _ in range(MAX_ROUNDS):
        try:
            if beta:
                stream_cm = client.beta.messages.stream(model=model, max_tokens=ANTHROPIC_MAX_TOKENS, system=system,
                                                        tools=tools, messages=history, betas=[FALLBACK_BETA],
                                                        fallbacks="default", **extra)
            else:
                stream_cm = client.messages.stream(model=model, max_tokens=ANTHROPIC_MAX_TOKENS, system=system,
                                                   tools=tools, messages=history, **extra)
            async with stream_cm as stream:
                async for event in stream:
                    if event.type == "text":
                        run.emit({"type": "text", "delta": event.text})
                    elif event.type == "thinking":
                        run.emit({"type": "thinking", "delta": event.thinking})
                response = await stream.get_final_message()
            json_retries = 0
        except ValueError:
            # a tool input the SDK could not parse at all: re-issue the turn (bounded)
            json_retries += 1
            if json_retries > 2:
                raise
            continue
        blocks = [b.model_dump(exclude_none=True) for b in response.content]
        history.append({"role": "assistant", "content": blocks})
        if response.stop_reason == "pause_turn":
            continue
        if response.stop_reason == "refusal":
            raise RuntimeError("the model declined this request")
        uses = [b for b in response.content if b.type == "tool_use"]
        if not uses:
            return
        if response.stop_reason == "max_tokens":
            raise RuntimeError("a tool input was cut off (the answer hit the length limit); ask again in smaller steps")
        results = []
        for block in uses:
            ok, out = await run.use_tool(block.name, block.input, block.id)
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": out, **({} if ok else {"is_error": True})})
        history.append({"role": "user", "content": results})
    raise RuntimeError(f"stopped after {MAX_ROUNDS} tool rounds")


# ------------------------------------------------------------------------------------------------ OpenAI-compatible
def _openai_tools(run: ChatRun) -> list[dict[str, Any]]:
    return [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.schema}}
            for t in _tools_of(run)]


async def _sse(response: Any):
    async for line in response.aiter_lines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            return
        try:
            yield json.loads(data)
        except ValueError:
            continue


def parse_chunks(chunks: list[dict[str, Any]], emit: Any = None) -> dict[str, Any]:
    """Join streamed chat-completion chunks into one assistant message (text, reasoning, tool calls)."""
    text, calls, finish = [], {}, None
    for chunk in chunks:
        if chunk.get("error"):
            raise RuntimeError(str(chunk["error"].get("message") if isinstance(chunk["error"], dict) else chunk["error"]))
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            reasoning = delta.get("reasoning") or delta.get("reasoning_content")
            if reasoning and emit:
                emit({"type": "thinking", "delta": reasoning})
            if delta.get("content"):
                text.append(delta["content"])
                if emit:
                    emit({"type": "text", "delta": delta["content"]})
            for tc in delta.get("tool_calls") or []:
                slot = calls.setdefault(tc.get("index", len(calls)), {"id": "", "name": "", "arguments": ""})
                slot["id"] = tc.get("id") or slot["id"]
                fn = tc.get("function") or {}
                slot["name"] = fn.get("name") or slot["name"]
                slot["arguments"] += fn.get("arguments") or ""
            finish = choice.get("finish_reason") or finish
    return {"text": "".join(text), "calls": [calls[i] for i in sorted(calls)], "finish": finish}


async def _openai(run: ChatRun, cfg: dict, model: str, history: list, content: str) -> None:
    import httpx

    if not history:
        history.append({"role": "system", "content": _system_of(run)})
    history.append({"role": "user", "content": content})
    key = api_key(cfg["id"])
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if cfg["id"] == "openrouter":
        headers.update({"HTTP-Referer": "https://github.com/ShadyMayez/vixana-website", "X-Title": "Vixana"})
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    tools = _openai_tools(run)
    run.emit({"type": "info", "text": f"{cfg['label']} · {model}"})
    async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=20)) as client:
        for _ in range(MAX_ROUNDS):
            body = {"model": model, "messages": history, "tools": tools, "stream": True}
            async with client.stream("POST", url, headers=headers, json=body) as response:
                if response.status_code >= 400:
                    detail = (await response.aread()).decode(errors="replace")[:600]
                    raise RuntimeError(f"{cfg['label']} answered {response.status_code}: {detail}")
                chunks = []
                async for chunk in _sse(response):
                    chunks.append(chunk)
                    parse_chunks([chunk], run.emit)  # stream text as it comes
            message = parse_chunks(chunks)
            assistant: dict[str, Any] = {"role": "assistant", "content": message["text"] or None}
            if message["calls"]:
                assistant["tool_calls"] = [{"id": c["id"] or f"call_{i}", "type": "function",
                                            "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}}
                                           for i, c in enumerate(message["calls"])]
            history.append(assistant)
            if not message["calls"]:
                return
            for call in assistant["tool_calls"]:
                try:
                    args = json.loads(call["function"]["arguments"] or "{}")
                except ValueError:
                    ok, out = False, "Error: the arguments were not valid JSON; send them again as a JSON object."
                else:
                    ok, out = await run.use_tool(call["function"]["name"], args, call["id"])
                history.append({"role": "tool", "tool_call_id": call["id"], "content": out})
    raise RuntimeError(f"stopped after {MAX_ROUNDS} tool rounds")
