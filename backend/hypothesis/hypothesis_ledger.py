"""
HypothesisLedger — Persistent memory of all hypotheses across loop iterations.

Every stage reads the full ledger before starting.
Every stage writes its new hypothesis to the ledger after finishing.
This is what gives V5 real memory between loops.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from backend.hypothesis.hypothesis import DataHypothesis

logger = logging.getLogger(__name__)


class DataSummary:
    """Helper for dataset summary calculations and statistical fingerprinting."""

    @staticmethod
    def fingerprint(data_summary: dict[str, Any] | Any) -> tuple[str, str, str, float, float]:
        """
        Computes a 5-tuple statistical fingerprint of the dataset:
        (task_type, n_rows_bucket, n_cols_bucket, max_skewness, min_class_ratio)

        * n_rows_bucket: "small" (<1000), "medium" (<10000), "large" (>=10000)
        * n_cols_bucket: "low" (<15), "medium" (<50), "high" (>=50)
        * Round max_skewness to 1 decimal place, min_class_ratio to 2 decimal places.
        """
        if isinstance(data_summary, dict):
            summary = data_summary
        elif hasattr(data_summary, "to_dict"):
            summary = data_summary.to_dict()
        elif hasattr(data_summary, "__dict__"):
            summary = data_summary.__dict__
        else:
            summary = {}

        task_type = str(summary.get("task_type", "unknown"))
        n_rows = int(summary.get("n_rows", 0))
        n_cols = int(summary.get("n_cols", 0))

        max_skew = float(summary.get("max_feature_skew", summary.get("max_skewness", 0.0)))
        min_ratio = float(summary.get("min_class_ratio", summary.get("imbalance_ratio", 1.0)))

        if n_rows < 1000:
            n_rows_bucket = "small"
        elif n_rows < 10000:
            n_rows_bucket = "medium"
        else:
            n_rows_bucket = "large"

        if n_cols < 15:
            n_cols_bucket = "low"
        elif n_cols < 50:
            n_cols_bucket = "medium"
        else:
            n_cols_bucket = "high"

        return (
            task_type,
            n_rows_bucket,
            n_cols_bucket,
            round(max_skew, 1),
            round(min_ratio, 2),
        )


class HypothesisLedger:
    """
    Persistent memory of all hypotheses across all loop iterations.
    Every stage reads the full ledger before starting.
    Every stage writes its new hypothesis to the ledger after finishing.
    """

    def __init__(self, run_dir: str) -> None:
        self.path = Path(run_dir) / "hypothesis_ledger.json"
        self.hypotheses: list[DataHypothesis] = []
        # Tracks each Iterative Browser Feature Research round result
        # so the Supervisor never repeats a round blindly across restarts.
        self.feature_research_rounds: list[dict[str, Any]] = []
        if self.path.exists():
            self._load()

    def _load(self) -> None:
        """Load hypotheses and feature research rounds from disk."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            # Support both old (list-only) and new (dict with keys) formats
            if isinstance(data, list):
                hypothesis_data = data
                rounds_data: list[dict[str, Any]] = []
            else:
                hypothesis_data = data.get("hypotheses", [])
                rounds_data = data.get("feature_research_rounds", [])
            fields = DataHypothesis.__dataclass_fields__
            self.hypotheses = []
            for h in hypothesis_data:
                filtered = {k: v for k, v in h.items() if k in fields}
                if "schema_version" not in filtered:
                    filtered["schema_version"] = "1.0"
                self.hypotheses.append(DataHypothesis(**filtered))
            self.feature_research_rounds = [r for r in rounds_data if isinstance(r, dict)]
            logger.info(
                "HypothesisLedger loaded %d hypotheses and %d feature research rounds from %s",
                len(self.hypotheses),
                len(self.feature_research_rounds),
                self.path,
            )
        except Exception as exc:
            logger.warning("HypothesisLedger failed to load from %s: %s", self.path, exc)
            self.hypotheses = []
            self.feature_research_rounds = []

    def _save(self) -> None:
        """Persist hypotheses and feature research rounds to disk."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "hypotheses": [h.__dict__ for h in self.hypotheses],
                "feature_research_rounds": self.feature_research_rounds,
            }
            self.path.write_text(
                json.dumps(payload, indent=2, default=str),
                encoding="utf-8",
            )
        except Exception as exc:
            logger.warning("HypothesisLedger failed to save to %s: %s", self.path, exc)

    def add(self, hypo: DataHypothesis) -> None:
        """Add a new hypothesis and persist."""
        self.hypotheses.append(hypo)
        self._save()
        logger.info(
            "HypothesisLedger added hypothesis %s (iter=%d, by=%s, for=%s)",
            hypo.hypothesis_id,
            hypo.iteration,
            hypo.created_by,
            hypo.target_for,
        )

    def add_feature_research_round(self, round_result: dict[str, Any]) -> None:
        """
        Persist a single browser research round result from the
        IterativeFeatureResearchOrchestrator.

        The round_result dict must contain at minimum:
            "round"          (int)   — round index (1-indexed)
            "query_strategy" (str)   — e.g. "standard", "interactions"
            "search_query"   (str)   — exact query sent to browser
            "oof_gain"       (float) — OOF accuracy delta vs baseline
            "accepted"       (bool)  — whether the Supervisor accepted the batch
            "supervisor_action" (str) — "accept"|"research_deeper"|"accept_best"
        """
        if not isinstance(round_result, dict):
            logger.warning("[HypothesisLedger] add_feature_research_round: expected dict, got %s", type(round_result))
            return
        self.feature_research_rounds.append(round_result)
        self._save()
        logger.info(
            "HypothesisLedger added feature research round %d "
            "(strategy=%s, gain=%+.4f, action=%s).",
            round_result.get("round", -1),
            round_result.get("query_strategy", "unknown"),
            float(round_result.get("oof_gain", 0.0)),
            round_result.get("supervisor_action", "unknown"),
        )

    def latest(self) -> DataHypothesis | None:
        """Return the most recent hypothesis, or None if empty."""
        return self.hypotheses[-1] if self.hypotheses else None

    def latest_for(self, target: str) -> DataHypothesis | None:
        """Return the most recent hypothesis targeting a specific stage."""
        candidates = [h for h in self.hypotheses if h.target_for == target]
        return candidates[-1] if candidates else None

    def all_failures(self) -> list[dict[str, Any]]:
        """All previous attempts across all hypotheses — so no stage repeats a failure."""
        seen = set()
        attempts: list[dict[str, Any]] = []
        for h in self.hypotheses:
            for att in h.previous_attempts:
                if isinstance(att, dict):
                    key = (att.get("iteration"), str(att.get("model")), round(float(att.get("score", 0.0) or 0.0), 4))
                    if key not in seen:
                        seen.add(key)
                        attempts.append(att)
        return attempts

    def iteration_count(self) -> int:
        """Return the highest iteration number seen."""
        return max((h.iteration for h in self.hypotheses), default=0)

    def summary_for_agent(self) -> str:
        """Full readable summary — injected into every agent prompt."""
        if not self.hypotheses:
            return "No previous hypotheses. This is iteration 1."
        lines = [f"Iteration history ({len(self.hypotheses)} hypotheses):"]
        for h in self.hypotheses:
            lines.append(f"  - {h.summarise()}")
        return "\n".join(lines)

    def query_similar_runs(
        self,
        current_fingerprint: tuple | dict[str, Any] | DataHypothesis,
        threshold: float = 0.8,
        history: list[Any] | None = None,
    ) -> list[dict[str, Any]]:
        """
        Searches persisted ledger entries / historical runs for matching fingerprints
        using a weighted similarity score:
          +0.4 for exact task_type match
          +0.2 for exact n_rows_bucket match
          +0.2 for exact n_cols_bucket match
          +0.1 if abs(hist_skew - current_skew) <= 0.5
          +0.1 if abs(hist_class_ratio - current_class_ratio) <= 0.05

        Returns a list of matching historical run summaries if score >= threshold.
        """
        if not isinstance(current_fingerprint, tuple) or len(current_fingerprint) != 5:
            curr_fp = DataSummary.fingerprint(current_fingerprint)
        else:
            curr_fp = current_fingerprint

        curr_task, curr_rows_b, curr_cols_b, curr_skew, curr_ratio = curr_fp

        candidates = history if history is not None else self.hypotheses
        similar_runs: list[dict[str, Any]] = []

        for item in candidates:
            if isinstance(item, dict):
                run_dict = item
                if "fingerprint" in run_dict and isinstance(run_dict["fingerprint"], (tuple, list)):
                    hist_fp = tuple(run_dict["fingerprint"])
                else:
                    data_sum = run_dict.get("data_summary", run_dict)
                    hist_fp = DataSummary.fingerprint(data_sum)
            elif isinstance(item, DataHypothesis):
                run_dict = item.to_dict()
                hist_fp = DataSummary.fingerprint(item.data_summary)
            else:
                continue

            if not hist_fp or len(hist_fp) != 5:
                continue

            score = 0.0
            if hist_fp[0] == curr_task:
                score += 0.4
            if hist_fp[1] == curr_rows_b:
                score += 0.2
            if hist_fp[2] == curr_cols_b:
                score += 0.2
            if abs(float(hist_fp[3]) - float(curr_skew)) <= 0.5 + 1e-9:
                score += 0.1
            if abs(float(hist_fp[4]) - float(curr_ratio)) <= 0.05 + 1e-9:
                score += 0.1

            if score >= threshold:
                matched_run = dict(run_dict)
                matched_run["similarity_score"] = round(score, 2)
                matched_run["fingerprint"] = hist_fp
                similar_runs.append(matched_run)

        return similar_runs

