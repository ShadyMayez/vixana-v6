from __future__ import annotations

import hashlib
import json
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


class SessionRouteCustodyConflict(SessionContainerError):
    reason_code = "AMBIGUOUS_DURABLE_HANDOFF"


@dataclass(frozen=True)
class SessionRunHandoff:
    """Durable route evidence spanning remote admission and local registration."""

    handoff_id: str
    orchestrator_request_id: str
    project_id: str
    container_identity: str
    route_owner_identity: str
    status: str
    created_at: str
    remote_run_id: str | None = None
    remote_admission_receipt_identity: str | None = None
    remote_admission_receipt_digest: str | None = None
    remote_dispatch_plan_identity: str | None = None
    remote_dispatch_plan_digest: str | None = None
    remote_architecture: str | None = None
    remote_migration_policy_identity: str | None = None
    remote_admission_sequence: int | None = None
    remote_commitment_event_identity: str | None = None
    failure_type: str | None = None
    schema_version: str = "vixana.session-run-handoff/1.0"

    def __post_init__(self) -> None:
        if self.schema_version != "vixana.session-run-handoff/1.0":
            raise ValueError("unsupported session-run handoff schema")
        if not self.handoff_id.startswith("route_handoff_"):
            raise ValueError("route handoff identity is malformed")
        if not self.orchestrator_request_id.startswith("request_"):
            raise ValueError("route handoff requires an orchestrator request identity")
        if not self.project_id.startswith("project_"):
            raise ValueError("route handoff requires an exact project identity")
        if self.route_owner_identity != self.project_id:
            raise ValueError("route handoff owner differs from its project")
        if self.status not in {
            "PREPARED",
            "REMOTE_ADMITTED",
            "ROUTE_REGISTRATION_FAILED",
            "ORPHANED_REMOTE_ADMISSION",
            "COMMITTED",
        }:
            raise ValueError("route handoff status is unsupported")
        remote_fields = (
            self.remote_run_id,
            self.remote_admission_receipt_identity,
            self.remote_admission_receipt_digest,
            self.remote_dispatch_plan_identity,
            self.remote_dispatch_plan_digest,
            self.remote_architecture,
            self.remote_migration_policy_identity,
            self.remote_admission_sequence,
            self.remote_commitment_event_identity,
        )
        has_remote = all(remote_fields)
        if self.status == "PREPARED" and any(remote_fields):
            raise ValueError("prepared handoff cannot claim a remote admission")
        if self.status != "PREPARED" and not has_remote:
            raise ValueError("post-admission handoff requires exact remote custody")
        if self.status != "PREPARED" and (
            not str(self.remote_run_id).startswith("run_")
            or not str(self.remote_admission_receipt_identity).startswith(
                "migration_receipt_"
            )
            or not str(self.remote_dispatch_plan_identity).startswith(
                "dispatch_plan_"
            )
            or not str(self.remote_commitment_event_identity).startswith(
                "migration_event_"
            )
            or not str(self.remote_migration_policy_identity).startswith("migration:")
            or int(self.remote_admission_sequence or 0) <= 0
        ):
            raise ValueError("post-admission handoff remote custody is malformed")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "handoff_id": self.handoff_id,
            "orchestrator_request_id": self.orchestrator_request_id,
            "project_id": self.project_id,
            "container_identity": self.container_identity,
            "route_owner_identity": self.route_owner_identity,
            "status": self.status,
            "created_at": self.created_at,
            "remote_run_id": self.remote_run_id,
            "remote_admission_receipt_identity": self.remote_admission_receipt_identity,
            "remote_admission_receipt_digest": self.remote_admission_receipt_digest,
            "remote_dispatch_plan_identity": self.remote_dispatch_plan_identity,
            "remote_dispatch_plan_digest": self.remote_dispatch_plan_digest,
            "remote_architecture": self.remote_architecture,
            "remote_migration_policy_identity": self.remote_migration_policy_identity,
            "remote_admission_sequence": self.remote_admission_sequence,
            "remote_commitment_event_identity": self.remote_commitment_event_identity,
            "failure_type": self.failure_type,
        }

    @property
    def digest(self) -> str:
        encoded = json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class SessionRouteResolution:
    run_id: str
    project: SessionProject | None
    custody: SessionRunHandoff | None
    stale_project_id: str | None = None
    recovered: bool = False
    failure_reason: str | None = None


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
        self.handoff_root = self.workspace_root / "_route_handoffs"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.handoff_root.mkdir(parents=True, exist_ok=True)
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
                    handoff_id TEXT,
                    orchestrator_request_id TEXT,
                    container_identity TEXT,
                    route_owner_identity TEXT,
                    handoff_status TEXT,
                    handoff_created_at TEXT,
                    handoff_schema_version TEXT,
                    handoff_failure_type TEXT,
                    remote_admission_receipt_identity TEXT,
                    remote_admission_receipt_digest TEXT,
                    remote_dispatch_plan_identity TEXT,
                    remote_dispatch_plan_digest TEXT,
                    remote_architecture TEXT,
                    remote_migration_policy_identity TEXT,
                    remote_admission_sequence INTEGER,
                    remote_commitment_event_identity TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            run_columns = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(session_runs)").fetchall()
            }
            for column, declaration in (
                ("handoff_id", "TEXT"),
                ("orchestrator_request_id", "TEXT"),
                ("container_identity", "TEXT"),
                ("route_owner_identity", "TEXT"),
                ("handoff_status", "TEXT"),
                ("handoff_created_at", "TEXT"),
                ("handoff_schema_version", "TEXT"),
                ("handoff_failure_type", "TEXT"),
                ("remote_admission_receipt_identity", "TEXT"),
                ("remote_admission_receipt_digest", "TEXT"),
                ("remote_dispatch_plan_identity", "TEXT"),
                ("remote_dispatch_plan_digest", "TEXT"),
                ("remote_architecture", "TEXT"),
                ("remote_migration_policy_identity", "TEXT"),
                ("remote_admission_sequence", "INTEGER"),
                ("remote_commitment_event_identity", "TEXT"),
            ):
                if column not in run_columns:
                    conn.execute(
                        f"ALTER TABLE session_runs ADD COLUMN {column} {declaration}"
                    )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS session_run_orphans (
                    handoff_id TEXT PRIMARY KEY,
                    orchestrator_request_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    container_identity TEXT NOT NULL,
                    route_owner_identity TEXT NOT NULL,
                    remote_run_id TEXT NOT NULL,
                    remote_admission_receipt_identity TEXT NOT NULL,
                    remote_admission_receipt_digest TEXT NOT NULL,
                    remote_dispatch_plan_identity TEXT NOT NULL,
                    remote_dispatch_plan_digest TEXT NOT NULL,
                    remote_architecture TEXT NOT NULL,
                    remote_migration_policy_identity TEXT NOT NULL,
                    remote_admission_sequence INTEGER NOT NULL,
                    remote_commitment_event_identity TEXT NOT NULL,
                    failure_type TEXT NOT NULL,
                    evidence_digest TEXT NOT NULL,
                    recovery_status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            orphan_columns = {
                str(row["name"])
                for row in conn.execute(
                    "PRAGMA table_info(session_run_orphans)"
                ).fetchall()
            }
            if "evidence_digest" not in orphan_columns:
                conn.execute(
                    "ALTER TABLE session_run_orphans "
                    "ADD COLUMN evidence_digest TEXT NOT NULL DEFAULT ''"
                )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS session_run_mapping_quarantine (
                    quarantine_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    stale_project_id TEXT NOT NULL,
                    authoritative_project_id TEXT,
                    reason TEXT NOT NULL,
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

    def record_run(
        self,
        run_id: str,
        project_id: str,
        *,
        custody: SessionRunHandoff | None = None,
    ) -> None:
        if custody is not None and (
            custody.remote_run_id != run_id
            or custody.project_id != project_id
            or custody.route_owner_identity != project_id
            or custody.status == "PREPARED"
        ):
            raise SessionContainerError(
                "run route registration differs from durable handoff custody"
            )
        with self._connect() as conn:
            project = conn.execute(
                "SELECT 1 FROM session_projects WHERE project_id = ?", (project_id,)
            ).fetchone()
            if project is None:
                raise SessionContainerError(
                    "run route cannot reference an unknown session-container project"
                )
            existing = conn.execute(
                "SELECT * FROM session_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if existing is not None and str(existing["project_id"]) != project_id:
                raise SessionContainerError(
                    "run is already bound to a different session-container owner"
                )
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO session_runs (
                        run_id, project_id, handoff_id,
                        orchestrator_request_id, container_identity,
                        route_owner_identity, handoff_status,
                        handoff_created_at, handoff_schema_version,
                        handoff_failure_type,
                        remote_admission_receipt_identity,
                        remote_admission_receipt_digest,
                        remote_dispatch_plan_identity,
                        remote_dispatch_plan_digest, remote_architecture,
                        remote_migration_policy_identity,
                        remote_admission_sequence,
                        remote_commitment_event_identity, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        project_id,
                        custody.handoff_id if custody else None,
                        custody.orchestrator_request_id if custody else None,
                        custody.container_identity if custody else None,
                        custody.route_owner_identity if custody else None,
                        custody.status if custody else None,
                        custody.created_at if custody else None,
                        custody.schema_version if custody else None,
                        custody.failure_type if custody else None,
                        custody.remote_admission_receipt_identity if custody else None,
                        custody.remote_admission_receipt_digest if custody else None,
                        custody.remote_dispatch_plan_identity if custody else None,
                        custody.remote_dispatch_plan_digest if custody else None,
                        custody.remote_architecture if custody else None,
                        custody.remote_migration_policy_identity if custody else None,
                        custody.remote_admission_sequence if custody else None,
                        custody.remote_commitment_event_identity if custody else None,
                        _utc_now(),
                    ),
                )
            elif custody is not None and not self._mapping_matches_custody(
                existing, custody
            ):
                raise SessionContainerError(
                    "existing run route differs from durable handoff custody"
                )
            conn.execute("UPDATE session_projects SET updated_at = ? WHERE project_id = ?", (_utc_now(), project_id))

    def prepare_run_handoff(
        self,
        *,
        orchestrator_request_id: str,
        project: SessionProject,
    ) -> SessionRunHandoff:
        identity_body = {
            "orchestrator_request_id": orchestrator_request_id,
            "project_id": project.project_id,
            "container_identity": project.container_name,
            "route_owner_identity": project.project_id,
        }
        encoded = json.dumps(
            identity_body, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        handoff = SessionRunHandoff(
            handoff_id=f"route_handoff_{hashlib.sha256(encoded).hexdigest()[:24]}",
            orchestrator_request_id=orchestrator_request_id,
            project_id=project.project_id,
            container_identity=project.container_name,
            route_owner_identity=project.project_id,
            status="PREPARED",
            created_at=_utc_now(),
        )
        self._write_handoff(handoff, "prepared")
        return handoff

    def record_remote_admission(
        self,
        prepared: SessionRunHandoff,
        *,
        run_id: str,
        admission_receipt_identity: str,
        admission_receipt_digest: str,
        dispatch_plan_identity: str,
        dispatch_plan_digest: str,
        architecture: str,
        migration_policy_identity: str,
        admission_sequence: int,
        commitment_event_identity: str,
    ) -> SessionRunHandoff:
        if prepared.status != "PREPARED":
            raise SessionContainerError("remote admission requires a prepared handoff")
        handoff = SessionRunHandoff(
            handoff_id=prepared.handoff_id,
            orchestrator_request_id=prepared.orchestrator_request_id,
            project_id=prepared.project_id,
            container_identity=prepared.container_identity,
            route_owner_identity=prepared.route_owner_identity,
            status="REMOTE_ADMITTED",
            created_at=prepared.created_at,
            remote_run_id=run_id,
            remote_admission_receipt_identity=admission_receipt_identity,
            remote_admission_receipt_digest=admission_receipt_digest,
            remote_dispatch_plan_identity=dispatch_plan_identity,
            remote_dispatch_plan_digest=dispatch_plan_digest,
            remote_architecture=architecture,
            remote_migration_policy_identity=migration_policy_identity,
            remote_admission_sequence=admission_sequence,
            remote_commitment_event_identity=commitment_event_identity,
        )
        self._write_handoff(handoff, "remote_admitted")
        return handoff

    def mark_handoff_registration_failed(
        self,
        remote: SessionRunHandoff,
        *,
        failure: Exception,
    ) -> SessionRunHandoff:
        failed = self._advance_handoff(
            remote,
            status="ROUTE_REGISTRATION_FAILED",
            failure_type=type(failure).__name__,
        )
        self._write_handoff(failed, "route_registration_failed")
        return failed

    def mark_handoff_committed(
        self, remote: SessionRunHandoff
    ) -> SessionRunHandoff:
        committed = self._advance_handoff(remote, status="COMMITTED")
        self._write_handoff(committed, "committed")
        return committed

    def record_orphaned_remote_admission(
        self,
        prepared: SessionRunHandoff,
        *,
        run_id: str,
        admission_receipt_identity: str,
        admission_receipt_digest: str,
        dispatch_plan_identity: str,
        dispatch_plan_digest: str,
        architecture: str,
        migration_policy_identity: str,
        admission_sequence: int,
        commitment_event_identity: str,
        failure_stage: str,
    ) -> SessionRunHandoff:
        """Persist independent recovery evidence when primary handoff fails."""

        orphan = SessionRunHandoff(
            handoff_id=prepared.handoff_id,
            orchestrator_request_id=prepared.orchestrator_request_id,
            project_id=prepared.project_id,
            container_identity=prepared.container_identity,
            route_owner_identity=prepared.route_owner_identity,
            status="ORPHANED_REMOTE_ADMISSION",
            created_at=prepared.created_at,
            remote_run_id=run_id,
            remote_admission_receipt_identity=admission_receipt_identity,
            remote_admission_receipt_digest=admission_receipt_digest,
            remote_dispatch_plan_identity=dispatch_plan_identity,
            remote_dispatch_plan_digest=dispatch_plan_digest,
            remote_architecture=architecture,
            remote_migration_policy_identity=migration_policy_identity,
            remote_admission_sequence=admission_sequence,
            remote_commitment_event_identity=commitment_event_identity,
            failure_type=failure_stage,
        )
        now = _utc_now()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM session_run_orphans WHERE handoff_id = ?",
                (orphan.handoff_id,),
            ).fetchone()
            if existing is not None:
                committed = self._orphan_row_to_handoff(existing)
                if committed.digest != orphan.digest:
                    raise SessionContainerError(
                        "orphan recovery identity already contains different evidence"
                    )
                return committed
            conn.execute(
                """
                INSERT INTO session_run_orphans (
                    handoff_id, orchestrator_request_id, project_id,
                    container_identity, route_owner_identity, remote_run_id,
                    remote_admission_receipt_identity,
                    remote_admission_receipt_digest,
                    remote_dispatch_plan_identity, remote_dispatch_plan_digest,
                    remote_architecture, remote_migration_policy_identity,
                    remote_admission_sequence, remote_commitment_event_identity,
                    failure_type, evidence_digest, recovery_status,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    orphan.handoff_id,
                    orphan.orchestrator_request_id,
                    orphan.project_id,
                    orphan.container_identity,
                    orphan.route_owner_identity,
                    orphan.remote_run_id,
                    orphan.remote_admission_receipt_identity,
                    orphan.remote_admission_receipt_digest,
                    orphan.remote_dispatch_plan_identity,
                    orphan.remote_dispatch_plan_digest,
                    orphan.remote_architecture,
                    orphan.remote_migration_policy_identity,
                    orphan.remote_admission_sequence,
                    orphan.remote_commitment_event_identity,
                    orphan.failure_type,
                    orphan.digest,
                    "PENDING_RECONCILIATION",
                    orphan.created_at,
                    now,
                ),
            )
        return orphan

    def authoritative_handoff_for_run(
        self, run_id: str
    ) -> SessionRunHandoff | None:
        candidates: list[SessionRunHandoff] = []
        for path in sorted(self.handoff_root.glob("*.remote_admitted.json")):
            handoff = self._read_handoff(path)
            if handoff.remote_run_id == run_id:
                candidates.append(handoff)
        with self._connect() as conn:
            orphan_rows = conn.execute(
                "SELECT * FROM session_run_orphans WHERE remote_run_id = ?",
                (run_id,),
            ).fetchall()
        candidates.extend(self._orphan_row_to_handoff(row) for row in orphan_rows)
        if not candidates:
            return None
        identities = {
            json.dumps(
                item.to_dict(), sort_keys=True, separators=(",", ":")
            )
            for item in candidates
        }
        if len(identities) != 1:
            raise SessionRouteCustodyConflict(
                "conflicting durable route custody exists for one admitted run"
            )
        return candidates[0]

    def resolve_run_route(self, run_id: str) -> SessionRouteResolution:
        """Validate the route cache against durable custody and reconcile it."""

        mapping_record = self._mapping_record(run_id)
        mapped_project_id = (
            str(mapping_record["project_id"])
            if mapping_record is not None
            else None
        )
        mapping = (
            self.get_project(mapped_project_id)
            if mapped_project_id is not None
            else None
        )
        try:
            custody = self.authoritative_handoff_for_run(run_id)
        except SessionRouteCustodyConflict:
            if mapped_project_id is not None:
                self._quarantine_run_mapping(
                    run_id=run_id,
                    stale_project_id=mapped_project_id,
                    authoritative_project_id=None,
                    reason="AMBIGUOUS_DURABLE_HANDOFF",
                )
            raise
        if custody is None:
            if mapped_project_id is not None:
                self._quarantine_run_mapping(
                    run_id=run_id,
                    stale_project_id=mapped_project_id,
                    authoritative_project_id=None,
                    reason="MISSING_DURABLE_HANDOFF",
                )
                return SessionRouteResolution(
                    run_id=run_id,
                    project=None,
                    custody=None,
                    stale_project_id=mapped_project_id,
                    failure_reason="MISSING_DURABLE_HANDOFF",
                )
            return SessionRouteResolution(run_id=run_id, project=None, custody=None)

        stale_project_id = None
        if mapping_record is not None and not self._mapping_matches_custody(
            mapping_record, custody
        ):
            stale_project_id = mapped_project_id
            self._quarantine_run_mapping(
                run_id=run_id,
                stale_project_id=mapped_project_id,
                authoritative_project_id=custody.project_id,
                reason="STALE_ROUTE_MAPPING",
            )
            mapping_record = None
            mapped_project_id = None
            mapping = None

        project = self.get_project(custody.project_id)
        if (
            project is None
            or project.container_name != custody.container_identity
            or custody.route_owner_identity != custody.project_id
            or custody.remote_run_id != run_id
        ):
            if mapped_project_id is not None:
                self._quarantine_run_mapping(
                    run_id=run_id,
                    stale_project_id=mapped_project_id,
                    authoritative_project_id=custody.project_id,
                    reason="DURABLE_ROUTE_OWNER_UNAVAILABLE",
                )
            return SessionRouteResolution(
                run_id=run_id,
                project=None,
                custody=custody,
                stale_project_id=stale_project_id,
                failure_reason="DURABLE_ROUTE_OWNER_UNAVAILABLE",
            )

        recovered = mapping is None
        if mapping is None:
            self.record_run(run_id, custody.project_id, custody=custody)
        try:
            self.mark_handoff_committed(custody)
        except SessionContainerError:
            # The exact database mapping is already restored. The primary
            # handoff receipt may remain in its earlier immutable phase.
            pass
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE session_run_orphans
                SET recovery_status = ?, updated_at = ?
                WHERE remote_run_id = ?
                """,
                ("RECONCILED", _utc_now(), run_id),
            )
        return SessionRouteResolution(
            run_id=run_id,
            project=project,
            custody=custody,
            stale_project_id=stale_project_id,
            recovered=recovered,
        )

    def recover_run_route(self, run_id: str) -> SessionProject | None:
        """Rebuild one missing route from durable remote-admission evidence."""

        resolution = self.resolve_run_route(run_id)
        if resolution.failure_reason is not None:
            raise SessionContainerError(resolution.failure_reason)
        return resolution.project

    def project_for_run(self, run_id: str) -> SessionProject | None:
        project_id = self._mapped_project_id(run_id)
        return self.get_project(project_id) if project_id is not None else None

    def _mapped_project_id(self, run_id: str) -> str | None:
        row = self._mapping_record(run_id)
        return None if row is None else str(row["project_id"])

    def _mapping_record(self, run_id: str) -> sqlite3.Row | None:
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM session_runs WHERE run_id = ?", (run_id,)
            ).fetchone()

    @staticmethod
    def _mapping_matches_custody(
        row: sqlite3.Row,
        custody: SessionRunHandoff,
    ) -> bool:
        return (
            str(row["run_id"]) == custody.remote_run_id
            and str(row["project_id"]) == custody.project_id
            and str(row["handoff_id"]) == custody.handoff_id
            and str(row["orchestrator_request_id"])
            == custody.orchestrator_request_id
            and str(row["container_identity"]) == custody.container_identity
            and str(row["route_owner_identity"]) == custody.route_owner_identity
            and str(row["handoff_status"]) == custody.status
            and str(row["handoff_created_at"]) == custody.created_at
            and str(row["handoff_schema_version"]) == custody.schema_version
            and str(row["handoff_failure_type"]) == str(custody.failure_type)
            and str(row["remote_admission_receipt_identity"])
            == custody.remote_admission_receipt_identity
            and str(row["remote_admission_receipt_digest"])
            == custody.remote_admission_receipt_digest
            and str(row["remote_dispatch_plan_identity"])
            == custody.remote_dispatch_plan_identity
            and str(row["remote_dispatch_plan_digest"])
            == custody.remote_dispatch_plan_digest
            and str(row["remote_architecture"]) == custody.remote_architecture
            and str(row["remote_migration_policy_identity"])
            == custody.remote_migration_policy_identity
            and int(row["remote_admission_sequence"] or 0)
            == custody.remote_admission_sequence
            and str(row["remote_commitment_event_identity"])
            == custody.remote_commitment_event_identity
        )

    def _advance_handoff(
        self,
        handoff: SessionRunHandoff,
        *,
        status: str,
        failure_type: str | None = None,
    ) -> SessionRunHandoff:
        return SessionRunHandoff(
            handoff_id=handoff.handoff_id,
            orchestrator_request_id=handoff.orchestrator_request_id,
            project_id=handoff.project_id,
            container_identity=handoff.container_identity,
            route_owner_identity=handoff.route_owner_identity,
            status=status,
            created_at=handoff.created_at,
            remote_run_id=handoff.remote_run_id,
            remote_admission_receipt_identity=handoff.remote_admission_receipt_identity,
            remote_admission_receipt_digest=handoff.remote_admission_receipt_digest,
            remote_dispatch_plan_identity=handoff.remote_dispatch_plan_identity,
            remote_dispatch_plan_digest=handoff.remote_dispatch_plan_digest,
            remote_architecture=handoff.remote_architecture,
            remote_migration_policy_identity=handoff.remote_migration_policy_identity,
            remote_admission_sequence=handoff.remote_admission_sequence,
            remote_commitment_event_identity=handoff.remote_commitment_event_identity,
            failure_type=failure_type,
        )

    def _orphan_row_to_handoff(self, row: sqlite3.Row) -> SessionRunHandoff:
        handoff = SessionRunHandoff(
            handoff_id=str(row["handoff_id"]),
            orchestrator_request_id=str(row["orchestrator_request_id"]),
            project_id=str(row["project_id"]),
            container_identity=str(row["container_identity"]),
            route_owner_identity=str(row["route_owner_identity"]),
            status="ORPHANED_REMOTE_ADMISSION",
            created_at=str(row["created_at"]),
            remote_run_id=str(row["remote_run_id"]),
            remote_admission_receipt_identity=str(
                row["remote_admission_receipt_identity"]
            ),
            remote_admission_receipt_digest=str(
                row["remote_admission_receipt_digest"]
            ),
            remote_dispatch_plan_identity=str(row["remote_dispatch_plan_identity"]),
            remote_dispatch_plan_digest=str(row["remote_dispatch_plan_digest"]),
            remote_architecture=str(row["remote_architecture"]),
            remote_migration_policy_identity=str(
                row["remote_migration_policy_identity"]
            ),
            remote_admission_sequence=int(row["remote_admission_sequence"]),
            remote_commitment_event_identity=str(
                row["remote_commitment_event_identity"]
            ),
            failure_type=str(row["failure_type"]),
        )
        evidence_digest = str(row["evidence_digest"])
        if not evidence_digest or evidence_digest != handoff.digest:
            raise SessionContainerError(
                "orphaned remote-admission evidence digest differs"
            )
        return handoff

    def _quarantine_run_mapping(
        self,
        *,
        run_id: str,
        stale_project_id: str,
        authoritative_project_id: str | None,
        reason: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM session_runs WHERE run_id = ?", (run_id,))
            conn.execute(
                """
                INSERT INTO session_run_mapping_quarantine (
                    run_id, stale_project_id, authoritative_project_id,
                    reason, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    stale_project_id,
                    authoritative_project_id,
                    reason,
                    _utc_now(),
                ),
            )

    def _handoff_path(self, handoff_id: str, phase: str) -> Path:
        return self.handoff_root / f"{handoff_id}.{phase}.json"

    def _write_handoff(self, handoff: SessionRunHandoff, phase: str) -> None:
        path = self._handoff_path(handoff.handoff_id, phase)
        payload = handoff.to_dict()
        payload["record_digest"] = handoff.digest
        serialized = json.dumps(payload, indent=2, sort_keys=True) + "\n"
        if path.exists():
            existing = self._read_handoff(path)
            if existing.digest != handoff.digest:
                raise SessionContainerError(
                    "route handoff phase already contains different evidence"
                )
            return
        try:
            with path.open("x", encoding="utf-8") as handle:
                handle.write(serialized)
        except FileExistsError:
            existing = self._read_handoff(path)
            if existing.digest != handoff.digest:
                raise SessionContainerError(
                    "route handoff phase raced with different evidence"
                )

    def _read_handoff(self, path: Path) -> SessionRunHandoff:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            expected = str(raw.pop("record_digest"))
            handoff = SessionRunHandoff(**raw)
        except Exception as exc:
            raise SessionContainerError(
                f"invalid durable route handoff: {path.name}"
            ) from exc
        if handoff.digest != expected:
            raise SessionContainerError(
                f"durable route handoff digest mismatch: {path.name}"
            )
        return handoff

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
