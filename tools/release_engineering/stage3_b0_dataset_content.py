"""Read-only Stage 3 B0 OpenML source-content and official-fold correspondence.

No model, framework, admission authority, or prediction-custody operation lives here.
Source rows are streamed in original ARFF order and never materialized as a dataset.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
import io
import json
import math
from pathlib import Path
import re
from typing import Mapping
from urllib.parse import urlsplit

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from tools.release_engineering.stage3_benchmark_protocol import (
    BenchmarkProtocolDraft, proposed_b0_protocol_payload,
)
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, DryRunComparisonSlot, NormalizedBudget, ProspectiveTask,
    build_safe_b0_comparison_matrix, build_safe_b0_dry_run, proposed_b0_registry,
)
from tools.release_engineering.stage3_official_split_evidence import (
    parse_official_split_artifact, pinned_official_splits,
)

SOURCE_SCHEMA = "vixana.stage3.b0-openml-source-content/1"
CORRESPONDENCE_SCHEMA = "vixana.stage3.b0-official-content-fold-correspondence/1"
SLOT_BINDING_SCHEMA = "vixana.stage3.b0-content-fold-slot-reference/1"
MAX_SOURCE_BYTES = 250_000_000
MAX_SPLIT_BYTES = 150_000_000
MAX_LINE_BYTES = 1_000_000
_ATTRIBUTE = re.compile(r"@attribute\s+('(?:\\.|[^'])*'|\"(?:\\.|[^\"])*\"|\S+)\s+(.+)\Z", re.I)
_NUMERIC = {"numeric", "real", "integer"}
_HEX32 = re.compile(r"[0-9a-f]{32}\Z")
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
_SOURCE_RETRIEVAL_FIELDS = {"task_id", "source_url", "effective_url", "redirects", "status",
                            "retrieved_at_utc", "headers", "byte_length", "sha256", "md5",
                            "declared_md5", "md5_matches"}
_SPLIT_RETRIEVAL_FIELDS = {"task_id", "source_url", "effective_url", "redirects", "status",
                           "retrieved_at_utc", "headers", "byte_length", "sha256", "pin_match"}


def _raise(message: str) -> None:
    raise BenchmarkContractError(message)


def _read_bounded(path: Path, limit: int) -> bytes:
    if not path.is_file() or path.stat().st_size > limit:
        _raise("missing or oversized local evidence file")
    with path.open("rb") as stream:
        value = stream.read(limit + 1)
    if len(value) > limit:
        _raise("oversized local evidence file")
    return value


def _csv_fields(value: str) -> list[str]:
    try:
        rows = list(csv.reader([value], delimiter=",", quotechar="'", escapechar="\\",
                               skipinitialspace=True, strict=True))
    except csv.Error as exc:
        raise BenchmarkContractError("malformed ARFF CSV fields") from exc
    if len(rows) != 1:
        _raise("malformed ARFF CSV row")
    # Preserve spaces inside quoted ARFF labels; rejecting an unmatched token is
    # safer than silently changing the declared class identity.
    return rows[0]


def _unquote(value: str) -> str:
    if value.startswith(("'", '"')) and value[-1:] == value[:1]:
        return value[1:-1].replace("\\" + value[0], value[0])
    return value


def _attribute(line: str) -> dict:
    match = _ATTRIBUTE.fullmatch(line)
    if match is None:
        _raise("malformed ARFF attribute")
    name, declared = _unquote(match.group(1)), match.group(2).strip()
    if not name:
        _raise("empty ARFF attribute name")
    if declared.lower() in _NUMERIC:
        return {"name": name, "type": declared.lower(), "nominal_domain": None}
    if not (declared.startswith("{") and declared.endswith("}")):
        _raise("unsupported ARFF attribute type")
    domain = _csv_fields(declared[1:-1])
    if not domain or any(not item or item == "?" for item in domain) or len(domain) != len(set(domain)):
        _raise("invalid nominal ARFF domain")
    return {"name": name, "type": "nominal", "nominal_domain": domain}


def _check_openml_url(value: object, label: str) -> str:
    if type(value) is not str:
        _raise(f"{label} requires an OpenML HTTPS URL")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in ("openml.org", "www.openml.org")
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        _raise(f"{label} requires an OpenML HTTPS URL")
    return value


def _check_response_headers(value: object, length: int) -> None:
    if (type(value) is not dict or set(value) != {"Content-Type", "Content-Length", "ETag",
                                                 "Last-Modified"}
            or value["Content-Length"] not in (None, str(length))
            or any(item is not None and type(item) is not str for item in value.values())):
        _raise("retrieval response headers or declared length mismatch")


def inspect_arff_source(path: Path, target: str) -> dict:
    """Stream exact dense ARFF bytes; no row sorting, filtering, or imputation."""
    if not isinstance(path, Path) or not path.is_file() or type(target) is not str or not target:
        _raise("source file and exact target required")
    if path.stat().st_size > MAX_SOURCE_BYTES:
        _raise("source exceeds bounded parser size")
    content_hash = hashlib.sha256()
    content_md5 = hashlib.md5()
    ordered_data_hash = hashlib.sha256()
    ids_hash = hashlib.sha256()
    ids_hash.update(b"[")
    byte_length = 0
    relation = None
    attributes: list[dict] = []
    domain_sets: list[set[str] | None] = []
    missing_counts: list[int] = []
    observed_labels: set[str] = set()
    target_index = None
    data_started = False
    row_count = 0
    with path.open("rb") as stream:
        for number, raw in enumerate(stream, 1):
            byte_length += len(raw)
            if len(raw) > MAX_LINE_BYTES or byte_length > MAX_SOURCE_BYTES:
                _raise("ARFF line or source exceeds parser bound")
            content_hash.update(raw)
            content_md5.update(raw)
            try:
                line = raw.decode("utf-8-sig").strip()
            except UnicodeDecodeError as exc:
                raise BenchmarkContractError(f"invalid ARFF UTF-8 at line {number}") from exc
            if not line or line.startswith("%"):
                continue
            lower = line.lower()
            if not data_started:
                if lower.startswith("@relation "):
                    if relation is not None:
                        _raise("duplicate ARFF relation")
                    relation = _unquote(line.split(None, 1)[1].strip())
                elif lower.startswith("@attribute "):
                    if relation is None:
                        _raise("ARFF attribute before relation")
                    attribute = _attribute(line)
                    if attribute["name"] in {item["name"] for item in attributes}:
                        _raise("duplicate ARFF attribute")
                    attributes.append(attribute)
                elif lower == "@data":
                    if relation is None or not attributes:
                        _raise("incomplete ARFF header")
                    positions = [i for i, item in enumerate(attributes) if item["name"] == target]
                    if len(positions) != 1:
                        _raise("target column absent or ambiguous")
                    target_index = positions[0]
                    data_started = True
                    domain_sets = [set(item["nominal_domain"]) if item["nominal_domain"] is not None
                                   else None for item in attributes]
                    missing_counts = [0] * len(attributes)
                else:
                    _raise("unsupported ARFF header directive")
                continue
            if line.startswith("@") or line.startswith("{"):
                _raise("unexpected ARFF directive or sparse row")
            fields = _csv_fields(line)
            if len(fields) != len(attributes):
                _raise(f"ARFF row width mismatch at line {number}")
            for i, (value, attribute) in enumerate(zip(fields, attributes, strict=True)):
                if value == "?":
                    missing_counts[i] += 1
                    continue
                allowed = domain_sets[i]
                if allowed is not None:
                    if value not in allowed:
                        _raise(f"value outside declared ARFF domain at line {number}")
                else:
                    try:
                        valid = math.isfinite(float(value))
                    except (ValueError, OverflowError):
                        valid = False
                    if not valid:
                        _raise(f"invalid numeric ARFF value at line {number}")
            if fields[target_index] != "?" and attributes[target_index]["type"] == "nominal":
                observed_labels.add(fields[target_index])
            ordered_data_hash.update(len(raw).to_bytes(4, "big"))
            ordered_data_hash.update(raw)
            if row_count:
                ids_hash.update(b",")
            ids_hash.update(json.dumps(str(row_count)).encode("ascii"))
            row_count += 1
    if not data_started or not row_count or missing_counts[target_index]:
        _raise("missing ARFF data or invalid target population")
    ids_hash.update(b"]")
    target_attribute = attributes[target_index]
    if target_attribute["type"] == "nominal":
        declared = target_attribute["nominal_domain"]
        if set(declared) != observed_labels:
            _raise("declared and observed class domains differ")
        observed = [label for label in declared if label in observed_labels]
    else:
        observed = []
    schema = {"relation": relation, "attributes": attributes,
              "target": target, "missing_marker": "?"}
    return {"byte_length": byte_length, "content_sha256": content_hash.hexdigest(),
            "content_md5": content_md5.hexdigest(), "relation": relation,
            "attributes": attributes, "column_ids": [item["name"] for item in attributes],
            "schema_digest": canonical_digest(schema), "missing_marker": "?",
            "target_index": target_index,
            "target_type": target_attribute["type"], "target_declared_domain": target_attribute["nominal_domain"],
            "target_observed_domain": observed, "missing_counts": missing_counts,
            "row_count": row_count, "row_ids_digest": ids_hash.hexdigest(),
            "original_data_row_order_sha256": ordered_data_hash.hexdigest()}


def verify_index_correspondence(source: Mapping[str, object], split: Mapping[str, object],
                                task: ProspectiveTask) -> list[dict]:
    """Pure structural binding; authenticated parents are checked by the caller."""
    if (not isinstance(task, ProspectiveTask) or split.get("task") != task.primitive()
            or source.get("task") != task.primitive()):
        _raise("source/split task identity mismatch")
    if any(type(value) is not str or _HEX64.fullmatch(value) is None for value in (
            source.get("content_sha256"), source.get("original_data_row_order_sha256"),
            source.get("row_ids_digest"), source.get("schema_digest"),
            split.get("artifact_sha256"),
            split.get("row_ids_digest"))):
        _raise("source or split digest identity invalid")
    if source["schema_digest"] != canonical_digest({
            "relation": source.get("relation"), "attributes": source.get("attributes"),
            "target": source.get("target"), "missing_marker": source.get("missing_marker")}):
        _raise("source schema digest mismatch")
    count = source.get("row_count")
    if (type(count) is not int or count <= 0 or count != split.get("row_count_from_split")
            or split.get("row_index_min") != 0 or split.get("row_index_max") != count - 1
            or source.get("row_ids_digest") != split.get("row_ids_digest")):
        _raise("source and official split row population differ")
    if source.get("target") != task.target or source.get("dataset_version") != task.dataset_version:
        _raise("source target or version mismatch")
    memberships = split.get("memberships")
    if type(memberships) is not list or len(memberships) != 10:
        _raise("official ten-fold membership required")
    result = []
    for expected_fold, entry in enumerate(memberships):
        if (type(entry) is not dict or entry.get("repeat") != 0 or entry.get("fold") != expected_fold
                or entry.get("sample") is not None or entry.get("fold_id") != str(expected_fold)
                or type(entry.get("train_count")) is not int
                or type(entry.get("test_count")) is not int
                or entry["train_count"] <= 0 or entry["test_count"] <= 0
                or entry["train_count"] + entry["test_count"] != count
                or type(entry.get("train_rows_digest")) is not str
                or _HEX64.fullmatch(entry["train_rows_digest"]) is None
                or type(entry.get("test_rows_digest")) is not str
                or _HEX64.fullmatch(entry["test_rows_digest"]) is None):
            _raise("official fold identity, bounds, or membership invalid")
        binding = {"task_digest": canonical_digest(task.primitive()),
                   "source_content_sha256": source["content_sha256"],
                   "source_schema_digest": source["schema_digest"],
                   "source_row_order_sha256": source["original_data_row_order_sha256"],
                   "source_row_ids_digest": source["row_ids_digest"],
                   "official_split_artifact_sha256": split["artifact_sha256"],
                   "repeat": 0, "fold": expected_fold,
                   "train_count": entry["train_count"], "train_rows_digest": entry["train_rows_digest"],
                   "test_count": entry["test_count"], "test_rows_digest": entry["test_rows_digest"]}
        result.append({"repeat": 0, "fold": expected_fold,
                       "train_count": entry["train_count"], "test_count": entry["test_count"],
                       "train_rows_digest": entry["train_rows_digest"],
                       "test_rows_digest": entry["test_rows_digest"],
                       "dataset_to_fold_digest": canonical_digest(binding)})
    return result


@dataclass(frozen=True, init=False)
class VerifiedSourceContent:
    _canonical: bytes
    digest: str

    def __init__(self, path: Path, task: ProspectiveTask, protocol: BenchmarkProtocolDraft,
                 dataset_metadata_bytes: bytes, task_metadata_bytes: bytes,
                 retrieval: Mapping[str, object]):
        if (not isinstance(protocol, BenchmarkProtocolDraft) or task not in proposed_b0_registry()
                or type(dataset_metadata_bytes) is not bytes or type(task_metadata_bytes) is not bytes
                or type(retrieval) is not dict):
            _raise("validated B0 source parents required")
        if len(dataset_metadata_bytes) > 2_000_000 or len(task_metadata_bytes) > 2_000_000:
            _raise("official metadata exceeds parser bound")
        observations = protocol.primitive()["openml_observations"]
        observation = next((item for item in observations if item["task_id"] == task.task_id), None)
        if observation is None or observation["dataset_id"] != task.dataset_id:
            _raise("protocol dataset identity mismatch")
        if (hashlib.sha256(dataset_metadata_bytes).hexdigest() != observation["dataset_metadata_sha256"]
                or hashlib.sha256(task_metadata_bytes).hexdigest() != observation["task_metadata_sha256"]):
            _raise("official metadata bytes differ from pinned identity")
        if set(retrieval) != _SOURCE_RETRIEVAL_FIELDS or retrieval["task_id"] != task.task_id:
            _raise("source retrieval evidence fields or task mismatch")
        try:
            meta = json.loads(dataset_metadata_bytes)["data_set_description"]
            task_meta = json.loads(task_metadata_bytes)["task"]
            source = next(item["data_set"] for item in task_meta["input"]
                          if item["name"] == "source_data")
        except (ValueError, KeyError, TypeError, StopIteration) as exc:
            raise BenchmarkContractError("malformed official metadata") from exc
        url = _check_openml_url(meta.get("url"), "source URL")
        if (meta.get("id") != str(task.dataset_id) or meta.get("version") != str(task.dataset_version)
                or meta.get("name") != task.dataset_name or meta.get("format") != "ARFF"
                or meta.get("default_target_attribute") != task.target
                or meta.get("status") != "active" or meta.get("licence") != observation["dataset_license_metadata"]
                or task_meta.get("task_id") != str(task.task_id)
                or source.get("data_set_id") != str(task.dataset_id)
                or source.get("target_feature") != task.target
                or meta.get("row_id_attribute") is not None or meta.get("ignore_attribute") is not None):
            _raise("official task or dataset metadata identity mismatch")
        if type(meta.get("md5_checksum")) is not str or _HEX32.fullmatch(meta["md5_checksum"]) is None:
            _raise("official source MD5 declaration missing")
        effective = _check_openml_url(retrieval.get("effective_url"), "effective source URL")
        redirects = retrieval.get("redirects")
        if (retrieval.get("source_url") != url or retrieval.get("status") != 200
                or type(redirects) is not list or len(redirects) > 3
                or any(type(item) is not dict or _check_openml_url(item.get("from"), "redirect origin") !=
                       (url if i == 0 else redirects[i - 1]["to"])
                       or not _check_openml_url(item.get("to"), "redirect destination")
                       or item.get("status") not in (301, 302, 303, 307, 308)
                       for i, item in enumerate(redirects))
                or effective != (redirects[-1]["to"] if redirects else url)):
            _raise("source retrieval origin or redirect mismatch")
        inspected = inspect_arff_source(path, task.target)
        if (retrieval.get("byte_length") != inspected["byte_length"]
                or retrieval.get("sha256") != inspected["content_sha256"]
                or retrieval.get("md5") != inspected["content_md5"]
                or retrieval.get("declared_md5") != meta["md5_checksum"]
                or retrieval.get("md5_matches") is not True
                or inspected["content_md5"] != meta["md5_checksum"]):
            _raise("source bytes, retrieval, or official MD5 mismatch")
        _check_response_headers(retrieval["headers"], inspected["byte_length"])
        target_type = inspected["target_type"]
        if (task.family == "regression" and target_type not in _NUMERIC) or (
                task.family != "regression" and target_type != "nominal"):
            _raise("B0 target type mismatch")
        record = {"schema": SOURCE_SCHEMA, "task": task.primitive(),
                  "task_digest": canonical_digest(task.primitive()),
                  "protocol_digest": protocol.digest, "plan_digest": protocol.primitive()["plan_digest"],
                  "dataset_metadata_url": observation["dataset_metadata_url"],
                  "dataset_metadata_sha256": observation["dataset_metadata_sha256"],
                  "task_metadata_url": observation["task_metadata_url"],
                  "task_metadata_sha256": observation["task_metadata_sha256"],
                  "dataset_version": task.dataset_version, "source_url": url,
                  "dataset_license_metadata": meta["licence"],
                  "upstream_original_url": meta.get("original_data_url"),
                  "source_citation": meta.get("citation"),
                  "effective_url": effective, "redirects": redirects,
                  "retrieval_status": "HTTP_200_COMPLETE", "retrieved_at_utc": retrieval.get("retrieved_at_utc"),
                  "response_headers": retrieval.get("headers"),
                  "official_md5": meta["md5_checksum"],
                  "source_content_status": "SOURCE_BYTES_VERIFIED",
                  "rights_status": "ACCESS_TERMS_NOT_VERIFIED_BY_SOURCE_CODE",
                  "formal_admission_status": "NOT_ADMITTED",
                  "prediction_custody_status": "NOT_VERIFIED",
                  "scientific_execution": "NOT_PERFORMED",
                  "target": task.target, "class_order_status": (
                      "DECLARED_ARFF_ORDER_SOURCE_ONLY" if target_type == "nominal" else "NOT_APPLICABLE"),
                  "positive_class_status": "NOT_ESTABLISHED" if task.metric == "roc_auc" else "NOT_APPLICABLE",
                  "label_mapping_status": "SOURCE_STRINGS_ONLY_NO_MODEL_ENCODING",
                  **inspected}
        raw = canonical_bytes(record)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", hashlib.sha256(raw).hexdigest())

    def primitive(self) -> dict:
        return json.loads(self._canonical)


@dataclass(frozen=True, init=False)
class VerifiedFoldCorrespondence:
    _canonical: bytes
    digest: str

    def __init__(self, source: VerifiedSourceContent, split_path: Path,
                 task_metadata_bytes: bytes, split_retrieval: Mapping[str, object],
                 protocol: BenchmarkProtocolDraft):
        if (not isinstance(source, VerifiedSourceContent) or not isinstance(protocol, BenchmarkProtocolDraft)
                or type(task_metadata_bytes) is not bytes or type(split_retrieval) is not dict):
            _raise("validated source, split retrieval, and protocol required")
        if (not isinstance(split_path, Path) or not split_path.is_file()
                or split_path.stat().st_size > MAX_SPLIT_BYTES):
            _raise("official split missing or exceeds bounded parser size")
        src = source.primitive()
        task = next((item for item in proposed_b0_registry()
                     if item.task_id == src["task"]["task_id"]), None)
        if task is None or src["protocol_digest"] != protocol.digest:
            _raise("source/protocol identity mismatch")
        observation = next(item for item in protocol.primitive()["openml_observations"]
                           if item["task_id"] == task.task_id)
        pin = pinned_official_splits()[task.task_id]
        if (set(split_retrieval) != _SPLIT_RETRIEVAL_FIELDS
                or split_retrieval["task_id"] != task.task_id):
            _raise("split retrieval evidence fields or task mismatch")
        if (split_retrieval.get("source_url") != pin.primitive()["split_source_url"]
                or split_retrieval.get("status") != 200
                or split_retrieval.get("pin_match") is not True):
            _raise("split retrieval does not match pinned source")
        redirects = split_retrieval.get("redirects")
        if (type(redirects) is not list or len(redirects) != 1 or type(redirects[0]) is not dict
                or redirects[0].get("from") != split_retrieval["source_url"]
                or redirects[0].get("to") != split_retrieval.get("effective_url")):
            _raise("official split redirect mismatch")
        verified = parse_official_split_artifact(
            split_path, task, observation, task_metadata_bytes,
            effective_url=split_retrieval["effective_url"],
            redirects=[split_retrieval["source_url"], split_retrieval["effective_url"]])
        sp = verified.primitive()
        if (verified.digest != pin.digest or sp["artifact_sha256"] != split_retrieval.get("sha256")
                or sp["byte_length"] != split_retrieval.get("byte_length")):
            _raise("official split bytes differ from pinned evidence")
        _check_response_headers(split_retrieval["headers"], sp["byte_length"])
        bindings = verify_index_correspondence(src, sp, task)
        record = {"schema": CORRESPONDENCE_SCHEMA, "task": task.primitive(),
                  "task_digest": src["task_digest"], "protocol_digest": protocol.digest,
                  "plan_digest": src["plan_digest"], "source_content_digest": source.digest,
                  "source_content_sha256": src["content_sha256"],
                  "source_schema_digest": src["schema_digest"],
                  "source_row_order_sha256": src["original_data_row_order_sha256"],
                  "source_row_ids_digest": src["row_ids_digest"],
                  "source_row_count": src["row_count"],
                  "official_split_digest": verified.digest,
                  "official_split_artifact_sha256": sp["artifact_sha256"],
                  "split_effective_url": split_retrieval["effective_url"],
                  "split_retrieved_at_utc": split_retrieval["retrieved_at_utc"],
                  "split_response_headers": split_retrieval["headers"],
                  "fold_bindings": bindings,
                  "correspondence_status": "SOURCE_ROWS_MATCH_OFFICIAL_FOLD_INDICES",
                  "formal_admission_status": "NOT_ADMITTED",
                  "runtime_prediction_custody": "NOT_VERIFIED",
                  "scientific_execution": "NOT_PERFORMED", "physical_fit_authority": 0}
        raw = canonical_bytes(record)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", hashlib.sha256(raw).hexdigest())

    def primitive(self) -> dict:
        return json.loads(self._canonical)

    def bind_slot(self, slot: DryRunComparisonSlot, protocol: BenchmarkProtocolDraft) -> dict:
        record = self.primitive()
        if (not isinstance(slot, DryRunComparisonSlot) or not isinstance(protocol, BenchmarkProtocolDraft)
                or slot.task.primitive() != record["task"] or slot.plan_digest != record["plan_digest"]
                or protocol.digest != record["protocol_digest"]):
            _raise("content-fold evidence cannot bind substituted B0 slot")
        binding = {"schema": SLOT_BINDING_SCHEMA,
                   "correspondence_digest": self.digest, "protocol_digest": protocol.digest,
                   "plan_digest": slot.plan_digest, "task_digest": record["task_digest"],
                   "slot_digest": slot.digest, "comparator": slot.comparator,
                   "formal_admission_status": "NOT_ADMITTED", "physical_fit_authority": 0}
        return {**binding, "digest": canonical_digest(binding)}


def verify_local_b0_content(evidence_root: Path) -> dict:
    """Rebuild the read-only, task-level manifest from the exact three local sources."""
    if not isinstance(evidence_root, Path) or not evidence_root.is_dir():
        _raise("local ignored evidence directory required")
    plan = build_safe_b0_dry_run(budget=NormalizedBudget(240, 1024, 2, 20261019, 24))
    protocol = BenchmarkProtocolDraft(proposed_b0_protocol_payload(plan), plan)
    slots = build_safe_b0_comparison_matrix(plan)
    verified_tasks = []
    for task in proposed_b0_registry():
        prefix = str(task.task_id)
        dataset_meta = _read_bounded(evidence_root / f"{prefix}-dataset-metadata.json", 2_000_000)
        task_meta = _read_bounded(evidence_root / f"{prefix}-task-metadata.json", 2_000_000)
        source_retrieval = json.loads(_read_bounded(
            evidence_root / f"{prefix}-retrieval.json", 100_000))
        split_retrieval = json.loads(_read_bounded(
            evidence_root / f"{prefix}-split-retrieval.json", 100_000))
        source = VerifiedSourceContent(evidence_root / f"{prefix}-source.arff", task,
                                       protocol, dataset_meta, task_meta, source_retrieval)
        correspondence = VerifiedFoldCorrespondence(
            source, evidence_root / f"{prefix}-official-split.arff",
            task_meta, split_retrieval, protocol)
        bound_slots = [correspondence.bind_slot(slot, protocol) for slot in slots
                       if slot.task.task_id == task.task_id]
        verified_tasks.append({"task_id": task.task_id, "source_digest": source.digest,
                               "source": source.primitive(),
                               "correspondence_digest": correspondence.digest,
                               "correspondence": correspondence.primitive(),
                               "slot_bindings": bound_slots})
    payload = {"schema": "vixana.stage3.b0-official-content-manifest/1",
               "tasks": verified_tasks,
               "source_status": "SOURCE_BYTES_VERIFIED",
               "correspondence_status": "SOURCE_ROWS_MATCH_OFFICIAL_FOLD_INDICES",
               "formal_admission_status": "NOT_ADMITTED",
               "runtime_prediction_custody": "NOT_VERIFIED",
               "scientific_execution": "NOT_PERFORMED", "physical_fit_authority": 0}
    return {**payload, "digest": canonical_digest(payload)}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Verify exact local B0 ARFF and split evidence")
    parser.add_argument("--evidence-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = verify_local_b0_content(args.evidence_root)
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(result["digest"])
