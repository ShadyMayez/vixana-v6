"""
V6 Terminal Evaluation Contracts
==================================
Typed request/response schemas for the terminal evaluator boundary.

The terminal evaluator is the one-shot sealed-holdout evaluation path.
These contracts enforce:
  - Fixed response fields (no caller-selected stats)
  - Digest-based artifact identification (not file paths)
  - Hash-chained receipts
  - Narrow, auditable IPC schema

MVP implementation (Option B): in-process hardened evaluator with
persistent one-shot ledger and fixed return schema.
Future: subprocess with OS-user boundary (Option A/C).
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class UnsupportedTerminalEvalEventTypeError(ValueError):
    """Raised when a terminal evaluation request names an unsupported event."""


@dataclass(frozen=True)
class TerminalEvalRequest:
    """Digest-only request — no file paths, no caller-selected stats."""
    candidate_artifact_digest: str
    manifest_digest: str
    benchmark_protocol_digest: str
    study_digest: str
    event_type: str
    evaluator_protocol_version: str = "1.0"

    def __post_init__(self) -> None:
        if self.event_type not in {"CONFIRMATION_EVAL", "TERMINAL_EVAL"}:
            raise UnsupportedTerminalEvalEventTypeError(
                f"Unsupported terminal evaluation event type: {self.event_type!r}"
            )

    def compute_request_key(self) -> str:
        """One-shot key bound to dataset + protocol + study digests."""
        payload = json.dumps({
            "candidate_artifact_digest": self.candidate_artifact_digest,
            "manifest_digest": self.manifest_digest,
            "benchmark_protocol_digest": self.benchmark_protocol_digest,
            "study_digest": self.study_digest,
            "event_type": self.event_type,
        }, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class TerminalEvalResult:
    """Fixed response schema — fields determined by benchmark protocol, not request."""
    primary_metric: float
    ci95_lower: float
    ci95_upper: float
    secondary_metrics: dict[str, float]
    receipt_hash: str
    prior_receipt_hash: str   # hash-chain to previous receipt (empty if first)
    request_key: str          # echoed from request for traceability
    timestamp: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TerminalEvalLedger:
    """Persistent one-shot enforcement ledger.

    Records every terminal evaluation attempt (success or denial).
    Refuses a second evaluation for the same request_key.
    Stored as a JSON file owned by the evaluator.
    """

    def __init__(self, ledger_path: str | Path) -> None:
        self._path = Path(ledger_path)

    def has_been_evaluated(self, request_key: str) -> bool:
        """Check if this request_key has already been evaluated."""
        entries = self._load()
        return any(
            e.get("request_key") == request_key and e.get("outcome", "success") == "success"
            for e in entries
        )

    def record_evaluation(
        self,
        request_key: str,
        result: TerminalEvalResult | None,
        *,
        outcome: str = "success",
        denial_reason: str = "",
    ) -> None:
        """Append an evaluation record. Cannot be deleted or overwritten."""
        entries = self._load()

        # Double-check: refuse if already recorded as success
        if any(
            e.get("request_key") == request_key and e.get("outcome") == "success"
            for e in entries
        ):
            raise RuntimeError(
                f"[TerminalEvalLedger] REFUSED: request_key '{request_key[:16]}...' "
                f"already has a successful evaluation. One-shot violated."
            )

        entry: dict[str, Any] = {
            "request_key": request_key,
            "outcome": outcome,
            "denial_reason": denial_reason,
            "timestamp": int(time.time() * 1000),
        }
        if result is not None:
            entry["receipt_hash"] = result.receipt_hash
            entry["primary_metric"] = result.primary_metric

        entries.append(entry)
        self._save(entries)

        logger.info(
            "[TerminalEvalLedger] Recorded: key=%s, outcome=%s",
            request_key[:16], outcome,
        )

    def record_denial(self, request_key: str, reason: str) -> None:
        """Record a denied evaluation attempt."""
        self.record_evaluation(
            request_key, None, outcome="denied", denial_reason=reason,
        )

    def _load(self) -> list[dict[str, Any]]:
        if not self._path.exists():
            return []
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []

    def _save(self, entries: list[dict[str, Any]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(entries, indent=2, default=str)
        # Atomic write via temp + rename
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(self._path)


def _canonicalize_for_serialization(obj: Any) -> Any:
    """Recursively converts dictionary keys to strings and cleans objects for deterministic hashing.

    Prevents TypeError: '<' not supported between instances of 'int' and 'str'
    when sorting keys in json.dumps, while preserving deterministic ordering and values.
    """
    if isinstance(obj, dict):
        return {
            str(k): _canonicalize_for_serialization(v)
            for k, v in sorted(obj.items(), key=lambda item: str(item[0]))
        }
    elif isinstance(obj, (list, tuple)):
        return [_canonicalize_for_serialization(x) for x in obj]
    elif hasattr(obj, "get_params"):
        try:
            return {
                "class": type(obj).__name__,
                "params": _canonicalize_for_serialization(obj.get_params(deep=True)),
            }
        except Exception:
            return repr(obj)
    else:
        return obj


def compute_artifact_digest(obj: Any) -> str:
    """Compute SHA-256 digest of a serializable artifact.

    For sklearn-style pipelines, hashes the repr + params.
    For dicts, hashes the sorted JSON with stringified keys.
    """
    if isinstance(obj, dict):
        canonical = _canonicalize_for_serialization(obj)
        raw = json.dumps(canonical, sort_keys=True, default=str)
    elif hasattr(obj, "get_params"):
        # sklearn-style estimator
        params = _canonicalize_for_serialization(obj.get_params(deep=True))
        raw = json.dumps(
            {"class": type(obj).__name__, "params": params},
            sort_keys=True, default=str,
        )
    else:
        raw = repr(obj)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_receipt_hash(
    result_payload: dict[str, Any],
    prior_receipt_hash: str = "",
) -> str:
    """Compute hash-chained receipt hash."""
    canonical_result = _canonicalize_for_serialization(result_payload)
    payload = {
        "prior_receipt_hash": prior_receipt_hash,
        "result": canonical_result,
    }
    raw = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
