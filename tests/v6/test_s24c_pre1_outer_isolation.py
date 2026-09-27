"""Development-only proof that search code cannot open unmounted outer files."""

from __future__ import annotations

import subprocess
import sys
import hashlib
import json
import os
import time
from dataclasses import replace
from pathlib import Path

import pytest
import pyarrow.feather as feather
import shutil


@pytest.fixture(autouse=True)
def cleanup_outer_isolation_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

from backend.automl.v6 import successor_isolation as isolation
from backend.automl.v6.successor_isolation import (
    build_scoped_search_workspace,
    isolated_search_argv,
    qualify_isolation_readiness,
    seal_treatment_outcome,
    seal_outer_evaluation_capability,
)
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.authorization import ExecutionAuthorization, ExecutionGuard, WorkloadKind
from backend.automl.v6.contracts import EvaluationScope, PredictionKind
from backend.automl.v6.feature_identity import build_feature_identity_map
from backend.automl.v6.gate6_authority import (
    ExecutionCommitment, FitReplayState, Gate6AuthorizationError,
    Gate6ExecutionAuthority, Gate6ReceiptKind, Gate6ReceiptLedger,
    PlannedFit, WorkloadAuthorization, get_current_linux_boot_id,
)
from backend.automl.v6.gate6_resources import ResourceExecutionPolicy
from backend.automl.v6.gate6_types import DatasetRole, ExperimentSpecification, ExperimentalTier, ProtectedAccess
from backend.automl.v6.gate6_worker import (
    Gate6WorkerReconciler, RealWorkerFitRequest, ScriptedSubprocessCoordinator, WorkerExecutionMode,
    WorkerPredictionPayload, AttemptOutcome,
)
from backend.automl.v6.materialization import materialize_dataset
from backend.automl.v6.worker_reconstruction import WorkerControlReferenceBundle


