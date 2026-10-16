"""Integrated Evidence and Execution Readiness Test Suite (C1 - C10).

Covers findings F1 through F10 for milestone:
STEP_ID: VIXANA_V6_D3_INTEGRATED_EVIDENCE_EXECUTION_READINESS4

GUARANTEES:
- Zero genuine model fits.
- Zero real trial tokens issued or consumed.
- Durable trial authority ledger preserved bitwise identical.
- Frozen prospective verifier preserved bitwise identical.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import math
from pathlib import Path
import secrets
from typing import Any
import uuid

import numpy as np
import pytest

from backend.automl.v6.bounded_improvement_controller import (
    BudgetSnapshot,
    CandidateEvaluationRecord,
    ControllerState,
    EvidenceVerificationError,
    ExecutionIdentityBinding,
    ExecutionIntegrityError,
    FoldEvidenceRecord,
    TrustedSupervisorLaunchRecord,
    TrustedSupervisorCompletionRecord,
    FoldLifecycleState,
    FOLD_EVIDENCE_SCHEMA_VERSION,
    MetricDirection,
    ModelCandidate,
    PartialFoldExecutionError,
    PreLaunchExecutionError,
    RealTrialAuthorityAdapter,
    SearchBudget,
    SimulatedTrialAuthorityAdapter,
    TaskType,
    TrialAuthorityControllerAdapter,
    TrialExecutionToken,
    VixanaBudgetedImprovementController,
    compute_metric_score,
    compute_paired_difference_statistics,
    canonical_digest,
    validate_finite_float,
    EmpiricalFoldEvaluator,
)
from backend.automl.v6.trial_authority import (
    AUTHORIZED_FIXTURE_ID,
    AUTHORIZED_SCOPE,
    AUTHORIZED_STEP_ID,
    GLOBAL_TRIAL_AUTHORITY,
    SyntheticTrialAuthority,
)
from scripts.run_d3_bounded_controller_native_qualification import (
    run_native_qualification,
    STEP_ID as QUAL_STEP_ID,
)


# ============================================================================
# Helpers and Test Fixtures
# ============================================================================

def _create_mock_empirical_evidence(
    candidate: ModelCandidate,
    authority_adapter: Any,
    fold_scores: tuple[float, ...] = (1.0, 1.0, 1.0),
    fold_score_std: float = 0.0,
    val_rows_per_fold: int = 2,
    artifact_hash: str = "art_hash_mock_12345",
) -> CandidateEvaluationRecord:
    """Helper creating mock empirical evidence record satisfying all production verification gates."""
    num_folds = len(fold_scores)
    total_val_rows = num_folds * val_rows_per_fold

    if fold_score_std == 0.0 and len(fold_scores) > 1 and not all(math.isclose(s, fold_scores[0]) for s in fold_scores):
        mean_s = sum(fold_scores) / len(fold_scores)
        variance = sum((s - mean_s) ** 2 for s in fold_scores) / (len(fold_scores) - 1)
        calculated_std = math.sqrt(variance)
    else:
        calculated_std = fold_score_std

    fold_evidences = []
    auth = getattr(authority_adapter, "_authority", None) or getattr(authority_adapter, "authority", None)

    for fold_i, score in enumerate(fold_scores):
        tok_id = f"tok_mock_{candidate.candidate_digest[:8]}_f{fold_i}_{uuid.uuid4().hex[:6]}"
        rcpt_dig = f"rcpt_dig_{tok_id}"

        # Register token consumption on authority adapter
        if auth is not None:
            if hasattr(auth, "_consumed_token_ids"):
                auth._consumed_token_ids.add(tok_id)
            if hasattr(auth, "_consumption_records"):
                auth._consumption_records.append({
                    "token_id": tok_id,
                    "trial_id": f"trial_{tok_id}",
                    "candidate_digest": candidate.candidate_digest,
                    "learner_id": candidate.learner_id,
                    "step_id": AUTHORIZED_STEP_ID,
                    "fold_idx": fold_i,
                    "worker_request_digest": "req" * 10,
                    "fixture_id": AUTHORIZED_FIXTURE_ID,
                    "feature_program_digest": "",
                })
        elif hasattr(authority_adapter, "consumed_tokens"):
            authority_adapter.consumed_tokens.add(tok_id)

        val_rows = tuple(range(fold_i * val_rows_per_fold, (fold_i + 1) * val_rows_per_fold))
        train_rows = tuple(r for r in range(total_val_rows) if r not in val_rows)
        y_true = tuple("0" if r % 2 == 0 else "1" for r in val_rows)
        num_correct = int(round(score * val_rows_per_fold))
        y_pred = tuple(y_true[idx] if idx < num_correct else ("1" if y_true[idx] == "0" else "0") for idx in range(val_rows_per_fold))
        y_proba = tuple((0.9, 0.1) if p == "0" else (0.1, 0.9) for p in y_pred)
        actual_metric = num_correct / val_rows_per_fold

        art_path = f"/tmp/vixana_art_test4_{candidate.candidate_digest[:8]}_f{fold_i}.json"
        art_payload = {
            "schema_version": "vixana.v6.scored_predictions/1.0",
            "fold_idx": fold_i,
            "proposal_digest": candidate.candidate_digest,
            "candidate_digest": candidate.candidate_digest,
            "val_row_ids": list(val_rows),
            "y_pred": list(y_pred),
            "y_proba": list(y_proba),
        }
        with open(art_path, "w", encoding="utf-8") as f:
            json.dump(art_payload, f)
        with open(art_path, "rb") as f:
            artifact_hash = hashlib.sha256(f.read()).hexdigest()

        # Register worker launch and receipt
        authority_adapter.record_worker_launch(
            token_id=tok_id,
            candidate_digest=candidate.candidate_digest,
            fold_idx=fold_i,
            worker_request_digest="req" * 10,
            launch_record={
                "token_id": tok_id,
                "candidate_digest": candidate.candidate_digest,
                "fold_idx": fold_i,
                "timestamp": 150.0,
            },
        )
        worker_rcpt = {
            "schema_version": "vixana.v6.worker-receipt/1.0",
            "exit_code": 0,
            "candidate_digest": candidate.candidate_digest,
            "fold_idx": fold_i,
            "token_id": tok_id,
            "prediction_artifact_path": art_path,
            "prediction_artifact_hash": artifact_hash,
            "worker_peak_bytes": 1024 * 1024,
        }
        rcpt_dig = canonical_digest(worker_rcpt)
        worker_rcpt["worker_receipt_digest"] = rcpt_dig
        authority_adapter.record_worker_receipt(
            worker_receipt_digest=rcpt_dig,
            token_id=tok_id,
            candidate_digest=candidate.candidate_digest,
            fold_idx=fold_i,
            receipt=worker_rcpt,
        )

        ctrl = None
        import inspect
        cur_frame = inspect.currentframe()
        if cur_frame and cur_frame.f_back and "controller" in cur_frame.f_back.f_locals:
            ctrl = cur_frame.f_back.f_locals["controller"]
        eff_split = getattr(ctrl, "split_digest", "SPLIT") if ctrl else "SPLIT"
        eff_content = getattr(ctrl, "content_commitment", "CONTENT") if ctrl else "CONTENT"

        model_cand = candidate.to_model_candidate()
        binding = ExecutionIdentityBinding.create(
            proposal_digest=candidate.candidate_digest,
            executable_candidate_digest=model_cand.candidate_digest,
            learner_id=candidate.learner_id,
            hyperparameters=candidate.hyperparameters,
            seed=candidate.seed,
            feature_program_digest=candidate.feature_program_digest,
            preprocessing_recipe_digest=candidate.preprocessing_recipe_digest,
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment=eff_content,
            split_digest=eff_split,
            environment_digest="FEDORA_43_X86_64_CGROUP_V2",
            step_id=AUTHORIZED_STEP_ID,
            worker_request_digest="req" * 10,
            fold_idx=fold_i,
            task_type=candidate.task_type.value,
        )
        if hasattr(authority_adapter, "register_execution_binding"):
            authority_adapter.register_execution_binding(binding)

        channel = None
        if hasattr(authority_adapter, "create_supervisor_channel"):
            channel = authority_adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor")
        sup_launch = TrustedSupervisorLaunchRecord(
            execution_id=f"exec_{tok_id}",
            supervisor_origin="vixana.v6.cgroup-supervisor",
            token_id=tok_id,
            candidate_digest=candidate.candidate_digest,
            fold_idx=fold_i,
            worker_request_digest="req" * 10,
            binding_digest=binding.binding_digest,
            unit_name=f"unit_{tok_id}",
            launched_at_utc=150.0,
        )
        if hasattr(authority_adapter, "record_supervisor_launch"):
            authority_adapter.record_supervisor_launch(sup_launch, channel=channel)

        sup_comp = TrustedSupervisorCompletionRecord(
            execution_id=f"exec_{tok_id}",
            supervisor_origin="vixana.v6.cgroup-supervisor",
            token_id=tok_id,
            candidate_digest=candidate.candidate_digest,
            fold_idx=fold_i,
            worker_request_digest="req" * 10,
            binding_digest=binding.binding_digest,
            exit_code=0,
            stop_reason="COMPLETED",
            wall_clock_seconds=0.1,
            worker_peak_bytes=1024 * 1024,
            prediction_artifact_path=art_path,
            prediction_artifact_hash=artifact_hash,
            worker_receipt_digest=rcpt_dig,
            worker_receipt=worker_rcpt,
            completed_at_utc=151.0,
        )
        if hasattr(authority_adapter, "record_supervisor_completion"):
            authority_adapter.record_supervisor_completion(sup_comp, channel=channel)

        f_ev = FoldEvidenceRecord(
            candidate_digest=candidate.candidate_digest,
            fold_idx=fold_i,
            train_row_ids=train_rows,
            val_row_ids=val_rows,
            y_true=y_true,
            y_pred=y_pred,
            worker_receipt_digest=rcpt_dig,
            token_id=tok_id,
            worker_request_digest="req" * 10,
            binding_digest=binding.binding_digest,
            fitted_preprocessor_digest="prep_dig_mock",
            metric_version="1.0",
            fold_metric=actual_metric,
            lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
            schema_version=FOLD_EVIDENCE_SCHEMA_VERSION,
            prediction_artifact_path=art_path,
            prediction_artifact_hash=artifact_hash,
            class_order=("0", "1"),
            y_proba=y_proba,
        )
        fold_evidences.append(f_ev)

    actual_fold_metrics = tuple(f.fold_metric for f in fold_evidences)
    mean_score = sum(actual_fold_metrics) / len(actual_fold_metrics)
    return CandidateEvaluationRecord(
        candidate=candidate,
        mean_score=mean_score,
        fold_scores=actual_fold_metrics,
        fold_score_std=calculated_std,
        fits_spent=len(fold_scores),
        rss_bytes=1024 * 1024,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=tuple(fold_evidences),
    )


# ============================================================================
# C1: Full Successful Simulated Stub Workflow
# ============================================================================

def test_c1_full_successful_simulated_stub_workflow():
    """Verify that simulated workflow executes all transitions end-to-end with zero real fits."""
    authority_adapter = SimulatedTrialAuthorityAdapter(step_id="STEP_MOCK", scope="SCOPE_MOCK")
    budget = SearchBudget(
        max_rounds=2,
        candidate_budget_max=4,
        fit_budget_max=12,
        branching_factor_max=2,
        patience_max=2,
        epsilon_min=0.001,
        deadline_seconds=240.0,
    )
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_sim_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=3,
        execution_mode="SIMULATED_NON_FITTING",
        budget=budget,
        authority_adapter=authority_adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id="STEP_MOCK",
    )
    initial_real_consumed = len(GLOBAL_TRIAL_AUTHORITY.consumed_tokens)

    # 1. Initialize -> INITIAL_FRONTIER_PROPOSING
    controller.initialize()
    assert controller.current_state == ControllerState.INITIAL_FRONTIER_PROPOSING

    # 2. Round 0 Proposals -> CANDIDATES_EVALUATING
    props_r0 = controller.propose_initial_frontier()
    assert len(props_r0) >= 2
    assert controller.current_state == ControllerState.CANDIDATES_EVALUATING

    # 3. Round 0 Evaluation -> EVIDENCE_VERIFYING
    evals_r0 = controller.evaluate_candidates()
    assert len(evals_r0) == len(props_r0)
    for ev in evals_r0:
        assert ev.execution_status == "COMPLETED"
        assert ev.fits_spent == 3
    assert controller.current_state == ControllerState.EVIDENCE_VERIFYING

    # 4. Round 0 Evidence Verification -> INCUMBENT_UPDATING
    controller.verify_evidence()
    assert controller.current_state == ControllerState.INCUMBENT_UPDATING

    # 5. Round 0 Incumbent Update -> STOPPING_EVALUATING
    inc_r0 = controller.update_incumbent()
    assert inc_r0 is not None
    assert controller.current_state == ControllerState.STOPPING_EVALUATING

    # 6. Round 0 Stopping Evaluation & Close Round -> IMPROVEMENTS_PROPOSING
    stop_r0 = controller.evaluate_stopping_criteria()
    assert stop_r0.should_stop is False
    controller.close_current_round(stop_r0)
    assert controller.current_state == ControllerState.IMPROVEMENTS_PROPOSING

    # 7. Round 1 Proposals -> CANDIDATES_EVALUATING
    props_r1 = controller.propose_improvements()
    assert len(props_r1) >= 1
    assert controller.current_state == ControllerState.CANDIDATES_EVALUATING

    # 8. Round 1 Evaluation, Verification & Incumbent
    evals_r1 = controller.evaluate_candidates()
    controller.verify_evidence()
    inc_r1 = controller.update_incumbent()
    assert inc_r1 is not None

    # 9. Round 1 Stop & Close -> Frozen Completed
    stop_r1 = controller.evaluate_stopping_criteria()
    controller.close_current_round(stop_r1)
    assert controller.current_state == ControllerState.CONTROLLER_FROZEN_COMPLETED

    # Verify zero real trial tokens or fits consumed
    assert len(GLOBAL_TRIAL_AUTHORITY.consumed_tokens) == initial_real_consumed


# ============================================================================
# C2: Production Empirical Rejection Suite (Adversarial Non-Fitting Rejections)
# ============================================================================

def test_c2_production_empirical_rejection_suite():
    """Verify that every defective, forged, or inconsistent empirical record is rejected fail-closed."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    expected_splits = {
        0: {"train_row_ids": (2, 3, 4, 5), "val_row_ids": (0, 1)},
        1: {"train_row_ids": (0, 1, 4, 5), "val_row_ids": (2, 3)},
        2: {"train_row_ids": (0, 1, 2, 3), "val_row_ids": (4, 5)},
    }
    authoritative_targets = {0: "0", 1: "1", 2: "0", 3: "1", 4: "0", 5: "1"}

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_empirical_rej_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=3,
        expected_development_row_ids=(0, 1, 2, 3, 4, 5),
        expected_split_commitment=expected_splits,
        authoritative_targets=authoritative_targets,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    # Gate 1: Missing worker receipt
    rec_valid = _create_mock_empirical_evidence(cand, adapter, fold_scores=(1.0, 1.0, 1.0))
    tok0_id = rec_valid.fold_evidences[0].token_id
    tok0_rcpt_dig = rec_valid.fold_evidences[0].worker_receipt_digest
    saved_rcpt = adapter.get_worker_receipt(tok0_rcpt_dig)
    adapter._worker_receipts.pop(tok0_rcpt_dig, None)
    controller._current_round_evaluations = [rec_valid]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="missing registered worker receipt"):
        controller.verify_evidence()
    adapter._worker_receipts[tok0_rcpt_dig] = saved_rcpt

    # Gate 2: Non-zero exit code
    bad_rcpt_exit = dict(saved_rcpt)
    bad_rcpt_exit["exit_code"] = 137
    adapter._worker_receipts[tok0_rcpt_dig] = bad_rcpt_exit
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="reports non-zero exit code: 137"):
        controller.verify_evidence()
    adapter._worker_receipts[tok0_rcpt_dig] = saved_rcpt

    # Gate 3: Candidate digest mismatch in receipt
    bad_rcpt_cand = dict(saved_rcpt)
    bad_rcpt_cand["candidate_digest"] = "forged_cand_digest_999"
    adapter._worker_receipts[tok0_rcpt_dig] = bad_rcpt_cand
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="receipt candidate mismatch"):
        controller.verify_evidence()
    adapter._worker_receipts[tok0_rcpt_dig] = saved_rcpt

    # Gate 4: Fold index mismatch in receipt
    bad_rcpt_fold = dict(saved_rcpt)
    bad_rcpt_fold["fold_idx"] = 2
    adapter._worker_receipts[tok0_rcpt_dig] = bad_rcpt_fold
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="receipt fold index mismatch"):
        controller.verify_evidence()
    adapter._worker_receipts[tok0_rcpt_dig] = saved_rcpt

    # Gate 5: Prediction artifact hash mismatch
    bad_rcpt_hash = dict(saved_rcpt)
    bad_rcpt_hash["prediction_artifact_hash"] = "hash_expected_abcdef"
    adapter._worker_receipts[tok0_rcpt_dig] = bad_rcpt_hash
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="prediction artifact hash mismatch between receipt and fold evidence"):
        controller.verify_evidence()
    adapter._worker_receipts[tok0_rcpt_dig] = saved_rcpt

    # Gate 6: Missing worker launch event
    saved_launch = adapter.get_launch_event(tok0_id)
    adapter._launch_records.pop(tok0_id, None)
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="missing registered launch event"):
        controller.verify_evidence()
    adapter._launch_records[tok0_id] = saved_launch

    # Gate 7: Unconsumed / unauthenticated token
    saved_consumption_recs = list(authority._consumption_records)
    authority._consumed_token_ids.discard(tok0_id)
    authority._consumption_records = [r for r in authority._consumption_records if r.get("token_id") != tok0_id]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="is not authenticated or consumed"):
        controller.verify_evidence()
    authority._consumed_token_ids.add(tok0_id)
    authority._consumption_records = saved_consumption_recs

    # Gate 8: Token replay across folds
    f0 = rec_valid.fold_evidences[0]
    bad_evs_replay = (f0, dataclasses.replace(rec_valid.fold_evidences[1], token_id=f0.token_id), rec_valid.fold_evidences[2])
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=bad_evs_replay)]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="Token ID replay detected"):
        controller.verify_evidence()

    # Gate 9: Lifecycle state not COMPLETED_VERIFIED
    bad_evs_state = (dataclasses.replace(f0, lifecycle_state=FoldLifecycleState.LAUNCHED_VERIFIED), rec_valid.fold_evidences[1], rec_valid.fold_evidences[2])
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=bad_evs_state)]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="expected COMPLETED_VERIFIED"):
        controller.verify_evidence()

    # Gate 10: Inconsistent class_order across folds
    bad_evs_class = (f0, dataclasses.replace(rec_valid.fold_evidences[1], class_order=("1", "0")), rec_valid.fold_evidences[2])
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=bad_evs_class)]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="diverges from fold 0 class_order"):
        controller.verify_evidence()

    # Gate 11: Incomplete class_order missing class "1" required by authoritative targets
    bad_evs_incomplete_cls = (
        dataclasses.replace(f0, class_order=("0",), y_proba=None),
        dataclasses.replace(rec_valid.fold_evidences[1], class_order=("0",), y_proba=None),
        dataclasses.replace(rec_valid.fold_evidences[2], class_order=("0",), y_proba=None),
    )
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=bad_evs_incomplete_cls)]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="missing from class_order"):
        controller.verify_evidence()


