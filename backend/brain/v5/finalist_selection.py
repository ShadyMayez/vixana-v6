"""
V6 Deterministic Finalist Selection (Spec §C)
================================================
Pure function ``select_finalist()`` that replaces the agent-mediated
argmax currently used in V5Pipeline.run().

Design rules:
  1. Zero agent input — this function reads manifest thresholds and
     candidate metrics, nothing else.
  2. Multi-criteria filtering — practical delta, fold standard deviation,
     calibration error, resource budget.
  3. Total deterministic ordering with hash tiebreak — same inputs
     always produce the same winner.
  4. Returns None if no candidate passes all gates.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, asdict
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MetricResult:
    """Primary metric with per-fold detail."""
    name: str
    value: float
    fold_scores: tuple[float, ...]

    @property
    def fold_std(self) -> float:
        if len(self.fold_scores) < 2:
            return 0.0
        mean = sum(self.fold_scores) / len(self.fold_scores)
        sum_squared_deviations = sum((x - mean) ** 2 for x in self.fold_scores)
        return (sum_squared_deviations / (len(self.fold_scores) - 1)) ** 0.5


@dataclass(frozen=True)
class ResourceProfile:
    """Resource consumption summary for a trained candidate."""
    wall_seconds: float
    peak_vram_mb: float = 0.0


@dataclass(frozen=True)
class FinalistCandidate:
    """Typed input to select_finalist().  Built from raw pipeline results."""
    candidate_id: str
    candidate_hash: str              # SHA-256 of recipe + hyperparams
    primary_metric: MetricResult
    calibration_error: float         # ECE or 0.0 if regression
    resource_profile: ResourceProfile
    complexity_proxy: int            # param count or tree count
    stage5a_status: str              # "PASS", "DRIFT_DETECTED", etc.
    model_family: str = ""           # for logging/tiebreak

    @property
    def fold_std(self) -> float:
        return self.primary_metric.fold_std


@dataclass(frozen=True)
class FinalistSelectionOutcome:
    """Result of select_finalist()."""
    outcome: "FinalistSelectionStatus"
    winner_id: str | None
    winner_hash: str | None
    reason: str
    eligible_count: int
    total_count: int
    filter_report: list[dict[str, Any]]


class FinalistSelectionStatus(str, Enum):
    """Terminal result of deterministic finalist selection."""

    PROMOTED = "PROMOTED"
    NO_PROMOTION = "NO_PROMOTION"


def select_finalist(
    eligible: list[FinalistCandidate],
    *,
    min_practical_delta: float = 0.001,
    max_fold_std: float = 0.05,
    max_calibration_error: float = 0.10,
    resource_budget: dict[str, Any] | None = None,
    baseline_score: float = 0.5,
) -> FinalistSelectionOutcome:
    """Pure deterministic function.  Zero agent input.

    Filtering (in order — each is a hard gate):
      1. Stage 5a status must be "PASS"
      2. score - baseline >= min_practical_delta
      3. fold_std <= max_fold_std
      4. calibration_error <= max_calibration_error
      5. resource_budget (wall_seconds, vram) within limits

    Tiebreak ordering (5-level deterministic sort):
      L1: Primary metric (descending)
      L2: Fold standard deviation (ascending — more stable wins)
      L3: Calibration error (ascending — better calibrated wins)
      L4: Complexity proxy (ascending — simpler wins)
      L5: candidate_hash (ascending — deterministic hash tiebreak)

    Returns FinalistSelectionOutcome with winner_id or None.
    """
    if resource_budget is None:
        resource_budget = {"max_wall_seconds": 3600, "max_vram_mb": 4096}

    max_wall = float(resource_budget.get("max_wall_seconds", 3600))
    max_vram = float(resource_budget.get("max_vram_mb", 4096))

    filter_report: list[dict[str, Any]] = []
    surviving: list[FinalistCandidate] = []

    for c in eligible:
        reasons: list[str] = []

        # Gate 1: Stage 5a
        if c.stage5a_status != "PASS":
            reasons.append(f"stage5a_status={c.stage5a_status} (required: PASS)")

        # Gate 2: Practical delta
        delta = c.primary_metric.value - baseline_score
        if delta < min_practical_delta:
            reasons.append(
                f"delta={delta:.4f} < min_practical_delta={min_practical_delta}"
            )

        # Gate 3: Sample fold standard deviation (ddof=1)
        if c.fold_std > max_fold_std:
            reasons.append(
                f"fold_std={c.fold_std:.4f} > max={max_fold_std}"
            )

        # Gate 4: Calibration
        if c.calibration_error > max_calibration_error:
            reasons.append(
                f"calibration_error={c.calibration_error:.4f} > max={max_calibration_error}"
            )

        # Gate 5: Resource budget
        if c.resource_profile.wall_seconds > max_wall:
            reasons.append(
                f"wall_seconds={c.resource_profile.wall_seconds:.1f} > max={max_wall}"
            )
        if c.resource_profile.peak_vram_mb > max_vram:
            reasons.append(
                f"peak_vram_mb={c.resource_profile.peak_vram_mb:.1f} > max={max_vram}"
            )

        entry = {
            "candidate_id": c.candidate_id,
            "model_family": c.model_family,
            "score": c.primary_metric.value,
            "fold_std": c.fold_std,
            "calibration_error": c.calibration_error,
            "passed": len(reasons) == 0,
            "rejection_reasons": reasons,
        }
        filter_report.append(entry)

        if not reasons:
            surviving.append(c)

    if not surviving:
        logger.warning(
            "[select_finalist] No candidates survived filtering (%d total, 0 passed).",
            len(eligible),
        )
        return FinalistSelectionOutcome(
            outcome=FinalistSelectionStatus.NO_PROMOTION,
            winner_id=None,
            winner_hash=None,
            reason="No candidates passed all governance gates.",
            eligible_count=0,
            total_count=len(eligible),
            filter_report=filter_report,
        )

    # 5-level deterministic sort
    # Sort key: (-score, +fold_std, +cal_error, +complexity, +hash)
    surviving.sort(
        key=lambda c: (
            -c.primary_metric.value,       # L1: best score first
            c.fold_std,                    # L2: lowest fold std first
            c.calibration_error,           # L3: lowest cal error first
            c.complexity_proxy,            # L4: simplest first
            c.candidate_hash,              # L5: deterministic tiebreak
        )
    )

    winner = surviving[0]

    logger.info(
        "[select_finalist] Winner: %s (%s) — score=%.4f, fold_std=%.4f, "
        "cal_error=%.4f, complexity=%d  (%d/%d candidates passed gates)",
        winner.candidate_id,
        winner.model_family,
        winner.primary_metric.value,
        winner.fold_std,
        winner.calibration_error,
        winner.complexity_proxy,
        len(surviving),
        len(eligible),
    )

    return FinalistSelectionOutcome(
        outcome=FinalistSelectionStatus.PROMOTED,
        winner_id=winner.candidate_id,
        winner_hash=winner.candidate_hash,
        reason=(
            f"Selected {winner.candidate_id} ({winner.model_family}): "
            f"score={winner.primary_metric.value:.4f}, "
            f"fold_std={winner.fold_std:.4f}, "
            f"cal_error={winner.calibration_error:.4f}"
        ),
        eligible_count=len(surviving),
        total_count=len(eligible),
        filter_report=filter_report,
    )


def build_finalist_candidate(
    result: dict[str, Any],
    candidate_index: int,
    stage5a_status: str = "PASS",
) -> FinalistCandidate:
    """Convert a raw pipeline result dict to a typed FinalistCandidate.

    This is a convenience bridge between the existing V5 pipeline output
    format (dicts with val_score, fold_scores, params, etc.) and the
    typed FinalistCandidate that select_finalist() expects.
    """
    # Compute candidate hash from model + params
    hash_payload = json.dumps({
        "model": str(result.get("model", "")),
        "params": result.get("params", {}),
        "feature_plan": result.get("feature_plan", {}),
    }, sort_keys=True, default=str)
    candidate_hash = hashlib.sha256(hash_payload.encode("utf-8")).hexdigest()

    fold_scores = tuple(result.get("fold_scores", []))
    val_score = float(result.get("val_score", 0.0))

    # Estimate complexity proxy
    params = result.get("params", {})
    complexity = (
        params.get("n_estimators", 0)
        or params.get("num_leaves", 0)
        or params.get("iterations", 0)
        or 1
    )

    return FinalistCandidate(
        candidate_id=f"candidate_{candidate_index}",
        candidate_hash=candidate_hash,
        primary_metric=MetricResult(
            name=str(result.get("metric_name", "balanced_accuracy")),
            value=val_score,
            fold_scores=fold_scores,
        ),
        calibration_error=float(result.get("calibration_error", 0.0)),
        resource_profile=ResourceProfile(
            wall_seconds=float(result.get("wall_seconds", 0.0)),
            peak_vram_mb=float(result.get("peak_vram_mb", 0.0)),
        ),
        complexity_proxy=int(complexity),
        stage5a_status=stage5a_status,
        model_family=str(result.get("model", "unknown")),
    )
