"""Adversarial and Acceptance Test Suite for Step Closure 9:
VIXANA_V6_D3_FIT_AUTHORIZATION_TRUST_BOUNDARY_CLOSURE9.

Core Mission:
Deliver a single coherent production architectural closure for the fit-authorization trust
boundary across direct worker, cgroup executor, coordinator, runner, trial authority,
supervisor channel custody, and budget reconciliation.

Gates Tested:
- Gate 0: Reproduction of Audit Defects Q8-B1 through Q8-B5 under fail-before-spawn semantics.
- Gate A: Fail-before-spawn execution boundary in execute_native_worker_in_cgroup (14 checks).
- Gate B: Supervisor channel capability custody, master key isolation, and monotonic lifecycle.
- Gate C: Worker child fail-closed boundary: direct standalone fit prohibition and zero physical fits.
- Gate D: Real production runner operational consistency up to no-fit seam.
- Gate E: Durable ledger, Section 5.4 verifier, and trial authority allowlist governance invariants.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys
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
    SupervisorChannelFactory,
    TrialAuthorityEvaluationView,
    TrustedSupervisorChannel,
    TrustedSupervisorLaunchRecord,
    TrustedSupervisorCompletionRecord,
    VixanaBudgetedImprovementController,
    EmpiricalFoldEvaluator,
    WORKER_RECEIPT_SCHEMA_VERSION,
    canonical_digest,
)
from backend.automl.v6.cgroup_executor import (
    execute_native_worker_in_cgroup,
    SUPERVISOR_LAUNCH_HANDLE_ENV,
)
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
    DirectStandaloneFitProhibitedError,
)
from backend.automl.v6.trial_authority import (
    AUTHORIZED_STEP_IDS,
    AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT,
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


class MockPopenProcess:
    """Simulated Popen process for non-fitting rehearsal tests."""

    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = ""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.pid = 99999

    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        return self.stdout, self.stderr

    def poll(self) -> int | None:
        return self.returncode

    def kill(self) -> None:
        pass


def forbidden_popen(*args: Any, **kwargs: Any) -> MockPopenProcess:
    """Instrumented popen factory that fails immediately if subprocess spawn is attempted."""
    raise AssertionError("FAIL-BEFORE-SPAWN VIOLATION: Subprocess spawn attempted when precondition should have failed!")


def make_zero_launch_popen_factory(scratch: Path, n_val_rows: int = 20) -> Any:
    """Creates a mock Popen factory writing mock prediction and worker response files."""
    def fake_popen(cmd: list[str], **kwargs: Any) -> MockPopenProcess:
        req_idx = cmd.index("--request-path") + 1
        resp_idx = cmd.index("--response-path") + 1
        req_path = Path(cmd[req_idx])
        resp_path = Path(cmd[resp_idx])

        with open(req_path, "r", encoding="utf-8") as f:
            req_data = json.load(f)

        pred_file = scratch / f"pred_{uuid.uuid4().hex[:8]}.json"
        probs = [0.75] * n_val_rows
        val_rows = [f"row_{i}" for i in range(n_val_rows)]
        pred_payload = {
            "schema_version": "vixana.v6.scored_predictions/1.0",
            "candidate_digest": req_data["candidate_digest"],
            "proposal_digest": req_data.get("proposal_digest", req_data["candidate_digest"]),
            "fold_idx": req_data.get("fold_idx", 0),
            "n_val_rows": n_val_rows,
            "val_row_ids": val_rows,
            "probabilities": probs,
            "metric_name": "roc_auc",
            "score": 0.88,
        }
        pred_bytes = json.dumps(pred_payload, sort_keys=True).encode("utf-8")
        pred_file.write_bytes(pred_bytes)
        pred_hash = hashlib.sha256(pred_bytes).hexdigest()

        resp_payload = {
            "schema_version": "vixana.v6.worker-response/1.0",
            "exit_code": 0,
            "stop_reason": "COMPLETED_NORMAL",
            "worker_receipt": {
                "schema_version": WORKER_RECEIPT_SCHEMA_VERSION,
                "token_id": req_data.get("token_id", "tok_mock"),
                "candidate_digest": req_data["candidate_digest"],
                "proposal_digest": req_data.get("proposal_digest", req_data["candidate_digest"]),
                "fold_idx": req_data.get("fold_idx", 0),
                "binding_digest": req_data.get("binding_digest", "bind_mock"),
                "worker_request_digest": req_data.get("worker_request_digest", "req_mock"),
                "model_artifact_path": str(scratch / "mock_model.joblib"),
                "model_artifact_hash": "a" * 64,
                "prediction_artifact_path": str(pred_file),
                "prediction_artifact_hash": pred_hash,
                "score": 0.88,
                "metric_name": "roc_auc",
                "val_row_count": n_val_rows,
                "val_row_ids": val_rows,
                "probabilities": probs,
                "runtime_seconds": 0.05,
            },
        }
        resp_path.write_text(json.dumps(resp_payload), encoding="utf-8")
        return MockPopenProcess(returncode=0)

    return fake_popen


def _build_test_candidate(cand_id: str = "cand_test_c9") -> BoundedCandidateProposal:
    return BoundedCandidateProposal(
        candidate_id=cand_id,
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="b" * 64,
        seed=42,
        hypothesis_rationale="closure9 adversarial validation",
        proposal_source="EXPANSION_SHORTLIST",
        proposal_round=1,
        declared_complexity=1.0,
        feature_program_digest=f"feat_{cand_id}",
    )


# ============================================================================
# Gate 0: Reproduction of Audit Findings Q8-B1 through Q8-B5
# ============================================================================

def test_gate0_reproduce_q8_b1_executor_tokenless_fallback_rejected_before_spawn(tmp_path: Path):
    """Q8-B1: Executor token-less fallback.
    In Q8, execute_native_worker_in_cgroup allowed requests missing authorization_token
    to fall through if binding_digest was provided.
    In Closure 9, a request missing authorization_token must fail before spawn with PermissionError.
    """
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor")

    scratch = tmp_path / "scratch_q8_b1"
    scratch.mkdir()

    # Request payload WITHOUT authorization_token
    req_payload = {
        "schema_version": "vixana.v6.worker-request/1.0",
        "candidate_digest": "cand_dig_q8_b1",
        "fold_idx": 0,
        "token_id": "tok_q8_b1",
        "binding_digest": "bind_dig_q8_b1",
    }
    req_digest = canonical_digest(req_payload)
    req_payload["worker_request_digest"] = req_digest

    req_file = scratch / "worker_request.json"
    req_file.write_text(json.dumps(req_payload), encoding="utf-8")
    resp_file = scratch / "worker_response.json"

    with pytest.raises(PermissionError, match="missing mandatory authorization_token in request file before launch"):
        execute_native_worker_in_cgroup(
            unit_name="vixana-test-q8-b1.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            token_id="tok_q8_b1",
            candidate_digest="cand_dig_q8_b1",
            fold_idx=0,
            binding_digest="bind_dig_q8_b1",
            popen_factory=forbidden_popen,
        )


def test_gate0_reproduce_q8_b2_worker_child_direct_cli_prohibited(tmp_path: Path):
    """Q8-B2: Direct standalone worker child execution via CLI without supervisor launch handle
    must immediately fail closed with DirectStandaloneFitProhibitedError before data or fit.
    """
    scratch = tmp_path / "scratch_q8_b2"
    scratch.mkdir()

    req_file = scratch / "req.json"
    req_file.write_text(json.dumps({"some": "request"}), encoding="utf-8")
    resp_file = scratch / "resp.json"

    # Spawn worker child directly via CLI without VIXANA_SUPERVISOR_LAUNCH_HANDLE
    clean_env = {k: v for k, v in os.environ.items() if k != SUPERVISOR_LAUNCH_HANDLE_ENV}
    cmd = [
        sys.executable,
        "-m",
        "backend.automl.v6.modeling_worker_child",
        "--request-path",
        str(req_file),
        "--response-path",
        str(resp_file),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(WORKSPACE), env=clean_env)
    assert proc.returncode != 0
    assert "DirectStandaloneFitProhibitedError" in proc.stderr or "Standalone direct invocation of modeling_worker_child is strictly prohibited" in proc.stderr


def test_gate0_reproduce_q8_b3_allow_physical_fit_grant_flag_eliminated(tmp_path: Path):
    """Q8-B3: The allow_physical_fit_execution=True flag must not act as a permission grant.
    Physical fitting requires verified external authority and membership in
    AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT (strictly empty in milestone).
    """
    scratch = tmp_path / "scratch_q8_b3"
    scratch.mkdir()

    cand = _build_test_candidate("cand_q8_b3")
    req_file = scratch / "req_with_token.json"
    train_feat = scratch / "train_feat.npy"
    train_targ = scratch / "train_targ.npy"
    np.save(train_feat, np.array([[1.0, 2.0], [3.0, 4.0]]))
    np.save(train_targ, np.array([0, 1]))
    req_dict = {
        "candidate_digest": cand.candidate_digest,
        "learner_id": "logistic_regression",
        "task_type": "BINARY",
        "hyperparameters": {"C": 1.0},
        "seed": 42,
        "thread_limit": 1,
        "fold_idx": 0,
        "train_features_path": str(train_feat),
        "train_targets_path": str(train_targ),
        "output_artifact_path": str(scratch / "model.joblib"),
        "allow_physical_fit_execution": True,
    }
    req_dict["worker_request_digest"] = canonical_digest(req_dict)
    req_dict["authorization_token"] = {
        "token_id": "tok_q8_b3",
        "scope": AUTHORIZED_SCOPE,
        "candidate_digest": cand.candidate_digest,
        "worker_request_digest": req_dict["worker_request_digest"],
        "step_id": AUTHORIZED_STEP_ID,
    }
    req_file.write_text(json.dumps(req_dict), encoding="utf-8")

    # Even with supervisor handle, fitting must be blocked by AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT
    os.environ[SUPERVISOR_LAUNCH_HANDLE_ENV] = "vixana_sup_handle_test"
    try:
        with pytest.raises(FittingExecutionDisabledError, match="Physical model fit disabled in milestone"):
            execute_worker_from_file(req_file)
    finally:
        os.environ.pop(SUPERVISOR_LAUNCH_HANDLE_ENV, None)


def test_gate0_reproduce_q8_b4_evaluator_cannot_extract_master_key_or_mint_channel():
    """Q8-B4: Evaluators/controllers given a TrialAuthorityEvaluationView cannot
    mint channels or extract supervisor secrets.
    """
    authority = SyntheticTrialAuthority()
    factory = SupervisorChannelFactory()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
        supervisor_factory=factory,
        enforce_master_key=True,
    )
    eval_view = adapter.get_evaluation_view()

    # Evaluator view raises PermissionError on privileged minting / secret operations
    with pytest.raises(PermissionError, match="evaluators holding an evaluation view cannot mint"):
        eval_view.create_supervisor_channel("vixana.v6.cgroup-supervisor")

    with pytest.raises(PermissionError, match="evaluators holding an evaluation view cannot access or configure master key enforcement"):
        eval_view.enable_master_key_enforcement()

    assert not hasattr(eval_view, "_supervisor_master_key")
    assert not hasattr(eval_view, "_supervisor_secrets")

    # Legitimate supervisor factory can mint channels
    chan = factory.mint_channel("vixana.v6.cgroup-supervisor")
    assert chan is not None
    assert factory.verify_channel(chan)


def test_gate0_reproduce_q8_b5_proposal_and_executable_candidate_digests_swapped_fails_verification(tmp_path: Path):
    """Q8-B5: If proposal_digest and executable_candidate_digest are swapped or mismatched,
    pre-dispatch verification fails before spawn.
    """
    prop = _build_test_candidate("cand_q8_b5_prop")
    exec_cand = prop.to_model_candidate()

    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor")

    scratch = tmp_path / "scratch_q8_b5"
    scratch.mkdir()

    req_payload = {
        "schema_version": "vixana.v6.worker-request/1.0",
        "candidate_digest": exec_cand.candidate_digest,
        "proposal_digest": prop.candidate_digest,
        "fold_idx": 0,
        "token_id": "tok_q8_b5",
        "binding_digest": "bind_q8_b5",
    }
    req_digest = canonical_digest(req_payload)
    token = authority.issue_token(
        trial_id="tok_q8_b5",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_b5",
        split_digest="split_b5",
        candidate_digest=exec_cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=req_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    req_payload["authorization_token"] = token.to_dict()
    req_payload["worker_request_digest"] = req_digest

    # Register binding with SWAPPED proposal and executable candidate digests
    binding_swapped = ExecutionIdentityBinding.create(
        proposal_digest=exec_cand.candidate_digest,  # Swapped!
        executable_candidate_digest=prop.candidate_digest,
        task_type="binary_classification",
        learner_id="logistic_regression",
        hyperparameters={},
        seed=42,
        feature_program_digest="feat_swapped",
        preprocessing_recipe_digest="prep_swapped",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_b5",
        split_digest="split_b5",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest=req_digest,
        fold_idx=0,
    )
    adapter.register_execution_binding(binding_swapped)

    req_file = scratch / "worker_request.json"
    req_file.write_text(json.dumps(req_payload), encoding="utf-8")
    resp_file = scratch / "worker_response.json"

    # Pre-launch binding lookup using original proposal digest must fail
    with pytest.raises(PermissionError, match=r"Pre-launch execution binding (proposal_digest mismatch|missing)"):
        execute_native_worker_in_cgroup(
            unit_name="vixana-test-q8-b5.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            token_id="tok_q8_b5",
            candidate_digest=exec_cand.candidate_digest,
            fold_idx=0,
            binding_digest=binding_swapped.binding_digest,
            popen_factory=forbidden_popen,
        )


# ============================================================================
# Gate A: Fail-Before-Spawn Execution Boundary (14 Negative Checks)
# ============================================================================

def _setup_valid_request(tmp_path: Path) -> tuple[Path, Path, RealTrialAuthorityAdapter, TrustedSupervisorChannel, dict[str, Any], SyntheticTrialAuthority]:
    scratch = tmp_path / f"scratch_{uuid.uuid4().hex[:8]}"
    scratch.mkdir()

    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor")

    cand = _build_test_candidate("cand_gate_a")
    req_payload = {
        "schema_version": "vixana.v6.worker-request/1.0",
        "candidate_digest": cand.candidate_digest,
        "proposal_digest": cand.candidate_digest,
        "fold_idx": 0,
        "token_id": "tok_gate_a",
        "binding_digest": "bind_gate_a",
    }
    req_digest = canonical_digest(req_payload)
    token = authority.issue_token(
        trial_id="tok_gate_a",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_gate_a",
        split_digest="split_gate_a",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=req_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    req_payload["authorization_token"] = token.to_dict()
    req_payload["worker_request_digest"] = req_digest

    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        task_type="binary_classification",
        learner_id="logistic_regression",
        hyperparameters={},
        seed=42,
        feature_program_digest="feat_gate_a",
        preprocessing_recipe_digest="prep_gate_a",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_gate_a",
        split_digest="split_gate_a",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest=req_digest,
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    req_file = scratch / "req.json"
    req_file.write_text(json.dumps(req_payload), encoding="utf-8")
    resp_file = scratch / "resp.json"
    return req_file, resp_file, adapter, channel, req_payload, authority


def test_gate_a_missing_supervisor_channel_fails_before_spawn(tmp_path: Path):
    req_file, resp_file, adapter, _, _, _ = _setup_valid_request(tmp_path)
    with pytest.raises(PermissionError, match="missing TrustedSupervisorChannel capability"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=None,
            popen_factory=forbidden_popen,
        )


def test_gate_a_missing_authority_adapter_fails_before_spawn(tmp_path: Path):
    req_file, resp_file, _, channel, _, _ = _setup_valid_request(tmp_path)
    with pytest.raises(PermissionError, match="missing authority_adapter"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=None,
            supervisor_channel=channel,
            popen_factory=forbidden_popen,
        )


def test_gate_a_unapproved_supervisor_origin_fails_before_spawn(tmp_path: Path):
    req_file, resp_file, adapter, _, _, _ = _setup_valid_request(tmp_path)
    unapproved_chan = TrustedSupervisorChannel(
        channel_id="chan_bad",
        supervisor_origin="unapproved.evaluator.origin",
        _capability_secret="secret",
    )
    with pytest.raises(PermissionError, match="failed origin authenticity verification"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=unapproved_chan,
            popen_factory=forbidden_popen,
        )


def test_gate_a_malformed_token_missing_field_fails_before_spawn(tmp_path: Path):
    for missing_field in ("token_id", "step_id", "scope", "signature", "candidate_digest", "expires_at"):
        req_file, resp_file, adapter, channel, payload, _ = _setup_valid_request(tmp_path)
        payload["authorization_token"].pop(missing_field, None)
        # Update raw payload without re-hashing token
        payload["worker_request_digest"] = canonical_digest({k: v for k, v in payload.items() if k not in ("worker_request_digest", "authorization_token")})
        req_file.write_text(json.dumps(payload), encoding="utf-8")

        with pytest.raises(PermissionError, match=f"missing mandatory permit field '{missing_field}'"):
            execute_native_worker_in_cgroup(
                unit_name="test.scope",
                request_path=req_file,
                response_path=resp_file,
                repo_root=WORKSPACE,
                authority_adapter=adapter,
                supervisor_channel=channel,
                popen_factory=forbidden_popen,
            )


def test_gate_a_forged_token_hmac_fails_before_spawn(tmp_path: Path):
    req_file, resp_file, adapter, channel, payload, _ = _setup_valid_request(tmp_path)
    payload["authorization_token"]["signature"] = "forged_hmac_signature_0000000000"
    payload["worker_request_digest"] = canonical_digest({k: v for k, v in payload.items() if k not in ("worker_request_digest", "authorization_token")})
    req_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(PermissionError, match="cryptographic verification failed"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            popen_factory=forbidden_popen,
        )


def test_gate_a_expired_token_fails_before_spawn(tmp_path: Path):
    scratch = tmp_path / "scratch_expired"
    scratch.mkdir()
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-executor")

    cand = _build_test_candidate("cand_exp")
    req_payload = {
        "schema_version": "vixana.v6.worker-request/1.0",
        "candidate_digest": cand.candidate_digest,
        "proposal_digest": cand.candidate_digest,
        "fold_idx": 0,
        "token_id": "tok_exp",
        "binding_digest": "bind_exp",
    }
    req_digest = canonical_digest(req_payload)
    token = authority.issue_token(
        trial_id="tok_exp",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_exp",
        split_digest="split_exp",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=req_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
        validity_seconds=-10.0,  # Expired upon creation
    )
    req_payload["authorization_token"] = token.to_dict()
    req_payload["worker_request_digest"] = req_digest

    req_file = scratch / "req.json"
    req_file.write_text(json.dumps(req_payload), encoding="utf-8")
    resp_file = scratch / "resp.json"

    with pytest.raises(PermissionError, match="Pre-launch token expired"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            popen_factory=forbidden_popen,
        )


def test_gate_a_unapproved_scope_fails_before_spawn(tmp_path: Path):
    req_file, resp_file, adapter, channel, payload, authority = _setup_valid_request(tmp_path)
    unsigned = TrialExecutionToken(
        token_id="tok_bad_scope",
        trial_id="tok_bad_scope",
        step_id=AUTHORIZED_STEP_ID,
        scope="UNAPPROVED_EVALUATION_SCOPE",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_gate_a",
        split_digest="split_gate_a",
        candidate_digest=payload["candidate_digest"],
        authorized_learner_id="logistic_regression",
        environment_digest=ENVIRONMENT_DIGEST,
        max_worker_memory_bytes=192 * 1024 * 1024,
        aggregate_memory_ceiling_bytes=256 * 1024 * 1024,
        deadline_seconds=15.0,
        max_fits=1,
        issued_at=time.time(),
        expires_at=time.time() + 300.0,
        signature="",
        fold_idx=0,
        worker_request_digest=payload["worker_request_digest"],
    )
    sig = hmac.new(authority._secret, unsigned.compute_signing_payload(), hashlib.sha256).hexdigest()
    signed_tok = dataclasses.replace(unsigned, signature=sig)
    payload["authorization_token"] = signed_tok.to_dict()
    req_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(PermissionError, match="Pre-launch token scope violation"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            popen_factory=forbidden_popen,
        )


def test_gate_a_unapproved_step_id_fails_before_spawn(tmp_path: Path):
    req_file, resp_file, adapter, channel, payload, authority = _setup_valid_request(tmp_path)
    unsigned = TrialExecutionToken(
        token_id="tok_bad_step",
        trial_id="tok_bad_step",
        step_id="VIXANA_V6_UNKNOWN_STEP_999",
        scope=AUTHORIZED_SCOPE,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_gate_a",
        split_digest="split_gate_a",
        candidate_digest=payload["candidate_digest"],
        authorized_learner_id="logistic_regression",
        environment_digest=ENVIRONMENT_DIGEST,
        max_worker_memory_bytes=192 * 1024 * 1024,
        aggregate_memory_ceiling_bytes=256 * 1024 * 1024,
        deadline_seconds=15.0,
        max_fits=1,
        issued_at=time.time(),
        expires_at=time.time() + 300.0,
        signature="",
        fold_idx=0,
        worker_request_digest=payload["worker_request_digest"],
    )
    sig = hmac.new(authority._secret, unsigned.compute_signing_payload(), hashlib.sha256).hexdigest()
    signed_tok = dataclasses.replace(unsigned, signature=sig)
    payload["authorization_token"] = signed_tok.to_dict()
    req_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(PermissionError, match="Pre-launch token step violation"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            popen_factory=forbidden_popen,
        )


def test_gate_a_request_digest_tampering_fails_before_spawn(tmp_path: Path):
    req_file, resp_file, adapter, channel, payload, _ = _setup_valid_request(tmp_path)
    # Tamper payload content without changing worker_request_digest
    payload["tampered_key"] = "attacker_injected_parameter"
    req_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(RuntimeError, match="Pre-launch request digest tampering detected"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            popen_factory=forbidden_popen,
        )


def test_gate_a_candidate_digest_mismatch_fails_before_spawn(tmp_path: Path):
    req_file, resp_file, adapter, channel, payload, authority = _setup_valid_request(tmp_path)
    cand_diff = _build_test_candidate("cand_diff")
    diff_token = authority.issue_token(
        trial_id="tok_diff",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_gate_a",
        split_digest="split_gate_a",
        candidate_digest=cand_diff.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=payload["worker_request_digest"],
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    payload["authorization_token"] = diff_token.to_dict()
    req_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(PermissionError, match="Pre-launch token candidate digest mismatch"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            popen_factory=forbidden_popen,
        )


def test_gate_a_fold_idx_mismatch_fails_before_spawn(tmp_path: Path):
    req_file, resp_file, adapter, channel, payload, authority = _setup_valid_request(tmp_path)
    cand = _build_test_candidate("cand_gate_a")
    diff_token = authority.issue_token(
        trial_id="tok_diff_fold",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_gate_a",
        split_digest="split_gate_a",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=1,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=payload["worker_request_digest"],
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    payload["authorization_token"] = diff_token.to_dict()
    req_file.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(PermissionError, match="Pre-launch token fold_idx mismatch"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            popen_factory=forbidden_popen,
        )


# ============================================================================
# Gate B: Supervisor Channel Capability Custody & Monotonic Lifecycle
# ============================================================================

def test_gate_b_supervisor_channel_factory_custody():
    """SupervisorChannelFactory mints channels with unique secrets and verifies them."""
    authority = SyntheticTrialAuthority()
    factory = SupervisorChannelFactory()

    chan = factory.mint_channel("vixana.v6.cgroup-supervisor", token_id="tok_1", execution_id="exec_1")
    assert chan is not None
    assert chan.supervisor_origin == "vixana.v6.cgroup-supervisor"
    assert factory.verify_channel(chan)

    # Forged capability secret fails
    forged = TrustedSupervisorChannel(
        channel_id=chan.channel_id,
        supervisor_origin=chan.supervisor_origin,
        _capability_secret="attacker_secret",
    )
    assert not factory.verify_channel(forged)

    # Factory rejects unapproved origin
    with pytest.raises(PermissionError, match="Unapproved supervisor origin"):
        factory.mint_channel("unapproved_evaluator_origin")


def test_gate_b_monotonic_supervisor_lifecycle_enforcement():
    """Authoritative launch and completion journals enforce strict monotonic transitions:
    no duplicate launch, no out-of-order completion, and no execution ID mismatch.
    """
    authority = SyntheticTrialAuthority()
    factory = SupervisorChannelFactory()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
        supervisor_factory=factory,
    )
    channel = factory.mint_channel("vixana.v6.cgroup-executor")

    launch_rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_mono_1",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id="tok_mono_1",
        candidate_digest="cand_mono_1",
        fold_idx=0,
        worker_request_digest="req_mono_1",
        binding_digest="bind_mono_1",
        unit_name="mono.scope",
        launched_at_utc=100.0,
    )
    comp_rec = TrustedSupervisorCompletionRecord(
        execution_id="exec_mono_1",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id="tok_mono_1",
        candidate_digest="cand_mono_1",
        fold_idx=0,
        worker_request_digest="req_mono_1",
        binding_digest="bind_mono_1",
        exit_code=0,
        stop_reason="COMPLETED_NORMAL",
        wall_clock_seconds=5.0,
        worker_peak_bytes=1024,
        prediction_artifact_path="",
        prediction_artifact_hash="hash_mono_1",
        worker_receipt_digest="rcpt_mono_1",
        worker_receipt={"exit_code": 0},
        completed_at_utc=105.0,
    )

    # 1. Out-of-order completion without prior launch fails closed
    with pytest.raises(PermissionError, match="without prior launch event"):
        adapter.record_supervisor_completion(comp_rec, channel=channel)

    # 2. Record launch succeeds
    adapter.record_supervisor_launch(launch_rec, channel=channel)

    # 3. Duplicate launch fails closed
    with pytest.raises(PermissionError, match="Duplicate supervisor launch event"):
        adapter.record_supervisor_launch(launch_rec, channel=channel)

    # 4. Completion with mismatched execution ID fails closed
    comp_mismatched = TrustedSupervisorCompletionRecord(
        execution_id="exec_different",
        supervisor_origin="vixana.v6.cgroup-executor",
        token_id="tok_mono_1",
        candidate_digest="cand_mono_1",
        fold_idx=0,
        worker_request_digest="req_mono_1",
        binding_digest="bind_mono_1",
        exit_code=0,
        stop_reason="COMPLETED_NORMAL",
        wall_clock_seconds=5.0,
        worker_peak_bytes=1024,
        prediction_artifact_path="",
        prediction_artifact_hash="hash_mono_1",
        worker_receipt_digest="rcpt_mono_1",
        worker_receipt={"exit_code": 0},
        completed_at_utc=106.0,
    )
    with pytest.raises(PermissionError, match=r"(does not match|mismatch)"):
        adapter.record_supervisor_completion(comp_mismatched, channel=channel)

    # 5. Authoritative completion succeeds
    adapter.record_supervisor_completion(comp_rec, channel=channel)

    # 6. Verify journal contents
    retrieved_launch = adapter.get_supervisor_launch("tok_mono_1")
    assert retrieved_launch is not None
    assert retrieved_launch.execution_id == "exec_mono_1"

    retrieved_comp = adapter.get_supervisor_completion("tok_mono_1")
    assert retrieved_comp is not None
    assert retrieved_comp.exit_code == 0
    assert retrieved_comp.prediction_artifact_hash == "hash_mono_1"


# ============================================================================
# Gate C: Worker Child Direct Fit Prohibition & Milestone Invariants
# ============================================================================

def test_gate_c_worker_child_direct_fit_prohibited_in_milestone(tmp_path: Path):
    """Zero physical fits: Step 9 is excluded from AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT.
    Worker child must raise FittingExecutionDisabledError at fit seam.
    """
    scratch = tmp_path / "scratch_c"
    scratch.mkdir()

    cand = _build_test_candidate("cand_gate_c")
    req_file = scratch / "req_with_token.json"
    train_feat = scratch / "train_feat.npy"
    train_targ = scratch / "train_targ.npy"
    np.save(train_feat, np.array([[1.0, 2.0], [3.0, 4.0]]))
    np.save(train_targ, np.array([0, 1]))

    req_payload = {
        "candidate_digest": cand.candidate_digest,
        "proposal_digest": cand.candidate_digest,
        "learner_id": "logistic_regression",
        "task_type": "BINARY",
        "hyperparameters": {"C": 1.0},
        "seed": 42,
        "thread_limit": 1,
        "fold_idx": 0,
        "train_features_path": str(train_feat),
        "train_targets_path": str(train_targ),
        "output_artifact_path": str(scratch / "model.joblib"),
    }
    req_payload["worker_request_digest"] = canonical_digest(req_payload)
    req_payload["authorization_token"] = {
        "token_id": "tok_gate_c",
        "scope": AUTHORIZED_SCOPE,
        "candidate_digest": cand.candidate_digest,
        "worker_request_digest": req_payload["worker_request_digest"],
        "step_id": AUTHORIZED_STEP_ID,
    }
    req_file.write_text(json.dumps(req_payload), encoding="utf-8")

    # With supervisor handle set, worker executes pre-checks and reaches fit seam
    os.environ[SUPERVISOR_LAUNCH_HANDLE_ENV] = "vixana_sup_handle_gate_c"
    try:
        with pytest.raises(FittingExecutionDisabledError, match="Physical model fit disabled in milestone"):
            execute_worker_from_file(req_file)
    finally:
        os.environ.pop(SUPERVISOR_LAUNCH_HANDLE_ENV, None)


# ============================================================================
# Gate D: Production Runner Operational Consistency Up to No-Fit Seam
# ============================================================================

def test_gate_d_run_native_qualification_dry_run_passes():
    """dry_run=True unconditionally prevents real tokens and physical fits,
    passing all pre-flight invariants cleanly.
    """
    res = run_native_qualification(dry_run=True)
    assert res is True or res == 0 or isinstance(res, dict)


def test_gate_d_rehearsal_production_contract_no_launch_passes():
    """rehearse_production_contract_no_launch passes under unified supervisor factory custody."""
    res = rehearse_production_contract_no_launch()
    assert isinstance(res, dict)
    assert res.get("status") == "NON_FITTING_INTEGRATION_STUB_PASSED"


def test_gate_d_full_runner_pipeline_with_simulated_popen_factory(tmp_path: Path):
    """Full end-to-end integration test through controller proposal, coordinator,
    cgroup_executor, fake Popen boundary, evidence verification, and incumbent promotion.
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
    factory = SupervisorChannelFactory()
    adapter = RealTrialAuthorityAdapter(
        synth_auth,
        AUTHORIZED_STEP_ID,
        AUTHORIZED_SCOPE,
        supervisor_factory=factory,
    )
    channel = factory.mint_channel("vixana.v6.cgroup-executor")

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
    assert res["selected_incumbent"]["candidate"]["candidate_id"] == "cand_base_0_logistic_regression"


