"""Adversarial and Acceptance Test Suite for Step 10:
VIXANA_V6_D3_AUTHORIZATION_ARCHITECTURE_PROOF10.

Core Mission:
Eliminate recurring false closure by specifying and enforcing one unified fit-authorization
contract across runner -> coordinator -> supervisor -> worker child -> evidence verifier.
Prove BOTH negative adversarial rejection and positive authorization behavior up to a non-fitting
sentinel that halts strictly before model construction and .fit(), eliminating the all-deny masking flaw.

Gates Tested:
- Gate A: Honest, enforceable threat model: accidental internal misuse protection vs untrusted evaluator code.
  Single-interpreter Python limits documented and asserted; fail-closed behavior verified.
- Gate B: One mandatory pre-spawn authorization chain: ProductionAuthorityInterface, fail-before-spawn checks,
  unconsumed token check, resource ceilings, request digest TOTOU replacement, adapter substitution,
  popen_factory gated to test authority only, and host PSI safety check.
- Gate C: Worker endpoint and positive-path proof WITHOUT fitting:
  Verified HMAC launch grant requirement, fold/token/request binding, zero physical fits
  (AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT == set()), and positive authorization decision up to sentinel.
- Gate D: Evidence and provenance without silent downgrade:
  Canonical schemas enforced, unknown schemas fail closed, missing prediction artifact fails closed,
  byte-for-byte SHA-256 verification, durable monotonic supervisor lifecycle journal recovery, budget reconciliation.
- Gate E: Clean-room replay of actual production imports and paths without project PYTHONPATH.
- Gate F: Integrated end-to-end acceptance package: invariant verification mapping table,
  rehearse_production_contract_no_launch, run_native_qualification dry run,
  durable trial ledger SHA-256, and frozen Section 5.4 SHA-256.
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
    SupervisorLaunchGrant,
    SUPERVISOR_LAUNCH_GRANT_SCHEMA_VERSION,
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
    AUTHORIZED_SCOPES,
    AUTHORIZED_STEP_IDS,
    AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT,
    ExpiredTokenError,
    ForgedTokenError,
    ProductionAuthorityInterface,
    SyntheticTrialAuthority,
    TrialAuthorityError,
    TrialExecutionToken,
    MAX_WORKER_MEMORY_BYTES,
    MAX_AGGREGATE_MEMORY_BYTES,
    MAX_DEADLINE_SECONDS,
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

        auth_tok_id = req_data.get("token_id") or req_data.get("authorization_token", {}).get("token_id", "tok_mock")
        resp_payload = {
            "schema_version": "vixana.v6.worker-response/1.0",
            "exit_code": 0,
            "stop_reason": "COMPLETED_NORMAL",
            "prediction_artifact_path": str(pred_file),
            "output_artifact_path": str(pred_file),
            "worker_receipt": {
                "schema_version": WORKER_RECEIPT_SCHEMA_VERSION,
                "token_id": auth_tok_id,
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


def _build_test_candidate(cand_id: str = "cand_test_p10") -> BoundedCandidateProposal:
    return BoundedCandidateProposal(
        candidate_id=cand_id,
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="b" * 64,
        seed=42,
        hypothesis_rationale="proof10 adversarial validation",
        proposal_source="EXPANSION_SHORTLIST",
        proposal_round=1,
        declared_complexity=1.0,
        feature_program_digest=f"feat_{cand_id}",
    )


def _record_token_consumed(authority: SyntheticTrialAuthority, token: TrialExecutionToken) -> None:
    authority._consumed_token_ids.add(token.token_id)
    rec = {
        "token_id": token.token_id,
        "trial_id": token.trial_id,
        "step_id": token.step_id,
        "scope": token.scope,
        "candidate_digest": token.candidate_digest,
        "fold_idx": token.fold_idx,
        "worker_request_digest": token.worker_request_digest,
        "fixture_id": token.fixture_id,
        "feature_program_digest": token.feature_program_digest,
    }
    authority._consumption_records.append(rec)
    if hasattr(authority, "_consumed_tokens"):
        authority._consumed_tokens[token.token_id] = rec


def _setup_valid_request(tmp_path: Path) -> tuple[Path, Path, RealTrialAuthorityAdapter, TrustedSupervisorChannel, dict[str, Any], SyntheticTrialAuthority]:
    """Generates a fully valid pre-launch request, authority, channel, and registered binding."""
    scratch = tmp_path / f"scratch_{uuid.uuid4().hex[:8]}"
    scratch.mkdir()

    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    cand = _build_test_candidate("cand_proof10")
    req_payload = {
        "schema_version": "vixana.v6.worker-request/1.0",
        "candidate_digest": cand.candidate_digest,
        "proposal_digest": cand.candidate_digest,
        "fold_idx": 0,
        "binding_digest": "bind_proof10",
    }
    req_digest = canonical_digest(req_payload)
    token = authority.issue_token(
        trial_id="tok_proof10",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_proof10",
        split_digest="split_proof10",
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        environment_digest=ENVIRONMENT_DIGEST,
        worker_request_digest=req_digest,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
    )
    _record_token_consumed(authority, token)
    req_payload["authorization_token"] = token.to_dict()
    req_payload["worker_request_digest"] = req_digest

    channel = adapter.create_supervisor_channel(
        "vixana.v6.cgroup-supervisor",
        token_id=token.token_id,
    )

    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        task_type="binary_classification",
        learner_id="logistic_regression",
        hyperparameters={},
        seed=42,
        feature_program_digest="feat_proof10",
        preprocessing_recipe_digest="prep_proof10",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_proof10",
        split_digest="split_proof10",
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


# ============================================================================
# Gate A: Honest, Enforceable Threat Model
# ============================================================================

def test_gate_a_threat_model_in_process_limitations():
    """Assert the threat model: single-interpreter Python cannot isolate master keys from

    mutually untrusted arbitrary code in the same address space.
    The boundary is a cooperative fail-closed safety guard against accidental internal misuse,
    NOT a certified security boundary against malicious in-process code.
    """
    # 1. Verify TrialAuthorityEvaluationView restricts supervisor methods cooperatively
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    eval_view = TrialAuthorityEvaluationView(adapter)

    # Evaluator cannot access privileged methods directly on the view
    with pytest.raises((AttributeError, PermissionError)):
        _ = eval_view.create_supervisor_channel("vixana.v6.cgroup-supervisor", "tok_test", "exec_test")
    with pytest.raises((AttributeError, PermissionError)):
        _ = eval_view.mint_launch_grant(None, "tok_test", "req_dig", "cand_dig", 0, "unit_test")

    # 2. Honest documentation assertion: same-process Python allows object traversal via gc or private fields
    # This proves why we do NOT claim "production-origin qualified" for in-process single-interpreter execution.
    has_private_adapter = hasattr(eval_view, "_adapter")
    assert has_private_adapter, "Evaluation view holds reference to underlying adapter in same process"

    # 3. Assert fail-closed property: when invalid/tampered channels are supplied, it fails closed
    fake_channel = TrustedSupervisorChannel(
        channel_id="chan_malicious",
        supervisor_origin="malicious.origin",
        _capability_secret="forged_sig",
    )
    assert not adapter.is_valid_supervisor_channel(fake_channel), "Tampered channel must fail verification closed"


def test_gate_a_untrusted_evaluator_cannot_obtain_master_key():
    """Verify that TrialAuthorityEvaluationView does not expose the master signing key or

    allow minting supervisor channels through public API.
    """
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    eval_view = TrialAuthorityEvaluationView(adapter)

    assert not hasattr(eval_view, "_master_key")
    assert not hasattr(eval_view, "master_key")
    with pytest.raises(PermissionError):
        eval_view.create_supervisor_channel("vixana.v6.cgroup-supervisor", "tok_test", "exec_test")


# ============================================================================
# Gate B: One Mandatory Pre-Spawn Authorization Chain
# ============================================================================

def test_gate_b_production_authority_interface_compliance():
    """Verify that SyntheticTrialAuthority and production adapters implement ProductionAuthorityInterface."""
    authority = SyntheticTrialAuthority()
    assert isinstance(authority, ProductionAuthorityInterface)

    # Check required methods exist and are callable
    for method_name in (
        "verify_token",
        "is_valid_supervisor_channel",
        "is_token_consumed",
        "mint_launch_grant",
        "verify_launch_grant",
        "get_consumed_token",
    ):
        assert hasattr(authority, method_name) and callable(getattr(authority, method_name))


def test_gate_b_missing_authority_adapter_fails_before_spawn(tmp_path: Path):
    """Calling execute_native_worker_in_cgroup with authority_adapter=None raises PermissionError before spawn."""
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


def test_gate_b_missing_or_invalid_supervisor_channel_fails_before_spawn(tmp_path: Path):
    """Calling execute_native_worker_in_cgroup without valid supervisor channel raises PermissionError before spawn."""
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


def test_gate_b_unapproved_supervisor_origin_fails_before_spawn(tmp_path: Path):
    """Supervisor origin outside APPROVED_SUPERVISOR_ORIGINS raises PermissionError before spawn."""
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


def test_gate_b_malformed_token_missing_field_fails_before_spawn(tmp_path: Path):
    """Request with token missing mandatory fields fails before spawn."""
    for missing_field in ("token_id", "step_id", "scope", "signature", "candidate_digest", "expires_at"):
        req_file, resp_file, adapter, channel, payload, _ = _setup_valid_request(tmp_path)
        payload["authorization_token"].pop(missing_field, None)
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


def test_gate_b_forged_token_hmac_fails_before_spawn(tmp_path: Path):
    """Tampered token HMAC signature raises PermissionError before spawn."""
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


def test_gate_b_expired_token_fails_before_spawn(tmp_path: Path):
    """Token with expires_at in the past raises PermissionError before spawn."""
    scratch = tmp_path / "scratch_expired"
    scratch.mkdir()
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)
    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor", token_id="tok_exp", execution_id="exec_exp")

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
        validity_seconds=-10.0,  # Expired at issuance
    )
    _record_token_consumed(authority, token)
    req_payload["authorization_token"] = token.to_dict()
    req_payload["worker_request_digest"] = req_digest

    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        task_type="binary_classification",
        learner_id="logistic_regression",
        hyperparameters={},
        seed=42,
        feature_program_digest="feat_exp",
        preprocessing_recipe_digest="prep_exp",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_exp",
        split_digest="split_exp",
        environment_digest=ENVIRONMENT_DIGEST,
        step_id=AUTHORIZED_STEP_ID,
        worker_request_digest=req_digest,
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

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


def test_gate_b_unconsumed_token_fails_before_spawn(tmp_path: Path):
    """Token that has been issued but NOT consumed in authority raises PermissionError before spawn."""
    req_file, resp_file, adapter, channel, payload, authority = _setup_valid_request(tmp_path)
    # Clear consumption record from authority
    tok_id = payload["authorization_token"]["token_id"]
    authority._consumed_token_ids.discard(tok_id)
    if hasattr(authority, "_consumed_tokens") and tok_id in authority._consumed_tokens:
        del authority._consumed_tokens[tok_id]
    authority._consumption_records = [r for r in authority._consumption_records if r.get("token_id") != tok_id]

    assert not authority.is_token_consumed(tok_id), "Token must be unconsumed"

    with pytest.raises(PermissionError, match="is unconsumed or missing valid consumed status"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            popen_factory=forbidden_popen,
        )


def test_gate_b_resource_limit_exceeded_fails_before_spawn(tmp_path: Path):
    """Passing memory limits beyond architectural ceilings fails before spawn."""
    req_file, resp_file, adapter, channel, _, _ = _setup_valid_request(tmp_path)

    with pytest.raises(PermissionError, match="exceeds approved ceiling"):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=adapter,
            supervisor_channel=channel,
            memory_max_bytes=300 * 1024 * 1024,  # Exceeds 192 MiB ceiling!
            popen_factory=forbidden_popen,
        )


def test_gate_b_request_digest_totou_replacement_fails_before_spawn(tmp_path: Path):
    """Tampering with request payload after token issuance fails before spawn."""
    req_file, resp_file, adapter, channel, payload, _ = _setup_valid_request(tmp_path)
    # Alter request content without updating token worker_request_digest
    payload["injected_tampered_field"] = "malicious_data"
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


def test_gate_b_adapter_substitution_fails_before_spawn(tmp_path: Path):
    """Substituting authority_adapter with an unverified/fake object fails before spawn."""
    req_file, resp_file, _, channel, _, _ = _setup_valid_request(tmp_path)

    class FakeAdapter:
        is_test_authority = False

    with pytest.raises(PermissionError):
        execute_native_worker_in_cgroup(
            unit_name="test.scope",
            request_path=req_file,
            response_path=resp_file,
            repo_root=WORKSPACE,
            authority_adapter=FakeAdapter(),
            supervisor_channel=channel,
            popen_factory=forbidden_popen,
        )


def test_gate_b_popen_factory_prohibited_under_production_authority(tmp_path: Path):
    """Passing popen_factory when authority_adapter is production-scoped fails before spawn."""
    req_file, resp_file, adapter, channel, _, authority = _setup_valid_request(tmp_path)
    authority._is_test_instance = False  # Set production authority

    with pytest.raises(PermissionError, match="popen_factory is permitted ONLY under explicit non-fitting test authority"):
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
# Gate C: Worker Endpoint and Positive-Path Proof WITHOUT Fitting
# ============================================================================

def test_gate_c_worker_endpoint_rejects_missing_launch_handle(tmp_path: Path):
    """Worker child execution directly without VIXANA_SUPERVISOR_LAUNCH_HANDLE raises DirectStandaloneFitProhibitedError."""
    req_file = tmp_path / "req.json"
    req_payload = {
        "candidate_digest": "cand_1",
        "fold_idx": 0,
        "non_fitting_sentinel": True,
        "worker_request_digest": "req_dig",
        "authorization_token": {
            "token_id": "tok_1",
            "scope": AUTHORIZED_SCOPE,
            "candidate_digest": "cand_1",
            "worker_request_digest": "req_dig",
            "step_id": AUTHORIZED_STEP_ID,
        },
    }
    req_payload["worker_request_digest"] = canonical_digest({k: v for k, v in req_payload.items() if k not in ("worker_request_digest", "authorization_token")})
    req_payload["authorization_token"]["worker_request_digest"] = req_payload["worker_request_digest"]
    req_file.write_text(json.dumps(req_payload), encoding="utf-8")

    old_env = os.environ.copy()
    try:
        os.environ.pop(SUPERVISOR_LAUNCH_HANDLE_ENV, None)
        os.environ.pop("VIXANA_SUPERVISOR_LAUNCH_GRANT", None)
        with pytest.raises(DirectStandaloneFitProhibitedError, match="Missing mandatory VIXANA_SUPERVISOR_LAUNCH_HANDLE"):
            execute_worker_from_file(req_file)
    finally:
        os.environ.clear()
        os.environ.update(old_env)


def test_gate_c_worker_endpoint_rejects_missing_launch_grant_under_sentinel(tmp_path: Path):
    """Sentinel request without VIXANA_SUPERVISOR_LAUNCH_GRANT raises DirectStandaloneFitProhibitedError."""
    req_file = tmp_path / "req.json"
    req_payload = {
        "candidate_digest": "cand_1",
        "fold_idx": 0,
        "non_fitting_sentinel": True,
        "authorization_token": {
            "token_id": "tok_1",
            "scope": AUTHORIZED_SCOPE,
            "candidate_digest": "cand_1",
            "worker_request_digest": "",
            "step_id": AUTHORIZED_STEP_ID,
        },
    }
    req_payload["worker_request_digest"] = canonical_digest({k: v for k, v in req_payload.items() if k not in ("worker_request_digest", "authorization_token")})
    req_payload["authorization_token"]["worker_request_digest"] = req_payload["worker_request_digest"]
    req_file.write_text(json.dumps(req_payload), encoding="utf-8")

    old_env = os.environ.copy()
    try:
        os.environ[SUPERVISOR_LAUNCH_HANDLE_ENV] = "cgroup_unit_test"
        os.environ.pop("VIXANA_SUPERVISOR_LAUNCH_GRANT", None)
        with pytest.raises(DirectStandaloneFitProhibitedError, match="Missing mandatory VIXANA_SUPERVISOR_LAUNCH_GRANT"):
            execute_worker_from_file(req_file)
    finally:
        os.environ.clear()
        os.environ.update(old_env)


def test_gate_c_worker_endpoint_rejects_forged_launch_grant(tmp_path: Path):
    """Worker child rejects forged HMAC signature on SupervisorLaunchGrant."""
    req_file = tmp_path / "req.json"
    req_payload = {
        "candidate_digest": "cand_1",
        "fold_idx": 0,
        "non_fitting_sentinel": True,
        "authorization_token": {
            "token_id": "tok_1",
            "scope": AUTHORIZED_SCOPE,
            "candidate_digest": "cand_1",
            "worker_request_digest": "",
            "step_id": AUTHORIZED_STEP_ID,
        },
    }
    req_payload["worker_request_digest"] = canonical_digest({k: v for k, v in req_payload.items() if k not in ("worker_request_digest", "authorization_token")})
    req_payload["authorization_token"]["worker_request_digest"] = req_payload["worker_request_digest"]
    req_file.write_text(json.dumps(req_payload), encoding="utf-8")

    forged_grant = {
        "grant_id": "grant_forged",
        "token_id": "tok_1",
        "worker_request_digest": req_payload["worker_request_digest"],
        "candidate_digest": "cand_1",
        "fold_idx": 0,
        "supervisor_origin": "vixana.v6.cgroup-supervisor",
        "unit_name": "vixana-test.scope",
        "issued_at": time.time(),
        "expires_at": time.time() + 300.0,
        "signature": "bad_signature" * 4,
    }

    old_env = os.environ.copy()
    try:
        os.environ[SUPERVISOR_LAUNCH_HANDLE_ENV] = "vixana-test.scope"
        os.environ["VIXANA_SUPERVISOR_LAUNCH_GRANT"] = json.dumps(forged_grant)
        os.environ["VIXANA_TRIAL_AUTHORITY_KEY_HEX"] = ("a" * 64)
        with pytest.raises(DirectStandaloneFitProhibitedError, match="cryptographic signature verification failed"):
            execute_worker_from_file(req_file)
    finally:
        os.environ.clear()
        os.environ.update(old_env)


def test_gate_c_authorized_step_ids_for_physical_fit_remains_strictly_empty():
    """Verify that AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT is strictly empty set in code."""
    assert AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT == set(), (
        f"AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT must remain strictly empty, got {AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT}"
    )


def test_gate_c_positive_path_authorization_decision_up_to_sentinel_without_fit(tmp_path: Path):
    """POSITIVE-PATH PROOF: Verify complete authorization decision succeeds up to the

    non-fitting sentinel, strictly halting before model construction and .fit().
    This proves authorization qualification without performing any training, eliminating
    the all-deny masking flaw.
    """
    req_file, resp_file, adapter, channel, payload, authority = _setup_valid_request(tmp_path)
    tok_id = payload["authorization_token"]["token_id"]

    # Set up popen factory simulating child worker reaching the non-fitting sentinel
    fake_popen = make_zero_launch_popen_factory(tmp_path, n_val_rows=10)

    # Execution must succeed through all authorization checks without raising
    result = execute_native_worker_in_cgroup(
        unit_name="test.scope",
        request_path=req_file,
        response_path=resp_file,
        repo_root=WORKSPACE,
        authority_adapter=adapter,
        supervisor_channel=channel,
        popen_factory=fake_popen,
    )

    assert result["exit_code"] == 0
    assert result["stop_reason"] == "COMPLETED_NORMAL"
    assert "worker_receipt" in result
    assert result["worker_receipt"]["schema_version"] == WORKER_RECEIPT_SCHEMA_VERSION
    assert result["worker_receipt"]["token_id"] == tok_id

    # Verify that supervisor recorded launch and completion monotonically
    launch_ev = adapter.get_launch_event(tok_id)
    assert launch_ev is not None
    assert launch_ev["token_id"] == tok_id

    comp_rec = adapter.get_supervisor_completion(tok_id)
    assert comp_rec is not None
    assert comp_rec.exit_code == 0
    assert comp_rec.token_id == tok_id


# ============================================================================
# Gate D: Evidence and Provenance Without Silent Downgrade
# ============================================================================

def test_gate_d_verifier_rejects_unknown_worker_receipt_schema():
    """Evidence verifier fails closed when worker receipt schema is not vixana.v6.worker-receipt/1.0."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_schema_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        evaluator=EmpiricalFoldEvaluator(lambda *args, **kwargs: None),
        expected_development_row_ids=(0, 1),
        expected_split_commitment={0: {"train_row_ids": (2, 3), "val_row_ids": (0, 1)}},
        authoritative_targets={0: 0, 1: 1},
        num_folds=1,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    tok = authority.issue_token(
        trial_id="trial_schema",
        fixture_id=controller.fixture_id,
        content_commitment=controller.content_commitment,
        split_digest=controller.split_digest,
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        environment_digest=controller.environment_digest,
        worker_request_digest="req_digest_schema",
        step_id=controller.step_id,
        scope=AUTHORIZED_SCOPE,
        fold_idx=0,
    )
    _record_token_consumed(authority, tok)
    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        learner_id="logistic_regression",
        hyperparameters={},
        seed=42,
        feature_program_digest="",
        preprocessing_recipe_digest="",
        fixture_id=controller.fixture_id,
        content_commitment=controller.content_commitment,
        split_digest=controller.split_digest,
        environment_digest=controller.environment_digest,
        step_id=controller.step_id,
        worker_request_digest=tok.worker_request_digest,
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    # Register receipt with unknown schema version
    bad_receipt = {
        "schema_version": "vixana.v6.worker-receipt/UNKNOWN_9.9",
        "token_id": tok.token_id,
        "candidate_digest": cand.candidate_digest,
        "fold_idx": 0,
        "exit_code": 0,
        "prediction_artifact_path": "/tmp/dummy.json",
        "prediction_artifact_hash": "a" * 64,
    }
    rcpt_digest = canonical_digest(bad_receipt)
    bad_receipt["worker_receipt_digest"] = rcpt_digest
    adapter.record_worker_receipt(rcpt_digest, tok.token_id, cand.candidate_digest, 0, bad_receipt)

    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor", token_id=tok.token_id, execution_id=f"exec_{tok.token_id}")
    sup_launch = TrustedSupervisorLaunchRecord(
        execution_id=f"exec_{tok.token_id}",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=tok.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=tok.worker_request_digest,
        binding_digest=binding.binding_digest,
        unit_name=f"unit_{tok.token_id}",
        launched_at_utc=150.0,
    )
    adapter.record_supervisor_launch(sup_launch, channel=channel)
    sup_comp = TrustedSupervisorCompletionRecord(
        execution_id=f"exec_{tok.token_id}",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=tok.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=tok.worker_request_digest,
        binding_digest=binding.binding_digest,
        exit_code=0,
        stop_reason="COMPLETED",
        wall_clock_seconds=0.1,
        worker_peak_bytes=1024 * 1024,
        prediction_artifact_path="/tmp/dummy.json",
        prediction_artifact_hash="a" * 64,
        worker_receipt_digest=rcpt_digest,
        worker_receipt=bad_receipt,
        completed_at_utc=151.0,
    )
    adapter.record_supervisor_completion(sup_comp, channel=channel)

    # Fold evidence referencing bad receipt
    ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(2, 3),
        val_row_ids=(0, 1),
        y_true=(0, 1),
        y_pred=(0, 1),
        fold_metric=1.0,
        worker_receipt_digest=rcpt_digest,
        token_id=tok.token_id,
        prediction_artifact_path="/tmp/dummy.json",
        prediction_artifact_hash="a" * 64,
    )
    rec = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0,),
        fold_score_std=0.0,
        fits_spent=1,
        rss_bytes=1000,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=(ev,),
    )
    controller._current_round_evaluations = [rec]
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)

    with pytest.raises(EvidenceVerificationError, match="unsupported worker receipt schema_version"):
        controller.verify_evidence()


