#!/usr/bin/env python3
"""Fail (exit 1) when a release folder or image could expose this repository's code.

    python3 packaging/check_release.py --dist dist/release
    python3 packaging/check_release.py --image vixana:release [--engine podman]

Checks every file (and, for an image, its metadata):
- no ``.py``/``.pyc``/``.pyo``/``.pyi`` file that comes from this repository (same repo-relative path, or a Vixana
  marker in its content);
- no repository path strings in any file, binaries included: the checkout's absolute path, the home folder, git
  worktree folders, or engine/CLI source paths such as ``backend/automl/v6/research_core_v5_7.py``.
Module names (``backend.automl.v6...``) are allowed: compiled modules and pickled models need them.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import BinaryIO, Iterator

REPO_ROOT = Path(__file__).resolve().parents[1]
PY_SUFFIXES = (".py", ".pyc", ".pyo", ".pyi")
CONTENT_MARKERS = (b"RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED", b"Vixana", b"vixana_cli")
SOURCE_PATH = rb"(?:backend[\\/]automl|vixana_cli|packaging|tools[\\/]research)[\\/][\w\\/.-]*?\.py\b"
CHUNK = 8 * 1024 * 1024
OVERLAP = 4096


def repo_py_paths(root: Path) -> set[str]:
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "*.py"], capture_output=True, text=True,
                             check=True).stdout
        return {line.strip() for line in out.splitlines() if line.strip()}
    except (OSError, subprocess.CalledProcessError):
        skip = {".git", ".venv", "node_modules", "build", "dist"}
        return {p.relative_to(root).as_posix() for p in root.rglob("*.py") if not skip & set(p.parts)}


def forbidden_pattern(root: Path) -> re.Pattern[bytes]:
    """Absolute checkout paths (this worktree and the main checkout), the home folder, worktree folders, and
    repo source paths."""
    literals = {str(root), str(root.resolve()), str(Path.home())}
    try:
        common = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, check=True).stdout.strip()
        literals.add(str(Path(common).parent))
    except (OSError, subprocess.CalledProcessError):
        pass
    parts = [re.escape(s.encode()) for s in sorted(literals, key=len, reverse=True) if len(s) > 1]
    parts += [rb"\.claude[\\/]worktrees", SOURCE_PATH]
    return re.compile(b"|".join(parts))


class Checker:
    def __init__(self, root: Path) -> None:
        self.repo_py = repo_py_paths(root)
        self.pattern = forbidden_pattern(root)
        self.problems: list[str] = []
        self.files = 0

    def _repo_relative(self, name: str) -> str | None:
        """The repo path a ``.py``/``.pyc`` file name corresponds to, if any."""
        p = Path(name.replace("\\", "/"))
        if p.suffix in (".pyc", ".pyo"):
            stem = p.name.split(".")[0]
            parent = p.parent.parent if p.parent.name == "__pycache__" else p.parent
            p = parent / f"{stem}.py"
        elif p.suffix == ".pyi":
            p = p.with_suffix(".py")
        posix = p.as_posix()
        for rel in self.repo_py:
            if posix == rel or posix.endswith("/" + rel):
                return rel
        return None

    def check_stream(self, name: str, stream: BinaryIO) -> None:
        self.files += 1
        found: set[bytes] = set()
        markers: set[bytes] = set()
        tail = b""
        is_py = name.lower().endswith(PY_SUFFIXES)
        while True:
            chunk = stream.read(CHUNK)
            if not chunk:
                break
            window = tail + chunk
            found.update(m.group(0) for m in self.pattern.finditer(window))
            if is_py:
                markers.update(m for m in CONTENT_MARKERS if m in window)
            tail = window[-OVERLAP:]
        if is_py:
            rel = self._repo_relative(name)
            if rel:
                self.problems.append(f"{name}: Python file from this repository ({rel})")
            elif markers:
                self.problems.append(f"{name}: Python file with Vixana content ({b', '.join(sorted(markers)).decode()})")
        for hit in sorted(found)[:5]:
            self.problems.append(f"{name}: repository path string {hit.decode(errors='replace')!r}")
        if len(found) > 5:
            self.problems.append(f"{name}: … {len(found) - 5} more path strings")

    def check_name(self, name: str) -> None:
        hit = self.pattern.search(name.encode())
        if hit:
            self.problems.append(f"{name}: repository path in a file name")

    def check_dist(self, dist: Path) -> None:
        if not dist.exists():
            raise SystemExit(f"check_release: {dist} does not exist")
        for path in sorted(p for p in dist.rglob("*") if p.is_file() and not p.is_symlink()):
            rel = path.relative_to(dist).as_posix()
            self.check_name(rel)
            with path.open("rb") as handle:
                self.check_stream(rel, handle)

    def check_image(self, image: str, engine: str) -> None:
        meta = subprocess.run([engine, "image", "inspect", image], capture_output=True, check=True).stdout
        self.check_stream(f"{image} (image metadata)", io.BytesIO(meta))
        history = subprocess.run([engine, "image", "history", "--no-trunc", "--format", "{{.CreatedBy}}", image],
                                 capture_output=True, check=True).stdout
        self.check_stream(f"{image} (image history)", io.BytesIO(history))
        container = subprocess.run([engine, "create", image], capture_output=True, text=True,
                                   check=True).stdout.strip()
        try:
            export = subprocess.Popen([engine, "export", container], stdout=subprocess.PIPE)
            assert export.stdout is not None
            with tarfile.open(fileobj=export.stdout, mode="r|") as tar:
                for member in tar:
                    self.check_name(member.name)
                    if member.isfile():
                        handle = tar.extractfile(member)
                        if handle is not None:
                            self.check_stream(member.name, handle)
            if export.wait() != 0:
                raise SystemExit(f"check_release: {engine} export failed")
        finally:
            subprocess.run([engine, "rm", container], capture_output=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--dist", type=Path, help="release folder to scan (e.g. dist/release)")
    target.add_argument("--image", help="container image to scan (e.g. vixana:release)")
    parser.add_argument("--engine", default="docker", help="container CLI for --image (docker or podman)")
    parser.add_argument("--repo", type=Path, default=REPO_ROOT, help="repository whose code must not ship")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)

    checker = Checker(args.repo)
    if args.dist:
        checker.check_dist(args.dist)
    else:
        checker.check_image(args.image, args.engine)
    ok = not checker.problems
    if args.json:
        print(json.dumps({"ok": ok, "files": checker.files, "problems": checker.problems}, indent=2))
    else:
        for problem in checker.problems:
            print(f"FAIL {problem}")
        print(f"check_release: {'ok' if ok else 'FAILED'}: {checker.files} files scanned, "
              f"{len(checker.problems)} problem(s)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
