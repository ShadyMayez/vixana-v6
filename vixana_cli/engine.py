"""The one place the CLI touches the engines. Every import here is lazy so ``--help``, the banner, ``version`` and
``doctor`` start fast.

Engines: ``cpu`` (Core V5.7.1, wired) and ``gpu`` (G-final). The GPU engine arrives with the app's shared
``backend/automl/vixana_engines.py`` (``get_engine("cpu"|"gpu")``); until then ``gpu`` reports itself unavailable
and the CPU binding below stays the only one. Changing an engine means changing this file, and ``model_io`` if the
new engine has other local classes or lambdas.

TabICL checkpoint: the frozen core looks for it next to the source (``artifacts/models/tabicl/`` under the
checkout). ``tabicl_checkpoint()`` also looks at ``VIXANA_TABICL_CHECKPOINT`` and the per-user data folder, checks
the file against the freeze record's sha256, and points the frozen core at it at run time (no source changes)."""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import os
from pathlib import Path
from types import ModuleType
from typing import Any

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
DEFAULT_ENGINE = "cpu"
ENGINES: dict[str, dict[str, str]] = {
    "cpu": {"name": "Vixana Core V5.7.1", "module": "backend.automl.vixana_core_v5_7", "line": "CPU line"},
    "gpu": {"name": "Vixana G-final", "module": "", "line": "GPU line"},
}
SHARED_ENGINES_MODULE = "backend.automl.vixana_engines"
ENGINE_MODULE = ENGINES["cpu"]["module"]
ENGINE_NAME = ENGINES["cpu"]["name"]  # must equal the CPU engine's SYSTEM_NAME; ``vixana doctor`` checks it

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


def require(engine: str) -> dict[str, str]:
    """The engine's description; raises ``EngineUnavailable`` when it cannot run here."""
    if engine not in ENGINES:
        raise EngineUnavailable(f"unknown engine {engine!r}; choose {' or '.join(ENGINES)}")
    if not ENGINES[engine]["module"]:
        raise EngineUnavailable(
            f"the {engine} engine ({ENGINES[engine]['name']}) is not wired into this CLI build yet; "
            f"use --engine {DEFAULT_ENGINE}")
    return ENGINES[engine]


def gpu_status() -> str:
    """Why the GPU engine can or cannot run (for ``doctor``)."""
    try:
        if importlib.util.find_spec(SHARED_ENGINES_MODULE) is not None:
            return "engine module present; CLI binding pending"
    except ModuleNotFoundError:
        pass
    return "not wired into this CLI build yet (waits for the shared engine module)"


def module(engine: str = DEFAULT_ENGINE) -> ModuleType:
    eng = importlib.import_module(require(engine)["module"])
    bind_tabicl()
    return eng


def new_model(engine: str = DEFAULT_ENGINE) -> Any:
    return module(engine).VixanaCoreV57Model()


def model_engine(model: Any) -> str:
    """The engine a fitted model came from (models saved before engines were named are CPU models)."""
    return str((model.__dict__.get("vixana_cli") or {}).get("engine", DEFAULT_ENGINE))


def load_model(path: str | Path) -> Any:
    return module().VixanaCoreV57Model.load(path)


def save_model(model: Any, path: str | Path) -> Path:
    """Save without engine code inside the file (``vixana_cli.model_io``; its list of the engine's local objects
    must follow an engine change, and saving refuses anything it does not know)."""
    from .model_io import save_model as save
    return save(model, path)


def default_threads() -> int:
    return module().default_threads()


def compute_task_metrics(model: Any, y_true: Any, pred: Any) -> dict[str, float]:
    return module().compute_task_metrics(model.task_type, model.class_order, model.positive_class, y_true, pred)


def class_labels(target: Any) -> Any:
    """Class labels as the engine stores them at fit time (integral floats print as integers)."""
    return module()._class_labels(target)


def freeze_check() -> dict[str, Any]:
    """Load the frozen routes and the small-data guard; raises when the freeze records disagree."""
    eng = module()
    routes = eng.frozen_routes()
    small_rows, small_prior = eng.small_data_guard()
    return {"system": eng.SYSTEM_NAME, "routes": sorted(routes), "small_rows": small_rows, "small_prior": small_prior}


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
