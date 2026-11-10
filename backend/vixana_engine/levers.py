"""Compressed-cycle levers (``docs/research/compressed_cycle_levers.md``): the pieces the ``best_next`` presets add
to the frozen cores. Every lever is off by default, so the frozen presets run exactly as before (P3 parity).

- **P3a** ``early_stop``: fold-level early stopping of a level-1 candidate whose partial out-of-fold score, after
  at least 2 folds, trails the current best completed candidate on the same rows by more than a relative tolerance.
- **P4** ``xfit_select``: below a row floor, the ensemble selector is chosen by cross-fitting on the OOF rows
  (Caruana vs best single vs equal-weight top 3: fitted on one half, scored on the other, both ways). The winner is
  then fitted on all OOF rows.
- **A2** ``augment``: prep feature members. Arithmetic pairs, OOF target encoding of categoricals and their pairwise
  crosses, and group-relative numerics, all fitted on the training rows of each fold, so the member stays leak-free
  inside CV. The member joins ensemble selection, which can weight it to zero.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from .ensemble import _caruana
from .metrics import _Metric

# ---------------------------------------------------------------------------------------------------- P3a
EARLY_MIN_FOLDS = 2  # partial score needs at least this many validation folds


class EarlyStopped(Exception):
    """P3a: the candidate was stopped between folds."""


def trails(metric: _Metric, partial: float, ref: float, tol: float) -> bool:
    """True when ``partial`` is worse than ``ref`` by more than ``tol`` (relative to |ref|)."""
    gap = (ref - partial) if metric.higher else (partial - ref)
    return gap > tol * max(abs(ref), 1e-12)


# ---------------------------------------------------------------------------------------------------- P4
def _halves(y: np.ndarray, regression: bool, seed: int) -> tuple[np.ndarray, np.ndarray]:
    from sklearn.model_selection import train_test_split
    idx = np.arange(len(y))
    try:
        a, b = train_test_split(idx, test_size=0.5, random_state=seed % (2**31), stratify=None if regression else y)
    except ValueError:
        a, b = train_test_split(idx, test_size=0.5, random_state=seed % (2**31))
    return np.sort(a), np.sort(b)


def _selectors(oos: dict[str, np.ndarray], y: np.ndarray, metric: _Metric, rounds: int) -> dict[str, dict[str, float]]:
    names = sorted(oos)
    scored = sorted(names, key=lambda n: (-metric(y, oos[n]) if metric.higher else metric(y, oos[n]), n))
    top = scored[:3]
    return {"caruana": _caruana(oos, y, metric, rounds)[0], "best": {scored[0]: 1.0},
            "top3": {n: 1.0 / len(top) for n in top}}


def _blend(oos: dict[str, np.ndarray], w: dict[str, float]) -> np.ndarray:
    return sum(v * oos[n] for n, v in w.items())


def xfit_select(oos: dict[str, np.ndarray], y: np.ndarray, metric: _Metric, rounds: int, regression: bool,
                seed: int) -> tuple[dict[str, float], float, str]:
    """Cross-fitted choice of selector; returns its weights fitted on all rows, their OOF score and a note."""
    a, b = _halves(y, regression, seed + 4111)
    cross: dict[str, list[float]] = {"caruana": [], "best": [], "top3": []}
    for fit_rows, test_rows in ((a, b), (b, a)):
        sel = _selectors({n: p[fit_rows] for n, p in oos.items()}, y[fit_rows], metric, rounds)
        for kind, w in sel.items():
            cross[kind].append(metric(y[test_rows], _blend({n: p[test_rows] for n, p in oos.items()}, w)))
    mean = {kind: float(np.mean(v)) for kind, v in cross.items()}
    order = ("caruana", "best", "top3")  # ties go to the frozen selector
    pick = sorted(order, key=lambda kd: (-mean[kd] if metric.higher else mean[kd], order.index(kd)))[0]
    w = _selectors(oos, y, metric, rounds)[pick]
    note = "xfit selector " + pick + " (" + ", ".join(f"{kd} {mean[kd]:.5g}" for kd in order) + ")"
    return w, float(metric(y, _blend(oos, w))), note


# ---------------------------------------------------------------------------------------------------- A2
PREP_NUMERIC_TOP = 6      # arithmetic on pairs of the 6 numerics most related to the target (15 pairs x 4 ops)
PREP_CAT_TOP = 3          # target encoding of up to 3 categoricals and their 3 pairwise crosses
PREP_GROUP_NUMERIC = 3    # group-relative value of the top 3 numerics within each of those categoricals
PREP_TE_FOLDS = 5         # inner folds of the out-of-fold target encoding on the training rows
PREP_TE_SMOOTH = 10.0     # m-estimate smoothing toward the prior (AG 1.6.3 OOFTargetEncodingFeatureGenerator alpha=10)
PREP_MAX_LEVELS = 5000    # a categorical with more levels than this is not encoded


def _target_matrix(y: np.ndarray, k: int, regression: bool) -> np.ndarray:
    if regression:
        return y.reshape(-1, 1).astype(float)
    if k == 2:
        return (y == 1).astype(float).reshape(-1, 1)
    return np.eye(k)[y]


def _relevance(Xn: Any, T: np.ndarray) -> np.ndarray:
    """Max absolute rank correlation of each numeric column with the target columns (training rows only)."""
    from scipy.stats import rankdata
    out = np.zeros(Xn.shape[1])
    R = np.column_stack([rankdata(T[:, j]) for j in range(T.shape[1])])
    R = (R - R.mean(axis=0)) / (R.std(axis=0) + 1e-12)
    for j in range(Xn.shape[1]):
        col = Xn.iloc[:, j].to_numpy(float)
        ok = np.isfinite(col)
        if ok.sum() < 10:
            continue
        r = rankdata(col[ok])
        r = (r - r.mean()) / (r.std() + 1e-12)
        out[j] = float(np.max(np.abs(R[ok].T @ r) / ok.sum()))
    return out


def _te(keys_tr: np.ndarray, T: np.ndarray, keys_other: Sequence[np.ndarray], seed: int) -> tuple[np.ndarray, list]:
    """Out-of-fold m-estimate encoding on the training rows; full-training mapping for the other frames."""
    from sklearn.model_selection import KFold
    prior = T.mean(axis=0)

    import pandas as pd

    def table(keys: np.ndarray, t: np.ndarray) -> Any:
        df = pd.DataFrame(t).groupby(pd.Series(keys, name="key")).agg(["sum", "count"])
        sums = np.column_stack([df[(j, "sum")].to_numpy(float) for j in range(t.shape[1])])
        cnt = df[(0, "count")].to_numpy(float)[:, None]
        return pd.DataFrame((sums + PREP_TE_SMOOTH * prior) / (cnt + PREP_TE_SMOOTH), index=df.index)

    def apply(keys: np.ndarray, tab: Any) -> np.ndarray:
        if not len(keys):
            return np.zeros((0, T.shape[1]))
        out = tab.reindex(pd.Index(keys)).to_numpy(float)
        bad = ~np.isfinite(out).all(axis=1)
        out[bad] = prior
        return out

    tr_enc = np.zeros((len(keys_tr), T.shape[1]))
    for a, b in KFold(min(PREP_TE_FOLDS, max(2, len(keys_tr) // 50)), shuffle=True,
                      random_state=seed % (2**31)).split(keys_tr):
        tr_enc[b] = apply(keys_tr[b], table(keys_tr[a], T[a]))
    full = table(keys_tr, T)
    return tr_enc, [apply(o, full) for o in keys_other]


def augment(X_tr: Any, y_tr: np.ndarray, others: Sequence[Any], k: int, regression: bool, seed: int
            ) -> tuple[Any, list]:
    """Adds the prep features to ``X_tr`` (fitted on its rows only) and to each frame of ``others``."""
    import pandas as pd
    T = _target_matrix(np.asarray(y_tr), k, regression)
    num = [c for c in X_tr.columns if pd.api.types.is_numeric_dtype(X_tr[c]) and not isinstance(X_tr[c].dtype, pd.CategoricalDtype)]
    cat = [c for c in X_tr.columns if isinstance(X_tr[c].dtype, pd.CategoricalDtype)
           and 1 < X_tr[c].nunique() <= PREP_MAX_LEVELS]
    frames = [X_tr] + list(others)
    new: list[dict[str, np.ndarray]] = [{} for _ in frames]
    top_num: list[str] = []
    if num:
        rel = _relevance(X_tr[num], T)
        top_num = [num[j] for j in np.argsort(-rel, kind="stable")[:PREP_NUMERIC_TOP] if rel[j] > 0]
        for i, a in enumerate(top_num):
            for b in top_num[i + 1:]:
                for f_i, F in enumerate(frames):
                    u, v = F[a].to_numpy(float), F[b].to_numpy(float)
                    with np.errstate(divide="ignore", invalid="ignore"):
                        new[f_i][f"__p_{a}+{b}"] = u + v
                        new[f_i][f"__p_{a}-{b}"] = u - v
                        new[f_i][f"__p_{a}*{b}"] = u * v
                        new[f_i][f"__p_{a}/{b}"] = np.where(np.abs(v) > 1e-12, u / np.where(v == 0, 1, v), np.nan)
    if cat:
        # categoricals ranked by the spread of their training-row target encoding (a quick relevance proxy)
        spread = []
        for c in cat:
            keys = X_tr[c].astype(str).to_numpy()
            enc, _ = _te(keys, T, [], seed)
            spread.append(float(np.std(enc, axis=0).max()))
        top_cat = [cat[j] for j in np.argsort(-np.asarray(spread), kind="stable")[:PREP_CAT_TOP]]
        groups = [(c,) for c in top_cat] + [(a, b) for i, a in enumerate(top_cat) for b in top_cat[i + 1:]]
        for g in groups:
            key_arrays = []
            for F in frames:
                cols = [F[c].astype(str).to_numpy() for c in g]
                key_arrays.append(np.asarray(["\x1f".join(t) for t in zip(*cols)]) if len(g) > 1 else cols[0])
            tr_enc, other_enc = _te(key_arrays[0], T, key_arrays[1:], seed)
            name = "__te_" + "*".join(g)
            for f_i, enc in enumerate([tr_enc] + other_enc):
                for j in range(enc.shape[1]):
                    new[f_i][f"{name}_{j}"] = enc[:, j]
        for c in top_cat:  # value / its group mean, as AG's GroupBy relative op "ratio" (means from training rows)
            keys_tr = X_tr[c].astype(str).to_numpy()
            for a in top_num[:PREP_GROUP_NUMERIC]:
                vals = X_tr[a].to_numpy(float)
                s = pd.Series(vals).groupby(keys_tr).mean()
                overall = float(np.nanmean(vals)) if np.isfinite(vals).any() else 0.0
                for f_i, F in enumerate(frames):
                    keys = F[c].astype(str).to_numpy()
                    means = pd.Series(keys).map(s).to_numpy(float)
                    means = np.where(np.isfinite(means), means, overall)
                    new[f_i][f"__g_{a}@{c}"] = F[a].to_numpy(float) / (means + np.where(means >= 0, 1e-8, -1e-8))
    out = []
    for F, cols in zip(frames, new):
        if cols:
            add = pd.DataFrame(cols, index=F.index).replace([np.inf, -np.inf], np.nan).astype("float32")
            out.append(pd.concat([F, add], axis=1))
        else:
            out.append(F)
    return out[0], out[1:]
