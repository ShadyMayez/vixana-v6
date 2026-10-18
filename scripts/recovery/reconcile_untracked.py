#!/usr/bin/env python3
"""Reconcile the audit's 45 historical untracked paths without staging them."""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
from pathlib import Path
import stat
import subprocess


FIELDS = ("ID", "Historical Path", "Catalog SHA256", "Physical SHA256 Match",
          "Physical Git Status", "Python AST", "Canonical Counterpart",
          "Counterpart Tracked", "Counterpart SHA256", "Same Bytes",
          "Semantic Disposition")


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def safe_regular(repo: Path, relative: str) -> Path | None:
    path = Path(relative)
    if path.is_absolute() or not path.parts or any(part in (".", "..") for part in path.parts):
        return None
    current = repo.resolve()
    for part in path.parts:
        current /= part
        if current.is_symlink():
            return None
    try:
        return current if stat.S_ISREG(current.lstat().st_mode) else None
    except FileNotFoundError:
        return None


def tracked_paths(repo: Path) -> set[str]:
    raw = subprocess.check_output(["git", "-C", str(repo), "ls-files", "-z"])
    return {part.decode("utf-8", "surrogateescape") for part in raw.split(b"\0") if part}


def counterpart(relative: str) -> str:
    for anchor in ("backend/automl/v6/", "tests/v6/", "scripts/"):
        marker = "/" + anchor
        if marker in relative:
            return anchor + relative.split(marker, 1)[1]
    return ""


def inspect(row: dict[str, str], repo: Path, tracked: set[str]) -> dict[str, str]:
    relative = row["Intended Repo Path"]
    physical = safe_regular(repo, relative)
    if physical is None:
        raise ValueError("historical path missing or nonregular: " + row["ID"])
    actual = digest(physical)
    if actual != row["SHA256"]:
        raise ValueError("historical source hash mismatch: " + row["ID"])
    ast.parse(physical.read_bytes(), filename=relative)
    if relative in tracked:
        raise ValueError("audit-untracked path is now tracked: " + row["ID"])
    target = counterpart(relative)
    current = safe_regular(repo, target) if target else None
    counterpart_hash = digest(current) if current is not None else ""
    return dict(zip(FIELDS, (row["ID"], relative, row["SHA256"], "yes",
                             "UNTRACKED", "PARSED", target,
                             "yes" if target in tracked else "no",
                             counterpart_hash, "yes" if actual == counterpart_hash else "no",
                             "UNRESOLVED_HISTORICAL_VARIANT")))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with args.catalog.open(newline="", encoding="utf-8") as stream:
        source = [row for row in csv.DictReader(stream)
                  if row["Integrated Status"] == "UNTRACKED_IN_REPO"]
    if len(source) != 45 or len({row["ID"] for row in source}) != 45:
        raise ValueError("expected 45 unique audit-untracked records")
    tracked = tracked_paths(args.repo)
    results = [inspect(row, args.repo, tracked) for row in source]
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    print(f"reconciled {len(results)} historical untracked paths; no staging")


if __name__ == "__main__":
    main()
