"""Development-only, outcome-blind inference for the Phase-3A static portfolio."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
from typing import Mapping, Sequence

import pandas as pd

POLICY_VERSION = "PHASE3C_R4_DIVERSITY_STATIC_V1"
TASKS = ("BINARY", "MULTICLASS", "REGRESSION")
ROOT = Path(__file__).resolve().parents[1]


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class CompiledPortfolio:
    task: str
    candidate_order: tuple[str, ...]
    candidate_universe_sha256: str
    training_family_ids_sha256: str
    training_evidence_sha256: str
    candidate_runtime_medians: Mapping[str, float]
    policy_version: str = POLICY_VERSION

    def shortlist(self, *, k: int, budget_seconds: float,
                  applicable_candidate_ids: Sequence[str] | None = None) -> dict:
        if not isinstance(k, int) or isinstance(k, bool) or k < 1:
            raise ValueError("K must be a positive integer")
        if not math.isfinite(budget_seconds) or budget_seconds <= 0:
            raise ValueError("Budget must be positive and finite")
        allowed = set(self.candidate_order) if applicable_candidate_ids is None else set(applicable_candidate_ids)
        if not allowed.issubset(self.candidate_order):
            raise ValueError("Applicability list contains an unsealed candidate")
        order = [cid for cid in self.candidate_order if cid in allowed]
        selected, planned = [], 0.0
        for cid in order:
            estimate = self.candidate_runtime_medians[cid]
            if planned + estimate <= budget_seconds and len(selected) < k:
                selected.append(cid)
                planned += estimate
        return {"task": self.task, "candidate_ids": selected,
                "policy_version": self.policy_version,
                "candidate_universe_sha256": self.candidate_universe_sha256,
                "training_family_ids_sha256": self.training_family_ids_sha256,
                "training_evidence_sha256": self.training_evidence_sha256,
                "budget_seconds": budget_seconds, "planned_seconds": planned,
                "k": k, "status": "READY" if selected else "NO_AFFORDABLE_APPLICABLE_CANDIDATE",
                "applicable_count": len(order)}

    def next_after_attempts(self, *, attempted: Sequence[tuple[str, str, float]],
                            budget_seconds: float, k: int,
                            applicable_candidate_ids: Sequence[str] | None = None) -> str | None:
        """Status-only continuation; never accepts scores or evaluation labels."""
        if not isinstance(k, int) or isinstance(k, bool) or k < 1 or not math.isfinite(budget_seconds) or budget_seconds <= 0:
            raise ValueError("Invalid execution budget or K")
        seen = set()
        elapsed = 0.0
        for cid, status, seconds in attempted:
            if cid not in self.candidate_order or cid in seen or status not in {"COMPLETED", "FAILED", "TIMEOUT", "CENSORED"} or not math.isfinite(seconds) or seconds < 0:
                raise ValueError("Invalid status-only execution receipt")
            seen.add(cid)
            elapsed += seconds
        if len(seen) >= k or elapsed >= budget_seconds:
            return None
        allowed = set(self.candidate_order) if applicable_candidate_ids is None else set(applicable_candidate_ids)
        if not allowed.issubset(self.candidate_order):
            raise ValueError("Applicability list contains an unsealed candidate")
        for cid in self.candidate_order:
            if cid not in seen and cid in allowed and self.candidate_runtime_medians[cid] <= budget_seconds - elapsed:
                return cid
        return None


def compile_portfolio(task: str, candidate_configs: Sequence[dict],
                      training_rows: pd.DataFrame, training_family_ids: Sequence[str],
                      candidate_universe_sha256: str, *, strict_seal: bool = True) -> CompiledPortfolio:
    """Compile from training-family outcomes only; inference uses the frozen order."""
    if task not in TASKS or not candidate_universe_sha256:
        raise ValueError("Unknown task or missing universe digest")
    if strict_seal:
        name = ("PHASE1_FINAL_SUPERVISED_REGRESSION_UNIVERSE.json" if task == "REGRESSION"
                else "PHASE1_FINAL_SUPERVISED_CLASSIFICATION_UNIVERSE.json")
        raw = (ROOT / "artifacts/modeling_dataset_v2/phase1" / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != candidate_universe_sha256 or json.loads(raw)["candidate_configs"] != list(candidate_configs):
            raise ValueError("Candidate configs do not match the sealed task universe")
    ids = [x["candidate_id"] for x in candidate_configs]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("Candidate universe is empty or duplicated")
    if any(not x.get("validated") or task not in x.get("applicable_tasks", ()) for x in candidate_configs):
        raise ValueError("Candidate is not legally precompiled for this task")
    required = {"family_id", "task_type", "candidate_id", "status", "canonical_loss", "runtime_seconds"}
    if not required.issubset(training_rows.columns):
        raise ValueError("Missing training evidence columns")
    families = set(training_family_ids)
    if not families or len(families) != len(training_family_ids):
        raise ValueError("Training family identities are missing or duplicated")
    if not set(training_rows.family_id).issubset(families) or not set(training_rows.candidate_id).issubset(ids) or set(training_rows.task_type) != {task}:
        raise ValueError("Evidence crosses the declared task or training-family boundary")
    if training_rows.duplicated(["family_id", "candidate_id"]).any():
        raise ValueError("Duplicate candidate outcome")
    good = training_rows[training_rows.status == "COMPLETED"].copy()
    good["rank"] = good.groupby("family_id").canonical_loss.rank(method="average", ascending=True)
    count = good.groupby("family_id").candidate_id.transform("count")
    good["rank_pct"] = (good["rank"] - 1) / (count - 1).clip(lower=1)
    task_score = good.groupby("candidate_id").rank_pct.mean().to_dict()
    ordered = sorted(ids, key=lambda cid: (task_score.get(cid, math.inf), cid))
    by_id = {x["candidate_id"]: x for x in candidate_configs}
    first, rest, seen = [], [], set()
    for cid in ordered:
        learner = by_id[cid]["learner_id"]
        (first if learner not in seen else rest).append(cid)
        seen.add(learner)
    runtime = training_rows.groupby("candidate_id").runtime_seconds.median().to_dict()
    positive = [float(v) for v in runtime.values() if pd.notna(v) and math.isfinite(float(v)) and float(v) > 0]
    fallback = float(pd.Series(positive).median()) if positive else 300.0
    medians = {cid: float(runtime[cid]) if cid in runtime and pd.notna(runtime[cid]) and math.isfinite(float(runtime[cid])) and float(runtime[cid]) > 0 else fallback for cid in ids}
    evidence = training_rows[list(sorted(required))].sort_values(["family_id", "candidate_id"]).copy()
    evidence = evidence.astype(object).where(pd.notna(evidence), None)
    return CompiledPortfolio(task, tuple(first + rest), candidate_universe_sha256,
                             digest(sorted(families)), digest(evidence.to_dict("records")), medians)
