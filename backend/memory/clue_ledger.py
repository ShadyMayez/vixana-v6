from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


DELTA_RULES: tuple[tuple[str, float], ...] = (
    ("negative", -0.005),
    ("neutral", 0.003),
    ("small", 0.01),
    ("useful", 0.03),
    ("strong", 0.07),
)


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


@dataclass
class ClueLedgerEvent:
    experiment_id: str
    stage: str
    change_type: str
    change_name: str
    change_description: str
    previous_score: float
    new_score: float
    delta: float
    delta_level: str
    confidence: float
    risk_flags: list[str] = field(default_factory=list)
    why_it_may_have_worked: str = ""
    next_deeper_questions: list[str] = field(default_factory=list)
    follow_up_experiments: list[dict[str, Any]] = field(default_factory=list)
    keep: bool = True
    deepen: bool = False
    avoid: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ClueLedger:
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
                CREATE TABLE IF NOT EXISTS clue_ledger_events (
                    id INTEGER PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    dataset_fingerprint TEXT NOT NULL,
                    experiment_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    change_type TEXT NOT NULL,
                    change_name TEXT NOT NULL,
                    change_description TEXT NOT NULL,
                    previous_score REAL NOT NULL,
                    new_score REAL NOT NULL,
                    delta REAL NOT NULL,
                    delta_level TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    risk_flags_json TEXT NOT NULL,
                    why_it_may_have_worked TEXT NOT NULL,
                    next_deeper_questions_json TEXT NOT NULL,
                    follow_up_experiments_json TEXT NOT NULL,
                    keep_flag INTEGER NOT NULL,
                    deepen_flag INTEGER NOT NULL,
                    avoid_flag INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    @staticmethod
    def classify_delta(delta: float) -> str:
        if delta < -0.005:
            return "negative"
        if delta < 0.003:
            return "neutral"
        if delta < 0.01:
            return "small"
        if delta < 0.03:
            return "useful"
        if delta < 0.07:
            return "strong"
        return "breakthrough"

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

    def build_event(
        self,
        *,
        experiment_id: str,
        stage: str,
        change_type: str,
        change_name: str,
        change_description: str,
        previous_score: float,
        new_score: float,
        confidence: float = 0.7,
        risk_flags: list[str] | None = None,
        why_it_may_have_worked: str = "",
        next_deeper_questions: list[str] | None = None,
        follow_up_experiments: list[dict[str, Any]] | None = None,
    ) -> ClueLedgerEvent:
        delta = float(new_score - previous_score)
        delta_level = self.classify_delta(delta)
        deepen = delta_level in {"useful", "strong", "breakthrough"}
        avoid = delta_level == "negative"
        keep = delta_level != "negative"
        return ClueLedgerEvent(
            experiment_id=experiment_id,
            stage=stage,
            change_type=change_type,
            change_name=change_name,
            change_description=change_description,
            previous_score=float(previous_score),
            new_score=float(new_score),
            delta=delta,
            delta_level=delta_level,
            confidence=float(confidence),
            risk_flags=list(risk_flags or []),
            why_it_may_have_worked=why_it_may_have_worked,
            next_deeper_questions=list(next_deeper_questions or []),
            follow_up_experiments=list(follow_up_experiments or []),
            keep=keep,
            deepen=deepen,
            avoid=avoid,
        )

    def record(self, run_id: str, profile: dict[str, Any], event: ClueLedgerEvent) -> None:
        fingerprint = self.dataset_fingerprint(profile)
        payload = event.to_dict()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO clue_ledger_events (
                    run_id, dataset_fingerprint, experiment_id, stage, change_type,
                    change_name, change_description, previous_score, new_score,
                    delta, delta_level, confidence, risk_flags_json,
                    why_it_may_have_worked, next_deeper_questions_json,
                    follow_up_experiments_json, keep_flag, deepen_flag, avoid_flag,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                """,
                (
                    run_id,
                    fingerprint,
                    payload["experiment_id"],
                    payload["stage"],
                    payload["change_type"],
                    payload["change_name"],
                    payload["change_description"],
                    payload["previous_score"],
                    payload["new_score"],
                    payload["delta"],
                    payload["delta_level"],
                    payload["confidence"],
                    json.dumps(payload["risk_flags"], default=_json_default),
                    payload["why_it_may_have_worked"],
                    json.dumps(payload["next_deeper_questions"], default=_json_default),
                    json.dumps(payload["follow_up_experiments"], default=_json_default),
                    int(payload["keep"]),
                    int(payload["deepen"]),
                    int(payload["avoid"]),
                ),
            )

    def summarize(self, events: list[dict[str, Any]]) -> dict[str, Any]:
        if not events:
            return {
                "count": 0,
                "strongest_positive": None,
                "strongest_negative": None,
                "current_clue": None,
                "preview": [],
            }
        strongest_positive = max(events, key=lambda item: float(item.get("delta", float("-inf"))))
        strongest_negative = min(events, key=lambda item: float(item.get("delta", float("inf"))))
        prioritized = [
            item
            for item in events
            if item.get("delta_level") in {"useful", "strong", "breakthrough"} and item.get("deepen")
        ]
        current_clue = max(prioritized, key=lambda item: float(item.get("delta", 0.0)), default=strongest_positive)
        preview = [
            {
                "experiment_id": item.get("experiment_id"),
                "stage": item.get("stage"),
                "change_name": item.get("change_name"),
                "previous_score": item.get("previous_score"),
                "new_score": item.get("new_score"),
                "delta": item.get("delta"),
                "delta_level": item.get("delta_level"),
                "keep": item.get("keep"),
                "deepen": item.get("deepen"),
                "avoid": item.get("avoid"),
            }
            for item in events[-8:]
        ]
        return {
            "count": len(events),
            "strongest_positive": strongest_positive,
            "strongest_negative": strongest_negative,
            "current_clue": current_clue,
            "preview": preview,
        }
