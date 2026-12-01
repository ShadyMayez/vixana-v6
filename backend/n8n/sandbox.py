"""The code sandbox for n8n's assistant, served by Vixana on this computer (n8n's "n8n-sandbox" service protocol).

n8n's workflow builder writes TypeScript with n8n's workflow toolkit and runs ``npm install`` and Node in a sandbox,
normally a Docker container or Daytona. Vixana provides it locally instead, so the assistant works with no Docker and
no extra account:

- A sandbox is a folder, ``<n8n home>/sandboxes/<id>/home``, which commands see as ``/home/user`` (the path n8n's
  builder uses).
- On Linux, every command runs inside **bubblewrap** (``bwrap``): a new mount, user, PID and IPC namespace; the host's
  ``/usr`` and a few files from ``/etc`` read-only; Node read-only; the sandbox folder the only writable place besides
  a private ``/tmp``; the network on (npm needs it). The user's home and files are not visible. Without ``bwrap``
  (other systems, or a Linux without it), commands run directly in the sandbox folder, with ``/home/user`` in the
  command rewritten to it: that is not isolated, and the status says so.

Protocol (``@n8n/sandbox-client``): ``POST /sandboxes``, ``GET|DELETE /sandboxes/{id}``, ``POST
/sandboxes/{id}/executions`` (NDJSON events: started, stdout, stderr, exit), ``GET|DELETE
/sandboxes/{id}/executions/{exec}``, and the file routes. ``X-Api-Key`` must be the key Vixana gave n8n.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import secrets
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Callable

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

VIRTUAL_HOME = "/home/user"
ID = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
MAX_OUTPUT = 4_000_000  # bytes of stdout + stderr kept per execution


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


class Execution:
    def __init__(self, exec_id: str) -> None:
        self.id = exec_id
        self.events: list[dict[str, Any]] = []
        self.done = asyncio.Event()
        self.changed = asyncio.Event()
        self.proc: asyncio.subprocess.Process | None = None
        self.size = 0

    def add(self, event: dict[str, Any]) -> None:
        event["seq"] = len(self.events)
        self.events.append(event)
        self.changed.set()
        self.changed = asyncio.Event()
        if event["type"] in ("exit", "error"):
            self.done.set()

    async def follow(self, after: int = -1) -> AsyncIterator[bytes]:
        i = after + 1
        while True:
            while i < len(self.events):
                yield (json.dumps(self.events[i]) + "\n").encode()
                i += 1
            if self.done.is_set() and i >= len(self.events):
                return
            waiter = self.changed
            await waiter.wait()


class LocalSandboxes:
    def __init__(self, root: Path, node_bin: Callable[[], Path | None]) -> None:
        self.root = root
        self.node_bin = node_bin
        self.key = secrets.token_urlsafe(32)
        self.bwrap = shutil.which("bwrap") if sys.platform.startswith("linux") else None
        self.execs: dict[str, dict[str, Execution]] = {}

    # ---------------------------------------------------------------------------------------- sandboxes
    def home(self, sid: str) -> Path:
        if not ID.match(sid):
            raise HTTPException(400, "bad sandbox id")
        return self.root / sid / "home"

    def record(self, sid: str) -> dict[str, Any]:
        base = self.root / sid
        meta = {}
        try:
            meta = json.loads((base / "sandbox.json").read_text())
        except (OSError, ValueError):
            pass
        st = base.stat()
        return {"id": sid, "status": "running", "created_at": int(meta.get("created", st.st_ctime) * 1000),
                "last_active_at": int(st.st_mtime * 1000), "ephemeral": bool(meta.get("ephemeral"))}

    def create(self, sid: str | None, ephemeral: bool) -> dict[str, Any]:
        sid = sid or f"sbx-{secrets.token_hex(8)}"
        home = self.home(sid)
        (home / "workspace").mkdir(parents=True, exist_ok=True)
        meta = self.root / sid / "sandbox.json"
        if not meta.exists():
            meta.write_text(json.dumps({"created": time.time(), "ephemeral": ephemeral}))
        return self.record(sid)

    def delete(self, sid: str) -> None:
        for e in (self.execs.pop(sid, {}) or {}).values():
            if e.proc and e.proc.returncode is None:
                e.proc.kill()
        shutil.rmtree(self.root / sid, ignore_errors=True)

    def path(self, sid: str, virtual: str) -> Path:
        """A path n8n gives (``/home/user/…`` or relative to the workspace) -> the real path, kept inside."""
        home = self.home(sid)
        if not home.exists():
            raise HTTPException(404, "sandbox not found")
        v = virtual or ""
        if v == VIRTUAL_HOME or v.startswith(VIRTUAL_HOME + "/"):
            real = home / v[len(VIRTUAL_HOME):].lstrip("/")
        elif v.startswith("/"):
            raise HTTPException(400, f"path outside the sandbox: {virtual}")
        else:
            real = home / "workspace" / v
        real = Path(os.path.normpath(real))
        if real != home and not str(real).startswith(str(home) + os.sep):
            raise HTTPException(400, f"path outside the sandbox: {virtual}")
        return real

    # ---------------------------------------------------------------------------------------- commands
    def argv(self, sid: str, command: str, workdir: str | None) -> tuple[list[str], dict[str, str], str]:
        home = self.home(sid)
        node = self.node_bin()
        path = [str(node)] if node else []
        path += ["/usr/local/bin", "/usr/bin", "/bin"]
        env = {"HOME": VIRTUAL_HOME, "PATH": ":".join(path), "LANG": "C.UTF-8", "TERM": "dumb", "CI": "1",
               "npm_config_update_notifier": "false", "npm_config_fund": "false", "npm_config_audit": "false"}
        cwd = workdir or f"{VIRTUAL_HOME}/workspace"
        if not self.bwrap:  # not isolated: rewrite the sandbox's paths to the real folder
            real_home = str(home)
            env["HOME"] = real_home
            cmd = command.replace(VIRTUAL_HOME, real_home)
            real_cwd = cwd.replace(VIRTUAL_HOME, real_home) if cwd.startswith(VIRTUAL_HOME) else real_home
            return ["/bin/bash", "-c", f"cd {json.dumps(real_cwd)} 2>/dev/null; {cmd}"], env, real_home
        args = [self.bwrap, "--die-with-parent", "--new-session", "--unshare-all", "--share-net",
                "--ro-bind", "/usr", "/usr", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
                "--bind", str(home), VIRTUAL_HOME]
        for top in ("/bin", "/sbin", "/lib", "/lib64"):
            if os.path.islink(top):
                args += ["--symlink", os.readlink(top), top]
            elif os.path.isdir(top):
                args += ["--ro-bind", top, top]
        for f in ("/etc/resolv.conf", "/etc/hosts", "/etc/nsswitch.conf", "/etc/passwd", "/etc/group",
                  "/etc/ssl", "/etc/pki", "/etc/ca-certificates", "/etc/alternatives", "/etc/localtime",
                  "/etc/os-release"):
            if os.path.exists(f):
                args += ["--ro-bind", f, f]
        if node and not str(node).startswith("/usr/"):
            node_root = node.parent  # its bin folder; npm lives next to it (../lib/node_modules)
            prefix = node_root.parent
            args += ["--ro-bind", str(prefix), str(prefix)]
        args += ["--chdir", cwd if cwd.startswith(VIRTUAL_HOME) else f"{VIRTUAL_HOME}/workspace",
                 "/bin/bash", "-c", command]
        return args, env, str(home)

    async def run(self, sid: str, body: dict[str, Any]) -> Execution:
        home = self.home(sid)
        if not home.exists():
            raise HTTPException(404, "sandbox not found")
        exec_id = str(body.get("exec_id") or secrets.token_hex(8))
        execs = self.execs.setdefault(sid, {})
        if exec_id in execs:
            return execs[exec_id]
        e = Execution(exec_id)
        execs[exec_id] = e
        argv, env, cwd = self.argv(sid, str(body.get("command") or ""), body.get("workdir"))
        for k, v in (body.get("env") or {}).items():
            if v is not None and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(k)):
                env[str(k)] = str(v)
        timeout = max(1.0, float(body.get("timeout_ms") or 600_000) / 1000)
        asyncio.get_running_loop().create_task(self._drive(e, argv, env, cwd, timeout))
        return e

    async def _drive(self, e: Execution, argv: list[str], env: dict[str, str], cwd: str, timeout: float) -> None:
        start = time.time()
        e.add({"type": "started", "exec_id": e.id})
        try:
            e.proc = await asyncio.create_subprocess_exec(*argv, env=env, cwd=cwd, stdin=asyncio.subprocess.DEVNULL,
                                                          stdout=asyncio.subprocess.PIPE,
                                                          stderr=asyncio.subprocess.PIPE)
        except OSError as exc:
            e.add({"type": "error", "error": f"could not start the command: {exc}"})
            return

        async def pump(stream: Any, kind: str) -> None:
            while chunk := await stream.read(65536):
                if e.size < MAX_OUTPUT:
                    e.size += len(chunk)
                    e.add({"type": kind, "data": chunk.decode(errors="replace")})

        timed_out = False
        try:
            await asyncio.wait_for(asyncio.gather(pump(e.proc.stdout, "stdout"), pump(e.proc.stderr, "stderr"),
                                                  e.proc.wait()), timeout)
        except asyncio.TimeoutError:
            timed_out = True
            e.proc.kill()
            await e.proc.wait()
        code = e.proc.returncode if e.proc.returncode is not None else -1
        killed = code < 0 and not timed_out
        e.add({"type": "exit", "exit_code": 124 if timed_out else max(code, 0) if code >= 0 else 137,
               "success": code == 0 and not timed_out, "execution_time_ms": int((time.time() - start) * 1000),
               "timed_out": timed_out, "killed": killed or timed_out})

    def find(self, sid: str, exec_id: str) -> Execution:
        e = (self.execs.get(sid) or {}).get(exec_id)
        if e is None:
            raise HTTPException(404, "execution not found")
        return e

    def status(self) -> dict[str, Any]:
        return {"isolated": bool(self.bwrap), "tool": "bubblewrap" if self.bwrap else None}


def build_sandbox_router(sandboxes: LocalSandboxes) -> APIRouter:
    router = APIRouter(prefix="/sandbox", tags=["n8n-sandbox"])  # under /studio/n8n

    def auth(request: Request) -> None:
        given = request.headers.get("x-api-key", "")
        if not given or not hmac.compare_digest(given, sandboxes.key):
            raise HTTPException(401, "not n8n")

    @router.post("/sandboxes")
    async def create(request: Request) -> dict[str, Any]:
        auth(request)
        body = await request.json() if await request.body() else {}
        return sandboxes.create(body.get("id"), bool(body.get("ephemeral")))

    @router.get("/sandboxes/{sid}")
    def get(sid: str, request: Request) -> dict[str, Any]:
        auth(request)
        if not (sandboxes.root / sid).exists() or not ID.match(sid):
            raise HTTPException(404, "sandbox not found")
        return sandboxes.record(sid)

    @router.delete("/sandboxes/{sid}")
    def delete(sid: str, request: Request) -> Response:
        auth(request)
        sandboxes.home(sid)
        sandboxes.delete(sid)
        return Response(status_code=204)

    @router.post("/sandboxes/{sid}/executions")
    async def execute(sid: str, request: Request) -> StreamingResponse:
        auth(request)
        e = await sandboxes.run(sid, await request.json())
        return StreamingResponse(e.follow(), media_type="application/x-ndjson")

    @router.get("/sandboxes/{sid}/executions/{exec_id}")
    def resume(sid: str, exec_id: str, request: Request, after: int = -1) -> StreamingResponse:
        auth(request)
        return StreamingResponse(sandboxes.find(sid, exec_id).follow(after), media_type="application/x-ndjson")

    @router.delete("/sandboxes/{sid}/executions/{exec_id}")
    def kill(sid: str, exec_id: str, request: Request) -> Response:
        auth(request)
        e = (sandboxes.execs.get(sid) or {}).pop(exec_id, None)
        if e and e.proc and e.proc.returncode is None:
            e.proc.kill()
        return Response(status_code=204)

    @router.get("/sandboxes/{sid}/files/content")
    def read(sid: str, path: str, request: Request) -> Response:
        auth(request)
        real = sandboxes.path(sid, path)
        if not real.is_file():
            raise HTTPException(404, "file not found")
        return Response(real.read_bytes(), media_type="application/octet-stream")

    @router.put("/sandboxes/{sid}/files")
    async def write(sid: str, path: str, request: Request, overwrite: str = "true") -> Response:
        auth(request)
        real = sandboxes.path(sid, path)
        if real.exists() and overwrite != "true":
            raise HTTPException(409, "file exists")
        real.parent.mkdir(parents=True, exist_ok=True)
        real.write_bytes(await request.body())
        return Response(status_code=204)

    @router.post("/sandboxes/{sid}/files")
    async def append(sid: str, path: str, request: Request) -> Response:
        auth(request)
        real = sandboxes.path(sid, path)
        real.parent.mkdir(parents=True, exist_ok=True)
        with open(real, "ab") as out:
            out.write(await request.body())
        return Response(status_code=204)

    @router.delete("/sandboxes/{sid}/files")
    def remove(sid: str, path: str, request: Request, recursive: str = "false", force: str = "false") -> Response:
        auth(request)
        real = sandboxes.path(sid, path)
        if real == sandboxes.home(sid):
            raise HTTPException(400, "not the sandbox itself")
        if not real.exists():
            if force == "true":
                return Response(status_code=204)
            raise HTTPException(404, "not found")
        if real.is_dir() and not real.is_symlink():
            if recursive != "true":
                real.rmdir()
            else:
                shutil.rmtree(real)
        else:
            real.unlink()
        return Response(status_code=204)

    @router.post("/sandboxes/{sid}/files/copy")
    async def copy(sid: str, request: Request) -> Response:
        auth(request)
        body = await request.json()
        src, dest = sandboxes.path(sid, body["src"]), sandboxes.path(sid, body["dest"])
        if dest.exists() and not body.get("overwrite"):
            raise HTTPException(409, "destination exists")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            if not body.get("recursive"):
                raise HTTPException(400, "a folder needs recursive")
            shutil.copytree(src, dest, symlinks=True, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dest)
        return Response(status_code=204)

    @router.post("/sandboxes/{sid}/files/move")
    async def move(sid: str, request: Request) -> Response:
        auth(request)
        body = await request.json()
        src, dest = sandboxes.path(sid, body["src"]), sandboxes.path(sid, body["dest"])
        if dest.exists() and not body.get("overwrite"):
            raise HTTPException(409, "destination exists")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
        return Response(status_code=204)

    @router.post("/sandboxes/{sid}/mkdir")
    def mkdir(sid: str, path: str, request: Request, recursive: str = "false") -> Response:
        auth(request)
        real = sandboxes.path(sid, path)
        real.mkdir(parents=recursive == "true", exist_ok=True)
        return Response(status_code=204)

    @router.get("/sandboxes/{sid}/files")
    def listing(sid: str, request: Request, path: str = VIRTUAL_HOME + "/workspace", recursive: str = "false",
                extension: str | None = None) -> JSONResponse:
        auth(request)
        real = sandboxes.path(sid, path)
        if not real.is_dir():
            raise HTTPException(404, "not a folder")
        items = real.rglob("*") if recursive == "true" else real.iterdir()
        out = []
        for p in items:
            if extension and not p.name.endswith(extension):
                continue
            st = p.lstat()
            name = str(p.relative_to(real)) if recursive == "true" else p.name
            out.append({"name": name, "size": st.st_size, "is_dir": p.is_dir(),
                        "type": "directory" if p.is_dir() else "file", "mod_time": _iso(st.st_mtime)})
        return JSONResponse(out)

    @router.get("/sandboxes/{sid}/stat")
    def stat(sid: str, path: str, request: Request) -> dict[str, Any]:
        auth(request)
        real = sandboxes.path(sid, path)
        if not real.exists():
            raise HTTPException(404, "not found")
        st = real.stat()
        return {"name": real.name, "path": path, "type": "directory" if real.is_dir() else "file",
                "size": st.st_size, "created_at": _iso(st.st_ctime), "modified_at": _iso(st.st_mtime)}

    return router
