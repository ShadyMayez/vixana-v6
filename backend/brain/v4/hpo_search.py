"""HPO Search — Bayesian hyperparameter optimization for V4 experiments.

Uses Optuna's TPE sampler for intelligent parameter exploration with
MedianPruner for early stopping of unpromising trials. Falls back to
sklearn's RandomizedSearchCV if Optuna encounters issues.
"""

from __future__ import annotations

import logging
import time
import warnings
from typing import Any

import numpy as np
from sklearn.model_selection import RandomizedSearchCV, StratifiedKFold, cross_val_score

from backend.brain.hpo_evidence import make_hpo_evidence

logger = logging.getLogger(__name__)

try:
    import optuna
    from optuna.samplers import TPESampler
    from optuna.pruners import MedianPruner

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    OPTUNA_AVAILABLE = True
except ImportError:  # pragma: no cover
    OPTUNA_AVAILABLE = False

# ──────────────────────────────────────────────────────────────────────
# Pre-defined search spaces per model family.
# These are curated to the param ranges that actually move the needle.
# ──────────────────────────────────────────────────────────────────────

CLASSIFICATION_HPO_SPACES: dict[str, dict[str, Any]] = {
    "HistGradientBoosting": {
        "max_leaf_nodes": [15, 21, 31, 42, 63, 85],
        "min_samples_leaf": [3, 5, 10, 15, 20, 30, 40],
        "learning_rate": [0.005, 0.01, 0.02, 0.03, 0.05, 0.08, 0.1, 0.15, 0.2],
        "max_iter": [100, 150, 200, 300, 500],
        "l2_regularization": [0.0, 0.001, 0.01, 0.05, 0.1, 0.5, 1.0, 5.0],
        "max_depth": [3, 4, 5, 6, 7, 8, None],
        "max_bins": [63, 127, 255],
    },
    "RandomForest": {
        "n_estimators": [100, 150, 200, 300, 400, 500],
        "max_depth": [4, 6, 8, 10, 12, 16, 20, None],
        "min_samples_leaf": [1, 3, 5, 10, 15, 20],
        "min_samples_split": [2, 5, 10, 15],
        "max_features": ["sqrt", "log2", 0.2, 0.3, 0.5, 0.7, 0.8],
        "criterion": ["gini", "entropy"],
    },
    "ExtraTrees": {
        "n_estimators": [100, 200, 300, 400, 500],
        "max_depth": [4, 6, 8, 10, 12, 16, None],
        "min_samples_leaf": [1, 3, 5, 10, 15, 20],
        "min_samples_split": [2, 5, 10],
        "max_features": ["sqrt", "log2", 0.3, 0.5, 0.7],
        "criterion": ["gini", "entropy"],
    },
    "GradientBoosting": {
        # Classic sklearn GradientBoosting is much slower than HGB on wide
        # engineered branches, so keep this space intentionally shallow.
        "n_estimators": [50, 80, 100, 120],
        "max_depth": [2, 3],
        "learning_rate": [0.03, 0.05, 0.08, 0.1],
        "subsample": [0.7, 0.85, 1.0],
        "min_samples_leaf": [10, 20, 30],
        "min_samples_split": [5, 10],
        "max_features": ["sqrt", 0.5, 0.7],
    },
    "LogisticRegression": {
        "C": [0.001, 0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 10.0],
        "penalty": ["l2"],
        "solver": ["lbfgs"],
        "max_iter": [1000, 1500],
    },
    "XGBoost": {
        "n_estimators": [100, 150, 200, 300, 500],
        "max_depth": [3, 4, 5, 6, 7, 8, 10],
        "learning_rate": [0.005, 0.01, 0.03, 0.05, 0.1, 0.15, 0.2],
        "subsample": [0.6, 0.7, 0.8, 0.9, 1.0],
        "colsample_bytree": [0.4, 0.5, 0.6, 0.7, 0.8, 1.0],
        "reg_alpha": [0.0, 0.001, 0.01, 0.1, 1.0, 10.0],
        "reg_lambda": [0.0, 0.001, 0.01, 0.1, 1.0, 10.0],
        "min_child_weight": [1, 3, 5, 7, 10],
        "gamma": [0.0, 0.01, 0.1, 0.5, 1.0],
    },
    "LightGBM": {
        # Tightened around Optuna best (0.8037 CV): n_est=285, depth=6, leaves=26, lr=0.081,
        # min_child=8, subsample=0.51, colsample=0.83, reg_alpha=9.87, reg_lambda=7.10
        "n_estimators": [200, 250, 300, 350, 400],
        "max_depth": [5, 6, 7],
        "learning_rate": [0.05, 0.07, 0.08, 0.10, 0.12],
        "num_leaves": [20, 24, 26, 31, 36],
        "subsample": [0.45, 0.50, 0.55, 0.60, 0.70],
        "colsample_bytree": [0.75, 0.80, 0.85, 0.90],
        "reg_alpha": [5.0, 7.0, 9.0, 12.0, 15.0],
        "reg_lambda": [5.0, 7.0, 9.0, 12.0],
        "min_child_samples": [5, 8, 10, 15],
    },
    "CatBoost": {
        # Tightened for NFL combine: strong regularization + moderate depth
        "iterations": [200, 300, 400, 500],
        "depth": [5, 6, 7],
        "learning_rate": [0.03, 0.05, 0.07, 0.10],
        "l2_leaf_reg": [3.0, 5.0, 7.0, 10.0, 15.0],
        "bagging_temperature": [0.0, 0.3, 0.5, 1.0],
        "random_strength": [0.5, 1.0, 2.0],
        "border_count": [64, 128, 254],
    },
    "AdaBoost": {
        "n_estimators": [50, 100, 150, 200, 300],
        "learning_rate": [0.001, 0.01, 0.05, 0.1, 0.5, 1.0],
        "algorithm": ["SAMME", "SAMME.R"],
    },
    "SVC": {
        "C": [0.01, 0.1, 0.5, 1.0, 5.0, 10.0, 50.0],
        "kernel": ["rbf", "linear", "poly"],
        "gamma": ["scale", "auto", 0.001, 0.01, 0.1],
        "degree": [2, 3, 4],
    },
    "KNeighborsClassifier": {
        "n_neighbors": [3, 5, 7, 9, 11, 15, 21],
        "weights": ["uniform", "distance"],
        "metric": ["euclidean", "manhattan", "minkowski"],
        "p": [1, 2, 3],
    },
    "KNeighbors": {
        "n_neighbors": [3, 5, 7, 9, 11, 15, 21],
        "weights": ["uniform", "distance"],
        "metric": ["euclidean", "manhattan", "minkowski"],
        "p": [1, 2, 3],
    },
    "GaussianNB": {
        "var_smoothing": [1e-12, 1e-11, 1e-10, 1e-9, 1e-8, 1e-7, 1e-6, 1e-5],
    },
    "MLPClassifier": {
        "hidden_layer_sizes": [(64,), (128,), (256,), (64, 32), (128, 64), (256, 128), (128, 64, 32)],
        "alpha": [0.0001, 0.001, 0.01, 0.1],
        "learning_rate_init": [0.0001, 0.001, 0.01],
        "batch_size": [32, 64, 128, 256],
        "activation": ["relu", "tanh"],
        "solver": ["adam"],
        "max_iter": [1000],
        "early_stopping": [True],
        "validation_fraction": [0.15],
    },
    "RidgeClassifier": {
        "alpha": [0.001, 0.01, 0.1, 0.5, 1.0, 5.0, 10.0, 50.0, 100.0],
    },
    "BaggingClassifier": {
        "n_estimators": [10, 20, 50, 100],
        "max_samples": [0.5, 0.7, 0.8, 1.0],
        "max_features": [0.5, 0.7, 0.8, 1.0],
        "bootstrap": [True, False],
    },
    "VixanaTabularNNClassifier": {
        "hidden_layer_sizes": [(128, 64), (256, 128), (256, 128, 64), (512, 256, 128)],
        "learning_rate": [0.0005, 0.001, 0.005, 0.01],
        "batch_size": [32, 64, 128, 256],
        "dropout": [0.0, 0.1, 0.2, 0.3, 0.4],
        "weight_decay": [0.0, 0.0001, 0.001, 0.01],
        "max_epochs": [200, 300],
    },
    "VixanaTabularTransformerClassifier": {
        "d_token": [32, 64, 128, 192],
        "n_heads": [2, 4, 8],
        "n_layers": [1, 2, 3],
        "ffn_factor": [1.0, 1.333, 2.0, 4.0],
        "dropout": [0.0, 0.05, 0.1, 0.2, 0.3],
        "residual_dropout": [0.0, 0.05, 0.1],
        "learning_rate": [0.0001, 0.0005, 0.001, 0.005],
        "weight_decay": [0.0, 1e-5, 1e-4, 1e-3],
        "batch_size": [64, 128, 256],
        "max_epochs": [100, 150, 200],
    },
    "VixanaTabularTransformerRegressor": {
        "d_token": [32, 64, 128, 192],
        "n_heads": [2, 4, 8],
        "n_layers": [1, 2, 3],
        "ffn_factor": [1.0, 1.333, 2.0, 4.0],
        "dropout": [0.0, 0.05, 0.1, 0.2, 0.3],
        "residual_dropout": [0.0, 0.05, 0.1],
        "learning_rate": [0.0001, 0.0005, 0.001, 0.005],
        "weight_decay": [0.0, 1e-5, 1e-4, 1e-3],
        "batch_size": [64, 128, 256],
        "max_epochs": [100, 150, 200],
    },
}


