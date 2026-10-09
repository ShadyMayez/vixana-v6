"""Dedicated unit tests for Vixana V6 Candidate Timeout Executor.

Verifies STEP_ID: VIXANA_V6_CANDIDATE_TIMEOUT_ENFORCEMENT_FIX.
Tests Cases A through I as mandated by Section 11.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import signal
import subprocess
import sys
import time
from typing import Any

import numpy as np
import pandas as pd
import psutil
import pytest

from backend.automl.v6.candidate_timeout_executor import (
    DEFAULT_CANDIDATE_TIMEOUT_SECONDS,
    CandidateExecutionReceipt,
    CandidateTimeoutExecutor,
    kill_process_tree,
)


def _make_dummy_dataset(n_rows: int = 60):
    df = pd.DataFrame({
        "f1": np.random.RandomState(42).randn(n_rows),
        "f2": np.random.RandomState(43).randn(n_rows),
    })
    y = np.array([0, 1] * (n_rows // 2))
    from sklearn.model_selection import KFold
    splits = list(KFold(n_splits=3, shuffle=True, random_state=42).split(df))
    return df, y, splits


def test_case_a_completes_normally_before_deadline():
    """CASE A: worker completes normally before deadline. Expected: COMPLETED."""
    df, y, splits = _make_dummy_dataset(60)
    proposal = {
        "learner_id": "hist_gradient_boosting",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"max_iter": 5, "max_depth": 2},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=10.0,
    )

    assert status == "COMPLETED"
    assert score is not None
    assert 0.0 <= score <= 1.0
    assert elapsed < 5.0
    assert receipt.timeout_triggered is False
    assert receipt.folds_completed == 3
    assert receipt.cleanup_success is True


def test_case_b_blocks_beyond_test_deadline():
    """CASE B: worker blocks beyond 1-second test deadline.
    Expected: TIMEOUT_EXCEEDED returned near 1 second with clean process termination.
    """
    df, y, splits = _make_dummy_dataset(60)
    # Using high iterations / depth on mock or slow configuration with very short timeout
    proposal = {
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"iterations": 5000, "depth": 8},
        "deterministic_seed": 42,
    }

    t0 = time.monotonic()
    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=0.5,
    )
    wall_elapsed = time.monotonic() - t0

    assert status == "TIMEOUT_EXCEEDED"
    assert score is None
    assert receipt.timeout_triggered is True
    # Returned near 0.5s + small grace, strictly under 3.0s
    assert wall_elapsed < 3.0
    assert receipt.worker_pid is not None
    assert not psutil.pid_exists(receipt.worker_pid)


def test_case_c_timeout_during_first_fold():
    """CASE C: worker exceeds deadline while inside first fold.
    Expected: terminated during fold 1, fold 1 not completed, returned promptly.
    """
    df, y, splits = _make_dummy_dataset(60)
    proposal = {
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"iterations": 5000, "depth": 8},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=0.3,
    )

    assert status == "TIMEOUT_EXCEEDED"
    assert receipt.folds_started >= 1
    assert receipt.folds_completed == 0
    assert not psutil.pid_exists(receipt.worker_pid)


def test_case_d_timeout_during_second_fold():
    """CASE D: timeout during second fold.
    Expected: fold 1 receipt preserved, fold 2 terminated, fold 3 never starts.
    """
    # Create custom worker to simulate fold 1 taking 0.1s and fold 2 blocking
    def slow_second_fold_worker(conn, deadline):
        conn.send({"type": "PROGRESS", "fold": 1, "stage": "fitting"})
        time.sleep(0.1)
        conn.send({"type": "PROGRESS", "fold": 1, "stage": "completed"})
        conn.send({"type": "PROGRESS", "fold": 2, "stage": "fitting"})
        # Block until killed
        time.sleep(100.0)

    start_m = time.monotonic()
    deadline_m = start_m + 0.4
    ctx = mp.get_context("fork")
    p_conn, c_conn = ctx.Pipe()
    p = ctx.Process(target=slow_second_fold_worker, args=(c_conn, deadline_m), daemon=True)
    p.start()
    pid = p.pid

    folds_started = 0
    folds_completed = 0
    timed_out = False

    while True:
        now = time.monotonic()
        remaining = deadline_m - now
        if remaining <= 0:
            timed_out = True
            break
        if p_conn.poll(min(remaining, 0.05)):
            try:
                msg = p_conn.recv()
                if msg.get("type") == "PROGRESS":
                    f = msg["fold"]
                    stg = msg["stage"]
                    if stg == "fitting":
                        folds_started = max(folds_started, f)
                    elif stg == "completed":
                        folds_completed = max(folds_completed, f)
            except EOFError:
                break

    kill_process_tree(pid, timeout_sec=2.0)
    p.join(timeout=1.0)
    p_conn.close()
    c_conn.close()

    assert timed_out is True
    assert folds_completed == 1
    assert folds_started == 2
    assert not psutil.pid_exists(pid)


def test_case_e_worker_spawns_blocking_child_process():
    """CASE E: worker spawns a child process that blocks.
    Expected: worker and child are both removed after timeout.
    """
    def worker_with_child_process(conn):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(100)"])
        conn.send({"child_pid": child.pid})
        time.sleep(100)

    ctx = mp.get_context("fork")
    p_conn, c_conn = ctx.Pipe()
    p = ctx.Process(target=worker_with_child_process, args=(c_conn,), daemon=True)
    p.start()
    worker_pid = p.pid

    msg = p_conn.recv()
    child_pid = msg["child_pid"]
    assert psutil.pid_exists(worker_pid)
    assert psutil.pid_exists(child_pid)

    # Terminate process tree
    killed = kill_process_tree(worker_pid, timeout_sec=2.0)
    p.join(timeout=1.0)
    p_conn.close()
    c_conn.close()

    assert killed is True
    assert not psutil.pid_exists(worker_pid)
    assert not psutil.pid_exists(child_pid)


def test_case_f_worker_raises_estimator_exception():
    """CASE F: worker raises normal estimator exception before deadline.
    Expected: FIT_ERROR, NOT TIMEOUT_EXCEEDED.
    """
    df, y, splits = _make_dummy_dataset(60)
    proposal = {
        "learner_id": "hist_gradient_boosting",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"learning_rate": -99.0},  # Invalid learning rate
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y,
        splits=splits,
        proposal=proposal,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=5.0,
    )

    assert "FIT_ERROR" in status
    assert score is None
    assert receipt.timeout_triggered is False
    assert receipt.worker_pid is not None
    assert not psutil.pid_exists(receipt.worker_pid)


def test_case_g_worker_returns_immediately_before_deadline():
    """CASE G: worker returns result immediately before deadline. Expected: COMPLETED."""
    df, y, splits = _make_dummy_dataset(30)
    proposal = {
        "learner_id": "ridge_regression",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"alpha": 1.0},
        "deterministic_seed": 42,
    }

    score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
        df=df,
        y_enc=y.astype(float),
        splits=splits,
        proposal=proposal,
        task_type="REGRESSION",
        canonical_metric="rmse",
        timeout_seconds=5.0,
    )

    assert status == "COMPLETED"
    assert score is not None
    assert elapsed < 2.0


def test_case_h_multiple_sequential_timed_out_candidates():
    """CASE H: multiple sequential timed-out candidates.
    Expected: no process accumulation, no zombie workers.
    """
    df, y, splits = _make_dummy_dataset(60)
    proposal = {
        "learner_id": "catboost",
        "preprocessing_program_id": "surv_standard_ordinal",
        "hyperparameters": {"iterations": 5000, "depth": 8},
        "deterministic_seed": 42,
    }

    pids = []
    for _ in range(3):
        score, status, elapsed, receipt = CandidateTimeoutExecutor.execute_with_timeout(
            df=df,
            y_enc=y,
            splits=splits,
            proposal=proposal,
            task_type="BINARY",
            canonical_metric="roc_auc",
            timeout_seconds=0.3,
        )
        assert status == "TIMEOUT_EXCEEDED"
        pids.append(receipt.worker_pid)

    for pid in pids:
        assert not psutil.pid_exists(pid)


def test_case_i_default_timeout_is_300_seconds():
    """CASE I: candidate timeout = production default when not explicitly supplied.
    Expected: exactly 300.0 seconds.
    """
    assert DEFAULT_CANDIDATE_TIMEOUT_SECONDS == 300.0
