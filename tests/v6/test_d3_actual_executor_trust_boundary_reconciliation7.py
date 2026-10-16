"""Adversarial and Acceptance Test Suite for Step Closure 7:
VIXANA_V6_D3_ACTUAL_EXECUTOR_TRUST_BOUNDARY_RECONCILIATION7.

Gates Tested:
- Gate 0: Verifies resolution of all six Closure 6 Audit Findings (C6-B1 through C6-B6).
- Gate A: Authoritative supervisor launch & completion record generation in cgroup_executor with capability custody.
- Gate B: Pre-dispatch execution identity commitment, token request binding, and fail-closed verification.
- Gate C: Versioned canonical worker receipt digest recomputation, on-disk artifact SHA-256 verification, and exit code fidelity.
- Gate D: Zero-launch real-stack integration harness, rehearsal validation, and immutable ledger / Section 5.4 verifier preservation.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import os
from pathlib import Path
import subprocess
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
    EvidenceVerificationError,
    ExecutionIdentityBinding,
    FoldEvidenceRecord,
    FoldLifecycleState,
    RealTrialAuthorityAdapter,
    SimulatedTrialAuthorityAdapter,
    TrustedSupervisorChannel,
    TrustedSupervisorLaunchRecord,
    TrustedSupervisorCompletionRecord,
    VixanaBudgetedImprovementController,
    EmpiricalFoldEvaluator,
    WORKER_RECEIPT_SCHEMA_VERSION,
    canonical_digest,
)
from backend.automl.v6.cgroup_executor import execute_native_worker_in_cgroup
from backend.automl.v6.contracts import MetricDirection, TaskType
from backend.automl.v6.deterministic_coordinator import (
    DeterministicAutoMLCoordinator,
    DeterministicCoordinatorConfig,
    ModelCandidate,
    SurvivorRecipeDescriptor,
    DevelopmentOOFFold,
)
from backend.automl.v6.trial_authority import (
    SyntheticTrialAuthority,
    TrialExecutionToken,
)
from scripts.run_d3_bounded_controller_native_qualification import (
    rehearse_production_contract_no_launch,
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


class MockPopenProcess:
    """Zero-launch simulated worker process for real-stack integration."""

    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self._stdout = stdout
        self._stderr = stderr
        self.pid = 99999

    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        return self._stdout, self._stderr

    def terminate(self) -> None:
        pass

    def kill(self) -> None:
        pass


def make_zero_launch_popen_factory(scratch_dir: Path, n_val_rows: int = 40):
    """Creates a popen_factory that writes real artifact files and response in scratch_dir without launching."""

    def fake_popen(cmd: list[str], **kwargs: Any) -> MockPopenProcess:
        scratch_dir.mkdir(parents=True, exist_ok=True)
        preds = np.array([1 if i % 2 == 0 else 0 for i in range(n_val_rows)], dtype=np.int64)
        pred_path = scratch_dir / "eval_predictions.npy"
        np.save(pred_path, preds)
        pred_hash = hashlib.sha256(pred_path.read_bytes()).hexdigest()

        resp = {
            "status": "COMPLETED",
            "predictions": preds.tolist(),
            "artifact_sha256": pred_hash,
            "metrics": {"balanced_accuracy": 0.85},
            "fold_score": 0.85,
        }
        (scratch_dir / "worker_response.json").write_text(json.dumps(resp), encoding="utf-8")
        return MockPopenProcess(returncode=0)

    return fake_popen


# ============================================================================
# Gate 0: Verification of Resolution of Findings C6-B1 through C6-B6
# ============================================================================

def test_c6_b1_resolution_actual_executor_has_supervisor_publishing_interface():
    """C6-B1 Resolution: execute_native_worker_in_cgroup accepts supervisor parameters."""
    sig = inspect.signature(execute_native_worker_in_cgroup)
    params = sig.parameters
    assert "supervisor_channel" in params
    assert "authority_adapter" in params
    assert "token_id" in params
    assert "candidate_digest" in params
    assert "fold_idx" in params
    assert "binding_digest" in params
    assert "popen_factory" in params


def test_c6_b2_resolution_runner_no_post_hoc_exit_code_default_or_synthesis():
    """C6-B2 Resolution: run_d3_bounded_controller_native_qualification.py removed exit_code defaulting."""
    runner_path = WORKSPACE / "scripts/run_d3_bounded_controller_native_qualification.py"
    source = runner_path.read_text(encoding="utf-8")
    assert 'worker_rcpt.setdefault("exit_code", 0)' not in source
    assert 'setdefault("exit_code"' not in source


def test_c6_b3_resolution_verifier_strictly_requires_supervisor_evidence():
    """C6-B3 Resolution: verify_evidence strictly rejects missing ExecutionIdentityBinding and supervisor records."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    cand = BoundedCandidateProposal(
        candidate_id="cand_b3_res",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="0" * 64,
        seed=42,
        proposal_round=0,
        proposal_source="TEST",
        hypothesis_rationale="Testing C6-B3 strict rejection",
    )

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_b3_res",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_b3",
        split_digest="SPLIT_b3",
        environment_digest=ENVIRONMENT_DIGEST,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=1,
        expected_development_row_ids=(0,),
        expected_split_commitment={0: {"train_row_ids": (), "val_row_ids": (0,)}},
        authoritative_targets={0: "0"},
    )
    controller.initialize()

    tok = authority.issue_token(
        trial_id="trial_b3_res_0",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_b3",
        split_digest="SPLIT_b3",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest="req_dig_b3",
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        tok,
        trial_id=tok.trial_id,
        fixture_id=tok.fixture_id,
        content_commitment=tok.content_commitment,
        split_digest=tok.split_digest,
        candidate_digest=cand.candidate_digest,
        learner_id=tok.authorized_learner_id,
        environment_digest=tok.environment_digest,
        fold_idx=0,
        worker_request_digest="req_dig_b3",
    )

    f_ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(),
        val_row_ids=(0,),
        y_true=("0",),
        y_pred=("0",),
        class_order=("0", "1"),
        fold_metric=1.0,
        worker_receipt_digest="rcpt_b3",
        token_id=tok.token_id,
        lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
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

    with pytest.raises(EvidenceVerificationError, match="missing mandatory ExecutionIdentityBinding"):
        controller.verify_evidence()


