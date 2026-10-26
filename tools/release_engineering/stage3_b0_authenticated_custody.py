"""Production-shaped custody and independent scoring for the Core outer fold.

The worker never receives held-out labels.  This module accepts a terminal
``V6MainlinePredictionExport`` and a separately issued truth artifact, checks
their row and contract identities, recomputes ROC-AUC in this process, and
binds the result to the existing v2 benchmark receipt.  The execution receipt
is deliberately named ``EXECUTION_CLAIM_UNVERIFIED``: digests and structural
checks do not establish that an external custodian actually issued the truth
artifact or that a protected worker ran the export.

Synthetic fixtures may exercise the complete custody -> score -> terminal
receipt chain, but can only produce a synthetic rehearsal receipt and can
never be promoted to an execution claim.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Mapping, Sequence

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from backend.automl.v6.contracts import EvaluationScope, PredictionKind
from backend.automl.v6.v6_mainline_contracts import V6MainlinePredictionExport
from tools.release_engineering.stage3_benchmark_dataset_evidence import (
    ADMISSION_CLAIM, DatasetAdmissionEvidence, EvaluationSplitEvidence,
    SPLIT_CLAIM,
)
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, DryRunComparisonSlot,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EXECUTION_CLAIM, RECEIPT_SCHEMA_V2, SYNTHETIC,
    ValidatedBenchmarkResultReceipt,
)

TRUTH_SCHEMA = "vixana.stage3.b0-independent-truth-custody/1"
SCORE_SCHEMA = "vixana.stage3.b0-independent-core-score/1"
SYNTHETIC_RECEIPT_SCHEMA = "vixana.stage3.b0-custody-terminal-rehearsal/1"
REAL_TRUTH_PROVENANCE = "INDEPENDENT_CUSTODIAN_CLAIM_UNVERIFIED"
SYNTHETIC_TRUTH_PROVENANCE = "SYNTHETIC_DEVELOPMENT_ONLY"
REAL_WORKER_IDENTITY = "gate6_real_worker_child/1.0"
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")


def _sha(value: object, label: str) -> None:
    if type(value) is not str or _HEX64.fullmatch(value) is None:
        raise BenchmarkContractError(f"{label} requires lowercase SHA-256")


def _finite(value: object, label: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(float(value)):
        raise BenchmarkContractError(f"{label} requires a finite number")
    return float(value)


def _roc_auc(labels: Sequence[str], scores: Sequence[float], positive: str) -> float:
    positives = sum(label == positive for label in labels)
    negatives = len(labels) - positives
    if not positives or not negatives:
        raise BenchmarkContractError("ROC-AUC undefined for single-class held-out truth")
    ordered = sorted(zip(scores, labels, strict=True), key=lambda pair: pair[0])
    rank_sum = 0.0
    index = 0
    while index < len(ordered):
        end = index + 1
        while end < len(ordered) and ordered[end][0] == ordered[index][0]:
            end += 1
        rank = (index + 1 + end) / 2.0
        rank_sum += rank * sum(label == positive for _, label in ordered[index:end])
        index = end
    return (rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives)


@dataclass(frozen=True, init=False)
class IndependentTruthCustody:
    """Canonical held-out labels supplied by a separate custody boundary."""

    _canonical: bytes
    digest: str
    provenance: str

    def __init__(self, payload: Mapping[str, object], export: V6MainlinePredictionExport):
        if type(export) is not V6MainlinePredictionExport:
            raise BenchmarkContractError("worker prediction export required")
        if type(payload) is not dict:
            raise BenchmarkContractError("truth custody requires an exact mapping")
        fields = {
            "schema", "export_digest", "task_id", "metric", "row_ids", "row_ids_digest",
            "labels", "class_order", "positive_class", "dataset_admission_digest",
            "split_manifest_digest", "official_split_digest", "repeat", "fold",
            "registered_authorization_digest", "registered_experiment_digest",
            "custody_authority_digest", "custody_receipt_digest",
            "provenance", "verification_status", "physical_fit_authority",
        }
        if set(payload) != fields:
            raise BenchmarkContractError("truth custody requires exact fields")
        record = json.loads(canonical_bytes(payload))
        if record["schema"] != TRUTH_SCHEMA or record["export_digest"] != export.digest:
            raise BenchmarkContractError("truth custody is detached from prediction export")
        if record["task_id"] != export.task_id or record["metric"] != export.metric_id:
            raise BenchmarkContractError("truth custody task or metric mismatch")
        if (type(record["repeat"]) is not int or record["repeat"] != 0
                or type(record["fold"]) is not int or record["fold"] != 0):
            raise BenchmarkContractError("truth custody repeat or fold mismatch")
        for name in ("official_split_digest", "registered_authorization_digest",
                     "registered_experiment_digest"):
            _sha(record[name], name)
        if (record["registered_authorization_digest"] != export.authorization_digest
                or record["registered_experiment_digest"] != export.commitment_digest
                or record["official_split_digest"] != record["split_manifest_digest"]):
            raise BenchmarkContractError("truth custody registered experiment or split identity mismatch")
        ids = record["row_ids"]
        if (type(ids) is not list or not ids or any(type(item) is not str or not item for item in ids)
                or len(ids) != len(set(ids)) or tuple(ids) != export.block.row_ids):
            raise BenchmarkContractError("truth custody row identities do not match terminal export")
        if record["row_ids_digest"] != canonical_digest(ids):
            raise BenchmarkContractError("truth custody row commitment mismatch")
        classes = record["class_order"]
        if classes != list(export.block.class_order) or len(classes) != 2:
            raise BenchmarkContractError("truth custody class order mismatch")
        if record["positive_class"] != export.positive_class or record["positive_class"] != classes[1]:
            raise BenchmarkContractError("truth custody positive class mismatch")
        labels = record["labels"]
        if (type(labels) is not list or len(labels) != len(ids)
                or any(type(label) is not str or label not in classes for label in labels)):
            raise BenchmarkContractError("truth custody labels do not match class domain")
        for name in ("dataset_admission_digest", "split_manifest_digest",
                     "custody_authority_digest", "custody_receipt_digest"):
            _sha(record[name], name)
        provenance = record["provenance"]
        if provenance not in (REAL_TRUTH_PROVENANCE, SYNTHETIC_TRUTH_PROVENANCE):
            raise BenchmarkContractError("unsupported truth custody provenance")
        if provenance == SYNTHETIC_TRUTH_PROVENANCE:
            if record["verification_status"] != "STRUCTURAL_ONLY" or record["physical_fit_authority"] != 0:
                raise BenchmarkContractError("synthetic truth custody must remain structural-only")
        elif record["verification_status"] != "CUSTODIAN_RECEIPT_UNVERIFIED" or record["physical_fit_authority"] != 0:
            raise BenchmarkContractError("real truth custody requires an unverified custodian receipt")
        raw = canonical_bytes(record)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", hashlib.sha256(raw).hexdigest())
        object.__setattr__(self, "provenance", provenance)

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


@dataclass(frozen=True, init=False)
class IndependentCoreScore:
    _canonical: bytes
    digest: str
    score: float

    def __init__(self, export: V6MainlinePredictionExport, truth: IndependentTruthCustody,
                 slot: DryRunComparisonSlot):
        if type(export) is not V6MainlinePredictionExport or type(truth) is not IndependentTruthCustody:
            raise BenchmarkContractError("validated export and truth custody required")
        if not isinstance(slot, DryRunComparisonSlot) or slot.comparator != "VIXANA_CORE":
            raise BenchmarkContractError("Core comparison slot required")
        if (export.task_id != str(slot.task.task_id) or export.metric_id != slot.task.metric
                or export.comparator != slot.comparator or export.positive_class != "bad"):
            raise BenchmarkContractError("prediction export is not the declared Core credit-g contract")
        for name in ("authorization_digest", "commitment_digest", "started_receipt_digest",
                     "finished_receipt_digest", "resource_observation_digest"):
            _sha(getattr(export, name), name)
        block = export.block
        if (block.evaluation_scope is not EvaluationScope.TERMINAL
                or block.prediction_kind is not PredictionKind.PROBABILITY
                or block.class_order != ("good", "bad") or not block.is_complete
                or truth.primitive()["export_digest"] != export.digest):
            raise BenchmarkContractError("terminal Core probability export required")
        values = [row[1] for row in block.values]
        if any(value < 0 or value > 1 for value in values):
            raise BenchmarkContractError("positive-class probabilities outside [0,1]")
        if any(not math.isclose(math.fsum(row), 1.0, rel_tol=0.0, abs_tol=1e-12)
               for row in block.values):
            raise BenchmarkContractError("probabilities are not normalized")
        score = _roc_auc(truth.primitive()["labels"], values, "bad")
        record = {
            "schema": SCORE_SCHEMA, "export_digest": export.digest,
            "truth_custody_digest": truth.digest, "slot_digest": slot.digest,
            "task_id": export.task_id, "metric": "roc_auc", "direction": "MAXIMIZE",
            "positive_class": "bad", "score": score,
            "calculation_policy": "INDEPENDENT_CORE_ROC_AUC_V1",
            "provenance": truth.provenance,
            "status": "SYNTHETIC_REHEARSAL" if truth.provenance == SYNTHETIC_TRUTH_PROVENANCE
                      else "EXECUTION_CLAIM_UNVERIFIED",
            "physical_fit_authority": 0,
        }
        raw = canonical_bytes(record)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", hashlib.sha256(raw).hexdigest())
        object.__setattr__(self, "score", score)

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


def build_synthetic_terminal_receipt(score: IndependentCoreScore, truth: IndependentTruthCustody,
                                     export: V6MainlinePredictionExport, slot: DryRunComparisonSlot) -> dict[str, object]:
    """Return a complete rehearsal receipt that is barred from benchmark validation."""
    if truth.provenance != SYNTHETIC_TRUTH_PROVENANCE:
        raise BenchmarkContractError("synthetic terminal receipt requires synthetic truth")
    record = {
        "schema": SYNTHETIC_RECEIPT_SCHEMA, "slot_digest": slot.digest,
        "export_digest": export.digest, "truth_custody_digest": truth.digest,
        "score_digest": score.digest, "metric": "roc_auc", "outcome": "SUCCESS",
        "score": score.score, "provenance": SYNTHETIC,
        "status": "SYNTHETIC_DEVELOPMENT_ONLY", "physical_fit_authority": 0,
    }
    record["receipt_digest"] = canonical_digest(record)
    return record


def validate_synthetic_terminal_receipt(payload: Mapping[str, object],
                                        score: IndependentCoreScore,
                                        truth: IndependentTruthCustody,
                                        export: V6MainlinePredictionExport,
                                        slot: DryRunComparisonSlot) -> dict[str, object]:
    """Validate one rehearsal receipt against its complete custody chain."""
    fields = {"schema", "slot_digest", "export_digest", "truth_custody_digest", "score_digest",
              "metric", "outcome", "score", "provenance", "status", "physical_fit_authority",
              "receipt_digest"}
    if type(payload) is not dict or set(payload) != fields:
        raise BenchmarkContractError("synthetic terminal receipt requires exact fields")
    if payload["schema"] != SYNTHETIC_RECEIPT_SCHEMA or payload["slot_digest"] != slot.digest:
        raise BenchmarkContractError("terminal receipt slot identity mismatch")
    if (payload["export_digest"] != export.digest or payload["truth_custody_digest"] != truth.digest
            or payload["score_digest"] != score.digest or payload["metric"] != "roc_auc"
            or payload["outcome"] != "SUCCESS" or payload["provenance"] != SYNTHETIC
            or payload["status"] != "SYNTHETIC_DEVELOPMENT_ONLY"
            or payload["physical_fit_authority"] != 0 or payload["score"] != score.score):
        raise BenchmarkContractError("terminal receipt custody chain mismatch")
    unsigned = {key: value for key, value in payload.items() if key != "receipt_digest"}
    if payload["receipt_digest"] != canonical_digest(unsigned):
        raise BenchmarkContractError("terminal receipt digest mismatch")
    return json.loads(canonical_bytes(payload))


def build_core_execution_receipt(score: IndependentCoreScore, truth: IndependentTruthCustody,
                                 export: V6MainlinePredictionExport, slot: DryRunComparisonSlot,
                                 dataset: DatasetAdmissionEvidence,
                                 split: EvaluationSplitEvidence) -> ValidatedBenchmarkResultReceipt:
    """Bind an independently scored real-custody claim to the existing v2 receipt."""
    if truth.provenance != REAL_TRUTH_PROVENANCE:
        raise BenchmarkContractError("synthetic truth custody cannot become an execution claim")
    if export.worker_identity != REAL_WORKER_IDENTITY:
        raise BenchmarkContractError("real execution receipt requires the registered worker identity")
    if dataset.status != ADMISSION_CLAIM or split.status != SPLIT_CLAIM:
        raise BenchmarkContractError("real execution receipt requires admitted dataset and split claims")
    if (split.digest != truth.primitive()["split_manifest_digest"]
            or dataset.digest != truth.primitive()["dataset_admission_digest"]):
        raise BenchmarkContractError("truth custody is detached from admitted dataset or split")
    refs = {
        "authorization": export.authorization_digest,
        "dataset_admission": dataset.digest,
        "split_manifest": split.digest,
        "execution": export.finished_receipt_digest,
        "predictions": export.digest,
        "metric_recomputation": score.digest,
        "resource_accounting": export.resource_observation_digest,
    }
    payload = {
        "schema": RECEIPT_SCHEMA_V2, "plan_digest": slot.plan_digest,
        "slot_digest": slot.digest, "slot": slot.primitive(), "metric": "roc_auc",
        "metric_direction": "MAXIMIZE", "outcome": "SUCCESS", "score": score.score,
        "failure_detail": None, "provenance": EXECUTION_CLAIM, "evidence": refs,
        "development_evidence": {"dataset_admission": dataset.digest, "split_manifest": split.digest},
    }
    # The existing receipt validator remains the terminal schema authority.
    from tools.release_engineering.stage3_benchmark_dataset_evidence import validate_bound_benchmark_receipt
    return validate_bound_benchmark_receipt(payload, slot, dataset, split)


def build_core_execution_failure_receipt(export: V6MainlinePredictionExport,
                                         slot: DryRunComparisonSlot,
                                         dataset: DatasetAdmissionEvidence,
                                         split: EvaluationSplitEvidence,
                                         *, outcome: str, detail: str) -> ValidatedBenchmarkResultReceipt:
    """Bind a real terminal failure without inventing a score or predictions."""
    if type(export) is not V6MainlinePredictionExport or not isinstance(slot, DryRunComparisonSlot):
        raise BenchmarkContractError("Core export and comparison slot required")
    if export.worker_identity != REAL_WORKER_IDENTITY:
        raise BenchmarkContractError("real failure receipt requires the registered worker identity")
    if dataset.status != ADMISSION_CLAIM or split.status != SPLIT_CLAIM:
        raise BenchmarkContractError("real failure receipt requires admitted dataset and split claims")
    if (outcome not in {"FAILED", "TIMEOUT", "RESOURCE_EXHAUSTED", "INCOMPLETE_EVIDENCE"}
            or type(detail) is not str or not detail.strip()):
        raise BenchmarkContractError("failure receipt requires a supported outcome and detail")
    refs = {
        "authorization": export.authorization_digest,
        "dataset_admission": dataset.digest,
        "split_manifest": split.digest,
        "execution": export.finished_receipt_digest,
        "predictions": None,
        "metric_recomputation": None,
        "resource_accounting": export.resource_observation_digest,
    }
    payload = {
        "schema": RECEIPT_SCHEMA_V2, "plan_digest": slot.plan_digest,
        "slot_digest": slot.digest, "slot": slot.primitive(), "metric": "roc_auc",
        "metric_direction": "MAXIMIZE", "outcome": outcome, "score": None,
        "failure_detail": detail, "provenance": EXECUTION_CLAIM, "evidence": refs,
        "development_evidence": {"dataset_admission": dataset.digest, "split_manifest": split.digest},
    }
    from tools.release_engineering.stage3_benchmark_dataset_evidence import validate_bound_benchmark_receipt
    return validate_bound_benchmark_receipt(payload, slot, dataset, split)


def reject_execution_promotion(truth: IndependentTruthCustody) -> None:
    """Explicit guard used by callers before attempting a real terminal receipt."""
    if truth.provenance == SYNTHETIC_TRUTH_PROVENANCE:
        raise BenchmarkContractError("synthetic truth custody cannot be promoted to execution evidence")
