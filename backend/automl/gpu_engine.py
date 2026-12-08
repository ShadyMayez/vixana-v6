"""RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED: G-final from the app's Python, through a worker in the GPU venv.

The app runs on the system Python; G-final needs the GPU venv (torch with CUDA, ``sdm`` for Kumo-Tabular). So:

- ``fit_gpu`` starts ``python -m backend.automl.gpu_worker fit`` in the GPU venv for one training run and returns a
  ``GpuModelHandle``;
- the handle is a small picklable object (metadata plus the fitted model's bytes). It saves and loads anywhere;
  ``predict`` / ``predict_proba`` send the rows to one shared ``gpu_worker serve`` process, started on first use
  and stopped after ``IDLE_SECONDS`` without requests, which loads each model once.

Paths: ``VIXANA_GPU_PYTHON`` and ``VIXANA_MODELS_DIR`` (Kumo weights); unset, the per-user folder
(``~/.local/share/vixana/venvs/gpu``, ``…/models``) and then the checkout's ``artifacts/`` are used. Frames cross the process boundary as plain columns (``to_plain`` / ``from_plain``).
"""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
IDLE_SECONDS = 600.0
STATUS_TTL = 300.0  # the venv probe (torch + Kumo import) takes seconds; the busy check is never cached
KUMO_DIRNAME = "kumo_tabular_v1.0.1"


# ---------------------------------------------------------------------------------------------- environment
def user_home() -> Path:
    """Per-user install folder: ``$VIXANA_HOME`` or ``~/.local/share/vixana`` (``%LOCALAPPDATA%\\Vixana`` on Windows)."""
    if os.environ.get("VIXANA_HOME"):
        return Path(os.environ["VIXANA_HOME"])
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Vixana"
    return Path.home() / ".local" / "share" / "vixana"


def _venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def gpu_python() -> Path:
    """``VIXANA_GPU_PYTHON``, else the per-user GPU venv, else the checkout's research venv."""
    raw = os.environ.get("VIXANA_GPU_PYTHON")
    if raw:
        return Path(raw)
    user = _venv_python(user_home() / "venvs" / "gpu")
    return user if user.exists() else _venv_python(REPO_ROOT / "artifacts" / "venvs" / "gpu")


def models_dir() -> Path:
    """``VIXANA_MODELS_DIR``, else the per-user models folder, else the checkout's ``artifacts/models``."""
    raw = os.environ.get("VIXANA_MODELS_DIR")
    if raw:
        return Path(raw)
    user = user_home() / "models"
    return user if (user / KUMO_DIRNAME).is_dir() else REPO_ROOT / "artifacts" / "models"


def worker_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["VIXANA_MODELS_DIR"] = str(models_dir())
    env.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    return env


_status: dict[str, Any] = {}
_status_lock = threading.Lock()


