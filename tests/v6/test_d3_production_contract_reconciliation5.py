"""Dedicated Production Contract Reconciliation and Independent Evidence Integration Gate Tests.

Step ID: VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5
Previous Step: VIXANA_V6_D3_INTEGRATED_EVIDENCE_EXECUTION_READINESS4

Verifies Gates A through F and non-negotiable governance invariants:
- Gate A: Reconciled production call interfaces and AST signatures
- Gate B: Proposal-to-execution identity binding attack matrix
- Gate C: Provenance, receipt authenticity, and evaluator self-certification rejection
- Gate D: Rehearsal under zero physical fits and path/symlink guards
- Gate E: Multi-round cache reuse without token replay collisions
- Gate F: Kernel-level atomic no-clobber and symlink defense
- Integrity Gate: Preserved active ledger (66 records) and frozen verifier hashes
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import hashlib
import inspect
import json
import os
from pathlib import Path
import time
import pytest
from typing import Any

from backend.automl.v6.bounded_improvement_controller import (
    BoundedCandidateProposal,
    CandidateEvaluationRecord,
    ControllerState,
    EvidenceVerificationError,
    ExecutionIdentityBinding,
    ExecutionIntegrityError,
    FoldEvidenceRecord,
    FoldLifecycleState,
    FOLD_EVIDENCE_SCHEMA_VERSION,
    MetricDirection,
    ModelCandidate,
    RealTrialAuthorityAdapter,
    SearchBudget,
    SimulatedTrialAuthorityAdapter,
    TaskType,
    TrialExecutionToken,
    TrustedSupervisorLaunchRecord,
    TrustedSupervisorCompletionRecord,
    WORKER_RECEIPT_SCHEMA_VERSION,
    VixanaBudgetedImprovementController,
    compute_metric_score,
    canonical_digest,
    EmpiricalFoldEvaluator,
)
from backend.automl.v6.decision_trace import (
    DecisionEvent,
    DecisionKind,
    DecisionLedger,
    DecisionStage,
    GovernanceMode,
)
from backend.automl.v6.scientific_integrity import ScientificIntegrityError
from backend.automl.v6.trial_authority import (
    AUTHORIZED_FIXTURE_ID,
    AUTHORIZED_SCOPE,
    AUTHORIZED_STEP_ID,
    AUTHORIZED_STEP_IDS,
    SyntheticTrialAuthority,
)
from scripts.run_d3_bounded_controller_native_qualification import (
    run_native_qualification,
    STEP_ID as QUAL_STEP_ID,
)


# ============================================================================
# Helpers
# ============================================================================

def _build_test_candidate(cand_id: str = "cand_reconciliation_0") -> BoundedCandidateProposal:
    return BoundedCandidateProposal(
        candidate_id=cand_id,
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0, "penalty": "l2"},
        preprocessing_recipe_digest=hashlib.sha256(b"preproc_recipe_reconcile_v1").hexdigest(),
        seed=42,
        proposal_round=0,
        proposal_source="BASELINE_LINEAR",
        hypothesis_rationale="Baseline linear proposal for reconciliation gate test",
        feature_program_digest=hashlib.sha256(b"feat_prog_reconcile_v1").hexdigest(),
    )


def _create_verified_evidence_bundle(
    cand: BoundedCandidateProposal,
    adapter: RealTrialAuthorityAdapter,
    *,
    step_id: str = AUTHORIZED_STEP_ID,
    fixture_id: str = AUTHORIZED_FIXTURE_ID,
    fold_scores: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> CandidateEvaluationRecord:
    splits = {
        0: {"train": (2, 3, 4, 5), "val": (0, 1)},
        1: {"train": (0, 1, 4, 5), "val": (2, 3)},
        2: {"train": (0, 1, 2, 3), "val": (4, 5)},
    }
    model_cand = cand.to_model_candidate()
    fold_evs = []

    for fold_idx in range(3):
        req_digest = canonical_digest({"cand": model_cand.candidate_digest, "fold": fold_idx})
        token = adapter.request_authorization(
            trial_id=f"rec_trial_{cand.candidate_id}_{fold_idx}",
            fixture_id=fixture_id,
            content_commitment="CONTENT_reconcile",
            split_digest="SPLIT_reconcile",
            candidate_digest=cand.candidate_digest,
            learner_id=cand.learner_id,
            fold_idx=fold_idx,
            worker_request_digest=req_digest,
            environment_digest="FEDORA_43_X86_64_CGROUP_V2",
            step_id=step_id,
            scope=AUTHORIZED_SCOPE,
        )
        adapter.validate_and_consume(
            token,
            trial_id=token.trial_id,
            fixture_id=token.fixture_id,
            content_commitment=token.content_commitment,
            split_digest=token.split_digest,
            candidate_digest=cand.candidate_digest,
            learner_id=token.authorized_learner_id,
            environment_digest=token.environment_digest,
            fold_idx=fold_idx,
            worker_request_digest=req_digest,
        )

        binding = ExecutionIdentityBinding.create(
            proposal_digest=cand.candidate_digest,
            executable_candidate_digest=model_cand.candidate_digest,
            learner_id=cand.learner_id,
            hyperparameters=cand.hyperparameters,
            seed=cand.seed,
            feature_program_digest=cand.feature_program_digest,
            preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
            fixture_id=fixture_id,
            content_commitment="CONTENT_reconcile",
            split_digest="SPLIT_reconcile",
            environment_digest="FEDORA_43_X86_64_CGROUP_V2",
            step_id=step_id,
            worker_request_digest=req_digest,
            fold_idx=fold_idx,
            task_type=cand.task_type.value,
        )
        adapter.register_execution_binding(binding)

        channel = adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor")
        launch_ev = {
            "token_id": token.token_id,
            "candidate_digest": cand.candidate_digest,
            "fold_idx": fold_idx,
            "worker_request_digest": req_digest,
            "binding_digest": binding.binding_digest,
            "proposal_digest": cand.candidate_digest,
        }
        adapter.record_worker_launch(
            token_id=token.token_id,
            launch_event=launch_ev,
            binding_digest=binding.binding_digest,
            proposal_digest=cand.candidate_digest,
        )
        sup_launch = TrustedSupervisorLaunchRecord(
            execution_id=f"exec_rec_{cand.candidate_id}_{fold_idx}",
            supervisor_origin="vixana.v6.cgroup-supervisor",
            token_id=token.token_id,
            candidate_digest=cand.candidate_digest,
            fold_idx=fold_idx,
            worker_request_digest=req_digest,
            binding_digest=binding.binding_digest,
            unit_name=f"vixana-unit-rec-{fold_idx}.scope",
            launched_at_utc=time.time(),
        )
        adapter.record_supervisor_launch(sup_launch, channel=channel)

        val_rows = splits[fold_idx]["val"]
        val_y_preds = tuple("0" if r % 2 == 0 else "1" for r in val_rows)
        art_path = f"/tmp/vixana_art_rec_{cand.candidate_id}_{fold_idx}.json"
        art_payload = {
            "schema_version": "vixana.v6.scored_predictions/1.0",
            "fold_idx": fold_idx,
            "proposal_digest": cand.candidate_digest,
            "val_row_ids": list(val_rows),
            "y_pred": list(val_y_preds),
        }
        with open(art_path, "w", encoding="utf-8") as f:
            json.dump(art_payload, f)
        with open(art_path, "rb") as f:
            art_hash = hashlib.sha256(f.read()).hexdigest()

        rcpt = {
            "schema_version": "vixana.v6.worker-receipt/1.0",
            "exit_code": 0,
            "candidate_digest": cand.candidate_digest,
            "fold_idx": fold_idx,
            "token_id": token.token_id,
            "prediction_artifact_path": art_path,
            "prediction_artifact_hash": art_hash,
            "worker_peak_bytes": 1024 * 1024,
        }
        rcpt_dig = canonical_digest(rcpt)
        rcpt["worker_receipt_digest"] = rcpt_dig
        adapter.record_worker_receipt(
            token_id=token.token_id,
            worker_receipt=rcpt,
            binding_digest=binding.binding_digest,
        )
        sup_comp = TrustedSupervisorCompletionRecord(
            execution_id=f"exec_rec_{cand.candidate_id}_{fold_idx}",
            supervisor_origin="vixana.v6.cgroup-supervisor",
            token_id=token.token_id,
            candidate_digest=cand.candidate_digest,
            fold_idx=fold_idx,
            worker_request_digest=req_digest,
            binding_digest=binding.binding_digest,
            exit_code=0,
            stop_reason="COMPLETED",
            wall_clock_seconds=0.1,
            worker_peak_bytes=1024 * 1024,
            prediction_artifact_path=art_path,
            prediction_artifact_hash=art_hash,
            worker_receipt_digest=rcpt_dig,
            worker_receipt=rcpt,
            completed_at_utc=time.time(),
        )
        adapter.record_supervisor_completion(sup_comp, channel=channel)

        f_ev = FoldEvidenceRecord(
            candidate_digest=cand.candidate_digest,
            fold_idx=fold_idx,
            train_row_ids=splits[fold_idx]["train"],
            val_row_ids=val_rows,
            y_true=val_y_preds,
            y_pred=val_y_preds,
            class_order=("0", "1"),
            prediction_artifact_path=art_path,
            prediction_artifact_hash=art_hash,
            worker_receipt=rcpt,
            worker_receipt_digest=rcpt_dig,
            token_id=token.token_id,
            worker_request_digest=req_digest,
            fitted_preprocessor_digest="fitted_preproc_rec",
            metric_version="vixana.v6.metric/1.0",
            fold_metric=fold_scores[fold_idx],
            worker_peak_rss_bytes=1024 * 1024,
            lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
            binding_digest=binding.binding_digest,
        )
        fold_evs.append(f_ev)

    return CandidateEvaluationRecord(
        candidate=cand,
        mean_score=float(sum(fold_scores) / len(fold_scores)),
        fold_scores=fold_scores,
        fold_score_std=0.0,
        fits_spent=3,
        rss_bytes=1024 * 1024,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=tuple(fold_evs),
    )


# ============================================================================
# Gate A: Reconciled Production Call Interfaces & AST Signatures
# ============================================================================

def test_gate_a_reconciled_production_call_interfaces_and_ast_signatures():
    """Verify that runner call signatures and adapter methods accept both keyword and positional forms."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    # 1. record_worker_launch keyword arguments (as called in native runner)
    adapter.record_worker_launch(
        token_id="tok_kw_test",
        launch_event={"token_id": "tok_kw_test", "event": "launched"},
        binding_digest="b_dig_1",
        proposal_digest="p_dig_1",
    )
    assert adapter.get_launch_event("tok_kw_test")["event"] == "launched"

    # 2. record_worker_launch positional legacy arguments
    adapter.record_worker_launch(
        "tok_pos_test",
        "cand_pos",
        0,
        "req_dig_pos",
        {"token_id": "tok_pos_test", "event": "pos_launch"},
    )
    assert adapter.get_launch_event("tok_pos_test")["event"] == "pos_launch"

    # 3. record_worker_receipt keyword arguments (as called in native runner)
    adapter.record_worker_receipt(
        token_id="tok_rcpt_kw",
        worker_receipt={"token_id": "tok_rcpt_kw", "exit_code": 0, "prediction_artifact_hash": "h1"},
        binding_digest="b_dig_2",
    )
    assert adapter.get_worker_receipt("tok_rcpt_kw")["exit_code"] == 0

    # 4. record_worker_receipt positional legacy arguments
    adapter.record_worker_receipt(
        "rcpt_dig_pos",
        "tok_rcpt_pos",
        "cand_pos_2",
        0,
        {"token_id": "tok_rcpt_pos", "exit_code": 0, "prediction_artifact_hash": "h2"},
    )
    assert adapter.get_worker_receipt("rcpt_dig_pos")["exit_code"] == 0
    assert adapter.get_worker_receipt("tok_rcpt_pos")["exit_code"] == 0

    # 5. FoldEvidenceRecord lifecycle_state string-to-enum coercion in __post_init__
    f_rec_str = FoldEvidenceRecord(
        candidate_digest="c1",
        fold_idx=0,
        train_row_ids=(0, 1),
        val_row_ids=(2, 3),
        y_true=(0, 1),
        y_pred=(0, 1),
        lifecycle_state="COMPLETED_VERIFIED",
    )
    assert f_rec_str.lifecycle_state == FoldLifecycleState.COMPLETED_VERIFIED
    assert isinstance(f_rec_str.lifecycle_state, FoldLifecycleState)

    f_rec_enum = FoldEvidenceRecord(
        candidate_digest="c1",
        fold_idx=0,
        train_row_ids=(0, 1),
        val_row_ids=(2, 3),
        y_true=(0, 1),
        y_pred=(0, 1),
        lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
    )
    assert f_rec_enum.lifecycle_state == FoldLifecycleState.COMPLETED_VERIFIED

    with pytest.raises((ValueError, TypeError), match="Invalid fold lifecycle state"):
        FoldEvidenceRecord(
            candidate_digest="c1",
            fold_idx=0,
            train_row_ids=(0, 1),
            val_row_ids=(2, 3),
            y_true=(0, 1),
            y_pred=(0, 1),
            lifecycle_state="ILLEGAL_LIFECYCLE_STATE",
        )

    # 6. Static AST signature analysis on runner script
    runner_path = Path("scripts/run_d3_bounded_controller_native_qualification.py")
    tree = ast.parse(runner_path.read_text())
    launch_calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "record_worker_launch"]
    receipt_calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "record_worker_receipt"]

    assert len(launch_calls) >= 1, "Expected runner to invoke record_worker_launch in rehearsal"
    assert len(receipt_calls) >= 1, "Expected runner to invoke record_worker_receipt in rehearsal"

    for call in launch_calls:
        kw_names = {kw.arg for kw in call.keywords}
        assert "token_id" in kw_names or len(call.args) >= 1, "record_worker_launch must provide token_id"
    for call in receipt_calls:
        kw_names = {kw.arg for kw in call.keywords}
        assert ("token_id" in kw_names or "worker_receipt_digest" in kw_names or len(call.args) >= 1), "record_worker_receipt must provide identifier"


