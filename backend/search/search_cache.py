from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any


class SearchCache:
    def __init__(self, cache_dir: Path, *, ttl_seconds: int = 86400) -> None:
        self.cache_dir = cache_dir
        self.ttl_seconds = ttl_seconds
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def get(self, query: str) -> dict[str, Any] | None:
        path = self._path(query)
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        if float(payload.get("created_at", 0.0) or 0.0) + self.ttl_seconds < time.time():
            return None
        return payload.get("result")

    def set(self, query: str, result: dict[str, Any]) -> Path:
        path = self._path(query)
        path.write_text(json.dumps({"created_at": time.time(), "result": result}, indent=2, default=str), encoding="utf-8")
        return path

    def _path(self, query: str) -> Path:
        digest = hashlib.sha256(query.encode("utf-8")).hexdigest()[:20]
        return self.cache_dir / f"{digest}.json"

