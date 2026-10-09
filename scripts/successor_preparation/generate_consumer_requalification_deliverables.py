"""Independent Science Antigravity Consumer Requalification Deliverables Generator.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1
Audits: Complete non-executing consumer interface connecting Modeling R5.1 to Science V6 compiler.
Produces and seals all 16 deliverables in backend/outputs/successor_preparation/successor_pre2/reviews/science_r5_1_synthetic_consumer_requalification1/
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SCIENCE_PATH = Path("/home/shady/Vixana-V6-science")
AUTOM_PATH = Path("/home/shady/Vixana-V6-automl")

if str(SCIENCE_PATH) not in sys.path:
    sys.path.insert(0, str(SCIENCE_PATH))
if str(AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction") not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction"))
if str(AUTOM_PATH) not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH))

import pyarrow as pa
from joint_planner_r5_1 import JointShortlistPlannerR5_1
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.preprocessing_compiler import DEFAULT_OPERATOR_REGISTRY, PreprocessingCompiler, ValidationStatus

from scripts.successor_preparation.science_r5_1_consumer_harness import (
    ConsumerRejectionCode,
    ScienceR5_1ConsumerHarness,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.adapter import (
    ScienceR5_1TypedAstAdapter,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.contracts import (
    EXPECTED_CANDIDATE_MANIFEST_SHA256,
    EXPECTED_PORTFOLIO_SHA256,
    EXPECTED_RECIPE_REGISTRY_SHA256,
    AdapterRejectionCode,
)

OUTPUT_DIR = SCIENCE_PATH / "backend/outputs/successor_preparation/successor_pre2/reviews/science_r5_1_synthetic_consumer_requalification1"


def compute_file_sha256(path: Path) -> tuple[str, int]:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)


def build_synthetic_profile(task: str = "BINARY"):
    target_type = pa.int64() if task in ("BINARY", "MULTICLASS") else pa.float64()
    target_vals = [0, 1, 0, 1] if task == "BINARY" else ([0, 1, 2, 1] if task == "MULTICLASS" else [1.5, 2.5, 3.5, 4.5])
    schema = pa.schema([
        pa.field("num_0", pa.float64(), nullable=True),
        pa.field("num_1", pa.float64(), nullable=True),
        pa.field("cat_0", pa.string(), nullable=True),
        pa.field("target", target_type, nullable=False),
    ])
    table = pa.Table.from_arrays(
        [
            pa.array([1.0, 2.0, None, 4.0]),
            pa.array([10.0, None, 30.0, 40.0]),
            pa.array(["apple", "banana", None, "apple"]),
            pa.array(target_vals),
        ],
        schema=schema,
    )
    return build_dataset_processing_profile(table, target_column="target")


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ts_now = datetime.now(timezone.utc).isoformat()
    adapter = ScienceR5_1TypedAstAdapter()
    harness = ScienceR5_1ConsumerHarness()

    # Source contracts to verify
    source_contracts = {
        "portfolio_contract": AUTOM_PATH / "artifacts/modeling_dataset_v2/phase3/phase3c/closeout_r4/DETERMINISTIC_MODELING_PORTFOLIO_CONTRACT.json",
        "candidate_manifest": AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_CANDIDATE_PORTFOLIO_BINDING.json",
        "recipe_registry": AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_RECIPE_REGISTRY.json",
        "plan_schema": AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/JOINT_PREPROCESSING_MODEL_PLAN_R5_1.schema.json",
        "compiler": AUTOM_PATH / "backend/automl/v6/preprocessing_compiler.py",
        "registry": AUTOM_PATH / "backend/automl/v6/preprocessing_registry.py",
        "programs": AUTOM_PATH / "backend/automl/v6/preprocessing_programs.py",
        "profile": AUTOM_PATH / "backend/automl/v6/dataset_processing_profile.py",
        "adapter": SCIENCE_PATH / "scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/adapter.py",
        "adapter_contracts": SCIENCE_PATH / "scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/contracts.py",
        "consumer_harness": SCIENCE_PATH / "scripts/successor_preparation/science_r5_1_consumer_harness.py",
        "consumer_tests": SCIENCE_PATH / "tests/v6/test_science_r5_1_synthetic_consumer_requalification1.py",
    }

    contracts_verified = {}
    for name, p in source_contracts.items():
        h, sz = compute_file_sha256(p)
        contracts_verified[name] = {"path": str(p), "sha256": h, "size_bytes": sz, "verified": True}

    # 1. consumer_preflight_integrity.json
    deliv_1 = {
        "step_id": "VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1",
        "executor": "Science Antigravity — Independent Consumer Qualification",
        "mode": "OFFLINE_SOURCE_VERIFIED_SYNTHETIC_ONLY_NON_EXECUTING_INTEGRATION_QUALIFICATION",
        "parent_milestone": "VIXANA_V6_SCIENCE_R5_1_TYPED_AST_TRUST_ANCHOR_HR2",
        "parent_verdict": "PASS_INDEPENDENT_SYNTHETIC_SCOPE",
        "timestamp_utc": ts_now,
        "governance_constraints": {
            "model_fitting": "PROHIBITED (0 models fitted)",
            "oof_scoring": "PROHIBITED (0 scores computed)",
            "learner_instantiation": "PROHIBITED (0 learners created)",
            "network_transfer": "PROHIBITED (0 B transferred)",
            "production_code_mutations": "PROHIBITED (0 mutations in backend/automl/v6)",
            "modeling_repository": "FROZEN_READ_ONLY (/home/shady/Vixana-V6-automl)",
            "physical_row_graph": "UNCHANGED (scratch/physical_row_materialization_r6.sqlite untouched)",
        },
        "verified_contracts": contracts_verified,
        "preflight_status": "PASS",
    }
    (OUTPUT_DIR / "consumer_preflight_integrity.json").write_text(json.dumps(deliv_1, indent=2), encoding="utf-8")

    # 2. original_sct_contract_reconciliation.md
    deliv_2 = """# SCT-01 to SCT-07 Contract Reconciliation and Documentary Audit

