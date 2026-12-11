"""``/api/studio/vscode``: install, start and open VS Code (desktop app only, like automations)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from backend.automations.router import _require_enabled

from .proxy import COOKIE, PREFIX
from .runtime import VsCode


class Open(BaseModel):
    folder: str = ""


def build_vscode_router(home: Path) -> tuple[APIRouter, VsCode]:
    code = VsCode(home / "vscode")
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
    def open_folder(payload: Open) -> Any:
        """Start VS Code (if needed) on a folder and give this window its cookie."""
        try:
            code.start(payload.folder.strip())
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        folder = str(code.folder())
        response = JSONResponse({**code.status(), "path": f"{PREFIX}/", "folder": folder})
        response.set_cookie(COOKIE, code.proxy_key, path=PREFIX, httponly=True, samesite="strict")
        return response

    @router.post("/stop", dependencies=[Depends(local)])
    def stop() -> dict[str, Any]:
        code.stop()
        return code.status()

    return router, code