def test_c6_b4_resolution_adapter_rejects_unauthenticated_supervisor_records():
    """C6-B4 Resolution: Adapter rejects record_supervisor_launch without capability-bearing channel."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    fake_launch = TrustedSupervisorLaunchRecord(
        execution_id="spoofed_exec",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id="spoofed_token",
        candidate_digest="spoofed_cand",
        fold_idx=0,
        worker_request_digest="spoofed_req",
        binding_digest="spoofed_binding",
        unit_name="spoofed.scope",
        launched_at_utc=12345.0,
    )

    with pytest.raises(PermissionError, match="missing TrustedSupervisorChannel capability"):
        adapter.record_supervisor_launch(fake_launch)


def test_c6_b5_resolution_runner_no_post_hoc_request_digest_fallback():
    """C6-B5 Resolution: Production runner has zero post-hoc fallback request digest synthesis."""
    runner_path = WORKSPACE / "scripts/run_d3_bounded_controller_native_qualification.py"
    source = runner_path.read_text(encoding="utf-8")
    assert 'canonical_digest({\n                "candidate": model_cand.candidate_digest,\n                "fold": fold_idx,\n            })' not in source
    assert 'canonical_digest({"candidate":' not in source


# ============================================================================
# Gate A: Authoritative Supervisor Origin & Capability Custody
# ============================================================================

def test_gate_a_cgroup_executor_publishes_supervisor_records_at_launch_and_exit(tmp_path: Path):
    """Gate A: execute_native_worker_in_cgroup publishes launch and completion records via supervisor channel."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor")

    scratch = tmp_path / "scratch"
    scratch.mkdir()

    req_payload = {
        "schema_version": "vixana.v6.worker-request/1.0",
        "candidate_digest": "cand_dig_a1",
        "proposal_digest": "cand_dig_a1",
        "fold_idx": 0,
        "token_id": "tok_a1",
        "binding_digest": "bind_dig_a1",
    }
    req_digest = canonical_digest(req_payload)
    token = authority.issue_token(
        trial_id="tok_a1",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        candidate_digest="cand_dig_a1",
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=req_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        token,
        trial_id=token.trial_id,
        fixture_id=token.fixture_id,
        content_commitment=token.content_commitment,
        split_digest=token.split_digest,
        candidate_digest="cand_dig_a1",
        learner_id=token.authorized_learner_id,
        environment_digest=token.environment_digest,
        fold_idx=0,
        worker_request_digest=req_digest,
    )
    req_payload["authorization_token"] = token.to_dict()
    req_payload["worker_request_digest"] = req_digest
    binding = ExecutionIdentityBinding.create(
        proposal_digest="cand_dig_a1",
        executable_candidate_digest="cand_dig_a1",
        task_type="binary_classification",
        learner_id="logistic_regression",
        hyperparameters={},
        seed=42,
        feature_program_digest="fp_a1",
        preprocessing_recipe_digest="prep_a1",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest=req_digest,
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    req_file = scratch / "worker_request.json"
    req_file.write_text(json.dumps(req_payload), encoding="utf-8")
    resp_file = scratch / "worker_response.json"

    fake_popen = make_zero_launch_popen_factory(scratch, n_val_rows=20)

    res = execute_native_worker_in_cgroup(
        unit_name="vixana-test-gate-a.scope",
        request_path=req_file,
        response_path=resp_file,
        repo_root=WORKSPACE,
        authority_adapter=adapter,
        supervisor_channel=channel,
        token_id="tok_a1",
        candidate_digest="cand_dig_a1",
        fold_idx=0,
        binding_digest="bind_dig_a1",
        popen_factory=fake_popen,
    )

    assert res["exit_code"] == 0
    assert res["stop_reason"] == "COMPLETED_NORMAL"
    assert "worker_receipt" in res
    assert res["prediction_artifact_hash"] != ""

    launch_rec = adapter.get_supervisor_launch("tok_a1")
    assert launch_rec is not None
    assert launch_rec.execution_id.startswith("exec_tok_a1_")
    assert launch_rec.token_id == "tok_a1"
    assert launch_rec.supervisor_origin == "vixana.v6.cgroup-executor"
    assert launch_rec.binding_digest == "bind_dig_a1"

    comp_rec = adapter.get_supervisor_completion("tok_a1")
    assert comp_rec is not None
    assert comp_rec.execution_id == launch_rec.execution_id
    assert comp_rec.exit_code == 0
    assert comp_rec.prediction_artifact_hash == res["prediction_artifact_hash"]
    assert comp_rec.completed_at_utc >= launch_rec.launched_at_utc


def test_gate_a_cgroup_executor_records_nonzero_exit_code(tmp_path: Path):
    """Gate A: When worker exits with non-zero code, completion record accurately captures non-zero code."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor")

    scratch = tmp_path / "scratch_fail"
    scratch.mkdir()

    req_payload = {
        "schema_version": "vixana.v6.worker-request/1.0",
        "candidate_digest": "cand_dig_fail",
        "proposal_digest": "cand_dig_fail",
        "fold_idx": 1,
        "token_id": "tok_fail",
        "binding_digest": "bind_dig_fail",
    }
    req_digest = canonical_digest(req_payload)
    token = authority.issue_token(
        trial_id="tok_fail",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        candidate_digest="cand_dig_fail",
        authorized_learner_id="logistic_regression",
        fold_idx=1,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=req_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        token,
        trial_id=token.trial_id,
        fixture_id=token.fixture_id,
        content_commitment=token.content_commitment,
        split_digest=token.split_digest,
        candidate_digest="cand_dig_fail",
        learner_id=token.authorized_learner_id,
        environment_digest=token.environment_digest,
        fold_idx=1,
        worker_request_digest=req_digest,
    )
    req_payload["authorization_token"] = token.to_dict()
    req_payload["worker_request_digest"] = req_digest
    binding = ExecutionIdentityBinding.create(
        proposal_digest="cand_dig_fail",
        executable_candidate_digest="cand_dig_fail",
        task_type="binary_classification",
        learner_id="logistic_regression",
        hyperparameters={},
        seed=42,
        feature_program_digest="fp_fail",
        preprocessing_recipe_digest="prep_fail",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_reconcile",
        split_digest="SPLIT_reconcile",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest=req_digest,
        fold_idx=1,
    )
    adapter.register_execution_binding(binding)

    req_file = scratch / "worker_request.json"
    req_file.write_text(json.dumps(req_payload), encoding="utf-8")
    resp_file = scratch / "worker_response.json"

    def failing_popen(cmd: list[str], **kwargs: Any) -> MockPopenProcess:
        return MockPopenProcess(returncode=137, stderr="OOM killed by kernel")

    with pytest.raises(RuntimeError, match="exit_code=137"):
        execute_native_worker_in_cgroup(
            unit_name="vixana-test-fail.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            token_id="tok_fail",
            candidate_digest="cand_dig_fail",
            fold_idx=1,
            binding_digest="bind_dig_fail",
            popen_factory=failing_popen,
        )

    comp_rec = adapter.get_supervisor_completion("tok_fail")
    assert comp_rec is not None
    assert comp_rec.exit_code == 137
    assert comp_rec.stop_reason == "WORKER_NONZERO_EXIT"


def test_gate_a_adapter_rejects_forged_channel_or_origin_mismatch():
    """Gate A: Adapter rejects operations with forged capability secrets or mismatched origins."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    # Forged channel with arbitrary secret
    forged_channel = TrustedSupervisorChannel(
        channel_id="chan_fake",
        supervisor_origin="vixana.v6.cgroup-executor",
        _capability_secret="attacker_secret",
    )

    rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_forged",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id="tok_forged",
        candidate_digest="cand_forged",
        fold_idx=0,
        worker_request_digest="req_forged",
        binding_digest="bind_forged",
        unit_name="forged.scope",
        launched_at_utc=time.time(),
    )

    with pytest.raises(PermissionError, match="invalid or expired TrustedSupervisorChannel capability"):
        adapter.record_supervisor_launch(rec, channel=forged_channel)

    # Origin mismatch test
    valid_channel = adapter.create_supervisor_channel("vixana.v6.other-supervisor")
    with pytest.raises(PermissionError, match="Supervisor channel origin mismatch"):
        adapter.record_supervisor_launch(rec, channel=valid_channel)


