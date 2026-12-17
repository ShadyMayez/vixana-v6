"""``/api/studio/library``: the Data library (datasets and models), and the calls Vixana's n8n nodes make.

The ``/node/*`` routes are what the Vixana nodes inside the local n8n call. They carry no Vixana session: they
carry the token Vixana gave n8n when it started it (``X-Vixana-Node-Token``), and they act for the user who
started n8n. They exist only in the desktop app (automations on).
"""

from __future__ import annotations

import asyncio
import hmac
import importlib.util
import sys
import uuid
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .center_routes import add_center_routes
from .store import HF_TASKS, Library, LibraryError

EXTRAS: dict[str, dict[str, Any]] = {
    "excel": {"label": "Excel files", "modules": ["openpyxl"], "packages": ["openpyxl>=3.1"]},
    "onnx": {"label": "ONNX models", "modules": ["onnxruntime"], "packages": ["onnxruntime"]},
    "huggingface": {"label": "Hugging Face models", "modules": ["transformers", "torch"],
                    "packages": ["transformers>=4.44", "torch", "sentencepiece"]},
}


def _user(request: Request) -> str:
    user = getattr(request.state, "user", None) or {}
    return str(user.get("id") or "local")


class RowsPayload(BaseModel):
    rows: list[dict[str, Any]] = []
    dataset: str | None = None
    probabilities: bool = True
    prefix: str = ""
    text_column: str = ""
    labels: list[str] = []


class SavePayload(BaseModel):
    name: str
    rows: list[dict[str, Any]]
    mode: str = "new"
    format: str = "csv"
    bucket: str | None = None
    folder: str = ""


class RenamePayload(BaseModel):
    name: str


class PreparePayload(BaseModel):
    id: str
    steps: list[dict[str, Any]] = []
    offset: int = 0
    limit: int = 100
    sheet: str | None = None
    name: str = ""
    format: str = "csv"
    bucket: str | None = None
    folder: str = ""


class NodePreparePayload(BaseModel):
    rows: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    recipe: str = ""


class ExtraJob:
    def __init__(self, name: str) -> None:
        self.id = uuid.uuid4().hex[:10]
        self.name = name
        self.lines: list[str] = []
        self.status = "running"

    def view(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "status": self.status, "lines": self.lines[-200:]}


