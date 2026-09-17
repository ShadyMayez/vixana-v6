"""Phase 11 — calibration and operating policy.

Phase 3 built the per-fold cross-fitted threshold. Phase 11 does the two things Phase 3
deliberately left open:

  1. A SINGLE FROZEN operating point. A per-fold threshold cannot be applied at
     inference -- at prediction time there is no fold. The frozen pair is what ships.
  2. The (calibrator, threshold) INTERACTION. Calibration changes the probability scale,
     which moves the optimal threshold. Fitting them independently and freezing them
     separately produces a mismatched operating point, so they are fitted in that order
     and frozen together as one object.

Both are fitted inside the inner split and judged on untouched outer folds.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from backend.accuracy.threshold_policy import (
    ThresholdPolicyError,
    ValidationLeakage,
    _balanced_accuracy,
    choose_threshold,
)

CALIBRATION_METHODS = ("identity", "sigmoid", "isotonic")


class OperatingPolicyError(ThresholdPolicyError):
    """The operating point cannot be fitted or applied safely."""


@dataclass(frozen=True)
class OperatingPoint:
    """A frozen (calibrator, threshold) pair -- the artifact that ships."""

    method: str
    threshold: float
    fit_row_digest: str
    fit_rows: int
    _model: Any = None

    def calibrate(self, probabilities: Sequence[float] | np.ndarray) -> np.ndarray:
        scores = np.asarray(probabilities, dtype=float)
        if self.method == "identity":
            return scores
        if self._model is None:
            raise OperatingPolicyError(f"{self.method} operating point has no fitted model")
        if self.method == "isotonic":
            return np.asarray(self._model.predict(scores), dtype=float)
        return np.asarray(
            self._model.predict_proba(scores.reshape(-1, 1))[:, 1], dtype=float
        )

    def decide(self, probabilities: Sequence[float] | np.ndarray) -> np.ndarray:
        return (self.calibrate(probabilities) >= self.threshold).astype(int)


def _fit_calibrator(method: str, scores: np.ndarray, truth: np.ndarray) -> Any:
    if method == "identity":
        return None
    if method == "isotonic":
        from sklearn.isotonic import IsotonicRegression

        model = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
        model.fit(scores, truth)
        return model
    if method == "sigmoid":
        from sklearn.linear_model import LogisticRegression

        model = LogisticRegression(solver="lbfgs")
        model.fit(scores.reshape(-1, 1), truth)
        return model
    raise OperatingPolicyError(f"unknown calibration method {method!r}")


def fit_operating_point(
    inner_scores: Sequence[float] | np.ndarray,
    inner_truth: Sequence[int] | np.ndarray,
    *,
    method: str = "isotonic",
    fit_row_ids: Sequence[str] = (),
) -> OperatingPoint:
    """Fit calibration, THEN the threshold on calibrated probabilities. One object.

    The order is the point. A threshold chosen on uncalibrated scores and then paired
    with a calibrator is an operating point nobody measured.
    """
    if method not in CALIBRATION_METHODS:
        raise OperatingPolicyError(f"unknown calibration method {method!r}")
    from backend.accuracy.phase0_harness import canonical_digest

    scores = np.asarray(inner_scores, dtype=float)
    truth = np.asarray(inner_truth, dtype=int)
    if scores.size != truth.size:
        raise OperatingPolicyError("scores and truth differ in length")
    model = _fit_calibrator(method, scores, truth)
    if method == "identity":
        calibrated = scores
    elif method == "isotonic":
        calibrated = np.asarray(model.predict(scores), dtype=float)
    else:
        calibrated = np.asarray(model.predict_proba(scores.reshape(-1, 1))[:, 1], dtype=float)
    threshold = choose_threshold(truth, np.clip(calibrated, 0.0, 1.0))
    return OperatingPoint(
        method=method,
        threshold=threshold,
        fit_row_digest=canonical_digest(sorted(str(r) for r in fit_row_ids)),
        fit_rows=int(scores.size),
        _model=model,
    )


def freeze_operating_point(
    oof_probabilities: Mapping[str, float],
    frame: pd.DataFrame,
    target_column: str,
    assignment: Mapping[str, Any],
    *,
    method: str = "isotonic",
    row_id_column: str = "_row_id",
) -> OperatingPoint:
    """Produce ONE operating point from the pooled TRAINING rows of every fold.

    Pooling the training rows -- never the validation rows -- is what makes a single
    frozen point defensible: every row that contributed to it was a training row in the
    fold it came from.
    """
    train_ids: list[str] = []
    for fold in assignment["folds"]:
        fold_train = [r["row_id"] for r in fold["row_roles"] if r["role"] == "train"]
        fold_valid = {r["row_id"] for r in fold["row_roles"] if r["role"] == "validation"}
        overlap = fold_valid.intersection(fold_train)
        if overlap:
            raise ValidationLeakage(
                f"fold {fold['fold_index']} lists {len(overlap)} rows as both train and "
                f"validation; operating-point fitting refused"
            )
        train_ids.extend(fold_train)
    unique_ids = sorted(set(train_ids))
    missing = [r for r in unique_ids if r not in oof_probabilities]
    if missing:
        raise OperatingPolicyError(
            f"missing probabilities for {len(missing)} pooled training rows"
        )
    indexed = frame.set_index(row_id_column, drop=False)
    truth = indexed.loc[unique_ids, target_column].to_numpy(dtype=int)
    scores = np.asarray([oof_probabilities[r] for r in unique_ids], dtype=float)
    return fit_operating_point(scores, truth, method=method, fit_row_ids=unique_ids)


def compare_operating_points(
    oof_probabilities: Mapping[str, float],
    frame: pd.DataFrame,
    target_column: str,
    assignment: Mapping[str, Any],
    *,
    methods: Sequence[str] = CALIBRATION_METHODS,
    row_id_column: str = "_row_id",
) -> dict[str, Any]:
    """Judge each frozen pair on the OUTER validation rows it never saw.

    Reports balanced accuracy alongside Brier and log-loss, because Phase 11's governance
    constraint is that calibration must improve probability quality WITHOUT harming the
    governed metric by more than the paired MDE -- which cannot be checked from one number.
    """
    from sklearn.metrics import brier_score_loss, log_loss

    indexed = frame.set_index(row_id_column, drop=False)
    results: dict[str, Any] = {}
    for method in methods:
        point = freeze_operating_point(
            oof_probabilities, frame, target_column, assignment,
            method=method, row_id_column=row_id_column,
        )
        per_fold: list[dict[str, float]] = []
        for fold in assignment["folds"]:
            valid = [r["row_id"] for r in fold["row_roles"] if r["role"] == "validation"]
            valid = [r for r in valid if r in oof_probabilities]
            if not valid:
                continue
            truth = indexed.loc[valid, target_column].to_numpy(dtype=int)
            raw = np.asarray([oof_probabilities[r] for r in valid], dtype=float)
            calibrated = np.clip(point.calibrate(raw), 1e-15, 1 - 1e-15)
            per_fold.append({
                "fold_index": int(fold["fold_index"]),
                "balanced_accuracy": _balanced_accuracy(
                    truth, (calibrated >= point.threshold).astype(int)
                ),
                "brier": float(brier_score_loss(truth, calibrated)),
                "log_loss": float(log_loss(truth, calibrated, labels=[0, 1])),
                "n": int(truth.size),
            })
        scores = np.array([f["balanced_accuracy"] for f in per_fold])
        results[method] = {
            "threshold": point.threshold,
            "fit_rows": point.fit_rows,
            "fit_row_digest": point.fit_row_digest,
            "per_fold": per_fold,
            "balanced_accuracy_mean": float(scores.mean()),
            "balanced_accuracy_sd": float(scores.std(ddof=1)) if scores.size > 1 else 0.0,
            "brier_mean": float(np.mean([f["brier"] for f in per_fold])),
            "log_loss_mean": float(np.mean([f["log_loss"] for f in per_fold])),
        }
    return results
