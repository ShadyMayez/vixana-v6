"""Universal Structured Logging Infrastructure for Vixana.

Provides unified, structured logging across all stages, substages, agents, HPO trials,
and audit boundaries. Outputs colored console messages and appends structured
JSON event records to `<run_dir>/execution_trace.jsonl`.
"""

from __future__ import annotations

import contextlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import time
from typing import Any, Callable, Dict, Iterator, List, Optional, Union


logger = logging.getLogger("vixana")


class EventType:
    STAGE_START = "STAGE_START"
    STAGE_END = "STAGE_END"
    SUBSTAGE_START = "SUBSTAGE_START"
    SUBSTAGE_END = "SUBSTAGE_END"
    AGENT_DISPATCH = "AGENT_DISPATCH"
    AGENT_DECISION = "AGENT_DECISION"
    HPO_TRIAL = "HPO_TRIAL"
    FEATURE_TRANSFORM = "FEATURE_TRANSFORM"
    HYPOTHESIS_UPDATE = "HYPOTHESIS_UPDATE"
    AUDIT_GATE = "AUDIT_GATE"
    RECEIPT_COMMIT = "RECEIPT_COMMIT"
    ERROR = "ERROR"


@dataclass
class VixanaEvent:
    """Structured event record saved to execution_trace.jsonl."""
    timestamp: str
    run_id: str
    stage: str
    substage: str
    agent_name: str
    event_type: str
    message: str
    metrics: Dict[str, Any] = field(default_factory=dict)
    duration_ms: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        if d["duration_ms"] is not None:
            d["duration_ms"] = round(d["duration_ms"], 2)
        return d


class VixanaLogger:
    """Singleton logger for Vixana pipeline and agent execution traces."""

    _instance: Optional[VixanaLogger] = None

    def __init__(self, run_dir: Optional[Union[str, Path]] = None, run_id: Optional[str] = None):
        self.run_dir = Path(run_dir) if run_dir else None
        self.run_id = run_id or (self.run_dir.name if self.run_dir else "vixana_run")
        self.trace_file: Optional[Path] = None
        if self.run_dir:
            self.set_run_dir(self.run_dir, self.run_id)

    @classmethod
    def get_instance(cls) -> VixanaLogger:
        if cls._instance is None:
            cls._instance = VixanaLogger()
        return cls._instance

    def set_run_dir(self, run_dir: Union[str, Path], run_id: Optional[str] = None) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id or self.run_dir.name
        self.trace_file = self.run_dir / "execution_trace.jsonl"

    def log_event(
        self,
        event_type: str,
        message: str,
        stage: str = "GENERAL",
        substage: str = "MAIN",
        agent_name: str = "SYSTEM",
        metrics: Optional[Dict[str, Any]] = None,
        duration_ms: Optional[float] = None,
    ) -> VixanaEvent:
        """Log a structured event to console and append to execution_trace.jsonl."""
        now_str = datetime.now(timezone.utc).isoformat()
        event = VixanaEvent(
            timestamp=now_str,
            run_id=self.run_id,
            stage=stage,
            substage=substage,
            agent_name=agent_name,
            event_type=event_type,
            message=message,
            metrics=metrics or {},
            duration_ms=duration_ms,
        )

        # 1. Console Output
        prefix = f"[{stage} :: {substage}]" if substage != "MAIN" else f"[{stage}]"
        if agent_name != "SYSTEM":
            prefix += f" (Agent: {agent_name})"
        dur_str = f" ({duration_ms:.1f}ms)" if duration_ms is not None else ""
        metric_str = f" | metrics={event.metrics}" if event.metrics else ""
        logger.info("%s %s%s%s", prefix, message, dur_str, metric_str)

        # 2. Append to execution_trace.jsonl
        if self.trace_file:
            try:
                with open(self.trace_file, "a", encoding="utf-8") as f:
                    f.write(json.dumps(event.to_dict()) + "\n")
            except Exception as e:
                logger.warning("Failed to write event to %s: %s", self.trace_file, e)

        return event

    @contextlib.contextmanager
    def log_stage_context(self, stage_name: str, message: str = "") -> Iterator[None]:
        """Context manager logging stage entry and exit with duration."""
        self.log_event(EventType.STAGE_START, message or f"Entering {stage_name}", stage=stage_name)
        t0 = time.perf_counter()
        try:
            yield
            dur = (time.perf_counter() - t0) * 1000.0
            self.log_event(EventType.STAGE_END, f"Completed {stage_name}", stage=stage_name, duration_ms=dur)
        except Exception as exc:
            dur = (time.perf_counter() - t0) * 1000.0
            self.log_event(EventType.ERROR, f"Error in {stage_name}: {exc}", stage=stage_name, duration_ms=dur)
            raise

    @contextlib.contextmanager
    def log_substage_context(self, stage_name: str, substage_name: str, message: str = "") -> Iterator[None]:
        """Context manager logging substage entry and exit with duration."""
        self.log_event(EventType.SUBSTAGE_START, message or f"Starting {substage_name}", stage=stage_name, substage=substage_name)
        t0 = time.perf_counter()
        try:
            yield
            dur = (time.perf_counter() - t0) * 1000.0
            self.log_event(EventType.SUBSTAGE_END, f"Finished {substage_name}", stage=stage_name, substage=substage_name, duration_ms=dur)
        except Exception as exc:
            dur = (time.perf_counter() - t0) * 1000.0
            self.log_event(EventType.ERROR, f"Error in {substage_name}: {exc}", stage=stage_name, substage=substage_name, duration_ms=dur)
            raise

    @contextlib.contextmanager
    def log_agent_context(self, agent_name: str, stage_name: str = "AGENTS", substage_name: str = "EXECUTION") -> Iterator[None]:
        """Context manager logging agent dispatch and decision with duration."""
        self.log_event(EventType.AGENT_DISPATCH, f"Dispatching agent {agent_name}", stage=stage_name, substage=substage_name, agent_name=agent_name)
        t0 = time.perf_counter()
        try:
            yield
            dur = (time.perf_counter() - t0) * 1000.0
            self.log_event(EventType.AGENT_DECISION, f"Agent {agent_name} completed decision", stage=stage_name, substage=substage_name, agent_name=agent_name, duration_ms=dur)
        except Exception as exc:
            dur = (time.perf_counter() - t0) * 1000.0
            self.log_event(EventType.ERROR, f"Agent {agent_name} failed: {exc}", stage=stage_name, substage=substage_name, agent_name=agent_name, duration_ms=dur)
            raise


# Convenient helper methods
def log_event(
    event_type: str,
    message: str,
    stage: str = "GENERAL",
    substage: str = "MAIN",
    agent_name: str = "SYSTEM",
    metrics: Optional[Dict[str, Any]] = None,
    duration_ms: Optional[float] = None,
) -> VixanaEvent:
    return VixanaLogger.get_instance().log_event(
        event_type=event_type,
        message=message,
        stage=stage,
        substage=substage,
        agent_name=agent_name,
        metrics=metrics,
        duration_ms=duration_ms,
    )
