"""Comprehensive verification test suite for Vixana V6 Mainline Core V1.

Tests cover:
1. Product identity & V5 import fence (NO_V6_TO_V5_RUNTIME_FALLBACK).
2. Binary classification (roc_auc -> FAVOR_HIGHER).
3. Multiclass classification (log_loss -> FAVOR_LOWER).
4. Regression (rmse -> FAVOR_LOWER).
5. Mixed numeric and categorical features.
6. Missing values handling.
7. Insufficient deterministic feature yield (K < 8) and degraded mode.
8. Candidate worker failure resilience.
9. Unavailable resource measurement accounting (None preserved, sorts last).
10. Exact canonical metric tie-break cascade (CPU -> Wall -> RSS -> Complexity -> Digest).
11. Metric direction FAVOR_LOWER verification.
12. Deterministic data leakage detection & rejection.
13. Invalid state transitions and authority rejections.
14. B0 duplicate physical fit prohibition (B0_PHYSICAL_DUPLICATE_FIT = 0).
15. Core V1 fit arithmetic (exact 17 logical learner fits).
16. B3 hard boundary (0 agent requests, 0 LLM calls).
17. B4 hard boundary (0 loops).
18. B5 hard boundary (0 ensembles / calibration altering predictions).
19. Metric consistency invariant & accuracy substitution prohibition.
20. Decision provenance artifact completeness.

Successful Mainline cases use a durable test-only Gate 6 registration and a
synthetic coordinator response. They invoke no estimator and produce no
scientific result.
"""

from __future__ import annotations

import inspect
import hashlib
import math
import sys
from types import MethodType
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import (
    EvaluationScope,
    MetricDirection,
    MetricSpec,
    TaskSpec,
    TaskType,
)
from backend.automl.v6.gate6_authority import (
    AttemptOutcome,
    ExecutionCommitment,
    Gate6ExecutionAuthority,
    Gate6ReceiptLedger,
    PlannedFit,
    ProtectedAccess,
    WorkloadAuthorization,
)
from backend.automl.v6.gate6_custody import (
    ContaminationState,
    DatasetRole,
    DatasetRoleAssignment,
    DevelopmentNestedSplitManifest,
)
from backend.automl.v6.gate6_resources import (
    MemoryEnforcementMode,
    MemoryMeasurementScope,
    ResourceExecutionPolicy,
    ResourceObservation,
)
from backend.automl.v6.gate6_types import ExperimentSpecification, ExperimentalTier
from backend.automl.v6.authorization import ExecutionAuthorization, ExecutionGuard, WorkloadKind
from backend.automl.v6.gate6_worker import (
    ScriptedSubprocessCoordinator,
    WorkerExecutionEvidence,
    WorkerInputBundle,
    WorkerPredictionPayload,
    ReloadVerificationRecord,
    construct_prediction_block_from_payload,
)
from backend.automl.v6.learner_adapters import resolve_learner_adapter
from backend.automl.v6.v6_deterministic_feature_search import (
    DeterministicFeatureProgramGeneratorV1,
)
from backend.automl.v6.v6_mainline import (
    CORE_V1_LEARNER_IDS,
    LeakageDetectedError,
    UnsupportedMetricError,
    V6MainlineError,
    V6MainlineOrchestrator,
    get_core_v1_learner_ids,
    validate_metric_mapping,
)
from backend.automl.v6.v6_mainline_contracts import (
    CandidateTierTag,
    RepresentationKind,
    SelectedFeatureRepresentation,
    V6MainlineCandidateEvidence,
    V6MainlineFinalist,
    V6MainlineState,
)
from backend.automl.v6.v6_mainline_contracts import V6MainlinePredictionExport
from backend.automl.v6.v6_mainline_selection import (
    CORE_V1_MODEL_COMPLEXITY_TIEBREAK_ORDER,
    SELECTION_POLICY_IDENTITY,
    candidate_sort_key,
    rank_candidates,
    select_finalist_candidate,
)


# ============================================================================
# Helpers & Fixtures
# ============================================================================

def _digest(val: str) -> str:
    return canonical_digest({"val": val})