def _other_gpu_processes() -> list[str]:
    """Compute processes on the GPU other than this app (its own small CUDA context, from importing torch) and its
    predict worker (``nvidia-smi``)."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    mine = {os.getpid()} | ({_CLIENT.pid} if _CLIENT.pid else set())
    busy = []
    for line in out.strip().splitlines():
        pid, _, mem = (part.strip() for part in line.partition(","))
        if pid.isdigit() and int(pid) not in mine:
            busy.append(f"pid {pid} ({mem} MiB)")
    return busy


def gpu_status(refresh: bool = False) -> dict[str, Any]:
    """``{"available", "reason", "device", "memory_gb", "python", "models_dir"}``; the venv probe is cached."""
    with _status_lock:
        if not refresh and _status and time.monotonic() - _status["at"] < STATUS_TTL:
            return dict(_status["value"])
        python, models = gpu_python(), models_dir()
        value: dict[str, Any] = {"available": False, "reason": "", "device": None, "memory_gb": None,
                                 "python": str(python), "models_dir": str(models)}
        if not python.exists():
            value["reason"] = f"GPU environment not found ({python}); set VIXANA_GPU_PYTHON"
        elif not (models / KUMO_DIRNAME).is_dir():
            value["reason"] = f"Kumo-Tabular weights not found in {models}; set VIXANA_MODELS_DIR"
        else:
            probe = ("import json, torch, sdm\n"
                     "ok = torch.cuda.is_available()\n"
                     "p = torch.cuda.get_device_properties(0) if ok else None\n"
                     "print(json.dumps({'cuda': ok, 'device': p.name if p else None,"
                     " 'gb': p.total_memory / 2**30 if p else None}))")
            try:
                run = subprocess.run([str(python), "-c", probe], capture_output=True, text=True, timeout=120,
                                     env=worker_env(), cwd=REPO_ROOT)
                found = json.loads(run.stdout.strip().splitlines()[-1]) if run.returncode == 0 else None
            except (OSError, subprocess.SubprocessError, ValueError, IndexError):
                found = None
            if found is None:
                value["reason"] = "the GPU environment could not load torch and Kumo (sdm)"
            elif not found["cuda"]:
                value["reason"] = "no CUDA GPU is visible"
            else:
                value.update(available=True, device=found["device"], memory_gb=found["gb"])
        _status.update(at=time.monotonic(), value=value)
        return dict(value)


def gpu_available(refresh: bool = False) -> tuple[bool, str]:
    """``(True, "")`` when G-final can train now; otherwise ``(False, reason)``. A GPU already used by another
    process (for example a benchmark) counts as not available."""
    status = gpu_status(refresh)
    if not status["available"]:
        return False, status["reason"]
    busy = _other_gpu_processes()
    if busy:
        return False, "the GPU is in use by another process: " + ", ".join(busy)
    return True, ""


# ---------------------------------------------------------------------------------------------- frames
def to_plain(df: Any) -> dict[str, Any]:
    """A frame as plain Python data (column order, values, dtype names)."""
    return {"columns": [str(c) for c in df.columns], "dtypes": {str(c): str(t) for c, t in df.dtypes.items()},
            "data": {str(c): df[c].tolist() for c in df.columns}}


def from_plain(plain: dict[str, Any]) -> Any:
    import pandas as pd
    df = pd.DataFrame({c: plain["data"][c] for c in plain["columns"]}, columns=plain["columns"])
    for c, dtype in plain["dtypes"].items():
        if dtype != "object" and str(df[c].dtype) != dtype:
            try:
                df[c] = df[c].astype(dtype)
            except (TypeError, ValueError):
                pass
    return df


# ---------------------------------------------------------------------------------------------- worker I/O
def send_message(stream: Any, obj: Any) -> None:
    data = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
    stream.write(struct.pack("<Q", len(data)) + data)
    stream.flush()


def read_message(stream: Any) -> Any:
    head = stream.read(8)
    if len(head) < 8:
        raise EOFError("worker channel closed")
    (size,) = struct.unpack("<Q", head)
    data = stream.read(size)
    if len(data) < size:
        raise EOFError("worker channel closed")
    return pickle.loads(data)


class _PredictClient:
    """One ``gpu_worker serve`` process, shared by every handle in this process."""

    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.loaded: set[str] = set()
        self.last = 0.0
        self.timer: threading.Timer | None = None

    @property
    def pid(self) -> int | None:
        return self.proc.pid if self.proc and self.proc.poll() is None else None

    def _start(self) -> None:
        self.proc = subprocess.Popen([str(gpu_python()), "-m", "backend.automl.gpu_worker", "serve"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     cwd=REPO_ROOT, env=worker_env(), start_new_session=True)
        self.loaded = set()

    def request(self, key: str, model_bytes: bytes, frame: dict[str, Any]) -> np.ndarray:
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._start()
            assert self.proc is not None and self.proc.stdin and self.proc.stdout
            message = {"op": "predict", "key": key, "frame": frame}
            if key not in self.loaded:
                message["model"] = model_bytes
            try:
                send_message(self.proc.stdin, message)
                reply = read_message(self.proc.stdout)
                if reply.get("reload"):
                    send_message(self.proc.stdin, {**message, "model": model_bytes})
                    reply = read_message(self.proc.stdout)
            except (EOFError, BrokenPipeError, OSError) as exc:
                self.stop_locked()
                raise RuntimeError(f"the GPU worker stopped ({type(exc).__name__})") from exc
            self.last = time.monotonic()
            self._arm_timer()
            if not reply.get("ok"):
                raise RuntimeError(reply.get("error", "GPU prediction failed"))
            self.loaded.add(key)
            return np.asarray(reply["result"], dtype=float)

    def _arm_timer(self) -> None:
        if self.timer is not None:
            self.timer.cancel()
        self.timer = threading.Timer(IDLE_SECONDS, self._idle)
        self.timer.daemon = True
        self.timer.start()

    def _idle(self) -> None:
        with self.lock:
            if time.monotonic() - self.last >= IDLE_SECONDS - 1:
                self.stop_locked()

    def stop_locked(self) -> None:
        if self.proc is not None:
            if self.proc.poll() is None:
                try:
                    os.killpg(self.proc.pid, signal.SIGTERM)
                    self.proc.wait(timeout=10)
                except (OSError, subprocess.TimeoutExpired):
                    self.proc.kill()
            self.proc = None
        self.loaded = set()

    def stop(self) -> None:
        with self.lock:
            self.stop_locked()


_CLIENT = _PredictClient()


def stop_worker() -> None:
    """Stop the shared predict worker (frees GPU memory); it restarts on the next prediction."""
    _CLIENT.stop()


# ---------------------------------------------------------------------------------------------- the model
class GpuModelHandle:
    """A fitted G-final model as seen from the app: metadata plus the model's bytes; prediction runs in the GPU
    worker. Same attributes and methods the app uses on ``VixanaCoreV57Model``."""

    execution_class = EXECUTION_CLASS
    engine = "gpu"

    def __init__(self, meta: dict[str, Any], model_bytes: bytes) -> None:
        self.meta = dict(meta)
        self.model_bytes = model_bytes
        self.key = hashlib.sha256(model_bytes).hexdigest()

    def __getattr__(self, name: str) -> Any:
        meta = self.__dict__.get("meta", {})
        if name in meta.get("attributes", {}):
            return meta["attributes"][name]
        raise AttributeError(name)

    def __getstate__(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "_last_raw"}

    @property
    def system_name(self) -> str:
        return self.meta["summary"]["system"]

    def summary(self) -> dict[str, Any]:
        return dict(self.meta["summary"])

    def leaderboard(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.meta["leaderboard"]]

    def _raw_predictions(self, df: Any) -> np.ndarray:
        last = self.__dict__.get("_last_raw")
        if last is not None and last[0] is df:
            return last[1]
        raw = _CLIENT.request(self.key, self.model_bytes, to_plain(df.reset_index(drop=True)))
        self._last_raw = (df, raw)
        return raw

    def predict_proba(self, df: Any) -> np.ndarray:
        if self.task_type == "REGRESSION":
            raise AttributeError("regression models have no class probabilities")
        return self._raw_predictions(df)

    def predict(self, df: Any) -> np.ndarray:
        raw = self._raw_predictions(df)
        if self.task_type == "REGRESSION":
            return raw[:, 0]
        return np.asarray(self.class_order, dtype=object)[np.argmax(raw, axis=1)]

    def save(self, path: str | Path) -> Path:
        import joblib
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)
        return path


def fit_gpu(df: Any, target_col: str, *, task_hint: str | None = None, budget_seconds: float | None = None,
            seed: int = 42, threads: int = 1, n_eval_hint: int | None = None,
            progress: Callable[[str], None] | None = None,
            should_stop: Callable[[], bool] | None = None) -> GpuModelHandle:
    """Train G-final in the GPU venv. Raises ``RuntimeError`` when the GPU is not available or the run fails,
    ``InterruptedError`` when ``should_stop`` asks to stop."""
    ok, reason = gpu_available()
    if not ok:
        raise RuntimeError(f"G-final needs the GPU: {reason}")
    say = progress or (lambda _msg: None)
    work = Path(tempfile.mkdtemp(prefix="vixana_gpu_fit_"))
    try:
        job = {"frame": to_plain(df), "target": target_col, "task_hint": task_hint, "budget_seconds": budget_seconds,
               "seed": int(seed), "threads": int(threads), "n_eval_hint": n_eval_hint}
        with (work / "job.pkl").open("wb") as handle:
            pickle.dump(job, handle, protocol=pickle.HIGHEST_PROTOCOL)
        proc = subprocess.Popen([str(gpu_python()), "-m", "backend.automl.gpu_worker", "fit", str(work)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=REPO_ROOT, env=worker_env(),
                                start_new_session=True)
        error: list[str] = []
        stderr_tail: list[str] = []

        def drain() -> None:  # keep the last lines of the worker's own output for error messages
            assert proc.stderr is not None
            for line in proc.stderr:
                stderr_tail.append(line.decode(errors="replace").rstrip())
                del stderr_tail[:-20]

        threading.Thread(target=drain, daemon=True).start()

        def watch() -> None:
            assert proc.stdout is not None
            while True:
                try:
                    msg = read_message(proc.stdout)
                except EOFError:
                    return
                if "progress" in msg:
                    say(msg["progress"])
                elif "error" in msg:
                    error.append(msg["error"])

        reader = threading.Thread(target=watch, daemon=True)
        reader.start()
        while proc.poll() is None:
            if should_stop is not None and should_stop():
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=30)
                raise InterruptedError("G-final run stopped")
            time.sleep(1.0)
        reader.join(timeout=10)
        if proc.returncode != 0 or error:
            detail = error[0] if error else (stderr_tail[-1] if stderr_tail else f"exit code {proc.returncode}")
            raise RuntimeError(f"G-final failed: {detail}")
        meta = json.loads((work / "meta.json").read_text(encoding="utf-8"))
        return GpuModelHandle(meta, (work / "model.pkl").read_bytes())
    finally:
        shutil.rmtree(work, ignore_errors=True)


def model_meta(model: Any) -> dict[str, Any]:
    """Metadata the handle serves without the GPU (called in the worker on the fitted ``VixanaGFinalModel``)."""
    attributes = {name: getattr(model, name) for name in (
        "target_col", "task_type", "metric_id", "class_order", "positive_class", "feature_names", "route",
        "oof_metrics", "prep_report", "prep_seconds", "fit_seconds", "budget_seconds", "seed", "threads")}
    attributes["oof_table"] = getattr(model, "oof_table", None)  # for the experiment notebook's score check
    return json.loads(json.dumps({"attributes": attributes, "summary": model.summary(),
                                  "leaderboard": model.leaderboard(), "python": sys.version.split()[0]},
                                 default=lambda o: o.item() if hasattr(o, "item") else str(o)))
