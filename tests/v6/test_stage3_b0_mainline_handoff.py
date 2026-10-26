"""No-fit adversarial checks of production Mainline and Gate 6 boundaries.

Every fixture here is synthetic. No test registers a protected workload,
launches a worker, calls an adapter fit, or promotes test evidence.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from sklearn.metrics import roc_auc_score

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import (
    EvaluationScope, FitLineage, MetricDirection, MetricSpec, PredictionBlock,
    PredictionKind, TaskSpec, TaskType,
)
from backend.automl.v6.gate6_authority import (
    ExecutionCommitment, Gate6AuthorizationError, Gate6ExecutionAuthority,
    Gate6ReceiptLedger, PlannedFit, WorkloadAuthorization,
)
from backend.automl.v6.gate6_resources import (
    MemoryEnforcementMode, MemoryMeasurementScope, ResourceExecutionPolicy,
)
from backend.automl.v6.gate6_types import ProtectedAccess
from backend.automl.v6.gate6_worker import (
    RealWorkerFitRequest, ScriptedSubprocessCoordinator, WorkerInputBundle, WorkerPredictionPayload,
    align_probability_columns,
)
from backend.automl.v6.learner_adapters import resolve_learner_adapter
from backend.automl.v6.stage3_b0_mainline_handoff import (
    B0CoreHandoff, B0_PLANNED_FIT_IDS, derive_b0_slot_seed,
    validate_b0_planned_fits, validate_b0_probability_block,
)
from backend.automl.v6.v6_mainline import (
    V6MainlineError, V6MainlineOrchestrator, _resolve_authorized_run_seed,
)
from backend.automl.v6.v6_mainline_contracts import (
    CandidateTierTag, RepresentationKind, V6MainlineCandidateEvidence,
    V6MainlinePredictionExport, V6MainlineRunResult, V6MainlineState,
)
from backend.automl.v6.v6_mainline_prediction_export import (
    _validate_class_probability_payload, build_mainline_prediction_export,
)
from tools.release_engineering.stage3_benchmark_receipts import pending_core_prediction_references
from tests.v6.test_v6_mainline_core import (
    _build_test_authorization, _build_test_role_assignment, _build_test_split,
)


def _d(value: str) -> str:
    return canonical_digest(value)


def _policy(**changes: object) -> ResourceExecutionPolicy:
    base = ResourceExecutionPolicy(
        cpu_threads=2, per_attempt_wall_seconds=20.0, batch_wall_seconds=300.0,
        cancellation_grace_seconds=2.0, memory_threshold_bytes=4096 * 1024**2,
        memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        max_artifact_bytes=20 * 1024**2, max_cache_bytes=40 * 1024**2,
        finalization_reserve_seconds=30.0,
        thread_environment=(("OMP_NUM_THREADS", "2"), ("MKL_NUM_THREADS", "2"),
                            ("OPENBLAS_NUM_THREADS", "2"), ("VECLIB_MAXIMUM_THREADS", "2"),
                            ("NUMEXPR_NUM_THREADS", "2")),
    )
    return replace(base, **changes)


def _task() -> TaskSpec:
    return TaskSpec(
        task_id="168757", task_type=TaskType.BINARY, target_column="class",
        metric=MetricSpec("roc_auc", MetricDirection.FAVOR_HIGHER, "b0_proposal", "ROC-AUC"),
        class_labels=("good", "bad"),
    )


def _b0_contract(policy: ResourceExecutionPolicy) -> tuple[B0CoreHandoff, SimpleNamespace]:
    slot = SimpleNamespace(
        openml_task_id=168757, outer_repeat=0, outer_fold=0,
        inner_seed=derive_b0_slot_seed(42, task_id=168757, comparator="VIXANA_CORE", repeat=0, fold=0),
        outer_train_row_ids=tuple(f"train_{i}" for i in range(900)),
        outer_evaluation_row_ids=tuple(f"eval_{i}" for i in range(100)),
        task_manifest_digest=_d("task"), snapshot_manifest_digest=_d("snapshot"),
        digest=_d("nested"),
        outer_train_ordered_rows_digest=canonical_digest({"rows": tuple(f"train_{i}" for i in range(900))}),
        outer_evaluation_ordered_rows_digest=canonical_digest({"rows": tuple(f"eval_{i}" for i in range(100))}),
    )
    root = 42  # Synthetic fixture; this value also matches the owner-selected smoke seed.
    contract = B0CoreHandoff(
        root_seed=root,
        derived_seed=derive_b0_slot_seed(root, task_id=168757, comparator="VIXANA_CORE", repeat=0, fold=0),
        policy_digest=policy.digest,
        seed_approval_digest=_d("synthetic-seed-approval"),
        resource_approval_digest=_d("synthetic-resource-approval"),
        positive_class_approval_digest=_d("synthetic-class-approval"),
        expires_at_unix_ms=4102444800000,
        dataset_admission_digest=_d("synthetic-dataset-admission"),
        task_spec_digest=_task().digest,
        task_manifest_digest=slot.task_manifest_digest,
        snapshot_manifest_digest=slot.snapshot_manifest_digest,
        nested_split_digest=slot.digest,
        outer_train_rows_digest=slot.outer_train_ordered_rows_digest,
        outer_evaluation_rows_digest=slot.outer_evaluation_ordered_rows_digest,
        official_split_digest=_d("synthetic-official-split"),
    )
    return contract, slot


def _synthetic_authority(policy: ResourceExecutionPolicy, tmp_path: Path):
    fit = PlannedFit(
        planned_fit_id="finalist_refit_eval", learner_id="logistic_regression",
        adapter_contract_digest=_d("adapter"), task_manifest_digest=_d("task"),
        split_manifest_digest=_d("split"),
        estimator_configuration_digest=canonical_digest({"synthetic": True}), seed=7,
    )
    auth = WorkloadAuthorization(
        workload_authorization_id="synthetic_unregistered", experiment_specification_digest=_d("spec"),
        planned_fits=(fit,), resource_execution_policy_digest=policy.digest,
        protected_access=ProtectedAccess.NONE, network_allowed=False,
        live_ollama_capability_digest=None, purpose="SYNTHETIC_NO_FIT_ONLY",
        issuer="test-double", user_authorized=True, evidence_ref="synthetic-fixture",
    )
    commitment = ExecutionCommitment(
        commitment_id="synthetic_unregistered", experiment_specification_digest=auth.experiment_specification_digest,
        authorization_digest=auth.digest, planned_attempt_ids=(fit.planned_fit_id,),
        resource_execution_policy_digest=policy.digest, protected_access=ProtectedAccess.NONE,
        base_authorization_decision_id="decision_synthetic_only", scripted=False,
    )
    authority = Gate6ExecutionAuthority(ledger=Gate6ReceiptLedger(receipt_directory=tmp_path))
    authority.register_resource_policy(policy)
    return authority, auth, commitment


def test_credit_g_seed_and_exact_slot_policy_are_explicit():
    policy = _policy()
    handoff, slot = _b0_contract(policy)
    handoff.validate(task_spec=_task(), split=slot, policy=policy)
    assert handoff.derived_seed == 999734655
    assert handoff.positive_class == "bad"


def test_b0_handoff_uses_registered_policy_identity_not_proposed_smoke_defaults():
    policy = _policy(
        cpu_threads=3, memory_threshold_bytes=6 * 1024**3,
        batch_wall_seconds=700.0,
    )
    handoff, slot = _b0_contract(policy)
    handoff.validate(task_spec=_task(), split=slot, policy=policy)


@pytest.mark.parametrize("change", [
    {"cpu_threads": 4}, {"memory_threshold_bytes": 8 * 1024**3},
    {"batch_wall_seconds": 600}, {"memory_mode": MemoryEnforcementMode.MEASURE_ONLY},
    {"memory_mode": MemoryEnforcementMode.BEST_EFFORT_LIMIT},
    {"thread_environment": (("OMP_NUM_THREADS", "4"),)},
])
def test_credit_g_rejects_resource_drift(change):
    approved = _policy()
    handoff, slot = _b0_contract(approved)
    with pytest.raises(ValueError, match="policy|memory|thread"):
        handoff.validate(task_spec=_task(), split=slot, policy=_policy(**change))


@pytest.mark.parametrize("mutation", [
    {"openml_task_id": 7593}, {"outer_fold": 1},
    {"outer_evaluation_row_ids": ("wrong",) * 100},
    {"outer_evaluation_ordered_rows_digest": _d("wrong")},
])
def test_credit_g_rejects_task_fold_or_row_drift(mutation):
    policy = _policy()
    handoff, slot = _b0_contract(policy)
    for key, value in mutation.items():
        setattr(slot, key, value)
    with pytest.raises(ValueError):
        handoff.validate(task_spec=_task(), split=slot, policy=policy)


def test_missing_root_or_wrong_derived_seed_is_rejected():
    policy = _policy()
    handoff, _ = _b0_contract(policy)
    with pytest.raises(ValueError, match="root seed"):
        replace(handoff, root_seed=None)
    with pytest.raises(ValueError, match="derived seed"):
        replace(handoff, derived_seed=handoff.derived_seed + 1)
    with pytest.raises(ValueError, match="expired"):
        handoff.require_current(now_unix_ms=handoff.expires_at_unix_ms)


def test_mainline_seed_comes_from_b0_lineage_or_registered_fit_plan(tmp_path):
    policy = _policy()
    handoff, _slot = _b0_contract(policy)
    assert _resolve_authorized_run_seed(SimpleNamespace(planned_fits=()), handoff) == handoff.derived_seed

    authority, auth, _commitment = _synthetic_authority(policy, tmp_path)
    assert _resolve_authorized_run_seed(auth, None) == auth.planned_fits[0].seed
    mixed = replace(auth, planned_fits=(auth.planned_fits[0], replace(
        auth.planned_fits[0], planned_fit_id="second", seed=auth.planned_fits[0].seed + 1)))
    with pytest.raises(V6MainlineError, match="explicit seed"):
        _resolve_authorized_run_seed(mixed, None)


def test_b0_mainline_cannot_report_complete_while_external_validation_is_pending():
    export = V6MainlinePredictionExport(
        block=_block(), task_id="168757", comparator="VIXANA_CORE", metric_id="roc_auc",
        positive_class="bad", finalist_id="synthetic_no_fit",
        planned_fit_id="finalist_refit_eval", authorization_digest=_d("auth"),
        commitment_digest=_d("commitment"), started_receipt_digest=_d("start"),
        finished_receipt_digest=_d("finish"), resource_observation_digest=_d("resource"),
        prediction_artifact_sha256=_d("prediction"), model_artifact_sha256=_d("model"),
        input_bundle_sha256=_d("bundle"), training_row_ids_digest=_d("train"),
        evaluation_row_ids_digest=_d("eval"), worker_identity="synthetic_no_fit",
    )
    with pytest.raises(ValueError, match="cannot claim completion"):
        V6MainlineRunResult(
            status=V6MainlineState.COMPLETE.value, state=V6MainlineState.COMPLETE,
            finalist=None, outer_metric_evidence=None, outer_prediction_block=export.block,
            decision_provenance=None, logical_fit_count=0, outer_prediction_export=export,
            independent_metric_pending=True,
        )
    pending = V6MainlineRunResult(
        status=V6MainlineState.PENDING_EXTERNAL_VALIDATION.value,
        state=V6MainlineState.PENDING_EXTERNAL_VALIDATION,
        finalist=None, outer_metric_evidence=None, outer_prediction_block=export.block,
        decision_provenance=None, logical_fit_count=0, outer_prediction_export=export,
        independent_metric_pending=True,
    )
    assert pending.state is V6MainlineState.PENDING_EXTERNAL_VALIDATION
    with pytest.raises(ValueError, match="exact held-out prediction export"):
        V6MainlineRunResult(
            status=V6MainlineState.PENDING_EXTERNAL_VALIDATION.value,
            state=V6MainlineState.PENDING_EXTERNAL_VALIDATION,
            finalist=None, outer_metric_evidence=None, outer_prediction_block=None,
            decision_provenance=None, logical_fit_count=0, independent_metric_pending=True,
        )


def test_b0_has_one_authorized_attempt_per_coordinate_and_no_retry():
    fits = tuple(PlannedFit(
        planned_fit_id=name, learner_id="synthetic", adapter_contract_digest=_d("adapter"),
        task_manifest_digest=_d("task"), split_manifest_digest=_d("split"),
        estimator_configuration_digest=_d("config"), seed=7,
    ) for name in B0_PLANNED_FIT_IDS)
    validate_b0_planned_fits(fits, 7)
    with pytest.raises(ValueError, match="planned fits"):
        validate_b0_planned_fits(fits[:-1], 7)
    with pytest.raises(ValueError, match="seed"):
        validate_b0_planned_fits(fits, 8)
    with pytest.raises(ValueError, match="retry"):
        validate_b0_planned_fits(fits[:-1] + (replace(
            fits[-1], retry_of_fit_id=fits[0].planned_fit_id),), 7)


def test_mainline_requires_external_production_handoff_before_any_fit(tmp_path):
    mainline = V6MainlineOrchestrator()
    with pytest.raises(V6MainlineError, match="externally registered"):
        _ = mainline.worker_pool
    with pytest.raises(V6MainlineError, match="registered production Gate 6 handoff"):
        mainline.run_pipeline(
            run_id="synthetic", task_spec=_task(), split_manifest=_build_test_split(),
            role_assignment=_build_test_role_assignment(), authorization=_build_test_authorization(),
            source_identity=_d("source"), features={"x": [1.0]}, targets=["good"],
            row_ids=["row_0"], work_dir=tmp_path / "should-not-exist",
        )
    assert not (tmp_path / "should-not-exist").exists()


def test_private_map_insertion_is_not_durable_registration(tmp_path):
    policy = _policy()
    authority, auth, commitment = _synthetic_authority(policy, tmp_path)
    authority._authorizations[auth.digest] = auth
    authority._commitments[commitment.digest] = commitment
    with pytest.raises(Gate6AuthorizationError, match="durable registration receipts"):
        authority.require_registered_real_handoff(
            authorization=auth, commitment=commitment, policy=policy,
        )


@pytest.mark.parametrize("request_change", [
    {"thread_limit": 4}, {"seed": 8}, {"learner_id": "extra_trees"},
    {"execution_commitment_digest": _d("wrong")},
])
def test_worker_rejects_unapproved_request_before_process_creation(tmp_path, monkeypatch, request_change):
    policy = _policy()
    authority, auth, commitment = _synthetic_authority(policy, tmp_path / "receipts")
    # Synthetic private-map injection is intentionally insufficient. The
    # OS boundary checks durable authority before any request or process.
    authority._authorizations[auth.digest] = auth
    authority._commitments[commitment.digest] = commitment
    coordinator = ScriptedSubprocessCoordinator(authority=authority, policy=policy)
    fit = auth.planned_fits[0]
    request = RealWorkerFitRequest(
        attempt_id="synthetic_attempt", planned_fit_id=fit.planned_fit_id,
        execution_commitment_digest=commitment.digest, learner_id=fit.learner_id,
        adapter_contract_digest=fit.adapter_contract_digest,
        estimator_configuration={"synthetic": True},
        estimator_configuration_digest=canonical_digest({"synthetic": True}),
        task_manifest_digest=fit.task_manifest_digest,
        split_manifest_digest=fit.split_manifest_digest,
        seed=fit.seed, thread_limit=policy.cpu_threads,
        input_bundle_path=str(tmp_path / "missing-input.json"), input_bundle_digest=_d("input"),
        output_artifact_path=str(tmp_path / "model.joblib"),
        prediction_output_path=str(tmp_path / "prediction.json"),
        expected_prediction_kind=PredictionKind.PROBABILITY,
        expected_class_order=("good", "bad"), evaluation_row_ids_digest=_d("eval"),
        launch_nonce="", work_dir=str(tmp_path),
    )
    request = replace(request, **request_change)
    def forbidden_popen(*_args, **_kwargs):
        raise AssertionError("no child process may be created by this test")
    monkeypatch.setattr("backend.automl.v6.gate6_worker.subprocess.Popen", forbidden_popen)
    with pytest.raises(Gate6AuthorizationError, match="ordered durable registration receipts"):
        coordinator.execute(
            commitment=commitment, planned_action_id=fit.planned_fit_id,
            artifact_path=tmp_path / "model.joblib", work_dir=tmp_path,
            mode="REAL_FIT", real_request=request, planned_fit=fit,
        )


def test_actual_candidate_request_uses_policy_seed_and_source_labels_without_dispatch(tmp_path, monkeypatch):
    policy = _policy()
    authority = Gate6ExecutionAuthority()
    coordinator = ScriptedSubprocessCoordinator(authority=authority, policy=policy)
    mainline = V6MainlineOrchestrator(worker_pool=coordinator)
    seed = 999734655  # Synthetic derivation test value; not approved for execution.
    adapter = resolve_learner_adapter("logistic_regression")(
        seed=seed, thread_limit=policy.cpu_threads, task_type=TaskType.BINARY,
    )
    fit = PlannedFit(
        planned_fit_id="finalist_refit_eval", learner_id="logistic_regression",
        adapter_contract_digest=adapter.configuration_digest,
        task_manifest_digest=_d("task"), split_manifest_digest=_d("split"),
        estimator_configuration_digest=canonical_digest(adapter.configuration), seed=seed,
    )
    commitment = ExecutionCommitment(
        commitment_id="synthetic_no_fit", experiment_specification_digest=_d("spec"),
        authorization_digest=_d("auth"), planned_attempt_ids=(fit.planned_fit_id,),
        resource_execution_policy_digest=policy.digest, protected_access=ProtectedAccess.NONE,
        base_authorization_decision_id="decision_synthetic_only", scripted=False,
    )
    captured = {}

    class DispatchBlocked(Exception):
        pass

    def refuse_dispatch(**kwargs):
        captured.update(kwargs)
        raise DispatchBlocked()

    monkeypatch.setattr(coordinator, "execute", refuse_dispatch)
    with pytest.raises(DispatchBlocked):
        mainline._execute_candidate_fit(
            coordinate_name=fit.planned_fit_id, learner_id=fit.learner_id,
            representation_id="RAW", representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
            feature_program_digest=None, tier_tags=(CandidateTierTag.B1,),
            train_X=np.array([[0.0], [1.0]]), train_y=("good", "bad"),
            train_row_ids=("t0", "t1"), eval_X=np.array([[0.5]]),
            eval_y=("bad",), eval_row_ids=("e0",), feature_names=("x",),
            task_spec=_task(), split_manifest=SimpleNamespace(
                task_manifest_digest=_d("task"), digest=_d("split")),
            commitment=commitment, planned_fit=fit, run_work_dir=tmp_path, seed=seed,
        )
    request = captured["real_request"]
    assert request.thread_limit == 2 and request.seed == seed
    assert request.expected_class_order == ("good", "bad")
    assert request.execution_commitment_digest == commitment.digest
    assert WorkerInputBundle.from_file(Path(request.input_bundle_path)).train_targets == ("good", "bad")


@pytest.mark.parametrize("native,expected", [
    (((0.9, 0.1),), ((0.1, 0.9),)),
    (((0.2, 0.8),), ((0.8, 0.2),)),
])
def test_worker_probability_columns_map_native_bad_good_to_good_bad(native, expected):
    assert align_probability_columns(native, ("bad", "good"), ("good", "bad")) == expected


def test_credit_g_synthetic_auc_uses_declared_bad_column_without_fitting():
    class_order = ("good", "bad")
    positive_class = "bad"
    native = ((0.2, 0.8), (0.8, 0.2), (0.4, 0.6), (0.4, 0.6))
    aligned = align_probability_columns(native, ("bad", "good"), class_order)
    positive_column = class_order.index(positive_class)

    score = roc_auc_score((0, 1, 0, 1), [row[positive_column] for row in aligned])
    reversed_column_score = roc_auc_score((0, 1, 0, 1), [row[0] for row in aligned])

    assert score == pytest.approx(0.875)
    assert reversed_column_score == pytest.approx(0.125)


def test_worker_rejects_wrong_class_domain():
    with pytest.raises(ValueError, match="class domain"):
        align_probability_columns(((0.1, 0.9),), ("bad", "other"), ("good", "bad"))


def test_worker_prediction_artifact_refuses_embedded_heldout_truth(tmp_path):
    payload = WorkerPredictionPayload(
        evaluation_row_ids=("e0",), prediction_kind=PredictionKind.PROBABILITY,
        values=((0.2, 0.8),), class_order=("good", "bad"),
        task_manifest_digest=_d("task"), split_manifest_digest=_d("split"),
        execution_commitment_digest=_d("commitment"),
    )
    path = tmp_path / "synthetic-prediction.json"
    payload.to_file(path)
    assert WorkerPredictionPayload.from_file(path) == payload
    record = json.loads(path.read_text())
    record["heldout_labels"] = ["bad"]
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="no labels"):
        WorkerPredictionPayload.from_file(path)


def _block(rows=("e0", "e1"), values=((0.8, 0.2), (0.3, 0.7)), classes=("good", "bad")):
    fit = FitLineage(
        training_membership_digest=_d("train"), preprocessing_state_digest=_d("prep"),
        learner_fit_digest=_d("fit"), dataset_digest=_d("dataset"), task_digest=_d("task"),
        configuration_digest=_d("config"), learner_id="logistic_regression", random_seed=7,
    )
    return PredictionBlock(
        block_id="synthetic_no_fit", row_ids=rows, values=values,
        class_order=classes, completeness_mask=tuple(True for _ in rows),
        evaluation_scope=EvaluationScope.TERMINAL, fit_lineage=fit,
        prediction_kind=PredictionKind.PROBABILITY,
    )


@pytest.mark.parametrize("change", [
    {"rows": ("e0",), "values": ((0.8, 0.2),)},
    {"rows": ("e0", "e0")}, {"rows": ("e1", "e0")},
    {"classes": ("bad", "good")},
    {"values": ((1.2, -0.2), (0.3, 0.7))},
    {"values": ((0.8, 0.1), (0.3, 0.7))},
])
def test_outer_export_rejects_rows_class_or_probability_drift(change):
    if change.get("rows") == ("e0", "e0"):
        with pytest.raises(ValueError, match="unique"):
            _block(**change)
        return
    block = _block(**change)
    with pytest.raises(ValueError):
        validate_b0_probability_block(
            block, row_ids=("e0", "e1"), class_order=("good", "bad"), positive_class="bad",
        )


def test_outer_export_requires_bad_as_positive_class():
    with pytest.raises(ValueError, match="positive class"):
        validate_b0_probability_block(
            _block(), row_ids=("e0", "e1"),
            class_order=("good", "bad"), positive_class="good",
        )


def test_multiclass_probability_contract_does_not_require_positive_class():
    task_spec = replace(
        _task(), task_type=TaskType.MULTICLASS,
        metric=MetricSpec("log_loss", MetricDirection.FAVOR_LOWER, "b0_proposal", "Log-Loss"),
        class_labels=("0", "1", "2"),
    )
    payload = WorkerPredictionPayload(
        evaluation_row_ids=("e0",), prediction_kind=PredictionKind.PROBABILITY,
        values=((0.2, 0.3, 0.5),), class_order=("0", "1", "2"),
        task_manifest_digest=_d("task"), split_manifest_digest=_d("split"),
        execution_commitment_digest=_d("commitment"),
    )
    _validate_class_probability_payload(payload, task_spec, positive_class=None)


def test_synthetic_worker_result_cannot_be_promoted(tmp_path):
    authority, auth, commitment = _synthetic_authority(_policy(), tmp_path)
    with pytest.raises(ValueError, match="production Gate 6"):
        build_mainline_prediction_export(
            authority=authority, evidence=SimpleNamespace(prediction_block=_block()),
            request=None, planned_fit=auth.planned_fits[0], task_spec=_task(),
            expected_train_row_ids=("t0", "t1"), expected_row_ids=("e0", "e1"),
            finalist_id="synthetic", policy=_policy(),
            authorization=auth, commitment=commitment, comparator="VIXANA_CORE",
            positive_class="bad",
        )


def test_b0_locked_refit_evidence_has_predictions_but_no_internal_score():
    refit = V6MainlineCandidateEvidence(
        candidate_id="finalist_refit_eval", learner_id="logistic_regression",
        learner_config_digest=_d("config"), representation_id="RAW",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None, split_digest=_d("split"),
        execution_identity="synthetic_no_fit", prediction_evidence_digest=_d("prediction"),
        metric_evidence_digest=None, metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER, metric_value=None,
        cpu_seconds=None, wall_seconds=None, peak_rss_bytes=None,
        is_valid=True, tier_tags=(CandidateTierTag.B1,),
    )
    assert refit.metric_value is None and refit.prediction_evidence_digest is not None
    with pytest.raises(ValueError, match="candidate requires"):
        replace(refit, candidate_id="raw_logistic_regression_eval")


def test_v2_receipt_mapping_keeps_independent_metric_and_dataset_evidence_absent():
    export = V6MainlinePredictionExport(
        block=_block(), task_id="168757", comparator="VIXANA_CORE", metric_id="roc_auc",
        positive_class="bad", finalist_id="synthetic_no_fit",
        planned_fit_id="finalist_refit_eval", authorization_digest=_d("auth"),
        commitment_digest=_d("commitment"), started_receipt_digest=_d("start"),
        finished_receipt_digest=_d("finish"), resource_observation_digest=_d("resource"),
        prediction_artifact_sha256=_d("prediction"), model_artifact_sha256=_d("model"),
        input_bundle_sha256=_d("bundle"), training_row_ids_digest=_d("train"),
        evaluation_row_ids_digest=_d("eval"), worker_identity="synthetic_no_fit",
    )
    refs = pending_core_prediction_references(export)
    assert refs["predictions"] == export.digest
    assert refs["authorization"] == export.authorization_digest
    assert refs["metric_recomputation"] is None
    assert refs["dataset_admission"] is None and refs["split_manifest"] is None
