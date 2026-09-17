"""Phase 3 — metric, calibration, and cross-fitted threshold policy.

Phase 3 is the first phase that computes a number, so the recipe is frozen before any
score exists (docs/accuracy/phase3_metric_policy.json).

The single rule this module exists to enforce: **a decision threshold is chosen inside
the training rows of a fold and applied to that fold's validation rows.** A threshold
chosen on the rows it is then scored against is the selection leak the whole phase is
built to prevent, and it inflates balanced accuracy silently — the artifact looks
identical, only the number moves.

Calibration follows the same boundary: fitted on training rows, applied to validation.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from backend.accuracy.phase0_harness import canonical_digest

POLICY_SCHEMA_VERSION = "vixana.accuracy.metric-threshold-policy.1"
POLICY_VERSION = "cross-fitted-threshold.1.0.0"
PROMOTION_METRIC = "balanced_accuracy"
SUPPORTING_METRICS = ("roc_auc", "average_precision", "log_loss", "brier")
THRESHOLD_GRID_SIZE = 201
INNER_SPLITS = 3
DEFAULT_SEED = 42


class ThresholdPolicyError(ValueError):
    """The metric/threshold policy cannot be applied safely."""


class ValidationLeakage(ThresholdPolicyError):
    """A validation row reached threshold selection or calibrator fitting."""


@dataclass(frozen=True)
class FoldThreshold:
    """One fold's threshold, and the identities that were allowed to produce it."""

    fold_index: int
    threshold: float
    inner_train_rows: int
    selection_row_digest: str
    selected_on: str = "training_rows_only"


def _as_probabilities(values: Sequence[float] | np.ndarray) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    if array.ndim != 1:
        raise ThresholdPolicyError("probabilities must be one-dimensional")
    if array.size and (np.nanmin(array) < 0.0 or np.nanmax(array) > 1.0):
        raise ThresholdPolicyError("probabilities must lie in [0, 1]")
    return array