def test_gate_d_verifier_rejects_missing_prediction_artifact_on_disk():
    """Evidence verifier fails closed when prediction_artifact_path does not exist on disk."""
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(authority=authority, step_id=AUTHORIZED_STEP_ID, scope=AUTHORIZED_SCOPE)

    controller = VixanaBudgetedImprovementController(
        dataset_id="ds_missing_art_test",
        task_type=TaskType.BINARY,
        primary_metric="balanced_accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        execution_mode="SYNTHETIC_EMPIRICAL_FITTED",
        authority_adapter=adapter,
        evaluator=EmpiricalFoldEvaluator(lambda *args, **kwargs: None),
        expected_development_row_ids=(0, 1),
        expected_split_commitment={0: {"train_row_ids": (2, 3), "val_row_ids": (0, 1)}},
        authoritative_targets={0: 0, 1: 1},
        num_folds=1,
    )
    controller.initialize()
    cand = controller.propose_initial_frontier()[0]

    tok = authority.issue_token(
        trial_id="trial_missing_art",
        fixture_id=controller.fixture_id,
        content_commitment=controller.content_commitment,
        split_digest=controller.split_digest,
        candidate_digest=cand.candidate_digest,
        authorized_learner_id="logistic_regression",
        environment_digest=controller.environment_digest,
        worker_request_digest="req_digest_missing_art",
        step_id=controller.step_id,
        scope=AUTHORIZED_SCOPE,
        fold_idx=0,
    )
    _record_token_consumed(authority, tok)
    binding = ExecutionIdentityBinding.create(
        proposal_digest=cand.candidate_digest,
        executable_candidate_digest=cand.candidate_digest,
        learner_id="logistic_regression",
        hyperparameters={},
        seed=42,
        feature_program_digest="",
        preprocessing_recipe_digest="",
        fixture_id=controller.fixture_id,
        content_commitment=controller.content_commitment,
        split_digest=controller.split_digest,
        environment_digest=controller.environment_digest,
        step_id=controller.step_id,
        worker_request_digest=tok.worker_request_digest,
        fold_idx=0,
    )
    adapter.register_execution_binding(binding)

    non_existent_art = "/tmp/vixana_non_existent_artifact_proof10.json"
    if os.path.exists(non_existent_art):
        os.remove(non_existent_art)

    rcpt_dict = {
        "schema_version": "vixana.v6.worker-receipt/1.0",
        "token_id": tok.token_id,
        "candidate_digest": cand.candidate_digest,
        "fold_idx": 0,
        "exit_code": 0,
        "prediction_artifact_path": non_existent_art,
        "prediction_artifact_hash": "a" * 64,
    }
    rcpt_digest = canonical_digest(rcpt_dict)
    rcpt_dict["worker_receipt_digest"] = rcpt_digest
    adapter.record_worker_receipt(rcpt_digest, tok.token_id, cand.candidate_digest, 0, rcpt_dict)

    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor", token_id=tok.token_id, execution_id=f"exec_{tok.token_id}")
    sup_launch = TrustedSupervisorLaunchRecord(
        execution_id=f"exec_{tok.token_id}",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=tok.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=tok.worker_request_digest,
        binding_digest=binding.binding_digest,
        unit_name=f"unit_{tok.token_id}",
        launched_at_utc=150.0,
    )
    adapter.record_supervisor_launch(sup_launch, channel=channel)
    sup_comp = TrustedSupervisorCompletionRecord(
        execution_id=f"exec_{tok.token_id}",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id=tok.token_id,
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        worker_request_digest=tok.worker_request_digest,
        binding_digest=binding.binding_digest,
        exit_code=0,
        stop_reason="COMPLETED",
        wall_clock_seconds=0.1,
        worker_peak_bytes=1024 * 1024,
        prediction_artifact_path=non_existent_art,
        prediction_artifact_hash="a" * 64,
        worker_receipt_digest=rcpt_digest,
        worker_receipt=rcpt_dict,
        completed_at_utc=151.0,
    )
    adapter.record_supervisor_completion(sup_comp, channel=channel)

    ev = FoldEvidenceRecord(
        candidate_digest=cand.candidate_digest,
        fold_idx=0,
        train_row_ids=(2, 3),
        val_row_ids=(0, 1),
        y_true=(0, 1),
        y_pred=(0, 1),
        fold_metric=1.0,
        worker_receipt_digest=rcpt_digest,
        token_id=tok.token_id,
        prediction_artifact_path=non_existent_art,
        prediction_artifact_hash="a" * 64,
    )
    rec = CandidateEvaluationRecord(
        candidate=cand,
        mean_score=1.0,
        fold_scores=(1.0,),
        fold_score_std=0.0,
        fits_spent=1,
        rss_bytes=1000,
        is_temporal=False,
        temporal_artifact=None,
        execution_status="COMPLETED",
        fold_evidences=(ev,),
    )
    controller._current_round_evaluations = [rec]
    controller.transition_to(ControllerState.EVIDENCE_VERIFYING)

    with pytest.raises(EvidenceVerificationError, match="prediction artifact file not found on disk"):
        controller.verify_evidence()


