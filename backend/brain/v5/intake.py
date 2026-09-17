"""Target validation performed before V5 task inference.

This module deliberately excludes unrecoverable target corruption.  It never
attempts to infer or recreate labels from the remaining columns.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


_MIN_INDEX_MATCH_ROWS = 5
_MIN_INDEX_MATCH_FRACTION = 0.01


@dataclass(frozen=True)
class IntakeFinding:
    """A typed record describing one target-validation exclusion pattern."""

    pattern: str
    description: str
    row_count: int


@dataclass(frozen=True)
class IntakeReport:
    """The validated training frame and the exclusions that produced it."""

    frame: pd.DataFrame
    findings: list[IntakeFinding]
    excluded_row_count: int


def validate_target(
    df: pd.DataFrame,
    target_col: str,
    *,
    task_type: str | None = None,
) -> IntakeReport:
    """Exclude target values that cannot safely participate in a study.

    A positional-index match is only treated as corruption when it is
    systematic.  Individual matches are expected for ordinary binary labels
    at positions zero and one, so the detector requires both a five-row floor
    and a one-percent share of the supplied frame.
    """
    target = df[target_col]
    findings: list[IntakeFinding] = []
    excluded = pd.Series(False, index=df.index, dtype=bool)

    numeric_target = pd.to_numeric(target, errors="coerce")
    index_match_values = numeric_target.to_numpy(dtype=float, na_value=np.nan) == np.arange(len(df))
    index_match_threshold = max(
        _MIN_INDEX_MATCH_ROWS,
        int(np.ceil(len(df) * _MIN_INDEX_MATCH_FRACTION)),
    )
    systematic_index_match = pd.Series(False, index=df.index, dtype=bool)
    matching_positions = np.flatnonzero(index_match_values)
    run_starts = np.r_[0, np.flatnonzero(np.diff(matching_positions) != 1) + 1]
    run_stops = np.r_[run_starts[1:], len(matching_positions)]
    for start, stop in zip(run_starts, run_stops, strict=True):
        run_positions = matching_positions[start:stop]
        if len(run_positions) >= index_match_threshold:
            systematic_index_match.iloc[run_positions] = True

    systematic_index_match_count = int(systematic_index_match.sum())
    if systematic_index_match_count:
        excluded |= systematic_index_match
        findings.append(
            IntakeFinding(
                pattern="target_equals_positional_index",
                description=(
                    "Contiguous target values equal their positional index, "
                    "indicating an index written into the target column."
                ),
                row_count=systematic_index_match_count,
            )
        )

    declared_task = (task_type or "").strip().lower()
    if declared_task in {"binary", "binary_classification"}:
        remaining_target = target.loc[~excluded]
        missing_target = remaining_target.isna()
        missing_count = int(missing_target.sum())
        if missing_count:
            excluded.loc[missing_target.index[missing_target]] = True
            findings.append(
                IntakeFinding(
                    pattern="missing_binary_target",
                    description="Missing target values are invalid for a declared binary classification task.",
                    row_count=missing_count,
                )
            )

        non_missing_target = remaining_target.loc[~missing_target]
        if non_missing_target.nunique(dropna=True) > 2:
            valid_labels = set(non_missing_target.value_counts().head(2).index)
            invalid_binary = (~excluded) & ~target.isin(valid_labels)
            invalid_binary_count = int(invalid_binary.sum())
            if invalid_binary_count:
                excluded |= invalid_binary
                findings.append(
                    IntakeFinding(
                        pattern="invalid_binary_target_value",
                        description=(
                            "Target values outside the two observed binary labels "
                            "are invalid for a declared binary classification task."
                        ),
                        row_count=invalid_binary_count,
                    )
                )

    validated = df.loc[~excluded].copy()
    return IntakeReport(
        frame=validated,
        findings=findings,
        excluded_row_count=int(excluded.sum()),
    )
