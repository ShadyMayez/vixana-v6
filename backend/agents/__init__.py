from __future__ import annotations

import shutil
import os
import subprocess
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import (
    ExtraTreesClassifier,
    ExtraTreesRegressor,
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
    AdaBoostClassifier,
    AdaBoostRegressor,
    GradientBoostingClassifier,
    GradientBoostingRegressor,
    BaggingClassifier,
    BaggingRegressor,
)
from sklearn.linear_model import ElasticNet, LogisticRegression, Ridge, RidgeClassifier
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.svm import SVC, SVR, LinearSVC
from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
from sklearn.naive_bayes import GaussianNB
from sklearn.neural_network import MLPClassifier, MLPRegressor
from sklearn.gaussian_process import GaussianProcessRegressor

from .custom_tabular_nn import (
    VixanaTabularNNClassifier,
    VixanaTabularNNRegressor,
    VixanaTabularTransformerClassifier,
    VixanaTabularTransformerRegressor,
)

try:
    from lightgbm import LGBMClassifier, LGBMRegressor
except Exception:  # pragma: no cover
    LGBMClassifier = None
    LGBMRegressor = None

try:
    from xgboost import XGBClassifier, XGBRegressor
except Exception:  # pragma: no cover
    XGBClassifier = None
    XGBRegressor = None

try:
    from catboost import CatBoostClassifier, CatBoostRegressor
except Exception:  # pragma: no cover
    CatBoostClassifier = None
    CatBoostRegressor = None


def _normalize_lightgbm_input(X):
    if isinstance(X, pd.DataFrame):
        return X.to_numpy()
    return X


if LGBMClassifier is not None:
    class VixanaLGBMClassifier(LGBMClassifier):
        @property
        def feature_names_in_(self):
            return None

        @feature_names_in_.setter
        def feature_names_in_(self, value):
            self._vixana_feature_names_in = value

        @feature_names_in_.deleter
        def feature_names_in_(self):
            self._vixana_feature_names_in = None

        def fit(self, X, y, *args, **kwargs):
            return super().fit(_normalize_lightgbm_input(X), y, *args, **kwargs)

        def predict(self, X, *args, **kwargs):
            return super().predict(_normalize_lightgbm_input(X), *args, **kwargs)

        def predict_proba(self, X, *args, **kwargs):
            return super().predict_proba(_normalize_lightgbm_input(X), *args, **kwargs)
else:  # pragma: no cover
    VixanaLGBMClassifier = None


if LGBMRegressor is not None:
    class VixanaLGBMRegressor(LGBMRegressor):
        @property
        def feature_names_in_(self):
            return None

        @feature_names_in_.setter
        def feature_names_in_(self, value):
            self._vixana_feature_names_in = value

        @feature_names_in_.deleter
        def feature_names_in_(self):
            self._vixana_feature_names_in = None

        def fit(self, X, y, *args, **kwargs):
            return super().fit(_normalize_lightgbm_input(X), y, *args, **kwargs)

        def predict(self, X, *args, **kwargs):
            return super().predict(_normalize_lightgbm_input(X), *args, **kwargs)
else:  # pragma: no cover
    VixanaLGBMRegressor = None


CLASSIFICATION_MODELS = {
    "LogisticRegression": LogisticRegression,
    "LinearSVC": LinearSVC,
    "RandomForest": RandomForestClassifier,
    "ExtraTrees": ExtraTreesClassifier,
    "HistGradientBoosting": HistGradientBoostingClassifier,
    "KNeighborsClassifier": KNeighborsClassifier,
    "KNeighbors": KNeighborsClassifier,
    "XGBoost": XGBClassifier,
    "LightGBM": VixanaLGBMClassifier,
    "CatBoost": CatBoostClassifier,
    "AdaBoost": AdaBoostClassifier,
    "GradientBoosting": GradientBoostingClassifier,
    "SVC": SVC,
    "GaussianNB": GaussianNB,
    "MLPClassifier": MLPClassifier,
    "VixanaTabularNNClassifier": VixanaTabularNNClassifier,
    "VixanaTabularTransformerClassifier": VixanaTabularTransformerClassifier,
    "BaggingClassifier": BaggingClassifier,
    "RidgeClassifier": RidgeClassifier,
}

