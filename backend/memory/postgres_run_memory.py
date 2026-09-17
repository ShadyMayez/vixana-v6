from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PostgresRunMemoryStatus:
    enabled: bool
    backend: str
    fallback_path: str
    warnings: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PostgresRunMemory:
    """Durable run-memory adapter with JSON fallback when Postgres is absent."""

    def __init__(self, *, fallback_dir: Path, database_url: str | None = None, enabled: bool | None = None) -> None:
        self.fallback_dir = fallback_dir
        self.fallback_dir.mkdir(parents=True, exist_ok=True)
        self.database_url = database_url or os.getenv("VIXANA_DATABASE_URL")
        self.enabled = _env_bool("VIXANA_POSTGRES_ENABLED", False) if enabled is None else enabled
        self.backend = "local_json"
        self.warnings: list[str] = []
        self._records: list[dict[str, Any]] = []
        if self.enabled:
            if not self.database_url:
                self.warnings.append("PostgreSQL enabled but VIXANA_DATABASE_URL is missing; using local JSON fallback.")
            else:
                try:
                    import psycopg  # type: ignore  # noqa: F401

                    self.backend = "postgres_adapter_available"
                    self.warnings.append("PostgreSQL driver available; schema writes are deferred to runtime integration.")
                except Exception as exc:
                    self.warnings.append(f"PostgreSQL unavailable; using local JSON fallback: {exc}")

    def write_record(self, table: str, payload: dict[str, Any]) -> Path:
        _assert_safe(payload)
        record = {
            "table": table,
            "payload": payload,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "backend": self.backend,
        }
        self._records.append(record)
        path = self.fallback_dir / "postgres_run_memory_fallback.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True, default=str))
            handle.write("\n")
        return path

    def snapshot(self) -> PostgresRunMemoryStatus:
        return PostgresRunMemoryStatus(
            enabled=self.enabled,
            backend=self.backend,
            fallback_path=str(self.fallback_dir / "postgres_run_memory_fallback.jsonl"),
            warnings=list(self.warnings),
        )


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _assert_safe(payload: dict[str, Any]) -> None:
    text = json.dumps(payload, default=str).lower()
    for marker in ("raw_rows", "raw_target_values", "raw_predictions", "api_key", "token", "password", "secret"):
        if marker in text:
            raise ValueError(f"Unsafe durable memory payload contains forbidden marker: {marker}")