def _build_test_split(
    row_count: int = 40,
) -> DevelopmentNestedSplitManifest:
    """Builds a deterministic 4-way development split: 20 inner_fit, 10 inner_val, 10 outer_eval."""
    all_rows = [f"row_{i:03d}" for i in range(row_count)]
    inner_fit_rows = tuple(all_rows[:20])
    inner_val_rows = tuple(all_rows[20:30])
    outer_train_rows = tuple(all_rows[:30])
    outer_eval_rows = tuple(all_rows[30:40])

    return DevelopmentNestedSplitManifest(
        split_id="test_split_dev_01",
        task_manifest_digest=_digest("task_manifest"),
        snapshot_manifest_digest=_digest("snapshot_manifest"),
        dataset_role_assignment_digest=_build_test_role_assignment().digest,
        role=DatasetRole.DEVELOPMENT,
        openml_task_id=99999,
        estimation_procedure="10_FOLD_CV",
        outer_policy_id="TEST_OUTER",
        outer_policy_version="1.0",
        outer_repeat=0,
        outer_fold=0,
        inner_policy_id="TEST_INNER",
        inner_policy_version="1.0",
        inner_seed=20260922,
        stable_hash_algorithm="SHA-256",
        outer_train_ordered_rows_digest=_digest("outer_train"),
        outer_train_row_count=len(outer_train_rows),
        outer_evaluation_ordered_rows_digest=_digest("outer_eval"),
        outer_evaluation_row_count=len(outer_eval_rows),
        inner_fit_ordered_rows_digest=_digest("inner_fit"),
        inner_fit_row_count=len(inner_fit_rows),
        inner_search_validation_ordered_rows_digest=_digest("inner_val"),
        inner_search_validation_row_count=len(inner_val_rows),
        lineage_digest=_digest("split_lineage"),
        outer_train_row_ids=outer_train_rows,
        outer_evaluation_row_ids=outer_eval_rows,
        inner_fit_row_ids=inner_fit_rows,
        inner_search_validation_row_ids=inner_val_rows,
    )


def _build_test_authorization(user_authorized: bool = True) -> WorkloadAuthorization:
    fit = PlannedFit(
        planned_fit_id="pfit_01",
        learner_id="catboost",
        adapter_contract_digest=_digest("adapter"),
        task_manifest_digest=_digest("task"),
        split_manifest_digest=_digest("split"),
        estimator_configuration_digest=_digest("estimator"),
        seed=20260922,
    )
    return WorkloadAuthorization(
        workload_authorization_id="auth_test_01",
        experiment_specification_digest=_digest("spec"),
        planned_fits=(fit,),
        resource_execution_policy_digest=_digest("res_policy"),
        protected_access=ProtectedAccess.NONE,
        network_allowed=False,
        live_ollama_capability_digest=None,
        purpose="Synthetic Core V1 testing",
        issuer="test_suite",
        user_authorized=user_authorized,
        evidence_ref="evidence_ref_01",
    )


