from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


class MemoryRecorder:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    n_rows INTEGER,
                    n_cols INTEGER,
                    task_type TEXT,
                    imbalance_ratio REAL,
                    top_features_hash TEXT,
                    pipeline_json TEXT,
                    metric_value REAL,
                    timestamp TEXT,
                    notes TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sherlock_deductions (
                    run_id TEXT PRIMARY KEY,
                    dataset_fingerprint TEXT,
                    deduction_json TEXT,
                    summary TEXT,
                    timestamp TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS external_research_results (
                    run_id TEXT,
                    dataset_fingerprint TEXT,
                    query_plan_json TEXT,
                    synthesis_json TEXT,
                    timestamp TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS plateau_events (
                    run_id TEXT,
                    dataset_fingerprint TEXT,
                    event_json TEXT,
                    plateau_level TEXT,
                    timestamp TEXT
                )
                """
            )

    def record_run(
        self,
        profile: dict[str, Any],
        pipeline_config: dict[str, Any],
        metric: float,
        feature_names: list[str],
        run_id: str,
    ) -> None:
        feature_hash = hashlib.sha256("|".join(feature_names[:25]).encode("utf-8")).hexdigest()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO runs
                (id, n_rows, n_cols, task_type, imbalance_ratio, top_features_hash, pipeline_json, metric_value, timestamp, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), ?)
                """,
                (
                    run_id,
                    profile["n_rows"],
                    profile["n_cols"],
                    profile["task_type"],
                    profile["imbalance_ratio"],
                    feature_hash,
                    json.dumps(pipeline_config, default=_json_default),
                    metric,
                    pipeline_config.get("reason", ""),
                ),
            )

    def recall_similar(self, profile: dict[str, Any]) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, n_rows, n_cols, task_type, imbalance_ratio, pipeline_json, metric_value, timestamp
                FROM runs WHERE task_type = ?
                """,
                (profile["task_type"],),
            ).fetchall()
        ranked: list[tuple[float, float, dict[str, Any]]] = []
        for row in rows:
            distance = (
                abs(row[1] - profile["n_rows"]) / max(profile["n_rows"], 1)
                + abs(row[2] - profile["n_cols"]) / max(profile["n_cols"], 1)
                + abs(row[4] - profile["imbalance_ratio"]) / max(profile["imbalance_ratio"], 1.0)
            )
            metric_value = float(row[6] or 0.0)
            # Prefer useful memories. Shape alone can trap the swarm in repeated low-score loops.
            usefulness = metric_value - min(distance, 3.0) * 0.08
            ranked.append(
                (
                    -usefulness,
                    distance,
                    {
                        "run_id": row[0],
                        "n_rows": row[1],
                        "n_cols": row[2],
                        "task_type": row[3],
                        "imbalance_ratio": row[4],
                        "pipeline": json.loads(row[5]),
                        "metric_value": metric_value,
                        "similarity_distance": float(distance),
                        "memory_usefulness": float(usefulness),
                        "timestamp": row[7],
                    },
                )
            )
        ranked.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in ranked[:5]]

    def record_sherlock_deduction(self, run_id: str, profile: dict[str, Any], deduction: dict[str, Any]) -> None:
        fingerprint = self._dataset_fingerprint(profile)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sherlock_deductions
                (run_id, dataset_fingerprint, deduction_json, summary, timestamp)
                VALUES (?, ?, ?, ?, datetime('now'))
                """,
                (
                    run_id,
                    fingerprint,
                    json.dumps(deduction, default=_json_default),
                    deduction.get("sherlock_summary", ""),
                ),
            )

    def record_search_results(
        self,
        run_id: str,
        profile: dict[str, Any],
        query_plan: dict[str, Any],
        synthesis: dict[str, Any],
    ) -> None:
        fingerprint = self._dataset_fingerprint(profile)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO external_research_results
                (run_id, dataset_fingerprint, query_plan_json, synthesis_json, timestamp)
                VALUES (?, ?, ?, ?, datetime('now'))
                """,
                (
                    run_id,
                    fingerprint,
                    json.dumps(query_plan, default=_json_default),
                    json.dumps(synthesis, default=_json_default),
                ),
            )

    def record_plateau_event(self, run_id: str, profile: dict[str, Any], event: dict[str, Any]) -> None:
        fingerprint = self._dataset_fingerprint(profile)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO plateau_events
                (run_id, dataset_fingerprint, event_json, plateau_level, timestamp)
                VALUES (?, ?, ?, ?, datetime('now'))
                """,
                (
                    run_id,
                    fingerprint,
                    json.dumps(event, default=_json_default),
                    event.get("plateau_level", ""),
                ),
            )

    def _dataset_fingerprint(self, profile: dict[str, Any]) -> str:
        base = {
            "n_rows": profile.get("n_rows"),
            "n_cols": profile.get("n_cols"),
            "task_type": profile.get("task_type"),
            "imbalance_ratio": profile.get("imbalance_ratio"),
            "datetime_cols": profile.get("datetime_cols", []),
            "high_cardinality_cols": profile.get("high_cardinality_cols", []),
        }
        return hashlib.sha256(json.dumps(base, sort_keys=True).encode("utf-8")).hexdigest()
