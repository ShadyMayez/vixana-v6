"""Deterministic process-isolated candidate timeout executor for Vixana V6.

Implements STEP_ID: VIXANA_V6_CANDIDATE_TIMEOUT_ENFORCEMENT_FIX and
STEP_ID: VIXANA_V6_PMLB_EXECUTOR_FAILURE_FORENSICS_AND_FIX.

Enforces:
1. Strict 300-second candidate wall-clock budget for complete 3-fold OOF
   evaluations using an isolated, killable child worker process with recursive
   process-tree cleanup.
2. Strict OOF shape contracts and defensive array normalization across binary,
   multiclass, and regression tasks without silent NumPy broadcasting.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import signal
import sys
import time
from dataclasses import asdict, dataclass
from typing import Any, Sequence

import numpy as np
import pandas as pd
import psutil

DEFAULT_CANDIDATE_TIMEOUT_SECONDS: float = 300.0
MAX_TERMINATION_GRACE_SECONDS: float = 5.0


class OOFPredictionShapeMismatchError(Exception):
    """Raised when prediction array shapes violate the strict fold/task contract."""


class TargetShapeContractViolationError(ValueError):
    """Raised when target shape violates (N,) or (N, 1) contract, e.g. (N, C) with C > 1."""


class BinaryTargetCardinalityMismatchError(ValueError):
    """Raised when declared BINARY task has target with != 2 unique classes."""


class MulticlassTargetCardinalityMismatchError(ValueError):
    """Raised when declared MULTICLASS task has target with < 3 unique classes."""


class BinaryClassAlignmentFailureError(ValueError):
    """Raised when estimator.classes_ cannot be aligned to the task's canonical binary classes."""


def normalize_target_vector(
    y_raw: Any,
    n_rows: int,
    task_type: str,
) -> np.ndarray:
    """Safely normalizes and validates supervised target vector y according to strict contract.

    Contract:
    - Allowed shapes: (N,) or (N, 1). (N, 1) is flattened safely to (N,).
    - Multi-dimensional targets (N, C) with C > 1 or ndim > 2 are rejected with TargetShapeContractViolationError.
    - len(y) == n_rows after normalization.
    - BINARY tasks require exactly 2 unique classes; != 2 raises BinaryTargetCardinalityMismatchError.
    - MULTICLASS tasks require >= 3 unique classes; < 3 raises MulticlassTargetCardinalityMismatchError.
    - REGRESSION tasks require 1D finite floats; 2D with C > 1 is rejected with TargetShapeContractViolationError.
    """
    if isinstance(y_raw, (pd.Series, pd.DataFrame)):
        y_arr = y_raw.values
    else:
        y_arr = np.asarray(y_raw)

    if y_arr.ndim == 1:
        y_norm = y_arr
    elif y_arr.ndim == 2:
        if y_arr.shape[1] == 1:
            y_norm = y_arr[:, 0]
        else:
            raise TargetShapeContractViolationError(
                f"TARGET_SHAPE_CONTRACT_VIOLATION: Multi-column target matrix shape {y_arr.shape} is rejected. "
                f"Supervised targets must be (N,) or (N, 1)."
            )
    else:
        raise TargetShapeContractViolationError(
            f"TARGET_SHAPE_CONTRACT_VIOLATION: Target with {y_arr.ndim} dimensions (shape {y_arr.shape}) is rejected."
        )

    if len(y_norm) != n_rows:
        raise ValueError(
            f"FIT_ERROR: Row count mismatch: X has {n_rows} rows, y has {len(y_norm)}"
        )

    task_upper = task_type.upper()
    if task_upper == "BINARY":
        unique_classes = np.unique(y_norm)
        if len(unique_classes) != 2:
            raise BinaryTargetCardinalityMismatchError(
                f"BINARY_TARGET_CARDINALITY_MISMATCH: Declared BINARY task requires exactly 2 canonical classes, "
                f"but found {len(unique_classes)} unique classes: {list(unique_classes)[:10]}"
            )
        if set(unique_classes) != {0, 1}:
            sorted_classes = sorted(list(unique_classes))
            class_to_idx = {c: i for i, c in enumerate(sorted_classes)}
            y_norm = np.array([class_to_idx[c] for c in y_norm], dtype=int)
        else:
            y_norm = y_norm.astype(int)

    elif task_upper == "MULTICLASS":
        unique_classes = np.unique(y_norm)
        if len(unique_classes) < 3:
            raise MulticlassTargetCardinalityMismatchError(
                f"MULTICLASS_TARGET_CARDINALITY_MISMATCH: Declared MULTICLASS task requires >= 3 classes, "
                f"but found {len(unique_classes)} unique classes: {list(unique_classes)}"
            )
        sorted_classes = sorted(list(unique_classes))
        class_to_idx = {c: i for i, c in enumerate(sorted_classes)}
        y_norm = np.array([class_to_idx[c] for c in y_norm], dtype=int)

    elif task_upper == "REGRESSION":
        try:
            y_norm = np.asarray(y_norm, dtype=float)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"REGRESSION target cannot be converted to floats: {exc}")
        if not np.all(np.isfinite(y_norm)):
            raise ValueError("REGRESSION target contains NaN or Infinite values")
    else:
        raise ValueError(f"Unsupported task_type: {task_type}")

    return y_norm



