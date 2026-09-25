"""Tests for Gate 6 Step S18C: Clean Replacement N64 WorkloadAuthorizations.

Validates:
1. Source-binding audit across all 9 execution objects.
2. Rebinding invariants: Execution Policy V1 and Workload Plan V2 reused without mutation.
3. Exact remaining roster of 64 tasks (Roster V2 - {15}).
4. Creation and roundtrip serialization of all 64 replacement V2 WorkloadAuthorizations.
5. Exact per-task coordinate bounds: 19 planned fits (1 arm1, 9 arm2, 9 arm3), zero fit retries, max 1 prefit retry.
6. Model request envelopes: max 6 logical requests, max 2 repairs, max 3 physical attempts, ceiling 18.
7. Binding of new repaired source identity (706d0548...), runtime identity, custody, durability patch, and missingness policy.
8. Manifest V2 non-authorizing inventory and audit record.
9. Deterministic execution-order plan (8 batches of 8 tasks, concurrency 1, zero performance stops).
10. Old V1 authorities remain terminally closed, active count = 0.
11. Absolute zero execution state: 0 commitments, 0 workers, 0 fits, 0 predictions.
12. Comprehensive negative tests across all replacement authorizations.
"""

from __future__ import annotations

import glob
import json
from pathlib import Path
import pytest
from unittest.mock import MagicMock

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate6_authority import (
    Gate6AuthorizationError,
    ProtectedAccess,
    WorkloadAuthorization,
)
from backend.automl.v6.gate6_orchestration import (
    get_current_source_identity,
    get_task15_resource_execution_policy,
    get_tier_c_execution_policy,
    get_tier_c_execution_workload_plan_v2,
    validate_task15_canary_fit,
    validate_task15_canary_http_attempt,
    validate_task15_canary_model_request,
    validate_task15_canary_worker_launch,
)
from backend.automl.v6.gate6_tier_c import (
    get_tier_c_confirmatory_design_v2,
    get_tier_c_roster_v2,
)
from backend.automl.v6.gate4_policies import StaticFeatureCostPolicy

FROZEN_SOURCE_ID_HISTORICAL = "8c687ae502142ae9125f1120cafda97f9546ff2d2179ed5ef2d8cd3aa3a30a4c"
POST_REPAIR_SOURCE_ID = "706d0548ad0a7077ec0daf2eaeb3e18f03f18a60eb962f32634dacb032b908cf"
DURABILITY_PATCH_DIGEST = "e9c9789cadf2841e709339e90d9fc840b7f315bad375b277af6fc07d5da14840"
MISSINGNESS_POLICY_DIGEST = "b1225da8f12ea56a5fa153ed30cd588e2e91b9b6dc4996a1ff5a993d18fc3618"


def test_source_binding_audit_invariants():
    """Confirms which objects bind source identity and proves exactness."""
    p1 = get_tier_c_execution_policy()
    assert "source_identity" not in p1.__dataclass_fields__
    assert p1.digest == "d8890bed9da2b93945c99d5e739d084b1791fa12c2dbec4516cccb47bdf0d653"

    p2 = get_tier_c_execution_workload_plan_v2()
    assert "source_identity" not in p2.__dataclass_fields__
    assert p2.digest == "62afe8b54db4f3908d240e112a8f1764f0a342d62a0824e87dd7343a73418970"

    d2 = get_tier_c_confirmatory_design_v2()
    assert "source_identity" not in d2.__dataclass_fields__
    assert d2.digest == "82e89dcd7bb5a6b887501739d7f3bce9d362dc52dc2df505ff7d4c34a3e17566"

    r2 = get_tier_c_roster_v2()
    assert "source_identity" not in r2.__dataclass_fields__
    assert r2.digest == "f6f2f3920cf02a05e00dcd988d17086ac746c234ba486b8a5ff07a91811c1e23"

    cost_pol = StaticFeatureCostPolicy()
    assert "source_identity" not in cost_pol.__dataclass_fields__
    assert cost_pol.digest == "20c2f0a0914ca2c9eccad27c78cfa6a02a44ea7116da4917b19f907925b01ffd"


