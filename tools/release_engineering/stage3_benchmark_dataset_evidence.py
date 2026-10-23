"""Inert B0 dataset and evaluation-partition evidence contracts.

These objects validate caller-provided identities and explicit row membership. They
cannot acquire data, authenticate custody, or establish official OpenML folds.
An independent, frozen protocol must supply expected fold IDs and verify any
real OpenML split procedure before a scientific claim is possible.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Mapping, Sequence

from backend.automl.v6.canonical import CanonicalizationError, canonical_bytes, canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, DryRunComparisonSlot, ProspectiveTask, proposed_b0_registry,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EXECUTION_CLAIM, RECEIPT_SCHEMA_V2, SYNTHETIC,
    ValidatedBenchmarkResultReceipt,
)

DATASET_SCHEMA = "vixana.stage3.dataset-admission-evidence/1"
SPLIT_SCHEMA = "vixana.stage3.evaluation-split-evidence/1"
NOT_ADMITTED = "NOT_ADMITTED"
SYNTHETIC_DATASET = "SYNTHETIC_FIXTURE"
ADMISSION_CLAIM = "ADMISSION_CLAIM_UNVERIFIED"
SYNTHETIC_SPLIT = "SYNTHETIC_FOLD_FIXTURE"
SPLIT_CLAIM = "SPLIT_CLAIM_UNVERIFIED"
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
_DATASET_FIELDS = {
    "schema", "task", "status", "source_provenance", "source_provenance_ref",
    "content_sha256", "rights_license_ref", "admission_decision_ref",
    "admission_authority_ref", "schema_digest", "row_ids", "row_ids_digest",
    "column_ids",
}
_SPLIT_FIELDS = {
    "schema", "task", "dataset_digest", "plan_digest", "split_id", "seed",
    "strategy_version", "strategy_reference", "status", "folds",
}
_FOLD_FIELDS = {
    "fold_id", "train_rows", "validation_rows", "outer_evaluation_rows",
    "preprocessing_fit_rows", "candidate_selection_rows",
}


def _snapshot(payload: Mapping[str, object], fields: set[str], label: str) -> tuple[bytes, dict]:
    if not isinstance(payload, Mapping):
        raise BenchmarkContractError(f"{label} must be a mapping")
    def strict_json(value: object) -> bool:
        if value is None or type(value) in (str, bool, int):
            return True
        if type(value) is list:
            return all(strict_json(item) for item in value)
        if isinstance(value, Mapping):
            return all(type(key) is str and strict_json(item)
                       for key, item in value.items())
        return False
    if not strict_json(payload):
        raise BenchmarkContractError(f"{label} requires exact JSON field types")
    try:
        raw = canonical_bytes(payload)
        record = json.loads(raw)
    except (CanonicalizationError, TypeError, ValueError) as exc:
        raise BenchmarkContractError(f"{label} is not canonical JSON") from exc
    if type(record) is not dict or set(record) != fields:
        raise BenchmarkContractError(f"{label} requires exact fields")
    return raw, record


def _sha(value: object, label: str) -> None:
    if type(value) is not str or _HEX64.fullmatch(value) is None:
        raise BenchmarkContractError(f"{label} requires lowercase SHA-256")


def _rows(value: object, label: str) -> set[str]:
    if (type(value) is not list or not value
            or any(type(item) is not str or not item for item in value)
            or len(value) != len(set(value))):
        raise BenchmarkContractError(f"{label} requires unique nonempty row IDs")
    return set(value)


def _task_matches(value: object, task: ProspectiveTask) -> bool:
    return canonical_bytes(value) == canonical_bytes(task.primitive())


@dataclass(frozen=True, init=False)
class DatasetAdmissionEvidence:
    _canonical: bytes
    digest: str
    status: str

    def __init__(self, payload: Mapping[str, object], task: ProspectiveTask):
        if not isinstance(task, ProspectiveTask) or task not in proposed_b0_registry():
            raise BenchmarkContractError("frozen B0 task required")
        raw, record = _snapshot(payload, _DATASET_FIELDS, "dataset evidence")
        if record["schema"] != DATASET_SCHEMA or not _task_matches(record["task"], task):
            raise BenchmarkContractError("dataset evidence task or schema mismatch")
        status = record["status"]
        if type(status) is not str or status not in (NOT_ADMITTED, SYNTHETIC_DATASET, ADMISSION_CLAIM):
            raise BenchmarkContractError("unsupported dataset admission status")
        refs = ("source_provenance_ref", "rights_license_ref", "admission_decision_ref",
                "admission_authority_ref")
        if status == NOT_ADMITTED:
            if (record["source_provenance"] != "OPENML_METADATA_ONLY"
                    or any(record[name] is not None for name in (*refs, "content_sha256",
                         "schema_digest", "row_ids_digest"))
                    or record["row_ids"] != [] or record["column_ids"] != []):
                raise BenchmarkContractError("planned metadata cannot claim admission or content")
        else:
            if (type(record["source_provenance"]) is not str
                    or not record["source_provenance"].strip()):
                raise BenchmarkContractError("source provenance required")
            _sha(record["content_sha256"], "content_sha256")
            _sha(record["schema_digest"], "schema_digest")
            _sha(record["row_ids_digest"], "row_ids_digest")
            rows = _rows(record["row_ids"], "dataset rows")
            columns = _rows(record["column_ids"], "dataset columns")
            if task.target not in columns or len(rows) != len(record["row_ids"]):
                raise BenchmarkContractError("dataset target or row identity mismatch")
            if record["schema_digest"] != canonical_digest({
                "column_ids": record["column_ids"], "target": task.target,
            }) or record["row_ids_digest"] != canonical_digest(record["row_ids"]):
                raise BenchmarkContractError("dataset schema or row digest mismatch")
            if status == SYNTHETIC_DATASET:
                if record["source_provenance"] != "SYNTHETIC_FIXTURE" or any(
                    record[name] is not None for name in refs
                ):
                    raise BenchmarkContractError("synthetic dataset cannot claim admission")
            else:
                if record["source_provenance"] != "OpenML" or any(
                    record[name] is None for name in refs
                ):
                    raise BenchmarkContractError("OpenML admission claim lacks references")
                for name in refs:
                    _sha(record[name], name)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", canonical_digest(record))
        object.__setattr__(self, "status", status)

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


@dataclass(frozen=True, init=False)
class EvaluationSplitEvidence:
    _canonical: bytes
    digest: str
    status: str

    def __init__(self, payload: Mapping[str, object], slot: DryRunComparisonSlot,
                 dataset: DatasetAdmissionEvidence, *, expected_fold_ids: Sequence[str]):
        if not isinstance(slot, DryRunComparisonSlot) or not isinstance(dataset, DatasetAdmissionEvidence):
            raise BenchmarkContractError("slot and dataset evidence required")
        raw, record = _snapshot(payload, _SPLIT_FIELDS, "split evidence")
        if record["schema"] != SPLIT_SCHEMA or not _task_matches(record["task"], slot.task):
            raise BenchmarkContractError("split task or schema mismatch")
        if (dataset.primitive()["task"] != slot.task.primitive()
                or dataset.status == NOT_ADMITTED
                or record["dataset_digest"] != dataset.digest
                or record["plan_digest"] != slot.plan_digest
                or record["split_id"] != slot.task.split_id
                or type(record["seed"]) is not int or record["seed"] != slot.budget.seed):
            raise BenchmarkContractError("split parent, task, seed, or plan mismatch")
        if (type(record["strategy_version"]) is not str
                or not record["strategy_version"].strip()):
            raise BenchmarkContractError("split strategy version required")
        status = record["status"]
        if status == SYNTHETIC_SPLIT:
            if dataset.status != SYNTHETIC_DATASET or record["strategy_reference"] is not None:
                raise BenchmarkContractError("synthetic split requires synthetic dataset")
        elif status == SPLIT_CLAIM:
            if dataset.status != ADMISSION_CLAIM:
                raise BenchmarkContractError("real split claim requires admission claim")
            _sha(record["strategy_reference"], "strategy_reference")
        else:
            raise BenchmarkContractError("unsupported split status")
        if (type(expected_fold_ids) not in (tuple, list) or not expected_fold_ids
                or any(type(fid) is not str or not fid for fid in expected_fold_ids)
                or len(set(expected_fold_ids)) != len(expected_fold_ids)):
            raise BenchmarkContractError("independent expected fold identities required")
        folds = record["folds"]
        if type(folds) is not list or len(folds) != len(expected_fold_ids):
            raise BenchmarkContractError("missing or extra folds")
        if [fold.get("fold_id") if type(fold) is dict else None for fold in folds] != list(expected_fold_ids):
            raise BenchmarkContractError("fold identity or order mismatch")
        population = set(dataset.primitive()["row_ids"])
        for fold in folds:
            if type(fold) is not dict or set(fold) != _FOLD_FIELDS:
                raise BenchmarkContractError("fold requires exact fields")
            train = _rows(fold["train_rows"], "train")
            validation = _rows(fold["validation_rows"], "validation")
            evaluation = _rows(fold["outer_evaluation_rows"], "outer evaluation")
            fit = _rows(fold["preprocessing_fit_rows"], "preprocessing fit")
            selection = _rows(fold["candidate_selection_rows"], "candidate selection")
            if (train & validation or train & evaluation or validation & evaluation
                    or train | validation | evaluation != population):
                raise BenchmarkContractError("fold overlap or incomplete dataset coverage")
            if fit != train or not selection <= train | validation or selection & evaluation:
                raise BenchmarkContractError("preprocessing or selection crosses evaluation boundary")
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", canonical_digest(record))
        object.__setattr__(self, "status", status)

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


def validate_bound_benchmark_receipt(
    payload: Mapping[str, object], slot: DryRunComparisonSlot,
    dataset: DatasetAdmissionEvidence, split: EvaluationSplitEvidence,
) -> ValidatedBenchmarkResultReceipt:
    """Bind a v2 receipt to concrete evidence; never confer science acceptance."""
    receipt = ValidatedBenchmarkResultReceipt(payload, slot)
    record = receipt.primitive()
    if record["schema"] != RECEIPT_SCHEMA_V2:
        raise BenchmarkContractError("bound receipt requires v2 schema")
    if (not isinstance(dataset, DatasetAdmissionEvidence)
            or not isinstance(split, EvaluationSplitEvidence)):
        raise BenchmarkContractError("dataset and split evidence required")
    ds = dataset.primitive()
    sp = split.primitive()
    if (not _task_matches(ds["task"], slot.task)
            or not _task_matches(sp["task"], slot.task)
            or sp["dataset_digest"] != dataset.digest
            or sp["plan_digest"] != slot.plan_digest
            or sp["split_id"] != slot.task.split_id
            or sp["seed"] != slot.budget.seed
            or record["development_evidence"] != {
                "dataset_admission": dataset.digest, "split_manifest": split.digest,
            }):
        raise BenchmarkContractError("receipt dataset or split evidence mismatch")
    if record["provenance"] == SYNTHETIC:
        if dataset.status != SYNTHETIC_DATASET or split.status != SYNTHETIC_SPLIT:
            raise BenchmarkContractError("synthetic receipt requires synthetic evidence")
    elif record["provenance"] == EXECUTION_CLAIM:
        if dataset.status != ADMISSION_CLAIM or split.status != SPLIT_CLAIM:
            raise BenchmarkContractError("execution claim cannot use synthetic evidence")
    return receipt
