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


# ==================================================================================================== stacking cycle
# stacking_cycle_levers.md. Every lever is off by default; the frozen presets never reach this code.

# ---------------------------------------------------------------------------------------------------- S2
def ag_max_per_type(n: int) -> int:
    """AutoGluon 1.6.3 ``StackerEnsembleModel._get_dynamic_max_base_models_per_type``: 1 below 1,000 rows, 2 below
    5,000, 3 below 10,000, then one more per 5,000 rows, 12 from 50,000."""
    if n < 1000:
        return 1
    if n < 5000:
        return 2
    return min(12, 3 + (n - 5000) // 5000)


def l2_inputs(done: Sequence[Any], family: dict[str, str], n: int, mode: str, higher: bool) -> list:
    """Level-1 candidates feeding level 2, best first. ``"ag"``: at most ``ag_max_per_type(n)`` per family, by OOF
    score; ``"all"``: every completed candidate."""
    ranked = sorted(done, key=lambda c: (-c.score if higher else c.score, c.learner))
    if mode == "all":
        return ranked
    if mode != "ag":
        raise ValueError(f"unknown l2_inputs mode {mode!r}")
    cap, per, out = ag_max_per_type(n), {}, []
    for c in ranked:
        f = family[c.learner]
        if per.get(f, 0) < cap:
            per[f] = per.get(f, 0) + 1
            out.append(c)
    return out


def l2_matrix(p: np.ndarray, k: int, regression: bool) -> np.ndarray:
    """S2 stack columns as AutoGluon builds them: probabilities (binary: positive class only); regression as is."""
    if regression:
        return p
    return p[:, 1:2] if k == 2 else p


# ---------------------------------------------------------------------------------------------------- S3
# Regularised LightGBM stacker on features + level-1 predictions (sklearn-API names; learning_rate 0.05 is the default).
L2_LGBREG = ("l2~lgbreg", "lightgbm", {"num_leaves": 15, "min_child_samples": 50, "reg_lambda": 10.0,
                                       "colsample_bytree": 0.8}, True)


# ---------------------------------------------------------------------------------------------------- S4
def l3_select(oos: dict[str, np.ndarray], y: np.ndarray, metric: _Metric, rounds: int, l1: set[str],
              regression: bool, seed: int) -> tuple[dict[str, float], float, str]:
    """Caruana over L1 against Caruana over L1 ∪ L2, chosen by a cross-fit on two halves of the OOF rows; L1 ∪ L2 only
    on a strictly better mean, ties to L1. Returns the chosen weights fitted on all rows, their OOF score, a note."""
    pool1 = {nm: p for nm, p in oos.items() if nm in l1}
    if len(pool1) == len(oos) or not pool1:
        w, s = _caruana(oos, y, metric, rounds)
        return w, s, "l3: no L2 candidate, Caruana(L1)"
    a, b = _halves(y, regression, seed + 4111)
    cross: dict[str, list[float]] = {"l1": [], "all": []}
    for fit_rows, test_rows in ((a, b), (b, a)):
        for kind, pool in (("l1", pool1), ("all", oos)):
            w, _ = _caruana({nm: p[fit_rows] for nm, p in pool.items()}, y[fit_rows], metric, rounds)
            cross[kind].append(metric(y[test_rows], _blend({nm: p[test_rows] for nm, p in pool.items()}, w)))
    m1, ma = float(np.mean(cross["l1"])), float(np.mean(cross["all"]))
    w1, s1 = _caruana(pool1, y, metric, rounds)
    wa, sa = _caruana(oos, y, metric, rounds)
    pick_all = ma > m1 if metric.higher else ma < m1
    note = (f"l3: pick {'L1+L2' if pick_all else 'L1'}; Caruana OOF L1 {s1:.6g}, L1+L2 {sa:.6g}; "
            f"cross-fit L1 {m1:.6g}, L1+L2 {ma:.6g}")
    return (wa, sa, note) if pick_all else (w1, s1, note)


# ---------------------------------------------------------------------------------------------------- A2b
RSFC_SUBSETS = 50           # AutoGluon extreme: RandomSubsetFeatureCompressionGenerator(n_subsets=50)
RSFC_MAX_COLS = 2000        # AutoGluon extreme: SpearmanFeatureSelector(max_features=2000)
RSFC_ROUND = 2              # rsfc.py round_numerical=2
RSFC_BASE = 150             # rsfc.py max_base_feats_to_consider=150
RSFC_MIN_SUBSET = 2         # rsfc.py min_subset_size=2
RSFC_TE_FOLDS = 5           # OOFTargetEncodingFeatureGenerator n_splits=5 (stratified for classification)
RSFC_MEM_BYTES = 1.5 * 2**30  # skip the member when n x new columns x 4 bytes x 3 exceeds this


def _rsfc_base(X: Any) -> list:
    """rsfc.py ``_select_features_by_dtype_and_cardinality``: category, object, binary, integer, float; each block by
    ascending cardinality; at most ``RSFC_BASE``."""
    import pandas as pd
    nun = X.nunique()
    cat = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)]
    obj = [c for c in X.columns if X[c].dtype == object]
    binary = [c for c in X.columns if nun[c] == 2]
    integer = [c for c in X.columns if pd.api.types.is_integer_dtype(X[c].dtype)]
    flt = [c for c in X.columns if pd.api.types.is_float_dtype(X[c].dtype)]
    order = []
    for block in (cat, obj, binary, integer, flt):
        for c in sorted(block, key=lambda c: (nun[c], str(c))) if block is not binary else block:
            if c not in order:
                order.append(c)
    return order[:RSFC_BASE]


