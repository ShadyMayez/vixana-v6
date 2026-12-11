"""Which agents the assistant can use, and their settings.

Two kinds:

- **API providers**, driven by Vixana's own agent loop (``loop.py``): Anthropic through the official ``anthropic``
  SDK; OpenRouter, OpenAI, xAI (Grok), Groq, Google Gemini, Ollama and any other OpenAI-compatible endpoint through
  their chat-completions API. Keys are typed by the user in the app and kept in ``<VIXANA_HOME>/assistant/
  secrets.json`` (mode 600); the page only ever sees whether a key is set and its last four characters.
- **Agent programs** on this computer, run by Vixana with its tools attached (``agents.py``): Claude Code
  (``claude``), Codex (``codex``), Antigravity (``agy``, over the Agent Client Protocol), OpenCode (``opencode
  acp``) and any other ACP agent command. They use their own sign-in; Vixana never sees it.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path
from typing import Any

PRESETS: dict[str, dict[str, Any]] = {
    "anthropic": {"label": "Anthropic (Claude)", "kind": "anthropic", "base_url": "https://api.anthropic.com",
                  "default_model": "claude-opus-5-5", "key_hint": "sk-ant-…", "keys_url": "https://console.anthropic.com/settings/keys"},
    "openrouter": {"label": "OpenRouter", "kind": "openai", "base_url": "https://openrouter.ai/api/v1",
                   "key_hint": "sk-or-…", "keys_url": "https://openrouter.ai/keys"},
    "openai": {"label": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "key_hint": "sk-…",
               "keys_url": "https://platform.openai.com/api-keys"},
    "xai": {"label": "xAI (Grok)", "kind": "openai", "base_url": "https://api.x.ai/v1", "key_hint": "xai-…",
            "keys_url": "https://console.x.ai"},
    "groq": {"label": "Groq", "kind": "openai", "base_url": "https://api.groq.com/openai/v1", "key_hint": "gsk_…",
             "keys_url": "https://console.groq.com/keys"},
    "gemini": {"label": "Google Gemini", "kind": "openai",
               "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "key_hint": "AIza…",
               "keys_url": "https://aistudio.google.com/apikey"},
    "ollama": {"label": "Ollama (this computer)", "kind": "openai", "base_url": "http://127.0.0.1:11434/v1",
               "no_key": True},
    "custom": {"label": "Other (OpenAI-compatible)", "kind": "openai", "base_url": "", "custom_url": True},
}

AGENTS: dict[str, dict[str, Any]] = {
    "antigravity": {"label": "Antigravity", "command": "agy", "args": ["acp"], "kind": "acp",
                    "note": "Uses your Antigravity sign-in (Agent Client Protocol)."},
    "claude-code": {"label": "Claude Code", "command": "claude", "kind": "claude",
                    "note": "Uses your Claude Code sign-in."},
    "codex": {"label": "Codex", "command": "codex", "kind": "codex", "note": "Uses your Codex sign-in."},
    "opencode": {"label": "OpenCode", "command": "opencode", "args": ["acp"], "kind": "acp",
                 "note": "Uses OpenCode's own providers (Agent Client Protocol)."},
}


def assistant_home() -> Path:
    from backend.auth.config import vixana_home

    return vixana_home() / "assistant"


def _settings_path() -> Path:
    return assistant_home() / "settings.json"


def _secrets_path() -> Path:
    return assistant_home() / "secrets.json"


def _read(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_private(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1)
    os.replace(tmp, path)


def settings() -> dict[str, Any]:
    return _read(_settings_path())


def save_settings(data: dict[str, Any]) -> None:
    _write_private(_settings_path(), data)


def api_key(provider: str) -> str:
    """The key for ``provider``: the one saved in the app, else the usual environment variable."""
    saved = _read(_secrets_path()).get(provider, "")
    if saved:
        return saved
    env = {"anthropic": "ANTHROPIC_API_KEY", "openrouter": "OPENROUTER_API_KEY", "openai": "OPENAI_API_KEY",
           "xai": "XAI_API_KEY", "groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY"}.get(provider)
    return os.environ.get(env, "") if env else ""


def set_api_key(provider: str, key: str | None) -> None:
    secrets = _read(_secrets_path())
    if key:
        secrets[provider] = key.strip()
    else:
        secrets.pop(provider, None)
    _write_private(_secrets_path(), secrets)


def provider_config(provider: str) -> dict[str, Any]:
    if provider not in PRESETS:
        raise KeyError(provider)
    preset = PRESETS[provider]
    saved = (settings().get("providers") or {}).get(provider) or {}
    return {"id": provider, **preset, "base_url": saved.get("base_url") or preset["base_url"],
            "model": saved.get("model") or preset.get("default_model", "")}


def _cli(command: str) -> str | None:
    """A command on PATH, or in the usual per-user folders (a desktop app may start with a short PATH)."""
    found = shutil.which(command)
    if found:
        return found
    home = Path.home()
    for folder in (home / ".local" / "bin", home / ".npm-global" / "bin", home / ".bun" / "bin",
                   home / ".gemini" / "bin", Path("/usr/local/bin")):
        candidate = folder / command
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def unreachable_claude_server() -> str | None:
    """Claude Code can be set to send requests to another server (``ANTHROPIC_BASE_URL``, in the environment or its
    settings). When that is a server on this computer that is not running, it waits without answering: say so at once.
    Only the address is read; no key or token."""
    import socket
    from urllib.parse import urlsplit

    url = os.environ.get("ANTHROPIC_BASE_URL") or ""
    try:
        data = json.loads((Path.home() / ".claude" / "settings.json").read_text(encoding="utf-8"))
        url = str((data.get("env") or {}).get("ANTHROPIC_BASE_URL") or url)
    except (OSError, ValueError, AttributeError):
        pass
    parts = urlsplit(url)
    if parts.hostname not in ("localhost", "127.0.0.1", "::1"):
        return None
    try:
        with socket.create_connection((parts.hostname, parts.port or 80), timeout=1.5):
            return None
    except OSError:
        return (f"Claude Code is set to use a server on this computer ({parts.hostname}:{parts.port}) that is not "
                "running. Start it, or remove ANTHROPIC_BASE_URL from ~/.claude/settings.json to use your Claude account.")


def claude_account_args() -> list[str]:
    """When Claude Code's own settings point at a server on this computer that is not running, run it without those
    settings, on the Claude account signed in here. The user's settings file is not changed."""
    return ["--setting-sources", "project,local"] if unreachable_claude_server() else []


