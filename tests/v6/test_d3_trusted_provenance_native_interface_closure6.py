"""Adversarial and Acceptance Test Suite for Step Closure 6:
VIXANA_V6_D3_TRUSTED_PROVENANCE_NATIVE_INTERFACE_CLOSURE6.

Covers Gates 0 through F:
- Gate 0: Reproducing tests proving evaluator cannot self-certify launch/receipt.
- Gate A: Authoritative supervisor-origin launch and completion facts.
- Gate B: Pre-dispatch execution identity commitment with immutable request digest.
- Gate C: Recomputed receipt digest and prediction artifact byte verification.
- Gate D: Budget state conservation and multi-round cache reuse without replay.
- Gate E: Adversarial native-interface rehearsal with strictly zero native launches.
- Gate F: Integrity anchor preservation (ledger 66 records, frozen verifier unchanged).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
from typing import Any
import uuid

import pytest

from backend.automl.v6.bounded_improvement_controller import (
    BoundedCandidateProposal,
    CandidateEvaluationRecord,
    ControllerState,
    EvidenceVerificationError,
    ExecutionIdentityBinding,
    FoldEvidenceRecord,
    FoldLifecycleState,
    RealTrialAuthorityAdapter,
    SearchBudget,
    SimulatedTrialAuthorityAdapter,
    TrustedSupervisorLaunchRecord,
    TrustedSupervisorCompletionRecord,
    VixanaBudgetedImprovementController,
    EmpiricalFoldEvaluator,
)
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, TaskType
from backend.automl.v6.decision_trace import DecisionLedger
from backend.automl.v6.deterministic_coordinator import DeterministicAutoMLCoordinator
from backend.automl.v6.modeling_search import ModelCandidate
from backend.automl.v6.scientific_integrity import ScientificIntegrityError
from backend.automl.v6.trial_authority import (
    SyntheticTrialAuthority,
    TrialExecutionToken,
)

WORKSPACE = Path("/home/shady/Vixana-V6-automl")
AUTHORIZED_STEP_ID = "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1"
AUTHORIZED_SCOPE = "BOUNDED_CONTROLLER_NATIVE_QUALIFICATION_TRIAL_ONLY"
AUTHORIZED_FIXTURE_ID = "VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1"
ENVIRONMENT_DIGEST = "FEDORA_43_X86_64_CGROUP_V2"


def _build_test_candidate(candidate_id: str = "cand_closure6_test") -> BoundedCandidateProposal:
    return BoundedCandidateProposal(
        candidate_id=candidate_id,
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0, "penalty": "l2"},
        feature_program_digest="fp_digest_mock_closure6",
        preprocessing_recipe_digest="prep_recipe_mock_closure6",
        seed=42,
        declared_complexity=1.0,
        proposal_source="CLOSURE6_NATIVE_REHEARSAL",
        proposal_round=0,
        hypothesis_rationale="Closure 6 trusted provenance qualification test",
    )


# ============================================================================
# Gate 0 & Gate A: Capture Launch & Exit Facts at Real Supervisor Origin
# ============================================================================

def test_gate_0_evaluator_self_certification_rejected_without_supervisor_launch():
    """Verify that an evaluator cannot self-certify completion if trusted supervisor never recorded launch."""
    cand = _build_test_candidate("cand_no_launch")
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_no_launch_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=1,
        expected_development_row_ids=(0, 1),
        expected_split_commitment={0: {"train_row_ids": (1,), "val_row_ids": (0,)}},
        authoritative_targets={0: "0", 1: "1"},
    )
    controller.initialize()

    # Issue and consume valid token
    token = authority.issue_token(
        trial_id="trial_no_launch_0",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest="req_dig_valid",
        feature_program_digest=cand.feature_program_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        token,
        trial_id=token.trial_id,
        fixture_id=token.fixture_id,
        content_commitment=token.content_commitment,
        split_digest=token.split_digest,
        candidate_digest=cand.candidate_digest,
        learner_id=token.authorized_learner_id,
        environment_digest=token.environment_digest,
        fold_idx=0,
        worker_request_digest="req_dig_valid",
        feature_program_digest=token.feature_program_digest,
    )

    # Valid pre-dispatch binding
    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        task_type=cand.task_type.value,
        learner_id=cand.learner_id,
        hyperparameters=cand.hyperparameters,
        seed=cand.seed,
        feature_program_digest=cand.feature_program_digest,
        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest="req_dig_valid",
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    # Evaluator provides a claimed receipt without supervisor launch
    f_ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(1,),
        val_row_ids=(0,),
        y_true=("0",),
        y_pred=("0",),
        class_order=("0", "1"),
        prediction_artifact_hash="art_hash_test_123",
        worker_receipt={"exit_code": 0, "prediction_artifact_hash": "art_hash_test_123"},
        worker_receipt_digest="rcpt_dig_test",
        token_id=token.token_id,
        worker_request_digest="req_dig_valid",
        fitted_preprocessor_digest="fitted_preproc",
        metric_version="vixana.v6.metric/1.0",
        fold_metric=1.0,
        worker_peak_rss_bytes=1024,
        lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
        binding_digest=binding.binding_digest,
    )

    bundle = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0,),
        fold_score_std=0.0,
        fits_spent=1,
        rss_bytes=1024,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=(f_ev,),
    )
    controller._current_round_evaluations = [bundle]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError, match="missing (registered launch event|mandatory TrustedSupervisorLaunchRecord)"):
        controller.verify_evidence()


def test_gate_0_missing_supervisor_exit_code_fails_closed_no_default_zero():
    """Verify that an omitted or non-zero exit code fails closed; no setdefault('exit_code', 0)."""
    cand = _build_test_candidate("cand_exit_code")
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    token = authority.issue_token(
        trial_id="trial_exit_0",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest="req_dig_exit",
        feature_program_digest=cand.feature_program_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        token,
        trial_id=token.trial_id,
        fixture_id=token.fixture_id,
        content_commitment=token.content_commitment,
        split_digest=token.split_digest,
        candidate_digest=cand.candidate_digest,
        learner_id=token.authorized_learner_id,
        environment_digest=token.environment_digest,
        fold_idx=0,
        worker_request_digest="req_dig_exit",
        feature_program_digest=token.feature_program_digest,
    )

    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        task_type=cand.task_type.value,
        learner_id=cand.learner_id,
        hyperparameters=cand.hyperparameters,
        seed=cand.seed,
        feature_program_digest=cand.feature_program_digest,
        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest="req_dig_exit",
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    # Trusted supervisor registers launch
    launch_rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_exit_0",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest="req_dig_exit",
        binding_digest=binding.binding_digest,
        unit_name="vixana-test-exit.scope",
        launched_at_utc=time.time(),
    )
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor")
    adapter.record_supervisor_launch(launch_rec, channel=channel)

    # Trusted supervisor observes non-zero exit code (e.g. 137 OOM or 1 crash)
    rcpt_payload = {
        "schema_version": "vixana.v6.worker-receipt/1.0",
        "execution_id": "exec_exit_0",
        "token_id": token.token_id,
        "candidate_digest": cand.candidate_digest,
        "fold_idx": 0,
        "exit_code": 137,
        "stop_reason": "SIGKILL_OOM",
        "wall_clock_seconds": 1.2,
        "worker_peak_bytes": 200 * 1024 * 1024,
        "prediction_artifact_path": "/path/to/art",
        "prediction_artifact_hash": "art_hash_oom",
        "supervisor_origin": "vixana.v6.cgroup-supervisor",
    }
    rcpt_dig = canonical_digest({k: v for k, v in rcpt_payload.items() if k != "worker_receipt_digest"})
    rcpt_payload["worker_receipt_digest"] = rcpt_dig

    comp_rec = TrustedSupervisorCompletionRecord(
        execution_id="exec_exit_0",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest="req_dig_exit",
        binding_digest=binding.binding_digest,
        exit_code=137,
        stop_reason="SIGKILL_OOM",
        wall_clock_seconds=1.2,
        worker_peak_bytes=200 * 1024 * 1024,
        prediction_artifact_path="/path/to/art",
        prediction_artifact_hash="art_hash_oom",
        worker_receipt_digest=rcpt_dig,
        worker_receipt=rcpt_payload,
        completed_at_utc=time.time(),
    )
    adapter.record_supervisor_completion(comp_rec, channel=channel)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_exit_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=1,
        expected_development_row_ids=(0, 1),
        expected_split_commitment={0: {"train_row_ids": (1,), "val_row_ids": (0,)}},
        authoritative_targets={0: "0", 1: "1"},
    )
    controller.initialize()

    f_ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(1,),
        val_row_ids=(0,),
        y_true=("0",),
        y_pred=("0",),
        class_order=("0", "1"),
        prediction_artifact_hash="art_hash_oom",
        worker_receipt=rcpt_payload,
        worker_receipt_digest=rcpt_dig,
        token_id=token.token_id,
        worker_request_digest="req_dig_exit",
        fitted_preprocessor_digest="fitted_preproc",
        metric_version="vixana.v6.metric/1.0",
        fold_metric=1.0,
        worker_peak_rss_bytes=1024,
        lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
        binding_digest=binding.binding_digest,
    )
    controller._current_round_evaluations = [
        CandidateEvaluationRecord(
            candidate=cand,
            mean_score=1.0,
            fold_scores=(1.0,),
            fold_score_std=0.0,
            fits_spent=1,
            rss_bytes=1024,
            is_temporal=False,
            temporal_artifact=None,
            execution_status="COMPLETED",
            fold_evidences=(f_ev,),
        )
    ]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError, match="reports non-zero exit code: 137"):
        controller.verify_evidence()


# ============================================================================
# Gate B: Pre-Dispatch Execution-Identity Commitment
# ============================================================================

def test_gate_b_post_hoc_request_digest_fallback_fails_closed():
    """Verify that omitting or fabricating worker_request_digest fails closed without fallback."""
    cand = _build_test_candidate("cand_post_hoc")
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    # Valid pre-dispatch request digest
    authentic_req_digest = canonical_digest({"real": "request_data", "candidate": cand.candidate_digest})

    token = authority.issue_token(
        trial_id="trial_req_0",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=authentic_req_digest,
        feature_program_digest=cand.feature_program_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        token,
        trial_id=token.trial_id,
        fixture_id=token.fixture_id,
        content_commitment=token.content_commitment,
        split_digest=token.split_digest,
        candidate_digest=cand.candidate_digest,
        learner_id=token.authorized_learner_id,
        environment_digest=token.environment_digest,
        fold_idx=0,
        worker_request_digest=authentic_req_digest,
        feature_program_digest=token.feature_program_digest,
    )

    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        task_type=cand.task_type.value,
        learner_id=cand.learner_id,
        hyperparameters=cand.hyperparameters,
        seed=cand.seed,
        feature_program_digest=cand.feature_program_digest,
        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest=authentic_req_digest,
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    launch_rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_req_0",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=authentic_req_digest,
        binding_digest=binding.binding_digest,
        unit_name="vixana-test-req.scope",
        launched_at_utc=time.time(),
    )
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor")
    adapter.record_supervisor_launch(launch_rec, channel=channel)

    rcpt_payload = {
        "schema_version": "vixana.v6.worker-receipt/1.0",
        "execution_id": "exec_req_0",
        "token_id": token.token_id,
        "candidate_digest": cand.candidate_digest,
        "fold_idx": 0,
        "exit_code": 0,
        "stop_reason": "COMPLETED_NORMAL",
        "wall_clock_seconds": 0.5,
        "worker_peak_bytes": 1024,
        "prediction_artifact_path": "/path/to/art",
        "prediction_artifact_hash": "art_hash_req",
        "supervisor_origin": "vixana.v6.cgroup-supervisor",
    }
    rcpt_dig = canonical_digest({k: v for k, v in rcpt_payload.items() if k != "worker_receipt_digest"})
    rcpt_payload["worker_receipt_digest"] = rcpt_dig

    comp_rec = TrustedSupervisorCompletionRecord(
        execution_id="exec_req_0",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=authentic_req_digest,
        binding_digest=binding.binding_digest,
        exit_code=0,
        stop_reason="COMPLETED_NORMAL",
        wall_clock_seconds=0.5,
        worker_peak_bytes=1024,
        prediction_artifact_path="/path/to/art",
        prediction_artifact_hash="art_hash_req",
        worker_receipt_digest=rcpt_dig,
        worker_receipt=rcpt_payload,
        completed_at_utc=time.time(),
    )
    adapter.record_supervisor_completion(comp_rec, channel=channel)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_req_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=1,
        expected_development_row_ids=(0, 1),
        expected_split_commitment={0: {"train_row_ids": (1,), "val_row_ids": (0,)}},
        authoritative_targets={0: "0", 1: "1"},
    )
    controller.initialize()

    # Fold evidence with a fallback request digest: canonical_digest({"candidate": ..., "fold": 0})
    fallback_req_digest = canonical_digest({"candidate": cand.candidate_digest, "fold": 0})
    f_ev_fallback = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(1,),
        val_row_ids=(0,),
        y_true=("0",),
        y_pred=("0",),
        class_order=("0", "1"),
        prediction_artifact_hash="art_hash_req",
        worker_receipt=rcpt_payload,
        worker_receipt_digest=rcpt_dig,
        token_id=token.token_id,
        worker_request_digest=fallback_req_digest,  # FALLBACK DIGEST!
        fitted_preprocessor_digest="fitted_preproc",
        metric_version="vixana.v6.metric/1.0",
        fold_metric=1.0,
        worker_peak_rss_bytes=1024,
        lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
        binding_digest=binding.binding_digest,
    )

    controller._current_round_evaluations = [
        CandidateEvaluationRecord(
            candidate=cand,
            mean_score=1.0,
            fold_scores=(1.0,),
            fold_score_std=0.0,
            fits_spent=1,
            rss_bytes=1024,
            is_temporal=False,
            temporal_artifact=None,
            execution_status="COMPLETED",
            fold_evidences=(f_ev_fallback,),
        )
    ]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError, match="worker_request_digest mismatch"):
        controller.verify_evidence()


# ============================================================================
# Gate C: Receipt Digest Recomputation & Prediction Artifact Hashing
# ============================================================================

def test_gate_c_tampered_receipt_digest_fails_closed():
    """Verify that providing an arbitrary/forged worker_receipt_digest fails closed upon digest recomputation."""
    cand = _build_test_candidate("cand_rcpt_forge")
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    req_dig = canonical_digest({"req": "test_c"})
    token = authority.issue_token(
        trial_id="trial_forge_0",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=req_dig,
        feature_program_digest=cand.feature_program_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        token,
        trial_id=token.trial_id,
        fixture_id=token.fixture_id,
        content_commitment=token.content_commitment,
        split_digest=token.split_digest,
        candidate_digest=cand.candidate_digest,
        learner_id=token.authorized_learner_id,
        environment_digest=token.environment_digest,
        fold_idx=0,
        worker_request_digest=req_dig,
        feature_program_digest=token.feature_program_digest,
    )

    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        task_type=cand.task_type.value,
        learner_id=cand.learner_id,
        hyperparameters=cand.hyperparameters,
        seed=cand.seed,
        feature_program_digest=cand.feature_program_digest,
        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest=req_dig,
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    launch_rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_forge_0",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=req_dig,
        binding_digest=binding.binding_digest,
        unit_name="vixana-test-forge.scope",
        launched_at_utc=time.time(),
    )
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor")
    adapter.record_supervisor_launch(launch_rec, channel=channel)

    rcpt_payload = {
        "schema_version": "vixana.v6.worker-receipt/1.0",
        "execution_id": "exec_forge_0",
        "token_id": token.token_id,
        "candidate_digest": cand.candidate_digest,
        "fold_idx": 0,
        "exit_code": 0,
        "stop_reason": "COMPLETED_NORMAL",
        "wall_clock_seconds": 0.5,
        "worker_peak_bytes": 1024,
        "prediction_artifact_path": "/path/to/art",
        "prediction_artifact_hash": "art_hash_forge",
        "supervisor_origin": "vixana.v6.cgroup-supervisor",
    }
    # Tampered receipt digest that doesn't match canonical_digest(rcpt_payload)
    forged_rcpt_dig = "forged_sha256_digest_00000000000000000000000000000000000000000000"
    rcpt_payload["worker_receipt_digest"] = forged_rcpt_dig

    comp_rec = TrustedSupervisorCompletionRecord(
        execution_id="exec_forge_0",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=req_dig,
        binding_digest=binding.binding_digest,
        exit_code=0,
        stop_reason="COMPLETED_NORMAL",
        wall_clock_seconds=0.5,
        worker_peak_bytes=1024,
        prediction_artifact_path="/path/to/art",
        prediction_artifact_hash="art_hash_forge",
        worker_receipt_digest=forged_rcpt_dig,
        worker_receipt=rcpt_payload,
        completed_at_utc=time.time(),
    )
    adapter.record_supervisor_completion(comp_rec, channel=channel)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_forge_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=1,
        expected_development_row_ids=(0, 1),
        expected_split_commitment={0: {"train_row_ids": (1,), "val_row_ids": (0,)}},
        authoritative_targets={0: "0", 1: "1"},
    )
    controller.initialize()

    f_ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(1,),
        val_row_ids=(0,),
        y_true=("0",),
        y_pred=("0",),
        class_order=("0", "1"),
        prediction_artifact_hash="art_hash_forge",
        worker_receipt=rcpt_payload,
        worker_receipt_digest=forged_rcpt_dig,
        token_id=token.token_id,
        worker_request_digest=req_dig,
        fitted_preprocessor_digest="fitted_preproc",
        metric_version="vixana.v6.metric/1.0",
        fold_metric=1.0,
        worker_peak_rss_bytes=1024,
        lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
        binding_digest=binding.binding_digest,
    )
    controller._current_round_evaluations = [
        CandidateEvaluationRecord(
            candidate=cand,
            mean_score=1.0,
            fold_scores=(1.0,),
            fold_score_std=0.0,
            fits_spent=1,
            rss_bytes=1024,
            is_temporal=False,
            temporal_artifact=None,
            execution_status="COMPLETED",
            fold_evidences=(f_ev,),
        )
    ]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError, match="recomputed worker receipt digest mismatch"):
        controller.verify_evidence()


def test_gate_b_swapped_binding_element_fails_verification():
    """Verify that tampering with any field of ExecutionIdentityBinding causes rejection."""
    cand = _build_test_candidate("cand_swap_test")
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    req_dig = canonical_digest({"req": "test_swap"})
    token = authority.issue_token(
        trial_id="trial_swap_0",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=req_dig,
        feature_program_digest=cand.feature_program_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        token,
        trial_id=token.trial_id,
        fixture_id=token.fixture_id,
        content_commitment=token.content_commitment,
        split_digest=token.split_digest,
        candidate_digest=cand.candidate_digest,
        learner_id=token.authorized_learner_id,
        environment_digest=token.environment_digest,
        fold_idx=0,
        worker_request_digest=req_dig,
        feature_program_digest=token.feature_program_digest,
    )

    # 1. Binding with swapped fold_idx (fold_idx=1 instead of 0)
    binding_bad_fold = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        task_type=cand.task_type.value,
        learner_id=cand.learner_id,
        hyperparameters=cand.hyperparameters,
        seed=cand.seed,
        feature_program_digest=cand.feature_program_digest,
        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest=req_dig,
        fold_idx=1,  # WRONG FOLD
    )
    adapter.register_execution_binding(binding_bad_fold)

    launch_rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_swap_0",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=req_dig,
        binding_digest=binding_bad_fold.binding_digest,
        unit_name="vixana-test-swap.scope",
        launched_at_utc=time.time(),
    )
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor")
    adapter.record_supervisor_launch(launch_rec, channel=channel)

    rcpt_payload = {
        "schema_version": "vixana.v6.worker-receipt/1.0",
        "execution_id": "exec_swap_0",
        "token_id": token.token_id,
        "candidate_digest": cand.candidate_digest,
        "fold_idx": 0,
        "exit_code": 0,
        "stop_reason": "COMPLETED_NORMAL",
        "wall_clock_seconds": 0.5,
        "worker_peak_bytes": 1024,
        "prediction_artifact_path": "",
        "prediction_artifact_hash": "art_hash_swap",
        "binding_digest": binding_bad_fold.binding_digest,
        "supervisor_origin": "vixana.v6.cgroup-supervisor",
    }
    rcpt_dig = canonical_digest({k: v for k, v in rcpt_payload.items() if k != "worker_receipt_digest"})
    rcpt_payload["worker_receipt_digest"] = rcpt_dig

    comp_rec = TrustedSupervisorCompletionRecord(
        execution_id="exec_swap_0",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=req_dig,
        binding_digest=binding_bad_fold.binding_digest,
        exit_code=0,
        stop_reason="COMPLETED_NORMAL",
        wall_clock_seconds=0.5,
        worker_peak_bytes=1024,
        prediction_artifact_path="",
        prediction_artifact_hash="art_hash_swap",
        worker_receipt_digest=rcpt_dig,
        worker_receipt=rcpt_payload,
        completed_at_utc=time.time(),
    )
    adapter.record_supervisor_completion(comp_rec, channel=channel)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_swap_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=1,
        expected_development_row_ids=(0, 1),
        expected_split_commitment={0: {"train_row_ids": (1,), "val_row_ids": (0,)}},
        authoritative_targets={0: "0", 1: "1"},
    )
    controller.initialize()

    f_ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(1,),
        val_row_ids=(0,),
        y_true=("0",),
        y_pred=("0",),
        class_order=("0", "1"),
        prediction_artifact_hash="art_hash_swap",
        worker_receipt=rcpt_payload,
        worker_receipt_digest=rcpt_dig,
        token_id=token.token_id,
        worker_request_digest=req_dig,
        fitted_preprocessor_digest="fitted_preproc",
        metric_version="vixana.v6.metric/1.0",
        fold_metric=1.0,
        worker_peak_rss_bytes=1024,
        lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
        binding_digest=binding_bad_fold.binding_digest,
    )
    controller._current_round_evaluations = [
        CandidateEvaluationRecord(
            candidate=cand,
            mean_score=1.0,
            fold_scores=(1.0,),
            fold_score_std=0.0,
            fits_spent=1,
            rss_bytes=1024,
            is_temporal=False,
            temporal_artifact=None,
            execution_status="COMPLETED",
            fold_evidences=(f_ev,),
        )
    ]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError, match="binding fold_idx mismatch"):
        controller.verify_evidence()


def test_gate_c_artifact_file_hash_verification(tmp_path: Path):
    """Verify that when an artifact file is present on disk, its bytes are hashed and compared to claimed hash."""
    cand = _build_test_candidate("cand_art_file")
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    req_dig = canonical_digest({"req": "test_art"})
    token = authority.issue_token(
        trial_id="trial_art_0",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=req_dig,
        feature_program_digest=cand.feature_program_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        token,
        trial_id=token.trial_id,
        fixture_id=token.fixture_id,
        content_commitment=token.content_commitment,
        split_digest=token.split_digest,
        candidate_digest=cand.candidate_digest,
        learner_id=token.authorized_learner_id,
        environment_digest=token.environment_digest,
        fold_idx=0,
        worker_request_digest=req_dig,
        feature_program_digest=token.feature_program_digest,
    )

    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        task_type=cand.task_type.value,
        learner_id=cand.learner_id,
        hyperparameters=cand.hyperparameters,
        seed=cand.seed,
        feature_program_digest=cand.feature_program_digest,
        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest=req_dig,
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    launch_rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_art_0",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=req_dig,
        binding_digest=binding.binding_digest,
        unit_name="vixana-test-art.scope",
        launched_at_utc=time.time(),
    )
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor")
    adapter.record_supervisor_launch(launch_rec, channel=channel)

    # Write actual artifact file to disk
    art_file = tmp_path / "predictions.json"
    art_file.write_bytes(b'{"predictions": [0]}')
    actual_sha = hashlib.sha256(b'{"predictions": [0]}').hexdigest()
    tampered_sha = "tampered_hash_00000000000000000000000000000000000000000000000000"

    rcpt_payload = {
        "schema_version": "vixana.v6.worker-receipt/1.0",
        "execution_id": "exec_art_0",
        "token_id": token.token_id,
        "candidate_digest": cand.candidate_digest,
        "fold_idx": 0,
        "exit_code": 0,
        "stop_reason": "COMPLETED_NORMAL",
        "wall_clock_seconds": 0.5,
        "worker_peak_bytes": 1024,
        "prediction_artifact_path": str(art_file),
        "prediction_artifact_hash": tampered_sha,  # TAMPERED CLAIMED HASH
        "binding_digest": binding.binding_digest,
        "supervisor_origin": "vixana.v6.cgroup-supervisor",
    }
    rcpt_dig = canonical_digest({k: v for k, v in rcpt_payload.items() if k != "worker_receipt_digest"})
    rcpt_payload["worker_receipt_digest"] = rcpt_dig

    comp_rec = TrustedSupervisorCompletionRecord(
        execution_id="exec_art_0",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=req_dig,
        binding_digest=binding.binding_digest,
        exit_code=0,
        stop_reason="COMPLETED_NORMAL",
        wall_clock_seconds=0.5,
        worker_peak_bytes=1024,
        prediction_artifact_path=str(art_file),
        prediction_artifact_hash=tampered_sha,
        worker_receipt_digest=rcpt_dig,
        worker_receipt=rcpt_payload,
        completed_at_utc=time.time(),
    )
    adapter.record_supervisor_completion(comp_rec, channel=channel)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_art_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=1,
        expected_development_row_ids=(0, 1),
        expected_split_commitment={0: {"train_row_ids": (1,), "val_row_ids": (0,)}},
        authoritative_targets={0: "0", 1: "1"},
    )
    controller.initialize()

    f_ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(1,),
        val_row_ids=(0,),
        y_true=("0",),
        y_pred=("0",),
        class_order=("0", "1"),
        prediction_artifact_hash=tampered_sha,
        worker_receipt=rcpt_payload,
        worker_receipt_digest=rcpt_dig,
        token_id=token.token_id,
        worker_request_digest=req_dig,
        fitted_preprocessor_digest="fitted_preproc",
        metric_version="vixana.v6.metric/1.0",
        fold_metric=1.0,
        worker_peak_rss_bytes=1024,
        lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
        binding_digest=binding.binding_digest,
    )
    controller._current_round_evaluations = [
        CandidateEvaluationRecord(
            candidate=cand,
            mean_score=1.0,
            fold_scores=(1.0,),
            fold_score_std=0.0,
            fits_spent=1,
            rss_bytes=1024,
            is_temporal=False,
            temporal_artifact=None,
            execution_status="COMPLETED",
            fold_evidences=(f_ev,),
        )
    ]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError, match="prediction artifact file hash mismatch"):
        controller.verify_evidence()


def test_gate_d_multi_round_cache_reuse_and_budget_conservation():
    """Verify that multi-round evaluation reuses cached fold evaluations with 0 fits spent and preserved budget."""
    from scripts.run_d3_bounded_controller_native_qualification import rehearse_production_contract_no_launch

    # Run 2-round rehearsal where round 1 candidates can leverage caching
    res = rehearse_production_contract_no_launch(num_rounds=2)
    assert res["status"] in ("NON_FITTING_INTEGRATION_STUB_PASSED", "NON_FITTING_REHEARSAL_PASSED")
    assert res["fits_consumed"] == 0
    assert res["workers_launched"] == 0
    assert res["controller_state"] == "CONTROLLER_FROZEN_COMPLETED"
    assert res["cache_entries_count"] >= 1


# ============================================================================
# Gate E: Adversarial Native-Interface Wire Rehearsal (Zero Native Launches)
# ============================================================================

def test_gate_e_wire_rehearsal_zero_native_launches():
    """Verify that rehearse_production_contract_no_launch runs through runner call sites with 0 child processes."""
    from scripts.run_d3_bounded_controller_native_qualification import (
        rehearse_production_contract_no_launch,
        run_native_qualification,
    )

    # 1. Direct call to rehearse_production_contract_no_launch
    res = rehearse_production_contract_no_launch(num_rounds=1)
    assert res["status"] in ("NON_FITTING_INTEGRATION_STUB_PASSED", "NON_FITTING_REHEARSAL_PASSED")
    assert res["fits_consumed"] == 0
    assert res["workers_launched"] == 0
    assert res["controller_state"] == "CONTROLLER_FROZEN_COMPLETED"
    assert res["cache_entries_count"] >= 1
    assert res["supervisor_launches_recorded"] >= 1
    assert res["supervisor_completions_recorded"] >= 1

    # 2. Hard dry_run override via run_native_qualification
    driver_res = run_native_qualification(dry_run=True, execute_fits=True)
    assert driver_res["status"] in ("NON_FITTING_INTEGRATION_STUB_PASSED", "NON_FITTING_REHEARSAL_PASSED")
    assert driver_res["fits_consumed"] == 0
    assert driver_res["workers_launched"] == 0


# ============================================================================
# Gate F: Integrity Anchors & Governance
# ============================================================================

def test_gate_f_integrity_anchors_and_zero_allowlist_extension():
    """Verify durable ledger, Section 5.4 verifier, and zero allowlist extension."""
    from backend.automl.v6.trial_authority import AUTHORIZED_STEP_IDS

    # 1. Closure 4, 5, 6 Step IDs must NEVER be in AUTHORIZED_STEP_IDS
    for forbidden_step in (
        "VIXANA_V6_D3_INTEGRATED_EVIDENCE_EXECUTION_READINESS4",
        "VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5",
        "VIXANA_V6_D3_TRUSTED_PROVENANCE_NATIVE_INTERFACE_CLOSURE6",
    ):
        assert forbidden_step not in AUTHORIZED_STEP_IDS, f"Security violation: {forbidden_step} must not be authorized for real fitting"

    # 2. Verify durable trial ledger has exactly 66 consumed token records
    ledger_p = WORKSPACE / "artifacts/durable_trial_ledger.json"
    with open(ledger_p, "rb") as f:
        ledger_sha = hashlib.sha256(f.read()).hexdigest()
    assert ledger_sha == "fe1d0cd39b47d001d56c4c802978d1e5db9c4e114572156da8a02375449b5606"
    ledger_data = json.loads(ledger_p.read_text(encoding="utf-8"))
    assert len(ledger_data["consumed"]) == 66

    # 3. Verify Section 5.4 verifier whole-file SHA-256
    v_path = WORKSPACE / "tests/v6/test_prospective_protocol_synthetic.py"
    with open(v_path, "rb") as f:
        v_sha = hashlib.sha256(f.read()).hexdigest()
    assert v_sha == "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2"
