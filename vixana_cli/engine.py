"""The one place the CLI touches the engine. Upgrading the engine behind ``vixana`` (V5.7.1 -> the next frozen
version) means changing this file, and ``model_io`` if the new engine has other local classes or lambdas. Every
import here is lazy so ``--help``, the banner, ``version`` and ``doctor`` start fast."""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType
from typing import Any

ENGINE_MODULE = "backend.automl.vixana_core_v5_7"
ENGINE_NAME = "Vixana Core V5.7.1"  # must equal the engine's SYSTEM_NAME; ``vixana doctor`` checks it
EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"


def module() -> ModuleType:
    return importlib.import_module(ENGINE_MODULE)


def new_model() -> Any:
    return module().VixanaCoreV57Model()


def load_model(path: str | Path) -> Any:
    return module().VixanaCoreV57Model.load(path)


def save_model(model: Any, path: str | Path) -> Path:
    """Save without engine code inside the file (``vixana_cli.model_io``; its list of the engine's local objects
    must follow an engine upgrade, and saving refuses anything it does not know)."""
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


def icl_checkpoint_path() -> Path:
    from backend.automl.v6 import research_core_v5_5_1 as V551
    return Path(V551._icl_model_path())
