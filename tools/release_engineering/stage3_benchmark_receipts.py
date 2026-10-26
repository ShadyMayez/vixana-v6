"""No-fit Stage 3 result receipts bound to an existing B0 comparison slot.

Structural validation proves identity consistency only. It never authenticates an
executor, authorizes a fit, or qualifies a scientific benchmark result. A later
independent reviewer must verify protected authorization, dataset admission,
the fold/split manifest, execution and prediction custody, metric recomputation,
and resource accounting against the referenced artifacts before any real result
can be used scientifically. Digest strings alone do not establish those facts.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Mapping, Sequence

from backend.automl.v6.canonical import CanonicalizationError, canonical_bytes
from backend.automl.v6.v6_mainline_contracts import V6MainlinePredictionExport
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, DryRunComparisonSlot,
)

RECEIPT_SCHEMA = "vixana.stage3.benchmark-result-receipt/1"
RECEIPT_SCHEMA_V2 = "vixana.stage3.benchmark-result-receipt/2"
SYNTHETIC = "SYNTHETIC_FIXTURE"
EXECUTION_CLAIM = "EXECUTION_CLAIM_UNVERIFIED"
OUTCOMES = ("SUCCESS", "FAILED", "TIMEOUT", "RESOURCE_EXHAUSTED", "INCOMPLETE_EVIDENCE")
EVIDENCE_KEYS = (
    "authorization", "dataset_admission", "split_manifest", "execution",
    "predictions", "metric_recomputation", "resource_accounting",
)
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
_METRICS = {
    "roc_auc": ("MAXIMIZE", 0.0, 1.0),
    "log_loss": ("MINIMIZE", 0.0, None),
    "mean_absolute_error": ("MINIMIZE", 0.0, None),
}
_FIELDS = {
    "schema", "plan_digest", "slot_digest", "slot", "metric", "metric_direction",
    "outcome", "score", "failure_detail", "provenance", "evidence",
}
_FIELDS_V2 = _FIELDS | {"development_evidence"}


def _exact_keys(value: object, expected: set[str], label: str) -> None:
    if type(value) is not dict or set(value) != expected:
        raise BenchmarkContractError(f"{label} requires exact fields")


def _sha(value: object, label: str) -> None:
    if type(value) is not str or _HEX64.fullmatch(value) is None:
        raise BenchmarkContractError(f"{label} requires lowercase SHA-256")


@dataclass(frozen=True, init=False)
class ValidatedBenchmarkResultReceipt:
    """Immutable canonical snapshot; a validated receipt is never qualified evidence."""

    _canonical: bytes
    digest: str
    evidence_status: str

    def __init__(self, payload: Mapping[str, object], slot: DryRunComparisonSlot):
        if not isinstance(slot, DryRunComparisonSlot):
            raise BenchmarkContractError("authoritative comparison slot required")
        if not isinstance(payload, Mapping):
            raise BenchmarkContractError("receipt must be a mapping")
        try:
            raw = canonical_bytes(payload)
            record = json.loads(raw)
        except (CanonicalizationError, TypeError, ValueError) as exc:
            raise BenchmarkContractError("receipt is not canonical JSON") from exc
        schema = record.get("schema") if type(record) is dict else None
        if schema not in (RECEIPT_SCHEMA, RECEIPT_SCHEMA_V2):
            raise BenchmarkContractError("unsupported receipt schema")
        _exact_keys(record, _FIELDS_V2 if schema == RECEIPT_SCHEMA_V2 else _FIELDS, "receipt")
        _sha(record["plan_digest"], "plan_digest")
        _sha(record["slot_digest"], "slot_digest")
        if record["plan_digest"] != slot.plan_digest:
            raise BenchmarkContractError("wrong parent plan digest")
        if record["slot_digest"] != slot.digest:
            raise BenchmarkContractError("wrong comparison slot digest")
        # Canonical bytes preserve JSON type distinctions that Python == can erase.
        if canonical_bytes(record["slot"]) != canonical_bytes(slot.primitive()):
            raise BenchmarkContractError("comparison slot identity mismatch")
        metric = slot.task.metric
        direction, minimum, maximum = _METRICS[metric]
        if record["metric"] != metric or record["metric_direction"] != direction:
            raise BenchmarkContractError("metric or direction mismatch")
        outcome = record["outcome"]
        if type(outcome) is not str or outcome not in OUTCOMES:
            raise BenchmarkContractError("unsupported outcome")
        score = record["score"]
        detail = record["failure_detail"]
        if outcome == "SUCCESS":
            try:
                finite_score = type(score) in (int, float) and math.isfinite(score)
            except OverflowError:
                finite_score = False
            if not finite_score:
                raise BenchmarkContractError("successful score must be finite numeric")
            if score < minimum or (maximum is not None and score > maximum):
                raise BenchmarkContractError("score outside metric domain")
            if detail is not None:
                raise BenchmarkContractError("successful result cannot have failure detail")
        elif score is not None or type(detail) is not str or not detail.strip():
            raise BenchmarkContractError("unsuccessful outcome requires detail and no score")
        provenance = record["provenance"]
        if type(provenance) is not str or provenance not in (SYNTHETIC, EXECUTION_CLAIM):
            raise BenchmarkContractError("unsupported provenance")
        evidence = record["evidence"]
        _exact_keys(evidence, set(EVIDENCE_KEYS), "evidence")
        for key in EVIDENCE_KEYS:
            if evidence[key] is not None:
                _sha(evidence[key], key)
        if schema == RECEIPT_SCHEMA_V2:
            development = record["development_evidence"]
            _exact_keys(development, {"dataset_admission", "split_manifest"},
                        "development evidence")
            for key in ("dataset_admission", "split_manifest"):
                _sha(development[key], key)
            if provenance == EXECUTION_CLAIM and any(
                evidence[key] != development[key] for key in development
            ):
                raise BenchmarkContractError("execution evidence references disagree")
        if provenance == SYNTHETIC:
            if any(evidence[key] is not None for key in EVIDENCE_KEYS):
                raise BenchmarkContractError("synthetic fixture cannot claim execution evidence")
        elif outcome == "SUCCESS" and any(evidence[key] is None for key in EVIDENCE_KEYS):
            raise BenchmarkContractError("execution claim lacks required evidence references")
        elif outcome != "SUCCESS" and (evidence["authorization"] is None
                                       or evidence["execution"] is None):
            raise BenchmarkContractError("unsuccessful execution claim lacks provenance")
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", hashlib.sha256(raw).hexdigest())
        object.__setattr__(self, "evidence_status", (
            "SYNTHETIC_DEVELOPMENT_ONLY" if provenance == SYNTHETIC
            else "EXECUTION_CLAIM_UNVERIFIED"
        ))

    def primitive(self) -> dict[str, object]:
        """Return a fresh copy; callers cannot mutate the canonical receipt."""
        return json.loads(self._canonical)

    @property
    def canonical_bytes(self) -> bytes:
        return self._canonical


def validate_receipt_set(
    payloads: Sequence[Mapping[str, object]], slots: Sequence[DryRunComparisonSlot],
    *, require_complete: bool = False,
) -> tuple[ValidatedBenchmarkResultReceipt, ...]:
    """Validate one result per slot, optionally requiring the entire matrix."""
    by_digest = {slot.digest: slot for slot in slots}
    if len(by_digest) != len(slots):
        raise BenchmarkContractError("duplicate comparison slots")
    seen: set[str] = set()
    result = []
    for payload in payloads:
        if not isinstance(payload, Mapping):
            raise BenchmarkContractError("receipt must be a mapping")
        digest = payload.get("slot_digest")
        if type(digest) is not str or digest not in by_digest:
            raise BenchmarkContractError("receipt has no authorized comparison slot")
        if digest in seen:
            raise BenchmarkContractError("duplicate or conflicting receipt identity")
        receipt = ValidatedBenchmarkResultReceipt(payload, by_digest[digest])
        seen.add(digest)
        result.append(receipt)
    if require_complete and seen != set(by_digest):
        raise BenchmarkContractError("comparison matrix has missing result receipts")
    return tuple(result)


def pending_core_prediction_references(export: V6MainlinePredictionExport) -> dict[str, str | None]:
    """Map an unscored Core export to v1/v2 evidence slots, without qualifying it.

    A real caller still must authenticate the Gate 6 ledger, official dataset,
    independent truth custody, recomputed metric and resource enforcement.
    Missing fields deliberately make a SUCCESS receipt invalid.
    """
    if type(export) is not V6MainlinePredictionExport or export.planned_fit_id != "finalist_refit_eval":
        raise BenchmarkContractError("locked Core prediction export required")
    for value in (export.authorization_digest, export.finished_receipt_digest,
                  export.digest, export.resource_observation_digest):
        _sha(value, "Core export evidence reference")
    return {
        "authorization": export.authorization_digest,
        "dataset_admission": None,
        "split_manifest": None,
        "execution": export.finished_receipt_digest,
        "predictions": export.digest,
        "metric_recomputation": None,
        "resource_accounting": export.resource_observation_digest,
    }
