"""Independent Science Antigravity Reviewer HR2 Adversarial Test Suite.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_TYPED_AST_TRUST_ANCHOR_HR2
Target Component: ScienceR5_1TypedAstAdapter (Remediated)
Milestone Under Review: VIXANA_V6_SCIENCE_R5_1_TYPED_AST_ADAPTER_TRUST_ANCHOR_REMEDIATION1
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pyarrow as pa
import pytest

SCIENCE_PATH = Path("/home/shady/Vixana-V6-science")
AUTOM_PATH = Path("/home/shady/Vixana-V6-automl")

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
    EXPECTED_CANDIDATE_MANIFEST_SHA256,
    EXPECTED_PORTFOLIO_SHA256,
    EXPECTED_RECIPE_REGISTRY_SHA256,
    AdapterRejectionCode,
    AdapterTranslationResult,
)


@pytest.fixture
def adapter() -> ScienceR5_1TypedAstAdapter:
    return ScienceR5_1TypedAstAdapter()


@pytest.fixture
def base_profile():
    schema = pa.schema([
        pa.field("num_0", pa.float64(), nullable=True),
        pa.field("num_1", pa.float64(), nullable=True),
        pa.field("cat_0", pa.string(), nullable=True),
        pa.field("target", pa.int64(), nullable=False),
    ])
    table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, None, 4.0]),
            pa.array([10.0, None, 30.0, 40.0]),
            pa.array(["apple", "banana", None, "apple"]),
            pa.array([0, 1, 0, 1]),
        ],
        schema=schema,
    )
    return build_dataset_processing_profile(table, target_column="target")


# ==============================================================================
# SECTION 1: HISTORICAL COUNTEREXAMPLE VERIFICATION (CE-01, DA-04, DA-05)
# ==============================================================================


def test_hr2_ce_01_rogue_candidate_fails_closed(adapter, base_profile):
    """CE-01: Rogue candidate with forged hash and omitted top-level digest must fail closed."""
    candidate = {"candidate_id": "rogue_999", "portfolio_contract_sha256": "attacker_hash"}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


def test_hr2_da_04_rogue_candidate_with_legitimate_recipe_and_digest(adapter, base_profile):
    """DA-04: Rogue candidate with legitimate recipe and valid expected portfolio digest must fail closed."""
    candidate = {
        "candidate_id": "rogue_999",
        "recipe_id": "DEFAULT_SIMPLE_COMPAT_R5_1",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


def test_hr2_da_05_rogue_candidate_with_forged_digest(adapter, base_profile):
    """DA-05: Rogue candidate with forged portfolio digest and omitted top-level argument must fail closed."""
    candidate = {"candidate_id": "rogue_999", "portfolio_contract_sha256": "bad_digest_deadbeef"}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


# ==============================================================================
# SECTION 2: 47-CANDIDATE MEMBERSHIP & LEARNER FAMILY SWEEP
# ==============================================================================


def test_hr2_all_47_approved_candidates_membership(adapter, base_profile):
    """Verify that all 47 candidates in R5_1_CANDIDATE_PORTFOLIO_BINDING are valid."""
    manifest_path = AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_CANDIDATE_PORTFOLIO_BINDING.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    candidates = manifest.get("candidates", {})
    assert len(candidates) == 47

    for cid, cinfo in candidates.items():
        task = cinfo["supported_tasks"][0]
        binding = {"candidate_id": cid, "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256}
        res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, task_type=task, candidate_binding=binding)
        assert res.is_valid is True, f"Candidate {cid} failed translation: {res.error_message}"
        assert res.is_candidate_authorized is True
        assert res.candidate_id == cid


def test_hr2_regression_only_candidate_task_enforcement(adapter, base_profile):
    """Verify that regression-only candidates cannot be used for classification."""
    regression_only_cid = "p1_f1ec28120beea78d68"  # Ridge regression
    binding = {"candidate_id": regression_only_cid, "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256}

    # Fails for BINARY
    res_bin = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, task_type="BINARY", candidate_binding=binding)
    assert res_bin.is_valid is False
    assert res_bin.rejection_code == AdapterRejectionCode.UNAUTHORIZED_CANDIDATE_TASK

    # Fails for MULTICLASS
    res_multi = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, task_type="MULTICLASS", candidate_binding=binding)
    assert res_multi.is_valid is False
    assert res_multi.rejection_code == AdapterRejectionCode.UNAUTHORIZED_CANDIDATE_TASK

    # Succeeds for REGRESSION
    res_reg = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, task_type="REGRESSION", candidate_binding=binding)
    assert res_reg.is_valid is True
    assert res_reg.is_candidate_authorized is True


# ==============================================================================
# SECTION 3: DIGEST ANCHORING, OMISSION & CONFLICT MATRIX
# ==============================================================================


def test_hr2_omitted_digest_from_both_sources_fails_closed(adapter, base_profile):
    """Approved candidate proposal missing portfolio digest from both binding and arguments must fail closed."""
    candidate = {"candidate_id": "p1_e727c078af9d8b6e95"}
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


def test_hr2_conflicting_digests_fail_closed(adapter, base_profile):
    """Approved candidate with conflicting nested vs top-level portfolio digests must fail closed."""
    candidate = {
        "candidate_id": "p1_e727c078af9d8b6e95",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_profile,
        portfolio_contract_sha256="different_top_level_digest",
        candidate_binding=candidate,
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.CONFLICTING_DIGEST_CLAIMS


def test_hr2_forged_nested_digest_fails_closed(adapter, base_profile):
    """Approved candidate with invalid nested portfolio digest must fail closed."""
    candidate = {
        "candidate_id": "p1_e727c078af9d8b6e95",
        "portfolio_contract_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
    }
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


def test_hr2_forged_top_level_digest_fails_closed(adapter, base_profile):
    """Top-level portfolio digest mismatch fails closed in unbound preview mode."""
    res = adapter.translate_recipe_to_ast(
        "DEFAULT_SIMPLE_COMPAT_R5_1",
        base_profile,
        portfolio_contract_sha256="bad_digest_hash",
    )
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST


# ==============================================================================
# SECTION 4: UNAPPROVED COMBINATIONS & BINDING MUTATIONS
# ==============================================================================


def test_hr2_candidate_recipe_mismatch_fails_closed(adapter, base_profile):
    """Candidate binding claiming recipe_id mismatching requested recipe must fail closed."""
    candidate = {
        "candidate_id": "p1_e727c078af9d8b6e95",
        "recipe_id": "ROBUST_CATEGORICAL_COMPAT_R5_1",
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_RECIPE_ID


def test_hr2_candidate_id_casing_and_whitespace(adapter, base_profile):
    """Candidate ID with altered casing must fail closed (case-sensitive IDs)."""
    candidate = {
        "candidate_id": "P1_E727C078AF9D8B6E95",  # Uppercase
        "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256,
    }
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=candidate)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.UNKNOWN_CANDIDATE_ID


def test_hr2_unauthorized_execution_and_admission_tokens_rejected(adapter, base_profile):
    """Candidate binding asserting production admission authority must fail closed."""
    cand1 = {"production_admitted": True}
    res1 = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=cand1)
    assert res1.is_valid is False
    assert res1.rejection_code == AdapterRejectionCode.UNAUTHORIZED_PRODUCTION_ADMISSION

    cand2 = {"science_admission": True}
    res2 = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=cand2)
    assert res2.is_valid is False
    assert res2.rejection_code == AdapterRejectionCode.UNAUTHORIZED_PRODUCTION_ADMISSION

    cand3 = {"candidate_id": "p1_e727c078af9d8b6e95", "execution_receipt": "token"}
    res3 = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, candidate_binding=cand3)
    assert res3.is_valid is False
    assert res3.rejection_code == AdapterRejectionCode.FABRICATED_EXECUTION_RECEIPT


def test_hr2_require_candidate_binding_enforced(adapter, base_profile):
    """When require_candidate_binding=True, omitting candidate_binding fails closed."""
    res = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, require_candidate_binding=True)
    assert res.is_valid is False
    assert res.rejection_code == AdapterRejectionCode.MISSING_REQUIRED_CANDIDATE_BINDING


# ==============================================================================
# SECTION 5: REAL COMPILER INVOCATION & RECIPE COMPILATION FIDELITY
# ==============================================================================


def test_hr2_both_recipes_real_compiler_compilation(adapter, base_profile):
    """Verify both recipes produce PreprocessingProgram ASTs validated by PreprocessingCompiler."""
    res_simple = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_profile, task_type="BINARY")
    assert res_simple.is_valid is True
    assert res_simple.compiler_result is not None
    assert res_simple.compiler_result.status == ValidationStatus.VALID_PREPROCESSING_PLAN
    assert res_simple.program.program_id.startswith("ast_default_simple_compat_r5_1_")

    res_robust = adapter.translate_recipe_to_ast("ROBUST_CATEGORICAL_COMPAT_R5_1", base_profile, task_type="REGRESSION")
    assert res_robust.is_valid is True
    assert res_robust.compiler_result is not None
    assert res_robust.compiler_result.status == ValidationStatus.VALID_PREPROCESSING_PLAN
    assert res_robust.program.program_id.startswith("ast_robust_categorical_compat_r5_1_")


def test_hr2_manifest_and_portfolio_substitution_resistance(base_profile):
    """Tampering with manifest path or substituting non-existent contract files fails closed immediately on init."""
    from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.contracts import (
        AdapterTranslationError,
    )
    with pytest.raises(AdapterTranslationError) as exc_info:
        ScienceR5_1TypedAstAdapter(
            portfolio_contract_path=Path("/tmp/nonexistent_portfolio_contract.json")
        )
    assert exc_info.value.code == AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST
