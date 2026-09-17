"""Redacted, append-only evidence contracts for agent QA and replay."""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


_SENSITIVE_KEY = re.compile(r"(?:row|record|label|target|secret|token|password|credential|path|file)", re.I)
_SENSITIVE_VALUE = re.compile(r"(?:/home/|/tmp/|\\\\|\.csv\b|api[_ -]?key|bearer\s+|password\s*=|secret\s*=)", re.I)


def hash_payload(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def redact_payload(value: Any, *, _key: str = "") -> Any:
    """Keep aggregate observability while dropping data-bearing fields."""
    if _key and _SENSITIVE_KEY.search(_key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(key): redact_payload(item, _key=str(key)) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_payload(item, _key=_key) for item in value[:32]]
    if isinstance(value, str) and _SENSITIVE_VALUE.search(value):
        return "[REDACTED]"
    return value


@dataclass(frozen=True)
class AgentTraceEvent:
    run_id: str
    manifest_id: str
    stage: str
    agent_id: str
    prompt_version: str
    prompt_hash: str
    input_artifact_hash: str
    output_artifact_hash: str
    tool_name: str = ""
    policy_result: str = "not_applicable"
    elapsed_ms: int = 0
    token_count: int | None = None
    cost: float | None = None
    terminal_status: str = ""
    observable: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["observable"] = redact_payload(self.observable)
        payload["recorded_at"] = time.time()
        return payload


VALID_DECISIONS = frozenset({"request_research", "continue_local", "fallback_local_schema", "reject", "escalate"})


@dataclass(frozen=True)
class DecisionRecord:
    decision: str
    reason_code: str
    evidence_refs: tuple[str, ...]
    decision_summary: str
    uncertainty: str
    rejected_options: tuple[str, ...]
    requested_action: str

    def validate(self) -> tuple[bool, str]:
        if self.decision not in VALID_DECISIONS:
            return False, "invalid_decision"
        if not self.reason_code or not self.evidence_refs or not self.decision_summary.strip():
            return False, "missing_decision_evidence"
        if self.uncertainty not in {"low", "medium", "high"}:
            return False, "invalid_uncertainty"
        serialized = json.dumps(asdict(self), sort_keys=True)
        if re.search(r"holdout|raw[_ -]?row|target value|password|token", serialized, re.I):
            return False, "forbidden_evidence"
        return True, "valid"


@dataclass(frozen=True)
class QAResult:
    case_id: str
    suite: str
    status: str
    expected: str
    actual: str
    finding_id: str | None = None
    artifact_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class Finding:
    finding_id: str
    severity: str
    reproducibility: str
    component: str
    symptom: str
    expected: str
    actual: str
    fixture: str
    trace_refs: tuple[str, ...] = ()
    suspected_root_cause: str = ""
    impact: str = ""
    status: str = "open"


class AppendOnlyArtifactStore:
    """JSONL writer; records are redacted and never rewritten in place."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def append(self, filename: str, record: Any) -> str:
        path = self.directory / filename
        payload = asdict(record) if hasattr(record, "__dataclass_fields__") else record
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(redact_payload(payload), sort_keys=True, default=str) + "\n")
        return str(path)