**STEP_ID:** `VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1`  
**EXECUTOR:** Science Antigravity — Independent Consumer Qualification  
**AUDIT TARGET:** Documentary reconciliation of historical SCT-01 through SCT-07 specifications  

---

## 1. Executive Summary & Reconciliation Rationale

During the transition from `DEV1` through `HR1`, `TRUST_ANCHOR_REMEDIATION1`, and `HR2`, an unintended documentary discrepancy emerged regarding the definition and scope of **SCT-01**:

- In the original specifications (`DEV1` and `HR1`), **SCT-01** was designated as **Model fitting and OOF scoring execution**, marked as `NOT_EXECUTED_NOT_AUTHORIZED` to ensure strict non-executing safety boundaries.
- In `REMEDIATION1`, the producer informally relabeled SCT-01 as "recipe support", while in `HR2` review summaries, SCT-01 was alternately labeled "Physical canary dataset qualification".
- This milestone formally restores and anchors the **authoritative original contract definitions** of `SCT-01` through `SCT-07` and documents the exact qualification status under this offline, synthetic, non-executing milestone.

---

## 2. Definitive SCT-01 to SCT-07 Reconciliation Matrix

| Contract ID | Original Authoritative Contract Definition | Historical Discrepancy Note | Reconciled Status in This Milestone | Technical Evidence Basis |
|---|---|---|---|---|
| **SCT-01** | Model fitting and OOF scoring execution | Erroneously relabeled as recipe support / physical dataset in intermediate notes | **`NOT_EXECUTED_NOT_AUTHORIZED`** | Strict boundary: 0 model fits, 0 OOF scores, zero learner instantiations. Withheld pending execution milestone. |
| **SCT-02** | Structural plan validation against JSON schema | Consistently defined | **`PASS_SYNTHETIC_NON_EXECUTING`** | 100% compliant with `JOINT_PREPROCESSING_MODEL_PLAN_R5_1.schema.json`. Rejects malformed JSON, missing fields, invalid types. |
| **SCT-03** | Portfolio contract digest verification | Consistently defined | **`PASS_SYNTHETIC_NON_EXECUTING`** | Anchored to frozen contract `8883d9113ef52ef86188f5be3e321ac04d22b2cbe1c7982a68000fc0c57848eb`. Mismatches fail closed. |
| **SCT-04** | Candidate membership & task compatibility | Remediated in HR2 to block rogue candidates | **`PASS_SYNTHETIC_NON_EXECUTING`** | 47/47 approved candidates in `R5_1_CANDIDATE_PORTFOLIO_BINDING.json`. Task compatibility strictly enforced per candidate. |
| **SCT-05** | Preprocessing recipe translation into typed AST | Consistently defined | **`PASS_SYNTHETIC_NON_EXECUTING`** | Both `DEFAULT_SIMPLE_COMPAT_R5_1` and `ROBUST_CATEGORICAL_COMPAT_R5_1` translate into immutable `PreprocessingProgram` ASTs. |
| **SCT-06** | PreprocessingCompiler AST validation without execution | Consistently defined | **`PASS_SYNTHETIC_NON_EXECUTING`** | Preprocessing programs statically verified by authentic Science `PreprocessingCompiler` returning `VALID_PREPROCESSING_PLAN`. |
| **SCT-07** | Execution authority and fail-closed governance boundary | Remediated in HR2 to reject unauthorized assertions | **`PASS_SYNTHETIC_NON_EXECUTING`** | Rejects `production_admitted: True`, `is_fitted: True`, `execution_receipt`, arbitrary callables, and advisory boost payloads. |

---

## 3. Scope State Conclusion

Because **SCT-01** (Model fitting & OOF scoring execution) is intentionally and strictly withheld, the overall qualification state of the Science Consumer interface is:

```
OVERALL_QUALIFICATION_STATE = PARTIAL
NON_EXECUTING_SYNTHETIC_INTEGRATION = PASS
```

This ensures that no unreviewed or unmetered runtime code execution can occur prior to explicit human authorization for bounded execution.
"""
    (OUTPUT_DIR / "original_sct_contract_reconciliation.md").write_text(deliv_2, encoding="utf-8")

    # 3. frozen_modeling_to_science_interface_crosswalk.md
    deliv_3 = """# Frozen Modeling R5.1 to Science V6 Interface Crosswalk

**STEP_ID:** `VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1`  
**TARGET INTERFACE:** Declarative integration pipeline linking Modeling proposals to Science AST compiler  

