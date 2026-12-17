"""``/api/studio/library/center``: the Data Center on top of the library (buckets, folders, objects, versions, search,
usage, share links, lifecycle rules, events, agent access). The library's own routes stay as they were."""

from __future__ import annotations

import asyncio
from typing import Any, Callable

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .datacenter import (EVENT_KINDS, FOUND_BUCKET, KNOWN_AGENTS, LIFECYCLE_SOURCES, MAIN_BUCKET, SHARE_HOURS,
                         folder_path, is_loopback)
from .store import Library, LibraryError, jsonable


class BucketPayload(BaseModel):
    name: str
    description: str = ""


class BucketPatch(BaseModel):
    name: str | None = None
    description: str | None = None


class AccessPayload(BaseModel):
    agents: list[str] | None = None  # None: every agent may read; a list: only those


class FolderPayload(BaseModel):
    bucket: str
    path: str


class ObjectPatch(BaseModel):
    name: str | None = None
    tags: list[str] | None = None
    note: str | None = None
    protected: bool | None = None


class BulkPayload(BaseModel):
    ids: list[str]
    action: str
    bucket: str = ""
    folder: str | None = None
    tags: list[str] = []


class SharePayload(BaseModel):
    id: str
    hours: int = 24
    version: int | None = None
    label: str = ""


class SheetsPayload(BaseModel):
    sheets: list[dict[str, Any]]
    mode: str = "version"  # version: the same object, the earlier file kept; new: a new object
    name: str = ""
    bucket: str | None = None
    folder: str = ""
    base_version: int | None = None


class RulePayload(BaseModel):
    id: str | None = None
    name: str = ""
    enabled: bool = True
    bucket: str = ""
    folder: str = ""
    # lifecycle
    source: str = ""
    older_than_days: int = 0
    # events
    on: list[str] = ["created"]
    pattern: str = ""
    action: dict[str, Any] = {}


