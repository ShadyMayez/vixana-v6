"""V6.0 enhancement data layer (``docs/research/vixana_v6_enhancement_plan.md`` §3): feature generators that are
fitted on the training rows they are given and only applied to every other frame, so a fold's statistics never
touch its held-out rows. Every generator is off by default; the frozen presets never reach this module.

Re-implemented, as the RSFC lever in ``levers.py`` was, from the open-source code named below (the constants are
theirs; the code is ours, written to run inside Vixana's folds without their frameworks):

- **OAFE** (ordered arithmetic feature expansion, TabPrep, Tschalzev et al. 2026, arXiv 2606.02384): AutoGluon 1.6.3
  ``autogluon/features/generators/arithmetic`` (``ArithmeticFeatureGenerator`` with ``selection_method="random"``,
  ``combinations_lite.py``, ``filtering.basic_filter``). Apache-2.0, Copyright Amazon.com, Inc. or its affiliates.
- **CatPrep** (TabPrep): AutoGluon 1.6.3 ``oof_target_encoder.py`` (``OOFTargetEncodingFeatureGenerator``,
  ``n_splits=5, alpha=10``), ``cat_int.py`` (``CategoricalInteractionFeatureGenerator``, ``max_order=3,
  max_new_feats=100, min_cardinality=2, min_count=2``), ``groupby.py`` (``GroupByFeatureGenerator``, aggregations
  ``mean`` + ``pct_rank``, relative op ``ratio`` to the mean, ``min_num_cardinality_thresh=10, max_features=500``),
  ``selection.py`` (``SpearmanFeatureSelector(max_features=2000)``). Apache-2.0.
- **Frequency encoding** and **auto-typing by encoding quality**: LightAutoML 0.4.2 ``transformers/categorical.py``
  (``FreqEncoder``: training-row counts, unknown = 1) and ``reader/guess_roles.py`` (``get_numeric_roles_stat``,
  ``calc_encoding_rules`` with its default thresholds, ``ginic``). Apache-2.0, Copyright Sber AI Lab.
- **Random-probe feature selection**: mljar-supervised 1.3.2 ``preprocessing/preprocessing.py`` (a uniform(-1, 1)
  ``random_feature``), ``utils/importance.py`` (sklearn permutation importance, ``n_repeats=5, random_state=12``,
  the validation subsample rules) and ``utils/additional_metrics.py`` ("version 2": drop a feature whose importance is
  at or below the probe's in at least half of the fitted models). MIT, Copyright (c) 2018 MLJAR Sp. z o.o.

Departures (all recorded in ``docs/research/v6_enhancement_build_log.md``): OAFE's order-3 duplicate check uses the
expression's leaves instead of AutoGluon's substring test ("flawed logic retained" in its source) and a canonical key
for associative chains; CatPrep target-encodes the categorical interactions and does not add them as raw
categoricals; the random probe is scored by inner-fold LightGBM models fitted on the outer fold's training rows
(MLJAR uses each algorithm's own CV models); a column typed categorical by the LightAutoML rules is converted only up
to 255 levels (HistGradientBoosting's limit).

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

from itertools import combinations
from typing import Any, Sequence

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------------------------------- shared
TE_FOLDS, TE_ALPHA = 5, 10.0      # AG OOFTargetEncodingFeatureGenerator(n_splits=5, alpha=10)
MEM_BYTES = 1.5 * 2**30           # as RSFC: generated columns x rows x 4 bytes x 2 frames stay under this
SPEARMAN_MAX = 2000               # AG SpearmanFeatureSelector(max_features=2000)


def target_matrix(y: np.ndarray, k: int, regression: bool) -> np.ndarray:
    """Regression: y; binary: P(class 1); multiclass: one-hot (AG's per-class encoding)."""
    y = np.asarray(y)
    if regression:
        return y.reshape(-1, 1).astype(float)
    if k == 2:
        return (y == 1).astype(float).reshape(-1, 1)
    return np.eye(k)[y.astype(int)]


def _folds(n: int, y: np.ndarray, regression: bool, seed: int, splits: int = TE_FOLDS) -> list:
    from sklearn.model_selection import KFold, StratifiedKFold
    splits = max(2, min(splits, n // 2)) if n >= 4 else 2
    if not regression:
        try:
            return list(StratifiedKFold(splits, shuffle=True, random_state=seed % (2**31)).split(np.zeros(n), y))
        except ValueError:
            pass
    return list(KFold(splits, shuffle=True, random_state=seed % (2**31)).split(np.zeros(n)))


def _codes(keys: Sequence[np.ndarray]) -> tuple[list[np.ndarray], int]:
    """Integer codes shared across frames (missing keys are their own code)."""
    flat = np.concatenate([np.asarray(k, dtype=object) for k in keys]) if keys else np.zeros(0, dtype=object)
    codes, uniq = pd.factorize(pd.Series(flat, dtype=object).fillna("\x00nan"), sort=False)
    bounds = np.cumsum([0] + [len(k) for k in keys])
    return [codes[bounds[i]:bounds[i + 1]] for i in range(len(keys))], len(uniq)


def oof_te(codes_tr: np.ndarray, m: int, T: np.ndarray, folds: list, codes_other: Sequence[np.ndarray]
           ) -> tuple[np.ndarray, list]:
    """m-estimate target encoding as AG ``OOFTargetEncodingFeatureGenerator``: alpha ``TE_ALPHA`` toward a prior
    that is the mean of the per-category means of the rows the table is fitted on (so a fold's prior never sees its
    held-out rows); out-of-fold on the training rows, the all-training-rows table for every other frame. Codes with
    no fitting rows get that prior."""

    def table(rows: np.ndarray) -> np.ndarray:
        cnt = np.bincount(codes_tr[rows], minlength=m).astype(float)
        sums = np.column_stack([np.bincount(codes_tr[rows], weights=T[rows, j], minlength=m) for j in range(T.shape[1])])
        seen = cnt > 0
        prior = (sums[seen] / cnt[seen, None]).mean(axis=0) if seen.any() else np.zeros(T.shape[1])
        return (sums + TE_ALPHA * prior) / (cnt[:, None] + TE_ALPHA)

    tr = np.zeros((len(codes_tr), T.shape[1]))
    for a, b in folds:
        tr[b] = table(a)[codes_tr[b]]
    full = table(np.arange(len(codes_tr)))
    return tr, [full[c] for c in codes_other]


def _numeric(X: Any) -> list:
    return [c for c in X.columns if pd.api.types.is_numeric_dtype(X[c]) and not isinstance(X[c].dtype, pd.CategoricalDtype)]


def _categorical(X: Any) -> list:
    return [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)]


def _attach(frames: Sequence[Any], new: Sequence[dict], prefix_note: str) -> list:
    out = []
    for F, cols in zip(frames, new):
        if cols:
            add = pd.DataFrame(cols, index=F.index).replace([np.inf, -np.inf], np.nan).astype("float32")
            out.append(pd.concat([F, add], axis=1))
        else:
            out.append(F)
    return out


def spearman_keep(cols: dict[str, np.ndarray], T: np.ndarray, limit: int = SPEARMAN_MAX) -> list[str]:
    """AG ``SpearmanFeatureSelector``: the ``limit`` columns with the largest absolute Spearman correlation with the
    target (training rows; multiclass: the largest over the class columns); constant columns are dropped."""
    from scipy.stats import rankdata
    if len(cols) <= limit:
        return list(cols)
    R = np.column_stack([rankdata(T[:, j]) for j in range(T.shape[1])])
    R = (R - R.mean(axis=0)) / (R.std(axis=0) + 1e-12)
    score = {}
    for name, v in cols.items():
        ok = np.isfinite(v)
        if ok.sum() < 3 or np.nanstd(v[ok]) == 0:
            continue
        r = rankdata(v[ok])
        r = (r - r.mean()) / (r.std() + 1e-12)
        score[name] = float(np.max(np.abs(R[ok].T @ r) / ok.sum()))
    return sorted(score, key=lambda c: (-score[c], c))[:limit]


# ---------------------------------------------------------------------------------------------------- OAFE
OAFE_MAX_ORDER = 3          # ArithmeticFeatureGenerator(max_order=3)
OAFE_MAX_BASE = 150         # max_base_feats=150
OAFE_MAX_NEW = 2000         # max_new_feats=2000
OAFE_MIN_CARD = 3           # min_cardinality=3
OAFE_NAN = 0.95             # nan_threshold=0.95
OAFE_MODE = 0.9             # mode_imbalance_threshold=0.9
OAFE_SUBSAMPLE = 100000     # subsample=100000 (rows used for the base-feature filter)


def _leaves(e: Any) -> tuple:
    return (e,) if isinstance(e, str) else _leaves(e[1]) + _leaves(e[2])


def _name(e: Any) -> str:
    return e if isinstance(e, str) else f"({_name(e[1])}{e[0]}{_name(e[2])})"


def _canon(e: Any) -> Any:
    """Canonical key: associative-commutative chains of one operator (+ or *) become sorted multisets."""
    if isinstance(e, str):
        return e
    op = e[0]
    if op in "+*":
        flat = []

        def walk(x: Any) -> None:
            if not isinstance(x, str) and x[0] == op:
                walk(x[1])
                walk(x[2])
            else:
                flat.append(_canon(x))
        walk(e)
        return (op, tuple(sorted(flat, key=repr)))
    return (op, _canon(e[1]), _canon(e[2]))


def _basic_filter(X: Any, rng: np.random.Generator) -> list:
    """AG ``basic_filter`` on (a subsample of) the training rows: cardinality >= 3, NaN share < 0.95, mode share
    < 0.9."""
    if len(X) > OAFE_SUBSAMPLE:
        X = X.iloc[np.sort(rng.choice(len(X), OAFE_SUBSAMPLE, replace=False))]
    keep = []
    for c in X.columns:
        v = X[c].to_numpy(float)
        if pd.Series(v).nunique() < OAFE_MIN_CARD:
            continue
        if np.isnan(v).mean() >= OAFE_NAN:
            continue
        _, counts = np.unique(v[~np.isnan(v)], return_counts=True)
        mode = max(counts.max() if len(counts) else 0, int(np.isnan(v).sum())) / len(v)
        if mode >= OAFE_MODE:
            continue
        keep.append(c)
    return keep


def oafe_expressions(X_tr: Any, seed: int, max_new: int = OAFE_MAX_NEW) -> list:
    """The expressions OAFE adds, chosen from the training rows only and without the target (AG's random
    selection): order 2 over sampled base pairs (÷, ×, −, +, then the reversed ÷), order 3 over sampled
    (order-2 expression, base feature) pairs (÷, −, then × and + without duplicates)."""
    rng = np.random.default_rng(seed % (2**32))
    base = _basic_filter(X_tr[_numeric(X_tr)], rng)
    if len(base) > OAFE_MAX_BASE:
        chosen = set(rng.choice(np.asarray(base, dtype=object), OAFE_MAX_BASE, replace=False).tolist())
        base = [c for c in base if c in chosen]
    out: list = []
    prev: list = []
    for order in range(2, OAFE_MAX_ORDER + 1):
        if order > len(base) or len(out) >= max_new:
            break
        remaining = max_new - len(out)
        new: list = []
        if order == 2:
            combs = list(combinations(base, 2))
            pick = rng.choice(len(combs), min(len(combs), remaining), replace=False)
            pairs = [combs[i] for i in pick]
            for op in "/*-+":
                new += [(op, a, b) for a, b in pairs]
            new += [("/", b, a) for a, b in pairs]
        else:
            all_pairs = [(e, b) for e in prev for b in base if b not in _leaves(e)]
            if not all_pairs:
                break
            pick = rng.choice(len(all_pairs), min(len(all_pairs), remaining), replace=False)
            pairs = [all_pairs[i] for i in pick]
            new += [("/", a, b) for a, b in pairs] + [("-", a, b) for a, b in pairs]
            for op in "*+":
                seen = {}
                for a, b in pairs:
                    seen.setdefault(tuple(sorted((_name(a), b))), (op, a, b))
                new += list(seen.values())
            keys, kept = set(), []
            for e in new:
                key = _canon(e)
                if key not in keys:
                    keys.add(key)
                    kept.append(e)
            new = kept
        prev = new
        out += new
    return out[:max_new]


def _evaluate(F: Any, exprs: list) -> dict[str, np.ndarray]:
    cache: dict[Any, np.ndarray] = {}

    def ev(e: Any) -> np.ndarray:
        if isinstance(e, str):
            if e not in cache:
                cache[e] = F[e].to_numpy(np.float32)
            return cache[e]
        if e not in cache:
            a, b = ev(e[1]), ev(e[2])
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                cache[e] = {"+": np.add, "-": np.subtract, "*": np.multiply, "/": np.divide}[e[0]](a, b)
        return cache[e]

    return {"__oafe_" + _name(e): ev(e) for e in exprs}


def oafe(X_tr: Any, y_tr: np.ndarray, others: Sequence[Any], k: int, regression: bool, seed: int
         ) -> tuple[Any, list, str]:
    """OAFE: arithmetic features chosen on ``X_tr`` (target-free) and computed row by row on every frame."""
    frames = [X_tr] + list(others)
    rows = sum(len(F) for F in frames)
    cap = int(min(OAFE_MAX_NEW, MEM_BYTES // max(1, rows * 4 * 2)))
    exprs = oafe_expressions(X_tr, seed, cap)
    if not exprs:
        return X_tr, list(others), "oafe: skipped (fewer than 2 base features)"
    out = _attach(frames, [_evaluate(F, exprs) for F in frames], "oafe")
    return out[0], out[1:], f"oafe: {len(exprs)} features (cap {cap})"


# ---------------------------------------------------------------------------------------------------- CatPrep
CATINT_MAX_ORDER, CATINT_MAX_NEW, CATINT_MIN_CARD, CATINT_MIN_COUNT = 3, 100, 2, 2
GROUP_MAX, GROUP_MIN_NUM_CARD, GROUP_EPS = 500, 10, 1e-8
GROUP_RANK_MIN_COUNT, GROUP_RANK_TOP = 20, 10


def _rank_cats(X: Any, cats: list) -> list:
    """AG ``rank_categoricals_by_small_counts(min_count=20, top_k_smallest=10)``: best first."""
    scores = {}
    for c in cats:
        counts = X[c].value_counts(dropna=True)
        counts = counts[counts >= GROUP_RANK_MIN_COUNT].sort_values()
        if len(counts) < 2:
            v = np.full(GROUP_RANK_TOP, -np.inf)
        else:
            v = counts.to_numpy(float)[:GROUP_RANK_TOP]
            v = np.pad(v, (0, GROUP_RANK_TOP - v.size), constant_values=np.inf)
        scores[c] = tuple(v)
    return sorted(cats, key=lambda c: scores[c], reverse=True)


def catprep(X_tr: Any, y_tr: np.ndarray, others: Sequence[Any], k: int, regression: bool, seed: int
            ) -> tuple[Any, list, str]:
    """CatPrep: OOF target encoding of each categorical and of up to 100 categorical interactions (order 2-3), plus
    group-relative numerics (within-group percentile, ratio to the group mean), all fitted on ``X_tr``'s rows."""
    y_tr = np.asarray(y_tr)
    T = target_matrix(y_tr, k, regression)
    frames = [X_tr] + list(others)
    new: list[dict[str, np.ndarray]] = [{} for _ in frames]
    cats = [c for c in _categorical(X_tr) if X_tr[c].notna().any() and X_tr[c].nunique() >= CATINT_MIN_CARD]
    folds = _folds(len(X_tr), y_tr, regression, seed)
    rng = np.random.default_rng(seed % (2**32))

    def encode(name: str, keys: list[np.ndarray]) -> None:
        codes, m = _codes(keys)
        tr, other = oof_te(codes[0], m, T, folds, codes[1:])
        for f_i, enc in enumerate([tr] + other):
            for j in range(enc.shape[1]):
                new[f_i][f"{name}_{j}"] = enc[:, j]

    keyed = {c: [F[c].astype(object).to_numpy() for F in frames] for c in cats}
    for c in cats:
        encode(f"__te_{c}", keyed[c])
    combos: list[tuple] = []
    names = sorted(cats, key=str)
    for order in range(2, CATINT_MAX_ORDER + 1):
        add = list(combinations(names, order))
        room = CATINT_MAX_NEW - len(combos)
        if len(add) > room:
            add = [add[i] for i in sorted(rng.choice(len(add), room, replace=False))]
        combos += add
        if len(combos) >= CATINT_MAX_NEW:
            break
    n_int = 0
    for g in combos:
        keys = [np.asarray(["\x1f".join(map(str, t)) for t in zip(*[keyed[c][f_i] for c in g])], dtype=object)
                for f_i in range(len(frames))]
        if pd.Series(keys[0]).value_counts().max() < CATINT_MIN_COUNT:
            continue
        encode("__te_" + "&".join(map(str, g)), keys)
        n_int += 1
    group_cats = [c for c in _categorical(X_tr) if X_tr[c].notna().any()]
    nums = [c for c in _numeric(X_tr) if X_tr[c].nunique() >= GROUP_MIN_NUM_CARD]
    nums = sorted(nums, key=lambda c: (-X_tr[c].nunique(), str(c)))
    n_group = 0
    for c in _rank_cats(X_tr, group_cats):
        for a in nums:
            if 2 * (n_group + 1) > GROUP_MAX:
                break
            g = pd.DataFrame({"k": X_tr[c].astype(object).to_numpy(), "v": X_tr[a].to_numpy(float)}).dropna()
            means = g.groupby("k")["v"].mean()
            dist = {key: np.sort(v.to_numpy()) for key, v in g.groupby("k")["v"]}
            overall = float(np.nanmean(X_tr[a].to_numpy(float))) if X_tr[a].notna().any() else 0.0
            for f_i, F in enumerate(frames):
                keys = F[c].astype(object).to_numpy()
                vals = F[a].to_numpy(float)
                ref = pd.Series(keys).map(means).to_numpy(float)
                ref = np.where(np.isfinite(ref), ref, overall)
                new[f_i][f"__g_{a}@{c}_ratio"] = vals / (ref + GROUP_EPS)
                pr = np.full(len(F), np.nan)
                for i, (kk, v) in enumerate(zip(keys, vals)):
                    arr = dist.get(kk)
                    if arr is not None and arr.size and np.isfinite(v):
                        pr[i] = np.searchsorted(arr, v, side="right") / arr.size
                new[f_i][f"__g_{a}@{c}_pct"] = pr
            n_group += 1
    keep = spearman_keep(new[0], T)
    if len(keep) < len(new[0]):
        new = [{c: cols[c] for c in keep} for cols in new]
    out = _attach(frames, new, "catprep")
    return out[0], out[1:], (f"catprep: {len(cats)} encoded, {n_int} interactions, {n_group} group pairs, "
                             f"{len(new[0])} columns")


# ---------------------------------------------------------------------------------------------------- LightAutoML
LAMA_SUBSAMPLE = 100000
LAMA_BINS = 32                                      # QuantileBinning(nbins=32)
LAMA_RULES = dict(numeric_unique_rate=0.999, max_to_3rd_rate=1.1, binning_enc_rate=2.0, raw_decr_rate=1.1,
                  max_score_rate=0.2, abs_score_val=0.04)  # calc_encoding_rules defaults
LAMA_FREQ_RATE = 1.3                                # rule_based_roles_guess: freq_rule
AUTOTYPE_MAX_LEVELS = 255


def ginic(actual: np.ndarray, pred: np.ndarray) -> float:
    """LightAutoML ``ginic`` (denormalised Gini), with a stable sort for determinism."""
    n = len(actual)
    a_s = actual[np.argsort(pred, kind="stable")]
    s = a_s.sum()
    if n == 0 or s == 0:
        return 0.0
    return float((a_s.cumsum().sum() / s - (n + 1) / 2.0) / n)


def gini_normalized(T: np.ndarray, P: np.ndarray, ok: np.ndarray) -> float:
    """Mean over target columns of |normalised Gini| on the rows ``ok`` (LightAutoML ``gini_normalized``).
    ``P`` has one column or one per target column."""
    out = []
    for j in range(T.shape[1]):
        a, p = T[ok, j], P[ok, j if P.shape[1] > 1 else 0]
        if a.min() < 0:  # Gini needs a non-negative actual; a shift leaves the ranking unchanged
            a = a - a.min()
        g = ginic(a, a)
        out.append(abs(ginic(a, p) / g) if g else 0.0)
    return float(np.mean(out)) if out else 0.0


def _freq_map(values: np.ndarray) -> dict:
    s = pd.Series(values, dtype=object).dropna()
    return s.value_counts().to_dict()


def autotype_stats(X_tr: Any, y_tr: np.ndarray, k: int, regression: bool, seed: int) -> pd.DataFrame:
    """LightAutoML ``get_numeric_roles_stat`` on the training rows: Gini of the raw value, of the out-of-fold target
    encoding of its quantile bin and of the value as a category, and of its frequency."""
    nums = _numeric(X_tr)
    y_tr = np.asarray(y_tr)
    X, y = X_tr, y_tr
    if len(X) > LAMA_SUBSAMPLE:
        idx = np.random.RandomState((seed + 1) % (2**31)).permutation(len(X))[:LAMA_SUBSAMPLE]
        X, y = X.iloc[idx], y[idx]
    T = target_matrix(y, k, regression)
    folds = _folds(len(X), y, regression, seed)
    rows = []
    for c in nums:
        v = X[c].to_numpy(float)
        ok = ~np.isnan(v)
        if ok.sum() < 10:
            continue
        vals, counts = np.unique(v[ok], return_counts=True)
        raw = gini_normalized(T, v.reshape(-1, 1), ok)
        edges = np.unique(np.nanquantile(v[ok], np.linspace(0, 1, LAMA_BINS + 1)[1:-1]))
        binned_codes = np.searchsorted(edges, np.where(ok, v, 0.0), side="right")
        enc_b, _ = oof_te(binned_codes, len(edges) + 1, T, folds, [])
        codes = np.searchsorted(vals, np.where(ok, v, vals[0]))
        enc_e, _ = oof_te(codes, len(vals), T, folds, [])
        fmap = dict(zip(vals.tolist(), counts.tolist()))
        freq = np.asarray([fmap.get(x, 1) if np.isfinite(x) else 1 for x in v], dtype=float)
        rows.append({"col": c, "unique": len(vals), "unique_rate": len(vals) / len(X), "raw_scores": raw,
                     "binned_scores": gini_normalized(T, enc_b, ok), "encoded_scores": gini_normalized(T, enc_e, ok),
                     "freq_scores": gini_normalized(T, freq.reshape(-1, 1), ok)})
    return pd.DataFrame(rows).set_index("col") if rows else pd.DataFrame()


def autotype_categories(stat: pd.DataFrame) -> tuple[list, list]:
    """LightAutoML ``calc_encoding_rules`` + ``rule_based_roles_guess``: columns no rule keeps numeric become
    categorical; of those, the ones where frequency encoding beats label encoding by 1.3x also get a frequency
    column. Returns (categorical columns, frequency columns)."""
    if stat.empty:
        return [], []
    r = LAMA_RULES
    S = stat[["raw_scores", "binned_scores", "encoded_scores", "freq_scores"]].to_numpy(float)
    top = S.argsort(axis=1)[:, ::-1]
    srt = np.take_along_axis(S, top, axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        to3, to2 = srt[:, 0] / srt[:, 2], srt[:, 0] / srt[:, 1]
        best = S.max(axis=1)
        rate = best / best.max() if best.max() > 0 else np.zeros_like(best)
    rules = np.column_stack([
        top[:, 0] == 0,
        top[:, :1].sum(axis=1) == 1,
        stat["unique"].to_numpy() <= 2,
        stat["unique_rate"].to_numpy() > r["numeric_unique_rate"],
        to3 < r["max_to_3rd_rate"],
        (top[:, 0] == 1) & (to3 > r["binning_enc_rate"]),
        (top[:, 1] == 0) & (to2 < r["raw_decr_rate"]),
        (rate < r["max_score_rate"]) | (best < r["abs_score_val"]),
    ])
    is_cat = ~rules.any(axis=1) & (stat["unique"].to_numpy() <= AUTOTYPE_MAX_LEVELS)
    cats = [c for c, flag in zip(stat.index, is_cat) if flag]
    with np.errstate(divide="ignore", invalid="ignore"):
        freq_rule = stat["freq_scores"].to_numpy(float) / stat["encoded_scores"].to_numpy(float) > LAMA_FREQ_RATE
    freq = [c for c, flag, f in zip(stat.index, is_cat, freq_rule) if flag and f]
    return cats, freq


# ---------------------------------------------------------------------------------------------------- MLJAR
PROBE_FOLDS = 3
PROBE_REPEATS, PROBE_PI_SEED = 5, 12  # sklearn permutation_importance(n_repeats=5, random_state=12)
PROBE_NAME = "__random_probe"


def _probe_scorer(k: int, regression: bool) -> Any:
    def score(est: Any, X: Any, y: np.ndarray) -> float:
        if regression:
            return -float(np.mean((np.asarray(est.predict(X), float) - y) ** 2))
        P = np.full((len(X), k), 1e-15)
        P[:, [int(c) for c in est.classes_]] = np.clip(est.predict_proba(X), 1e-15, 1.0)
        P = P / P.sum(axis=1, keepdims=True)
        return float(np.mean(np.log(P[np.arange(len(y)), y.astype(int)])))
    return score


def probe_drop(X_tr: Any, y_tr: np.ndarray, k: int, regression: bool, seed: int, threads: int) -> list:
    """MLJAR random-probe selection on ``X_tr``'s rows: columns whose permutation importance is at or below the
    random probe's (plus 1e-6) in at least half of the inner-fold LightGBM models. Never drops every column."""
    import lightgbm as lgb
    from sklearn.inspection import permutation_importance
    y_tr = np.asarray(y_tr)
    rng = np.random.default_rng(seed % (2**32))
    Xp = X_tr.copy()
    Xp[PROBE_NAME] = rng.random(len(Xp)) * 2.0 - 1.0
    counter = pd.Series(0, index=Xp.columns, dtype=int)
    mean_imp = pd.Series(0.0, index=Xp.columns)
    folds = _folds(len(Xp), y_tr, regression, seed + 3, PROBE_FOLDS)
    for a, b in folds:
        cls = lgb.LGBMRegressor if regression else lgb.LGBMClassifier
        est = cls(n_estimators=200, learning_rate=0.1, num_leaves=31, colsample_bytree=0.8,
                  random_state=seed % (2**31), n_jobs=threads, verbose=-1)
        est.fit(Xp.iloc[a], y_tr[a])
        Xv, yv = Xp.iloc[b], y_tr[b]
        rows, cols = Xv.shape
        sub = 100 if cols > 5000 and rows > 100 else (1000 if cols > 50 and rows * cols > 200000 and rows > 1000 else 0)
        if sub:
            pick = np.sort(np.random.default_rng(PROBE_PI_SEED).choice(rows, sub, replace=False))
            Xv, yv = Xv.iloc[pick], yv[pick]
        imp = permutation_importance(est, Xv, yv, scoring=_probe_scorer(k, regression), n_repeats=PROBE_REPEATS,
                                     random_state=PROBE_PI_SEED, n_jobs=1)["importances_mean"]
        imp = pd.Series(imp, index=Xp.columns)
        counter += (imp <= max(0.0, imp[PROBE_NAME]) + 1e-6).astype(int)
        mean_imp += imp / len(folds)
    drop = [c for c in X_tr.columns if counter[c] >= len(folds) / 2.0]
    if len(drop) == X_tr.shape[1]:
        drop.remove(mean_imp[list(X_tr.columns)].idxmax())
    return drop


# ---------------------------------------------------------------------------------------------------- DataLayer
class DataLayer:
    """The global data options (auto-typing, frequency encoding, random-probe selection), applied to every level-1
    member's frames inside ``prep``. Decisions are fitted on the rows ``prep`` trains on (each CV fold, the screen
    subsample, the refit's all rows) and cached per row set; they are only applied to the other frames."""

    def __init__(self, *, auto_typing: bool, freq_encoding: bool, probe_select: bool, probe_min_cols: int,
                 k: int, regression: bool, seed: int, threads: int) -> None:
        self.auto_typing, self.freq_encoding, self.probe_select = auto_typing, freq_encoding, probe_select
        self.probe_min_cols = probe_min_cols
        self.k, self.regression, self.seed, self.threads = k, regression, seed, threads
        self._cache: dict[Any, dict] = {}
        self.notes: list[str] = []
        self.fits: list[tuple] = []  # (training index, sizes of the other frames): read by the leakage test

    @staticmethod
    def active(config: Any) -> bool:
        return bool(getattr(config, "auto_typing", False) or getattr(config, "freq_encoding", False)
                    or getattr(config, "probe_select", False))

    def _fit(self, X: Any, y: np.ndarray) -> dict:
        d: dict[str, Any] = {"cat": {}, "freq": {}, "drop": []}
        if self.auto_typing:
            cats, freq_cols = autotype_categories(autotype_stats(X, y, self.k, self.regression, self.seed))
            d["cat"] = {c: sorted(np.unique(X[c].dropna().to_numpy(float)).tolist()) for c in cats}
            d["freq"].update({c: _freq_map(X[c].to_numpy(float)) for c in freq_cols})
        X1 = self._apply_types(X, d)
        if self.freq_encoding:
            d["freq"].update({c: _freq_map(X1[c].astype(object).to_numpy()) for c in _categorical(X1)
                              if c not in d["freq"]})
        if self.probe_select and X1.shape[1] >= self.probe_min_cols:
            d["drop"] = probe_drop(self._apply_freq(X1, d), y, self.k, self.regression, self.seed, self.threads)
        self.notes.append(f"data layer: {len(d['cat'])} auto-typed, {len(d['freq'])} frequency, "
                          f"{len(d['drop'])} probe-dropped of {X.shape[1]}")
        return d

    @staticmethod
    def _apply_types(F: Any, d: dict) -> Any:
        if not d["cat"]:
            return F
        F = F.copy()
        for c, levels in d["cat"].items():
            F[c] = pd.Categorical(F[c].to_numpy(float), categories=levels)
        return F

    @staticmethod
    def _apply_freq(F: Any, d: dict) -> Any:
        if not d["freq"]:
            return F
        add = {}
        for c, fmap in d["freq"].items():
            vals = F[c].to_numpy(float) if not isinstance(F[c].dtype, pd.CategoricalDtype) else F[c].astype(object).to_numpy()
            add[f"__freq_{c}"] = np.asarray([fmap.get(v, 1) if v == v and v is not None else 1 for v in vals], float)
        return pd.concat([F, pd.DataFrame(add, index=F.index).astype("float32")], axis=1)

    def transform(self, F: Any, d: dict) -> Any:
        F = self._apply_freq(self._apply_types(F, d), d)
        return F.drop(columns=[c for c in d["drop"] if c in F.columns]) if d["drop"] else F

    def __call__(self, rows: np.ndarray | None, y_rows: np.ndarray, Xr: Any, parts: Sequence[Any]) -> tuple[Any, list]:
        key = None if rows is None else (len(rows), hash(np.asarray(rows).tobytes()))
        self.fits.append((Xr.index.to_numpy(), [p.index.to_numpy() for p in parts]))
        if key not in self._cache:
            self._cache[key] = self._fit(Xr, np.asarray(y_rows))
        d = self._cache[key]
        return self.transform(Xr, d), [self.transform(p, d) for p in parts]
