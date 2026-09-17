"""Phase 8 — point-in-time enrichment.

A flat learning curve means more ROWS will not help. Enrichment adds COLUMNS, which is
why the plan makes it the largest lever precisely when the curve is flat.

Every enriched feature carries a stated availability rule and a proof that it precedes
the label. The cut is PER-ROW, never global: a "historical average" computed over the
whole dataset contains the future of every row that is not last, and it is the fastest
route to a leak that looks like a feature.

Column roles arrive as parameters. This module names no column of any study.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd


class EnrichmentError(ValueError):
    """An enriched feature cannot be built safely."""


class AvailabilityViolation(EnrichmentError):
    """A feature used information not available before the label."""


@dataclass(frozen=True)
class EnrichedFeature:
    name: str
    availability_rule: str
    depends_on: tuple[str, ...]
    pass_class: str


def prior_period_group_rate(
    frame: pd.DataFrame,
    labels: pd.Series,
    *,
    group_column: str,
    time_column: str,
    smoothing: float = 20.0,
    permitted_positions: Sequence[int] | None = None,
) -> pd.Series:
    """Rate of the positive class for a row's group, over STRICTLY EARLIER periods only.

    The cut is evaluated per row against that row's own period. A row in the earliest
    period has no prior evidence at all and receives NaN -- any number there could only
    have come from its own period or a later one. NaN is the honest answer and GBDTs
    consume it natively.

    ``permitted_positions`` restricts which rows may CONTRIBUTE their labels -- pass the
    training positions of a fold and the statistic is both point-in-time and fold-safe.
    """
    for column in (group_column, time_column):
        if column not in frame.columns:
            raise EnrichmentError(f"missing declared column {column!r}")
    allowed = (
        np.zeros(len(frame), dtype=bool)
        if permitted_positions is not None
        else np.ones(len(frame), dtype=bool)
    )
    if permitted_positions is not None:
        allowed[list(permitted_positions)] = True

    y = np.asarray(labels, dtype=float)
    groups = frame[group_column].to_numpy()
    times = frame[time_column].to_numpy()

    # Aggregate contributions by (group, period) once, then accumulate forward. Doing this
    # per row would be quadratic and, worse, easy to get subtly wrong at the boundary.
    contrib: dict[tuple[Any, Any], list[float]] = {}
    for position in np.flatnonzero(allowed):
        key = (groups[position], times[position])
        entry = contrib.setdefault(key, [0.0, 0.0])
        entry[0] += y[position]
        entry[1] += 1.0

    periods = sorted(set(times))
    cumulative: dict[Any, dict[Any, tuple[float, float]]] = {}
    # The fallback prior must ALSO be point-in-time. Computing it over every row -- the
    # obvious implementation -- makes a first-period row's value depend on labels from
    # periods that had not happened yet, which is a leak that looks exactly like a
    # feature. Its own test caught this.
    prior_at: dict[Any, float] = {}
    running: dict[Any, tuple[float, float]] = {}
    seen_total = seen_count = 0.0
    for period in periods:
        # Snapshot BEFORE folding this period in: rows in `period` see only earlier ones.
        cumulative[period] = dict(running)
        prior_at[period] = (seen_total / seen_count) if seen_count > 0 else float("nan")
        for (group, time_value), (total, count) in contrib.items():
            if time_value != period:
                continue
            previous = running.get(group, (0.0, 0.0))
            running[group] = (previous[0] + total, previous[1] + count)
            seen_total += total
            seen_count += count

    values = np.full(len(frame), np.nan, dtype=float)
    for position in range(len(frame)):
        period = times[position]
        prior = prior_at[period]
        total, count = cumulative[period].get(groups[position], (0.0, 0.0))
        denominator = count + smoothing
        if denominator <= 0 or np.isnan(prior):
            # No earlier evidence at all. NaN is the honest answer -- a value here could
            # only come from the row's own period or later. GBDTs handle it natively.
            values[position] = np.nan if count <= 0 else total / count
        else:
            values[position] = (total + smoothing * prior) / denominator
    return pd.Series(values, index=frame.index, name=f"{group_column}__prior_rate")


def rank_within_period(
    frame: pd.DataFrame, value_column: str, *, time_column: str
) -> pd.Series:
    """Cohort strength: a row's position within its own period, not its absolute value.

    Uses only rows sharing the period, so no future information enters. Pass A with
    respect to the label -- it never touches the target.
    """
    for column in (value_column, time_column):
        if column not in frame.columns:
            raise EnrichmentError(f"missing declared column {column!r}")
    return (
        frame.groupby(time_column)[value_column]
        .rank(pct=True)
        .rename(f"{value_column}__rank_in_{time_column}")
    )


def normalise_within_group(
    frame: pd.DataFrame, value_column: str, *, group_column: str
) -> pd.Series:
    """Contextual normalisation: a measurement means different things per group.

    Label-free, so it carries no availability risk, but it IS a statistic over other rows
    and is therefore Pass B when the group statistics are estimated per fold.
    """
    for column in (value_column, group_column):
        if column not in frame.columns:
            raise EnrichmentError(f"missing declared column {column!r}")
    grouped = frame.groupby(group_column)[value_column]
    mean = grouped.transform("mean")
    sd = grouped.transform("std").replace(0.0, np.nan)
    return ((frame[value_column] - mean) / sd).rename(
        f"{value_column}__z_in_{group_column}"
    )


def temporal_probe(
    build: Callable[[pd.DataFrame, pd.Series], pd.Series],
    frame: pd.DataFrame,
    labels: pd.Series,
    *,
    seed: int = 42,
) -> dict[str, Any]:
    """Shuffling a row's OWN label must not change its feature value.

    If it does, the feature saw the label. This is the cheapest of the three probes and
    catches the most common enrichment mistake.
    """
    rng = np.random.default_rng(seed)
    original = np.asarray(build(frame, labels), dtype=float)
    permuted = pd.Series(rng.permutation(np.asarray(labels)), index=labels.index)
    shuffled = np.asarray(build(frame, permuted), dtype=float)
    changed = int(np.sum(~np.isclose(original, shuffled, equal_nan=True)))
    return {
        "rows_changed_under_label_permutation": changed,
        "n": len(frame),
        "label_free": changed == 0,
    }


def future_cut_probe(
    score_with_correct_cut: Callable[[], float],
    score_with_later_cut: Callable[[], float],
) -> dict[str, Any]:
    """A deliberately WRONG (later) cut should score HIGHER.

    If it does not, the cut is not doing anything and the feature may carry no temporal
    information at all -- in which case its point-in-time framing is decoration.
    """
    correct = float(score_with_correct_cut())
    later = float(score_with_later_cut())
    return {
        "correct_cut": correct,
        "later_cut": later,
        "delta": later - correct,
        "cut_is_load_bearing": later > correct,
    }
