"""Is the top system's lead real? A paired bootstrap over the held-out rows (RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED).

One split of a few hundred rows ranks systems by chance as often as by skill: on 220 rows, a ROC AUC gap of 0.01 is
well inside sampling noise. Every system is scored on the same rows, so the rows are resampled together (paired) and
the gap between the top system and each other system is recomputed on every resample. A system is "behind" only when
the 95% interval of that gap lies entirely above zero; otherwise it is "tied" with the top system. The top system is
called the winner only when every other scored system is behind it.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

RESAMPLES = 1000
LEVEL = 0.95


def _binary_auc(y: np.ndarray, score: np.ndarray) -> float:
    """ROC AUC by ranks (ties averaged), the same value as sklearn's roc_auc_score; NaN without both classes."""
    from scipy.stats import rankdata

    pos = int(y.sum())
    neg = len(y) - pos
    if pos == 0 or neg == 0:
        return math.nan
    ranks = rankdata(score)
    return float((ranks[y == 1].sum() - pos * (pos + 1) / 2) / (pos * neg))


def _per_row(task_type: str, metric_id: str, class_order: list[str], truth: Any, pred: np.ndarray):
    """What the primary metric is computed from, row by row, on the rows ``compute_task_metrics`` scores."""
    pred = np.asarray(pred, dtype=float)
    if task_type == "REGRESSION":
        p = pred[:, 0] if pred.ndim == 2 else pred
        return np.abs(np.asarray(truth, dtype=float) - p)  # MAE: mean of per-row errors
    index = {c: i for i, c in enumerate(class_order)}
    t = np.asarray(truth, dtype=object)
    keep = np.asarray([str(v) in index for v in t])
    y = np.asarray([index[str(v)] for v in t[keep]], dtype=int)
    proba = np.clip(pred[keep], 1e-15, 1.0)
    proba = proba / proba.sum(axis=1, keepdims=True)
    if metric_id == "roc_auc":
        return y, proba[:, 1]
    return -np.log(proba[np.arange(len(y)), y])  # log loss: mean of per-row losses


def bootstrap_verdicts(task_type: str, metric_id: str, class_order: list[str], truth: Any,
                       preds: dict[str, np.ndarray], higher_is_better: bool, seed: int = 0,
                       resamples: int = RESAMPLES) -> dict[str, Any]:
    """Paired bootstrap of each system's gap to the top system. ``preds`` maps system -> held-out predictions
    (only systems that completed). Returns ``{"top": system, "winner": system|None, "systems": {system: {...}}}``
    where each entry has ``gap`` (top minus system, in the "better" direction, so >= 0), ``low``/``high`` (the
    95% interval of that gap) and ``verdict`` ("top", "tied" or "behind")."""
    if not preds:
        return {"top": None, "winner": None, "resamples": 0, "level": LEVEL, "systems": {}}
    rows = {s: _per_row(task_type, metric_id, class_order, truth, p) for s, p in preds.items()}
    auc = metric_id == "roc_auc"
    first = next(iter(rows.values()))
    y = first[0] if auc else None
    n = len(y) if auc else len(first)

    def score(s: str, idx: np.ndarray | None) -> float:
        r = rows[s]
        if auc:
            return _binary_auc(y if idx is None else y[idx], r[1] if idx is None else r[1][idx])
        return float(np.mean(r if idx is None else r[idx]))

    sign = 1.0 if higher_is_better else -1.0
    full = {s: score(s, None) for s in rows}
    top = max(full, key=lambda s: sign * full[s])
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(resamples):
        idx = rng.integers(0, n, n)
        if auc and not (0 < y[idx].sum() < n):
            continue  # a resample with one class has no AUC
        draws.append(idx)
    systems: dict[str, dict[str, Any]] = {top: {"gap": 0.0, "low": 0.0, "high": 0.0, "verdict": "top"}}
    alpha = (1 - LEVEL) / 2 * 100
    for s in rows:
        if s == top:
            continue
        gaps = np.asarray([sign * (score(top, i) - score(s, i)) for i in draws])
        gaps = gaps[np.isfinite(gaps)]
        if len(gaps):
            low, high = float(np.percentile(gaps, alpha)), float(np.percentile(gaps, 100 - alpha))
        else:
            low, high = math.nan, math.nan
        systems[s] = {"gap": sign * (full[top] - full[s]), "low": low, "high": high,
                      "verdict": "behind" if len(gaps) and low > 0 else "tied"}
    others = [v for k, v in systems.items() if k != top]
    winner = top if others and all(v["verdict"] == "behind" for v in others) else None
    return {"top": top, "winner": winner, "resamples": len(draws), "level": LEVEL, "systems": systems}
