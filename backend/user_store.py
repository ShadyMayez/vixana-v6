from __future__ import annotations

import hashlib
import os
import secrets
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

try:
    import psycopg
except Exception:  # pragma: no cover
    psycopg = None


class UserStoreError(RuntimeError):
    pass


class UserStore:
    def __init__(self, database_url: str | None = None, workspaces_dir: str | Path | None = None) -> None:
        self.database_url = database_url or os.environ.get("VIXANA_DATABASE_URL", "")
        self.workspaces_dir = Path(workspaces_dir or Path(__file__).resolve().parent / "data" / "user_workspaces")
        self.workspaces_dir.mkdir(parents=True, exist_ok=True)

    def available(self) -> bool:
        return bool(self.database_url) and psycopg is not None

    def ensure_schema(self) -> None:
        if not self.database_url:
            raise UserStoreError("VIXANA_DATABASE_URL is not configured.")
        if psycopg is None:
            raise UserStoreError("psycopg is not installed. Add `psycopg[binary]` to the backend environment.")
        with psycopg.connect(self.database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS vixana_users (
                        id UUID PRIMARY KEY,
                        email TEXT NOT NULL UNIQUE,
                        display_name TEXT NOT NULL,
                        password_hash TEXT NOT NULL,
                        password_salt TEXT NOT NULL,
                        container_id TEXT,
                        container_status TEXT NOT NULL DEFAULT 'pending',
                        workspace_dir TEXT NOT NULL,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
            connection.commit()

    def create_user(self, email: str, display_name: str, password: str) -> dict[str, Any]:
        self.ensure_schema()
        user_id = str(uuid.uuid4())
        salt = secrets.token_hex(16)
        password_hash = self._hash_password(password, salt)
        workspace_dir = self.workspaces_dir / user_id
        workspace_dir.mkdir(parents=True, exist_ok=True)
        container_id, container_status = self._provision_container(user_id, workspace_dir)

        with psycopg.connect(self.database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO vixana_users (
                        id, email, display_name, password_hash, password_salt, container_id, container_status, workspace_dir
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id, email, display_name, container_id, container_status, workspace_dir, created_at
                    """,
                    (
                        user_id,
                        email.lower().strip(),
                        display_name.strip(),
                        password_hash,
                        salt,
                        container_id,
                        container_status,
                        str(workspace_dir),
                    ),
                )
                row = cursor.fetchone()
            connection.commit()

        return self._serialize_row(row)

    def authenticate_user(self, email: str, password: str) -> dict[str, Any]:
        self.ensure_schema()
        with psycopg.connect(self.database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, email, display_name, password_hash, password_salt, container_id, container_status, workspace_dir, created_at
                    FROM vixana_users
                    WHERE email = %s
                    """,
                    (email.lower().strip(),),
                )
                row = cursor.fetchone()

        if row is None:
            raise UserStoreError("User not found.")

        if not self._verify_password(password, row[3], row[4]):
            raise UserStoreError("Invalid password.")

        return {
            "id": str(row[0]),
            "email": row[1],
            "display_name": row[2],
            "container_id": row[5],
            "container_status": row[6],
            "workspace_dir": row[7],
            "created_at": row[8].isoformat() if row[8] else None,
        }

    def _provision_container(self, user_id: str, workspace_dir: Path) -> tuple[str | None, str]:
        docker = shutil.which("docker")
        if docker is None:
            return None, "docker_unavailable"

        container_name = f"vixana-user-{user_id[:8]}"
        inspect = subprocess.run(
            [docker, "ps", "-aq", "-f", f"name=^{container_name}$"],
            capture_output=True,
            text=True,
            check=False,
        )
        existing_id = inspect.stdout.strip()
        if existing_id:
            return existing_id, "existing"

        create = subprocess.run(
            [
                docker,
                "create",
                "--name",
                container_name,
                "-v",
                f"{workspace_dir}:/workspace",
                "python:3.12-slim",
                "sleep",
                "infinity",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if create.returncode != 0:
            return None, "docker_create_failed"
        return create.stdout.strip(), "created"

    def _hash_password(self, password: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200000).hex()

    def _verify_password(self, password: str, password_hash: str, salt: str) -> bool:
        return secrets.compare_digest(self._hash_password(password, salt), password_hash)

    def _serialize_row(self, row: Any) -> dict[str, Any]:
        return {
            "id": str(row[0]),
            "email": row[1],
            "display_name": row[2],
            "container_id": row[3],
            "container_status": row[4],
            "workspace_dir": row[5],
            "created_at": row[6].isoformat() if row[6] else None,
        }
