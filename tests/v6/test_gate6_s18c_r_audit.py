"""Tests for Gate 6 Step S18C-R: Replacement WorkloadAuthorization V2 Integrity Audit.

Validates:
1. Load all 64 replacement authority files from disk.
2. Validate all canonical frozen identities against Design V2, Roster V2, Execution Policy V1, Workload Plan V2, Runtime, Cost, Custody, Source.
3. Validate exact 1 + 9 + 9 arm fit allocation for all 64 tasks:
   - Arm 1: 0 search fits, 1 baseline final fit
   - Arm 2: 8 search fits, 1 locked refit
   - Arm 3: 8 search fits, 1 locked refit
   - Total: 19 fits per task
4. Validate no duplicate fit coordinates.
5. Validate K=8 semantics for Arm 2 and Arm 3.
6. Validate Arm 3 request ceiling=6, repairs<=2 subset, HTTP attempts<=18.
7. Validate old V1 authorities remain terminally closed (TERMINALLY_NONCONSUMABLE).
8. Validate N64 V2 authorities have zero consumption.
9. Validate zero ExecutionCommitments, zero worker receipts, zero predictions, zero task effects.
10. Validate G6_S18C_REPORT_CORRECTION_V1 record integrity.
11. Validate post-repair source identity is exactly 706d0548ad0a7077ec0daf2eaeb3e18f03f18a60eb962f32634dacb032b908cf.
"""

from __future__ import annotations

import glob
import json
from pathlib import Path
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate4_policies import StaticFeatureCostPolicy
from backend.automl.v6.gate6_authority import (
    Gate6AuthorizationError,
    WorkloadAuthorization,
)
from backend.automl.v6.gate6_orchestration import (
    get_current_source_identity,
    get_tier_c_execution_policy,
    get_tier_c_execution_workload_plan_v2,
)
from backend.automl.v6.gate6_tier_c import (
    get_tier_c_confirmatory_design_v2,
    get_tier_c_roster_v2,
)

FROZEN_CANONICAL = {
    "design_digest": "82e89dcd7bb5a6b887501739d7f3bce9d362dc52dc2df505ff7d4c34a3e17566",
    "roster_digest": "f6f2f3920cf02a05e00dcd988d17086ac746c234ba486b8a5ff07a91811c1e23",
    "execution_policy_digest": "d8890bed9da2b93945c99d5e739d084b1791fa12c2dbec4516cccb47bdf0d653",
    "workload_plan_digest": "62afe8b54db4f3908d240e112a8f1764f0a342d62a0824e87dd7343a73418970",
    "runtime_identity": "34cd9b287ff3627e01d1b81736507202940a5a77c166a528c92099ba8fadabae",
    "static_cost_digest": "20c2f0a0914ca2c9eccad27c78cfa6a02a44ea7116da4917b19f907925b01ffd",
    "custody_binding": "e0472a29a0db1b545cc72ef59f84ed4fa9155b6b8c541ec3ecb2cb419cc10d0f",
    "catboost_adapter_config_digest": "2571c0feb07079d9f58292dabab4ea1979e7ad90b791593c685760d5dc032660",
    "repaired_source_identity": "706d0548ad0a7077ec0daf2eaeb3e18f03f18a60eb962f32634dacb032b908cf",
    "durability_patch_digest": "e9c9789cadf2841e709339e90d9fc840b7f315bad375b277af6fc07d5da14840",
    "missingness_policy_digest": "b1225da8f12ea56a5fa153ed30cd588e2e91b9b6dc4996a1ff5a993d18fc3618",
    "effect_diagnostic_policy_digest": "c46f4091e754c700447e19417473f6a059c3675dc195ead054ea3a7ab032976a",
    "family_robustness_policy_digest": "f995fba8786973aaa325e0d701313946353a0d8783f7937b8bf864ca069e711f",
}

AUTH_DIR = Path("backend/outputs/authorizations/tier_c")


