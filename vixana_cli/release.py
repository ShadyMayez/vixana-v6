"""Release mode: no tracebacks, no internal file paths, ``doctor`` shows versions and checks only.

On when ``VIXANA_RELEASE=1`` (the release entry point sets it) or when this module is Nuitka-compiled."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any

_PACKAGE_ROOT = Path(__file__).resolve().parents[1]  # the checkout, or the folder the compiled build runs from
_TOKEN = r"""[^\s'"`]*"""
_INTERNAL = re.compile(_TOKEN + r"(?:site-packages|dist-packages|backend[\\/]automl|vixana_cli[\\/]|docs[\\/]research)"
                       + _TOKEN)


def release_mode() -> bool:
    return os.environ.get("VIXANA_RELEASE") == "1" or "__compiled__" in globals()


def _roots() -> list[str]:
    roots = {str(_PACKAGE_ROOT), sys.prefix, sys.base_prefix, sys.exec_prefix, str(Path(sys.executable).parent)}
    return sorted((r for r in roots if r and len(r) > 1), key=len, reverse=True)


def scrub(text: str) -> str:
    """Replace install, interpreter and engine source paths with ``<internal>``; user paths elsewhere stay."""
    for root in _roots():
        text = re.sub(re.escape(root) + _TOKEN, "<internal>", text)
    return _INTERNAL.sub("<internal>", text)


def scrub_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return scrub(obj)
    if isinstance(obj, dict):
        return {k: scrub_obj(v) for k, v in obj.items() if k != "freeze_record"}
    if isinstance(obj, (list, tuple)):
        return [scrub_obj(v) for v in obj]
    return obj
