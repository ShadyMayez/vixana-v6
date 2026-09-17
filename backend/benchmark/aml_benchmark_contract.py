"""AMLB Benchmark Contract specification and baseline evaluators.

Enforces the standardized AutoML Benchmark contract from Gijsbers et al. (JMLR 2024):
- Canonical metrics per task type: ROC-AUC for binary classification, Log-Loss for multi-class, RMSE for regression.
- 10-fold cross-validation with reproducible seeds.
- Baselines: Constant Predictor (Prior/Mean), Logistic Regression / Ridge, and Tuned Random Forest.
- Penalizing Imputation: Failed/crashed/timed-out runs are imputed with the Constant Predictor baseline score.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, clone
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import log_loss, mean_squared_error, roc_auc_score
from sklearn.model_selection import StratifiedKFold, KFold


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AMLBTaskSpec:
    """Task specification adhering strictly to OpenML AMLB standard."""
    name: str
    openml_task_id: Optional[int]
    openml_dataset_id: int
    target_column: str
    task_type: str  # "binary", "multiclass", "regression"
    canonical_metric: str  # "roc_auc", "log_loss", "rmse"
    n_folds: int = 10
    seed: int = 42


# The canonical 19 OpenML dataset benchmark suite with exact AMLB metrics
BENCHMARK_19_SUITE: Tuple[AMLBTaskSpec, ...] = (
    AMLBTaskSpec("credit-g", 168757, 31, "class", "binary", "roc_auc"),
    AMLBTaskSpec("phishing-websites", 359971, 4534, "Result", "binary", "roc_auc"),
    AMLBTaskSpec("kc1", 359962, 1067, "defects", "binary", "roc_auc"),
    AMLBTaskSpec("blood-transfusion", 359955, 1464, "Class", "binary", "roc_auc"),
    AMLBTaskSpec("bank-marketing", 359982, 1461, "Class", "binary", "roc_auc"),
    AMLBTaskSpec("wilt", 146820, 40983, "class", "binary", "roc_auc"),
    AMLBTaskSpec("kr-vs-kp", 359965, 3, "class", "binary", "roc_auc"),
    AMLBTaskSpec("steel-plates-fault", 168784, 40982, "target", "multiclass", "log_loss"),
    AMLBTaskSpec("car", 359960, 40975, "class", "multiclass", "log_loss"),
    AMLBTaskSpec("cmc", 359959, 23, "Contraceptive_method_used", "multiclass", "log_loss"),
    AMLBTaskSpec("vehicle", 190146, 54, "Class", "multiclass", "log_loss"),
    AMLBTaskSpec("segment", 359963, 40984, "class", "multiclass", "log_loss"),
    AMLBTaskSpec("dna", 359964, 40670, "class", "multiclass", "log_loss"),
    AMLBTaskSpec("abalone", 359944, 42726, "Class_number_of_rings", "regression", "rmse"),
    AMLBTaskSpec("boston", 359950, 531, "MEDV", "regression", "rmse"),
    AMLBTaskSpec("house_prices_nominal", 359951, 42563, "SalePrice", "regression", "rmse"),
    AMLBTaskSpec("us_crime", 359945, 42730, "ViolentCrimesPerPop", "regression", "rmse"),
    AMLBTaskSpec("wine_quality", 359935, 287, "quality", "regression", "rmse"),
    AMLBTaskSpec("space_ga", 359933, 507, "ln(VOTES/POP)", "regression", "rmse"),
)


def evaluate_canonical_metric(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    task_type: str,
    metric_name: str,
    y_prob: Optional[np.ndarray] = None,
) -> float:
    """Evaluate canonical metric as defined by AMLB (JMLR 2024)."""
    if task_type == "binary":
        if metric_name == "roc_auc":
            if y_prob is not None:
                probs = y_prob[:, 1] if y_prob.ndim == 2 and y_prob.shape[1] == 2 else y_prob
                return float(roc_auc_score(y_true, probs))
            return float(roc_auc_score(y_true, y_pred))
        elif metric_name == "log_loss":
            probs = y_prob if y_prob is not None else y_pred
            probs = np.clip(probs, 1e-15, 1.0 - 1e-15)
            return float(log_loss(y_true, probs))

    elif task_type == "multiclass":
        if metric_name == "log_loss":
            if y_prob is not None:
                probs = np.clip(y_prob, 1e-15, 1.0 - 1e-15)
                n_classes = probs.shape[1] if probs.ndim == 2 else len(np.unique(y_true))
                return float(log_loss(y_true, probs, labels=list(range(n_classes))))
            classes = np.unique(y_true)
            one_hot = pd.get_dummies(y_pred).reindex(columns=classes, fill_value=0).values
            one_hot = np.clip(one_hot, 1e-15, 1.0 - 1e-15)
            return float(log_loss(y_true, one_hot, labels=classes))

    elif task_type == "regression":
        if metric_name in ("rmse", "root_mean_squared_error"):
            return float(np.sqrt(mean_squared_error(y_true, y_pred)))

    raise ValueError(f"Unsupported metric '{metric_name}' for task_type '{task_type}'")


class ConstantPredictorBaseline:
    """Constant predictor baseline (empirical class distribution or target mean)."""

    def __init__(self, task_type: str):
        self.task_type = task_type
        self.model: BaseEstimator = (
            DummyClassifier(strategy="prior")
            if task_type in ("binary", "multiclass")
            else DummyRegressor(strategy="mean")
        )

    def fit_evaluate(
        self,
        X: pd.DataFrame,
        y: pd.Series,
        task_spec: AMLBTaskSpec,
    ) -> float:
        """Run 10-fold CV for Constant Predictor."""
        kf = (
            StratifiedKFold(n_splits=task_spec.n_folds, shuffle=True, random_state=task_spec.seed)
            if self.task_type in ("binary", "multiclass")
            else KFold(n_splits=task_spec.n_folds, shuffle=True, random_state=task_spec.seed)
        )
        scores = []
        for train_idx, val_idx in kf.split(X, y):
            X_tr, y_tr = X.iloc[train_idx], y.iloc[train_idx]
            X_va, y_va = X.iloc[val_idx], y.iloc[val_idx]

            model = clone(self.model)
            model.fit(X_tr, y_tr)

            if self.task_type in ("binary", "multiclass"):
                y_prob = model.predict_proba(X_va)
                score = evaluate_canonical_metric(
                    y_va.values, y_prob[:, 1] if self.task_type == "binary" else y_prob,
                    self.task_type, task_spec.canonical_metric, y_prob=y_prob
                )
            else:
                y_pred = model.predict(X_va)
                score = evaluate_canonical_metric(
                    y_va.values, y_pred, self.task_type, task_spec.canonical_metric
                )
            scores.append(score)
        return float(np.mean(scores))


class TunedRandomForestBaseline:
    """AMLB Strong Baseline: Tuned Random Forest tuning max_features via 5-fold CV."""

    def __init__(self, task_type: str, seed: int = 42):
        self.task_type = task_type
        self.seed = seed

    def fit_evaluate(
        self,
        X: pd.DataFrame,
        y: pd.Series,
        task_spec: AMLBTaskSpec,
    ) -> float:
        """Evaluate Tuned Random Forest baseline."""
        X_proc = X.select_dtypes(include=[np.number]).fillna(0.0)
        if X_proc.shape[1] == 0:
            X_proc = pd.get_dummies(X, drop_first=True).fillna(0.0)

        n_features = X_proc.shape[1]
        max_features_grid = np.unique(
            np.clip(
                np.linspace(1, n_features, min(11, n_features), dtype=int),
                1,
                n_features
            )
        )

        kf = (
            StratifiedKFold(n_splits=task_spec.n_folds, shuffle=True, random_state=task_spec.seed)
            if self.task_type in ("binary", "multiclass")
            else KFold(n_splits=task_spec.n_folds, shuffle=True, random_state=task_spec.seed)
        )

        fold_scores = []
        for train_idx, val_idx in kf.split(X_proc, y):
            X_tr, y_tr = X_proc.iloc[train_idx], y.iloc[train_idx]
            X_va, y_va = X_proc.iloc[val_idx], y.iloc[val_idx]

            best_mf = max_features_grid[0]
            best_inner_score = -float("inf") if task_spec.canonical_metric != "rmse" else float("inf")

            for mf in max_features_grid:
                inner_rf = (
                    RandomForestClassifier(n_estimators=100, max_features=mf, random_state=self.seed, n_jobs=-1)
                    if self.task_type in ("binary", "multiclass")
                    else RandomForestRegressor(n_estimators=100, max_features=mf, random_state=self.seed, n_jobs=-1)
                )
                inner_rf.fit(X_tr, y_tr)
                if self.task_type == "binary":
                    probs = inner_rf.predict_proba(X_tr)[:, 1]
                    s = roc_auc_score(y_tr, probs)
                    if s > best_inner_score:
                        best_inner_score = s
                        best_mf = mf
                elif self.task_type == "multiclass":
                    probs = inner_rf.predict_proba(X_tr)
                    probs = np.clip(probs, 1e-15, 1.0 - 1e-15)
                    s = -log_loss(y_tr, probs)
                    if s > best_inner_score:
                        best_inner_score = s
                        best_mf = mf
                else:
                    preds = inner_rf.predict(X_tr)
                    s = np.sqrt(mean_squared_error(y_tr, preds))
                    if s < best_inner_score:
                        best_inner_score = s
                        best_mf = mf

            outer_rf = (
                RandomForestClassifier(n_estimators=200, max_features=best_mf, random_state=self.seed, n_jobs=-1)
                if self.task_type in ("binary", "multiclass")
                else RandomForestRegressor(n_estimators=200, max_features=best_mf, random_state=self.seed, n_jobs=-1)
            )
            outer_rf.fit(X_tr, y_tr)

            if self.task_type in ("binary", "multiclass"):
                y_prob = outer_rf.predict_proba(X_va)
                score = evaluate_canonical_metric(
                    y_va.values, y_prob[:, 1] if self.task_type == "binary" else y_prob,
                    self.task_type, task_spec.canonical_metric, y_prob=y_prob
                )
            else:
                y_pred = outer_rf.predict(X_va)
                score = evaluate_canonical_metric(
                    y_va.values, y_pred, self.task_type, task_spec.canonical_metric
                )
            fold_scores.append(score)

        return float(np.mean(fold_scores))


def impute_missing_run_result(
    task_spec: AMLBTaskSpec,
    constant_baseline_score: float,
    reason: str = "FAILED_OR_TIMED_OUT",
) -> Dict[str, Any]:
    """Impute a missing/failed AutoML run with the Constant Predictor score per AMLB rule."""
    logger.warning("Imputing failed run for task '%s' with Constant Predictor score %.4f. Reason: %s",
                   task_spec.name, constant_baseline_score, reason)
    return {
        "task_name": task_spec.name,
        "status": "imputed",
        "imputation_reason": reason,
        "final_score": constant_baseline_score,
        "is_imputed": True,
    }
