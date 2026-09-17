"""
Dispersion-aware finalist selection (Breiman's one-standard-error rule).

The live pipeline selects its finalist with ``max(candidates, key=val_score)``
at five separate sites. On credit-g the search partition is 640 rows and the
seed-to-seed spread of a fixed model is sd ~0.03 AUC, so the argmax across six
model families is frequently selecting noise: the winner's score is
upward-biased by the selection itself (winner's curse), and its lead over the
runner-up is routinely smaller than the fold standard error.

Measured consequence: the pipeline's CatBoost finalist (val 0.7375) scored
0.7837 on the touchless holdout, while an untuned RandomForest scored 0.8017 on
the identical partition.

``finalist_selection.select_finalist`` already models dispersion, but it has no
production caller -- its only reference is a comment claiming it is consumed.
This module is the wire-in-able form: it takes the candidate dicts the live
sites already build, so it can replace an argmax in place.

The rule: among candidates whose score is within one standard error of the best
observed score, prefer the most stable (lowest fold_std), breaking remaining
ties by simplicity. A candidate that merely got lucky does not win on a lead it
cannot statistically defend.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Callable, Sequence

logger = logging.getLogger(__name__)

# Ordering used when several candidates are statistically indistinguishable.
# Lower is simpler; unknown families sort last so an unrecognised model never
# wins a tie by default.
_SIMPLICITY_RANK = {
    "LogisticRegression": 0, "Ridge": 0,
    "RandomForest": 1, "ExtraTrees": 1,
    "LightGBM": 2, "XGBoost": 2, "CatBoost": 2,
    "TabPFN": 3,
}


def _family_rank(candidate: dict[str, Any]) -> int:
    family = str(candidate.get("model_family") or candidate.get("family") or "")
    return _SIMPLICITY_RANK.get(family, 99)


def select_one_se(
    candidates: Sequence[dict[str, Any]],
    *,
    score_key: str = "val_score",
    std_key: str = "fold_std",
    n_folds: int = 5,
    tie_breaker: Callable[[dict[str, Any]], Any] | None = None,
) -> dict[str, Any] | None:
    """Select the most stable candidate within one standard error of the best.

    Falls back to plain argmax when no candidate reports dispersion, so this is
    safe to wire in where fold_std is not yet populated -- but it logs that it
    did, because a silent fallback would reproduce the defect it exists to fix.
    """
    usable = [c for c in candidates if c and c.get(score_key) is not None]
    if not usable:
        return None

    best = max(usable, key=lambda c: float(c[score_key]))
    best_score = float(best[score_key])

    stds = [float(c[std_key]) for c in usable if c.get(std_key) is not None]
    if not stds:
        logger.warning(
            "[OneSE] No '%s' on any candidate; falling back to argmax. "
            "Selection is a point estimate and carries no dispersion.",
            std_key,
        )
        return best

    # Standard error of the best candidate's mean fold score.
    best_std = float(best.get(std_key) or max(stds))
    threshold = best_score - (best_std / math.sqrt(max(n_folds, 1)))

    within = [c for c in usable if float(c[score_key]) >= threshold]
    if not within:
        return best

    def sort_key(candidate: dict[str, Any]) -> tuple:
        std = float(candidate.get(std_key) if candidate.get(std_key) is not None else max(stds))
        base = (std, _family_rank(candidate))
        return base + ((tie_breaker(candidate),) if tie_breaker else ())

    winner = sorted(within, key=sort_key)[0]

    if winner is not best:
        logger.info(
            "[OneSE] %d candidate(s) within 1 SE of %.4f (threshold %.4f). "
            "Chose %s (score=%.4f, std=%.4f) over %s (score=%.4f, std=%.4f): "
            "the lead was not statistically defensible.",
            len(within), best_score, threshold,
            winner.get("model_family", "?"), float(winner[score_key]),
            float(winner.get(std_key) or float("nan")),
            best.get("model_family", "?"), best_score,
            float(best.get(std_key) or float("nan")),
        )
    return winner
