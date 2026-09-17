"""
Statistically Derived Diagnostic Engine for Vixana Pipeline (Stage 2.2).

Evaluates quantitative performance metrics against dynamically derived statistical thresholds:
- MISMATCH: Out-of-fold CV vs Holdout gap exceeds statistical 99% confidence interval.
- NEAR_CEILING: Model performance is within 1.96 * SE of the empirical feasibility ceiling.
- BIAS: Performance improvement over naive baseline is less than 20% of achievable headroom.
- VARIANCE: Training vs CV score gap exceeds 2.5 * SE (overfitting).
- CALIBRATION_ONLY: Calibration error exceeds asymptotic 95% sampling noise.
- THRESHOLD_ONLY: Fallback when model is stable and well-fitted.

Handles Classification (Accuracy, F1, ROC-AUC, Brier) and Regression (R², RMSE, MAE, MSE).
Includes explicit sample size scaling (N_cv, N_holdout) and small-sample upper bounds.
"""

import math
from typing import Any, Dict, Optional, Tuple

import numpy as np

# Small-sample safety upper bounds (prevents thresholds from expanding so wide on N < 100 that gates become unreachable)
MAX_MISMATCH_THRESHOLD = 0.15
MAX_CEILING_EPS = 0.08
MAX_BIAS_THRESHOLD = 0.35
MAX_VARIANCE_THRESHOLD = 0.15
MAX_CALIBRATION_THRESHOLD = 0.20


def development_classification_report(
    y_true: Any,
    y_pred: Any,
    y_score: Any | None = None,
    *,
    fold_ids: Any | None = None,
    manifest_id: str | None = None,
    bootstrap_seed: int = 42,
    bootstrap_resamples: int = 1000,
    min_minority_support: int = 50,
    max_primary_ci_width: float = 0.05,
) -> Dict[str, Any]:
    """Development-only OOF report; never accepts or accesses a holdout frame."""
    from sklearn.metrics import (
        accuracy_score, balanced_accuracy_score, classification_report,
        confusion_matrix, f1_score, precision_recall_curve, auc, roc_auc_score,
    )

    truth = np.asarray(y_true)
    pred = np.asarray(y_pred)
    support = {str(label): int(count) for label, count in zip(*np.unique(truth, return_counts=True))}
    minority = min(support.values()) if support else 0
    report: Dict[str, Any] = {
        "scope": "development_oof_only",
        "manifest_id": manifest_id,
        "class_support": support,
        "minority_support_warning": minority < min_minority_support,
        "majority_baseline_accuracy": float(max(support.values()) / len(truth)) if len(truth) else 0.0,
        "accuracy": float(accuracy_score(truth, pred)),
        "balanced_accuracy": float(balanced_accuracy_score(truth, pred)),
        "macro_f1": float(f1_score(truth, pred, average="macro", zero_division=0)),
        "per_class": classification_report(truth, pred, output_dict=True, zero_division=0),
        "confusion_matrix": confusion_matrix(truth, pred).tolist(),
    }
    if fold_ids is not None:
        folds = np.asarray(fold_ids)
        report["fold_class_support"] = {
            str(fold): {str(label): int(count) for label, count in zip(*np.unique(truth[folds == fold], return_counts=True))}
            for fold in np.unique(folds)
        }
    if y_score is not None and len(np.unique(truth)) == 2:
        score = np.asarray(y_score)
        try:
            report["roc_auc"] = float(roc_auc_score(truth, score))
            precision, recall, _ = precision_recall_curve(truth, score)
            report["pr_auc"] = float(auc(recall, precision))
        except ValueError:
            report["roc_auc"] = None
            report["pr_auc"] = None
    rng = np.random.default_rng(bootstrap_seed)
    samples = []
    if len(truth):
        for _ in range(bootstrap_resamples):
            indices = rng.integers(0, len(truth), len(truth))
            samples.append(accuracy_score(truth[indices], pred[indices]))
    low, high = (np.quantile(samples, [0.025, 0.975]).tolist() if samples else [0.0, 0.0])
    report["accuracy_ci_95"] = [float(low), float(high)]
    report["accuracy_ci_width"] = float(high - low)
    report["primary_metric_ci_width_warning"] = report["accuracy_ci_width"] > max_primary_ci_width
    return report