@dataclass
class CandidateExecutionReceipt:
    """Cryptographic and telemetry receipt for candidate execution timing."""
    candidate_start_monotonic: float
    candidate_deadline_monotonic: float
    candidate_end_monotonic: float
    elapsed_seconds: float
    folds_started: int
    folds_completed: int
    timeout_triggered: bool
    timeout_stage: str | None
    timeout_fold: int | None
    worker_pid: int | None
    worker_exit_code: int | None
    termination_signal: str | None
    cleanup_success: bool
    status: str
    oof_score: float | None
    error_message: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def kill_process_tree(pid: int | None, timeout_sec: float = 3.0) -> bool:
    """Terminates a process and all its recursive descendants cleanly.

    Guarantees:
    - Sends SIGTERM first for graceful termination.
    - Waits up to timeout_sec for processes to exit.
    - Escalates to SIGKILL for any stubborn survivors.
    - Reaps zombies and releases OS process table entries.
    """
    if pid is None:
        return True
    try:
        parent = psutil.Process(pid)
        descendants = parent.children(recursive=True)
        all_procs = descendants + [parent]

        # 1. Graceful SIGTERM
        for p in all_procs:
            try:
                p.send_signal(signal.SIGTERM)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        gone, alive = psutil.wait_procs(all_procs, timeout=min(timeout_sec, 2.0))

        # 2. Forceful SIGKILL for any survivors
        if alive:
            for p in alive:
                try:
                    p.send_signal(signal.SIGKILL)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            psutil.wait_procs(alive, timeout=1.0)

        return not psutil.pid_exists(pid)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return True
    except Exception:
        return not psutil.pid_exists(pid)


def build_estimator(learner_id: str, hp: dict[str, Any], task_type: str, seed: int) -> Any:
    """Self-contained canonical estimator builder for all 5 authorized learners."""
    clean_hp = dict(hp)
    for int_k in ("iterations", "depth", "n_estimators", "max_depth", "min_samples_split", "min_samples_leaf", "max_iter"):
        if int_k in clean_hp and clean_hp[int_k] is not None:
            clean_hp[int_k] = int(clean_hp[int_k])
    for float_k in ("learning_rate", "l2_leaf_reg", "l2_regularization", "C", "alpha"):
        if float_k in clean_hp and clean_hp[float_k] is not None:
            clean_hp[float_k] = float(clean_hp[float_k])

    if learner_id == "catboost":
        from catboost import CatBoostClassifier, CatBoostRegressor
        if task_type == "REGRESSION":
            return CatBoostRegressor(**clean_hp, random_seed=seed, verbose=0)
        return CatBoostClassifier(**clean_hp, random_seed=seed, verbose=0)
    elif learner_id == "extra_trees":
        from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
        if task_type == "REGRESSION":
            return ExtraTreesRegressor(**clean_hp, random_state=seed)
        return ExtraTreesClassifier(**clean_hp, random_state=seed)
    elif learner_id == "hist_gradient_boosting":
        from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
        if task_type == "REGRESSION":
            return HistGradientBoostingRegressor(**clean_hp, random_state=seed)
        return HistGradientBoostingClassifier(**clean_hp, random_state=seed)
    elif learner_id == "logistic_regression":
        from sklearn.linear_model import LogisticRegression
        return LogisticRegression(**clean_hp, random_state=seed)
    elif learner_id == "ridge_regression":
        from sklearn.linear_model import Ridge
        return Ridge(**clean_hp, random_state=seed)
    raise ValueError(f"Unknown learner: {learner_id}")


def preprocess_features(X_train: pd.DataFrame, X_val: pd.DataFrame, survivor_id: str) -> tuple[np.ndarray, np.ndarray]:
    """Self-contained fold-local feature preprocessor with categorical sentinel invariant."""
    from sklearn.impute import SimpleImputer
    from sklearn.preprocessing import OrdinalEncoder, RobustScaler, StandardScaler
    from backend.automl.v6.preprocessing_executor import safe_fill_categorical_sentinel

    num_cols = [c for c in X_train.columns if pd.api.types.is_numeric_dtype(X_train[c]) and not pd.api.types.is_bool_dtype(X_train[c])]
    cat_cols = [c for c in X_train.columns if c not in num_cols]

    X_tr_list, X_val_list = [], []
    if num_cols:
        num_imp = SimpleImputer(strategy="median")
        tr_num = num_imp.fit_transform(X_train[num_cols])
        val_num = num_imp.transform(X_val[num_cols])
        if survivor_id == "surv_standard_ordinal":
            scaler = StandardScaler()
            tr_num = scaler.fit_transform(tr_num)
            val_num = scaler.transform(val_num)
        elif survivor_id == "surv_robust_ordinal":
            scaler = RobustScaler()
            tr_num = scaler.fit_transform(tr_num)
            val_num = scaler.transform(val_num)
        X_tr_list.append(tr_num)
        X_val_list.append(val_num)

    if cat_cols:
        tr_cat_df = pd.DataFrame(index=X_train.index)
        val_cat_df = pd.DataFrame(index=X_val.index)
        for c in cat_cols:
            tr_cat_df[c] = safe_fill_categorical_sentinel(X_train[c], "__MISSING__").astype(str)
            val_cat_df[c] = safe_fill_categorical_sentinel(X_val[c], "__MISSING__").astype(str)

        enc = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)
        tr_cat = enc.fit_transform(tr_cat_df)
        val_cat = enc.transform(val_cat_df)
        X_tr_list.append(tr_cat)
        X_val_list.append(val_cat)

    if X_tr_list:
        X_tr_out = np.hstack(X_tr_list)
        X_val_out = np.hstack(X_val_list)
    else:
        X_tr_out = np.zeros((len(X_train), 1))
        X_val_out = np.zeros((len(X_val), 1))

    X_tr_out = np.nan_to_num(X_tr_out, nan=0.0, posinf=1e6, neginf=-1e6)
    X_val_out = np.nan_to_num(X_val_out, nan=0.0, posinf=1e6, neginf=-1e6)
    return X_tr_out, X_val_out


