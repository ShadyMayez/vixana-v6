"""Side-effect-free preflight for a future frozen N58 successor experiment.

This module cannot start a run. It binds a frozen specification, a separate
prospective authorization, exact preparation artifacts, and current host
readiness before returning an operational approval.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tempfile
from collections import Counter
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from .agent_transport import ModelRuntimeIdentity
from .canonical import canonical_digest
from .feature_identity import build_feature_identity_map
from .gate4_policies import FeatureGrammarPolicy
from .gate6_datasets import DevelopmentNestedSplitManifest
from .gate6_resources import ResourceExecutionPolicy
from .materialization import DatasetExecutionMaterializationManifest
from .materialization_parity import MaterializationParityAttestation, require_materialization_parity
from .runtime_source_identity import build_runtime_source_manifest
from .sealed_artifact import require_no_symlink_components
from .successor_execution_contract import (
    DEVELOPMENT_FIXTURE, FINAL_INVENTORY, FINAL_PROJECTION, FROZEN_SPEC,
    PROSPECTIVE_AUTHORITY, QUALIFICATION_TEST_FIXTURE, ROSTER_DIGEST, ROSTER_ID,
    SUCCESSOR_INVENTORY_SCHEMA, SUCCESSOR_SPEC_SCHEMA_V3,
    SUCCESSOR_AUTHORITY_SCHEMA_V2, parse_successor_authority, parse_successor_spec,
)
from .successor_request_slots import build_request_slots, validate_request_slots
from .successor_runtime_readiness import PRODUCTION_RECEIPT, verify_model_runtime_readiness
from .successor_isolation import verify_isolation_readiness
from .tier_c_campaign import get_qwen_tokenizer_identity
from .gate6_tier_c import TierCNestedSplitPolicy


SUCCESSOR_OUTPUT_NAMESPACE = "backend/outputs/successor_runs"
_PREPARATION = "backend/outputs/successor_preparation"
_ROSTER_PATH = "backend/outputs/protocol/tier_c_binary_logloss_p2_roster_v1.json"
FROZEN_SPLIT_MANIFEST_LIMIT_BYTES = 64 * 1024 * 1024
_FROZEN_SPLIT_SCHEMA = "vixana.v6.development-nested-split-manifest/1.0"
_SPLIT_ROW_LISTS = (
    ("outer_train_row_ids", "outer_train_row_count", "outer_train_ordered_rows_digest"),
    ("outer_evaluation_row_ids", "outer_evaluation_row_count", "outer_evaluation_ordered_rows_digest"),
    ("inner_fit_row_ids", "inner_fit_row_count", "inner_fit_ordered_rows_digest"),
    ("inner_search_validation_row_ids", "inner_search_validation_row_count", "inner_search_validation_ordered_rows_digest"),
)


@dataclass(frozen=True, slots=True)
class SuccessorPreflightApproval:
    specification_digest: str
    authorization_digest: str
    runtime_source_identity: str
    inventory_digest: str
    context_projection_digest: str
    model_identity_digest: str
    treatment_identity_digest: str
    isolation_policy_schema: str
    isolation_readiness_digest: str
    isolation_boot_id: str | None
    output_namespace: Path
    parity_attested_tasks: int


class SuccessorRunner:
    """Only validates; a future run-start must revalidate the approval."""

    def __init__(self, repo_root: Path, *, development_test_mode: bool = False) -> None:
        self.repo_root = Path(repo_root).resolve(strict=True)
        if development_test_mode and not self.repo_root.is_relative_to(Path(tempfile.gettempdir()).resolve()):
            raise ValueError("development fixture mode requires a temporary test root")
        self.development_test_mode = development_test_mode
        self.specification_root = self.repo_root / _PREPARATION / "specifications"
        self.authorization_root = self.repo_root / _PREPARATION / "authorizations"
        self.preparation_root = self.repo_root / _PREPARATION
        self.parity_root = self.preparation_root / "parity_attestations"
        self.output_root = self.repo_root / SUCCESSOR_OUTPUT_NAMESPACE

    @staticmethod
    def _confined_file(path: Path, root: Path) -> Path:
        candidate = Path(path)
        if ".." in candidate.parts:
            raise ValueError("successor preflight path traversal forbidden")
        absolute = candidate.absolute()
        require_no_symlink_components(absolute)
        if not absolute.is_relative_to(root) or not absolute.is_file():
            raise ValueError("successor preflight input missing or outside trusted root")
        resolved = absolute.resolve(strict=True)
        if not resolved.is_relative_to(root.resolve(strict=True)):
            raise ValueError("successor preflight input escapes trusted root")
        return resolved

    def _relative_file(self, value: object, root: Path) -> Path:
        if type(value) is not str or not value or Path(value).is_absolute():
            raise ValueError("artifact reference must be a repository-relative path")
        return self._confined_file(self.repo_root / value, root)

    @staticmethod
    def _file_sha256(path: Path) -> str:
        sha = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                sha.update(block)
        return sha.hexdigest()

    @staticmethod
    def _strict_json(data: bytes) -> Any:
        def unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError(f"duplicate JSON key: {key}")
                result[key] = value
            return result

        def reject_constant(value: str) -> None:
            raise ValueError(f"non-finite JSON constant: {value}")

        return json.loads(data, object_pairs_hook=unique_pairs, parse_constant=reject_constant)

    def _read_json(self, path: Path, *, limit: int = 8 * 1024 * 1024) -> tuple[dict[str, Any], str]:
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("successor structured artifact exceeds size limit")
        try:
            payload = self._strict_json(raw)
        except (RecursionError, UnicodeError) as exc:
            raise ValueError("successor structured artifact exceeds JSON complexity limit") from exc
        if type(payload) is not dict:
            raise ValueError("successor structured artifact must be an object")
        return payload, hashlib.sha256(raw).hexdigest()

    def _read_reference(
        self, reference: dict[str, Any], *, root: Path, limit: int = 8 * 1024 * 1024,
    ) -> dict[str, Any]:
        path = self._relative_file(reference["path"], root)
        payload, raw_sha = self._read_json(path, limit=limit)
        embedded = payload.get("canonical_digest")
        canonical = canonical_digest({key: value for key, value in payload.items() if key != "canonical_digest"})
        if (embedded is not None and embedded != canonical) or raw_sha != reference["raw_sha256"] or canonical != reference["canonical_digest"]:
            raise ValueError("successor artifact raw or canonical digest mismatch")
        if payload.get("schema_version") != reference["schema_version"]:
            raise ValueError("successor artifact schema mismatch")
        return payload

    def _read_frozen_split_manifest(
        self, *, path_value: str, expected_digest: str, task_id: int,
        dataset_id: int, snapshot: dict[str, Any], task_manifest: dict[str, Any],
        role_assignment: dict[str, Any],
    ) -> dict[str, Any]:
        """Read a roster-bound custody split under its own fixed parser bound.

        The frozen roster supplies only a canonical digest, not a raw file SHA.
        Path, file type, and size are checked before JSON parsing; the canonical
        identity and all split structure are checked before returning the data.
        """
        custody_root = self.repo_root / "backend/outputs/custody"
        path = self._relative_file(path_value, custody_root)
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_size > FROZEN_SPLIT_MANIFEST_LIMIT_BYTES:
            raise ValueError("frozen split manifest missing, unsafe, or exceeds split size limit")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        descriptor = os.open(path, flags)
        try:
            opened = os.fstat(descriptor)
            if (not stat.S_ISREG(opened.st_mode)
                    or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)
                    or opened.st_size > FROZEN_SPLIT_MANIFEST_LIMIT_BYTES):
                raise ValueError("frozen split manifest changed or exceeds split size limit")
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                raw = stream.read(FROZEN_SPLIT_MANIFEST_LIMIT_BYTES + 1)
            after = os.fstat(descriptor)
            if (len(raw) > FROZEN_SPLIT_MANIFEST_LIMIT_BYTES
                    or len(raw) != opened.st_size
                    or (opened.st_size, opened.st_mtime_ns) != (after.st_size, after.st_mtime_ns)):
                raise ValueError("frozen split manifest changed or exceeds split size limit")
        finally:
            os.close(descriptor)
        try:
            payload = self._strict_json(raw)
        except (RecursionError, UnicodeError) as exc:
            raise ValueError("frozen split manifest exceeds JSON complexity limit") from exc
        if type(payload) is not dict or set(payload) != {field.name for field in fields(DevelopmentNestedSplitManifest)}:
            raise ValueError("frozen split manifest schema fields invalid")
        if payload.get("schema_version") != _FROZEN_SPLIT_SCHEMA:
            raise ValueError("frozen split manifest schema invalid")
        if (type(task_id) is not int or task_id <= 0
                or type(dataset_id) is not int or dataset_id <= 0
                or type(expected_digest) is not str or len(expected_digest) != 64):
            raise ValueError("frozen split manifest expected identity invalid")
        if (snapshot.get("schema_version") != "vixana.v6.dataset-snapshot/1.0"
                or task_manifest.get("schema_version") != "vixana.v6.task-manifest/1.0"
                or role_assignment.get("schema_version") != "vixana.v6.dataset-role/1.0"
                or role_assignment.get("role") != "DEVELOPMENT"
                or snapshot.get("dataset_id") != str(dataset_id)
                or task_manifest.get("task_id") != f"openml_task_{task_id}"):
            raise ValueError("frozen split manifest parent identity invalid")
        snapshot_digest = canonical_digest(snapshot)
        task_digest = canonical_digest(task_manifest)
        role_digest = canonical_digest(role_assignment)
        if (task_manifest.get("snapshot_id") != snapshot.get("snapshot_id")
                or task_manifest.get("snapshot_digest") != snapshot_digest
                or role_assignment.get("task_manifest_digest") != task_digest
                or role_assignment.get("snapshot_digest") != snapshot_digest
                or payload.get("task_manifest_digest") != task_digest
                or payload.get("snapshot_manifest_digest") != snapshot_digest
                or payload.get("dataset_role_assignment_digest") != role_digest
                or type(payload.get("openml_task_id")) is not int
                or payload["openml_task_id"] != task_id
                or payload.get("role") != "DEVELOPMENT"):
            raise ValueError("frozen split manifest lineage or task identity mismatch")
        row_count = snapshot.get("row_count")
        if type(row_count) is not int or row_count <= 0:
            raise ValueError("frozen split manifest dataset row count invalid")
        policy = TierCNestedSplitPolicy()
        for field_name, expected in (
            ("split_id", f"nested_split_openml_task_{task_id}_r0f0"),
            ("outer_policy_id", policy.outer_policy_id),
            ("outer_policy_version", policy.policy_version),
            ("outer_repeat", policy.outer_repeat),
            ("outer_fold", policy.outer_fold),
            ("inner_policy_id", policy.inner_policy_id),
            ("inner_policy_version", policy.policy_version),
            ("inner_seed", policy.inner_seed),
            ("stable_hash_algorithm", policy.stable_hash_algorithm),
        ):
            if type(payload.get(field_name)) is not type(expected) or payload[field_name] != expected:
                raise ValueError(f"frozen split manifest {field_name} mismatch")
        for field_name in ("estimation_procedure", "lineage_digest"):
            value = payload.get(field_name)
            if type(value) is not str or not value.isascii() or not 0 < len(value) <= 128:
                raise ValueError(f"frozen split manifest {field_name} invalid")

        sets: dict[str, set[str]] = {}
        digests: dict[str, str] = {}
        for list_name, count_name, digest_name in _SPLIT_ROW_LISTS:
            count = payload.get(count_name)
            values = payload.get(list_name)
            if (type(count) is not int or not 0 < count <= row_count
                    or type(values) is not list or len(values) != count):
                raise ValueError(f"frozen split manifest {list_name} count invalid")
            maximum_digits = len(str(row_count - 1))
            for value in values:
                if (type(value) is not str or not 0 < len(value) <= maximum_digits
                        or not value.isascii() or not value.isdigit()
                        or (len(value) > 1 and value[0] == "0")
                        or int(value) >= row_count):
                    raise ValueError(f"frozen split manifest {list_name} row ID invalid")
            unique = set(values)
            if len(unique) != count:
                raise ValueError(f"frozen split manifest {list_name} duplicates row IDs")
            sets[list_name] = unique
            ordered_digest = canonical_digest({"rows": values})
            if payload.get(digest_name) != ordered_digest:
                raise ValueError(f"frozen split manifest {list_name} ordered digest mismatch")
            digests[list_name] = ordered_digest
        outer_train = sets["outer_train_row_ids"]
        outer_eval = sets["outer_evaluation_row_ids"]
        inner_fit = sets["inner_fit_row_ids"]
        inner_val = sets["inner_search_validation_row_ids"]
        if (len(outer_train) + len(outer_eval) != row_count
                or not outer_train.isdisjoint(outer_eval)
                or not inner_fit.isdisjoint(inner_val)
                or inner_fit | inner_val != outer_train):
            raise ValueError("frozen split manifest partition structure invalid")
        lineage = policy.compute_lineage_digest(
            task_id, digests["outer_train_row_ids"], digests["outer_evaluation_row_ids"],
            digests["inner_fit_row_ids"], digests["inner_search_validation_row_ids"],
        )
        if payload.get("lineage_digest") != lineage or canonical_digest(payload) != expected_digest:
            raise ValueError("frozen split manifest canonical identity mismatch")
        return payload

    def _verify_roster(self, spec: dict[str, Any]) -> tuple[tuple[int, ...], dict[int, dict[str, Any]]]:
        path = self._relative_file(_ROSTER_PATH, self.repo_root / "backend/outputs/protocol")
        roster, _ = self._read_json(path)
        order = tuple(roster["ordered_task_ids"])
        if (canonical_digest(roster) != ROSTER_DIGEST
                or roster.get("roster_id") != ROSTER_ID
                or roster.get("task_count") != 58
                or order != tuple(spec["roster_order"])):
            raise ValueError("frozen successor roster identity or order mismatch")
        entries = {entry["openml_task_id"]: entry for entry in roster["entries"]}
        if len(entries) != 58 or set(entries) != set(order):
            raise ValueError("frozen successor roster entries mismatch")
        return order, entries

    def _verify_inventory(
        self, spec: dict[str, Any], inventory: dict[str, Any],
        projection_tasks: dict[int, dict[str, Any]], order: tuple[int, ...],
        roster_entries: dict[int, dict[str, Any]],
    ) -> None:
        expected_class = (
            FINAL_INVENTORY if spec["task_role"] in ("LOCKED_EVALUATION", "PRE_REGISTRATION_QUALIFICATION")
            else DEVELOPMENT_FIXTURE
        )
        if set(inventory) != {
            "schema_version", "artifact_classification", "roster_id", "roster_digest",
            "roster_task_count", "roster_order", "runtime_source_identity",
            "runtime_identity_manifest_digest", "materializer", "feature_identity_schema",
            "context_projection_digest", "tasks",
        }:
            raise ValueError("inventory V2 unknown or missing fields")
        if (inventory.get("schema_version") != SUCCESSOR_INVENTORY_SCHEMA
                or inventory.get("artifact_classification") != expected_class):
            raise ValueError("inventory V2 classification or schema mismatch")
        if (inventory.get("roster_id") != ROSTER_ID
                or inventory.get("roster_digest") != ROSTER_DIGEST
                or inventory.get("roster_task_count") != 58
                or inventory.get("roster_order") != list(order)
                or inventory.get("runtime_source_identity") != spec["runtime_source_identity"]
                or inventory.get("runtime_identity_manifest_digest") != spec["runtime_identity_manifest_digest"]
                or inventory.get("materializer") != spec["materializer"]
                or inventory.get("feature_identity_schema") != spec["feature_identity_schema"]
                or inventory.get("context_projection_digest") != spec["context_projection"]["canonical_digest"]):
            raise ValueError("inventory V2 roster, runtime, materializer, or projection binding mismatch")
        tasks = inventory.get("tasks")
        if type(tasks) is not list or len(tasks) != 58 or [t.get("task_id") for t in tasks if type(t) is dict] != list(order):
            raise ValueError("inventory V2 requires exact N58 task order")
        for task in tasks:
            if type(task) is not dict or set(task) != {
                "task_id", "dataset_id", "source_snapshot_path", "source_snapshot_digest",
                "source_arff_path", "source_arff_sha256", "task_manifest_path",
                "task_manifest_digest", "split_manifest_path", "split_manifest_digest",
                "feature_identity_mapping_digest", "materialization_manifest_path",
                "materialization_manifest_digest", "arrow_artifact_path",
                "arrow_artifact_sha256", "parity_attestation_path",
                "parity_attestation_digest", "row_count", "feature_count",
                "validation_result",
            }:
                raise ValueError("inventory V2 task schema mismatch")
            task_id = task["task_id"]
            if spec["task_role"] in ("LOCKED_EVALUATION", "PRE_REGISTRATION_QUALIFICATION"):
                frozen = roster_entries[task_id]
                if (
                    task["dataset_id"] != frozen["openml_dataset_id"]
                    or task["source_snapshot_digest"] != frozen["snapshot_manifest_digest"]
                    or task["source_snapshot_path"] != frozen["snapshot_manifest_path"]
                    or task["source_arff_sha256"] != frozen["physical_dataset_content_digest"]
                    or task["source_arff_path"] != frozen["physical_dataset_artifact"]
                    or task["task_manifest_digest"] != frozen["task_manifest_digest"]
                    or task["task_manifest_path"] != frozen["task_manifest_path"]
                    or task["split_manifest_digest"] != frozen["development_nested_split_manifest_digest"]
                    or task["split_manifest_path"] != frozen["development_nested_split_manifest_path"]
                ):
                    raise ValueError(f"task {task_id} differs from frozen roster source identity")
            projection_task = projection_tasks[task_id]
            if (type(task["dataset_id"]) is not int or task["dataset_id"] <= 0
                    or type(task["row_count"]) is not int or task["row_count"] <= 0
                    or type(task["feature_count"]) is not int or task["feature_count"] <= 0
                    or task["validation_result"] != "EXACT_EQUALITY"):
                raise ValueError("inventory V2 task metadata invalid")
            if (projection_task.get("dataset_id") != task["dataset_id"]
                    or projection_task.get("source_sha256") != task["source_arff_sha256"]
                    or projection_task.get("task_manifest_digest") != task["task_manifest_digest"]
                    or projection_task.get("feature_identity_mapping_digest") != task["feature_identity_mapping_digest"]
                    or projection_task.get("materialization_manifest_digest") != task["materialization_manifest_digest"]):
                raise ValueError("projection and inventory task identity mismatch")
            custody = self.repo_root / "backend/outputs/custody"
            source_payloads: dict[str, dict[str, Any]] = {}
            for path_key, digest_key in (
                ("source_snapshot_path", "source_snapshot_digest"),
                ("task_manifest_path", "task_manifest_digest"),
            ):
                payload, _ = self._read_json(self._relative_file(task[path_key], custody))
                if canonical_digest(payload) != task[digest_key]:
                    raise ValueError(f"task {task_id} {digest_key} mismatch")
                source_payloads[path_key] = payload
            if spec["task_role"] in ("LOCKED_EVALUATION", "PRE_REGISTRATION_QUALIFICATION") and not self.development_test_mode:
                if ("dataset_role_assignment_path" not in frozen
                        or "dataset_role_assignment_digest" not in frozen):
                    raise ValueError("test fixture cannot enter scientific preflight")
                role_path = self._relative_file(frozen["dataset_role_assignment_path"], custody)
                role_assignment, _ = self._read_json(role_path)
                if canonical_digest(role_assignment) != frozen["dataset_role_assignment_digest"]:
                    raise ValueError(f"task {task_id} frozen role assignment digest mismatch")
                self._read_frozen_split_manifest(
                    path_value=task["split_manifest_path"],
                    expected_digest=task["split_manifest_digest"],
                    task_id=task_id,
                    dataset_id=task["dataset_id"],
                    snapshot=source_payloads["source_snapshot_path"],
                    task_manifest=source_payloads["task_manifest_path"],
                    role_assignment=role_assignment,
                )
            else:
                payload, _ = self._read_json(self._relative_file(task["split_manifest_path"], custody))
                if canonical_digest(payload) != task["split_manifest_digest"]:
                    raise ValueError(f"task {task_id} split_manifest_digest mismatch")
            source_path = self._relative_file(task["source_arff_path"], custody)
            if self._file_sha256(source_path) != task["source_arff_sha256"]:
                raise ValueError(f"task {task_id} source ARFF digest mismatch")
            manifest_path = self._relative_file(task["materialization_manifest_path"], self.preparation_root)
            manifest = DatasetExecutionMaterializationManifest.load(manifest_path)
            if (spec["task_role"] == "LOCKED_EVALUATION"
                    and manifest.parity_verification_result.get("status") in {
                        DEVELOPMENT_FIXTURE, QUALIFICATION_TEST_FIXTURE,
                    }):
                raise ValueError("test fixture cannot enter scientific preflight")
            if (manifest.digest() != task["materialization_manifest_digest"]
                    or manifest.source_dataset_snapshot_manifest_digest != task["source_snapshot_digest"]
                    or manifest.source_physical_dataset_sha256 != task["source_arff_sha256"]
                    or manifest.task_manifest_digest != task["task_manifest_digest"]
                    or manifest.row_count != task["row_count"]
                    or manifest.column_count != task["feature_count"]
                    or manifest.materializer_implementation_identity != spec["materializer"]["identity"]
                    or manifest.materializer_version != spec["materializer"]["version"]
                    or manifest.materializer_source_digest != spec["materializer"]["source_sha256"]):
                raise ValueError(f"task {task_id} materialization identity mismatch")
            arrow = self._relative_file(task["arrow_artifact_path"], self.preparation_root)
            if (str(arrow) != str(Path(manifest.derived_artifact_path).resolve(strict=True))
                    or self._file_sha256(arrow) != task["arrow_artifact_sha256"]
                    or manifest.derived_artifact_digest != task["arrow_artifact_sha256"]):
                raise ValueError(f"task {task_id} Arrow identity mismatch")
            feature_map = build_feature_identity_map(
                task_id=task_id,
                scientific_source_digest=manifest.source_physical_dataset_sha256,
                task_manifest_digest=manifest.task_manifest_digest,
                raw_feature_names=manifest.exact_ordered_feature_names,
                storage_feature_names=manifest.clean_feature_names,
                target_name=manifest.target_column,
            )
            if feature_map.digest != task["feature_identity_mapping_digest"]:
                raise ValueError(f"task {task_id} feature mapping mismatch")
            parity_path = self._relative_file(task["parity_attestation_path"], self.parity_root)
            parity_raw, _ = self._read_json(parity_path, limit=1024 * 1024)
            if canonical_digest(parity_raw) != task["parity_attestation_digest"]:
                raise ValueError(f"task {task_id} parity attestation digest mismatch")
            parity = MaterializationParityAttestation(**parity_raw)
            if (spec["task_role"] == "LOCKED_EVALUATION"
                    and parity.parity_checker_identity in {
                        "development-test-checker", "qualification-test-checker",
                    }):
                raise ValueError("test fixture parity cannot enter scientific preflight")
            if (parity.task_id != task_id or parity.parity_result != "EXACT_EQUALITY"
                    or parity.source_arff_sha256 != task["source_arff_sha256"]
                    or parity.materialization_manifest_digest != task["materialization_manifest_digest"]
                    or parity.arrow_sha256 != task["arrow_artifact_sha256"]
                    or parity.split_manifest_digest != task["split_manifest_digest"]
                    or parity.dataset_snapshot_digest != task["source_snapshot_digest"]):
                raise ValueError(f"task {task_id} parity attestation binding mismatch")
            if spec["task_role"] == "LOCKED_EVALUATION":
                require_materialization_parity(manifest, parity, task["split_manifest_digest"])

    def _check_inventory_input_sizes(
        self, inventory: dict[str, Any], max_input_bytes: int,
    ) -> int:
        """Reject oversized sealed inputs before hashing or allocating a run."""
        tasks = inventory.get("tasks")
        if type(tasks) is not list or len(tasks) != 58:
            raise ValueError("inventory V2 requires exact N58 task order")
        largest = 0
        for task in tasks:
            if type(task) is not dict or type(task.get("task_id")) is not int:
                raise ValueError("invalid inventory task")
            arrow = self._relative_file(task.get("arrow_artifact_path"), self.preparation_root)
            size = arrow.stat().st_size
            if size > max_input_bytes:
                raise ValueError(f"INPUT_MATERIALIZATION_SIZE_EXCEEDED: task {task['task_id']}")
            largest = max(largest, size)
        return largest

    def _verify_projection(
        self, spec: dict[str, Any], projection: dict[str, Any], order: tuple[int, ...],
    ) -> dict[int, dict[str, Any]]:
        expected_class = (
            FINAL_PROJECTION if spec["task_role"] in ("LOCKED_EVALUATION", "PRE_REGISTRATION_QUALIFICATION")
            else DEVELOPMENT_FIXTURE
        )
        if set(projection) != {
            "schema_version", "artifact_classification", "roster_id", "roster_digest",
            "task_count", "tokenizer_identity", "prompt_builder_schema",
            "prompt_builder_source_sha256", "feature_identity_schema",
            "feature_program_grammar_identity", "token_budget", "tasks",
        }:
            raise ValueError("context projection unknown or missing fields")
        if projection.get("artifact_classification") != expected_class:
            raise ValueError("context projection classification mismatch")
        if (projection.get("roster_id") != ROSTER_ID
                or projection.get("roster_digest") != ROSTER_DIGEST
                or projection.get("task_count") != 58
                or projection.get("tokenizer_identity") != spec["tokenizer"]["identity"]
                or projection.get("prompt_builder_schema") != spec["prompt_builder"]["schema_version"]
                or projection.get("prompt_builder_source_sha256") != spec["prompt_builder"]["source_sha256s"]
                or projection.get("feature_identity_schema") != spec["feature_identity_schema"]
                or projection.get("feature_program_grammar_identity") != spec["feature_program_grammar"]["identity"]
                or projection.get("token_budget") != spec["context_budget_tokens"]):
            raise ValueError("context projection roster, tokenizer, builder, grammar, or budget mismatch")
        tasks = projection.get("tasks")
        if type(tasks) is not list or len(tasks) != 58 or [t.get("task_id") for t in tasks if type(t) is dict] != list(order):
            raise ValueError("context projection requires exact N58 task routing")
        for task in tasks:
            if type(task) is not dict or set(task) != {
                "task_id", "dataset_id", "source_sha256", "task_manifest_digest",
                "feature_identity_mapping_digest", "materialization_manifest_digest",
                "prompt_payload_sha256", "prompt_utf8_bytes", "prompt_tokens", "routing",
            } or task.get("routing") not in {
                "MODEL_ADMISSIBLE", "FALLBACK_MODEL_CONTEXT_BUDGET",
            }:
                raise ValueError("context projection task routing invalid")
            for field in (
                "source_sha256", "task_manifest_digest", "prompt_payload_sha256",
                "feature_identity_mapping_digest", "materialization_manifest_digest",
            ):
                value = task.get(field)
                if type(value) is not str or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
                    raise ValueError("context projection task identity missing")
            if type(task["prompt_utf8_bytes"]) is not int or task["prompt_utf8_bytes"] <= 0:
                raise ValueError("context projection prompt byte count invalid")
            if type(task.get("prompt_tokens")) is not int or task["prompt_tokens"] < 0:
                raise ValueError("context projection task token count invalid")
            if (task["prompt_tokens"] <= spec["context_budget_tokens"]) != (task["routing"] == "MODEL_ADMISSIBLE"):
                raise ValueError("context projection routing differs from token budget")
        if sum(t["routing"] == "MODEL_ADMISSIBLE" for t in tasks) != 37:
            raise ValueError("successor routing change requires scientific review")
        return {task["task_id"]: task for task in tasks}

    @staticmethod
    def _verify_authority(
        spec: dict[str, Any], spec_digest: str, authorization: dict[str, Any],
        inventory: dict[str, Any], projection_tasks: dict[int, dict[str, Any]] | None = None,
    ) -> None:
        expected_class = PROSPECTIVE_AUTHORITY if spec["task_role"] == "LOCKED_EVALUATION" else DEVELOPMENT_FIXTURE
        if authorization["artifact_classification"] != expected_class:
            raise ValueError("authority classification mismatch")
        for left, right in (
            ("experiment_id", "experiment_id"),
            ("experiment_version", "experiment_version"),
            ("roster_id", "roster_id"),
            ("roster_digest", "roster_digest"),
            ("runtime_source_identity", "runtime_source_identity"),
            ("treatment_identity_digest", "treatment_identity_digest"),
        ):
            if authorization[left] != spec[right]:
                raise ValueError(f"authority {left} differs from frozen specification")
        if (authorization["experiment_specification_digest"] != spec_digest
                or authorization["resource_policy_digest"] != spec["worker"]["resource_policy_digest"]
                or authorization["task_ids"] != spec["roster_order"]):
            raise ValueError("authority spec, resource, or roster binding mismatch")
        counts = Counter(fit["task_id"] for fit in authorization["planned_fits"])
        if set(counts) != set(spec["roster_order"]) or any(
            count > spec["fit_attempt_max_per_task"] for count in counts.values()
        ):
            raise ValueError("authority fit coordinates exceed or omit frozen task scope")
        inventory_tasks = {task["task_id"]: task for task in inventory["tasks"]}
        for fit in authorization["planned_fits"]:
            item = inventory_tasks[fit["task_id"]]
            if (fit["task_manifest_digest"] != item["task_manifest_digest"]
                    or fit["split_manifest_digest"] != item["split_manifest_digest"]):
                raise ValueError("authority planned fit source or split identity mismatch")
        for name in ("logical_request_max", "physical_send_max", "repair_request_max"):
            if authorization[name] > spec["arm3_budget"][name]:
                raise ValueError(f"authority {name} exceeds frozen specification")
        if spec["schema_version"] == SUCCESSOR_SPEC_SCHEMA_V3:
            if authorization["schema_version"] != SUCCESSOR_AUTHORITY_SCHEMA_V2:
                raise ValueError("exact successor request authority v2 required")
            if projection_tasks is None:
                raise ValueError("exact request authority requires context projection")
            if any(authorization[name] != spec["arm3_budget"][name] for name in (
                "logical_request_max", "physical_send_max", "repair_request_max",
            )):
                raise ValueError("exact request ceilings must match frozen budget")
            admissible = [task_id for task_id in spec["roster_order"]
                          if projection_tasks[task_id]["routing"] == "MODEL_ADMISSIBLE"]
            expected = build_request_slots(
                spec_digest, spec["experiment_id"], spec["roster_order"], admissible,
                spec["arm3_budget"]["logical_request_max"],
            )
            validate_request_slots({
                "logical": authorization["planned_logical_model_requests"],
                "physical": authorization["planned_physical_model_sends"],
                "repair": authorization["repair_request_slots"],
            }, spec_digest, spec["experiment_id"], spec["roster_order"],
                admissible, spec["arm3_budget"]["logical_request_max"])
            if len(expected["physical"]) != len(expected["logical"]):
                raise ValueError("physical send slot budget mismatch")

    def preflight(
        self,
        *,
        specification_path: Path | None,
        expected_specification_digest: str,
        authorization_path: Path | None = None,
        expected_authorization_digest: str | None = None,
        resource_policy: ResourceExecutionPolicy | None = None,
        model_runtime_identity: ModelRuntimeIdentity | None = None,
        model_runtime_readiness_path: Path | None = None,
        isolation_readiness_path: Path | None = None,
        expected_isolation_readiness_digest: str | None = None,
    ) -> SuccessorPreflightApproval:
        if specification_path is None:
            raise ValueError("SEALED_SUCCESSOR_SPECIFICATION_REQUIRED")
        spec_path = self._confined_file(specification_path, self.specification_root)
        spec_raw, _ = self._read_json(spec_path, limit=1024 * 1024)
        if canonical_digest(spec_raw) != expected_specification_digest:
            raise ValueError("successor specification digest mismatch")
        if any("v4" in str(spec_raw.get(key, "")).lower() or "n65" in str(spec_raw.get(key, "")).lower()
               for key in ("experiment_id", "run_namespace_id")):
            raise ValueError("closed historical experiment namespace forbidden")
        spec = parse_successor_spec(spec_raw)
        if spec["experiment_id"] == "TIER_C_ARM3_VS_ARM2_SUPERIORITY_V4":
            raise ValueError("closed historical experiment forbidden")
        if spec["task_role"] == "DEVELOPMENT_TEST" and not self.development_test_mode:
            raise ValueError("development fixture cannot enter production successor preflight")
        order, roster_entries = self._verify_roster(spec)
        runtime = build_runtime_source_manifest(self.repo_root)
        if runtime["canonical_digest"] != spec["runtime_source_identity"]:
            raise ValueError("successor runtime source identity mismatch")
        source_hashes = {entry["path"]: entry["raw_sha256"] for entry in runtime["files"]}
        for path, expected in spec["prompt_builder"]["source_sha256s"].items():
            if source_hashes.get(path) != expected:
                raise ValueError("prompt builder source differs from frozen specification")
        if source_hashes.get("backend/automl/v6/materialization.py") != spec["materializer"]["source_sha256"]:
            raise ValueError("materializer source differs from frozen specification")
        if source_hashes.get("backend/automl/v6/successor_isolation.py") != spec["isolation"]["policy_source_sha256"]:
            raise ValueError("isolation policy source differs from frozen specification")
        if get_qwen_tokenizer_identity() != spec["tokenizer"]["identity"]:
            raise ValueError("tokenizer runtime identity differs from frozen specification")
        if FeatureGrammarPolicy().digest != spec["feature_program_grammar"]["identity"]:
            raise ValueError("feature-program grammar differs from frozen specification")
        if authorization_path is None or expected_authorization_digest is None:
            raise ValueError("separate prospective successor authorization required")
        auth_path = self._confined_file(authorization_path, self.authorization_root)
        authority_raw, _ = self._read_json(auth_path, limit=1024 * 1024)
        if canonical_digest(authority_raw) != expected_authorization_digest:
            raise ValueError("successor authorization digest mismatch")
        authority = parse_successor_authority(authority_raw)
        if resource_policy is None or resource_policy.digest != spec["worker"]["resource_policy_digest"]:
            raise ValueError("resource policy identity mismatch")
        if (resource_policy.per_attempt_wall_seconds != spec["worker"]["watchdog_timeout_seconds"]
                or resource_policy.memory_threshold_bytes != spec["worker"]["memory_ceiling_bytes"]
                or resource_policy.max_input_materialization_bytes != spec["worker"]["input_materialization_ceiling_bytes"]
                or resource_policy.max_control_bundle_bytes != spec["worker"]["control_bundle_ceiling_bytes"]
                or resource_policy.max_cache_bytes != spec["worker"]["worker_residual_ceiling_bytes"]
                or resource_policy.max_artifact_bytes != spec["worker"]["model_artifact_ceiling_bytes"]
                or [list(pair) for pair in resource_policy.thread_environment] != spec["worker"]["thread_environment"]):
            raise ValueError("resource policy limits differ from frozen specification")
        inventory = self._read_reference(
            spec["materialization_inventory"], root=self.preparation_root, limit=32 * 1024 * 1024,
        )
        largest_input = self._check_inventory_input_sizes(
            inventory, resource_policy.max_input_materialization_bytes,
        )
        required_free = (
            largest_input + resource_policy.max_cache_bytes
            + resource_policy.max_artifact_bytes
        )
        for filesystem_root in (self.preparation_root, self.output_root.parent):
            if shutil.disk_usage(filesystem_root).free < required_free:
                raise ValueError("INSUFFICIENT_DISK_SPACE_FOR_SEALED_INPUT_WORKSPACE")
        projection = self._read_reference(
            spec["context_projection"], root=self.preparation_root,
        )
        projection_tasks = self._verify_projection(spec, projection, order)
        self._verify_inventory(spec, inventory, projection_tasks, order, roster_entries)
        self._verify_authority(spec, expected_specification_digest, authority, inventory, projection_tasks)
        model = spec["model"]
        if (model_runtime_identity is None or not model_runtime_identity.is_evidence_ready
                or model_runtime_identity.model_name != model["name"]
                or model_runtime_identity.model_digest != model["digest"]
                or model_runtime_identity.generation_config_digest != model["generation_config_digest"]
                or model_runtime_identity.tokenizer_identity != model["runtime_tokenizer_identity"]
                or model_runtime_identity.num_ctx != model["generation_options"]["num_ctx"]
                or model_runtime_identity.seed != model["generation_options"]["seed"]):
            raise ValueError("model runtime identity or frozen generation options mismatch")
        if spec["schema_version"] == SUCCESSOR_SPEC_SCHEMA_V3:
            receipt_path = model_runtime_readiness_path or PRODUCTION_RECEIPT
            verify_model_runtime_readiness(
                receipt_path, spec, development_test_mode=self.development_test_mode,
            )
        if isolation_readiness_path is None or expected_isolation_readiness_digest is None:
            raise ValueError("ISOLATION_PREFLIGHT_REQUIRED_BEFORE_SCIENTIFIC_RUN")
        readiness_path = self._confined_file(
            isolation_readiness_path, self.preparation_root / "isolation_readiness",
        )
        readiness = verify_isolation_readiness(
            readiness_path, expected_isolation_readiness_digest, repeat_probe=True,
        )
        if (readiness.policy_schema != spec["isolation"]["policy_schema"]
                or readiness.policy_source_sha256 != spec["isolation"]["policy_source_sha256"]
                or readiness.primitive_identity["primitive_type"] != spec["isolation"]["primitive_type"]):
            raise ValueError("isolation readiness differs from frozen policy requirement")
        generation = spec["output_namespace_policy"]["generation"]
        output_namespace = self.output_root / f"{spec['experiment_id']}_g{generation}"
        require_no_symlink_components(output_namespace)
        if output_namespace.exists():
            raise FileExistsError("successor output namespace already exists")
        return SuccessorPreflightApproval(
            specification_digest=expected_specification_digest,
            authorization_digest=expected_authorization_digest,
            runtime_source_identity=runtime["canonical_digest"],
            inventory_digest=spec["materialization_inventory"]["canonical_digest"],
            context_projection_digest=spec["context_projection"]["canonical_digest"],
            model_identity_digest=model_runtime_identity.digest,
            treatment_identity_digest=spec["treatment_identity_digest"],
            isolation_policy_schema=readiness.policy_schema,
            isolation_readiness_digest=readiness.digest,
            isolation_boot_id=readiness.host_identity.get("boot_id"),
            output_namespace=output_namespace,
            parity_attested_tasks=58,
        )

    def require_fresh_approval(
        self, approval: SuccessorPreflightApproval, **preflight_inputs: Any,
    ) -> None:
        """A future run-start must call this before allocating its namespace."""
        if type(approval) is not SuccessorPreflightApproval:
            raise TypeError("scientific preflight approval required")
        if self.preflight(**preflight_inputs) != approval:
            raise ValueError("successor preflight approval is stale")

    def model_sender_for_task(
        self, approval: SuccessorPreflightApproval, *, task_id: int,
        preflight_inputs: dict[str, Any], development_test_url: str | None = None,
    ):
        """Create a sender after run-start consumed a freshly checked approval.

        Run-start must call require_fresh_approval before allocating the
        output namespace. This method checks the sealed inputs again and
        rechecks model readiness before each physical send.
        """
        from .model_send_ledger import DurableModelSender

        if type(approval) is not SuccessorPreflightApproval:
            raise TypeError("scientific preflight approval required")
        require_no_symlink_components(approval.output_namespace)
        if (not approval.output_namespace.is_dir()
                or approval.output_namespace.parent != self.output_root):
            raise ValueError("approved successor output namespace is not allocated")
        authorization_path = preflight_inputs.get("authorization_path")
        if authorization_path is None:
            raise ValueError("successor authorization missing")
        auth_path = self._confined_file(authorization_path, self.authorization_root)
        authority_raw, _ = self._read_json(auth_path, limit=1024 * 1024)
        authority = parse_successor_authority(authority_raw)
        if (authority["schema_version"] != SUCCESSOR_AUTHORITY_SCHEMA_V2
                or canonical_digest(authority_raw) != approval.authorization_digest):
            raise ValueError("exact successor request authority changed")
        slots = {
            "logical": [row for row in authority["planned_logical_model_requests"]
                        if row["task_id"] == task_id],
            "physical": [row for row in authority["planned_physical_model_sends"]
                         if row["task_id"] == task_id],
            "repair": authority["repair_request_slots"],
        }
        if len(slots["logical"]) != 6 or len(slots["physical"]) != 6 or slots["repair"]:
            raise ValueError("task lacks exact model send authority")
        if development_test_url is not None and not self.development_test_mode:
            raise ValueError("production model endpoint cannot be changed")
        url = development_test_url or "http://127.0.0.1:11434/api/generate"
        spec_path = self._confined_file(preflight_inputs["specification_path"], self.specification_root)
        spec_raw, _ = self._read_json(spec_path, limit=1024 * 1024)
        spec = parse_successor_spec(spec_raw)
        if (spec["schema_version"] != SUCCESSOR_SPEC_SCHEMA_V3
                or canonical_digest(spec_raw) != approval.specification_digest
                or spec["treatment_identity_digest"] != approval.treatment_identity_digest
                or approval.output_namespace.name != f"{spec['experiment_id']}_g{spec['output_namespace_policy']['generation']}"):
            raise ValueError("exact model sender requires successor spec v3")
        receipt_path = preflight_inputs.get("model_runtime_readiness_path") or PRODUCTION_RECEIPT
        return DurableModelSender(
            approval.output_namespace / f"task_{task_id}" / "model_send_ledger",
            url=url, trusted_root=approval.output_namespace, request_slots=slots,
            pre_send_check=lambda: verify_model_runtime_readiness(
                receipt_path, spec, development_test_mode=self.development_test_mode,
            ),
        )