REGRESSION_MODELS = {
    "Ridge": Ridge,
    "ElasticNet": ElasticNet,
    "RandomForestRegressor": RandomForestRegressor,
    "ExtraTreesRegressor": ExtraTreesRegressor,
    "HistGradientBoostingRegressor": HistGradientBoostingRegressor,
    "KNeighborsRegressor": KNeighborsRegressor,
    "XGBoostRegressor": XGBRegressor,
    "LightGBMRegressor": VixanaLGBMRegressor,
    "CatBoostRegressor": CatBoostRegressor,
    "AdaBoostRegressor": AdaBoostRegressor,
    "GradientBoostingRegressor": GradientBoostingRegressor,
    "SVR": SVR,
    "GaussianProcessRegressor": GaussianProcessRegressor,
    "MLPRegressor": MLPRegressor,
    "VixanaTabularNNRegressor": VixanaTabularNNRegressor,
    "VixanaTabularTransformerRegressor": VixanaTabularTransformerRegressor,
    "BaggingRegressor": BaggingRegressor,
}


def sanitize_params(params: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in params.items():
        if isinstance(value, np.generic):
            clean[key] = value.item()
        else:
            clean[key] = value
    return clean


def apply_balancing_params(
    model_name: str,
    task_type: str,
    params: dict[str, Any] | None,
    balancing: str,
) -> dict[str, Any]:
    """Map V4 balancing intents onto estimator-specific parameters."""
    clean = sanitize_params(params or {})
    if task_type != "classification" or balancing != "class_weight":
        return clean

    adjusted = dict(clean)
    if model_name == "CatBoost":
        adjusted.pop("class_weight", None)
        adjusted.pop("class_weights", None)
        adjusted.setdefault("auto_class_weights", "Balanced")
        return adjusted

    adjusted.setdefault("class_weight", "balanced")
    return adjusted


def sanitize_logistic_regression_params(params: dict[str, Any]) -> dict[str, Any]:
    clean = dict(params)
    solver = str(clean.get("solver", "lbfgs"))
    penalty = str(clean.get("penalty", "l2"))
    if solver == "lbfgs" and penalty not in {"l2", "None", "none"}:
        clean["penalty"] = "l2"
    elif solver == "liblinear" and penalty not in {"l1", "l2"}:
        clean["penalty"] = "l2"
    elif solver == "saga" and penalty == "elasticnet":
        clean.setdefault("l1_ratio", 0.5)
    elif solver == "saga" and penalty not in {"l1", "l2", "elasticnet", "None", "none"}:
        clean["penalty"] = "l2"
    if clean.get("penalty") in {"None", "none"}:
        clean["penalty"] = None
    if clean.get("penalty") != "elasticnet":
        clean.pop("l1_ratio", None)
    return clean


@lru_cache(maxsize=1)
def gpu_available() -> bool:
    cvd = os.getenv("CUDA_VISIBLE_DEVICES")
    if cvd is not None and (cvd.strip() == "" or cvd.strip() == "-1"):
        return False
    try:
        import torch  # type: ignore
        return bool(torch.cuda.is_available())
    except ImportError:
        pass
    except Exception:
        pass
    if shutil.which("nvidia-smi") is None:
        return False
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        return result.returncode == 0 and bool(result.stdout.strip())
    except Exception:
        return False



def _gpu_boosting_params(model_name: str) -> dict[str, Any]:
    if not gpu_available():
        return {}
    if model_name in {"XGBoost", "XGBoostRegressor"}:
        return {"device": "cuda", "tree_method": "hist"}
    if model_name in {"CatBoost", "CatBoostRegressor"}:
        return {"task_type": "GPU"}
    return {}


def build_estimator(model_name: str, task_type: str, params: dict[str, Any] | None = None):
    params = sanitize_params(params or {})
    if model_name == "LogisticRegression":
        params = sanitize_logistic_regression_params(params)
    if task_type == "classification":
        registry = CLASSIFICATION_MODELS
        defaults = {
            "LogisticRegression": {"max_iter": 5000},
            "LinearSVC": {"dual": "auto"},
            "RandomForest": {"n_estimators": 200, "random_state": 42, "n_jobs": 1},
            "ExtraTrees": {"n_estimators": 250, "random_state": 42, "n_jobs": 1},
            "HistGradientBoosting": {"max_iter": 200, "random_state": 42},
            "KNeighborsClassifier": {"n_neighbors": 7},
            "KNeighbors": {"n_neighbors": 7},
            "XGBoost": {
                "n_estimators": 200,
                "random_state": 42,
                "verbosity": 0,
                "tree_method": "hist",
                "eval_metric": "logloss",
            },
            "LightGBM": {"n_estimators": 200, "random_state": 42, "verbose": -1},
            "CatBoost": {
                "iterations": 200,
                "random_state": 42,
                "verbose": 0,
                "allow_writing_files": False,
                "thread_count": 1,
            },
            "AdaBoost": {"n_estimators": 100, "random_state": 42},
            "GradientBoosting": {"n_estimators": 100, "random_state": 42},
            "SVC": {"probability": True, "random_state": 42},
            "GaussianNB": {},
            "MLPClassifier": {"max_iter": 1000, "random_state": 42},
            "VixanaTabularNNClassifier": {
                "hidden_layer_sizes": (256, 128),
                "learning_rate": 0.001,
                "batch_size": 128,
                "max_epochs": 200,
                "patience": 20,
                "dropout": 0.1,
                "weight_decay": 0.0001,
                "batch_norm": True,
                "random_state": 42,
            },
            "VixanaTabularTransformerClassifier": {
                "d_token": 64,
                "n_heads": 4,
                "n_layers": 2,
                "ffn_factor": 1.333,
                "dropout": 0.1,
                "residual_dropout": 0.0,
                "learning_rate": 5e-4,
                "weight_decay": 1e-5,
                "batch_size": 128,
                "max_epochs": 150,
                "patience": 20,
                "random_state": 42,
            },
            "BaggingClassifier": {"random_state": 42},
            "RidgeClassifier": {"random_state": 42},
        }
    else:
        registry = REGRESSION_MODELS
        defaults = {
            "Ridge": {"random_state": 42} if "random_state" in Ridge().get_params() else {},
            "ElasticNet": {"random_state": 42, "max_iter": 5000},
            "RandomForestRegressor": {"n_estimators": 200, "random_state": 42, "n_jobs": 1},
            "ExtraTreesRegressor": {"n_estimators": 250, "random_state": 42, "n_jobs": 1},
            "HistGradientBoostingRegressor": {"max_iter": 200, "random_state": 42},
            "KNeighborsRegressor": {"n_neighbors": 7},
            "XGBoostRegressor": {
                "n_estimators": 200,
                "random_state": 42,
                "verbosity": 0,
                "tree_method": "hist",
                "eval_metric": "rmse",
            },
            "LightGBMRegressor": {"n_estimators": 200, "random_state": 42, "verbose": -1},
            "CatBoostRegressor": {
                "iterations": 200,
                "random_state": 42,
                "verbose": 0,
                "allow_writing_files": False,
                "thread_count": 1,
            },
            "AdaBoostRegressor": {"n_estimators": 100, "random_state": 42},
            "GradientBoostingRegressor": {"n_estimators": 100, "random_state": 42},
            "SVR": {},
            "GaussianProcessRegressor": {"random_state": 42},
            "MLPRegressor": {"max_iter": 1000, "random_state": 42},
            "VixanaTabularNNRegressor": {
                "hidden_layer_sizes": (256, 128),
                "learning_rate": 0.001,
                "batch_size": 128,
                "max_epochs": 200,
                "patience": 20,
                "dropout": 0.1,
                "weight_decay": 0.0001,
                "batch_norm": True,
                "random_state": 42,
            },
            "VixanaTabularTransformerRegressor": {
                "d_token": 64,
                "n_heads": 4,
                "n_layers": 2,
                "ffn_factor": 1.333,
                "dropout": 0.1,
                "residual_dropout": 0.0,
                "learning_rate": 5e-4,
                "weight_decay": 1e-5,
                "batch_size": 128,
                "max_epochs": 150,
                "patience": 20,
                "random_state": 42,
            },
            "BaggingRegressor": {"random_state": 42},
        }

    estimator_cls = registry.get(model_name)
    if estimator_cls is None:
        raise ValueError(f"Unsupported or unavailable model: {model_name}")
    gpu_params = _gpu_boosting_params(model_name)
    merged = {**defaults.get(model_name, {}), **gpu_params, **params}
    if model_name not in {"CatBoost", "CatBoostRegressor"}:
        valid_keys = set(estimator_cls().get_params().keys())
        merged = {key: value for key, value in merged.items() if key in valid_keys}
    if model_name in {"LightGBM", "LightGBMRegressor"}:
        merged.setdefault("verbose", -1)
        if "verbosity" in valid_keys:
            merged.setdefault("verbosity", -1)
    return estimator_cls(**merged)


def is_tree_model(model_name: str) -> bool:
    return model_name in {
        "RandomForest",
        "RandomForestRegressor",
        "ExtraTrees",
        "ExtraTreesRegressor",
        "HistGradientBoosting",
        "HistGradientBoostingRegressor",
        "XGBoost",
        "XGBoostRegressor",
        "LightGBM",
        "LightGBMRegressor",
        "CatBoost",
        "CatBoostRegressor",
        "AdaBoost",
        "AdaBoostRegressor",
        "GradientBoosting",
        "GradientBoostingRegressor",
        "BaggingClassifier",
        "BaggingRegressor",
    }


def is_linear_model(model_name: str) -> bool:
    return model_name in {
        "LogisticRegression",
        "LinearSVC",
        "Ridge",
        "RidgeClassifier",
        "ElasticNet",
    }


def relative_gap(a: float, b: float) -> float:
    base = max(abs(a), abs(b), 1e-9)
    return abs(a - b) / base


def compute_primary_metric(task_type: str, y_true, y_pred, y_proba=None) -> float:
    if task_type == "classification":
        return float(accuracy_score(y_true, y_pred))
    return float(r2_score(y_true, y_pred))


def compute_metrics(task_type: str, y_true, y_pred, y_proba=None) -> dict[str, float]:
    if task_type == "classification":
        metrics = {
            "accuracy": float(accuracy_score(y_true, y_pred)),
            "precision": float(precision_score(y_true, y_pred, average="weighted", zero_division=0)),
            "recall": float(recall_score(y_true, y_pred, average="weighted", zero_division=0)),
            "f1": float(f1_score(y_true, y_pred, average="weighted", zero_division=0)),
        }
        try:
            if y_proba is not None and len(np.unique(y_true)) == 2:
                metrics["roc_auc"] = float(roc_auc_score(y_true, y_proba))
        except Exception:
            metrics["roc_auc"] = 0.0
        return metrics
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    return {"r2": float(r2_score(y_true, y_pred)), "rmse": rmse}


def align_features_for_estimator(model: Any, X):
    if isinstance(X, pd.DataFrame):
        return X
    feature_names = getattr(model, "feature_name_", None)
    if feature_names is None:
        feature_names = getattr(model, "feature_names_in_", None)
    if feature_names is None:
        return X
    try:
        if getattr(X, "ndim", 0) == 2 and X.shape[1] == len(feature_names):
            return pd.DataFrame(X, columns=list(feature_names))
    except Exception:
        return X
    return X
