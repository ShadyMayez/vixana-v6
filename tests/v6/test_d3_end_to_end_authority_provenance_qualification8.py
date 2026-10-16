"""Adversarial and Acceptance Test Suite for Step Closure 8:
VIXANA_V6_D3_END_TO_END_AUTHORITY_PROVENANCE_QUALIFICATION8.

Gates Tested:
- Gate 0: Mandatory source-to-test traceability: reproduces R7-B1 (two-argument get_execution_binding TypeError)
  and R7-B2 (proposal digest conflation and missing pre-dispatch lookup) through actual runner call sites.
- Gate A: Real runner operational consistency, proposal vs executable candidate separation,
  no-launch full runner test through controller, coordinator, cgroup executor, fake Popen,
  and evidence verification.
- Gate B: Unforgeable supervisor channel capability with master key custody; monotonic lifecycle;
  rejection of evaluator self-certification, duplicate events, and out-of-order records.
- Gate C: Closure of all execution authorization bypasses in worker child and cgroup executor;
  mandatory signed token validation; physical model fit disabled in milestone.
- Gate D: Independent prediction artifact byte verification, separation of model and prediction artifacts,
  row order matching, prediction reconstruction, and rejection of tampered/swapped files.
- Gate E: Lifecycle recovery, budget conservation on failures, cache admission and replay prevention.
- Gate F: Acceptance invariants (66 historical consumed tokens, Section 5.4 verifier whole-file SHA-256).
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
import shutil
import tempfile
import time
from typing import Any
import uuid

import numpy as np
import pytest

from backend.automl.v6.bounded_improvement_controller import (
    APPROVED_SUPERVISOR_ORIGINS,
    BoundedCandidateProposal,
    CandidateEvaluationRecord,
    ControllerState,
    EmpiricalFoldEvaluator,
    EvidenceVerificationError,
    ExecutionIdentityBinding,
    FoldEvidenceRecord,
    FoldLifecycleState,
    RealTrialAuthorityAdapter,
    SearchBudget,
    SimulatedTrialAuthorityAdapter,
    TrustedSupervisorChannel,
    TrustedSupervisorLaunchRecord,
    TrustedSupervisorCompletionRecord,
    VixanaBudgetedImprovementController,
    WORKER_RECEIPT_SCHEMA_VERSION,
    canonical_digest,
)
from backend.automl.v6.cgroup_executor import execute_native_worker_in_cgroup
from backend.automl.v6.contracts import MetricDirection, TaskType
from backend.automl.v6.deterministic_coordinator import (
    DeterministicAutoMLCoordinator,
    DeterministicCoordinatorConfig,
    FittingExecutionDisabledError,
    ModelCandidate,
    SurvivorRecipeDescriptor,
    DevelopmentOOFFold,
    UnauthorizedExecutionError,
)
from backend.automl.v6.modeling_worker_child import (
    execute_worker_from_file,
)
from backend.automl.v6.trial_authority import (
    AUTHORIZED_STEP_IDS,
    SyntheticTrialAuthority,
    TrialExecutionToken,
)
from scripts.run_d3_bounded_controller_native_qualification import (
    rehearse_production_contract_no_launch,
    run_native_qualification,
)

WORKSPACE = Path("/home/shady/Vixana-V6-automl")
AUTHORIZED_STEP_ID = "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1"
AUTHORIZED_SCOPE = "BOUNDED_CONTROLLER_NATIVE_QUALIFICATION_TRIAL_ONLY"
AUTHORIZED_FIXTURE_ID = "VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1"
ENVIRONMENT_DIGEST = "FEDORA_43_X86_64_CGROUP_V2"
DURABLE_LEDGER_FILE = WORKSPACE / "artifacts/durable_trial_ledger.json"
EXPECTED_LEDGER_SHA256 = "fe1d0cd39b47d001d56c4c802978d1e5db9c4e114572156da8a02375449b5606"
FROZEN_VERIFIER_FILE = WORKSPACE / "tests/v6/test_prospective_protocol_synthetic.py"
EXPECTED_VERIFIER_SHA256 = "ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2"


# ============================================================================
# Gate 0: Reproduction of Audit Defects R7-B1 and R7-B2
# ============================================================================

def test_gate0_reproduce_r7_b1_adapter_get_execution_binding_two_arguments_typeerror():
    """R7-B1: In earlier revisions of scripts/run_d3_bounded_controller_native_qualification.py,
    authority_adapter.get_execution_binding(cand.candidate_digest, fold_idx) called a 1-argument
    method with 2 positional arguments, raising TypeError.
    """
    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)

    # Calling get_execution_binding with two arguments must raise TypeError
    with pytest.raises(TypeError) as exc_info:
        adapter.get_execution_binding("candidate_digest_dummy", 0)  # type: ignore[call-arg]

    assert "takes 2 positional arguments but 3 were given" in str(exc_info.value)


def test_gate0_reproduce_r7_b2_proposal_digest_conflation_and_missing_pre_dispatch_lookup():
    """R7-B2: BoundedCandidateProposal.candidate_digest and ModelCandidate.candidate_digest are distinct.
    When the runner calls coordinator._execute_candidate_via_worker_bridge(cand=model_cand) without
    passing proposal_digest=cand.candidate_digest, the pre-dispatch binding is registered under
    model_cand.candidate_digest, causing get_execution_binding_for_proposal(cand.candidate_digest, fold_idx)
    to return None.
    """
    cand = BoundedCandidateProposal(
        candidate_id="cand_gate0_b2",
        learner_id="decision_tree",
        task_type=TaskType.BINARY,
        hyperparameters={"max_depth": 3},
        preprocessing_recipe_digest="a" * 64,
        seed=42,
        hypothesis_rationale="reproduce r7-b2",
        proposal_source="EXPANSION_SHORTLIST",
        proposal_round=1,
        declared_complexity=1.0,
        feature_program_digest="feat_gate0_b2",
    )
    model_cand = cand.to_model_candidate()

    # Distinct cryptographic identities
    assert cand.candidate_digest != model_cand.candidate_digest, (
        f"Proposal digest {cand.candidate_digest} should not equal ModelCandidate digest {model_cand.candidate_digest}"
    )

    # Demonstrate that registering with model_cand.candidate_digest fails proposal lookup
    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)

    # Simulate coordinator registering binding using model_cand.candidate_digest as proposal_digest
    binding_conflated = ExecutionIdentityBinding.create(
        proposal_digest=model_cand.candidate_digest,  # Conflated!
        executable_candidate_digest=model_cand.candidate_digest,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_test",
        split_digest="split_test",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        learner_id="decision_tree",
        hyperparameters={"max_depth": 3},
        seed=42,
        feature_program_digest="feat_gate0_b2",
        preprocessing_recipe_digest="a" * 64,
        fold_idx=0,
        worker_request_digest="req_dig_1",
    )
    adapter.register_execution_binding(binding_conflated)

    # When runner queries using the proposal's actual candidate_digest, lookup fails
    found_binding = adapter.get_execution_binding_for_proposal(cand.candidate_digest, 0)
    assert found_binding is None, "Conflated registration falsely matched proposal digest"


def test_gate0_runner_source_ast_confirms_repaired_binding_lookup():
    """Confirms via AST inspection of scripts/run_d3_bounded_controller_native_qualification.py
    that all 2-argument calls to get_execution_binding have been eliminated, and that
    get_execution_binding_for_proposal is properly called and verified.
    """
    runner_path = WORKSPACE / "scripts/run_d3_bounded_controller_native_qualification.py"
    source = runner_path.read_text(encoding="utf-8")
    tree = ast.parse(source)

    # 1. Zero defective 2-argument calls to get_execution_binding
    defective_calls = []
    proposal_binding_calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "get_execution_binding" and len(node.args) == 2:
                defective_calls.append(node.lineno)
            elif node.func.attr == "get_execution_binding_for_proposal":
                proposal_binding_calls.append(node.lineno)

    assert len(defective_calls) == 0, f"Found defective 2-argument calls at lines: {defective_calls}"
    assert len(proposal_binding_calls) >= 1, "Missing expected calls to get_execution_binding_for_proposal"

    # 2. Strict field assertions are present
    assert "binding.proposal_digest != cand.candidate_digest" in source
    assert "binding.executable_candidate_digest != model_cand.candidate_digest" in source
    assert "binding.fold_idx != fold_idx" in source
    assert "binding.worker_request_digest != req_digest" in source


# ============================================================================
# Gate A: Real Runner Operational Consistency & No-Launch Integration
# ============================================================================

def test_gate_a_rehearsal_production_contract_no_launch_passes():
    """Verifies that rehearsal_production_contract_no_launch executes all rounds,
    creates real on-disk prediction artifacts, verifies OOF evidence, promotes the incumbent,
    and returns NON_FITTING_INTEGRATION_STUB_PASSED with zero physical fits.
    """
    res = rehearse_production_contract_no_launch(num_rounds=1)
    assert res["status"] == "NON_FITTING_INTEGRATION_STUB_PASSED"
    assert res["controller_state"] == "CONTROLLER_FROZEN_COMPLETED"
    assert res["execution_mode"] == "SYNTHETIC_EMPIRICAL_FITTED"
    assert res["fits_consumed"] == 0
    assert res["workers_launched"] == 0
    assert res["rounds_evaluated"] == 1
    assert res["incumbent_id"] is not None
    assert res["cache_entries_count"] >= 1
    assert res["supervisor_launches_recorded"] >= 6
    assert res["supervisor_completions_recorded"] >= 6


def test_gate_a_run_native_qualification_dry_run_passes():
    """Verifies that run_native_qualification in default dry_run=True mode
    enforces the zero-fit governance gate and delegates to rehearsal without native launches.
    """
    res = run_native_qualification(dry_run=True)
    assert res["status"] == "NON_FITTING_INTEGRATION_STUB_PASSED"
    assert res["fits_consumed"] == 0
    assert res["workers_launched"] == 0


def test_gate_a_full_runner_pipeline_with_simulated_popen_factory():
    """Full end-to-end integration test through the actual runner pipeline:
    Exercises controller proposal -> coordinator bridge -> cgroup executor -> fake Popen ->
    supervisor launch & completion journals -> on-disk prediction artifact parsing ->
    evidence verification -> numerical replay -> budget census -> incumbent promotion.
    """
    def fake_popen(cmd: list[str], **kwargs: Any) -> Any:
        req_idx = cmd.index("--request-path") + 1
        resp_idx = cmd.index("--response-path") + 1
        req_path = Path(cmd[req_idx])
        resp_path = Path(cmd[resp_idx])

        with open(req_path, "r", encoding="utf-8") as f:
            req = json.load(f)

        pred_path_str = req.get("prediction_artifact_path")
        if not pred_path_str:
            pred_path_str = str(resp_path.parent / f"scored_predictions_f{req.get('fold_idx', 0)}.json")
        pred_path = Path(pred_path_str)
        pred_path.parent.mkdir(parents=True, exist_ok=True)

        val_row_ids = req.get("eval_row_ids", ["r0", "r1"])
        y_pred = [1 if i % 2 == 0 else 0 for i in range(len(val_row_ids))]

        payload = {
            "schema_version": "vixana.v6.scored_predictions/1.0",
            "execution_id": req.get("execution_id", ""),
            "candidate_digest": req.get("candidate_digest", ""),
            "proposal_digest": req.get("proposal_digest", ""),
            "fold_idx": int(req.get("fold_idx", 0)),
            "val_row_ids": list(val_row_ids),
            "val_row_ids_hash": hashlib.sha256(json.dumps(list(val_row_ids)).encode("utf-8")).hexdigest(),
            "y_pred": y_pred,
            "y_proba": None,
            "class_order": ["0", "1"],
            "metric_name": req.get("metric_name", "balanced_accuracy"),
            "created_at_utc": round(time.time(), 6),
        }
        with open(pred_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        with open(pred_path, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()

        resp_payload = {
            "status": "SUCCESS",
            "outcome": "SUCCESS",
            "learner_id": req.get("learner_id", "logistic_regression"),
            "task_type": req.get("task_type", "BINARY"),
            "artifact_path": str(pred_path),
            "artifact_sha256": sha,
            "prediction_artifact_path": str(pred_path),
            "prediction_artifact_hash": sha,
            "eval_predictions_path": None,
            "eval_predictions_sha256": None,
            "predictions": y_pred,
            "serialized_bytes": 1024,
            "peak_rss_bytes": 1024 * 1024,
            "fit_duration_seconds": 0.01,
            "total_duration_seconds": 0.02,
            "reload_validation_passed": True,
            "class_labels": ["0", "1"],
            "schema_version": "vixana.v6.worker-child/1.0",
        }
        with open(resp_path, "w", encoding="utf-8") as f:
            json.dump(resp_payload, f, indent=2)

        class DummyProc:
            returncode = 0
            def communicate(self, timeout: float | None = None) -> tuple[str, str]:
                return ("", "")
            def terminate(self) -> None:
                pass
            def kill(self) -> None:
                pass

        return DummyProc()

    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)
    master_key = adapter.enable_master_key_enforcement()
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor", master_key=master_key)

    res = run_native_qualification(
        dry_run=False,
        execute_fits=True,
        popen_factory=fake_popen,
        authority_adapter_override=adapter,
        supervisor_channel_override=channel,
    )

    assert res["schema_version"] == "vixana.v6.d3-bounded-controller-native-receipt/1.0"
    assert res["execution_mode"] == "SYNTHETIC_EMPIRICAL_FITTED"
    assert res["step_consumed_fits_count"] == 12
    assert res["total_rounds_executed"] == 2
    assert res["host_safety_invariants_verified"] is True
    assert res["selected_incumbent"]["candidate"]["candidate_id"] == "cand_base_0_logistic_regression"
    assert len(res["consumed_tokens"]) == 12
    assert res["negative_tests"]["token_replay_rejection_passed"] is True
    assert res["negative_tests"]["step_budget_overflow_rejection_passed"] is True


# ============================================================================
# Gate B: Unforgeable Supervisor Channel Capability with Master Key Custody
# ============================================================================

def test_gate_b_evaluator_cannot_mint_supervisor_channel_without_master_key():
    """An evaluator possessing only an authority adapter reference cannot mint
    a TrustedSupervisorChannel without supplying the authentic supervisor master key.
    """
    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)
    adapter.enable_master_key_enforcement("super_secret_master_key_12345")

    # 1. Missing master key
    with pytest.raises(PermissionError) as exc_info:
        adapter.create_supervisor_channel("vixana.v6.cgroup-executor")
    assert "missing or invalid supervisor master key" in str(exc_info.value)

    # 2. Tampered / wrong master key
    with pytest.raises(PermissionError) as exc_info:
        adapter.create_supervisor_channel("vixana.v6.cgroup-executor", master_key="wrong_key")
    assert "missing or invalid supervisor master key" in str(exc_info.value)

    # 3. Legitimate supervisor custody
    chan = adapter.create_supervisor_channel("vixana.v6.cgroup-executor", master_key="super_secret_master_key_12345")
    assert chan is not None
    assert chan.supervisor_origin == "vixana.v6.cgroup-executor"


def test_gate_b_unapproved_supervisor_origin_rejected():
    """Channel creation fails if the requested supervisor origin is not in APPROVED_SUPERVISOR_ORIGINS."""
    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)
    master_key = adapter.enable_master_key_enforcement()

    with pytest.raises(PermissionError) as exc_info:
        adapter.create_supervisor_channel("malicious_evaluator_origin", master_key=master_key)
    assert "Unapproved supervisor origin" in str(exc_info.value)


def test_gate_b_supervisor_records_reject_tampered_or_missing_channel():
    """Authoritative launch and completion journals fail closed if called without
    a valid TrustedSupervisorChannel capability.
    """
    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)
    master_key = adapter.enable_master_key_enforcement()
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor", master_key=master_key)

    launch_rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_test_b1",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id="tok_test_b1",
        candidate_digest="c" * 64,
        fold_idx=0,
        worker_request_digest="r" * 64,
        binding_digest="b" * 64,
        unit_name="test.scope",
        launched_at_utc=time.time(),
    )

    # 1. Missing channel
    with pytest.raises(PermissionError) as exc_info:
        adapter.record_supervisor_launch(launch_rec, channel=None)
    assert "missing TrustedSupervisorChannel capability" in str(exc_info.value)

    # 2. Forged / invalid channel
    forged_channel = TrustedSupervisorChannel(
        channel_id="forged_chan",
        supervisor_origin="vixana.v6.cgroup-executor",
        _capability_secret="forged_secret",
    )
    with pytest.raises(PermissionError) as exc_info:
        adapter.record_supervisor_launch(launch_rec, channel=forged_channel)
    assert "invalid or expired TrustedSupervisorChannel capability" in str(exc_info.value)

    # 3. Legitimate channel succeeds
    adapter.record_supervisor_launch(launch_rec, channel=channel)
    assert adapter.get_supervisor_launch("tok_test_b1") == launch_rec


def test_gate_b_reject_duplicate_launch_and_out_of_order_completion():
    """Supervisor journals enforce monotonic progression:
    - Rejects duplicate launch records for the same token.
    - Rejects completion record without prior launch record.
    - Rejects duplicate completion records for the same token.
    """
    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)
    master_key = adapter.enable_master_key_enforcement()
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor", master_key=master_key)

    launch_rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_mono_1",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id="tok_mono_1",
        candidate_digest="c" * 64,
        fold_idx=0,
        worker_request_digest="r" * 64,
        binding_digest="b" * 64,
        unit_name="mono.scope",
        launched_at_utc=time.time(),
    )
    adapter.record_supervisor_launch(launch_rec, channel=channel)

    # Duplicate launch rejected
    with pytest.raises(PermissionError) as exc_info:
        adapter.record_supervisor_launch(launch_rec, channel=channel)
    assert "Duplicate supervisor launch event" in str(exc_info.value)

    # Completion without launch rejected for unlaunched token
    unlaunched_comp = TrustedSupervisorCompletionRecord(
        execution_id="exec_unlaunched",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id="tok_unlaunched",
        candidate_digest="c" * 64,
        fold_idx=0,
        worker_request_digest="r" * 64,
        binding_digest="b" * 64,
        exit_code=0,
        stop_reason="COMPLETED_NORMAL",
        wall_clock_seconds=0.1,
        worker_peak_bytes=1024,
        prediction_artifact_path="",
        prediction_artifact_hash="h" * 64,
        worker_receipt_digest="rcpt" * 16,
        worker_receipt={"exit_code": 0},
        completed_at_utc=time.time(),
    )
    with pytest.raises(PermissionError) as exc_info:
        adapter.record_supervisor_completion(unlaunched_comp, channel=channel)
    assert "Supervisor completion recorded without prior launch event" in str(exc_info.value)

    # Legitimate completion succeeds
    legit_comp = TrustedSupervisorCompletionRecord(
        execution_id="exec_mono_1",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id="tok_mono_1",
        candidate_digest="c" * 64,
        fold_idx=0,
        worker_request_digest="r" * 64,
        binding_digest="b" * 64,
        exit_code=0,
        stop_reason="COMPLETED_NORMAL",
        wall_clock_seconds=0.1,
        worker_peak_bytes=1024,
        prediction_artifact_path="",
        prediction_artifact_hash="h" * 64,
        worker_receipt_digest="rcpt" * 16,
        worker_receipt={"exit_code": 0},
        completed_at_utc=time.time(),
    )
    adapter.record_supervisor_completion(legit_comp, channel=channel)

    # Duplicate completion rejected
    with pytest.raises(PermissionError) as exc_info:
        adapter.record_supervisor_completion(legit_comp, channel=channel)
    assert "Duplicate supervisor completion event" in str(exc_info.value)


# ============================================================================
# Gate C: Execution Authorization Bypasses Closed & Non-Fitting Guard
# ============================================================================

def test_gate_c_worker_child_fails_closed_without_authorization_token(tmp_path: Path):
    """execute_worker_from_file raises ValueError if authorization_token is missing."""
    req_file = tmp_path / "req_no_token.json"
    req_dict = {
        "candidate_digest": "cand_c1",
        "learner_id": "logistic_regression",
        "task_type": "BINARY",
        "hyperparameters": {"C": 1.0},
        "seed": 42,
        "fold_idx": 0,
    }
    req_dict["worker_request_digest"] = canonical_digest(req_dict)
    req_file.write_text(json.dumps(req_dict), encoding="utf-8")

    with pytest.raises((UnauthorizedExecutionError, ValueError)) as exc_info:
        execute_worker_from_file(req_file)
    assert "Worker execution unauthorized: request missing mandatory authorization_token" in str(exc_info.value)


def test_gate_c_worker_child_rejects_physical_fit_in_milestone(tmp_path: Path):
    """execute_worker_from_file raises FittingExecutionDisabledError before estimator.fit
    in this qualification milestone unless allow_physical_fit_execution=True is explicitly set.
    """
    req_file = tmp_path / "req_with_token.json"
    req_dict = {
        "candidate_digest": "cand_c2",
        "learner_id": "logistic_regression",
        "task_type": "BINARY",
        "hyperparameters": {"C": 1.0},
        "seed": 42,
        "thread_limit": 1,
        "fold_idx": 0,
        "train_features_path": str(tmp_path / "train_feat.npy"),
        "train_targets_path": str(tmp_path / "train_targ.npy"),
        "output_artifact_path": str(tmp_path / "model.joblib"),
    }
    np.save(tmp_path / "train_feat.npy", np.array([[1.0, 2.0], [3.0, 4.0]]))
    np.save(tmp_path / "train_targ.npy", np.array([0, 1]))
    req_dict["worker_request_digest"] = canonical_digest(req_dict)
    req_dict["authorization_token"] = {
        "token_id": "tok_c2",
        "scope": AUTHORIZED_SCOPE,
        "candidate_digest": "cand_c2",
        "worker_request_digest": req_dict["worker_request_digest"],
        "step_id": AUTHORIZED_STEP_ID,
    }
    req_file.write_text(json.dumps(req_dict), encoding="utf-8")

    with pytest.raises(FittingExecutionDisabledError) as exc_info:
        execute_worker_from_file(req_file)
    assert "Physical model fit disabled in milestone" in str(exc_info.value)


def test_gate_c_cgroup_executor_fails_closed_without_supervisor_channel(tmp_path: Path):
    """execute_native_worker_in_cgroup raises PermissionError if supervisor_channel is None."""
    req_file = tmp_path / "req.json"
    resp_file = tmp_path / "resp.json"
    req_dict = {
        "candidate_digest": "cand_c3",
        "fold_idx": 0,
    }
    req_dict["worker_request_digest"] = canonical_digest(req_dict)
    req_dict["authorization_token"] = {
        "token_id": "tok_c3",
        "scope": AUTHORIZED_SCOPE,
        "candidate_digest": "cand_c3",
        "worker_request_digest": req_dict["worker_request_digest"],
        "step_id": AUTHORIZED_STEP_ID,
    }
    req_file.write_text(json.dumps(req_dict), encoding="utf-8")

    with pytest.raises(PermissionError) as exc_info:
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            memory_max_bytes=192 * 1024 * 1024,
            aggregate_ceiling_bytes=256 * 1024 * 1024,
            deadline_seconds=5.0,
            thread_limit=1,
            expected_worker_request_digest=req_dict["worker_request_digest"],
            supervisor_channel=None,
        )
    assert "Untrusted native worker execution: missing TrustedSupervisorChannel capability" in str(exc_info.value)


# ============================================================================
# Gate D: Real Prediction Artifact Byte Verification
# ============================================================================

def test_gate_d_verifier_rejects_symlink_prediction_artifact(tmp_path: Path):
    """verify_evidence raises EvidenceVerificationError if prediction_artifact_path is a symlink."""
    real_file = tmp_path / "real_pred.json"
    real_file.write_text("{}", encoding="utf-8")
    symlink_file = tmp_path / "symlink_pred.json"
    symlink_file.symlink_to(real_file)

    prop = BoundedCandidateProposal(
        candidate_id="cand_d1",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="p" * 64,
        seed=42,
        proposal_round=0,
        proposal_source="BASE",
        hypothesis_rationale="test",
    )

    f_ev = FoldEvidenceRecord(
        candidate_digest=prop.candidate_digest,
        fold_idx=0,
        train_row_ids=("r0",),
        val_row_ids=("r1",),
        y_true=(1,),
        y_pred=(1,),
        prediction_artifact_path=str(symlink_file),
        prediction_artifact_hash=hashlib.sha256(b"{}").hexdigest(),
        worker_receipt={"exit_code": 0, "prediction_artifact_hash": hashlib.sha256(b"{}").hexdigest(), "token_id": "t", "fold_idx": 0},
        worker_receipt_digest="rcpt_d1",
        token_id="t",
    )

    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)
    adapter.record_worker_receipt("rcpt_d1", "t", prop.candidate_digest, 0, f_ev.worker_receipt)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_d1",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=1,
        is_temporal=False,
        budget=SearchBudget(max_rounds=1, fit_budget_max=3),
        authority_adapter=adapter,
        decision_ledger=None,
        empirical_evaluator=EmpiricalFoldEvaluator(lambda c, r, t: None),
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        step_id=AUTHORIZED_STEP_ID,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm",
        split_digest="split",
        environment_digest=ENVIRONMENT_DIGEST,
        expected_development_row_ids=("r0", "r1"),
        expected_split_commitment=(DevelopmentOOFFold(fold_idx=0, fold_id="fold_0", fold_train_row_ids=("r0",), fold_val_row_ids=("r1",), fold_digest="dig0"),),
        authoritative_targets={"r0": 0, "r1": 1},
    )
    eval_rec = CandidateEvaluationRecord(
        candidate=prop,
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
    controller._historical_evaluations[eval_rec.candidate.candidate_digest] = eval_rec
    controller._current_round_evaluations = [eval_rec]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError) as exc_info:
        controller.verify_evidence()
    assert "prediction artifact path is a symlink" in str(exc_info.value)


def test_gate_d_verifier_rejects_model_artifact_swapped_as_prediction_artifact(tmp_path: Path):
    """verify_evidence raises EvidenceVerificationError if prediction_artifact_path ends with .joblib."""
    joblib_file = tmp_path / "model.joblib"
    joblib_file.write_bytes(b"PK\x03\x04fakemodel")

    prop = BoundedCandidateProposal(
        candidate_id="cand_d2",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="p" * 64,
        seed=42,
        proposal_round=0,
        proposal_source="BASE",
        hypothesis_rationale="test",
    )

    f_ev = FoldEvidenceRecord(
        candidate_digest=prop.candidate_digest,
        fold_idx=0,
        train_row_ids=("r0",),
        val_row_ids=("r1",),
        y_true=(1,),
        y_pred=(1,),
        prediction_artifact_path=str(joblib_file),
        prediction_artifact_hash=hashlib.sha256(b"PK\x03\x04fakemodel").hexdigest(),
        worker_receipt={"exit_code": 0, "prediction_artifact_hash": hashlib.sha256(b"PK\x03\x04fakemodel").hexdigest(), "token_id": "t", "fold_idx": 0},
        worker_receipt_digest="rcpt_d2",
        token_id="t",
    )

    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)
    adapter.record_worker_receipt("rcpt_d2", "t", prop.candidate_digest, 0, f_ev.worker_receipt)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_d2",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=1,
        is_temporal=False,
        budget=SearchBudget(max_rounds=1, fit_budget_max=3),
        authority_adapter=adapter,
        decision_ledger=None,
        empirical_evaluator=EmpiricalFoldEvaluator(lambda c, r, t: None),
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        step_id=AUTHORIZED_STEP_ID,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm",
        split_digest="split",
        environment_digest=ENVIRONMENT_DIGEST,
        expected_development_row_ids=("r0", "r1"),
        expected_split_commitment=(DevelopmentOOFFold(fold_idx=0, fold_id="fold_0", fold_train_row_ids=("r0",), fold_val_row_ids=("r1",), fold_digest="dig0"),),
        authoritative_targets={"r0": 0, "r1": 1},
    )
    eval_rec = CandidateEvaluationRecord(
        candidate=prop,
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
    controller._historical_evaluations[eval_rec.candidate.candidate_digest] = eval_rec
    controller._current_round_evaluations = [eval_rec]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError) as exc_info:
        controller.verify_evidence()
    assert "model artifact swapped in place of prediction artifact" in str(exc_info.value)


def test_gate_d_verifier_rejects_tampered_prediction_file_bytes(tmp_path: Path):
    """verify_evidence raises EvidenceVerificationError if prediction artifact bytes on disk
    do not match the claimed hash.
    """
    pred_file = tmp_path / "scored_predictions.json"
    pred_file.write_text("{\"schema_version\": \"vixana.v6.scored_predictions/1.0\"}", encoding="utf-8")

    prop = BoundedCandidateProposal(
        candidate_id="cand_d3",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="p" * 64,
        seed=42,
        proposal_round=0,
        proposal_source="BASE",
        hypothesis_rationale="test",
    )

    f_ev = FoldEvidenceRecord(
        candidate_digest=prop.candidate_digest,
        fold_idx=0,
        train_row_ids=("r0",),
        val_row_ids=("r1",),
        y_true=(1,),
        y_pred=(1,),
        prediction_artifact_path=str(pred_file),
        prediction_artifact_hash="bad_sha256" * 6,
        worker_receipt={"exit_code": 0, "prediction_artifact_hash": "bad_sha256" * 6, "token_id": "t", "fold_idx": 0},
        worker_receipt_digest="rcpt_d3",
        token_id="t",
    )

    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)
    adapter.record_worker_receipt("rcpt_d3", "t", prop.candidate_digest, 0, f_ev.worker_receipt)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_d3",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=1,
        is_temporal=False,
        budget=SearchBudget(max_rounds=1, fit_budget_max=3),
        authority_adapter=adapter,
        decision_ledger=None,
        empirical_evaluator=EmpiricalFoldEvaluator(lambda c, r, t: None),
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        step_id=AUTHORIZED_STEP_ID,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm",
        split_digest="split",
        environment_digest=ENVIRONMENT_DIGEST,
        expected_development_row_ids=("r0", "r1"),
        expected_split_commitment=(DevelopmentOOFFold(fold_idx=0, fold_id="fold_0", fold_train_row_ids=("r0",), fold_val_row_ids=("r1",), fold_digest="dig0"),),
        authoritative_targets={"r0": 0, "r1": 1},
    )
    eval_rec = CandidateEvaluationRecord(
        candidate=prop,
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
    controller._historical_evaluations[eval_rec.candidate.candidate_digest] = eval_rec
    controller._current_round_evaluations = [eval_rec]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError) as exc_info:
        controller.verify_evidence()
    assert "prediction artifact file hash mismatch" in str(exc_info.value)


# ============================================================================
# Gate E: Lifecycle Recovery, Budget Conservation & Cache Admission
# ============================================================================

def test_gate_e_budget_conservation_on_failure():
    """Verifies that budget transitions enforce state conservation:
    attempted_physical_fits_count == successfully_completed + failed_or_cancelled + unknown.
    """
    budget = SearchBudget(max_rounds=2, fit_budget_max=12)
    budget.reserve_fits(3)
    assert budget.reserved_fits_count == 3

    # Reconcile attempt with 2 successes and 1 failure
    fold_outcomes = [
        {"status": "COMPLETED", "is_launched": True, "fold_idx": 0},
        {"status": "COMPLETED", "is_launched": True, "fold_idx": 1},
        {"status": "FAILED", "is_launched": True, "fold_idx": 2},
    ]
    budget.reconcile_candidate_attempt(3, fold_outcomes, reserved=True)

    assert budget.reserved_fits_count == 0
    assert budget.attempted_physical_fits_count == 3
    assert budget.successfully_completed_fits_count == 2
    assert budget.failed_or_cancelled_fits_count == 1
    assert budget.verified_launched_fits_count == 3
    assert budget.verify_conservation() is True


def test_gate_e_cache_exact_identity_matching_and_replay_prevention():
    """Identical candidate in exact 5-way canonical identity produces cache hit
    and reuses evaluation result without launching workers or consuming tokens.
    """
    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)

    eval_result = {
        "mean_score": 0.85,
        "fold_scores": (0.84, 0.86),
        "fold_score_std": 0.01,
        "fits_spent": 2,
    }
    adapter.record_cache_entry(
        dataset_id="ds_cache",
        split_digest="split_cache",
        candidate_digest="cand_cache",
        feature_program_digest="feat_cache",
        environment_digest=ENVIRONMENT_DIGEST,
        evaluation_result=eval_result,
    )

    hit = adapter.check_cache(
        dataset_id="ds_cache",
        split_digest="split_cache",
        candidate_digest="cand_cache",
        feature_program_digest="feat_cache",
        environment_digest=ENVIRONMENT_DIGEST,
    )
    assert hit is not None
    assert hit["mean_score"] == 0.85

    # Any deviation produces cache miss
    miss = adapter.check_cache(
        dataset_id="ds_cache",
        split_digest="split_other",
        candidate_digest="cand_cache",
        feature_program_digest="feat_cache",
        environment_digest=ENVIRONMENT_DIGEST,
    )
    assert miss is None


def test_gate_c_worker_child_fails_closed_on_tampered_request_digest(tmp_path: Path):
    """execute_worker_from_file raises ValueError if payload was tampered after digest calculation."""
    req_file = tmp_path / "req_tampered.json"
    req_dict = {
        "candidate_digest": "cand_c_tamp",
        "learner_id": "logistic_regression",
        "task_type": "BINARY",
        "hyperparameters": {"C": 1.0},
        "seed": 42,
        "fold_idx": 0,
    }
    req_dict["worker_request_digest"] = "forged_sha256" * 4
    req_dict["authorization_token"] = {
        "token_id": "tok_c_tamp",
        "scope": AUTHORIZED_SCOPE,
        "candidate_digest": "cand_c_tamp",
        "worker_request_digest": req_dict["worker_request_digest"],
        "step_id": AUTHORIZED_STEP_ID,
    }
    req_file.write_text(json.dumps(req_dict), encoding="utf-8")

    with pytest.raises(ValueError) as exc_info:
        execute_worker_from_file(req_file)
    assert "Worker request digest verification failed" in str(exc_info.value)


def test_gate_c_worker_child_fails_closed_on_unauthorized_scope(tmp_path: Path):
    """execute_worker_from_file raises UnauthorizedExecutionError if token has unapproved scope."""
    req_file = tmp_path / "req_bad_scope.json"
    req_dict = {
        "candidate_digest": "cand_c_scope",
        "learner_id": "logistic_regression",
        "task_type": "BINARY",
        "hyperparameters": {"C": 1.0},
        "seed": 42,
        "fold_idx": 0,
    }
    req_dict["worker_request_digest"] = canonical_digest(req_dict)
    req_dict["authorization_token"] = {
        "token_id": "tok_c_scope",
        "scope": "FORGED_PRODUCTION_SCOPE",
        "candidate_digest": "cand_c_scope",
        "worker_request_digest": req_dict["worker_request_digest"],
        "step_id": AUTHORIZED_STEP_ID,
    }
    req_file.write_text(json.dumps(req_dict), encoding="utf-8")

    with pytest.raises(UnauthorizedExecutionError) as exc_info:
        execute_worker_from_file(req_file)
    assert "Unauthorized authorization token scope" in str(exc_info.value)


def test_gate_d_verifier_rejects_corrupted_json_prediction_artifact(tmp_path: Path):
    """verify_evidence raises EvidenceVerificationError if prediction artifact JSON is corrupt."""
    bad_json = tmp_path / "corrupt.json"
    bad_json.write_bytes(b"{not valid json")

    prop = BoundedCandidateProposal(
        candidate_id="cand_corrupt",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="p" * 64,
        seed=42,
        proposal_round=0,
        proposal_source="BASE",
        hypothesis_rationale="test",
    )
    f_ev = FoldEvidenceRecord(
        candidate_digest=prop.candidate_digest,
        fold_idx=0,
        train_row_ids=("r0",),
        val_row_ids=("r1",),
        y_true=(1,),
        y_pred=(1,),
        prediction_artifact_path=str(bad_json),
        prediction_artifact_hash=hashlib.sha256(b"{not valid json").hexdigest(),
        worker_receipt={"exit_code": 0, "prediction_artifact_hash": hashlib.sha256(b"{not valid json").hexdigest(), "token_id": "t", "fold_idx": 0},
        worker_receipt_digest="rcpt_corrupt",
        token_id="t",
    )
    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_corrupt",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=1,
        is_temporal=False,
        budget=SearchBudget(max_rounds=1, fit_budget_max=3),
        authority_adapter=adapter,
        empirical_evaluator=EmpiricalFoldEvaluator(lambda c, r, t: None),
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        step_id=AUTHORIZED_STEP_ID,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm",
        split_digest="split",
        environment_digest=ENVIRONMENT_DIGEST,
        expected_development_row_ids=("r0", "r1"),
        expected_split_commitment=(DevelopmentOOFFold(fold_idx=0, fold_id="fold_0", fold_train_row_ids=("r0",), fold_val_row_ids=("r1",), fold_digest="dig0"),),
        authoritative_targets={"r0": 0, "r1": 1},
    )
    eval_rec = CandidateEvaluationRecord(
        candidate=prop,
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
    controller._historical_evaluations[eval_rec.candidate.candidate_digest] = eval_rec
    controller._current_round_evaluations = [eval_rec]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError) as exc_info:
        controller.verify_evidence()
    assert "prediction artifact JSON corrupted" in str(exc_info.value)


def test_gate_d_verifier_rejects_mismatched_row_ids_in_prediction_artifact(tmp_path: Path):
    """verify_evidence raises EvidenceVerificationError if prediction artifact has mismatched val_row_ids."""
    pred_path = tmp_path / "scored_predictions.json"
    payload = {
        "schema_version": "vixana.v6.scored_predictions/1.0",
        "fold_idx": 0,
        "proposal_digest": "some_proposal",
        "val_row_ids": ["wrong_row"],
        "y_pred": [1],
    }
    pred_path.write_text(json.dumps(payload), encoding="utf-8")
    sha = hashlib.sha256(pred_path.read_bytes()).hexdigest()

    prop = BoundedCandidateProposal(
        candidate_id="cand_row_mismatch",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="p" * 64,
        seed=42,
        proposal_round=0,
        proposal_source="BASE",
        hypothesis_rationale="test",
    )
    payload["proposal_digest"] = prop.candidate_digest
    pred_path.write_text(json.dumps(payload), encoding="utf-8")
    sha = hashlib.sha256(pred_path.read_bytes()).hexdigest()

    f_ev = FoldEvidenceRecord(
        candidate_digest=prop.candidate_digest,
        fold_idx=0,
        train_row_ids=("r0",),
        val_row_ids=("r1",),
        y_true=(1,),
        y_pred=(1,),
        fold_metric=1.0,
        prediction_artifact_path=str(pred_path),
        prediction_artifact_hash=sha,
        worker_receipt={"exit_code": 0, "prediction_artifact_hash": sha, "token_id": "t", "fold_idx": 0},
        worker_receipt_digest="rcpt_row",
        token_id="t",
    )
    synth_auth = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(synth_auth, AUTHORIZED_STEP_ID, AUTHORIZED_SCOPE)
    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_row",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=1,
        is_temporal=False,
        budget=SearchBudget(max_rounds=1, fit_budget_max=3),
        authority_adapter=adapter,
        empirical_evaluator=EmpiricalFoldEvaluator(lambda c, r, t: None),
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        step_id=AUTHORIZED_STEP_ID,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm",
        split_digest="split",
        environment_digest=ENVIRONMENT_DIGEST,
        expected_development_row_ids=("r0", "r1"),
        expected_split_commitment=(DevelopmentOOFFold(fold_idx=0, fold_id="fold_0", fold_train_row_ids=("r0",), fold_val_row_ids=("r1",), fold_digest="dig0"),),
        authoritative_targets={"r0": 0, "r1": 1},
    )
    eval_rec = CandidateEvaluationRecord(
        candidate=prop,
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
    controller._historical_evaluations[eval_rec.candidate.candidate_digest] = eval_rec
    controller._current_round_evaluations = [eval_rec]
    controller._state = ControllerState.EVIDENCE_VERIFYING

    with pytest.raises(EvidenceVerificationError) as exc_info:
        controller.verify_evidence()
    assert "prediction artifact val_row_ids mismatch" in str(exc_info.value)


# ============================================================================
# Gate F: Acceptance Invariants
# ============================================================================

def test_gate_f_durable_ledger_hash_and_record_count_invariant():
    """Verifies that artifacts/durable_trial_ledger.json has not been modified:
    exact whole-file SHA-256 fe1d0cd39b47d001d56c4c802978d1e5db9c4e114572156da8a02375449b5606
    and exactly 66 historical consumed records.
    """
    assert DURABLE_LEDGER_FILE.exists(), f"Ledger file missing at {DURABLE_LEDGER_FILE}"
    raw = DURABLE_LEDGER_FILE.read_bytes()
    observed_sha = hashlib.sha256(raw).hexdigest()
    assert observed_sha == EXPECTED_LEDGER_SHA256, (
        f"Durable ledger hash divergence: expected {EXPECTED_LEDGER_SHA256}, observed {observed_sha}"
    )

    data = json.loads(raw.decode("utf-8"))
    consumed = data.get("consumed", [])
    assert len(consumed) == 66, f"Expected 66 historical consumed records, got {len(consumed)}"


def test_gate_f_frozen_section_5_4_verifier_whole_file_hash_invariant():
    """Verifies that tests/v6/test_prospective_protocol_synthetic.py has not been modified:
    exact whole-file SHA-256 ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2.
    """
    assert FROZEN_VERIFIER_FILE.exists(), f"Section 5.4 verifier file missing at {FROZEN_VERIFIER_FILE}"
    raw = FROZEN_VERIFIER_FILE.read_bytes()
    observed_sha = hashlib.sha256(raw).hexdigest()
    assert observed_sha == EXPECTED_VERIFIER_SHA256, (
        f"Section 5.4 verifier hash divergence: expected {EXPECTED_VERIFIER_SHA256}, observed {observed_sha}"
    )


def test_gate_f_trial_authority_allowlist_frozen():
    """Verifies that AUTHORIZED_STEP_IDS in backend/automl/v6/trial_authority.py
    has not been extended with Step 4, 5, 6, 7, or 8.
    """
    forbidden_steps = {
        "VIXANA_V6_D3_INTEGRATED_EVIDENCE_EXECUTION_READINESS4",
        "VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5",
        "VIXANA_V6_D3_TRUSTED_PROVENANCE_NATIVE_INTERFACE_CLOSURE6",
        "VIXANA_V6_D3_ACTUAL_EXECUTOR_TRUST_BOUNDARY_RECONCILIATION7",
        "VIXANA_V6_D3_END_TO_END_AUTHORITY_PROVENANCE_QUALIFICATION8",
    }
    for step in forbidden_steps:
        assert step not in AUTHORIZED_STEP_IDS, f"Forbidden step {step!r} found in AUTHORIZED_STEP_IDS"
