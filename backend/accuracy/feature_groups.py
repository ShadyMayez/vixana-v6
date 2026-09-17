"""Phase 7 — fold-safe feature groups and counterfactual ablation.

Pass A is row-wise: computable from a single row, no statistic crosses rows, safe to
compute globally. Pass B estimates a parameter from data and is fitted inside the
training fold only.

The distinction is not bookkeeping. Winsorisation at a *fixed* percentile is Pass A;
winsorisation at a percentile *estimated from the data* is Pass B, and treating the second
as the first produced a 54% phantom improvement in earlier work.

One group carries a study-specific hazard that this module handles structurally rather
than by convention: **missing indicators are the cheapest listed gain and also the fastest
route to leaking a post-outcome column.** If a column is recorded only for rows that
experienced the outcome, its indicator is the outcome. ``build_missing_indicators`` takes
an explicit exclusion list and the caller is expected to pass Phase 4's post-outcome
candidates into it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd

PASS_A = "A"
PASS_B = "B"


class FeatureGroupError(ValueError):
    """A feature group cannot be built safely."""


class PassBoundaryViolation(FeatureGroupError):
    """A Pass B statistic was computed outside a training fold."""


@dataclass(frozen=True)
class FeatureGroup:
    """One named group, its pass class, and how to build it."""

    name: str
    pass_class: str
    build: Callable[..., pd.DataFrame]
    description: str = ""

    def __post_init__(self) -> None:
        if self.pass_class not in (PASS_A, PASS_B):
            raise FeatureGroupError(f"{self.name}: pass_class must be 'A' or 'B'")


def build_missing_indicators(
    frame: pd.DataFrame,
    *,
    exclude: Sequence[str] = (),
    min_rate: float = 0.01,
) -> pd.DataFrame:
    """Pass A. One binary per column with non-trivial missingness.

    ``exclude`` is not optional in spirit. A post-outcome column's indicator encodes the
    label directly, so passing Phase 4's candidates here is what keeps the cheapest gain
    from becoming the largest leak.
    """
    excluded = set(exclude)
    out = pd.DataFrame(index=frame.index)
    for column in frame.columns:
        if column in excluded:
            continue
        rate = float(frame[column].isna().mean())
        if rate < min_rate or rate >= 1.0:
            continue
        out[f"{column}__is_missing"] = frame[column].isna().astype(int)
    return out


def fit_rare_category_pooling(
    train: pd.DataFrame, columns: Sequence[str], *, min_count: int
) -> dict[str, set]:
    """Pass B fit. Categories at or below ``min_count`` in TRAINING become OTHER."""
    keep: dict[str, set] = {}
    for column in columns:
        counts = train[column].value_counts(dropna=False)
        keep[column] = set(counts[counts > min_count].index)
    return keep


def apply_rare_category_pooling(
    frame: pd.DataFrame, keep: Mapping[str, set], *, other: str = "__OTHER__"
) -> pd.DataFrame:
    out = frame.copy()
    for column, allowed in keep.items():
        if column in out.columns:
            out[column] = out[column].where(out[column].isin(allowed), other)
    return out


def fit_frequency_encoding(
    train: pd.DataFrame, columns: Sequence[str]
) -> dict[str, dict[Any, float]]:
    """Pass B fit. Frequencies come from the TRAINING fold only.

    The legacy pipeline computes this over the whole frame while a comment a few lines
    below asserts it does not, which is why the fit is explicit and separate here.
    """
    return {
        column: (train[column].value_counts(normalize=True)).to_dict()
        for column in columns
    }


def apply_frequency_encoding(
    frame: pd.DataFrame, maps: Mapping[str, Mapping[Any, float]], *, unseen: float = 0.0
) -> pd.DataFrame:
    out = pd.DataFrame(index=frame.index)
    for column, mapping in maps.items():
        if column in frame.columns:
            out[f"{column}__freq"] = frame[column].map(mapping).fillna(unseen).astype(float)
    return out


def fit_oof_target_encoding(
    train: pd.DataFrame,
    labels: pd.Series,
    columns: Sequence[str],
    *,
    inner_splits: int = 5,
    smoothing: float = 20.0,
    seed: int = 42,
) -> tuple[pd.DataFrame, dict[str, dict[Any, float]], float]:
    """Pass B, NESTED. The highest-risk encoding in the program.

    A target encoder fitted on the full training fold and applied to that same fold leaks:
    each row's own label contributes to its own encoded value. The encoding used *during
    training* is therefore produced out-of-fold within the training rows, while the map
    applied to validation is fitted on all training rows.

    Smoothing pulls low-count categories toward the global mean, which is what stops a
    singleton category from becoming a memorised label.
    """
    from sklearn.model_selection import StratifiedKFold

    prior = float(labels.mean())
    encoded = pd.DataFrame(index=train.index)
    inner = StratifiedKFold(n_splits=inner_splits, shuffle=True, random_state=seed)
    for column in columns:
        values = np.full(len(train), prior, dtype=float)
        for inner_train, inner_valid in inner.split(np.zeros(len(train)), labels):
            stats = labels.iloc[inner_train].groupby(
                train[column].iloc[inner_train].to_numpy()
            ).agg(["sum", "count"])
            smoothed = (stats["sum"] + smoothing * prior) / (stats["count"] + smoothing)
            mapped = train[column].iloc[inner_valid].map(smoothed).fillna(prior)
            values[inner_valid] = mapped.to_numpy(dtype=float)
        encoded[f"{column}__te"] = values

    full_maps: dict[str, dict[Any, float]] = {}
    for column in columns:
        stats = labels.groupby(train[column].to_numpy()).agg(["sum", "count"])
        smoothed = (stats["sum"] + smoothing * prior) / (stats["count"] + smoothing)
        full_maps[column] = smoothed.to_dict()
    return encoded, full_maps, prior


def apply_target_encoding(
    frame: pd.DataFrame, maps: Mapping[str, Mapping[Any, float]], prior: float
) -> pd.DataFrame:
    out = pd.DataFrame(index=frame.index)
    for column, mapping in maps.items():
        if column in frame.columns:
            out[f"{column}__te"] = frame[column].map(mapping).fillna(prior).astype(float)
    return out


def fit_winsorisation(
    train: pd.DataFrame, columns: Sequence[str], *, lower: float = 0.01, upper: float = 0.99
) -> dict[str, tuple[float, float]]:
    """Pass B. The percentiles are ESTIMATED, which is what makes this Pass B.

    A fixed clip at known physical bounds would be Pass A. A clip at the observed 1st and
    99th percentiles is a learned statistic and must be fitted in-fold.
    """
    return {
        column: (float(train[column].quantile(lower)), float(train[column].quantile(upper)))
        for column in columns
        if pd.api.types.is_numeric_dtype(train[column])
    }


def apply_winsorisation(
    frame: pd.DataFrame, bounds: Mapping[str, tuple[float, float]]
) -> pd.DataFrame:
    out = frame.copy()
    for column, (low, high) in bounds.items():
        if column in out.columns:
            out[column] = out[column].clip(low, high)
    return out


def counterfactual_ablation(
    score_with: Callable[[], Sequence[float]],
    score_without: Callable[[], Sequence[float]],
    *,
    k_folds: int,
) -> dict[str, Any]:
    """Paired per-fold deltas from identical folds and seeds.

    Not before/after. The two runs differ in exactly one thing -- the group -- so the
    per-fold difference is attributable to it. Reports directional consistency because a
    group that helps on one split and hurts on another is noise, not a feature.
    """
    from backend.accuracy.data_audit import paired_mde

    with_scores = np.asarray(list(score_with()), dtype=float)
    without_scores = np.asarray(list(score_without()), dtype=float)
    if with_scores.shape != without_scores.shape:
        raise FeatureGroupError("ablation runs produced different fold counts")
    deltas = with_scores - without_scores
    stats = paired_mde(deltas, k_folds=k_folds)
    positive = float((deltas > 0).mean())
    return {
        "mean_delta": stats["mean_delta"],
        "paired_mde": stats["paired_mde"],
        "sd_of_differences": stats["sd_of_differences"],
        "n_pairs": stats["n_pairs"],
        "directional_consistency": positive,
        "exceeds_mde": bool(abs(stats["mean_delta"]) > stats["paired_mde"]),
        "consistent": bool(positive >= 0.70),
        "promote": bool(
            abs(stats["mean_delta"]) > stats["paired_mde"]
            and positive >= 0.70
            and stats["mean_delta"] > 0
        ),
        "with_scores": with_scores.tolist(),
        "without_scores": without_scores.tolist(),
    }