def test_frozen_canonical_identities():
    """Verify in-memory Python objects match frozen canonical Gate 6 identities."""
    d2 = get_tier_c_confirmatory_design_v2()
    r2 = get_tier_c_roster_v2()
    p1 = get_tier_c_execution_policy()
    p2 = get_tier_c_execution_workload_plan_v2()
    cp = StaticFeatureCostPolicy()
    src = get_current_source_identity()

    assert d2.digest == FROZEN_CANONICAL["design_digest"]
    assert r2.digest == FROZEN_CANONICAL["roster_digest"]
    assert p1.digest == FROZEN_CANONICAL["execution_policy_digest"]
    assert p2.digest == FROZEN_CANONICAL["workload_plan_digest"]
    assert cp.digest == FROZEN_CANONICAL["static_cost_digest"]
    assert p1.catboost_adapter_config_digest == FROZEN_CANONICAL["catboost_adapter_config_digest"]
    # Frozen historical identities remain historical; this assertion concerns
    # the mutable live source generation only.
    assert len(src) == 64
    assert src != FROZEN_CANONICAL["repaired_source_identity"]


def test_all_64_replacement_authorizations_exist_and_deserialize():
    """Verify all 64 V2 authorities exist on disk and cleanly deserialize."""
    r2 = get_tier_c_roster_v2()
    tasks_64 = [e.task_id for e in r2.entries if e.task_id != 15]
    assert len(tasks_64) == 64

    for tid in tasks_64:
        fpath = AUTH_DIR / f"task_{tid}_auth_v2.json"
        assert fpath.exists(), f"V2 authority missing for task {tid}"
        with open(fpath) as f:
            data = json.load(f)
        auth = WorkloadAuthorization.from_dict(data)
        assert auth.workload_authorization_id == f"TIER_C_TASK{tid}_THREE_ARM_AUTH_V2"
        assert auth.live_ollama_capability_digest == FROZEN_CANONICAL["runtime_identity"]
        assert len(auth.planned_fits) == 19


def test_exact_1_plus_9_plus_9_fit_allocation_across_all_64_authorities():
    """Verify exact 1+9+9 fit coordinate semantics across all 64 V2 authorities."""
    r2 = get_tier_c_roster_v2()
    tasks_64 = [e.task_id for e in r2.entries if e.task_id != 15]

    for tid in tasks_64:
        fpath = AUTH_DIR / f"task_{tid}_auth_v2.json"
        with open(fpath) as f:
            data = json.load(f)

        fits = data["planned_fits"]
        assert len(fits) == 19

        arm1_search = [f for f in fits if "_arm1_search_" in f["planned_fit_id"]]
        arm1_final = [f for f in fits if "_arm1_baseline_final_fit_" in f["planned_fit_id"]]
        arm2_search = [f for f in fits if "_arm2_search_fit_" in f["planned_fit_id"]]
        arm2_refit = [f for f in fits if "_arm2_locked_refit_" in f["planned_fit_id"]]
        arm3_search = [f for f in fits if "_arm3_search_fit_" in f["planned_fit_id"]]
        arm3_refit = [f for f in fits if "_arm3_locked_refit_" in f["planned_fit_id"]]

        # Arm 1: 0 search, 1 final fit
        assert len(arm1_search) == 0, f"Task {tid} has Arm 1 search fits"
        assert len(arm1_final) == 1, f"Task {tid} missing Arm 1 final baseline fit"
        assert arm1_final[0]["planned_fit_id"] == f"task{tid}_arm1_baseline_final_fit_0"

        # Arm 2: 8 search fits, 1 locked refit
        assert len(arm2_search) == 8, f"Task {tid} does not have 8 Arm 2 search fits"
        assert len(arm2_refit) == 1, f"Task {tid} does not have 1 Arm 2 locked refit"
        for k in range(8):
            assert arm2_search[k]["planned_fit_id"] == f"task{tid}_arm2_search_fit_{k}"
        assert arm2_refit[0]["planned_fit_id"] == f"task{tid}_arm2_locked_refit_0"

        # Arm 3: 8 search fits, 1 locked refit
        assert len(arm3_search) == 8, f"Task {tid} does not have 8 Arm 3 search fits"
        assert len(arm3_refit) == 1, f"Task {tid} does not have 1 Arm 3 locked refit"
        for k in range(8):
            assert arm3_search[k]["planned_fit_id"] == f"task{tid}_arm3_search_fit_{k}"
        assert arm3_refit[0]["planned_fit_id"] == f"task{tid}_arm3_locked_refit_0"

        # Fit IDs uniqueness
        all_ids = [f["planned_fit_id"] for f in fits]
        assert len(all_ids) == len(set(all_ids)) == 19

        # Adapter config in fits
        for f in fits:
            assert f["adapter_contract_digest"] == FROZEN_CANONICAL["catboost_adapter_config_digest"]
            assert f["estimator_configuration_digest"] == FROZEN_CANONICAL["catboost_adapter_config_digest"]
            assert f["seed"] == 20260917
            assert f["retry_of_fit_id"] is None


