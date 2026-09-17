"""Phase 4 — data and label audit.

Establishes what the data can support before compute is spent trying to exceed it. This
module changes no model; it changes which claims are admissible.

Nothing here names a column of any particular study. Every rule is expressed against the
study manifest and against ratios (cardinality relative to row count, missingness rate),
never against a literal column name. A column name in this file would be the generality
failure the program's own rule forbids.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

DEFAULT_IDENTIFIER_CARDINALITY_RATIO = 0.95
DEFAULT_RARE_CATEGORY_FRACTION = 0.01
CHANCE_BALANCED_ACCURACY = 0.5


class DataAuditError(ValueError):
    """The audit cannot be performed safely on the given inputs."""


class PermutationControlFailed(DataAuditError):
    """A permuted-label run scored above chance -- leakage, full stop."""


@dataclass(frozen=True)
class ColumnProfile:
    """One column's audited properties. No column name is privileged."""

    name: str
    dtype: str
    n_unique: int
    cardinality_ratio: float
    missing_rate: float
    is_identifier_candidate: bool
    quarantine_reason: str | None = None


@dataclass(frozen=True)
class AuditReport:
    columns: tuple[ColumnProfile, ...]
    n_rows: int
    exact_duplicate_rows: int
    feature_identical_label_conflicting_rows: int
    notes: dict[str, Any] = field(default_factory=dict)

    def quarantined(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.columns if c.quarantine_reason is not None)


def profile_columns(
    frame: pd.DataFrame,
    target_column: str,
    *,
    exclude: Sequence[str] = (),
    identifier_cardinality_ratio: float = DEFAULT_IDENTIFIER_CARDINALITY_RATIO,
) -> tuple[ColumnProfile, ...]:
    """Profile every non-target column.

    The identifier rule is **cardinality relative to row count, regardless of dtype**.
    That is deliberately not a dtype rule and not a name rule: the known defect reached
    every model precisely because the existing preprocessor drops high-cardinality
    *object* columns only, so a numeric one with a unique value per row sailed through.
    """
    n_rows = len(frame)
    if n_rows == 0:
        raise DataAuditError("cannot profile an empty frame")
    skip = {target_column, *exclude}
    profiles: list[ColumnProfile] = []
    for name in frame.columns:
        if name in skip:
            continue
        series = frame[name]
        n_unique = int(series.nunique(dropna=True))
        ratio = n_unique / n_rows
        enumeration, enumeration_reason = _is_enumeration_like(series)
        is_identifier = ratio >= identifier_cardinality_ratio and enumeration
        profiles.append(
            ColumnProfile(
                name=str(name),
                dtype=str(series.dtype),
                n_unique=n_unique,
                cardinality_ratio=float(ratio),
                missing_rate=float(series.isna().mean()),
                is_identifier_candidate=is_identifier,
                quarantine_reason=(
                    f"cardinality_ratio {ratio:.4f} >= {identifier_cardinality_ratio} "
                    f"and {enumeration_reason}"
                    if is_identifier
                    else None
                ),
            )
        )
    return tuple(profiles)


def _is_enumeration_like(series: pd.Series) -> tuple[bool, str]:
    """Distinguish an enumeration from a continuous measurement.

    Cardinality alone is necessary but NOT sufficient. A continuous measurement is
    naturally unique per row -- flagging it would quarantine every real feature, which is
    a worse failure than the one this rule exists to fix.

    An identifier enumerates; a measurement does not. So the second condition is
    integrality (or non-numeric labels), never dtype membership and never a name. That
    keeps the rule catching a numeric row-key while sparing a float measurement.
    """
    values = series.dropna()
    if values.empty:
        return False, "no non-null values"
    if not pd.api.types.is_numeric_dtype(values):
        return True, "non-numeric labels with near-unique cardinality"
    if pd.api.types.is_bool_dtype(values):
        return False, "boolean"
    numeric = pd.to_numeric(values, errors="coerce").dropna()
    if numeric.empty:
        return False, "not coercible to numeric"
    if not np.all(np.isfinite(numeric.to_numpy())):
        return False, "non-finite values present"
    integral = bool(np.allclose(numeric.to_numpy(), np.round(numeric.to_numpy())))
    if not integral:
        return False, "continuous (non-integral) values"
    return True, "integral values enumerating the rows"