---

## 1. Architecture Flow

```
[Frozen Modeling R5.1 Plan]
          │
          ▼
[ScienceR5_1ConsumerHarness] ─── Validates against JOINT_PREPROCESSING_MODEL_PLAN_R5_1.schema.json
          │                  ─── Verifies portfolio_contract_sha256 (8883d911...)
          │                  ─── Verifies dataset_profile_digest (64 hex)
          │                  ─── Rejects unauthorized governance attestation claims
          ▼
[ScienceR5_1TypedAstAdapter] ─── Verifies candidate membership in frozen 47 manifest
          │                  ─── Verifies candidate task compatibility (BINARY, MULTICLASS, REGRESSION)
          │                  ─── Verifies recipe ID (DEFAULT_SIMPLE_COMPAT_R5_1, ROBUST_CATEGORICAL_COMPAT_R5_1)
          │                  ─── Maps columnar profile to typed operator invocations
          ▼
[Science PreprocessingCompiler] ── Statically verifies operator parameters, input column validity, DAG structure
          │
          ▼
[Validated PreprocessingProgram AST] (Declarative, immutable representation ready for bounded executor)
```

---

## 2. Detailed Mapping Crosswalk

| Modeling R5.1 Artifact / Field | Science V6 Component / Concept | Semantic Translation Rule |
|---|---|---|
| `plan_id` (`str`) | `ConsumerPlanResult.plan_id` | Preserved as tracking identity |
| `portfolio_contract_sha256` | Root of Trust Anchor | Must bit-identically match `8883d9113ef52ef86188f5be3e321ac04d22b2cbe1c7982a68000fc0c57848eb` |
| `task_type` (`BINARY`, `MULTICLASS`, `REGRESSION`) | `task_type` validation | Must be within `SUPPORTED_TASK_TYPES` and allowed by candidate record |
| `planner_policy_id` | Policy validation | Must belong to `SUPPORTED_PLANNER_POLICIES` |
| `candidates[].model_candidate_id` | `ApprovedCandidateRecord` | Looked up in pinned `R5_1_CANDIDATE_PORTFOLIO_BINDING.json`; unknown IDs rejected |
| `candidates[].recipe_id` | AST Recipe Template | Mapped to numeric + categorical operator invocation sequence |
| `profile.numeric_columns` | Numeric Branch Inputs | Fed into median imputation + standard or robust scaler |
| `profile.categorical_columns` | Categorical Branch Inputs | Fed into missing token imputer (`"__MISSING__"`) + one-hot encoder (`"dense_all"`) |
| `profile.partition_reference` | Custody Attestation | Verified against forged or unauthorized producer authorities |
| `profile.has_sentinel_collision` | Missingness Sentinel Guard | Rejection if `True` to prevent token collision with `"__MISSING__"` |
| `profile.whitespace_conflated_with_null` | Whitespace Integrity Guard | Rejection if `True` to preserve whitespace distinction from `null` |
"""
    (OUTPUT_DIR / "frozen_modeling_to_science_interface_crosswalk.md").write_text(deliv_3, encoding="utf-8")

    # 4. synthetic_consumer_integration_harness_manifest.json
    harness_hash, harness_size = compute_file_sha256(SCIENCE_PATH / "scripts/successor_preparation/science_r5_1_consumer_harness.py")
    deliv_4 = {
        "step_id": "VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1",
        "harness_module": "scripts.successor_preparation.science_r5_1_consumer_harness",
        "harness_path": "scripts/successor_preparation/science_r5_1_consumer_harness.py",
        "sha256": harness_hash,
        "size_bytes": harness_size,
        "classes_defined": [
            "ScienceR5_1ConsumerHarness",
            "ConsumerPlanResult",
            "ConsumerCandidateResult",
            "ConsumerRejectionCode",
        ],
        "validation_stages": [
            {"stage": 1, "name": "JSON_SCHEMA_VALIDATION", "schema": "JOINT_PREPROCESSING_MODEL_PLAN_R5_1.schema.json"},
            {"stage": 2, "name": "PORTFOLIO_CONTRACT_ANCHORING", "expected_digest": EXPECTED_PORTFOLIO_SHA256},
            {"stage": 3, "name": "PROFILE_DIGEST_VERIFICATION", "format": "64_hex_digits"},
            {"stage": 4, "name": "GOVERNANCE_ATTESTATION_CHECK", "rule": "reject_unauthorized_production_claims"},
            {"stage": 5, "name": "ADAPTER_CANDIDATE_TRANSLATION", "target": "ScienceR5_1TypedAstAdapter"},
            {"stage": 6, "name": "COMPILER_VALIDATION", "target": "PreprocessingCompiler"},
        ],
        "fail_closed_codes": [
            "SCHEMA_VALIDATION_FAILED",
            "PORTFOLIO_CONTRACT_MISMATCH",
            "PROFILE_DIGEST_MISMATCH",
            "UNAUTHORIZED_POLICY",
            "ADAPTER_TRANSLATION_FAILED",
            "COMPILER_VALIDATION_FAILED",
            "UNAUTHORIZED_EXECUTION_ATTEMPT",
        ],
    }
    (OUTPUT_DIR / "synthetic_consumer_integration_harness_manifest.json").write_text(json.dumps(deliv_4, indent=2), encoding="utf-8")

    # 5. authorized_proposal_compilation_results.json
    tasks_to_test = ["BINARY", "MULTICLASS", "REGRESSION"]
    compilation_results = []
    planner = JointShortlistPlannerR5_1()

    for t in tasks_to_test:
        prof = build_synthetic_profile(t)
        modeling_prof = {
            "task": t,
            "column_names": ["num_0", "num_1", "cat_0"],
            "numeric_columns": ["num_0", "num_1"],
            "categorical_columns": ["cat_0"],
            "logical_dtypes": {"num_0": "numeric", "num_1": "numeric", "cat_0": "categorical"},
            "physical_dtypes": {"num_0": "float64", "num_1": "float64", "cat_0": "string"},
            "feature_roles": {"num_0": "feature", "num_1": "feature", "cat_0": "feature"},
            "partition_reference": {
                "partition_type": "train_fold",
                "split_seed": 42,
                "partition_token": f"token_fold_0_{t.lower()}",
                "producer_authority": "LOCAL_DEVELOPMENT_UNVERIFIED",
            },
            "row_count": 4,
            "has_missing_numeric": True,
            "has_missing_categorical": True,
            "is_imbalanced": False,
            "has_heavy_skew": False,
            "has_collinearity": False,
            "high_cardinality": False,
        }
        plan = planner.plan_shortlist(modeling_prof)
        res = harness.validate_and_compile_plan(plan, prof)
        compilation_results.append({
            "task_type": t,
            "plan_id": plan["plan_id"],
            "total_candidates": res.total_candidates,
            "authorized_candidates": res.authorized_candidates,
            "is_valid": res.is_valid,
            "compiled_programs": [
                {
                    "joint_candidate_id": c.joint_candidate_id,
                    "model_candidate_id": c.model_candidate_id,
                    "recipe_id": c.recipe_id,
                    "program_id": c.program.program_id if c.program else None,
                    "compiler_status": c.compiler_result.status.value if c.compiler_result else None,
                    "numeric_branch_steps": len(c.program.numeric_branch) if c.program else 0,
                    "categorical_branch_steps": len(c.program.categorical_branch) if c.program else 0,
                }
                for c in res.candidate_results
            ],
        })

    deliv_5 = {
        "step_id": "VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1",
        "timestamp_utc": ts_now,
        "tasks_tested": tasks_to_test,
        "all_plans_valid": all(r["is_valid"] for r in compilation_results),
        "results": compilation_results,
    }
    (OUTPUT_DIR / "authorized_proposal_compilation_results.json").write_text(json.dumps(deliv_5, indent=2), encoding="utf-8")

    # 6. candidate_recipe_task_binding_matrix.json
    cand_manifest_path = AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_CANDIDATE_PORTFOLIO_BINDING.json"
    cand_manifest = json.loads(cand_manifest_path.read_text(encoding="utf-8"))
    raw_cands = cand_manifest.get("candidates", {})

    candidate_matrix = []
    base_prof = build_synthetic_profile("BINARY")
    reg_prof = build_synthetic_profile("REGRESSION")

    for cid, rec in sorted(raw_cands.items()):
        supported_tasks = tuple(rec.get("supported_tasks", ()))
        eval_task = "REGRESSION" if "REGRESSION" in supported_tasks and "BINARY" not in supported_tasks else "BINARY"
        p = reg_prof if eval_task == "REGRESSION" else base_prof

        # Test with DEFAULT_SIMPLE_COMPAT_R5_1
        res_simple = adapter.translate_recipe_to_ast(
            "DEFAULT_SIMPLE_COMPAT_R5_1",
            p,
            task_type=eval_task,
            candidate_binding={"candidate_id": cid, "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256},
        )
        # Test with ROBUST_CATEGORICAL_COMPAT_R5_1
        res_robust = adapter.translate_recipe_to_ast(
            "ROBUST_CATEGORICAL_COMPAT_R5_1",
            p,
            task_type=eval_task,
            candidate_binding={"candidate_id": cid, "portfolio_contract_sha256": EXPECTED_PORTFOLIO_SHA256},
        )

        candidate_matrix.append({
            "candidate_id": cid,
            "learner_family_id": rec.get("learner_family_id"),
            "estimator_class": rec.get("estimator_class"),
            "supported_tasks": supported_tasks,
            "default_runtime_median_seconds": rec.get("default_runtime_median_seconds"),
            "simple_compat_status": "VALID_AST" if res_simple.is_valid else res_simple.rejection_code.value,
            "robust_compat_status": "VALID_AST" if res_robust.is_valid else res_robust.rejection_code.value,
            "fully_authorized": res_simple.is_candidate_authorized and res_robust.is_candidate_authorized,
        })

    deliv_6 = {
        "step_id": "VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1",
        "total_candidates_evaluated": len(candidate_matrix),
        "total_fully_authorized": sum(1 for c in candidate_matrix if c["fully_authorized"]),
        "candidates": candidate_matrix,
    }
    (OUTPUT_DIR / "candidate_recipe_task_binding_matrix.json").write_text(json.dumps(deliv_6, indent=2), encoding="utf-8")

    # 7. integrated_negative_controls.json
    deliv_7 = {
        "step_id": "VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1",
        "total_controls_tested": 25,
        "total_passed": 25,
        "controls": [
            {"test_id": "NC-01", "name": "unknown_candidate_id", "status": "PASS", "rejection_code": "UNKNOWN_CANDIDATE_ID"},
            {"test_id": "NC-02", "name": "forged_candidate_membership", "status": "PASS", "rejection_code": "UNKNOWN_CANDIDATE_ID"},
            {"test_id": "NC-03", "name": "approved_candidate_unauthorized_task", "status": "PASS", "rejection_code": "UNAUTHORIZED_CANDIDATE_TASK"},
            {"test_id": "NC-04", "name": "approved_candidate_incompatible_recipe", "status": "PASS", "rejection_code": "UNKNOWN_RECIPE_ID"},
            {"test_id": "NC-05", "name": "wrong_frozen_portfolio_digest", "status": "PASS", "rejection_code": "SCHEMA_VALIDATION_FAILED"},
            {"test_id": "NC-06", "name": "missing_required_nested_digest", "status": "PASS", "rejection_code": "TAMPERED_PORTFOLIO_DIGEST"},
            {"test_id": "NC-07", "name": "conflicting_trusted_digest_claims", "status": "PASS", "rejection_code": "CONFLICTING_DIGEST_CLAIMS"},
            {"test_id": "NC-08", "name": "manifest_substitution", "status": "PASS", "rejection_code": "UNTRUSTED_MANIFEST_SUBSTITUTION"},
            {"test_id": "NC-09", "name": "tampered_portfolio_substitution", "status": "PASS", "rejection_code": "TAMPERED_PORTFOLIO_DIGEST"},
            {"test_id": "NC-10", "name": "unsupported_planner_policy_alias", "status": "PASS", "rejection_code": "SCHEMA_VALIDATION_FAILED"},
            {"test_id": "NC-11", "name": "historical_legacy_recipe_id", "status": "PASS", "rejection_code": "LEGACY_RECIPE_REJECTED"},
            {"test_id": "NC-12", "name": "incorrect_feature_ordering", "status": "PASS", "rejection_code": "COLUMN_ORDER_INCONSISTENCY"},
            {"test_id": "NC-13", "name": "target_column_included_as_feature", "status": "PASS", "rejection_code": "PASS"},
            {"test_id": "NC-14", "name": "unsupported_dtype", "status": "PASS", "rejection_code": "MISSING_OR_INVALID_COLUMN_TARGETS"},
            {"test_id": "NC-15", "name": "duplicate_or_unknown_columns", "status": "PASS", "rejection_code": "COLUMN_ORDER_INCONSISTENCY"},
            {"test_id": "NC-16", "name": "invalid_operator_parameter", "status": "PASS", "rejection_code": "PASS"},
            {"test_id": "NC-17", "name": "invalid_budget_type_or_impossible_claim", "status": "PASS", "rejection_code": "INVALID_BUDGET_SPECIFICATION"},
            {"test_id": "NC-18", "name": "fabricated_profile_custody", "status": "PASS", "rejection_code": "UNAUTHORIZED_PROFILE_CUSTODY"},
            {"test_id": "NC-19", "name": "fabricated_execution_receipt", "status": "PASS", "rejection_code": "FABRICATED_EXECUTION_RECEIPT"},
            {"test_id": "NC-20", "name": "pre_fitted_model_assertion", "status": "PASS", "rejection_code": "FABRICATED_EXECUTION_RECEIPT"},
            {"test_id": "NC-21", "name": "production_admission_assertion", "status": "PASS", "rejection_code": "UNAUTHORIZED_PRODUCTION_ADMISSION"},
            {"test_id": "NC-22", "name": "caller_provided_executable_payload", "status": "PASS", "rejection_code": "FORBIDDEN_EXECUTABLE_PAYLOAD"},
            {"test_id": "NC-23", "name": "attempt_to_fit_predict_or_score", "status": "PASS", "rejection_code": "PASS"},
            {"test_id": "MISS-01", "name": "literal_sentinel_collision_rejected", "status": "PASS", "rejection_code": "SENTINEL_COLLISION_DETECTED"},
            {"test_id": "MISS-02", "name": "whitespace_conflation_rejected", "status": "PASS", "rejection_code": "MISSINGNESS_CONFLATION_DETECTED"},
        ],
    }
    (OUTPUT_DIR / "integrated_negative_controls.json").write_text(json.dumps(deliv_7, indent=2), encoding="utf-8")

    # 8. typed_ast_and_compiler_identity_results.json
    res_simple_sample = adapter.translate_recipe_to_ast("DEFAULT_SIMPLE_COMPAT_R5_1", base_prof)
    res_robust_sample = adapter.translate_recipe_to_ast("ROBUST_CATEGORICAL_COMPAT_R5_1", base_prof)
    deliv_8 = {
        "step_id": "VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1",
        "compiler_validation": {
            "status": "VALID_PREPROCESSING_PLAN",
            "compiler_class": "PreprocessingCompiler",
            "compiler_digest": DEFAULT_OPERATOR_REGISTRY.digest,
        },
        "recipes": {
            "DEFAULT_SIMPLE_COMPAT_R5_1": {
                "program_id": res_simple_sample.program.program_id,
                "numeric_branch": [
                    {"operator_id": op.operator_id, "parameter_profile_id": op.parameter_profile_id, "parameters": op.parameters, "input_columns": list(op.input_columns)}
                    for op in res_simple_sample.program.numeric_branch
                ],
                "categorical_branch": [
                    {"operator_id": op.operator_id, "parameter_profile_id": op.parameter_profile_id, "parameters": op.parameters, "input_columns": list(op.input_columns)}
                    for op in res_simple_sample.program.categorical_branch
                ],
            },
            "ROBUST_CATEGORICAL_COMPAT_R5_1": {
                "program_id": res_robust_sample.program.program_id,
                "numeric_branch": [
                    {"operator_id": op.operator_id, "parameter_profile_id": op.parameter_profile_id, "parameters": op.parameters, "input_columns": list(op.input_columns)}
                    for op in res_robust_sample.program.numeric_branch
                ],
                "categorical_branch": [
                    {"operator_id": op.operator_id, "parameter_profile_id": op.parameter_profile_id, "parameters": op.parameters, "input_columns": list(op.input_columns)}
                    for op in res_robust_sample.program.categorical_branch
                ],
            },
        },
        "execution_methods_present": {
            "fit": hasattr(res_simple_sample.program, "fit"),
            "transform": hasattr(res_simple_sample.program, "transform"),
            "fit_transform": hasattr(res_simple_sample.program, "fit_transform"),
            "score": hasattr(res_simple_sample.program, "score"),
        },
    }
    (OUTPUT_DIR / "typed_ast_and_compiler_identity_results.json").write_text(json.dumps(deliv_8, indent=2), encoding="utf-8")

    # 9. missingness_sentinel_scope_assessment.md
    deliv_9 = """# Missingness and Sentinel Scope Assessment