def add_center_routes(router: APIRouter, library: Library, user_of: Callable[[Request], str]) -> None:
    center = library.center

    def guard(job: Callable[[], Any]) -> Any:
        try:
            return job()
        except LibraryError as exc:
            raise HTTPException(400, str(exc)) from exc

    base = "/center"

    # ---------------------------------------------------------------------------------------- overview
    @router.get(f"{base}/overview")
    def overview(request: Request) -> dict[str, Any]:
        user = user_of(request)
        center.sweep_if_due(user)
        return {"buckets": center.buckets(user), "tree": center.tree(user), "usage": center.usage(user),
                "agents": list(KNOWN_AGENTS), "share_hours": list(SHARE_HOURS), "event_kinds": list(EVENT_KINDS),
                "lifecycle_sources": LIFECYCLE_SOURCES, "main": MAIN_BUCKET, "found": FOUND_BUCKET}

    # ---------------------------------------------------------------------------------------- buckets and folders
    @router.post(f"{base}/buckets")
    def create_bucket(request: Request, payload: BucketPayload) -> dict[str, Any]:
        return guard(lambda: center.create_bucket(user_of(request), payload.name, payload.description))

    @router.patch(f"{base}/buckets/{{bucket}}")
    def patch_bucket(request: Request, bucket: str, payload: BucketPatch) -> dict[str, Any]:
        return guard(lambda: center.update_bucket(user_of(request), bucket, name=payload.name,
                                                  description=payload.description))

    @router.put(f"{base}/buckets/{{bucket}}/access")
    def bucket_access(request: Request, bucket: str, payload: AccessPayload) -> dict[str, Any]:
        return guard(lambda: center.update_bucket(user_of(request), bucket, agents=payload.agents))

    @router.delete(f"{base}/buckets/{{bucket}}")
    def delete_bucket(request: Request, bucket: str, move_to: str | None = None) -> dict[str, Any]:
        return guard(lambda: center.delete_bucket(user_of(request), bucket, move_to))

    @router.post(f"{base}/folders")
    def create_folder(request: Request, payload: FolderPayload) -> dict[str, Any]:
        return guard(lambda: center.create_folder(user_of(request), payload.bucket, payload.path))

    @router.delete(f"{base}/folders")
    def delete_folder(request: Request, bucket: str, path: str) -> dict[str, Any]:
        return guard(lambda: center.delete_folder(user_of(request), bucket, path))

    # ---------------------------------------------------------------------------------------- objects
    @router.get(f"{base}/objects")
    def objects(request: Request, bucket: str | None = None, folder: str | None = None, recursive: bool = True,
                q: str = "", type: str = "", tag: str = "", source: str = "") -> dict[str, Any]:
        user = user_of(request)
        folder = folder_path(folder) if folder is not None else None
        return {"objects": guard(lambda: center.objects(user, bucket=bucket, folder=folder, recursive=recursive, q=q,
                                                        type=type, tag=tag, source=source))}

    @router.get(f"{base}/object")
    def get_object(request: Request, id: str) -> dict[str, Any]:
        return guard(lambda: center.detail(user_of(request), id))

    @router.patch(f"{base}/object")
    def patch_object(request: Request, id: str, payload: ObjectPatch) -> dict[str, Any]:
        return guard(lambda: center.update(user_of(request), id, name=payload.name, tags=payload.tags,
                                           note=payload.note, protected=payload.protected))

    @router.post(f"{base}/upload")
    async def upload(request: Request, bucket: str = Form(MAIN_BUCKET), folder: str = Form(""),
                     tags: str = Form(""), files: list[UploadFile] = File(...)) -> dict[str, Any]:
        """Drop files in a bucket. A name with folders in it (a dropped folder) keeps them. A file with the name of
        an object already there becomes a new version of that object."""
        user = user_of(request)
        added: list[dict[str, Any]] = []
        want = [t.strip().lower() for t in tags.split(",") if t.strip()]

        def one(rel: str, data: bytes) -> dict[str, Any]:
            parts = [p for p in rel.replace("\\", "/").split("/") if p]
            name = parts[-1] if parts else "data.csv"
            target = folder_path("/".join([folder, *parts[:-1]]))
            same = next((o for o in center.objects(user, bucket=bucket, folder=target, recursive=False)
                         if o["kept"] and o["name"] == name), None)
            if same is not None:
                meta = center.version_from_bytes(user, same["id"], name, data)
                return {**center._meta_view({**meta, "kept": True}), "versioned": True}  # noqa: SLF001
            meta = library.add_file(user, name, data, bucket=bucket, folder=target)
            if want:
                center.update(user, meta["id"], tags=want)
            return {**center._meta_view({**meta, "kept": True}), "versioned": False}  # noqa: SLF001

        try:
            for f in files:
                added.append(await asyncio.to_thread(one, f.filename or "data.csv", await f.read()))
        except LibraryError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"added": added}

    @router.get(f"{base}/sheet")
    def open_sheet(request: Request, id: str) -> dict[str, Any]:
        """A file as sheets of cells for the spreadsheet editor."""
        return guard(lambda: center.open_sheet(user_of(request), id))

    @router.put(f"{base}/sheet")
    async def save_sheet(request: Request, id: str, payload: SheetsPayload) -> dict[str, Any]:
        user = user_of(request)
        return await asyncio.to_thread(guard, lambda: center.save_sheet(
            user, id, payload.sheets, mode=payload.mode, name=payload.name, bucket=payload.bucket,
            folder=payload.folder, base_version=payload.base_version))

    @router.post(f"{base}/bulk")
    def bulk(request: Request, payload: BulkPayload) -> dict[str, Any]:
        results = guard(lambda: center.bulk(user_of(request), payload.ids, payload.action, bucket=payload.bucket,
                                            folder=payload.folder, tags=payload.tags))
        return {"results": results, "done": sum(1 for r in results if r["ok"]),
                "failed": [r for r in results if not r["ok"]]}

    # ---------------------------------------------------------------------------------------- versions
    @router.get(f"{base}/versions/diff")
    def diff(request: Request, id: str, a: int, b: int | None = None) -> dict[str, Any]:
        return guard(lambda: center.diff(user_of(request), id, a, b))

    @router.get(f"{base}/versions/preview")
    def version_preview(request: Request, id: str, n: int, rows: int = 20) -> dict[str, Any]:
        from .store import describe, read_table

        def job() -> dict[str, Any]:
            df = read_table(center.version_path(user_of(request), id, n))
            return {"rows": jsonable(df.head(max(1, min(rows, 200)))), "count": int(len(df)), "columns": describe(df)}

        return guard(job)

    @router.get(f"{base}/versions/download")
    def version_download(request: Request, id: str, n: int) -> FileResponse:
        try:
            path = center.version_path(user_of(request), id, n)
        except LibraryError as exc:
            raise HTTPException(404, str(exc)) from exc
        return FileResponse(path, filename=f"v{n}-{path.name}")

    @router.post(f"{base}/versions/restore")
    def restore(request: Request, id: str, n: int) -> dict[str, Any]:
        return guard(lambda: center.restore(user_of(request), id, n))

    @router.delete(f"{base}/versions")
    def delete_version(request: Request, id: str, n: int) -> dict[str, Any]:
        return guard(lambda: center.delete_version(user_of(request), id, n))

    # ---------------------------------------------------------------------------------------- search and usage
    @router.get(f"{base}/search")
    def search(request: Request, q: str) -> dict[str, Any]:
        return {"results": center.search(user_of(request), q)}

    @router.get(f"{base}/usage")
    def usage(request: Request) -> dict[str, Any]:
        return center.usage(user_of(request))

    # ---------------------------------------------------------------------------------------- shares
    @router.post(f"{base}/shares")
    def create_share(request: Request, payload: SharePayload) -> dict[str, Any]:
        return guard(lambda: center.create_share(user_of(request), payload.id, payload.hours, payload.version,
                                                 payload.label))

    @router.get(f"{base}/shares")
    def shares(request: Request) -> dict[str, Any]:
        return {"shares": center.shares(user_of(request))}

    @router.delete(f"{base}/shares/{{key}}")
    def revoke_share(request: Request, key: str) -> dict[str, Any]:
        return {"revoked": center.revoke_share(user_of(request), key)}

    @router.get("/share/{token}")
    def open_share(request: Request, token: str, view: str = "file") -> Any:
        """A read-only link. It answers only requests that come from this computer, with no session."""
        host = request.client.host if request.client else ""
        if not is_loopback(host) or request.headers.get("x-forwarded-for"):
            raise HTTPException(403, "this link opens only on the computer that made it")
        try:
            _, share, path = center.resolve_share(token)
        except LibraryError as exc:
            raise HTTPException(404, str(exc)) from exc
        if view == "json":
            from .store import describe, read_table

            df = read_table(path)
            return {"name": share["name"], "rows": jsonable(df.head(100)), "count": int(len(df)),
                    "columns": describe(df)}
        return FileResponse(path, filename=share["name"])

    # ---------------------------------------------------------------------------------------- lifecycle
    @router.get(f"{base}/lifecycle")
    def lifecycle(request: Request) -> dict[str, Any]:
        user = user_of(request)
        return {"rules": center.lifecycle_rules(user), "sources": LIFECYCLE_SOURCES,
                "preview": center.run_lifecycle(user, dry_run=True)}

    @router.put(f"{base}/lifecycle")
    def set_lifecycle(request: Request, payload: RulePayload) -> dict[str, Any]:
        return guard(lambda: center.set_lifecycle_rule(user_of(request), payload.model_dump()))

    @router.delete(f"{base}/lifecycle/{{rule}}")
    def delete_lifecycle(request: Request, rule: str) -> dict[str, Any]:
        return {"deleted": center.delete_lifecycle_rule(user_of(request), rule)}

    @router.post(f"{base}/lifecycle/run")
    def run_lifecycle(request: Request, dry_run: bool = True) -> dict[str, Any]:
        return guard(lambda: center.run_lifecycle(user_of(request), dry_run=dry_run))

    # ---------------------------------------------------------------------------------------- events
    @router.get(f"{base}/events")
    def events(request: Request) -> dict[str, Any]:
        user = user_of(request)
        return {"rules": center.event_rules(user),
                "log": [e for e in center.activity(user, 200) if str(e.get("kind", "")).startswith("event.")][:50]}

    @router.put(f"{base}/events")
    def set_event(request: Request, payload: RulePayload) -> dict[str, Any]:
        return guard(lambda: center.set_event_rule(user_of(request), payload.model_dump()))

    @router.delete(f"{base}/events/{{rule}}")
    def delete_event(request: Request, rule: str) -> dict[str, Any]:
        return {"deleted": center.delete_event_rule(user_of(request), rule)}

    @router.get(f"{base}/activity")
    def activity(request: Request, limit: int = 100, kind: str = "") -> dict[str, Any]:
        return {"activity": center.activity(user_of(request), max(1, min(limit, 500)), kind or None)}

    # ---------------------------------------------------------------------------------------- agents
    @router.get(f"{base}/access")
    def access(request: Request) -> dict[str, Any]:
        return center.agent_access(user_of(request))

    @router.get(f"{base}/agents/{{agent}}/objects")
    def agent_objects(request: Request, agent: str, q: str = "") -> dict[str, Any]:
        """What one agent may read: its view of the library (for the assistant's tools)."""
        user = user_of(request)
        return {"objects": center.search(user, q, agent=agent) if q else center.objects(user, agent=agent)}

    @router.get(f"{base}/agents/{{agent}}/can-read")
    def agent_can_read(request: Request, agent: str, id: str) -> dict[str, Any]:
        return {"allowed": center.agent_can_read(user_of(request), agent, id)}