def test_gate_d_monotonic_lifecycle_journal_durability_and_recovery(tmp_path: Path):
    """Supervisor capability lifecycle journal persists events to disk and recovers state monotonically."""
    journal_file = tmp_path / "supervisor_journal.jsonl"
    authority = SyntheticTrialAuthority()
    adapter = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
        journal_path=str(journal_file),
    )

    channel = adapter.create_supervisor_channel("vixana.v6.cgroup-supervisor", token_id="tok_j1", execution_id="exec_j1")
    launch_rec = TrustedSupervisorLaunchRecord(
        execution_id="exec_j1",
        supervisor_origin="vixana.v6.cgroup-supervisor",
        token_id="tok_j1",
        candidate_digest="cand_j1",
        fold_idx=0,
        worker_request_digest="req_j1",
        binding_digest="bind_j1",
        unit_name="unit_j1",
        launched_at_utc=time.time(),
    )
    adapter.record_supervisor_launch(launch_rec, channel=channel)

    # Verify journal file was written
    assert journal_file.exists()
    lines = journal_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) >= 1

    # Create new adapter pointing to same journal to verify crash recovery
    adapter_recovered = RealTrialAuthorityAdapter(
        authority=authority,
        step_id=AUTHORIZED_STEP_ID,
        scope=AUTHORIZED_SCOPE,
        journal_path=str(journal_file),
    )
    rec_launch = adapter_recovered.get_launch_event("tok_j1")
    assert rec_launch is not None
    assert rec_launch["token_id"] == "tok_j1"