def duplicate_structure(
    frame: pd.DataFrame, target_column: str, *, exclude: Sequence[str] = ()
) -> dict[str, int]:
    """Exact duplicates, and feature-identical rows whose labels disagree.

    The second number is the only legitimate basis for a noise-ceiling claim: rows that
    are indistinguishable to any model yet carry different labels bound achievable
    accuracy from below.
    """
    feature_columns = [
        c for c in frame.columns if c != target_column and c not in set(exclude)
    ]
    if not feature_columns:
        raise DataAuditError("no feature columns remain after exclusions")
    exact = int(frame.duplicated(keep=False).sum())
    grouped = frame.groupby(feature_columns, dropna=False)[target_column].nunique()
    conflicting_groups = grouped[grouped > 1]
    if len(conflicting_groups) == 0:
        conflicting_rows = 0
    else:
        sizes = frame.groupby(feature_columns, dropna=False).size()
        conflicting_rows = int(sizes.loc[conflicting_groups.index].sum())
    return {
        "exact_duplicate_rows": exact,
        "feature_identical_label_conflicting_rows": conflicting_rows,
    }


def knn_label_consistency(
    features: pd.DataFrame,
    labels: pd.Series,
    *,
    neighbours: Sequence[int] = (3, 5, 10),
    seed: int = 42,
) -> dict[str, dict[str, float]]:
    """Measured noise-ceiling band via local label consistency.

    Fold-safe by construction: each row's neighbours are found among the *other* rows and
    the row itself is never its own neighbour. Returns an implied Bayes-error band with an
    interval, because a ceiling claim requires a measured ceiling -- a bad score is not
    evidence of a hard problem.
    """
    from sklearn.impute import SimpleImputer
    from sklearn.neighbors import NearestNeighbors
    from sklearn.preprocessing import StandardScaler

    numeric = features.select_dtypes(include=[np.number])
    if numeric.shape[1] == 0:
        raise DataAuditError("k-NN consistency needs at least one numeric feature")
    matrix = StandardScaler().fit_transform(
        SimpleImputer(strategy="median").fit_transform(numeric)
    )
    truth = np.asarray(labels, dtype=int)
    out: dict[str, dict[str, float]] = {}
    for k in neighbours:
        if k >= len(truth):
            continue
        model = NearestNeighbors(n_neighbors=k + 1).fit(matrix)
        _dist, idx = model.kneighbors(matrix)
        neighbour_labels = truth[idx[:, 1:]]  # drop self
        agreement = (neighbour_labels == truth[:, None]).mean(axis=1)
        mean = float(agreement.mean())
        # Normal-approximation interval on the mean agreement across rows.
        half = 1.96 * float(agreement.std(ddof=1)) / np.sqrt(len(agreement))
        out[f"k={k}"] = {
            "mean_local_agreement": mean,
            "ci_low": mean - half,
            "ci_high": mean + half,
            "implied_error_floor": 1.0 - mean,
        }
    if not out:
        raise DataAuditError("no usable neighbourhood size for this row count")
    return out


def missingness_is_informative(
    frame: pd.DataFrame, target_column: str, *, exclude: Sequence[str] = ()
) -> dict[str, float]:
    """Does a missing-indicator alone predict the target?

    If it does, missingness is a feature and must be handled as one, fold-safely. A
    pattern correlated with the target is also a leakage signature, so this doubles as a
    detector.
    """
    truth = frame[target_column].astype(int)
    scores: dict[str, float] = {}
    for name in frame.columns:
        if name == target_column or name in set(exclude):
            continue
        indicator = frame[name].isna().astype(int)
        if indicator.nunique() < 2:
            continue
        positive_rate_missing = float(truth[indicator == 1].mean())
        positive_rate_present = float(truth[indicator == 0].mean())
        scores[str(name)] = abs(positive_rate_missing - positive_rate_present)
    return scores