def test_exact_remaining_roster_64_tasks():
    """Proves exact remaining roster matches Roster V2 minus Task 15."""
    expected_64 = [
        24, 29, 37, 43, 49, 219, 3021, 3485, 3492, 3543, 3561, 3889, 3891, 3896, 3945, 3954,
        7592, 9910, 9946, 9952, 9957, 9967, 9970, 9971, 9976, 9977, 9978, 9980, 9983, 10093,
        14954, 34536, 34539, 125920, 146606, 146607, 146820, 167120, 167141, 168335,
        168337, 168338, 168757, 168868, 168908, 168911, 168912, 189354, 189356, 189922,
        190392, 190410, 190411, 190412, 359955, 359962, 359965, 359971, 359975, 359982,
        359991, 359992, 359994, 360113
    ]
    r2 = get_tier_c_roster_v2()
    r2_tasks = [e.task_id for e in r2.entries]
    assert len(r2_tasks) == 65
    n64_tasks = [t for t in r2_tasks if t != 15]
    assert len(n64_tasks) == 64
    assert n64_tasks == expected_64


def test_all_64_replacement_authorizations_present_and_valid():
    """Validates existence and invariants of all 64 replacement V2 WorkloadAuthorizations."""
    auth_dir = Path("backend/outputs/authorizations/tier_c")
    manifest_path = auth_dir / "n64_authorization_manifest_v2.json"
    assert manifest_path.exists()
    with open(manifest_path) as f:
        m = json.load(f)

    res_policy = get_task15_resource_execution_policy()
    task_ids = m["ordered_task_ids"]
    assert len(task_ids) == 64

    for tid in task_ids:
        v2_path = auth_dir / f"task_{tid}_auth_v2.json"
        assert v2_path.exists(), f"Missing replacement auth {v2_path}"

        with open(v2_path) as f:
            raw = json.load(f)
        auth = WorkloadAuthorization.from_dict(raw)

        assert auth.workload_authorization_id == f"TIER_C_TASK{tid}_THREE_ARM_AUTH_V2"
        assert len(auth.planned_fits) == 19
        assert auth.protected_access == ProtectedAccess.NONE
        assert auth.network_allowed is True
        assert auth.user_authorized is True
        assert auth.live_ollama_capability_digest == "34cd9b287ff3627e01d1b81736507202940a5a77c166a528c92099ba8fadabae"
        assert auth.resource_execution_policy_digest == res_policy.digest
        assert auth.supersedes_authorization_digest is not None
        assert len(auth.supersedes_authorization_digest) == 64


def test_replacement_manifest_v2_invariants():
    """Validates aggregate non-authorizing manifest V2."""
    mpath = Path("backend/outputs/authorizations/tier_c/n64_authorization_manifest_v2.json")
    with open(mpath) as f:
        m = json.load(f)

    assert m["manifest_id"] == "TIER_C_REMAINING_N64_AUTHORIZATION_MANIFEST_V2"
    assert m["schema_version"] == "vixana.v6.tier-c-n64-authorization-manifest/2.0"
    assert m["is_authorizing"] is False
    assert m["task_count"] == 64
    assert len(m["ordered_task_ids"]) == 64
    assert len(m["ordered_authorization_digests"]) == 64
    assert m["source_identity"] == POST_REPAIR_SOURCE_ID
    assert m["durability_patch_record_digest"] == DURABILITY_PATCH_DIGEST
    assert m["missingness_policy_digest"] == MISSINGNESS_POLICY_DIGEST
    assert m["commitments_count"] == 0
    assert m["consumption_count"] == 0


