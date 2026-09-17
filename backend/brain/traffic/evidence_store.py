from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .common import append_jsonl, safe_json_value, utc_now_iso, write_json


class EvidenceStore:
    """Safe local evidence store for traffic decisions and candidate metadata."""

    def __init__(self, run_id: str, run_dir: Path) -> None:
        self.run_id = run_id
        self.run_dir = run_dir
        self.jsonl_path = run_dir / "traffic_evidence.jsonl"
        self.duckdb_path = run_dir / "traffic_evidence.duckdb"
        self.summary_path = run_dir / "traffic_evidence_summary.json"
        self._duckdb_available = self._check_duckdb()
        self._event_count = 0
        if self._duckdb_available:
            self._init_duckdb()

    @property
    def available_backend(self) -> str:
        return "duckdb" if self._duckdb_available else "jsonl"

    def record_event(self, event: str, **payload: Any) -> None:
        safe_payload = {
            "run_id": self.run_id,
            "event": event,
            "timestamp": utc_now_iso(),
            "payload": self._redact(payload),
        }
        append_jsonl(self.jsonl_path, safe_payload)
        self._event_count += 1
        if self._duckdb_available:
            try:
                import duckdb

                with duckdb.connect(str(self.duckdb_path)) as conn:
                    conn.execute(
                        "insert into traffic_events values (?, ?, ?, ?)",
                        [
                            safe_payload["run_id"],
                            safe_payload["event"],
                            safe_payload["timestamp"],
                            json.dumps(safe_json_value(safe_payload["payload"]), sort_keys=True),
                        ],
                    )
            except Exception:
                self._duckdb_available = False
        write_json(self.summary_path, self.query_run())

    def query_run(self, run_id: str | None = None) -> dict[str, Any]:
        return {
            "run_id": run_id or self.run_id,
            "backend": self.available_backend,
            "event_count": self._event_count,
            "jsonl_path": str(self.jsonl_path),
            "duckdb_path": str(self.duckdb_path) if self._duckdb_available else "",
            "safe_metadata_only": True,
            "raw_rows_stored": False,
            "raw_targets_stored": False,
        }

    def _check_duckdb(self) -> bool:
        try:
            import duckdb  # noqa: F401
        except Exception:
            return False
        return True

    def _init_duckdb(self) -> None:
        try:
            import duckdb

            with duckdb.connect(str(self.duckdb_path)) as conn:
                conn.execute(
                    "create table if not exists traffic_events (run_id varchar, event varchar, timestamp varchar, payload_json varchar)"
                )
        except Exception:
            self._duckdb_available = False

    def _redact(self, payload: dict[str, Any]) -> dict[str, Any]:
        blocked = {"dataframe", "raw_df", "rows", "targets", "predictions", "y_true", "y_pred"}
        redacted: dict[str, Any] = {}
        for key, value in payload.items():
            key_text = str(key)
            if key_text in blocked:
                redacted[key_text] = "[redacted]"
            elif "path" in key_text.lower():
                redacted[key_text] = str(value).split("/")[-1] if value else ""
            else:
                redacted[key_text] = safe_json_value(value)
        return redacted

