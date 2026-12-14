"""What plugs VS Code's coding agents (Claude Code, Codex) into Vixana.

- Vixana's tools over MCP: models, datasets (also preparing a new version), and the automations (read, create,
  change, switch on, see runs).
- ``plug``: tells the project about those tools (``.mcp.json`` for Claude Code, ``.codex/config.toml`` for Codex).
  Neither holds a secret.
- Automations as files in the project (``automations/*.json``), so they are versioned with the code.
- A GitHub webhook for a repository, added with the user's own ``gh`` sign-in.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import shutil
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from backend.n8n import vixana_mcp

S = vixana_mcp._schema
ID = {"type": "string"}
TOOLS = vixana_mcp.TOOLS + [
    {"name": "vixana_prepare_dataset", "description": "Make a new version of a dataset by steps (the original stays). "
     "Steps: filter_rows{column,operator,value,keep}, keep_range{start,end}, add_column{name,formula}, "
     "fill_missing{column,method,value}, set_type{column,type}, drop_duplicates{columns}, drop_columns{columns}, "
     "rename{column,to}, sort{column,ascending}, replace{column,find,value}.",
     "inputSchema": S({"dataset": ID, "steps": {"type": "array", "items": {"type": "object"}}, "name": ID},
                      ["dataset", "steps", "name"])},
    {"name": "vixana_workflows", "description": "The automations (n8n workflows) in Vixana.", "inputSchema": S({})},
    {"name": "vixana_workflow", "description": "One automation: its nodes and connections (n8n workflow JSON).",
     "inputSchema": S({"id": ID}, ["id"])},
    {"name": "vixana_save_workflow", "description": "Create an automation, or replace one when 'id' is given. Look up "
     "node types with vixana_find_nodes and vixana_node first. Vixana's nodes: CUSTOM.vixanaModel, "
     "CUSTOM.vixanaData, CUSTOM.vixanaDataPreparation, CUSTOM.vixanaDeploy.",
     "inputSchema": S({"id": ID, "name": ID, "nodes": {"type": "array", "items": {"type": "object"}},
                       "connections": {"type": "object"}}, ["name", "nodes", "connections"])},
    {"name": "vixana_activate_workflow", "description": "Switch an automation on or off. It must be on for its "
     "webhook or schedule to run it.", "inputSchema": S({"id": ID, "active": {"type": "boolean"}}, ["id", "active"])},
    {"name": "vixana_executions", "description": "The latest runs of an automation: each node's status, first items "
     "and error.", "inputSchema": S({"id": ID}, ["id"])},
    {"name": "vixana_find_nodes", "description": "Search n8n's node types.", "inputSchema": S({"query": ID}, ["query"])},
    {"name": "vixana_node", "description": "The parameters of an n8n node type.", "inputSchema": S({"type": ID}, ["type"])},
]


class CodeTools:
    def __init__(self, home: Path, *, library: Any, n8n: Any, client: Any) -> None:
        self.home = home  # <VIXANA_HOME>/vscode
        self.library = library
        self.n8n = n8n  # the local n8n (its user is the library's user)
        self.client = client

    # ---------------------------------------------------------------------------------------- the connection
    @property
    def wrapper(self) -> Path:
        return self.home / "vixana_mcp.py"

    def token(self) -> str:
        try:
            return str(json.loads((self.home / "mcp.json").read_text())["token"])
        except (OSError, ValueError, KeyError):
            return ""

    def connect(self, base_url: str) -> None:
        """Write where the agents reach Vixana (rewritten at each start: the port may differ)."""
        self.home.mkdir(parents=True, exist_ok=True)
        token = self.token() or secrets.token_urlsafe(32)
        url = base_url.replace("://localhost", "://127.0.0.1").rstrip("/") + "/api/studio/vscode/mcp"
        fd = os.open(self.home / "mcp.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as out:
            json.dump({"url": url, "token": token}, out)
        shutil.copyfile(Path(__file__).with_name("stdio_mcp.py"), self.wrapper)

    # ---------------------------------------------------------------------------------------- the tools
    async def call(self, library: Any, user: str, name: str, args: dict[str, Any]) -> Any:
        c = self.client
        if name == "vixana_prepare_dataset":
            saved = await asyncio.to_thread(library.save_prepared, user, str(args["dataset"]), list(args["steps"]),
                                            str(args["name"]))
            return {k: saved.get(k) for k in ("id", "name", "rows", "columns")}
        if name == "vixana_workflows":
            return await asyncio.to_thread(c.workflows)
        if name == "vixana_workflow":
            return await asyncio.to_thread(c.workflow, _wid(args["id"]))
        if name == "vixana_save_workflow":
            wid = _wid(args["id"]) if args.get("id") else None
            return await asyncio.to_thread(c.save_workflow, wid, str(args["name"]), list(args["nodes"]),
                                           dict(args["connections"]))
        if name == "vixana_activate_workflow":
            verb = "activate" if args["active"] else "deactivate"
            await asyncio.to_thread(c.api, "POST", f"/workflows/{_wid(args['id'])}/{verb}")
            return {"id": args["id"], "active": bool(args["active"])}
        if name == "vixana_executions":
            return await asyncio.to_thread(c.executions, _wid(args["id"]))
        if name == "vixana_find_nodes":
            return await asyncio.to_thread(c.find_nodes, str(args["query"]))
        if name == "vixana_node":
            return await asyncio.to_thread(c.node_details, str(args["type"]))
        return await vixana_mcp.call(library, user, name, args)

    async def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        return await vixana_mcp.handle(self.library, self.n8n.user, message, tools=TOOLS, run=self.call)

    # ---------------------------------------------------------------------------------------- the project
    def plug(self, folder: Path) -> list[str]:
        """Add Vixana's tools to a project; what was written. Other settings in those files are kept."""
        command, args = shutil.which("python3") or sys.executable, [str(self.wrapper)]
        written = []
        claude = folder / ".mcp.json"
        try:
            data = json.loads(claude.read_text()) if claude.exists() else {}
        except ValueError as exc:
            raise RuntimeError(f"{claude} is not valid JSON; it was left as it is") from exc
        entry = {"command": command, "args": args}
        if data.get("mcpServers", {}).get("vixana") != entry:
            data.setdefault("mcpServers", {})["vixana"] = entry
            claude.write_text(json.dumps(data, indent=2) + "\n")
            written.append(".mcp.json")
        codex = folder / ".codex" / "config.toml"
        have = codex.read_text() if codex.exists() else ""
        block = f"[mcp_servers.vixana]\ncommand = {json.dumps(command)}\nargs = {json.dumps(args)}\n"
        ours = re.search(r"^\[mcp_servers\.vixana\]\n(?:(?!\[).*\n?)*", have, re.M)
        if ours is None or ours.group(0).strip() != block.strip():  # absent, or from an older install
            codex.parent.mkdir(exist_ok=True)
            if ours:
                text = have[:ours.start()] + block + have[ours.end():]
            else:
                text = f"{have.rstrip()}\n\n{block}" if have.strip() else block
            codex.write_text(text)
            written.append(".codex/config.toml")
        return written

    def export(self, folder: Path) -> list[str]:
        """Each automation as ``automations/<name>-<id>.json`` in the project."""
        target = folder / "automations"
        target.mkdir(exist_ok=True)
        written = []
        for w in self.client.workflows():
            full = self.client.workflow(w["id"])
            slug = re.sub(r"[^a-z0-9]+", "-", str(w["name"]).lower()).strip("-")[:60] or "workflow"
            name = f"{slug}-{_wid(w['id'])}.json"
            body = {k: full.get(k) for k in ("name", "nodes", "connections", "settings")}
            (target / name).write_text(json.dumps(body, indent=2) + "\n")
            written.append(f"automations/{name}")
        return written


def _wid(value: Any) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(value)):
        raise ValueError("not a workflow id")
    return str(value)


def github_webhook(gh: Any, repo: str, address: str) -> dict[str, Any]:
    """Make GitHub call ``address`` on every push to ``repo``. ``gh`` runs the GitHub command line."""
    parts = urlsplit(address.strip())
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}", repo):
        raise RuntimeError("choose a repository")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise RuntimeError("paste the webhook's address, like https://your-server/webhook/…")
    if parts.hostname in ("localhost", "127.0.0.1", "::1") or parts.hostname.endswith(".local"):
        raise RuntimeError("GitHub cannot reach this computer: use the address of a server (see Deploy) or a tunnel")
    out = gh("api", f"repos/{repo}/hooks", "-X", "POST", "-f", "name=web", "-F", "active=true",
             "-f", "events[]=push", "-f", f"config[url]={address.strip()}", "-f", "config[content_type]=json")
    return {"repository": repo, "address": address.strip(), "id": json.loads(out or "{}").get("id")}
