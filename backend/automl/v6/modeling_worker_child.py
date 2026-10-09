"""Isolated child worker process for Vixana V6 model fitting.

Owns deferred backend resolution, estimator construction, physical fit,
serialization, reload verification probe, and resource telemetry.
The parent process remains strictly backend-fit-free.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import sys
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import scipy.sparse as sp

WORKER_CHILD_SCHEMA_VERSION = "vixana.v6.modeling-worker-child/1.0"


def _peak_rss_bytes() -> int:
    """Returns peak resident set size in bytes on Linux."""
    try:
        with open("/proc/self/status", "r") as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        return int(parts[1]) * 1024
    except Exception:
        pass
    val = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # On Linux, ru_maxrss is reported in KiB
    return int(val * 1024)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _build_estimator(
    learner_id: str,
    task_type: str,
    hyperparameters: dict[str, Any],
    seed: int,
    thread_limit: int,
    native_categorical_indices: list[int] | None = None,
) -> Any:
    """Constructs the exact learner estimator with parameters, seed, and threads."""
    if learner_id == "logistic_regression":
        from sklearn.linear_model import LogisticRegression

        solver = str(hyperparameters.get("solver", "lbfgs"))
        c_val = float(hyperparameters.get("C", 1.0))
        max_iter = int(hyperparameters.get("max_iter", 200))

        return LogisticRegression(
            C=c_val,
            max_iter=max_iter,
            solver=solver,
            random_state=seed,
        )

    elif learner_id == "ridge_regression":
        from sklearn.linear_model import Ridge

        alpha = float(hyperparameters.get("alpha", 1.0))
        solver = str(hyperparameters.get("solver", "auto"))

        return Ridge(
            alpha=alpha,
            solver=solver,
            random_state=seed,
        )

    elif learner_id == "hist_gradient_boosting":
        max_iter = int(hyperparameters.get("max_iter", 100))
        max_depth = int(hyperparameters.get("max_depth", 6))
        learning_rate = float(hyperparameters.get("learning_rate", 0.1))
        min_samples_leaf = int(hyperparameters.get("min_samples_leaf", 20))
        l2_reg = float(hyperparameters.get("l2_regularization", 0.0))

        cat_features = list(native_categorical_indices) if native_categorical_indices else None

        if task_type == "REGRESSION":
            from sklearn.ensemble import HistGradientBoostingRegressor

            return HistGradientBoostingRegressor(
                max_iter=max_iter,
                max_depth=max_depth,
                learning_rate=learning_rate,
                min_samples_leaf=min_samples_leaf,
                l2_regularization=l2_reg,
                categorical_features=cat_features,
                random_state=seed,
            )
        else:
            from sklearn.ensemble import HistGradientBoostingClassifier

            return HistGradientBoostingClassifier(
                max_iter=max_iter,
                max_depth=max_depth,
                learning_rate=learning_rate,
                min_samples_leaf=min_samples_leaf,
                l2_regularization=l2_reg,
                categorical_features=cat_features,
                random_state=seed,
            )

    elif learner_id == "extra_trees":
        n_estimators = int(hyperparameters.get("n_estimators", 100))
        max_depth = hyperparameters.get("max_depth", 10)
        if max_depth is not None:
            max_depth = int(max_depth)
        min_samples_split = int(hyperparameters.get("min_samples_split", 2))
        min_samples_leaf = int(hyperparameters.get("min_samples_leaf", 1))
        max_features = hyperparameters.get("max_features", "sqrt")

        if task_type == "REGRESSION":
            from sklearn.ensemble import ExtraTreesRegressor

            return ExtraTreesRegressor(
                n_estimators=n_estimators,
                max_depth=max_depth,
                min_samples_split=min_samples_split,
                min_samples_leaf=min_samples_leaf,
                max_features=max_features,
                random_state=seed,
                n_jobs=thread_limit,
            )
        else:
            from sklearn.ensemble import ExtraTreesClassifier

            return ExtraTreesClassifier(
                n_estimators=n_estimators,
                max_depth=max_depth,
                min_samples_split=min_samples_split,
                min_samples_leaf=min_samples_leaf,
                max_features=max_features,
                random_state=seed,
                n_jobs=thread_limit,
            )

    elif learner_id == "catboost":
        iterations = int(hyperparameters.get("iterations", 100))
        depth = int(hyperparameters.get("depth", 6))
        learning_rate = float(hyperparameters.get("learning_rate", 0.08))
        l2_leaf_reg = float(hyperparameters.get("l2_leaf_reg", 3.0))

        cb_kwargs: dict[str, Any] = {
            "iterations": iterations,
            "depth": depth,
            "learning_rate": learning_rate,
            "l2_leaf_reg": l2_leaf_reg,
            "random_seed": seed,
            "thread_count": thread_limit,
            "task_type": "CPU",
            "verbose": 0,
            "allow_writing_files": False,
        }

        if task_type == "REGRESSION":
            from catboost import CatBoostRegressor

            cb_kwargs["loss_function"] = "RMSE"
            return CatBoostRegressor(**cb_kwargs)
        elif task_type == "MULTICLASS":
            from catboost import CatBoostClassifier

            cb_kwargs["loss_function"] = "MultiClass"
            return CatBoostClassifier(**cb_kwargs)
        else:
            from catboost import CatBoostClassifier

            cb_kwargs["loss_function"] = "Logloss"
            return CatBoostClassifier(**cb_kwargs)

    raise ValueError(f"Unsupported active learner for worker execution: {learner_id}")


def execute_worker_from_file(request_path: Path) -> dict[str, Any]:
    """Reads structured request file, fits estimator, serializes, verifies reload, returns response."""
    t_start = time.perf_counter()

    with open(request_path, "r", encoding="utf-8") as f:
        req = json.load(f)

    learner_id = req["learner_id"]
    task_type = req["task_type"]
    hyperparameters = req["hyperparameters"]
    seed = int(req["seed"])
    thread_limit = int(req["thread_limit"])
    native_cat_indices = req.get("native_categorical_indices")
    memory_limit_bytes = req.get("memory_limit_bytes")
    output_artifact_path = Path(req["output_artifact_path"])

    # Configure threading environment variables
    os.environ["OMP_NUM_THREADS"] = str(thread_limit)
    os.environ["MKL_NUM_THREADS"] = str(thread_limit)
    os.environ["OPENBLAS_NUM_THREADS"] = str(thread_limit)
    os.environ["NUMEXPR_NUM_THREADS"] = str(thread_limit)

    # Load training data
    train_features_path = Path(req["train_features_path"])
    train_targets_path = Path(req["train_targets_path"])

    if train_features_path.suffix == ".npz":
        train_X = sp.load_npz(train_features_path)
    else:
        train_X = np.load(train_features_path)

    train_y = np.load(train_targets_path)

    # CatBoost container normalization
    if learner_id == "catboost":
        from .learner_adapters import _catboost_convert_features, _catboost_convert_targets

        train_X = _catboost_convert_features(train_X)
        train_y = _catboost_convert_targets(train_y, expected_rows=train_X.shape[0])

    # Check simulated fault injection if requested
    if req.get("inject_fault") == "FIT_CRASH":
        raise RuntimeError("Simulated child worker fit crash")
    elif req.get("inject_fault") == "OOM_CRASH":
        raise MemoryError("Simulated child worker MemoryError")

    # Fit estimator
    estimator = _build_estimator(
        learner_id=learner_id,
        task_type=task_type,
        hyperparameters=hyperparameters,
        seed=seed,
        thread_limit=thread_limit,
        native_categorical_indices=native_cat_indices,
    )

    t_fit_start = time.perf_counter()
    estimator.fit(train_X, train_y)
    t_fit_end = time.perf_counter()

    peak_rss = _peak_rss_bytes()
    if memory_limit_bytes is not None and memory_limit_bytes > 0:
        # Check against memory limit if an explicit operational memory limit is enforced
        if req.get("enforce_memory_limit") and peak_rss > memory_limit_bytes:
            raise MemoryError(f"Peak RSS {peak_rss} bytes exceeded memory limit {memory_limit_bytes} bytes")

    # Serialize
    output_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(estimator, output_artifact_path)
    serialized_bytes = output_artifact_path.stat().st_size
    artifact_sha = _sha256_file(output_artifact_path)

    # Reload verification probe
    reloaded_estimator = joblib.load(output_artifact_path)

    # Probe on slice of training data or validation data if supplied
    eval_features_path = req.get("eval_features_path")
    if eval_features_path and Path(eval_features_path).exists():
        p = Path(eval_features_path)
        eval_X = sp.load_npz(p) if p.suffix == ".npz" else np.load(p)
    else:
        # Use first 20 rows of training data for verification
        eval_X = train_X[:20] if hasattr(train_X, "__getitem__") else train_X

    if learner_id == "catboost" and not isinstance(eval_X, np.ndarray):
        from .learner_adapters import _catboost_convert_features
        eval_X = _catboost_convert_features(eval_X)

    if task_type == "REGRESSION":
        p1 = estimator.predict(eval_X)
        p2 = reloaded_estimator.predict(eval_X)
    else:
        p1 = estimator.predict_proba(eval_X)
        p2 = reloaded_estimator.predict_proba(eval_X)

    # Verify equivalence
    p1_arr = np.asarray(p1, dtype=np.float64)
    p2_arr = np.asarray(p2, dtype=np.float64)

    is_identical = bool(np.array_equal(p1_arr, p2_arr) or np.allclose(p1_arr, p2_arr, rtol=1e-12, atol=1e-12))
    if not is_identical:
        raise ValueError("Reload verification failed: reloaded model predictions differ from freshly fitted model")

    t_end = time.perf_counter()
    peak_rss = _peak_rss_bytes()

    # Capture classes if classification
    classes_tuple = ()
    if hasattr(estimator, "classes_"):
        classes_tuple = tuple(str(c) for c in estimator.classes_)

    return {
        "status": "SUCCESS",
        "outcome": "SUCCESS",
        "learner_id": learner_id,
        "task_type": task_type,
        "artifact_path": str(output_artifact_path),
        "artifact_sha256": artifact_sha,
        "serialized_bytes": serialized_bytes,
        "peak_rss_bytes": peak_rss,
        "fit_duration_seconds": float(t_fit_end - t_fit_start),
        "total_duration_seconds": float(t_end - t_start),
        "reload_validation_passed": True,
        "class_labels": list(classes_tuple),
        "schema_version": WORKER_CHILD_SCHEMA_VERSION,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Vixana V6 Isolated Modeling Worker Child")
    parser.add_argument("--request-path", required=True, help="Path to JSON request file")
    parser.add_argument("--response-path", required=True, help="Path to write JSON response file")
    args = parser.parse_args()

    req_path = Path(args.request_path)
    resp_path = Path(args.response_path)

    try:
        result = execute_worker_from_file(req_path)
        with open(resp_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        sys.stdout.write(json.dumps(result) + "\n")
        return 0
    except MemoryError as exc:
        err_resp = {
            "status": "FAILED",
            "outcome": "RUNTIME_MEMORY_REJECTED",
            "error_type": "MemoryError",
            "error_message": str(exc),
            "peak_rss_bytes": _peak_rss_bytes(),
            "schema_version": WORKER_CHILD_SCHEMA_VERSION,
        }
        with open(resp_path, "w", encoding="utf-8") as f:
            json.dump(err_resp, f, indent=2)
        sys.stderr.write(f"Worker MemoryError: {exc}\n")
        return 3
    except Exception as exc:
        err_resp = {
            "status": "FAILED",
            "outcome": "MODEL_FIT_FAILURE",
            "error_type": type(exc).__name__,
            "error_message": str(exc),
            "peak_rss_bytes": _peak_rss_bytes(),
            "schema_version": WORKER_CHILD_SCHEMA_VERSION,
        }
        with open(resp_path, "w", encoding="utf-8") as f:
            json.dump(err_resp, f, indent=2)
        sys.stderr.write(f"Worker Fit Exception: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
