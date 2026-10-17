#!/usr/bin/env python3
"""Full disposable linked-worktree to standalone-path cutover and recovery."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile

from rehearse_untracked_transition import move_noreplace


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def rehearse() -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="vixana-r21-cutover-") as temp:
        root = Path(temp)
        primary = root / "primary"
        canonical = root / "canonical"
        staging = root / "standalone-staging"
        retired = root / "retired-linked-worktree"
        primary.mkdir()
        git(primary, "init", "-q", "-b", "primary")
        git(primary, "config", "user.name", "Synthetic Rehearsal")
        git(primary, "config", "user.email", "rehearsal@example.invalid")
        (primary / "accepted.py").write_text("accepted\n")
        git(primary, "add", "accepted.py")
        git(primary, "commit", "-qm", "accepted fixture")
        git(primary, "worktree", "add", "-q", "-b", "main", str(canonical), "HEAD")
        (canonical / "private.txt").write_text("synthetic only\n")
        subprocess.run(["git", "clone", "--no-local", "--quiet", str(canonical), str(staging)], check=True)
        if git(staging, "rev-parse", "HEAD") != git(canonical, "rev-parse", "HEAD"):
            raise ValueError("staging commit mismatch")
        move_noreplace(canonical / "private.txt", staging / "private.txt")
        git(primary, "worktree", "move", str(canonical), str(retired))
        move_noreplace(staging, canonical)
        if not (canonical / ".git").is_dir() or (retired / ".git").is_dir():
            raise ValueError("cutover path types incorrect")
        if (canonical / "private.txt").read_text() != "synthetic only\n":
            raise ValueError("synthetic developer file lost")
        if str(retired) not in git(primary, "worktree", "list", "--porcelain"):
            raise ValueError("old linked worktree not repaired by supported move")
        # Recovery is exercised only under an unchanged, disposable fixture.
        move_noreplace(canonical, staging)
        git(primary, "worktree", "move", str(retired), str(canonical))
        move_noreplace(staging / "private.txt", canonical / "private.txt")
        if git(primary, "worktree", "list", "--porcelain").count(str(canonical)) != 1:
            raise ValueError("linked-worktree recovery failed")
        if git(canonical, "status", "--porcelain=v1") != "?? private.txt":
            raise ValueError("developer work recovery failed")
        if (canonical / "private.txt").read_text() != "synthetic only\n":
            raise ValueError("synthetic developer bytes changed")
        return {"status": "SUPPORTED_LINKED_WORKTREE_CUTOVER_AND_RECOVERY_REHEARSED",
                "method": "git worktree move plus same-filesystem rename",
                "live_paths_changed": 0, "direct_git_pointer_overwrites": 0,
                "synthetic_developer_file_preserved": True,
                "linked_worktree_admin_repaired": True}


if __name__ == "__main__":
    print(json.dumps(rehearse(), sort_keys=True, indent=2))