def _rsfc_subsets(features: list, n_subsets: int, seed: int) -> list[tuple]:
    """rsfc.py: the full set, then unique random subsets of size uniform in [2, p-1], ``default_rng(seed)``."""
    out = [tuple(features)]
    p = len(features)
    if p <= 2 or n_subsets <= 1:
        return out
    rng, seen = np.random.default_rng(seed % (2**32)), {tuple(sorted(map(str, features)))}
    feats = np.asarray(features, dtype=object)
    for _ in range(50 * n_subsets):
        if len(out) >= n_subsets:
            break
        k = int(rng.integers(RSFC_MIN_SUBSET, p))  # [2, p-1]
        sub = tuple(sorted(rng.choice(feats, size=k, replace=False).tolist(), key=str))
        key = tuple(map(str, sub))
        if key not in seen:
            seen.add(key)
            out.append(sub)
    return out


def _rsfc_keys(F: Any, subsets: list[tuple]) -> np.ndarray:
    """One uint64 hash per row and subset of the rounded base features (rows x subsets)."""
    import pandas as pd
    G = F.copy()
    num = [c for c in G.columns if pd.api.types.is_numeric_dtype(G[c]) and not isinstance(G[c].dtype, pd.CategoricalDtype)]
    if num:
        G[num] = G[num].round(RSFC_ROUND)
    return np.column_stack([pd.util.hash_pandas_object(G[list(s)], index=False).to_numpy() for s in subsets])


def _rsfc_encode(codes_tr: np.ndarray, m: int, T: np.ndarray, folds: list, codes_other: Sequence[np.ndarray]
                 ) -> tuple[np.ndarray, list]:
    """Alpha-0 target encoding of integer key codes: out-of-fold on the training rows, full mapping for the other
    frames; a key with no training rows gets the prior."""
    prior = T.mean(axis=0)

    def table(rows: np.ndarray) -> np.ndarray:
        cnt = np.bincount(codes_tr[rows], minlength=m).astype(float)
        sums = np.column_stack([np.bincount(codes_tr[rows], weights=T[rows, j], minlength=m) for j in range(T.shape[1])])
        with np.errstate(divide="ignore", invalid="ignore"):
            enc = sums / cnt[:, None]
        enc[cnt == 0] = prior
        return enc

    tr = np.zeros((len(codes_tr), T.shape[1]))
    for a, b in folds:
        tr[b] = table(a)[codes_tr[b]]
    full = table(np.arange(len(codes_tr)))
    return tr, [full[c] for c in codes_other]


def rsfc(X_tr: Any, y_tr: np.ndarray, others: Sequence[Any], k: int, regression: bool, seed: int
         ) -> tuple[Any, list, str]:
    """A2b: adds RSFC features (AutoGluon 1.6.3 ``RandomSubsetFeatureCompressionGenerator``) fitted on ``X_tr``'s rows
    only. Returns the augmented frames and a note; the frames come back unchanged when the member is skipped."""
    import pandas as pd
    from sklearn.model_selection import KFold, StratifiedKFold
    y_tr = np.asarray(y_tr)
    T = _target_matrix(y_tr, k, regression)
    width = T.shape[1]
    n_sub = min(RSFC_SUBSETS, RSFC_MAX_COLS // max(1, width))
    base = _rsfc_base(X_tr)
    if len(base) < 2 or n_sub < 1:
        return X_tr, list(others), "rsfc: skipped (fewer than 2 base features)"
    subsets = _rsfc_subsets(base, n_sub, seed)
    cols = len(subsets) * width
    if len(X_tr) * cols * 4 * 3 > RSFC_MEM_BYTES:
        return X_tr, list(others), f"rsfc: skipped ({len(X_tr)} rows x {cols} columns over the memory bound)"
    frames = [X_tr] + list(others)
    keys = [_rsfc_keys(F[base], subsets) for F in frames]
    # reviewer item 4: share of each other frame's rows whose full-feature key (subset 0) occurs in the training rows
    # (repeated entities: the encoding memorises them; it does not transfer to new ones)
    seen_keys = set(keys[0][:, 0].tolist())
    seen = [float(np.mean([v in seen_keys for v in K[:, 0].tolist()])) if len(K) else 0.0 for K in keys[1:]]
    splits = max(2, min(RSFC_TE_FOLDS, len(X_tr) // 2))
    if regression:
        folds = list(KFold(splits, shuffle=True, random_state=seed % (2**31)).split(np.zeros(len(X_tr))))
    else:
        try:
            folds = list(StratifiedKFold(splits, shuffle=True, random_state=seed % (2**31)).split(np.zeros(len(X_tr)), y_tr))
        except ValueError:
            folds = list(KFold(splits, shuffle=True, random_state=seed % (2**31)).split(np.zeros(len(X_tr))))
    new: list[list[np.ndarray]] = [[] for _ in frames]
    for j in range(len(subsets)):
        codes, uniq = pd.factorize(np.concatenate([K[:, j] for K in keys]))
        bounds = np.cumsum([0] + [len(K) for K in keys])
        parts = [codes[bounds[i]:bounds[i + 1]] for i in range(len(keys))]
        tr_enc, other_enc = _rsfc_encode(parts[0], len(uniq), T, folds, parts[1:])
        for f_i, enc in enumerate([tr_enc] + other_enc):
            new[f_i].append(enc.astype("float32"))
    names = [f"__rsfc_{j}_{c}" for j in range(len(subsets)) for c in range(width)]
    out = [pd.concat([F, pd.DataFrame(np.hstack(cols_), columns=names, index=F.index)], axis=1)
           for F, cols_ in zip(frames, new)]
    return out[0], out[1:], (f"rsfc: {len(subsets)} subsets, {cols} columns; full-key seen share "
                             + ", ".join(f"{v:.4f}" for v in seen))
