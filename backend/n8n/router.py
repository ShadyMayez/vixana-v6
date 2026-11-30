"""``/api/studio/n8n``: install, start and sign in to the local n8n (desktop app only, like automations)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from backend.automations.router import _require_enabled

from .proxy import PROXY_COOKIE
from .runtime import BASE_PATH, N8n


def _base_url(request: Request) -> str:
    return str(request.base_url).split("/api/", 1)[0].rstrip("/")


def build_n8n_router(studio_home: Path, repo_root: Path, log_dir: Path) -> tuple[APIRouter, N8n]:
    n8n = N8n(studio_home / "n8n", extensions=repo_root / "n8n-nodes-vixana", log_dir=log_dir)
    router = APIRouter(prefix="/studio/n8n", tags=["n8n"], dependencies=[Depends(_require_enabled)])

    @router.get("/status")
    def status() -> dict[str, Any]:
        return n8n.status()

    @router.post("/install")
    async def install(request: Request) -> dict[str, Any]:
        if n8n.running():
            raise HTTPException(409, "n8n is running; it is already installed")
        n8n.backend_url = _base_url(request)
        return n8n.install().view()

    @router.post("/install/cancel")
    async def cancel() -> dict[str, Any]:
        if n8n.job is not None:
            await n8n.job.cancel()
        return n8n.status()

    @router.post("/start")
    def start(request: Request) -> dict[str, Any]:
        n8n.backend_url = _base_url(request)
        n8n.user = str((getattr(request.state, "user", None) or {}).get("id") or "local")
        try:
            n8n.start()
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        return n8n.status()

    @router.post("/stop")
    def stop() -> dict[str, Any]:
        n8n.stop()
        return n8n.status()

    @router.post("/session")
    def session() -> Any:
        """Sign the browser in to n8n as the local owner (n8n's own cookie, for ``/n8n``)."""
        if not n8n.running():
            raise HTTPException(409, "n8n is not running")
        try:
            name, value = n8n.login_cookie()
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        response = JSONResponse({"ok": True, "path": BASE_PATH + "/"})
        response.set_cookie(name, value, path=BASE_PATH, httponly=True, samesite="lax")
        response.set_cookie(PROXY_COOKIE, n8n.proxy_key, path=BASE_PATH, httponly=True, samesite="strict")
        return response

    return router, n8n
