"""
Stage 1.2 — Near-Duplicate Noise Ceiling Estimator.

Identifies feature vectors with high spatial similarity (near-duplicates via nearest-neighbor search)
that carry conflicting target labels or high target variance.

Provides an empirical estimate of dataset noise ceiling / Bayes error rate floor.
"""

from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler


def estimate_near_duplicate_noise_ceiling(
    df: pd.DataFrame,
    target_col: str,
    k_neighbors: int = 5,
    distance_threshold_quantile: float = 0.10,
) -> Dict[str, Any]:
    """
    Computes empirical noise ceiling based on target label conflict rate among near-duplicate rows.

    Returns:
        dict containing:
            - near_duplicate_pairs_count: Total near-duplicate row pairs evaluated.
            - conflicting_pairs_count: Count of near-duplicate pairs with conflicting labels.
            - label_conflict_rate: Fraction of near-duplicates with conflicting target values.
            - noise_ceiling_estimate: Empirical upper bound on score (1.0 - conflict_rate for classification, RMSE floor for regression).
            - noise_ceiling_type: "accuracy" or "rmse".
    """
    control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", target_col}
    feature_cols = [c for c in df.select_dtypes(include="number").columns if c not in control_cols]

    if len(feature_cols) == 0 or len(df) < 5:
        return {
            "near_duplicate_pairs_count": 0,
            "conflicting_pairs_count": 0,
            "label_conflict_rate": 0.0,
            "noise_ceiling_estimate": 1.0,
            "noise_ceiling_type": "accuracy",
        }

    # Exact duplicate conflicts are the only defensible ceiling signal here.
    # A low nearest-neighbour distance is relative to this dataset and does not
    # make two rows interchangeable, so its conflict rate is diagnostic only.
    exact_feature_cols = [c for c in df.columns if c not in control_cols]
    exact_frame = df[exact_feature_cols].copy()
    for col in exact_frame.columns:
        exact_frame[col] = exact_frame[col].astype("string").fillna("<missing>")
    exact_keys = pd.util.hash_pandas_object(exact_frame, index=False)
    exact_table = pd.DataFrame({"key": exact_keys, "target": df[target_col].to_numpy()})
    exact_group_sizes = exact_table.groupby("key", sort=False).size()
    duplicate_keys = exact_group_sizes[exact_group_sizes > 1].index
    exact_duplicate_groups = int(len(duplicate_keys))
    exact_conflicting_groups = 0
    exact_correct = 0
    for _, group in exact_table.groupby("key", sort=False):
        counts = group["target"].value_counts(dropna=False)
        exact_correct += int(counts.max())
        if len(group) > 1 and len(counts) > 1:
            exact_conflicting_groups += 1

    # Extract numeric feature matrix and target vector
    X_num = df[feature_cols].fillna(df[feature_cols].median()).values
    target_series = df[target_col]
    y = target_series.values
    is_regression = bool(
        pd.api.types.is_numeric_dtype(target_series)
        and (target_series.nunique() > 20 or pd.api.types.is_float_dtype(target_series))
    )

    # Standardize numeric features for Euclidean distance search
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_num)

    n_samples = len(df)
    k_search = min(k_neighbors + 1, n_samples)

    nn = NearestNeighbors(n_neighbors=k_search, metric="euclidean")
    nn.fit(X_scaled)
    distances, indices = nn.kneighbors(X_scaled)

    # Gather neighbor pairs excluding self (index 0)
    pairs: List[Tuple[int, int, float]] = []
    for i in range(n_samples):
        for neighbor_idx in range(1, k_search):
            j = indices[i, neighbor_idx]
            dist = distances[i, neighbor_idx]
            if i < j:  # unique unordered pair
                pairs.append((i, j, dist))

    if not pairs:
        return {
            "near_duplicate_pairs_count": 0,
            "conflicting_pairs_count": 0,
            "label_conflict_rate": 0.0,
            "noise_ceiling_estimate": 1.0 if not is_regression else 0.0,
            "noise_ceiling_type": "accuracy" if not is_regression else "rmse",
        }

    # Filter pairs in the bottom quantile of Euclidean distance
    all_distances = np.array([p[2] for p in pairs])
    dist_cutoff = float(np.quantile(all_distances, min(1.0, distance_threshold_quantile)))

    near_dup_pairs = [p for p in pairs if p[2] <= dist_cutoff]

    if not near_dup_pairs:
        return {
            "near_duplicate_pairs_count": 0,
            "conflicting_pairs_count": 0,
            "label_conflict_rate": 0.0,
            "noise_ceiling_estimate": 1.0 if not is_regression else 0.0,
            "noise_ceiling_type": "accuracy" if not is_regression else "rmse",
        }

    conflicting_count = 0
    sq_diffs: List[float] = []

    for i, j, dist in near_dup_pairs:
        val_i = y[i]
        val_j = y[j]

        if not is_regression:
            if val_i != val_j:
                conflicting_count += 1
        else:
            diff = float(val_i - val_j)
            sq_diffs.append(diff**2)

    total_near_dups = len(near_dup_pairs)

    if not is_regression:
        conflict_rate = float(conflicting_count / total_near_dups)
        noise_ceiling_estimate = round(float(exact_correct / max(1, len(df))), 4)
        ceiling_type = "accuracy"
    else:
        conflict_rate = float(np.mean(sq_diffs)) if sq_diffs else 0.0
        # Root mean squared difference between near-duplicate pairs (divided by 2 for pairwise variance)
        noise_ceiling_estimate = round(float(np.sqrt(0.5 * conflict_rate)), 4) if sq_diffs else 0.0
        ceiling_type = "rmse"

    return {
        "near_duplicate_pairs_count": total_near_dups,
        "conflicting_pairs_count": conflicting_count,
        "label_conflict_rate": round(conflict_rate, 4),
        "noise_ceiling_estimate": noise_ceiling_estimate,
        "noise_ceiling_type": ceiling_type,
        "ceiling_basis": "exact_duplicate_label_conflicts" if not is_regression else "near_neighbor_rmse_diagnostic",
        "is_actionable_ceiling": bool(exact_conflicting_groups) if not is_regression else False,
        "exact_duplicate_groups_count": exact_duplicate_groups,
        "exact_conflicting_groups_count": exact_conflicting_groups,
        "near_neighbor_conflict_is_informational": True,
    }
