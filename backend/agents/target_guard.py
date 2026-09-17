from __future__ import annotations

from typing import Any

import pandas as pd
from pandas.api.types import is_numeric_dtype

CLASSIFICATION_HINTS = {
    "drafted",
    "survived",
    "churned",
    "accepted",
    "approved",
    "defaulted",
    "converted",
    "purchased",
    "clicked",
    "fraud",
}

# Canonical mapping from common text labels to binary 0/1.
# Keys must be lowercase; checked after .str.strip().str.lower().
_BINARY_TEXT_MAP: dict[str, int] = {
    "yes": 1, "no": 0,
    "y": 1, "n": 0,
    "true": 1, "false": 0,
    "1": 1, "0": 0,
    "t": 1, "f": 0,
    "drafted": 1, "undrafted": 0,
}

# The set used for fast membership tests (case-insensitive after lowering).
_VALID_BINARY_LOWER = {0, 1, True, False} | set(_BINARY_TEXT_MAP.keys())


def _near_binary_share(series: pd.Series) -> float:
    """Fraction of values that look like binary labels (case-insensitive)."""
    if series.empty:
        return 0.0
    normalised = series.copy()
    # Coerce everything to string-lower for text matching, but keep
    # numeric 0/1 as-is so they also match.
    str_vals = normalised.astype(str).str.strip().str.lower()
    return float(str_vals.isin(_VALID_BINARY_LOWER).mean())


