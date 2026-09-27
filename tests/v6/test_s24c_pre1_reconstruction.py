"""Development-only successor reconstruction regressions."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import shutil


@pytest.fixture(autouse=True)
def cleanup_reconstruction_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import EvaluationScope
from backend.automl.v6.contracts import PredictionKind
from backend.automl.v6.gate6_worker import RealWorkerFitRequest, WorkerPredictionPayload
from backend.automl.v6.physical_fit_provenance import create_test_only_intent
from backend.automl.v6.feature_identity import build_feature_identity_map
from backend.automl.v6.feature_programs import parse_feature_program
from backend.automl.v6.gate4_types import Origin
from backend.automl.v6.materialization import (
    DatasetExecutionMaterializationManifest,
    MaterializationIntegrityError,
    materialize_dataset,
)
from backend.automl.v6.materialization_parity import (
    require_materialization_parity,
    verify_materialization_parity,
)
from backend.automl.v6.worker_reconstruction import (
    WorkerControlReferenceBundle,
    feature_program_to_dict,
    reconstruct_worker_matrices,
)


@pytest.fixture
def successor_bundle(tmp_path: Path) -> tuple[WorkerControlReferenceBundle, Path, Path]:
    source = tmp_path / "source.arff"
    source.write_text(
        "@relation development\n"
        "@attribute number numeric\n"
        "@attribute class {0,1}\n"
        "@data\n1,0\n2,1\n3,0\n4,1\n5,0\n6,1\n",
        encoding="utf-8",
    )
    split = tmp_path / "split.json"
    split_payload = {
        "inner_fit_row_ids": ["0", "1", "2"],
        "inner_search_validation_row_ids": ["3", "4"],
        "outer_train_row_ids": ["0", "1", "2", "3", "4"],
        "outer_evaluation_row_ids": ["5"],
    }
    split.write_text(json.dumps(split_payload), encoding="utf-8")
    arrow = tmp_path / "data.arrow"
    manifest_path = tmp_path / "materialization.json"
    manifest, _ = materialize_dataset(
        arff_path=source,
        target_col="class",
        class_vocabulary=("0", "1"),
        snapshot_manifest_digest="a" * 64,
        task_manifest_digest="b" * 64,
        output_artifact_path=arrow,
        output_manifest_path=manifest_path,
    )
    bundle = WorkerControlReferenceBundle(
        bundle_id="synthetic_pre1",
        scientific_source_snapshot_manifest_digest="a" * 64,
        scientific_source_artifact_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        dataset_snapshot_id="development_snapshot",
        dataset_artifact_path=str(source),
        task_manifest_digest="b" * 64,
        target_column="class",
        class_vocabulary=("0", "1"),
        split_manifest_path=str(split),
        split_manifest_digest=canonical_digest(split_payload),
        evaluation_scope=EvaluationScope.SEARCH,
        materialization_manifest_path=str(manifest_path),
        materialization_manifest_digest=manifest.digest(),
        materialized_artifact_path=str(arrow),
        materialized_artifact_sha256=manifest.derived_artifact_digest,
    )
    return bundle, source, manifest_path


def test_build_manifest_does_not_claim_independent_parity(successor_bundle: tuple[WorkerControlReferenceBundle, Path, Path]) -> None:
    _, _, manifest_path = successor_bundle
    result = json.loads(manifest_path.read_text())["parity_verification_result"]
    assert result.get("parity_verified") is not True
    assert result.get("exact_equality") is not True


def test_independent_parity_attestation_binds_both_split_scopes(
    successor_bundle: tuple[WorkerControlReferenceBundle, Path, Path]
) -> None:
    bundle, source, manifest_path = successor_bundle
    manifest = DatasetExecutionMaterializationManifest.load(manifest_path)
    with pytest.raises(MaterializationIntegrityError, match="attestation"):
        require_materialization_parity(manifest, None, bundle.split_manifest_digest)
    attestation = verify_materialization_parity(
        task_id=1,
        source_arff_path=source,
        materialization_manifest=manifest,
        split_manifest_path=Path(bundle.split_manifest_path),
    )
    assert attestation.parity_result == "EXACT_EQUALITY"
    assert set(attestation.scope_digests) == {"SEARCH", "OUTER_EVALUATION"}
    require_materialization_parity(manifest, attestation, bundle.split_manifest_digest)


def test_successor_requires_arrow_manifest(successor_bundle: tuple[WorkerControlReferenceBundle, Path, Path]) -> None:
    bundle, _, manifest_path = successor_bundle
    assert reconstruct_worker_matrices(bundle).train_row_ids == ("0", "1", "2")
    manifest_path.unlink()
    with pytest.raises(MaterializationIntegrityError, match="manifest"):
        reconstruct_worker_matrices(bundle)


def test_model_authored_ids_resolve_to_arrow_columns_in_real_reconstruction(
    successor_bundle: tuple[WorkerControlReferenceBundle, Path, Path]
) -> None:
    bundle, _, manifest_path = successor_bundle
    manifest = DatasetExecutionMaterializationManifest.load(manifest_path)
    mapping = build_feature_identity_map(
        task_id=1,
        scientific_source_digest=manifest.source_physical_dataset_sha256,
        task_manifest_digest=manifest.task_manifest_digest,
        raw_feature_names=manifest.exact_ordered_feature_names,
        storage_feature_names=manifest.clean_feature_names,
        target_name=manifest.target_column,
    )
    authored = {
        "program_id": "double_number",
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["number"],
        "nodes": [{
            "node_id": "double",
            "operator_id": "ADD",
            "input_refs": ["column:number", "column:number"],
            "output_type": "NUMERIC",
            "parameters": {},
        }],
        "output_node_id": "double",
        "rationale": "synthetic reference test",
        "parent_proposal_id": None,
    }
    program = parse_feature_program(mapping.resolve_program_payload(authored), origin=Origin.MODEL_AUTHORED)
    raw = bundle.to_dict()
    raw["feature_identity_map_dict"] = mapping.to_dict()
    raw["feature_identity_map_digest"] = mapping.digest
    raw["feature_program_dict"] = feature_program_to_dict(program)
    raw["feature_program_digest"] = program.digest
    reconstructed = reconstruct_worker_matrices(WorkerControlReferenceBundle.from_dict(raw))
    assert reconstructed.train_features[:, -1].tolist() == [2.0, 4.0, 6.0]
    assert reconstructed.feature_names[0] == "number"

    raw["feature_identity_map_digest"] = "0" * 64
    with pytest.raises(ValueError, match="mapping digest mismatch"):
        WorkerControlReferenceBundle.from_dict(raw)


def test_successor_schema_cannot_select_legacy_arff_path(successor_bundle: tuple[WorkerControlReferenceBundle, Path, Path]) -> None:
    bundle, _, _ = successor_bundle
    raw = bundle.to_dict()
    raw["materialization_manifest_path"] = None
    raw["materialized_artifact_path"] = None
    with pytest.raises(ValueError, match="requires materialization"):
        WorkerControlReferenceBundle.from_dict(raw)


def test_successor_rehashes_source_arff(successor_bundle: tuple[WorkerControlReferenceBundle, Path, Path]) -> None:
    bundle, source, _ = successor_bundle
    source.write_text(source.read_text() + "% changed\n", encoding="utf-8")
    with pytest.raises(MaterializationIntegrityError, match="Source ARFF"):
        reconstruct_worker_matrices(bundle)


def test_successor_rejects_wrong_task_and_raw_split_digest(successor_bundle: tuple[WorkerControlReferenceBundle, Path, Path]) -> None:
    bundle, _, _ = successor_bundle
    raw = bundle.to_dict()
    raw["task_manifest_digest"] = "c" * 64
    with pytest.raises(MaterializationIntegrityError, match="Task manifest"):
        reconstruct_worker_matrices(WorkerControlReferenceBundle.from_dict(raw))

    raw = bundle.to_dict()
    raw["split_manifest_digest"] = hashlib.sha256(Path(bundle.split_manifest_path).read_bytes()).hexdigest()
    with pytest.raises(MaterializationIntegrityError, match="Split manifest digest"):
        reconstruct_worker_matrices(WorkerControlReferenceBundle.from_dict(raw))


def test_successor_cannot_embed_row_ids(successor_bundle: tuple[WorkerControlReferenceBundle, Path, Path]) -> None:
    bundle, _, _ = successor_bundle
    raw = bundle.to_dict()
    raw["train_row_ids"] = ["0", "1"]
    with pytest.raises(ValueError, match="row IDs"):
        WorkerControlReferenceBundle.from_dict(raw)


def test_real_child_accepts_successor_reference_without_matrix_ipc(
    successor_bundle: tuple[WorkerControlReferenceBundle, Path, Path], tmp_path: Path
) -> None:
    bundle, _, _ = successor_bundle
    work = tmp_path / "worker"
    work.mkdir()
    bundle_file = work / "bundle.json"
    bundle_sha = bundle.to_file(bundle_file)
    assert bundle_file.stat().st_size < 4_000
    config: dict[str, object] = {"max_iter": 30}
    request = RealWorkerFitRequest(
        attempt_id="synthetic_attempt",
        planned_fit_id="synthetic_fit",
        execution_commitment_digest="d" * 64,
        learner_id="logistic_regression",
        adapter_contract_digest="e" * 64,
        estimator_configuration=config,
        estimator_configuration_digest=canonical_digest(config),
        task_manifest_digest=bundle.task_manifest_digest,
        split_manifest_digest=bundle.split_manifest_digest,
        seed=1,
        thread_limit=1,
        input_bundle_path=str(bundle_file),
        input_bundle_digest=bundle_sha,
        output_artifact_path=str(work / "model.joblib"),
        prediction_output_path=str(work / "predictions.json"),
        expected_prediction_kind=PredictionKind.PROBABILITY,
        expected_class_order=("0", "1"),
        evaluation_row_ids_digest=bundle.evaluation_row_ids_digest,
        launch_nonce="synthetic_nonce",
        work_dir=str(work),
    )
    create_test_only_intent(
        work_dir=work, request=request, test_run_id=tmp_path.name,
        test_identity="tests/v6/test_s24c_pre1_reconstruction.py::test_real_child_accepts_successor_reference_without_matrix_ipc",
        purpose="DIRECT_CHILD_REFERENCE_WORKER_TEST",
    )
    proc = subprocess.run(
        [sys.executable, "-m", "backend.automl.v6.gate6_real_worker_child", "--test-only-direct"],
        input=json.dumps(request.to_dict()),
        text=True,
        capture_output=True,
        timeout=30,
        env={**os.environ, "VIXANA_GATE6_LAUNCH_NONCE": "synthetic_nonce"},
    )
    response = json.loads(proc.stdout)
    assert proc.returncode == 0, proc.stderr
    assert response["status"] == "COMPLETED", proc.stderr
    prediction = WorkerPredictionPayload.from_file(work / "predictions.json")
    assert prediction.evaluation_row_ids == ("3", "4")


def test_real_child_rejects_unknown_bundle_schema_before_fit(
    successor_bundle: tuple[WorkerControlReferenceBundle, Path, Path], tmp_path: Path
) -> None:
    bundle, _, _ = successor_bundle
    work = tmp_path / "worker_unknown"
    work.mkdir()
    bundle_payload = bundle.to_dict()
    bundle_payload["schema_version"] = "vixana.v6.worker-control-reference-bundle/999.0"
    bundle_file = work / "bundle.json"
    bundle_file.write_text(json.dumps(bundle_payload), encoding="utf-8")
    config: dict[str, object] = {}
    request = RealWorkerFitRequest(
        attempt_id="unknown_attempt", planned_fit_id="unknown_fit",
        execution_commitment_digest="d" * 64, learner_id="logistic_regression",
        adapter_contract_digest="e" * 64, estimator_configuration=config,
        estimator_configuration_digest=canonical_digest(config),
        task_manifest_digest=bundle.task_manifest_digest,
        split_manifest_digest=bundle.split_manifest_digest, seed=1, thread_limit=1,
        input_bundle_path=str(bundle_file),
        input_bundle_digest=hashlib.sha256(bundle_file.read_bytes()).hexdigest(),
        output_artifact_path=str(work / "model.joblib"),
        prediction_output_path=str(work / "predictions.json"),
        expected_prediction_kind=PredictionKind.PROBABILITY,
        expected_class_order=("0", "1"),
        evaluation_row_ids_digest=bundle.evaluation_row_ids_digest,
        launch_nonce="unknown_nonce", work_dir=str(work),
    )
    proc = subprocess.run(
        [sys.executable, "-m", "backend.automl.v6.gate6_real_worker_child"],
        input=json.dumps(request.to_dict()), text=True, capture_output=True,
        timeout=30, env={**os.environ, "VIXANA_GATE6_LAUNCH_NONCE": "unknown_nonce"},
    )
    response = json.loads(proc.stdout)
    assert response["status"] == "INTEGRITY_FAILED"
    assert response["fit_called"] is False