# ============================================================================
# C3: Finite-Number Attack Suite (NaN, +/-Inf, Booleans Rejected)
# ============================================================================

def test_c3_finite_number_attack_suite():
    """Verify that NaN, Inf, and Booleans injected anywhere are rejected by validate_finite_float."""
    # Test validate_finite_float helper directly
    with pytest.raises(TypeError, match="must be numeric float, got bool"):
        validate_finite_float(True, "test_bool")
    with pytest.raises(TypeError, match="must be numeric float, got bool"):
        validate_finite_float(False, "test_bool")
    with pytest.raises(ValueError, match="must be finite float, got: nan"):
        validate_finite_float(float("nan"), "test_nan")
    with pytest.raises(ValueError, match="must be finite float, got: inf"):
        validate_finite_float(float("inf"), "test_inf")
    with pytest.raises(ValueError, match="must be finite float, got: -inf"):
        validate_finite_float(float("-inf"), "test_neg_inf")
    with pytest.raises(TypeError, match="must be numeric float, got str"):
        validate_finite_float("invalid", "test_str")

    # In controller verify_evidence
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_finite_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=3,
        expected_development_row_ids=(0, 1, 2, 3, 4, 5),
        expected_split_commitment={
            0: {"train_row_ids": (2, 3, 4, 5), "val_row_ids": (0, 1)},
            1: {"train_row_ids": (0, 1, 4, 5), "val_row_ids": (2, 3)},
            2: {"train_row_ids": (0, 1, 2, 3), "val_row_ids": (4, 5)},
        },
        authoritative_targets={0: "0", 1: "1", 2: "0", 3: "1", 4: "0", 5: "1"},
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]
    rec_valid = _create_mock_empirical_evidence(cand, adapter, fold_scores=(1.0, 1.0, 1.0))

    # Injected NaN in mean_score
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, mean_score=float("nan"))]
    with pytest.raises(EvidenceVerificationError, match="non-finite metric"):
        controller.verify_evidence()

    # Injected Inf in fold_score_std
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_score_std=float("inf"))]
    with pytest.raises(EvidenceVerificationError, match="non-finite metric"):
        controller.verify_evidence()

    # Injected NaN in fold_scores
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_scores=(1.0, float("nan"), 1.0))]
    with pytest.raises(EvidenceVerificationError, match="non-finite metric"):
        controller.verify_evidence()

    # Injected NaN in fold_metric
    f0_bad = dataclasses.replace(rec_valid.fold_evidences[0], fold_metric=float("nan"))
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=(f0_bad, rec_valid.fold_evidences[1], rec_valid.fold_evidences[2]))]
    with pytest.raises(EvidenceVerificationError, match="non-finite fold_metric"):
        controller.verify_evidence()