# ============================================================================
# Gate B: Proposal-to-Execution Identity Binding Attack Matrix
# ============================================================================

def test_gate_b_proposal_to_execution_identity_attack_matrix():
    """Verify that tampering with any field of ExecutionIdentityBinding or swapping identities fails closed."""
    cand = _build_test_candidate("cand_binding_matrix")
    model_cand = cand.to_model_candidate()

    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=model_cand.candidate_digest,
        learner_id=cand.learner_id,
        hyperparameters=cand.hyperparameters,
        seed=cand.seed,
        feature_program_digest=cand.feature_program_digest,
        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_matrix",
        split_digest="SPLIT_matrix",
        environment_digest="FEDORA_43_X86_64_CGROUP_V2",
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest="req_dig_valid",
        fold_idx=0,
        task_type=cand.task_type.value,
    )

    # 1. Authentic binding verifies
    assert binding.verify() is True

    # 2. Tampered proposal_digest
    tampered_prop = dataclasses.replace(binding, proposal_digest="forged_prop_digest")
    with pytest.raises(ScientificIntegrityError, match="ExecutionIdentityBinding digest mismatch"):
        tampered_prop.verify()

    # 3. Tampered executable_candidate_digest
    tampered_exec = dataclasses.replace(binding, executable_candidate_digest="forged_exec_cand_digest")
    with pytest.raises(ScientificIntegrityError, match="ExecutionIdentityBinding digest mismatch"):
        tampered_exec.verify()

    # 4. Tampered learner_id
    tampered_learner = dataclasses.replace(binding, learner_id="decision_tree")
    with pytest.raises(ScientificIntegrityError, match="ExecutionIdentityBinding digest mismatch"):
        tampered_learner.verify()

    # 5. Tampered hyperparameters
    tampered_hp = dataclasses.replace(binding, hyperparameters={"C": 999.0})
    with pytest.raises(ScientificIntegrityError, match="ExecutionIdentityBinding digest mismatch"):
        tampered_hp.verify()

    # 6. Tampered seed
    tampered_seed = dataclasses.replace(binding, seed=9999)
    with pytest.raises(ScientificIntegrityError, match="ExecutionIdentityBinding digest mismatch"):
        tampered_seed.verify()

    # 7. Tampered fold_idx
    tampered_fold = dataclasses.replace(binding, fold_idx=1)
    with pytest.raises(ScientificIntegrityError, match="ExecutionIdentityBinding digest mismatch"):
        tampered_fold.verify()

    # 8. Tampered environment_digest
    tampered_env = dataclasses.replace(binding, environment_digest="UBUNTU_TAMPERED")
    with pytest.raises(ScientificIntegrityError, match="ExecutionIdentityBinding digest mismatch"):
        tampered_env.verify()

    # 9. Verify controller fail-closed rejection on swapped proposal in verify_evidence
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_matrix_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest="FEDORA_43_X86_64_CGROUP_V2",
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
    valid_bundle = _create_verified_evidence_bundle(cand, adapter)
    controller._current_round_evaluations = [valid_bundle]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    # Swapped candidate proposal in bundle
    other_cand = dataclasses.replace(
        _build_test_candidate("cand_other_proposal"),
        hyperparameters={"C": 0.01, "penalty": "l2"},
    )
    swapped_cand_bundle = dataclasses.replace(valid_bundle, candidate=other_cand)
    controller._current_round_evaluations = [swapped_cand_bundle]
    with pytest.raises(EvidenceVerificationError, match="candidate_digest mismatch"):
        controller.verify_evidence()