def build_library_router(studio_home: Path, outputs_dir: Path, *, node_auth: Callable[[], tuple[str, str] | None]
                         ) -> tuple[APIRouter, Library]:
    """``node_auth()`` gives (token, user) of the running n8n, or None when it is not running."""
    library = Library(studio_home, outputs_dir)
    router = APIRouter(prefix="/studio/library", tags=["library"])
    jobs: dict[str, ExtraJob] = {}

    def fail(exc: Exception) -> HTTPException:
        return HTTPException(400, str(exc))

    # ---------------------------------------------------------------------------------------- datasets
    @router.get("/datasets")
    def datasets(request: Request) -> dict[str, Any]:
        return {"datasets": library.datasets(_user(request))}

    @router.get("/datasets/preview")
    def preview(request: Request, id: str, rows: int = 50, sheet: str | None = None) -> dict[str, Any]:
        try:
            return library.preview(_user(request), id, max(1, min(rows, 500)), sheet)
        except LibraryError as exc:
            raise fail(exc) from exc

    @router.get("/datasets/download")
    def download(request: Request, id: str) -> FileResponse:
        try:
            path = library.dataset_path(_user(request), id)
        except LibraryError as exc:
            raise HTTPException(404, str(exc)) from exc
        return FileResponse(path, filename=path.name)

    @router.post("/datasets/upload")
    async def upload(request: Request, files: list[UploadFile] = File(...)) -> dict[str, Any]:
        added = []
        try:
            for f in files:
                added.append(library.add_file(_user(request), f.filename or "data.csv", await f.read()))
        except LibraryError as exc:
            raise fail(exc) from exc
        return {"added": added}

    @router.post("/datasets/keep")
    def keep(request: Request, id: str) -> dict[str, Any]:
        try:
            return library.keep(_user(request), id)
        except LibraryError as exc:
            raise fail(exc) from exc

    @router.post("/datasets/rename")
    def rename(request: Request, id: str, payload: RenamePayload) -> dict[str, Any]:
        try:
            return library.rename_dataset(_user(request), id, payload.name)
        except LibraryError as exc:
            raise fail(exc) from exc

    @router.post("/datasets/save")
    def save(request: Request, payload: SavePayload) -> dict[str, Any]:
        try:
            return library.save_rows(_user(request), payload.name, payload.rows, payload.mode, payload.format,
                                     payload.bucket, payload.folder)
        except LibraryError as exc:
            raise fail(exc) from exc

    @router.post("/datasets/prepare")
    def prepare(request: Request, payload: PreparePayload) -> dict[str, Any]:
        try:
            return library.prepare(_user(request), payload.id, payload.steps, payload.offset, payload.limit, payload.sheet)
        except LibraryError as exc:
            raise fail(exc) from exc

    @router.post("/datasets/prepare/save")
    def prepare_save(request: Request, payload: PreparePayload) -> dict[str, Any]:
        try:
            return library.save_prepared(_user(request), payload.id, payload.steps, payload.name, payload.format,
                                         payload.sheet, payload.bucket, payload.folder)
        except LibraryError as exc:
            raise fail(exc) from exc

    @router.delete("/datasets")
    def delete_dataset(request: Request, id: str) -> dict[str, Any]:
        try:
            return {"deleted": library.delete_dataset(_user(request), id)}
        except LibraryError as exc:
            raise fail(exc) from exc

    # ---------------------------------------------------------------------------------------- models
    @router.get("/models")
    def models(request: Request) -> dict[str, Any]:
        return {"models": library.models(_user(request)), "hf_tasks": list(HF_TASKS)}

    @router.post("/models/upload")
    async def upload_model(request: Request, kind: str = Form(...), name: str = Form(""), hf_id: str = Form(""),
                           task: str = Form(""), text_column: str = Form(""), features: str = Form(""),
                           trust: bool = Form(False), files: list[UploadFile] | None = File(None)) -> dict[str, Any]:
        blobs = [((f.filename or "model").replace("\\", "/").lstrip("/"), await f.read()) for f in files or []]
        # a folder upload sends "folder/config.json": keep the paths inside the folder
        if len(blobs) > 1:
            tops = {b[0].split("/", 1)[0] for b in blobs}
            if len(tops) == 1 and all("/" in b[0] for b in blobs):
                blobs = [(b[0].split("/", 1)[1], b[1]) for b in blobs]
        try:
            return await asyncio.to_thread(
                library.add_model, _user(request), name=name, kind=kind, files=blobs, hf_id=hf_id.strip(),
                task=task, text_column=text_column, trust_pickle=trust,
                features=[f.strip() for f in features.split(",") if f.strip()] or None)
        except LibraryError as exc:
            raise fail(exc) from exc
        except ImportError as exc:
            raise HTTPException(400, f"support for {kind} models is not installed: {exc}") from exc
        except Exception as exc:  # noqa: BLE001 - a file that is not what it says
            raise HTTPException(400, f"could not read the model: {exc}") from exc

    @router.delete("/models")
    def delete_model(request: Request, id: str) -> dict[str, Any]:
        try:
            return {"deleted": library.delete_model(_user(request), id)}
        except LibraryError as exc:
            raise fail(exc) from exc

    async def _predict(user: str, model: str, payload: RowsPayload) -> dict[str, Any]:
        rows = payload.rows
        if payload.dataset:
            rows = library.load(user, payload.dataset).head(50_000).to_dict(orient="records")
        out = await asyncio.to_thread(library.predict, user, model, rows, probabilities=payload.probabilities,
                                      prefix=payload.prefix, text_column=payload.text_column,
                                      task_options={"labels": payload.labels})
        return {"rows": out}

    @router.post("/models/predict")
    async def predict(request: Request, id: str, payload: RowsPayload) -> dict[str, Any]:
        try:
            return await _predict(_user(request), id, payload)
        except LibraryError as exc:
            raise fail(exc) from exc

    # ---------------------------------------------------------------------------------------- optional support
    def extra_state(name: str) -> dict[str, Any]:
        spec = EXTRAS[name]
        ok = all(importlib.util.find_spec(m) is not None for m in spec["modules"])
        running = next((j.view() for j in jobs.values() if j.name == name and j.status == "running"), None)
        return {"name": name, "label": spec["label"], "installed": ok, "job": running}

    @router.get("/extras")
    def extras() -> dict[str, Any]:
        return {"extras": [extra_state(n) for n in EXTRAS]}

    @router.post("/extras/{name}/install")
    async def install_extra(name: str) -> dict[str, Any]:
        if name not in EXTRAS:
            raise HTTPException(404, "unknown")
        job = ExtraJob(name)
        jobs[job.id] = job

        async def run() -> None:
            argv = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *EXTRAS[name]["packages"]]
            job.lines.append("$ pip install " + " ".join(EXTRAS[name]["packages"]))
            proc = await asyncio.create_subprocess_exec(*argv, stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.STDOUT)
            assert proc.stdout is not None
            async for line in proc.stdout:
                job.lines.append(line.decode(errors="replace").rstrip())
                del job.lines[:-400]
            job.status = "ok" if await proc.wait() == 0 else "error"
            importlib.invalidate_caches()

        asyncio.get_running_loop().create_task(run())
        return job.view()

    @router.get("/extras/job/{job_id}")
    def extra_job(job_id: str) -> dict[str, Any]:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "no such job")
        return job.view()

    # ---------------------------------------------------------------------------------------- Vixana nodes in n8n
    def node_user(request: Request) -> str:
        auth = node_auth()
        given = request.headers.get("x-vixana-node-token", "")
        if auth is None or not given or not hmac.compare_digest(given, auth[0]):
            raise HTTPException(401, "not a Vixana node call")
        return auth[1]

    @router.get("/node/models")
    def node_models(request: Request) -> dict[str, Any]:
        user = node_user(request)
        return {"models": [{"id": m["id"], "name": m["name"], "kind": m["kind"], "task": m.get("task"),
                            "target": m.get("target"), "source": m.get("source")} for m in library.models(user)]}

    @router.post("/node/predict")
    async def node_predict(request: Request, id: str, payload: RowsPayload) -> dict[str, Any]:
        user = node_user(request)
        try:
            return await _predict(user, id, payload)
        except LibraryError as exc:
            raise fail(exc) from exc

    @router.get("/node/datasets")
    def node_datasets(request: Request) -> dict[str, Any]:
        user = node_user(request)
        return {"datasets": [{"id": d["id"], "name": d["name"], "rows": d.get("rows"), "source": d.get("source")}
                             for d in library.datasets(user)]}

    @router.get("/node/datasets/rows")
    def node_rows(request: Request, id: str, limit: int = 0, sheet: str | None = None) -> dict[str, Any]:
        user = node_user(request)
        try:
            from .store import jsonable

            df = library.load(user, id, sheet)
            return {"rows": jsonable(df.head(limit) if limit > 0 else df.head(100_000))}
        except LibraryError as exc:
            raise fail(exc) from exc

    @router.get("/node/recipes")
    def node_recipes(request: Request) -> dict[str, Any]:
        user = node_user(request)
        return {"recipes": [{"id": r["id"], "name": r["name"], "steps": len(r["steps"])} for r in library.recipes(user)]}

    @router.post("/node/prepare")
    def node_prepare(request: Request, payload: NodePreparePayload) -> dict[str, Any]:
        user = node_user(request)
        try:
            return {"rows": library.prepare_rows(user, payload.rows, payload.steps, payload.recipe or None)}
        except LibraryError as exc:
            raise fail(exc) from exc

    @router.post("/node/datasets/save")
    def node_save(request: Request, payload: SavePayload) -> dict[str, Any]:
        user = node_user(request)
        try:
            return library.save_rows(user, payload.name, payload.rows, payload.mode, payload.format)
        except LibraryError as exc:
            raise fail(exc) from exc

    add_center_routes(router, library, _user)
    return router, library
