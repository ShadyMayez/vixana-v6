"""Deterministic lexicographic finalist selection policy for V6 Mainline Core V1.

Frozen implementation of V6_CORE_V1_FINALIST_SELECTION_POLICY:
1. Evidence validity & completeness
2. Constraint compliance (leakage, OOM, timeout)
3. Primary development metric according to MetricDirection (FAVOR_HIGHER vs FAVOR_LOWER)
4. Exact canonical metric equality tie-break (CPU time, Wall time, Peak RSS; None sorts last)
5. Model complexity rank tie-break (LogisticRegression > HistGB > ExtraTrees > CatBoost)
6. Canonical candidate identity digest ascending (lexicographical string sort)

STRICT INVARIANTS:
- ZERO tolerance epsilon.
- ZERO fuzzy equivalence.
- ZERO operator discretion.
- Missing resource values remain None (never coerced to 0).
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from .contracts import MetricDirection, MetricSpec
from .v6_mainline_contracts import V6MainlineCandidateEvidence


CORE_V1_MODEL_COMPLEXITY_TIEBREAK_ORDER: tuple[str, ...] = (
    "logistic_regression",
    "hist_gradient_boosting",
    "extra_trees",
    "catboost",
)

SELECTION_POLICY_IDENTITY = "V6_CORE_V1_FINALIST_SELECTION_POLICY"


def _model_complexity_rank(learner_id: str) -> int:
    """Returns lower integer for simpler model families."""
    try:
        return CORE_V1_MODEL_COMPLEXITY_TIEBREAK_ORDER.index(learner_id)
    except ValueError:
        return len(CORE_V1_MODEL_COMPLEXITY_TIEBREAK_ORDER) + 1


def _resource_sort_key(value: float | int | None) -> tuple[int, float]:
    """Sort key for resource parsimony.

    Measured values (finite float/int) come first, sorted ascending.
    Missing values (None) sort last (least preferred).
    Never converts None to 0.
    """
    if value is None or not math.isfinite(float(value)):
        return (1, float("inf"))
    return (0, float(value))


def candidate_sort_key(
    candidate: V6MainlineCandidateEvidence,
) -> tuple[int, int, float, tuple[int, float], tuple[int, float], tuple[int, float], int, str]:
    """Generates the deterministic lexicographic comparison tuple for a candidate.

    All tuple components are designed such that a smaller tuple is STRICTLY BETTER:
    1. validity (0 = valid, 1 = invalid)
    2. metric value (inverted if FAVOR_HIGHER so smaller is better)
    3. cpu_seconds (measured ascending, None last)
    4. wall_seconds (measured ascending, None last)
    5. peak_rss_bytes (measured ascending, None last)
    6. model complexity rank (0 = logistic_regression .. 3 = catboost)
    7. canonical digest ascending (string comparison)
    """
    # 1. Validity gate
    validity_rank = 0 if candidate.is_valid else 1

    # 2. Primary metric
    if candidate.metric_value is None or not math.isfinite(candidate.metric_value):
        metric_rank = float("inf")
    else:
        if candidate.metric_direction is MetricDirection.FAVOR_HIGHER:
            # Negate so higher metric becomes smaller float (better)
            metric_rank = -float(candidate.metric_value)
        else:
            # FAVOR_LOWER: lower metric is better
            metric_rank = float(candidate.metric_value)

    # 3. Measured Resource Parsimony (None sorts last)
    cpu_key = _resource_sort_key(candidate.cpu_seconds)
    wall_key = _resource_sort_key(candidate.wall_seconds)
    rss_key = _resource_sort_key(candidate.peak_rss_bytes)

    # 4. Complexity rank
    complexity_rank = _model_complexity_rank(candidate.learner_id)

    # 5. Canonical digest ascending
    digest_key = candidate.digest

    return (
        validity_rank,
        0 if candidate.is_valid else 1,
        metric_rank,
        cpu_key,
        wall_key,
        rss_key,
        complexity_rank,
        digest_key,
    )


def rank_candidates(
    candidates: Sequence[V6MainlineCandidateEvidence],
    *,
    expected_metric: MetricSpec | None = None,
) -> tuple[V6MainlineCandidateEvidence, ...]:
    """Sorts candidates strictly according to V6_CORE_V1_FINALIST_SELECTION_POLICY.

    The first candidate in the returned tuple is the winning finalist.
    """
    if not candidates:
        raise ValueError("cannot rank an empty candidate pool")
    metric_id = expected_metric.metric_id if expected_metric else candidates[0].metric_id
    direction = expected_metric.direction if expected_metric else candidates[0].metric_direction
    if any(candidate.metric_id != metric_id or candidate.metric_direction is not direction
           for candidate in candidates):
        raise ValueError("candidate metric or direction differs from selection policy")
    return tuple(sorted(candidates, key=candidate_sort_key))


def select_finalist_candidate(
    candidates: Sequence[V6MainlineCandidateEvidence],
    *,
    expected_metric: MetricSpec | None = None,
) -> V6MainlineCandidateEvidence:
    """Selects the single winning finalist pipeline candidate.

    Raises ValueError if the candidate pool is empty or if all candidates are invalid.
    """
    ranked = rank_candidates(candidates, expected_metric=expected_metric)
    winner = ranked[0]
    if not winner.is_valid:
        raise ValueError(
            f"no valid candidates in pool; best candidate {winner.candidate_id} failed with: {winner.failure_reason}"
        )
    return winner
