"""Users, sessions and pending browser sign-ins in one SQLite file (works the same on a desktop and in Docker).

Session tokens are random (32 bytes, URL-safe) and only their SHA-256 is stored, so a copy of the database does
not let anyone sign in.
"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    subject TEXT NOT NULL,
    email TEXT NOT NULL,
    display_name TEXT NOT NULL,
    picture TEXT NOT NULL DEFAULT '',
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    last_login_at REAL NOT NULL,
    UNIQUE (provider, subject)
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    client TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    code_verifier TEXT NOT NULL,
    return_to TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""

STATE_TTL = 600.0


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._db() as db:
            db.executescript(SCHEMA)
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            try:
                yield db
                db.commit()
            finally:
                db.close()

    # ------------------------------------------------------------------------------------------------- users
    def upsert_user(self, *, provider: str, subject: str, email: str, display_name: str, picture: str = "",
                    is_admin: bool = False) -> dict[str, Any]:
        now = time.time()
        with self._db() as db:
            row = db.execute("SELECT id FROM users WHERE provider = ? AND subject = ?", (provider, subject)).fetchone()
            if row:
                db.execute("UPDATE users SET email = ?, display_name = ?, picture = ?, is_admin = ?, last_login_at = ?"
                           " WHERE id = ?", (email, display_name, picture, int(is_admin), now, row["id"]))
                user_id = row["id"]
            else:
                user_id = str(uuid.uuid4())
                db.execute("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (user_id, provider, subject, email, display_name, picture, int(is_admin), now, now))
            return self._user(db, user_id)

    @staticmethod
    def _user(db: sqlite3.Connection, user_id: str) -> dict[str, Any]:
        row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return public_user(dict(row)) if row else {}

    def list_users(self) -> list[dict[str, Any]]:
        with self._db() as db:
            return [public_user(dict(r)) for r in db.execute("SELECT * FROM users ORDER BY created_at")]

    # ---------------------------------------------------------------------------------------------- sessions
    def create_session(self, user_id: str, *, client: str, days: int) -> tuple[str, float]:
        token = "vx_" + secrets.token_urlsafe(32)
        now = time.time()
        expires = now + days * 86400.0
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
            db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?)", (_hash(token), user_id, client, now, expires))
        return token, expires

    def session_user(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        with self._db() as db:
            row = db.execute("SELECT user_id, expires_at FROM sessions WHERE token_hash = ?", (_hash(token),)).fetchone()
            if not row or row["expires_at"] < time.time():
                return None
            return self._user(db, row["user_id"]) or None

    def revoke(self, token: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))

    def revoke_user(self, user_id: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))

    # ------------------------------------------------------------------------------------- browser sign-in
    def put_state(self, state: str, code_verifier: str, return_to: str) -> None:
        now = time.time()
        with self._db() as db:
            db.execute("DELETE FROM oauth_states WHERE created_at < ?", (now - STATE_TTL,))
            db.execute("INSERT INTO oauth_states VALUES (?, ?, ?, ?)", (state, code_verifier, return_to, now))

    def pop_state(self, state: str) -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM oauth_states WHERE state = ?", (state,)).fetchone()
            db.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
            if not row or row["created_at"] < time.time() - STATE_TTL:
                return None
            return dict(row)


def public_user(row: dict[str, Any]) -> dict[str, Any]:
    return {"id": row["id"], "email": row["email"], "display_name": row["display_name"],
            "picture": row.get("picture", ""), "provider": row["provider"], "is_admin": bool(row.get("is_admin"))}
