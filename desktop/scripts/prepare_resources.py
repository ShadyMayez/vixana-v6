"""Fill desktop/src-tauri/resources/ for a release build (CI runs this before `tauri build --config
src-tauri/tauri.release.json`):

- app/        backend, vixana_cli, bin, freeze records, requirements (the Python sources the app runs)
- studio/     the Studio build (vixana/dist; run `npm run build` in vixana/ first)
- python/     a relocatable CPython (python-build-standalone, astral-sh; PSF/MPL licences) for this platform;
              on first start the app makes a per-user venv from it and installs the engine's packages
- google_client.json   the "Desktop app" OAuth client, when GOOGLE_DESKTOP_CLIENT_ID is set (CI secret)

    python3 desktop/scripts/prepare_resources.py [--platform linux|windows]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "desktop" / "src-tauri" / "resources"
PBS_TAG = "20260929"
PBS_PYTHON = "3.12.14"
PBS_TRIPLE = {"linux": "x86_64-unknown-linux-gnu", "windows": "x86_64-pc-windows-msvc"}
RUNTIME_RECORDS = ("docs/release/v6.0.0_freeze.json", *(f"docs/research/{n}.json" for n in (
    "amlb_unseen_options", "core_v5_7_freeze", "core_v5_7_1_freeze", "core_v5_7_1_final_freeze", "v5_2_portfolio",
    "vs_autogluon_v2_options", "core_g1_final_freeze")))  # the engines' frozen configuration, read at run time
# Modules outside backend/ that the engines import at run time (G-final: the GPU lane's wide-table guard).
RUNTIME_MODULES = ("tools/research/__init__.py", "tools/research/systems.py")
_SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "*.sqlite3", "*.db", ".pytest_cache")


def IGNORE(folder: str, names: list[str]) -> set[str]:
    """Skip caches and databases everywhere, and the user's run folders (backend/outputs, backend/data) only at the
    backend's top level: backend/vixana_engine/data/ holds the engine's packaged portfolio, which is source."""
    skip = set(_SKIP(folder, names))
    if Path(folder).resolve() == (REPO / "backend").resolve():
        skip |= {"outputs", "data"} & set(names)
    return skip


def copy_app() -> None:
    app = OUT / "app"
    shutil.rmtree(app, ignore_errors=True)
    # n8n-nodes-vixana: Vixana's nodes for the n8n the user installs (N8N_CUSTOM_EXTENSIONS)
    for name in ("backend", "vixana_cli", "bin", "n8n-nodes-vixana"):
        shutil.copytree(REPO / name, app / name, ignore=IGNORE)
    shutil.copy2(REPO / "vixana_data.py", app / "vixana_data.py")  # `vixana` in notebooks: the Data section
    for module in RUNTIME_MODULES:
        (app / module).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / module, app / module)
    (app / "backend" / "outputs").mkdir(exist_ok=True)
    (app / "backend" / "data").mkdir(exist_ok=True)
    research = app / "docs" / "research"
    research.mkdir(parents=True)
    for rec in RUNTIME_RECORDS:
        shutil.copy2(REPO / rec, research / Path(rec).name)
    req = app / "requirements"
    req.mkdir()
    shutil.copy2(REPO / "backend" / "requirements.txt", req / "requirements.txt")
    shutil.copy2(REPO / "deploy" / "server" / "requirements-server.txt", req / "requirements-server.txt")


def copy_studio() -> None:
    dist = REPO / "vixana" / "dist"
    if not (dist / "index.html").exists():
        sys.exit("vixana/dist is missing: run `npm ci && npm run build` in vixana/ first")
    shutil.rmtree(OUT / "studio", ignore_errors=True)
    shutil.copytree(dist, OUT / "studio")


def fetch_python(platform: str) -> None:
    name = f"cpython-{PBS_PYTHON}+{PBS_TAG}-{PBS_TRIPLE[platform]}-install_only.tar.gz"
    url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{PBS_TAG}/{name}"
    target = OUT / "python"
    shutil.rmtree(target, ignore_errors=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / name
        print("downloading", url)
        urllib.request.urlretrieve(url, archive)
        with tarfile.open(archive) as tar:
            tar.extractall(tmp, filter="data")
        shutil.move(str(Path(tmp) / "python"), target)


def write_client() -> None:
    cid = os.environ.get("GOOGLE_DESKTOP_CLIENT_ID", "").strip()
    path = OUT / "google_client.json"
    if cid:
        path.write_text(json.dumps({"desktop": {"client_id": cid,
                                                "client_secret": os.environ.get("GOOGLE_DESKTOP_CLIENT_SECRET", "")}}))
    else:
        path.write_text("{}")  # the app then uses the user's config folder, or the local test sign-in


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--platform", choices=sorted(PBS_TRIPLE), default="windows" if os.name == "nt" else "linux")
    ap.add_argument("--no-python", action="store_true", help="skip the Python download (local test builds)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    copy_app()
    copy_studio()
    if not a.no_python:
        fetch_python(a.platform)
    write_client()
    print("resources ready in", OUT)


if __name__ == "__main__":
    main()