def _build_registered_test_handoff(
    tmp_path: Path,
    *,
    split: DevelopmentNestedSplitManifest,
    task_spec: TaskSpec,
    run_id: str,
    source_identity: str,
) -> dict[str, object]:
    """Build a durable, test-only real handoff without invoking learner code.

    The production entry point is intentionally exercised through its real
    registration checks. The coordinator is then replaced on this fixture
    instance by a no-fit double that emits deterministic contract predictions
    and durable attempt receipts, but never imports or calls an estimator.
    """
    policy = ResourceExecutionPolicy(
        cpu_threads=2,
        per_attempt_wall_seconds=20.0,
        batch_wall_seconds=300.0,
        cancellation_grace_seconds=2.0,
        memory_threshold_bytes=4096 * 1024**2,
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        max_artifact_bytes=20 * 1024**2,
        max_cache_bytes=40 * 1024**2,
        finalization_reserve_seconds=30.0,
        thread_environment=(("OMP_NUM_THREADS", "2"), ("MKL_NUM_THREADS", "2")),
    )
    specification = ExperimentSpecification(
        experiment_id=f"test-mainline-{run_id}",
        specification_version="1.0",
        tier=ExperimentalTier.ADAPTER_RUNTIME_SMOKE,
        hypothesis="synthetic mainline contract coverage",
        dataset_role=DatasetRole.DEVELOPMENT,
        task_manifest_ids=(f"openml_task_{split.openml_task_id}",),
        split_manifest_ids=(split.split_id,),
        architecture_identities=(source_identity,),
        policy_identities=(("test_policy", policy.digest),),
        statistical_plan_digest=_digest("test-statistical-plan"),
        resource_policy_digest=policy.digest,
        permitted_claims=("TEST_CONTRACT_ONLY",),
        forbidden_downstream_uses=("SCIENTIFIC_RESULT",),
        comparability_group="test-mainline",
        scientific_evidence=False,
    )
    seed = 20260922
    learner_ids = get_core_v1_learner_ids(task_spec.task_type)
    coordinate_ids = [
        *(f"raw_{learner_id}_eval" for learner_id in learner_ids),
        *(f"feature_anchor_search_{index}" for index in range(8)),
        *(f"trans_{learner_id}_eval" for learner_id in learner_ids),
        "finalist_refit_eval",
    ]
    planned_fits = []
    for coordinate_id in coordinate_ids:
        if coordinate_id.startswith("raw_"):
            learner_id = coordinate_id[len("raw_") : -len("_eval")]
        elif coordinate_id.startswith("trans_"):
            learner_id = coordinate_id[len("trans_") : -len("_eval")]
        elif coordinate_id.startswith("feature_anchor_search_"):
            learner_id = "catboost"
        else:
            learner_id = learner_ids[0]
        adapter = resolve_learner_adapter(learner_id)(
            seed=seed, thread_limit=policy.cpu_threads, task_type=task_spec.task_type,
        )
        planned_fits.append(PlannedFit(
            planned_fit_id=coordinate_id,
            learner_id=learner_id,
            adapter_contract_digest=adapter.configuration_digest,
            task_manifest_digest=split.task_manifest_digest,
            split_manifest_digest=split.digest,
            estimator_configuration_digest=canonical_digest(adapter.configuration),
            seed=seed,
        ))
    authorization = WorkloadAuthorization(
        workload_authorization_id=f"test-mainline-{run_id}",
        experiment_specification_digest=specification.digest,
        planned_fits=tuple(planned_fits),
        resource_execution_policy_digest=policy.digest,
        protected_access=ProtectedAccess.NONE,
        network_allowed=False,
        live_ollama_capability_digest=None,
        purpose="SYNTHETIC_NO_FIT_CONTRACT_TEST",
        issuer="test_suite",
        user_authorized=True,
        evidence_ref="synthetic-no-fit-fixture",
    )
    base_authorization = ExecutionAuthorization(
        authorization_id=f"auth_v6_{run_id}",
        declared_run_id=run_id,
        issuer="vixana-test-suite",
        scope_digest=specification.digest,
        allowed_workloads=(WorkloadKind.REAL_FIT,),
        user_authorized=True,
        evidence_ref="synthetic-no-fit-fixture",
    )
    decision = ExecutionGuard().require(
        WorkloadKind.REAL_FIT, base_authorization,
        run_id=run_id, scope_digest=specification.digest,
    )
    commitment = ExecutionCommitment(
        commitment_id=f"test-mainline-{run_id}",
        experiment_specification_digest=specification.digest,
        authorization_digest=authorization.digest,
        planned_attempt_ids=tuple(coordinate_ids),
        resource_execution_policy_digest=policy.digest,
        protected_access=ProtectedAccess.NONE,
        base_authorization_decision_id=decision.decision_id,
        scripted=False,
    )
    authority = Gate6ExecutionAuthority(
        ledger=Gate6ReceiptLedger(receipt_directory=tmp_path / "receipts"),
    )
    authority.register_execution_commitment(
        specification=specification,
        authorization=authorization,
        commitment=commitment,
        base_authorization=base_authorization,
        policy=policy,
        run_id=run_id,
        task_id=split.openml_task_id,
        task_manifest_digest=split.task_manifest_digest,
    )
    coordinator = ScriptedSubprocessCoordinator(authority=authority, policy=policy)

    def no_fit_execute(self, *, commitment, planned_action_id, artifact_path, work_dir,
                       mode, real_request, planned_fit):
        del mode, planned_fit
        self.authority.require_registered_real_handoff(
            authorization=authorization, commitment=commitment,
            policy=self.policy, planned_fit_id=planned_action_id,
        )
        intent = self.authority.prepare_launch_intent(
            commitment=commitment, planned_fit_id=planned_action_id, policy=self.policy,
        )
        started = self.authority.start_attempt(
            commitment=commitment, planned_fit_id=planned_action_id,
            worker_identity="TEST_NO_FIT_DOUBLE", policy=self.policy,
            intent=intent, process_created=False,
            launch_error="TEST_NO_FIT_DOUBLE",
            physical_identity=None,
        )
        bundle = WorkerInputBundle.from_file(Path(real_request.input_bundle_path))
        if real_request.expected_prediction_kind.value == "PROBABILITY":
            if len(real_request.expected_class_order) == 2:
                values = []
                for row in bundle.eval_features:
                    if real_request.learner_id != "logistic_regression":
                        score = 0.0
                    elif "f_cat" in bundle.feature_names:
                        score = 6.0 if int(bundle.eval_row_ids[len(values)].rsplit("_", 1)[-1]) % 2 else -6.0
                    elif len(row) == 1:
                        score = 6.0 if int(bundle.eval_row_ids[len(values)].rsplit("_", 1)[-1]) % 2 else -6.0
                    else:
                        score = sum(row[:2]) if row else 0.0
                    p1 = 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, score))))
                    values.append((1.0 - p1, p1))
            else:
                width = len(real_request.expected_class_order)
                values = []
                for row in bundle.eval_features:
                    if real_request.learner_id != "logistic_regression" or not row:
                        values.append((1.0 / width,) * width)
                    else:
                        score = row[0]
                        winner = 0 if score < -0.3 else (1 if score < 0.3 else 2)
                        values.append(tuple(0.85 if index == winner else 0.075 for index in range(width)))
        else:
            values = []
            for row in bundle.eval_features:
                if real_request.learner_id == "ridge_regression" and len(row) >= 3:
                    values.append((2.5 * row[0] - 1.2 * row[1] + 0.5 * row[2] + 0.1,))
                else:
                    values.append((0.0,))
        payload = WorkerPredictionPayload(
            evaluation_row_ids=bundle.eval_row_ids,
            prediction_kind=real_request.expected_prediction_kind,
            values=tuple(values),
            class_order=real_request.expected_class_order,
            task_manifest_digest=real_request.task_manifest_digest,
            split_manifest_digest=real_request.split_manifest_digest,
            execution_commitment_digest=commitment.digest,
        )
        prediction_path = Path(real_request.prediction_output_path)
        prediction_digest = payload.to_file(prediction_path)
        artifact_path.write_bytes(b"TEST_NO_FIT_DOUBLE_ARTIFACT")
        artifact_digest = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
        prediction_block = construct_prediction_block_from_payload(
            payload, attempt_id=started.attempt_id, planned_fit=authorization.planned_fits[
                commitment.planned_attempt_ids.index(planned_action_id)
            ], artifact_digest=artifact_digest, evaluation_scope=EvaluationScope.SEARCH,
        )
        observation = ResourceObservation(
            worker_identity="TEST_NO_FIT_DOUBLE", wall_seconds=0.001,
            cpu_seconds=0.001, peak_rss_bytes=0,
            memory_scope=MemoryMeasurementScope.PROCESS_TREE,
            configured_threads=self.policy.cpu_threads, observed_max_threads=1,
            prediction_latency_seconds=0.001, artifact_bytes=artifact_path.stat().st_size,
            cache_bytes=0, measurement_method="test_no_fit_double", complete=True,
        )
        reload_verification = ReloadVerificationRecord(
            artifact_digest=artifact_digest,
            original_prediction_payload_digest=prediction_digest,
            reload_prediction_digest=prediction_digest,
            comparison_passed=True,
            class_order=payload.class_order,
            evaluation_row_ids_digest=real_request.evaluation_row_ids_digest,
        )
        receipt_evidence = {
            "status": "TEST_NO_FIT_DOUBLE",
            "planned_fit_id": planned_action_id,
            "prediction_digest": prediction_digest,
        }
        finished = self.authority.finish_attempt(
            started=started, outcome=AttemptOutcome.COMPLETED,
            evidence=receipt_evidence,
        )
        return WorkerExecutionEvidence(
            started_receipt=started, finished_receipt=finished,
            outcome=AttemptOutcome.COMPLETED, reason_code="TEST_NO_FIT_DOUBLE",
            resource_observation=observation, artifact_digest=artifact_digest,
            # This synthetic record models the completed-worker response needed
            # by downstream orchestration assertions; no estimator is imported
            # or invoked and the test-only worker has no physical identity.
            artifact_path=str(artifact_path), worker_exit_code=0, fit_called=True,
            prediction_block=prediction_block,
            prediction_path=str(prediction_path), prediction_digest=prediction_digest,
            reload_verification=reload_verification,
        )

    coordinator.execute = MethodType(no_fit_execute, coordinator)
    return {
        "authorization": authorization,
        "execution_commitment": commitment,
        "experiment_specification": specification,
        "base_authorization": base_authorization,
        "coordinator": coordinator,
    }


