"""Worker-side dataset and feature reconstruction for Gate 6.

Transfers immutable control references rather than physical tabular matrices
over coordinator-worker IPC, eliminating multi-hundred-megabyte JSON payloads.
Child workers reconstruct exact numpy arrays from authoritative custody datasets.
"""

from __future__ import annotations

import io
import json
import hashlib
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from scipy.io import arff

from .canonical import canonical_digest
from .contracts import EvaluationScope, TaskType
from .feature_programs import FeatureProgram, parse_feature_program
from .feature_identity import FeatureIdentityMap, build_feature_identity_map
from .sealed_artifact import require_no_symlink_components


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sanitize_column_id(name: str) -> str:
    """Produces a deterministic, sanitized identifier for a column name."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
    if not cleaned or not cleaned[0].isalpha():
        cleaned = "f_" + cleaned
    return cleaned[:128]


def apply_feature_program(
    prog: FeatureProgram,
    base_features: np.ndarray,
    cols: list[str],
) -> np.ndarray:
    """Evaluates a FeatureProgram against a 2D numpy feature matrix."""
    c_map = {c: base_features[:, i] for i, c in enumerate(cols)}
    node_vals: dict[str, np.ndarray] = {}
    for node in prog.nodes:
        in_vals: list[np.ndarray] = []
        for ref in node.input_refs:
            if ref.startswith("column:"):
                col_name = ref[len("column:") :]
                in_vals.append(c_map[col_name])
            elif ref.startswith("node:"):
                nid = ref[len("node:") :]
                in_vals.append(node_vals[nid])
            else:
                in_vals.append(c_map[ref])
        op = node.operator_id
        left = in_vals[0]
        right = in_vals[1] if len(in_vals) > 1 else None
        if op == "ADD":
            res = left + right
        elif op == "SUBTRACT":
            res = left - right
        elif op == "MULTIPLY":
            res = left * right
        elif op == "SAFE_DIVIDE":
            res = np.where(right == 0.0, 0.0, left / np.where(right == 0.0, 1.0, right))
        elif op == "NORMALIZED_DIFFERENCE":
            denom = np.abs(left) + np.abs(right)
            res = np.where(denom == 0.0, 0.0, (left - right) / np.where(denom == 0.0, 1.0, denom))
        elif op == "SIGNED_LOG1P":
            res = np.sign(left) * np.log1p(np.abs(left))
        else:
            raise ValueError(f"Unsupported operator: {op}")
        node_vals[node.node_id] = res
    out = node_vals[prog.output_node_id]
    if not np.all(np.isfinite(out)):
        raise ValueError("Program produced non-finite values")
    return out


def feature_program_to_dict(prog: FeatureProgram) -> dict[str, Any]:
    """Serializes a FeatureProgram AST to a dictionary for IPC transmission."""
    return {
        "program_id": prog.program_id,
        "grammar_version": prog.grammar_version,
        "input_columns": list(prog.input_columns),
        "nodes": [
            {
                "node_id": node.node_id,
                "operator_id": node.operator_id,
                "input_refs": list(node.input_refs),
                "output_type": node.output_type.value if hasattr(node.output_type, "value") else str(node.output_type),
                "parameters": dict(node.parameters),
            }
            for node in prog.nodes
        ],
        "output_node_id": prog.output_node_id,
        "origin": prog.origin.value if hasattr(prog.origin, "value") else str(prog.origin),
        "rationale": prog.rationale,
        "parent_proposal_id": prog.parent_proposal_id,
    }


@dataclass(frozen=True)
class WorkerControlReferenceBundle:
    """Authoritative control reference bundle passed from coordinator to worker.
    
    Contains strictly immutable custody references, manifests, ASTs, and split references.
    Contains ZERO raw training or evaluation feature matrix cells.
    """
    bundle_id: str
    
    # 1. Scientific custody provenance (Immutable source)
    scientific_source_snapshot_manifest_digest: str
    scientific_source_artifact_sha256: str
    dataset_snapshot_id: str = ""
    dataset_artifact_path: str = ""

    # 2. Task & Split manifests
    task_manifest_digest: str = ""
    task_type: TaskType = TaskType.BINARY
    target_column: str = ""
    class_vocabulary: tuple[str, ...] = ("0", "1")
    split_manifest_digest: str = ""
    split_manifest_path: str | None = None
    evaluation_scope: EvaluationScope = EvaluationScope.SEARCH
    train_row_ids: tuple[str, ...] = ()
    eval_row_ids: tuple[str, ...] = ()
    raw_feature_names: tuple[str, ...] = ()
    clean_feature_cols: tuple[str, ...] = ()
    is_numeric_col: tuple[bool, ...] = ()

    # 3. Derived execution materialization (Derived cache)
    materialization_manifest_path: str | None = None
    materialization_manifest_digest: str | None = None
    materialized_artifact_path: str | None = None
    materialized_artifact_sha256: str | None = None
    feature_identity_map_dict: dict[str, Any] | None = None
    feature_identity_map_digest: str | None = None
    search_scope_proof_path: str | None = None
    search_scope_proof_digest: str | None = None
    outer_capability_path: str | None = None
    outer_capability_digest: str | None = None
    treatment_freeze_path: str | None = None

    feature_program_dict: dict[str, Any] | None = None
    feature_program_digest: str | None = None
    learner_id: str = "catboost"
    learner_configuration: dict[str, Any] = field(default_factory=dict)
    learner_configuration_digest: str = ""
    fit_coordinate: str = ""
    authority_id: str = ""
    execution_commitment_id: str = ""
    expected_class_order: tuple[str, ...] = ("0", "1")
    schema_version: str = "vixana.v6.worker-control-reference-bundle/2.0"

    def __init__(
        self,
        bundle_id: str,
        scientific_source_snapshot_manifest_digest: str = "",
        scientific_source_artifact_sha256: str = "",
        dataset_snapshot_id: str = "",
        dataset_artifact_path: str = "",
        task_manifest_digest: str = "",
        task_type: TaskType = TaskType.BINARY,
        target_column: str = "",
        class_vocabulary: tuple[str, ...] = ("0", "1"),
        split_manifest_digest: str = "",
        split_manifest_path: str | None = None,
        evaluation_scope: EvaluationScope = EvaluationScope.SEARCH,
        train_row_ids: tuple[str, ...] = (),
        eval_row_ids: tuple[str, ...] = (),
        raw_feature_names: tuple[str, ...] = (),
        clean_feature_cols: tuple[str, ...] = (),
        is_numeric_col: tuple[bool, ...] = (),
        materialization_manifest_path: str | None = None,
        materialization_manifest_digest: str | None = None,
        materialized_artifact_path: str | None = None,
        materialized_artifact_sha256: str | None = None,
        feature_identity_map_dict: dict[str, Any] | None = None,
        feature_identity_map_digest: str | None = None,
        search_scope_proof_path: str | None = None,
        search_scope_proof_digest: str | None = None,
        outer_capability_path: str | None = None,
        outer_capability_digest: str | None = None,
        treatment_freeze_path: str | None = None,
        feature_program_dict: dict[str, Any] | None = None,
        feature_program_digest: str | None = None,
        learner_id: str = "catboost",
        learner_configuration: dict[str, Any] | None = None,
        learner_configuration_digest: str = "",
        fit_coordinate: str = "",
        authority_id: str = "",
        execution_commitment_id: str = "",
        expected_class_order: tuple[str, ...] = ("0", "1"),
        schema_version: str = "vixana.v6.worker-control-reference-bundle/2.0",
        # Backward-compatibility alias parameters
        dataset_snapshot_manifest_digest: str = "",
        dataset_artifact_digest: str = "",
        materialized_artifact_digest: str | None = None,
    ) -> None:
        snap_digest = scientific_source_snapshot_manifest_digest or dataset_snapshot_manifest_digest
        src_sha256 = scientific_source_artifact_sha256 or dataset_artifact_digest
        mat_sha256 = materialized_artifact_sha256 or materialized_artifact_digest

        object.__setattr__(self, "bundle_id", bundle_id)
        object.__setattr__(self, "scientific_source_snapshot_manifest_digest", snap_digest)
        object.__setattr__(self, "scientific_source_artifact_sha256", src_sha256)
        object.__setattr__(self, "dataset_snapshot_id", dataset_snapshot_id)
        object.__setattr__(self, "dataset_artifact_path", dataset_artifact_path)
        object.__setattr__(self, "task_manifest_digest", task_manifest_digest)
        object.__setattr__(self, "task_type", task_type)
        object.__setattr__(self, "target_column", target_column)
        object.__setattr__(self, "class_vocabulary", tuple(class_vocabulary))
        object.__setattr__(self, "split_manifest_digest", split_manifest_digest)
        object.__setattr__(self, "split_manifest_path", split_manifest_path)
        object.__setattr__(self, "evaluation_scope", evaluation_scope)
        object.__setattr__(self, "train_row_ids", tuple(train_row_ids))
        object.__setattr__(self, "eval_row_ids", tuple(eval_row_ids))
        object.__setattr__(self, "raw_feature_names", tuple(raw_feature_names))
        object.__setattr__(self, "clean_feature_cols", tuple(clean_feature_cols))
        object.__setattr__(self, "is_numeric_col", tuple(is_numeric_col))
        object.__setattr__(self, "materialization_manifest_path", materialization_manifest_path)
        object.__setattr__(self, "materialization_manifest_digest", materialization_manifest_digest)
        object.__setattr__(self, "materialized_artifact_path", materialized_artifact_path)
        object.__setattr__(self, "materialized_artifact_sha256", mat_sha256)
        object.__setattr__(self, "feature_identity_map_dict", feature_identity_map_dict)
        object.__setattr__(self, "feature_identity_map_digest", feature_identity_map_digest)
        object.__setattr__(self, "search_scope_proof_path", search_scope_proof_path)
        object.__setattr__(self, "search_scope_proof_digest", search_scope_proof_digest)
        object.__setattr__(self, "outer_capability_path", outer_capability_path)
        object.__setattr__(self, "outer_capability_digest", outer_capability_digest)
        object.__setattr__(self, "treatment_freeze_path", treatment_freeze_path)
        object.__setattr__(self, "feature_program_dict", feature_program_dict)
        object.__setattr__(self, "feature_program_digest", feature_program_digest)
        object.__setattr__(self, "learner_id", learner_id)
        object.__setattr__(self, "learner_configuration", learner_configuration or {})
        object.__setattr__(self, "learner_configuration_digest", learner_configuration_digest)
        object.__setattr__(self, "fit_coordinate", fit_coordinate)
        object.__setattr__(self, "authority_id", authority_id)
        object.__setattr__(self, "execution_commitment_id", execution_commitment_id)
        object.__setattr__(self, "expected_class_order", tuple(expected_class_order))
        object.__setattr__(self, "schema_version", schema_version)

        self.__post_init__()

    def __post_init__(self) -> None:
        if not self.bundle_id:
            raise ValueError("bundle_id cannot be empty")
        if not self.dataset_artifact_path and not self.materialized_artifact_path:
            raise ValueError("must provide dataset_artifact_path or materialized_artifact_path")
        if not self.train_row_ids and not self.split_manifest_path:
            raise ValueError("must provide train_row_ids or split_manifest_path")
        if self.raw_feature_names and self.clean_feature_cols:
            if len(self.raw_feature_names) != len(self.clean_feature_cols):
                raise ValueError("raw_feature_names and clean_feature_cols length mismatch")
        if self.clean_feature_cols and self.is_numeric_col:
            if len(self.clean_feature_cols) != len(self.is_numeric_col):
                raise ValueError("clean_feature_cols and is_numeric_col length mismatch")
        if (self.feature_identity_map_dict is None) != (self.feature_identity_map_digest is None):
            raise ValueError("feature identity mapping and digest must be supplied together")
        if self.feature_identity_map_dict is not None:
            identities = FeatureIdentityMap.from_dict(self.feature_identity_map_dict)
            if identities.digest != self.feature_identity_map_digest:
                raise ValueError("feature identity mapping digest mismatch")
        if (self.search_scope_proof_path is None) != (self.search_scope_proof_digest is None):
            raise ValueError("search scope proof path and digest must be supplied together")
        if self.search_scope_proof_path is not None:
            if self.schema_version != "vixana.v6.worker-control-reference-bundle/2.0":
                raise ValueError("search scope proof requires successor /2.0 bundle")
            if self.evaluation_scope is not EvaluationScope.SEARCH:
                raise ValueError("scoped search bundle cannot access outer evaluation")
        outer_fields = (self.outer_capability_path, self.outer_capability_digest, self.treatment_freeze_path)
        if any(value is not None for value in outer_fields) and not all(value is not None for value in outer_fields):
            raise ValueError("outer capability, digest, and treatment freeze must be supplied together")
        if self.feature_identity_map_dict is not None and self.schema_version == "vixana.v6.worker-control-reference-bundle/2.0":
            if self.evaluation_scope is EvaluationScope.PROMOTION and not all(value is not None for value in outer_fields):
                raise ValueError("successor outer evaluation requires frozen treatment capability")
            if self.evaluation_scope is EvaluationScope.SEARCH and any(value is not None for value in outer_fields):
                raise ValueError("search scope cannot carry outer evaluation capability")

        # A /2.0 bundle is always an Arrow successor bundle. Historical ARFF
        # reconstruction must identify itself explicitly as /1.0.
        if self.schema_version == "vixana.v6.worker-control-reference-bundle/2.0":
            if not self.materialization_manifest_path or not self.materialized_artifact_path:
                raise ValueError("Successor bundle requires materialization manifest and Arrow artifact")
            if not self.scientific_source_snapshot_manifest_digest:
                raise ValueError("Successor bundle requires explicit scientific_source_snapshot_manifest_digest")
            if not self.scientific_source_artifact_sha256:
                raise ValueError("Successor bundle requires explicit scientific_source_artifact_sha256")
            if not self.materialization_manifest_digest:
                raise ValueError("Successor bundle requires explicit materialization_manifest_digest")
            if not self.materialized_artifact_sha256:
                raise ValueError("Successor bundle requires explicit materialized_artifact_sha256")
            if not self.split_manifest_digest:
                raise ValueError("Successor bundle requires explicit split_manifest_digest")
            if not self.split_manifest_path:
                raise ValueError("Successor bundle requires split_manifest_path")
            if self.train_row_ids or self.eval_row_ids:
                raise ValueError("Successor bundle cannot embed raw row IDs")
            if self.scientific_source_artifact_sha256 == self.materialized_artifact_sha256:
                raise ValueError("scientific_source_artifact_sha256 and materialized_artifact_sha256 cannot be identical; source and derived digests must be separate domains")

    @property
    def evaluation_row_ids_digest(self) -> str:
        if self.eval_row_ids:
            return hashlib.sha256(json.dumps(list(self.eval_row_ids)).encode("utf-8")).hexdigest()
        if self.split_manifest_path:
            path = Path(self.split_manifest_path)
            payload = json.loads(path.read_text(encoding="utf-8"))
            if self.schema_version == "vixana.v6.worker-control-reference-bundle/2.0":
                if canonical_digest(payload) != self.split_manifest_digest:
                    raise ValueError("Split manifest digest mismatch")
            key = (
                "inner_search_validation_row_ids"
                if self.evaluation_scope == EvaluationScope.SEARCH
                else "outer_evaluation_row_ids"
            )
            return hashlib.sha256(json.dumps(list(payload[key])).encode("utf-8")).hexdigest()
        return self.split_manifest_digest

    @property
    def dataset_artifact_digest(self) -> str:
        """Backward-compatibility property returning scientific source artifact digest."""
        return self.scientific_source_artifact_sha256

    @property
    def dataset_snapshot_manifest_digest(self) -> str:
        """Backward-compatibility property returning scientific source snapshot digest."""
        return self.scientific_source_snapshot_manifest_digest

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "bundle_id": self.bundle_id,
            "scientific_source_snapshot_manifest_digest": self.scientific_source_snapshot_manifest_digest,
            "scientific_source_artifact_sha256": self.scientific_source_artifact_sha256,
            "dataset_snapshot_id": self.dataset_snapshot_id,
            "dataset_artifact_path": self.dataset_artifact_path,
            "task_manifest_digest": self.task_manifest_digest,
            "task_type": self.task_type.value,
            "target_column": self.target_column,
            "class_vocabulary": list(self.class_vocabulary),
            "split_manifest_digest": self.split_manifest_digest,
            "split_manifest_path": self.split_manifest_path,
            "evaluation_scope": self.evaluation_scope.value,
            "train_row_ids": list(self.train_row_ids),
            "eval_row_ids": list(self.eval_row_ids),
            "raw_feature_names": list(self.raw_feature_names),
            "clean_feature_cols": list(self.clean_feature_cols),
            "is_numeric_col": list(self.is_numeric_col),
            "feature_program_dict": self.feature_program_dict,
            "feature_program_digest": self.feature_program_digest,
            "learner_id": self.learner_id,
            "learner_configuration": self.learner_configuration,
            "learner_configuration_digest": self.learner_configuration_digest,
            "fit_coordinate": self.fit_coordinate,
            "authority_id": self.authority_id,
            "execution_commitment_id": self.execution_commitment_id,
            "expected_class_order": list(self.expected_class_order),
            "materialization_manifest_path": self.materialization_manifest_path,
            "materialization_manifest_digest": self.materialization_manifest_digest,
            "materialized_artifact_path": self.materialized_artifact_path,
            "materialized_artifact_sha256": self.materialized_artifact_sha256,
            "feature_identity_map_dict": self.feature_identity_map_dict,
            "feature_identity_map_digest": self.feature_identity_map_digest,
            "search_scope_proof_path": self.search_scope_proof_path,
            "search_scope_proof_digest": self.search_scope_proof_digest,
            "outer_capability_path": self.outer_capability_path,
            "outer_capability_digest": self.outer_capability_digest,
            "treatment_freeze_path": self.treatment_freeze_path,
            # Legacy compatibility fields
            "dataset_snapshot_manifest_digest": self.scientific_source_snapshot_manifest_digest,
            "dataset_artifact_digest": self.scientific_source_artifact_sha256,
            "materialized_artifact_digest": self.materialized_artifact_sha256,
        }

    def to_file(self, path: Path) -> str:
        data = self.to_dict()
        serialized = json.dumps(data, indent=2, sort_keys=True).encode("utf-8")
        path.write_bytes(serialized)
        return hashlib.sha256(serialized).hexdigest()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkerControlReferenceBundle:
        snap_digest = (
            data.get("scientific_source_snapshot_manifest_digest")
            or data.get("dataset_snapshot_manifest_digest")
            or ""
        )
        src_sha256 = (
            data.get("scientific_source_artifact_sha256")
            or data.get("dataset_artifact_digest")
            or ""
        )
        mat_sha256 = (
            data.get("materialized_artifact_sha256")
            or data.get("materialized_artifact_digest")
            or None
        )
        return cls(
            bundle_id=data["bundle_id"],
            scientific_source_snapshot_manifest_digest=snap_digest,
            scientific_source_artifact_sha256=src_sha256,
            dataset_snapshot_id=data.get("dataset_snapshot_id", ""),
            dataset_artifact_path=data.get("dataset_artifact_path", ""),
            task_manifest_digest=data.get("task_manifest_digest", ""),
            task_type=TaskType(data.get("task_type", "BINARY")),
            target_column=data.get("target_column", ""),
            class_vocabulary=tuple(data.get("class_vocabulary", ("0", "1"))),
            split_manifest_digest=data.get("split_manifest_digest", ""),
            split_manifest_path=data.get("split_manifest_path"),
            evaluation_scope=EvaluationScope(data.get("evaluation_scope", "SEARCH")),
            train_row_ids=tuple(data.get("train_row_ids", ())),
            eval_row_ids=tuple(data.get("eval_row_ids", ())),
            raw_feature_names=tuple(data.get("raw_feature_names", ())),
            clean_feature_cols=tuple(data.get("clean_feature_cols", ())),
            is_numeric_col=tuple(data.get("is_numeric_col", ())),
            feature_program_dict=data.get("feature_program_dict"),
            feature_program_digest=data.get("feature_program_digest"),
            learner_id=data.get("learner_id", "catboost"),
            learner_configuration=data.get("learner_configuration", {}),
            learner_configuration_digest=data.get("learner_configuration_digest", ""),
            fit_coordinate=data.get("fit_coordinate", ""),
            authority_id=data.get("authority_id", ""),
            execution_commitment_id=data.get("execution_commitment_id", ""),
            expected_class_order=tuple(data.get("expected_class_order", ("0", "1"))),
            materialization_manifest_path=data.get("materialization_manifest_path"),
            materialization_manifest_digest=data.get("materialization_manifest_digest"),
            materialized_artifact_path=data.get("materialized_artifact_path"),
            materialized_artifact_sha256=mat_sha256,
            feature_identity_map_dict=data.get("feature_identity_map_dict"),
            feature_identity_map_digest=data.get("feature_identity_map_digest"),
            search_scope_proof_path=data.get("search_scope_proof_path"),
            search_scope_proof_digest=data.get("search_scope_proof_digest"),
            outer_capability_path=data.get("outer_capability_path"),
            outer_capability_digest=data.get("outer_capability_digest"),
            treatment_freeze_path=data.get("treatment_freeze_path"),
            schema_version=data.get("schema_version", "vixana.v6.worker-control-reference-bundle/2.0"),
        )

    @classmethod
    def from_file(cls, path: Path) -> WorkerControlReferenceBundle:
        require_no_symlink_components(path)
        if path.stat().st_size > 32 * 1024 * 1024:
            raise ValueError("worker reference bundle exceeds structured input limit")
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls.from_dict(data)


@dataclass
class WorkerReconstructedData:
    """In-memory reconstructed dataset matrices and metadata in child worker."""
    train_features: np.ndarray
    train_targets: list[int]
    train_row_ids: tuple[str, ...]
    eval_features: np.ndarray
    eval_targets: list[int]
    eval_row_ids: tuple[str, ...]
    feature_names: list[str]
    task_type: TaskType = TaskType.BINARY

    @property
    def dataset_role(self) -> str:
        return "DEVELOPMENT"


def reconstruct_worker_matrices(
    bundle: WorkerControlReferenceBundle,
) -> WorkerReconstructedData:
    """Authoritative reconstruction of tabular matrices from immutable custody dataset."""
    from .materialization import MaterializationIntegrityError

    successor = (
        bundle.schema_version == "vixana.v6.worker-control-reference-bundle/2.0"
        and bundle.materialization_manifest_path is not None
    )
    if successor:
        if not bundle.split_manifest_path:
            raise MaterializationIntegrityError("Successor split manifest missing")
        if not bundle.materialization_manifest_path or not Path(bundle.materialization_manifest_path).is_file():
            raise MaterializationIntegrityError("Successor materialization manifest missing")
        if bundle.outer_capability_path is not None:
            from .successor_isolation import OuterEvaluationCapability
            cap_path = Path(bundle.outer_capability_path)
            freeze_path = Path(bundle.treatment_freeze_path)
            for path in (cap_path, freeze_path):
                require_no_symlink_components(path)
                if not path.is_file() or path.stat().st_size > 1024 * 1024:
                    raise MaterializationIntegrityError("outer capability or treatment freeze missing or oversized")
                if path.parent != Path(bundle.materialization_manifest_path).parent:
                    raise MaterializationIntegrityError("outer capability escapes materialization custody root")
            cap_raw = json.loads(cap_path.read_text(encoding="utf-8"))
            freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
            if (not isinstance(cap_raw, dict) or set(cap_raw) != set(OuterEvaluationCapability.__dataclass_fields__)
                    or canonical_digest(cap_raw) != bundle.outer_capability_digest
                    or not isinstance(freeze, dict)
                    or freeze.get("schema_version") != "vixana.v6.treatment-outcome-freeze/1.0"
                    or freeze.get("state") != "TREATMENT_OUTCOME_FROZEN"):
                raise MaterializationIntegrityError("outer capability or treatment freeze identity mismatch")
            cap = OuterEvaluationCapability(**cap_raw)
            if (cap.schema_version != "vixana.v6.outer-evaluation-capability/1.0"
                    or cap.scope != "OUTER_EVALUATION_SCOPE"
                    or cap.frozen_treatment_digest != canonical_digest(freeze)
                    or cap.execution_commitment_digest != bundle.execution_commitment_id
                    or freeze.get("task_id") != cap.task_id
                    or freeze.get("task_manifest_digest") != bundle.task_manifest_digest
                    or cap.source_materialization_manifest_digest != bundle.materialization_manifest_digest
                    or cap.source_split_digest != bundle.split_manifest_digest
                    or cap.source_arrow_sha256 != bundle.materialized_artifact_sha256):
                raise MaterializationIntegrityError("outer capability does not bind worker inputs")
        if bundle.search_scope_proof_path is None:
            source_path = Path(bundle.dataset_artifact_path)
            if not source_path.is_file() or _sha256_file(source_path) != bundle.scientific_source_artifact_sha256:
                raise MaterializationIntegrityError("Source ARFF SHA-256 mismatch or source missing")

    # 1. Resolve row IDs from split manifest reference if not directly embedded
    train_rids = bundle.train_row_ids
    eval_rids = bundle.eval_row_ids
    if (not train_rids or not eval_rids) and bundle.split_manifest_path:
        s_path = Path(bundle.split_manifest_path)
        require_no_symlink_components(s_path)
        if not s_path.is_file():
            raise FileNotFoundError(f"Split manifest not found at: {s_path}")
        if s_path.stat().st_size > 128 * 1024 * 1024:
            raise MaterializationIntegrityError("split manifest exceeds structured input limit")
        s_bytes = s_path.read_bytes()
        s_raw_sha = hashlib.sha256(s_bytes).hexdigest()
        s_data = json.loads(s_bytes.decode("utf-8"))
        if bundle.split_manifest_digest:
            c_dig = canonical_digest(s_data)
            if (c_dig != bundle.split_manifest_digest if successor else
                    s_raw_sha != bundle.split_manifest_digest and c_dig != bundle.split_manifest_digest):
                raise MaterializationIntegrityError(
                    f"Split manifest digest mismatch: expected {bundle.split_manifest_digest}, got raw={s_raw_sha}, canonical={c_dig}"
                )
        if bundle.evaluation_scope == EvaluationScope.SEARCH:
            train_rids = tuple(s_data["inner_fit_row_ids"])
            eval_rids = tuple(s_data["inner_search_validation_row_ids"])
        else:
            train_rids = tuple(s_data["outer_train_row_ids"])
            eval_rids = tuple(s_data["outer_evaluation_row_ids"])

    if not train_rids or not eval_rids:
        raise ValueError("reconstruct_worker_matrices requires non-empty train_row_ids and eval_row_ids")

    # 2. Materialized Arrow path
    if bundle.materialization_manifest_path is not None:
        man_path = Path(bundle.materialization_manifest_path)
        if man_path.is_file():
            from .materialization import (
                DatasetExecutionMaterializationManifest,
                WorkerMaterializedReader,
            )
            manifest = DatasetExecutionMaterializationManifest.load(man_path)
            if successor and manifest.task_manifest_digest != bundle.task_manifest_digest:
                raise MaterializationIntegrityError("Task manifest digest mismatch")
            if successor and Path(manifest.derived_artifact_path).resolve() != Path(bundle.materialized_artifact_path).resolve():
                raise MaterializationIntegrityError("Materialized Arrow path mismatch")
            # Verify manifest digest
            if bundle.materialization_manifest_digest:
                if manifest.digest() != bundle.materialization_manifest_digest:
                    raise MaterializationIntegrityError(
                        f"Materialization manifest digest mismatch: expected {bundle.materialization_manifest_digest}, got {manifest.digest()}"
                    )
            # Verify scientific source provenance
            if bundle.scientific_source_snapshot_manifest_digest:
                if manifest.source_dataset_snapshot_manifest_digest != bundle.scientific_source_snapshot_manifest_digest:
                    raise MaterializationIntegrityError(
                        f"Source snapshot digest mismatch: expected {bundle.scientific_source_snapshot_manifest_digest}, got {manifest.source_dataset_snapshot_manifest_digest}"
                    )
            if bundle.scientific_source_artifact_sha256:
                if manifest.source_physical_dataset_sha256 != bundle.scientific_source_artifact_sha256:
                    raise MaterializationIntegrityError(
                        f"Source ARFF SHA-256 mismatch: expected {bundle.scientific_source_artifact_sha256}, got {manifest.source_physical_dataset_sha256}"
                    )
            if bundle.search_scope_proof_path is not None:
                proof_path = Path(bundle.search_scope_proof_path)
                require_no_symlink_components(proof_path)
                if proof_path.parent != man_path.parent or not proof_path.is_file():
                    raise MaterializationIntegrityError("Scoped search proof is missing or outside workspace")
                if proof_path.stat().st_size > 1024 * 1024:
                    raise MaterializationIntegrityError("Scoped search proof exceeds structured input limit")
                proof = json.loads(proof_path.read_text(encoding="utf-8"))
                expected_keys = {
                    "schema_version", "source_split_digest", "source_materialization_manifest_digest",
                    "scoped_split_digest", "scoped_materialization_manifest_digest",
                    "scoped_arrow_sha256", "task_manifest_digest", "inner_row_count",
                    "outer_rows_in_scoped_artifact",
                }
                if (not isinstance(proof, dict) or set(proof) != expected_keys
                        or proof["schema_version"] != "vixana.v6.search-scope-proof/1.0"
                        or canonical_digest(proof) != bundle.search_scope_proof_digest
                        or proof["scoped_split_digest"] != bundle.split_manifest_digest
                        or proof["scoped_materialization_manifest_digest"] != manifest.digest()
                        or proof["scoped_arrow_sha256"] != manifest.derived_artifact_digest
                        or proof["task_manifest_digest"] != bundle.task_manifest_digest
                        or proof["inner_row_count"] != manifest.row_count
                        or proof["outer_rows_in_scoped_artifact"] != 0
                        or len(proof["source_split_digest"]) != 64
                        or len(proof["source_materialization_manifest_digest"]) != 64):
                    raise MaterializationIntegrityError("Scoped search proof binding mismatch")
                scoped_ids = tuple(train_rids) + tuple(eval_rids)
                if sorted(int(value) for value in scoped_ids) != list(range(manifest.row_count)):
                    raise MaterializationIntegrityError("Scoped search split does not cover inner artifact exactly")
            # Verify physical Arrow file digest
            if bundle.materialized_artifact_sha256:
                art_p = Path(manifest.derived_artifact_path)
                if not art_p.is_file():
                    raise MaterializationIntegrityError(f"Materialized artifact missing: {art_p}")
                actual_art_sha = _sha256_file(art_p)
                if actual_art_sha != bundle.materialized_artifact_sha256 or actual_art_sha != manifest.derived_artifact_digest:
                    raise MaterializationIntegrityError(
                        f"Materialized artifact SHA-256 mismatch: expected {bundle.materialized_artifact_sha256}, got {actual_art_sha}"
                    )

            identities = None
            if bundle.feature_identity_map_dict is not None:
                identities = FeatureIdentityMap.from_dict(bundle.feature_identity_map_dict)
                expected = build_feature_identity_map(
                    task_id=identities.task_id,
                    scientific_source_digest=manifest.source_physical_dataset_sha256,
                    task_manifest_digest=manifest.task_manifest_digest,
                    raw_feature_names=manifest.exact_ordered_feature_names,
                    storage_feature_names=manifest.clean_feature_names,
                    target_name=manifest.target_column,
                )
                if identities.digest != expected.digest or identities.digest != bundle.feature_identity_map_digest:
                    raise MaterializationIntegrityError("Feature identity mapping differs from sealed materialization")

            prog = None
            if bundle.feature_program_dict is not None:
                from .gate4_types import Origin
                origin_val = Origin(bundle.feature_program_dict.get("origin", "DETERMINISTIC"))
                prog_dict = {k: v for k, v in bundle.feature_program_dict.items() if k != "origin"}
                prog = parse_feature_program(prog_dict, origin=origin_val)
                if successor and origin_val is Origin.MODEL_AUTHORED and identities is None:
                    raise MaterializationIntegrityError("Model-authored successor program requires feature identity mapping")

            return WorkerMaterializedReader.load_matrices(
                manifest=manifest,
                train_row_ids=train_rids,
                eval_row_ids=eval_rids,
                feature_program=prog,
                feature_identity_map=identities,
                task_type=bundle.task_type,
            )

    if successor:
        raise MaterializationIntegrityError("Successor materialization manifest missing; ARFF fallback forbidden")

    ds_path = Path(bundle.dataset_artifact_path)
    if not ds_path.is_file():
        raise FileNotFoundError(f"Authoritative dataset not found at {ds_path}")

    # Read ARFF content
    try:
        arff_data, arff_meta = arff.loadarff(str(ds_path))
    except Exception:
        content = ds_path.read_text(encoding="utf-8", errors="replace")
        arff_data, arff_meta = arff.loadarff(io.StringIO(content))

    target_col = bundle.target_column
    raw_feature_cols = [c for c in arff_meta.names() if c != target_col]
    clean_feature_cols = list(bundle.clean_feature_cols)

    # Class target vocabulary
    class_0 = bundle.class_vocabulary[0]
    class_1 = bundle.class_vocabulary[1]
    raw_targets = arff_data[target_col]
    all_target_classes = [
        val.decode("utf-8") if isinstance(val, bytes) else str(val)
        for val in raw_targets
    ]
    all_targets = [1 if c_val == class_1 else 0 for c_val in all_target_classes]

    # Category mappings
    is_numeric_col = list(bundle.is_numeric_col)
    category_mappings: list[dict[str, float] | None] = []
    for f, is_num in zip(raw_feature_cols, is_numeric_col):
        if not is_num:
            cat_list = arff_meta[f][1] if len(arff_meta[f]) > 1 else ()
            cat_map = {str(cat): float(idx + 1) for idx, cat in enumerate(cat_list)}
            category_mappings.append(cat_map)
        else:
            category_mappings.append(None)

    # Assemble raw feature matrix
    n_rows = len(arff_data)
    n_cols = len(raw_feature_cols)
    raw_feature_matrix = np.zeros((n_rows, n_cols), dtype=np.float64)

    for col_idx, (f, is_num) in enumerate(zip(raw_feature_cols, is_numeric_col)):
        col_vals = arff_data[f]
        if is_num:
            raw_feature_matrix[:, col_idx] = col_vals
        else:
            cat_map = category_mappings[col_idx]
            for r_idx, val in enumerate(col_vals):
                val_str = val.decode("utf-8") if isinstance(val, bytes) else str(val)
                raw_feature_matrix[r_idx, col_idx] = cat_map.get(val_str, 0.0) if cat_map else 0.0

    # Index rows according to requested split
    train_idx = [int(r) for r in train_rids]
    eval_idx = [int(r) for r in eval_rids]

    train_features = raw_feature_matrix[train_idx].copy()
    eval_features = raw_feature_matrix[eval_idx].copy()
    train_targets = [all_targets[i] for i in train_idx]
    eval_targets = [all_targets[i] for i in eval_idx]

    # Imputation: medians computed exclusively on train_features
    for col_idx, is_num in enumerate(is_numeric_col):
        if is_num:
            col_train = train_features[:, col_idx]
            finite_train = col_train[np.isfinite(col_train)]
            med = float(np.median(finite_train)) if len(finite_train) > 0 else 0.0
            train_features[~np.isfinite(train_features[:, col_idx]), col_idx] = med
            eval_features[~np.isfinite(eval_features[:, col_idx]), col_idx] = med

    # FeatureProgram execution if requested
    feature_names = list(clean_feature_cols)
    if bundle.feature_program_dict is not None:
        from .gate4_types import Origin
        origin_val = Origin(bundle.feature_program_dict.get("origin", "DETERMINISTIC"))
        prog_dict = {k: v for k, v in bundle.feature_program_dict.items() if k != "origin"}
        prog = parse_feature_program(prog_dict, origin=origin_val)
        new_train_feat = apply_feature_program(prog, train_features, clean_feature_cols)
        new_eval_feat = apply_feature_program(prog, eval_features, clean_feature_cols)

        train_features = np.column_stack([train_features, new_train_feat])
        eval_features = np.column_stack([eval_features, new_eval_feat])
        p_id = bundle.feature_program_digest[:8] if bundle.feature_program_digest else "engineered"
        feature_names.append(f"prog_{p_id}")

    return WorkerReconstructedData(
        train_features=train_features,
        train_targets=train_targets,
        train_row_ids=train_rids,
        eval_features=eval_features,
        eval_targets=eval_targets,
        eval_row_ids=eval_rids,
        feature_names=feature_names,
        task_type=bundle.task_type,
    )
