"""Deterministic OpenML DEVELOPMENT Data Custody Materializer for Gate 6 Tier C.

Provides strictly bounded, immutable, digest-verified custody materialization
for Tier C development tasks and datasets without executing treatments, fitting
learners, or invoking agents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any, Sequence
import urllib.error
import urllib.parse
import urllib.request

from scipy.io import arff

from .canonical import canonical_digest, to_primitive
from .gate6_datasets import (
    DatasetAccessKind,
    DatasetAccessLedger,
    DatasetAccessReceipt,
    DatasetRoleAssignment,
    DatasetSnapshotManifest,
    DevelopmentNestedSplitManifest,
    TaskManifest,
    validate_development_nested_split_lineage,
    validate_paired_task_split_manifest_agreement,
)
from .gate6_tier_c import (
    TierCNestedSplitPolicy,
    TierCRosterEntry,
    TierCRosterV2,
    get_tier_c_roster_v2,
)
from .gate6_types import (
    ContaminationState,
    DatasetRole,
    require_digest,
    require_identity,
    require_unique,
)
from .lineage import RowSetIdentity
from .preregistration import OrderedRowIdentity
from .sealed_artifact import publish_temp_file_exclusive, require_no_symlink_components

# Resource limits (Section 22)
MAX_PER_TASK_DOWNLOAD_BYTES = 1024 * 1024 * 1024       # 1 GiB
MAX_PER_TASK_PERSISTED_BYTES = 2 * 1024 * 1024 * 1024   # 2 GiB
MAX_CUMULATIVE_PERSISTED_BYTES = 8 * 1024 * 1024 * 1024 # 8 GiB
MIN_FREE_DISK_BYTES = 5 * 1024 * 1024 * 1024            # 5 GiB

OPENML_TASK_URL_TEMPLATE = "https://www.openml.org/api/v1/json/task/{task_id}"
OPENML_DATA_URL_TEMPLATE = "https://www.openml.org/api/v1/json/data/{dataset_id}"
USER_AGENT = "Vixana/6.0 (Automated Custody Materializer; gate6)"
MAX_OPENML_METADATA_BYTES = 4 * 1024 * 1024
ALLOWED_OPENML_HOSTS = frozenset({"openml.org", "www.openml.org"})


def validate_openml_url(url: str) -> str:
    """Accept only direct HTTPS requests to official OpenML hosts."""
    if not isinstance(url, str) or len(url) > 4096:
        raise ValueError("OPENML_URL_FORBIDDEN: malformed URL")
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in ALLOWED_OPENML_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port is not None or parsed.fragment
            or not parsed.path.startswith("/")):
        raise ValueError("OPENML_URL_FORBIDDEN: scheme, host, or URL component")
    return url


class NoOpenMLRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject every redirect, including same-host redirects, before following it."""

    def redirect_request(self, request, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(newurl, code, "OPENML_REDIRECT_FORBIDDEN", headers, fp)


def open_validated_openml_url(url: str, timeout: float):
    validate_openml_url(url)
    opener = urllib.request.build_opener(NoOpenMLRedirectHandler)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return opener.open(request, timeout=timeout)


@dataclass(frozen=True, slots=True)
class CustodyTaskResult:
    """Complete custody manifest and verification evidence for a materialized task."""

    task_id: int
    dataset_id: int
    dataset_name: str
    target_column: str
    class_count: int
    class_vocabulary: tuple[str, ...]
    estimation_procedure: str
    cache_status: str
    downloaded_bytes: int
    persisted_snapshot_bytes: int
    row_count: int
    feature_count: int
    snapshot_manifest: DatasetSnapshotManifest
    task_manifest: TaskManifest
    role_assignment: DatasetRoleAssignment
    split_manifest: DevelopmentNestedSplitManifest
    contamination_state_before: ContaminationState
    contamination_state_after: ContaminationState
    outer_repeat: int
    outer_fold: int
    outer_train_count: int
    outer_evaluation_count: int
    inner_fit_count: int
    inner_validation_count: int
    partition_invariants_passed: bool
    status: str
    error_message: str | None = None
    network_downloaded_bytes: int = 0
    raw_source_persisted_bytes: int = 0
    canonical_snapshot_persisted_bytes: int = 0
    manifest_persisted_bytes: int = 0
    other_custody_persisted_bytes: int = 0
    total_new_persisted_bytes: int = 0


@dataclass(frozen=True, slots=True)
class CustodyBatchResult:
    """Outcome and ledger accounting for a full custody materialization batch."""

    batch_id: str
    authorized_tasks: tuple[int, ...]
    attempted_count: int
    completed_valid_count: int
    controlled_failures_count: int
    task_results: tuple[CustodyTaskResult, ...]
    cumulative_downloaded_bytes: int
    cumulative_persisted_bytes: int
    min_free_disk_observed: int
    classification: str
    ledger: DatasetAccessLedger
    network_downloaded_bytes: int = 0
    raw_source_persisted_bytes: int = 0
    canonical_snapshot_persisted_bytes: int = 0
    manifest_persisted_bytes: int = 0
    ledger_persisted_bytes: int = 0
    other_custody_persisted_bytes: int = 0
    total_new_persisted_bytes: int = 0


class OpenMLDevelopmentCustodyMaterializer:
    """Deterministic OpenML DEVELOPMENT custody materializer.

    Resolves authoritative OpenML task and dataset metadata, streams dataset
    and split artifacts under strict resource caps, canonicalizes immutable
    snapshot and split manifests, validates partition invariants, and appends
    receipts to an append-only access ledger.
    """

    def __init__(
        self,
        output_dir: Path | str,
        *,
        split_policy: TierCNestedSplitPolicy | None = None,
        timeout: int = 30,
        enable_cache: bool = True,
        existing_ledger: DatasetAccessLedger | Sequence[DatasetAccessReceipt] | Path | str | None = None,
        max_per_task_download_bytes: int = MAX_PER_TASK_DOWNLOAD_BYTES,
        max_per_task_persisted_bytes: int = MAX_PER_TASK_PERSISTED_BYTES,
        max_cumulative_persisted_bytes: int = 16 * 1024 * 1024 * 1024,
        min_free_disk_bytes: int = MIN_FREE_DISK_BYTES,
    ) -> None:
        self.output_dir = Path(output_dir).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.split_policy = split_policy or TierCNestedSplitPolicy()
        self.timeout = timeout
        self.enable_cache = enable_cache
        self.max_per_task_download_bytes = max_per_task_download_bytes
        self.max_per_task_persisted_bytes = max_per_task_persisted_bytes
        self.max_cumulative_persisted_bytes = max_cumulative_persisted_bytes
        self.min_free_disk_bytes = min_free_disk_bytes

        if existing_ledger is not None:
            if isinstance(existing_ledger, DatasetAccessLedger):
                self.ledger = DatasetAccessLedger(existing_ledger.receipts)
            elif isinstance(existing_ledger, (Path, str)):
                p = Path(existing_ledger)
                if p.exists():
                    raw_receipts = json.loads(p.read_text(encoding="utf-8"))
                    receipts = [
                        DatasetAccessReceipt(
                            sequence=r["sequence"],
                            task_manifest_digest=r["task_manifest_digest"],
                            role_assignment_digest=r["role_assignment_digest"],
                            access_kind=DatasetAccessKind(r["access_kind"]),
                            requested_artifact_digest=r["requested_artifact_digest"],
                            allowed=r["allowed"],
                            reason_code=r["reason_code"],
                            previous_receipt_digest=r.get("previous_receipt_digest"),
                            schema_version=r.get("schema_version", "vixana.v6.dataset-access-receipt/1.0"),
                        )
                        for r in raw_receipts
                    ]
                    self.ledger = DatasetAccessLedger(receipts)
                else:
                    self.ledger = DatasetAccessLedger()
            else:
                self.ledger = DatasetAccessLedger(existing_ledger)
        else:
            existing_path = self.output_dir / "custody_access_ledger.json"
            if existing_path.exists():
                raw_receipts = json.loads(existing_path.read_text(encoding="utf-8"))
                receipts = [
                    DatasetAccessReceipt(
                        sequence=r["sequence"],
                        task_manifest_digest=r["task_manifest_digest"],
                        role_assignment_digest=r["role_assignment_digest"],
                        access_kind=DatasetAccessKind(r["access_kind"]),
                        requested_artifact_digest=r["requested_artifact_digest"],
                        allowed=r["allowed"],
                        reason_code=r["reason_code"],
                        previous_receipt_digest=r.get("previous_receipt_digest"),
                        schema_version=r.get("schema_version", "vixana.v6.dataset-access-receipt/1.0"),
                    )
                    for r in raw_receipts
                ]
                self.ledger = DatasetAccessLedger(receipts)
            else:
                self.ledger = DatasetAccessLedger()

        self._initial_receipt_count: int = len(self.ledger.receipts)
        self._network_downloaded_bytes: int = 0
        self._raw_source_persisted_bytes: int = 0
        self._canonical_snapshot_persisted_bytes: int = 0
        self._manifest_persisted_bytes: int = 0
        self._other_custody_persisted_bytes: int = 0
        self._ledger_persisted_bytes: int = 0
        self._total_new_persisted_bytes: int = 0
        self._min_free_disk_observed: int = shutil.disk_usage(self.output_dir).free

    @property
    def _cumulative_downloaded_bytes(self) -> int:
        return self._network_downloaded_bytes

    @_cumulative_downloaded_bytes.setter
    def _cumulative_downloaded_bytes(self, val: int) -> None:
        self._network_downloaded_bytes = val

    @property
    def _cumulative_persisted_bytes(self) -> int:
        return self._total_new_persisted_bytes

    @_cumulative_persisted_bytes.setter
    def _cumulative_persisted_bytes(self, val: int) -> None:
        self._total_new_persisted_bytes = val

    def _check_disk_space(self, task_id: int) -> int:
        free_bytes = shutil.disk_usage(self.output_dir).free
        if free_bytes < self._min_free_disk_observed:
            self._min_free_disk_observed = free_bytes
        if free_bytes < self.min_free_disk_bytes:
            raise ValueError(f"CUSTODY_RESOURCE_LIMIT_BLOCKED:{task_id}: insufficient free disk ({free_bytes} < {self.min_free_disk_bytes})")
        return free_bytes

    def fetch_openml_json(self, url: str) -> dict[str, Any]:
        """Fetches JSON from an OpenML API endpoint with verified timeout and headers."""
        validate_openml_url(url)
        try:
            with open_validated_openml_url(url, self.timeout) as resp:
                raw = resp.read(MAX_OPENML_METADATA_BYTES + 1)
                if len(raw) > MAX_OPENML_METADATA_BYTES:
                    raise ValueError("OPENML_METADATA_SIZE_LIMIT")
                parsed = json.loads(raw.decode("utf-8"))
                if not isinstance(parsed, dict):
                    raise ValueError("OPENML_METADATA_NOT_OBJECT")
                return parsed
        except Exception as exc:
            raise RuntimeError(f"Failed to fetch OpenML metadata from {url}: {exc}") from exc

    def resolve_authoritative_task_metadata(self, task_id: int) -> dict[str, Any]:
        """Resolves task details directly from the OpenML task endpoint."""
        url = OPENML_TASK_URL_TEMPLATE.format(task_id=task_id)
        payload = self.fetch_openml_json(url)
        task_data = payload.get("task")
        if not task_data:
            raise ValueError(f"OpenML task {task_id} not found or missing 'task' key")

        task_type = str(task_data.get("task_type", ""))
        if "classification" not in task_type.lower():
            raise ValueError(f"Task {task_id} task_type '{task_type}' is not a classification task")

        dataset_id: int | None = None
        target_feature: str | None = None
        estimation_procedure_name: str = ""
        splits_url: str | None = None

        for inp in task_data.get("input", []):
            name = inp.get("name")
            if name == "source_data":
                ds_info = inp.get("data_set", {})
                dataset_id = int(ds_info["data_set_id"])
                target_feature = str(ds_info["target_feature"])
            elif name == "estimation_procedure":
                est = inp.get("estimation_procedure", {})
                estimation_procedure_name = str(est.get("type", "crossvalidation"))
                splits_url = est.get("data_splits_url")

        if dataset_id is None:
            raise ValueError(f"Task {task_id} does not bind a source dataset ID")
        if not target_feature:
            raise ValueError(f"Task {task_id} does not declare a target feature")
        if not splits_url:
            splits_url = f"https://openml.org/api_splits/get/{task_id}/Task_{task_id}_splits.arff"
        validate_openml_url(splits_url)

        return {
            "task_id": task_id,
            "dataset_id": dataset_id,
            "task_type": task_type,
            "target_feature": target_feature,
            "estimation_procedure": estimation_procedure_name,
            "splits_url": splits_url,
        }

    def resolve_authoritative_dataset_metadata(self, dataset_id: int) -> dict[str, Any]:
        """Resolves dataset description from the OpenML data endpoint."""
        url = OPENML_DATA_URL_TEMPLATE.format(dataset_id=dataset_id)
        payload = self.fetch_openml_json(url)
        desc = payload.get("data_set_description")
        if not desc:
            raise ValueError(f"OpenML dataset {dataset_id} missing description")

        arff_url = desc.get("url")
        if not arff_url:
            raise ValueError(f"OpenML dataset {dataset_id} missing ARFF download url")
        validate_openml_url(arff_url)

        return {
            "dataset_id": dataset_id,
            "name": str(desc.get("name", "")),
            "format": str(desc.get("format", "")).upper(),
            "arff_url": arff_url,
            "md5_checksum": desc.get("md5_checksum"),
        }

    def stream_download(
        self,
        url: str,
        target_path: Path,
        *,
        task_id: int,
        expected_md5: str | None = None,
        max_bytes: int | None = None,
    ) -> tuple[int, str]:
        """Streams a download to target_path with byte counting and md5 verification.

        Returns (downloaded_bytes, sha256_digest).
        """
        ceiling = max_bytes if max_bytes is not None else self.max_per_task_download_bytes
        validate_openml_url(url)
        self._check_disk_space(task_id)
        target_path = Path(target_path).absolute()
        require_no_symlink_components(target_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        require_no_symlink_components(target_path)
        if target_path.exists():
            raise FileExistsError(f"custody target already exists: {target_path}")

        downloaded = 0
        md5_hasher = hashlib.md5()
        sha256_hasher = hashlib.sha256()
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=target_path.parent, prefix=f".{target_path.name}.",
                suffix=".downloading", delete=False,
            ) as out_f:
                tmp_path = Path(out_f.name)
                with open_validated_openml_url(url, self.timeout) as resp:
                    while True:
                        chunk = resp.read(64 * 1024)
                        if not chunk:
                            break
                        downloaded += len(chunk)
                        if downloaded > ceiling:
                            raise ValueError(f"CUSTODY_RESOURCE_LIMIT_BLOCKED:{task_id}: exceeded download cap of {ceiling} bytes")
                        md5_hasher.update(chunk)
                        sha256_hasher.update(chunk)
                        out_f.write(chunk)
                out_f.flush()
                os.fsync(out_f.fileno())

            if expected_md5 and md5_hasher.hexdigest().lower() != expected_md5.lower():
                raise ValueError(
                    f"MD5 mismatch for {url}: expected {expected_md5}, got {md5_hasher.hexdigest()}"
                )

            actual_sha256 = publish_temp_file_exclusive(tmp_path, target_path)
            if actual_sha256 != sha256_hasher.hexdigest():
                raise ValueError("CUSTODY_DOWNLOAD_READBACK_DIGEST_MISMATCH")
            return downloaded, sha256_hasher.hexdigest()
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

    def get_or_download_file(
        self,
        url: str,
        target_path: Path,
        *,
        task_id: int,
        expected_md5: str | None = None,
    ) -> tuple[int, str, str, int]:
        """Retrieves an artifact from cache if valid, or streams a new download.

        Returns (bytes_count, sha256_digest, cache_status, network_downloaded_bytes).
        """
        validate_openml_url(url)
        require_no_symlink_components(Path(target_path))
        if self.enable_cache and target_path.exists():
            data = target_path.read_bytes()
            if expected_md5:
                actual_md5 = hashlib.md5(data).hexdigest()
                if actual_md5.lower() == expected_md5.lower():
                    sha256 = hashlib.sha256(data).hexdigest()
                    return len(data), sha256, "CACHE_HIT", 0
                raise ValueError(f"CUSTODY_CACHE_DIGEST_MISMATCH:{task_id}")
            else:
                sha256 = hashlib.sha256(data).hexdigest()
                return len(data), sha256, "CACHE_HIT", 0

        n_bytes, sha256 = self.stream_download(
            url, target_path, task_id=task_id, expected_md5=expected_md5
        )
        return n_bytes, sha256, "CACHE_MISS", n_bytes

    def parse_arff_data(
        self, arff_path: Path, target_feature: str
    ) -> tuple[int, list[str], list[str], tuple[str, ...], tuple[str, ...], str]:
        """Safely parses dataset ARFF using scipy.io.arff.

        Returns (row_count, feature_names, class_vocabulary, target_values, feature_identities, schema_digest).
        """
        content = arff_path.read_text(encoding="utf-8", errors="replace")
        data, meta = arff.loadarff(io.StringIO(content))

        all_names = meta.names()
        if target_feature not in all_names:
            raise ValueError(f"Target column '{target_feature}' not found in ARFF columns: {all_names}")

        feature_identities = [name for name in all_names if name != target_feature]
        row_count = len(data)
        if row_count <= 0:
            raise ValueError("Dataset has 0 rows")

        raw_target = data[target_feature]
        target_values = tuple(
            val.decode("utf-8") if isinstance(val, bytes) else str(val)
            for val in raw_target
        )
        unique_classes = sorted(set(target_values))
        if len(unique_classes) != 2:
            raise ValueError(
                f"Task dataset target '{target_feature}' has {len(unique_classes)} classes ({unique_classes}); binary classification required"
            )

        schema_digest = canonical_digest({
            "feature_identities": tuple(feature_identities),
            "target_column": target_feature,
            "feature_types": tuple((col, str(meta[col])) for col in feature_identities),
            "class_vocabulary": tuple(unique_classes),
        })

        return row_count, feature_identities, unique_classes, target_values, schema_digest

    def parse_splits_arff(
        self,
        splits_path: Path,
        *,
        outer_repeat: int = 0,
        outer_fold: int = 0,
    ) -> tuple[tuple[int, ...], tuple[int, ...]]:
        """Parses OpenML splits ARFF and extracts rows for (repeat, fold)."""
        lines = splits_path.read_text(encoding="utf-8", errors="replace").splitlines()
        train_rids: list[int] = []
        test_rids: list[int] = []

        data_started = False
        for line in lines:
            line = line.strip()
            if not line or line.startswith("%"):
                continue
            if line.startswith("@"):
                if line.lower() == "@data":
                    data_started = True
                continue
            if not data_started:
                continue

            parts = line.split(",")
            if len(parts) >= 4:
                stype = parts[0].strip().upper()
                rowid = int(parts[1])
                rep = int(parts[2])
                fold = int(parts[3])
                if rep == outer_repeat and fold == outer_fold:
                    if stype == "TRAIN":
                        train_rids.append(rowid)
                    elif stype == "TEST":
                        test_rids.append(rowid)

        if not train_rids or not test_rids:
            raise ValueError(f"OpenML split repeat={outer_repeat} fold={outer_fold} empty or missing in {splits_path}")

        return tuple(train_rids), tuple(test_rids)

    def materialize_task(self, roster_entry: TierCRosterEntry) -> CustodyTaskResult:
        """Materializes one task and its dataset into verified immutable custody manifests."""
        task_id = roster_entry.task_id
        expected_dataset_id = roster_entry.dataset_id

        # 1. Authoritative task metadata
        task_meta = self.resolve_authoritative_task_metadata(task_id)
        if task_meta["dataset_id"] != expected_dataset_id:
            raise ValueError(
                f"FROZEN_ROSTER_TASK_IDENTITY_MISMATCH:{task_id}: "
                f"expected dataset {expected_dataset_id}, authoritative OpenML task binds {task_meta['dataset_id']}"
            )
        target_feature = task_meta["target_feature"]

        # 2. Authoritative dataset metadata
        ds_meta = self.resolve_authoritative_dataset_metadata(expected_dataset_id)
        task_dir = self.output_dir / f"task_{task_id}"
        task_dir.mkdir(parents=True, exist_ok=True)

        # 3. Stream dataset ARFF
        arff_path = task_dir / f"dataset_{expected_dataset_id}.arff"
        ds_res = self.get_or_download_file(
            ds_meta["arff_url"],
            arff_path,
            task_id=task_id,
            expected_md5=ds_meta.get("md5_checksum"),
        )
        if len(ds_res) == 4:
            ds_bytes, ds_content_digest, ds_cache_status, ds_network_bytes = ds_res
        else:
            ds_bytes, ds_content_digest, ds_cache_status = ds_res
            ds_network_bytes = ds_bytes if ds_cache_status == "CACHE_MISS" else 0

        if ds_bytes > self.max_per_task_persisted_bytes:
            raise ValueError(f"CUSTODY_RESOURCE_LIMIT_BLOCKED:{task_id}: persisted dataset bytes exceed {self.max_per_task_persisted_bytes}")

        # 4. Stream splits ARFF
        splits_path = task_dir / f"splits_task_{task_id}.arff"
        splits_res = self.get_or_download_file(
            task_meta["splits_url"],
            splits_path,
            task_id=task_id,
        )
        if len(splits_res) == 4:
            splits_bytes, _, splits_cache_status, splits_network_bytes = splits_res
        else:
            splits_bytes, _, splits_cache_status = splits_res
            splits_network_bytes = splits_bytes if splits_cache_status == "CACHE_MISS" else 0

        overall_cache_status = "CACHE_HIT" if (ds_cache_status == "CACHE_HIT" and splits_cache_status == "CACHE_HIT") else "CACHE_MISS"
        task_network_bytes = ds_network_bytes + splits_network_bytes

        # 5. Parse dataset and verify binary class
        (
            row_count,
            feature_identities,
            unique_classes,
            target_values,
            schema_digest,
        ) = self.parse_arff_data(arff_path, target_feature)

        if row_count != roster_entry.row_count:
            raise ValueError(
                f"Task {task_id} row count mismatch: roster={roster_entry.row_count}, actual={row_count}"
            )

        # 6. Parse outer split
        outer_train_rids, outer_eval_rids = self.parse_splits_arff(
            splits_path,
            outer_repeat=self.split_policy.outer_repeat,
            outer_fold=self.split_policy.outer_fold,
        )

        s_train = set(outer_train_rids)
        s_eval = set(outer_eval_rids)
        if not s_train.isdisjoint(s_eval):
            raise ValueError(f"Task {task_id}: outer train and evaluation partitions overlap")
        if len(s_train) + len(s_eval) != row_count:
            raise ValueError(
                f"Task {task_id}: outer split rows ({len(s_train)} + {len(s_eval)}) != total rows ({row_count})"
            )
        if s_train.union(s_eval) != set(range(row_count)):
            raise ValueError(f"Task {task_id}: outer split does not cover full range 0..{row_count-1}")

        # String row IDs
        all_row_ids = tuple(str(i) for i in range(row_count))
        outer_train_row_ids = tuple(str(r) for r in outer_train_rids)
        outer_eval_row_ids = tuple(str(r) for r in outer_eval_rids)

        unordered_row_membership_digest = RowSetIdentity.from_rows(all_row_ids).digest
        ordered_row_digest = OrderedRowIdentity(all_row_ids).digest

        # 7. DatasetSnapshotManifest
        snapshot_id = f"openml_snapshot_{expected_dataset_id}_v1"
        snapshot_manifest = DatasetSnapshotManifest(
            dataset_id=str(expected_dataset_id),
            snapshot_id=snapshot_id,
            dataset_family_id=roster_entry.task_family_id,
            content_digest=ds_content_digest,
            schema_digest=schema_digest,
            unordered_row_membership_digest=unordered_row_membership_digest,
            ordered_row_digest=ordered_row_digest,
            feature_identities=tuple(feature_identities),
            target_bearing_columns=(target_feature,),
            row_count=row_count,
            feature_count=len(feature_identities),
            source_provenance=f"https://openml.org/d/{expected_dataset_id}",
            privacy_classification="PUBLIC",
            parent_snapshot_ids=(),
        )

        # 8. TaskManifest
        task_manifest = TaskManifest(
            task_id=f"openml_task_{task_id}",
            task_version="1.0.0",
            snapshot_id=snapshot_manifest.snapshot_id,
            snapshot_digest=snapshot_manifest.digest,
            target_identity=target_feature,
            task_type="binary classification",
            class_vocabulary=tuple(unique_classes),
            eligible_metrics=("log_loss", "roc_auc"),
            population_policy_digest=canonical_digest({"policy": "OPENML_DEFAULT_POPULATION_V1", "task_id": task_id}),
            grouping_policy_digest=canonical_digest({"policy": "INDEPENDENT_ROWS_V1"}),
            preprocessing_boundary_digest=canonical_digest({"policy": "NO_LEAKAGE_STRICT_PREPROCESSING_V1"}),
        )

        # 9. DatasetRoleAssignment
        contamination_before = ContaminationState.PRISTINE
        contamination_after = ContaminationState.DEVELOPMENT_EXPOSED
        role_assignment = DatasetRoleAssignment(
            assignment_id=f"role_assign_openml_task_{task_id}_v1",
            task_manifest_digest=task_manifest.digest,
            snapshot_digest=snapshot_manifest.digest,
            dataset_family_id=snapshot_manifest.dataset_family_id,
            role=DatasetRole.DEVELOPMENT,
            contamination_state=contamination_after,
            permitted_tiers=("TIER_A", "TIER_B", "TIER_C"),
            permitted_claims=("DEVELOPMENT_FEATURE_SEARCH",),
            forbidden_downstream_uses=("LOCKED_EVALUATION", "PROSPECTIVE_EVALUATION"),
            sequence=0,
        )

        # 10. Inner Split computation
        outer_train_rows = [
            (str(rid), str(target_values[rid]))
            for rid in outer_train_rids
        ]
        inner_fit_ids, inner_val_ids = self.split_policy.compute_inner_split(task_id, outer_train_rows)

        # Check partition invariants
        s_fit = set(inner_fit_ids)
        s_val = set(inner_val_ids)
        s_outer_eval = set(outer_eval_row_ids)
        s_outer_train = set(outer_train_row_ids)

        inv_train_eval_disjoint = s_outer_train.isdisjoint(s_outer_eval)
        inv_inner_fit_val_disjoint = s_fit.isdisjoint(s_val)
        inv_inner_partitions_equal_outer_train = (s_fit.union(s_val) == s_outer_train)
        inv_outer_eval_isolated = s_outer_eval.isdisjoint(s_fit) and s_outer_eval.isdisjoint(s_val)
        partition_invariants_passed = (
            inv_train_eval_disjoint
            and inv_inner_fit_val_disjoint
            and inv_inner_partitions_equal_outer_train
            and inv_outer_eval_isolated
        )

        if not partition_invariants_passed:
            raise ValueError(f"Task {task_id}: partition invariants verification failed")

        outer_train_ordered_digest = canonical_digest({"rows": outer_train_row_ids})
        outer_eval_ordered_digest = canonical_digest({"rows": outer_eval_row_ids})
        inner_fit_ordered_digest = canonical_digest({"rows": inner_fit_ids})
        inner_val_ordered_digest = canonical_digest({"rows": inner_val_ids})

        lineage_digest = self.split_policy.compute_lineage_digest(
            task_id=task_id,
            outer_train_digest=outer_train_ordered_digest,
            outer_eval_digest=outer_eval_ordered_digest,
            inner_fit_digest=inner_fit_ordered_digest,
            inner_val_digest=inner_val_ordered_digest,
        )

        # 11. DevelopmentNestedSplitManifest
        split_manifest = DevelopmentNestedSplitManifest(
            split_id=f"nested_split_openml_task_{task_id}_r0f0",
            task_manifest_digest=task_manifest.digest,
            snapshot_manifest_digest=snapshot_manifest.digest,
            dataset_role_assignment_digest=role_assignment.digest,
            role=DatasetRole.DEVELOPMENT,
            openml_task_id=task_id,
            estimation_procedure=task_meta["estimation_procedure"],
            outer_policy_id=self.split_policy.outer_policy_id,
            outer_policy_version=self.split_policy.policy_version,
            outer_repeat=self.split_policy.outer_repeat,
            outer_fold=self.split_policy.outer_fold,
            inner_policy_id=self.split_policy.inner_policy_id,
            inner_policy_version=self.split_policy.policy_version,
            inner_seed=self.split_policy.inner_seed,
            stable_hash_algorithm=self.split_policy.stable_hash_algorithm,
            outer_train_ordered_rows_digest=outer_train_ordered_digest,
            outer_train_row_count=len(outer_train_row_ids),
            outer_evaluation_ordered_rows_digest=outer_eval_ordered_digest,
            outer_evaluation_row_count=len(outer_eval_row_ids),
            inner_fit_ordered_rows_digest=inner_fit_ordered_digest,
            inner_fit_row_count=len(inner_fit_ids),
            inner_search_validation_ordered_rows_digest=inner_val_ordered_digest,
            inner_search_validation_row_count=len(inner_val_ids),
            lineage_digest=lineage_digest,
            outer_train_row_ids=outer_train_row_ids,
            outer_evaluation_row_ids=outer_eval_row_ids,
            inner_fit_row_ids=inner_fit_ids,
            inner_search_validation_row_ids=inner_val_ids,
        )

        validate_development_nested_split_lineage(
            manifest=split_manifest,
            task_manifest=task_manifest,
            snapshot_manifest=snapshot_manifest,
            role_assignment=role_assignment,
        )

        # 12. Record custody access in append-only ledger
        self.ledger.record(
            task_manifest_digest=task_manifest.digest,
            role_assignment_digest=role_assignment.digest,
            access_kind=DatasetAccessKind.DEVELOPMENT,
            requested_artifact_digest=snapshot_manifest.digest,
            allowed=True,
            reason_code="CUSTODY_MATERIALIZATION_DEVELOPMENT",
        )

        # 13. Persist manifest files
        manifests_dir = task_dir / "manifests"
        manifests_dir.mkdir(parents=True, exist_ok=True)
        snap_p = manifests_dir / "snapshot_manifest.json"
        task_p = manifests_dir / "task_manifest.json"
        role_p = manifests_dir / "role_assignment.json"
        split_p = manifests_dir / "split_manifest.json"

        snap_p.write_text(
            json.dumps(to_primitive(snapshot_manifest), indent=2), encoding="utf-8"
        )
        task_p.write_text(
            json.dumps(to_primitive(task_manifest), indent=2), encoding="utf-8"
        )
        role_p.write_text(
            json.dumps(to_primitive(role_assignment), indent=2), encoding="utf-8"
        )
        split_p.write_text(
            json.dumps(to_primitive(split_manifest), indent=2), encoding="utf-8"
        )

        manifest_bytes = (
            snap_p.stat().st_size
            + task_p.stat().st_size
            + role_p.stat().st_size
            + split_p.stat().st_size
        )
        canonical_snapshot_bytes = ds_bytes
        other_custody_bytes = splits_bytes
        raw_source_persisted_bytes = 0
        total_new_persisted_task_bytes = (
            raw_source_persisted_bytes
            + canonical_snapshot_bytes
            + manifest_bytes
            + other_custody_bytes
        )

        if total_new_persisted_task_bytes > self.max_per_task_persisted_bytes:
            raise ValueError(
                f"CUSTODY_RESOURCE_LIMIT_BLOCKED:{task_id}: total task persisted bytes ({total_new_persisted_task_bytes}) exceed ceiling ({self.max_per_task_persisted_bytes})"
            )

        self._network_downloaded_bytes += task_network_bytes
        self._canonical_snapshot_persisted_bytes += canonical_snapshot_bytes
        self._manifest_persisted_bytes += manifest_bytes
        self._other_custody_persisted_bytes += other_custody_bytes
        self._total_new_persisted_bytes += total_new_persisted_task_bytes

        if self._total_new_persisted_bytes > self.max_cumulative_persisted_bytes:
            raise ValueError(
                f"CUSTODY_RESOURCE_LIMIT_BLOCKED:{task_id}: cumulative storage limit exceeded ({self._total_new_persisted_bytes} > {self.max_cumulative_persisted_bytes})"
            )

        self._check_disk_space(task_id)

        return CustodyTaskResult(
            task_id=task_id,
            dataset_id=expected_dataset_id,
            dataset_name=ds_meta["name"],
            target_column=target_feature,
            class_count=len(unique_classes),
            class_vocabulary=tuple(unique_classes),
            estimation_procedure=task_meta["estimation_procedure"],
            cache_status=overall_cache_status,
            downloaded_bytes=task_network_bytes,
            persisted_snapshot_bytes=canonical_snapshot_bytes,
            row_count=row_count,
            feature_count=len(feature_identities),
            snapshot_manifest=snapshot_manifest,
            task_manifest=task_manifest,
            role_assignment=role_assignment,
            split_manifest=split_manifest,
            contamination_state_before=contamination_before,
            contamination_state_after=contamination_after,
            outer_repeat=self.split_policy.outer_repeat,
            outer_fold=self.split_policy.outer_fold,
            outer_train_count=len(outer_train_row_ids),
            outer_evaluation_count=len(outer_eval_row_ids),
            inner_fit_count=len(inner_fit_ids),
            inner_validation_count=len(inner_val_ids),
            partition_invariants_passed=partition_invariants_passed,
            status="CUSTODY_MATERIALIZED_VALID",
            error_message=None,
            network_downloaded_bytes=task_network_bytes,
            raw_source_persisted_bytes=raw_source_persisted_bytes,
            canonical_snapshot_persisted_bytes=canonical_snapshot_bytes,
            manifest_persisted_bytes=manifest_bytes,
            other_custody_persisted_bytes=other_custody_bytes,
            total_new_persisted_bytes=total_new_persisted_task_bytes,
        )

    def materialize_batch(
        self,
        task_ids: Sequence[int],
        *,
        roster: TierCRosterV2 | None = None,
        batch_id: str = "TIER_C_CUSTODY_BATCH_01_V1",
    ) -> CustodyBatchResult:
        """Sequentially materializes a batch of tasks."""
        roster = roster or get_tier_c_roster_v2()
        roster_entries = {e.task_id: e for e in roster.entries}

        task_results: list[CustodyTaskResult] = []
        attempted = 0
        completed = 0
        controlled_failures = 0

        for tid in task_ids:
            attempted += 1
            entry = roster_entries.get(tid)
            if entry is None:
                raise ValueError(f"Task {tid} not found in frozen roster")

            try:
                result = self.materialize_task(entry)
                task_results.append(result)
                completed += 1
            except Exception as exc:
                controlled_failures += 1
                # Fail closed; continue independent custody tasks if allowed
                task_results.append(
                    CustodyTaskResult(
                        task_id=tid,
                        dataset_id=entry.dataset_id,
                        dataset_name=entry.task_name,
                        target_column=entry.target_column,
                        class_count=entry.classes_count,
                        class_vocabulary=(),
                        estimation_procedure="",
                        cache_status="ERROR",
                        downloaded_bytes=0,
                        persisted_snapshot_bytes=0,
                        row_count=entry.row_count,
                        feature_count=entry.feature_count,
                        snapshot_manifest=None,  # type: ignore[arg-type]
                        task_manifest=None,      # type: ignore[arg-type]
                        role_assignment=None,    # type: ignore[arg-type]
                        split_manifest=None,     # type: ignore[arg-type]
                        contamination_state_before=ContaminationState.PRISTINE,
                        contamination_state_after=ContaminationState.PRISTINE,
                        outer_repeat=0,
                        outer_fold=0,
                        outer_train_count=0,
                        outer_evaluation_count=0,
                        inner_fit_count=0,
                        inner_validation_count=0,
                        partition_invariants_passed=False,
                        status="FAILED_CLOSED",
                        error_message=str(exc),
                    )
                )

        # Persist ledger receipts
        ledger_path = self.output_dir / "custody_access_ledger.json"
        ledger_data = [to_primitive(r) for r in self.ledger.receipts]
        ledger_path.write_text(json.dumps(ledger_data, indent=2), encoding="utf-8")
        ledger_bytes = ledger_path.stat().st_size
        self._ledger_persisted_bytes = ledger_bytes

        # Persist summary
        summary_path = self.output_dir / "batch_summary.json"
        summary_data = []
        for res in task_results:
            summary_data.append({
                "task_id": res.task_id,
                "dataset_id": res.dataset_id,
                "dataset_name": res.dataset_name,
                "target_column": res.target_column,
                "class_count": res.class_count,
                "class_vocabulary": list(res.class_vocabulary),
                "estimation_procedure": res.estimation_procedure,
                "cache_status": res.cache_status,
                "downloaded_bytes": res.downloaded_bytes,
                "persisted_snapshot_bytes": res.persisted_snapshot_bytes,
                "network_downloaded_bytes": res.network_downloaded_bytes,
                "raw_source_persisted_bytes": res.raw_source_persisted_bytes,
                "canonical_snapshot_persisted_bytes": res.canonical_snapshot_persisted_bytes,
                "manifest_persisted_bytes": res.manifest_persisted_bytes,
                "other_custody_persisted_bytes": res.other_custody_persisted_bytes,
                "total_new_persisted_bytes": res.total_new_persisted_bytes,
                "row_count": res.row_count,
                "feature_count": res.feature_count,
                "snapshot_manifest_digest": res.snapshot_manifest.digest if res.snapshot_manifest else None,
                "task_manifest_digest": res.task_manifest.digest if res.task_manifest else None,
                "role_assignment_digest": res.role_assignment.digest if res.role_assignment else None,
                "split_manifest_digest": res.split_manifest.digest if res.split_manifest else None,
                "outer_train_ordered_rows_digest": res.split_manifest.outer_train_ordered_rows_digest if res.split_manifest else None,
                "outer_evaluation_ordered_rows_digest": res.split_manifest.outer_evaluation_ordered_rows_digest if res.split_manifest else None,
                "inner_fit_ordered_rows_digest": res.split_manifest.inner_fit_ordered_rows_digest if res.split_manifest else None,
                "inner_search_validation_ordered_rows_digest": res.split_manifest.inner_search_validation_ordered_rows_digest if res.split_manifest else None,
                "contamination_before": res.contamination_state_before.value if hasattr(res.contamination_state_before, "value") else str(res.contamination_state_before),
                "contamination_after": res.contamination_state_after.value if hasattr(res.contamination_state_after, "value") else str(res.contamination_state_after),
                "outer_repeat": res.outer_repeat,
                "outer_fold": res.outer_fold,
                "outer_train_count": res.outer_train_count,
                "outer_evaluation_count": res.outer_evaluation_count,
                "inner_fit_count": res.inner_fit_count,
                "inner_validation_count": res.inner_validation_count,
                "partition_invariants_passed": res.partition_invariants_passed,
                "status": res.status,
                "error_message": res.error_message,
            })
        summary_path.write_text(json.dumps(summary_data, indent=2), encoding="utf-8")
        summary_bytes = summary_path.stat().st_size
        self._other_custody_persisted_bytes += summary_bytes

        self._total_new_persisted_bytes += (ledger_bytes + summary_bytes)
        if self._total_new_persisted_bytes > self.max_cumulative_persisted_bytes:
            raise ValueError(f"CUSTODY_RESOURCE_LIMIT_BLOCKED: cumulative storage limit exceeded ({self._total_new_persisted_bytes} > {self.max_cumulative_persisted_bytes})")

        if completed == len(task_ids):
            if "BATCH_04" in batch_id or "BATCH04" in batch_id:
                classification = "TIER_C_CUSTODY_BATCH04_COMPLETE_VALID"
            elif "BATCH_03" in batch_id or "BATCH03" in batch_id:
                classification = "TIER_C_CUSTODY_BATCH03_COMPLETE_VALID"
            elif "BATCH_02" in batch_id or "BATCH02" in batch_id:
                classification = "TIER_C_CUSTODY_BATCH02_COMPLETE_VALID"
            elif "BATCH_01" in batch_id or "BATCH01" in batch_id:
                classification = "TIER_C_CUSTODY_BATCH01_COMPLETE_VALID"
            else:
                classification = f"{batch_id}_COMPLETE_VALID"
        elif completed > 0:
            classification = "PARTIAL_VALID_CUSTODY_BATCH"
        else:
            classification = "CUSTODY_INTEGRITY_BLOCKED"

        return CustodyBatchResult(
            batch_id=batch_id,
            authorized_tasks=tuple(task_ids),
            attempted_count=attempted,
            completed_valid_count=completed,
            controlled_failures_count=controlled_failures,
            task_results=tuple(task_results),
            cumulative_downloaded_bytes=self._network_downloaded_bytes,
            cumulative_persisted_bytes=self._total_new_persisted_bytes,
            min_free_disk_observed=self._min_free_disk_observed,
            classification=classification,
            ledger=self.ledger,
            network_downloaded_bytes=self._network_downloaded_bytes,
            raw_source_persisted_bytes=self._raw_source_persisted_bytes,
            canonical_snapshot_persisted_bytes=self._canonical_snapshot_persisted_bytes,
            manifest_persisted_bytes=self._manifest_persisted_bytes,
            ledger_persisted_bytes=self._ledger_persisted_bytes,
            other_custody_persisted_bytes=self._other_custody_persisted_bytes,
            total_new_persisted_bytes=self._total_new_persisted_bytes,
        )
