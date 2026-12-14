"""``/api/studio/deploy``: connect Coolify, deploy a repository, follow it (desktop app only, like automations).

``/node/*`` is what the Vixana Deploy node in the local n8n calls, with the token Vixana gave n8n.
"""

from __future__ import annotations

import hmac
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from backend.automations.router import _require_enabled

from .coolify import Deploy, DeployError
from .gateway import Dashboard


class Connection(BaseModel):
    url: str
    token: str = ""


class DashboardAddress(BaseModel):
    address: str = ""


class DeployRequest(BaseModel):
    repo: str
    branch: str = "main"
    server: str
    project: str = ""
    project_name: str = ""
    github_app: str = ""
    port: int = 3000
    private: bool = False


def build_deploy_router(home: Path, *, node_auth: Callable[[], tuple[str, str] | None]) -> tuple[APIRouter, Deploy]:
    deploy = Deploy(home)
    dashboard = Dashboard(home)
    deploy.dashboard = dashboard
    router = APIRouter(prefix="/studio/deploy", tags=["deploy"], dependencies=[Depends(_require_enabled)])

    def run(call: Callable[[], Any]) -> Any:
        try:
            return call()
        except DeployError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.get("/status")
    def status() -> dict[str, Any]:
        return deploy.status()

    @router.put("/connection")
    def connect(payload: Connection) -> dict[str, Any]:
        return run(lambda: deploy.connect(payload.url, payload.token))

    @router.delete("/connection")
    def disconnect() -> dict[str, Any]:
        return deploy.disconnect()

    # the real Coolify, shown inside the Deploy tab (gateway.py)
    @router.get("/dashboard")
    def dashboard_status() -> dict[str, Any]:
        return dashboard.status()

    @router.post("/dashboard")
    def dashboard_open(payload: DashboardAddress) -> dict[str, Any]:
        try:
            return dashboard.open(payload.address)
        except (ValueError, OSError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.delete("/dashboard")
    def dashboard_forget() -> dict[str, Any]:
        return dashboard.forget()

    @router.get("/repositories")
    def repositories() -> dict[str, Any]:
        return {"repositories": run(deploy.repositories)}

    @router.get("/targets")
    def targets() -> dict[str, Any]:
        return run(deploy.targets)

    @router.get("/applications")
    def applications() -> dict[str, Any]:
        return {"applications": run(deploy.applications)}

    @router.post("/deploy")
    def start(payload: DeployRequest) -> dict[str, Any]:
        return run(lambda: deploy.deploy(**payload.model_dump()))

    @router.post("/applications/{app}/redeploy")
    def redeploy(app: str) -> dict[str, Any]:
        return run(lambda: deploy.redeploy(app))

    @router.get("/deployments/{deployment}")
    def progress(deployment: str, app: str) -> dict[str, Any]:
        return run(lambda: deploy.progress(deployment, app))

    def node(request: Request) -> None:
        auth = node_auth()
        given = request.headers.get("x-vixana-node-token", "")
        if auth is None or not given or not hmac.compare_digest(given, auth[0]):
            raise HTTPException(401, "not a Vixana node call")

    @router.get("/node/applications")
    def node_applications(request: Request) -> dict[str, Any]:
        node(request)
        return {"applications": run(deploy.applications)}

    @router.post("/node/redeploy/{app}")
    def node_redeploy(app: str, request: Request) -> dict[str, Any]:
        node(request)
        return run(lambda: deploy.redeploy(app))

    return router, deploy
