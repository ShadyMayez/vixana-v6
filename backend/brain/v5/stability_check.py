"""
V6 Stability Check (Spec §A — S_STABILITY_CHECK)
===================================================
Measures fold-assignment sensitivity for shortlisted candidates.

Runs each candidate under N alternate fold-assignment seeds (same search
rows, different fold partitions) to quantify how much the candidate's
OOF score depends on the specific fold assignment used during search.

A stable candidate should produce similar scores across different fold seeds.
An unstable candidate may have gotten lucky with a favorable split.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StabilityResult:
    """Summary of a candidate's fold-assignment sensitivity."""
    mean_score: float
    std_score: float
    n_seeds: int
    scores_by_seed: dict[int, float]
    original_score: float

    @property
    def is_stable(self) -> bool:
        """Check if std is within typical acceptance (5%)."""
        return self.std_score <= 0.05

    @property
    def degradation_from_original(self) -> float:
        """How much the mean drops relative to the original OOF score."""
        return self.original_score - self.mean_score


def run_stability_check(
    candidate_result: dict[str, Any],
    eval_fn: Callable[[dict[str, Any], int], float],
    *,
    n_seeds: int = 3,
    alternate_seeds: list[int] | None = None,
) -> StabilityResult:
    """Re-evaluate a candidate under alternate fold-assignment seeds.

    Args:
        candidate_result: The original pipeline result dict (with model,
            params, feature_plan, etc.)
        eval_fn: A callable ``(result_dict, seed) -> float`` that:
            1. Generates new fold assignments using the given seed
            2. Re-runs the candidate's pipeline with those folds
            3. Returns the OOF primary metric score
            This function is provided by the pipeline and encapsulates
            all data access and training logic.
        n_seeds: Number of alternate seeds to test.
        alternate_seeds: Explicit seeds to use. If None, uses
            [seed*7 + 13 for seed in range(1, n_seeds+1)].

    Returns:
        StabilityResult with mean, std, and per-seed scores.
    """
    if alternate_seeds is None:
        alternate_seeds = [seed * 7 + 13 for seed in range(1, n_seeds + 1)]
    else:
        n_seeds = len(alternate_seeds)

    original_score = float(candidate_result.get("val_score", 0.0))
    scores_by_seed: dict[int, float] = {}

    for seed in alternate_seeds:
        try:
            score = eval_fn(candidate_result, seed)
            scores_by_seed[seed] = float(score)
            logger.info(
                "[StabilityCheck] seed=%d → score=%.4f (original=%.4f)",
                seed, score, original_score,
            )
        except Exception as exc:
            logger.warning(
                "[StabilityCheck] seed=%d failed: %s (treating as NaN)",
                seed, exc,
            )
            scores_by_seed[seed] = float("nan")

    valid_scores = [s for s in scores_by_seed.values() if np.isfinite(s)]

    if not valid_scores:
        logger.warning("[StabilityCheck] All alternate seeds failed.")
        return StabilityResult(
            mean_score=original_score,
            std_score=float("inf"),
            n_seeds=n_seeds,
            scores_by_seed=scores_by_seed,
            original_score=original_score,
        )

    # Include the original score in the stability computation
    all_scores = [original_score] + valid_scores
    mean_score = float(np.mean(all_scores))
    std_score = float(np.std(all_scores))

    logger.info(
        "[StabilityCheck] Stability: mean=%.4f, std=%.4f, n=%d "
        "(original=%.4f, degradation=%.4f)",
        mean_score, std_score, len(all_scores),
        original_score, original_score - mean_score,
    )

    return StabilityResult(
        mean_score=mean_score,
        std_score=std_score,
        n_seeds=n_seeds,
        scores_by_seed=scores_by_seed,
        original_score=original_score,
    )