# ============================================================================
# Gate B: Pre-Dispatch Commitment & Token/Request Binding
# ============================================================================

def test_gate_b_coordinator_pre_dispatch_commitment_registered(tmp_path: Path):
    """Gate B: Coordinator commits and registers ExecutionIdentityBinding before token issuance & dispatch."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor")

    issued_tokens: list[TrialExecutionToken] = []

    def token_issuer(req_payload: dict[str, Any], cand: ModelCandidate, fold: DevelopmentOOFFold) -> TrialExecutionToken:
        tok = authority.issue_token(
            trial_id=f"trial_b_{fold.fold_idx}",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="CONTENT_B",
            split_digest="SPLIT_B",
            candidate_digest=cand.candidate_digest,
            authorized_learner_id=cand.learner_id,
            fold_idx=fold.fold_idx,
            environment_digest=ENVIRONMENT_DIGEST,
            worker_request_digest=req_payload["worker_request_digest"],
            step_id=AUTHORIZED_STEP_ID,
            scope=AUTHORIZED_SCOPE,
        )
        issued_tokens.append(tok)
        return tok

    def custom_popen(cmd: list[str], **kw: Any) -> MockPopenProcess:
        scratch = Path("/tmp")
        for arg in cmd:
            if "--request-path" in arg:
                idx = cmd.index(arg)
                scratch = Path(cmd[idx + 1]).parent
        return make_zero_launch_popen_factory(scratch, n_val_rows=2)(cmd, **kw)

    config = DeterministicCoordinatorConfig(
        worker_cgroup_isolation=True,
        enable_worker_bridge=True,
        token_issuer=token_issuer,
        authority_adapter=adapter,
        supervisor_channel=channel,
        popen_factory=custom_popen,
    )
    coord = DeterministicAutoMLCoordinator(config=config)

    from backend.automl.v6.preprocessing_planner import PreprocessingCandidatePlanner
    from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
    dev_data = {"num_1": [1.0, 2.0], "cat_1": ["a", "b"]}
    profile = build_dataset_processing_profile(
        dev_data, dataset_digest="CONTENT_B", split_digest="SPLIT_B"
    )
    planner = PreprocessingCandidatePlanner()
    census_prep = planner.plan(profile)
    survivor_entry = census_prep.admitted_candidates[0]
    survivor = SurvivorRecipeDescriptor(
        candidate_id=survivor_entry.candidate_id,
        program_digest=survivor_entry.canonical_digest,
        program=survivor_entry.program,
        champion_for_probe_families=("linear", "tree"),
        best_probe_id="p1",
        best_metric_value=None,
        selection_reason=f"Planned recipe {survivor_entry.candidate_id}",
        empirical_evaluation_status="PLANNED",
    )

    cand = ModelCandidate(
        candidate_id="cand_b_test",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 0.5},
        preprocessing_recipe_digest=survivor.program_digest,
        seed=42,
        search_origin="TEST",
        search_round=0,
    )
    folds = (
        DevelopmentOOFFold(
            fold_idx=0,
            fold_id="fold_0",
            fold_train_row_ids=("0", "1"),
            fold_val_row_ids=("0", "1"),
            fold_digest="fold_dig_0",
        ),
    )

    oof_preds, fold_scores, fit_meta = coord._execute_candidate_via_worker_bridge(
        cand=cand,
        survivor=survivor,
        dev_data={"num_1": [1.0, 2.0], "cat_1": ["a", "b"]},
        dev_row_ids=("0", "1"),
        dev_targets=["0", "1"],
        inner_folds=folds,
        task_type=TaskType.BINARY,
        metric_name="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        class_labels=("0", "1"),
        source_hash="CONTENT_B",
        split_digest="SPLIT_B",
        environment_digest=ENVIRONMENT_DIGEST,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        target_column="target",
    )

    # Verify that the binding was registered in adapter
    binding = adapter.get_execution_binding_for_proposal(cand.candidate_digest, 0)
    assert binding is not None
    assert binding.proposal_digest == cand.candidate_digest
    assert binding.learner_id == "logistic_regression"
    assert binding.fold_idx == 0
    assert binding.worker_request_digest != ""
    assert binding.worker_request_digest == issued_tokens[0].worker_request_digest


# ============================================================================
# Gate C: Receipt, Exit Code & Artifact Authenticity
# ============================================================================

def test_gate_c_verifier_rejects_missing_supervisor_launch(tmp_path: Path):
    """Gate C: Verifier rejects completed evidence if supervisor launch record is missing."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor")

    cand = BoundedCandidateProposal(
        candidate_id="cand_c_launch_miss",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="0" * 64,
        seed=42,
        proposal_round=0,
        proposal_source="TEST",
        hypothesis_rationale="Testing missing supervisor launch",
    )

    model_cand = cand.to_model_candidate()
    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=model_cand.candidate_digest,
        task_type=cand.task_type.value,
        learner_id=cand.learner_id,
        hyperparameters=cand.hyperparameters,
        seed=cand.seed,
        feature_program_digest=cand.feature_program_digest,
        preprocessing_recipe_digest="0" * 64,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_C",
        split_digest="SPLIT_C",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest="req_dig_c1",
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    tok = authority.issue_token(
        trial_id="trial_c1",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_C",
        split_digest="SPLIT_C",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest="req_dig_c1",
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        tok,
        trial_id=tok.trial_id,
        fixture_id=tok.fixture_id,
        content_commitment=tok.content_commitment,
        split_digest=tok.split_digest,
        candidate_digest=cand.candidate_digest,
        learner_id=tok.authorized_learner_id,
        environment_digest=tok.environment_digest,
        fold_idx=0,
        worker_request_digest="req_dig_c1",
    )

    # Record completion but NOT launch
    comp_rec = TrustedSupervisorCompletionRecord(
        execution_id="exec_c1",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id=tok.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest="req_dig_c1",
        binding_digest=binding.binding_digest,
        exit_code=0,
        stop_reason="COMPLETED_NORMAL",
        wall_clock_seconds=0.1,
        worker_peak_bytes=1024,
        prediction_artifact_path="",
        prediction_artifact_hash="",
        worker_receipt_digest="rcpt_dig_c1",
        worker_receipt={"exit_code": 0, "worker_receipt_digest": "rcpt_dig_c1"},
        completed_at_utc=time.time(),
    )
    adapter.record_supervisor_completion(comp_rec, channel=channel)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_c1",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_C",
        split_digest="SPLIT_C",
        environment_digest=ENVIRONMENT_DIGEST,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=1,
        expected_development_row_ids=(0,),
        expected_split_commitment={0: {"train_row_ids": (), "val_row_ids": (0,)}},
        authoritative_targets={0: "0"},
    )
    controller.initialize()

    f_ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(),
        val_row_ids=(0,),
        y_true=("0",),
        y_pred=("0",),
        class_order=("0", "1"),
        fold_metric=1.0,
        worker_receipt_digest="rcpt_dig_c1",
        token_id=tok.token_id,
        worker_request_digest="req_dig_c1",
        binding_digest=binding.binding_digest,
        worker_receipt={"exit_code": 0, "worker_receipt_digest": "rcpt_dig_c1"},
        lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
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

    with pytest.raises(EvidenceVerificationError, match="missing mandatory TrustedSupervisorLaunchRecord"):
        controller.verify_evidence()


