from __future__ import annotations

import time
from typing import Any

import mlflow
import numpy as np
import optuna
from sklearn.model_selection import KFold, RepeatedKFold, RepeatedStratifiedKFold, StratifiedKFold, cross_val_score

from . import build_estimator, sanitize_logistic_regression_params


class HPOSearcher:
    def __init__(self) -> None:
        mlflow.set_tracking_uri("file:./mlruns")

    def search(
        self,
        hypothesis: dict[str, Any],
        X,
        y,
        task_type: str,
        n_trials: int = 40,
        timeout_seconds: int = 600,
        stop_fn=None,
        model_builder=None,
        trial_callback=None,
    ) -> tuple[dict[str, Any], float, optuna.Study]:
        direction = "maximize"
        sampler: optuna.samplers.BaseSampler = optuna.samplers.TPESampler(seed=42)
        study = optuna.create_study(
            direction=direction,
            sampler=sampler,
            pruner=optuna.pruners.MedianPruner(n_warmup_steps=5),
        )
        warm_start = self.get_warm_start_params(hypothesis["model"], hypothesis.get("hpo_space", {}))
        if warm_start:
            study.enqueue_trial(warm_start)

        def objective(trial: optuna.Trial) -> float:
            if stop_fn and stop_fn():
                raise optuna.TrialPruned("confirmation requested")
            params = self._sample_params(trial, hypothesis["model"], task_type, hypothesis.get("hpo_space", {}))
            trial.set_user_attr("materialized_params", params)
            model = model_builder(params) if model_builder is not None else build_estimator(hypothesis["model"], task_type, params)
            scoring = "accuracy" if task_type == "classification" else "r2"
            cv = self._cv_strategy(y, task_type)
            scores = cross_val_score(model, X, y, cv=cv, scoring=scoring, error_score=np.nan)
            if np.isnan(scores).all():
                raise optuna.TrialPruned("all cross-validation folds failed")
            score = float(np.nanmean(scores))
            with mlflow.start_run(run_name=f"trial_{hypothesis['model']}_{trial.number}", nested=True):
                mlflow.log_params({f"{hypothesis['model']}_{k}": v for k, v in params.items()})
                mlflow.log_metric(f"{hypothesis['model']}_cv_score", score, step=trial.number)
            if trial_callback is not None:
                decision = trial_callback(study, trial, score, params)
                if decision and decision != "continue":
                    trial.set_user_attr("stop_decision", decision)
                    study.stop()
            return score

        def stop_callback(study: optuna.Study, trial: optuna.Trial) -> None:
            if stop_fn and stop_fn():
                study.stop()

        with mlflow.start_run(run_name=f"hpo_{hypothesis['model']}", nested=True):
            study.optimize(objective, n_trials=n_trials, timeout=timeout_seconds, n_jobs=1, callbacks=[stop_callback])
        if not study.trials:
            return {}, float("-inf"), study
        complete_trials = [trial for trial in study.trials if trial.state.name == "COMPLETE"]
        if not complete_trials:
            return {}, float("-inf"), study
        return self._normalize_best_params(hypothesis["model"], study.best_params), float(study.best_value), study

    def get_warm_start_params(self, model_name: str, extra_space: dict[str, Any] | None = None) -> dict[str, Any]:
        extra_space = extra_space or {}
        if "CatBoost" in model_name:
            return {"iterations": 200, "depth": 6, "learning_rate": 0.05, "l2_leaf_reg": 3.0}
        if "LightGBM" in model_name:
            return {
                "n_estimators": 200,
                "max_depth": 6,
                "learning_rate": 0.05,
                "num_leaves": 31,
                "reg_alpha": 0.01,
                "reg_lambda": 1.0,
            }
        if "XGBoost" in model_name:
            return {"n_estimators": 200, "max_depth": 6, "learning_rate": 0.05, "reg_alpha": 0.01, "reg_lambda": 1.0}
        if model_name in {"VixanaTabularNNClassifier", "VixanaTabularNNRegressor"}:
            hidden_choices = extra_space.get("hidden_layer_sizes", [(128, 64), (256, 128), (256, 128, 64)])
            hidden = (128, 64) if (128, 64) in hidden_choices else hidden_choices[0]
            batch_choices = extra_space.get("batch_size", [64, 128, 256])
            epoch_choices = extra_space.get("max_epochs", [80, 120, 200])
            return {
                "hidden_layer_sizes": hidden,
                "learning_rate": 0.001,
                "weight_decay": 0.00001,
                "dropout": 0.1,
                "batch_size": 128 if 128 in batch_choices else batch_choices[0],
                "max_epochs": 120 if 120 in epoch_choices else epoch_choices[0],
            }
        return {}

    def _cv_strategy(self, y, task_type: str):
        n_samples = len(y)
        if n_samples < 2:
            raise optuna.TrialPruned("not enough samples for cross-validation")
        # Use 5-fold CV for datasets large enough; fall back to 3-fold for small data
        preferred_folds = 5 if n_samples >= 200 else 3
        use_repeated_cv = 1000 <= n_samples <= 10000
        if task_type == "classification":
            _, counts = np.unique(np.asarray(y), return_counts=True)
            min_class_count = int(counts.min()) if len(counts) else 0
            if min_class_count >= 2:
                n_splits = min(preferred_folds, min_class_count)
                if use_repeated_cv and n_splits >= 3:
                    return RepeatedStratifiedKFold(
                        n_splits=n_splits,
                        n_repeats=2,
                        random_state=42,
                    )
                return StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
        if use_repeated_cv and n_samples >= preferred_folds:
            return RepeatedKFold(
                n_splits=min(preferred_folds, n_samples),
                n_repeats=2,
                random_state=42,
            )
        return KFold(
            n_splits=min(preferred_folds, n_samples),
            shuffle=True,
            random_state=42,
        )

    def _normalize_best_params(self, model_name: str, params: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(params)
        if model_name != "LogisticRegression":
            return normalized
        solver_penalty = normalized.pop("solver_penalty", "")
        if isinstance(solver_penalty, str) and ":" in solver_penalty:
            solver, penalty = solver_penalty.split(":", 1)
            normalized["solver"] = solver
            normalized["penalty"] = penalty
        return sanitize_logistic_regression_params(normalized)

    def _sample_params(
        self, trial: optuna.Trial, model_name: str, task_type: str, extra_space: dict[str, Any]
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if model_name == "LogisticRegression":
            params["C"] = trial.suggest_float("C", 0.001, 10.0, log=True)
            solver_penalty = trial.suggest_categorical(
                "solver_penalty",
                [
                    "lbfgs:l2",
                    "liblinear:l1",
                    "liblinear:l2",
                    "saga:l1",
                    "saga:l2",
                    "saga:elasticnet",
                ],
            )
            solver, penalty = solver_penalty.split(":", 1)
            params["solver"] = solver
            params["penalty"] = penalty
            params["class_weight"] = trial.suggest_categorical("class_weight", [None, "balanced"])
            if penalty == "elasticnet":
                params["l1_ratio"] = trial.suggest_float("l1_ratio", 0.05, 0.95)
        elif model_name in {"Ridge", "ElasticNet"}:
            params["alpha"] = trial.suggest_float("strength", 0.001, 10.0, log=True)
        elif "RandomForest" in model_name:
            params["n_estimators"] = trial.suggest_int("n_estimators", 100, 400)
            params["max_depth"] = trial.suggest_int("max_depth", 3, 20)
            params["min_samples_split"] = trial.suggest_int("min_samples_split", 2, 20)
            params["min_samples_leaf"] = trial.suggest_int("min_samples_leaf", 1, 8)
            params["max_features"] = trial.suggest_categorical("max_features", ["sqrt", "log2", None, 0.5])
            params["class_weight"] = trial.suggest_categorical("class_weight", [None, "balanced", "balanced_subsample"])
        elif "ExtraTrees" in model_name:
            params["n_estimators"] = trial.suggest_int("n_estimators", 150, 450)
            params["max_depth"] = trial.suggest_int("max_depth", 3, 24)
            params["min_samples_split"] = trial.suggest_int("min_samples_split", 2, 20)
            params["min_samples_leaf"] = trial.suggest_int("min_samples_leaf", 1, 8)
            params["max_features"] = trial.suggest_categorical("max_features", ["sqrt", "log2", None, 0.5])
            params["class_weight"] = trial.suggest_categorical("class_weight", [None, "balanced", "balanced_subsample"])
        elif "HistGradientBoosting" in model_name:
            params["learning_rate"] = trial.suggest_float("learning_rate", 0.01, 0.3, log=True)
            params["max_depth"] = trial.suggest_int("max_depth", 3, 12)
            params["max_iter"] = trial.suggest_int("max_iter", 100, 400)
            params["min_samples_leaf"] = trial.suggest_int("min_samples_leaf", 5, 30)
            params["max_leaf_nodes"] = trial.suggest_int("max_leaf_nodes", 15, 127)
            params["l2_regularization"] = trial.suggest_float("l2_regularization", 1e-4, 1.0, log=True)
        elif "XGBoost" in model_name or "LightGBM" in model_name:
            params["n_estimators"] = trial.suggest_int("n_estimators", 100, 400)
            params["learning_rate"] = trial.suggest_float("learning_rate", 0.01, 0.3, log=True)
            params["max_depth"] = trial.suggest_int("max_depth", 3, 10)
            params["reg_alpha"] = trial.suggest_float("reg_alpha", 1e-4, 1.0, log=True)
            params["reg_lambda"] = trial.suggest_float("reg_lambda", 1e-3, 10.0, log=True)
            if "LightGBM" in model_name:
                params["num_leaves"] = trial.suggest_int("num_leaves", 16, 96)
        elif "CatBoost" in model_name:
            params["iterations"] = trial.suggest_int("iterations", 50, 400)
            params["depth"] = trial.suggest_int("depth", 4, 10)
            params["learning_rate"] = trial.suggest_float("learning_rate", 0.01, 0.3, log=True)
            params["l2_leaf_reg"] = trial.suggest_float("l2_leaf_reg", 1.0, 10.0, log=True)
        elif model_name == "LinearSVC":
            params["C"] = trial.suggest_float("C", 0.001, 10.0, log=True)
        elif model_name in {"KNeighborsClassifier", "KNeighborsRegressor", "KNeighbors"}:
            params["n_neighbors"] = trial.suggest_int("n_neighbors", 3, 25)
        elif "AdaBoost" in model_name:
            params["n_estimators"] = trial.suggest_int("n_estimators", 50, 300)
            params["learning_rate"] = trial.suggest_float("learning_rate", 0.01, 2.0, log=True)
        elif "GradientBoosting" in model_name:
            params["n_estimators"] = trial.suggest_int("n_estimators", 50, 300)
            params["learning_rate"] = trial.suggest_float("learning_rate", 0.01, 0.3, log=True)
            params["max_depth"] = trial.suggest_int("max_depth", 3, 8)
        elif model_name in {"SVC", "SVR"}:
            params["C"] = trial.suggest_float("C", 0.01, 100.0, log=True)
            params["kernel"] = trial.suggest_categorical("kernel", ["rbf", "poly"])
        elif model_name in {"MLPClassifier", "MLPRegressor"}:
            params["alpha"] = trial.suggest_float("alpha", 1e-5, 1e-2, log=True)
        elif model_name in {"VixanaTabularNNClassifier", "VixanaTabularNNRegressor"}:
            params["hidden_layer_sizes"] = trial.suggest_categorical(
                "hidden_layer_sizes",
                extra_space.get("hidden_layer_sizes", [(128, 64), (256, 128), (256, 128, 64)]),
            )
            lr_spec = extra_space.get("learning_rate", {})
            wd_spec = extra_space.get("weight_decay", {})
            dropout_spec = extra_space.get("dropout", {})
            params["learning_rate"] = trial.suggest_float(
                "learning_rate",
                float(lr_spec.get("low", 1e-5)) if isinstance(lr_spec, dict) else 1e-5,
                float(lr_spec.get("high", 1e-2)) if isinstance(lr_spec, dict) else 1e-2,
                log=bool(lr_spec.get("log", True)) if isinstance(lr_spec, dict) else True,
            )
            params["dropout"] = trial.suggest_float(
                "dropout",
                float(dropout_spec.get("low", 0.0)) if isinstance(dropout_spec, dict) else 0.0,
                float(dropout_spec.get("high", 0.5)) if isinstance(dropout_spec, dict) else 0.5,
            )
            params["weight_decay"] = trial.suggest_float(
                "weight_decay",
                float(wd_spec.get("low", 1e-6)) if isinstance(wd_spec, dict) else 1e-6,
                float(wd_spec.get("high", 1e-2)) if isinstance(wd_spec, dict) else 1e-2,
                log=bool(wd_spec.get("log", True)) if isinstance(wd_spec, dict) else True,
            )
            params["batch_size"] = trial.suggest_categorical("batch_size", extra_space.get("batch_size", [64, 128, 256]))
            params["max_epochs"] = trial.suggest_categorical("max_epochs", extra_space.get("max_epochs", [80, 120, 200]))
        elif "Bagging" in model_name:
            params["n_estimators"] = trial.suggest_int("n_estimators", 10, 100)
        elif model_name == "RidgeClassifier":
            params["alpha"] = trial.suggest_float("alpha", 0.01, 100.0, log=True)
        if model_name == "LogisticRegression":
            params["max_iter"] = trial.suggest_int("max_iter", 2000, 6000)
            params["tol"] = trial.suggest_float("tol", 1e-5, 1e-3, log=True)
        # GaussianNB and GaussianProcessRegressor have no meaningful HPO params

        # Apply extra_space, skipping keys already sampled above to avoid Optuna conflicts
        for key, spec in extra_space.items():
            if key in params:
                continue
            if isinstance(spec, dict) and spec.get("type") == "float":
                is_log = bool(spec.get("log", False))
                if key in {"learning_rate", "alpha", "reg_alpha", "reg_lambda", "C", "weight_decay", "l2_leaf_reg", "tol"}:
                    if "log" not in spec:
                        is_log = True
                params[key] = trial.suggest_float(key, spec["low"], spec["high"], log=is_log)
            elif isinstance(spec, list):
                params[key] = trial.suggest_categorical(key, spec)
            elif spec == "auto" and key == "scale_pos_weight":
                continue
            else:
                params[key] = spec
        if model_name == "LogisticRegression":
            params = sanitize_logistic_regression_params(params)
        return params
