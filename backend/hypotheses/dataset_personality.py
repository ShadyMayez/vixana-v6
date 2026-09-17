"""Dataset Personality & Structural Diagnostic Profiler for Vixana.

Computes dataset structural meta-features and evaluates fast anchor baselines
(Linear vs Tree) to quantify problem non-linearity, feature cardinality,
imbalance, and missingness before initiating model search.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import log_loss, mean_squared_error, roc_auc_score
from sklearn.model_selection import StratifiedKFold, KFold


logger = logging.getLogger(__name__)


@dataclass
class DatasetPersonality:
    """Quantitative structural profile and anchor baseline metrics of a dataset."""
    n_samples: int
    n_features: int
    n_p_ratio: float
    task_type: str
    target_col: str
    imbalance_ratio: float
    num_categorical_cols: int
    max_cardinality: int
    num_missing_values: int
    ratio_missing: float
    linear_anchor_score: float
    tree_anchor_score: float
    non_linearity_gap: float
    recommended_anchors: Tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "n_samples": self.n_samples,
            "n_features": self.n_features,
            "n_p_ratio": round(self.n_p_ratio, 4),
            "task_type": self.task_type,
            "target_col": self.target_col,
            "imbalance_ratio": round(self.imbalance_ratio, 4),
            "num_categorical_cols": self.num_categorical_cols,
            "max_cardinality": self.max_cardinality,
            "num_missing_values": self.num_missing_values,
            "ratio_missing": round(self.ratio_missing, 4),
            "linear_anchor_score": round(self.linear_anchor_score, 4),
            "tree_anchor_score": round(self.tree_anchor_score, 4),
            "non_linearity_gap": round(self.non_linearity_gap, 4),
            "recommended_anchors": list(self.recommended_anchors),
        }


def profile_dataset_personality(
    df: pd.DataFrame,
    target_col: str,
    task_type: str,
    seed: int = 42,
) -> DatasetPersonality:
    """Analyze dataset structure and run fast 3-fold CV anchor baselines."""
    X = df.drop(columns=[target_col, "_row_id", "_exclude_from_oof"], errors="ignore")
    y = df[target_col]

    n_samples, n_features = X.shape
    n_p_ratio = n_samples / max(n_features, 1)

    # Imbalance ratio
    if task_type in ("binary", "multiclass"):
        counts = y.value_counts()
        imbalance_ratio = float(counts.max() / max(counts.min(), 1))
    else:
        imbalance_ratio = 1.0

    # Categorical & Missingness analysis
    cat_cols = X.select_dtypes(include=["object", "category"]).columns.tolist()
    num_categorical_cols = len(cat_cols)
    max_cardinality = int(max([X[c].nunique() for c in cat_cols], default=0))

    num_missing_values = int(X.isna().sum().sum())
    ratio_missing = float(num_missing_values / max(X.size, 1))

    # Fast 3-fold CV for Linear vs Tree Anchor
    X_proc = pd.get_dummies(X, drop_first=True).fillna(0.0)

    kf = (
        StratifiedKFold(n_splits=3, shuffle=True, random_state=seed)
        if task_type in ("binary", "multiclass")
        else KFold(n_splits=3, shuffle=True, random_state=seed)
    )

    linear_scores, tree_scores = [], []

    for train_idx, val_idx in kf.split(X_proc, y):
        X_tr, y_tr = X_proc.iloc[train_idx], y.iloc[train_idx]
        X_va, y_va = X_proc.iloc[val_idx], y.iloc[val_idx]

        # 1. Linear Model
        if task_type == "binary":
            lin = LogisticRegression(max_iter=500, random_state=seed)
            lin.fit(X_tr, y_tr)
            y_prob_lin = lin.predict_proba(X_va)[:, 1]
            lin_score = roc_auc_score(y_va, y_prob_lin)
        elif task_type == "multiclass":
            lin = LogisticRegression(max_iter=500, random_state=seed)
            lin.fit(X_tr, y_tr)
            y_prob_lin = np.clip(lin.predict_proba(X_va), 1e-15, 1.0 - 1e-15)
            lin_score = -log_loss(y_va, y_prob_lin)
        else:
            lin = Ridge(random_state=seed)
            lin.fit(X_tr, y_tr)
            preds_lin = lin.predict(X_va)
            lin_score = -np.sqrt(mean_squared_error(y_va, preds_lin))

        linear_scores.append(lin_score)

        # 2. Tree Model
        if task_type in ("binary", "multiclass"):
            tree = RandomForestClassifier(n_estimators=50, max_depth=8, random_state=seed, n_jobs=-1)
            tree.fit(X_tr, y_tr)
            if task_type == "binary":
                probs = tree.predict_proba(X_va)[:, 1]
                t_score = roc_auc_score(y_va, probs)
            else:
                probs = np.clip(tree.predict_proba(X_va), 1e-15, 1.0 - 1e-15)
                t_score = -log_loss(y_va, probs)
        else:
            tree = RandomForestRegressor(n_estimators=50, max_depth=8, random_state=seed, n_jobs=-1)
            tree.fit(X_tr, y_tr)
            preds = tree.predict(X_va)
            t_score = -np.sqrt(mean_squared_error(y_va, preds))

        tree_scores.append(t_score)

    linear_anchor_score = float(np.mean(linear_scores))
    tree_anchor_score = float(np.mean(tree_scores))

    if task_type == "regression":
        linear_anchor_score = abs(linear_anchor_score)
        tree_anchor_score = abs(tree_anchor_score)
        # For RMSE, lower is better, so gap is linear - tree
        non_linearity_gap = linear_anchor_score - tree_anchor_score
    else:
        # For AUC or neg log-loss, higher is better, so gap is tree - linear
        non_linearity_gap = tree_anchor_score - linear_anchor_score

    anchors = ["LogisticRegression" if task_type != "regression" else "Ridge"]
    if non_linearity_gap > 0.03:
        anchors.append("RandomForest")

    return DatasetPersonality(
        n_samples=n_samples,
        n_features=n_features,
        n_p_ratio=n_p_ratio,
        task_type=task_type,
        target_col=target_col,
        imbalance_ratio=imbalance_ratio,
        num_categorical_cols=num_categorical_cols,
        max_cardinality=max_cardinality,
        num_missing_values=num_missing_values,
        ratio_missing=ratio_missing,
        linear_anchor_score=linear_anchor_score,
        tree_anchor_score=tree_anchor_score,
        non_linearity_gap=non_linearity_gap,
        recommended_anchors=tuple(anchors),
    )