# ============================================================================
# Gate C: Provenance & Evaluator Self-Certification Rejection
# ============================================================================

def test_gate_c_provenance_and_evaluator_self_certification_rejection():
    """Verify that evaluator claims are rejected if not backed by trusted authority supervisor records."""
    cand = _build_test_candidate("cand_prov_test")
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_prov_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest="FEDORA_43_X86_64_CGROUP_V2",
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
    valid_bundle = _create_verified_evidence_bundle(cand, adapter)
    tok0_id = valid_bundle.fold_evidences[0].token_id
    tok0_rcpt_dig = valid_bundle.fold_evidences[0].worker_receipt_digest
    saved_rcpt = dict(adapter.get_worker_receipt(tok0_rcpt_dig))

    # 1. Non-zero exit code rejection
    bad_exit_rcpt = dict(saved_rcpt, exit_code=1)
    adapter._worker_receipts[tok0_rcpt_dig] = bad_exit_rcpt
    controller._current_round_evaluations = [valid_bundle]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="reports non-zero exit code: 1"):
        controller.verify_evidence()
    adapter._worker_receipts[tok0_rcpt_dig] = saved_rcpt

    # 2. Missing exit code rejection
    no_exit_rcpt = {k: v for k, v in saved_rcpt.items() if k != "exit_code"}
    adapter._worker_receipts[tok0_rcpt_dig] = no_exit_rcpt
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="missing mandatory field 'exit_code'"):
        controller.verify_evidence()
    adapter._worker_receipts[tok0_rcpt_dig] = saved_rcpt

    # 3. Empty prediction artifact hash rejection
    empty_art_rcpt = dict(saved_rcpt, prediction_artifact_hash="")
    adapter._worker_receipts[tok0_rcpt_dig] = empty_art_rcpt
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="empty prediction_artifact_hash"):
        controller.verify_evidence()
    adapter._worker_receipts[tok0_rcpt_dig] = saved_rcpt

    # 4. Mismatched prediction artifact hash rejection
    mismatched_art_rcpt = dict(saved_rcpt, prediction_artifact_hash="art_hash_tampered_value")
    adapter._worker_receipts[tok0_rcpt_dig] = mismatched_art_rcpt
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="prediction artifact hash mismatch between receipt and fold evidence"):
        controller.verify_evidence()
    adapter._worker_receipts[tok0_rcpt_dig] = saved_rcpt

    # 5. Missing launch record rejection
    saved_launch = adapter.get_launch_event(tok0_id)
    adapter._launch_records.pop(tok0_id, None)
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="missing registered launch event"):
        controller.verify_evidence()
    adapter._launch_records[tok0_id] = saved_launch

    # 6. Replayed token across folds rejection
    f0 = valid_bundle.fold_evidences[0]
    bad_folds = (f0, dataclasses.replace(valid_bundle.fold_evidences[1], token_id=f0.token_id), valid_bundle.fold_evidences[2])
    controller._current_round_evaluations = [dataclasses.replace(valid_bundle, fold_evidences=bad_folds)]
    controller._state = ControllerState.EVIDENCE_VERIFYING
    with pytest.raises(EvidenceVerificationError, match="Token ID replay detected"):
        controller.verify_evidence()


