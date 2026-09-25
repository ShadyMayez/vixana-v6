"""Deep engineering observability, logging, and tracing for the Tier D 19-Dataset Historical Benchmark.

Adheres strictly to Vixana benchmark governance principles:
- Structured, deterministic, timestamped, correlated by run/task/arm IDs.
- Append-only or immutable streams with deterministic event ordinals and integrity digests.
- Separated from scientific evaluation evidence and fail-safe (logging errors never modify model/search decisions).
- Zero data leakage: strict redaction of raw dataset rows, secrets, API tokens, and private chain-of-thought.
- Supports 19-stage worker lifecycle tracing, periodic resource monitoring (default 1.0s), and V5/V6 comparison contract.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from backend.automl.v6.canonical import canonical_digest
from backend.benchmark.aml_benchmark_contract import BENCHMARK_19_SUITE, AMLBTaskSpec

logger = logging.getLogger(__name__)

# Pilot identification constant (Part R)
BENCHMARK19_DATASET1_EXPLORATORY_PILOT_V1 = "BENCHMARK19_DATASET1_EXPLORATORY_PILOT_V1"
TRACE_SCHEMA_VERSION = "vixana.benchmark.trace-event/1.0"
BENCHMARK_ID = "AMLB_19_HISTORICAL_BENCHMARK_SUITE"
BENCHMARK_VERSION = "1.0"

_REDACT_KEYS = re.compile(
    r"(?:password|secret|token|api[_-]?key|bearer|authorization|credential|private|raw_data|raw_rows)",
    re.IGNORECASE,
)
_REDACT_VALUES = re.compile(
    r"(?:api[_-]?key\s*[:=]|bearer\s+[a-zA-Z0-9_\-\.]+|password\s*[:=]|secret\s*[:=])",
    re.IGNORECASE,
)

# 19 lifecycle stages for learner workers (Part H)
WORKER_LIFECYCLE_STAGES: Tuple[str, ...] = (
    "authorization_validation",
    "commitment_validation",
    "coordinate_selected",
    "authority_consumption",
    "launch_intent",
    "popen_start",
    "process_identity_verified",
    "child_handshake",
    "backend_import",
    "learner_construction",
    "fit_begin",
    "fit_end",
    "prediction_begin",
    "prediction_end",
    "serialization",
    "reload",
    "reload_prediction_verification",
    "child_exit",
    "artifact_acceptance_or_rejection",
)


def utc_iso_now() -> str:
    """Return ISO-8601 timestamp with explicit UTC timezone."""
    return datetime.now(timezone.utc).isoformat()


def redact_observability_data(data: Any, _key: str = "") -> Any:
    """Recursively redacts secrets, tokens, raw rows, and non-aggregatable data.

    Preserves structural metadata, counts, types, digests, and summary statistics.
    """
    if _key and _REDACT_KEYS.search(_key):
        return "[REDACTED]"
    if isinstance(data, dict):
        return {str(k): redact_observability_data(v, _key=str(k)) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        # Never store raw data sequences longer than 32 elements in log payloads
        if len(data) > 64 and _key in ("rows", "data", "samples", "values"):
            return f"[DATA_SEQUENCE_REDACTED: len={len(data)}]"
        return [redact_observability_data(x, _key=_key) for x in data[:64]]
    if isinstance(data, str):
        if _REDACT_VALUES.search(data):
            return "[REDACTED]"
        # Block private chain-of-thought reasoning tags
        if "<think>" in data or "</think>" in data:
            data = re.sub(r"<think>.*?</think>", "[CHAIN_OF_THOUGHT_REDACTED]", data, flags=re.DOTALL)
        return data
    return data


@dataclass(frozen=True, slots=True)
class VixanaExecutionTraceEvent:
    """Universal structured tracing envelope for benchmark and pipeline execution."""

    event_type: str
    component: str
    phase: str
    run_id: str
    benchmark_id: str
    task_id: int
    dataset_identity: str
    source_identity: str
    event_ordinal: int
    status: str = "SUCCESS"
    arm: Optional[str] = None
    parent_span_id: Optional[str] = None
    timestamp: str = field(default_factory=utc_iso_now)
    monotonic_ns: int = field(default_factory=time.monotonic_ns)
    payload: Dict[str, Any] = field(default_factory=dict)
    payload_digest: str = ""
    schema_version: str = TRACE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.payload_digest:
            clean_payload = redact_observability_data(self.payload)
            object.__setattr__(self, "payload_digest", canonical_digest(clean_payload))
            object.__setattr__(self, "payload", clean_payload)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class BenchmarkConsoleLogger:
    """Live human-readable console logger for benchmark execution (Part M)."""

    def __init__(self, log_level: str = "DEBUG") -> None:
        self.level_name = log_level.upper()
        self.levels = {"TRACE": 5, "DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}
        self.current_level = self.levels.get(self.level_name, 10)

    def log(self, level: str, message: str, **kwargs: Any) -> None:
        lvl = self.levels.get(level.upper(), 20)
        if lvl >= self.current_level:
            extra = " ".join(f"{k}={v}" for k, v in kwargs.items()) if kwargs else ""
            ts = datetime.now().strftime("%H:%M:%S")
            print(f"[{ts}] [{level.upper()}] [BENCHMARK19] {message} {extra}".strip())

    def trace(self, msg: str, **kwargs: Any) -> None:
        self.log("TRACE", msg, **kwargs)

    def debug(self, msg: str, **kwargs: Any) -> None:
        self.log("DEBUG", msg, **kwargs)

    def info(self, msg: str, **kwargs: Any) -> None:
        self.log("INFO", msg, **kwargs)

    def warning(self, msg: str, **kwargs: Any) -> None:
        self.log("WARNING", msg, **kwargs)

    def error(self, msg: str, **kwargs: Any) -> None:
        self.log("ERROR", msg, **kwargs)


class BenchmarkResourceMonitor:
    """Periodic resource utilization monitor sampling system and process metrics (Part I)."""

    def __init__(
        self,
        writer: BenchmarkTraceWriter,
        sampling_interval_seconds: float = 1.0,
    ) -> None:
        self.writer = writer
        self.sampling_interval = sampling_interval_seconds
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._monitor_loop, daemon=True, name="ResourceMonitor")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _sample(self) -> Dict[str, Any]:
        """Collects current process and system resource state."""
        import resource
        import sys

        sample: Dict[str, Any] = {
            "timestamp": utc_iso_now(),
            "monotonic_ns": time.monotonic_ns(),
        }

        # Process RSS and CPU time via standard library getrusage
        try:
            rusage = resource.getrusage(resource.RUSAGE_SELF)
            sample["process_rss_bytes"] = rusage.ru_maxrss * 1024  # Linux: ru_maxrss is in KiB
            sample["user_time_seconds"] = rusage.ru_utime
            sample["system_time_seconds"] = rusage.ru_stime
        except Exception as exc:
            sample["rusage_error"] = str(exc)

        # Children rusage
        try:
            ch_rusage = resource.getrusage(resource.RUSAGE_CHILDREN)
            sample["child_rss_bytes"] = ch_rusage.ru_maxrss * 1024
            sample["child_user_time_seconds"] = ch_rusage.ru_utime
            sample["child_system_time_seconds"] = ch_rusage.ru_stime
        except Exception:
            pass

        # Thread count
        sample["thread_count"] = threading.active_count()

        # System memory & disk free
        try:
            import shutil
            disk = shutil.disk_usage(".")
            sample["disk_total_bytes"] = disk.total
            sample["disk_free_bytes"] = disk.free
        except Exception:
            pass

        # Linux procfs free memory check if available
        meminfo_path = Path("/proc/meminfo")
        if meminfo_path.exists():
            try:
                mem_text = meminfo_path.read_text()
                for line in mem_text.splitlines():
                    if line.startswith("MemAvailable:"):
                        sample["system_available_mem_kb"] = int(line.split()[1])
                    elif line.startswith("MemTotal:"):
                        sample["system_total_mem_kb"] = int(line.split()[1])
            except Exception:
                pass

        return sample

    def _monitor_loop(self) -> None:
        while not self._stop_event.is_set():
            sample = self._sample()
            self.writer.emit_resource_sample(sample)
            self._stop_event.wait(self.sampling_interval)


class BenchmarkTraceWriter:
    """Manages append-only structured trace streams with integrity checksums (Parts N, O)."""

    def __init__(
        self,
        output_dir: Path | str,
        run_id: str,
        benchmark_id: str = BENCHMARK_ID,
        task_id: int = 168757,
        dataset_identity: str = "credit-g",
        source_identity: str = "",
        console_level: str = "DEBUG",
    ) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.benchmark_id = benchmark_id
        self.task_id = task_id
        self.dataset_identity = dataset_identity
        self.source_identity = source_identity
        self.console = BenchmarkConsoleLogger(console_level)
        self._lock = threading.Lock()
        self._ordinal = 0
        self._closed = False
        self._stream_counts: Dict[str, int] = {
            "events": 0,
            "resource_samples": 0,
            "agent_requests": 0,
            "feature_search": 0,
            "worker_events": 0,
            "metrics": 0,
        }

        # Stream paths
        self.paths = {
            "manifest": self.output_dir / "run_manifest.json",
            "events": self.output_dir / "events.jsonl",
            "resource_samples": self.output_dir / "resource_samples.jsonl",
            "agent_requests": self.output_dir / "agent_requests.jsonl",
            "feature_search": self.output_dir / "feature_search.jsonl",
            "worker_events": self.output_dir / "worker_events.jsonl",
            "metrics": self.output_dir / "metrics.jsonl",
            "summary": self.output_dir / "summary.json",
        }

        # Initialize run manifest
        self._write_manifest()

    def _write_manifest(self) -> None:
        manifest = {
            "manifest_schema": "vixana.benchmark.run-manifest/1.0",
            "run_id": self.run_id,
            "benchmark_id": self.benchmark_id,
            "benchmark_version": BENCHMARK_VERSION,
            "task_id": self.task_id,
            "dataset_identity": self.dataset_identity,
            "source_identity": self.source_identity,
            "pilot_classification": BENCHMARK19_DATASET1_EXPLORATORY_PILOT_V1,
            "created_at": utc_iso_now(),
            "status": "INITIALIZED",
        }
        with open(self.paths["manifest"], "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)

    def _append_jsonl(self, stream_name: str, data: Dict[str, Any]) -> None:
        target_path = self.paths[stream_name]
        with self._lock:
            with open(target_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n")
            self._stream_counts[stream_name] += 1

    def emit_event(
        self,
        event_type: str,
        component: str,
        phase: str,
        payload: Dict[str, Any] | None = None,
        *,
        status: str = "SUCCESS",
        arm: Optional[str] = None,
        parent_span_id: Optional[str] = None,
    ) -> VixanaExecutionTraceEvent:
        with self._lock:
            self._ordinal += 1
            ord_val = self._ordinal

        event = VixanaExecutionTraceEvent(
            event_type=event_type,
            component=component,
            phase=phase,
            run_id=self.run_id,
            benchmark_id=self.benchmark_id,
            task_id=self.task_id,
            dataset_identity=self.dataset_identity,
            source_identity=self.source_identity,
            event_ordinal=ord_val,
            status=status,
            arm=arm,
            parent_span_id=parent_span_id,
            payload=payload or {},
        )
        self._append_jsonl("events", event.to_dict())
        self.console.debug(f"{event.component}::{event.event_type} [{event.status}]", phase=event.phase)
        return event

    def emit_resource_sample(self, sample: Dict[str, Any]) -> None:
        self._append_jsonl("resource_samples", sample)

    def emit_agent_request(self, request_payload: Dict[str, Any]) -> None:
        clean = redact_observability_data(request_payload)
        clean["recorded_at"] = utc_iso_now()
        self._append_jsonl("agent_requests", clean)
        self.emit_event(
            event_type="AGENT_REQUEST_OBSERVED",
            component="AGENT_TRANSPORT",
            phase="SEARCH",
            payload={"model_digest": clean.get("model_digest"), "logical_ordinal": clean.get("logical_request_ordinal"), "status": clean.get("http_result")},
        )

    def emit_feature_search(self, candidate_payload: Dict[str, Any]) -> None:
        clean = redact_observability_data(candidate_payload)
        clean["recorded_at"] = utc_iso_now()
        self._append_jsonl("feature_search", clean)
        self.emit_event(
            event_type="FEATURE_SEARCH_CANDIDATE_RECORDED",
            component="SEARCH",
            phase="SEARCH",
            payload={"candidate_id": clean.get("candidate_id"), "decision": clean.get("decision"), "static_cost": clean.get("static_cost")},
        )

    def emit_worker_event(self, stage: str, worker_payload: Dict[str, Any]) -> None:
        if stage not in WORKER_LIFECYCLE_STAGES:
            raise ValueError(f"Unknown worker stage '{stage}'. Must be one of {WORKER_LIFECYCLE_STAGES}")
        clean = redact_observability_data(worker_payload)
        clean["stage"] = stage
        clean["recorded_at"] = utc_iso_now()
        self._append_jsonl("worker_events", clean)
        self.emit_event(
            event_type=f"WORKER_STAGE_{stage.upper()}",
            component="WORKER",
            phase="FIT",
            payload={"stage": stage, "fit_id": clean.get("fit_id"), "pid": clean.get("pid")},
        )

    def emit_metric(self, metric_payload: Dict[str, Any]) -> None:
        clean = redact_observability_data(metric_payload)
        clean["recorded_at"] = utc_iso_now()
        self._append_jsonl("metrics", clean)
        self.emit_event(
            event_type="METRIC_EVIDENCE_RECORDED",
            component="EVALUATOR",
            phase="EVALUATION",
            payload={"metric_name": clean.get("metric_name"), "value": clean.get("value"), "fold": clean.get("fold")},
        )

    def close(self, final_status: str = "COMPLETED", error_message: str | None = None) -> Dict[str, Any]:
        """Finalizes log streams, calculates cryptographic digests, and writes summary.json."""
        with self._lock:
            if self._closed:
                summary_file = self.paths["summary"]
                if summary_file.exists():
                    with open(summary_file) as f:
                        return json.load(f)
            self._closed = True

        stream_digests: Dict[str, str] = {}
        for stream_name, path in self.paths.items():
            if stream_name in ("summary", "manifest"):
                continue
            if path.exists():
                stream_digests[stream_name] = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                stream_digests[stream_name] = "EMPTY"

        summary = {
            "summary_schema": "vixana.benchmark.run-summary/1.0",
            "run_id": self.run_id,
            "benchmark_id": self.benchmark_id,
            "task_id": self.task_id,
            "dataset_identity": self.dataset_identity,
            "source_identity": self.source_identity,
            "status": final_status,
            "error_message": error_message,
            "total_trace_events": self._stream_counts["events"],
            "stream_counts": self._stream_counts,
            "stream_digests": stream_digests,
            "completed_at": utc_iso_now(),
        }

        with open(self.paths["summary"], "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

        self.console.info(f"Run completed with status {final_status}", events=self._stream_counts["events"])
        return summary


def detect_incomplete_run(run_dir: Path | str) -> Dict[str, Any]:
    """Examines a benchmark run directory to determine if it crashed or ended cleanly (Part O)."""
    rdir = Path(run_dir)
    if not rdir.exists():
        return {"status": "DIRECTORY_MISSING", "is_complete": False}

    summary_path = rdir / "summary.json"
    manifest_path = rdir / "run_manifest.json"

    if not manifest_path.exists():
        return {"status": "MANIFEST_MISSING", "is_complete": False}

    with open(manifest_path) as f:
        manifest = json.load(f)

    if not summary_path.exists():
        return {
            "status": "CRASHED_INCOMPLETE_NO_SUMMARY",
            "is_complete": False,
            "run_id": manifest.get("run_id"),
            "dataset_identity": manifest.get("dataset_identity"),
            "last_event": _get_last_jsonl_line(rdir / "events.jsonl"),
        }

    with open(summary_path) as f:
        summary = json.load(f)

    is_complete = summary.get("status") == "COMPLETED"
    return {
        "status": summary.get("status", "UNKNOWN"),
        "is_complete": is_complete,
        "run_id": summary.get("run_id"),
        "total_trace_events": summary.get("total_trace_events", 0),
        "stream_digests": summary.get("stream_digests", {}),
    }


def _get_last_jsonl_line(file_path: Path) -> Dict[str, Any] | None:
    if not file_path.exists() or file_path.stat().st_size == 0:
        return None
    try:
        with open(file_path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            buffer = bytearray()
            pos = size - 1
            while pos >= 0 and len(buffer) < 4096:
                f.seek(pos)
                ch = f.read(1)
                if ch == b"\n" and buffer:
                    break
                buffer.extend(ch)
                pos -= 1
            buffer.reverse()
            line = buffer.decode("utf-8", errors="ignore").strip()
            return json.loads(line) if line else None
    except Exception:
        return None


@dataclass(frozen=True, slots=True)
class BenchmarkComparisonContract:
    """Rigorous comparison contract auditing parity gaps between V5 and V6 (Part K)."""

    v5_version: str = "v5.0-optuna-hpo"
    v6_version: str = "v6.0-three-arm-catboost"
    task_id: int = 168757
    dataset_name: str = "credit-g"
    canonical_metric: str = "roc_auc"
    task_type: str = "binary"

    def audit_parity(self) -> Dict[str, Any]:
        """Audits the 10 matched-comparison dimensions between V5 and V6."""
        dimensions = {
            "task_match": True,  # Both evaluate OpenML task 168757
            "dataset_match": True,  # Both evaluate OpenML dataset credit-g (#31)
            "metric_match": True,  # Both evaluate ROC-AUC (canonical AMLB metric)
            "hardware_match": True,  # Both run on same host CPU + local GPU for Ollama
            "timeout_match": False,  # V5 has dynamic 3-hour per-dataset cap; V6 has 18000s task cap
            "budget_match": False,  # V5 uses Optuna trials (e.g. 40 trials); V6 has fixed 19 fits (1+9+9)
            "seed_match": False,  # V5 uses 5-seed array [42,43,44,45,46]; V6 uses fixed seed 20260917
            "split_protocol_match": False,  # V5 uses 10-fold CV; V6 uses nested inner-search + outer-eval
            "learner_space_match": False,  # V5 trains LightGBM, CatBoost, Stacking; V6 is CatBoost-pinned
            "search_space_match": False,  # V5 searches model hyperparams; V6 searches FeaturePrograms
        }

        gaps = [k for k, matched in dimensions.items() if not matched]
        contract_status = "MATCHED_BENCHMARK_CONTRACT_GAP" if gaps else "MATCHED_BENCHMARK_CONTRACT_COMPLETE"

        return {
            "contract_status": contract_status,
            "dimensions": dimensions,
            "unmatched_gaps": gaps,
            "rationale": (
                "V5 and V6 historical comparison possesses structural methodology gaps: "
                "V5 is a multi-algorithm HPO/stacking pipeline with 10-fold CV, while V6 is a "
                "three-arm feature-discovery system evaluating CPU CatBoost with K=8 FeaturePrograms."
            ),
        }
