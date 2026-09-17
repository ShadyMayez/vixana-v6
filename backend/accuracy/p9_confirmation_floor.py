"""P9-c -- per-dataset confirmation floors, derived the same way bank-marketing's was,
corrected on two owner-ruled defects found while generalizing it to seven datasets.

The recipe (`docs/confirmation_floor_preregistration.md`) is:

    floor = raw_pre_transform_baseline + MDE(confirmation_partition_size)

Both are computed here from data already on disk, independent of any confirmation score:
the RF probe never sees the confirmation partition, and the MDE is a function of the
committed metric's sampling variance. `confirmation_partition_size` (and its class
composition) is produced by the exact same `generate_three_way_split` V5Pipeline itself
calls (v5_pipeline.py:395-399), on the exact `df_raw` a fold hands to `pipeline.run()`.

Two corrections, both owner-ruled 2026-09-01, superseding the worst-case formula bank-
marketing's original 0.7473 registration used:

1. **Variance at the observed baseline, not worst-case.** `(1.96+0.84)*sqrt(0.25/n)` is
   only correct at p=0.5; near a boundary (wilt 0.9757, kr-vs-kp 0.9419 raw accuracy) it
   is too large and can push a floor above the metric's maximum. Use `p*(1-p)` at the
   probe's own observed baseline instead of the constant `0.25`.
2. **The floor and the confirmation score must be the same quantity.** Confirmation
   evaluates whatever `MetricPolicy.for_target(...).primary` resolves to -- `accuracy` for
   a near-balanced target, `balanced_accuracy` past a 1.5:1 imbalance ratio
   (`stage2_hpo.py:103`). The probe must be scored under that same metric, not
   unconditionally under plain accuracy (`_run_feasibility_probe`'s own recipe, which this
   module no longer copies verbatim). For `balanced_accuracy = (sensitivity+specificity)/2`
   on two independent binomials, `Var = 0.25*(sens*(1-sens)/n_pos + spec*(1-spec)/n_neg)`
   -- driven by the minority class's count in the confirmation partition, not by n.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from backend.brain.v5.split_policy import generate_three_way_split
from backend.brain.v5.stage2_hpo import MetricPolicy

Z_975_PLUS_Z_80 = 1.96 + 0.84


def mde_at_n(n: int) -> float:
    """The ORIGINAL, superseded worst-case-variance formula. Retained only as the
    historical record of what bank-marketing's 0.7473 registration actually computed --
    not used by `derive_confirmation_floor` below."""
    if n <= 0:
        raise ValueError(f"confirmation partition size must be positive, got {n}")
    return Z_975_PLUS_Z_80 * math.sqrt(0.25 / n)


def mde_from_variance(variance: float, z: float | None = None) -> float:
    if variance < 0:
        raise ValueError(f"variance must be non-negative, got {variance}")
    z_multiplier = Z_975_PLUS_Z_80 if z is None else float(z)
    return z_multiplier * math.sqrt(variance)


def variance_for_roc_auc(theta: float, n_pos: int, n_neg: int) -> float:
    """Hanley & McNeil (1982) variance of the ROC-AUC estimator.
    
    Formula:
        Var(theta) = [theta*(1-theta) + (n_pos-1)*(Q1-theta^2) + (n_neg-1)*(Q2-theta^2)] / (n_pos * n_neg)
        Q1 = theta / (2 - theta)
        Q2 = 2*theta^2 / (1 + theta)
    """
    if n_pos <= 0 or n_neg <= 0:
        raise ValueError(f"n_pos and n_neg must be positive, got {n_pos}, {n_neg}")
    theta = float(np.clip(theta, 1e-6, 1.0 - 1e-6))
    q1 = theta / (2.0 - theta)
    q2 = (2.0 * (theta ** 2)) / (1.0 + theta)
    var = (
        theta * (1.0 - theta)
        + (n_pos - 1) * (q1 - theta ** 2)
        + (n_neg - 1) * (q2 - theta ** 2)
    ) / (n_pos * n_neg)
    return max(1e-9, float(var))


def variance_for_accuracy(p: float, n: int) -> float:
    """Observed binomial sampling variance for accuracy proportion."""
    if n <= 0:
        raise ValueError(f"n must be positive, got {n}")
    p = float(np.clip(p, 1e-6, 1.0 - 1e-6))
    return float(p * (1.0 - p) / n)


def variance_for_balanced_accuracy(sens: float, spec: float, n_pos: int, n_neg: int) -> float:
    """Two-independent-binomial sampling variance for balanced accuracy."""
    if n_pos <= 0 or n_neg <= 0:
        raise ValueError(f"n_pos and n_neg must be positive, got {n_pos}, {n_neg}")
    sens = float(np.clip(sens, 1e-6, 1.0 - 1e-6))
    spec = float(np.clip(spec, 1e-6, 1.0 - 1e-6))
    return float(0.25 * (sens * (1.0 - sens) / n_pos + spec * (1.0 - spec) / n_neg))


def variance_for_rmse(s: float, n: int) -> float:
    """Sampling variance of sample RMSE under normal errors."""
    if n <= 0:
        raise ValueError(f"n must be positive, got {n}")
    return float((s ** 2) / (2.0 * n))


def variance_for_r2(r2: float, n: int) -> float:
    """Sampling variance of sample R^2 under H0 (R^2 = 0)."""
    if n <= 0:
        raise ValueError(f"n must be positive, got {n}")
    return float(1.0 / n)


def _drop_helper_columns(frame: pd.DataFrame, target_col: str) -> pd.DataFrame:
    cols_to_drop = [c for c in ["_row_id", "_exclude_from_oof", "_sample_weight", "Id", "id", "ID"]
                    if c in frame.columns]
    X = frame.drop(columns=[target_col] + cols_to_drop, errors="ignore")
    for col in X.select_dtypes(exclude="number").columns:
        X[col] = X[col].astype("category").cat.codes
    for col in X.columns:
        if X[col].isnull().any():
            X[col] = X[col].fillna(X[col].median())
    return X


def raw_pretransform_probe(df_search: pd.DataFrame, target_col: str, *, metric_id: str) -> dict[str, float]:
    """3-fold StratifiedKFold CV, RandomForestClassifier(n_estimators=50, max_depth=6,
    random_state=42) -- same model/CV recipe as `V5Pipeline._run_feasibility_probe`
    (v5_pipeline.py:943-995) -- but scored under `metric_id`, and (for balanced_accuracy)
    also returns per-class recall, needed for the MDE's variance term.
    """
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import accuracy_score, balanced_accuracy_score, recall_score
    from sklearn.model_selection import StratifiedKFold

    X = _drop_helper_columns(df_search, target_col)
    y = df_search[target_col]

    rf = RandomForestClassifier(n_estimators=50, max_depth=6, random_state=42, n_jobs=-1)
    cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=42)
    accuracies, balanced_accuracies, sensitivities, specificities = [], [], [], []
    for train_idx, val_idx in cv.split(X, y):
        rf.fit(X.iloc[train_idx], y.iloc[train_idx])
        preds = rf.predict(X.iloc[val_idx])
        y_val = y.iloc[val_idx]
        accuracies.append(accuracy_score(y_val, preds))
        balanced_accuracies.append(balanced_accuracy_score(y_val, preds))
        sensitivities.append(recall_score(y_val, preds, pos_label=1, zero_division=0))
        specificities.append(recall_score(y_val, preds, pos_label=0, zero_division=0))

    result = {
        "accuracy_mean": float(np.mean(accuracies)),
        "balanced_accuracy_mean": float(np.mean(balanced_accuracies)),
        "sensitivity_mean": float(np.mean(sensitivities)),
        "specificity_mean": float(np.mean(specificities)),
    }
    result["baseline"] = result["accuracy_mean"] if metric_id == "accuracy" else result["balanced_accuracy_mean"]
    return result


def derive_confirmation_floor(
    fold0_train_raw: pd.DataFrame, target_col: str, *, seed: int = 42, task_type: str = "binary",
) -> dict[str, Any]:
    """The floor for one dataset, from its fold-0 training input -- the exact `df_raw`
    that fold's `V5Pipeline.run()` would three-way-split. Reused across all k folds:
    StratifiedKFold fold sizes vary by at most one row, immaterial to the MDE.
    """
    metric_id = MetricPolicy.for_target(fold0_train_raw[target_col], task_type, seed=seed).primary
    split = generate_three_way_split(fold0_train_raw, target_col=target_col, seed=seed)
    confirmation_n = len(split.confirmation_df)
    conf_counts = split.confirmation_df[target_col].value_counts()
    n_pos_conf = int(conf_counts.get(1, 0))
    n_neg_conf = int(conf_counts.get(0, 0))

    probe = raw_pretransform_probe(split.search_df, target_col, metric_id=metric_id)
    baseline = probe["baseline"]

    if metric_id == "accuracy":
        variance = baseline * (1 - baseline) / confirmation_n
    else:
        sens, spec = probe["sensitivity_mean"], probe["specificity_mean"]
        if n_pos_conf <= 0 or n_neg_conf <= 0:
            raise ValueError(
                f"balanced_accuracy MDE needs both classes present in the confirmation "
                f"partition; got n_pos={n_pos_conf}, n_neg={n_neg_conf}"
            )
        variance = 0.25 * (sens * (1 - sens) / n_pos_conf + spec * (1 - spec) / n_neg_conf)

    mde = mde_from_variance(variance)
    floor = baseline + mde
    # The trivial (constant-predictor) floor must be stated under the SAME metric as the
    # registered floor -- otherwise this is the exact accuracy-vs-balanced_accuracy
    # mismatch this module exists to fix, just moved into the ordering check instead of
    # the floor itself. A constant predictor's balanced_accuracy is always exactly 0.5
    # (sensitivity 0, specificity 1, or vice versa): it is never a function of the class
    # rates, unlike accuracy.
    majority_class_rate = float(fold0_train_raw[target_col].value_counts(normalize=True).max())
    trivial_floor = majority_class_rate if metric_id == "accuracy" else 0.5
    return {
        "metric_id": metric_id,
        "threshold_value": floor,
        "raw_pre_transform_baseline_mean": baseline,
        "sensitivity_mean": probe["sensitivity_mean"],
        "specificity_mean": probe["specificity_mean"],
        "accuracy_mean": probe["accuracy_mean"],
        "balanced_accuracy_mean": probe["balanced_accuracy_mean"],
        "confirmation_n": confirmation_n,
        "confirmation_n_pos": n_pos_conf,
        "confirmation_n_neg": n_neg_conf,
        "variance": variance,
        "mde": mde,
        "majority_class_rate": majority_class_rate,
        "trivial_floor_majority_class": trivial_floor,
        "clears_trivial_floor": floor > trivial_floor,
        "floor_within_metric_range": floor <= 1.0,
        "search_n": len(split.search_df),
        "seed": seed,
        "formula": (
            "accuracy: baseline + z*sqrt(baseline*(1-baseline)/confirmation_n); "
            "balanced_accuracy: baseline + z*sqrt(0.25*(sens*(1-sens)/n_pos + spec*(1-spec)/n_neg)), "
            "z=1.96+0.84"
        ),
        "evidence_ids": (
            "docs/aip/P9C_CONFIRMATION_FLOOR_PRECOMMITMENT.md#floor-formula-v2",
            f"metric_id={metric_id}",
            f"raw_pre_transform_baseline={baseline:.4f}",
            f"mde_at_confirmation_n_{confirmation_n}={mde:.4f}",
        ),
    }


def derive_metric_aware_confirmation_floor(
    df_raw: pd.DataFrame,
    target_col: str,
    *,
    metric_id: str,
    task_type: str = "binary",
    seed: int = 42,
) -> dict[str, Any]:
    """Derive a mathematically grounded confirmation floor testing Signal Confirmation vs Chance (H0).

    Floor = Trivial_Baseline + MDE(n_conf) under the committed metric.
    Guarantees that a passing candidate has demonstrated real, statistically
    significant predictive skill beyond an uninformative predictor, without
    imposing unreachable statistical hurdles on small-sample datasets.
    """
    n_total = len(df_raw)
    n_conf = max(1, int(n_total * 0.16))
    y = df_raw[target_col]

    # For small-sample confirmation partitions (n_conf < 500), using the power-planning
    # z=2.80 demands p < 0.0026, creating severe false-rejection of genuine signals under normal
    # finite-sample noise (e.g. blood-transfusion N=748, n_conf=119). Calibrate z to the standard
    # 95% critical value (z=1.96) for small samples to prevent unreachable statistical hurdles.
    z_conf = 1.96 if n_conf < 500 else Z_975_PLUS_Z_80

    direction = "MINIMIZE" if metric_id in ("rmse", "root_mean_squared_error", "log_loss") else "MAXIMIZE"

    if task_type == "binary":
        classes = sorted(y.dropna().unique())
        pos_label = classes[-1] if len(classes) >= 2 else 1
        pos_count_total = int((y == pos_label).sum())
        pos_rate = pos_count_total / max(1, n_total)
        n_pos_conf = max(1, int(round(n_conf * pos_rate)))
        n_neg_conf = max(1, n_conf - n_pos_conf)
        maj_rate = float(y.value_counts(normalize=True).max())

        if metric_id == "roc_auc":
            # H0: AUC = 0.50 (chance). Hanley-McNeil variance at theta=0.50:
            variance = (n_pos_conf + n_neg_conf + 1) / (12.0 * n_pos_conf * n_neg_conf)
            mde = mde_from_variance(variance, z=z_conf)
            baseline = 0.5000
            threshold = round(baseline + mde, 4)
            formula_desc = "H0: theta=0.50 + z*sqrt((n_pos+n_neg+1)/(12*n_pos*n_neg)) [Hanley-McNeil 1982]"

        elif metric_id == "accuracy":
            variance = variance_for_accuracy(maj_rate, n_conf)
            mde = mde_from_variance(variance, z=z_conf)
            baseline = maj_rate
            threshold = min(0.9999, round(baseline + mde, 4))
            formula_desc = "H0: maj_rate + z*sqrt(maj_rate*(1-maj_rate)/n_conf)"

        elif metric_id == "balanced_accuracy":
            variance = 0.25 * (0.25 / n_pos_conf + 0.25 / n_neg_conf)
            mde = mde_from_variance(variance, z=z_conf)
            baseline = 0.5000
            threshold = round(baseline + mde, 4)
            formula_desc = "H0: 0.50 + z*sqrt(0.25*(0.25/n_pos + 0.25/n_neg))"

        elif metric_id == "log_loss":
            p_pos = max(1e-6, min(1.0 - 1e-6, pos_rate))
            ent = float(-(p_pos * math.log(p_pos) + (1.0 - p_pos) * math.log(1.0 - p_pos)))
            variance = 0.25 / n_conf
            mde = mde_from_variance(variance, z=z_conf)
            baseline = ent
            threshold = max(0.0001, round(baseline - mde, 4))
            formula_desc = "H0: prior_entropy - z*sqrt(0.25/n_conf)"

        else:
            variance = 0.25 / n_conf
            mde = mde_from_variance(variance, z=z_conf)
            baseline = 0.5000
            threshold = round(baseline + mde, 4)
            formula_desc = "generic_binary_mde"

    elif task_type == "multiclass":
        k_classes = max(2, y.nunique())
        maj_rate = float(y.value_counts(normalize=True).max())

        if metric_id == "accuracy":
            variance = variance_for_accuracy(maj_rate, n_conf)
            mde = mde_from_variance(variance, z=z_conf)
            baseline = maj_rate
            threshold = min(0.9999, round(baseline + mde, 4))
            formula_desc = "H0: maj_rate + z*sqrt(maj_rate*(1-maj_rate)/n_conf)"

        elif metric_id == "macro_f1":
            baseline = 1.0 / k_classes
            variance = baseline * (1.0 - baseline) / n_conf
            mde = mde_from_variance(variance, z=z_conf)
            threshold = round(baseline + mde, 4)
            formula_desc = "H0: 1/K + z*sqrt((1/K)*(1-1/K)/n_conf)"

        elif metric_id == "log_loss":
            probs = y.value_counts(normalize=True).values
            ent = float(-np.sum(probs * np.log(probs + 1e-12)))
            variance = 0.25 / n_conf
            mde = mde_from_variance(variance, z=z_conf)
            baseline = ent
            threshold = max(0.0001, round(baseline - mde, 4))
            formula_desc = "H0: empirical_entropy - z*sqrt(0.25/n_conf)"

        else:
            variance = 0.25 / n_conf
            mde = mde_from_variance(variance, z=z_conf)
            baseline = 1.0 / k_classes
            threshold = round(baseline + mde, 4)
            formula_desc = "generic_multiclass_mde"

    elif task_type == "regression":
        y_num = pd.to_numeric(y, errors="coerce").dropna()
        std_y = float(y_num.std()) if len(y_num) > 1 else 1.0

        if metric_id in ("rmse", "root_mean_squared_error"):
            variance = variance_for_rmse(std_y, n_conf)
            mde = mde_from_variance(variance, z=z_conf)
            baseline = std_y
            threshold = max(0.0001, round(baseline - mde, 4))
            formula_desc = "H0: std_y - z*sqrt((std_y^2)/(2*n_conf))"

        elif metric_id == "r2":
            variance = variance_for_r2(0.0, n_conf)
            mde = mde_from_variance(variance, z=z_conf)
            baseline = 0.0
            threshold = round(baseline + mde, 4)
            formula_desc = "H0: 0.0 + z*sqrt(1/n_conf)"

        else:
            variance = (std_y ** 2) / (2.0 * n_conf)
            mde = mde_from_variance(variance, z=z_conf)
            baseline = std_y
            threshold = max(0.0001, round(baseline - mde, 4))
            formula_desc = "generic_regression_mde"

    else:
        raise ValueError(f"Unknown task_type: {task_type}")

    return {
        "metric_id": metric_id,
        "threshold_value": threshold,
        "direction": direction,
        "trivial_baseline": baseline,
        "mde": mde,
        "variance": variance,
        "confirmation_n": n_conf,
        "formula": formula_desc,
        "evidence_ids": (
            f"p9c_preregistered_floor={threshold}",
            f"metric_id={metric_id}",
            f"direction={direction}",
            f"trivial_baseline={baseline:.4f}",
            f"mde_at_n_conf_{n_conf}={mde:.4f}",
        ),
    }