def post_outcome_candidates(
    frame: pd.DataFrame,
    target_column: str,
    *,
    exclude: Sequence[str] = (),
    margin: float = 0.02,
) -> dict[str, dict[str, float]]:
    """Columns whose MISSINGNESS alone predicts the target better than the majority class.

    A column recorded only for rows that experienced the outcome is a post-outcome
    feature: its presence is a consequence of the label, not an input available at
    prediction time. The signature is asymmetric -- near-total presence among positives,
    substantial absence among negatives.

    This is deliberately a property test, not a name list. Any column exhibiting the
    signature is flagged, and the caller decides quarantine, because whether a column is
    genuinely available before the label is a question about the world that the data
    cannot answer alone.
    """
    from sklearn.metrics import balanced_accuracy_score

    truth = np.asarray(frame[target_column], dtype=int)
    if truth.size == 0:
        raise DataAuditError("cannot audit an empty frame")
    majority = float(max(truth.mean(), 1.0 - truth.mean()))
    flagged: dict[str, dict[str, float]] = {}
    for name in frame.columns:
        if name == target_column or name in set(exclude):
            continue
        missing = frame[name].isna().to_numpy()
        if not missing.any() or missing.all():
            continue
        present = (~missing).astype(int)
        score = max(
            float(balanced_accuracy_score(truth, present)),
            float(balanced_accuracy_score(truth, 1 - present)),
        )
        if score <= majority + margin:
            continue
        positives = truth == 1
        flagged[str(name)] = {
            "indicator_only_balanced_accuracy": score,
            "majority_class_accuracy": majority,
            "missing_rate": float(missing.mean()),
            "presence_rate_among_positives": float((~missing)[positives].mean()),
            "presence_rate_among_negatives": float((~missing)[~positives].mean()),
        }
    return flagged


def rare_category_profile(
    frame: pd.DataFrame,
    *,
    categorical_columns: Sequence[str],
    rare_fraction: float = DEFAULT_RARE_CATEGORY_FRACTION,
) -> dict[str, dict[str, Any]]:
    """Frequency structure per categorical column.

    A singleton category inside a training fold is a memorised row, so the count of
    singletons is reported explicitly rather than folded into a summary statistic.
    """
    n_rows = len(frame)
    threshold = max(1, int(np.floor(rare_fraction * n_rows)))
    out: dict[str, dict[str, Any]] = {}
    for name in categorical_columns:
        counts = frame[name].value_counts(dropna=False)
        out[str(name)] = {
            "n_categories": int(counts.size),
            "n_singletons": int((counts == 1).sum()),
            "n_below_threshold": int((counts <= threshold).sum()),
            "threshold": threshold,
            "max_frequency": int(counts.max()) if counts.size else 0,
            "coverage_of_top_10": float(counts.head(10).sum() / n_rows) if n_rows else 0.0,
        }
    return out


def permutation_control(
    fit_and_score: Any,
    labels: pd.Series,
    *,
    repeats: int = 5,
    seed: int = 42,
    tolerance: float = 0.06,
) -> dict[str, Any]:
    """Shuffle the target, run the pipeline, and require chance performance.

    ``fit_and_score`` takes a permuted label Series and returns a balanced accuracy.
    Anything meaningfully above chance on permuted labels is leakage, full stop -- so this
    raises rather than returning a report the caller might treat as advisory.
    """
    rng = np.random.default_rng(seed)
    scores: list[float] = []
    for _ in range(repeats):
        permuted = pd.Series(
            rng.permutation(np.asarray(labels)), index=labels.index, name=labels.name
        )
        scores.append(float(fit_and_score(permuted)))
    mean = float(np.mean(scores))
    result = {
        "scores": scores,
        "mean": mean,
        "chance": CHANCE_BALANCED_ACCURACY,
        "tolerance": tolerance,
        "at_chance": abs(mean - CHANCE_BALANCED_ACCURACY) <= tolerance,
    }
    if not result["at_chance"]:
        raise PermutationControlFailed(
            f"permuted-label balanced accuracy {mean:.4f} is not within {tolerance} of "
            f"chance {CHANCE_BALANCED_ACCURACY}; the program stops here"
        )
    return result


