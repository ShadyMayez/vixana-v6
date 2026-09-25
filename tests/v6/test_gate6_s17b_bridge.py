"""Tests for Gate 6 S17B Tier C Production Orchestration Bridge & Execution Policies.

Verifies:
1. Custody ledger digest identity-layer reconciliation (head seq, head digest, file hash, inventory).
2. Static-cost digest identity-layer reconciliation (core structural digest vs admission window).
3. CatBoost-only learner policy (configuration digest, adapter parameters, fit multiplier = 1).
4. Rejection of learner portfolio (strictly single learner across all arms).
5. Arm 1 semantics (1 logical fit, 0 search fits, 1 final refit, 0 agent authority, 0 program evaluations).
6. Arm 2 semantics (8 search fits + 1 locked refit = 9 logical fits, 9 evaluations, 0 model requests).
7. Arm 3 semantics (8 search fits + 1 locked refit = 9 logical fits, 9 evaluations, max 6 model requests).
8. Target evaluated K=8 enforced across policy, plan, and arm runners.
9. Repair requests strictly subset of 6 logical model requests (max 2 repairs).
10. No 6+2 authority expansion (total logical model requests per task capped at 6).
11. Zero learner fit retries once fitting begins.
12. Pre-fit worker launch retry bounded to 1 per task (1300 max for N65).
13. HTTP logical vs physical attempts (max 2 transport retries -> max 3 physical attempts/request -> 18/task).
14. Max 390 logical model requests across N=65 batch.
15. Max 1170 physical HTTP attempts across N=65 batch.
16. Timeout policy arithmetic consistency (fit=600s, HTTP=120s, task=18000s, batch=1209600s).
17. 8 GiB memory enforcement binding with procfs watchdog and SIGKILL.
18. Exact qwen3 model manifest digest.
19. Inference seed 20260922.
20. Context length num_ctx 8192.
21. Model mismatch fails closed without silent fallback.
22. No fallback model allowed.
23. TierCExecutionPolicy digest determinism.
24. TierCExecutionWorkloadPlanV2 digest determinism.
25. Workload Plan V2 non-authorizing invariants.
26. Task 15 full three-arm dry-run simulation with zero side effects.
27. Outer evaluation never reachable by search or proposal generation path.
28. Worker launch remains zero during simulation.
29. Treatment model calls remain zero during simulation.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate4_policies import StaticFeatureCostPolicy
from backend.automl.v6.gate6_datasets import (
    DatasetRole,
    DevelopmentNestedSplitManifest,
    DevelopmentSplitUsagePurpose,
)
from backend.automl.v6.gate6_orchestration import (
    TierCArm1Runner,
    TierCArm2Runner,
    TierCArm3Runner,
    TierCExecutionPolicy,
    TierCExecutionWorkloadPlanV2,
    TierCGenerationConfig,
    TierCLockedRefitBridge,
    TierCTaskOrchestrator,
    get_tier_c_execution_policy,
    get_tier_c_execution_workload_plan_v2,
)
from backend.automl.v6.gate6_tier_c import (
    get_tier_c_confirmatory_design_v2,
    get_tier_c_roster_v2,
)
from backend.automl.v6.learner_adapters import CatBoostLearnerAdapter


# ============================================================================
# Section 1: Identity Reconciliations
# ============================================================================

def test_custody_ledger_digest_identity_layer_reconciliation():
    """Test 1: Reconcile custody ledger head sequence, receipt digest, file hash, and inventory."""
    ledger_path = Path("backend/outputs/custody/batch_04/custody_access_ledger.json")
    assert ledger_path.exists(), f"Ledger file missing: {ledger_path}"

    with open(ledger_path, "rb") as f:
        file_bytes = f.read()
    file_sha256 = hashlib.sha256(file_bytes).hexdigest()
    assert file_sha256 == "16cdbbeb3f3d24f61350354c2a654c0a706a025f0f2335bd756ec1f1b6465010"

    with open(ledger_path, "r", encoding="utf-8") as f:
        ledger_data = json.load(f)

    assert len(ledger_data) == 65
    head_receipt = ledger_data[-1]
    assert head_receipt["sequence"] == 64

    head_receipt_digest = canonical_digest(head_receipt)
    # S16D frozen head receipt digest:
    assert head_receipt_digest == "213994ae76f331b7a4e95c998b6603208be138ced13897a5bf001e41fbf192d2"

    # Verify canonical digest of entire 65-receipt list:
    canonical_ledger_list_digest = canonical_digest(ledger_data)
    assert canonical_ledger_list_digest == "aaab0a42e07be1fcf119c223236bbb9110289c544c308062be2c02da028179da"

    # Verify that the S17A reported string was a table discrepancy, NOT ledger drift
    s17a_reported = "213994ae76b6d510fb6f9ba71a0702d089d81d2f62cb9fce0985c5b5976bcf64"
    assert head_receipt_digest[:10] == s17a_reported[:10] == "213994ae76"
    assert head_receipt_digest != s17a_reported


def test_static_cost_digest_identity_layer_reconciliation():
    """Test 2: Reconcile core StaticFeatureCostPolicy digest vs admission engine window."""
    core_policy = StaticFeatureCostPolicy()
    assert core_policy.policy_id == "static_feature_cost_default"
    assert core_policy.policy_version == "1.0.0"
    assert core_policy.digest == "20c2f0a0914ca2c9eccad27c78cfa6a02a44ea7116da4917b19f907925b01ffd"

    # StaticFeatureCostPolicy accepts no max_cost parameter; cost window (4 <= cost <= 77)
    # is enforced by proposal engine, leaving core policy digest invariant.
    with pytest.raises(TypeError):
        StaticFeatureCostPolicy(max_cost=77)  # type: ignore[call-arg]


# ============================================================================
# Section 2: Experimental Learner Policy
# ============================================================================

def test_catboost_only_learner_policy():
    """Test 3: Verify exact frozen CatBoost configuration digest and single-learner policy."""
    adapter = CatBoostLearnerAdapter(seed=20260917, thread_limit=4)
    expected_digest = "2571c0feb07079d9f58292dabab4ea1979e7ad90b791593c685760d5dc032660"
    assert adapter.configuration_digest == expected_digest

    policy = get_tier_c_execution_policy()
    assert policy.learner_id == "catboost"
    assert policy.catboost_adapter_config_digest == expected_digest
    assert policy.single_learner_one_fit_per_program is True
    assert policy.feature_program_physical_fit_multiplier == 1


def test_no_learner_portfolio():
    """Test 4: Verify execution policy rejects learner portfolio or non-catboost learners."""
    policy = get_tier_c_execution_policy()
    assert policy.learner_policy_id == "TIER_C_SINGLE_LEARNER_POLICY_V1"

    # Attempting to change learner or multiplier must fail
    with pytest.raises(ValueError, match="learner family must be 'catboost'"):
        TierCExecutionPolicy(learner_id="lightgbm")

    with pytest.raises(ValueError, match="Program fit multiplier must be exactly 1"):
        TierCExecutionPolicy(feature_program_physical_fit_multiplier=2)


# ============================================================================
# Section 3: Arm Treatment Semantics & K Bounds
# ============================================================================

def test_arm1_semantics_exactly_one_logical_fit():
    """Test 5: Arm 1 plans exactly 1 logical fit, 0 search fits, 0 program evaluations."""
    runner = TierCArm1Runner()
    policy = get_tier_c_execution_policy()
    roster = get_tier_c_roster_v2()
    task_entry = roster.entries[0]

    # Load split manifest for task 15
    with open("backend/outputs/custody/batch_01/task_15/manifests/split_manifest.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    data["role"] = DatasetRole(data["role"])
    data["outer_train_row_ids"] = tuple(data["outer_train_row_ids"])
    data["outer_evaluation_row_ids"] = tuple(data["outer_evaluation_row_ids"])
    data["inner_fit_row_ids"] = tuple(data["inner_fit_row_ids"])
    data["inner_search_validation_row_ids"] = tuple(data["inner_search_validation_row_ids"])
    split_manifest = DevelopmentNestedSplitManifest(**data)

    plan = runner.plan_task(task_entry=task_entry, split_manifest=split_manifest, policy=policy)
    assert plan["logical_learner_fits"] == 1
    assert plan["search_fits"] == 0
    assert plan["final_refits"] == 1
    assert plan["feature_programs_evaluated"] == 0
    assert plan["agent_authority"] is False
    assert plan["status"] == "ARM1_PLAN_VALIDATED"


def test_arm2_semantics_exactly_nine_logical_fits():
    """Test 6: Arm 2 plans 8 search fits + 1 locked refit = 9 logical fits, 0 model requests."""
    runner = TierCArm2Runner()
    policy = get_tier_c_execution_policy()
    roster = get_tier_c_roster_v2()
    task_entry = roster.entries[0]

    with open("backend/outputs/custody/batch_01/task_15/manifests/split_manifest.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    data["role"] = DatasetRole(data["role"])
    data["outer_train_row_ids"] = tuple(data["outer_train_row_ids"])
    data["outer_evaluation_row_ids"] = tuple(data["outer_evaluation_row_ids"])
    data["inner_fit_row_ids"] = tuple(data["inner_fit_row_ids"])
    data["inner_search_validation_row_ids"] = tuple(data["inner_search_validation_row_ids"])
    split_manifest = DevelopmentNestedSplitManifest(**data)

    plan = runner.plan_task(task_entry=task_entry, split_manifest=split_manifest, policy=policy)
    assert plan["target_evaluated_k"] == 8
    assert plan["search_fits"] == 8
    assert plan["final_refits"] == 1
    assert plan["total_logical_fits"] == 9
    assert plan["feature_programs_evaluated"] == 9
    assert plan["model_requests"] == 0
    assert plan["locked_refit_plan"]["status"] == "LOCKED_REFIT_PLANNED"


def test_arm3_semantics_exactly_nine_logical_fits():
    """Test 7: Arm 3 plans 8 search fits + 1 locked refit = 9 logical fits, max 6 model requests."""
    runner = TierCArm3Runner()
    policy = get_tier_c_execution_policy()
    roster = get_tier_c_roster_v2()
    task_entry = roster.entries[0]

    with open("backend/outputs/custody/batch_01/task_15/manifests/split_manifest.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    data["role"] = DatasetRole(data["role"])
    data["outer_train_row_ids"] = tuple(data["outer_train_row_ids"])
    data["outer_evaluation_row_ids"] = tuple(data["outer_evaluation_row_ids"])
    data["inner_fit_row_ids"] = tuple(data["inner_fit_row_ids"])
    data["inner_search_validation_row_ids"] = tuple(data["inner_search_validation_row_ids"])
    split_manifest = DevelopmentNestedSplitManifest(**data)

    plan = runner.plan_task(task_entry=task_entry, split_manifest=split_manifest, policy=policy)
    assert plan["target_evaluated_k"] == 8
    assert plan["search_fits"] == 8
    assert plan["final_refits"] == 1
    assert plan["total_logical_fits"] == 9
    assert plan["feature_programs_evaluated"] == 9
    assert plan["max_logical_model_requests"] == 6
    assert plan["max_repair_requests"] == 2
    assert plan["max_physical_http_attempts"] == 18


def test_target_evaluated_k_eight():
    """Test 8: Verify target evaluated K=8 across policy, plan, and runners."""
    policy = get_tier_c_execution_policy()
    plan_v2 = get_tier_c_execution_workload_plan_v2(policy=policy)
    assert policy.target_evaluated_k == 8
    assert plan_v2.target_evaluated_k == 8

    with pytest.raises(ValueError, match="target_evaluated_k must be 8"):
        TierCExecutionWorkloadPlanV2(target_evaluated_k=10)


def test_repair_requests_subset_of_six():
    """Test 9: Verify repair requests are strictly a subset of the 6 logical model requests."""
    policy = get_tier_c_execution_policy()
    assert policy.max_logical_model_requests_per_task == 6
    assert policy.max_repair_requests_within_the_six == 2

    plan_v2 = get_tier_c_execution_workload_plan_v2(policy=policy)
    assert plan_v2.arm3_logical_model_requests_per_task == 6
    assert plan_v2.arm3_logical_repair_requests_per_task == 2


def test_no_six_plus_two_authority_expansion():
    """Test 10: Verify repairs cannot expand authority beyond 6 logical model requests."""
    with pytest.raises(ValueError, match="Repairs must be a subset"):
        TierCExecutionWorkloadPlanV2(
            arm3_logical_model_requests_per_task=6,
            arm3_logical_repair_requests_per_task=8,  # invalid expansion
        )


# ============================================================================
# Section 4: Retry Semantics & Physical Bounds
# ============================================================================

def test_zero_learner_fit_retries():
    """Test 11: Verify 0 learner fit retries once fitting begins."""
    policy = get_tier_c_execution_policy()
    assert policy.learner_fit_retry_limit == 0

    with pytest.raises(ValueError, match="Learner fit retry limit must be 0"):
        TierCExecutionPolicy(learner_fit_retry_limit=1)


def test_prefit_worker_launch_retry_bounded():
    """Test 12: Verify pre-fit worker launch retry is bounded to 1 per task."""
    policy = get_tier_c_execution_policy()
    plan = get_tier_c_execution_workload_plan_v2(policy=policy)
    assert policy.max_prefit_worker_launch_retries_per_task == 1
    assert plan.max_worker_launch_attempts_per_task == 20  # 19 fits + 1 prefit retry
    assert plan.max_worker_launch_attempts_n65 == 1300  # 1235 fits + 65 retries


def test_http_logical_vs_physical_attempts():
    """Test 13: Verify 2 HTTP retries per logical request yields max 18 physical attempts/task."""
    policy = get_tier_c_execution_policy()
    plan = get_tier_c_execution_workload_plan_v2(policy=policy)
    assert policy.max_http_transport_retries_per_logical_request == 2
    # 1 base attempt + 2 retries = 3 attempts per logical request
    assert plan.max_physical_http_attempts_per_task == 6 * 3 == 18


def test_max_390_logical_requests_n65():
    """Test 14: Verify max 390 logical model requests across N=65 batch."""
    plan = get_tier_c_execution_workload_plan_v2()
    assert plan.total_arm3_logical_model_requests_n65 == 6 * 65 == 390
    assert plan.total_arm3_logical_repair_requests_n65 == 2 * 65 == 130


def test_max_1170_http_attempts_n65():
    """Test 15: Verify max 1170 physical HTTP attempts across N=65 batch."""
    plan = get_tier_c_execution_workload_plan_v2()
    assert plan.max_physical_http_attempts_n65 == 390 * 3 == 1170


# ============================================================================
# Section 5: Time, Resource & Memory Policy
# ============================================================================

def test_timeout_policy_arithmetic():
    """Test 16: Verify timeout policy hierarchy and arithmetic consistency."""
    policy = get_tier_c_execution_policy()
    plan = get_tier_c_execution_workload_plan_v2(policy=policy)

    assert policy.fit_timeout_seconds == 600
    assert policy.model_http_attempt_timeout_seconds == 120
    assert policy.task_timeout_seconds == 18000
    assert policy.batch_n65_timeout_seconds == 1209600

    # Arithmetic checks
    assert policy.fit_timeout_seconds < policy.task_timeout_seconds
    assert policy.task_timeout_seconds * 65 == 1170000
    assert 1170000 <= policy.batch_n65_timeout_seconds
    assert plan.batch_n65_timeout_seconds == policy.batch_n65_timeout_seconds


def test_memory_eight_gib_enforcement_binding():
    """Test 17: Verify 8 GiB memory limit binding and watchdog parameters."""
    policy = get_tier_c_execution_policy()
    assert policy.per_worker_memory_limit_gib == 8.0
    assert policy.procfs_watchdog_polling_interval_seconds == 0.5
    assert policy.procfs_watchdog_kill_signal == "SIGKILL"
    assert policy.worker_cpu_allocation == 4
    assert dict(policy.thread_controls) == {
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
    }


# ============================================================================
# Section 6: Model Policy & Fail-Closed Behavior
# ============================================================================

def test_qwen3_exact_digest():
    """Test 18: Verify exact model name and manifest digest."""
    gen_cfg = TierCGenerationConfig()
    policy = get_tier_c_execution_policy()
    expected_digest = "2bfd38a7daaf4b1037efe517ccb73d1a3bbd4822cf89f1a82be1569050a114e0"
    assert gen_cfg.model_name == "qwen3:4b-q4_K_M"
    assert gen_cfg.model_digest == expected_digest
    assert policy.model_digest == expected_digest


def test_seed_20260922():
    """Test 19: Verify frozen inference seed 20260922."""
    gen_cfg = TierCGenerationConfig()
    policy = get_tier_c_execution_policy()
    assert gen_cfg.seed == 20260922
    assert policy.inference_seed == 20260922


def test_num_ctx_8192():
    """Test 20: Verify frozen context length num_ctx 8192."""
    gen_cfg = TierCGenerationConfig()
    policy = get_tier_c_execution_policy()
    assert gen_cfg.num_ctx == 8192
    assert policy.num_ctx == 8192


def test_model_mismatch_fails_closed():
    """Test 21: Verify model name or digest mismatch raises ValueError."""
    with pytest.raises(ValueError, match="Tier C model must be 'qwen3:4b-q4_K_M'"):
        TierCGenerationConfig(model_name="llama3:latest")

    with pytest.raises(ValueError, match="must be a lowercase SHA-256 digest"):
        TierCGenerationConfig(model_digest="invalid_digest")


def test_no_fallback_model():
    """Test 22: Verify no fallback model is supported or allowed."""
    policy = get_tier_c_execution_policy()
    assert hasattr(policy, "fallback_model") is False
    assert policy.model_name == "qwen3:4b-q4_K_M"


# ============================================================================
# Section 7: Execution Policy & Workload Plan V2 Determinism
# ============================================================================

def test_execution_policy_digest_determinism():
    """Test 23: Verify deterministic canonical digest of TierCExecutionPolicy."""
    policy1 = get_tier_c_execution_policy()
    policy2 = get_tier_c_execution_policy()
    expected_digest = "d8890bed9da2b93945c99d5e739d084b1791fa12c2dbec4516cccb47bdf0d653"
    assert policy1.digest == expected_digest
    assert policy2.digest == expected_digest


def test_workload_plan_v2_digest_determinism():
    """Test 24: Verify deterministic canonical digest of TierCExecutionWorkloadPlanV2."""
    policy = get_tier_c_execution_policy()
    plan1 = get_tier_c_execution_workload_plan_v2(policy=policy)
    plan2 = get_tier_c_execution_workload_plan_v2(policy=policy)
    expected_digest = "62afe8b54db4f3908d240e112a8f1764f0a342d62a0824e87dd7343a73418970"
    assert plan1.digest == expected_digest
    assert plan2.digest == expected_digest


def test_plan_v2_non_authorizing():
    """Test 25: Verify Workload Plan V2 is strictly non-authorizing with no authorizations."""
    plan = get_tier_c_execution_workload_plan_v2()
    assert plan.is_authorizing is False
    assert plan.workload_authorization_digest is None
    assert plan.execution_commitment_digest is None
    assert plan.plan_v1_status == "SUPERSEDED_FOR_AUTHORITY_PLANNING_BY_V2"

    with pytest.raises(ValueError, match="TierCExecutionWorkloadPlanV2 must NEVER be authorizing"):
        TierCExecutionWorkloadPlanV2(is_authorizing=True)


# ============================================================================
# Section 8: Task 15 Complete Dry-Run Orchestration
# ============================================================================

def test_task15_full_three_arm_dry_run():
    """Test 26: Execute full task 15 dry run simulation with zero side effects."""
    orchestrator = TierCTaskOrchestrator()
    res = orchestrator.simulate_task_dry_run(task_id=15)

    assert res["task_id"] == 15
    assert res["orchestration_dry_run_passed"] is True
    assert res["all_three_arms_traversed"] is True
    assert res["locked_refit_path_traversed"] is True
    assert res["evidence_lineage_traversed"] is True
    assert res["planned_counts"]["arm1_logical_fits"] == 1
    assert res["planned_counts"]["arm2_logical_fits"] == 9
    assert res["planned_counts"]["arm3_logical_fits"] == 9
    assert res["planned_counts"]["total_logical_fits"] == 19
    assert res["planned_counts"]["arm3_logical_request_ceiling"] == 6
    assert res["planned_counts"]["arm3_physical_http_ceiling"] == 18
    assert res["status"] == "TIER_C_TASK_ORCHESTRATION_SIMULATED_ZERO_SIDE_EFFECTS"


def test_outer_evaluation_never_reaches_search_path():
    """Test 27: Verify outer evaluation holdout raises PermissionError if accessed during search."""
    with open("backend/outputs/custody/batch_01/task_15/manifests/split_manifest.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    data["role"] = DatasetRole(data["role"])
    data["outer_train_row_ids"] = tuple(data["outer_train_row_ids"])
    data["outer_evaluation_row_ids"] = tuple(data["outer_evaluation_row_ids"])
    data["inner_fit_row_ids"] = tuple(data["inner_fit_row_ids"])
    data["inner_search_validation_row_ids"] = tuple(data["inner_search_validation_row_ids"])
    split_manifest = DevelopmentNestedSplitManifest(**data)

    # Allowed: FINAL_DEVELOPMENT_PREDICTION and FINAL_DEVELOPMENT_METRIC_SCORING
    split_manifest.check_outer_evaluation_access(DevelopmentSplitUsagePurpose.FINAL_DEVELOPMENT_PREDICTION)
    split_manifest.check_outer_evaluation_access(DevelopmentSplitUsagePurpose.FINAL_DEVELOPMENT_METRIC_SCORING)

    # Forbidden: PROPOSAL_GENERATION, AGENT_CONTEXT, PROGRAM_SCORING
    with pytest.raises(ValueError, match="outer_evaluation access is strictly forbidden"):
        split_manifest.check_outer_evaluation_access(DevelopmentSplitUsagePurpose.PROPOSAL_GENERATION)

    with pytest.raises(ValueError, match="outer_evaluation access is strictly forbidden"):
        split_manifest.check_outer_evaluation_access(DevelopmentSplitUsagePurpose.PROGRAM_SCORING)


def test_worker_launch_remains_zero():
    """Test 28: Verify popen child launches remain 0 during simulation."""
    orchestrator = TierCTaskOrchestrator()
    res = orchestrator.simulate_task_dry_run(task_id=15)
    assert res["side_effects"]["popen_child_launches"] == 0
    assert res["side_effects"]["learner_backend_fits"] == 0
    assert res["side_effects"]["real_predictions_generated"] == 0


def test_treatment_model_calls_remain_zero():
    """Test 29: Verify treatment HTTP calls and authorizations remain 0 during simulation."""
    orchestrator = TierCTaskOrchestrator()
    res = orchestrator.simulate_task_dry_run(task_id=15)
    assert res["side_effects"]["treatment_http_requests_sent"] == 0
    assert res["side_effects"]["workload_authorizations_created"] == 0
    assert res["side_effects"]["execution_commitments_created"] == 0
    assert res["side_effects"]["feature_programs_executed_on_data"] == 0
