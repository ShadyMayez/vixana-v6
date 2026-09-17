"""Domain Feature Engineer — Universal tabular + domain-specific features.

Adds engineered features based on:
1. Universal tabular patterns (pairwise ratios, interactions, binning, statistical)
2. Domain knowledge detected by physics_math KB or Sherlock's column analysis
3. Missingness patterns as signal (informative MNAR encoding)
"""

from __future__ import annotations

import logging
from itertools import combinations
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

COMBINE_DRILL_COLUMNS = [
    "Height",
    "Weight",
    "Sprint_40yd",
    "Split_10yd",
    "Vertical_Jump",
    "Bench_Press_Reps",
    "Broad_Jump",
    "Agility_3cone",
    "Shuttle",
]

LOWER_IS_BETTER_DRILLS = {
    "Sprint_40yd",
    "Split_10yd",
    "Agility_3cone",
    "Shuttle",
}


# ──────────────────────────────────────────────────────────────────────
# Universal Tabular Feature Engineering
# ──────────────────────────────────────────────────────────────────────

def engineer_pairwise_ratios(df: pd.DataFrame, numeric_cols: list[str], max_pairs: int = 15) -> pd.DataFrame:
    """Create pairwise ratio features for the most important numeric columns.

    Ratios capture relationships trees struggle to learn directly
    (e.g., BMI = weight/height², price-per-sqft = price/area).
    """
    df = df.copy()
    cols = [c for c in numeric_cols if c in df.columns][:6]  # Cap to avoid explosion
    count = 0
    for a, b in combinations(cols, 2):
        if count >= max_pairs:
            break
        safe_b = df[b].replace(0, np.nan)
        ratio = df[a] / safe_b
        if ratio.notna().sum() > len(df) * 0.3:  # Only keep if enough valid values
            df[f"{a}_div_{b}"] = ratio
            count += 1
    if count:
        logger.info("Added %d pairwise ratio features", count)
    return df


def engineer_interaction_terms(df: pd.DataFrame, numeric_cols: list[str], max_pairs: int = 10) -> pd.DataFrame:
    """Create multiplicative interaction features.

    Captures non-linear relationships between feature pairs
    that linear models can't discover.
    """
    df = df.copy()
    cols = [c for c in numeric_cols if c in df.columns][:5]
    count = 0
    for a, b in combinations(cols, 2):
        if count >= max_pairs:
            break
        product = df[a] * df[b]
        if product.notna().sum() > len(df) * 0.3:
            df[f"{a}_x_{b}"] = product
            count += 1
    if count:
        logger.info("Added %d interaction term features", count)
    return df


def engineer_statistical_features(df: pd.DataFrame, numeric_cols: list[str]) -> pd.DataFrame:
    """Add row-level statistical aggregation features.

    Row-level stats capture the overall 'profile' of each sample
    across its numeric columns.
    """
    df = df.copy()
    cols = [c for c in numeric_cols if c in df.columns]
    if len(cols) < 3:
        return df

    numeric_block = df[cols]
    df["__row_mean"] = numeric_block.mean(axis=1, skipna=True)
    df["__row_std"] = numeric_block.std(axis=1, skipna=True)
    df["__row_min"] = numeric_block.min(axis=1, skipna=True)
    df["__row_max"] = numeric_block.max(axis=1, skipna=True)
    df["__row_range"] = df["__row_max"] - df["__row_min"]
    df["__row_skew"] = numeric_block.skew(axis=1, skipna=True)

    logger.info("Added 6 row-level statistical features")
    return df


def engineer_binned_features(df: pd.DataFrame, numeric_cols: list[str], n_bins: int = 5) -> pd.DataFrame:
    """Create quantile-binned versions of numeric features.

    Binning helps linear models capture non-linear effects
    and reduces sensitivity to outliers.
    """
    df = df.copy()
    count = 0
    cols = [c for c in numeric_cols if c in df.columns]
    for col in cols:
        series = df[col].dropna()
        if len(series.unique()) < n_bins:
            continue
        try:
            binned = pd.qcut(df[col], q=n_bins, labels=False, duplicates="drop")
            if binned.notna().sum() > len(df) * 0.5:
                df[f"{col}__bin{n_bins}"] = binned.astype(float)
                count += 1
        except (ValueError, TypeError):
            continue
    if count:
        logger.info("Added %d quantile-binned features (bins=%d)", count, n_bins)
    return df


def engineer_log_features(df: pd.DataFrame, numeric_cols: list[str]) -> pd.DataFrame:
    """Add log-transformed versions of positive numeric features.

    Log transforms compress large ranges and help with skewed distributions.
    """
    df = df.copy()
    count = 0
    for col in numeric_cols:
        if col not in df.columns:
            continue
        series = df[col].dropna()
        if (series > 0).all() and series.skew() > 1.5:
            df[f"{col}__log"] = np.log1p(df[col])
            count += 1
    if count:
        logger.info("Added %d log-transformed features", count)
    return df