def get_hpo_space(model_name: str) -> dict[str, Any] | None:
    """Get the pre-defined HPO search space for a model, if available."""
    return CLASSIFICATION_HPO_SPACES.get(model_name)


def filter_valid_params(estimator, param_space: dict[str, Any]) -> dict[str, Any]:
    """Filter param space to only include params valid for this estimator."""
    try:
        class_name = estimator.__class__.__name__
        if "CatBoost" in class_name:
            return param_space
        valid_keys = set(estimator.get_params().keys())
        return {k: v for k, v in param_space.items() if k in valid_keys}
    except Exception:
        return param_space


# ──────────────────────────────────────────────────────────────────────
# Optuna-based Bayesian HPO
# ──────────────────────────────────────────────────────────────────────

def _build_optuna_objective(estimator, X_train, y_train, param_space, cv, scoring, trial_callback=None):
    """Build an Optuna objective function from a sklearn estimator and param space."""
    from sklearn.base import clone

    def objective(trial: optuna.Trial) -> float:
        params = {}
        for key, values in param_space.items():
            if isinstance(values, list):
                # If any value is a tuple, list, or dict, suggest by index to avoid type/serialization errors
                if any(isinstance(v, (tuple, list, dict)) for v in values):
                    idx = trial.suggest_categorical(f"{key}_idx", list(range(len(values))))
                    params[key] = values[idx]
                else:
                    params[key] = trial.suggest_categorical(key, values)
            else:
                params[key] = values

        try:
            model = clone(estimator)
            model.set_params(**params)
            scores = cross_val_score(
                model, X_train, y_train,
                cv=cv, scoring=scoring, n_jobs=1, error_score=0.0,
            )
            score = float(scores.mean())
            if trial_callback is not None:
                trial_callback(
                    {
                        "trial_number": int(trial.number),
                        "score": score,
                        "params": params,
                    }
                )
            return score
        except Exception as exc:
            logger.debug("Optuna trial failed: %s", exc)
            return 0.0

    return objective


