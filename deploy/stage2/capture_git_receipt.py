#!/usr/bin/env python3
"""Scoped repository receipt without exporting private untracked path names."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def run(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args],
                          check=True, capture_output=True).stdout


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def capture(repo: Path, vault: Path) -> dict[str, object]:
    index = Path(run(repo, "rev-parse", "--git-path", "index").decode().strip())
    if not index.is_absolute():
        index = repo / index
    untracked = [p.decode() for p in run(repo, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if p]
    tracked_status = run(repo, "status", "--porcelain=v1", "-uno", "-z")
    vault_file_count = sum(path.is_file() for path in vault.rglob("*")) if vault.is_dir() else None
    return {"schema": "vixana.r21.git-preservation-receipt/1",
            "head": run(repo, "rev-parse", "HEAD").decode().strip(),
            "tree": run(repo, "rev-parse", "HEAD^{tree}").decode().strip(),
            "branch": run(repo, "symbolic-ref", "--short", "HEAD").decode().strip(),
            "git_dir": run(repo, "rev-parse", "--git-dir").decode().strip(),
            "git_common_dir": run(repo, "rev-parse", "--git-common-dir").decode().strip(),
            "index_sha256": sha(index.read_bytes()),
            "tracked_status_sha256": sha(tracked_status),
            "tracked_status_clean": tracked_status == b"",
            "local_heads_sha256": sha(run(repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads")),
            "untracked_total": len(untracked),
            "untracked_stage2": sum(p.startswith("deploy/stage2/") for p in untracked),
            "untracked_other": sum(not p.startswith("deploy/stage2/") for p in untracked),
            "external_vault_exists": vault.is_dir(),
            "external_vault_regular_file_count": vault_file_count,
            "private_untracked_paths_exported": 0,
            "private_untracked_bytes_read": 0}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--vault", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(capture(args.repo, args.vault), sort_keys=True, indent=2))
