#!/usr/bin/env python3
"""Read-only reconciliation of accepted tracked source in the IDE workspace."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess

COMMIT = "185f2add38055e91b4c76854456d249ce28a5e58"
TREE = "7fc4cc3461e41761e0b9ed0e7762d7d58ac155ab"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def verify(repo: Path, attestation: Path) -> dict[str, object]:
    manifest = json.loads(attestation.read_text())
    if manifest["commit"] != COMMIT or manifest["tree"] != TREE:
        raise ValueError("accepted attestation identity mismatch")
    if git(repo, "rev-parse", "HEAD") != COMMIT or git(repo, "rev-parse", "HEAD^{tree}") != TREE:
        raise ValueError("canonical Git identity mismatch")
    rows = manifest["files"]
    if len(rows) != 2292:
        raise ValueError("accepted file count mismatch")
    for row in rows:
        rel = Path(row["path"])
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError("unsafe attested path")
        path = repo / rel
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("non-regular accepted source path: " + row["path"])
        mode = "100755" if info.st_mode & 0o111 else "100644"
        if mode != row["mode"]:
            raise ValueError("accepted source mode mismatch: " + row["path"])
        hasher = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                hasher.update(chunk)
        if hasher.hexdigest() != row["sha256"]:
            raise ValueError("accepted source byte mismatch: " + row["path"])
    return {"status": "CANONICAL_WORKTREE_ACCEPTED_SOURCE_RECONCILED",
            "commit": COMMIT, "tree": TREE, "regular_files_verified": len(rows),
            "protected_untracked_files_read": 0}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--attestation", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(verify(args.repo, args.attestation), sort_keys=True, indent=2))
