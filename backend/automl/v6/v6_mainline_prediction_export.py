"""Locked-refit export from the actual Gate 6 worker's verified result."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

from .canonical import canonical_digest
from .contracts import EvaluationScope, PredictionBlock, PredictionKind, TaskSpec, TaskType
from .gate6_authority import (AttemptOutcome, ExecutionCommitment, Gate6ExecutionAuthority,
                              PlannedFit, WorkloadAuthorization)
from .gate6_resources import MemoryEnforcementMode, ResourceExecutionPolicy
from .gate6_worker import (RealWorkerFitRequest, WorkerExecutionEvidence,
                           WorkerInputBundle, WorkerPredictionPayload)
from .v6_mainline_contracts import V6MainlinePredictionExport


def _validate_class_probability_payload(
    payload: WorkerPredictionPayload, task_spec: TaskSpec,
    positive_class: str | None,
) -> None:
    if (payload.prediction_kind is not PredictionKind.PROBABILITY
            or payload.class_order != tuple(str(c) for c in task_spec.class_labels)
            or (task_spec.task_type is TaskType.BINARY
                and positive_class not in payload.class_order)):
        raise ValueError("held-out class order or positive-class mapping differs")
    for row in payload.values:
        if any(value < 0 or value > 1 for value in row) or abs(sum(row) - 1) > 1e-6:
            raise ValueError("held-out probability row is malformed")


def build_mainline_prediction_export(
    *, authority: Gate6ExecutionAuthority, evidence: WorkerExecutionEvidence,
    request: RealWorkerFitRequest,
    planned_fit: PlannedFit, task_spec: TaskSpec,
    expected_train_row_ids: tuple[str, ...], expected_row_ids: tuple[str, ...],
    finalist_id: str, policy: ResourceExecutionPolicy,
    authorization: WorkloadAuthorization, commitment: ExecutionCommitment,
    comparator: str, positive_class: str | None,
) -> V6MainlinePredictionExport:
    """Fail closed on origin, bytes, rows, class mapping and refit identity.

    This function verifies a supplied result; it does not grant authority. The
    caller must first pass Gate 6's registered-handoff check.
    """
    if type(authority) is not Gate6ExecutionAuthority or type(evidence) is not WorkerExecutionEvidence:
        raise ValueError("only production Gate 6 worker evidence may be exported")
    started, finished = evidence.started_receipt, evidence.finished_receipt
    authority.require_durable_completed_attempt(
        authorization=authorization, commitment=commitment,
        started=started, finished=finished,
    )
    if (type(evidence) is not WorkerExecutionEvidence
            or type(request) is not RealWorkerFitRequest
            or evidence.outcome is not AttemptOutcome.COMPLETED
            or evidence.worker_exit_code != 0 or not evidence.fit_called
            or started.outcome is not AttemptOutcome.STARTED
            or finished.outcome is not AttemptOutcome.COMPLETED
            or started.physical_identity is None
            or started.worker_identity != "gate6_real_worker_child/1.0"
            or finished.worker_identity != started.worker_identity
            or started.commitment_digest != commitment.digest
            or finished.commitment_digest != commitment.digest
            or started.planned_fit_id != "finalist_refit_eval"
            or finished.planned_fit_id != started.planned_fit_id
            or request.planned_fit_id != started.planned_fit_id
            or request.execution_commitment_digest != commitment.digest
            or commitment.authorization_digest != authorization.digest
            or planned_fit != next((fit for fit in authorization.planned_fits
                                    if fit.planned_fit_id == request.planned_fit_id), None)
            or request.seed != planned_fit.seed
            or request.learner_id != planned_fit.learner_id
            or request.adapter_contract_digest != planned_fit.adapter_contract_digest
            or request.estimator_configuration_digest != planned_fit.estimator_configuration_digest
            or request.task_manifest_digest != planned_fit.task_manifest_digest
            or request.split_manifest_digest != planned_fit.split_manifest_digest):
        raise ValueError("locked-refit worker origin or authorized fit identity is invalid")
    if (policy.digest != commitment.resource_execution_policy_digest
            or request.thread_limit != policy.cpu_threads
            or evidence.resource_observation is None
            or evidence.resource_observation.configured_threads != policy.cpu_threads
            or evidence.resource_observation.wall_seconds > policy.per_attempt_wall_seconds
            or (evidence.resource_observation.peak_rss_bytes is not None
                and evidence.resource_observation.peak_rss_bytes > policy.memory_threshold_bytes)
            ):
        raise ValueError("locked-refit resource evidence differs from authorized policy")
    if policy.memory_mode is MemoryEnforcementMode.OS_ENFORCED:
        kernel = evidence.os_boundary_observation
        if (kernel is None or kernel.get("tree_empty_after_kill") != 1
                or kernel.get("worker_privileges_dropped") != 1
                or type(kernel.get("worker_uid")) is not int or kernel["worker_uid"] <= 0
                or type(kernel.get("worker_gid")) is not int or kernel["worker_gid"] <= 0
                or kernel.get("memory_max_bytes") != policy.memory_threshold_bytes
                or kernel.get("swap_peak_bytes") != 0
                or kernel.get("cpu_quota_us") != policy.cpu_threads * 100000
                or kernel.get("cpu_period_us") != 100000):
            raise ValueError("locked-refit OS resource boundary was not verified and closed")
    input_path = Path(request.input_bundle_path)
    if (input_path.is_symlink() or not input_path.is_file()
            or hashlib.sha256(input_path.read_bytes()).hexdigest() != request.input_bundle_digest):
        raise ValueError("locked-refit input bundle differs from worker request")
    input_bundle = WorkerInputBundle.from_file(input_path)
    if (input_bundle.train_row_ids != expected_train_row_ids
            or input_bundle.eval_row_ids != expected_row_ids
            or input_bundle.evaluation_row_ids_digest != request.evaluation_row_ids_digest):
        raise ValueError("locked-refit training or evaluation row custody differs")
    if (evidence.prediction_block is None or evidence.prediction_path is None
            or evidence.prediction_digest is None or evidence.artifact_digest is None
            or evidence.artifact_path is None
            or evidence.resource_observation is None
            or evidence.reload_verification is None
            or not evidence.reload_verification.comparison_passed):
        raise ValueError("locked-refit worker evidence is incomplete")
    model_path = Path(evidence.artifact_path)
    if (model_path.resolve() != Path(request.output_artifact_path).resolve()
            or model_path.is_symlink() or not model_path.is_file()
            or hashlib.sha256(model_path.read_bytes()).hexdigest() != evidence.artifact_digest):
        raise ValueError("locked-refit model artifact differs from verified worker bytes")
    path = Path(evidence.prediction_path)
    if (path.resolve() != Path(request.prediction_output_path).resolve()
            or path.is_symlink() or not path.is_file()
            or hashlib.sha256(path.read_bytes()).hexdigest() != evidence.prediction_digest):
        raise ValueError("held-out prediction artifact differs from verified worker bytes")
    payload = WorkerPredictionPayload.from_file(path)
    block = evidence.prediction_block
    if (payload.evaluation_row_ids != expected_row_ids
            or block.row_ids != expected_row_ids
            or payload.values != block.values
            or payload.class_order != block.class_order
            or payload.prediction_kind is not block.prediction_kind
            or payload.prediction_kind is not request.expected_prediction_kind
            or payload.class_order != request.expected_class_order
            or payload.task_manifest_digest != request.task_manifest_digest
            or payload.split_manifest_digest != request.split_manifest_digest
            or payload.execution_commitment_digest != commitment.digest
            or block.fit_lineage.random_seed != planned_fit.seed
            or block.fit_lineage.learner_fit_digest != evidence.artifact_digest
            or evidence.reload_verification.original_prediction_payload_digest != evidence.prediction_digest
            or evidence.reload_verification.artifact_digest != evidence.artifact_digest
            or evidence.reload_verification.class_order != payload.class_order
            or not block.is_complete):
        raise ValueError("held-out prediction payload and authenticated block differ")
    if task_spec.class_labels:
        _validate_class_probability_payload(payload, task_spec, positive_class)
    elif payload.prediction_kind is not PredictionKind.SCALAR:
        raise ValueError("regression held-out predictions must be scalar")
    terminal_block = replace(block, evaluation_scope=EvaluationScope.TERMINAL)
    return V6MainlinePredictionExport(
        block=terminal_block, task_id=task_spec.task_id, comparator=comparator,
        metric_id=task_spec.metric.metric_id, positive_class=positive_class,
        finalist_id=finalist_id, planned_fit_id=request.planned_fit_id,
        authorization_digest=authorization.digest, commitment_digest=commitment.digest,
        started_receipt_digest=started.digest, finished_receipt_digest=finished.digest,
        resource_observation_digest=evidence.resource_observation.digest,
        prediction_artifact_sha256=evidence.prediction_digest,
        model_artifact_sha256=evidence.artifact_digest,
        input_bundle_sha256=request.input_bundle_digest,
        training_row_ids_digest=canonical_digest({"rows": expected_train_row_ids}),
        evaluation_row_ids_digest=canonical_digest({"rows": expected_row_ids}),
        worker_identity=started.worker_identity,
        os_boundary_observation_digest=(canonical_digest(evidence.os_boundary_observation)
                                        if evidence.os_boundary_observation is not None else None),
    )