# ============================================================================
# Gate E: Durable Ledger, Section 5.4 Verifier & Governance Invariants
# ============================================================================

def test_gate_e_durable_ledger_hash_and_record_count_invariant():
    """Bitwise SHA-256 of artifacts/durable_trial_ledger.json must match
    fe1d0cd39b47d001d56c4c802978d1e5db9c4e114572156da8a02375449b5606 exactly (66 records).
    """
    assert DURABLE_LEDGER_FILE.exists(), f"Ledger file missing: {DURABLE_LEDGER_FILE}"
    content = DURABLE_LEDGER_FILE.read_bytes()
    computed_sha = hashlib.sha256(content).hexdigest()
    assert computed_sha == EXPECTED_LEDGER_SHA256, (
        f"Durable ledger hash mismatch: expected {EXPECTED_LEDGER_SHA256}, got {computed_sha}"
    )

    records = json.loads(content.decode("utf-8"))
    consumed = records.get("consumed", [])
    assert len(consumed) == 66, f"Expected exactly 66 consumed token records in durable ledger, got {len(consumed)}"


def test_gate_e_frozen_section_5_4_verifier_whole_file_hash_invariant():
    """Bitwise whole-file SHA-256 of tests/v6/test_prospective_protocol_synthetic.py
    must match ac01ba56aa2bb8f14e957713cf179c989de1fdbbbdce1f21fdf87fcef2cd3ea2 exactly.
    """
    assert FROZEN_VERIFIER_FILE.exists(), f"Section 5.4 verifier file missing: {FROZEN_VERIFIER_FILE}"
    content = FROZEN_VERIFIER_FILE.read_bytes()
    computed_sha = hashlib.sha256(content).hexdigest()
    assert computed_sha == EXPECTED_VERIFIER_SHA256, (
        f"Frozen verifier hash mismatch: expected {EXPECTED_VERIFIER_SHA256}, got {computed_sha}"
    )


def test_gate_e_trial_authority_allowlist_frozen():
    """AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT must be strictly empty in milestone.
    Steps 4, 5, 6, 7, 8, 9 must remain excluded from physical fitting.
    """
    assert len(AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT) == 0, (
        f"AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT must be strictly empty, found: {AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT}"
    )
    for forbidden_step in (
        "VIXANA_V6_D3_INTEGRATED_EVIDENCE_EXECUTION_READINESS4",
        "VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5",
        "VIXANA_V6_D3_TRUSTED_PROVENANCE_NATIVE_INTERFACE_CLOSURE6",
        "VIXANA_V6_D3_ACTUAL_EXECUTOR_TRUST_BOUNDARY_RECONCILIATION7",
        "VIXANA_V6_D3_END_TO_END_AUTHORITY_PROVENANCE_QUALIFICATION8",
        "VIXANA_V6_D3_FIT_AUTHORIZATION_TRUST_BOUNDARY_CLOSURE9",
    ):
        assert forbidden_step not in AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT
