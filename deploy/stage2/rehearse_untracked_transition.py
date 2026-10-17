#!/usr/bin/env python3
"""Rehearse create-only moves using path/type placeholders, never private bytes."""

from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args],
                          check=True, capture_output=True).stdout


def move_noreplace(src: Path, dst: Path) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    result = libc.renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 1)
    if result != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def verify_placeholder(path: Path, kind: str, expected: bytes) -> None:
    info = os.lstat(path)
    if kind == "regular":
        if not stat.S_ISREG(info.st_mode) or path.read_bytes() != expected:
            raise ValueError("synthetic regular placeholder changed")
    elif kind == "symlink":
        if not stat.S_ISLNK(info.st_mode) or os.readlink(path) != "synthetic-target":
            raise ValueError("synthetic symlink placeholder changed")
    else:
        raise ValueError("unexpected placeholder type")


def rehearse(source: Path, target: Path) -> dict[str, object]:
    if git(source, "rev-parse", "HEAD") != git(target, "rev-parse", "HEAD"):
        raise ValueError("source/target commit mismatch")
    if git(target, "status", "--porcelain=v1", "-z"):
        raise ValueError("disposable target must start clean")
    paths = [os.fsdecode(p) for p in git(source, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if p]
    kinds = {}
    for value in paths:
        rel = Path(value)
        if rel.is_absolute() or ".." in rel.parts or (target / rel).exists() or (target / rel).is_symlink():
            raise ValueError("untracked path collides with accepted checkout")
        mode = os.lstat(source / rel).st_mode
        if stat.S_ISREG(mode):
            kinds[value] = "regular"
        elif stat.S_ISLNK(mode):
            kinds[value] = "symlink"
        else:
            raise ValueError("untracked special path requires separate review")
    with tempfile.TemporaryDirectory(prefix="vixana-r21-overlay-", dir=target.parent) as tmp:
        original = Path(tmp)
        if os.stat(original).st_dev != os.stat(target).st_dev:
            raise ValueError("disposable rehearsal crosses filesystems")
        for value in paths:
            path = original / value
            path.parent.mkdir(parents=True, exist_ok=True)
            if kinds[value] == "regular":
                path.write_bytes(hashlib.sha256(value.encode()).digest())
            else:
                path.symlink_to("synthetic-target")
        moved = []
        try:
            for value in paths:
                src = original / value
                dst = target / value
                dst.parent.mkdir(parents=True, exist_ok=True)
                move_noreplace(src, dst)
                moved.append(value)
            for value in paths:
                verify_placeholder(target / value, kinds[value], hashlib.sha256(value.encode()).digest())
            observed = set(os.fsdecode(p) for p in git(target, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if p)
            if observed != set(paths):
                raise ValueError("disposable checkout untracked paths changed")
        finally:
            for value in reversed(moved):
                move_noreplace(target / value, original / value)
        for value in paths:
            verify_placeholder(original / value, kinds[value], hashlib.sha256(value.encode()).digest())
        if git(target, "status", "--porcelain=v1", "-z"):
            raise ValueError("disposable target did not recover to clean state")
    return {"status": "SYNTHETIC_PATH_MOVE_AND_RECOVERY_REHEARSED",
            "path_count": len(paths),
            "regular_count": sum(k == "regular" for k in kinds.values()),
            "symlink_count": sum(k == "symlink" for k in kinds.values()),
            "collision_count": 0, "recovery_restored_clean_target": True,
            "private_path_names_exported": 0, "private_file_bytes_read": 0,
            "live_paths_moved": 0}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--target", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(rehearse(args.source, args.target), indent=2, sort_keys=True))