# ============================================================================
# C4: Native Driver Sample SD Compatibility (ddof=1 vs ddof=0)
# ============================================================================

def test_c4_native_driver_sample_sd_compatibility():
    """Verify sample SD (ddof=1) vs population SD (ddof=0) contract with nonconstant 3-fold scores."""
    fold_metrics = [0.80, 0.85, 0.90]
    sample_sd = float(np.std(fold_metrics, ddof=1))  # 0.05
    pop_sd = float(np.std(fold_metrics, ddof=0))      # ~0.0408248

    assert math.isclose(sample_sd, 0.05, abs_tol=1e-6)
    assert math.isclose(pop_sd, 0.040824829, abs_tol=1e-5)
    assert not math.isclose(sample_sd, pop_sd, abs_tol=1e-3)

    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    expected_splits_60 = {
        0: {"train_row_ids": tuple(range(20, 60)), "val_row_ids": tuple(range(0, 20))},
        1: {"train_row_ids": tuple(list(range(0, 20)) + list(range(40, 60))), "val_row_ids": tuple(range(20, 40))},
        2: {"train_row_ids": tuple(range(0, 40)), "val_row_ids": tuple(range(40, 60))},
    }
    targets_60 = {i: "0" if i % 2 == 0 else "1" for i in range(60)}

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_sd_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=3,
        expected_development_row_ids=tuple(range(60)),
        expected_split_commitment=expected_splits_60,
        authoritative_targets=targets_60,
    )
    controller.initialize()
    props = controller.propose_initial_frontier()
    cand = props[0]
    cand_pop = props[1]

    # Candidate with correct sample SD passes verification
    rec_sample_sd = _create_mock_empirical_evidence(
        cand,
        adapter,
        fold_scores=tuple(fold_metrics),
        fold_score_std=sample_sd,
        val_rows_per_fold=20,
    )
    controller._current_round_evaluations = [rec_sample_sd]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller.verify_evidence()

    # Candidate with population SD is strictly rejected by dispersion gate
    rec_pop_sd = _create_mock_empirical_evidence(
        cand_pop,
        adapter,
        fold_scores=tuple(fold_metrics),
        fold_score_std=pop_sd,
        val_rows_per_fold=20,
    )
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller._current_round_evaluations = [rec_pop_sd]
    with pytest.raises(EvidenceVerificationError, match="fold_score_std dispersion mismatch"):
        controller.verify_evidence()


