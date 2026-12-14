"""Deploy a GitHub repository to the user's own server through their Coolify (its API v1).

The user types the Coolify address and an API token once; they are kept in ``<VIXANA_HOME>/deploy.json`` (mode 600),
sent only to that address, and never returned to the browser.

- A public repository is deployed from its address.
- A private one needs no GitHub App: Vixana makes an SSH key for it, gives the private half to the user's Coolify and
  adds the public half to the repository as a read-only deploy key, with the user's own ``gh`` sign-in. The key file
  is deleted at once. A GitHub App already set up in Coolify can be used instead.
- Without a Dockerfile or Compose file, Coolify's Nixpacks build pack works out how to build the project.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
BRANCH = re.compile(r"^(?!-)[A-Za-z0-9_./-]{1,200}$")
UUID = re.compile(r"^[A-Za-z0-9-]{4,64}$")


class DeployError(RuntimeError):
    """Shown to the user as it is."""


class Deploy:
    def __init__(self, home: Path, transport: httpx.BaseTransport | None = None, run: Any = subprocess.run) -> None:
        self.path = home / "deploy.json"
        self.transport = transport
        self.run = run

    # ---------------------------------------------------------------------------------------- the connection
    def _config(self) -> dict[str, str]:
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}

    def status(self) -> dict[str, Any]:
        cfg = self._config()
        return {"connected": bool(cfg.get("url") and cfg.get("token")), "url": cfg.get("url", ""),
                "github": self.github_login()}

    def connect(self, url: str, token: str) -> dict[str, Any]:
        url = url.strip().rstrip("/")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
            raise DeployError("the address looks like https://coolify.example.com")
        token = token.strip() or self._config().get("token", "")
        if not token:
            raise DeployError("paste an API token (in Coolify: Keys & Tokens › API tokens)")
        cfg = {"url": url, "token": token}
        version = self._call("GET", "/version", cfg=cfg)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as out:
            json.dump(cfg, out)
        return {**self.status(), "version": str(version).strip().strip('"')[:40]}

    def disconnect(self) -> dict[str, Any]:
        self.path.unlink(missing_ok=True)
        return self.status()

    def _call(self, method: str, path: str, *, cfg: dict[str, str] | None = None, **kw: Any) -> Any:
        cfg = cfg or self._config()
        if not cfg.get("url"):
            raise DeployError("connect Coolify first (Deploy › Connection)")
        try:
            with httpx.Client(transport=self.transport, timeout=60, follow_redirects=False) as client:
                r = client.request(method, f"{cfg['url']}/api/v1{path}",
                                   headers={"authorization": f"Bearer {cfg['token']}", "accept": "application/json"}, **kw)
        except httpx.HTTPError as exc:
            raise DeployError(f"Coolify did not answer at {cfg['url']} ({type(exc).__name__})") from exc
        if r.status_code in (401, 403):
            raise DeployError("Coolify refused the token: check it, give it read, write and deploy permission, and "
                              "turn the API on in Coolify's settings")
        if r.status_code >= 300:
            try:
                data = r.json()
                detail = data.get("message") or data.get("error") or ""
                if data.get("errors"):
                    detail += " " + json.dumps(data["errors"])
            except (ValueError, AttributeError):
                detail = r.text
            raise DeployError(f"Coolify answered {r.status_code}: {str(detail)[:300]}")
        try:
            return r.json()
        except ValueError:
            return r.text

    # ---------------------------------------------------------------------------------------- GitHub (gh)
    def _gh(self, *args: str, timeout: int = 60) -> str:
        exe = shutil.which("gh")
        if not exe:
            raise DeployError("the GitHub command line (gh) is not installed; install it and run `gh auth login`")
        done = self.run([exe, *args], capture_output=True, text=True, timeout=timeout)
        if done.returncode != 0:
            raise DeployError(f"GitHub: {(done.stderr or done.stdout).strip()[-300:]}")
        return done.stdout

    def github_login(self) -> str:
        try:
            return self._gh("api", "user", "--jq", ".login", timeout=20).strip()
        except (DeployError, OSError, subprocess.SubprocessError):
            return ""

    def repositories(self) -> list[dict[str, Any]]:
        rows = json.loads(self._gh("repo", "list", "--limit", "200", "--json",
                                   "nameWithOwner,isPrivate,defaultBranchRef,updatedAt"))
        rows.sort(key=lambda r: r.get("updatedAt") or "", reverse=True)
        return [{"name": r["nameWithOwner"], "private": r["isPrivate"],
                 "branch": (r.get("defaultBranchRef") or {}).get("name") or "main"} for r in rows]

    def build_pack(self, repo: str, branch: str) -> str:
        names = self._gh("api", f"repos/{repo}/contents?ref={branch}", "--jq", ".[].name").split()
        if "Dockerfile" in names:
            return "dockerfile"
        if any(n in names for n in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")):
            return "dockercompose"
        return "nixpacks"

    def _deploy_key(self, repo: str, name: str) -> str:
        """A read-only key for one repository: private half to Coolify, public half to GitHub; nothing kept here."""
        with tempfile.TemporaryDirectory(prefix="vixana-key-") as tmp:
            key = Path(tmp) / "key"
            done = self.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "vixana-coolify", "-f", str(key)],
                            capture_output=True, text=True, timeout=30)
            if done.returncode != 0:
                raise DeployError("could not make an SSH key (is ssh-keygen installed?)")
            made = self._call("POST", "/security/keys", json={"name": name, "private_key": key.read_text()})
            self._gh("repo", "deploy-key", "add", f"{key}.pub", "-R", repo, "-t", name)
        return str(made["uuid"])

    # ---------------------------------------------------------------------------------------- Coolify
    def targets(self) -> dict[str, Any]:
        def pick(rows: Any) -> list[dict[str, str]]:
            return [{"uuid": r["uuid"], "name": r.get("name") or r["uuid"]} for r in rows or [] if r.get("uuid")]

        try:
            apps = pick(self._call("GET", "/github-apps"))
        except DeployError:  # an older Coolify, or a token without that right
            apps = []
        return {"servers": pick(self._call("GET", "/servers")), "projects": pick(self._call("GET", "/projects")),
                "github_apps": apps}

    def applications(self) -> list[dict[str, Any]]:
        return [{"uuid": a["uuid"], "name": a.get("name") or a["uuid"], "status": a.get("status") or "",
                 "url": a.get("fqdn") or "", "repository": a.get("git_repository") or "",
                 "branch": a.get("git_branch") or ""} for a in self._call("GET", "/applications") or []]

    def deploy(self, *, repo: str, branch: str, server: str, project: str = "", project_name: str = "",
               github_app: str = "", port: int = 3000, private: bool = False) -> dict[str, Any]:
        if not REPO.match(repo) or not BRANCH.match(branch) or ".." in branch:
            raise DeployError("choose a repository and a branch")
        if not UUID.match(server) or not 1 <= int(port) <= 65535:
            raise DeployError("choose a server, and a port between 1 and 65535")
        name = repo.split("/")[1].lower()
        pack = self.build_pack(repo, branch)
        if not project:
            project = str(self._call("POST", "/projects", json={"name": project_name.strip() or name})["uuid"])
        body: dict[str, Any] = {"project_uuid": project, "server_uuid": server, "environment_name": "production",
                                "git_branch": branch, "build_pack": pack, "name": name, "ports_exposes": str(int(port)),
                                "instant_deploy": False}
        if github_app:
            path, body["git_repository"], body["github_app_uuid"] = "/applications/private-github-app", repo, github_app
        elif private:
            path, body["git_repository"] = "/applications/private-deploy-key", f"git@github.com:{repo}.git"
            body["private_key_uuid"] = self._deploy_key(repo, f"vixana-{name}")
        else:
            path, body["git_repository"] = "/applications/public", f"https://github.com/{repo}"
        app = str(self._call("POST", path, json=body)["uuid"])
        return {"app": app, "build_pack": pack, **self.redeploy(app)}

    def redeploy(self, app: str) -> dict[str, Any]:
        if not UUID.match(app):
            raise DeployError("not an application id")
        out = self._call("POST", "/deploy", params={"uuid": app})
        first = (out.get("deployments") or [{}])[0] if isinstance(out, dict) else {}
        return {"app": app, "deployment": first.get("deployment_uuid") or "", "message": first.get("message") or ""}

    def progress(self, deployment: str, app: str) -> dict[str, Any]:
        if not UUID.match(deployment) or not UUID.match(app):
            raise DeployError("not a deployment id")
        d = self._call("GET", f"/deployments/{deployment}")
        info = self._call("GET", f"/applications/{app}")
        lines: list[str] = []
        try:  # Coolify keeps the build log as a JSON list of {output, hidden}
            lines = [str(x.get("output", "")) for x in json.loads(d.get("logs") or "[]") if not x.get("hidden")]
        except (ValueError, TypeError, AttributeError):
            lines = str(d.get("logs") or "").splitlines()
        return {"status": d.get("status") or "", "log": lines[-80:], "url": (info.get("fqdn") or "").split(",")[0],
                "app_status": info.get("status") or ""}
