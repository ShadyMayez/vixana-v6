"""HTTP endpoints for Vixana Studio (the ``vixana/`` web app): AutoML jobs, outputs and the JupyterLab space.

Runs are still started through ``POST /run`` (Gate 5 admission); this router only reads run state and output
folders, labels jobs, and starts or stops the local JupyterLab server. Local single-user tool: the JupyterLab
token is generated per start and kept in memory; nothing here is a production security boundary.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

JOB_LABEL_FILE = "studio_job.json"
JUPYTER_BASE_URL = "/jupyter/"
DEFAULT_JUPYTER_PORT = 8890
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}


def _local_caller(request: Request) -> bool:
    """The JupyterLab token is code execution: hand it only to same-machine pages (or non-browser callers)."""
    origin = request.headers.get("origin") or request.headers.get("referer")
    return origin is None or (urlparse(origin).hostname or "") in LOCAL_HOSTS


def downloads_dir() -> Path:
    """The user's Downloads folder (``VIXANA_DOWNLOADS_DIR``, else the XDG one), created if missing."""
    folder = Path(os.environ["VIXANA_DOWNLOADS_DIR"]) if os.environ.get("VIXANA_DOWNLOADS_DIR") else None
    try:
        if folder is not None:
            raise OSError  # an explicit folder wins
        out = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True, timeout=3).stdout.strip()
        if out and Path(out) != Path.home():
            folder = Path(out)
    except (OSError, subprocess.SubprocessError):
        pass
    folder = folder or Path.home() / "Downloads"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def safe_filename(name: str) -> str:
    base = Path(str(name).replace("\\", "/")).name.strip().strip(".") or "download"
    return "".join(c if c.isprintable() and c not in '<>:"|?*\x00' else "_" for c in base)[:200]


def unique_path(folder: Path, name: str) -> Path:
    path, n = folder / name, 1
    while path.exists():
        n += 1
        path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
    return path


def reveal(path: Path) -> bool:
    """Open a folder (or select a file) in the system's file manager; False when nothing could be opened."""
    import sys

    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)] if path.is_file() else ["open", str(path)])
        elif os.name == "nt":
            subprocess.Popen(["explorer", f"/select,{path}"] if path.is_file() else ["explorer", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path.parent if path.is_file() else path)])
        return True
    except OSError:
        return False


RUN_ID = re.compile(r"^run_[A-Za-z0-9_-]{1,64}$")


def _run_dir(outputs_dir: Path, run_id: str) -> Path:
    """The job's folder; a run id that is not ``run_…`` (``..``, a path) is not a job."""
    if not RUN_ID.match(run_id):
        raise HTTPException(status_code=404, detail="Job not found")
    return outputs_dir / run_id


class JobLabelPayload(BaseModel):
    name: str


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _job_name(run_dir: Path, run_id: str) -> str:
    return str(_read_json(run_dir / JOB_LABEL_FILE).get("name") or run_id)


