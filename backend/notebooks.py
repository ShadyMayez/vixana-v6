"""Notebooks inside the Studio: files, kernels and live execution, without a separate JupyterLab.

The Studio has its own notebook editor (``vixana/src/pages/Notebook.tsx``). This module gives it:

- **Files** as standard ``.ipynb`` (``nbformat`` v4), so they open in any Jupyter tool too. Two places:
  ``notebooks/…`` is the signed-in user's own folder (``<VIXANA_HOME>/workspaces/<user>/notebooks``), and
  ``jobs/<run>/…`` holds the notebooks AutoML jobs write into their output folders.
- **Kernels** through ``jupyter_client`` (BSD-3-Clause), one IPython kernel (``ipykernel``) per open notebook, started
  in the notebook's folder with this backend's Python, so the Vixana engines import in cells.
- **Execution** over one websocket per open notebook: the Studio sends ``execute`` / ``interrupt`` / ``restart``, the
  backend streams outputs in nbformat's own shapes (``stream``, ``execute_result``, ``display_data``, ``error``).

Running a cell runs code as the backend's OS user. Every route sits behind the sign-in guard, each user only sees
their own ``notebooks/`` folder, and the websocket refuses pages from other origins (a web page the user visits
cannot open a kernel on their machine). At most ``MAX_KERNELS`` kernels run at once (idle ones are stopped first),
a kernel that dies is reported as stopped, and each cell's output is capped at ``MAX_CELL_OUTPUT`` characters.
On a shared server, run it only for people you trust with the server's account.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

NB_SUFFIX = ".ipynb"
IDLE_SHUTDOWN_SECONDS = 3600.0
MAX_KERNELS = int(os.environ.get("VIXANA_MAX_KERNELS", "4"))  # each kernel holds its own memory
MAX_CELL_OUTPUT = 2_000_000  # characters of output kept per cell run; the rest is dropped with a note
WATCH_SECONDS = 3.0
SAFE_NAME = re.compile(r"[^\w .()\-]+", re.UNICODE)


def vixana_home() -> Path:
    from .auth.config import vixana_home as home

    return home()


def _user_id(scope_or_request: Any) -> str:
    scope = getattr(scope_or_request, "scope", scope_or_request)
    user = (scope.get("state") or {}).get("user") or {}
    return re.sub(r"[^\w\-]", "_", str(user.get("id") or "local"))


def same_origin(websocket: Any) -> bool:
    """Browsers always send Origin on websockets; only this server's own pages (or VIXANA_ALLOWED_ORIGINS) may
    open a kernel. Non-browser clients send no Origin and are covered by the sign-in guard."""
    from urllib.parse import urlparse

    origin = websocket.headers.get("origin")
    if not origin:
        return True
    allowed = {o.strip().rstrip("/") for o in os.environ.get("VIXANA_ALLOWED_ORIGINS", "").split(",") if o.strip()}
    if origin.rstrip("/") in allowed:
        return True
    host = websocket.headers.get("x-forwarded-host") or websocket.headers.get("host", "")
    return urlparse(origin).netloc == host


def new_notebook(title: str = "") -> dict[str, Any]:
    import nbformat

    nb = nbformat.v4.new_notebook()
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    nb.metadata["language_info"] = {"name": "python"}
    cells = []
    if title:
        cells.append(nbformat.v4.new_markdown_cell(f"# {title}"))
    cells.append(nbformat.v4.new_code_cell("import pandas as pd\n"))
    nb.cells = cells
    return json.loads(nbformat.writes(nb))


class NotebookFiles:
    """Path handling for ``notebooks/…`` (per user) and ``jobs/…`` (AutoML output folders)."""

    def __init__(self, outputs_dir: Path, workspaces_dir: Path | None = None) -> None:
        self.outputs_dir = Path(outputs_dir)
        self.workspaces_dir = Path(workspaces_dir) if workspaces_dir else None

    def user_root(self, user: str) -> Path:
        base = self.workspaces_dir or (vixana_home() / "workspaces")
        root = base / user / "notebooks"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def resolve(self, user: str, rel: str) -> Path:
        rel = rel.strip("/")
        area, _, rest = rel.partition("/")
        if area == "notebooks":
            root = self.user_root(user)
        elif area == "jobs":
            root = self.outputs_dir
        else:
            raise HTTPException(status_code=404, detail="Notebook not found")
        if not rest.endswith(NB_SUFFIX):
            raise HTTPException(status_code=400, detail="Only .ipynb files")
        path = (root / rest).resolve()
        if not path.is_relative_to(root.resolve()):
            raise HTTPException(status_code=400, detail="Path outside the notebook folders")
        return path

    def rel(self, user: str, path: Path) -> str:
        path = path.resolve()
        user_root = self.user_root(user).resolve()
        if path.is_relative_to(user_root):
            return "notebooks/" + path.relative_to(user_root).as_posix()
        return "jobs/" + path.relative_to(self.outputs_dir.resolve()).as_posix()

    def listing(self, user: str) -> list[dict[str, Any]]:
        out = []
        for area, root in (("notebooks", self.user_root(user)), ("jobs", self.outputs_dir)):
            if not root.exists():
                continue
            for p in root.rglob("*" + NB_SUFFIX):
                if ".ipynb_checkpoints" in p.parts or ".trash" in p.parts:
                    continue
                st = p.stat()
                out.append({"path": self.rel(user, p), "name": p.stem, "area": area,
                            "folder": p.parent.relative_to(root).as_posix() if p.parent != root else "",
                            "modified": st.st_mtime, "size": st.st_size})
        out.sort(key=lambda r: -r["modified"])
        return out


class KernelSession:
    """One kernel for one notebook, shared by every Studio tab that has the notebook open."""

    extra_env: dict[str, str] = {}  # set by build_notebook_router: where the Data library is

    def __init__(self, key: str, cwd: Path) -> None:
        self.key = key
        self.cwd = cwd
        self.km: Any = None
        self.kc: Any = None
        self.state = "starting"
        self.subscribers: set[asyncio.Queue] = set()
        self.cells: dict[str, str] = {}  # execute request msg_id -> cell id
        self.errored: set[str] = set()
        self.out_chars: dict[str, int] = {}
        self.reader: asyncio.Task | None = None
        self.watcher: asyncio.Task | None = None
        self.last_used = time.time()

    async def start(self) -> None:
        from jupyter_client.manager import AsyncKernelManager

        self.km = AsyncKernelManager(kernel_name="python3")
        env = dict(os.environ)
        repo = str(Path(__file__).resolve().parents[1])
        env["PYTHONPATH"] = repo + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        env.pop("VIXANA_PARENT_PID", None)
        env["MPLBACKEND"] = "module://matplotlib_inline.backend_inline"  # plots show in the cell
        # `vixana` in every notebook: the Data section (datasets and models) for this user; see vixana_data.py
        env.update(self.extra_env)
        env["VIXANA_LIBRARY_USER"] = self.key.split(":", 1)[0]
        await self.km.start_kernel(cwd=str(self.cwd), env=env)
        self.kc = self.km.client()
        self.kc.start_channels()
        await self.kc.wait_for_ready(timeout=60)
        self.kc.execute("try:\n    import vixana_data as vixana\nexcept Exception:\n    pass", silent=True,
                        store_history=False)
        self.state = "idle"
        self.reader = asyncio.create_task(self._read_iopub())
        self.watcher = asyncio.create_task(self._watch())
        await self.broadcast({"type": "status", "state": "idle"})

    async def _watch(self) -> None:
        """Reports a kernel that died (killed for memory, crashed) instead of leaving cells waiting forever."""
        while self.state != "dead":
            await asyncio.sleep(WATCH_SECONDS)
            if self.state == "restarting":
                continue
            try:
                alive = await self.km.is_alive()
            except Exception:  # noqa: BLE001
                alive = False
            if not alive:
                for cell in list(self.cells.values()):
                    await self.broadcast({"type": "done", "cell_id": cell, "status": "aborted"})
                self.cells.clear()
                self.state = "dead"
                await self.broadcast({"type": "status", "state": "dead",
                                      "detail": "Python stopped unexpectedly (for example out of memory)."})

    def _room(self, cell: str, text_len: int) -> bool:
        used = self.out_chars.get(cell, 0)
        self.out_chars[cell] = used + text_len
        return used + text_len <= MAX_CELL_OUTPUT

    async def broadcast(self, message: dict[str, Any]) -> None:
        for q in list(self.subscribers):
            q.put_nowait(message)

    async def _read_iopub(self) -> None:
        while True:
            try:
                msg = await self.kc.get_iopub_msg()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - channel closed while restarting
                await asyncio.sleep(0.2)
                continue
            mtype = msg["header"]["msg_type"]
            content = msg.get("content", {})
            parent = msg.get("parent_header", {}).get("msg_id", "")
            cell = self.cells.get(parent)
            if mtype == "status":
                self.state = content.get("execution_state", self.state)
                await self.broadcast({"type": "status", "state": self.state})
                if self.state == "idle" and cell is not None:
                    self.cells.pop(parent, None)
                    await self.broadcast({"type": "done", "cell_id": cell,
                                          "status": "error" if parent in self.errored else "ok"})
                    self.errored.discard(parent)
                continue
            if cell is None:
                continue
            if mtype == "execute_input":
                await self.broadcast({"type": "execute_input", "cell_id": cell,
                                      "execution_count": content.get("execution_count")})
            elif mtype == "stream":
                text = content.get("text", "")
                if not self._room(cell, len(text)):
                    if self.out_chars[cell] - len(text) <= MAX_CELL_OUTPUT:  # first overflow: say so once
                        await self.broadcast({"type": "output", "cell_id": cell, "output": {
                            "output_type": "stream", "name": "stderr",
                            "text": f"\n[output limit reached: {MAX_CELL_OUTPUT:,} characters; the rest is not shown]\n"}})
                    continue
                await self.broadcast({"type": "output", "cell_id": cell, "output": {
                    "output_type": "stream", "name": content.get("name", "stdout"), "text": text}})
            elif mtype in ("execute_result", "display_data"):
                if not self._room(cell, len(json.dumps(content.get("data", {})))):
                    continue
                out = {"output_type": mtype, "data": content.get("data", {}), "metadata": content.get("metadata", {})}
                if mtype == "execute_result":
                    out["execution_count"] = content.get("execution_count")
                await self.broadcast({"type": "output", "cell_id": cell, "output": out})
            elif mtype == "error":
                self.errored.add(parent)
                await self.broadcast({"type": "output", "cell_id": cell, "output": {
                    "output_type": "error", "ename": content.get("ename", ""), "evalue": content.get("evalue", ""),
                    "traceback": content.get("traceback", [])}})
            elif mtype == "clear_output":
                await self.broadcast({"type": "clear", "cell_id": cell, "wait": bool(content.get("wait"))})

    def execute(self, cell_id: str, code: str) -> None:
        self.last_used = time.time()
        msg_id = self.kc.execute(code, store_history=True, allow_stdin=False)
        self.cells[msg_id] = cell_id
        self.out_chars[cell_id] = 0

    async def interrupt(self) -> None:
        await self.km.interrupt_kernel()

    async def restart(self) -> None:
        self.state = "restarting"
        await self.broadcast({"type": "status", "state": "restarting"})
        for cell in self.cells.values():
            await self.broadcast({"type": "done", "cell_id": cell, "status": "aborted"})
        self.cells.clear()
        # A fresh client after the restart: the old channels' reader and wait_for_ready would compete for IOPub.
        if self.reader:
            self.reader.cancel()
            with contextlib.suppress(BaseException):
                await self.reader
        with contextlib.suppress(Exception):
            self.kc.stop_channels()
        await self.km.restart_kernel(now=True)
        self.kc = self.km.client()
        self.kc.start_channels()
        await self.kc.wait_for_ready(timeout=60)
        self.reader = asyncio.create_task(self._read_iopub())
        self.state = "idle"
        await self.broadcast({"type": "status", "state": "idle"})

    async def shutdown(self) -> None:
        for task in (self.reader, self.watcher):
            if task:
                task.cancel()
        with contextlib.suppress(Exception):
            self.kc.stop_channels()
        with contextlib.suppress(Exception):
            await self.km.shutdown_kernel(now=True)
        self.state = "dead"
        await self.broadcast({"type": "status", "state": "dead"})


class KernelPool:
    def __init__(self) -> None:
        self.sessions: dict[str, KernelSession] = {}
        self.lock = asyncio.Lock()

    async def get(self, key: str, cwd: Path) -> KernelSession:
        async with self.lock:
            s = self.sessions.get(key)
            if s is None or s.state == "dead":
                self.sessions.pop(key, None)
                if len(self.sessions) >= MAX_KERNELS:  # stop the longest-idle unwatched kernel to make room
                    idle = sorted((k for k, v in self.sessions.items() if not v.subscribers and v.state != "busy"),
                                  key=lambda k: self.sessions[k].last_used)
                    if not idle:
                        raise RuntimeError(f"{MAX_KERNELS} notebooks are already running; stop one first "
                                           "(Activity page) or set VIXANA_MAX_KERNELS")
                    await self._drop_locked(idle[0])
                s = KernelSession(key, cwd)
                self.sessions[key] = s
                try:
                    await s.start()
                except Exception:
                    self.sessions.pop(key, None)
                    raise
            return s

    async def drop(self, key: str) -> None:
        await self._drop_locked(key)

    async def _drop_locked(self, key: str) -> None:
        s = self.sessions.pop(key, None)
        if s:
            await s.shutdown()

    async def reap(self) -> None:
        """Stop kernels nobody has used or watched for ``IDLE_SHUTDOWN_SECONDS``."""
        now = time.time()
        for key, s in list(self.sessions.items()):
            if not s.subscribers and s.state == "idle" and now - s.last_used > IDLE_SHUTDOWN_SECONDS:
                await self.drop(key)

    def running(self, user: str) -> list[dict[str, Any]]:
        prefix = user + ":"
        return [{"path": k[len(prefix):], "state": s.state, "last_used": s.last_used}
                for k, s in self.sessions.items() if k.startswith(prefix)]

    async def shutdown_all(self) -> None:
        for key in list(self.sessions):
            await self.drop(key)


class CreatePayload(BaseModel):
    name: str = "Untitled"


class SavePayload(BaseModel):
    content: dict[str, Any]


class RenamePayload(BaseModel):
    name: str


def _clean_name(name: str) -> str:
    name = SAFE_NAME.sub("", name).strip().removesuffix(NB_SUFFIX).strip(" .") or "Untitled"
    return name[:120]


def build_notebook_router(outputs_dir: Path, workspaces_dir: Path | None = None) -> tuple[APIRouter, KernelPool]:
    files = NotebookFiles(outputs_dir, workspaces_dir)
    pool = KernelPool()
    KernelSession.extra_env = {"VIXANA_OUTPUTS_DIR": str(outputs_dir), "VIXANA_STUDIO_HOME": str(outputs_dir.parent)}
    router = APIRouter(prefix="/notebooks", tags=["notebooks"])

    @router.get("")
    def list_notebooks(request: Request) -> dict[str, Any]:
        user = _user_id(request)
        running = {r["path"]: r["state"] for r in pool.running(user)}
        rows = files.listing(user)
        for r in rows:
            r["kernel"] = running.get(r["path"])
        return {"notebooks": rows}

    @router.post("")
    def create_notebook(payload: CreatePayload, request: Request) -> dict[str, Any]:
        user = _user_id(request)
        root = files.user_root(user)
        base = _clean_name(payload.name)
        path, n = root / f"{base}{NB_SUFFIX}", 1
        while path.exists():
            n += 1
            path = root / f"{base} {n}{NB_SUFFIX}"
        path.write_text(json.dumps(new_notebook(base if base != "Untitled" else ""), indent=1))
        return {"path": files.rel(user, path), "name": path.stem}

    @router.post("/upload")
    async def upload_notebook(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        """A notebook from anywhere (Kaggle, Colab, GitHub): kept in your notebooks, opened like any other."""
        import nbformat

        name = Path(file.filename or "notebook.ipynb").name
        if not name.endswith(NB_SUFFIX):
            raise HTTPException(400, "choose a .ipynb notebook file")
        data = await file.read()
        try:
            nb = nbformat.reads(data.decode("utf-8"), as_version=4)
        except Exception as exc:  # noqa: BLE001 - not a notebook
            raise HTTPException(400, f"{name} is not a notebook: {exc}") from exc
        user = _user_id(request)
        root = files.user_root(user)
        base = _clean_name(Path(name).stem)
        path, n = root / f"{base}{NB_SUFFIX}", 1
        while path.exists():
            n += 1
            path = root / f"{base} {n}{NB_SUFFIX}"
        path.write_text(nbformat.writes(nb), encoding="utf-8")
        return {"path": files.rel(user, path), "name": path.stem}

    @router.get("/kernels")
    def kernels(request: Request) -> dict[str, Any]:
        return {"kernels": pool.running(_user_id(request))}

    @router.post("/kernels/stop/{rel:path}")
    async def stop_kernel(rel: str, request: Request) -> dict[str, Any]:
        user = _user_id(request)
        files.resolve(user, rel)  # validates path stays within user's roots
        await pool.drop(f"{user}:{rel.strip('/')}")
        return {"stopped": True, "path": rel.strip("/")}

    @router.get("/file/{rel:path}")
    def read_notebook(rel: str, request: Request) -> dict[str, Any]:
        user = _user_id(request)
        path = files.resolve(user, rel)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Notebook not found")
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            raise HTTPException(status_code=422, detail="This file is not a valid notebook") from None
        return {"path": files.rel(user, path), "name": path.stem, "content": content,
                "modified": path.stat().st_mtime, "writable": os.access(path, os.W_OK)}

    @router.put("/file/{rel:path}")
    def save_notebook(rel: str, payload: SavePayload, request: Request) -> dict[str, Any]:
        import nbformat

        user = _user_id(request)
        path = files.resolve(user, rel)
        try:
            nb = nbformat.from_dict(payload.content)
            nbformat.validate(nb)
        except Exception as exc:  # noqa: BLE001 - nbformat raises several types
            raise HTTPException(status_code=422, detail=f"Not a valid notebook: {str(exc)[:200]}") from None
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(nbformat.writes(nb), encoding="utf-8")
        os.replace(tmp, path)
        return {"path": files.rel(user, path), "modified": path.stat().st_mtime}

    @router.post("/rename/{rel:path}")
    async def rename_notebook(rel: str, payload: RenamePayload, request: Request) -> dict[str, Any]:
        user = _user_id(request)
        path = files.resolve(user, rel)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Notebook not found")
        target = path.with_name(_clean_name(payload.name) + NB_SUFFIX)
        if target.exists() and target != path:
            raise HTTPException(status_code=409, detail="A notebook with that name already exists")
        await pool.drop(f"{user}:{rel.strip('/')}")
        path.rename(target)
        return {"path": files.rel(user, target), "name": target.stem}

    @router.post("/move/{rel:path}")
    async def move_notebook(rel: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user = _user_id(request)
        path = files.resolve(user, rel)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Notebook not found")
        raw_folder = str(payload.get("folder") or "").strip().strip("/\\")
        parts = [re.sub(r"[^A-Za-z0-9._ -]+", "_", p).strip() for p in re.split(r"[/\\]+", raw_folder) if p.strip() and p not in (".", "..")]
        dest_dir = files.user_root(user)
        for part in parts:
            dest_dir = dest_dir / part
        dest_dir.mkdir(parents=True, exist_ok=True)
        target = dest_dir / path.name
        if target.exists() and target != path:
            raise HTTPException(status_code=409, detail="A notebook with that name already exists in that folder")
        await pool.drop(f"{user}:{rel.strip('/')}")
        shutil.move(str(path), str(target))
        return {"path": files.rel(user, target), "name": target.stem, "folder": "/".join(parts)}

    @router.delete("/file/{rel:path}")
    async def delete_notebook(rel: str, request: Request) -> dict[str, Any]:
        """Moves the notebook to the folder's ``.trash`` (recoverable), never deletes it."""
        user = _user_id(request)
        path = files.resolve(user, rel)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Notebook not found")
        await pool.drop(f"{user}:{rel.strip('/')}")
        trash = files.user_root(user) / ".trash"
        trash.mkdir(exist_ok=True)
        shutil.move(str(path), trash / f"{path.stem}.{int(time.time())}{NB_SUFFIX}")
        return {"trashed": True}

    @router.websocket("/ws/{rel:path}")
    async def notebook_socket(websocket: WebSocket, rel: str) -> None:
        user = _user_id(websocket)
        rel = rel.strip("/")
        if not same_origin(websocket):
            await websocket.close(code=4403)
            return
        try:
            path = files.resolve(user, rel)
        except HTTPException:
            await websocket.close(code=4404)
            return
        await websocket.accept()
        key = f"{user}:{rel}"
        queue: asyncio.Queue = asyncio.Queue()
        session: KernelSession | None = None

        async def pump() -> None:
            while True:
                await websocket.send_json(await queue.get())

        sender = asyncio.create_task(pump())
        try:
            await websocket.send_json({"type": "status", "state": "starting"})
            try:
                session = await pool.get(key, path.parent)
            except Exception as exc:  # noqa: BLE001 - kernel failed to start
                await websocket.send_json({"type": "status", "state": "dead", "detail": str(exc)[:300]})
                return
            session.subscribers.add(queue)
            await websocket.send_json({"type": "status", "state": session.state})
            while True:
                msg = await websocket.receive_json()
                op = msg.get("op")
                if (session is None or session.state == "dead") and op in ("execute", "restart", "interrupt"):
                    if session is not None:
                        session.subscribers.discard(queue)
                    session = await pool.get(key, path.parent)  # a fresh kernel after a crash or a shutdown
                    session.subscribers.add(queue)
                    await websocket.send_json({"type": "status", "state": session.state})
                    if op != "execute":
                        continue
                if op == "execute":
                    session.execute(str(msg.get("cell_id", "")), str(msg.get("code", "")))
                elif op == "interrupt":
                    await session.interrupt()
                elif op == "restart":
                    await session.restart()
                elif op == "shutdown":
                    await pool.drop(key)
                    session = None
                    await websocket.send_json({"type": "status", "state": "dead"})
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            if session is not None:
                session.subscribers.discard(queue)
            await pool.reap()

    return router, pool
