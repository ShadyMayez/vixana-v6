"""Closed synthetic Ridge request constructed only from a successful Science bridge.

No method here fits, predicts, or gives production admission. The serializer writes
the genuine worker's existing file contract into a caller-supplied private directory.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.modeling_programs import ModelingProgram
from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.contracts import (
    BridgeExecutionResult, BridgeStatus, FROZEN_CANDIDATE_ID, FROZEN_RECIPE_ID,
)
from scripts.successor_preparation.science_r5_1_runtime_sentinel_remediation1.sentinel_guard import RuntimeSentinelGuard
from scripts.successor_preparation.science_r5_1_worker_attestation1 import (
    build_synthetic_attestation_request, validate_attestation_envelope,
)


HANDOFF_SCHEMA = "vixana.v6.science.guarded-ridge-smoke-handoff/1"
MAX_SYNTHETIC_ROWS = 128
MAX_FEATURES = 8
MAX_REQUEST_BYTES = 65536
_PREPARED_REQUESTS: dict[int, tuple[dict[str, Any], str]] = {}


def _digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _finite_matrix(value: Any, rows: int, columns: int, label: str) -> None:
    if type(value) is not list or len(value) != rows:
        raise ValueError(f"{label} row count mismatch")
    for row in value:
        if type(row) is not list or len(row) != columns:
            raise ValueError(f"{label} feature count mismatch")
        if any(type(cell) not in (int, float) or not math.isfinite(cell) for cell in row):
            raise ValueError(f"{label} contains a non-finite or non-numeric cell")


def _finite_targets(value: Any, rows: int, label: str) -> None:
    if type(value) is not list or len(value) != rows:
        raise ValueError(f"{label} target count mismatch")
    if any(type(cell) not in (int, float) or not math.isfinite(cell) for cell in value):
        raise ValueError(f"{label} contains a non-finite or non-numeric target")


def validate_guarded_ridge_request(request: Any) -> None:
    """Validate every serialized value again inside the sandbox before file writes."""
    fields = {
        "schema_version", "candidate_id", "recipe_id", "profile_digest", "program",
        "attestation", "target_column", "feature_names", "train_matrix", "val_matrix",
        "train_targets", "val_targets", "train_row_digests", "val_row_digests",
        "train_table_sha256", "val_table_sha256", "train_matrix_sha256", "val_matrix_sha256",
        "synthetic_only",
    }
    if type(request) is not dict or set(request) != fields:
        raise ValueError("guarded Ridge request has an open or incomplete schema")
    try:
        encoded = json.dumps(request, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("guarded Ridge request is not finite JSON") from exc
    if len(encoded) > MAX_REQUEST_BYTES:
        raise ValueError("guarded Ridge request exceeds the 64 KiB ceiling")
    if (request["schema_version"] != HANDOFF_SCHEMA or request["synthetic_only"] is not True
            or request["candidate_id"] != FROZEN_CANDIDATE_ID or request["recipe_id"] != FROZEN_RECIPE_ID):
        raise ValueError("unauthorized candidate, recipe, or data scope")
    validate_attestation_envelope(request["attestation"])
    attestation = request["attestation"]
    if (request["program"] != attestation["program"]
            or request["profile_digest"] != attestation["profile_digest"]
            or request["train_table_sha256"] != attestation["train_table_sha256"]
            or request["val_table_sha256"] != attestation["val_table_sha256"]):
        raise ValueError("guarded Ridge request differs from the verified bridge envelope")
    program = request["program"]
    if type(program) is not dict or program.get("task_type") != "REGRESSION":
        raise ValueError("only typed regression ModelingProgram is allowed")
    checked_program = ModelingProgram(
        program_id=program["program_id"], learner_id=program["learner_id"],
        preprocessing_program_digest=program["preprocessing_program_digest"],
        hyperparameters=program["hyperparameters"], seed=program["seed"],
        task_type=TaskType.REGRESSION, metric_contract=program["metric_contract"],
        resource_contract_version=program["resource_contract_version"],
        schema_version=program["schema_version"],
    )
    if (checked_program.to_dict() != program or checked_program.learner_id != "ridge_regression"
            or checked_program.hyperparameters != {"alpha": 1.0, "solver": "auto"}
            or checked_program.seed != 42 or checked_program.metric_contract != "rmse"):
        raise ValueError("ModelingProgram does not match the frozen Ridge candidate")
    names = request["feature_names"]
    if (type(names) is not list or not 0 < len(names) <= MAX_FEATURES
            or any(type(name) is not str or not name or len(name) > 80 for name in names)
            or len(set(names)) != len(names)):
        raise ValueError("invalid guarded feature schema")
    if type(request["target_column"]) is not str or request["target_column"] in names:
        raise ValueError("target column is missing or leaked into features")
    train_rows, val_rows = len(request["train_matrix"]), len(request["val_matrix"])
    if not 1 <= train_rows < MAX_SYNTHETIC_ROWS or not 1 <= val_rows or train_rows + val_rows > MAX_SYNTHETIC_ROWS:
        raise ValueError("synthetic row ceiling exceeded")
    if (attestation["train_view"]["rows"] != train_rows
            or attestation["val_view"]["rows"] != val_rows
            or attestation["train_view"]["feature_names"] != names
            or attestation["val_view"]["feature_names"] != names):
        raise ValueError("feature matrix dimensions differ from guarded views")
    _finite_matrix(request["train_matrix"], train_rows, len(names), "training")
    _finite_matrix(request["val_matrix"], val_rows, len(names), "validation")
    _finite_targets(request["train_targets"], train_rows, "training")
    _finite_targets(request["val_targets"], val_rows, "validation")
    if (_digest(request["train_matrix"]) != request["train_matrix_sha256"]
            or _digest(request["val_matrix"]) != request["val_matrix_sha256"]):
        raise ValueError("guarded feature matrix digest mismatch")
    train_ids, val_ids = request["train_row_digests"], request["val_row_digests"]
    if (type(train_ids) is not list or type(val_ids) is not list
            or len(train_ids) != train_rows or len(val_ids) != val_rows
            or any(type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest)
                   for digest in train_ids + val_ids)
            or len(set(train_ids + val_ids)) != train_rows + val_rows):
        raise ValueError("training and validation rows are not disjoint")


def build_guarded_ridge_request(
    result: BridgeExecutionResult, *, profile: Any, train_table: pa.Table, val_table: pa.Table,
) -> dict[str, Any]:
    """Bind exact synthetic tables, guarded views, typed program, and Ridge targets."""
    if (type(result) is not BridgeExecutionResult or not result.is_valid
            or result.status is not BridgeStatus.PROBE_SUCCESS or result.boundary_record is None
            or result.program is None or result.train_feature_view is None or result.val_feature_view is None
            or result.compilation_result is None or not result.compilation_result.admitted):
        raise ValueError("Science bridge has not admitted the guarded synthetic request")
    train_view, val_view = result.train_feature_view, result.val_feature_view
    record = result.boundary_record
    if (record.train_view_id != id(train_view) or record.val_view_id != id(val_view)
            or record.genuine_fit_invoked or record.raw_tables_exposed or train_view is val_view):
        raise ValueError("guarded feature-view identity or no-fit boundary failed")
    if type(train_table) is not pa.Table or type(val_table) is not pa.Table:
        raise ValueError("only in-memory synthetic Arrow tables are accepted")
    if (not 1 <= train_table.num_rows < MAX_SYNTHETIC_ROWS
            or not 1 <= val_table.num_rows
            or train_table.num_rows + val_table.num_rows > MAX_SYNTHETIC_ROWS
            or not 1 <= train_view.feature_count <= MAX_FEATURES
            or val_view.feature_count != train_view.feature_count):
        raise ValueError("synthetic row or guarded feature ceiling exceeded")
    if (RuntimeSentinelGuard._compute_table_fingerprint(train_table) != result.details["table_digests"]["train_table_sha256"]
            or RuntimeSentinelGuard._compute_table_fingerprint(val_table) != result.details["table_digests"]["val_table_sha256"]
            or profile.digest != result.details.get("profile_digest")
            or profile.dataset_digest != result.details["table_digests"]["train_table_sha256"]):
        raise ValueError("synthetic table or profile changed after guarded preprocessing")
    target_name = getattr(getattr(profile, "target", None), "target_column", None)
    names = list(train_view.feature_names)
    if (not target_name or target_name not in train_table.column_names
            or target_name not in val_table.column_names or target_name in names
            or train_table.column_names != val_table.column_names):
        raise ValueError("target exclusion or train/validation schema failed")
    if (train_view.row_count != train_table.num_rows or val_view.row_count != val_table.num_rows
            or train_view.feature_names != val_view.feature_names):
        raise ValueError("guarded feature views differ from source partitions")
    train_matrix = np.asarray(train_view.to_dense_matrix(max_allowed_bytes=MAX_SYNTHETIC_ROWS * MAX_FEATURES * 8), dtype=np.float64)
    val_matrix = np.asarray(val_view.to_dense_matrix(max_allowed_bytes=MAX_SYNTHETIC_ROWS * MAX_FEATURES * 8), dtype=np.float64)
    train_targets = train_table.column(target_name).to_pylist()
    val_targets = val_table.column(target_name).to_pylist()
    train_row_ids = [_digest(row) for row in train_table.to_pylist()]
    val_row_ids = [_digest(row) for row in val_table.to_pylist()]
    request = {
        "schema_version": HANDOFF_SCHEMA,
        "candidate_id": FROZEN_CANDIDATE_ID,
        "recipe_id": FROZEN_RECIPE_ID,
        "profile_digest": profile.digest,
        "program": result.program.to_dict(),
        "attestation": build_synthetic_attestation_request(result, profile=profile),
        "target_column": target_name,
        "feature_names": names,
        "train_matrix": train_matrix.tolist(),
        "val_matrix": val_matrix.tolist(),
        "train_targets": train_targets,
        "val_targets": val_targets,
        "train_row_digests": train_row_ids,
        "val_row_digests": val_row_ids,
        "train_table_sha256": result.details["table_digests"]["train_table_sha256"],
        "val_table_sha256": result.details["table_digests"]["val_table_sha256"],
        "train_matrix_sha256": _digest(train_matrix.tolist()),
        "val_matrix_sha256": _digest(val_matrix.tolist()),
        "synthetic_only": True,
    }
    validate_guarded_ridge_request(request)
    _PREPARED_REQUESTS[id(request)] = (request, _digest(request))
    return request


def claim_prepared_request(request: dict[str, Any]) -> None:
    """Consume the host bridge's process-local request identity before a sandbox launch."""
    record = _PREPARED_REQUESTS.pop(id(request), None)
    if record is None or record[0] is not request or record[1] != _digest(request):
        raise PermissionError("guarded Ridge request was not prepared by this process's verified bridge")


