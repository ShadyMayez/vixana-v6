"""The user's code projects: folders they opened in Code (or added by hand, or cloned from GitHub), remembered.

Like the sessions list of a coding agent: each project is a folder on this computer with its name, the git branch and
remote it has, and when it was last opened. Kept in ``<VIXANA_HOME>/vscode/projects.json``; a folder that is gone stays
in the list, marked missing, until the user removes it (an external drive may only be unplugged).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

CLONE_URL = re.compile(r"^(https://[\w.\-]+/[\w.\-]+/[\w.\-]+?(\.git)?/?|git@[\w.\-]+:[\w.\-]+/[\w.\-]+?(\.git)?)$")


def _git(folder: Path, *args: str) -> str:
    try:
        done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=5,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


class Projects:
    def __init__(self, home: Path, default: Path) -> None:
        self.file = home / "projects.json"
        self.default = default  # "Vixana Projects": where clones go
        self._lock = threading.Lock()
        self.clone_job: dict[str, Any] | None = None

    # ------------------------------------------------------------------------------------------ storage
    def _read(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.file.read_text())
            return [p for p in data.get("projects", []) if isinstance(p, dict) and p.get("path")]
        except (OSError, ValueError):
            return []

    def _write(self, items: list[dict[str, Any]]) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"projects": items}, indent=1))
        os.replace(tmp, self.file)

    # ------------------------------------------------------------------------------------------ the list
    def view(self, item: dict[str, Any]) -> dict[str, Any]:
        path = Path(item["path"])
        exists = path.is_dir()
        info: dict[str, Any] = {"git": False, "branch": "", "remote": ""}
        if exists and (path / ".git").exists():
            remote = _git(path, "remote", "get-url", "origin")
            info = {"git": True, "branch": _git(path, "symbolic-ref", "--short", "HEAD") or _git(path, "rev-parse", "--short", "HEAD"),
                    "remote": re.sub(r"//[^/@]+@", "//", remote)}  # never show a token embedded in the address
        return {**item, "name": item.get("name") or path.name, "exists": exists, **info}

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            items = self._read()
        return sorted((self.view(i) for i in items), key=lambda p: -float(p.get("opened") or p.get("added") or 0))

    def touch(self, folder: str | Path, *, opened: bool = True) -> dict[str, Any]:
        """Remember a folder (new, or already known); ``opened`` stamps it as just opened."""
        path = str(Path(folder).expanduser().resolve())
        if not Path(path).is_dir():
            raise ValueError(f"no such folder: {path}")
        if Path(path) == Path.home():
            raise ValueError("choose a project folder, not your whole home folder")
        now = time.time()
        with self._lock:
            items = self._read()
            item = next((i for i in items if i["path"] == path), None)
            if item is None:
                item = {"path": path, "name": Path(path).name, "added": now}
                items.append(item)
            if opened:
                item["opened"] = now
            self._write(items)
        return self.view(item)

    def remove(self, folder: str) -> bool:
        path = str(Path(folder).expanduser())
        with self._lock:
            items = self._read()
            kept = [i for i in items if i["path"] != path]
            if len(kept) != len(items):
                self._write(kept)
            return len(kept) != len(items)

    # ------------------------------------------------------------------------------------------ browsing
    @staticmethod
    def browse(folder: str) -> dict[str, Any]:
        """The sub-folders of a folder, for the folder picker (hidden ones left out)."""
        path = Path(folder).expanduser() if folder else Path.home()
        if not path.is_dir():
            raise ValueError(f"no such folder: {path}")
        path = path.resolve()
        dirs = []
        try:
            for child in sorted(path.iterdir(), key=lambda p: p.name.lower()):
                if child.name.startswith(".") or not child.is_dir():
                    continue
                dirs.append({"name": child.name, "path": str(child), "git": (child / ".git").exists()})
        except OSError as exc:
            raise ValueError(str(exc)) from exc
        return {"path": str(path), "parent": str(path.parent) if path.parent != path else "", "home": str(Path.home()),
                "folders": dirs[:500]}

    # ------------------------------------------------------------------------------------------ cloning
    def clone(self, url: str) -> dict[str, Any]:
        url = url.strip()
        if not CLONE_URL.match(url):
            raise ValueError("give a repository address like https://github.com/owner/name")
        with self._lock:
            if self.clone_job and self.clone_job["status"] == "running":
                raise RuntimeError("another repository is being downloaded")
            name = re.sub(r"\.git$", "", url.rstrip("/").split("/")[-1].split(":")[-1]) or "project"
            self.default.mkdir(parents=True, exist_ok=True)
            target, n = self.default / name, 1
            while target.exists():
                n += 1
                target = self.default / f"{name}-{n}"
            self.clone_job = {"status": "running", "url": url, "path": str(target), "lines": []}
            threading.Thread(target=self._clone, args=(self.clone_job, url, target), daemon=True, name="clone").start()
            return self.clone_job

    def _clone(self, job: dict[str, Any], url: str, target: Path) -> None:
        try:
            proc = subprocess.Popen(["git", "clone", "--progress", "--", url, str(target)], stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
            assert proc.stdout is not None
            for line in proc.stdout:
                job["lines"] = [*job["lines"], line.strip()][-30:]
            if proc.wait() != 0:
                raise RuntimeError(job["lines"][-1] if job["lines"] else "git clone failed")
            self.touch(target, opened=False)
            job["status"] = "ok"
        except Exception as exc:  # noqa: BLE001 - shown in the app
            job["lines"] = [*job["lines"], str(exc)][-30:]
            job["status"] = "error"
