"""Skill packs: well-known collections of skills, installed on the user's click into ``<VIXANA_HOME>/skills/<pack>``.

Skills are instructions an agent reads and follows, so a pack is installed only when the user asks for it, from an
https GitHub address (the known ones below, or one the user types). Nothing in a pack is run by Vixana. Every agent of
Vixana then finds the skills (``agent_core.discover_skills``).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

from .agent_core import discover_skills

# addresses checked to exist on 2026-12-16
PACKS: dict[str, dict[str, str]] = {
    "superpowers": {"label": "Superpowers", "repo": "https://github.com/obra/superpowers", "note": "Planning, test-first work, review and debugging skills."},
    "ecc": {"label": "Everything Claude Code (ECC)", "repo": "https://github.com/affaan-m/everything-claude-code", "note": "A large set of agents, skills and commands."},
    "mattpocock": {"label": "Matt Pocock's skills", "repo": "https://github.com/mattpocock/skills", "note": "Skills for TypeScript and everyday engineering."},
    "karpathy": {"label": "Karpathy skills", "repo": "https://github.com/forrestchang/andrej-karpathy-skills", "note": "Coding guidelines drawn from Andrej Karpathy's observations."},
    "graphify": {"label": "Graphify", "repo": "https://github.com/safishamsi/graphify", "note": "Turns a codebase or folder into a knowledge graph."},
    "impeccable": {"label": "Impeccable", "repo": "https://github.com/pbakaus/impeccable", "note": "Design and front-end quality skills."},
}
GITHUB = re.compile(r"^https://github\.com/[\w.\-]+/[\w.\-]+?(\.git)?/?$")
ID = re.compile(r"^[a-z0-9][a-z0-9\-]{1,40}$")


GIT_MISSING = "Git is not installed on this computer, and skill packs are downloaded with it. Install Git (git-scm.com), restart Vixana, then try again."


def _need_git() -> None:
    if shutil.which("git") is None:
        raise PackError(GIT_MISSING)


class PackError(Exception):
    pass


class SkillPacks:
    def __init__(self, home: Path) -> None:
        self.root = home / "skills"
        self.jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def folder(self, pack_id: str) -> Path:
        if not ID.match(pack_id):
            raise PackError("not a pack name")
        return self.root / pack_id

    def status(self) -> list[dict[str, Any]]:
        out = []
        ids = list(PACKS) + [p.name for p in sorted(self.root.glob("*")) if p.is_dir() and p.name not in PACKS]
        for pid in ids:
            meta = PACKS.get(pid) or {"label": pid, "repo": "", "note": "Added by you."}
            folder = self.root / pid
            installed = folder.is_dir()
            count = len([s for s in discover_skills() if installed and str(folder) in s["path"]]) if installed else 0
            out.append({"id": pid, **meta, "installed": installed, "skills": count, "job": self.jobs.get(pid)})
        return out

    def install(self, pack_id: str, url: str = "") -> dict[str, Any]:
        repo = url.strip() or (PACKS.get(pack_id) or {}).get("repo", "")
        if not repo or not GITHUB.match(repo):
            raise PackError("an https://github.com/owner/name address is needed")
        _need_git()
        target = self.folder(pack_id)
        with self._lock:
            if (self.jobs.get(pack_id) or {}).get("status") == "running":
                raise PackError("already being downloaded")
            if target.exists():
                raise PackError("already installed; update it instead")
            self.root.mkdir(parents=True, exist_ok=True)
            job = self.jobs[pack_id] = {"status": "running", "lines": []}
        threading.Thread(target=self._git, args=(job, ["git", "clone", "--depth", "1", "--", repo, str(target)], target), daemon=True).start()
        return job

    def update(self, pack_id: str) -> dict[str, Any]:
        _need_git()
        target = self.folder(pack_id)
        if not (target / ".git").is_dir():
            raise PackError("not installed")
        with self._lock:
            job = self.jobs[pack_id] = {"status": "running", "lines": []}
        threading.Thread(target=self._git, args=(job, ["git", "-C", str(target), "pull", "--ff-only"], None), daemon=True).start()
        return job

    def remove(self, pack_id: str) -> bool:
        target = self.folder(pack_id).resolve()
        if self.root.resolve() not in target.parents or not target.is_dir():
            return False
        shutil.rmtree(target)
        self.jobs.pop(pack_id, None)
        return True

    @staticmethod
    def _git(job: dict[str, Any], argv: list[str], cleanup: Path | None) -> None:
        try:
            done = subprocess.run(argv, capture_output=True, text=True, timeout=600, env={"GIT_TERMINAL_PROMPT": "0", "PATH": __import__("os").environ.get("PATH", "")})
            job["lines"] = (done.stdout + done.stderr).strip().splitlines()[-8:]
            job["status"] = "ok" if done.returncode == 0 else "error"
        except subprocess.TimeoutExpired:
            job["lines"], job["status"] = ["The download took longer than 10 minutes and was stopped. Check the connection and try again."], "error"
        except FileNotFoundError:
            job["lines"], job["status"] = [GIT_MISSING], "error"
        except (OSError, subprocess.SubprocessError) as exc:
            job["lines"], job["status"] = [str(exc)], "error"
        if job["status"] == "error" and cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)