def _worker_entrypoint(
    conn: Any,
    df: pd.DataFrame | np.ndarray,
    y_enc: np.ndarray | pd.Series | Sequence[Any],
    splits: Sequence[tuple[Sequence[int], Sequence[int]]],
    proposal: dict[str, Any],
    task_type: str,
    canonical_metric: str,
    deadline_monotonic: float,
    thread_limit: int = 1,
) -> None:
    """Executed inside the isolated candidate worker process."""
    folds_started = 0
    folds_completed = 0

    try:
        # Propagate thread policy to avoid rogue CPU thread oversubscription
        os.environ["OMP_NUM_THREADS"] = str(thread_limit)
        os.environ["MKL_NUM_THREADS"] = str(thread_limit)
        os.environ["OPENBLAS_NUM_THREADS"] = str(thread_limit)
        os.environ["NUMEXPR_NUM_THREADS"] = str(thread_limit)

        # 1. Normalize dataset types and shapes
        if isinstance(df, np.ndarray):
            df = pd.DataFrame(df, columns=[f"feat_{i}" for i in range(df.shape[1])])

        n_rows = len(df)
        y_enc = normalize_target_vector(y_enc, n_rows, task_type)

        learner_id = proposal["learner_id"]
        survivor_id = proposal["preprocessing_program_id"]
        hp = proposal.get("hyperparameters", {})
        seed = proposal.get("deterministic_seed", 42) or 42

        from backend.benchmark.aml_benchmark_contract import evaluate_canonical_metric

        # 2. Setup OOF containers per task type
        if task_type == "BINARY":
            global_classes = np.array([0, 1])
            oof_pred = np.zeros(n_rows, dtype=float)
        elif task_type == "MULTICLASS":
            global_classes = np.unique(y_enc)
            n_classes = len(global_classes)
            oof_pred = np.zeros((n_rows, n_classes), dtype=float)
        elif task_type == "REGRESSION":
            oof_pred = np.zeros(n_rows, dtype=float)
        else:
            raise ValueError(f"Unsupported task_type: {task_type}")

        # 3. Complete 3-fold OOF execution
        for k, (tr_idx, val_idx) in enumerate(splits, 1):
            now = time.monotonic()
            if now >= deadline_monotonic:
                conn.send({
                    "status": "TIMEOUT_EXCEEDED",
                    "folds_started": folds_started,
                    "folds_completed": folds_completed,
                    "timeout_stage": "inter_fold_boundary",
                    "timeout_fold": k,
                    "oof_score": None,
                    "error_message": f"Candidate deadline exceeded prior to fold {k}",
                })
                return

            folds_started += 1
            try:
                conn.send({"type": "PROGRESS", "fold": k, "stage": "fitting"})
            except Exception:
                pass

            val_len = len(val_idx)
            X_tr_raw = df.iloc[tr_idx]
            X_val_raw = df.iloc[val_idx]
            y_tr = y_enc[tr_idx]
            y_val = y_enc[val_idx]

            X_tr, X_val = preprocess_features(X_tr_raw, X_val_raw, survivor_id)
            model = build_estimator(learner_id, hp, task_type, seed)
            model.fit(X_tr, y_tr)

            # 4. Strict prediction normalization and OOF assignment
            if task_type == "BINARY":
                if hasattr(model, "predict_proba"):
                    raw_probs = np.asarray(model.predict_proba(X_val), dtype=float)
                    if raw_probs.ndim == 2:
                        if raw_probs.shape[1] == 2:
                            # Standard 2-class output: class 1 is positive
                            if hasattr(model, "classes_"):
                                m_classes = list(model.classes_)
                                if set(m_classes) != {0, 1}:
                                    raise BinaryClassAlignmentFailureError(
                                        f"BINARY_CLASS_ALIGNMENT_FAILURE: Estimator classes {m_classes} do not match canonical classes {{0, 1}}"
                                    )
                                pos_col = m_classes.index(1)
                            else:
                                pos_col = 1
                            fold_pred = raw_probs[:, pos_col]
                        elif raw_probs.shape[1] == 1:
                            fold_pred = raw_probs[:, 0]
                        else:
                            raise BinaryClassAlignmentFailureError(
                                f"BINARY_CLASS_ALIGNMENT_FAILURE: Estimator predict_proba returned {raw_probs.shape[1]} columns for BINARY task; expected 2"
                            )
                    elif raw_probs.ndim == 1:
                        fold_pred = raw_probs
                    else:
                        raise OOFPredictionShapeMismatchError(f"Unexpected predict_proba ndim {raw_probs.ndim}")
                else:
                    raw_preds = model.decision_function(X_val)
                    fold_pred = np.asarray(raw_preds, dtype=float).ravel()

                if fold_pred.shape != (val_len,):
                    raise OOFPredictionShapeMismatchError(
                        f"Binary prediction shape {fold_pred.shape} does not match expected validation slice ({val_len},)"
                    )
                oof_pred[val_idx] = fold_pred

            elif task_type == "MULTICLASS":
                raw_probs = np.asarray(model.predict_proba(X_val), dtype=float)
                if raw_probs.ndim != 2:
                    raise OOFPredictionShapeMismatchError(f"Multiclass predict_proba returned non-2D array: {raw_probs.shape}")
                if raw_probs.shape[0] != val_len:
                    raise OOFPredictionShapeMismatchError(
                        f"Multiclass prediction rows {raw_probs.shape[0]} do not match validation rows {val_len}"
                    )

                aligned_probs = np.zeros((val_len, n_classes), dtype=float)
                if hasattr(model, "classes_"):
                    model_classes = list(model.classes_)
                    for local_j, c in enumerate(model_classes):
                        if c in global_classes:
                            global_j = list(global_classes).index(c)
                            aligned_probs[:, global_j] = raw_probs[:, local_j]
                else:
                    if raw_probs.shape[1] == n_classes:
                        aligned_probs = raw_probs
                    else:
                        c_limit = min(n_classes, raw_probs.shape[1])
                        aligned_probs[:, :c_limit] = raw_probs[:, :c_limit]

                if aligned_probs.shape != (val_len, n_classes):
                    raise OOFPredictionShapeMismatchError(
                        f"Multiclass aligned prediction shape {aligned_probs.shape} does not match expected ({val_len}, {n_classes})"
                    )
                oof_pred[val_idx] = aligned_probs

            else:  # REGRESSION
                raw_preds = np.asarray(model.predict(X_val), dtype=float)
                if raw_preds.ndim == 2:
                    if raw_preds.shape[1] == 1:
                        raw_preds = raw_preds[:, 0]
                    else:
                        raise TargetShapeContractViolationError(
                            f"TARGET_SHAPE_CONTRACT_VIOLATION: Regression model.predict returned multi-column array {raw_preds.shape}; expected (N,) or (N, 1)"
                        )
                elif raw_preds.ndim != 1:
                    raise OOFPredictionShapeMismatchError(
                        f"Regression prediction unexpected ndim {raw_preds.ndim} (shape {raw_preds.shape})"
                    )
                if raw_preds.shape != (val_len,):
                    raise OOFPredictionShapeMismatchError(
                        f"Regression prediction shape {raw_preds.shape} does not match expected validation slice ({val_len},)"
                    )
                oof_pred[val_idx] = raw_preds

            folds_completed += 1
            try:
                conn.send({"type": "PROGRESS", "fold": k, "stage": "completed"})
            except Exception:
                pass

        metric_val = evaluate_canonical_metric(
            y_enc,
            oof_pred,
            task_type.lower(),
            canonical_metric,
            y_prob=oof_pred if task_type != "REGRESSION" else None,
        )
        conn.send({
            "status": "COMPLETED",
            "folds_started": folds_started,
            "folds_completed": folds_completed,
            "timeout_stage": None,
            "timeout_fold": None,
            "oof_score": float(metric_val),
            "error_message": None,
        })
    except Exception as exc:
        try:
            conn.send({
                "status": "FIT_ERROR",
                "folds_started": folds_started,
                "folds_completed": folds_completed,
                "timeout_stage": "exception",
                "timeout_fold": folds_started,
                "oof_score": None,
                "error_message": f"FIT_ERROR: {str(exc)[:150]}",
            })
        except Exception:
            pass


