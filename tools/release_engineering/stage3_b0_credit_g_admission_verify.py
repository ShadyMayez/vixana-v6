"""Bounded, admission-only verification for the exact credit-g artifact.

This module deliberately does not contain a downloader and never grants dataset
admission or fit authority.  The owner must retrieve the artifact separately
under an explicit decision, then pass the local file and its immutable
retrieval record to :func:`verify_retrieved_artifact`.  Verification streams
the ARFF through the existing no-fit parser and returns hashes and structural
facts only; it never returns rows, target values, or a prediction input.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Mapping

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_b0_dataset_content import (
    inspect_arff_source, verify_index_correspondence,
)
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, proposed_b0_registry,
)
from tools.release_engineering.stage3_b0_first_fit_readiness import (
    verify_feature_metadata_evidence,
)
from tools.release_engineering.stage3_official_split_evidence import pinned_official_splits

SCHEMA = "vixana.stage3.b0-credit-g-admission-verification-plan/1"
VERIFICATION_SCHEMA = "vixana.stage3.b0-credit-g-admission-verification/1"
DATASET_URL = "https://www.openml.org/data/v1/download/31/credit-g.arff"
METADATA_URL = "https://www.openml.org/api/v1/json/data/31"
TASK_URL = "https://www.openml.org/api/v1/json/task/168757"
RETRIEVAL_AUTHORIZATION_REQUIRED = True
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")


def _task():
    return next(task for task in proposed_b0_registry() if task.task_id == 168757)


def _plan_without_digest() -> dict[str, object]:
    task = _task()
    split = pinned_official_splits()[task.task_id].primitive()
    feature = verify_feature_metadata_evidence()
    feature_row = next(item for item in feature["tasks"] if item["task_id"] == task.task_id)
    return {
        "schema": SCHEMA,
        "status": "NOT_AUTHORIZED_FOR_RETRIEVAL",
        "retrieval_authorization_required": RETRIEVAL_AUTHORIZATION_REQUIRED,
        "execution_allowed": False,
        "physical_fit_authority": 0,
        "dataset_content_accessed": False,
        "dataset_identity": {
            "source": "OpenML", "dataset_id": task.dataset_id,
            "dataset_name": task.dataset_name, "dataset_version": task.dataset_version,
            "task_id": task.task_id, "target": task.target,
        },
        "source_urls": {"dataset": DATASET_URL, "metadata": METADATA_URL, "task": TASK_URL},
        "expected_source_identity": {
            "dataset_id": task.dataset_id, "dataset_version": task.dataset_version,
            "task_id": task.task_id, "source": "OpenML", "status": "HTTP_200_COMPLETE",
            "effective_url_host": "www.openml.org",
        },
        "expected_schema": {
            "feature_metadata_digest": feature["digest"],
            "feature_count": feature_row["feature_count"],
            "target": task.target,
            "target_source_order": ["good", "bad"],
            "source_schema_digest": feature_row["source_schema_digest"],
        },
        "expected_row_identity": {
            "policy": "source_order_zero_based",
            "row_count": split["row_count_from_split"],
            "row_ids_digest": split["row_ids_digest"],
        },
        "expected_official_split": {
            "split_digest": canonical_digest(split),
            "repeat": 0, "fold": 0,
            "train_count": split["memberships"][0]["train_count"],
            "test_count": split["memberships"][0]["test_count"],
        },
        "procedure": {
            "step_1": "Owner records a named rights decision and authorizes this bounded retrieval.",
            "step_2": f"Retrieve only {DATASET_URL} to a local non-redistributed path.",
            "step_3": "Record final URL, redirect chain, HTTP status, retrieval time, tool versions, and byte SHA-256.",
            "step_4": "Run verify_retrieved_artifact with the local path and retrieval record.",
            "step_5": "Keep the returned evidence for admission review; it does not change NOT_ADMITTED.",
            "retrieval_command_template": f"curl --fail --location --proto '=https' --tlsv1.2 --output <authorized-local-path> {DATASET_URL}",
            "privacy": "Reports contain hashes, schema identities, counts, and statuses only; never rows or target values.",
        },
    }

def build_bounded_retrieval_plan() -> dict[str, object]:
    """Return the reproducible no-download procedure and its digest."""
    record = _plan_without_digest()
    record["digest"] = canonical_digest(record)
    return record


def _require_exact_metadata(metadata: Mapping[str, object]) -> None:
    fields = {
        "dataset_id", "dataset_version", "task_id", "source", "source_url",
        "effective_url", "redirects", "status", "retrieved_at_utc", "tool_versions",
        "metadata_url", "task_url", "dataset_metadata_sha256", "task_metadata_sha256",
    }
    if type(metadata) is not dict or set(metadata) != fields:
        raise BenchmarkContractError("retrieval record requires exact provenance fields")
    if (metadata["dataset_id"], metadata["dataset_version"], metadata["task_id"],
            metadata["source"]) != (31, 1, 168757, "OpenML"):
        raise BenchmarkContractError("retrieval record dataset identity mismatch")
    if metadata["source_url"] != DATASET_URL:
        raise BenchmarkContractError("retrieval record source URL mismatch")
    if metadata["metadata_url"] != METADATA_URL or metadata["task_url"] != TASK_URL:
        raise BenchmarkContractError("retrieval record metadata or task URL mismatch")
    for name in ("dataset_metadata_sha256", "task_metadata_sha256"):
        if type(metadata[name]) is not str or _HEX64.fullmatch(metadata[name]) is None:
            raise BenchmarkContractError(f"{name} requires a lowercase SHA-256")
    if (type(metadata["effective_url"]) is not str
            or not metadata["effective_url"].startswith("https://www.openml.org/")):
        raise BenchmarkContractError("retrieval record effective URL is not the declared OpenML origin")
    redirects = metadata["redirects"]
    if type(redirects) is not list or not redirects or any(type(item) is not str for item in redirects):
        raise BenchmarkContractError("retrieval redirect chain is required")
    if metadata["status"] != "HTTP_200_COMPLETE" or not isinstance(metadata["retrieved_at_utc"], str):
        raise BenchmarkContractError("retrieval status or timestamp is not verified")
    if (type(metadata["tool_versions"]) is not dict or not metadata["tool_versions"]
            or any(type(k) is not str or type(v) is not str or not v
                   for k, v in metadata["tool_versions"].items())):
        raise BenchmarkContractError("retrieval tool versions are required")


def _verify_schema(source: Mapping[str, object], feature: Mapping[str, object]) -> None:
    row = next(item for item in feature["tasks"] if item["task_id"] == 168757)
    expected = row["features"]
    observed = source["attributes"]
    if len(observed) != len(expected):
        raise BenchmarkContractError("retrieved source feature count differs from pinned metadata")
    for actual, declared in zip(observed, expected, strict=True):
        if actual["name"] != declared["name"] or actual["type"] != declared["data_type"]:
            raise BenchmarkContractError("retrieved source feature identity or type differs from pinned metadata")
        if actual["type"] == "nominal" and set(actual["nominal_domain"]) != set(declared["nominal_values"]):
            raise BenchmarkContractError("retrieved source nominal domain differs from pinned metadata")
    if source["missing_counts"] != [item["number_of_missing_values"] for item in expected]:
        raise BenchmarkContractError("retrieved source missing-value counts differ from pinned metadata")
    if (source["target"] != "class" or source["target_index"] != 20
            or source["target_declared_domain"] != ["good", "bad"]):
        raise BenchmarkContractError("retrieved source target identity or source class order mismatch")


def verify_retrieved_artifact(path: Path, metadata: Mapping[str, object], *,
                              retrieval_authorized: bool = False) -> dict[str, object]:
    """Verify one owner-authorized local artifact for admission review only."""
    if retrieval_authorized is not True:
        raise BenchmarkContractError("explicit owner retrieval authorization is required")
    if not isinstance(path, Path) or not path.is_file():
        raise BenchmarkContractError("authorized local dataset artifact is missing")
    _require_exact_metadata(metadata)
    task = _task()
    plan = build_bounded_retrieval_plan()
    feature = verify_feature_metadata_evidence()
    source = inspect_arff_source(path, task.target)
    source = {**source, "task": task.primitive(), "dataset_version": task.dataset_version,
              "target": task.target}
    _verify_schema(source, feature)
    split = pinned_official_splits()[task.task_id].primitive()
    correspondences = verify_index_correspondence(source, split, task)
    if source["row_ids_digest"] != plan["expected_row_identity"]["row_ids_digest"]:
        raise BenchmarkContractError("retrieved source row identity differs from official split population")
    return {
        "schema": VERIFICATION_SCHEMA,
        "status": "VERIFIED_FOR_ADMISSION_REVIEW",
        "dataset_identity": plan["dataset_identity"],
        "retrieval": {
            "source_url": metadata["source_url"], "effective_url": metadata["effective_url"],
            "redirects": metadata["redirects"], "status": metadata["status"],
            "retrieved_at_utc": metadata["retrieved_at_utc"], "tool_versions": metadata["tool_versions"],
            "byte_length": source["byte_length"], "content_sha256": source["content_sha256"],
            "metadata_url": metadata["metadata_url"], "task_url": metadata["task_url"],
            "dataset_metadata_sha256": metadata["dataset_metadata_sha256"],
            "task_metadata_sha256": metadata["task_metadata_sha256"],
        },
        "schema_evidence": {
            "feature_metadata_digest": feature["digest"],
            "source_schema_digest": source["schema_digest"],
            "feature_count": len(source["attributes"]), "target": task.target,
            "target_index": source["target_index"], "target_domain_verified": True,
        },
        "row_identity": {
            "policy": "source_order_zero_based", "row_count": source["row_count"],
            "row_ids_digest": source["row_ids_digest"],
        },
        "official_split": {
            "split_digest": canonical_digest(split), "fold_correspondence_digest": canonical_digest(correspondences),
            "repeat": 0, "fold": 0, "train_count": correspondences[0]["train_count"],
            "test_count": correspondences[0]["test_count"],
        },
        "dataset_content_accessed": True,
        "physical_fit_authority": 0,
        "admission_status": "NOT_ADMITTED",
        "fit_allowed": False,
    }