def _balanced_accuracy(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Balanced accuracy without importing a metric that could mask a degenerate case."""
    positives = y_true == 1
    negatives = ~positives
    if not positives.any() or not negatives.any():
        raise ThresholdPolicyError("balanced accuracy requires both classes present")
    sensitivity = float((y_pred[positives] == 1).mean())
    specificity = float((y_pred[negatives] == 0).mean())
    return (sensitivity + specificity) / 2.0


def choose_threshold(
    y_true: Sequence[int] | np.ndarray,
    probabilities: Sequence[float] | np.ndarray,
    *,
    grid_size: int = THRESHOLD_GRID_SIZE,
) -> float:
    """Pick the balanced-accuracy-maximising threshold on the rows GIVEN TO IT.

    This function is deliberately unaware of folds. The caller is responsible for
    handing it training rows only; ``cross_fitted_thresholds`` is what enforces that.
    """
    truth = np.asarray(y_true, dtype=int)
    scores = _as_probabilities(probabilities)
    if truth.size != scores.size:
        raise ThresholdPolicyError("y_true and probabilities differ in length")
    grid = np.linspace(0.0, 1.0, int(grid_size))
    best_threshold, best_score = 0.5, -1.0
    for candidate in grid:
        predictions = (scores >= candidate).astype(int)
        try:
            score = _balanced_accuracy(truth, predictions)
        except ThresholdPolicyError:
            continue
        # Strict improvement only: ties keep the lower threshold, so the choice is
        # deterministic rather than dependent on grid iteration order.
        if score > best_score:
            best_threshold, best_score = float(candidate), score
    if best_score < 0.0:
        raise ThresholdPolicyError("no threshold produced a scoreable split")
    return best_threshold


def cross_fitted_thresholds(
    assignment: Mapping[str, Any],
    frame: pd.DataFrame,
    probabilities: Mapping[str, float],
    target_column: str,
    *,
    row_id_column: str = "_row_id",
) -> tuple[FoldThreshold, ...]:
    """Choose one threshold per fold, using that fold's TRAIN rows only.

    ``assignment`` is a Phase 2 assignment receipt. Every row it marks ``validation``
    for a fold is withheld from that fold's threshold selection; if any of them reaches
    the selection set, this raises rather than returning a quietly inflated threshold.
    """
    indexed = frame.set_index(row_id_column, drop=False)
    results: list[FoldThreshold] = []
    for fold in assignment["folds"]:
        train_ids = [r["row_id"] for r in fold["row_roles"] if r["role"] == "train"]
        validation_ids = {r["row_id"] for r in fold["row_roles"] if r["role"] == "validation"}
        overlap = validation_ids.intersection(train_ids)
        if overlap:
            raise ValidationLeakage(
                f"fold {fold['fold_index']} lists {len(overlap)} rows as both train and "
                f"validation; threshold selection refused"
            )
        missing = [row_id for row_id in train_ids if row_id not in probabilities]
        if missing:
            raise ThresholdPolicyError(
                f"fold {fold['fold_index']} is missing probabilities for "
                f"{len(missing)} training rows"
            )
        truth = indexed.loc[train_ids, target_column].to_numpy(dtype=int)
        scores = np.asarray([probabilities[row_id] for row_id in train_ids], dtype=float)
        threshold = choose_threshold(truth, scores)
        results.append(
            FoldThreshold(
                fold_index=int(fold["fold_index"]),
                threshold=threshold,
                inner_train_rows=len(train_ids),
                selection_row_digest=canonical_digest(sorted(train_ids)),
            )
        )
    return tuple(results)


def score_fold(
    y_true: Sequence[int] | np.ndarray,
    probabilities: Sequence[float] | np.ndarray,
    threshold: float,
) -> dict[str, float]:
    """Score one fold's validation rows at a threshold chosen elsewhere."""
    truth = np.asarray(y_true, dtype=int)
    scores = _as_probabilities(probabilities)
    predictions = (scores >= threshold).astype(int)
    metrics: dict[str, float] = {
        PROMOTION_METRIC: _balanced_accuracy(truth, predictions),
        "threshold": float(threshold),
        "n": int(truth.size),
    }
    from sklearn.metrics import (
        average_precision_score,
        brier_score_loss,
        log_loss,
        roc_auc_score,
    )

    # Supporting evidence only. Reported with the same variance treatment as the
    # promotion metric; threshold-free is not automatically low-variance.
    clipped = np.clip(scores, 1e-15, 1 - 1e-15)
    metrics["roc_auc"] = float(roc_auc_score(truth, scores))
    metrics["average_precision"] = float(average_precision_score(truth, scores))
    metrics["log_loss"] = float(log_loss(truth, clipped, labels=[0, 1]))
    metrics["brier"] = float(brier_score_loss(truth, scores))
    return metrics


@dataclass(frozen=True)
class FoldCalibrator:
    """A calibrator and proof of the rows it was permitted to see."""

    fold_index: int
    method: str
    fit_row_digest: str
    fit_rows: int
    _model: Any

    def apply(self, probabilities: Sequence[float] | np.ndarray) -> np.ndarray:
        scores = _as_probabilities(probabilities)
        return np.asarray(self._model.predict(scores), dtype=float)


def fit_fold_calibrator(
    fold: Mapping[str, Any],
    frame: pd.DataFrame,
    probabilities: Mapping[str, float],
    target_column: str,
    *,
    method: str = "isotonic",
    row_id_column: str = "_row_id",
) -> FoldCalibrator:
    """Fit a probability calibrator on a fold's TRAINING rows only.

    Same boundary as the threshold, and for the same reason: a calibrator fitted on the
    rows it later adjusts has already seen their labels.
    """
    if method != "isotonic":
        raise ThresholdPolicyError(f"unsupported calibration method {method!r}")
    train_ids = [r["row_id"] for r in fold["row_roles"] if r["role"] == "train"]
    validation_ids = {r["row_id"] for r in fold["row_roles"] if r["role"] == "validation"}
    overlap = validation_ids.intersection(train_ids)
    if overlap:
        raise ValidationLeakage(
            f"fold {fold['fold_index']} lists {len(overlap)} rows as both train and "
            f"validation; calibrator fitting refused"
        )
    missing = [row_id for row_id in train_ids if row_id not in probabilities]
    if missing:
        raise ThresholdPolicyError(
            f"fold {fold['fold_index']} is missing probabilities for "
            f"{len(missing)} training rows"
        )
    from sklearn.isotonic import IsotonicRegression

    indexed = frame.set_index(row_id_column, drop=False)
    truth = indexed.loc[train_ids, target_column].to_numpy(dtype=int)
    scores = np.asarray([probabilities[row_id] for row_id in train_ids], dtype=float)
    model = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
    model.fit(scores, truth)
    return FoldCalibrator(
        fold_index=int(fold["fold_index"]),
        method=method,
        fit_row_digest=canonical_digest(sorted(train_ids)),
        fit_rows=len(train_ids),
        _model=model,
    )


def build_metric_policy(*, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """The frozen, versioned Phase 3 recipe."""
    payload: dict[str, Any] = {
        "schema_version": POLICY_SCHEMA_VERSION,
        "policy_version": POLICY_VERSION,
        "promotion_metric": PROMOTION_METRIC,
        "promotion_channel": "temporal_primary_promotion_channel",
        "supporting_metrics": list(SUPPORTING_METRICS),
        "supporting_metrics_are_promotion_eligible": False,
        "threshold": {
            "rule": "cross_fitted_per_fold",
            "selected_on": "training_rows_only",
            "applied_to": "validation_rows_of_the_same_fold",
            "grid_size": THRESHOLD_GRID_SIZE,
            "tie_break": "lowest_threshold_wins",
        },
        "calibration": {
            "fitted_on": "training_rows_only",
            "applied_to": "validation_rows_of_the_same_fold",
            "fitted_on_full_search_permitted": False,
        },
        "variance": {
            "correction": "Nadeau-Bengio corrected resampled t-test",
            "applies_to_supporting_metrics": True,
            "mde_alpha": 0.05,
            "mde_power": 0.80,
        },
        "prohibitions": {
            "protected_rows_influence_any_selection": False,
            "threshold_selected_on_validation": False,
            "calibrator_fitted_on_validation": False,
            "promotion_channel_selectable_per_candidate": False,
            "v6_entitlement_reuse": False,
        },
        "seed": seed,
    }
    payload["policy_digest"] = canonical_digest(payload)
    return payload


def write_metric_policy(path: str | Path, *, seed: int = DEFAULT_SEED) -> bytes:
    import json

    payload = build_metric_policy(seed=seed)
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode()
    Path(path).write_bytes(data)
    return data
