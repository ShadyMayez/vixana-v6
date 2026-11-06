"""Ensemble selection and calibration: Caruana greedy selection (``research_core_v2._caruana``) and temperature
scaling (``research_core_v4._temperature`` / ``_apply_temperature``), verbatim.
RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import numpy as np

from .metrics import _Metric


def _caruana(preds: dict[str, np.ndarray], y: np.ndarray, metric: _Metric, rounds: int) -> tuple[dict[str, float], float]:
    names = sorted(preds)
    counts = {n: 0 for n in names}
    total = None
    best_score = None
    for r in range(rounds):
        trial = {}
        for n in names:
            cand = preds[n] if total is None else (total * r + preds[n]) / (r + 1)
            trial[n] = metric(y, cand)
        pick = sorted(names, key=lambda n: (-trial[n] if metric.higher else trial[n], n))[0]
        counts[pick] += 1
        total = preds[pick] if total is None else (total * r + preds[pick]) / (r + 1)
        if best_score is None or metric.better(trial[pick], best_score) or trial[pick] == best_score:
            best_score = trial[pick]
    weights = {n: c / rounds for n, c in counts.items() if c}
    return weights, float(metric(y, total))


def _temperature(oof: np.ndarray, y: np.ndarray) -> float:
    from scipy.optimize import minimize_scalar
    logp = np.log(np.clip(oof, 1e-12, 1.0))

    def nll(t: float) -> float:
        z = logp / t
        z = z - z.max(axis=1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(axis=1, keepdims=True)
        return float(-np.mean(np.log(np.clip(p[np.arange(len(y)), y], 1e-15, 1.0))))

    res = minimize_scalar(nll, bounds=(0.25, 4.0), method="bounded")
    return float(res.x) if nll(res.x) < nll(1.0) - 1e-6 else 1.0


def _apply_temperature(p: np.ndarray, t: float) -> np.ndarray:
    z = np.log(np.clip(p, 1e-12, 1.0)) / t
    z = z - z.max(axis=1, keepdims=True)
    q = np.exp(z)
    return q / q.sum(axis=1, keepdims=True)
