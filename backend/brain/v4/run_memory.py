"""Run Memory — Experiment-aware memory system.

Stores experiment → result → analysis triples.
Recalls what worked on similar datasets.
Actually influences the StrategistAgent's plan (unlike the old system).
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any

from backend.brain.v4.experiment import ExperimentAnalysis, ExperimentResult

logger = logging.getLogger(__name__)


def _dataset_fingerprint(profile: dict[str, Any]) -> str:
    """Create a fingerprint for a dataset based on its shape and characteristics."""
    # Bucket values to increase match chance
    n_rows = int(profile.get("n_rows", 0) or 0)
    n_cols = int(profile.get("n_cols", 0) or 0)
    task = str(profile.get("task_type", ""))
    imbalance = float(profile.get("imbalance_ratio", 1.0) or 1.0)

    row_bucket = "tiny" if n_rows < 500 else "small" if n_rows < 5000 else "medium" if n_rows < 50000 else "large"
    col_bucket = "few" if n_cols < 10 else "moderate" if n_cols < 50 else "many"
    imb_bucket = "balanced" if imbalance < 3 else "moderate" if imbalance < 10 else "severe"

    key = f"{task}:{row_bucket}:{col_bucket}:{imb_bucket}"
    return hashlib.md5(key.encode()).hexdigest()[:16]


class RunMemory:
    """Stores and recalls experiment results for meta-learning."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is None:
            db_path = Path(__file__).resolve().parent.parent.parent / "data" / "v4_memory.db"
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        """Create the memory tables if they don't exist."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS experiment_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fingerprint TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    experiment_name TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    score REAL NOT NULL,
                    template_id TEXT DEFAULT '',
                    feature_strategy TEXT DEFAULT 'pass_through',
                    balancing TEXT DEFAULT 'none',
                    preprocessing TEXT DEFAULT 'auto',
                    preprocessing_branch TEXT DEFAULT '',
                    diagnosis TEXT DEFAULT '',
                    improvement_source TEXT DEFAULT '',
                    was_best BOOLEAN DEFAULT FALSE,
                    created_at REAL NOT NULL,
                    UNIQUE(run_id, experiment_name)
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_fingerprint
                ON experiment_memory(fingerprint)
            """)
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(experiment_memory)").fetchall()
            }
            if "template_id" not in columns:
                conn.execute("ALTER TABLE experiment_memory ADD COLUMN template_id TEXT DEFAULT ''")
            if "preprocessing_branch" not in columns:
                conn.execute("ALTER TABLE experiment_memory ADD COLUMN preprocessing_branch TEXT DEFAULT ''")

    def record(
        self,
        *,
        run_id: str,
        profile: dict[str, Any],
        result: ExperimentResult,
        analysis: ExperimentAnalysis | None = None,
        was_best: bool = False,
    ) -> None:
        """Store an experiment result for future recall."""
        fingerprint = _dataset_fingerprint(profile)

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """INSERT OR REPLACE INTO experiment_memory
                    (fingerprint, run_id, experiment_name, model_name, score,
                     template_id, feature_strategy, balancing, preprocessing, preprocessing_branch,
                     diagnosis, improvement_source,
                     was_best, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        fingerprint,
                        run_id,
                        result.experiment_name,
                        result.model_name,
                        result.score,
                        getattr(result, "template_id", "") or "",
                        getattr(result, "feature_strategy", "") or "",
                        getattr(result, "balancing", "") or "none",
                        getattr(result, "preprocessing", "") or "auto",
                        getattr(result, "preprocessing_branch", "") or "",
                        analysis.diagnosis if analysis else "",
                        analysis.improvement_source if analysis else "",
                        was_best,
                        time.time(),
                    ),
                )
        except Exception as exc:
            logger.warning("Failed to record experiment to memory: %s", exc)

    def recall_similar(
        self, profile: dict[str, Any], limit: int = 10
    ) -> list[dict[str, Any]]:
        """Recall experiments from similar datasets."""
        fingerprint = _dataset_fingerprint(profile)

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    """SELECT * FROM experiment_memory
                    WHERE fingerprint = ?
                    ORDER BY was_best DESC, score DESC
                    LIMIT ?""",
                    (fingerprint, limit),
                ).fetchall()

                return [dict(row) for row in rows]
        except Exception as exc:
            logger.warning("Failed to recall from memory: %s", exc)
            return []

    def recall_best_strategies(
        self, profile: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Recall only the winning strategies from similar datasets."""
        results = self.recall_similar(profile)
        return [r for r in results if r.get("was_best")]