def derive_diagnostic_thresholds(
    n_samples: int = 1000,
    n_holdout: int = 200,
    task_type: str = "binary",
    metric_name: str = "accuracy",
    naive_baseline: float = 0.5,
    greater_is_better: bool = True,
) -> Dict[str, float]:
    """
    Derives statistically justified threshold limits based on sample sizes (N_cv, N_holdout),
    task type (classification vs regression), metric type (R², RMSE, Accuracy), and metric scale.
    """
    n_cv = max(10, n_samples)
    n_hold = max(10, n_holdout)

    is_regression = (task_type == "regression") or (metric_name.lower() in ("r2", "rmse", "mae", "mse"))

    if not is_regression or metric_name.lower() in ("r2", "r_squared"):
        # ── 1. CLASSIFICATION / BOUNDED [0, 1] METRICS & R² ──
        if is_regression:
            # R² Score Regression: bounded at 1.0, baseline typically 0.0
            r2 = max(-0.5, min(0.95, naive_baseline))
            # Olkin-Siotani approximation for SE of R²
            se_cv = math.sqrt(max(1e-4, 4 * max(0.01, r2) * (1.0 - r2) ** 2) / max(1, n_cv - 1))
            se_hold = math.sqrt(max(1e-4, 4 * max(0.01, r2) * (1.0 - r2) ** 2) / max(1, n_hold - 1))
            # Floor SE to 1 / sqrt(N)
            se_cv = max(1.0 / math.sqrt(n_cv), se_cv)
            se_hold = max(1.0 / math.sqrt(n_hold), se_hold)
            headroom = max(0.1, 1.0 - r2)
        else:
            # Classification: Binomial proportion standard error p(1-p)/N
            p = max(0.05, min(0.95, naive_baseline if greater_is_better else 0.5))
            se_cv = math.sqrt(p * (1.0 - p) / n_cv)
            se_hold = math.sqrt(p * (1.0 - p) / n_hold)
            headroom = max(0.1, 1.0 - p if greater_is_better else p)

        se_mismatch = math.sqrt(se_cv**2 + se_hold**2)

        # 99% CI mismatch threshold (2.58 * SE) clamped to small-sample ceiling
        mismatch_threshold = min(MAX_MISMATCH_THRESHOLD, max(0.03, 2.58 * se_mismatch))
        # 95% CI near-ceiling margin (1.96 * SE)
        ceiling_eps = min(MAX_CEILING_EPS, max(0.015, 1.96 * se_cv))
        # 20% headroom + SE
        bias_threshold = min(MAX_BIAS_THRESHOLD, max(0.05, 0.20 * headroom + 1.96 * se_cv))
        # 2.5 * SE variance threshold
        variance_threshold = min(MAX_VARIANCE_THRESHOLD, max(0.04, 2.5 * se_cv))
        # 1.96 / sqrt(N) calibration threshold
        calibration_threshold = min(MAX_CALIBRATION_THRESHOLD, max(0.05, 1.96 / math.sqrt(n_cv)))

    else:
        # ── 2. SCALE-DEPENDENT CONTINUOUS LOSS METRICS (RMSE, MAE, MSE) ──
        # Metrics are unbounded continuous values (lower is better).
        # Standard error of sample RMSE / MAE scales with baseline error magnitude.
        baseline_err = max(1e-3, abs(naive_baseline))
        se_cv_rel = 1.0 / math.sqrt(2 * n_cv)
        se_hold_rel = 1.0 / math.sqrt(2 * n_hold)
        se_mismatch_rel = math.sqrt(se_cv_rel**2 + se_hold_rel**2)

        se_cv = se_cv_rel * baseline_err
        se_hold = se_hold_rel * baseline_err

        # Relative error thresholds scaled to baseline error magnitude
        mismatch_threshold = min(0.25 * baseline_err, max(0.04 * baseline_err, 2.58 * se_mismatch_rel * baseline_err))
        ceiling_eps = min(0.12 * baseline_err, max(0.02 * baseline_err, 1.96 * se_cv))
        bias_threshold = min(0.45 * baseline_err, max(0.10 * baseline_err, 0.20 * baseline_err + 1.96 * se_cv))
        variance_threshold = min(0.25 * baseline_err, max(0.05 * baseline_err, 2.5 * se_cv))
        calibration_threshold = min(0.30 * baseline_err, max(0.05 * baseline_err, 1.96 * se_cv))

    return {
        "mismatch_threshold": float(mismatch_threshold),
        "ceiling_eps": float(ceiling_eps),
        "bias_threshold": float(bias_threshold),
        "variance_threshold": float(variance_threshold),
        "calibration_threshold": float(calibration_threshold),
        "se_cv": float(se_cv),
        "se_hold": float(se_hold),
        "is_regression": is_regression,
    }


