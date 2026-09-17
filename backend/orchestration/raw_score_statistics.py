"""Shared raw-score statistics for stop predicates.

The running-best envelope is useful for reporting a best result, but it must never
provide either a trend signal or a noise estimate: it is monotone by construction.
"""
from __future__ import annotations

import math
from typing import Sequence


# Two-sided, normal-approximation 95% confidence interval.
NORMAL_95_CONFIDENCE_Z_SCORE = 1.96


def raw_half_difference(scores: Sequence[float]) -> float | None:
    """Return the later-half mean minus the earlier-half mean of raw scores."""
    raw = [float(score) for score in scores]
    split = len(raw) // 2
    if split == 0:
        return None
    return sum(raw[split:]) / len(raw[split:]) - sum(raw[:split]) / split


def raw_noise_mde(scores: Sequence[float], *, k_folds: int) -> float | None:
    """Return the corrected paired MDE of adjacent raw-score differences."""
    raw = [float(score) for score in scores]
    deltas = [later - earlier for earlier, later in zip(raw, raw[1:])]
    if len(deltas) < 2:
        return None
    from backend.accuracy.data_audit import paired_mde

    try:
        return float(paired_mde(deltas, k_folds=k_folds)["paired_mde"])
    except Exception:  # noqa: BLE001 - too little signal to compute an MDE
        return None


def normal_lower_confidence_bound(
    mean: float,
    dispersion: float | None,
) -> float | None:
    """Return the two-sided 95% normal lower bound, or ``None`` if undefined.

    This deliberately takes summary statistics because callers such as the
    selection policy persist fitness as a mean plus dispersion, not its raw
    score series.  ``None`` represents insufficient observations to measure
    dispersion.  A measured zero dispersion is valid and returns ``mean``.
    """
    if dispersion is None:
        return None
    numeric_mean = float(mean)
    numeric_dispersion = float(dispersion)
    if (
        not math.isfinite(numeric_mean)
        or not math.isfinite(numeric_dispersion)
        or numeric_dispersion < 0.0
    ):
        return None
    return numeric_mean - NORMAL_95_CONFIDENCE_Z_SCORE * numeric_dispersion
