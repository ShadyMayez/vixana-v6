"""The desktop bundle must carry every module the app imports from outside the copied folders (G-final once failed
in the installed app with "No module named 'tools'")."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prepare_resources", REPO / "desktop" / "scripts" / "prepare_resources.py")
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


def test_every_tools_import_in_the_app_is_bundled():
    needed = set()
    for top in ("backend", "vixana_cli"):
        for path in (REPO / top).rglob("*.py"):
            for module in re.findall(r"^\s*(?:from|import) (tools\.[\w.]+)", path.read_text(encoding="utf-8"), re.M):
                needed.add(module.replace(".", "/") + ".py")
    assert needed, "expected at least G-final's import of tools.research.systems"
    assert needed <= set(prepare.RUNTIME_MODULES), f"not bundled: {needed - set(prepare.RUNTIME_MODULES)}"


def test_bundled_modules_exist():
    assert all((REPO / m).is_file() for m in prepare.RUNTIME_MODULES)
