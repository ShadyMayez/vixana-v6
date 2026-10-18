"""Read-only Git identity snapshot adapted from historical REC-1616.

This observes Git state only. It never opens, stats, or names private key,
ledger, dataset, or archival paths. It is not a writer-exclusion mechanism or
an operational custody attestation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


class PreservationObservationError(RuntimeError):
    """A scoped Git observation could not be completed."""


def _git(repo: Path, *args: str) -> bytes:
    env = os.environ.copy()
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    command = [
        "git", "--no-optional-locks", "-c", "core.fsmonitor=false",
        "-c", "core.untrackedCache=false", "-C", str(repo), *args,
    ]
    try:
        return subprocess.check_output(command, stderr=subprocess.PIPE, env=env)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise PreservationObservationError(f"Git observation failed: {args[0]}") from exc


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def snapshot(repo: Path) -> dict[str, object]:
    """Observe a standalone repository without reading unrelated private files.

    Like the original R17 observer, this is a point-in-time sample and cannot
    exclude concurrent writers. An index hash is included because the index is
    Git metadata; the observer follows no index symlink.
    """
    repo = Path(repo).resolve(strict=True)
    common_dir = Path(_git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip())
    git_dir = Path(_git(repo, "rev-parse", "--path-format=absolute", "--absolute-git-dir").decode().strip())
    if common_dir != git_dir or common_dir != repo / ".git" or common_dir.is_symlink():
        raise PreservationObservationError("standalone Git directory required")
    index = common_dir / "index"
    if index.is_symlink():
        raise PreservationObservationError("index symlink refused")
    if index.exists() and not index.is_file():
        raise PreservationObservationError("index must be regular")
    head = _git(repo, "rev-parse", "--verify", "HEAD").decode().strip()
    tree = _git(repo, "rev-parse", "HEAD^{tree}").decode().strip()
    branch = _git(repo, "symbolic-ref", "--quiet", "--short", "HEAD").decode().strip()
    refs = _git(repo, "show-ref", "--head")
    tracked_status = _git(repo, "status", "--porcelain=v1", "--untracked-files=no")
    return {
        "schema": "vixana.r30.git-preservation-observation/1",
        "scope": "point-in-time read-only Git observation; no writer exclusion",
        "repo": str(repo),
        "git_common_dir": str(common_dir),
        "head": head,
        "tree": tree,
        "branch": branch,
        "all_refs_sha256": _sha256(refs),
        "tracked_status_sha256": _sha256(tracked_status),
        "tracked_status_clean": not tracked_status,
        "index_sha256": _sha256(index.read_bytes()) if index.exists() else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    args = parser.parse_args()
    print(json.dumps(snapshot(args.repo), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