class JupyterSpace:
    """One local JupyterLab server (JupyterLab 4, BSD-3-Clause) rooted at the outputs folder."""

    def __init__(self, root_dir: Path, repo_root: Path) -> None:
        self.root_dir = root_dir
        self.repo_root = repo_root
        self.port = int(os.environ.get("VIXANA_JUPYTER_PORT", DEFAULT_JUPYTER_PORT))
        self.token = ""
        self.process: subprocess.Popen | None = None
        self.started_at: float | None = None
        self._lock = threading.Lock()
        self.log_path = root_dir / "_jupyter" / "jupyterlab.log"
        self.pid_path = root_dir / "_jupyter" / "jupyterlab.pid"

    def executable(self) -> str | None:
        configured = os.environ.get("VIXANA_JUPYTER_BIN")
        candidates = [configured] if configured else []
        candidates += [str(self.repo_root / "backend" / ".venv-jupyter" / "bin" / "jupyter-lab"),
                       shutil.which("jupyter-lab") or ""]
        return next((c for c in candidates if c and Path(c).is_file()), None)

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def ready(self) -> bool:
        if not self.running():
            return False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{JUPYTER_BASE_URL}api/status?token={self.token}",
                                        timeout=1.5) as response:
                return response.status == 200
        except Exception:
            return False

    def status(self) -> dict[str, Any]:
        running = self.running()
        return {
            "app": "JupyterLab",
            "space": "default",
            "installed": self.executable() is not None,
            "status": ("InService" if self.ready() else "Pending") if running else "Stopped",
            "base_url": JUPYTER_BASE_URL,
            "port": self.port,
            "token": self.token if running else "",
            "root_dir": str(self.root_dir),
            "started_at": self.started_at if running else None,
        }

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self.running():
                return self.status()
            exe = self.executable()
            if exe is None:
                raise HTTPException(status_code=503, detail="JupyterLab is not installed (backend/.venv-jupyter)")
            if self._port_busy():
                self._stop_orphan()
            if self._port_busy():
                raise HTTPException(status_code=409, detail=f"port {self.port} is already in use")
            if Path(exe).is_relative_to(self.repo_root):  # only the bundled venv, never a user-wide install
                self._write_lab_overrides(Path(exe))
            self.token = secrets.token_hex(24)
            self.root_dir.mkdir(parents=True, exist_ok=True)
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(self.repo_root), os.environ.get("PYTHONPATH")]))}
            args = [exe, "--no-browser", f"--port={self.port}", "--ip=127.0.0.1",
                    f"--ServerApp.base_url={JUPYTER_BASE_URL}", f"--ServerApp.root_dir={self.root_dir}",
                    f"--IdentityProvider.token={self.token}",
                    "--ServerApp.tornado_settings={'headers': {'Content-Security-Policy': \"frame-ancestors 'self'\"}}"]
            log = self.log_path.open("ab")
            self.process = subprocess.Popen(args, cwd=str(self.root_dir), env=env, stdout=log, stderr=subprocess.STDOUT,
                                            start_new_session=True)
            self.started_at = time.time()
            self.pid_path.write_text(str(self.process.pid), encoding="utf-8")
        return self.status()

    def _port_busy(self) -> bool:
        with socket.socket() as probe:
            return probe.connect_ex(("127.0.0.1", self.port)) == 0

    def _stop_orphan(self) -> None:
        """A JupyterLab this Studio started before a backend crash still holds the port: stop it."""
        try:
            pid = int(self.pid_path.read_text(encoding="utf-8"))
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="ignore")
        except (OSError, ValueError):
            return
        if "jupyter-lab" not in cmdline or str(self.root_dir) not in cmdline:
            return  # not ours: leave it alone
        os.kill(pid, 15)
        for _ in range(50):
            if not self._port_busy():
                break
            time.sleep(0.2)

    @staticmethod
    def _write_lab_overrides(exe: Path) -> None:
        """Studio defaults for the bundled JupyterLab: light theme, no news fetching."""
        settings = exe.resolve().parents[1] / "share" / "jupyter" / "lab" / "settings" / "overrides.json"
        if settings.exists():
            return
        try:
            settings.parent.mkdir(parents=True, exist_ok=True)
            settings.write_text(json.dumps({
                "@jupyterlab/apputils-extension:themes": {"theme": "JupyterLab Light"},
                "@jupyterlab/apputils-extension:notification": {"fetchNews": "false"},
            }, indent=2), encoding="utf-8")
        except OSError:
            pass  # a read-only install keeps JupyterLab's own defaults

    def stop(self) -> dict[str, Any]:
        with self._lock:
            if self.running():
                assert self.process is not None
                self.process.terminate()
                try:
                    self.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.process.kill()
            self.process, self.started_at, self.token = None, None, ""
            self.pid_path.unlink(missing_ok=True)
        return self.status()


