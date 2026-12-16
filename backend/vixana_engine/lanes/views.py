"""Lever 8 (G6, ``docs/research/v6_technique_scan_2026-12.md``): budget-aware aggregation of foundation-model views.
The CPU-side half only: the view grid and labels, the budget plan (how many views fit), the pre-processing each view
applies to the lane's numeric arrays, and the greedy (Caruana) aggregation of the views' out-of-fold predictions
into one lane member. The lane-worker wiring (running a view through ``lanes.gpu.fm_predict`` on the GPU) is specified
in ``docs/research/v6_enhancement_gpu_spec.md`` and not built: it cannot be tested without the GPU (task rule).

Idea source: Ning et al., "Test-time compute for tabular foundation models" (arXiv 2610.12005; code Apache-2.0):
greedy selection with replacement over pre-processing views, on full out-of-fold predictions; uniform averaging was
worse than the default. No code is copied from it. Nothing here runs unless a ``kumo...@...`` view label is used.
RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

ESTIMATORS = (1, 2, 4, 8, 16)            # Kumo num_estimators per view (scan: 4 is close to the best)
SCALINGS = ("none", "quantile", "robust")
VIEW_ROUNDS = 25                          # Caruana rounds, as the core's ensemble selection
MIN_VIEWS = 2


@dataclass(frozen=True)
class View:
    estimators: int = 4
    scaling: str = "none"
    append_square: bool = False           # polynomial (x^2) copies of the numeric columns

    @property
    def label(self) -> str:
        return f"e{self.estimators}-{self.scaling}" + ("-sq" if self.append_square else "")


def parse_label(member: str) -> tuple[str, View | None]:
    """``kumo:small@e8-quantile-sq`` -> (``kumo:small``, View(8, "quantile", True)); no ``@`` -> (member, None)."""
    if "@" not in member:
        return member, None
    base, spec = member.split("@", 1)
    parts = spec.split("-")
    if not parts[0].startswith("e") or not parts[0][1:].isdigit():
        raise ValueError(f"bad view label {member!r}")
    est = int(parts[0][1:])
    scaling = parts[1] if len(parts) > 1 else "none"
    if est not in ESTIMATORS or scaling not in SCALINGS or parts[2:] not in ([], ["sq"]):
        raise ValueError(f"bad view label {member!r}")
    return base, View(est, scaling, parts[2:] == ["sq"])


def grid() -> list[View]:
    """All views, cheapest first (estimators, then scaling, then the squared copies)."""
    return [View(e, s, q) for e in ESTIMATORS for q in (False, True) for s in SCALINGS]


def plan_views(seconds_left: float, seconds_per_estimator: float, max_views: int = 12) -> list[View]:
    """The views that fit the lane's time: greedy over the grid in a fixed diverse order (one view per scaling at
    4 estimators first, then the other estimator counts), each costing ``estimators x seconds_per_estimator``.
    Fewer than ``MIN_VIEWS`` -> [] (the lane runs the plain member instead)."""
    order = [View(4, s) for s in SCALINGS] + [View(4, s, True) for s in SCALINGS] + \
        [v for v in grid() if v.estimators != 4]
    out, used = [], 0.0
    for v in order:
        cost = v.estimators * seconds_per_estimator
        if len(out) >= max_views:
            break
        if used + cost <= seconds_left:
            out.append(v)
            used += cost
    return out if len(out) >= MIN_VIEWS else []


def apply_view(view: View, Xc: np.ndarray, Xp: np.ndarray, cat_idx: Sequence[int]) -> tuple[np.ndarray, np.ndarray]:
    """The view's transform of the lane's float32 arrays: fitted on the context rows ``Xc`` only, applied to both.
    Categorical columns (``cat_idx``) are left as codes."""
    num = [j for j in range(Xc.shape[1]) if j not in set(cat_idx)]
    A, B = Xc.astype(np.float32).copy(), Xp.astype(np.float32).copy()
    if num and view.scaling != "none":
        from sklearn.preprocessing import QuantileTransformer, RobustScaler
        tf = (QuantileTransformer(n_quantiles=max(10, min(1000, len(A) // 10)), output_distribution="normal",
                                  random_state=0) if view.scaling == "quantile" else RobustScaler())
        cols = A[:, num]
        med = np.nanmedian(cols, axis=0)
        med = np.where(np.isfinite(med), med, 0.0)
        fill = lambda Z: np.where(np.isnan(Z), med, Z)  # noqa: E731
        tf.fit(fill(cols))
        A[:, num] = tf.transform(fill(A[:, num]))
        B[:, num] = tf.transform(fill(B[:, num]))
    if num and view.append_square:
        A = np.hstack([A, A[:, num] ** 2])
        B = np.hstack([B, B[:, num] ** 2])
    return A, B


def aggregate(oofs: dict[str, np.ndarray], tests: dict[str, np.ndarray], y: np.ndarray, metric: Any,
              rows: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, dict[str, float], str]:
    """Caruana with replacement over the views' OOF predictions (on ``rows``, default all), the engine's selector;
    returns the combined OOF and test predictions, the weights and a note."""
    from ..ensemble import _caruana
    rows = np.arange(len(y)) if rows is None else rows
    w, score = _caruana({nm: p[rows] for nm, p in oofs.items()}, y[rows], metric, VIEW_ROUNDS)
    oof = sum(v * oofs[nm] for nm, v in w.items())
    test = sum(v * tests[nm] for nm, v in w.items())
    note = f"views: {len(w)} of {len(oofs)} weighted, OOF {score:.6g} (" + \
        ", ".join(f"{nm} {v:.2f}" for nm, v in sorted(w.items(), key=lambda kv: -kv[1])) + ")"
    return oof, test, w, note
