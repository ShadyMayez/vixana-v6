"""The one place the CLI touches the engines. Every import here is lazy so ``--help``, the banner, ``version`` and
``doctor`` start fast.

Engines come from the shared ``backend/automl/vixana_engines.py`` (``get_engine("cpu"|"gpu")``), the same module the
Studio app uses: ``cpu`` = Core V5.7.1 in this Python, ``gpu`` = G-final in the GPU environment (a worker process).
The GPU environment is ``VIXANA_GPU_PYTHON`` and ``VIXANA_MODELS_DIR``; when they are not set and the per-user
folder has them (``~/.local/share/vixana/venvs/gpu``, ``…/models``), the CLI sets them.

TabICL checkpoint: the frozen CPU core looks for it next to the source (``artifacts/models/tabicl/`` under the
checkout). ``tabicl_checkpoint()`` also looks at ``VIXANA_TABICL_CHECKPOINT``, ``VIXANA_MODELS_DIR/tabicl`` and the
per-user folder, checks the file against the freeze record's sha256, and points the frozen core at it at run time
(no source changes)."""

from __future__ import annotations

import hashlib
import importlib
import os
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

EXECUTION_CLASS = "PRODUCTION"
DEFAULT_ENGINE = "cpu"
ENGINES: dict[str, dict[str, str]] = {  # names must equal the shared module's SYSTEM_NAMEs; ``doctor`` checks them
    "cpu": {"name": "Vixana Core V5.7.1", "line": "CPU line"},
    "gpu": {"name": "Vixana G-final", "line": "GPU line"},
}
SHARED_ENGINES_MODULE = "backend.automl.vixana_engines"
CPU_MODULE = "backend.automl.vixana_core_v5_7"
ENGINE_MODULE = SHARED_ENGINES_MODULE
ENGINE_NAME = ENGINES["cpu"]["name"]

ICL_MODULE = "backend.automl.v6.research_core_v5_5_1"
TABICL_FILE = "tabicl-classifier-v2-20260212.ckpt"  # core_v5_7_freeze.json pretrained_model.file
TABICL_SHA256 = "bdc7dbd5e4ff21f8f0456fcf90c6b7cdf72dbea960f2d05b19bec19f9b3d4ed0"  # ... .sha256
_TABICL: dict[str, Any] = {}


class EngineUnavailable(Exception):
    """The requested engine is not available in this CLI build or on this machine."""


def engine_names() -> tuple[str, ...]:
    return tuple(ENGINES)


def engine_default() -> str:
    return os.environ.get("VIXANA_ENGINE", DEFAULT_ENGINE).strip().lower() or DEFAULT_ENGINE


def shared() -> ModuleType:
    use_user_gpu_environment()
    eng = importlib.import_module(SHARED_ENGINES_MODULE)
    bind_tabicl()
    return eng


def cpu_module() -> ModuleType:
    return importlib.import_module(CPU_MODULE)


def require(engine: str) -> dict[str, str]:
    """The engine's description; raises ``EngineUnavailable`` when it cannot train here now."""
    if engine not in ENGINES:
        raise EngineUnavailable(f"unknown engine {engine!r}; choose {' or '.join(ENGINES)}")
    if engine == "gpu":
        ok, reason = gpu_available(refresh=True)
        if not ok:
            raise EngineUnavailable(f"the gpu engine ({ENGINES['gpu']['name']}) cannot run: {reason}")
    return ENGINES[engine]


def gpu_available(refresh: bool = False) -> tuple[bool, str]:
    return shared().gpu_available(refresh)


def gpu_environment() -> dict[str, str]:
    """Where the GPU engine runs from (for ``doctor``)."""
    gpu_engine = importlib.import_module("backend.automl.gpu_engine")
    shared()
    return {"python": str(gpu_engine.gpu_python()), "models": str(gpu_engine.models_dir())}


def use_user_gpu_environment() -> None:
    """Default ``VIXANA_GPU_PYTHON`` / ``VIXANA_MODELS_DIR`` to the per-user folder when it has them."""
    home = user_data_dir()
    if not os.environ.get("VIXANA_GPU_PYTHON") and (home / "venvs" / "gpu" / "bin" / "python").exists():
        os.environ["VIXANA_GPU_PYTHON"] = str(home / "venvs" / "gpu" / "bin" / "python")
    if not os.environ.get("VIXANA_MODELS_DIR") and (home / "models").is_dir():
        os.environ["VIXANA_MODELS_DIR"] = str(home / "models")


def fit(engine: str, df: Any, target: str, *, task: str | None, budget_s: float | None, seed: int,
        threads: int | None, progress: Callable[[str], None], should_stop: Callable[[], bool] | None = None) -> Any:
    return shared().get_engine(engine).fit(df, target, task=task, budget_s=budget_s, seed=seed, threads=threads,
                                           progress=progress, should_stop=should_stop)


def model_engine(model: Any) -> str:
    """``cpu`` or ``gpu``: the engine a fitted model came from."""
    return shared().engine_of(model)


def load_model(path: str | Path) -> Any:
    # a model file can come from anyone, and loading a pickle runs what it names: refuse files that name anything
    # but model parts (backend/automl/safe_pickle.py) before the engine loads them
    from backend.automl.safe_pickle import check_model_file

    check_model_file(path)
    return shared().load_model(path)