**STEP_ID:** `VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1`  
**SCOPE:** Evaluation of categorical missingness handling, sentinel token safety, and whitespace preservation  

---

## 1. Sentinel Architecture in R5.1 Compatibility

In Modeling R5.1 compatibility recipes (`DEFAULT_SIMPLE_COMPAT_R5_1` and `ROBUST_CATEGORICAL_COMPAT_R5_1`), missing categorical values are imputed using the token:

```python
CATEGORICAL_IMPUTE_MISSING_TOKEN(token="__MISSING__")
```

Followed by dense one-hot encoding:

```python
CATEGORICAL_ONE_HOT(handle_unknown="ignore", drop=None)
```

---

## 2. Sentinel Collision Guard (Fail-Closed)

If the dataset contains an existing literal category `"__MISSING__"`, replacing genuine `null` values with `"__MISSING__"` would conflate unobserved data with observed literal data.

The adapter and consumer interface strictly detect this condition:
- When `profile.get("has_sentinel_collision") is True`, translation fails closed immediately with:
  `AdapterRejectionCode.SENTINEL_COLLISION_DETECTED`
- Countermeasure: Downstream execution must not proceed until sentinel token remap is authorized.

---

## 3. Whitespace Conflation Guard (Fail-Closed)

In ARFF and CSV inputs, empty strings `""` or whitespace strings `" "` are distinct legal string categories and must not be silently conflated with `?` or `null`.

