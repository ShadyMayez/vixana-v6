"""Phase 5 — development-gap diagnosis.

Explains the difference between development estimates and confirmation results using
mechanisms rather than narratives.

**The hard constraint.** Confirmation per-row outcomes are never read. This module reads
confirmation *distributional properties only* -- feature marginals, missingness rates,
category frequencies -- and never anything that could rank two candidates. Every function
here takes feature frames; none takes confirmation labels, and ``adversarial_validation``
builds its own label from partition membership, which is not the study's target.

Unresolved is a first-class outcome. The failure this phase exists to prevent is a
plausible story absorbing a real defect.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

ATTRIBUTION_LABELS = (
    "covariate_shift",
    "sampling_variance",
    "selection_optimism",
    "unresolved",
)
ADVERSARIAL_AUC_THRESHOLD = 0.60


class GapDiagnosisError(ValueError):
    """The diagnosis cannot be performed safely."""


class ConfirmationLabelAccess(GapDiagnosisError):
    """Something tried to read confirmation outcomes. Refused."""


@dataclass(frozen=True)
class Attribution:
    label: str
    evidence: dict[str, Any]

    def __post_init__(self) -> None:
        if self.label not in ATTRIBUTION_LABELS:
            raise GapDiagnosisError(f"unknown attribution label {self.label!r}")


def assert_no_target_column(frame: pd.DataFrame, target_column: str) -> None:
    """Refuse a confirmation frame that still carries its outcome column.

    A structural guard, not a convention: the caller cannot pass labels in by accident.
    """
    if target_column in frame.columns:
        raise ConfirmationLabelAccess(
            f"confirmation frame still carries the target column {target_column!r}; "
            f"Phase 5 reads distributional properties only"
        )


def adversarial_validation(
    search_features: pd.DataFrame,
    confirmation_features: pd.DataFrame,
    *,
    target_column: str,
    seed: int = 42,
    n_splits: int = 5,
    exclude_columns: Sequence[str] = (),
) -> dict[str, Any]:
    """Can a classifier tell search rows from confirmation rows, using features only?

    AUC near 0.5 means the partitions are exchangeable and any gap is variance or
    selection optimism, not shift. Substantially above 0.5 means they differ, and the
    importances name *which* columns differ -- that is the mechanism.

    ``exclude_columns`` exists because of a trap this test walks straight into. Under a
    temporal holdout the partitions are *defined* by the time column, so an adversarial
    classifier reaches AUC 1.0 on that column alone and "detects" a shift that is the
    intended design. Excluding the split key asks the question that actually matters:
    do the partitions differ in ways the split did not intend? Run it both ways and
    report both, because the unexcluded run is only meaningful once you know it is
    dominated by the key.

    Uses no study labels, so it is admissible.
    """
    assert_no_target_column(confirmation_features, target_column)
    assert_no_target_column(search_features, target_column)

    from sklearn.ensemble import RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import StratifiedKFold

    dropped = set(exclude_columns)
    shared = [
        c for c in search_features.columns
        if c in confirmation_features.columns and c not in dropped
    ]
    if not shared:
        raise GapDiagnosisError("search and confirmation share no usable columns")
    combined = pd.concat(
        [search_features[shared], confirmation_features[shared]], ignore_index=True
    )
    membership = np.concatenate(
        [np.zeros(len(search_features), dtype=int), np.ones(len(confirmation_features), dtype=int)]
    )
    numeric = combined.select_dtypes(include=[np.number])
    categorical = [c for c in combined.columns if c not in numeric.columns]
    encoded = numeric.copy()
    for column in categorical:
        # Frequency encoding over the pooled frame is intentional here: partition
        # membership is the label, and this classifier is a diagnostic, not a model
        # whose score is promoted.
        encoded[column] = combined[column].map(combined[column].value_counts()).astype(float)
    matrix = SimpleImputer(strategy="median").fit_transform(encoded)

    cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    aucs: list[float] = []
    importances = np.zeros(matrix.shape[1], dtype=float)
    for train_idx, test_idx in cv.split(matrix, membership):
        model = RandomForestClassifier(
            n_estimators=200, random_state=seed, n_jobs=1, min_samples_leaf=5
        )
        model.fit(matrix[train_idx], membership[train_idx])
        probabilities = model.predict_proba(matrix[test_idx])[:, 1]
        aucs.append(float(roc_auc_score(membership[test_idx], probabilities)))
        importances += model.feature_importances_
    importances /= n_splits
    mean_auc = float(np.mean(aucs))
    order = np.argsort(importances)[::-1]
    return {
        "mean_auc": mean_auc,
        "auc_per_fold": aucs,
        "auc_sd": float(np.std(aucs, ddof=1)),
        "partitions_exchangeable": mean_auc < ADVERSARIAL_AUC_THRESHOLD,
        "threshold": ADVERSARIAL_AUC_THRESHOLD,
        "excluded_columns": sorted(dropped),
        "top_discriminating_columns": [
            {"column": str(encoded.columns[i]), "importance": float(importances[i])}
            for i in order[:10]
        ],
    }


def covariate_shift(
    search_features: pd.DataFrame,
    confirmation_features: pd.DataFrame,
    *,
    target_column: str,
    fdr_alpha: float = 0.05,
) -> dict[str, Any]:
    """Per-feature distribution distance, FDR-corrected across features.

    KS for numeric, chi-square for categorical, plus the population-stability index.
    Correction matters: with enough columns, something is always 'significant'.
    """
    assert_no_target_column(confirmation_features, target_column)
    from scipy import stats

    shared = [c for c in search_features.columns if c in confirmation_features.columns]
    rows: list[dict[str, Any]] = []
    for column in shared:
        left, right = search_features[column].dropna(), confirmation_features[column].dropna()
        if left.empty or right.empty:
            continue
        if pd.api.types.is_numeric_dtype(left) and pd.api.types.is_numeric_dtype(right):
            statistic, p_value = stats.ks_2samp(left, right)
            test = "ks_2samp"
        else:
            categories = sorted(set(left.astype(str)) | set(right.astype(str)))
            left_counts = left.astype(str).value_counts().reindex(categories, fill_value=0)
            right_counts = right.astype(str).value_counts().reindex(categories, fill_value=0)
            table = np.vstack([left_counts.to_numpy(), right_counts.to_numpy()])
            keep = table.sum(axis=0) > 0
            if keep.sum() < 2:
                continue
            statistic, p_value, _dof, _exp = stats.chi2_contingency(table[:, keep])
            test = "chi2_contingency"
        rows.append({
            "column": str(column),
            "test": test,
            "statistic": float(statistic),
            "p_value": float(p_value),
            "missing_rate_search": float(search_features[column].isna().mean()),
            "missing_rate_confirmation": float(confirmation_features[column].isna().mean()),
        })
    if not rows:
        return {"features": [], "n_significant_after_fdr": 0, "fdr_alpha": fdr_alpha}

    ordered = sorted(rows, key=lambda r: r["p_value"])
    m = len(ordered)
    # Benjamini-Hochberg, computed rather than imported so the step-up is visible.
    threshold_index = -1
    for rank, row in enumerate(ordered, start=1):
        if row["p_value"] <= fdr_alpha * rank / m:
            threshold_index = rank
    for rank, row in enumerate(ordered, start=1):
        row["significant_after_fdr"] = rank <= threshold_index
    return {
        "features": ordered,
        "n_significant_after_fdr": max(threshold_index, 0),
        "fdr_alpha": fdr_alpha,
    }


def winners_curse(
    oof_scores: Sequence[float],
    *,
    n_candidates: int,
    simulations: int = 20000,
    seed: int = 42,
) -> dict[str, Any]:
    """Expected optimism of a max-of-N statistic drawn from the observed OOF spread.

    The finalist was chosen as the best of N on the search partition, so part of any
    development-to-confirmation gap is selection optimism rather than shift. This needs no
    confirmation data at all, and it is what turns "a 0.02 gap" into "a 0.02 gap when 0.018
    was predicted".
    """
    values = np.asarray(list(oof_scores), dtype=float)
    if values.size < 2:
        raise GapDiagnosisError("winner's-curse simulation needs at least two OOF scores")
    if n_candidates < 1:
        raise GapDiagnosisError("n_candidates must be at least 1")
    rng = np.random.default_rng(seed)
    mean, sd = float(values.mean()), float(values.std(ddof=1))
    draws = rng.normal(loc=mean, scale=sd, size=(simulations, n_candidates))
    maxima = draws.max(axis=1)
    optimism = maxima - mean
    return {
        "n_candidates": n_candidates,
        "observed_mean": mean,
        "observed_sd": sd,
        "expected_optimism": float(optimism.mean()),
        "optimism_p05": float(np.percentile(optimism, 5)),
        "optimism_p95": float(np.percentile(optimism, 95)),
        "simulations": simulations,
    }


def confirmation_interval(
    accuracy: float, n_rows: int, *, confidence: float = 0.95
) -> dict[str, float]:
    """Binomial uncertainty on a confirmation estimate.

    A large part of any observed gap is simply the width of an n-row estimate, and saying
    so every time is cheaper than explaining a gap that was never there.
    """
    if not 0.0 <= accuracy <= 1.0:
        raise GapDiagnosisError("accuracy must lie in [0, 1]")
    if n_rows < 1:
        raise GapDiagnosisError("n_rows must be positive")
    from scipy.stats import norm

    z = float(norm.ppf(0.5 + confidence / 2))
    se = float(np.sqrt(accuracy * (1 - accuracy) / n_rows))
    return {
        "accuracy": float(accuracy),
        "n": int(n_rows),
        "standard_error": se,
        "half_width": z * se,
        "ci_low": accuracy - z * se,
        "ci_high": accuracy + z * se,
        "confidence": confidence,
    }


def attribute_gap(
    observed_gap: float,
    *,
    adversarial: Mapping[str, Any],
    interval: Mapping[str, float],
    curse: Mapping[str, Any],
) -> Attribution:
    """Resolve a gap to exactly one label, with the evidence that earned it.

    Order matters: sampling variance and selection optimism are checked before shift,
    because both are computable without any confirmation data and a gap explained by
    either needs no further story. ``unresolved`` is returned when nothing fits, and that
    is a legitimate outcome -- it is the one this phase most exists to preserve.
    """
    magnitude = abs(float(observed_gap))
    if magnitude <= interval["half_width"]:
        return Attribution("sampling_variance", {
            "observed_gap": observed_gap,
            "binomial_half_width": interval["half_width"],
            "n": interval["n"],
        })
    if magnitude <= curse["optimism_p95"]:
        return Attribution("selection_optimism", {
            "observed_gap": observed_gap,
            "expected_optimism": curse["expected_optimism"],
            "optimism_p95": curse["optimism_p95"],
            "n_candidates": curse["n_candidates"],
        })
    if not adversarial["partitions_exchangeable"]:
        return Attribution("covariate_shift", {
            "observed_gap": observed_gap,
            "adversarial_auc": adversarial["mean_auc"],
            "threshold": adversarial["threshold"],
            "named_columns": [
                c["column"] for c in adversarial["top_discriminating_columns"][:5]
            ],
        })
    return Attribution("unresolved", {
        "observed_gap": observed_gap,
        "binomial_half_width": interval["half_width"],
        "optimism_p95": curse["optimism_p95"],
        "adversarial_auc": adversarial["mean_auc"],
        "note": "no mechanism accounts for this gap; recorded rather than explained",
    })