# ============================================================================
# C5: Budget Chaos and Conservation Suite
# ============================================================================

def test_c5_budget_chaos_and_conservation_suite():
    """Verify strict SearchBudget mutator guards, immutable snapshots, and crash accounting."""
    budget = SearchBudget(authorized_fits_count=10)

    # 1. Reject negative values on raw attribute assignment
    with pytest.raises(ValueError, match="cannot be negative"):
        budget.authorized_fits_count = -1
    with pytest.raises(ValueError, match="cannot be negative"):
        budget.reserved_fits_count = -3

    # 2. Reject bool values
    with pytest.raises(TypeError, match="must be an integer, got bool"):
        budget.authorized_fits_count = True
    with pytest.raises(TypeError, match="must be an integer, got bool"):
        budget.authorized_fits_count = False

    # 3. Reject non-integer / non-finite floats
    with pytest.raises(TypeError, match="must be an integer, got float"):
        budget.authorized_fits_count = 3.14
    with pytest.raises(TypeError, match="must be an integer, got float"):
        budget.authorized_fits_count = float("nan")
    with pytest.raises(TypeError, match="must be an integer, got float"):
        budget.authorized_fits_count = float("inf")

    # 4. Constructor validation
    with pytest.raises(ValueError, match="cannot be negative"):
        SearchBudget(authorized_fits_count=-5)

    # 5. Immutable snapshot
    snap = budget.snapshot()
    assert snap.authorized_fits_count == 10
    with pytest.raises(dataclasses.FrozenInstanceError):
        snap.authorized_fits_count = 20

    # 6. Crash recovery in controller without unearned refund
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_crash_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        budget=budget,
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda cand: (_ for _ in ()).throw(RuntimeError("Worker OOM Killed"))),
        num_folds=3,
        expected_development_row_ids=(0, 1, 2, 3, 4, 5),
        expected_split_commitment={
            0: {"train_row_ids": (2, 3, 4, 5), "val_row_ids": (0, 1)},
            1: {"train_row_ids": (0, 1, 4, 5), "val_row_ids": (2, 3)},
            2: {"train_row_ids": (0, 1, 2, 3), "val_row_ids": (4, 5)},
        },
        authoritative_targets={0: "0", 1: "1", 2: "0", 3: "1", 4: "0", 5: "1"},
    )
    controller.initialize()
    controller.propose_initial_frontier()
    with pytest.raises(RuntimeError, match="Worker OOM Killed"):
        controller.evaluate_candidates()

    # Budget recorded attempted fits and unknown outcomes; no unearned refunds
    assert budget.attempted_physical_fits_count == 3
    assert budget.launch_outcome_unknown_fits_count == 3
    assert budget.reserved_fits_count == 0
    budget.verify_conservation()

    # 7. Pre-launch failure releases reservations cleanly with zero spent
    budget2 = SearchBudget(authorized_fits_count=10)
    controller2 = VixanaBudgetedImprovementController(
        dataset_id="ds_prelaunch_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        budget=budget2,
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda cand: (_ for _ in ()).throw(PreLaunchExecutionError("Host PSI headroom breached"))),
        num_folds=3,
        expected_development_row_ids=(0, 1, 2, 3, 4, 5),
        expected_split_commitment={
            0: {"train_row_ids": (2, 3, 4, 5), "val_row_ids": (0, 1)},
            1: {"train_row_ids": (0, 1, 4, 5), "val_row_ids": (2, 3)},
            2: {"train_row_ids": (0, 1, 2, 3), "val_row_ids": (4, 5)},
        },
        authoritative_targets={0: "0", 1: "1", 2: "0", 3: "1", 4: "0", 5: "1"},
    )
    controller2.initialize()
    controller2.propose_initial_frontier()
    with pytest.raises(PreLaunchExecutionError, match="Host PSI headroom breached"):
        controller2.evaluate_candidates()
    assert budget2.reserved_fits_count == 0
    assert budget2.attempted_physical_fits_count == 0
    budget2.verify_conservation()