def engineer_polynomial_features(df: pd.DataFrame, numeric_cols: list[str], max_cols: int = 5) -> pd.DataFrame:
    """Add squared versions of key numeric columns.

    Polynomial features help linear models capture quadratic relationships.
    """
    df = df.copy()
    cols = [c for c in numeric_cols if c in df.columns][:max_cols]
    count = 0
    for col in cols:
        if df[col].notna().sum() > len(df) * 0.5:
            df[f"{col}__sq"] = df[col] ** 2
            count += 1
    if count:
        logger.info("Added %d polynomial (squared) features", count)
    return df


# ──────────────────────────────────────────────────────────────────────
# Sports Combine Domain-Specific Features
# ──────────────────────────────────────────────────────────────────────

def engineer_combine_features(df: pd.DataFrame) -> pd.DataFrame:
    """Create NFL combine-specific engineered features.

    These features are row-wise only and safe to compute before splitting.
    Fold-local position-relative normalization is handled later inside the
    V4 preprocessing dispatcher so train-only statistics remain honest.
    """
    df = df.copy()

    # Fill basic temporal drift Year and Age defaults (using mean of non-missing)
    if "Year" in df.columns:
        year_mean = df["Year"].mean()
        df["year_offset"] = df["Year"] - year_mean
    if "Age" in df.columns:
        df["Age_nan"] = df["Age"].isna().astype(float)
        age_mean = df["Age"].mean()
        df["Age_filled"] = df["Age"].fillna(age_mean)

    # 1. Base Drills and properties
    drills = [col for col in COMBINE_DRILL_COLUMNS if col != "Split_10yd"]
    for col in drills:
        if col in df.columns:
            # Add missingness flag
            df[f"{col}_nan"] = df[col].isna().astype(float)
            # Keep a convenience mirror for downstream selection. Missing values
            # stay visible so fold-local preprocessing owns the imputation step.
            df[f"{col}_filled"] = pd.to_numeric(df[col], errors="coerce")

    # 2. Correct Biomechanical metrics (row-wise only; no dataset-fit statistics)
    if "Height" in df.columns and "Weight" in df.columns:
        height = pd.to_numeric(df["Height"], errors="coerce")
        weight = pd.to_numeric(df["Weight"], errors="coerce")
        h_m = height / 12 * 0.3048
        w_kg = weight * 0.453592
        df["phys_bmi"] = w_kg / (h_m ** 2)
        df["BMI"] = df["phys_bmi"]
        df["phys_weight_cuberoot"] = weight ** (1 / 3)
        df["weight_per_inch"] = weight / height

    if "Sprint_40yd" in df.columns and "Weight" in df.columns:
        sprint = pd.to_numeric(df["Sprint_40yd"], errors="coerce")
        weight = pd.to_numeric(df["Weight"], errors="coerce")
        df["phys_speed_score"] = (10.0 / sprint) * 100 - (weight - 200) * 0.1
        df["phys_allometric_speed"] = sprint * (weight ** (1 / 3))

    if "Vertical_Jump" in df.columns and "Broad_Jump" in df.columns:
        vertical = pd.to_numeric(df["Vertical_Jump"], errors="coerce")
        broad = pd.to_numeric(df["Broad_Jump"], errors="coerce")
        df["phys_burst_score"] = (vertical + broad) / 2
        df["phys_explosion_index"] = vertical * broad

    if "Bench_Press_Reps" in df.columns and "Weight" in df.columns:
        bench = pd.to_numeric(df["Bench_Press_Reps"], errors="coerce")
        weight = pd.to_numeric(df["Weight"], errors="coerce")
        df["phys_power_to_weight"] = bench / weight
        df["phys_relative_strength"] = bench / (weight ** (2 / 3))
        if "phys_weight_cuberoot" in df.columns:
            df["Bench_Reps__allo"] = bench / ((weight * 0.453592) ** (2 / 3))

    if "Shuttle" in df.columns and "Agility_3cone" in df.columns:
        shuttle = pd.to_numeric(df["Shuttle"], errors="coerce")
        cone = pd.to_numeric(df["Agility_3cone"], errors="coerce")
        df["phys_agility_score"] = 1.0 / (shuttle + cone)
        df["phys_agility_composite"] = shuttle + cone

    if "Sprint_40yd" in df.columns and "Vertical_Jump" in df.columns:
        sprint = pd.to_numeric(df["Sprint_40yd"], errors="coerce")
        vertical = pd.to_numeric(df["Vertical_Jump"], errors="coerce")
        df["phys_speed_explosion_ratio"] = vertical / (sprint + 1e-6)

    if "Vertical_Jump" in df.columns and "Weight" in df.columns:
        vertical = pd.to_numeric(df["Vertical_Jump"], errors="coerce")
        weight_kg = pd.to_numeric(df["Weight"], errors="coerce") * 0.453592
        vertical_cm = vertical * 2.54
        df["Vert_Power__est"] = 60.7 * vertical_cm + 45.3 * weight_kg - 2055.0

    if "Broad_Jump" in df.columns and "Weight" in df.columns:
        broad = pd.to_numeric(df["Broad_Jump"], errors="coerce")
        weight_kg = pd.to_numeric(df["Weight"], errors="coerce") * 0.453592
        broad_cm = broad * 2.54
        df["Broad_Power__est"] = 2.5 * broad_cm + 45.3 * weight_kg - 2055.0

    if "Split_10yd" in df.columns and "Sprint_40yd" in df.columns:
        split_10 = pd.to_numeric(df["Split_10yd"], errors="coerce")
        sprint = pd.to_numeric(df["Sprint_40yd"], errors="coerce")
        remaining = sprint - split_10
        df["Accel_Phase__speed"] = 10.0 / split_10.replace(0, np.nan)
        df["TopEnd_Phase__speed"] = 30.0 / remaining.where(remaining > 0, np.nan)

    logger.info(
        "Combine feature engineering: added row-wise biomechanical features."
    )
    return df