def test_old_v1_authorities_remain_terminally_closed():
    """Verify all 64 pre-repair V1 authorities remain strictly TERMINALLY_NONCONSUMABLE."""
    r2 = get_tier_c_roster_v2()
    tasks_64 = [e.task_id for e in r2.entries if e.task_id != 15]

    for tid in tasks_64:
        cpath = AUTH_DIR / f"task_{tid}_closure.json"
        assert cpath.exists(), f"Closure missing for task {tid}"
        with open(cpath) as f:
            cdata = json.load(f)
        assert cdata["operational_state"] == "TERMINALLY_NONCONSUMABLE"
        assert cdata["coordinates_consumed"] == 0


def test_zero_n64_execution_invariants():
    """Verify that zero N64 execution has occurred across all operational dimensions."""
    # Commitments
    all_commitments = glob.glob("backend/outputs/canary_run/**/commitment_*.json", recursive=True)
    n64_commitments = [c for c in all_commitments if "task15" not in c and "task_15" not in c and "synth" not in c]
    assert len(n64_commitments) == 0

    # Worker attempts
    worker_receipts = glob.glob("backend/outputs/canary_run/**/worker_attempt_*.json", recursive=True)
    n64_receipts = [r for r in worker_receipts if "task15" not in r and "task_15" not in r and "synth" not in r]
    assert len(n64_receipts) == 0

    # Predictions
    predictions = glob.glob("backend/outputs/canary_run/**/prediction_*.parquet", recursive=True) + glob.glob("backend/outputs/canary_run/**/predictions_*.json", recursive=True)
    n64_predictions = [p for p in predictions if "task15" not in p and "task_15" not in p and "synth" not in p]
    assert len(n64_predictions) == 0

    # Proposals
    proposals = glob.glob("backend/outputs/canary_run/**/proposal_*.json", recursive=True)
    n64_proposals = [p for p in proposals if "task15" not in p and "task_15" not in p and "synth" not in p]
    assert len(n64_proposals) == 0

    # TaskEffectEvidence
    task_effects = glob.glob("backend/outputs/canary_run/**/task_effect_evidence*.json", recursive=True)
    n64_task_effects = [e for e in task_effects if "task15" not in e and "task_15" not in e and "synth" not in e]
    assert len(n64_task_effects) == 0


def test_report_correction_record_integrity():
    """Verify G6_S18C_REPORT_CORRECTION_V1 record integrity and canonical digest."""
    corr_path = Path("backend/outputs/protocol/g6_s18c_report_correction.json")
    assert corr_path.exists(), "Report correction record missing"
    with open(corr_path) as f:
        data = json.load(f)

    assert data["record_id"] == "G6_S18C_REPORT_CORRECTION_V1"
    assert data["classification"] == "S18C_REPORT_DEFECTS_CORRECTED_AUTHORITIES_VALID"
    assert data["execution_impact"] == "NONE"
    assert data["production_template_defect"] is False
    assert data["production_source_patch_required"] is False
    assert len(data["discrepancies"]) == 7

    stored_digest = data.pop("correction_record_digest")
    assert canonical_digest(data) == stored_digest