def build_studio_router(*, runs: dict[str, dict[str, Any]], outputs_dir: Path, repo_root: Path,
                        list_files: Callable[[Path], list[str]], registry: Any) -> tuple[APIRouter, JupyterSpace]:
    router = APIRouter(prefix="/studio", tags=["studio"])
    jupyter = JupyterSpace(outputs_dir, repo_root)

    def summary(run_id: str, state: dict[str, Any] | None) -> dict[str, Any]:
        run_dir = outputs_dir / run_id
        core = (state or {}).get("core_v5_7") or _read_json(run_dir / "core_v5_7_summary.json")
        status = str((state or {}).get("status") or ("completed" if core else "unknown"))
        started = (state or {}).get("started_at") or (run_dir.stat().st_mtime if run_dir.exists() else None)
        return {
            "run_id": run_id,
            "name": _job_name(run_dir, run_id),
            "status": status,
            "stage": (state or {}).get("stage", status),
            "architecture": (state or {}).get("architecture_mode") or (core.get("architecture") if core else ""),
            "system": (core or {}).get("system") or (state or {}).get("pipeline_config", {}).get("model", ""),
            "target": (state or {}).get("target_col") or (core or {}).get("target_col", ""),
            "dataset": Path(str((state or {}).get("source_csv_path") or "")).name or (core or {}).get("dataset", ""),
            "task_type": core.get("task_type") if core else (state or {}).get("task_type_override", ""),
            "metric": core.get("metric_id") if core else (state or {}).get("primary_metric_name", ""),
            "score": (core.get("oof_metrics") or {}).get(core.get("metric_id"), core.get("ensemble_selection_score")) if core else (
                (state or {}).get("best_score") if status == "completed" else None),
            "budget_minutes": (state or {}).get("requested_max_minutes") or (
                round(core["budget_seconds"] / 60, 2) if (core or {}).get("budget_seconds") else None),
            "started_at": started,
            "elapsed_seconds": int(time.time() - started) if started and status == "running" else (
                (state or {}).get("elapsed_seconds") or _read_json(run_dir / "run_logs.json").get("elapsed_seconds")
                or (core or {}).get("fit_seconds")),
            "error": (state or {}).get("error"),
            "compare_count": len((state or {}).get("compare_systems") or []),
            "live": state is not None,
        }

    @router.get("/jobs")
    async def list_jobs() -> dict[str, Any]:
        jobs = {run_id: summary(run_id, state) for run_id, state in runs.items()}
        if outputs_dir.exists():
            for path in outputs_dir.glob("run_*/core_v5_7_summary.json"):
                run_id = path.parent.name
                if run_id not in jobs:
                    jobs[run_id] = summary(run_id, None)
        ordered = sorted(jobs.values(), key=lambda j: -(j["started_at"] or 0))
        return {"jobs": ordered}

    @router.get("/jobs/{run_id}")
    async def job_detail(run_id: str) -> dict[str, Any]:
        state = runs.get(run_id)
        run_dir = _run_dir(outputs_dir, run_id)
        if state is None and not run_dir.exists():
            raise HTTPException(status_code=404, detail="Job not found")
        core = (state or {}).get("core_v5_7")
        if core is None and (run_dir / "core_v5_7_summary.json").exists():
            core = {**_read_json(run_dir / "core_v5_7_summary.json"),
                    "leaderboard": json.loads((run_dir / "leaderboard.json").read_text()) if (run_dir / "leaderboard.json").exists() else [],
                    "test_metrics": _read_json(run_dir / "metrics.json").get("test", {})}
        files = list_files(run_dir) if run_dir.exists() else []
        return {
            **summary(run_id, state),
            # after a restart a finished run is only on disk: its log is in run_logs.json
            "messages": list((state or {}).get("agent_messages")
                             or _read_json(run_dir / "run_logs.json").get("agent_messages", []))[-200:],
            "core_v5_7": core,
            "metrics": (state or {}).get("metrics") or (core or {}).get("oof_metrics", {}),
            "architecture_contract": (state or {}).get("architecture_contract"),
            "registry_model_id": (state or {}).get("registry_model_id") or (core or {}).get("registry_model_id"),
            "files": files,
            "comparison": (state or {}).get("comparison") or _read_json(run_dir / "comparison.json") or None,
            "compare_systems": list((state or {}).get("compare_systems") or []),
            "notebook_path": f"{run_id}/vixana_core_v5_7_setup.ipynb" if (run_dir / "vixana_core_v5_7_setup.ipynb").exists() else None,
        }

    @router.post("/jobs/{run_id}/name")
    async def name_job(run_id: str, payload: JobLabelPayload) -> dict[str, Any]:
        run_dir = _run_dir(outputs_dir, run_id)
        if run_id not in runs and not run_dir.exists():
            raise HTTPException(status_code=404, detail="Job not found")
        name = payload.name.strip()[:63]
        if not name:
            raise HTTPException(status_code=422, detail="name must not be empty")
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / JOB_LABEL_FILE).write_text(json.dumps({"name": name}), encoding="utf-8")
        return {"run_id": run_id, "name": name}

    @router.delete("/jobs/{run_id}")
    async def delete_job(run_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", run_id):
            raise HTTPException(status_code=422, detail="Invalid run id")
        run_dir = outputs_dir / run_id
        state = runs.get(run_id)
        if state is None and not run_dir.exists():
            raise HTTPException(status_code=404, detail="Job not found")
        if state is not None:
            state["stop_requested"] = True
            state["status"] = "stopped"
            runs.pop(run_id, None)
        if run_dir.exists():
            import shutil
            trash = outputs_dir / ".trash"
            trash.mkdir(parents=True, exist_ok=True)
            shutil.move(str(run_dir), str(trash / f"{run_id}.{int(time.time())}"))
        return {"deleted": True, "run_id": run_id}

    installs: dict[str, dict[str, Any]] = {}  # system -> {"state": installing|failed|done, "log": [...]}

    @router.get("/systems")
    def list_systems() -> dict[str, Any]:
        from .automl.comparison.run import available_systems
        systems = available_systems()
        for s in systems:
            job = installs.get(s["system"])
            if job:
                s["install"] = {"state": job["state"], "log": job["log"][-6:]}
        return {"systems": systems}

    @router.post("/systems/{name}/install")
    def install_system(name: str) -> dict[str, Any]:
        """Install a comparison system in its own environment (install.py), in the background; poll /systems."""
        import threading
        from .automl.comparison.install import SPECS, install, missing_requirement
        if name not in SPECS:
            raise HTTPException(status_code=404, detail="Unknown comparison system")
        need = missing_requirement(name)
        if need:
            raise HTTPException(status_code=409, detail=need)
        if installs.get(name, {}).get("state") == "installing":
            return {"state": "installing"}
        job = installs[name] = {"state": "installing", "log": []}

        def work() -> None:
            try:
                install(name, say=lambda m: job["log"].append(str(m)))
                job["state"] = "done"
            except Exception as exc:  # noqa: BLE001 - shown to the user as is
                job["log"].append(f"{type(exc).__name__}: {exc}")
                job["state"] = "failed"

        threading.Thread(target=work, daemon=True, name=f"install-{name}").start()
        return {"state": "installing"}

    @router.delete("/systems/{name}")
    def remove_system(name: str) -> dict[str, Any]:
        from .automl.comparison.install import SPECS, remove
        if name not in SPECS:
            raise HTTPException(status_code=404, detail="Unknown comparison system")
        installs.pop(name, None)
        return {"removed": remove(name)}

    @router.get("/engines")
    def list_engines(refresh: bool = False) -> dict[str, Any]:
        """The two Vixana engines and whether each can train now (the GPU one names its reason when not)."""
        from .automl.vixana_engines import get_engine
        out = []
        for name in ("cpu", "gpu"):
            engine = get_engine(name)
            ok, reason = engine.available(refresh)
            out.append({"engine": name, "system": engine.SYSTEM_NAME, "architecture": engine.architecture,
                        "available": ok, "reason": reason})
        return {"engines": out}

    @router.get("/models")
    async def list_models() -> dict[str, Any]:
        return {"models": registry.list_models(limit=200)}

    @router.delete("/models/{model_id}")
    async def delete_model(model_id: str) -> dict[str, Any]:
        if not registry.delete_model(model_id):
            raise HTTPException(status_code=404, detail="Model not found")
        return {"deleted": True, "model_id": model_id}

    @router.post("/downloads/save")
    async def save_download(request: Request, name: str) -> dict[str, Any]:
        """Desktop window: it has no download manager, so the page sends the bytes it fetched and they are kept in
        the user's Downloads folder (never overwriting a file). Only from this computer."""
        if not _local_caller(request) or (request.client and request.client.host not in ("127.0.0.1", "::1", "localhost", "testclient")):
            raise HTTPException(status_code=403, detail="Files are saved only from this computer")
        folder = downloads_dir()
        target = unique_path(folder, safe_filename(name))
        written, limit = 0, 8 << 30
        try:
            with target.open("wb") as out:
                async for chunk in request.stream():
                    written += len(chunk)
                    if written > limit:
                        raise HTTPException(status_code=413, detail="The file is too large to save")
                    out.write(chunk)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return {"path": str(target), "folder": str(folder), "name": target.name, "bytes": written}

    @router.post("/downloads/reveal")
    def reveal_download(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Show a saved file in the system's file manager (only inside the Downloads folder)."""
        if not _local_caller(request):
            raise HTTPException(status_code=403, detail="Only from this computer")
        folder = downloads_dir().resolve()
        path = Path(str(payload.get("path") or "")).resolve()
        if path != folder and folder not in path.parents:
            raise HTTPException(status_code=400, detail="Not a saved download")
        opened = reveal(path if path.exists() else folder)
        return {"opened": opened}

    @router.get("/predictions/{filename}")
    async def download_predictions(filename: str):
        scoring = (outputs_dir / "scoring").resolve()
        path = (scoring / filename).resolve()
        if path.parent != scoring or not path.is_file():
            raise HTTPException(status_code=404, detail="Prediction file not found")
        return FileResponse(path, filename=filename, media_type="text/csv")

    # Plain functions: FastAPI runs them in its thread pool, so the readiness probe never blocks the event loop.
    @router.get("/jupyter")
    def jupyter_status(request: Request) -> dict[str, Any]:
        return _redact(jupyter.status(), request)

    @router.post("/jupyter/start")
    def jupyter_start(request: Request) -> dict[str, Any]:
        if not _local_caller(request):
            raise HTTPException(status_code=403, detail="JupyterLab can be started only from this machine")
        return _redact(jupyter.start(), request)

    @router.post("/jupyter/stop")
    def jupyter_stop() -> dict[str, Any]:
        return jupyter.stop()

    def _redact(status: dict[str, Any], request: Request) -> dict[str, Any]:
        return status if _local_caller(request) else {**status, "token": ""}

    return router, jupyter