# ============================================================================
# C6: Cache Reuse and Identity Suite
# ============================================================================

def test_c6_cache_reuse_and_identity_suite():
    """Verify cache hit verification under 5-way identity, zero fits spent, and budget conservation."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    budget = SearchBudget(authorized_fits_count=12)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_cache_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        budget=budget,
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=3,
        expected_development_row_ids=(0, 1, 2, 3, 4, 5),
        expected_split_commitment={
            0: {"train_row_ids": (2, 3, 4, 5), "val_row_ids": (0, 1)},
            1: {"train_row_ids": (0, 1, 4, 5), "val_row_ids": (2, 3)},
            2: {"train_row_ids": (0, 1, 2, 3), "val_row_ids": (4, 5)},
        },
        authoritative_targets={0: "0", 1: "1", 2: "0", 3: "1", 4: "0", 5: "1"},
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    # Pre-populate historical evaluation and cache
    eval_rec = _create_mock_empirical_evidence(cand, adapter, fold_scores=(1.0, 1.0, 1.0))
    adapter.record_cache_entry(
        dataset_id=controller.dataset_id,
        split_digest=controller.split_digest,
        candidate_digest=cand.candidate_digest,
        feature_program_digest=cand.feature_program_digest,
        environment_digest=controller.environment_digest,
        evaluation_result={
            "mean_score": eval_rec.mean_score,
            "fold_scores": eval_rec.fold_scores,
            "fold_score_std": eval_rec.fold_score_std,
            "rss_bytes": eval_rec.rss_bytes,
            "temporal_artifact": eval_rec.temporal_artifact,
            "fold_evidences": eval_rec.fold_evidences,
        },
    )
    controller._current_round_proposals = [cand]
    controller._state = ControllerState.CANDIDATES_EVALUATING

    # Evaluate candidates hits cache in empirical mode -> status VERIFIED_CACHE_REUSE
    evals = controller.evaluate_candidates()
    assert len(evals) == 1
    assert evals[0].execution_status == "VERIFIED_CACHE_REUSE"
    assert evals[0].fits_spent == 0
    assert budget.verified_cache_reuses_count == 1
    assert budget.attempted_physical_fits_count == 0

    # Verify evidence accepts VERIFIED_CACHE_REUSE with 0 fits spent
    controller.verify_evidence()

    # Forged cache record with non-zero fits_spent is rejected
    controller._state = ControllerState.EVIDENCE_VERIFYING
    forged_cache_rec = dataclasses.replace(evals[0], fits_spent=3)
    controller._current_round_evaluations = [forged_cache_rec]
    with pytest.raises(EvidenceVerificationError, match="has VERIFIED_CACHE_REUSE status but non-zero fits_spent"):
        controller.verify_evidence()

    # Cache miss under differing environment digest
    miss_entry = adapter.check_cache(
        dataset_id=controller.dataset_id,
        split_digest=controller.split_digest,
        candidate_digest=cand.candidate_digest,
        feature_program_digest=cand.feature_program_digest,
        environment_digest="DIFFERENT_HOST_ENV_64",
    )
    assert miss_entry is None


# ============================================================================
# C7: Run-Scoped Files and Collision Refusal Suite
# ============================================================================

def test_c7_run_scoped_files_and_collision_refusal_suite(tmp_path: Path):
    """Verify run_id regex validation, symlink rejection, and file collision refusal."""
    # 1. Invalid run_id with path traversal or illegal characters
    with pytest.raises(ValueError, match="Invalid run_id"):
        run_native_qualification(dry_run=False, execute_fits=True, run_id="../../escape_dir")
    with pytest.raises(ValueError, match="Invalid run_id"):
        run_native_qualification(dry_run=False, execute_fits=True, run_id="run$bad!char")

    # 2. Symlinked output directory rejection
    real_dir = tmp_path / "real_dir"
    real_dir.mkdir()
    sym_dir = tmp_path / "sym_dir"
    sym_dir.symlink_to(real_dir)
    with pytest.raises(ValueError, match="Refusing to use symlinked directory"):
        run_native_qualification(dry_run=False, execute_fits=True, output_dir=sym_dir)

    # 3. Existing file collision refusal
    run_dir = tmp_path / "test_collision_run"
    run_dir.mkdir()
    receipt_file = run_dir / "d3_bounded_controller_native_receipt.json"
    receipt_file.write_text("existing historical receipt")
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        run_native_qualification(dry_run=False, execute_fits=True, output_dir=run_dir)

    # 4. Dry run unconditionally forces zero fits
    res = run_native_qualification(dry_run=True, execute_fits=True)
    assert res["status"] in ("NON_FITTING_INTEGRATION_STUB_PASSED", "NON_FITTING_REHEARSAL_PASSED")
    assert res["fits_consumed"] == 0
    assert res["workers_launched"] == 0


# ============================================================================
# C8: Dataset Protocol and Tampering Suite
# ============================================================================

def test_c8_dataset_protocol_and_tampering_suite():
    """Verify incomplete OOF coverage, split mismatch, target tampering, and temporal empirical rejection."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_proto_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=3,
        expected_development_row_ids=(0, 1, 2, 3, 4, 5),
        expected_split_commitment={
            0: {"train_row_ids": (2, 3, 4, 5), "val_row_ids": (0, 1)},
            1: {"train_row_ids": (0, 1, 4, 5), "val_row_ids": (2, 3)},
            2: {"train_row_ids": (0, 1, 2, 3), "val_row_ids": (4, 5)},
        },
        authoritative_targets={0: "0", 1: "1", 2: "0", 3: "1", 4: "0", 5: "1"},
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]
    rec_valid = _create_mock_empirical_evidence(cand, adapter, fold_scores=(1.0, 1.0, 1.0))

    # 1. Incomplete OOF coverage (missing row 5)
    f2_missing_row = dataclasses.replace(rec_valid.fold_evidences[2], val_row_ids=(4,), y_true=("0",), y_pred=("0",), y_proba=((0.9, 0.1),))
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=(rec_valid.fold_evidences[0], rec_valid.fold_evidences[1], f2_missing_row))]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="val_row_ids mismatch against expected split commitment"):
        controller.verify_evidence()

    # 2. Target tampering against authoritative_targets
    f0_tampered_y = dataclasses.replace(rec_valid.fold_evidences[0], y_true=("1", "1"))
    controller._current_round_evaluations = [dataclasses.replace(rec_valid, fold_evidences=(f0_tampered_y, rec_valid.fold_evidences[1], rec_valid.fold_evidences[2]))]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="target tampering detected for row 0"):
        controller.verify_evidence()

    # 3. Temporal candidate evaluation in empirical mode
    controller._state = ControllerState.EVIDENCE_VERIFYING
    rec_temporal = dataclasses.replace(rec_valid, is_temporal=True)
    controller._current_round_evaluations = [rec_temporal]
    with pytest.raises(EvidenceVerificationError, match="Temporal empirical evidence verification not qualified"):
        controller.verify_evidence()