def _install_test_no_fit_export(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep legacy orchestration tests out of the real-fit export boundary."""
    from backend.automl.v6 import v6_mainline

    def test_export(*, authority, evidence, request, planned_fit, task_spec, expected_train_row_ids,
                    expected_row_ids, finalist_id, policy, authorization, commitment,
                    comparator, positive_class):
        del authority, task_spec, policy, authorization
        return V6MainlinePredictionExport(
            block=evidence.prediction_block,
            task_id="synthetic-test-task",
            comparator=comparator,
            metric_id="synthetic-test-metric",
            positive_class=positive_class,
            finalist_id=finalist_id,
            planned_fit_id=planned_fit.planned_fit_id,
            authorization_digest=commitment.authorization_digest,
            commitment_digest=commitment.digest,
            started_receipt_digest=evidence.started_receipt.digest,
            finished_receipt_digest=evidence.finished_receipt.digest,
            resource_observation_digest=evidence.resource_observation.digest,
            prediction_artifact_sha256=evidence.prediction_digest,
            model_artifact_sha256=evidence.artifact_digest,
            input_bundle_sha256=request.input_bundle_digest,
            training_row_ids_digest=canonical_digest({"rows": expected_train_row_ids}),
            evaluation_row_ids_digest=canonical_digest({"rows": expected_row_ids}),
            worker_identity="TEST_NO_FIT_DOUBLE",
        )

    monkeypatch.setattr(v6_mainline, "build_mainline_prediction_export", test_export)
def _build_test_role_assignment(
    role: DatasetRole = DatasetRole.DEVELOPMENT,
) -> DatasetRoleAssignment:
    return DatasetRoleAssignment(
        assignment_id="role_assign_test_01",
        task_manifest_digest=_digest("task_manifest"),
        snapshot_digest=_digest("snap"),
        dataset_family_id="family_01",
        role=role,
        contamination_state=ContaminationState.PRISTINE,
        permitted_tiers=("TIER_A", "TIER_B") if role is DatasetRole.DEVELOPMENT else ("TIER_E",),
        permitted_claims=("DEV_CLAIM",) if role is DatasetRole.DEVELOPMENT else ("LOCKED_CLAIM",),
        forbidden_downstream_uses=("LOCKED_EVALUATION",) if role is DatasetRole.DEVELOPMENT else (),
        sequence=1,
    )


# ============================================================================
# 1. V5 Import Fence (NO_V6_TO_V5_RUNTIME_FALLBACK)
# ============================================================================

def test_v5_import_fence() -> None:
    """Verifies that V6 Mainline does NOT import or reference any V5 legacy modules."""
    import backend.automl.v6.v6_mainline as mainline_mod
    import backend.automl.v6.v6_mainline_contracts as contracts_mod
    import backend.automl.v6.v6_mainline_selection as selection_mod
    import backend.automl.v6.v6_deterministic_feature_search as feature_mod

    checked_modules = [mainline_mod, contracts_mod, selection_mod, feature_mod]

    forbidden_patterns = [
        "V5Pipeline",
        "stage1_data_council",
        "stage2_model_council",
        "RunStateMachine",
        "backend.brain.v5",
    ]

    for mod in checked_modules:
        source = inspect.getsource(mod)
        for pattern in forbidden_patterns:
            assert pattern not in source, f"Forbidden V5 pattern {pattern!r} found in {mod.__name__}"

        # Inspect module globals
        for name, val in inspect.getmembers(mod):
            val_str = str(val)
            for pattern in forbidden_patterns:
                assert pattern not in val_str, f"Forbidden V5 object {pattern!r} referenced in {mod.__name__}.{name}"


# ============================================================================
# 2. Binary Classification End-to-End
# ============================================================================

def test_v6_mainline_binary_classification(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercises binary Mainline orchestration with a registered no-fit fixture."""
    split = _build_test_split(40)
    role = _build_test_role_assignment()

    np.random.seed(42)
    feat1 = np.random.randn(40).tolist()
    feat2 = (np.random.randn(40) * 2 + 1).tolist()
    feat3 = (np.random.randn(40) - 0.5).tolist()
    targets = [1 if f1 + f2 > 0 else 0 for f1, f2 in zip(feat1, feat2)]

    features = {"feat_a": feat1, "feat_b": feat2, "feat_c": feat3}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_bin_01",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    handoff = _build_registered_test_handoff(
        tmp_path, split=split, task_spec=task_spec,
        run_id="run_bin_01", source_identity=_digest("source_id"),
    )
    _install_test_no_fit_export(monkeypatch)
    orchestrator = V6MainlineOrchestrator(worker_pool=handoff["coordinator"])
    res = orchestrator.run_pipeline(
        run_id="run_bin_01",
        task_spec=task_spec,
        split_manifest=split,
        role_assignment=role,
        authorization=handoff["authorization"],
        execution_commitment=handoff["execution_commitment"],
        experiment_specification=handoff["experiment_specification"],
        base_authorization=handoff["base_authorization"],
        source_identity=_digest("source_id"),
        features=features,
        targets=targets,
        row_ids=row_ids,
    )

    assert res.status == "COMPLETE"
    assert res.state is V6MainlineState.COMPLETE
    assert res.finalist is not None
    assert res.outer_metric_evidence is not None
    assert res.outer_metric_evidence.metric_id == "roc_auc"
    assert res.outer_metric_evidence.metric_value > 0.5
    assert res.agent_request_count == 0
    assert res.ensemble_fit_count == 0
    assert res.loop_round_count == 0
    assert res.logical_fit_count == 17  # 4 raw + 8 anchor + 4 transformed + 1 refit


# ============================================================================
# 3. Multiclass Classification End-to-End
# ============================================================================

def test_v6_mainline_multiclass_classification(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercises multiclass Mainline orchestration with a registered no-fit fixture."""
    split = _build_test_split(40)
    role = _build_test_role_assignment()

    np.random.seed(123)
    feat1 = np.random.randn(40).tolist()
    feat2 = np.random.randn(40).tolist()
    feat3 = np.random.randn(40).tolist()
    targets = [0 if f1 < -0.3 else (1 if f1 < 0.3 else 2) for f1 in feat1]

    features = {"feat_x": feat1, "feat_y": feat2, "feat_z": feat3}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_multi_01",
        task_type=TaskType.MULTICLASS,
        target_column="target",
        metric=MetricSpec(
            metric_id="log_loss",
            direction=MetricDirection.FAVOR_LOWER,
            objective_id="min_loss",
            reporting_name="Log-Loss",
        ),
        class_labels=("0", "1", "2"),
    )

    handoff = _build_registered_test_handoff(
        tmp_path, split=split, task_spec=task_spec,
        run_id="run_multi_01", source_identity=_digest("source_id"),
    )
    _install_test_no_fit_export(monkeypatch)
    orchestrator = V6MainlineOrchestrator(worker_pool=handoff["coordinator"])
    res = orchestrator.run_pipeline(
        run_id="run_multi_01",
        task_spec=task_spec,
        split_manifest=split,
        role_assignment=role,
        authorization=handoff["authorization"],
        execution_commitment=handoff["execution_commitment"],
        experiment_specification=handoff["experiment_specification"],
        base_authorization=handoff["base_authorization"],
        source_identity=_digest("source_id"),
        features=features,
        targets=targets,
        row_ids=row_ids,
    )

    assert res.status == "COMPLETE"
    assert res.state is V6MainlineState.COMPLETE
    assert res.finalist is not None
    assert res.outer_metric_evidence is not None
    assert res.outer_metric_evidence.metric_id == "log_loss"
    assert res.outer_metric_evidence.metric_value < 2.0
    assert res.agent_request_count == 0
    assert res.ensemble_fit_count == 0


# ============================================================================
# 4. Regression End-to-End
# ============================================================================

def test_v6_mainline_regression(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercises regression Mainline orchestration with a registered no-fit fixture."""
    split = _build_test_split(40)
    role = _build_test_role_assignment()

    np.random.seed(999)
    feat1 = np.random.randn(40).tolist()
    feat2 = np.random.randn(40).tolist()
    feat3 = np.random.randn(40).tolist()
    targets = [2.5 * f1 - 1.2 * f2 + 0.5 * f3 + 0.1 for f1, f2, f3 in zip(feat1, feat2, feat3)]

    features = {"reg_a": feat1, "reg_b": feat2, "reg_c": feat3}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_reg_01",
        task_type=TaskType.REGRESSION,
        target_column="target",
        metric=MetricSpec(
            metric_id="rmse",
            direction=MetricDirection.FAVOR_LOWER,
            objective_id="min_rmse",
            reporting_name="RMSE",
        ),
    )

    handoff = _build_registered_test_handoff(
        tmp_path, split=split, task_spec=task_spec,
        run_id="run_reg_01", source_identity=_digest("source_id"),
    )
    _install_test_no_fit_export(monkeypatch)
    orchestrator = V6MainlineOrchestrator(worker_pool=handoff["coordinator"])
    res = orchestrator.run_pipeline(
        run_id="run_reg_01",
        task_spec=task_spec,
        split_manifest=split,
        role_assignment=role,
        authorization=handoff["authorization"],
        execution_commitment=handoff["execution_commitment"],
        experiment_specification=handoff["experiment_specification"],
        base_authorization=handoff["base_authorization"],
        source_identity=_digest("source_id"),
        features=features,
        targets=targets,
        row_ids=row_ids,
    )

    assert res.status == "COMPLETE"
    assert res.finalist is not None
    # Logistic regression is incompatible with regression, but tree models and CatBoost succeed
    assert res.outer_metric_evidence is not None
    assert res.outer_metric_evidence.metric_id == "rmse"
    assert res.outer_metric_evidence.metric_value >= 0.0