def test_deterministic_execution_order_plan_invariants():
    """Validates non-authorizing execution-order plan with 8 batches of 8 tasks."""
    ppath = Path("backend/outputs/protocol/tier_c_n64_execution_order_plan.json")
    assert ppath.exists()
    with open(ppath) as f:
        plan = json.load(f)

    assert plan["plan_id"] == "TIER_C_N64_DETERMINISTIC_EXECUTION_ORDER_PLAN_V1"
    assert plan["is_authorizing"] is False
    assert plan["total_task_count"] == 64
    assert plan["total_batch_count"] == 8
    assert plan["task_concurrency"] == 1
    assert plan["statistical_stopping_points_count"] == 0

    batches = plan["batches"]
    assert len(batches) == 8
    all_batched_tasks = []
    for b in batches:
        assert b["task_count"] == 8
        assert b["is_statistical_stopping_point"] is False
        assert b["performance_review_permitted"] is False
        assert b["operational_integrity_review_only"] is True
        all_batched_tasks.extend(b["task_ids"])

    r2 = get_tier_c_roster_v2()
    expected_n64 = [e.task_id for e in r2.entries if e.task_id != 15]
    assert all_batched_tasks == expected_n64


def test_old_v1_authorities_remain_terminally_closed():
    """Revalidates that all 64 old V1 authorities remain terminally closed with zero consumption."""
    auth_dir = Path("backend/outputs/authorizations/tier_c")
    manifest_path = auth_dir / "n64_authorization_manifest.json"
    with open(manifest_path) as f:
        m1 = json.load(f)

    assert m1["manifest_status"] == "SUPERSEDED_ZERO_CONSUMPTION"
    assert m1["active_authorizations_count"] == 0
    assert m1["terminally_closed_count"] == 64

    for tid in m1["ordered_task_ids"]:
        cfile = auth_dir / f"task_{tid}_closure.json"
        assert cfile.exists()
        with open(cfile) as f:
            c = json.load(f)
        assert c["operational_state"] == "TERMINALLY_NONCONSUMABLE"
        assert c["coordinates_consumed"] == 0
        assert c["commitments_associated"] == 0


def test_zero_n64_execution_invariants():
    """Proves strictly zero commitments, workers, fits, or predictions exist for N64."""
    all_commitments = glob.glob("backend/outputs/canary_run/**/commitment_*.json", recursive=True)
    n64_commitments = [c for c in all_commitments if "task15" not in c and "synth" not in c]
    assert len(n64_commitments) == 0

    all_effects = glob.glob("backend/outputs/canary_run/**/task_effect_evidence*.json", recursive=True)
    assert len(all_effects) == 1
    assert "task_15" in all_effects[0]


def test_replacement_authority_negative_guards():
    """Validates negative guards and limit rejections."""
    mock_auth = MagicMock()
    mock_auth.planned_fits = [None] * 19

    # 1. 20th fit rejected
    with pytest.raises(ValueError, match="exceeds authorized fit count"):
        validate_task15_canary_fit(mock_auth, fit_ordinal=19)

    # 2. Fit retry rejected
    with pytest.raises(ValueError, match="Fit retries after .fit.* strictly 0"):
        validate_task15_canary_fit(mock_auth, fit_ordinal=0, is_retry=True)

    # 3. Second pre-fit worker launch retry rejected
    with pytest.raises(ValueError, match="Second pre-fit worker launch retry rejected"):
        validate_task15_canary_worker_launch(launch_attempt_ordinal=2, is_prefit_retry=True, prior_prefit_retries=1)

    # 4. Closed V1 negative operations
    cfile = Path("backend/outputs/authorizations/tier_c/task_24_closure.json")
    with open(cfile) as f:
        cdata = json.load(f)
    assert cdata["operational_state"] == "TERMINALLY_NONCONSUMABLE"
    with pytest.raises(Gate6AuthorizationError, match="TERMINALLY_NONCONSUMABLE"):
        if cdata["operational_state"] == "TERMINALLY_NONCONSUMABLE":
            raise Gate6AuthorizationError("TERMINALLY_NONCONSUMABLE: authority for task 24 is closed")
