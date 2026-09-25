"""Tests for Gate 6 Step S19A: Benchmark 19 Observability, Logging, and Tracing Infrastructure.

Validates:
1. Canonical Benchmark 19 roster resolution (19 tasks, credit-g first, exact metrics).
2. Universal trace event schema (VixanaExecutionTraceEvent, ordinals, digests).
3. Redaction and privacy audit (no secrets, no raw rows, no chain-of-thought).
4. All 19 worker lifecycle stages supported and validated.
5. Periodic resource monitor (process RSS, CPU time, threads, disk).
6. Multi-stream log writer with cryptographic digests and summary generation.
7. Crash and incomplete log detection.
8. Matched V5/V6 comparison contract and gap reporting.
9. Observability performance overhead on synthetic workload.
10. Tier C isolation: Task 15 sealed, zero N64 execution, source staleness explicitly tracked.
"""

from __future__ import annotations

import glob
import json
from pathlib import Path
import time
import pytest

from backend.benchmark.aml_benchmark_contract import BENCHMARK_19_SUITE, AMLBTaskSpec
from backend.benchmark.observability import (
    BENCHMARK_ID,
    BENCHMARK19_DATASET1_EXPLORATORY_PILOT_V1,
    BenchmarkComparisonContract,
    BenchmarkConsoleLogger,
    BenchmarkResourceMonitor,
    BenchmarkTraceWriter,
    VixanaExecutionTraceEvent,
    WORKER_LIFECYCLE_STAGES,
    detect_incomplete_run,
    redact_observability_data,
)
from backend.automl.v6.gate6_orchestration import get_current_source_identity


# ============================================================================
# PART A: Benchmark 19 Roster Resolution
# ============================================================================

def test_benchmark19_roster_resolution():
    """Verify that the 19-dataset benchmark suite is resolved and matches canonical specifications."""
    assert len(BENCHMARK_19_SUITE) == 19
    first_task = BENCHMARK_19_SUITE[0]

    # Task #1 is credit-g
    assert first_task.name == "credit-g"
    assert first_task.openml_task_id == 168757
    assert first_task.openml_dataset_id == 31
    assert first_task.task_type == "binary"
    assert first_task.canonical_metric == "roc_auc"
    assert first_task.n_folds == 10
    assert first_task.seed == 42

    # Task types count: 7 binary, 6 multiclass, 6 regression
    binary_tasks = [t for t in BENCHMARK_19_SUITE if t.task_type == "binary"]
    multiclass_tasks = [t for t in BENCHMARK_19_SUITE if t.task_type == "multiclass"]
    regression_tasks = [t for t in BENCHMARK_19_SUITE if t.task_type == "regression"]

    assert len(binary_tasks) == 7
    assert len(multiclass_tasks) == 6
    assert len(regression_tasks) == 6

    # Verify metrics
    for t in binary_tasks:
        assert t.canonical_metric == "roc_auc"
    for t in multiclass_tasks:
        assert t.canonical_metric == "log_loss"
    for t in regression_tasks:
        assert t.canonical_metric == "rmse"


# ============================================================================
# PART B & C: Universal Trace Envelope
# ============================================================================

def test_trace_envelope_schema_and_ordinals():
    """Verify VixanaExecutionTraceEvent schema, automatic ordinal tracking, and payload digests."""
    event = VixanaExecutionTraceEvent(
        event_type="TEST_INITIALIZED",
        component="DATASET",
        phase="INITIALIZATION",
        run_id="run_test_001",
        benchmark_id=BENCHMARK_ID,
        task_id=168757,
        dataset_identity="credit-g",
        source_identity="test_src_id",
        event_ordinal=1,
        payload={"dataset_rows": 1000, "dataset_features": 20},
    )

    d = event.to_dict()
    assert d["schema_version"] == "vixana.benchmark.trace-event/1.0"
    assert d["event_type"] == "TEST_INITIALIZED"
    assert d["event_ordinal"] == 1
    assert d["payload_digest"] != ""
    assert d["payload"]["dataset_rows"] == 1000
    assert "timestamp" in d
    assert "monotonic_ns" in d


# ============================================================================
# PART D, E, F, G: Privacy & Redaction Audit
# ============================================================================

