"""RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED: the two Vixana engines behind one interface (Studio app and CLI).

    from backend.automl.vixana_engines import get_engine, gpu_available, load_model

    engine = get_engine("cpu")            # Vixana Core V5.7.1 (this Python)
    engine = get_engine("gpu")            # Vixana G-final (GPU venv worker)
    ok, reason = engine.available()       # gpu_available() for the GPU engine
    model = engine.fit(df, "target", task=None, budget_s=300, seed=42, threads=None, progress=print)
    model.predict(X); model.predict_proba(X); model.save("m.pkl")
    model = load_model("m.pkl")           # either engine

``task``: ``None`` / ``"auto"``, ``"classification"`` or ``"regression"``. ``budget_s`` is the training budget in
seconds (the frozen soft limit 1.2x applies). Both engines are the frozen research arms (``vixana_core_v5_7_1``,
``vixana_g1_2@final``; ``docs/research/vs_autogluon_v2_options.json``); see ``vixana_core_v5_7`` and
``vixana_core_g_final``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import gpu_engine
from .vixana_core_g_final import SYSTEM_NAME as GPU_SYSTEM_NAME
from .vixana_core_v5_7 import DEFAULT_SEED, SYSTEM_NAME as CPU_SYSTEM_NAME, VixanaCoreV57Model, default_threads

ENGINES = ("cpu", "gpu")
ARCHITECTURES = {"cpu": "core_v5_7", "gpu": "g_final"}


def gpu_available(refresh: bool = False) -> tuple[bool, str]:
    """``(True, "")`` when the GPU engine can train now, else ``(False, reason)``."""
    return gpu_engine.gpu_available(refresh)


@dataclass(frozen=True)
class Engine:
    name: str
    SYSTEM_NAME: str
    architecture: str

    def available(self, refresh: bool = False) -> tuple[bool, str]:
        return (True, "") if self.name == "cpu" else gpu_available(refresh)

    def fit(self, df: Any, target: str, task: str | None = None, budget_s: float | None = None, *,
            seed: int = DEFAULT_SEED, threads: int | None = None, n_eval_hint: int | None = None,
            progress: Callable[[str], None] | None = None, should_stop: Callable[[], bool] | None = None) -> Any:
        threads = threads or default_threads()
        if self.name == "cpu":
            return VixanaCoreV57Model().fit(df, target, task_hint=task, budget_seconds=budget_s, seed=seed,
                                            threads=threads, n_eval_hint=n_eval_hint, progress=progress)
        return gpu_engine.fit_gpu(df, target, task_hint=task, budget_seconds=budget_s, seed=seed, threads=threads,
                                  n_eval_hint=n_eval_hint, progress=progress, should_stop=should_stop)

    def load(self, path: str | Path) -> Any:
        return load_model(path)


_ENGINES = {"cpu": Engine("cpu", CPU_SYSTEM_NAME, ARCHITECTURES["cpu"]),
            "gpu": Engine("gpu", GPU_SYSTEM_NAME, ARCHITECTURES["gpu"])}


def get_engine(name: str) -> Engine:
    key = (name or "cpu").strip().lower()
    if key not in _ENGINES:
        raise ValueError(f"unknown engine {name!r}; use 'cpu' or 'gpu'")
    return _ENGINES[key]


def load_model(path: str | Path) -> Any:
    """A saved model of either engine (``VixanaCoreV57Model`` or ``gpu_engine.GpuModelHandle``)."""
    import joblib
    model = joblib.load(path)
    if not isinstance(model, (VixanaCoreV57Model, gpu_engine.GpuModelHandle)):
        raise TypeError("not a Vixana model file")
    return model


def engine_of(model: Any) -> str:
    return "gpu" if isinstance(model, gpu_engine.GpuModelHandle) else "cpu"