# ============================================================================
# Gate D: Rehearsal Zero Physical Fits & Security Path Guards
# ============================================================================

def test_gate_d_rehearsal_zero_physical_fits_and_path_traversal_guards(tmp_path: Path):
    """Verify that rehearsal runs end-to-end under zero physical fits and guards against path manipulation."""
    # 1. Dry run execution completes without fits
    res = run_native_qualification(dry_run=True, execute_fits=True)
    assert res["status"] in ("NON_FITTING_INTEGRATION_STUB_PASSED", "NON_FITTING_REHEARSAL_PASSED")
    assert res["fits_consumed"] == 0
    assert res["workers_launched"] == 0
    assert res["controller_state"] == ControllerState.CONTROLLER_FROZEN_COMPLETED.value
    assert res["cache_entries_count"] >= 1
    assert res["incumbent_id"] is not None

    # 2. Rejection of invalid or path-traversal run_id
    with pytest.raises(ValueError, match="Invalid run_id"):
        run_native_qualification(dry_run=False, execute_fits=True, run_id="../../../etc/passwd")
    with pytest.raises(ValueError, match="Invalid run_id"):
        run_native_qualification(dry_run=False, execute_fits=True, run_id="run id with spaces")

    # 3. Rejection of symlinked output directory
    target_dir = tmp_path / "actual_target_dir"
    target_dir.mkdir()
    sym_dir = tmp_path / "sym_target_dir"
    sym_dir.symlink_to(target_dir)
    with pytest.raises(ValueError, match="Refusing to use symlinked directory"):
        run_native_qualification(dry_run=False, execute_fits=True, output_dir=sym_dir)

    # 4. Refusal to clobber existing receipt
    occupied_dir = tmp_path / "occupied_run"
    occupied_dir.mkdir()
    (occupied_dir / "d3_bounded_controller_native_receipt.json").write_text("existing receipt data")
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        run_native_qualification(dry_run=False, execute_fits=True, output_dir=occupied_dir)


