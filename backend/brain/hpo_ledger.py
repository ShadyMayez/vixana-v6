"""HPO Ledger — Append-only event log for V5 pipeline feedback.

Collects structured events from Stage 2 and Stage 3 and makes them
queryable by the ExperienceAgent so it can guide Stage 1 re-entry.

Event types:
  - plateau_detected     : S2 stuck ≥3 rounds; carries branch/model/score/gap
  - hpo_trial_result     : one Optuna trial; carries params/val_score/overfit
  - debate_vote          : Debate agent verdict; winning_preprocessing + reason
  - augmentation_delta   : SMOTE/ADASYN result; gain_or_harm per branch
  - judge_rejection      : JudgeAgent reject; leakage_type + bad_feature

All events are appended to a JSONL file under run_dir so that nothing
is ever lost. A Redis cache layer can be added on top later without
changing the interface.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_LEDGER_FILENAME = "hpo_ledger.jsonl"

# ─────────────────────────────────────────────────────────────────────
# Event type constants
# ─────────────────────────────────────────────────────────────────────
EVENT_PLATEAU = "plateau_detected"
EVENT_HPO_TRIAL = "hpo_trial_result"
EVENT_DEBATE_VOTE = "debate_vote"
EVENT_AUG_DELTA = "augmentation_delta"
EVENT_JUDGE_REJECT = "judge_rejection"


@dataclass
class LedgerEvent:
    """A single ledger entry."""
    event_type: str
    run_id: str
    timestamp: float = field(default_factory=time.time)
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "run_id": self.run_id,
            "timestamp": self.timestamp,
            **self.payload,
        }


class HPOLedger:
    """Append-only event log, one file per run_id."""

    def __init__(self, run_dir: str) -> None:
        self.run_dir = str(run_dir)
        self._path = os.path.join(self.run_dir, _LEDGER_FILENAME)
        self._cache: list[dict[str, Any]] = []  # in-memory mirror
        self._loaded = False

    # ─────────────────────────────────────────────────
    # Write API
    # ─────────────────────────────────────────────────

    def record(self, event_type: str, run_id: str, **payload: Any) -> None:
        """Append one event to the ledger."""
        event = LedgerEvent(event_type=event_type, run_id=run_id, payload=payload)
        entry = event.to_dict()
        self._cache.append(entry)
        try:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, default=str) + "\n")
        except OSError as exc:
            logger.warning("HPOLedger write failed: %s", exc)

    def record_plateau(
        self,
        run_id: str,
        branch: str,
        model: str,
        score: float,
        overfitting_gap: float,
        rounds_stuck: int,
    ) -> None:
        self.record(
            EVENT_PLATEAU,
            run_id,
            branch=branch,
            model=model,
            score=score,
            overfitting_gap=overfitting_gap,
            rounds_stuck=rounds_stuck,
        )

    def record_hpo_trial(
        self,
        run_id: str,
        model: str,
        branch: str,
        params: dict[str, Any],
        val_score: float,
        overfitting_gap: float,
        trial_number: int,
    ) -> None:
        self.record(
            EVENT_HPO_TRIAL,
            run_id,
            model=model,
            branch=branch,
            params=params,
            val_score=val_score,
            overfitting_gap=overfitting_gap,
            trial_number=trial_number,
        )

    def record_debate_vote(
        self,
        run_id: str,
        winning_preprocessing: str,
        reason: str,
        blocked_experiments: list[str],
    ) -> None:
        self.record(
            EVENT_DEBATE_VOTE,
            run_id,
            winning_preprocessing=winning_preprocessing,
            reason=reason,
            blocked_experiments=blocked_experiments,
        )

    def record_augmentation_delta(
        self,
        run_id: str,
        branch: str,
        balancing: str,
        score_with: float,
        score_without: float,
    ) -> None:
        delta = score_with - score_without
        self.record(
            EVENT_AUG_DELTA,
            run_id,
            branch=branch,
            balancing=balancing,
            score_with=score_with,
            score_without=score_without,
            delta=delta,
            helped=delta > 0.002,
            harmed=delta < -0.002,
        )

    def record_judge_rejection(
        self,
        run_id: str,
        model: str,
        branch: str,
        score: float,
        rejection_reasons: list[str],
        leakage_type: str = "",
        bad_features: list[str] | None = None,
    ) -> None:
        self.record(
            EVENT_JUDGE_REJECT,
            run_id,
            model=model,
            branch=branch,
            score=score,
            rejection_reasons=rejection_reasons,
            leakage_type=leakage_type,
            bad_features=bad_features or [],
        )

    # ─────────────────────────────────────────────────
    # Read API (used by ExperienceAgent)
    # ─────────────────────────────────────────────────

    def load(self) -> list[dict[str, Any]]:
        """Read all events from disk (cached after first load)."""
        if self._loaded:
            return list(self._cache)
        try:
            with open(self._path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            self._cache.append(json.loads(line))
                        except json.JSONDecodeError:
                            pass
        except FileNotFoundError:
            pass
        self._loaded = True
        return list(self._cache)

    def events_of_type(self, event_type: str) -> list[dict[str, Any]]:
        return [e for e in self.load() if e.get("event_type") == event_type]

    def failed_branches(self, min_occurrences: int = 2) -> set[str]:
        """Branches that plateaued ≥ min_occurrences times."""
        plateaus = self.events_of_type(EVENT_PLATEAU)
        counts: dict[str, int] = {}
        for ev in plateaus:
            b = str(ev.get("branch", ""))
            if b:
                counts[b] = counts.get(b, 0) + 1
        return {b for b, n in counts.items() if n >= min_occurrences}

    def harmful_balancing(self) -> set[str]:
        """Balancing strategies that consistently harmed scores."""
        deltas = self.events_of_type(EVENT_AUG_DELTA)
        harm: dict[str, list[float]] = {}
        for ev in deltas:
            bal = str(ev.get("balancing", ""))
            delta = float(ev.get("delta", 0.0))
            if bal:
                harm.setdefault(bal, []).append(delta)
        return {
            bal
            for bal, vals in harm.items()
            if sum(1 for v in vals if v < -0.002) > sum(1 for v in vals if v > 0.002)
        }

    def best_branch_for_model(self, model_name: str) -> str | None:
        """Return the preprocessing branch that gave highest score for this model."""
        trials = [
            e for e in self.events_of_type(EVENT_HPO_TRIAL)
            if e.get("model") == model_name and e.get("val_score", 0) > 0
        ]
        if not trials:
            return None
        best = max(trials, key=lambda e: float(e.get("val_score", 0)))
        return str(best.get("branch", "")) or None

    def rejected_features(self) -> set[str]:
        """Features flagged by JudgeAgent as leakage sources."""
        features: set[str] = set()
        for ev in self.events_of_type(EVENT_JUDGE_REJECT):
            for f in ev.get("bad_features", []):
                if f:
                    features.add(str(f))
        return features

    def debate_preferred_preprocessing(self) -> str | None:
        """Most recently voted winning preprocessing from DebateAgent."""
        votes = self.events_of_type(EVENT_DEBATE_VOTE)
        if not votes:
            return None
        latest = max(votes, key=lambda e: float(e.get("timestamp", 0)))
        return str(latest.get("winning_preprocessing", "")) or None

    def summary(self) -> dict[str, Any]:
        events = self.load()
        return {
            "total_events": len(events),
            "plateau_count": len(self.events_of_type(EVENT_PLATEAU)),
            "hpo_trial_count": len(self.events_of_type(EVENT_HPO_TRIAL)),
            "debate_vote_count": len(self.events_of_type(EVENT_DEBATE_VOTE)),
            "augmentation_delta_count": len(self.events_of_type(EVENT_AUG_DELTA)),
            "judge_rejection_count": len(self.events_of_type(EVENT_JUDGE_REJECT)),
            "failed_branches": list(self.failed_branches()),
            "harmful_balancing": list(self.harmful_balancing()),
        }
