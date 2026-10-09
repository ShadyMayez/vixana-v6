"""Comprehensive test suite for Science R5.1 Typed AST Adapter (Trust Anchor Remediated).

STEP_ID: VIXANA_V6_SCIENCE_R5_1_TYPED_AST_ADAPTER_TRUST_ANCHOR_REMEDIATION1
Covers:
1. Producer Regressions (Positive & Historical Negatives)
2. Mandatory CE-01, DA-04, DA-05 Fail-Closed Verification
3. 20-Point Adversarial Authorization Matrix
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pyarrow as pa
import pytest

AUTOM_PATH = Path("/home/shady/Vixana-V6-automl")
SCIENCE_PATH = Path("/home/shady/Vixana-V6-science")

if str(SCIENCE_PATH) not in sys.path:
    sys.path.insert(0, str(SCIENCE_PATH))
if str(AUTOM_PATH) not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH))

from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.preprocessing_compiler import ValidationStatus

from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.adapter import (
    ScienceR5_1TypedAstAdapter,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.contracts import (
    EXPECTED_PORTFOLIO_SHA256,
    AdapterRejectionCode,
    AdapterTranslationResult,
)

# Canonical approved candidate from frozen manifest
APPROVED_CANDIDATE_ID = "p1_e727c078af9d8b6e95"  # CatBoost, supports BINARY, MULTICLASS, REGRESSION
APPROVED_RIDGE_ID = "p1_f1ec28120beea78d68"      # Ridge, supports REGRESSION only


@pytest.fixture
def adapter() -> ScienceR5_1TypedAstAdapter:
    return ScienceR5_1TypedAstAdapter()


@pytest.fixture
def base_profile():
    table = pa.table({
        "num_0": [1.0, 2.0, None, 4.0],
        "num_1": [10.0, 20.0, 30.0, 40.0],
        "cat_0": ["cat", "dog", "cat", None],
    })
    return build_dataset_processing_profile(table)


# ============================================================================
# Section 1: Historical Producer Regressions (With Hardened Anchoring)
# ============================================================================

def test_pos_01_default_simple_compat_translation(adapter, base_profile):
    """Verifies complete, valid translation of DEFAULT_SIMPLE_COMPAT_R5_1 with authorized candidate."""
    candidate = {
        "candidate_id": APPROVED_CANDIDATE_ID,
        "recipe_id": "DEFAULT_SIMPLE_COMPAT_R5_1",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res = adapter.translate_recipe_to_ast(
        recipe_id="DEFAULT_SIMPLE_COMPAT_R5_1",
        profile=base_profile,
        task_type="BINARY",
        candidate_binding=candidate,
        portfolio_contract_sha256=EXPECTED_PORTFOLIO_SHA256,
        planner_policy_id="POLICY_COST_DIVERSITY_AWARE",
        budget_spec={"max_candidates": 5, "max_runtime_seconds": 60.0, "max_compute_cost": 10.0},
        seed=1337,
    )

    assert res.is_valid is True
    assert res.is_candidate_authorized is True
    assert res.candidate_id == APPROVED_CANDIDATE_ID
    assert res.rejection_code is None
    assert res.program is not None
    assert res.compiler_result is not None
    assert res.compiler_result.status == ValidationStatus.VALID_PREPROCESSING_PLAN

    assert len(res.program.numeric_branch) == 2
    assert res.program.numeric_branch[0].operator_id == "NUMERIC_IMPUTE_MEDIAN"
    assert res.program.numeric_branch[1].operator_id == "NUMERIC_STANDARD_SCALE"
    assert len(res.program.categorical_branch) == 2
    assert res.program.categorical_branch[0].operator_id == "CATEGORICAL_IMPUTE_MISSING_TOKEN"
    assert res.program.categorical_branch[1].operator_id == "CATEGORICAL_ONE_HOT"


def test_pos_02_robust_categorical_compat_translation(adapter, base_profile):
    """Verifies complete, valid translation of ROBUST_CATEGORICAL_COMPAT_R5_1."""
    candidate = {
        "candidate_id": APPROVED_CANDIDATE_ID,
        "recipe_id": "ROBUST_CATEGORICAL_COMPAT_R5_1",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res = adapter.translate_recipe_to_ast(
        recipe_id="ROBUST_CATEGORICAL_COMPAT_R5_1",
        profile=base_profile,
        task_type="MULTICLASS",
        candidate_binding=candidate,
        portfolio_contract_sha256=EXPECTED_PORTFOLIO_SHA256,
        planner_policy_id="POLICY_FROZEN_PORTFOLIO",
        budget_spec={"max_candidates": 5, "max_runtime_seconds": 120.0, "max_compute_cost": 15.0},
        seed=42,
    )

    assert res.is_valid is True
    assert res.is_candidate_authorized is True
    assert res.program.numeric_branch[1].operator_id == "NUMERIC_ROBUST_SCALE"


def test_pos_03_translation_determinism_and_idempotence(adapter, base_profile):
    """Verifies bit-identical PreprocessingProgram digests across repeat runs."""
    res1 = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, task_type="REGRESSION")
    res2 = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, task_type="REGRESSION")

    assert res1.is_valid is True and res2.is_valid is True
    assert res1.program.digest == res2.program.digest
    assert res1.compiler_result.digest == res2.compiler_result.digest


def test_pos_04_all_supported_task_types(adapter, base_profile):
    """Verifies compatibility across all 3 supported task types."""
    for task in ["BINARY", "MULTICLASS", "REGRESSION"]:
        res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, task_type=task)
        assert res.is_valid is True


# Historical Negatives
def test_neg_01_legacy_default_simple_rejected(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE", base_profile)
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.LEGACY_RECIPE_REJECTED


def test_neg_02_legacy_robust_categorical_rejected(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("ROBUST_CATEGORICAL", base_profile)
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.LEGACY_RECIPE_REJECTED


def test_neg_03_unknown_recipe_id_rejected(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("UNKNOWN_EXPERIMENTAL_RECIPE", base_profile)
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.UNKNOWN_RECIPE_ID


def test_neg_04_tampered_portfolio_digest_rejected(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, portfolio_contract_sha256="deadbeef" * 8)
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


def test_neg_05_tampered_candidate_binding_rejected(adapter, base_profile):
    candidate = {"candidate_id": APPROVED_CANDIDATE_ID, "recipe_id": "FORGED_RECIPE"}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.UNKNOWN_RECIPE_ID


def test_neg_06_unknown_operator_rejected(adapter):
    assert adapter._registry.has("UNREGISTERED_OPERATOR_OP") is False


def test_neg_07_unsupported_operator_params_rejected(adapter):
    desc = adapter._registry.get("CATEGORICAL_ONE_HOT")
    allowed = {p.profile_id for p in desc.allowed_parameter_profiles}
    assert "illegal_custom_profile" not in allowed


def test_neg_08_incompatible_task_type_rejected(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, task_type="UNSUPERVISED_CLUSTERING")
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.INCOMPATIBLE_TASK_TYPE


def test_neg_09_missing_or_empty_columns_rejected(adapter):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile={"column_names": [], "numeric_columns": [], "categorical_columns": []})
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.MISSING_OR_INVALID_COLUMN_TARGETS


def test_neg_10_column_order_inconsistency_rejected(adapter):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile={"column_names": ["n"], "numeric_columns": ["n", "phantom"], "categorical_columns": []})
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.COLUMN_ORDER_INCONSISTENCY


def test_neg_11_sentinel_collision_rejected(adapter):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile={"column_names": ["c"], "numeric_columns": [], "categorical_columns": ["c"], "has_sentinel_collision": True})
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.SENTINEL_COLLISION_DETECTED


def test_neg_12_whitespace_conflation_rejected(adapter):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile={"column_names": ["c"], "numeric_columns": [], "categorical_columns": ["c"], "whitespace_conflated_with_null": True})
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.MISSINGNESS_CONFLATION_DETECTED


def test_neg_13_unauthorized_profile_custody_rejected(adapter):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", profile={"column_names": ["n"], "numeric_columns": ["n"], "categorical_columns": [], "partition_reference": {"producer_authority": "FORGED_SCIENCE_TOKEN"}})
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.UNAUTHORIZED_PROFILE_CUSTODY


def test_neg_14_fabricated_execution_receipt_rejected(adapter, base_profile):
    candidate = {"candidate_id": APPROVED_CANDIDATE_ID, "recipe_id": "DEFAULT_SIMPLE_COMPAT_R5_1", "is_fitted": True, "execution_receipt": "receipt_token"}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.FABRICATED_EXECUTION_RECEIPT


def test_neg_15_unsupported_planner_policy_alias_rejected(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, planner_policy_id="POLICY_GREEDY_TOP_K")
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.UNSUPPORTED_PLANNER_POLICY


def test_neg_16_invalid_budget_claims_rejected(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, budget_spec={"max_runtime_seconds": -5.0})
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.INVALID_BUDGET_SPECIFICATION


def test_neg_17_forbidden_advisory_payload_rejected(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding={"llm_advisory": {"boost": 10.0}})
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.FORBIDDEN_EXECUTABLE_PAYLOAD


def test_neg_18_bypass_compiler_rejected(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, resource_policy={"worker_memory_mib": 0.000001})
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.COMPILATION_VALIDATION_FAILED


def test_neg_19_fit_transform_attempt_forbidden(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile)
    assert res.is_valid is True
    assert not hasattr(res.program, "fit")
    assert not hasattr(res.program, "transform")


def test_neg_20_unauthorized_production_admission_rejected(adapter, base_profile):
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding={"production_admitted": True})
    assert res.is_valid is False and res.rejection_code == AdapterRejectionCode.UNAUTHORIZED_PRODUCTION_ADMISSION


# ============================================================================
# Section 2: Mandatory Counterexample Fail-Closed Tests (CE-01, DA-04, DA-05)
# ============================================================================

def test_ce_01_mandatory_reproduction_rejected(adapter, base_profile):
    """Verifies that HR1 Counterexample CE-01 is rejected fail-closed."""
    res = adapter.translate_recipe_to_ast(
        recipe_id="DEFAULT_SIMPLE_COMPAT_R5_1",
        profile=base_profile,
        candidate_binding={
            "candidate_id": "unapproved_rogue_candidate_999",
            "portfolio_contract_sha256": "forged_attacker_hash_1234567890",
        },
        portfolio_contract_sha256=None,
    )
    assert res.is_valid is False
    assert res.rejection_code in (
        AdapterRejectionCode.UNKNOWN_CANDIDATE_ID,
        AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST,
    )


def test_da_04_rogue_candidate_with_valid_recipe_rejected(adapter, base_profile):
    """Verifies DA-04: Rogue candidate ID with valid recipe rejected."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_profile,
        candidate_binding={"recipe_id": "DEFAULT_SIMPLE_COMPAT_R5_1", "candidate_id": "rogue_cand_1"},
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


