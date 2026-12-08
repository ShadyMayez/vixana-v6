"""Sign-in settings, read from the environment once per process (``AuthConfig.load()``; tests call ``reset()``).

``VIXANA_AUTH_MODE``
    ``off`` (default for a checkout: research tools and tests run without sign-in), ``google`` (Google sign-in
    required for every API call except the sign-in routes), or ``dev`` (Google sign-in plus a local test sign-in
    that only answers requests from this machine; for testing before a Google client exists).
``VIXANA_GOOGLE_CLIENT_IDS``
    Comma-separated OAuth client IDs whose ID tokens are accepted (the desktop, CLI device and web clients).
``VIXANA_GOOGLE_WEB_CLIENT_ID`` / ``VIXANA_GOOGLE_WEB_CLIENT_SECRET``
    The "Web application" client used by the browser sign-in on a server (``/auth/google/start``).
``VIXANA_PUBLIC_URL``
    The server's public origin (``https://vixana.example.com``); the browser redirect URI is
    ``{VIXANA_PUBLIC_URL}/api/auth/google/callback``.
``VIXANA_ALLOWED_EMAILS`` / ``VIXANA_ALLOWED_DOMAINS``
    Who may sign in. Both empty: any verified Google account (fine on a personal desktop, not on a shared server).
``VIXANA_ADMIN_EMAILS``
    Accounts marked admin.
``VIXANA_AUTH_DB``
    SQLite file for users and sessions (default ``<VIXANA_HOME>/auth.sqlite3``).
``VIXANA_SESSION_DAYS``
    Session lifetime (default 30).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

MODES = ("off", "google", "dev")


def _csv(name: str) -> tuple[str, ...]:
    return tuple(v.strip() for v in os.environ.get(name, "").split(",") if v.strip())


def vixana_home() -> Path:
    if os.environ.get("VIXANA_HOME"):
        return Path(os.environ["VIXANA_HOME"])
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Vixana"
    return Path.home() / ".local" / "share" / "vixana"


@dataclass(frozen=True)
class AuthConfig:
    mode: str = "off"
    client_ids: tuple[str, ...] = ()
    web_client_id: str = ""
    web_client_secret: str = field(default="", repr=False)
    public_url: str = ""
    allowed_emails: tuple[str, ...] = ()
    allowed_domains: tuple[str, ...] = ()
    admin_emails: tuple[str, ...] = ()
    db_path: Path = Path("auth.sqlite3")
    session_days: int = 30

    @property
    def enforced(self) -> bool:
        return self.mode != "off"

    @property
    def google_ready(self) -> bool:
        return bool(self.client_ids or self.web_client_id)

    @property
    def web_ready(self) -> bool:
        return bool(self.web_client_id and self.web_client_secret and self.public_url)

    def accepted_audiences(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(self.client_ids + ((self.web_client_id,) if self.web_client_id else ())))

    def email_allowed(self, email: str) -> bool:
        email = email.lower()
        if not self.allowed_emails and not self.allowed_domains:
            return True
        if email in {e.lower() for e in self.allowed_emails}:
            return True
        return email.rsplit("@", 1)[-1] in {d.lower().lstrip("@") for d in self.allowed_domains}

    def is_admin(self, email: str) -> bool:
        return email.lower() in {e.lower() for e in self.admin_emails}

    @classmethod
    def from_env(cls) -> "AuthConfig":
        mode = os.environ.get("VIXANA_AUTH_MODE", "off").strip().lower() or "off"
        if mode not in MODES:
            raise ValueError(f"VIXANA_AUTH_MODE must be one of {MODES}, not {mode!r}")
        return cls(
            mode=mode,
            client_ids=_csv("VIXANA_GOOGLE_CLIENT_IDS"),
            web_client_id=os.environ.get("VIXANA_GOOGLE_WEB_CLIENT_ID", "").strip(),
            web_client_secret=os.environ.get("VIXANA_GOOGLE_WEB_CLIENT_SECRET", "").strip(),
            public_url=os.environ.get("VIXANA_PUBLIC_URL", "").strip().rstrip("/"),
            allowed_emails=_csv("VIXANA_ALLOWED_EMAILS"),
            allowed_domains=_csv("VIXANA_ALLOWED_DOMAINS"),
            admin_emails=_csv("VIXANA_ADMIN_EMAILS"),
            db_path=Path(os.environ.get("VIXANA_AUTH_DB") or vixana_home() / "auth.sqlite3"),
            session_days=int(os.environ.get("VIXANA_SESSION_DAYS", "30")),
        )


_CONFIG: AuthConfig | None = None


def load() -> AuthConfig:
    global _CONFIG
    if _CONFIG is None:
        _CONFIG = AuthConfig.from_env()
    return _CONFIG


def reset() -> None:
    global _CONFIG
    _CONFIG = None