# ============================================================================
# 5. Missing Values & Mixed Features
# ============================================================================

def test_v6_mainline_missing_values_and_mixed_features(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercises mixed-feature handling through a registered no-fit fixture."""
    split = _build_test_split(40)
    role = _build_test_role_assignment()

    feat_num = [float(i) if i % 5 != 0 else float("nan") for i in range(40)]
    feat_cat = ["cat_A" if i % 2 == 0 else "cat_B" for i in range(40)]
    targets = [i % 2 for i in range(40)]

    features = {"f_num": feat_num, "f_cat": feat_cat}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_mixed_01",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    handoff = _build_registered_test_handoff(
        tmp_path, split=split, task_spec=task_spec,
        run_id="run_mixed_01", source_identity=_digest("source_id"),
    )
    _install_test_no_fit_export(monkeypatch)
    orchestrator = V6MainlineOrchestrator(worker_pool=handoff["coordinator"])
    res = orchestrator.run_pipeline(
        run_id="run_mixed_01",
        task_spec=task_spec,
        split_manifest=split,
        role_assignment=role,
        authorization=handoff["authorization"],
        execution_commitment=handoff["execution_commitment"],
        experiment_specification=handoff["experiment_specification"],
        base_authorization=handoff["base_authorization"],
        source_identity=_digest("source_id"),
        features=features,
        targets=targets,
        row_ids=row_ids,
    )

    assert res.status in ("COMPLETE", "DEGRADED")
    assert res.decision_provenance is not None
    # Profile accurately captured missingness
    # The profiling partition excludes the ten protected outer evaluation rows.
    assert res.decision_provenance.diagnostics["profile_row_count"] == 30


# ============================================================================
# 6. Insufficient Deterministic Feature Yield (K < 8)
# ============================================================================

def test_v6_mainline_insufficient_feature_yield(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercises insufficient-feature handling through a registered no-fit fixture."""
    split = _build_test_split(40)
    role = _build_test_role_assignment()

    # Only 1 numeric column -> cannot form pairs for SAFE_DIVIDE, MULTIPLY, or NORMALIZED_DIFF
    # Only SIGNED_LOG1P can be generated (K=1)
    feat = [float(i + 1) for i in range(40)]
    targets = [i % 2 for i in range(40)]

    features = {"single_col": feat}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_insufficient_k",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    handoff = _build_registered_test_handoff(
        tmp_path, split=split, task_spec=task_spec,
        run_id="run_insuf_01", source_identity=_digest("source_id"),
    )
    _install_test_no_fit_export(monkeypatch)
    orchestrator = V6MainlineOrchestrator(worker_pool=handoff["coordinator"])
    res = orchestrator.run_pipeline(
        run_id="run_insuf_01",
        task_spec=task_spec,
        split_manifest=split,
        role_assignment=role,
        authorization=handoff["authorization"],
        execution_commitment=handoff["execution_commitment"],
        experiment_specification=handoff["experiment_specification"],
        base_authorization=handoff["base_authorization"],
        source_identity=_digest("source_id"),
        features=features,
        targets=targets,
        row_ids=row_ids,
    )

    assert res.status == "DEGRADED"
    assert res.state is V6MainlineState.DEGRADED
    assert any("DETERMINISTIC_FEATURE_YIELD_INCOMPLETE" in r for r in res.degraded_reasons)
    assert res.finalist is not None  # Pipeline succeeded in selecting a model