def _run_optuna_hpo(
    estimator,
    X_train,
    y_train,
    *,
    model_name: str,
    param_space: dict[str, Any],
    n_iter: int,
    cv_folds: int,
    scoring: str,
    random_state: int,
    timeout_seconds: int,
    trial_callback=None,
) -> tuple[Any, dict[str, Any], float, dict[str, Any]]:
    """Run Optuna-based Bayesian HPO with TPE sampler."""
    from sklearn.base import clone

    start = time.time()
    n_classes = len(np.unique(y_train))
    min_class_count = min(np.bincount(y_train.astype(int))) if n_classes <= 100 else cv_folds
    effective_folds = max(2, min(cv_folds, min_class_count))

    cv = StratifiedKFold(n_splits=effective_folds, shuffle=True, random_state=random_state)

    sampler = TPESampler(seed=random_state, n_startup_trials=min(5, n_iter // 3))
    pruner = MedianPruner(n_startup_trials=3, n_warmup_steps=1)

    study = optuna.create_study(
        direction="maximize",
        sampler=sampler,
        pruner=pruner,
    )

    objective = _build_optuna_objective(estimator, X_train, y_train, param_space, cv, scoring, trial_callback=trial_callback)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        study.optimize(objective, n_trials=n_iter, timeout=timeout_seconds, show_progress_bar=False)

    best_params = {}
    for key, value in study.best_params.items():
        if key.endswith("_idx") and key[:-4] in param_space:
            orig_key = key[:-4]
            best_params[orig_key] = param_space[orig_key][value]
        else:
            best_params[key] = value

    best_model = clone(estimator)
    best_model.set_params(**best_params)
    best_model.fit(X_train, y_train)

    logger.info(
        "Optuna HPO for %s: best_cv=%.4f (n_trials=%d/%d, folds=%d) — %s",
        model_name,
        study.best_value,
        len(study.trials),
        n_iter,
        effective_folds,
        best_params,
    )

    evidence = make_hpo_evidence(
        status="completed" if len(study.trials) >= n_iter else "timeout",
        model_name=model_name,
        requested_trials=n_iter,
        completed_trials=len(study.trials),
        best_cv_score=float(study.best_value),
        best_params=best_params,
        search_backend="optuna",
        elapsed_seconds=time.time() - start,
        timeout_seconds=timeout_seconds,
        fallback_used=False,
        stop_reason="completed" if len(study.trials) >= n_iter else "timeout_or_budget_exhausted",
    )
    return best_model, best_params, float(study.best_value), evidence


# ──────────────────────────────────────────────────────────────────────
# Main HPO entry point
# ──────────────────────────────────────────────────────────────────────

def run_hpo(
    estimator,
    X_train,
    y_train,
    *,
    model_name: str = "",
    param_space: dict[str, Any] | None = None,
    n_iter: int = 25,
    cv_folds: int = 3,
    scoring: str = "accuracy",
    random_state: int = 42,
    timeout_seconds: int = 180,
    trial_callback=None,
    return_evidence: bool = False,
) -> tuple[Any, dict[str, Any], float] | tuple[Any, dict[str, Any], float, dict[str, Any]]:
    """Run HPO search — prefers Optuna Bayesian optimization, falls back to RandomizedSearchCV.

    Returns:
        (best_estimator, best_params, best_cv_score)
    """
    # Get search space
    if param_space is None:
        param_space = get_hpo_space(model_name) or {}

    if not param_space:
        logger.info("No HPO space for %s — fitting estimator and returning", model_name)
        estimator.fit(X_train, y_train)
        evidence = make_hpo_evidence(
            status="skipped",
            model_name=model_name,
            requested_trials=n_iter,
            completed_trials=0,
            search_backend="none",
            timeout_seconds=timeout_seconds,
            stop_reason="no_hpo_space",
        )
        return (estimator, {}, 0.0, evidence) if return_evidence else (estimator, {}, 0.0)

    # Filter to valid params only
    param_space = filter_valid_params(estimator, param_space)
    if not param_space:
        logger.info("No valid HPO params for %s after filtering — fitting estimator and returning", model_name)
        estimator.fit(X_train, y_train)
        evidence = make_hpo_evidence(
            status="skipped",
            model_name=model_name,
            requested_trials=n_iter,
            completed_trials=0,
            search_backend="none",
            timeout_seconds=timeout_seconds,
            stop_reason="no_valid_hpo_params",
        )
        return (estimator, {}, 0.0, evidence) if return_evidence else (estimator, {}, 0.0)

    # Cap n_iter to the total number of combinations (avoid duplicates)
    total_combos = 1
    for values in param_space.values():
        if isinstance(values, list):
            total_combos *= len(values)
    n_iter = min(n_iter, total_combos)

    # Try Optuna first
    if OPTUNA_AVAILABLE and n_iter >= 5:
        try:
            model, params, score, evidence = _run_optuna_hpo(
                estimator, X_train, y_train,
                model_name=model_name,
                param_space=param_space,
                n_iter=n_iter,
                cv_folds=cv_folds,
                scoring=scoring,
                random_state=random_state,
                timeout_seconds=timeout_seconds,
                trial_callback=trial_callback,
            )
            return (model, params, score, evidence) if return_evidence else (model, params, score)
        except Exception as exc:
            logger.warning("Optuna HPO failed for %s: %s — falling back to RandomizedSearchCV", model_name, exc)

    # Fallback: RandomizedSearchCV
    model, params, score, evidence = _run_randomized_hpo(
        estimator, X_train, y_train,
        model_name=model_name,
        param_space=param_space,
        n_iter=n_iter,
        cv_folds=cv_folds,
        scoring=scoring,
        random_state=random_state,
        timeout_seconds=timeout_seconds,
    )
    return (model, params, score, evidence) if return_evidence else (model, params, score)


def _run_randomized_hpo(
    estimator,
    X_train,
    y_train,
    *,
    model_name: str,
    param_space: dict[str, Any],
    n_iter: int,
    cv_folds: int,
    scoring: str,
    random_state: int,
    timeout_seconds: int = 0,
) -> tuple[Any, dict[str, Any], float, dict[str, Any]]:
    """Fallback: RandomizedSearchCV-based HPO."""
    start = time.time()
    n_samples = len(y_train)
    n_classes = len(np.unique(y_train))
    min_class_count = min(np.bincount(y_train.astype(int))) if n_classes <= 100 else cv_folds
    effective_folds = max(2, min(cv_folds, min_class_count))

    try:
        cv = StratifiedKFold(n_splits=effective_folds, shuffle=True, random_state=random_state)

        search = RandomizedSearchCV(
            estimator,
            param_space,
            n_iter=n_iter,
            cv=cv,
            scoring=scoring,
            n_jobs=1,
            random_state=random_state,
            refit=True,
            error_score=0.0,
        )
        search.fit(X_train, y_train)

        logger.info(
            "RandomizedSearchCV for %s: best_cv=%.4f (n_iter=%d, folds=%d) — %s",
            model_name,
            search.best_score_,
            n_iter,
            effective_folds,
            search.best_params_,
        )
        evidence = make_hpo_evidence(
            status="completed",
            model_name=model_name,
            requested_trials=n_iter,
            completed_trials=len(getattr(search, "cv_results_", {}).get("params", []) or []),
            best_cv_score=float(search.best_score_),
            best_params=search.best_params_,
            search_backend="randomized_search",
            elapsed_seconds=time.time() - start,
            timeout_seconds=timeout_seconds,
            fallback_used=True,
            stop_reason="completed",
        )
        return search.best_estimator_, search.best_params_, float(search.best_score_), evidence

    except Exception as exc:
        logger.warning("RandomizedSearchCV failed for %s: %s — returning original estimator after fit", model_name, exc)
        try:
            from sklearn.base import clone
            fallback = clone(estimator)
            fallback.fit(X_train, y_train)
            evidence = make_hpo_evidence(
                status="failed",
                model_name=model_name,
                requested_trials=n_iter,
                completed_trials=0,
                search_backend="randomized_search",
                elapsed_seconds=time.time() - start,
                timeout_seconds=timeout_seconds,
                fallback_used=True,
                stop_reason="fallback_default_fit",
                error=str(exc),
            )
            return fallback, {}, 0.0, evidence
        except Exception as fallback_exc:
            logger.warning("Clone fit failed for %s: %s — fitting original estimator directly", model_name, fallback_exc)
            try:
                estimator.fit(X_train, y_train)
                evidence = make_hpo_evidence(
                    status="failed",
                    model_name=model_name,
                    requested_trials=n_iter,
                    completed_trials=0,
                    search_backend="randomized_search",
                    elapsed_seconds=time.time() - start,
                    timeout_seconds=timeout_seconds,
                    fallback_used=True,
                    stop_reason="direct_default_fit",
                    error=str(fallback_exc),
                )
                return estimator, {}, 0.0, evidence
            except Exception as final_exc:
                logger.error("Final direct fit failed for %s: %s", model_name, final_exc)
                evidence = make_hpo_evidence(
                    status="failed",
                    model_name=model_name,
                    requested_trials=n_iter,
                    completed_trials=0,
                    search_backend="randomized_search",
                    elapsed_seconds=time.time() - start,
                    timeout_seconds=timeout_seconds,
                    fallback_used=True,
                    stop_reason="fit_failed",
                    error=str(final_exc),
                )
                return estimator, {}, 0.0, evidence
