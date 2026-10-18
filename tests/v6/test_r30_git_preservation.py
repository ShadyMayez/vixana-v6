"""Synthetic Git-only behavior for the REC-1616 partial adaptation."""

from __future__ import annotations

from pathlib import Path
import subprocess

import pytest

from tools.recovery.r30_git_preservation import (
    PreservationObservationError,
    snapshot,
)


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_git_snapshot_tracks_git_changes_but_ignores_untracked_private_paths(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "Synthetic")
    git(tmp_path, "config", "user.email", "synthetic@example.invalid")
    tracked = tmp_path / "tracked.txt"
    tracked.write_text("first\n")
    git(tmp_path, "add", "tracked.txt")
    git(tmp_path, "commit", "-qm", "synthetic")
    first = snapshot(tmp_path)
    assert first["tracked_status_clean"] is True
    assert first["branch"] == "main"
    assert first["git_common_dir"] == str(tmp_path / ".git")
    assert len(first["head"]) == len(first["tree"]) == 40
    private = tmp_path / "artifacts" / ".trial_authority.key"
    private.parent.mkdir()
    private.write_text("private synthetic marker")
    assert snapshot(tmp_path) == first
    tracked.write_text("changed\n")
    changed = snapshot(tmp_path)
    assert changed["tracked_status_clean"] is False
    assert changed["tracked_status_sha256"] != first["tracked_status_sha256"]
    assert changed["head"] == first["head"]
    assert private.read_text() == "private synthetic marker"


def test_git_snapshot_refuses_nonstandalone_repository(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Synthetic")
    git(repo, "config", "user.email", "synthetic@example.invalid")
    (repo / "file").write_text("x")
    git(repo, "add", "file")
    git(repo, "commit", "-qm", "synthetic")
    linked = tmp_path / "linked"
    git(repo, "worktree", "add", "-q", str(linked))
    with pytest.raises(PreservationObservationError, match="standalone"):
        snapshot(linked)