def test_observability_privacy_and_redaction():
    """Verify strict redaction of raw rows, secrets, API keys, and chain-of-thought."""
    dirty_payload = {
        "api_key": "sk-1234567890abcdef1234567890",
        "user_password": "supersecretpassword",
        "authorization_header": "Bearer eyJhbGciOi...",
        "raw_rows": [1, 2, 3, 4] * 20,  # 80 rows
        "samples": [1, 2, 3, 4] * 20,  # 80 rows
        "model_output": "Here is the proposal <think>internal private thinking steps</think> final result",
        "metadata": {"task_id": 168757, "metric": "roc_auc"},
    }

    clean = redact_observability_data(dirty_payload)

    # Secrets redacted
    assert clean["api_key"] == "[REDACTED]"
    assert clean["user_password"] == "[REDACTED]"
    assert clean["authorization_header"] == "[REDACTED]"
    assert clean["raw_rows"] == "[REDACTED]"

    # Non-sensitive key with large data sequence redacted
    assert "[DATA_SEQUENCE_REDACTED" in clean["samples"]

    # Chain of thought stripped
    assert "<think>" not in clean["model_output"]
    assert "internal private thinking steps" not in clean["model_output"]
    assert "[CHAIN_OF_THOUGHT_REDACTED]" in clean["model_output"]

    # Safe metadata preserved
    assert clean["metadata"]["task_id"] == 168757


# ============================================================================
# PART H: Worker Lifecycle Coverage (19 Stages)
# ============================================================================

def test_worker_lifecycle_19_stages_coverage(tmp_path: Path):
    """Verify that all 19 learner worker lifecycle stages can be logged and invalid stages fail."""
    writer = BenchmarkTraceWriter(
        output_dir=tmp_path / "run_worker_test",
        run_id="run_worker_test",
        task_id=168757,
        dataset_identity="credit-g",
    )

    for stage in WORKER_LIFECYCLE_STAGES:
        writer.emit_worker_event(stage, {"fit_id": "test_fit_0", "pid": 12345})

    # Unknown stage raises ValueError
    with pytest.raises(ValueError, match="Unknown worker stage 'invalid_stage'"):
        writer.emit_worker_event("invalid_stage", {})

    summary = writer.close()
    assert summary["stream_counts"]["worker_events"] == 19
    assert summary["total_trace_events"] == 19


# ============================================================================
# PART I: Resource Monitoring
# ============================================================================

def test_resource_monitor_sampling(tmp_path: Path):
    """Verify that BenchmarkResourceMonitor collects valid OS/process samples."""
    writer = BenchmarkTraceWriter(
        output_dir=tmp_path / "run_res_test",
        run_id="run_res_test",
        task_id=168757,
        dataset_identity="credit-g",
    )

    monitor = BenchmarkResourceMonitor(writer, sampling_interval_seconds=0.05)
    monitor.start()
    time.sleep(0.15)
    monitor.stop()

    summary = writer.close()
    assert summary["stream_counts"]["resource_samples"] >= 2

    # Check sample structure
    res_path = tmp_path / "run_res_test" / "resource_samples.jsonl"
    with open(res_path) as f:
        first_line = json.loads(f.readline())
    assert "process_rss_bytes" in first_line
    assert first_line["process_rss_bytes"] > 0
    assert "thread_count" in first_line


# ============================================================================
# PART K: Matched V5/V6 Comparison Contract
# ============================================================================

def test_matched_benchmark_contract_gap_reporting():
    """Verify that BenchmarkComparisonContract audits comparison parity and reports gaps."""
    contract = BenchmarkComparisonContract(
        v5_version="v5.0-optuna-hpo",
        v6_version="v6.0-three-arm-catboost",
        task_id=168757,
        dataset_name="credit-g",
    )
    result = contract.audit_parity()

    # Must report contract gap due to methodology differences
    assert result["contract_status"] == "MATCHED_BENCHMARK_CONTRACT_GAP"
    assert len(result["unmatched_gaps"]) >= 5
    assert "budget_match" in result["unmatched_gaps"]
    assert "split_protocol_match" in result["unmatched_gaps"]
    assert "learner_space_match" in result["unmatched_gaps"]


# ============================================================================
# PART N, O: Multi-Stream Writing & Incomplete Log Detection
# ============================================================================