class TargetGuard:
    def inspect(self, target: pd.Series, target_col: str, n_rows: int) -> dict[str, Any]:
        clean = target.dropna()
        unique_values = clean.nunique()
        target_name = target_col.lower()
        value_counts = clean.value_counts(normalize=True) if not clean.empty else pd.Series(dtype=float)
        near_binary = _near_binary_share(clean)
        max_value = float(pd.to_numeric(clean, errors="coerce").max()) if is_numeric_dtype(clean) or pd.to_numeric(clean, errors="coerce").notna().any() else None

        status = "ok"
        risk = ""
        action = ""
        inferred_task = "classification"
        warnings: list[str] = []

        if unique_values == 2 or near_binary > 0.95:
            inferred_task = "classification"
        elif unique_values <= max(20, int(n_rows * 0.02)):
            inferred_task = "classification"
        elif is_numeric_dtype(clean):
            inferred_task = "regression"
        else:
            inferred_task = "classification"

        index_like_max = max_value is not None and abs(max_value - (n_rows - 1)) <= 1
        mostly_binary_with_outliers = near_binary > 0.75 and unique_values > 10
        classification_hint = any(token in target_name for token in CLASSIFICATION_HINTS)

        if index_like_max or mostly_binary_with_outliers:
            status = "suspicious"
            risk = "target_may_contain_row_indices_or_mixed_binary_and_index_values"
            action = "stop_training_until_user_confirms_target_or_auto_repair_is_available"
            warnings.append("Target distribution suggests a mix of binary labels and row-index-like values.")
            if classification_hint:
                warnings.append("Target name suggests classification, but numeric values look corrupted.")
            inferred_task = "classification" if classification_hint or near_binary > 0.5 else inferred_task

        return {
            "target_status": status,
            "risk": risk,
            "recommended_action": action,
            "inferred_task": inferred_task,
            "warnings": warnings,
            "summary": {
                "unique_values": int(unique_values),
                "near_binary_share": round(near_binary, 6),
                "max_value": max_value,
                "n_rows": int(n_rows),
            },
        }

    def auto_repair_target(self, df: pd.DataFrame, target_col: str) -> tuple[pd.DataFrame, bool, str]:
        """Attempts to repair a suspicious target column.

        Strategy (in order):
        1. Try to **map** every value to 0/1 using the canonical text map
           (case-insensitive).  This avoids dropping rows.
        2. If mapping covers ≥95% of non-null values, keep mapped rows and
           drop only the truly unmappable remainder.
        3. Fall back to the old "drop invalid" logic only when mapping fails.

        Returns (repaired_df, was_repaired, message).
        """
        clean = df[target_col].dropna()
        if clean.empty:
            return df, False, "Target column is empty."

        # --- Attempt case-insensitive mapping first ---------------------------
        lowered = clean.astype(str).str.strip().str.lower()
        mapped = lowered.map(_BINARY_TEXT_MAP)
        # Numeric 0/1 that didn't go through the text map
        numeric_vals = pd.to_numeric(clean, errors="coerce")
        numeric_binary_mask = numeric_vals.isin([0, 1, 0.0, 1.0])
        mapped = mapped.fillna(numeric_vals.where(numeric_binary_mask))

        mappable_share = float(mapped.notna().mean())

        if mappable_share >= 0.95:
            # Apply the mapping to the full dataframe (including NaN rows)
            repaired = df.copy()
            lowered_full = repaired[target_col].astype(str).str.strip().str.lower()
            repaired[target_col] = lowered_full.map(_BINARY_TEXT_MAP)
            # Patch numeric 0/1 that the text map missed
            numeric_full = pd.to_numeric(df[target_col], errors="coerce")
            repaired[target_col] = repaired[target_col].fillna(
                numeric_full.where(numeric_full.isin([0, 1, 0.0, 1.0]))
            )
            unmappable_mask = repaired[target_col].isna() & df[target_col].notna()
            dropped = int(unmappable_mask.sum())
            if dropped > 0:
                repaired = repaired[~unmappable_mask].reset_index(drop=True)
            repaired[target_col] = repaired[target_col].astype(float).astype(int)
            mapped_count = int(len(repaired) - repaired[target_col].isna().sum())
            return repaired, True, (
                f"Mapped {mapped_count} target values to binary 0/1 (case-insensitive)."
                + (f" Dropped {dropped} truly unmappable rows." if dropped else "")
            )

        # --- Fallback: old logic (case-insensitive version) -------------------
        near_binary = _near_binary_share(clean)
        if near_binary > 0.75:
            valid_mask = lowered.isin(_VALID_BINARY_LOWER) | numeric_binary_mask
            full_lowered = df[target_col].astype(str).str.strip().str.lower()
            full_numeric = pd.to_numeric(df[target_col], errors="coerce")
            keep_mask = full_lowered.isin(_VALID_BINARY_LOWER) | full_numeric.isin([0, 1, 0.0, 1.0]) | df[target_col].isna()
            repaired_df = df[keep_mask].copy().reset_index(drop=True)
            dropped = len(df) - len(repaired_df)
            return repaired_df, True, f"Dropped {dropped} rows with invalid binary target values."

        # If it's not mostly binary, assume valid regression target
        return df, True, "Bypassed target guard: assumed valid target despite index-like max value."

    def repair_diagnostics(self, df: pd.DataFrame, target_col: str) -> dict[str, Any]:
        clean = df[target_col].dropna()
        lowered = clean.astype(str).str.strip().str.lower()
        numeric_vals = pd.to_numeric(clean, errors="coerce")
        valid_mask = lowered.isin(_VALID_BINARY_LOWER) | numeric_vals.isin([0, 1, 0.0, 1.0])
        invalid = clean[~valid_mask]
        numeric_invalid = pd.to_numeric(invalid, errors="coerce").dropna()
        sequential_index_like = False
        if not numeric_invalid.empty:
            values = numeric_invalid.astype(int).sort_values().to_list()
            sequential_index_like = values == list(range(values[0], values[0] + len(values)))
        return {
            "target_col": target_col,
            "row_count": int(len(df)),
            "valid_binary_count": int(valid_mask.sum()),
            "invalid_non_null_count": int(len(invalid)),
            "invalid_null_count": int(df[target_col].isna().sum()),
            "invalid_sample": [str(item) for item in invalid.head(20).to_list()],
            "sequential_index_like_invalid_values": sequential_index_like,
            "repair_policy": "map_text_labels_to_binary_then_drop_unmappable",
        }
