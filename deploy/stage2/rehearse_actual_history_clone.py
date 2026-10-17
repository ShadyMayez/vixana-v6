#!/usr/bin/env python3
"""Create a disposable standalone clone of committed history only.

Never copies dirty worktree files, the live index, or protected excluded bytes.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def refs(repo: Path, namespace: str) -> dict[str, str]:
    result = git(repo, "for-each-ref", "--format=%(refname) %(objectname)", namespace)
    return dict(line.split(" ", 1) for line in result.splitlines() if line)


def local_config(repo: Path) -> dict[str, list[str]]:
    raw = subprocess.run(["git", "-C", str(repo), "config", "--local", "--null", "--list"],
                         check=True, capture_output=True).stdout
    result: dict[str, list[str]] = {}
    for item in filter(None, raw.split(b"\0")):
        key, value = item.decode().split("\n", 1)
        result.setdefault(key, []).append(value)
    return result


def reconcile_config(source: Path, target: Path) -> list[str]:
    source_rows = local_config(source)
    target_rows = local_config(target)
    supported = {key: value for key, value in source_rows.items()
                 if key.startswith(("remote.", "branch.", "user."))}
    unsupported = sorted(key for key in source_rows
                         if key not in supported and not key.startswith("core."))
    if unsupported:
        raise ValueError(f"source has unreviewed local configuration keys: {unsupported}")
    for key in sorted(supported):
        if key in target_rows:
            subprocess.run(["git", "-C", str(target), "config", "--local", "--unset-all", key],
                           check=True, capture_output=True)
        for value in supported[key]:
            subprocess.run(["git", "-C", str(target), "config", "--local", "--add", key, value],
                           check=True, capture_output=True)
    final = local_config(target)
    if any(final.get(key) != value for key, value in supported.items()):
        raise ValueError("supported local config mismatch")
    return sorted(supported)


def rehearse(source: Path, target: Path) -> dict[str, object]:
    if target.exists():
        raise FileExistsError(target)
    if git(source, "rev-parse", "HEAD") != "185f2add38055e91b4c76854456d249ce28a5e58":
        raise ValueError("accepted HEAD moved")
    subprocess.run(["git", "clone", "--no-local", "--no-checkout", "--quiet",
                    "--origin", "source", str(source), str(target)], check=True)
    for name, oid in refs(source, "refs/heads").items():
        short = name.removeprefix("refs/heads/")
        if name not in refs(target, "refs/heads"):
            git(target, "branch", short, oid)
    git(target, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(source),
        "+refs/remotes/*:refs/remotes/*")
    known = set(refs(source, "refs/heads")) | set(refs(source, "refs/remotes")) | set(refs(source, "refs/tags"))
    additional = sorted(set(refs(source, "refs")) - known)
    for name in additional:
        git(target, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(source),
            "+" + name + ":" + name)
    git(target, "checkout", "-q", "main")
    source_remotes = git(source, "remote").splitlines()
    git(target, "remote", "remove", "source")
    for name in source_remotes:
        git(target, "remote", "add", name, git(source, "remote", "get-url", name))
        if git(target, "remote", "get-url", name) != git(source, "remote", "get-url", name):
            raise ValueError("remote URL changed")
    if refs(target, "refs/heads") != refs(source, "refs/heads"):
        raise ValueError("local branch identities changed")
    if refs(target, "refs/tags") != refs(source, "refs/tags"):
        raise ValueError("tag identities changed")
    if refs(target, "refs/remotes") != refs(source, "refs/remotes"):
        raise ValueError("remote-tracking ref identities changed")
    copied_config_keys = reconcile_config(source, target)
    if refs(target, "refs") != refs(source, "refs"):
        raise ValueError("complete Git ref inventory changed")
    if git(target, "rev-parse", "HEAD^{tree}") != "7fc4cc3461e41761e0b9ed0e7762d7d58ac155ab":
        raise ValueError("accepted tree changed")
    if git(target, "rev-parse", "--git-common-dir") != ".git":
        raise ValueError("target still has external common dir")
    if (target / ".git" / "objects" / "info" / "alternates").exists():
        raise ValueError("target shares object store")
    git(target, "fsck", "--full", "--no-reflogs")
    return {"status": "ACTUAL_COMMITTED_HISTORY_STANDALONE_CLONE_REHEARSED",
            "head": git(target, "rev-parse", "HEAD"),
            "tree": git(target, "rev-parse", "HEAD^{tree}"),
            "local_branch_count": len(refs(target, "refs/heads")),
            "remote_tracking_ref_count": len(refs(target, "refs/remotes")),
            "tag_count": len(refs(target, "refs/tags")),
            "additional_ref_count": len(additional),
            "all_ref_count": len(refs(target, "refs")),
            "reconciled_config_keys": copied_config_keys,
            "remote_names": sorted(source_remotes),
            "standalone_git_dir": True, "alternates": False,
            "private_worktree_bytes_copied": False,
            "live_git_admin_changed": False,
            "target": str(target)}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--target", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(rehearse(args.source, args.target), indent=2, sort_keys=True))