# ============================================================================
# C9: Paired Difference and Metric Direction Suite
# ============================================================================

def test_c9_paired_difference_and_metric_direction_suite():
    """Verify paired comparison statistics, non-finite differences rejection, and incumbent gate."""
    # 1. Finite float validation on paired difference
    with pytest.raises(ValueError, match="must be finite float"):
        compute_paired_difference_statistics([0.8, float("nan")], [0.7, 0.7])
    with pytest.raises(ValueError, match="must be finite float"):
        compute_paired_difference_statistics([0.8, 0.9], [0.7, float("inf")])

    # 2. Valid paired difference statistics
    d_bar, se_d = compute_paired_difference_statistics([0.80, 0.85, 0.90], [0.85, 0.90, 0.95])
    assert math.isclose(d_bar, 0.05, abs_tol=1e-6)
    assert se_d is not None

    # 3. Discrepancy between candidate fold score vector and individual fold metrics
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_paired_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=3,
        expected_development_row_ids=(0, 1, 2, 3, 4, 5),
        expected_split_commitment={
            0: {"train_row_ids": (2, 3, 4, 5), "val_row_ids": (0, 1)},
            1: {"train_row_ids": (0, 1, 4, 5), "val_row_ids": (2, 3)},
            2: {"train_row_ids": (0, 1, 2, 3), "val_row_ids": (4, 5)},
        },
        authoritative_targets={0: "0", 1: "1", 2: "0", 3: "1", 4: "0", 5: "1"},
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]
    rec_valid = _create_mock_empirical_evidence(cand, adapter, fold_scores=(1.0, 1.0, 1.0))

    controller._state = ControllerState.EVIDENCE_VERIFYING
    # Tampered candidate fold_scores: reported fold_scores[1] = 0.5 != f_ev.fold_metric 1.0
    rec_tampered = dataclasses.replace(rec_valid, fold_scores=(1.0, 0.5, 1.0), mean_score=0.83333333)
    controller._current_round_evaluations = [rec_tampered]
    with pytest.raises(EvidenceVerificationError, match=r"fold_scores\[1\] discrepancy"):
        controller.verify_evidence()


