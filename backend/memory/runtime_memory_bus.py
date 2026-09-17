from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class MemoryMessage:
    run_id: str
    sender: str
    receiver: str
    message_type: str
    payload_summary: dict[str, Any]
    artifact_refs: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    ttl_seconds: int = 3600
    privacy_level: str = "safe_summary"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MemoryStateSnapshot:
    run_id: str
    backend: str
    state: dict[str, Any]
    message_count: int
    cache_key_count: int
    lock_count: int
    warnings: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RuntimeMemoryBus:
    """Redis-compatible memory bus with a dependency-free local fallback."""

    def __init__(self, run_id: str, *, redis_url: str | None = None, fallback_dir: Path | None = None) -> None:
        self.run_id = run_id
        self.fallback_dir = fallback_dir
        self._state: dict[str, Any] = {}
        self._messages: dict[str, list[dict[str, Any]]] = {}
        self._cache: dict[str, tuple[Any, float | None]] = {}
        self._locks: set[str] = set()
        self.warnings: list[str] = []
        self.backend = "local_json"
        self._redis = None
        enabled = os.getenv("VIXANA_REDIS_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
        redis_url = redis_url or os.getenv("VIXANA_REDIS_URL")
        if enabled and redis_url:
            try:
                import redis  # type: ignore

                client = redis.Redis.from_url(redis_url, decode_responses=True)
                client.ping()
                self._redis = client
                self.backend = "redis"
            except Exception as exc:
                self.warnings.append(f"Redis unavailable; using local fallback: {exc}")
        elif enabled:
            self.warnings.append("Redis enabled but VIXANA_REDIS_URL is missing; using local fallback.")

    def publish_message(self, message: MemoryMessage | dict[str, Any]) -> dict[str, Any]:
        payload = _message_payload(message, self.run_id)
        _assert_safe_payload(payload)
        key = self._inbox_key(payload["receiver"])
        if self._redis is not None:
            self._redis.rpush(key, json.dumps(payload, default=str))
            self._redis.expire(key, int(payload.get("ttl_seconds", 3600) or 3600))
        else:
            self._messages.setdefault(key, []).append(payload)
            self._persist_local()
        return payload

    def read_messages(self, receiver: str, *, limit: int = 50) -> list[dict[str, Any]]:
        key = self._inbox_key(receiver)
        if self._redis is not None:
            return [json.loads(raw) for raw in self._redis.lrange(key, max(0, -limit), -1)]
        return list(self._messages.get(key, [])[-limit:])

    def write_state(self, key: str, value: Any) -> None:
        _assert_safe_payload({key: value})
        if self._redis is not None:
            self._redis.hset(self._state_key(), key, json.dumps(value, default=str))
        else:
            self._state[key] = value
            self._persist_local()

    def read_state(self, key: str | None = None) -> Any:
        if self._redis is not None:
            if key is not None:
                raw = self._redis.hget(self._state_key(), key)
                return json.loads(raw) if raw else None
            return {field: json.loads(raw) for field, raw in self._redis.hgetall(self._state_key()).items()}
        if key is not None:
            return self._state.get(key)
        return dict(self._state)

    def acquire_stage_lock(self, stage_name: str, *, ttl_seconds: int = 900) -> bool:
        key = self._lock_key(stage_name)
        if self._redis is not None:
            return bool(self._redis.set(key, "1", nx=True, ex=ttl_seconds))
        if key in self._locks:
            return False
        self._locks.add(key)
        self._persist_local()
        return True

    def release_stage_lock(self, stage_name: str) -> None:
        key = self._lock_key(stage_name)
        if self._redis is not None:
            self._redis.delete(key)
        else:
            self._locks.discard(key)
            self._persist_local()

    def cache_get(self, key: str) -> Any:
        if self._redis is not None:
            raw = self._redis.get(self._cache_key(key))
            return json.loads(raw) if raw else None
        value = self._cache.get(key)
        if value is None:
            return None
        payload, expires_at = value
        if expires_at is not None and expires_at < time.time():
            self._cache.pop(key, None)
            return None
        return payload

    def cache_set(self, key: str, value: Any, *, ttl_seconds: int = 3600) -> None:
        _assert_safe_payload({key: value})
        if self._redis is not None:
            self._redis.set(self._cache_key(key), json.dumps(value, default=str), ex=ttl_seconds)
        else:
            self._cache[key] = (value, time.time() + ttl_seconds if ttl_seconds else None)
            self._persist_local()

    def snapshot(self) -> MemoryStateSnapshot:
        return MemoryStateSnapshot(
            run_id=self.run_id,
            backend=self.backend,
            state=self.read_state(),
            message_count=sum(len(items) for items in self._messages.values()) if self._redis is None else 0,
            cache_key_count=len(self._cache) if self._redis is None else 0,
            lock_count=len(self._locks) if self._redis is None else 0,
            warnings=list(self.warnings),
        )

    def _state_key(self) -> str:
        return f"vixana:{self.run_id}:state"

    def _inbox_key(self, receiver: str) -> str:
        return f"vixana:{self.run_id}:agent:{receiver}:inbox"

    def _cache_key(self, key: str) -> str:
        return f"vixana:{self.run_id}:cache:{key}"

    def _lock_key(self, stage_name: str) -> str:
        return f"vixana:{self.run_id}:locks:{stage_name}"

    def _persist_local(self) -> None:
        if self.fallback_dir is None:
            return
        self.fallback_dir.mkdir(parents=True, exist_ok=True)
        path = self.fallback_dir / "runtime_memory_bus_snapshot.json"
        path.write_text(json.dumps(self.snapshot().to_dict(), indent=2, default=str), encoding="utf-8")


FORBIDDEN_SUMMARY_KEYS = {
    "raw_rows",
    "rows",
    "raw_target_values",
    "target_values",
    "raw_predictions",
    "predictions",
    "row_level_probabilities",
    "api_key",
    "token",
    "password",
    "secret",
    "local_path",
    "absolute_path",
}


def _message_payload(message: MemoryMessage | dict[str, Any], run_id: str) -> dict[str, Any]:
    if isinstance(message, MemoryMessage):
        return message.to_dict()
    payload = dict(message)
    payload.setdefault("run_id", run_id)
    payload.setdefault("created_at", datetime.now(timezone.utc).isoformat())
    payload.setdefault("ttl_seconds", 3600)
    payload.setdefault("privacy_level", "safe_summary")
    payload.setdefault("artifact_refs", [])
    return payload


def _assert_safe_payload(payload: Any) -> None:
    text = json.dumps(payload, default=str).lower()
    for key in FORBIDDEN_SUMMARY_KEYS:
        if key in text:
            raise ValueError(f"Unsafe memory payload contains forbidden marker: {key}")