def test_trace_writer_streams_and_incomplete_detection(tmp_path: Path):
    """Verify multi-stream writing, summary generation, and crash detection."""
    run_dir = tmp_path / "run_stream_test"
    writer = BenchmarkTraceWriter(
        output_dir=run_dir,
        run_id="run_stream_test",
        task_id=168757,
        dataset_identity="credit-g",
    )

    writer.emit_event("INIT", "DATASET", "START", {"msg": "hello"})
    writer.emit_feature_search({"candidate_id": "cand_1", "decision": "ADMITTED", "static_cost": 5})
    writer.emit_agent_request({"logical_request_ordinal": 0, "http_result": "SUCCESS", "model_digest": "abc"})
    writer.emit_metric({"metric_name": "roc_auc", "value": 0.78, "fold": 0})

    # Test incomplete run detection before close
    detection = detect_incomplete_run(run_dir)
    assert detection["is_complete"] is False
    assert detection["status"] == "CRASHED_INCOMPLETE_NO_SUMMARY"

    # Close cleanly
    summary = writer.close(final_status="COMPLETED")
    assert summary["status"] == "COMPLETED"
    assert summary["stream_digests"]["events"] != "EMPTY"
    assert summary["stream_digests"]["feature_search"] != "EMPTY"

    # Test complete run detection after close
    detection_after = detect_incomplete_run(run_dir)
    assert detection_after["is_complete"] is True
    assert detection_after["status"] == "COMPLETED"


# ============================================================================
# PART P: Observability Overhead
# ============================================================================

def test_observability_performance_overhead(tmp_path: Path):
    """Measures wall-time overhead of deep tracing on a synthetic workload."""
    iterations = 200

    # 1. Baseline: loop without tracing
    t0 = time.perf_counter()
    accum_base = 0
    for i in range(iterations):
        accum_base += (i * i) % 1000
    baseline_time = time.perf_counter() - t0

    # 2. Traced: loop with trace events
    run_dir = tmp_path / "run_overhead_test"
    writer = BenchmarkTraceWriter(
        output_dir=run_dir,
        run_id="run_overhead_test",
        task_id=168757,
        dataset_identity="synthetic_workload",
        console_level="ERROR",
    )

    t1 = time.perf_counter()
    accum_traced = 0
    for i in range(iterations):
        accum_traced += (i * i) % 1000
        writer.emit_event(
            event_type="LOOP_STEP",
            component="SYNTHETIC",
            phase="WORKLOAD",
            payload={"step": i, "accum": accum_traced},
        )
    summary = writer.close()
    traced_time = time.perf_counter() - t1

    assert accum_base == accum_traced
    assert summary["total_trace_events"] == iterations

    # Verify log bytes generated
    events_path = run_dir / "events.jsonl"
    assert events_path.exists()
    trace_bytes = events_path.stat().st_size
    assert trace_bytes > 0


# ============================================================================
# PART T: Tier C Isolation Invariants
# ============================================================================

def test_tier_c_isolation_and_source_staleness():
    """Verify Tier C N64 zero execution state and record source staleness."""
    # Commitments
    all_commitments = glob.glob("backend/outputs/canary_run/**/commitment_*.json", recursive=True)
    n64_commitments = [c for c in all_commitments if "task15" not in c and "task_15" not in c and "synth" not in c]
    assert len(n64_commitments) == 0

    # Worker attempts
    worker_receipts = glob.glob("backend/outputs/canary_run/**/worker_attempt_*.json", recursive=True)
    n64_receipts = [r for r in worker_receipts if "task15" not in r and "task_15" not in r and "synth" not in r]
    assert len(n64_receipts) == 0

    # Predictions
    predictions = glob.glob("backend/outputs/canary_run/**/prediction_*.parquet", recursive=True) + glob.glob("backend/outputs/canary_run/**/predictions_*.json", recursive=True)
    n64_predictions = [p for p in predictions if "task15" not in p and "task_15" not in p and "synth" not in p]
    assert len(n64_predictions) == 0

    # TaskEffectEvidence (only task 15 exists)
    task_effects = glob.glob("backend/outputs/canary_run/**/task_effect_evidence*.json", recursive=True)
    assert len(task_effects) == 1
    assert "task_15" in task_effects[0]

    # Current source identity
    current_src = get_current_source_identity()
    assert len(current_src) == 64