# ──────────────────────────────────────────────────────────────────────
# Missingness Pattern Features
# ──────────────────────────────────────────────────────────────────────

def add_missingness_meta_features(df: pd.DataFrame, drill_columns: list[str] | None = None) -> pd.DataFrame:
    """Add row-level missingness pattern features.

    For sports combine data, the pattern of which drills an athlete
    skips is highly informative of their position and draft prospects.
    """
    df = df.copy()

    if drill_columns is None:
        # Default combine drill columns
        drill_columns = [
            "Sprint_40yd", "Vertical_Jump", "Bench_Press_Reps",
            "Broad_Jump", "Agility_3cone", "Shuttle",
        ]

    # Filter to columns that actually exist
    existing_drills = [c for c in drill_columns if c in df.columns]

    if existing_drills:
        df["drills_completed"] = df[existing_drills].notna().sum(axis=1)
        df["drills_skipped"] = df[existing_drills].isna().sum(axis=1)
        df["drill_completion_rate"] = df["drills_completed"] / len(existing_drills)
        logger.info("Added missingness meta features for %d drill columns", len(existing_drills))

    return df


# ──────────────────────────────────────────────────────────────────────
# Main Entry Point
# ──────────────────────────────────────────────────────────────────────

def _detect_important_numeric_cols(df: pd.DataFrame) -> list[str]:
    """Detect the most important numeric columns for feature engineering.

    Excludes IDs, engineered columns, and binary indicators.
    """
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    # Filter out likely IDs, indicators, and previously engineered features
    filtered = []
    for col in numeric_cols:
        lower = col.lower()
        if any(skip in lower for skip in ["__missing", "__freq", "__count", "__is_rare",
                                           "__ordinal", "__target", "__bin", "__log",
                                           "__sq", "__row_", "_div_", "_x_",
                                           "drills_completed", "drills_skipped",
                                           "drill_completion_rate"]):
            continue
        if lower in {"id", "index", "row_id", "row_number"}:
            continue
        # Skip binary indicators
        unique_vals = df[col].dropna().unique()
        if len(unique_vals) <= 2 and set(unique_vals).issubset({0, 1, 0.0, 1.0}):
            continue
        filtered.append(col)
    return filtered


def apply_domain_features(
    df: pd.DataFrame,
    profile: dict[str, Any],
) -> pd.DataFrame:
    """Apply domain-aware feature engineering based on detected dataset personality.

    Args:
        df: The feature dataframe (X, not including target).
        profile: The dataset profile dict containing domain signals.

    Returns:
        Modified dataframe with additional engineered features.
    """
    sports = profile.get("sports_combine_signals", False)
    original_cols = len(df.columns)

    # Always add missingness meta features when there's meaningful missing data
    missing_pct = profile.get("missing_pct", {})
    has_meaningful_missing = any(float(v) > 5.0 for v in missing_pct.values()) if missing_pct else False

    if has_meaningful_missing:
        high_missing_cols = [
            col for col, pct in missing_pct.items()
            if float(pct) > 5.0 and col in df.columns
        ]
        df = add_missingness_meta_features(df, high_missing_cols)

    if sports:
        df = engineer_combine_features(df)
        logger.info("Applied sports combine domain feature engineering")
    else:
        logger.info("No domain-specific features applied (domain not detected)")

    # ── Universal tabular feature engineering ──
    numeric_cols = _detect_important_numeric_cols(df)

    if len(numeric_cols) >= 2:
        # Pairwise ratios (powerful for all tabular data)
        df = engineer_pairwise_ratios(df, numeric_cols, max_pairs=12)

        # Interaction terms (multiplicative combinations)
        df = engineer_interaction_terms(df, numeric_cols, max_pairs=8)

    if len(numeric_cols) >= 3:
        # Row-level statistical features
        df = engineer_statistical_features(df, numeric_cols)

    if len(numeric_cols) >= 1:
        # Log transform skewed features
        df = engineer_log_features(df, numeric_cols)

        # Polynomial features (squared terms)
        df = engineer_polynomial_features(df, numeric_cols, max_cols=5)

    new_cols = len(df.columns) - original_cols
    logger.info("Total features engineered: %d (columns: %d → %d)", new_cols, original_cols, len(df.columns))

    return df
