"""``/api/studio/n8n``: install, start and sign in to the local n8n (desktop app only, like automations)."""

from __future__ import annotations

import hmac
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from backend.assistant import bridge
from backend.automations.router import _require_enabled

from . import vixana_mcp
from .sandbox import build_sandbox_router
from .proxy import PROXY_COOKIE
from .runtime import BASE_PATH, N8n


def _base_url(request: Request) -> str:
    return str(request.base_url).split("/api/", 1)[0].rstrip("/")


def build_n8n_router(studio_home: Path, repo_root: Path, log_dir: Path) -> tuple[APIRouter, N8n]:
    n8n = N8n(studio_home / "n8n", extensions=repo_root / "n8n-nodes-vixana", log_dir=log_dir)
    router = APIRouter(prefix="/studio/n8n", tags=["n8n"], dependencies=[Depends(_require_enabled)])
    router.include_router(build_sandbox_router(n8n.sandboxes))

    @router.get("/status")
    def status() -> dict[str, Any]:
        return n8n.status()

    @router.post("/install")
    async def install(request: Request) -> dict[str, Any]:
        if n8n.running():
            raise HTTPException(409, "n8n is running; it is already installed")
        if not n8n.backend_url:
            n8n.backend_url = _base_url(request)
        return n8n.install().view()

    @router.post("/install/cancel")
    async def cancel() -> dict[str, Any]:
        if n8n.job is not None:
            await n8n.job.cancel()
        return n8n.status()

    def who(request: Request) -> None:
        user = getattr(request.state, "user", None) or {}
        n8n.set_user(str(user.get("id") or "local"), str(user.get("display_name") or user.get("email") or "Vixana"))

    @router.post("/start")
    def start(request: Request) -> dict[str, Any]:
        if not n8n.backend_url:
            n8n.backend_url = _base_url(request)
        who(request)
        try:
            n8n.start()
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        return n8n.status()

    @router.get("/workflows")
    def workflows() -> dict[str, Any]:
        """All automations (n8n workflows), read from n8n's database, so the Data section lists them whether or not
        n8n is running."""
        return {"workflows": n8n.stored_workflows(), "running": n8n.running(), "installed": bool(n8n.installed_version())}

    @router.post("/workflows/{wid}/active")
    def toggle_workflow(wid: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", wid):
            raise HTTPException(422, "bad workflow id")
        if not n8n.running():
            raise HTTPException(409, "n8n is not running")
        from .client import N8nClient
        active = bool(payload.get("active"))
        try:
            N8nClient(n8n).api("POST", f"/workflows/{wid}/{'activate' if active else 'deactivate'}")
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, str(exc)[:300]) from exc
        return {"id": wid, "active": active}

    @router.delete("/workflows/{wid}")
    def delete_workflow(wid: str) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", wid):
            raise HTTPException(422, "bad workflow id")
        if not n8n.running():
            raise HTTPException(409, "n8n is not running")
        from .client import N8nClient
        try:
            N8nClient(n8n).api("DELETE", f"/workflows/{wid}")
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, str(exc)[:300]) from exc
        return {"deleted": True, "id": wid}

    focus: dict[str, Any] = {"id": "", "name": ""}

    @router.post("/focus")
    def set_focus(payload: dict[str, Any]) -> dict[str, Any]:
        """The workflow open in the editor beside the assistant: the bridge tells the assistant about it."""
        wid = str(payload.get("workflow_id") or "")
        if wid and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", wid):
            raise HTTPException(422, "bad workflow id")
        if wid != focus["id"]:
            focus.update(id=wid, name="")
            if wid and n8n.running():
                try:
                    from .client import N8nClient

                    focus["name"] = str(N8nClient(n8n).workflow(wid).get("name") or "")
                except Exception:  # noqa: BLE001 - the id alone still helps
                    pass
        return {"ok": True}

    @router.post("/stop")
    def stop() -> dict[str, Any]:
        n8n.stop()
        return n8n.status()

    @router.post("/session")
    def session(request: Request) -> Any:
        """Sign the browser in to n8n as the local owner (n8n's own cookie, for ``/n8n``)."""
        if not n8n.running():
            raise HTTPException(409, "n8n is not running")
        who(request)
        try:
            name, value = n8n.login_cookie()
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        response = JSONResponse({"ok": True, "path": BASE_PATH + "/"})
        response.set_cookie(name, value, path=BASE_PATH, httponly=True, samesite="lax")
        response.set_cookie(PROXY_COOKIE, n8n.proxy_key, path=BASE_PATH, httponly=True, samesite="strict")
        return response

    # ---------------------------------------------------------------------------------------- n8n's assistant
    # These are called by n8n itself (no Vixana session): the model bridge with the key Vixana gave n8n, the tools
    # at an address holding a per-start secret.
    def bridge_auth(request: Request) -> None:
        given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not given or not hmac.compare_digest(given, n8n.bridge_token):
            raise HTTPException(401, "not n8n")

    @router.get("/bridge/v1/models")
    def bridge_models(request: Request) -> dict[str, Any]:
        bridge_auth(request)
        return {"object": "list", "data": [{"id": bridge.MODEL_ID, "object": "model", "owned_by": "vixana"}]}

    @router.post("/bridge/v1/responses")
    def bridge_responses(request: Request) -> Any:
        bridge_auth(request)  # Chat Completions only: n8n falls back to it on 404
        return JSONResponse({"error": {"message": "use /chat/completions", "type": "not_found"}}, status_code=404)

    @router.post("/bridge/v1/chat/completions")
    async def bridge_chat(request: Request) -> Any:
        bridge_auth(request)
        body = await request.json()
        try:
            agent, model = bridge.chosen_agent()
            context = bridge.vixana_context(n8n.library, n8n.user) if n8n.library else bridge.VIXANA_SYSTEM
            if focus["id"]:
                context += (f"\n\nThe user has the workflow \"{focus['name'] or focus['id']}\" (id {focus['id']}) open in "
                            "the editor next to this chat: \"this workflow\" means that one; change it rather than "
                            "making a new one unless they ask for a new one.")
            body = {**body, "messages": bridge.with_context(body.get("messages") or [], context)}
            if agent.startswith("api:"):
                upstream = await bridge.via_api(agent[4:], model, body)
                client = upstream.extensions.get("vixana_client")

                async def relay() -> Any:
                    try:
                        async for chunk in upstream.aiter_raw():
                            yield chunk
                    finally:
                        await upstream.aclose()
                        if client is not None:
                            await client.aclose()

                return StreamingResponse(relay(), status_code=upstream.status_code,
                                         media_type=upstream.headers.get("content-type", "application/json"))
            system, prompt = bridge.render_prompt(body)
            text = await bridge.agent_complete(agent, model, system, prompt)
            content, calls = bridge.parse_envelope(text)
            result = bridge.completion(content, calls, bridge.MODEL_ID)
            if body.get("stream"):
                return StreamingResponse(bridge.stream_of(result), media_type="text/event-stream")
            return result
        except (bridge.BridgeError, KeyError, FileNotFoundError) as exc:
            message = str(exc) if isinstance(exc, bridge.BridgeError) else f"the chosen agent is not available ({exc})"
            return JSONResponse({"error": {"message": message, "type": "vixana_bridge"}}, status_code=502)

    @router.post("/mcp/{key}")
    async def mcp(key: str, request: Request) -> Any:
        if not hmac.compare_digest(key, n8n.mcp_key) or n8n.library is None:
            raise HTTPException(404, "not found")
        message = await request.json()
        if isinstance(message, list):
            answers = [a for a in [await vixana_mcp.handle(n8n.library, n8n.user, m) for m in message] if a]
            return JSONResponse(answers) if answers else Response(status_code=202)
        answer = await vixana_mcp.handle(n8n.library, n8n.user, message)
        return JSONResponse(answer) if answer else Response(status_code=202)

    @router.get("/mcp/{key}")
    def mcp_stream(key: str) -> Any:
        return Response(status_code=405)  # JSON answers only, no server-sent stream

    return router, n8n