class CandidateTimeoutExecutor:
    """Enforces absolute wall-clock deadlines on candidate evaluations via killable workers."""

    @classmethod
    def execute_with_timeout(
        cls,
        df: pd.DataFrame | np.ndarray,
        y_enc: np.ndarray | pd.Series | Sequence[Any],
        splits: Sequence[tuple[Sequence[int], Sequence[int]]],
        proposal: dict[str, Any],
        task_type: str,
        canonical_metric: str,
        timeout_seconds: float = DEFAULT_CANDIDATE_TIMEOUT_SECONDS,
        thread_limit: int = 1,
        raise_contract_errors: bool = False,
    ) -> tuple[float | None, str, float, CandidateExecutionReceipt]:
        """Executes candidate evaluation inside an isolated killable worker process.

        Guarantees:
        - The candidate deadline is absolute across the entire 3-fold evaluation.
        - Active blocking .fit() calls are forcibly terminated if the deadline expires.
        - Worker process and all descendant processes are recursively terminated and reaped.
        - Total wall-clock time returned to caller is bounded by timeout_seconds + 5s grace.
        - Prediction and target shapes are validated defensively without NumPy broadcasting errors.
        - Returns (oof_score, fit_status, elapsed_seconds, receipt).
        """
        start_monotonic = time.monotonic()
        deadline_monotonic = start_monotonic + timeout_seconds

        # Input standardization and contract defense before spawning
        if isinstance(df, np.ndarray):
            df = pd.DataFrame(df, columns=[f"feat_{i}" for i in range(df.shape[1])])
        n_rows = len(df)

        try:
            y_enc = normalize_target_vector(y_enc, n_rows, task_type)
        except (
            TargetShapeContractViolationError,
            BinaryTargetCardinalityMismatchError,
            MulticlassTargetCardinalityMismatchError,
            ValueError,
        ) as exc:
            if raise_contract_errors:
                raise
            elapsed = time.monotonic() - start_monotonic
            err_type = type(exc).__name__
            err_msg = f"FIT_ERROR: {err_type}: {exc}"
            receipt = CandidateExecutionReceipt(
                candidate_start_monotonic=start_monotonic,
                candidate_deadline_monotonic=deadline_monotonic,
                candidate_end_monotonic=time.monotonic(),
                elapsed_seconds=elapsed,
                folds_started=0,
                folds_completed=0,
                timeout_triggered=False,
                timeout_stage="input_validation",
                timeout_fold=None,
                worker_pid=None,
                worker_exit_code=None,
                termination_signal=None,
                cleanup_success=True,
                status=err_type if isinstance(exc, (TargetShapeContractViolationError, BinaryTargetCardinalityMismatchError, MulticlassTargetCardinalityMismatchError)) else "FIT_ERROR",
                oof_score=None,
                error_message=err_msg,
            )
            return None, err_msg, elapsed, receipt

        # Use 'spawn' context if CUDA is initialized in the parent process to prevent driver deadlocks
        use_spawn = False
        try:
            import torch
            if torch.cuda.is_available() and torch.cuda.is_initialized():
                use_spawn = True
        except ImportError:
            pass

        ctx = mp.get_context("spawn" if use_spawn else "fork")
        parent_conn, child_conn = ctx.Pipe()

        worker = ctx.Process(
            target=_worker_entrypoint,
            args=(
                child_conn,
                df,
                y_enc,
                splits,
                proposal,
                task_type,
                canonical_metric,
                deadline_monotonic,
                thread_limit,
            ),
            daemon=True,
        )

        try:
            worker.start()
        except Exception as exc:
            elapsed = time.monotonic() - start_monotonic
            receipt = CandidateExecutionReceipt(
                candidate_start_monotonic=start_monotonic,
                candidate_deadline_monotonic=deadline_monotonic,
                candidate_end_monotonic=time.monotonic(),
                elapsed_seconds=elapsed,
                folds_started=0,
                folds_completed=0,
                timeout_triggered=False,
                timeout_stage="spawn_failure",
                timeout_fold=None,
                worker_pid=None,
                worker_exit_code=None,
                termination_signal=None,
                cleanup_success=True,
                status="INFRASTRUCTURE_FAILURE",
                oof_score=None,
                error_message=f"Failed to spawn candidate worker: {exc}",
            )
            return None, "INFRASTRUCTURE_FAILURE", elapsed, receipt

        worker_pid = worker.pid
        result_payload: dict[str, Any] | None = None
        timeout_triggered = False
        latest_fold = 0
        latest_stage = "initializing"
        folds_started = 0
        folds_completed = 0

        while True:
            now = time.monotonic()
            remaining = deadline_monotonic - now
            if remaining <= 0:
                timeout_triggered = True
                break

            poll_timeout = min(remaining, 0.25)
            if parent_conn.poll(poll_timeout):
                try:
                    msg = parent_conn.recv()
                    if msg.get("type") == "PROGRESS":
                        latest_fold = msg.get("fold", latest_fold)
                        latest_stage = msg.get("stage", latest_stage)
                        if latest_stage == "fitting":
                            folds_started = max(folds_started, latest_fold)
                        elif latest_stage == "completed":
                            folds_completed = max(folds_completed, latest_fold)
                    else:
                        result_payload = msg
                        break
                except (EOFError, BrokenPipeError):
                    break

            if not worker.is_alive():
                # Worker exited; drain any remaining result
                if parent_conn.poll(0.05):
                    try:
                        result_payload = parent_conn.recv()
                    except (EOFError, BrokenPipeError):
                        pass
                break

        # Check if deadline expired while polling
        if not timeout_triggered and result_payload is None and time.monotonic() >= deadline_monotonic:
            timeout_triggered = True

        termination_signal: str | None = None
        cleanup_success = True

        if timeout_triggered or (result_payload is None and worker.is_alive()):
            termination_signal = "SIGTERM"
            cleanup_success = kill_process_tree(worker_pid, timeout_sec=2.5)
            worker.join(timeout=1.0)
            status = "TIMEOUT_EXCEEDED"
            oof_score = None
            err_msg = f"Candidate exceeded {timeout_seconds}s wall-clock timeout budget."
        elif result_payload is not None:
            status = result_payload.get("status", "COMPLETED")
            oof_score = result_payload.get("oof_score")
            err_msg = result_payload.get("error_message")
            folds_started = result_payload.get("folds_started", folds_started)
            folds_completed = result_payload.get("folds_completed", folds_completed)
            worker.join(timeout=1.0)
        else:
            # Worker died with no result and not timed out
            status = "FIT_ERROR"
            oof_score = None
            err_msg = f"Worker process {worker_pid} terminated prematurely with exitcode {worker.exitcode}"
            cleanup_success = kill_process_tree(worker_pid, timeout_sec=1.0)

        worker_exit_code = worker.exitcode

        try:
            parent_conn.close()
            child_conn.close()
        except Exception:
            pass

        end_monotonic = time.monotonic()
        elapsed = end_monotonic - start_monotonic

        receipt = CandidateExecutionReceipt(
            candidate_start_monotonic=start_monotonic,
            candidate_deadline_monotonic=deadline_monotonic,
            candidate_end_monotonic=end_monotonic,
            elapsed_seconds=elapsed,
            folds_started=folds_started,
            folds_completed=folds_completed,
            timeout_triggered=timeout_triggered,
            timeout_stage=f"fold_{latest_fold}_{latest_stage}" if timeout_triggered else None,
            timeout_fold=latest_fold if timeout_triggered else None,
            worker_pid=worker_pid,
            worker_exit_code=worker_exit_code,
            termination_signal=termination_signal,
            cleanup_success=cleanup_success,
            status=status,
            oof_score=oof_score,
            error_message=err_msg,
        )

        if raise_contract_errors and err_msg:
            if "TargetShapeContractViolationError" in err_msg:
                raise TargetShapeContractViolationError(err_msg)
            elif "BinaryTargetCardinalityMismatchError" in err_msg:
                raise BinaryTargetCardinalityMismatchError(err_msg)
            elif "MulticlassTargetCardinalityMismatchError" in err_msg:
                raise MulticlassTargetCardinalityMismatchError(err_msg)
            elif "BinaryClassAlignmentFailureError" in err_msg:
                raise BinaryClassAlignmentFailureError(err_msg)
            elif "OOFPredictionShapeMismatchError" in err_msg:
                raise OOFPredictionShapeMismatchError(err_msg)

        final_status_str = status if status in ("TIMEOUT_EXCEEDED", "COMPLETED") else (err_msg or "FIT_ERROR")
        return oof_score, final_status_str, elapsed, receipt
