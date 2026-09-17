from __future__ import annotations

import os
import shutil
import socket
import sqlite3
import subprocess
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from backend.runtime_paths import load_operational_paths


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _safe_project_id(project_id: str | None = None) -> str:
    raw = (project_id or "").strip()
    if raw.startswith("project_") and all(ch.isalnum() or ch in {"_", "-"} for ch in raw):
        return raw
    return f"project_{uuid.uuid4().hex[:12]}"


@dataclass
class SessionProject:
    project_id: str
    container_name: str
    host_port: int
    workspace_path: str
    status: str
    created_at: str
    updated_at: str
    last_error: str = ""

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.host_port}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "container_name": self.container_name,
            "host_port": self.host_port,
            "workspace_path": self.workspace_path,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_error": self.last_error,
            "base_url": self.base_url,
        }


class SessionContainerError(RuntimeError):
    pass


class SessionContainerManager:
    """Local Docker orchestrator for project-scoped Vixana worker containers."""

    def __init__(
        self,
        *,
        root_dir: str | Path,
        db_path: str | Path,
        image_name: str | None = None,
        workspace_root: str | Path | None = None,
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.db_path = Path(db_path)
        self.image_name = image_name or os.getenv("VIXANA_SESSION_WORKER_IMAGE", "vixana-session-worker:latest")
        self.workspace_root = Path(workspace_root or os.getenv("VIXANA_SESSION_WORKSPACE_ROOT", self.root_dir / ".vixana_sessions")).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @property
    def enabled(self) -> bool:
        return _env_bool("VIXANA_SESSION_CONTAINERS_ENABLED", False)

    @property
    def fallback_local(self) -> bool:
        return _env_bool("VIXANA_SESSION_CONTAINER_FALLBACK_LOCAL", False)

    @property
    def role(self) -> str:
        return os.getenv("VIXANA_BACKEND_ROLE", "worker").strip().lower() or "worker"

    def should_orchestrate(self) -> bool:
        return self.enabled and self.role == "orchestrator"

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS session_projects (
                    project_id TEXT PRIMARY KEY,
                    container_name TEXT NOT NULL,
                    host_port INTEGER NOT NULL,
                    workspace_path TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_error TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS session_runs (
                    run_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def docker_available(self) -> bool:
        return shutil.which("docker") is not None and self._run_docker(["version", "--format", "{{.Server.Version}}"], check=False).returncode == 0

    def create_or_get_project(self, project_id: str | None = None) -> SessionProject:
        requested_id = _safe_project_id(project_id)
        existing = self.get_project(requested_id)
        if existing is not None:
            return self.ensure_running(existing.project_id)
        return self.create_project(requested_id)

    def create_project(self, project_id: str | None = None) -> SessionProject:
        if not self.docker_available():
            raise SessionContainerError("Docker is not available. Start Docker or set VIXANA_SESSION_CONTAINER_FALLBACK_LOCAL=true for local fallback.")
        project_id = _safe_project_id(project_id)
        workspace = self._prepare_workspace(project_id)
        project = SessionProject(
            project_id=project_id,
            container_name=f"vixana-{project_id}",
            host_port=self._allocate_port(),
            workspace_path=str(workspace),
            status="created",
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        self._upsert_project(project)
        return self.ensure_running(project_id)

    def ensure_running(self, project_id: str) -> SessionProject:
        project = self.require_project(project_id)
        if self._container_running(project.container_name) and self.health(project).get("healthy"):
            self._update_project(project.project_id, status="running", last_error="")
            return self.require_project(project.project_id)
        self._start_container(project)
        return self.require_project(project.project_id)

    def get_project(self, project_id: str) -> SessionProject | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM session_projects WHERE project_id = ?", (project_id,)).fetchone()
        return self._row_to_project(row) if row else None

    def require_project(self, project_id: str) -> SessionProject:
        project = self.get_project(project_id)
        if project is None:
            raise SessionContainerError(f"Project not found: {project_id}")
        return project

    def list_projects(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM session_projects ORDER BY updated_at DESC").fetchall()
        return [self._row_to_project(row).to_dict() for row in rows]

    def record_run(self, run_id: str, project_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO session_runs (run_id, project_id, created_at) VALUES (?, ?, ?)",
                (run_id, project_id, _utc_now()),
            )
            conn.execute("UPDATE session_projects SET updated_at = ? WHERE project_id = ?", (_utc_now(), project_id))

    def project_for_run(self, run_id: str) -> SessionProject | None:
        with self._connect() as conn:
            row = conn.execute("SELECT project_id FROM session_runs WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            return None
        return self.get_project(str(row["project_id"]))

    def stop_project(self, project_id: str) -> dict[str, Any]:
        project = self.require_project(project_id)
        result = self._run_docker(["stop", project.container_name], check=False)
        status = "stopped" if result.returncode == 0 else "stop_failed"
        error = result.stderr.strip() if result.returncode != 0 else ""
        self._update_project(project_id, status=status, last_error=error)
        return {**self.require_project(project_id).to_dict(), "docker_returncode": result.returncode}

    def delete_project(self, project_id: str, *, delete_workspace: bool = False) -> dict[str, Any]:
        project = self.require_project(project_id)
        self._run_docker(["rm", "-f", project.container_name], check=False)
        if delete_workspace:
            shutil.rmtree(project.workspace_path, ignore_errors=True)
        with self._connect() as conn:
            conn.execute("DELETE FROM session_runs WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM session_projects WHERE project_id = ?", (project_id,))
        return {"project_id": project_id, "deleted": True, "workspace_deleted": delete_workspace}

    def health(self, project: SessionProject) -> dict[str, Any]:
        try:
            response = requests.get(f"{project.base_url}/health", timeout=2)
            return {
                "healthy": response.ok,
                "status_code": response.status_code,
                "container_name": project.container_name,
                "base_url": project.base_url,
            }
        except Exception as exc:
            return {
                "healthy": False,
                "status_code": 0,
                "container_name": project.container_name,
                "base_url": project.base_url,
                "error": str(exc),
            }

    def _prepare_workspace(self, project_id: str) -> Path:
        workspace = self.workspace_root / project_id
        for name in ("outputs", "data", "mlruns", "obsidian/Memory"):
            (workspace / name).mkdir(parents=True, exist_ok=True)
        memory_file = workspace / "obsidian" / "Memory" / "Vixana-Agent-Memory.md"
        if not memory_file.exists():
            memory_file.write_text("# Vixana Agent Memory\n\nProject-scoped Vixana memory.\n", encoding="utf-8")
        return workspace

    def _start_container(self, project: SessionProject) -> None:
        workspace = Path(project.workspace_path)
        container_obsidian = load_operational_paths().container_obsidian_vault
        self._prepare_workspace(project.project_id)
        self._run_docker(["rm", "-f", project.container_name], check=False)
        command = [
            "run",
            "-d",
            "--name",
            project.container_name,
            "-p",
            f"127.0.0.1:{project.host_port}:8765",
            "-e",
            "VIXANA_BACKEND_ROLE=worker",
            "-e",
            "VIXANA_SESSION_CONTAINERS_ENABLED=false",
            "-e",
            "PYTHONUNBUFFERED=1",
            "-e",
            f"VIXANA_OBSIDIAN_VAULT_DIR={container_obsidian}",
            "-v",
            f"{workspace / 'outputs'}:/app/backend/outputs",
            "-v",
            f"{workspace / 'data'}:/app/backend/data",
            "-v",
            f"{workspace / 'mlruns'}:/app/mlruns",
            "-v",
            f"{workspace / 'obsidian'}:{container_obsidian}",
            self.image_name,
        ]
        # Explicit allowlist: the worker never inherits the orchestrator's
        # browser profile, credentials, or arbitrary host environment.
        for name in (
            "VIXANA_BROWSER_RESEARCH_ENABLED",
            "VIXANA_BROWSER_RESEARCH_TIMEOUT_SECONDS",
            "VIXANA_BROWSER_RESEARCH_MAX_SOURCES",
            "VIXANA_BROWSER_RESEARCH_ALLOWED_DOMAINS",
        ):
            value = os.getenv(name)
            if value is not None:
                command[command.index(self.image_name):command.index(self.image_name)] = ["-e", f"{name}={value}"]
        result = self._run_docker(command, check=False)
        if result.returncode != 0:
            self._update_project(project.project_id, status="start_failed", last_error=result.stderr.strip())
            raise SessionContainerError(f"Failed to start project container: {result.stderr.strip()}")
        deadline = time.time() + float(os.getenv("VIXANA_SESSION_WORKER_START_TIMEOUT", "45"))
        last_health: dict[str, Any] = {}
        while time.time() < deadline:
            last_health = self.health(project)
            if last_health.get("healthy"):
                self._update_project(project.project_id, status="running", last_error="")
                return
            time.sleep(1)
        error = str(last_health.get("error") or last_health)
        self._update_project(project.project_id, status="unhealthy", last_error=error)
        raise SessionContainerError(f"Project container started but did not become healthy: {error}")

    def _container_running(self, container_name: str) -> bool:
        result = self._run_docker(["inspect", "-f", "{{.State.Running}}", container_name], check=False)
        return result.returncode == 0 and result.stdout.strip().lower() == "true"

    def _allocate_port(self) -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])

    def _run_docker(self, args: list[str], *, check: bool) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["docker", *args],
            cwd=str(self.root_dir),
            text=True,
            capture_output=True,
            check=check,
        )

    def _upsert_project(self, project: SessionProject) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO session_projects
                (project_id, container_name, host_port, workspace_path, status, created_at, updated_at, last_error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project.project_id,
                    project.container_name,
                    project.host_port,
                    project.workspace_path,
                    project.status,
                    project.created_at,
                    project.updated_at,
                    project.last_error,
                ),
            )

    def _update_project(self, project_id: str, *, status: str, last_error: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE session_projects SET status = ?, updated_at = ?, last_error = ? WHERE project_id = ?",
                (status, _utc_now(), last_error, project_id),
            )

    def _row_to_project(self, row: sqlite3.Row) -> SessionProject:
        return SessionProject(
            project_id=str(row["project_id"]),
            container_name=str(row["container_name"]),
            host_port=int(row["host_port"]),
            workspace_path=str(row["workspace_path"]),
            status=str(row["status"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            last_error=str(row["last_error"] or ""),
        )
