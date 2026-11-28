"""HTTP API for automations (``/api/studio/automations``), on only in the desktop app (``service.enabled``).

    GET    /status                     {enabled, files_dir}  (always answers, so the Studio knows to hide the page)
    GET    /catalog                    node types and their parameters
    GET    /models                     finished experiments with a saved model
    GET    /  POST /                   list / create
    GET    /{id}  PUT /{id}  DELETE /{id}
    POST   /{id}/run                   start a run ({"rows": [...]} optional); poll /{id}/runs/{run}
    GET    /{id}/runs  GET /{id}/runs/{run}
    POST   /hooks/{id}/{secret}        the webhook trigger; no session needed, the secret is the key
"""

from __future__ import annotations

import asyncio
import json
import secrets
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .engine import WorkflowError
from .nodes import CATALOG, _rows, experiments, records
from .service import Automations, clean_workflow, enabled, trigger_of

HOOK_PREFIX = "/studio/automations/hooks/"
MAX_WEBHOOK_BYTES = 20 * 1024 * 1024


def _user(request: Request) -> str:
    from backend.notebooks import _user_id

    return _user_id(request)


def _require_enabled() -> None:
    if not enabled():
        raise HTTPException(status_code=404, detail="Automations are part of the Vixana desktop app")


def _public(workflow: dict[str, Any], service: Automations) -> dict[str, Any]:
    trigger = trigger_of(workflow)
    return {**workflow, "trigger_type": trigger["type"] if trigger else None,
            "running": service.running(workflow["id"])}


def _rows_from(body: Any) -> pd.DataFrame:
    if isinstance(body, dict) and "rows" in body:
        body = body["rows"]
    table = _rows(body)
    if table.empty and len(table.columns) == 0:
        raise HTTPException(status_code=422, detail="send JSON rows: {\"rows\": [{…}, …]}, a list, or one object")
    return table


def build_automation_router(studio_home: Path, outputs_dir: Path) -> tuple[APIRouter, Automations]:
    service = Automations(studio_home, outputs_dir)
    router = APIRouter(prefix="/studio/automations", tags=["automations"])
    gated = [Depends(_require_enabled)]

    @router.get("/status")
    def status(request: Request) -> dict[str, Any]:
        on = enabled()
        return {"enabled": on, "files_dir": str(service.store.files_dir(_user(request))) if on else None}

    @router.get("/catalog", dependencies=gated)
    def catalog() -> dict[str, Any]:
        return {"nodes": CATALOG}

    @router.get("/models", dependencies=gated)
    def models() -> dict[str, Any]:
        return {"models": experiments(outputs_dir)}

    @router.get("", dependencies=gated)
    def list_workflows(request: Request) -> dict[str, Any]:
        user = _user(request)
        out = []
        for w in service.store.list(user):
            runs = service.store.runs(user, w["id"], limit=1)
            out.append({**{k: w.get(k) for k in ("id", "name", "description", "active", "updated_at")},
                        "trigger_type": (trigger_of(w) or {}).get("type"), "nodes": len(w.get("nodes") or []),
                        "running": service.running(w["id"]), "last_run": runs[0] if runs else None})
        return {"automations": out}

    @router.post("", dependencies=gated)
    def create(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        try:
            workflow = clean_workflow({**payload, "active": False})
        except WorkflowError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _public(service.store.save(_user(request), workflow), service)

    def _get(request: Request, wid: str) -> tuple[str, dict[str, Any]]:
        user = _user(request)
        workflow = service.store.get(user, wid)
        if workflow is None:
            raise HTTPException(status_code=404, detail="Automation not found")
        return user, workflow

    @router.get("/{wid}", dependencies=gated)
    def get_workflow(wid: str, request: Request) -> dict[str, Any]:
        return _public(_get(request, wid)[1], service)

    @router.put("/{wid}", dependencies=gated)
    def update(wid: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user, existing = _get(request, wid)
        try:
            workflow = clean_workflow(payload, existing)
            service.check_active(workflow)
        except WorkflowError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _public(service.store.save(user, workflow), service)

    @router.delete("/{wid}", dependencies=gated)
    def delete(wid: str, request: Request) -> dict[str, Any]:
        user, _ = _get(request, wid)
        return {"deleted": service.store.delete(user, wid)}

    @router.post("/{wid}/run", dependencies=gated)
    def run(wid: str, request: Request, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        user, workflow = _get(request, wid)
        rows = _rows_from(payload["rows"]) if payload and payload.get("rows") else None
        try:
            record, _ = service.start_run(user, workflow, trigger="manual", rows=rows)
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return record

    @router.get("/{wid}/runs", dependencies=gated)
    def runs(wid: str, request: Request, limit: int = 50) -> dict[str, Any]:
        user, _ = _get(request, wid)
        return {"runs": service.store.runs(user, wid, limit=max(1, min(limit, 200))), "running": service.running(wid)}

    @router.get("/{wid}/runs/{run_id}", dependencies=gated)
    def run_detail(wid: str, run_id: str, request: Request) -> dict[str, Any]:
        user, _ = _get(request, wid)
        record = service.store.run(user, wid, run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return record

    @router.post("/hooks/{wid}/{secret}", dependencies=gated)
    async def webhook(wid: str, secret: str, request: Request) -> JSONResponse:
        found = service.store.find(wid)
        trigger = trigger_of(found[1]) if found else None
        if (found is None or trigger is None or trigger["type"] != "trigger.webhook" or not found[1].get("active")
                or not secrets.compare_digest(secret.encode(), str(found[1].get("secret") or "").encode())):
            raise HTTPException(status_code=404, detail="No active webhook at this address")
        body = await request.body()
        if len(body) > MAX_WEBHOOK_BYTES:
            raise HTTPException(status_code=413, detail="at most 20 MB of JSON")
        try:
            parsed = json.loads(body or b"null")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="the body is not JSON") from exc
        rows = _rows_from(parsed)
        user, workflow = found
        try:
            record, answer = await asyncio.to_thread(service.start_run, user, workflow, trigger="webhook", rows=rows,
                                                     wait=True)
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if record["status"] != "success":
            return JSONResponse({"run_id": record["id"], "status": "error", "error": record["error"]}, status_code=500)
        return JSONResponse({"run_id": record["id"], "status": "success",
                             "rows": records(answer) if answer is not None else []})

    return router, service