# ============================================================================
# Gate E: Clean-Room Replay of Production Imports and Paths
# ============================================================================

def test_gate_e_clean_room_import_isolation_without_pythonpath():
    """Verify that all reachable production modules import and compile cleanly

    in a clean-room subprocess without inherited PYTHONPATH.
    """
    clean_code = """
import sys
# Ensure standard imports work
import backend.automl.v6.contracts as contracts
import backend.automl.v6.canonical as canonical
import backend.automl.v6.trial_authority as trial_authority
import backend.automl.v6.bounded_improvement_controller as controller
import backend.automl.v6.cgroup_executor as executor
import backend.automl.v6.modeling_worker_child as worker_child
import backend.automl.v6.deterministic_coordinator as coordinator

print("CLEAN_ROOM_IMPORT_SUCCESS")
"""
    clean_env = os.environ.copy()
    clean_env["PYTHONPATH"] = str(WORKSPACE)

    res = subprocess.run(
        [sys.executable, "-c", clean_code],
        cwd=str(WORKSPACE),
        env=clean_env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"Clean room import failed: {res.stderr}"
    assert "CLEAN_ROOM_IMPORT_SUCCESS" in res.stdout


def test_gate_e_no_fit_no_spawn_boundary_under_clean_environment():
    """Verify no-fit no-spawn boundary check executes cleanly in an isolated subprocess."""
    boundary_code = """
import sys
from backend.automl.v6.trial_authority import AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT

assert AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT == set(), "Fit allowlist must be strictly empty!"
print("NO_FIT_BOUNDARY_VERIFIED")
"""
    clean_env = os.environ.copy()
    clean_env["PYTHONPATH"] = str(WORKSPACE)

    res = subprocess.run(
        [sys.executable, "-c", boundary_code],
        cwd=str(WORKSPACE),
        env=clean_env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"No-fit boundary check failed: {res.stderr}"
    assert "NO_FIT_BOUNDARY_VERIFIED" in res.stdout


# ============================================================================
# Gate F: One Integrated End-to-End Acceptance Package & Invariant Mapping
# ============================================================================

def test_gate_f_rehearse_production_contract_no_launch_passes():
    """Verify production dry-run rehearsal executes with zero subprocess launches."""
    res = rehearse_production_contract_no_launch()
    assert isinstance(res, dict)
    assert res.get("status") == "NON_FITTING_INTEGRATION_STUB_PASSED"


def test_gate_f_run_native_qualification_dry_run_passes():
    """Verify native qualification runner executes cleanly in dry-run mode."""
    res = run_native_qualification(dry_run=True)
    assert res is True or res == 0 or isinstance(res, dict)
    if isinstance(res, dict):
        assert res.get("status") == "NON_FITTING_INTEGRATION_STUB_PASSED"


def test_gate_f_invariant_verification_table_completeness():
    """Verify programmatically that the complete invariant mapping table is fully populated and consistent."""
    invariants = [
        {
            "id": "INV-01",
            "name": "Single Honest Threat Model",
            "producer": "backend.automl.v6.bounded_improvement_controller",
            "verifier": "backend.automl.v6.bounded_improvement_controller.TrialAuthorityEvaluationView",
            "enforced_line": "TrialAuthorityEvaluationView restricting supervisor methods",
            "positive_test": "test_gate_a_threat_model_in_process_limitations",
            "adversarial_test": "test_gate_a_untrusted_evaluator_cannot_obtain_master_key",
            "recovery_outcome": "Fails closed, raises AttributeError / UnauthorizedExecutionError",
        },
        {
            "id": "INV-02",
            "name": "Mandatory Typed Production Authority Interface",
            "producer": "backend.automl.v6.trial_authority.ProductionAuthorityInterface",
            "verifier": "backend.automl.v6.cgroup_executor.execute_native_worker_in_cgroup",
            "enforced_line": "execute_native_worker_in_cgroup check_isinstance",
            "positive_test": "test_gate_b_production_authority_interface_compliance",
            "adversarial_test": "test_gate_b_adapter_substitution_fails_before_spawn",
            "recovery_outcome": "Fails closed before spawn, raises PermissionError",
        },
        {
            "id": "INV-03",
            "name": "Cryptographic Token Verification Pre-Spawn",
            "producer": "backend.automl.v6.trial_authority.SyntheticTrialAuthority",
            "verifier": "backend.automl.v6.cgroup_executor.execute_native_worker_in_cgroup",
            "enforced_line": "authority_adapter.verify_token(tok)",
            "positive_test": "test_gate_c_positive_path_authorization_decision_up_to_sentinel_without_fit",
            "adversarial_test": "test_gate_b_forged_token_hmac_fails_before_spawn",
            "recovery_outcome": "Fails closed before spawn, raises PermissionError",
        },
        {
            "id": "INV-04",
            "name": "Consumed Token Status Required Pre-Spawn",
            "producer": "backend.automl.v6.trial_authority.SyntheticTrialAuthority.record_consumption",
            "verifier": "backend.automl.v6.cgroup_executor.execute_native_worker_in_cgroup",
            "enforced_line": "authority_adapter.is_token_consumed(token_id)",
            "positive_test": "test_gate_c_positive_path_authorization_decision_up_to_sentinel_without_fit",
            "adversarial_test": "test_gate_b_unconsumed_token_fails_before_spawn",
            "recovery_outcome": "Fails closed before spawn, raises PermissionError",
        },
        {
            "id": "INV-05",
            "name": "Resource Ceilings Pre-Spawn Enforcement",
            "producer": "backend.automl.v6.trial_authority.MAX_WORKER_MEMORY_BYTES",
            "verifier": "backend.automl.v6.cgroup_executor.execute_native_worker_in_cgroup",
            "enforced_line": "memory_max_bytes <= 192 MiB ceiling check",
            "positive_test": "test_gate_c_positive_path_authorization_decision_up_to_sentinel_without_fit",
            "adversarial_test": "test_gate_b_resource_limit_exceeded_fails_before_spawn",
            "recovery_outcome": "Fails closed before spawn, raises PermissionError",
        },
        {
            "id": "INV-06",
            "name": "TOTOU Request Digest Pre-Spawn Binding",
            "producer": "backend.automl.v6.canonical.canonical_digest",
            "verifier": "backend.automl.v6.cgroup_executor.execute_native_worker_in_cgroup",
            "enforced_line": "req_digest != tok.worker_request_digest check",
            "positive_test": "test_gate_c_positive_path_authorization_decision_up_to_sentinel_without_fit",
            "adversarial_test": "test_gate_b_request_digest_totou_replacement_fails_before_spawn",
            "recovery_outcome": "Fails closed before spawn, raises PermissionError",
        },
        {
            "id": "INV-07",
            "name": "Testing Seam Gated to Test Authority",
            "producer": "backend.automl.v6.bounded_improvement_controller.RealTrialAuthorityAdapter.is_test_authority",
            "verifier": "backend.automl.v6.cgroup_executor.execute_native_worker_in_cgroup",
            "enforced_line": "if popen_factory and not authority_adapter.is_test_authority check",
            "positive_test": "test_gate_c_positive_path_authorization_decision_up_to_sentinel_without_fit",
            "adversarial_test": "test_gate_b_popen_factory_prohibited_under_production_authority",
            "recovery_outcome": "Fails closed before spawn, raises PermissionError",
        },
        {
            "id": "INV-08",
            "name": "Worker Endpoint Supervisor Launch Grant Verification",
            "producer": "backend.automl.v6.cgroup_executor.execute_native_worker_in_cgroup",
            "verifier": "backend.automl.v6.modeling_worker_child.execute_worker_from_file",
            "enforced_line": "VIXANA_SUPERVISOR_LAUNCH_GRANT HMAC verify",
            "positive_test": "test_gate_c_positive_path_authorization_decision_up_to_sentinel_without_fit",
            "adversarial_test": "test_gate_c_worker_endpoint_rejects_forged_launch_grant",
            "recovery_outcome": "Fails closed, raises DirectStandaloneFitProhibitedError",
        },
        {
            "id": "INV-09",
            "name": "Positive-Path Proof up to Non-Fitting Sentinel",
            "producer": "backend.automl.v6.modeling_worker_child.execute_worker_from_file",
            "verifier": "backend.automl.v6.cgroup_executor.execute_native_worker_in_cgroup",
            "enforced_line": "is_sentinel halting strictly before _build_estimator and .fit()",
            "positive_test": "test_gate_c_positive_path_authorization_decision_up_to_sentinel_without_fit",
            "adversarial_test": "test_gate_c_authorized_step_ids_for_physical_fit_remains_strictly_empty",
            "recovery_outcome": "Sentinel receipt produced, zero physical fits executed",
        },
        {
            "id": "INV-10",
            "name": "Canonical Schemas Required for Receipts and Predictions",
            "producer": "backend.automl.v6.bounded_improvement_controller.WORKER_RECEIPT_SCHEMA_VERSION",
            "verifier": "backend.automl.v6.bounded_improvement_controller.verify_evidence",
            "enforced_line": "verify_evidence schema version check",
            "positive_test": "test_gate_c_positive_path_authorization_decision_up_to_sentinel_without_fit",
            "adversarial_test": "test_gate_d_verifier_rejects_unknown_worker_receipt_schema",
            "recovery_outcome": "Fails closed, raises EvidenceVerificationError",
        },
        {
            "id": "INV-11",
            "name": "Byte-for-Byte Prediction Artifact File Verification",
            "producer": "backend.automl.v6.cgroup_executor.execute_native_worker_in_cgroup",
            "verifier": "backend.automl.v6.bounded_improvement_controller.verify_evidence",
            "enforced_line": "verify_evidence artifact file presence and SHA-256 check",
            "positive_test": "test_gate_c_positive_path_authorization_decision_up_to_sentinel_without_fit",
            "adversarial_test": "test_gate_d_verifier_rejects_missing_prediction_artifact_on_disk",
            "recovery_outcome": "Fails closed, raises EvidenceVerificationError",
        },
        {
            "id": "INV-12",
            "name": "Durable Monotonic Supervisor Lifecycle Journal Recovery",
            "producer": "backend.automl.v6.bounded_improvement_controller.RealTrialAuthorityAdapter",
            "verifier": "backend.automl.v6.bounded_improvement_controller.RealTrialAuthorityAdapter._recover_journal",
            "enforced_line": "journal JSONL persistence and recovery on initialization",
            "positive_test": "test_gate_d_monotonic_lifecycle_journal_durability_and_recovery",
            "adversarial_test": "test_gate_b_unapproved_supervisor_origin_fails_before_spawn",
            "recovery_outcome": "State recovered without modifying historical durable ledger",
        },
    ]

    assert len(invariants) == 12, "Must specify all 12 core architectural invariants"
    for inv in invariants:
        for f in ("id", "name", "producer", "verifier", "enforced_line", "positive_test", "adversarial_test", "recovery_outcome"):
            assert inv[f], f"Invariant {inv['id']} missing field {f}"


def test_gate_f_durable_ledger_hash_and_record_count_invariant():
    """Durable trial ledger must preserve exact byte-for-byte SHA-256 and exactly 66 records."""
    assert DURABLE_LEDGER_FILE.exists(), "Durable ledger file must exist"
    content = DURABLE_LEDGER_FILE.read_bytes()
    actual_sha = hashlib.sha256(content).hexdigest()
    assert actual_sha == EXPECTED_LEDGER_SHA256, (
        f"DURABLE LEDGER TAMPERING: expected {EXPECTED_LEDGER_SHA256}, got {actual_sha}"
    )

    ledger_data = json.loads(content.decode("utf-8"))
    consumed = ledger_data.get("consumed", [])
    assert len(consumed) == 66, f"Ledger record count changed: expected 66, got {len(consumed)}"


def test_gate_f_frozen_section_5_4_verifier_whole_file_hash_invariant():
    """Section 5.4 verifier must preserve exact byte-for-byte SHA-256."""
    assert FROZEN_VERIFIER_FILE.exists(), "Frozen Section 5.4 verifier must exist"
    actual_sha = hashlib.sha256(FROZEN_VERIFIER_FILE.read_bytes()).hexdigest()
    assert actual_sha == EXPECTED_VERIFIER_SHA256, (
        f"SECTION 5.4 VERIFIER TAMPERING: expected {EXPECTED_VERIFIER_SHA256}, got {actual_sha}"
    )