def authentic_worker_request_bytes(request: dict[str, Any], private_dir: Path) -> bytes:
    """Canonical bytes for the exact file consumed by the authentic worker.

    The approved fit uses the fixed path /tmp/vixana_ridge_smoke1 inside its
    private mount namespace, so these bytes can be reviewed before launch.
    """
    validate_guarded_ridge_request(request)
    train_path = private_dir / "train_features.npy"
    target_path = private_dir / "train_targets.npy"
    val_path = private_dir / "validation_features.npy"
    artifact_path = private_dir / "estimator.joblib"
    worker_request = {
        "request_id": "synthetic_ridge_" + _digest(request)[:16],
        "learner_id": "ridge_regression",
        "task_type": "REGRESSION",
        "hyperparameters": dict(request["program"]["hyperparameters"]),
        "seed": 42,
        "thread_limit": 1,
        "class_labels": [],
        "feature_names": list(request["feature_names"]),
        "train_features_path": str(train_path),
        "train_targets_path": str(target_path),
        "eval_features_path": str(val_path),
        "output_artifact_path": str(artifact_path),
        "native_categorical_indices": None,
        "memory_limit_bytes": 512 * 1024 * 1024,
    }
    return json.dumps(worker_request, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def serialize_authentic_worker_request(request: dict[str, Any], private_dir: Path) -> dict[str, Any]:
    """Write only numeric guarded arrays and the authentic worker's normal request format."""
    encoded = authentic_worker_request_bytes(request, private_dir)
    if not private_dir.is_dir() or private_dir.is_symlink():
        raise ValueError("private worker directory is missing or unsafe")
    np.save(private_dir / "train_features.npy", np.asarray(request["train_matrix"], dtype=np.float64), allow_pickle=False)
    np.save(private_dir / "train_targets.npy", np.asarray(request["train_targets"], dtype=np.float64), allow_pickle=False)
    np.save(private_dir / "validation_features.npy", np.asarray(request["val_matrix"], dtype=np.float64), allow_pickle=False)
    (private_dir / "worker_request.json").write_bytes(encoded)
    worker_request = json.loads(encoded)
    return worker_request