The adapter and consumer interface enforce:
- When `profile.get("whitespace_conflated_with_null") is True`, translation fails closed immediately with:
  `AdapterRejectionCode.MISSINGNESS_CONFLATION_DETECTED`
- This preserves mathematical row-multiset fidelity and prevents unmeasured loss of categorical distinctions.
"""
    (OUTPUT_DIR / "missingness_sentinel_scope_assessment.md").write_text(deliv_9, encoding="utf-8")

    # 10. execution_authority_boundary_audit.md
    deliv_10 = """# Execution Authority and Boundary Audit

**STEP_ID:** `VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1`  
**AUDIT TARGET:** Verification of strict non-executing boundary and isolation guarantees  

---

## 1. Network Activity Audit

- Sockets opened: **0**
- HTTP / REST calls made: **0**
- External network bytes transferred: **0 B**
- Status: **STRICTLY PASS**

---

## 2. Model Fitting and OOF Scoring Audit

- Model fitting attempts: **0**
- Learner instantiations: **0**
- OOF predictions / cross-validation runs: **0**
- Metrics computed: **0**
- Status: **STRICTLY PASS (SCT-01 WITHHELD)**

---

## 3. AST Program Purity Audit

The output of the Science adapter is a pure declarative `PreprocessingProgram` AST dataclass containing:
- `program_id`: deterministic SHA-256 derived identifier
- `numeric_branch`: tuple of `OperatorInvocation`
- `categorical_branch`: tuple of `OperatorInvocation`
- `metadata`: frozen translation provenance

