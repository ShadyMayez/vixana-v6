"""``/api/studio/vscode``: install, start and open VS Code (desktop app only, like automations)."""

from __future__ import annotations

import hmac
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from backend.automations.router import _require_enabled

from .proxy import COOKIE, PREFIX
from .projects import Projects
from .runtime import VsCode
from .tools import CodeTools, github_webhook


class Open(BaseModel):
    folder: str = ""
    theme: str = ""  # "light" | "dark": the app's, so the editor matches it


class ProjectPath(BaseModel):
    path: str


class Clone(BaseModel):
    url: str


class AgentOpen(BaseModel):
    agent: str  # claude-code | codex


class Webhook(BaseModel):
    repo: str
    address: str


def build_vscode_router(home: Path, *, library: Any, n8n: Any, client: Any, deploy: Any) -> tuple[APIRouter, VsCode]:
    code = VsCode(home / "vscode")
    projects = Projects(home / "vscode", code.projects)
    tools = CodeTools(home / "vscode", library=library, n8n=n8n, client=client)
    # the default project is Vixana's own, so the agents' tools are added to it; other folders only when asked
    code.before_start = lambda folder: tools.plug(folder) if folder == code.projects.resolve() else None
    router = APIRouter(prefix="/studio/vscode", tags=["vscode"], dependencies=[Depends(_require_enabled)])

    def local(request: Request) -> None:
        """A terminal is only for the person at this computer: no other site, and no call from the network."""
        origin = request.headers.get("origin")
        host = request.url.hostname or ""
        if host not in ("127.0.0.1", "localhost", "::1") or (
                origin is not None and origin.split("://", 1)[-1] != request.headers.get("host")):
            raise HTTPException(403, "VS Code can only be opened on this computer")

    @router.get("/status")
    def status() -> dict[str, Any]:
        return code.status()

    @router.post("/install", dependencies=[Depends(local)])
    def install() -> dict[str, Any]:
        try:
            return code.install()
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/open", dependencies=[Depends(local)])
    def open_folder(payload: Open, request: Request) -> Any:
        """Start VS Code (if needed) on a folder and give this window its cookie."""
        tools.connect(n8n.backend_url or str(request.base_url).split("/api/", 1)[0])
        try:
            code.start(payload.folder.strip(), payload.theme)
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        folder = str(code.folder())
        try:
            projects.touch(folder)  # opened folders are remembered (Data › Projects)
        except ValueError:
            pass
        response = JSONResponse({**code.status(), "path": f"{PREFIX}/", "folder": folder})
        response.set_cookie(COOKIE, code.proxy_key, path=PREFIX, httponly=True, samesite="strict")
        return response

    # ---- the projects list (Data › Projects)
    @router.get("/projects")
    def list_projects() -> dict[str, Any]:
        return {"projects": projects.list(), "default": str(code.projects), "clone": projects.clone_job}

    @router.post("/projects", dependencies=[Depends(local)])
    def add_project(payload: ProjectPath) -> dict[str, Any]:
        try:
            return projects.touch(payload.path, opened=False)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.delete("/projects", dependencies=[Depends(local)])
    def remove_project(path: str) -> dict[str, Any]:
        return {"removed": projects.remove(path)}  # the folder itself is never touched

    @router.get("/browse", dependencies=[Depends(local)])
    def browse(path: str = "") -> dict[str, Any]:
        try:
            return projects.browse(path)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post("/projects/clone", dependencies=[Depends(local)])
    def clone_project(payload: Clone) -> dict[str, Any]:
        try:
            return projects.clone(payload.url)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.get("/agents")
    def agents() -> dict[str, Any]:
        """Which coding agents have their own panel in the editor (Claude Code, Codex)."""
        return {"agents": code.agents(), "running": code.running()}

    @router.post("/agent", dependencies=[Depends(local)])
    def open_agent(payload: AgentOpen) -> dict[str, Any]:
        """Open the agent's own panel in the editor, so the person gets that agent's own interface."""
        from .bridge import COMMANDS

        if payload.agent not in COMMANDS:
            raise HTTPException(422, "that agent has no panel in the editor")
        if not code.running():
            raise HTTPException(409, "open Code first")
        return {"opened": code.command(payload.agent)}

    @router.post("/stop", dependencies=[Depends(local)])
    def stop() -> dict[str, Any]:
        code.stop()
        return code.status()

    def run(call: Any) -> Any:
        try:
            return call()
        except Exception as exc:  # noqa: BLE001 - shown in the app
            raise HTTPException(409, str(exc)) from exc

    @router.post("/plug", dependencies=[Depends(local)])
    def plug() -> dict[str, Any]:
        return {"written": run(lambda: tools.plug(code.folder()))}

    @router.post("/automations", dependencies=[Depends(local)])
    def export() -> dict[str, Any]:
        return {"written": run(lambda: tools.export(code.folder()))}

    @router.post("/webhook", dependencies=[Depends(local)])
    def webhook(payload: Webhook) -> dict[str, Any]:
        return run(lambda: github_webhook(deploy._gh, payload.repo, payload.address))

    # the coding agents (their MCP server posts here, with the token from Vixana's private file)
    @router.post("/mcp")
    async def mcp(request: Request) -> Any:
        token, given = tools.token(), request.headers.get("x-vixana-code-token", "")
        if not token or not given or not hmac.compare_digest(given, token):
            raise HTTPException(401, "not a Vixana coding agent")
        answer = await tools.handle(await request.json())
        return JSONResponse(answer) if answer else Response(status_code=202)

    code.tools = tools
    return router, code