# ============================================================================
# C10: End-to-End Zero-Fit Governance and Ledger Invariance Suite
# ============================================================================

def test_c10_governance_gate_and_ledger_invariance():
    """Verify bitwise preservation of durable ledger, frozen Section 5.4 verifier, and zero execution."""
    ledger_path = Path("artifacts/durable_trial_ledger.json")
    assert ledger_path.exists(), "artifacts/durable_trial_ledger.json must exist"

    raw_bytes = ledger_path.read_bytes()
    sha = hashlib.sha256(raw_bytes).hexdigest()
    assert sha == "fe1d0cd39b47d001d56c4c802978d1e5db9c4e114572156da8a02375449b5606", (
        f"Durable ledger hash corrupted: {sha}"
    )

    data = json.loads(raw_bytes.decode("utf-8"))
    assert len(data.get("consumed", [])) == 66, "Durable ledger must contain exactly 66 consumed tokens"

    # Frozen Section 5.4 verifier bitwise check
    verifier_path = Path("tests/v6/test_prospective_protocol_synthetic.py")
    assert verifier_path.exists()
    verifier_sha = hashlib.sha256(verifier_path.read_bytes()).hexdigest()
    assert verifier_sha == "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2", (
        f"Frozen verifier hash corrupted: {verifier_sha}"
    )

    # Step ID invariant check
    assert QUAL_STEP_ID in (
        "VIXANA_V6_D3_INTEGRATED_EVIDENCE_EXECUTION_READINESS4",
        "VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5",
        "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1",
    )
