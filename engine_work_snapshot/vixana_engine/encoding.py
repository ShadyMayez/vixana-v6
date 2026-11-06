"""Frame building and feature encoding shared by every learner.

Consolidated from the frozen research cores (``research_core_v2._frame``; ``_plumb``, ``prepare``,
``target_encode`` and helpers, ``_robust_pre`` and ``_xgb_frame`` from ``research_core_v5_5_1``, byte-identical
in ``research_core_v5_7``). Function bodies are verbatim. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

HIGH_CARDINALITY = 32
HGB_MAX_LEVELS = 255  # HistGradientBoosting raises on categoricals with more levels
TE_FOLDS, TE_SMOOTHING = 5, 10.0
INDICATOR_FAMILIES = ("linear", "extra_trees", "random_forest")


def _frame(features: Mapping[str, Sequence[Any]], categories: dict[str, list[str]] | None) -> tuple[pd.DataFrame, dict]:
    df = pd.DataFrame({c: list(v) for c, v in sorted(features.items())})
    if categories is None:
        categories = {c: sorted({str(x) for x in df[c].dropna()}) for c in df.columns if df[c].dtype == object}
    for c in df.columns:
        if c in categories:
            df[c] = pd.Categorical(df[c].astype("string"), categories=categories[c])
        else:
            df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    return df, categories


def _plumb(family: str) -> str:
    """Fitting/prediction path: Random Forest uses Extra Trees' ordinal view and chunked growth; k-NN uses
    the linear model's pipeline path."""
    return {"random_forest": "extra_trees", "knn": "linear"}.get(family, family)


def _te_columns(y: np.ndarray, k: int, regression: bool) -> np.ndarray:
    """Encoding targets: the (possibly log) target for regression, P(class 1) for binary, one-hot for multiclass."""
    if regression:
        return y.reshape(-1, 1).astype(float)
    if k == 2:
        return (y == 1).astype(float).reshape(-1, 1)
    return np.eye(k)[y]


def _te_map(codes: np.ndarray, T: np.ndarray, levels: int, prior: np.ndarray) -> np.ndarray:
    """Smoothed per-level means; level ``levels`` stands for missing/unseen and maps to the prior."""
    sums = np.zeros((levels + 1, T.shape[1]))
    np.add.at(sums, codes, T)
    counts = np.bincount(codes, minlength=levels + 1)[:, None].astype(float)
    table = (sums + TE_SMOOTHING * prior) / (counts + TE_SMOOTHING)
    table[levels] = prior
    return table


def prepare(family: str, X_train: Any, y_train: np.ndarray, others: Sequence[Any], k: int, regression: bool,
            seed: int) -> tuple[Any, list]:
    """F: fit feature preparation on ``X_train`` only and apply it to ``others``."""
    frames = [X_train.copy()] + [o.copy() for o in others]
    if family in INDICATOR_FAMILIES:
        for c in X_train.columns:
            if X_train[c].isna().any():
                for f in frames:
                    f[f"{c}__missing"] = f[c].isna().astype(float).to_numpy()
    if family == "catboost":
        return frames[0], frames[1:]
    return target_encode(frames, y_train, k, regression, seed, HIGH_CARDINALITY)


def target_encode(frames: list, y_train: np.ndarray, k: int, regression: bool, seed: int,
                  threshold: int) -> tuple[Any, list]:
    """F2: categoricals of ``frames[0]`` with more than ``threshold`` levels become out-of-fold target means."""
    import pandas as pd
    from sklearn.model_selection import KFold

    X_train = frames[0]
    high = [c for c in X_train.columns if isinstance(X_train[c].dtype, pd.CategoricalDtype)
            and len(X_train[c].cat.categories) > threshold]
    if not high:
        return frames[0], frames[1:]
    T = _te_columns(y_train, k, regression)
    prior = T.mean(axis=0)
    inner = list(KFold(min(TE_FOLDS, len(T)), shuffle=True, random_state=seed % (2**31)).split(T))
    added: list[dict[str, np.ndarray]] = [{} for _ in frames]
    for c in high:
        levels = len(X_train[c].cat.categories)
        codes = [np.where(f[c].cat.codes.to_numpy() < 0, levels, f[c].cat.codes.to_numpy()) for f in frames]
        enc = [np.zeros((len(f), T.shape[1])) for f in frames]
        for tr, va in inner:
            enc[0][va] = _te_map(codes[0][tr], T[tr], levels, prior)[codes[0][va]]
        table = _te_map(codes[0], T, levels, prior)
        for i in range(1, len(frames)):
            enc[i] = table[codes[i]]
        for cols, e in zip(added, enc):
            cols.update({f"{c}__te{j}": e[:, j] for j in range(T.shape[1])})
    frames = [pd.concat([f.drop(columns=high), pd.DataFrame(cols, index=f.index)], axis=1)
              for f, cols in zip(frames, added)]
    return frames[0], frames[1:]


def _robust_pre(task_type: str) -> Any:
    """RealMLP numeric preprocessing: median impute, robust scaling, smooth clipping to about ±3; one-hot."""
    from sklearn.compose import make_column_selector, make_column_transformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, RobustScaler
    clip = FunctionTransformer(lambda z: z / np.sqrt(1 + (z / 3) ** 2))
    return make_column_transformer(
        (make_pipeline(SimpleImputer(strategy="median"), RobustScaler(), clip), make_column_selector(dtype_include="number")),
        (make_pipeline(SimpleImputer(strategy="most_frequent"),
                       OneHotEncoder(handle_unknown="ignore", min_frequency=10, sparse_output=False)),
         make_column_selector(dtype_include="category")),
    )


def _xgb_frame(X: Any) -> Any:
    """XGBoost rejects categoricals without levels (all missing in training): pass them as numeric NaN."""
    import pandas as pd
    empty = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype) and len(X[c].cat.categories) == 0]
    return X.assign(**{c: np.nan for c in empty}) if empty else X