def codex_model_refused(text: str) -> bool:
    """Codex's settings name a model the signed-in account cannot use."""
    return "model_not_found" in text or "model is not supported" in text or "' model is not supported" in text


def available() -> dict[str, Any]:
    """Agents found on this computer and API providers with their settings (no keys)."""
    agents = []
    for aid, spec in AGENTS.items():
        path = _cli(spec["command"])
        from .setup import DOCS, install_command

        agents.append({"id": aid, "label": spec["label"], "kind": spec["kind"], "available": path is not None,
                       "path": path, "note": spec["note"], "docs": DOCS.get(aid, ""),
                       "can_install": install_command(aid) is not None,
                       "install_command": " ".join(install_command(aid) or [])[-160:]})
    custom = (settings().get("acp_agents") or [])
    for item in custom:
        agents.append({"id": f"acp:{item['name']}", "label": item["name"], "kind": "acp",
                       "available": _cli(item["command"]) is not None, "path": item["command"],
                       "note": "Your own ACP agent command."})
    providers = []
    for pid in PRESETS:
        cfg = provider_config(pid)
        key = api_key(pid)
        providers.append({"id": pid, "label": cfg["label"], "kind": cfg["kind"], "base_url": cfg["base_url"],
                          "model": cfg["model"], "needs_key": not cfg.get("no_key"),
                          "key_set": bool(key), "key_tail": key[-4:] if len(key) >= 8 else "",
                          "key_hint": cfg.get("key_hint", ""), "keys_url": cfg.get("keys_url", ""),
                          "custom_url": bool(cfg.get("custom_url")),
                          # a keyless provider (a local Ollama) is ready only once the user chose a model for it,
                          # so a model on this computer never runs unless the user asked for it
                          "ready": bool(cfg["base_url"]) and (bool(key) or (bool(cfg.get("no_key")) and bool(
                              ((settings().get("providers") or {}).get(pid) or {}).get("model"))))})
    data = settings()
    return {"agents": agents, "providers": providers,
            # the agent behind n8n's assistant in Automations (backend/assistant/bridge.py); empty: the first ready
            "automation_agent": data.get("automation_agent") or "", "automation_model": data.get("automation_model") or ""}


def agent_command(agent_id: str) -> tuple[dict[str, Any], list[str]]:
    """The spec and the command line of an agent program."""
    if agent_id.startswith("acp:"):
        name = agent_id[4:]
        item = next((a for a in settings().get("acp_agents") or [] if a["name"] == name), None)
        if item is None:
            raise KeyError(agent_id)
        path = _cli(item["command"])
        if path is None:
            raise FileNotFoundError(item["command"])
        return {"label": name, "kind": "acp"}, [path, *item.get("args", [])]
    spec = AGENTS[agent_id]
    path = _cli(spec["command"])
    if path is None:
        raise FileNotFoundError(spec["command"])
    extra = claude_account_args() if spec["kind"] == "claude" else []
    return spec, [path, *spec.get("args", []), *extra]


async def list_models(provider: str) -> list[str]:
    """The provider's own model list (``GET /models``); the user picks one, so no model name is guessed."""
    import httpx

    cfg = provider_config(provider)
    key = api_key(provider)
    if cfg["kind"] == "anthropic":
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=key or None)
        page = await client.models.list(limit=100)
        return [m.id for m in page.data]
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(cfg["base_url"].rstrip("/") + "/models", headers=headers)
        response.raise_for_status()
        data = response.json()
    items = data.get("data") if isinstance(data, dict) else data
    return sorted({str(m.get("id")) for m in items or [] if isinstance(m, dict) and m.get("id")})
