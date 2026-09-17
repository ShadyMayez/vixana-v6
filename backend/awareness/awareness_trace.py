from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .awareness_sanitizer import sanitize_awareness_value


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AwarenessTrace:
    def __init__(self, output_dir: str | Path) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.output_dir / "awareness_trace.jsonl"

    def write(self, event: str, run_id: str, payload: dict[str, Any] | None = None) -> Path:
        record = {
            "event": event,
            "run_id": run_id,
            "timestamp": utc_now_iso(),
            "payload": sanitize_awareness_value(payload or {}),
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True))
            handle.write("\n")
        return self.path
