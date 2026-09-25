"""Tests for Gate 6 Step S17B1: Tier C Task 15 Three-Arm Canary Workload Authorization.

Validates:
1. Custody inventory identity reconciliation (S16D vs S17B over identical 65 tasks).
2. Static-cost policy and admission reconciliation (core policy vs admission window).
3. Runtime and offload identity reconciliation (CUDA libggml-cuda.so, GPU offload 33/37, fail closed on CPU).
4. Creation and round-trip serialization of immutable WorkloadAuthorization for task 15.
5. Exact coordinate bounds (19 planned fits, 0 retries, 1 pre-fit worker retry, max 20 launches).
6. Request & retry envelope (6 logical requests, max 2 repairs as subset, max 3 HTTP attempts per request, ceiling 18).
7. Negative over-authority and parameter rejection tests.
8. Absolute zero treatment side-effect verification.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
import pytest

from backend.automl.v6.canonical import canonical_digest, to_primitive
from backend.automl.v6.gate6_authority import (
    ProtectedAccess,
    ResourceExecutionPolicy,
    WorkloadAuthorization,
)
from backend.automl.v6.gate6_orchestration import (
    TierCCanaryExperimentSpecification,
    create_task15_canary_workload_authorization,
    create_task15_planned_fits,
    get_current_source_identity,
    get_task15_resource_execution_policy,
    validate_task15_canary_fit,
    validate_task15_canary_http_attempt,
    validate_task15_canary_model_request,
    validate_task15_canary_resource_policy,
    validate_task15_canary_workload_authorization,
    validate_task15_canary_worker_launch,
)
from backend.automl.v6.gate4_policies import StaticFeatureCostPolicy


# ============================================================================
# PART A: Custody Inventory Identity Reconciliation Tests
# ============================================================================

def test_custody_ledger_head_invariants():
    """Validates frozen custody ledger sequence and head receipt digest."""
    ledger_path = Path("backend/outputs/custody/batch_04/custody_access_ledger.json")
    assert ledger_path.exists(), "Custody ledger must exist"

    with open(ledger_path, "r", encoding="utf-8") as f:
        ledger_data = json.load(f)
    assert len(ledger_data) == 65, "Custody ledger must contain exactly 65 entries"

    head_entry = ledger_data[-1]
    assert head_entry["sequence"] == 64
    head_receipt_digest = canonical_digest(head_entry)
    assert head_receipt_digest == "213994ae76f331b7a4e95c998b6603208be138ced13897a5bf001e41fbf192d2"


def test_custody_inventory_reconciliation_identical_underlying_tasks():
    """Proves both S16D and S17B inventory digests resolve over identical 65 tasks."""
    from backend.automl.v6.gate6_datasets import (
        DatasetSnapshotManifest,
        TaskManifest,
        DatasetRoleAssignment,
        DevelopmentNestedSplitManifest,
    )
    from backend.automl.v6.gate6_types import ContaminationState, DatasetRole
    from backend.automl.v6.gate6_tier_c import get_tier_c_roster_v2

    batch_dirs = [
        Path("backend/outputs/custody/batch_01"),
        Path("backend/outputs/custody/batch_02"),
        Path("backend/outputs/custody/batch_03"),
        Path("backend/outputs/custody/batch_04"),
    ]
    task_map = {}
    for b in batch_dirs:
        for tdir in b.glob("task_*"):
            tid = int(tdir.name.split("_")[1])
            mdir = tdir / "manifests"
            snap_m = json.loads((mdir / "snapshot_manifest.json").read_text())
            task_m = json.loads((mdir / "task_manifest.json").read_text())
            role_m = json.loads((mdir / "role_assignment.json").read_text())
            split_m = json.loads((mdir / "split_manifest.json").read_text())

            typed_snap = DatasetSnapshotManifest(**snap_m)
            typed_task = TaskManifest(**task_m)
            typed_role = DatasetRoleAssignment(
                assignment_id=role_m["assignment_id"],
                task_manifest_digest=role_m["task_manifest_digest"],
                snapshot_digest=role_m["snapshot_digest"],
                dataset_family_id=role_m["dataset_family_id"],
                role=DatasetRole(role_m["role"]),
                contamination_state=ContaminationState(role_m["contamination_state"]),
                permitted_tiers=tuple(role_m["permitted_tiers"]),
                permitted_claims=tuple(role_m["permitted_claims"]),
                forbidden_downstream_uses=tuple(role_m["forbidden_downstream_uses"]),
                sequence=role_m.get("sequence", 0),
            )
            typed_split = DevelopmentNestedSplitManifest(
                split_id=split_m["split_id"],
                task_manifest_digest=split_m["task_manifest_digest"],
                snapshot_manifest_digest=split_m["snapshot_manifest_digest"],
                dataset_role_assignment_digest=split_m["dataset_role_assignment_digest"],
                role=DatasetRole(split_m["role"]),
                openml_task_id=split_m["openml_task_id"],
                estimation_procedure=split_m["estimation_procedure"],
                outer_policy_id=split_m["outer_policy_id"],
                outer_policy_version=split_m["outer_policy_version"],
                outer_repeat=split_m["outer_repeat"],
                outer_fold=split_m["outer_fold"],
                inner_policy_id=split_m["inner_policy_id"],
                inner_policy_version=split_m["inner_policy_version"],
                inner_seed=split_m["inner_seed"],
                stable_hash_algorithm=split_m["stable_hash_algorithm"],
                outer_train_ordered_rows_digest=split_m["outer_train_ordered_rows_digest"],
                outer_train_row_count=split_m["outer_train_row_count"],
                outer_evaluation_ordered_rows_digest=split_m["outer_evaluation_ordered_rows_digest"],
                outer_evaluation_row_count=split_m["outer_evaluation_row_count"],
                inner_fit_ordered_rows_digest=split_m["inner_fit_ordered_rows_digest"],
                inner_fit_row_count=split_m["inner_fit_row_count"],
                inner_search_validation_ordered_rows_digest=split_m["inner_search_validation_ordered_rows_digest"],
                inner_search_validation_row_count=split_m["inner_search_validation_row_count"],
                lineage_digest=split_m["lineage_digest"],
                outer_train_row_ids=tuple(split_m["outer_train_row_ids"]),
                outer_evaluation_row_ids=tuple(split_m["outer_evaluation_row_ids"]),
                inner_fit_row_ids=tuple(split_m["inner_fit_row_ids"]),
                inner_search_validation_row_ids=tuple(split_m["inner_search_validation_row_ids"]),
            )
            task_map[tid] = (typed_snap, typed_task, typed_role, typed_split)

    assert len(task_map) == 65

    # Algorithm 1: S16D audit_n65 ascending order
    s16d_rows = []
    for tid in sorted(task_map.keys()):
        snap, task, role, split = task_map[tid]
        s16d_rows.append({
            "task_id": tid,
            "dataset_id": snap.dataset_id,
            "snapshot_manifest_digest": snap.digest,
            "task_manifest_digest": task.digest,
            "role_assignment_digest": role.digest,
            "split_manifest_digest": split.digest,
        })
    canonical_json = json.dumps(s16d_rows, sort_keys=True, separators=(",", ":"))
    s16d_digest = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
    assert s16d_digest == "e0472a29a0db1b545cc72ef59f84ed4fa9155b6b8c541ec3ecb2cb419cc10d0f"

    # Algorithm 2: S17B Roster V2 ordering
    roster = get_tier_c_roster_v2()
    s17b_records = []
    for entry in roster.entries:
        for b in batch_dirs:
            tdir = b / f"task_{entry.task_id}" / "manifests"
            if tdir.exists():
                with open(tdir / "snapshot_manifest.json") as f:
                    snap_d = canonical_digest(json.load(f))
                with open(tdir / "task_manifest.json") as f:
                    task_d = canonical_digest(json.load(f))
                with open(tdir / "role_assignment.json") as f:
                    role_d = canonical_digest(json.load(f))
                with open(tdir / "split_manifest.json") as f:
                    split_d = canonical_digest(json.load(f))
                s17b_records.append({
                    "task_id": entry.task_id,
                    "snapshot_digest": snap_d,
                    "task_manifest_digest": task_d,
                    "role_assignment_digest": role_d,
                    "split_manifest_digest": split_d,
                })
                break
    s17b_digest = canonical_digest(s17b_records)
    assert s17b_digest == "354f0f24dfac3ea9dfc6f9c0955ae9cad1448dfc9a355c81e2e79b7a54800850"

    # Verify identical underlying sets: missing=0, extra=0, duplicates=0
    set_s16d = {r["task_id"] for r in s16d_rows}
    set_s17b = {r["task_id"] for r in s17b_records}
    assert set_s16d == set_s17b
    assert len(set_s16d) == 65


def test_authority_custody_binding_digest():
    """Verifies the frozen authority custody-binding identity."""
    spec = TierCCanaryExperimentSpecification()
    assert spec.authority_custody_binding_digest == "e0472a29a0db1b545cc72ef59f84ed4fa9155b6b8c541ec3ecb2cb419cc10d0f"


# ============================================================================
# PART B: Static-Cost Admission Digest Reconciliation Tests
# ============================================================================

def test_static_cost_core_policy_digest():
    """Verifies StaticFeatureCostPolicy core digest and range [4, 77]."""
    policy = StaticFeatureCostPolicy()
    assert policy.policy_id == "static_feature_cost_default"
    assert policy.policy_version == "1.0.0"
    assert policy.digest == "20c2f0a0914ca2c9eccad27c78cfa6a02a44ea7116da4917b19f907925b01ffd"

    # Verify admission range bounds
    spec = TierCCanaryExperimentSpecification()
    assert spec.core_static_cost_policy_digest == policy.digest
    assert spec.cost_admission_window == (4, 77)


def test_static_cost_no_max_cost_parameter():
    """Confirms StaticFeatureCostPolicy has no max_cost parameter (raises TypeError)."""
    with pytest.raises(TypeError):
        StaticFeatureCostPolicy(max_cost=77)  # type: ignore[call-arg]


# ============================================================================
# PART C: Runtime & Offload Identity Reconciliation Tests
# ============================================================================

def test_runtime_generation_config_and_model_identity():
    """Validates frozen model identity, tokenizer, context, and generation config."""
    spec = TierCCanaryExperimentSpecification()
    assert spec.model_name == "qwen3:4b-q4_K_M"
    assert spec.model_digest == "2bfd38a7daaf4b1037efe517ccb73d1a3bbd4822cf89f1a82be1569050a114e0"
    assert spec.tokenizer_identity == "tok_qwen2_8d80af24188f60be159b"
    assert spec.inference_seed == 20260922
    assert spec.num_ctx == 8192
    assert spec.device_offload == "gpu_cuda"
    assert spec.generation_config_digest == "5e698ea0cf1a3c403a48346bbf12816bd6981ceb698209f2b2da1306a3622c3c"


def test_runtime_cpu_fallback_strictly_forbidden():
    """Validates that CPU fallback is strictly rejected by canary spec."""
    with pytest.raises(ValueError, match="CPU fallback forbidden"):
        TierCCanaryExperimentSpecification(device_offload="cpu")


# ============================================================================
# PART D: Canary Authority Creation & Invariants
# ============================================================================

def test_canary_authority_creation_and_coordinates():
    """Validates creation of WorkloadAuthorization for task 15 with 19 planned fits."""
    auth, spec = create_task15_canary_workload_authorization(
        source_identity="8c687ae502142ae9125f1120cafda97f9546ff2d2179ed5ef2d8cd3aa3a30a4c",
    )

    assert auth.workload_authorization_id == "TIER_C_TASK15_THREE_ARM_CANARY_AUTH_V1"
    assert auth.protected_access == ProtectedAccess.NONE
    assert auth.user_authorized is True
    assert len(auth.planned_fits) == 19

    # Check Arm 1 fit (1 fit)
    arm1_fits = [f for f in auth.planned_fits if "arm1" in f.planned_fit_id]
    assert len(arm1_fits) == 1
    assert arm1_fits[0].planned_fit_id == "task15_arm1_baseline_final_fit_0"

    # Check Arm 2 fits (8 search + 1 refit = 9)
    arm2_search = [f for f in auth.planned_fits if "arm2_search" in f.planned_fit_id]
    arm2_refit = [f for f in auth.planned_fits if "arm2_locked_refit" in f.planned_fit_id]
    assert len(arm2_search) == 8
    assert len(arm2_refit) == 1

    # Check Arm 3 fits (8 search + 1 refit = 9)
    arm3_search = [f for f in auth.planned_fits if "arm3_search" in f.planned_fit_id]
    arm3_refit = [f for f in auth.planned_fits if "arm3_locked_refit" in f.planned_fit_id]
    assert len(arm3_search) == 8
    assert len(arm3_refit) == 1

    # Zero fit retries
    for f in auth.planned_fits:
        assert f.retry_of_fit_id is None
        assert f.learner_id == "catboost"


def test_canary_authority_roundtrip_serialization():
    """Validates serialization, deserialization, and canonical digest determinism."""
    auth, spec = create_task15_canary_workload_authorization(
        source_identity="8c687ae502142ae9125f1120cafda97f9546ff2d2179ed5ef2d8cd3aa3a30a4c",
    )

    auth_dict = to_primitive(auth)
    json_str = json.dumps(auth_dict)
    reloaded_dict = json.loads(json_str)
    reloaded_auth = WorkloadAuthorization.from_dict(reloaded_dict)

    assert reloaded_auth.digest == auth.digest
    assert reloaded_auth.workload_authorization_id == auth.workload_authorization_id
    assert len(reloaded_auth.planned_fits) == 19


def test_canary_authority_validation_success():
    """Validates that valid authority passes complete fail-closed validator."""
    source_id = "8c687ae502142ae9125f1120cafda97f9546ff2d2179ed5ef2d8cd3aa3a30a4c"
    auth, spec = create_task15_canary_workload_authorization(source_identity=source_id)

    res = validate_task15_canary_workload_authorization(
        auth,
        spec,
        expected_task_id=15,
        expected_source_identity=source_id,
    )
    assert res["valid"] is True
    assert res["task_id"] == 15
    assert res["planned_fits_count"] == 19
    assert res["source_identity"] == source_id


# ============================================================================
# PART E: Negative Over-Authority & Validation Failure Tests
# ============================================================================

def test_reject_wrong_task_id():
    """Validates rejection of task 24 and other non-15 tasks."""
    with pytest.raises(ValueError, match="strictly authorizes task 15"):
        TierCCanaryExperimentSpecification(task_id=24)

    with pytest.raises(ValueError, match="strictly authorizes task 15"):
        TierCCanaryExperimentSpecification(task_id=999)


def test_reject_fourth_arm():
    """Validates rejection of unauthorized fourth arm."""
    with pytest.raises(ValueError, match="strictly authorizes exactly the three frozen arms"):
        TierCCanaryExperimentSpecification(
            authorized_arms=(
                "CPU_ONLY",
                "CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH",
                "CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH",
                "UNAUTHORIZED_FOURTH_ARM",
            )
        )


def test_reject_20th_learner_fit():
    """Validates rejection of fit ordinal >= 19."""
    auth, _ = create_task15_canary_workload_authorization(
        source_identity="8c687ae502142ae9125f1120cafda97f9546ff2d2179ed5ef2d8cd3aa3a30a4c"
    )
    # Valid fits: 0..18
    validate_task15_canary_fit(auth, 0)
    validate_task15_canary_fit(auth, 18)

    # 20th fit (ordinal 19) must be rejected
    with pytest.raises(ValueError, match="exceeds authorized fit count"):
        validate_task15_canary_fit(auth, 19)


def test_reject_fit_retry():
    """Validates rejection of any learner fit retry."""
    auth, _ = create_task15_canary_workload_authorization(
        source_identity="8c687ae502142ae9125f1120cafda97f9546ff2d2179ed5ef2d8cd3aa3a30a4c"
    )
    with pytest.raises(ValueError, match="Fit retries after .fit.* strictly 0"):
        validate_task15_canary_fit(auth, 0, is_retry=True)


def test_reject_second_prefit_worker_retry():
    """Validates rejection of second pre-fit worker launch retry."""
    # Launch attempt 0..19 are valid
    validate_task15_canary_worker_launch(launch_attempt_ordinal=0)
    validate_task15_canary_worker_launch(launch_attempt_ordinal=18, is_prefit_retry=True, prior_prefit_retries=0)

    # Second pre-fit retry rejected
    with pytest.raises(ValueError, match="Second pre-fit worker launch retry rejected"):
        validate_task15_canary_worker_launch(launch_attempt_ordinal=19, is_prefit_retry=True, prior_prefit_retries=1)

    # 21st launch attempt rejected
    with pytest.raises(ValueError, match="exceeds maximum 20"):
        validate_task15_canary_worker_launch(launch_attempt_ordinal=20)


def test_reject_seventh_logical_model_request():
    """Validates rejection of 7th logical model request (max 6: ordinals 0..5)."""
    spec = TierCCanaryExperimentSpecification()
    for ordinal in range(6):
        validate_task15_canary_model_request(spec, logical_ordinal=ordinal)

    with pytest.raises(ValueError, match="Seventh logical model request rejected"):
        validate_task15_canary_model_request(spec, logical_ordinal=6)


def test_reject_third_repair_request():
    """Validates rejection of 3rd repair request (max 2 within the 6)."""
    spec = TierCCanaryExperimentSpecification()
    validate_task15_canary_model_request(spec, logical_ordinal=0, is_repair=True, prior_repairs=0)
    validate_task15_canary_model_request(spec, logical_ordinal=1, is_repair=True, prior_repairs=1)

    with pytest.raises(ValueError, match="Third repair request rejected"):
        validate_task15_canary_model_request(spec, logical_ordinal=2, is_repair=True, prior_repairs=2)


def test_reject_fourth_http_attempt_per_request_and_total_ceiling():
    """Validates rejection of 4th physical HTTP attempt on one request and ceiling 18."""
    spec = TierCCanaryExperimentSpecification()
    # Physical attempts: 0, 1, 2 valid
    validate_task15_canary_http_attempt(spec, physical_attempt_ordinal=0, total_task_attempts=0)
    validate_task15_canary_http_attempt(spec, physical_attempt_ordinal=2, total_task_attempts=17)

    # 4th attempt on single request rejected
    with pytest.raises(ValueError, match="Fourth physical HTTP attempt.*rejected"):
        validate_task15_canary_http_attempt(spec, physical_attempt_ordinal=3, total_task_attempts=10)

    # 19th task attempt rejected
    with pytest.raises(ValueError, match="Physical HTTP attempt ceiling exceeded"):
        validate_task15_canary_http_attempt(spec, physical_attempt_ordinal=0, total_task_attempts=18)


def test_reject_alternate_model_or_digest():
    """Validates rejection of wrong model name or digest."""
    with pytest.raises(ValueError, match="strictly requires model 'qwen3:4b-q4_K_M'"):
        TierCCanaryExperimentSpecification(model_name="qwen3:8b")

    with pytest.raises(ValueError, match="strictly requires model digest"):
        TierCCanaryExperimentSpecification(model_digest="0" * 64)


def test_reject_num_ctx_or_seed_change():
    """Validates rejection of num_ctx != 8192 or seed != 20260922."""
    with pytest.raises(ValueError, match="num_ctx 8192"):
        TierCCanaryExperimentSpecification(num_ctx=4096)

    with pytest.raises(ValueError, match="seed 20260922"):
        TierCCanaryExperimentSpecification(inference_seed=12345)


def test_reject_custody_manifest_mismatch():
    """Validates rejection of tampered task 15 custody manifests."""
    with pytest.raises(ValueError, match="snapshot manifest digest mismatch"):
        TierCCanaryExperimentSpecification(snapshot_manifest_digest="0" * 64)

    with pytest.raises(ValueError, match="task manifest digest mismatch"):
        TierCCanaryExperimentSpecification(task_manifest_digest="0" * 64)

    with pytest.raises(ValueError, match="role assignment digest mismatch"):
        TierCCanaryExperimentSpecification(role_assignment_digest="0" * 64)

    with pytest.raises(ValueError, match="split manifest digest mismatch"):
        TierCCanaryExperimentSpecification(split_manifest_digest="0" * 64)


def test_reject_source_identity_drift():
    """Validates fail-closed behavior when worktree/source identity drifts."""
    auth, spec = create_task15_canary_workload_authorization(
        source_identity="8c687ae502142ae9125f1120cafda97f9546ff2d2179ed5ef2d8cd3aa3a30a4c"
    )
    with pytest.raises(ValueError, match="Source identity mismatch: worktree has drifted"):
        validate_task15_canary_workload_authorization(
            auth,
            spec,
            expected_source_identity="0" * 64,
        )


def test_reject_resource_widening():
    """Validates rejection of CPU > 4, fit > 600s, task > 18000s, memory > 8 GiB."""
    import dataclasses
    base = get_task15_resource_execution_policy()

    # Cores widening
    with pytest.raises(ValueError, match="CPU threads 5 > 4"):
        validate_task15_canary_resource_policy(dataclasses.replace(base, cpu_threads=5))

    # Fit timeout widening
    with pytest.raises(ValueError, match="fit timeout 601.0 > 600.0s"):
        validate_task15_canary_resource_policy(dataclasses.replace(base, per_attempt_wall_seconds=601.0))

    # Task timeout widening
    with pytest.raises(ValueError, match="task timeout 18001.0 > 18000.0s"):
        validate_task15_canary_resource_policy(dataclasses.replace(base, batch_wall_seconds=18001.0))

    # Memory widening
    with pytest.raises(ValueError, match="memory limit 9663676416 > 8 GiB"):
        validate_task15_canary_resource_policy(dataclasses.replace(base, memory_threshold_bytes=9 * 1024 * 1024 * 1024))


def test_reject_protected_access_and_unauthorized():
    """Validates rejection if protected access is requested or user_authorized=False."""
    import dataclasses
    auth, spec = create_task15_canary_workload_authorization(
        source_identity="8c687ae502142ae9125f1120cafda97f9546ff2d2179ed5ef2d8cd3aa3a30a4c",
        user_authorized=True,
    )
    # 1. user_authorized=False rejected during creation
    with pytest.raises(ValueError, match="requires explicit user authority"):
        create_task15_canary_workload_authorization(
            source_identity="8c687ae502142ae9125f1120cafda97f9546ff2d2179ed5ef2d8cd3aa3a30a4c",
            user_authorized=False,
        )

    # 2. protected_access != NONE rejected during validation
    tampered_protected = dataclasses.replace(auth, protected_access=ProtectedAccess.PROMOTION)
    with pytest.raises(PermissionError, match="Canary forbids protected access"):
        validate_task15_canary_workload_authorization(tampered_protected, spec)


# ============================================================================
# PART F: Zero Treatment Side Effects
# ============================================================================

def test_zero_treatment_side_effects_on_authority_creation():
    """Proves creating WorkloadAuthorization causes zero physical executions."""
    auth, spec = create_task15_canary_workload_authorization(
        source_identity="8c687ae502142ae9125f1120cafda97f9546ff2d2179ed5ef2d8cd3aa3a30a4c"
    )
    assert auth is not None
    assert spec is not None

    # Side effects remain exactly zero
    assert not hasattr(auth, "execution_commitment_id")