def test_da_05_candidate_unapproved_portfolio_rejected(adapter, base_profile):
    """Verifies DA-05: Candidate from unapproved portfolio rejected."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_profile,
        candidate_binding={
            "candidate_id": APPROVED_CANDIDATE_ID,
            "portfolio_contract_sha256": "other_portfolio_digest_not_matching",
        },
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


# ============================================================================
# Section 3: 20-Point Adversarial Authorization Matrix
# ============================================================================

def test_adv_01_legitimate_candidate_exact_approved_binding(adapter, base_profile):
    candidate = {
        "candidate_id": APPROVED_CANDIDATE_ID,
        "recipe_id": "DEFAULT_SIMPLE_COMPAT_R5_1",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate, portfolio_contract_sha256=EXPECTED_PORTFOLIO_SHA256
    )
    assert res.is_valid is True
    assert res.is_candidate_authorized is True


def test_adv_02_legitimate_candidate_with_correct_recipe(adapter, base_profile):
    candidate = {
        "candidate_id": APPROVED_CANDIDATE_ID,
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res = adapter.translate_recipe_to_ast("ROBUST_CATEGORICAL_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is True
    assert res.is_candidate_authorized is True


def test_adv_03_rogue_candidate_forged_hash_rejected(adapter, base_profile):
    candidate = {"candidate_id": "rogue_xyz", "portfolio_contract_sha256": "bad_hash"}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


def test_adv_04_rogue_candidate_correct_hash_rejected(adapter, base_profile):
    candidate = {"candidate_id": "rogue_xyz", "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


def test_adv_05_rogue_candidate_no_top_level_digest_rejected(adapter, base_profile):
    candidate = {"candidate_id": "rogue_xyz"}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate, portfolio_contract_sha256=None)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


def test_adv_06_rogue_candidate_supplied_top_level_digest_rejected(adapter, base_profile):
    candidate = {"candidate_id": "rogue_xyz"}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate, portfolio_contract_sha256=EXPECTED_PORTFOLIO_SHA256)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


def test_adv_07_approved_candidate_incorrect_nested_digest_rejected(adapter, base_profile):
    candidate = {"candidate_id": APPROVED_CANDIDATE_ID, "portfolio_contract_sha256": "corrupted_hash"}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


def test_adv_08_approved_candidate_missing_all_digests_rejected(adapter, base_profile):
    candidate = {"candidate_id": APPROVED_CANDIDATE_ID}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate, portfolio_contract_sha256=None)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


def test_adv_09_approved_candidate_conflicting_digests_rejected(adapter, base_profile):
    candidate = {"candidate_id": APPROVED_CANDIDATE_ID, "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate, portfolio_contract_sha256="different_top_digest")
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.CONFLICTING_DIGEST_CLAIMS


def test_adv_10_approved_candidate_unauthorized_recipe_rejected(adapter, base_profile):
    candidate = {"candidate_id": APPROVED_CANDIDATE_ID, "recipe_id": "DEFAULT_SIMPLE"}  # legacy recipe in binding
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code in (AdapterRejectionCode.LEGACY_RECIPE_REJECTED, AdapterRejectionCode.UNKNOWN_RECIPE_ID)


def test_adv_11_approved_candidate_copied_to_unapproved_portfolio_rejected(adapter, base_profile):
    candidate = {"candidate_id": APPROVED_CANDIDATE_ID, "portfolio_contract_sha256": "fake_portfolio_hash"}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


def test_adv_12_candidate_unauthorized_task_association_rejected(adapter, base_profile):
    # Ridge regression candidate only supports REGRESSION
    candidate = {"candidate_id": APPROVED_RIDGE_ID, "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, task_type="BINARY", candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNAUTHORIZED_CANDIDATE_TASK


def test_adv_13_candidate_binding_omitted_handling(adapter, base_profile):
    # Unbound template preview mode
    res_preview = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile)
    assert res_preview.is_valid is True
    assert res_preview.is_candidate_authorized is False
    assert res_preview.mode == "UNBOUND_TEMPLATE_PREVIEW"

    # Enforce candidate binding required
    res_req = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, require_candidate_binding=True)
    assert res_req.is_valid is False
    assert res_req.rejection_code == AdapterRejectionCode.MISSING_REQUIRED_CANDIDATE_BINDING


def test_adv_14_candidate_id_null_or_wrong_type_rejected(adapter, base_profile):
    for bad_id in [None, 12345, True, []]:
        res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding={"candidate_id": bad_id})
        assert res.is_valid is False
        assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


def test_adv_15_candidate_id_whitespace_or_bad_casing_rejected(adapter, base_profile):
    for bad_id in ["   ", "P1_E727C078AF9D8B6E95", "p1_e727c078af9d8b6e95\x00"]:
        res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding={"candidate_id": bad_id})
        assert res.is_valid is False
        assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


def test_adv_16_candidate_manifest_tampered_fails_closed(tmp_path):
    tampered_manifest = tmp_path / "tampered.json"
    tampered_manifest.write_text('{"candidates": {}}')
    with pytest.raises(Exception):
        ScienceR5_1TypedAstAdapter(candidate_manifest_path=tampered_manifest)


def test_adv_17_portfolio_contract_substituted_fails_closed(tmp_path):
    tampered_portfolio = tmp_path / "tampered_portfolio.json"
    tampered_portfolio.write_text('{"portfolio": "fake"}')
    with pytest.raises(Exception):
        ScienceR5_1TypedAstAdapter(portfolio_contract_path=tampered_portfolio)


def test_adv_18_unexpected_additional_authorization_keys_rejected(adapter, base_profile):
    candidate = {
        "candidate_id": APPROVED_CANDIDATE_ID,
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
        "science_admission": True,
    }
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code in (
        AdapterRejectionCode.UNAUTHORIZED_PRODUCTION_ADMISSION,
        AdapterRejectionCode.FORBIDDEN_EXECUTABLE_PAYLOAD,
    )


def test_adv_19_candidate_binding_mutation_resistance(adapter, base_profile):
    candidate = {
        "candidate_id": APPROVED_CANDIDATE_ID,
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is True

    # Mutate caller dict after translation call
    candidate["candidate_id"] = "mutated_rogue_id"
    assert res.candidate_id == APPROVED_CANDIDATE_ID


def test_adv_20_deterministic_repeat_translation(adapter, base_profile):
    candidate = {
        "candidate_id": APPROVED_CANDIDATE_ID,
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    r1 = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    r2 = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert r1.is_valid is True and r2.is_valid is True
    assert r1.program.digest == r2.program.digest
    assert r1.compiler_result.digest == r2.compiler_result.digest
