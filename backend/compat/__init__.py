"""Platform stand-ins, so the frozen engines run unchanged on Windows.

The engines import Python's ``resource`` module, which exists only on Linux and macOS. On Windows,
``use_windows_stand_ins()`` puts ``backend/compat/windows`` first on the import path (and on ``PYTHONPATH``, so
worker processes get it too); its ``resource.py`` answers the same calls through psutil. Nothing changes on other
systems. Entry points call this before anything imports the engines: ``python -m vixana_cli`` and
``python -m backend.serve``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

WINDOWS_DIR = Path(__file__).resolve().parent / "windows"


def use_windows_stand_ins() -> bool:
    """Make ``import resource`` work on Windows. Returns True when the stand-ins were installed."""
    if os.name != "nt":
        return False
    path = str(WINDOWS_DIR)
    if path not in sys.path:
        sys.path.insert(0, path)
    parts = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    if path not in parts:
        os.environ["PYTHONPATH"] = os.pathsep.join([path, *parts])
    return True
