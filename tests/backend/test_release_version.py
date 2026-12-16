"""The release version script: every place that carries the version agrees, and --set changes all of them."""

from __future__ import annotations

import importlib.util
import re
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def load(root: Path):
    import os

    os.environ["VIXANA_RELEASE_ROOT"] = str(root)
    spec = importlib.util.spec_from_file_location("release_version", REPO / "scripts" / "release_version.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_repository_carries_one_version_everywhere():
    assert load(REPO).check() == 0


def test_set_changes_every_place_and_the_cache_busting_suffixes(tmp_path, capsys):
    rv = load(REPO)
    for rel in {r for r, _ in rv.PLACES}:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / rel, tmp_path / rel)
    mod = load(tmp_path)
    assert mod.set_version("9.8.7") == 0
    assert mod.check() == 0 and {v for _, _, v in mod.scan()} == {"9.8.7"}
    index = (tmp_path / "website" / "index.html").read_text()
    assert "Vixana_9.8.7_amd64.AppImage" in index and "Current version: <strong>9.8.7</strong>" in index
    assert "?v=9.8.7" in index and not re.search(r"\?v=(?!9\.8\.7)\d+\.\d+\.\d+", index)
    assert mod.set_version("not-a-version") == 2


def test_a_file_with_a_different_version_is_reported(tmp_path):
    rv = load(REPO)
    for rel in {r for r, _ in rv.PLACES}:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / rel, tmp_path / rel)
    cli = tmp_path / "vixana_cli" / "__init__.py"
    current = next(v for f, _, v in rv.scan() if f == "vixana_cli/__init__.py")
    cli.write_text(cli.read_text().replace(f'__version__ = "{current}"', '__version__ = "0.0.1"'))
    assert load(tmp_path).check() == 1