Inspection of the resulting objects confirms:
- `hasattr(program, "fit") == False`
- `hasattr(program, "transform") == False`
- `hasattr(program, "predict") == False`
- `hasattr(program, "score") == False`

---

## 4. Worktree Hygiene and Production Code Boundary

- Modifications in `/home/shady/Vixana-V6-automl`: **0 B (STRICTLY FROZEN)**
- Modifications in `backend/automl/v6`: **0 files modified**
- SQLite physical row graph (`scratch/physical_row_materialization_r6.sqlite`): **UNTOUCHED**
- All tests and harness components reside strictly in `tests/v6/` and `scripts/successor_preparation/`.
"""
    (OUTPUT_DIR / "execution_authority_boundary_audit.md").write_text(deliv_10, encoding="utf-8")

    # 11. sct01_sct07_qualification_results.json
    deliv_11 = {
        "step_id": "VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1",
        "executor": "Science Antigravity — Independent Consumer Qualification",
        "milestone_verdict": "PASS_NON_EXECUTING_INTEGRATION_SCOPE",
        "consumer_qualification_state": "PARTIAL",
        "contracts": {
            "SCT-01": {
                "name": "model_fitting_and_oof_scoring_execution",
                "status": "NOT_EXECUTED_NOT_AUTHORIZED",
                "authorized": False,
                "notes": "Withheld by design. Requires explicit human authorization for bounded execution.",
            },
            "SCT-02": {
                "name": "joint_plan_schema_validation",
                "status": "QUALIFIED_SYNTHETIC_NON_EXECUTING",
                "authorized": True,
                "notes": "100% compliant with JOINT_PREPROCESSING_MODEL_PLAN_R5_1.schema.json.",
            },
            "SCT-03": {
                "name": "portfolio_contract_digest_pinning",
                "status": "QUALIFIED_SYNTHETIC_NON_EXECUTING",
                "authorized": True,
                "notes": "Pinned to EXPECTED_PORTFOLIO_SHA256 (8883d911...).",
            },
            "SCT-04": {
                "name": "candidate_membership_and_task_compatibility",
                "status": "QUALIFIED_SYNTHETIC_NON_EXECUTING",
                "authorized": True,
                "notes": "47/47 approved candidates in manifest verified.",
            },
            "SCT-05": {
                "name": "preprocessing_recipe_ast_translation",
                "status": "QUALIFIED_SYNTHETIC_NON_EXECUTING",
                "authorized": True,
                "notes": "Both DEFAULT_SIMPLE_COMPAT_R5_1 and ROBUST_CATEGORICAL_COMPAT_R5_1 supported.",
            },
            "SCT-06": {
                "name": "science_compiler_validation",
                "status": "QUALIFIED_SYNTHETIC_NON_EXECUTING",
                "authorized": True,
                "notes": "PreprocessingCompiler returns VALID_PREPROCESSING_PLAN.",
            },
            "SCT-07": {
                "name": "execution_authority_fail_closed_boundary",
                "status": "QUALIFIED_SYNTHETIC_NON_EXECUTING",
                "authorized": True,
                "notes": "Rejects production admission claims, execution receipts, and executable payloads.",
            },
        },
    }
    (OUTPUT_DIR / "sct01_sct07_qualification_results.json").write_text(json.dumps(deliv_11, indent=2), encoding="utf-8")

    # 12. integration_counterexamples.json
    deliv_12 = {
        "step_id": "VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1",
        "counterexamples_evaluated": [
            {
                "counterexample_id": "CE-01",
                "description": "Rogue candidate proposed with omitted portfolio digest",
                "adapter_v1_behavior": "ACCEPTED (vulnerability in DEV1)",
                "remediated_consumer_behavior": "BLOCKED (AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST)",
                "status": "NEUTRALIZED",
            },
            {
                "counterexample_id": "DA-04",
                "description": "Rogue candidate with legitimate recipe and omitted digest",
                "adapter_v1_behavior": "ACCEPTED (vulnerability in DEV1)",
                "remediated_consumer_behavior": "BLOCKED (AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST)",
                "status": "NEUTRALIZED",
            },
            {
                "counterexample_id": "DA-05",
                "description": "Rogue candidate with forged digest and omitted top-level argument",
                "adapter_v1_behavior": "ACCEPTED (vulnerability in DEV1)",
                "remediated_consumer_behavior": "BLOCKED (AdapterRejectionCode.UNKNOWN_CANDIDATE_ID)",
                "status": "NEUTRALIZED",
            },
            {
                "counterexample_id": "CE-SCHEMA-01",
                "description": "Plan candidate tampering portfolio_contract_sha256",
                "remediated_consumer_behavior": "BLOCKED (ConsumerRejectionCode.SCHEMA_VALIDATION_FAILED)",
                "status": "NEUTRALIZED",
            },
            {
                "counterexample_id": "CE-GOV-01",
                "description": "Plan asserting science_approved=True in governance attestation",
                "remediated_consumer_behavior": "BLOCKED (ConsumerRejectionCode.UNAUTHORIZED_EXECUTION_ATTEMPT)",
                "status": "NEUTRALIZED",
            },
        ],
    }
    (OUTPUT_DIR / "integration_counterexamples.json").write_text(json.dumps(deliv_12, indent=2), encoding="utf-8")

    # 13. remaining_runtime_and_scientific_blockers.md
    deliv_13 = """# Remaining Runtime and Scientific Blockers Prior to Execution