def test_search_process_cannot_open_outer_file(tmp_path: Path) -> None:
    search = tmp_path / "search"
    search.mkdir()
    (search / "inner_only.txt").write_text("visible", encoding="utf-8")
    outer = tmp_path / "outer_only.txt"
    outer.write_text("SECRET_OUTER", encoding="utf-8")
    code = (
        "from pathlib import Path; "
        "assert Path('/work/inner_only.txt').read_text() == 'visible'; "
        f"assert not Path({str(outer)!r}).exists(); "
        "print('OUTER_INACCESSIBLE')"
    )
    proc = subprocess.run(
        isolated_search_argv(search, [sys.executable, "-c", code], allowed_files=("inner_only.txt",)),
        text=True, capture_output=True, timeout=10,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "OUTER_INACCESSIBLE"


def test_search_workspace_refuses_symlink(tmp_path: Path) -> None:
    search = tmp_path / "search"
    search.mkdir()
    (search / "escape").symlink_to(tmp_path)
    with pytest.raises(ValueError, match="symlink"):
        isolated_search_argv(search, [sys.executable, "-c", "pass"], allowed_files=("escape",))


def test_scoped_arrow_contains_only_inner_rows(tmp_path: Path) -> None:
    import json
    import pyarrow as pa

    full = tmp_path / "full.arrow"
    feather.write_feather(pa.table({"feature": [10, 11, 12, 13, 14, 99], "__target__": [0, 1, 0, 1, 0, 1]}), full)
    split = tmp_path / "full_split.json"
    split.write_text(json.dumps({
        "inner_fit_row_ids": ["0", "1", "2"],
        "inner_search_validation_row_ids": ["3", "4"],
        "outer_train_row_ids": ["0", "1", "2", "3", "4"],
        "outer_evaluation_row_ids": ["5"],
    }), encoding="utf-8")
    search = tmp_path / "search"
    result = build_scoped_search_workspace(full, split, search)
    assert result["outer_rows_in_scoped_artifact"] == 0
    assert feather.read_table(search / "search.arrow")["feature"].to_pylist() == [10, 11, 12, 13, 14]
    assert "outer_evaluation_row_ids" not in (search / "search_split.json").read_text()
    assert {p.name for p in search.iterdir()} == {"search.arrow", "search_split.json"}


def test_real_successor_child_fits_inside_inner_only_mount(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source.arff"
    source.write_text(
        "@relation scoped\n@attribute X numeric\n@attribute Y numeric\n"
        "@attribute class {0,1}\n@data\n"
        "1,1,0\n2,2,1\n3,2,0\n4,4,1\n5,5,0\n6,6,1\n",
        encoding="utf-8",
    )
    full_arrow = tmp_path / "full.arrow"
    full_manifest_path = tmp_path / "full_manifest.json"
    full_manifest, _ = materialize_dataset(
        arff_path=source, target_col="class", class_vocabulary=("0", "1"),
        snapshot_manifest_digest="a" * 64, task_manifest_digest="b" * 64,
        output_artifact_path=full_arrow, output_manifest_path=full_manifest_path,
    )
    split = tmp_path / "full_split.json"
    split.write_text(json.dumps({
        "inner_fit_row_ids": ["0", "1", "2", "3"],
        "inner_search_validation_row_ids": ["4"],
        "outer_train_row_ids": ["0", "1", "2", "3", "4"],
        "outer_evaluation_row_ids": ["5"],
    }), encoding="utf-8")
    search = tmp_path / "search"
    prepared = build_scoped_search_workspace(
        full_arrow, split, search, full_manifest_path=full_manifest_path
    )
    identities = build_feature_identity_map(
        task_id=1,
        scientific_source_digest=full_manifest.source_physical_dataset_sha256,
        task_manifest_digest=full_manifest.task_manifest_digest,
        raw_feature_names=full_manifest.exact_ordered_feature_names,
        storage_feature_names=full_manifest.clean_feature_names,
        target_name=full_manifest.target_column,
    )
    bundle = WorkerControlReferenceBundle(
        bundle_id="scoped_synthetic_search",
        scientific_source_snapshot_manifest_digest=full_manifest.source_dataset_snapshot_manifest_digest,
        scientific_source_artifact_sha256=full_manifest.source_physical_dataset_sha256,
        dataset_snapshot_id="scoped_synthetic",
        dataset_artifact_path="/forbidden/source.arff",
        task_manifest_digest=full_manifest.task_manifest_digest,
        target_column="class",
        class_vocabulary=("0", "1"),
        split_manifest_digest=prepared["scoped_split_digest"],
        split_manifest_path="/work/search_split.json",
        evaluation_scope=EvaluationScope.SEARCH,
        materialization_manifest_path="/work/search_manifest.json",
        materialization_manifest_digest=prepared["scoped_materialization_manifest_digest"],
        materialized_artifact_path="/work/search.arrow",
        materialized_artifact_sha256=prepared["scoped_arrow_sha256"],
        feature_identity_map_dict=identities.to_dict(),
        feature_identity_map_digest=identities.digest,
        search_scope_proof_path="/work/scope_proof.json",
        search_scope_proof_digest=prepared["scope_proof_digest"],
    )
    (search / "input_bundle.json").write_text(json.dumps(bundle.to_dict()), encoding="utf-8")
    config = {"max_iter": 30}
    policy = replace(
        ResourceExecutionPolicy.default_policy(),
        max_input_materialization_bytes=1024 * 1024 * 1024,
        max_control_bundle_bytes=32 * 1024 * 1024,
        policy_version="2.0.0",
        schema_version="vixana.v6.resource-execution-policy/2.0",
    )
    specification = ExperimentSpecification(
        experiment_id="synthetic_isolation_test", specification_version="1.0.0",
        tier=ExperimentalTier.ADAPTER_RUNTIME_SMOKE,
        hypothesis="Synthetic scoped worker proof", dataset_role=DatasetRole.DEVELOPMENT,
        task_manifest_ids=("openml_task_1",), split_manifest_ids=("split_1",),
        architecture_identities=("v6_synthetic",), policy_identities=(("runner", "synthetic"),),
        statistical_plan_digest=canonical_digest({"synthetic": "stat"}),
        resource_policy_digest=policy.digest,
        permitted_claims=("OPERATIONAL_TEST",),
        forbidden_downstream_uses=("CONFIRMATORY_INFERENCE",),
        comparability_group="synthetic", scientific_evidence=False,
    )
    planned_fit = PlannedFit(
        planned_fit_id="scoped_fit", learner_id="logistic_regression",
        adapter_contract_digest="d" * 64,
        task_manifest_digest="b" * 64,
        split_manifest_digest=prepared["scoped_split_digest"],
        estimator_configuration_digest=canonical_digest(config), seed=1,
    )
    authorization = WorkloadAuthorization(
        workload_authorization_id="synthetic_scoped_auth",
        experiment_specification_digest=specification.digest,
        planned_fits=(planned_fit,), resource_execution_policy_digest=policy.digest,
        protected_access=ProtectedAccess.NONE, network_allowed=False,
        live_ollama_capability_digest=None, purpose="synthetic isolation test",
        issuer="test", user_authorized=True, evidence_ref="synthetic-only",
    )
    base = ExecutionAuthorization(
        authorization_id="auth_v6_synthetic_scoped_base", declared_run_id="synthetic_scoped_run",
        issuer="test", scope_digest=specification.digest,
        allowed_workloads=(WorkloadKind.REAL_FIT,), user_authorized=True,
        evidence_ref="synthetic-only",
    )
    decision = ExecutionGuard().require(
        WorkloadKind.REAL_FIT, base, run_id="synthetic_scoped_run", scope_digest=specification.digest
    )
    commitment = ExecutionCommitment(
        commitment_id="synthetic_scoped_commitment",
        experiment_specification_digest=specification.digest,
        authorization_digest=authorization.digest,
        planned_attempt_ids=("scoped_fit",),
        resource_execution_policy_digest=policy.digest,
        protected_access=ProtectedAccess.NONE,
        base_authorization_decision_id=decision.decision_id,
        scripted=False,
    )
    authority = Gate6ExecutionAuthority(receipt_directory=tmp_path / "ledger")
    authority.register_execution_commitment(
        specification=specification, authorization=authorization,
        commitment=commitment, base_authorization=base, policy=policy,
        run_id="synthetic_scoped_run", task_id=1, task_manifest_digest="b" * 64,
    )
    coordinator = ScriptedSubprocessCoordinator(authority=authority, policy=policy)
    readiness_path = tmp_path / "isolation_readiness.json"
    readiness = qualify_isolation_readiness(readiness_path)
    req = RealWorkerFitRequest(
        attempt_id="scoped_attempt", planned_fit_id="scoped_fit",
        execution_commitment_digest=commitment.digest,
        learner_id="logistic_regression", adapter_contract_digest="d" * 64,
        estimator_configuration=config, estimator_configuration_digest=canonical_digest(config),
        task_manifest_digest="b" * 64, split_manifest_digest=prepared["scoped_split_digest"],
        seed=1, thread_limit=1,
        input_bundle_path=str(search / "input_bundle.json"),
        input_bundle_digest=hashlib.sha256((search / "input_bundle.json").read_bytes()).hexdigest(),
        output_artifact_path=str(search / "model.joblib"),
        prediction_output_path=str(search / "predictions.json"),
        expected_prediction_kind=PredictionKind.PROBABILITY,
        expected_class_order=("0", "1"),
        evaluation_row_ids_digest=hashlib.sha256(json.dumps(["4"]).encode()).hexdigest(),
        launch_nonce="scoped_nonce", work_dir=str(search),
    )
    with pytest.raises(Gate6AuthorizationError, match="OS isolation"):
        coordinator.execute(
            commitment=commitment, planned_action_id="scoped_fit",
            artifact_path=search / "model.joblib", work_dir=search,
            mode=WorkerExecutionMode.REAL_FIT, real_request=req,
        )
    with pytest.raises(Gate6AuthorizationError, match="readiness"):
        coordinator.execute(
            commitment=commitment, planned_action_id="scoped_fit",
            artifact_path=search / "model.joblib", work_dir=search,
            mode=WorkerExecutionMode.REAL_FIT, real_request=req,
            isolated_search_workspace=search,
        )
    with pytest.raises(ValueError, match="digest"):
        coordinator.execute(
            commitment=commitment, planned_action_id="scoped_fit",
            artifact_path=search / "model.joblib", work_dir=search,
            mode=WorkerExecutionMode.REAL_FIT, real_request=req,
            isolated_search_workspace=search,
            isolation_readiness_path=readiness_path,
            expected_isolation_readiness_digest="0" * 64,
        )
    original_probe = isolation._run_isolation_probe

    def unavailable_probe(_primitive: dict[str, object]) -> tuple[str, ...]:
        raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: synthetic host failure")

    monkeypatch.setattr(isolation, "_run_isolation_probe", unavailable_probe)
    with pytest.raises(RuntimeError, match="synthetic host failure"):
        coordinator.execute(
            commitment=commitment, planned_action_id="scoped_fit",
            artifact_path=search / "model.joblib", work_dir=search,
            mode=WorkerExecutionMode.REAL_FIT, real_request=req,
            isolated_search_workspace=search,
            isolation_readiness_path=readiness_path,
            expected_isolation_readiness_digest=readiness.digest,
        )
    monkeypatch.setattr(isolation, "_run_isolation_probe", original_probe)
    assert authority.get_attempt_replay_state("scoped_fit") is FitReplayState.UNSTARTED
    evidence = coordinator.execute(
        commitment=commitment, planned_action_id="scoped_fit",
        artifact_path=search / "model.joblib", work_dir=search,
        mode=WorkerExecutionMode.REAL_FIT, real_request=req,
        isolated_search_workspace=search,
        isolation_readiness_path=readiness_path,
        expected_isolation_readiness_digest=readiness.digest,
    )
    assert evidence.outcome is AttemptOutcome.COMPLETED, evidence.reason_code
    assert evidence.started_receipt.worker_identity == "gate6_real_worker_child_isolated_search/1.0"
    prediction = WorkerPredictionPayload.from_file(search / "predictions.json")
    assert prediction.evaluation_row_ids == ("4",)
    assert not Path("/forbidden/source.arff").exists()
    assert "outer_evaluation_row_ids" not in (search / "search_split.json").read_text()

    freeze_path = tmp_path / "treatment_outcome_frozen.json"
    capability_path = tmp_path / "outer_capability.json"
    outer_planned_fit = replace(
        planned_fit, planned_fit_id="outer_fit",
        split_manifest_digest=canonical_digest(json.loads(split.read_text())),
    )
    outer_authorization = replace(
        authorization, workload_authorization_id="synthetic_outer_auth",
        planned_fits=(outer_planned_fit,), protected_access=ProtectedAccess.PROMOTION,
        purpose="synthetic post-freeze outer evaluation",
    )
    outer_commitment = replace(
        commitment, commitment_id="synthetic_outer_commitment",
        authorization_digest=outer_authorization.digest,
        planned_attempt_ids=("outer_fit",), protected_access=ProtectedAccess.PROMOTION,
    )
    authority.register_execution_commitment(
        specification=specification, authorization=outer_authorization,
        commitment=outer_commitment, base_authorization=base, policy=policy,
        run_id="synthetic_scoped_run", task_id=1, task_manifest_digest="b" * 64,
    )
    with pytest.raises(FileNotFoundError):
        seal_outer_evaluation_capability(
            freeze_receipt_path=freeze_path,
            expected_freeze_digest="0" * 64,
            authority=authority, outer_commitment=outer_commitment,
            full_manifest_path=full_manifest_path,
            full_split_path=split,
            search_scope_proof_path=search / "scope_proof.json",
            capability_path=capability_path,
            trusted_root=tmp_path,
        )
    assert not capability_path.exists()
    frozen_digest = seal_treatment_outcome(
        task_id=1, task_manifest_digest=full_manifest.task_manifest_digest,
        search_scope_proof_digest=prepared["scope_proof_digest"],
        arm2_state="SEARCH_SUCCESS_K8", arm3_state="FALLBACK_MODEL_VALID_YIELD",
        selected_program_digests=(None, None), receipt_path=freeze_path,
    )
    with pytest.raises(ValueError, match="registered promotion commitment"):
        seal_outer_evaluation_capability(
            freeze_receipt_path=freeze_path,
            expected_freeze_digest=frozen_digest,
            authority=authority,
            outer_commitment=replace(outer_commitment, commitment_id="forged_outer_commitment"),
            full_manifest_path=full_manifest_path,
            full_split_path=split,
            search_scope_proof_path=search / "scope_proof.json",
            capability_path=capability_path,
            trusted_root=tmp_path,
        )
    assert not capability_path.exists()
    outer_capability = seal_outer_evaluation_capability(
        freeze_receipt_path=freeze_path,
        expected_freeze_digest=frozen_digest,
        authority=authority, outer_commitment=outer_commitment,
        full_manifest_path=full_manifest_path,
        full_split_path=split,
        search_scope_proof_path=search / "scope_proof.json",
        capability_path=capability_path,
        trusted_root=tmp_path,
    )
    assert outer_capability.scope == "OUTER_EVALUATION_SCOPE"
    assert outer_capability.frozen_treatment_digest == frozen_digest
    outer = tmp_path / "outer"
    outer.mkdir()
    outer_bundle = WorkerControlReferenceBundle(
        bundle_id="scoped_synthetic_outer",
        scientific_source_snapshot_manifest_digest=full_manifest.source_dataset_snapshot_manifest_digest,
        scientific_source_artifact_sha256=full_manifest.source_physical_dataset_sha256,
        dataset_snapshot_id="scoped_synthetic",
        dataset_artifact_path=str(source),
        task_manifest_digest=full_manifest.task_manifest_digest,
        target_column="class", class_vocabulary=("0", "1"),
        split_manifest_digest=outer_capability.source_split_digest,
        split_manifest_path=str(split),
        evaluation_scope=EvaluationScope.PROMOTION,
        materialization_manifest_path=str(full_manifest_path),
        materialization_manifest_digest=outer_capability.source_materialization_manifest_digest,
        materialized_artifact_path=str(full_arrow),
        materialized_artifact_sha256=outer_capability.source_arrow_sha256,
        feature_identity_map_dict=identities.to_dict(),
        feature_identity_map_digest=identities.digest,
        outer_capability_path=str(capability_path),
        outer_capability_digest=outer_capability.digest,
        treatment_freeze_path=str(freeze_path),
        execution_commitment_id=outer_commitment.digest,
    )
    with pytest.raises(ValueError, match="frozen treatment capability"):
        replace(
            outer_bundle, outer_capability_path=None,
            outer_capability_digest=None, treatment_freeze_path=None,
        )
    from backend.automl.v6.worker_reconstruction import reconstruct_worker_matrices
    with pytest.raises(ValueError, match="outer capability or treatment freeze identity mismatch"):
        reconstruct_worker_matrices(replace(outer_bundle, outer_capability_digest="0" * 64))
    outer_bundle_digest = outer_bundle.to_file(outer / "input_bundle.json")
    outer_req = RealWorkerFitRequest(
        attempt_id="outer_attempt", planned_fit_id="outer_fit",
        execution_commitment_digest=outer_commitment.digest,
        learner_id="logistic_regression", adapter_contract_digest="d" * 64,
        estimator_configuration=config, estimator_configuration_digest=canonical_digest(config),
        task_manifest_digest="b" * 64, split_manifest_digest=outer_capability.source_split_digest,
        seed=1, thread_limit=1,
        input_bundle_path=str(outer / "input_bundle.json"),
        input_bundle_digest=outer_bundle_digest,
        output_artifact_path=str(outer / "model.joblib"),
        prediction_output_path=str(outer / "predictions.json"),
        expected_prediction_kind=PredictionKind.PROBABILITY,
        expected_class_order=("0", "1"),
        evaluation_row_ids_digest=outer_bundle.evaluation_row_ids_digest,
        launch_nonce="outer_nonce", work_dir=str(outer),
    )
    from backend.automl.v6.physical_fit_provenance import create_test_only_intent
    create_test_only_intent(
        work_dir=outer, request=outer_req, test_run_id=tmp_path.name,
        test_identity="tests/v6/test_s24c_pre1_outer_isolation.py::test_real_successor_child_fits_inside_inner_only_mount",
        purpose="DIRECT_CHILD_SYNTHETIC_OUTER_TEST",
    )
    outer_proc = subprocess.run(
        [sys.executable, "-m", "backend.automl.v6.gate6_real_worker_child", "--test-only-direct"],
        input=json.dumps(outer_req.to_dict()), text=True, capture_output=True,
        timeout=30, env={**os.environ, "VIXANA_GATE6_LAUNCH_NONCE": "outer_nonce"},
    )
    assert outer_proc.returncode == 0, outer_proc.stderr
    assert json.loads(outer_proc.stdout)["status"] == "COMPLETED", outer_proc.stderr
    assert WorkerPredictionPayload.from_file(outer / "predictions.json").evaluation_row_ids == ("5",)

    # Qualify an actual coordinator SIGKILL after the isolated child crosses
    # its durable fit boundary. The worker is never launched a second time.
    crash_search = tmp_path / "search_crash"
    build_scoped_search_workspace(full_arrow, split, crash_search, full_manifest_path=full_manifest_path)
    (crash_search / "input_bundle.json").write_text(json.dumps(bundle.to_dict()), encoding="utf-8")
    crash_config = {"n_estimators": 5000, "n_jobs": 1}
    crash_fit = replace(
        planned_fit, planned_fit_id="scoped_crash_fit", learner_id="extra_trees",
        estimator_configuration_digest=canonical_digest(crash_config),
    )
    crash_authorization = replace(
        authorization, workload_authorization_id="synthetic_scoped_crash_auth",
        planned_fits=(crash_fit,),
    )
    crash_commitment = replace(
        commitment, commitment_id="synthetic_scoped_crash_commitment",
        authorization_digest=crash_authorization.digest,
        planned_attempt_ids=("scoped_crash_fit",),
    )
    authority.register_execution_commitment(
        specification=specification, authorization=crash_authorization,
        commitment=crash_commitment, base_authorization=base, policy=policy,
        run_id="synthetic_scoped_run", task_id=1, task_manifest_digest="b" * 64,
    )
    crash_req = replace(
        req, attempt_id="scoped_crash_attempt", planned_fit_id="scoped_crash_fit",
        execution_commitment_digest=crash_commitment.digest,
        learner_id="extra_trees",
        estimator_configuration=crash_config,
        estimator_configuration_digest=canonical_digest(crash_config),
        input_bundle_path=str(crash_search / "input_bundle.json"),
        input_bundle_digest=hashlib.sha256((crash_search / "input_bundle.json").read_bytes()).hexdigest(),
        output_artifact_path=str(crash_search / "model.joblib"),
        prediction_output_path=str(crash_search / "predictions.json"),
        work_dir=str(crash_search),
    )
    request_path = tmp_path / "crash_coordinator_request.json"
    request_path.write_text(json.dumps(crash_req.to_dict()), encoding="utf-8")
    script = """
import json, sys
from pathlib import Path
from dataclasses import replace
from backend.automl.v6.gate6_authority import Gate6ExecutionAuthority, Gate6ReceiptLedger
from backend.automl.v6.gate6_resources import ResourceExecutionPolicy
from backend.automl.v6.gate6_worker import RealWorkerFitRequest, ScriptedSubprocessCoordinator, WorkerExecutionMode
policy = replace(ResourceExecutionPolicy.default_policy(), max_input_materialization_bytes=1024 * 1024 * 1024, max_control_bundle_bytes=32 * 1024 * 1024, policy_version="2.0.0", schema_version="vixana.v6.resource-execution-policy/2.0")
ledger = Gate6ReceiptLedger(receipt_directory=Path(sys.argv[1]))
authority = Gate6ExecutionAuthority.reconstruct(ledger, policies_by_digest={policy.digest: policy})
commitment = authority.get_commitment(sys.argv[2])
request = RealWorkerFitRequest.from_dict(json.loads(Path(sys.argv[3]).read_text()))
workspace = Path(sys.argv[4])
ScriptedSubprocessCoordinator(authority=authority, policy=policy).execute(
    commitment=commitment, planned_action_id=request.planned_fit_id,
    artifact_path=Path(request.output_artifact_path), work_dir=workspace,
    mode=WorkerExecutionMode.REAL_FIT, real_request=request,
    isolated_search_workspace=workspace,
    isolation_readiness_path=Path(sys.argv[5]),
    expected_isolation_readiness_digest=sys.argv[6],
)
"""
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(tmp_path / "ledger"),
         crash_commitment.digest, str(request_path), str(crash_search),
         str(readiness_path), readiness.digest],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    fit_start_marker = crash_search / "fit_started.json"
    try:
        deadline = time.monotonic() + 15
        while not fit_start_marker.exists() and time.monotonic() < deadline:
            if process.poll() is not None:
                stdout, stderr = process.communicate()
                pytest.fail(f"crash coordinator exited before fit start: {stdout} {stderr}")
            time.sleep(0.01)
        assert fit_start_marker.exists(), "isolated child never entered fit"
        assert not (crash_search / "fit_completed.json").exists()
        process.kill()
        assert process.wait(timeout=5) != 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
    ledger = Gate6ReceiptLedger(receipt_directory=tmp_path / "ledger")
    recovered = Gate6ExecutionAuthority.reconstruct(
        ledger, policies_by_digest={policy.digest: policy},
        current_boot_id=get_current_linux_boot_id(),
    )
    assert recovered.get_attempt_replay_state("scoped_crash_fit") is FitReplayState.CONSUMED_UNFINISHED
    observation, terminal_receipt = Gate6WorkerReconciler(
        current_boot_id=get_current_linux_boot_id(), timeout_seconds=3,
    ).reconcile_attempt(recovered, crash_commitment, "scoped_crash_fit")
    assert observation.resolved
    assert terminal_receipt is not None
    assert recovered.get_attempt_replay_state("scoped_crash_fit") is FitReplayState.FINISHED
    assert not recovered.is_attempt_available("scoped_crash_fit")
    with pytest.raises(Gate6AuthorizationError):
        recovered.prepare_launch_intent(
            commitment=crash_commitment, planned_fit_id="scoped_crash_fit", policy=policy,
        )
    assert sum(r.kind is Gate6ReceiptKind.FIT_ATTEMPT_STARTED for r in ledger.receipts) == 2

    # Kill the real coordinator at two further durable boundaries. The child
    # has completed its fit, serialization, prediction, and reload checks.
    postfit_script = """
import json, os, signal, sys
from pathlib import Path
from dataclasses import replace
from backend.automl.v6.gate6_authority import Gate6ExecutionAuthority, Gate6ReceiptLedger
from backend.automl.v6.gate6_resources import ResourceExecutionPolicy
from backend.automl.v6.gate6_worker import RealWorkerFitRequest, ScriptedSubprocessCoordinator, WorkerExecutionMode
policy = replace(ResourceExecutionPolicy.default_policy(), max_input_materialization_bytes=1024 * 1024 * 1024, max_control_bundle_bytes=32 * 1024 * 1024, policy_version="2.0.0", schema_version="vixana.v6.resource-execution-policy/2.0")
authority = Gate6ExecutionAuthority.reconstruct(
    Gate6ReceiptLedger(receipt_directory=Path(sys.argv[1])),
    policies_by_digest={policy.digest: policy},
)
commitment = authority.get_commitment(sys.argv[2])
request = RealWorkerFitRequest.from_dict(json.loads(Path(sys.argv[3]).read_text()))
workspace = Path(sys.argv[4])
def kill_now(*args, **kwargs):
    os.kill(os.getpid(), signal.SIGKILL)
if sys.argv[5] == 'after_intent':
    original_prepare = authority.prepare_launch_intent
    def kill_after_intent(*args, **kwargs):
        original_prepare(*args, **kwargs)
        kill_now()
    authority.prepare_launch_intent = kill_after_intent
if sys.argv[5] == 'after_popen_before_started':
    def kill_before_started(*args, **kwargs):
        identity = kwargs.get('physical_identity')
        Path(sys.argv[6]).write_text(str(identity.worker_pid if identity is not None else 'missing'))
        kill_now()
    authority.start_attempt = kill_before_started
if sys.argv[5] == 'before_finish':
    authority.finish_attempt = kill_now
coordinator = ScriptedSubprocessCoordinator(authority=authority, policy=policy)
if sys.argv[5] == 'after_finish':
    coordinator._record_terminal = kill_now
coordinator.execute(
    commitment=commitment, planned_action_id=request.planned_fit_id,
    artifact_path=Path(request.output_artifact_path), work_dir=workspace,
    mode=WorkerExecutionMode.REAL_FIT, real_request=request,
    isolated_search_workspace=workspace,
    isolation_readiness_path=Path(sys.argv[7]),
    expected_isolation_readiness_digest=sys.argv[8],
)
"""
    for fault_point in (
        "after_intent", "after_popen_before_started", "before_finish", "after_finish"
    ):
        authority = Gate6ExecutionAuthority.reconstruct(
            Gate6ReceiptLedger(receipt_directory=tmp_path / "ledger"),
            policies_by_digest={policy.digest: policy},
            current_boot_id=get_current_linux_boot_id(),
        )
        fit_id = f"scoped_{fault_point}_fit"
        postfit_search = tmp_path / f"search_{fault_point}"
        build_scoped_search_workspace(full_arrow, split, postfit_search, full_manifest_path=full_manifest_path)
        (postfit_search / "input_bundle.json").write_text(json.dumps(bundle.to_dict()), encoding="utf-8")
        postfit_fit = replace(planned_fit, planned_fit_id=fit_id)
        postfit_auth = replace(
            authorization, workload_authorization_id=f"synthetic_{fault_point}_auth",
            planned_fits=(postfit_fit,),
        )
        postfit_commitment = replace(
            commitment, commitment_id=f"synthetic_{fault_point}_commitment",
            authorization_digest=postfit_auth.digest, planned_attempt_ids=(fit_id,),
        )
        authority.register_execution_commitment(
            specification=specification, authorization=postfit_auth,
            commitment=postfit_commitment, base_authorization=base, policy=policy,
            run_id="synthetic_scoped_run", task_id=1, task_manifest_digest="b" * 64,
        )
        postfit_req = replace(
            req, attempt_id=f"{fault_point}_attempt", planned_fit_id=fit_id,
            execution_commitment_digest=postfit_commitment.digest,
            input_bundle_path=str(postfit_search / "input_bundle.json"),
            input_bundle_digest=hashlib.sha256((postfit_search / "input_bundle.json").read_bytes()).hexdigest(),
            output_artifact_path=str(postfit_search / "model.joblib"),
            prediction_output_path=str(postfit_search / "predictions.json"),
            work_dir=str(postfit_search),
        )
        postfit_request_path = tmp_path / f"{fault_point}_request.json"
        postfit_request_path.write_text(json.dumps(postfit_req.to_dict()), encoding="utf-8")
        killed = subprocess.run(
            [sys.executable, "-c", postfit_script, str(tmp_path / "ledger"),
             postfit_commitment.digest, str(postfit_request_path), str(postfit_search),
             fault_point, str(tmp_path / f"{fault_point}_popen_pid.txt"),
             str(readiness_path), readiness.digest],
            capture_output=True, text=True, timeout=30,
        )
        assert killed.returncode == -9, killed.stderr
        restarted = Gate6ExecutionAuthority.reconstruct(
            Gate6ReceiptLedger(receipt_directory=tmp_path / "ledger"),
            policies_by_digest={policy.digest: policy},
            current_boot_id=get_current_linux_boot_id(),
        )
        if fault_point in {"after_intent", "after_popen_before_started"}:
            assert restarted.get_attempt_replay_state(fit_id) is FitReplayState.AMBIGUOUS_LAUNCH_QUARANTINE
            assert not (postfit_search / "fit_started.json").exists()
            if fault_point == "after_popen_before_started":
                assert (tmp_path / f"{fault_point}_popen_pid.txt").read_text().isdigit()
        else:
            assert (postfit_search / "fit_started.json").exists()
            assert (postfit_search / "fit_completed.json").exists()
        if fault_point == "before_finish":
            assert restarted.get_attempt_replay_state(fit_id) is FitReplayState.CONSUMED_UNFINISHED
            observation, receipt = Gate6WorkerReconciler(
                current_boot_id=get_current_linux_boot_id(), timeout_seconds=3,
            ).reconcile_attempt(restarted, postfit_commitment, fit_id)
            assert observation.resolved and receipt is not None
        if fault_point in {"before_finish", "after_finish"}:
            assert restarted.get_attempt_replay_state(fit_id) is FitReplayState.FINISHED
        assert not restarted.is_attempt_available(fit_id)
        with pytest.raises(Gate6AuthorizationError):
            restarted.prepare_launch_intent(
                commitment=postfit_commitment, planned_fit_id=fit_id, policy=policy,
            )
    final_ledger = Gate6ReceiptLedger(receipt_directory=tmp_path / "ledger")
    assert sum(r.kind is Gate6ReceiptKind.FIT_ATTEMPT_STARTED for r in final_ledger.receipts) == 4