# ============================================================================
# Gate E: Multi-Round Cache Reuse & Zero Collision
# ============================================================================

def test_gate_e_multi_round_cache_reuse_and_zero_collision():
    """Verify that multiple rounds reuse cache cleanly with zero fits and without token replay collisions."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    budget = SearchBudget(authorized_fits_count=12)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_multi_round_cache",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        budget=budget,
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest="FEDORA_43_X86_64_CGROUP_V2",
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

    # Round 0: Fresh evaluation of candidate A
    cand_a = _build_test_candidate("cand_a_fresh")
    controller._current_round_proposals = [cand_a]
    controller._state = ControllerState.CANDIDATES_EVALUATING

    bundle_a = _create_verified_evidence_bundle(cand_a, adapter)
    controller._current_round_evaluations = [bundle_a]
    budget.reserve_fits(3)
    budget.reconcile_candidate_attempt(
        num_folds=3,
        fold_outcomes=[
            {"status": "COMPLETED", "is_launched": True},
            {"status": "COMPLETED", "is_launched": True},
            {"status": "COMPLETED", "is_launched": True},
        ],
    )
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller.verify_evidence()

    # Transactional admission into cache happened upon verification
    cached_entry = adapter.check_cache(
        dataset_id=controller.dataset_id,
        split_digest=controller.split_digest,
        candidate_digest=cand_a.candidate_digest,
        feature_program_digest=cand_a.feature_program_digest,
        environment_digest=controller.environment_digest,
    )
    assert cached_entry is not None
    assert cached_entry["is_evidence_verified"] is True
    assert cached_entry["candidate_digest"] == cand_a.candidate_digest

    # Round 1: Identical candidate proposed again
    controller._active_round_idx = 1
    controller._current_round_proposals = [cand_a]
    controller._state = ControllerState.CANDIDATES_EVALUATING

    # evaluate_candidates finds it in cache -> returns VERIFIED_CACHE_REUSE with 0 fits spent
    evals_round_1 = controller.evaluate_candidates()
    assert len(evals_round_1) == 1
    assert evals_round_1[0].execution_status == "VERIFIED_CACHE_REUSE"
    assert evals_round_1[0].fits_spent == 0
    assert budget.verified_cache_reuses_count == 1

    # verify_evidence accepts the cached evaluation without raising TokenReplayError
    controller._state = ControllerState.EVIDENCE_VERIFYING
    controller.verify_evidence()
    assert controller.state == ControllerState.INCUMBENT_UPDATING


# ============================================================================
# Gate F: Kernel-Level Atomic No-Clobber & Symlink Defense
# ============================================================================

def test_gate_f_kernel_level_atomic_no_clobber_and_symlink_defense(tmp_path: Path):
    """Verify kernel-level O_CREAT | O_EXCL no-clobber and symlink detection on file exports and traces."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_atomic_test",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        expected_development_row_ids=(0, 1, 2, 3, 4, 5),
        expected_split_commitment={
            0: {"train_row_ids": (2, 3, 4, 5), "val_row_ids": (0, 1)},
            1: {"train_row_ids": (0, 1, 4, 5), "val_row_ids": (2, 3)},
            2: {"train_row_ids": (0, 1, 2, 3), "val_row_ids": (4, 5)},
        },
        authoritative_targets={0: "0", 1: "1", 2: "0", 3: "1", 4: "0", 5: "1"},
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
    )
    controller.initialize()

    # 1. export_round_ledger with overwrite=False refuses existing file via O_EXCL
    target_file = tmp_path / "round_ledger_test.json"
    target_file.write_text("existing content")
    with pytest.raises((FileExistsError, ScientificIntegrityError), match="already exists"):
        controller.export_round_ledger(target_file, overwrite=False)

    # 2. export_round_ledger refuses writing to symlinked file
    real_file = tmp_path / "real_file.json"
    real_file.write_text("real content")
    symlink_file = tmp_path / "sym_file.json"
    symlink_file.symlink_to(real_file)
    with pytest.raises((ValueError, ScientificIntegrityError), match="Symlink detected"):
        controller.export_round_ledger(symlink_file, overwrite=True)

    # 3. export_round_ledger refuses writing inside symlinked directory
    real_dir = tmp_path / "real_export_dir"
    real_dir.mkdir()
    sym_dir = tmp_path / "sym_export_dir"
    sym_dir.symlink_to(real_dir)
    with pytest.raises((ValueError, ScientificIntegrityError), match="Symlink detected"):
        controller.export_round_ledger(sym_dir / "export.json", overwrite=True)

    # 4. DecisionLedger._persist_event_line refuses writing to symlinked ledger file
    ledger_target = tmp_path / "ledger_actual.jsonl"
    ledger_sym = tmp_path / "ledger_sym.jsonl"
    ledger_sym.symlink_to(ledger_target)

    ledger = DecisionLedger(ledger_id="test_ledger_sym", sink_path=ledger_sym)
    with pytest.raises(ScientificIntegrityError, match="Symlink detected"):
        ledger.record(
            stage=DecisionStage.DATASET_VALIDATION,
            kind=DecisionKind.DATA_OBSERVATION,
            topic="test_symlink",
            decision="test symlink refusal",
            rationale="testing symlink refusal in DecisionLedger",
        )