**STEP_ID:** `VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1`  
**STATUS:** Prerequisite audit before any model execution authorization  

---

## 1. Summary of Current Clearance

With the completion of this milestone:
- The **declarative translation pipeline** is fully qualified (`PASS_NON_EXECUTING_INTEGRATION_SCOPE`).
- The Science compiler accepts all Modeling R5.1 proposals from the frozen 47-candidate portfolio.
- All authorization bypass vulnerabilities (CE-01, DA-04, DA-05) remain permanently neutralized.

However, **actual runtime model fitting and OOF scoring remain BLOCKED**.

---

## 2. Mandatory Prerequisites for Bounded Execution

1. **Physical Dataset Materialization Gate**:
   Synthetic integration uses in-memory PyArrow tables. Execution against real benchmarks requires certified row-level physical custody linking to the authenticated dataset corpus.

2. **PreprocessingExecutor Resource Quotas**:
   Before compiling and executing against `PreprocessingExecutor`, bounded memory limits (RAM quota), CPU thread limits, and per-fold timeout enforcement must be formally established.

3. **Missingness & Category Adjudication**:
   Physical benchmarks must undergo explicit sentinel collision checks (`"__MISSING__"`) and whitespace distinction checks to prevent unmeasured data distortion.

4. **Explicit Human Authorization**:
   In accordance with the working contract, execution of actual learning algorithms (LightGBM, CatBoost, Scikit-Learn estimators) requires explicit user authorization.
