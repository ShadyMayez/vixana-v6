"""
HPO Search Spaces for V5 Pipeline.

All learning_rate params use float_log for proper log-scale search.
WARM_STARTS provide literature defaults as initial Optuna trials.

Format per param:
  ("float_log", low, high)   — log-uniform float
  ("float", low, high)       — uniform float
  ("int", low, high)         — uniform int
  ("categorical", [values])  — categorical
"""

from __future__ import annotations

from typing import Any

HPO_SPACES: dict[str, dict[str, tuple[str, Any, ...]]] = {
    "XGBoost": {
        "learning_rate":    ("float_log",   1e-3,  0.3),
        "max_depth":        ("int",          3,     10),
        "n_estimators":     ("int",          100,   1000),
        "subsample":        ("float",        0.5,   1.0),
        "colsample_bytree": ("float",        0.4,   1.0),
        "reg_alpha":        ("float_log",    1e-4,  10.0),
        "reg_lambda":       ("float_log",    1e-4,  10.0),
        "min_child_weight": ("int",          1,     20),
    },
    "LightGBM": {
        "learning_rate":    ("float_log",   1e-3,  0.3),
        "num_leaves":       ("int",          20,    300),
        "n_estimators":     ("int",          100,   1000),
        "min_child_samples": ("int",         5,     100),
        "reg_alpha":        ("float_log",    1e-4,  10.0),
        "reg_lambda":       ("float_log",    1e-4,  10.0),
        "feature_fraction": ("float",        0.4,   1.0),
        "bagging_fraction": ("float",        0.4,   1.0),
    },
    "CatBoost": {
        "learning_rate":    ("float_log",   1e-3,  0.3),
        "depth":            ("int",          4,     8),
        "l2_leaf_reg":      ("float_log",    1e-2,  10.0),
        "iterations":       ("int",          100,   500),
        "random_strength":  ("float_log",    1e-3,  10.0),
        "bagging_temperature": ("float",     0.0,   1.0),
    },
    "RandomForest": {
        "n_estimators":     ("int",          100,   800),
        "max_depth":        ("int",          3,     20),
        "min_samples_split": ("int",         2,     20),
        "min_samples_leaf": ("int",          1,     10),
        "max_features":     ("float",        0.3,   1.0),
    },
    "ExtraTrees": {
        "n_estimators":     ("int",          100,   600),
        "max_depth":        ("int",          3,     20),
        "min_samples_split": ("int",         2,     20),
        "min_samples_leaf": ("int",          1,     10),
    },
    "GradientBoosting": {
        "learning_rate":    ("float_log",   1e-3,  0.3),
        "n_estimators":     ("int",          100,   500),
        "max_depth":        ("int",          2,     8),
        "subsample":        ("float",        0.5,   1.0),
        "min_samples_split": ("int",         2,     20),
    },
    "EBM": {
        "max_bins":         ("int",          64,    512),
        "outer_bags":       ("int",          4,     16),
        "learning_rate":    ("float_log",    1e-3,  0.2),
        "max_leaves":       ("int",          2,     8),
    },
    "RegularizedLinear": {
        "alpha":            ("float_log",    1e-5,  10.0),
        "l1_ratio":         ("float",        0.0,   1.0),
    },
}


WARM_STARTS: dict[str, dict[str, Any]] = {
    "XGBoost": {
        "learning_rate": 0.05,
        "max_depth": 6,
        "n_estimators": 500,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "reg_alpha": 0.1,
        "reg_lambda": 1.0,
        "min_child_weight": 5,
    },
    "LightGBM": {
        "learning_rate": 0.05,
        "num_leaves": 63,
        "n_estimators": 500,
        "min_child_samples": 10,
        "reg_alpha": 1.0,
        "reg_lambda": 1.0,
        "feature_fraction": 0.8,
        "bagging_fraction": 0.8,
    },
    "CatBoost": {
        "learning_rate": 0.05,
        "depth": 6,
        "l2_leaf_reg": 3.0,
        "iterations": 500,
        "random_strength": 1.0,
        "bagging_temperature": 0.5,
    },
    "RandomForest": {
        "n_estimators": 200,
        "max_depth": 10,
        "min_samples_split": 5,
        "min_samples_leaf": 2,
        "max_features": 0.7,
    },
    "ExtraTrees": {
        "n_estimators": 200,
        "max_depth": 10,
        "min_samples_split": 5,
        "min_samples_leaf": 2,
    },
    "GradientBoosting": {
        "learning_rate": 0.05,
        "n_estimators": 300,
        "max_depth": 4,
        "subsample": 0.8,
        "min_samples_split": 5,
    },
    "EBM": {
        "max_bins": 256,
        "outer_bags": 8,
        "learning_rate": 0.01,
        "max_leaves": 3,
    },
    "RegularizedLinear": {
        "alpha": 0.1,
        "l1_ratio": 0.5,
    },
}