# ============================================================================
# Integrity Gate: Preserved Anchors & Zero Empirical Authority Expansion
# ============================================================================

def test_gate_integrity_anchors_and_governance():
    """Verify bitwise preservation of active ledger (66 records), Section 5.4 verifier, and zero step expansion."""
    # 1. Active durable trial ledger checksum and record count
    ledger_path = Path("artifacts/durable_trial_ledger.json")
    assert ledger_path.exists(), "Active durable trial authority ledger must exist"
    ledger_bytes = ledger_path.read_bytes()
    computed_ledger_sha = hashlib.sha256(ledger_bytes).hexdigest()
    expected_ledger_sha = "fe1d0cd39b47d001d56c4c802978d1e5db9c4e114572156da8a02375449b5606"
    assert computed_ledger_sha == expected_ledger_sha, (
        f"Active durable trial authority ledger was modified: expected {expected_ledger_sha}, got {computed_ledger_sha}"
    )

    ledger_data = json.loads(ledger_bytes.decode("utf-8"))
    consumed_records = ledger_data.get("consumed", [])
    assert len(consumed_records) == 66, f"Durable ledger must contain exactly 66 consumed records, found {len(consumed_records)}"

    # 2. Section 5.4 frozen verifier checksum
    verifier_path = Path("tests/v6/test_prospective_protocol_synthetic.py")
    assert verifier_path.exists(), "Section 5.4 frozen verifier must exist"
    verifier_bytes = verifier_path.read_bytes()
    computed_verifier_sha = hashlib.sha256(verifier_bytes).hexdigest()
    expected_verifier_sha = "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2"
    assert computed_verifier_sha == expected_verifier_sha, (
        f"Section 5.4 verifier was modified: expected {expected_verifier_sha}, got {computed_verifier_sha}"
    )

    # 3. Governance: Neither Closure 4 nor Closure 5 step IDs added to AUTHORIZED_STEP_IDS
    assert "VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5" not in AUTHORIZED_STEP_IDS, (
        "VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5 must never be added to AUTHORIZED_STEP_IDS"
    )
    assert "VIXANA_V6_D3_INTEGRATED_EVIDENCE_EXECUTION_READINESS4" not in AUTHORIZED_STEP_IDS, (
        "VIXANA_V6_D3_INTEGRATED_EVIDENCE_EXECUTION_READINESS4 must never be added to AUTHORIZED_STEP_IDS"
    )

    # 4. Qualification script STEP_ID
    assert QUAL_STEP_ID in (
        "VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5",
        "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1",
    )