def require_predict(model: Any) -> None:
    """A GPU model predicts in the GPU environment: fail early and clearly when it is missing."""
    if model_engine(model) != "gpu":
        return
    gpu_engine = importlib.import_module("backend.automl.gpu_engine")
    if not gpu_engine.gpu_python().exists():
        raise EngineUnavailable(f"this model was trained with the gpu engine ({ENGINES['gpu']['name']}); predicting "
                                f"needs the GPU environment, not found at {gpu_engine.gpu_python()} "
                                "(set VIXANA_GPU_PYTHON)")


def finish(model: Any) -> None:
    """Stop the GPU prediction worker now (the CLI exits; the worker would otherwise idle for 10 minutes)."""
    if model is not None and model_engine(model) == "gpu":
        importlib.import_module("backend.automl.gpu_engine").stop_worker()


def save_model(model: Any, path: str | Path) -> Path:
    """Save without engine code inside the file (``vixana_cli.model_io``; its list of the engine's local objects
    must follow an engine change, and saving refuses anything it does not know)."""
    from .model_io import save_model as save
    return save(model, path)


def default_threads() -> int:
    return cpu_module().default_threads()


def compute_task_metrics(model: Any, y_true: Any, pred: Any) -> dict[str, float]:
    return cpu_module().compute_task_metrics(model.task_type, model.class_order, model.positive_class, y_true, pred)


def class_labels(target: Any) -> Any:
    """Class labels as the engines store them at fit time (integral floats print as integers)."""
    return cpu_module()._class_labels(target)


def freeze_check() -> dict[str, Any]:
    """Load the frozen routes and the small-data guard; raises when the freeze records disagree."""
    eng = cpu_module()
    routes = eng.frozen_routes()
    small_rows, small_prior = eng.small_data_guard()
    names = {k: shared().get_engine(k).SYSTEM_NAME for k in ENGINES}
    return {"system": eng.SYSTEM_NAME, "routes": sorted(routes), "small_rows": small_rows, "small_prior": small_prior,
            "engines": names}


# ---------------------------------------------------------------- TabICL checkpoint
def user_data_dir() -> Path:
    if os.environ.get("VIXANA_HOME"):
        return Path(os.environ["VIXANA_HOME"]).expanduser()
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share").expanduser() / "vixana"


def _default_icl_path() -> Path:
    """Where the frozen core looks: ``artifacts/models/tabicl/`` next to the checkout (or the release folder)."""
    return Path(importlib.import_module(ICL_MODULE).__file__).resolve().parents[3] / "artifacts" / "models" / \
        "tabicl" / TABICL_FILE


def tabicl_candidates() -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    env = os.environ.get("VIXANA_TABICL_CHECKPOINT")
    if env:
        p = Path(env).expanduser()
        found.append(("VIXANA_TABICL_CHECKPOINT", p / TABICL_FILE if p.is_dir() else p))
    found.append(("engine default", _default_icl_path()))
    if os.environ.get("VIXANA_MODELS_DIR"):
        found.append(("VIXANA_MODELS_DIR", Path(os.environ["VIXANA_MODELS_DIR"]).expanduser() / "tabicl" / TABICL_FILE))
    found.append(("user data", user_data_dir() / "models" / "tabicl" / TABICL_FILE))
    return found


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(4 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def tabicl_checkpoint(verify: bool = False) -> dict[str, Any]:
    """The first checkpoint found: ``{"path", "source", "verified", "tried"}``; ``path`` is None when none exists
    (or, with ``verify``, none matches the frozen sha256)."""
    key = "verified" if verify else "plain"
    if key in _TABICL:
        return _TABICL[key]
    tried = tabicl_candidates()
    result: dict[str, Any] = {"path": None, "source": None, "verified": False, "tried": [str(p) for _, p in tried],
                              "rejected": []}
    for source, path in tried:
        if not path.is_file():
            continue
        if verify and sha256_file(path) != TABICL_SHA256:
            result["rejected"].append(str(path))
            continue
        result.update(path=path, source=source, verified=verify)
        break
    _TABICL[key] = result
    return result


def reset_tabicl() -> None:
    """Forget the resolved checkpoint and restore the frozen core's own lookup (tests, changed environment)."""
    original = _TABICL.get("original")
    if original is not None:
        importlib.import_module(ICL_MODULE)._icl_model_path = original
    _TABICL.clear()


def bind_tabicl(verify: bool = False) -> Path | None:
    """Point the frozen core at the first checkpoint found (``VIXANA_TABICL_CHECKPOINT``, the engine default, the
    per-user data folder); with ``verify`` only a file matching the frozen sha256 counts. Without a checkpoint
    the core's own lookup stays, and classification runs without TabICL as before."""
    if "bound" in _TABICL and (_TABICL["bound_verified"] or not verify):
        return _TABICL["bound"]
    core = importlib.import_module(ICL_MODULE)
    original = _TABICL.setdefault("original", core._icl_model_path)
    found = tabicl_checkpoint(verify)["path"]
    if found is not None and Path(original()) != found:
        path = str(found)
        core._icl_model_path = lambda: path
    else:
        core._icl_model_path = original
    _TABICL["bound"], _TABICL["bound_verified"] = found, verify
    return found