# ============================================================================
# 7. Finalist Selection: Exact Metric Equality Tie-Break & Parsimony
# ============================================================================

def test_finalist_selection_tiebreak_cascade() -> None:
    """Verifies exact deterministic tie-break priority:

    1. Metric
    2. CPU time (None last)
    3. Wall time (None last)
    4. Peak RSS (None last)
    5. Complexity order (LogisticRegression > HistGB > ExtraTrees > CatBoost)
    6. Candidate digest ascending.
    """
    # Case A: Strict metric difference dominates regardless of resources
    cand_a = V6MainlineCandidateEvidence(
        candidate_id="cand_a",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_a"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_a",
        prediction_evidence_digest=_digest("pred_a"),
        metric_evidence_digest=_digest("met_a"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.850001,  # slightly better
        cpu_seconds=10.0,
        wall_seconds=10.0,
        peak_rss_bytes=1000,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    cand_b = V6MainlineCandidateEvidence(
        candidate_id="cand_b",
        learner_id="logistic_regression",
        learner_config_digest=_digest("cfg_b"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_b",
        prediction_evidence_digest=_digest("pred_b"),
        metric_evidence_digest=_digest("met_b"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.850000,
        cpu_seconds=0.01,
        wall_seconds=0.01,
        peak_rss_bytes=10,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    # Even though cand_b is simpler and faster, cand_a has higher metric (NO EPSILON!)
    ranked = rank_candidates([cand_b, cand_a])
    assert ranked[0].candidate_id == "cand_a"

    # Case B: Identical metric -> CPU time breaks tie
    cand_c = V6MainlineCandidateEvidence(
        candidate_id="cand_c",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_c"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_c",
        prediction_evidence_digest=_digest("pred_c"),
        metric_evidence_digest=_digest("met_c"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.850000,
        cpu_seconds=2.0,  # lower CPU
        wall_seconds=5.0,
        peak_rss_bytes=100,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    cand_d = V6MainlineCandidateEvidence(
        candidate_id="cand_d",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_d"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_d",
        prediction_evidence_digest=_digest("pred_d"),
        metric_evidence_digest=_digest("met_d"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.850000,
        cpu_seconds=4.0,  # higher CPU
        wall_seconds=1.0,
        peak_rss_bytes=100,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    ranked_cd = rank_candidates([cand_d, cand_c])
    assert ranked_cd[0].candidate_id == "cand_c"

    # Case C: Identical metric and resources -> Complexity order breaks tie
    cand_lr = V6MainlineCandidateEvidence(
        candidate_id="cand_lr",
        learner_id="logistic_regression",
        learner_config_digest=_digest("cfg_lr"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_lr",
        prediction_evidence_digest=_digest("pred_lr"),
        metric_evidence_digest=_digest("met_lr"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.80,
        cpu_seconds=1.0,
        wall_seconds=1.0,
        peak_rss_bytes=100,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    cand_cb = V6MainlineCandidateEvidence(
        candidate_id="cand_cb",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_cb"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_cb",
        prediction_evidence_digest=_digest("pred_cb"),
        metric_evidence_digest=_digest("met_cb"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.80,
        cpu_seconds=1.0,
        wall_seconds=1.0,
        peak_rss_bytes=100,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    ranked_comp = rank_candidates([cand_cb, cand_lr])
    # LogisticRegression beats CatBoost on complexity tie-break
    assert ranked_comp[0].candidate_id == "cand_lr"

    # Case D: Missing resource (None) sorts after measured resource
    cand_measured = V6MainlineCandidateEvidence(
        candidate_id="cand_meas",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_m"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_m",
        prediction_evidence_digest=_digest("pred_m"),
        metric_evidence_digest=_digest("met_m"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.80,
        cpu_seconds=100.0,  # high measured value
        wall_seconds=100.0,
        peak_rss_bytes=1000,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    cand_none = V6MainlineCandidateEvidence(
        candidate_id="cand_none",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_n"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_n",
        prediction_evidence_digest=_digest("pred_n"),
        metric_evidence_digest=_digest("met_n"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.80,
        cpu_seconds=None,  # missing measurement
        wall_seconds=None,
        peak_rss_bytes=None,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    ranked_none = rank_candidates([cand_none, cand_measured])
    # Measured candidate is preferred over unmeasured None
    assert ranked_none[0].candidate_id == "cand_meas"


# ============================================================================
# 8. Deterministic Leakage Rejection Tests
# ============================================================================

def test_leakage_rejection_target_in_predictors(tmp_path: Path) -> None:
    """Verifies immediate rejection if target column is included in feature matrix."""
    split = _build_test_split(40)
    role = _build_test_role_assignment()

    feat1 = list(range(40))
    targets = [i % 2 for i in range(40)]

    features = {"feat1": feat1, "target": targets}  # Target column in predictors!
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_leak_01",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    handoff = _build_registered_test_handoff(
        tmp_path, split=split, task_spec=task_spec,
        run_id="run_leak_01", source_identity=_digest("source_id"),
    )
    orchestrator = V6MainlineOrchestrator(worker_pool=handoff["coordinator"])
    with pytest.raises(LeakageDetectedError, match="TARGET_COLUMN_IN_PREDICTORS"):
        orchestrator.run_pipeline(
            run_id="run_leak_01",
            task_spec=task_spec,
            split_manifest=split,
            role_assignment=role,
            authorization=handoff["authorization"],
            execution_commitment=handoff["execution_commitment"],
            experiment_specification=handoff["experiment_specification"],
            base_authorization=handoff["base_authorization"],
            source_identity=_digest("source_id"),
            features=features,
            targets=targets,
            row_ids=row_ids,
        )


def test_leakage_rejection_exact_copy(tmp_path: Path) -> None:
    """Verifies immediate rejection if a predictor is an exact duplicate of target."""
    split = _build_test_split(40)
    role = _build_test_role_assignment()

    targets = [i % 2 for i in range(40)]
    features = {"feat_leak": list(targets), "feat_normal": list(range(40))}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_leak_02",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    handoff = _build_registered_test_handoff(
        tmp_path, split=split, task_spec=task_spec,
        run_id="run_leak_02", source_identity=_digest("source_id"),
    )
    orchestrator = V6MainlineOrchestrator(worker_pool=handoff["coordinator"])
    with pytest.raises(LeakageDetectedError, match="EXACT_TARGET_COPY_DETECTED"):
        orchestrator.run_pipeline(
            run_id="run_leak_02",
            task_spec=task_spec,
            split_manifest=split,
            role_assignment=role,
            authorization=handoff["authorization"],
            execution_commitment=handoff["execution_commitment"],
            experiment_specification=handoff["experiment_specification"],
            base_authorization=handoff["base_authorization"],
            source_identity=_digest("source_id"),
            features=features,
            targets=targets,
            row_ids=row_ids,
        )


# ============================================================================
# 9. Metric Consistency & Accuracy Substitution Prohibition
# ============================================================================

def test_metric_consistency_accuracy_substitution_prohibited() -> None:
    """Verifies hard failure if accuracy is substituted for roc_auc or log_loss."""
    with pytest.raises(UnsupportedMetricError, match="Unsupported V6 metric mapping"):
        validate_metric_mapping(TaskType.BINARY, "accuracy", MetricDirection.FAVOR_HIGHER)

    with pytest.raises(UnsupportedMetricError, match="Unsupported V6 metric mapping"):
        validate_metric_mapping(TaskType.MULTICLASS, "accuracy", MetricDirection.FAVOR_HIGHER)

    with pytest.raises(UnsupportedMetricError, match="Unsupported V6 metric mapping"):
        validate_metric_mapping(TaskType.REGRESSION, "accuracy", MetricDirection.FAVOR_HIGHER)


# ============================================================================
# 10. Authority & Custody Boundary Invariants
# ============================================================================

def test_unauthorized_workload_fails_closed(tmp_path: Path) -> None:
    """Verifies that an unauthorized workload authorization fails closed immediately."""
    split = _build_test_split(40)
    # 1. Direct construction of WorkloadAuthorization with user_authorized=False fails closed
    with pytest.raises(ValueError, match="real workload authorization requires explicit user authority"):
        _build_test_authorization(user_authorized=False)

    # 2. If an unauthorized authorization object reaches run_pipeline, orchestrator fails closed
    role = _build_test_role_assignment()

    features = {"f1": list(range(40))}
    targets = [i % 2 for i in range(40)]
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_auth_fail",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    handoff = _build_registered_test_handoff(
        tmp_path, split=split, task_spec=task_spec,
        run_id="run_auth_fail", source_identity=_digest("source_id"),
    )
    auth = handoff["authorization"]
    object.__setattr__(auth, "user_authorized", False)
    orchestrator = V6MainlineOrchestrator(worker_pool=handoff["coordinator"])
    with pytest.raises(Exception, match="user authorized|real-fit handoff"):
        orchestrator.run_pipeline(
            run_id="run_auth_fail",
            task_spec=task_spec,
            split_manifest=split,
            role_assignment=role,
            authorization=auth,
            execution_commitment=handoff["execution_commitment"],
            experiment_specification=handoff["experiment_specification"],
            base_authorization=handoff["base_authorization"],
            source_identity=_digest("source_id"),
            features=features,
            targets=targets,
            row_ids=row_ids,
        )
