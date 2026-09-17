"""Numeric dtype downcasting, applied once at the data-load boundary.

Item 5 of the resource-efficiency plan. Uses pandas' own range-checking
downcast primitive (`pd.to_numeric(..., downcast=...)`) rather than an
unconditional `.astype()`, so a value outside the smaller dtype's range is
never silently corrupted.
"""
from __future__ import annotations

import pandas as pd


def reduce_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        series = out[col]
        if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue
        if pd.api.types.is_integer_dtype(series):
            out[col] = pd.to_numeric(series, downcast="integer")
        elif pd.api.types.is_float_dtype(series):
            out[col] = pd.to_numeric(series, downcast="float")
    return out