def diagnose(
    train_score: float,
    cv_score: float,
    holdout_score: Optional[float] = None,
    naive_baseline_score: float = 0.5,
    ceiling_estimate: Optional[float] = None,
    calibration_error: Optional[float] = None,
    task_type: str = "binary",
    metric_name: str = "accuracy",
    greater_is_better: bool = True,
    n_samples: int = 1000,
    n_holdout: int = 200,
    custom_thresholds: Optional[Dict[str, float]] = None,
) -> Tuple[str, Dict[str, Any]]:
    """
    Deterministically diagnoses model performance bottlenecks using statistically derived thresholds.

    Priority Order:
    1. MISMATCH: Checked first — if CV vs Holdout gap exceeds statistical 99% CI, metrics are untrustworthy.
    2. NEAR_CEILING: Distance to statistical feasibility ceiling is within 95% CI sampling noise.
    3. BIAS: Performance improvement over naive baseline is insufficient.
    4. VARIANCE: Overfitting gap between training score and CV score exceeds variance threshold.
    5. CALIBRATION_ONLY: High probability calibration error despite acceptable score.
    6. THRESHOLD_ONLY: Fallback when metrics are stable.
    """
    thresholds = derive_diagnostic_thresholds(
        n_samples=n_samples,
        n_holdout=n_holdout,
        task_type=task_type,
        metric_name=metric_name,
        naive_baseline=naive_baseline_score,
        greater_is_better=greater_is_better,
    )
    if custom_thresholds:
        thresholds.update(custom_thresholds)

    evidence: Dict[str, Any] = {
        "train_score": train_score,
        "cv_score": cv_score,
        "holdout_score": holdout_score,
        "naive_baseline_score": naive_baseline_score,
        "ceiling_estimate": ceiling_estimate,
        "calibration_error": calibration_error,
        "task_type": task_type,
        "metric_name": metric_name,
        "greater_is_better": greater_is_better,
        "derived_thresholds": thresholds,
    }

    mismatch_th = thresholds["mismatch_threshold"]
    ceiling_eps = thresholds["ceiling_eps"]
    bias_th = thresholds["bias_threshold"]
    variance_th = thresholds["variance_threshold"]
    calib_th = thresholds["calibration_threshold"]

    # 1. Mismatch check (CV vs Holdout gap)
    if holdout_score is not None:
        if greater_is_better:
            cv_holdout_gap = cv_score - holdout_score
        else:
            cv_holdout_gap = holdout_score - cv_score

        evidence["cv_holdout_gap"] = cv_holdout_gap
        if abs(cv_holdout_gap) > mismatch_th:
            return "MISMATCH", evidence

    # 2. Near-ceiling check
    if ceiling_estimate is not None:
        if greater_is_better:
            distance_to_ceiling = ceiling_estimate - cv_score
        else:
            distance_to_ceiling = cv_score - ceiling_estimate

        evidence["distance_to_ceiling"] = distance_to_ceiling
        if distance_to_ceiling < ceiling_eps:
            return "NEAR_CEILING", evidence

    # 3. Bias check (Underfitting vs Naive Baseline)
    if greater_is_better:
        gap_vs_naive = cv_score - naive_baseline_score
    else:
        gap_vs_naive = naive_baseline_score - cv_score

    evidence["gap_vs_naive"] = gap_vs_naive
    if gap_vs_naive < bias_th:
        return "BIAS", evidence

    # 4. Variance check (Overfitting vs Train Score)
    if greater_is_better:
        train_cv_gap = train_score - cv_score
    else:
        train_cv_gap = cv_score - train_score

    evidence["train_cv_gap"] = train_cv_gap
    if train_cv_gap > variance_th:
        return "VARIANCE", evidence

    # 5. Calibration check
    if calibration_error is not None and calibration_error > calib_th:
        return "CALIBRATION_ONLY", evidence

    # 6. Default
    return "THRESHOLD_ONLY", evidence
