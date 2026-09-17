"""Competitive Accuracy Plan, Phase A — bagged OOF averaging.

Reduces base-model training noise via multi-seed OOF averaging: runs a candidate
N times under the SAME fold assignment, varying only the training random seed,
and averages the resulting per-row OOF predictions before handoff to the
stacking meta-learner (`v5_pipeline.py`'s `_attempt_stacking`).

This is the opposite axis from `stability_check.py`'s `run_stability_check`,
which holds rows fixed and varies fold *assignment* per seed (split-sensitivity).
Bagged OOF holds fold assignment fixed and varies the model's random seed.
`stability_check` is unmodified and untouched by this module.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BaggedOOFResult:
    """Summary of multi-seed OOF averaging for one candidate."""
    mean_score: float
    seed_scores: dict[int, float]
    averaged_oof_predictions: dict[Any, Any]
    n_seeds: int
    original_score: float

    @property
    def degradation_from_original(self) -> float:
        """How much the seed-averaged score drops relative to the original."""
        return self.original_score - self.mean_score

    @property
    def is_stable(self) -> bool:
        """Check if the seed-to-seed degradation is within typical acceptance (5%)."""
        return abs(self.degradation_from_original) <= 0.05


def run_bagged_oof(
    candidate_result: dict[str, Any],
    eval_fn: Callable[[dict[str, Any], int], dict[str, Any]],
    *,
    n_seeds: int = 3,
    alternate_seeds: list[int] | None = None,
) -> BaggedOOFResult:
    """Re-evaluate a candidate under alternate model seeds, fold assignment fixed.

    Args:
        candidate_result: The original pipeline result dict (with val_score, etc).
        eval_fn: A callable ``(result_dict, seed) -> dict`` that:
            1. Holds fold assignment fixed (the caller's responsibility -- this
               function never regenerates folds).
            2. Re-trains the candidate's pipeline with the given seed threaded
               into model construction (e.g. as ``random_state``).
            3. Returns a dict with keys ``"val_score"`` (float) and
               ``"oof_pred"`` (row_id -> prediction/probability, same shape
               as Stage 2's per-trial OOF predictions).
        n_seeds: Number of alternate seeds to run.
        alternate_seeds: Explicit seeds to use. If None, uses
            [seed*11 + 3 for seed in range(1, n_seeds+1)] -- deliberately a
            different sequence than stability_check's [seed*7+13] so the two
            axes never collide on a seed value by accident.

    Returns:
        BaggedOOFResult with the seed-averaged score, per-seed scores, and the
        row-averaged OOF predictions ready for stacking handoff.
    """
    if alternate_seeds is None:
        alternate_seeds = [seed * 11 + 3 for seed in range(1, n_seeds + 1)]
    else:
        n_seeds = len(alternate_seeds)

    original_score = float(candidate_result.get("val_score", 0.0))
    seed_scores: dict[int, float] = {}
    # oof_pred values are either a scalar (regression / no predict_proba) or a
    # per-class probability list (classification with predict_proba) -- both
    # shapes come out of stage2_hpo.py's _evaluate unchanged, so this must
    # average element-wise for the list case rather than assume a scalar.
    per_row_by_seed: dict[Any, list[float] | list[list[float]]] = {}

    for seed in alternate_seeds:
        try:
            outcome = eval_fn(candidate_result, seed)
            score = float(outcome["val_score"])
            oof_pred = outcome["oof_pred"]
            row_entries: dict[Any, float | list[float]] = {}
            for row_id, pred in oof_pred.items():
                row_entries[row_id] = [float(p) for p in pred] if isinstance(pred, list) else float(pred)
            seed_scores[seed] = score
            for row_id, entry in row_entries.items():
                per_row_by_seed.setdefault(row_id, []).append(entry)
            logger.info(
                "[BaggedOOF] seed=%d -> score=%.4f (original=%.4f)",
                seed, score, original_score,
            )
        except Exception as exc:
            logger.warning("[BaggedOOF] seed=%d failed: %s (skipped)", seed, exc)

    if not seed_scores:
        logger.warning("[BaggedOOF] All alternate seeds failed.")
        return BaggedOOFResult(
            mean_score=original_score,
            seed_scores={},
            averaged_oof_predictions={},
            n_seeds=n_seeds,
            original_score=original_score,
        )

    averaged_oof_predictions: dict[Any, Any] = {}
    for row_id, preds in per_row_by_seed.items():
        if isinstance(preds[0], list):
            averaged_oof_predictions[row_id] = np.mean(np.asarray(preds, dtype=float), axis=0).tolist()
        else:
            averaged_oof_predictions[row_id] = float(np.mean(preds))
    mean_score = float(np.mean(list(seed_scores.values())))

    logger.info(
        "[BaggedOOF] mean_score=%.4f n=%d (original=%.4f, degradation=%.4f)",
        mean_score, len(seed_scores), original_score, original_score - mean_score,
    )

    return BaggedOOFResult(
        mean_score=mean_score,
        seed_scores=seed_scores,
        averaged_oof_predictions=averaged_oof_predictions,
        n_seeds=n_seeds,
        original_score=original_score,
    )
