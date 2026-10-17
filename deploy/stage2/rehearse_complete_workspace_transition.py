#!/usr/bin/env python3
"""Rehearse all non-Git workspace transfer as atomic root-unit renames.

Only path types are read from the live workspace. The disposable rehearsal
creates synthetic placeholders; it never copies private file or symlink bytes.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

from rehearse_untracked_transition import move_noreplace


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args],
                          check=True, capture_output=True).stdout


def transfer_units(source: Path) -> list[tuple[Path, str]]:
    tracked = {os.fsdecode(row) for row in git(source, "ls-files", "--cached", "-z").split(b"\0") if row}
    ancestors = set()
    for value in tracked:
        current = Path(value).parent
        while current != Path("."):
            ancestors.add(current.as_posix())
            current = current.parent
    units: list[tuple[Path, str]] = []

    def visit(directory: Path, prefix: Path) -> None:
        with os.scandir(directory) as listing:
            entries = sorted(list(listing), key=lambda item: item.name)
        for entry in entries:
            rel = prefix / entry.name
            name = rel.as_posix()
            if prefix == Path(".") and entry.name == ".git":
                continue
            mode = entry.stat(follow_symlinks=False).st_mode
            if name in tracked:
                if not stat.S_ISREG(mode) and not stat.S_ISLNK(mode):
                    raise ValueError("tracked path type differs from index")
                continue
            if name in ancestors:
                if not stat.S_ISDIR(mode):
                    raise ValueError("tracked ancestor is not a directory")
                visit(Path(entry.path), rel)
                continue
            kind = ("directory" if stat.S_ISDIR(mode) else
                    "regular" if stat.S_ISREG(mode) else
                    "symlink" if stat.S_ISLNK(mode) else "special")
            if kind == "special":
                raise ValueError("special non-Git path requires separate preservation design")
            units.append((rel, kind))

    visit(source, Path("."))
    return units


def rehearse(source: Path, target: Path) -> dict[str, object]:
    if git(source, "rev-parse", "HEAD") != git(target, "rev-parse", "HEAD"):
        raise ValueError("source and target HEAD differ")
    if git(target, "status", "--porcelain=v1", "-z"):
        raise ValueError("disposable target must be clean")
    units = transfer_units(source)
    if os.stat(source).st_dev != os.stat(target).st_dev:
        raise ValueError("source and target are on different filesystems")
    kinds = Counter(kind for _, kind in units)
    with tempfile.TemporaryDirectory(prefix="vixana-r22-synthetic-units-", dir=target.parent) as temp:
        original = Path(temp)
        moved: list[Path] = []
        try:
            for rel, kind in units:
                src = original / rel
                dst = target / rel
                src.parent.mkdir(parents=True, exist_ok=True)
                if not dst.parent.is_dir() or dst.exists() or dst.is_symlink():
                    raise ValueError("disposable target path collision or missing parent")
                if kind == "directory":
                    src.mkdir()
                    (src / "synthetic-marker").write_bytes(b"R22")
                elif kind == "regular":
                    src.write_bytes(b"R22")
                else:
                    src.symlink_to("synthetic-target")
                move_noreplace(src, dst)
                moved.append(rel)
            for rel, kind in units:
                dst = target / rel
                mode = os.lstat(dst).st_mode
                if kind == "directory" and (not stat.S_ISDIR(mode) or
                                             (dst / "synthetic-marker").read_bytes() != b"R22"):
                    raise ValueError("disposable directory changed")
                if kind == "regular" and (not stat.S_ISREG(mode) or dst.read_bytes() != b"R22"):
                    raise ValueError("disposable regular file changed")
                if kind == "symlink" and (not stat.S_ISLNK(mode) or os.readlink(dst) != "synthetic-target"):
                    raise ValueError("disposable symlink changed")
        finally:
            for rel in reversed(moved):
                move_noreplace(target / rel, original / rel)
        if git(target, "status", "--porcelain=v1", "-z"):
            raise ValueError("disposable target not clean after recovery")
    return {"status": "ALL_NON_GIT_ROOT_UNITS_SYNTHETICALLY_REHEARSED",
            "unit_count": len(units), "unit_types": dict(sorted(kinds.items())),
            "ignored_and_untracked_descendants_preserved_by_root_rename": True,
            "private_file_bytes_read": 0, "private_symlink_targets_read": 0,
            "private_path_names_exported": 0, "live_workspace_paths_moved": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--target", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(rehearse(args.source, args.target), sort_keys=True, indent=2))
