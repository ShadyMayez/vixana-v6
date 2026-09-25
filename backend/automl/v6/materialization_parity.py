"""Independent, development-time ARFF/Arrow learner-input parity evidence.

This module does not authorize a fit or create scientific metric evidence.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .canonical import canonical_digest
from .contracts import EvaluationScope, TaskType
from .materialization import (
    DatasetExecutionMaterializationManifest,
    MaterializationIntegrityError,
    WorkerMaterializedReader,
    compute_learner_input_bundle_digest,
)
from .sealed_artifact import write_sealed_artifact
from .worker_reconstruction import WorkerControlReferenceBundle, reconstruct_worker_matrices


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class MaterializationParityAttestation:
    task_id: int
    dataset_snapshot_digest: str
    source_arff_sha256: str
    materialization_manifest_digest: str
    arrow_sha256: str
    split_manifest_digest: str
    reference_reconstruction_identity: str
    parity_checker_identity: str
    scope_digests: dict[str, dict[str, str]]
    parity_result: str
    schema_version: str = "vixana.v6.materialization-parity-attestation/1.0"

    @property
    def digest(self) -> str:
        return canonical_digest(asdict(self))

    def write_sealed(self, path: Path) -> tuple[str, str]:
        return write_sealed_artifact(path, asdict(self))


def _learner_digests(data: object, manifest: DatasetExecutionMaterializationManifest) -> dict[str, str]:
    return compute_learner_input_bundle_digest(
        train_features=data.train_features,
        train_targets=data.train_targets,
        eval_features=data.eval_features,
        eval_targets=data.eval_targets,
        train_row_ids=data.train_row_ids,
        eval_row_ids=data.eval_row_ids,
        categorical_indices=manifest.learner_categorical_indices,
        feature_names=tuple(data.feature_names),
        class_vocabulary=manifest.target_class_vocabulary,
    )


def verify_materialization_parity(
    *,
    task_id: int,
    source_arff_path: Path,
    materialization_manifest: DatasetExecutionMaterializationManifest,
    split_manifest_path: Path,
) -> MaterializationParityAttestation:
    """Compare independent SciPy ARFF and Arrow reconstruction for both phases."""
    manifest = materialization_manifest
    if task_id <= 0:
        raise ValueError("task_id must be positive")
    if _file_sha256(source_arff_path) != manifest.source_physical_dataset_sha256:
        raise MaterializationIntegrityError("Source ARFF SHA-256 mismatch")
    arrow_path = Path(manifest.derived_artifact_path)
    if not arrow_path.is_file() or _file_sha256(arrow_path) != manifest.derived_artifact_digest:
        raise MaterializationIntegrityError("Arrow SHA-256 mismatch")
    split_payload = json.loads(split_manifest_path.read_text(encoding="utf-8"))
    split_digest = canonical_digest(split_payload)
    scopes = {
        "SEARCH": (
            EvaluationScope.SEARCH,
            tuple(split_payload["inner_fit_row_ids"]),
            tuple(split_payload["inner_search_validation_row_ids"]),
        ),
        "OUTER_EVALUATION": (
            EvaluationScope.PROMOTION,
            tuple(split_payload["outer_train_row_ids"]),
            tuple(split_payload["outer_evaluation_row_ids"]),
        ),
    }
    scope_digests: dict[str, dict[str, str]] = {}
    for name, (scope, train_ids, eval_ids) in scopes.items():
        reference = WorkerControlReferenceBundle(
            bundle_id=f"parity_task_{task_id}_{name}",
            scientific_source_snapshot_manifest_digest=manifest.source_dataset_snapshot_manifest_digest,
            scientific_source_artifact_sha256=manifest.source_physical_dataset_sha256,
            dataset_snapshot_id=f"parity_task_{task_id}",
            dataset_artifact_path=str(source_arff_path),
            task_manifest_digest=manifest.task_manifest_digest,
            task_type=TaskType.BINARY,
            target_column=manifest.target_column,
            class_vocabulary=manifest.target_class_vocabulary,
            split_manifest_digest=split_digest,
            evaluation_scope=scope,
            train_row_ids=train_ids,
            eval_row_ids=eval_ids,
            raw_feature_names=manifest.exact_ordered_feature_names,
            clean_feature_cols=manifest.clean_feature_names,
            is_numeric_col=manifest.is_numeric_col,
            schema_version="vixana.v6.worker-control-reference-bundle/1.0",
        )
        reference_data = reconstruct_worker_matrices(reference)
        arrow_data = WorkerMaterializedReader.load_matrices(
            manifest, train_ids, eval_ids, task_type=TaskType.BINARY
        )
        expected = _learner_digests(reference_data, manifest)
        actual = _learner_digests(arrow_data, manifest)
        if expected != actual:
            differing = sorted(key for key in expected if expected[key] != actual.get(key))
            raise MaterializationIntegrityError(
                f"ARFF/Arrow learner-input parity mismatch in {name}: {differing}"
            )
        scope_digests[name] = actual
    return MaterializationParityAttestation(
        task_id=task_id,
        dataset_snapshot_digest=manifest.source_dataset_snapshot_manifest_digest,
        source_arff_sha256=manifest.source_physical_dataset_sha256,
        materialization_manifest_digest=manifest.digest(),
        arrow_sha256=manifest.derived_artifact_digest,
        split_manifest_digest=split_digest,
        reference_reconstruction_identity=_file_sha256(Path(__file__).with_name("worker_reconstruction.py")),
        parity_checker_identity=_file_sha256(Path(__file__)),
        scope_digests=scope_digests,
        parity_result="EXACT_EQUALITY",
    )


def require_materialization_parity(
    manifest: DatasetExecutionMaterializationManifest,
    attestation: MaterializationParityAttestation | None,
    split_manifest_digest: str,
) -> None:
    """Successor preflight ignores legacy manifest parity flags entirely."""
    if attestation is None:
        raise MaterializationIntegrityError("Independent parity attestation missing")
    if attestation.parity_result != "EXACT_EQUALITY":
        raise MaterializationIntegrityError("Independent parity attestation failed")
    expected = (
        manifest.source_dataset_snapshot_manifest_digest,
        manifest.source_physical_dataset_sha256,
        manifest.digest(),
        manifest.derived_artifact_digest,
        split_manifest_digest,
    )
    observed = (
        attestation.dataset_snapshot_digest,
        attestation.source_arff_sha256,
        attestation.materialization_manifest_digest,
        attestation.arrow_sha256,
        attestation.split_manifest_digest,
    )
    if expected != observed or set(attestation.scope_digests) != {"SEARCH", "OUTER_EVALUATION"}:
        raise MaterializationIntegrityError("Independent parity attestation binding mismatch")
    if attestation.reference_reconstruction_identity != _file_sha256(Path(__file__).with_name("worker_reconstruction.py")):
        raise MaterializationIntegrityError("Reference reconstruction source drift")
    if attestation.parity_checker_identity != _file_sha256(Path(__file__)):
        raise MaterializationIntegrityError("Parity checker source drift")
