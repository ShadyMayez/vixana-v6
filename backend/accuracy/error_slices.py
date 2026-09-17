"""Phases 12 and 14 — error slicing, specialists, and robustness.

Phase 12's real product is not a specialist. On a search partition this size a
position-specific model has a few hundred training rows, so the default answer is no and
the rejections are the informative part. The slice table's actual job is to feed Phase 7:
a persistent deficit on a slice is a FEATURE hypothesis before it is a model hypothesis.

A slice with n < 50 has an interval wide enough to hide anything, so every slice number
is reported with its n and its interval, and ``actionable`` is false below that size.

Phase 14 adds the perturbations, and the rule that matters: a finalist whose advantage
disappears under seed variation is not a finalist. Worst-slice accuracy is reported
alongside the mean, because a model whose mean holds while one slice collapses has moved
its errors somewhere less visible.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd

MIN_ACTIONABLE_SLICE = 50


class SliceError(ValueError):
    """The slice analysis cannot be performed safely."""


@dataclass(frozen=True)
class SliceResult:
    name: str
    value: str
    n: int
    balanced_accuracy: float | None
    ci_half_width: float | None
    actionable: bool
    note: str = ""


def _wilson_half_width(accuracy: float, n: int, z: float = 1.96) -> float:
    if n <= 0:
        return float("nan")
    return z * float(np.sqrt(max(accuracy * (1 - accuracy), 1e-12) / n))


def slice_table(
    frame: pd.DataFrame,
    truth: Sequence[int],
    predictions: Sequence[int],
    *,
    slice_columns: Sequence[str],
    min_actionable: int = MIN_ACTIONABLE_SLICE,
) -> list[SliceResult]:
    """Per-slice balanced accuracy with n and interval.

    ``slice_columns`` is supplied by the caller from the study manifest. This module never
    decides which columns define a slice, because that is a property of the study.
    """
    y = np.asarray(truth, dtype=int)
    p = np.asarray(predictions, dtype=int)
    if not (len(y) == len(p) == len(frame)):
        raise SliceError("frame, truth and predictions must be the same length")
    from sklearn.metrics import balanced_accuracy_score

    results: list[SliceResult] = []
    for column in slice_columns:
        if column not in frame.columns:
            continue
        for value, index in frame.groupby(column, dropna=False).groups.items():
            positions = frame.index.get_indexer(index)
            ys, ps = y[positions], p[positions]
            n = int(ys.size)
            if len(np.unique(ys)) < 2:
                results.append(SliceResult(
                    str(column), str(value), n, None, None, False,
                    "single-class slice; balanced accuracy undefined",
                ))
                continue
            score = float(balanced_accuracy_score(ys, ps))
            results.append(SliceResult(
                str(column), str(value), n, score, _wilson_half_width(score, n),
                n >= min_actionable,
                "" if n >= min_actionable else f"n < {min_actionable}; interval too wide to act on",
            ))
    return results


def probability_decile_table(
    truth: Sequence[int], probabilities: Sequence[float],
    predictions: Sequence[int] | None = None, *, deciles: int = 10
) -> list[SliceResult]:
    """Per-decile balanced accuracy, including where probability is uncertain.

    A decile is a slice under the Phase 12 contract, so it must report the governed
    metric rather than only its observed prevalence.  Callers can provide predictions
    from the frozen operating point; a 0.5 threshold is retained solely as a safe,
    explicit default for diagnostic use.
    """
    y = np.asarray(truth, dtype=int)
    p = np.asarray(probabilities, dtype=float)
    predicted = (p >= 0.5).astype(int) if predictions is None else np.asarray(predictions, dtype=int)
    if not (len(y) == len(p) == len(predicted)):
        raise SliceError("truth, probabilities and predictions must be the same length")
    from sklearn.metrics import balanced_accuracy_score

    edges = np.quantile(p, np.linspace(0, 1, deciles + 1))
    edges[-1] += 1e-9
    out: list[SliceResult] = []
    for i in range(deciles):
        mask = (p >= edges[i]) & (p < edges[i + 1])
        n = int(mask.sum())
        if n == 0:
            continue
        ys, ps = y[mask], predicted[mask]
        if len(np.unique(ys)) < 2:
            score, interval, note = None, None, "single-class slice; balanced accuracy undefined"
        else:
            score = float(balanced_accuracy_score(ys, ps))
            interval = _wilson_half_width(score, n)
            note = ""
        out.append(SliceResult(
            "probability_decile", f"d{i + 1}", n, score,
            interval, n >= MIN_ACTIONABLE_SLICE, note,
        ))
    return out


def missingness_count_table(
    frame: pd.DataFrame,
    truth: Sequence[int],
    predictions: Sequence[int],
    *,
    bins: Sequence[tuple[int, int | None]] = ((0, 0), (1, 2), (3, None)),
) -> list[SliceResult]:
    """Slice errors by the number of missing values in a row.

    The caller supplies the frame and can therefore exclude target, identity or other
    non-feature columns before the count is formed.
    """
    counts = frame.isna().sum(axis=1)
    labels = pd.Series(index=frame.index, dtype="object")
    for lower, upper in bins:
        label = f"{lower}+" if upper is None else (str(lower) if lower == upper else f"{lower}-{upper}")
        mask = counts >= lower if upper is None else (counts >= lower) & (counts <= upper)
        labels.loc[mask] = label
    sliced = pd.DataFrame({"missingness_count": labels}, index=frame.index)
    return slice_table(sliced, truth, predictions, slice_columns=["missingness_count"])


def category_frequency_band_table(
    frame: pd.DataFrame,
    truth: Sequence[int],
    predictions: Sequence[int],
    *,
    category_column: str,
    singleton_max: int = 1,
    rare_max: int = 5,
) -> list[SliceResult]:
    """Report singleton/rare/common category performance without fixture names."""
    if category_column not in frame:
        raise SliceError(f"category column {category_column!r} is not present")
    if singleton_max < 1 or rare_max < singleton_max:
        raise SliceError("frequency bands require 1 <= singleton_max <= rare_max")
    counts = frame[category_column].value_counts(dropna=False)
    frequencies = frame[category_column].map(counts)
    bands = np.where(
        frequencies <= singleton_max,
        "singleton",
        np.where(frequencies <= rare_max, "rare", "common"),
    )
    sliced = pd.DataFrame({"category_frequency_band": bands}, index=frame.index)
    return slice_table(sliced, truth, predictions, slice_columns=["category_frequency_band"])


def specialist_verdict(
    *,
    slice_name: str,
    specialist_scores: Sequence[float],
    pooled_scores_on_slice: Sequence[float],
    combined_overall: Sequence[float],
    pooled_overall: Sequence[float],
    k_folds: int,
) -> dict[str, Any]:
    """Both conditions required, and the default is no.

    A specialist that improves its slice and degrades the whole is not an improvement.
    """
    from backend.accuracy.data_audit import paired_mde

    on_slice = np.asarray(specialist_scores, dtype=float) - np.asarray(
        pooled_scores_on_slice, dtype=float
    )
    overall = np.asarray(combined_overall, dtype=float) - np.asarray(
        pooled_overall, dtype=float
    )
    slice_stats = paired_mde(on_slice, k_folds=k_folds)
    overall_stats = paired_mde(overall, k_folds=k_folds)
    beats_on_slice = slice_stats["mean_delta"] > slice_stats["paired_mde"]
    not_worse_overall = overall_stats["mean_delta"] > -overall_stats["paired_mde"]
    return {
        "slice": slice_name,
        "delta_on_slice": slice_stats["mean_delta"],
        "paired_mde_on_slice": slice_stats["paired_mde"],
        "delta_overall": overall_stats["mean_delta"],
        "paired_mde_overall": overall_stats["paired_mde"],
        "beats_pooled_on_slice": bool(beats_on_slice),
        "does_not_degrade_overall": bool(not_worse_overall),
        "promote": bool(beats_on_slice and not_worse_overall),
    }


def inject_missingness(
    frame: pd.DataFrame, rate: float, *, seed: int = 42, columns: Sequence[str] | None = None
) -> pd.DataFrame:
    """MCAR injection. Tests graceful degradation against collapse."""
    if not 0.0 <= rate < 1.0:
        raise SliceError("missingness rate must lie in [0, 1)")
    rng = np.random.default_rng(seed)
    out = frame.copy()
    for column in (columns if columns is not None else frame.columns):
        mask = rng.random(len(out)) < rate
        out.loc[mask, column] = np.nan
    return out


def inject_unseen_categories(
    frame: pd.DataFrame, columns: Sequence[str], *, rate: float = 0.1, seed: int = 42
) -> pd.DataFrame:
    """Category drift. Unseen-category handling must be defined, not incidental."""
    rng = np.random.default_rng(seed)
    out = frame.copy()
    for column in columns:
        if column not in out.columns:
            continue
        mask = rng.random(len(out)) < rate
        out.loc[mask, column] = "__UNSEEN__"
    return out


def inject_numeric_outliers(
    frame: pd.DataFrame, columns: Sequence[str], *, rate: float = 0.02,
    magnitude: float = 50.0, seed: int = 42,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    out = frame.copy()
    for column in columns:
        if column not in out.columns or not pd.api.types.is_numeric_dtype(out[column]):
            continue
        mask = rng.random(len(out)) < rate
        scale = float(out[column].std(skipna=True) or 1.0)
        out.loc[mask, column] = out[column].mean(skipna=True) + magnitude * scale
    return out


def temporal_holdout(
    frame: pd.DataFrame, *, time_column: str, fraction: float = 0.25
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Create an early-train / late-test robustness split without a hardcoded period."""
    if time_column not in frame:
        raise SliceError(f"time column {time_column!r} is not present")
    if not 0.0 < fraction < 1.0:
        raise SliceError("temporal holdout fraction must lie strictly between zero and one")
    ordered = frame.sort_values(time_column, kind="stable")
    holdout_count = max(1, int(np.ceil(len(ordered) * fraction)))
    return ordered.iloc[:-holdout_count].copy(), ordered.iloc[-holdout_count:].copy()


