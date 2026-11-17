"""Install the comparison systems on demand, each in its own Python environment.

AutoGluon, H2O, FLAML, LightAutoML and MLJAR are large (0.7 to 2.6 GB each) and their dependencies clash with each
other and with Vixana's, so each gets its own environment under ``<VIXANA_HOME>/venvs/compare/<venv>``, made from the
Python running Vixana, with the versions the benchmark used (pinned below). ``run.interpreter`` finds them there.

    install("flaml270", say=print)   # creates the environment and installs FLAML; a marker file says it is ready
    remove("flaml270")

The Studio (``/studio/systems/{name}/install``) and the command line (``vixana compare install NAME``) call these.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

TORCH_CPU = "https://download.pytorch.org/whl/cpu"
READY = ".vixana-ready"

# what to install per system: the benchmark's versions (artifacts/venvs/*, vs_autogluon_v2), CPU builds of torch
SPECS: dict[str, dict] = {
    "autogluon163": {"packages": ["autogluon.tabular[all]==1.6.3"], "index": TORCH_CPU, "size_gb": 2.3},
    "h2o": {"packages": ["h2o==3.46.0.12", "pandas", "scikit-learn"], "size_gb": 0.7, "needs": "java"},
    "flaml270": {"packages": ["flaml[automl]==2.7.0", "pandas", "scikit-learn"], "size_gb": 1.3},
    "lightautoml": {"packages": ["lightautoml==0.4.2"], "index": TORCH_CPU, "size_gb": 2.6},
    "mljar": {"packages": ["mljar-supervised==1.3.2"], "size_gb": 1.4},
}


def vixana_home() -> Path:
    if os.environ.get("VIXANA_HOME"):
        return Path(os.environ["VIXANA_HOME"])
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Vixana"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "vixana"


def compare_root() -> Path:
    return vixana_home() / "venvs" / "compare"


def python_in(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def missing_requirement(system: str) -> str:
    """What the machine lacks for ``system`` beyond its Python packages ("" when nothing)."""
    if SPECS.get(system, {}).get("needs") == "java" and not shutil.which("java"):
        return "H2O needs Java 11 or newer (install a JDK, for example Temurin, then try again)"
    return ""


def _base_python() -> str:
    """A Python that can make environments: the desktop app runs Vixana from a venv, whose base interpreter is fine."""
    return getattr(sys, "_base_executable", None) or sys.executable


def install(system: str, say: Callable[[str], None] = print) -> Path:
    if system not in SPECS:
        raise ValueError(f"unknown comparison system {system!r}; choose from {', '.join(SPECS)}")
    from .run import COMPARATORS

    venv = compare_root() / COMPARATORS[system]["venv"]
    if (venv / READY).exists():
        say(f"{system} is already installed")
        return venv
    spec = SPECS[system]
    say(f"Creating the environment for {COMPARATORS[system]['label']} (about {spec['size_gb']} GB)")
    if venv.exists():
        shutil.rmtree(venv)  # a half-finished earlier attempt
    venv.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([_base_python(), "-m", "venv", str(venv)], check=True)
    py = str(python_in(venv))
    subprocess.run([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--upgrade", "pip"], check=True)
    cmd = [py, "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off", *spec["packages"]]
    if spec.get("index"):
        cmd[4:4] = ["--extra-index-url", spec["index"]]
    say(f"Installing {', '.join(spec['packages'])}")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        if line.startswith(("Collecting", "Successfully installed")):
            say(line[:160])
    if proc.wait() != 0:
        raise RuntimeError(f"installing {system} failed (pip exit {proc.returncode})")
    (venv / READY).write_text("ok")
    say(f"{COMPARATORS[system]['label']} is ready")
    return venv


def remove(system: str) -> bool:
    from .run import COMPARATORS

    venv = compare_root() / COMPARATORS[system]["venv"]
    if venv.is_symlink():
        venv.unlink()
        return True
    if venv.exists():
        shutil.rmtree(venv)
        return True
    return False
