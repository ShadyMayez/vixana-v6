"""Tests for Gate 6 S17A Tier C Execution Readiness Preparation.

Verifies:
1. Exact closed-form upper bounds and non-authorizing workload plan invariants.
2. Execution graph audit identifying missing orchestration bridges.
3. Resource envelope audit identifying time budget blocker and CPU/concurrency policy.
4. Static memory preflight feasibility across all 65 tasks in Roster V2.
5. Authority/custody wiring dry-run on task 15 with zero side effects.
6. Strictly non-treatment Ollama runtime-identity probe with ExecutionGuard enforcement.
7. Environment audit verifying deterministic execution environment.
8. Authoritative readiness evaluation with MULTIPLE_EXECUTION_READINESS_BLOCKERS.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch
import urllib.error
import pytest

from backend.automl.v6.agent_transport import (
    EXECUTION_AFFECTING_ENV_VARS,
    ModelRuntimeIdentity,
    RuntimeResolutionStatus,
    audit_model_runtime_environment,
    probe_local_ollama_runtime_identity,
)
from backend.automl.v6.authorization import (
    AuthorizationRefused,
    ExecutionAuthorization,
    ExecutionGuard,
    WorkloadKind,
)
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate6_tier_c import (
    TierCExecutionWorkloadPlan,
    audit_tier_c_execution_graph,
    audit_tier_c_resource_envelope,
    audit_tier_c_task_resource_preflight,
    dry_run_authority_custody_wiring,
    evaluate_tier_c_readiness,
    get_tier_c_confirmatory_design_v2,
    get_tier_c_execution_workload_plan,
    get_tier_c_roster_v2,
)


# ============================================================================
# Section 1: Non-Authorizing Tier C Execution Workload Plan & Closed-Form Bounds
# ============================================================================

def test_tier_c_execution_workload_plan_closed_form_bounds():
    """Derives exact closed-form physical bounds and asserts non-authorizing status."""
    design = get_tier_c_confirmatory_design_v2()
    roster = get_tier_c_roster_v2()
    plan = get_tier_c_execution_workload_plan(design=design, roster=roster)

    # Invariants
    assert plan.plan_id == "TIER_C_N65_EXECUTION_WORKLOAD_PLAN_V1"
    assert plan.design_digest == design.digest
    assert plan.roster_digest == roster.digest
    assert plan.task_count == 65
    assert plan.target_evaluated_k == 8

    # Non-authorizing guarantees
    assert plan.is_authorizing is False
    assert plan.workload_authorization_digest is None
    assert plan.execution_commitment_digest is None

    # Closed-form per-task bounds
    assert plan.arm1_fits_per_task == 1
    assert plan.arm2_search_fits_per_task == 8
    assert plan.arm2_refits_per_task == 1
    assert plan.arm2_total_fits_per_task == 9
    assert plan.arm3_search_fits_per_task == 8
    assert plan.arm3_refits_per_task == 1
    assert plan.arm3_total_fits_per_task == 9
    assert plan.total_fits_per_task == 19
    assert plan.arm2_evaluations_per_task == 9
    assert plan.arm3_evaluations_per_task == 9
    assert plan.total_evaluations_per_task == 18
    assert plan.model_requests_per_task == 6
    assert plan.repair_calls_per_task == 2
    assert plan.predictions_per_task == 19

    # Closed-form N=65 batch bounds
    assert plan.total_fits_n65 == 19 * 65  # 1235
    assert plan.total_evaluations_n65 == 18 * 65  # 1170
    assert plan.total_model_requests_n65 == 6 * 65  # 390
    assert plan.total_repair_calls_n65 == 2 * 65  # 130
    assert plan.total_predictions_n65 == 19 * 65  # 1235

    # Retries and physical envelope
    assert plan.worker_launch_retries_per_task == 1
    assert plan.learner_fit_retries_per_fit == 1
    assert plan.http_retries_per_request == 2
    assert plan.schema_repair_retries_per_task == 2
    assert plan.storage_retries_per_write == 0
    assert plan.max_concurrent_workers == 1
    assert plan.max_memory_per_worker_gib == 8.0

    # Policy statuses
    assert plan.model_runtime_policy_status == "TIER_C_MODEL_IDENTITY_POLICY_REQUIRED"
    assert plan.inference_seed_policy_status == "INFERENCE_SEED_POLICY_REQUIRED"
    assert plan.time_envelope_policy_status == "TIER_C_TIME_BUDGET_POLICY_REQUIRED"
    assert plan.execution_graph_status == "EXECUTION_GRAPH_MISSING_BRIDGE"
    assert plan.fit_multiplier_status == "FEATURE_PROGRAM_PHYSICAL_FIT_MULTIPLIER_NOT_FROZEN"
    assert plan.readiness_classification == "MULTIPLE_EXECUTION_READINESS_BLOCKERS"


def test_tier_c_execution_workload_plan_rejects_authorizing():
    """Verifies that TierCExecutionWorkloadPlan strictly forbids is_authorizing=True."""
    design = get_tier_c_confirmatory_design_v2()
    roster = get_tier_c_roster_v2()

    with pytest.raises(ValueError, match="must NEVER be authorizing"):
        TierCExecutionWorkloadPlan(
            design_digest=design.digest,
            roster_digest=roster.digest,
            is_authorizing=True,
        )

    with pytest.raises(ValueError, match="workload_authorization_digest must be None"):
        TierCExecutionWorkloadPlan(
            design_digest=design.digest,
            roster_digest=roster.digest,
            workload_authorization_digest="a" * 64,
        )

    with pytest.raises(ValueError, match="execution_commitment_digest must be None"):
        TierCExecutionWorkloadPlan(
            design_digest=design.digest,
            roster_digest=roster.digest,
            execution_commitment_digest="b" * 64,
        )


def test_tier_c_execution_workload_plan_digest_deterministic():
    """Plan digest is reproducible, deterministic, and 64-char hex."""
    plan1 = get_tier_c_execution_workload_plan()
    plan2 = get_tier_c_execution_workload_plan()
    assert len(plan1.digest) == 64
    assert plan1.digest == plan2.digest
    assert isinstance(plan1.to_dict(), dict)


# ============================================================================
# Section 2: Execution Graph Audit
# ============================================================================

def test_audit_tier_c_execution_graph():
    """Audits Tier C execution graph and identifies missing bridges and unfrozen multipliers."""
    audit = audit_tier_c_execution_graph()
    assert audit["status"] == "EXECUTION_GRAPH_MISSING_BRIDGE"
    assert audit["arm1_execution_path"] == "UNWIRED_MISSING_BRIDGE"
    assert audit["arm2_execution_path"] == "UNWIRED_MISSING_BRIDGE"
    assert audit["arm3_execution_path"] == "UNWIRED_MISSING_BRIDGE"
    assert audit["scoring_evidence_path"] == "UNWIRED_MISSING_BRIDGE"
    assert "TierCTaskOrchestrator" in audit["missing_components"]
    assert "TierCArm1Runner" in audit["missing_components"]
    assert "TierCArm2Runner" in audit["missing_components"]
    assert "TierCArm3Runner" in audit["missing_components"]
    assert "TierCLockedRefitBridge" in audit["missing_components"]
    assert audit["fit_multiplier_frozen"] is False
    assert audit["fit_multiplier_blocker"] == "FEATURE_PROGRAM_PHYSICAL_FIT_MULTIPLIER_NOT_FROZEN"


# ============================================================================
# Section 3: Resource Envelope Audit
# ============================================================================

def test_audit_tier_c_resource_envelope():
    """Audits CPU, concurrency, memory, and time envelopes, identifying time budget blocker."""
    envelope = audit_tier_c_resource_envelope()
    assert envelope["status"] == "TIER_C_TIME_BUDGET_POLICY_REQUIRED"
    assert envelope["cpu_count_pinned"] == 4
    assert envelope["thread_controls"]["OMP_NUM_THREADS"] == "1"
    assert envelope["thread_controls"]["MKL_NUM_THREADS"] == "1"
    assert envelope["concurrency_policy"]["max_concurrent_workers"] == 1
    assert envelope["concurrency_policy"]["worker_execution_mode"] == "STRICTLY_SEQUENTIAL"
    assert envelope["memory_envelope"]["per_worker_limit_gib"] == 8.0
    assert envelope["memory_envelope"]["procfs_watchdog_enabled"] is True
    assert envelope["memory_envelope"]["cgroups_enforced"] is False
    assert envelope["time_envelope"]["is_frozen"] is False
    assert envelope["time_envelope"]["blocker"] == "TIER_C_TIME_BUDGET_POLICY_REQUIRED"


# ============================================================================
# Section 4: Task Resource Preflight Feasibility
# ============================================================================

def test_audit_tier_c_task_resource_preflight():
    """Audits all 65 tasks in Roster V2 for memory envelope compliance."""
    preflight = audit_tier_c_task_resource_preflight()
    assert preflight["total_tasks"] == 65
    assert preflight["clear_tasks_count"] == 40
    assert preflight["review_tasks_count"] == 25
    assert preflight["blocked_tasks_count"] == 0
    assert preflight["any_tasks_blocked"] is False
    assert preflight["max_memory_worker_limit_gib"] == 8.0
    # Largest dense matrix tasks: 168337 / 168338 (~655.67 MiB)
    assert preflight["max_dense_matrix_mb"] > 600.0
    assert preflight["max_dense_matrix_mb"] < 700.0
    assert preflight["max_dense_task_id"] in (168337, 168338)


# ============================================================================
# Section 5: Authority / Custody Wiring Dry-Run (Task 15)
# ============================================================================

def test_dry_run_authority_custody_wiring_task_15():
    """Dry-runs task 15 custody wiring without any side effects."""
    result = dry_run_authority_custody_wiring(task_id=15)
    assert result["task_id"] == 15
    assert result["dry_run_passed"] is True
    assert result["status"] == "DRY_RUN_WIRING_VERIFIED_ZERO_SIDE_EFFECTS"

    # Verify digests
    assert result["snapshot_digest"] == "08390c743d3ab74c72866a7ded2af3fceefb63cc76b10c2077e6f7d482c7fad4"
    assert result["task_manifest_digest"] == "df3d1984e74ecf68ef331e3d5fd7a595337987523203ee251f10fa7e39253c0a"
    assert result["role_assignment_digest"] == "dd9c6d5908e3a201c974cebc6a6b231a236cceb99e4330e5f58edaebb961f3ee"
    assert result["split_manifest_digest"] == "8f4c23f094b6b3873dd0fde604b5d9bb09d95dda739bc179dfd5c80127aaa577"

    # Verify partition counts
    assert result["outer_train_row_count"] == 629
    assert result["outer_evaluation_row_count"] == 70
    assert result["inner_fit_row_count"] == 504
    assert result["inner_search_validation_row_count"] == 125
    assert result["inner_fit_row_count"] + result["inner_search_validation_row_count"] == result["outer_train_row_count"]

    # Verify ZERO physical side effects
    side_effects = result["side_effects"]
    assert side_effects["learner_fits_executed"] == 0
    assert side_effects["feature_programs_evaluated"] == 0
    assert side_effects["model_requests_sent"] == 0
    assert side_effects["predictions_generated"] == 0
    assert side_effects["evidence_records_emitted"] == 0


def test_dry_run_authority_custody_wiring_missing_dir():
    """Fails cleanly when custody directory is not found."""
    with pytest.raises(FileNotFoundError, match="Custody manifests directory not found"):
        dry_run_authority_custody_wiring(task_id=999999)


# ============================================================================
# Section 6: Authoritative Readiness Evaluation
# ============================================================================

def test_evaluate_tier_c_readiness():
    """Verifies readiness evaluation reports MULTIPLE_EXECUTION_READINESS_BLOCKERS."""
    readiness = evaluate_tier_c_readiness()
    assert readiness["readiness_classification"] == "MULTIPLE_EXECUTION_READINESS_BLOCKERS"
    assert readiness["step_status"] == "BLOCKED"
    assert readiness["stop_marker"] == "BLOCKED_NEEDS_REVIEW"
    assert readiness["is_execution_authorized"] is False
    assert readiness["blockers_count"] == 5

    codes = [b["code"] for b in readiness["blockers"]]
    assert "EXECUTION_GRAPH_MISSING_BRIDGE" in codes
    assert "FEATURE_PROGRAM_PHYSICAL_FIT_MULTIPLIER_NOT_FROZEN" in codes
    assert "TIER_C_MODEL_IDENTITY_POLICY_REQUIRED" in codes
    assert "INFERENCE_SEED_POLICY_REQUIRED" in codes
    assert "TIER_C_TIME_BUDGET_POLICY_REQUIRED" in codes


# ============================================================================
# Section 7: Live Ollama Non-Treatment Probe & Gate Enforcement
# ============================================================================

def test_probe_local_ollama_runtime_identity_gate_enforcement():
    """Verifies ExecutionGuard refuses probe without LIVE_OLLAMA authorization."""
    guard = ExecutionGuard()
    # No authorization provided
    with pytest.raises(AuthorizationRefused) as exc_info:
        probe_local_ollama_runtime_identity(
            model_name="qwen3:4b-q4_K_M",
            authorization=None,
            guard=guard,
        )
    assert "LIVE_OLLAMA" in str(exc_info.value)
    assert "no authorization supplied" in str(exc_info.value)


def test_probe_local_ollama_runtime_identity_mock_bounded_requests():
    """Verifies probe issues <= 3 HTTP requests, transmits no dataset context, and pulls no models."""
    guard = ExecutionGuard()
    run_id = "run_test_probe"
    probe_scope_digest = canonical_digest({
        "probe_type": "RUNTIME_IDENTITY_PROBE_ONLY",
        "model_name": "qwen3:4b-q4_K_M",
        "requested_num_ctx": 8192,
        "seed": 20260922,
    })
    auth = ExecutionAuthorization(
        authorization_id="auth_v6_test_probe",
        declared_run_id=run_id,
        issuer="test_user",
        scope_digest=probe_scope_digest,
        allowed_workloads=(WorkloadKind.LIVE_OLLAMA,),
        user_authorized=True,
        evidence_ref="test-probe-evidence",
    )

    mock_version_response = MagicMock()
    mock_version_response.read.return_value = json.dumps({"version": "0.24.0"}).encode("utf-8")
    mock_version_response.__enter__.return_value = mock_version_response

    mock_show_response = MagicMock()
    mock_show_data = {
        "digest": "a" * 64,
        "details": {"quantization_level": "Q4_K_M"},
        "model_info": {
            "general.architecture": "qwen2",
            "tokenizer.ggml.model": "gpt2",
            "tokenizer.ggml.pre": "qwen2",
        },
    }
    mock_show_response.read.return_value = json.dumps(mock_show_data).encode("utf-8")
    mock_show_response.__enter__.return_value = mock_show_response

    mock_gen_response = MagicMock()
    mock_gen_response.read.return_value = json.dumps({"done": True, "response": "1"}).encode("utf-8")
    mock_gen_response.__enter__.return_value = mock_gen_response

    responses = [mock_version_response, mock_show_response, mock_gen_response]

    with patch("urllib.request.urlopen", side_effect=responses) as mock_urlopen:
        identity, telemetry = probe_local_ollama_runtime_identity(
            model_name="qwen3:4b-q4_K_M",
            authorization=auth,
            run_id=run_id,
            guard=guard,
            perform_generation_probe=True,
        )

        assert mock_urlopen.call_count == 3
        assert telemetry["total_requests"] == 3
        assert telemetry["server_version_requests"] == 1
        assert telemetry["model_metadata_requests"] == 1
        assert telemetry["generation_requests"] == 1
        assert telemetry["dataset_context_sent"] is False
        assert telemetry["feature_program_requested"] is False
        assert telemetry["models_downloaded"] == 0
        assert identity.model_name == "qwen3:4b-q4_K_M"
        assert identity.model_digest == "a" * 64
        assert identity.server_runtime_identity == "ollama_0.24.0"
        assert identity.resolution_status == RuntimeResolutionStatus.RESOLVED


def test_probe_local_ollama_runtime_identity_model_not_found():
    """Verifies that a 404 from Ollama raises MODEL_ARTIFACT_NOT_LOCALLY_AVAILABLE."""
    guard = ExecutionGuard()
    run_id = "run_test_probe_404"
    probe_scope_digest = canonical_digest({
        "probe_type": "RUNTIME_IDENTITY_PROBE_ONLY",
        "model_name": "non_existent_model:latest",
        "requested_num_ctx": 8192,
        "seed": 20260922,
    })
    auth = ExecutionAuthorization(
        authorization_id="auth_v6_test_probe_404",
        declared_run_id=run_id,
        issuer="test_user",
        scope_digest=probe_scope_digest,
        allowed_workloads=(WorkloadKind.LIVE_OLLAMA,),
        user_authorized=True,
        evidence_ref="test-probe-evidence",
    )

    mock_version_response = MagicMock()
    mock_version_response.read.return_value = json.dumps({"version": "0.24.0"}).encode("utf-8")
    mock_version_response.__enter__.return_value = mock_version_response

    http_error = urllib.error.HTTPError("http://127.0.0.1:11434/api/show", 404, "Not Found", {}, None)

    with patch("urllib.request.urlopen", side_effect=[mock_version_response, http_error]):
        with pytest.raises(ValueError, match="MODEL_ARTIFACT_NOT_LOCALLY_AVAILABLE"):
            probe_local_ollama_runtime_identity(
                model_name="non_existent_model:latest",
                authorization=auth,
                run_id=run_id,
                guard=guard,
            )


# ============================================================================
# Section 8: Environment Control Audit
# ============================================================================

def test_model_runtime_environment_audit():
    """Verifies clean environment audit with zero untracked execution variables."""
    # Test clean audit
    clean_env = {"HOME": "/home/user", "PATH": "/usr/bin"}
    audit = audit_model_runtime_environment(clean_env)
    assert audit.is_clean is True
    assert len(audit.untracked_env_vars) == 0
    assert len(audit.audit_digest) == 64

    # Test detection of execution-affecting variables
    dirty_env = {"OMP_NUM_THREADS": "8", "PYTHONHASHSEED": "123"}
    dirty_audit = audit_model_runtime_environment(dirty_env)
    assert dirty_audit.is_clean is False
    detected_keys = [k for k, _ in dirty_audit.untracked_env_vars]
    assert "OMP_NUM_THREADS" in detected_keys
    assert "PYTHONHASHSEED" in detected_keys
