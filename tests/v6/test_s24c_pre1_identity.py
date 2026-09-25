from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from backend.automl.v6.gate6_orchestration import (
    RuntimeSourceIdentityError,
    get_current_source_identity,
)
from backend.automl.v6.runtime_source_identity import (
    SourceIdentityFailure,
    build_runtime_source_manifest,
)


def test_legacy_identity_fails_closed_if_git_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(*args: object, **kwargs: object) -> str:
        raise subprocess.CalledProcessError(1, ["git"])

    monkeypatch.setattr(subprocess, "check_output", unavailable)
    with pytest.raises(RuntimeSourceIdentityError):
        get_current_source_identity()


def test_successor_identity_ignores_ui_but_detects_relevant_source(tmp_path: Path) -> None:
    relevant = tmp_path / "backend" / "automl" / "v6"
    relevant.mkdir(parents=True)
    (relevant / "a.py").write_text("A = 1\n")
    (relevant / "b.py").write_text("B = 1\n")
    files = ("backend/automl/v6/b.py", "backend/automl/v6/a.py")
    first = build_runtime_source_manifest(tmp_path, files)
    assert tuple(item["path"] for item in first["files"]) == tuple(sorted(files))
    (tmp_path / "ui.tsx").write_text("changed")
    assert build_runtime_source_manifest(tmp_path, files)["canonical_digest"] == first["canonical_digest"]
    (relevant / "a.py").write_text("A = 2\n")
    assert build_runtime_source_manifest(tmp_path, files)["canonical_digest"] != first["canonical_digest"]


def test_successor_identity_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(SourceIdentityFailure, match="missing"):
        build_runtime_source_manifest(tmp_path, ("backend/automl/v6/missing.py",))
