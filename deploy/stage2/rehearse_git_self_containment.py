#!/usr/bin/env python3
"""Exercise a fresh, independent Git repository without touching live worktrees.

This is a synthetic rehearsal only.  A live transition needs a separate change
order and a review of every private worktree path before any copying occurs.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def git(where: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(where), *args], check=True, capture_output=True
    ).stdout


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition: bool, label: str) -> None:
    if not condition:
        raise ValueError("Git rehearsal failed: " + label)


def rehearse() -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="vixana-r21-git-") as tmp:
        root = Path(tmp)
        source = root / "source"
        target = root / "target"
        source.mkdir()
        target.mkdir()
        git(source, "init", "-q", "-b", "main")
        git(source, "config", "user.name", "Synthetic Rehearsal")
        git(source, "config", "user.email", "rehearsal@example.invalid")
        (source / "app.py").write_text("accepted\n")
        git(source, "add", "app.py")
        git(source, "commit", "-qm", "fixture")
        git(source, "branch", "science")
        git(source, "tag", "fixture-tag")
        git(source, "remote", "add", "origin", "https://example.invalid/fixture.git")
        # Index and worktree intentionally differ.  These snapshots are fixture data.
        (source / "app.py").write_text("staged\n")
        git(source, "add", "app.py")
        (source / "app.py").write_text("unstaged\n")
        (source / "private-untracked.txt").write_text("opaque fixture bytes\n")
        source_before = {
            "head": git(source, "rev-parse", "HEAD").decode().strip(),
            "refs": git(source, "show-ref"),
            "index": (source / ".git" / "index").read_bytes(),
            "tracked": digest(source / "app.py"),
            "untracked": digest(source / "private-untracked.txt"),
            "status": git(source, "status", "--porcelain=v1", "-z"),
        }
        git(target, "init", "-q", "-b", "unborn-rehearsal")
        # Fetch into an independent object store; never use hardlinks or alternates.
        git(target, "fetch", "-q", "--no-tags", str(source),
            "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*")
        git(target, "remote", "add", "origin", "https://example.invalid/fixture.git")
        git(target, "checkout", "-q", "main")
        # The following is a fixture-only representation of a preservation plan.
        # Do not apply it to the live repository without review of private paths.
        (target / ".git" / "index").write_bytes(source_before["index"])
        (target / "app.py").write_bytes((source / "app.py").read_bytes())
        (target / "private-untracked.txt").write_bytes(
            (source / "private-untracked.txt").read_bytes()
        )
        require((target / ".git").is_dir(), "standalone Git directory")
        require(not (target / ".git" / "objects" / "info" / "alternates").exists(), "no alternates")
        require(git(target, "rev-parse", "--git-common-dir").strip() == b".git", "common dir")
        require(git(target, "rev-parse", "HEAD").decode().strip() == source_before["head"], "HEAD")
        require(git(target, "show-ref") == source_before["refs"], "refs")
        require((target / ".git" / "index").read_bytes() == source_before["index"], "index")
        require(digest(target / "app.py") == source_before["tracked"], "tracked bytes")
        require(digest(target / "private-untracked.txt") == source_before["untracked"], "untracked bytes")
        require(git(target, "status", "--porcelain=v1", "-z") == source_before["status"], "status")
        require(git(target, "remote", "get-url", "origin") == git(source, "remote", "get-url", "origin"), "remote")
        require((source / ".git" / "index").read_bytes() == source_before["index"], "source preserved")
        return {
            "status": "SYNTHETIC_SELF_CONTAINED_CLONE_REHEARSED",
            "independent_git_directory": True,
            "preserved": ["head", "branches", "tags", "remote", "index", "tracked", "untracked", "status"],
            "live_repository_touched": False,
            "live_transition_approved": False,
        }


if __name__ == "__main__":
    print(json.dumps(rehearse(), sort_keys=True, indent=2))
