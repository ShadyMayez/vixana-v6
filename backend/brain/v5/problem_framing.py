"""
Stage 1.1 — Problem Framing & Target Audit.

Determines:
1. Split Strategy: Time-aware split if temporal columns exist (Date, Year, Timestamp), else Stratified Random.
2. Cost Asymmetry: Cost ratio (false positive cost / false negative cost, default 1.0).
3. Target Nature Audit: Identifies binarized ordinal targets vs continuous targets.
"""

from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


def detect_problem_framing(
    df: pd.DataFrame,
    target_col: str,
    cost_ratio: float = 1.0,
    user_split_preference: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Detects dataset problem framing including temporal split recommendation and cost asymmetry.
    """
    control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", target_col}
    candidate_cols = [c for c in df.columns if c not in control_cols]

    # 1. Temporal column detection (Date, Year, Time, Timestamp, Created_At)
    time_cols: List[str] = []
    for col in candidate_cols:
        col_lower = str(col).lower()
        if any(k in col_lower for k in ("date", "year", "time", "timestamp", "created")):
            time_cols.append(col)

    split_strategy = "stratified_random"
    time_col_selected = None

    if user_split_preference in ("time_aware", "temporal"):
        split_strategy = "time_aware"
        time_col_selected = time_cols[0] if time_cols else candidate_cols[0]
    elif time_cols:
        # Auto-detect temporal sequence column
        for col in time_cols:
            series = df[col].dropna()
            if len(series) > 0:
                # If monotonically increasing or grouped years
                if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_datetime64_any_dtype(series):
                    split_strategy = "time_aware"
                    time_col_selected = col
                    break

    # 2. Target Nature Audit
    y = df[target_col].dropna()
    n_unique = y.nunique()

    is_regression = (n_unique > 20) or pd.api.types.is_float_dtype(y)
    is_flattened_ordinal = False

    if not is_regression and pd.api.types.is_numeric_dtype(y) and (y > 1).any():
        is_flattened_ordinal = True  # e.g. target contains raw ordinal values requiring binarization

    return {
        "split_strategy": split_strategy,
        "temporal_column": time_col_selected,
        "cost_ratio": float(cost_ratio),
        "is_cost_asymmetric": abs(float(cost_ratio) - 1.0) > 1e-4,
        "is_regression": is_regression,
        "is_flattened_ordinal": is_flattened_ordinal,
        "target_unique_count": int(n_unique),
    }