def test_gate_c_verifier_rejects_tampered_artifact_file(tmp_path: Path):
    """Gate C: Verifier rejects evidence if prediction artifact file hash differs from recorded artifact hash."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor")

    cand = BoundedCandidateProposal(
        candidate_id="cand_c_art_tamper",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="0" * 64,
        seed=42,
        proposal_round=0,
        proposal_source="TEST",
        hypothesis_rationale="Testing tampered artifact",
    )
    model_cand = cand.to_model_candidate()

    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=model_cand.candidate_digest,
        task_type=cand.task_type.value,
        learner_id=cand.learner_id,
        hyperparameters=cand.hyperparameters,
        seed=cand.seed,
        feature_program_digest=cand.feature_program_digest,
        preprocessing_recipe_digest="0" * 64,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_C",
        split_digest="SPLIT_C",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest="req_dig_art",
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    tok = authority.issue_token(
        trial_id="trial_art",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="CONTENT_C",
        split_digest="SPLIT_C",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest="req_dig_art",
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    authority.validate_and_consume(
        tok,
        trial_id=tok.trial_id,
        fixture_id=tok.fixture_id,
        content_commitment=tok.content_commitment,
        split_digest=tok.split_digest,
        candidate_digest=cand.candidate_digest,
        learner_id=tok.authorized_learner_id,
        environment_digest=tok.environment_digest,
        fold_idx=0,
        worker_request_digest="req_dig_art",
    )

    art_file = tmp_path / "predictions.npy"
    art_file.write_bytes(b"original_bytes")
    recorded_hash = hashlib.sha256(b"original_bytes").hexdigest()

    launch_rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_art",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id=tok.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest="req_dig_art",
        binding_digest=binding.binding_digest,
        unit_name="art.scope",
        launched_at_utc=time.time(),
    )
    adapter.record_supervisor_launch(launch_rec, channel=channel)

    rcpt_dict = {
        "schema_version": WORKER_RECEIPT_SCHEMA_VERSION,
        "execution_id": "exec_art",
        "token_id": tok.token_id,
        "candidate_digest": cand.candidate_digest,
        "fold_idx": 0,
        "exit_code": 0,
        "stop_reason": "COMPLETED_NORMAL",
        "wall_clock_seconds": 0.05,
        "worker_peak_bytes": 1024,
        "prediction_artifact_path": str(art_file),
        "prediction_artifact_hash": recorded_hash,
        "binding_digest": binding.binding_digest,
        "supervisor_origin": "vixana.v6.cgroup-executor",
    }
    rcpt_digest = canonical_digest({k: v for k, v in rcpt_dict.items() if k != "worker_receipt_digest"})
    rcpt_dict["worker_receipt_digest"] = rcpt_digest

    comp_rec = TrustedSupervisorCompletionRecord(
        execution_id="exec_art",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id=tok.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest="req_dig_art",
        binding_digest=binding.binding_digest,
        exit_code=0,
        stop_reason="COMPLETED_NORMAL",
        wall_clock_seconds=0.05,
        worker_peak_bytes=1024,
        prediction_artifact_path=str(art_file),
        prediction_artifact_hash=recorded_hash,
        worker_receipt_digest=rcpt_digest,
        worker_receipt=rcpt_dict,
        completed_at_utc=time.time(),
    )
    adapter.record_supervisor_completion(comp_rec, channel=channel)

    # TAMPER with the file on disk!
    art_file.write_bytes(b"TAMPERED_BYTES_REPLACED")

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_art",
        task_type=TaskType.BINARY,
        primary_metric="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        step_id=AUTHORIZED_STEP_ID,
        content_commitment="CONTENT_C",
        split_digest="SPLIT_C",
        environment_digest=ENVIRONMENT_DIGEST,
        evaluator=EmpiricalFoldEvaluator(lambda candidate: None),
        num_folds=1,
        expected_development_row_ids=(0,),
        expected_split_commitment={0: {"train_row_ids": (), "val_row_ids": (0,)}},
        authoritative_targets={0: "0"},
    )
    controller.initialize()

    f_ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(),
        val_row_ids=(0,),
        y_true=("0",),
        y_pred=("0",),
        class_order=("0", "1"),
        fold_metric=1.0,
        prediction_artifact_hash=recorded_hash,
        worker_receipt=rcpt_dict,
        worker_receipt_digest=rcpt_digest,
        token_id=tok.token_id,
        worker_request_digest="req_dig_art",
        binding_digest=binding.binding_digest,
        lifecycle_state=FoldLifecycleState.COMPLETED_VERIFIED,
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


# ============================================================================
# Gate D: Zero-Launch Integration Harness, Rehearsal, & Durable Invariants
# ============================================================================

def test_gate_d_rehearse_production_contract_no_launch_passes_cleanly():
    """Gate D: rehearse_production_contract_no_launch passes end-to-end with supervisor channels."""
    result = rehearse_production_contract_no_launch(num_rounds=1)
    assert result["status"] == "NON_FITTING_INTEGRATION_STUB_PASSED"
    assert result["controller_state"] in ("CONTROLLER_FROZEN_COMPLETED", "IMPROVEMENTS_PROPOSING", "STOPPING_EVALUATING")
    assert result["fits_consumed"] == 0
    assert result["workers_launched"] == 0
    assert result["supervisor_launches_recorded"] > 0
    assert result["supervisor_completions_recorded"] > 0
    assert result["cache_entries_count"] > 0
    assert len(result["merkle_root"]) == 64


def test_gate_d_durable_ledger_hash_and_record_count_invariant():
    """Gate D: durable_trial_ledger.json remains strictly identical to historical hash and 66 records."""
    assert DURABLE_LEDGER_FILE.exists(), f"Missing ledger file: {DURABLE_LEDGER_FILE}"
    content = DURABLE_LEDGER_FILE.read_bytes()
    ledger_sha256 = hashlib.sha256(content).hexdigest()
    assert ledger_sha256 == EXPECTED_LEDGER_SHA256, (
        f"Durable trial authority ledger mutated! Expected {EXPECTED_LEDGER_SHA256}, got {ledger_sha256}"
    )
    ledger_data = json.loads(content.decode("utf-8"))
    consumed = ledger_data.get("consumed", [])
    assert len(consumed) == 66, f"Expected exactly 66 consumed token records, found {len(consumed)}"


def test_gate_d_section54_frozen_verifier_hash_invariant():
    """Gate D: Frozen Section 5.4 verifier remains strictly bitwise identical."""
    assert FROZEN_VERIFIER_FILE.exists(), f"Missing frozen verifier file: {FROZEN_VERIFIER_FILE}"
    verifier_sha256 = hashlib.sha256(FROZEN_VERIFIER_FILE.read_bytes()).hexdigest()
    assert verifier_sha256 == EXPECTED_VERIFIER_SHA256, (
        f"Frozen Section 5.4 verifier mutated! Expected {EXPECTED_VERIFIER_SHA256}, got {verifier_sha256}"
    )
