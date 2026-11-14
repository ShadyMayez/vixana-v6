"""Vixana engine: one package for the code the two frozen final-evaluation arms run (engine consolidation P1,
``docs/research/engine_P1_contract.md``) and its AutoGluon-style API with a fit/predict split (P2,
``docs/research/engine_P2_contract.md``). RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED; written, not verified.

Public names, resolved on first access (so that the GPU lane's spawned worker, which imports
``backend.vixana_engine.lanes.gpu``, does not load the CPU core): ``VixanaPredictor`` (``api``), ``run_bundle``
(``compat``), ``PRESETS`` (``presets``), ``TaskType``, ``ClassificationConfig``, ``RegressionConfig``
(``config``), ``PrepV56`` (``prep``).
"""

from __future__ import annotations

from typing import Any

__version__ = "0.2.0"
__all__ = ["PRESETS", "ClassificationConfig", "PrepV56", "RegressionConfig", "TaskType", "VixanaPredictor",
           "__version__", "run_bundle"]


def __getattr__(name: str) -> Any:
    if name == "VixanaPredictor":
        from .api import VixanaPredictor
        return VixanaPredictor
    if name == "run_bundle":
        from .compat import run_bundle
        return run_bundle
    if name == "PRESETS":
        from .presets import PRESETS
        return PRESETS
    if name in ("ClassificationConfig", "RegressionConfig", "TaskType"):
        from . import config
        return getattr(config, name)
    if name == "PrepV56":
        from .prep import PrepV56
        return PrepV56
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