def learning_curve(
    fit_and_score: Any,
    n_rows: int,
    *,
    fractions: Sequence[float] = (0.10, 0.25, 0.50, 0.75, 1.00),
    repeats: int = 3,
    seed: int = 42,
) -> dict[str, Any]:
    """Score at increasing subsample fractions, with dispersion.

    A flattening curve means more data will not help and the lever is modelling, features,
    or a genuinely near ceiling. A rising curve means data is the lever and enrichment
    outranks tuning. This is the measurement that says where the remaining accuracy is.
    """
    rng = np.random.default_rng(seed)
    points: list[dict[str, Any]] = []
    for fraction in fractions:
        take = max(2, int(round(fraction * n_rows)))
        scores = [
            float(fit_and_score(rng.choice(n_rows, size=take, replace=False)))
            for _ in range(repeats)
        ]
        mean = float(np.mean(scores))
        sd = float(np.std(scores, ddof=1)) if len(scores) > 1 else 0.0
        points.append({
            "fraction": float(fraction),
            "n": take,
            "mean": mean,
            "sd": sd,
            "ci_half_width": 1.96 * sd / np.sqrt(len(scores)) if len(scores) > 1 else 0.0,
        })
    first, last = points[0]["mean"], points[-1]["mean"]
    tail_gain = points[-1]["mean"] - points[-2]["mean"] if len(points) > 1 else 0.0
    return {
        "points": points,
        "total_gain": last - first,
        "tail_gain": tail_gain,
        # Verdict is reported, never inferred silently: the caller compares tail_gain
        # against the paired MDE for this study rather than a hardcoded threshold.
        "verdict_rule": "data_limited if tail_gain > paired_mde else model_limited",
    }


def paired_mde(
    deltas: Sequence[float],
    *,
    k_folds: int,
    alpha: float = 0.05,
    power: float = 0.80,
) -> dict[str, float]:
    """Minimum detectable effect from the observed per-fold DIFFERENCE distribution,
    with the Nadeau-Bengio correction for overlapping resampled folds.

    The whole program turns on this. Development comparisons are paired across identical
    folds, which removes the between-fold variance component; computing the MDE from the
    sd of the DIFFERENCES rather than of the scores is what makes a promotion decision
    meaningful.

    ⛔ THE CORRECTION IS NOT OPTIONAL AND ``k_folds`` IS REQUIRED.

    Cross-validation folds share training data, so the naive ``sd/sqrt(n)`` treats
    correlated observations as independent and UNDERSTATES the variance. The error runs in
    the dangerous direction: a too-small MDE makes noise look like a gain. On this program
    the uncorrected figure was 2.2-3.7x too small depending on n, and two promotions that
    read as EXCEEDS do not survive the correction.

    Requiring ``k_folds`` rather than defaulting it is deliberate. The correction cannot be
    computed without the fold structure, and a default would let a caller silently get the
    uncorrected number back -- which is exactly the state this replaces, where the policy
    manifest claimed the correction while the code did not apply it.
    """
    values = np.asarray(list(deltas), dtype=float)
    if values.size < 2:
        raise DataAuditError("paired MDE needs at least two per-fold differences")
    if k_folds < 2:
        raise DataAuditError("Nadeau-Bengio correction needs at least two folds")
    from scipy.stats import norm

    sd = float(values.std(ddof=1))
    n = int(values.size)
    z = float(norm.ppf(1 - alpha / 2) + norm.ppf(power))
    # Nadeau & Bengio: variance multiplier (1/n + n_test/n_train); for k-fold the test
    # fraction is 1/(k-1) of the training set.
    correction = (1.0 / n) + (1.0 / (k_folds - 1.0))
    corrected = z * float(np.sqrt(correction * sd**2))
    return {
        "n_pairs": n,
        "k_folds": int(k_folds),
        "mean_delta": float(values.mean()),
        "sd_of_differences": sd,
        "paired_mde": corrected,
        "paired_mde_uncorrected": z * sd / np.sqrt(n),
        "correction": "Nadeau-Bengio corrected resampled t-test",
        "alpha": alpha,
        "power": power,
    }
