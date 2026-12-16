"""HTTP API of the assistant (``/api/studio/assistant``), on in the desktop app only (like automations).

    GET  /agents                         agent programs found here, API providers and whether each is ready
    PUT  /providers/{id}                 {api_key?, base_url?, model?}  (a key is stored, never returned)
    GET  /providers/{id}/models          that provider's model list
    GET  /threads?kind=&target=          chats about one notebook or automation
    GET  /threads/{kind}/{id}?target=    one chat's messages
    POST /chat                           {kind, target, thread_id?, agent, model?, mode, text} -> {run_id, thread_id}
    GET  /runs/{id}/events?after=        the run's events (server-sent events, replayable)
    POST /runs/{id}/approvals/{call}     {decision: allow|always|deny}
    POST /runs/{id}/cancel
    GET  /mcp/tools  GET /mcp/instructions  POST /mcp/call   for Vixana's MCP server; X-Vixana-Assistant-Token
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from . import providers
from .agent_core import discover_skills
from .prompts import PROMPTS
from .runs import ChatRun, Thread
from .tools import ToolContext, tools_for

KEEP_RUNS = 40


class ChatPayload(BaseModel):
    kind: str
    target: str
    text: str
    agent: str
    model: str = ""
    mode: str = "ask"
    thread_id: str | None = None


class ProviderPayload(BaseModel):
    api_key: str | None = None
    clear_key: bool = False
    base_url: str | None = None
    model: str | None = None


class DecisionPayload(BaseModel):
    decision: str


def _user(request: Request) -> str:
    from backend.notebooks import _user_id

    return _user_id(request)


def _require_enabled() -> None:
    from backend.automations.service import enabled

    if not enabled():
        raise HTTPException(status_code=404, detail="The assistant is part of the Vixana desktop app")


def workspace_folder(target: str) -> Path:
    """The project folder of a coding chat: an existing folder under the user's home, not the home itself and not a
    hidden folder (~/.ssh and the like)."""
    try:
        folder = Path(target).expanduser().resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Not a project folder") from exc
    home = Path.home().resolve()
    if not folder.is_dir() or folder == home or home not in folder.parents or folder.relative_to(home).parts[0].startswith("."):
        raise HTTPException(status_code=422, detail="Choose a project folder inside your home folder")
    return folder


def build_assistant_router(studio_home: Path, outputs_dir: Path, kernel_pool: Any,
                           automations: Any, n8n: Any = None, library: Any = None,
                           deploy: Any = None, automl_runs: Any = None
                           ) -> tuple[APIRouter, dict[str, ChatRun]]:
    from backend.notebooks import NotebookFiles

    router = APIRouter(prefix="/studio/assistant", tags=["assistant"])
    gated = [Depends(_require_enabled)]
    files = NotebookFiles(outputs_dir)
    threads_root = studio_home / "assistant" / "threads"
    runs: dict[str, ChatRun] = {}
    by_token: dict[str, ChatRun] = {}
    workspaces: dict[str, Any] = {}

    def context(user: str, kind: str, target: str) -> ToolContext:
        from .notebook_ops import NotebookOpError, NotebookWorkspace

        if kind == "notebook":
            key = f"{user}:{target}"
            ws = workspaces.get(key)
            if ws is None:
                try:
                    ws = NotebookWorkspace(files, kernel_pool, user, target)
                except (NotebookOpError, HTTPException) as exc:
                    raise HTTPException(status_code=404, detail="Notebook not found") from exc
                workspaces[key] = ws
            return ToolContext("notebook", user, ws.rel, notebook=ws, outputs_dir=outputs_dir)
        if kind == "automation":  # an n8n workflow (target: its id, or "new")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", target or ""):
                raise HTTPException(status_code=404, detail="Automation not found")
            return ToolContext("automation", user, target, automations=automations, outputs_dir=outputs_dir,
                               n8n=n8n, library=library)
        if kind == "code":  # a project folder on this computer (target: its path)
            folder = workspace_folder(target)
            return ToolContext("code", user, str(folder), outputs_dir=outputs_dir, library=library, workspace=folder)
        if kind == "studio":  # unified full-access Studio AI (target: "default" or an optional project folder path)
            folder = workspace_folder(target) if target and target != "default" else None
            return ToolContext(
                "studio", user, str(folder) if folder else "default",
                automations=automations, outputs_dir=outputs_dir, n8n=n8n, library=library,
                workspace=folder, notebook_files=files, kernel_pool=kernel_pool,
                deploy=deploy, automl_runs=automl_runs,
            )
        raise HTTPException(status_code=422, detail="kind must be notebook, automation, code or studio")

    # ---------------------------------------------------------------- agents and providers
    @router.get("/agents", dependencies=gated)
    def agents() -> dict[str, Any]:
        return providers.available()

    @router.get("/capabilities", dependencies=gated)
    def capabilities(folder: str = "") -> dict[str, Any]:
        """Live Studio connectors, workspace skills, and MCP plugins for the AI page's + menu."""
        import json as _json
        deploy_info = deploy.status() if deploy is not None else {}
        n8n_running = bool(getattr(getattr(n8n, "n8n", None), "running", lambda: False)()) if n8n is not None else False
        connectors = [
            {"id": "automl", "label": "AutoML Engine", "ready": True, "detail": "Experiments, runs & leaderboards"},
            {"id": "data", "label": "Data & Models", "ready": library is not None, "detail": "Datasets, previews & batch predictions"},
            {"id": "notebooks", "label": "Notebooks & Python", "ready": True, "detail": "Read, edit & execute notebook cells"},
            {"id": "automations", "label": "n8n Automations", "ready": n8n_running, "detail": "Running" if n8n_running else "Starts on demand"},
            {"id": "github", "label": "GitHub", "ready": bool(deploy_info.get("github")), "detail": deploy_info.get("github") or "Connect in Deploy"},
            {"id": "deploy", "label": "Coolify Deploy", "ready": bool(deploy_info.get("connected")), "detail": deploy_info.get("url") or "Not connected"},
        ]
        plugins: list[dict[str, str]] = []
        roots: list[Path] = []
        if folder:
            try:
                roots.append(workspace_folder(folder))
            except HTTPException:
                pass
        # also discover plugins in the app's own repo
        repo_root = Path(__file__).resolve().parents[2]
        if repo_root not in roots:
            roots.append(repo_root)
        skills = discover_skills(roots[0] if folder and roots else None)
        seen_plugins: set[str] = set()
        for root in roots:
            mcp_file = root / ".mcp.json"
            if mcp_file.is_file():
                try:
                    data = _json.loads(mcp_file.read_text(encoding="utf-8"))
                    servers = data.get("mcpServers") if isinstance(data, dict) else {}
                    if isinstance(servers, dict):
                        for pname, cfg in servers.items():
                            if pname in seen_plugins:
                                continue
                            seen_plugins.add(pname)
                            kind = "http" if isinstance(cfg, dict) and cfg.get("url") else "stdio"
                            plugins.append({"name": str(pname), "type": kind, "source": mcp_file.parent.name})
                except Exception:  # noqa: BLE001
                    pass
        return {"connectors": connectors, "skills": skills, "plugins": plugins}

    # ---- skill packs (installed on the user's click, from GitHub, into Vixana's skills folder)
    from backend.auth.config import vixana_home as _home

    from .skill_packs import PackError, SkillPacks

    packs = SkillPacks(_home())

    def _local(request: Request) -> None:
        host = request.client.host if request.client else ""
        if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
            raise HTTPException(status_code=403, detail="Skill packs are installed only from this computer")

    @router.get("/skill-packs", dependencies=gated)
    def skill_packs() -> dict[str, Any]:
        return {"packs": packs.status(), "folder": str(packs.root)}

    @router.post("/skill-packs/{pack_id}/install", dependencies=gated)
    def install_pack(pack_id: str, request: Request, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        _local(request)
        try:
            return packs.install(pack_id, str((payload or {}).get("url") or ""))
        except PackError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.post("/skill-packs/{pack_id}/update", dependencies=gated)
    def update_pack(pack_id: str, request: Request) -> dict[str, Any]:
        _local(request)
        try:
            return packs.update(pack_id)
        except PackError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.delete("/skill-packs/{pack_id}", dependencies=gated)
    def remove_pack(pack_id: str, request: Request) -> dict[str, Any]:
        _local(request)
        try:
            return {"removed": packs.remove(pack_id)}
        except PackError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.put("/automation-agent", dependencies=gated)
    def set_automation_agent(payload: dict[str, Any]) -> dict[str, Any]:
        """Which agent runs n8n's assistant: an agent id, ``api:<provider>``, or empty for the first ready one."""
        agent = str(payload.get("agent") or "")
        known = {a["id"] for a in providers.available()["agents"]} | {f"api:{p}" for p in providers.PRESETS}
        if agent and agent not in known:
            raise HTTPException(status_code=422, detail="Unknown agent")
        data = providers.settings()
        data["automation_agent"] = agent
        data["automation_model"] = str(payload.get("model") or "")[:120]
        providers.save_settings(data)
        return providers.available()

    @router.put("/providers/{pid}", dependencies=gated)
    def set_provider(pid: str, payload: ProviderPayload) -> dict[str, Any]:
        if pid not in providers.PRESETS:
            raise HTTPException(status_code=404, detail="Unknown provider")
        if payload.clear_key:
            providers.set_api_key(pid, None)
        elif payload.api_key:
            providers.set_api_key(pid, payload.api_key)
        data = providers.settings()
        entry = data.setdefault("providers", {}).setdefault(pid, {})
        if payload.base_url is not None:
            if payload.base_url and not payload.base_url.startswith(("http://", "https://")):
                raise HTTPException(status_code=422, detail="The address must start with http:// or https://")
            entry["base_url"] = payload.base_url.rstrip("/")
        if payload.model is not None:
            entry["model"] = payload.model
        providers.save_settings(data)
        return next(p for p in providers.available()["providers"] if p["id"] == pid)

    @router.get("/providers/{pid}/models", dependencies=gated)
    async def provider_models(pid: str) -> dict[str, Any]:
        if pid not in providers.PRESETS:
            raise HTTPException(status_code=404, detail="Unknown provider")
        try:
            return {"models": await providers.list_models(pid)}
        except Exception as exc:  # noqa: BLE001 - shown in the settings
            raise HTTPException(status_code=502, detail=f"Could not list the models: {str(exc)[:300]}") from exc

    # ---------------------------------------------------------------- installing and signing in to agent programs
    jobs: dict[str, Any] = {}

    @router.get("/agents/{agent}/status", dependencies=gated)
    async def agent_status(agent: str) -> dict[str, Any]:
        from . import setup

        try:
            return await setup.status(agent)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown agent") from exc

    @router.post("/agents/{agent}/{action}", dependencies=gated)
    async def agent_setup(agent: str, action: str) -> dict[str, Any]:
        from . import setup

        if action not in ("install", "login"):
            raise HTTPException(status_code=404, detail="Unknown action")
        try:
            job = setup.start(agent, action)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown agent") from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        jobs[job.id] = job
        return job.view()

    def _job(job_id: str) -> Any:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Not found")
        return job

    @router.get("/setup/{job_id}", dependencies=gated)
    def setup_job(job_id: str) -> dict[str, Any]:
        return _job(job_id).view()

    @router.post("/setup/{job_id}/input", dependencies=gated)
    async def setup_input(job_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            await _job(job_id).send(str(payload.get("text") or ""))
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _job(job_id).view()

    @router.post("/setup/{job_id}/cancel", dependencies=gated)
    async def setup_cancel(job_id: str) -> dict[str, Any]:
        await _job(job_id).cancel()
        return _job(job_id).view()

    @router.post("/open-url", dependencies=gated)
    def open_url(payload: dict[str, Any]) -> dict[str, Any]:
        """Open a sign-in or documentation link in the system browser (the desktop window would open it inside
        itself). Only http(s) addresses."""
        import webbrowser

        url = str(payload.get("url") or "")
        if not re.match(r"^https?://[^\s]+$", url):
            raise HTTPException(status_code=422, detail="Only web addresses can be opened")
        return {"opened": webbrowser.open(url)}

    # ---------------------------------------------------------------- threads
    @router.get("/threads", dependencies=gated)
    def list_threads(kind: str, target: str, request: Request) -> dict[str, Any]:
        return {"threads": Thread.listing(threads_root, _user(request), kind, target)}

    @router.get("/threads/{kind}/{tid}", dependencies=gated)
    def get_thread(kind: str, tid: str, target: str, request: Request) -> dict[str, Any]:
        try:
            thread = Thread.open(threads_root, _user(request), kind, target, tid)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Chat not found") from exc
        live = next((r for r in runs.values() if r.thread.id == tid and r.status == "running"), None)
        return {"id": thread.id, "agent": thread.data.get("agent"), "model": thread.data.get("model"),
                "messages": thread.data.get("messages", []), "running": live.id if live else None,
                "agent_models": thread.state.get("acp_models", [])}

    # ---------------------------------------------------------------- chat
    @router.post("/chat", dependencies=gated)
    async def chat(payload: ChatPayload, request: Request) -> dict[str, Any]:
        user = _user(request)
        text = payload.text.strip()
        if not text:
            raise HTTPException(status_code=422, detail="Write a message")
        ctx = context(user, payload.kind, payload.target)
        try:
            thread = Thread.open(threads_root, user, payload.kind, ctx.target, payload.thread_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Chat not found") from exc
        if any(r.thread.id == thread.id and r.status == "running" for r in runs.values()):
            raise HTTPException(status_code=409, detail="The assistant is still working on this chat")
        agent = payload.agent
        if agent.startswith("api:"):
            pid = agent[4:]
            if pid not in providers.PRESETS:
                raise HTTPException(status_code=422, detail="Unknown provider")
            cfg = providers.provider_config(pid)
            if not cfg.get("no_key") and not providers.api_key(pid):
                raise HTTPException(status_code=422, detail=f"Add your {cfg['label']} key in Settings › AI agents")
        else:
            try:
                providers.agent_command(agent)
            except KeyError as exc:
                raise HTTPException(status_code=422, detail="Unknown agent") from exc
            except FileNotFoundError as exc:
                raise HTTPException(status_code=422, detail=f"{exc} is not installed on this computer") from exc
        thread.add_user(text, agent, payload.model)
        thread.save()
        run = ChatRun(ctx, thread, agent, payload.model, "auto" if payload.mode == "auto" else "ask")
        runs[run.id] = run
        by_token[run.token] = run
        for old in [r for r in runs.values() if r.status != "running"][:-KEEP_RUNS]:
            runs.pop(old.id, None)
            by_token.pop(old.token, None)
        # the address Vixana's MCP server calls back: this API's own root, however it is mounted (/api in the app)
        base_url = str(request.url).split("/studio/assistant/")[0]
        ctx.api_base = base_url  # for tools that start work through this backend's own API (start_experiment)
        ctx.api_headers = {k: v for k in ("authorization", "cookie") if (v := request.headers.get(k))}
        run.task = asyncio.create_task(_drive(run, agent, text, base_url))
        return {"run_id": run.id, "thread_id": thread.id}

    async def _drive(run: ChatRun, agent: str, text: str, base_url: str) -> None:
        from .agents import run_agent
        from .loop import run_api

        try:
            if agent.startswith("api:"):
                await run_api(run, agent[4:], text)
            else:
                await run_agent(run, agent, text, base_url)
            run.finish("ok")
        except asyncio.CancelledError:
            run.finish("cancelled")
        except Exception as exc:  # noqa: BLE001 - shown in the panel
            run.finish("error", f"{exc}" if str(exc) else type(exc).__name__)
        finally:
            by_token.pop(run.token, None)

    def _run(run_id: str, request: Request) -> ChatRun:
        run = runs.get(run_id)
        if run is None or run.ctx.user != _user(request):
            raise HTTPException(status_code=404, detail="Run not found")
        return run

    @router.get("/runs/{run_id}/events", dependencies=gated)
    async def events(run_id: str, request: Request, after: int = 0) -> StreamingResponse:
        run = _run(run_id, request)

        async def stream():
            seq = max(0, after)
            while True:
                batch = await run.wait_events(seq)
                for event in batch:
                    yield f"data: {json.dumps(event, default=str)}\n\n"
                seq += len(batch)
                if run.status != "running" and seq >= len(run.events):
                    return
                if not batch:
                    yield ": keep-alive\n\n"
                if await request.is_disconnected():
                    return

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @router.post("/runs/{run_id}/approvals/{call_id}", dependencies=gated)
    def decide(run_id: str, call_id: str, payload: DecisionPayload, request: Request) -> dict[str, Any]:
        if payload.decision not in ("allow", "always", "deny"):
            raise HTTPException(status_code=422, detail="decision must be allow, always or deny")
        return {"ok": _run(run_id, request).decide(call_id, payload.decision)}

    @router.post("/runs/{run_id}/cancel", dependencies=gated)
    async def cancel(run_id: str, request: Request) -> dict[str, Any]:
        await _run(run_id, request).cancel()
        return {"ok": True}

    # ---------------------------------------------------------------- for Vixana's MCP server
    def _by_token(request: Request) -> ChatRun:
        run = by_token.get(request.headers.get("x-vixana-assistant-token", ""))
        if run is None or run.status != "running":
            raise HTTPException(status_code=403, detail="This chat has ended; start a new message in Vixana")
        return run

    @router.get("/mcp/tools", dependencies=gated)
    def mcp_tools(request: Request) -> dict[str, Any]:
        run = _by_token(request)
        return {"tools": [{"name": t.name, "description": t.description, "inputSchema": t.schema,
                           "annotations": {"readOnlyHint": t.risk == "read"}} for t in tools_for(run.ctx.kind)]}

    @router.get("/mcp/instructions", dependencies=gated)
    def mcp_instructions(request: Request) -> dict[str, Any]:
        return {"text": PROMPTS[_by_token(request).ctx.kind]}

    @router.post("/mcp/call", dependencies=gated)
    async def mcp_call(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        run = _by_token(request)
        ok, text = await run.use_tool(str(payload.get("name") or ""), payload.get("arguments") or {})
        return {"ok": ok, "text": text}

    return router, runs