def row_subsample(frame: pd.DataFrame, fraction: float, *, seed: int = 42) -> pd.DataFrame:
    """Deterministically subsample rows for the Phase 14 stability perturbation."""
    if not 0.0 < fraction <= 1.0:
        raise SliceError("row subsample fraction must lie in (0, 1]")
    count = max(1, int(np.floor(len(frame) * fraction)))
    return frame.sample(n=count, random_state=seed, replace=False).sort_index()


def brittleness_verdict(
    finalist_by_seed: Mapping[int, float],
    runner_up_by_seed: Mapping[int, float],
    *,
    k_folds: int,
) -> dict[str, Any]:
    """A finalist whose advantage vanishes under seed variation is not a finalist.

    Selection uses the seed-averaged score with dispersion, never the best seed -- the
    discipline that would have caught a [0.5938 ... 1.0000] spread as a defect rather
    than reporting its mean.
    """
    from backend.accuracy.data_audit import paired_mde

    seeds = sorted(set(finalist_by_seed) & set(runner_up_by_seed))
    if len(seeds) < 2:
        raise SliceError("brittleness needs at least two shared seeds")
    deltas = np.array([finalist_by_seed[s] - runner_up_by_seed[s] for s in seeds])
    stats = paired_mde(deltas, k_folds=k_folds)
    finalist = np.array([finalist_by_seed[s] for s in seeds])
    return {
        "n_seeds": len(seeds),
        "finalist_mean": float(finalist.mean()),
        "finalist_sd": float(finalist.std(ddof=1)),
        "finalist_min": float(finalist.min()),
        "finalist_max": float(finalist.max()),
        "mean_advantage": stats["mean_delta"],
        "paired_mde": stats["paired_mde"],
        "advantage_survives_seed_sweep": bool(
            stats["mean_delta"] > stats["paired_mde"]
        ),
        "positive_seed_fraction": float((deltas > 0).mean()),
    }


def worst_slice(results: Sequence[SliceResult]) -> SliceResult | None:
    """Reported alongside the mean under every perturbation."""
    usable = [r for r in results if r.actionable and r.balanced_accuracy is not None]
    return min(usable, key=lambda r: r.balanced_accuracy) if usable else None
