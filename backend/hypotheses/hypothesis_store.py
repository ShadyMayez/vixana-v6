from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from .hypothesis_schema import MLHypothesis


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


class HypothesisStore:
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
                CREATE TABLE IF NOT EXISTS hypotheses (
                    run_id TEXT NOT NULL,
                    dataset_fingerprint TEXT NOT NULL,
                    hypothesis_id TEXT PRIMARY KEY,
                    parent_hypothesis_id TEXT,
                    cycle_index INTEGER NOT NULL,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    preprocessor TEXT NOT NULL,
                    cluster_id TEXT,
                    score_fast REAL,
                    score_deep REAL,
                    confidence REAL NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tournament_matches (
                    match_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    cycle_index INTEGER NOT NULL,
                    phase TEXT NOT NULL,
                    hypothesis_a TEXT NOT NULL,
                    hypothesis_b TEXT NOT NULL,
                    winner TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    elo_before_json TEXT NOT NULL,
                    elo_after_json TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meta_feedback (
                    run_id TEXT NOT NULL,
                    cycle_index INTEGER NOT NULL,
                    stage TEXT NOT NULL,
                    feedback_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def record_hypotheses(
        self,
        run_id: str,
        profile: dict[str, Any],
        stage: str,
        hypotheses: list[MLHypothesis],
    ) -> None:
        fingerprint = self.dataset_fingerprint(profile)
        with self._connect() as conn:
            for hypothesis in hypotheses:
                payload = hypothesis.model_dump(mode="json")
                conn.execute(
                    """
                    INSERT OR REPLACE INTO hypotheses (
                        run_id, dataset_fingerprint, hypothesis_id, parent_hypothesis_id,
                        cycle_index, stage, status, model_name, preprocessor, cluster_id,
                        score_fast, score_deep, confidence, payload_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                    """,
                    (
                        run_id,
                        fingerprint,
                        hypothesis.hypothesis_id,
                        hypothesis.parent_hypothesis_id,
                        hypothesis.cycle_index,
                        stage,
                        hypothesis.status,
                        hypothesis.pipeline_plan.model,
                        hypothesis.pipeline_plan.preprocessor,
                        hypothesis.cluster_id,
                        payload.get("scores", {}).get("fast_score"),
                        payload.get("scores", {}).get("deep_score"),
                        hypothesis.confidence,
                        json.dumps(payload, default=_json_default),
                    ),
                )

    def record_tournament_matches(
        self,
        run_id: str,
        cycle_index: int,
        phase: str,
        matches: list[dict[str, Any]],
    ) -> None:
        with self._connect() as conn:
            for match in matches:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO tournament_matches (
                        match_id, run_id, cycle_index, phase, hypothesis_a, hypothesis_b, winner,
                        reason, elo_before_json, elo_after_json, metrics_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                    """,
                    (
                        match["match_id"],
                        run_id,
                        cycle_index,
                        phase,
                        match["hypothesis_a"],
                        match["hypothesis_b"],
                        match["winner"],
                        match["reason"],
                        json.dumps(match.get("elo_before", {}), default=_json_default),
                        json.dumps(match.get("elo_after", {}), default=_json_default),
                        json.dumps(
                            {
                                "metric_a": match.get("metric_a"),
                                "metric_b": match.get("metric_b"),
                                "composite_a": match.get("composite_a"),
                                "composite_b": match.get("composite_b"),
                            },
                            default=_json_default,
                        ),
                    ),
                )

    def record_meta_feedback(self, run_id: str, cycle_index: int, stage: str, payload: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO meta_feedback (run_id, cycle_index, stage, feedback_json, created_at)
                VALUES (?, ?, ?, ?, datetime('now'))
                """,
                (run_id, cycle_index, stage, json.dumps(payload, default=_json_default)),
            )

    def write_run_artifact(self, run_dir: str | Path, filename: str, payload: dict[str, Any]) -> str:
        path = Path(run_dir) / filename
        path.write_text(json.dumps(payload, indent=2, default=_json_default), encoding="utf-8")
        return str(path)

    @staticmethod
    def dataset_fingerprint(profile: dict[str, Any]) -> str:
        base = {
            "n_rows": profile.get("n_rows"),
            "n_cols": profile.get("n_cols"),
            "task_type": profile.get("task_type"),
            "imbalance_ratio": profile.get("imbalance_ratio"),
            "datetime_cols": profile.get("datetime_cols", []),
            "high_cardinality_cols": profile.get("high_cardinality_cols", []),
        }
        return hashlib.sha256(json.dumps(base, sort_keys=True).encode("utf-8")).hexdigest()
