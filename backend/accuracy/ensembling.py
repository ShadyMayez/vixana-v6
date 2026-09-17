"""Phase 10 — ensembling, with the blend weights treated as fitted parameters.

Blend weights are parameters. Fitting them on the same OOF predictions used to judge the
ensemble is the threshold-tuning defect one level up, and it is just as invisible: the
artifact looks identical and only the number moves.

Order of attempt is simple-first, stopping when the next step fails to exceed the paired
MDE. Complementarity is reported before any of it, because if every candidate agrees on
most rows then ensembling cannot buy anything and the budget is better spent elsewhere.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np


class EnsembleError(ValueError):
    """The ensemble cannot be formed safely."""


class WeightBoundaryViolation(EnsembleError):
    """Blend weights were fitted on the rows used to judge the ensemble."""


@dataclass(frozen=True)
class Blend:
    method: str
    members: tuple[str, ...]
    weights: tuple[float, ...]
    fit_row_digest: str

    def apply(self, matrix: np.ndarray) -> np.ndarray:
        return np.asarray(matrix, dtype=float) @ np.asarray(self.weights, dtype=float)


def disagreement_matrix(
    predictions: Mapping[str, Sequence[int]]
) -> dict[str, dict[str, float]]:
    """Pairwise fraction of rows where two members disagree.

    Reported before any blending. A weaker member with high disagreement often adds more
    than a stronger, correlated one -- and if everything agrees on 97% of rows, the
    ensemble has nothing to work with.
    """
    names = sorted(predictions)
    out: dict[str, dict[str, float]] = {}
    for a in names:
        out[a] = {}
        for b in names:
            left = np.asarray(predictions[a], dtype=int)
            right = np.asarray(predictions[b], dtype=int)
            if left.shape != right.shape:
                raise EnsembleError(f"members {a!r} and {b!r} have different lengths")
            out[a][b] = float((left != right).mean())
    return out


def complementarity(
    predictions: Mapping[str, Sequence[int]], truth: Sequence[int]
) -> dict[str, dict[str, float]]:
    """Fraction of rows where exactly one of a pair is correct.

    Disagreement alone is not useful; disagreement where one member is RIGHT is.
    """
    y = np.asarray(truth, dtype=int)
    names = sorted(predictions)
    out: dict[str, dict[str, float]] = {}
    for a in names:
        out[a] = {}
        for b in names:
            ca = np.asarray(predictions[a], dtype=int) == y
            cb = np.asarray(predictions[b], dtype=int) == y
            out[a][b] = float((ca ^ cb).mean())
    return out


def simple_average(matrix: np.ndarray, members: Sequence[str]) -> Blend:
    n = len(members)
    return Blend("simple_average", tuple(members), tuple([1.0 / n] * n), "not_fitted")


def rank_average(matrix: np.ndarray, members: Sequence[str]) -> tuple[Blend, np.ndarray]:
    """Robust when members produce differently-scaled probabilities."""
    from scipy.stats import rankdata

    ranked = np.column_stack([
        rankdata(matrix[:, i]) / matrix.shape[0] for i in range(matrix.shape[1])
    ])
    n = len(members)
    return Blend("rank_average", tuple(members), tuple([1.0 / n] * n), "not_fitted"), ranked


def fit_weighted_average(
    matrix: np.ndarray,
    truth: Sequence[int],
    members: Sequence[str],
    fit_positions: Sequence[int],
    judge_positions: Sequence[int],
    *,
    row_ids: Sequence[str] = (),
) -> Blend:
    """Fit non-negative weights on ``fit_positions`` only.

    ``judge_positions`` is passed so the boundary can be checked rather than trusted: if
    the two overlap, the weights would be fitted on the rows that later judge them.
    """
    from backend.accuracy.phase0_harness import canonical_digest

    overlap = set(int(i) for i in fit_positions) & set(int(i) for i in judge_positions)
    if overlap:
        raise WeightBoundaryViolation(
            f"blend weights would be fitted on {len(overlap)} rows that also judge the "
            f"ensemble; weights are fitted parameters and need the same boundary"
        )
    from scipy.optimize import nnls

    fit_idx = list(fit_positions)
    y = np.asarray(truth, dtype=float)[fit_idx]
    weights, _residual = nnls(np.asarray(matrix, dtype=float)[fit_idx], y)
    total = float(weights.sum())
    if total <= 0:
        weights = np.full(len(members), 1.0 / len(members))
    else:
        weights = weights / total
    digest = canonical_digest(sorted(str(row_ids[i]) for i in fit_idx)) if row_ids else "unbound"
    return Blend("weighted_average", tuple(members), tuple(float(w) for w in weights), digest)


def greedy_selection(
    matrix: np.ndarray,
    truth: Sequence[int],
    members: Sequence[str],
    fit_positions: Sequence[int],
    judge_positions: Sequence[int],
    *,
    max_iterations: int = 20,
    row_ids: Sequence[str] = (),
) -> Blend:
    """Caruana greedy selection with replacement, bounded and boundary-checked.

    The iteration count is itself a hyperparameter -- an unbounded greedy walk will fit
    the selection set. It is bounded here and the bound is recorded on the blend.
    """
    from backend.accuracy.phase0_harness import canonical_digest
    from sklearn.metrics import balanced_accuracy_score

    overlap = set(int(i) for i in fit_positions) & set(int(i) for i in judge_positions)
    if overlap:
        raise WeightBoundaryViolation(
            f"greedy selection would fit on {len(overlap)} rows that also judge it"
        )
    fit_idx = list(fit_positions)
    y = np.asarray(truth, dtype=int)[fit_idx]
    sub = np.asarray(matrix, dtype=float)[fit_idx]
    counts = np.zeros(len(members), dtype=float)
    best_score = -np.inf
    for _ in range(max_iterations):
        candidate_scores = []
        for j in range(len(members)):
            trial = counts.copy()
            trial[j] += 1.0
            blended = sub @ (trial / trial.sum())
            candidate_scores.append(
                balanced_accuracy_score(y, (blended >= 0.5).astype(int))
            )
        j = int(np.argmax(candidate_scores))
        if candidate_scores[j] <= best_score:
            break
        best_score = candidate_scores[j]
        counts[j] += 1.0
    weights = counts / counts.sum() if counts.sum() > 0 else np.full(len(members), 1.0 / len(members))
    digest = canonical_digest(sorted(str(row_ids[i]) for i in fit_idx)) if row_ids else "unbound"
    return Blend("greedy_selection", tuple(members), tuple(float(w) for w in weights), digest)