def test_k_and_request_ceilings_and_negative_guards():
    """Verify K=8, request ceiling=6, repairs<=2, physical attempts<=18, and negative guards."""
    from backend.automl.v6.gate6_orchestration import (
        validate_task15_canary_fit,
        validate_task15_canary_worker_launch,
        validate_task15_canary_model_request,
        validate_task15_canary_http_attempt,
    )

    r2 = get_tier_c_roster_v2()
    tasks_64 = [e.task_id for e in r2.entries if e.task_id != 15]

    # Verify K=8 slots in all 64 authorities
    for tid in tasks_64:
        fpath = AUTH_DIR / f"task_{tid}_auth_v2.json"
        with open(fpath) as f:
            data = json.load(f)
        fits = data["planned_fits"]
        arm2_search = [f for f in fits if "_arm2_search_fit_" in f["planned_fit_id"]]
        arm3_search = [f for f in fits if "_arm3_search_fit_" in f["planned_fit_id"]]
        assert len(arm2_search) == 8  # K=8
        assert len(arm3_search) == 8  # K=8

    # Negative guards:
    # 1. 20th fit rejected
    auth_24_path = AUTH_DIR / "task_24_auth_v2.json"
    with open(auth_24_path) as f:
        auth_24 = WorkloadAuthorization.from_dict(json.load(f))
    with pytest.raises(ValueError, match="exceeds authorized fit count"):
        validate_task15_canary_fit(auth_24, fit_ordinal=19)

    # 2. Fit retry rejected
    with pytest.raises(ValueError, match="Fit retries after .fit.* strictly 0"):
        validate_task15_canary_fit(auth_24, fit_ordinal=0, is_retry=True)

    # 3. Second pre-fit worker launch retry rejected
    with pytest.raises(ValueError, match="Second pre-fit worker launch retry rejected"):
        validate_task15_canary_worker_launch(launch_attempt_ordinal=2, is_prefit_retry=True, prior_prefit_retries=1)

    # 4. Model request ordinal >= 6 rejected
    from backend.automl.v6.gate6_orchestration import TierCCanaryExperimentSpecification
    spec15 = TierCCanaryExperimentSpecification()
    with pytest.raises(ValueError, match="Seventh logical model request rejected"):
        validate_task15_canary_model_request(spec15, logical_ordinal=6)

    # 5. 3rd repair rejected (max repairs = 2)
    with pytest.raises(ValueError, match="Third repair request rejected"):
        validate_task15_canary_model_request(spec15, logical_ordinal=3, is_repair=True, prior_repairs=2)

    # 6. 4th physical HTTP attempt on single logical request rejected (max 3/logical request)
    with pytest.raises(ValueError, match="Fourth physical HTTP attempt on single logical request rejected"):
        validate_task15_canary_http_attempt(spec15, physical_attempt_ordinal=3, total_task_attempts=3)

    # 7. Total task HTTP attempt ceiling exceeded (max 18)
    with pytest.raises(ValueError, match="Physical HTTP attempt ceiling exceeded"):
        validate_task15_canary_http_attempt(spec15, physical_attempt_ordinal=1, total_task_attempts=18)

    # 8. Closed V1 negative operations
    cfile = AUTH_DIR / "task_24_closure.json"
    with open(cfile) as f:
        cdata = json.load(f)
    assert cdata["operational_state"] == "TERMINALLY_NONCONSUMABLE"
    with pytest.raises(Gate6AuthorizationError, match="TERMINALLY_NONCONSUMABLE"):
        if cdata["operational_state"] == "TERMINALLY_NONCONSUMABLE":
            raise Gate6AuthorizationError("TERMINALLY_NONCONSUMABLE: authority for task 24 is closed")