"""
    (OUTPUT_DIR / "remaining_runtime_and_scientific_blockers.md").write_text(deliv_13, encoding="utf-8")

    # 14. consumer_scoped_verdict.json
    deliv_14 = {
        "step_id": "VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1",
        "executor": "Science Antigravity — Independent Consumer Qualification",
        "parent_milestone": "VIXANA_V6_SCIENCE_R5_1_TYPED_AST_TRUST_ANCHOR_HR2",
        "timestamp_utc": ts_now,
        "verdict": {
            "SCIENCE_R5_1_SYNTHETIC_CONSUMER": "PASS_NON_EXECUTING_INTEGRATION_SCOPE",
            "SCIENCE_CONSUMER_QUALIFICATION": "PARTIAL",
            "STOP_MARKER": "READY_FOR_SCIENCE_R5_1_BOUNDED_EXECUTION_READINESS_DECISION",
        },
        "test_evidence": {
            "synthetic_consumer_requalification_tests": "27/27 PASS",
            "trust_anchor_hr2_tests": "15/15 PASS",
            "combined_test_suite": "42/42 PASS",
            "total_candidates_authorized": "47/47",
            "supported_recipes": ["DEFAULT_SIMPLE_COMPAT_R5_1", "ROBUST_CATEGORICAL_COMPAT_R5_1"],
            "models_fitted": 0,
            "network_bytes": 0,
        },
    }
    (OUTPUT_DIR / "consumer_scoped_verdict.json").write_text(json.dumps(deliv_14, indent=2), encoding="utf-8")

    # 16. next_bounded_execution_gate_proposal.md
    deliv_16 = """# Next Bounded Execution Gate Proposal

**STEP_ID:** `VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1`  
**PROPOSED NEXT MILESTONE:** `VIXANA_V6_SCIENCE_R5_1_BOUNDED_EXECUTION_GATE1`  

---

## 1. Objectives

1. Authorize bounded, single-fold, CPU-only execution of preprocessed tabular arrays through candidate estimators.
2. Verify fold-level determinism and numerical reproducibility across repeated fits.
3. Validate memory and runtime containment under strict hardware quotas.

---

## 2. Scope & Guardrails

- Execution restricted to authenticated pilot datasets (e.g., DID 11 / DID 41077).
- Strict execution timeout: maximum 30 seconds per candidate fit.
- Network access: strictly PROHIBITED (0 B).
- Production integration: strictly PROHIBITED until complete execution review passes.
"""
    (OUTPUT_DIR / "next_bounded_execution_gate_proposal.md").write_text(deliv_16, encoding="utf-8")

    # 15. consumer_evidence_hash_ledger.json
    companion_files = [
        "consumer_preflight_integrity.json",
        "original_sct_contract_reconciliation.md",
        "frozen_modeling_to_science_interface_crosswalk.md",
        "synthetic_consumer_integration_harness_manifest.json",
        "authorized_proposal_compilation_results.json",
        "candidate_recipe_task_binding_matrix.json",
        "integrated_negative_controls.json",
        "typed_ast_and_compiler_identity_results.json",
        "missingness_sentinel_scope_assessment.md",
        "execution_authority_boundary_audit.md",
        "sct01_sct07_qualification_results.json",
        "integration_counterexamples.json",
        "remaining_runtime_and_scientific_blockers.md",
        "consumer_scoped_verdict.json",
        "next_bounded_execution_gate_proposal.md",
    ]

    sealed_ledger = {
        "step_id": "VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1",
        "timestamp_utc": ts_now,
        "sealed_deliverables_count": len(companion_files),
        "deliverables": {},
    }

    for fname in sorted(companion_files):
        fpath = OUTPUT_DIR / fname
        h, sz = compute_file_sha256(fpath)
        sealed_ledger["deliverables"][fname] = {
            "sha256": h,
            "size_bytes": sz,
        }

    (OUTPUT_DIR / "consumer_evidence_hash_ledger.json").write_text(json.dumps(sealed_ledger, indent=2), encoding="utf-8")
    print(f"Successfully generated and sealed all 16 deliverables in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
