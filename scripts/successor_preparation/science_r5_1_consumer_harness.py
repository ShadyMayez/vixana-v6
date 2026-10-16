"""Science R5.1 Synthetic Consumer Integration Harness.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_SYNTHETIC_CONSUMER_REQUALIFICATION1
Non-executing integration interface linking frozen Modeling R5.1 plans
to the remediated Science Typed AST Adapter and Preprocessing Compiler.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import jsonschema
from scripts.successor_preparation.unified_repo_binding_v1 import FROZEN_CONTRACT_DIR
from backend.automl.v6.dataset_processing_profile import DatasetProcessingProfile
from backend.automl.v6.preprocessing_compiler import PreprocessingCompiler, PreprocessingValidationResult
from backend.automl.v6.preprocessing_programs import PreprocessingProgram

from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.adapter import (
    ScienceR5_1TypedAstAdapter,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.contracts import (
    EXPECTED_PORTFOLIO_SHA256,
    AdapterRejectionCode,
    AdapterTranslationError,
    AdapterTranslationResult,
)

PLAN_SCHEMA_PATH = FROZEN_CONTRACT_DIR / "JOINT_PREPROCESSING_MODEL_PLAN_R5_1.schema.json"


class ConsumerRejectionCode(str):
    SCHEMA_VALIDATION_FAILED = "SCHEMA_VALIDATION_FAILED"
    PORTFOLIO_CONTRACT_MISMATCH = "PORTFOLIO_CONTRACT_MISMATCH"
    PROFILE_DIGEST_MISMATCH = "PROFILE_DIGEST_MISMATCH"
    UNAUTHORIZED_POLICY = "UNAUTHORIZED_POLICY"
    ADAPTER_TRANSLATION_FAILED = "ADAPTER_TRANSLATION_FAILED"
    COMPILER_VALIDATION_FAILED = "COMPILER_VALIDATION_FAILED"
    UNAUTHORIZED_EXECUTION_ATTEMPT = "UNAUTHORIZED_EXECUTION_ATTEMPT"


@dataclass(frozen=True)
class ConsumerCandidateResult:
    joint_candidate_id: str
    model_candidate_id: str
    recipe_id: str
    is_valid: bool
    is_candidate_authorized: bool
    rejection_code: str | None = None
    error_message: str | None = None
    program: PreprocessingProgram | None = None
    compiler_result: PreprocessingValidationResult | None = None


@dataclass(frozen=True)
class ConsumerPlanResult:
    plan_id: str
    is_valid: bool
    total_candidates: int
    authorized_candidates: int
    rejection_code: str | None = None
    error_message: str | None = None
    candidate_results: tuple[ConsumerCandidateResult, ...] = field(default_factory=tuple)


class ScienceR5_1ConsumerHarness:
    """Isolated, non-executing consumer harness linking Modeling proposals to Science AST compiler."""

    def __init__(
        self,
        adapter: ScienceR5_1TypedAstAdapter | None = None,
        schema_path: Path | None = None,
    ):
        self._adapter = adapter or ScienceR5_1TypedAstAdapter()
        self._schema_path = schema_path or PLAN_SCHEMA_PATH
        with open(self._schema_path, "r", encoding="utf-8") as f:
            self._plan_schema = json.load(f)

    def validate_and_compile_plan(
        self,
        plan: Mapping[str, Any],
        profile: DatasetProcessingProfile,
        expected_profile_digest: str | None = None,
    ) -> ConsumerPlanResult:
        """Validates a Modeling R5.1 plan and compiles candidate preprocessing ASTs."""
        plan_id = str(plan.get("plan_id", "unknown_plan"))

        # 1. Structural JSON Schema validation
        try:
            jsonschema.validate(instance=plan, schema=self._plan_schema)
        except jsonschema.ValidationError as err:
            return ConsumerPlanResult(
                plan_id=plan_id,
                is_valid=False,
                total_candidates=0,
                authorized_candidates=0,
                rejection_code=ConsumerRejectionCode.SCHEMA_VALIDATION_FAILED,
                error_message=f"Plan schema validation failed: {err.message}",
            )

        # 2. Portfolio digest anchoring check
        portfolio_sha = plan.get("portfolio_contract_sha256")
        if portfolio_sha != EXPECTED_PORTFOLIO_SHA256:
            return ConsumerPlanResult(
                plan_id=plan_id,
                is_valid=False,
                total_candidates=0,
                authorized_candidates=0,
                rejection_code=ConsumerRejectionCode.PORTFOLIO_CONTRACT_MISMATCH,
                error_message=f"Plan portfolio digest mismatch: expected {EXPECTED_PORTFOLIO_SHA256}, got {portfolio_sha}",
            )

        # 3. Profile digest format and cross-verification
        plan_prof_digest = plan.get("dataset_profile_digest")
        if not plan_prof_digest or not isinstance(plan_prof_digest, str) or len(plan_prof_digest) != 64:
            return ConsumerPlanResult(
                plan_id=plan_id,
                is_valid=False,
                total_candidates=0,
                authorized_candidates=0,
                rejection_code=ConsumerRejectionCode.PROFILE_DIGEST_MISMATCH,
                error_message=f"Plan dataset_profile_digest is missing or invalid: {plan_prof_digest}",
            )
        if expected_profile_digest is not None and plan_prof_digest != expected_profile_digest:
            return ConsumerPlanResult(
                plan_id=plan_id,
                is_valid=False,
                total_candidates=0,
                authorized_candidates=0,
                rejection_code=ConsumerRejectionCode.PROFILE_DIGEST_MISMATCH,
                error_message=f"Plan dataset_profile_digest mismatch: expected {expected_profile_digest}, got {plan_prof_digest}",
            )

        # 4. Check for unauthorized admission claims in governance attestation
        gov = plan.get("governance_attestation", {})
        if gov.get("science_approved") is True or gov.get("production_authorized") is True:
            return ConsumerPlanResult(
                plan_id=plan_id,
                is_valid=False,
                total_candidates=0,
                authorized_candidates=0,
                rejection_code=ConsumerRejectionCode.UNAUTHORIZED_EXECUTION_ATTEMPT,
                error_message="Plan governance attestation illegally asserts Science approval or production authorization.",
            )

        # 5. Process each candidate through the remediated Science adapter
        raw_candidates = plan.get("candidates", [])
        cand_results = []
        all_cands_valid = True

        for cand in raw_candidates:
            j_cid = cand.get("joint_candidate_id", "")
            m_cid = cand.get("model_candidate_id", "")
            recipe_id = cand.get("recipe_id", "")

            binding = {
                "candidate_id": m_cid,
                "recipe_id": recipe_id,
                "portfolio_contract_sha256": cand.get("portfolio_contract_sha256"),
            }

            # Adapter translation
            res: AdapterTranslationResult = self._adapter.translate_recipe_to_ast(
                recipe_id=recipe_id,
                profile=profile,
                task_type=plan.get("task_type", ""),
                planner_policy_id=plan.get("planner_policy_id", ""),
                portfolio_contract_sha256=plan.get("portfolio_contract_sha256"),
                candidate_binding=binding,
            )

            if not res.is_valid:
                all_cands_valid = False
                cand_results.append(
                    ConsumerCandidateResult(
                        joint_candidate_id=j_cid,
                        model_candidate_id=m_cid,
                        recipe_id=recipe_id,
                        is_valid=False,
                        is_candidate_authorized=False,
                        rejection_code=res.rejection_code.value if res.rejection_code else "UNKNOWN_ERROR",
                        error_message=res.error_message,
                    )
                )
            else:
                cand_results.append(
                    ConsumerCandidateResult(
                        joint_candidate_id=j_cid,
                        model_candidate_id=m_cid,
                        recipe_id=recipe_id,
                        is_valid=True,
                        is_candidate_authorized=res.is_candidate_authorized,
                        program=res.program,
                        compiler_result=res.compiler_result,
                    )
                )

        authorized_count = sum(1 for c in cand_results if c.is_candidate_authorized)

        return ConsumerPlanResult(
            plan_id=plan_id,
            is_valid=all_cands_valid,
            total_candidates=len(raw_candidates),
            authorized_candidates=authorized_count,
            rejection_code=None if all_cands_valid else "CANDIDATE_TRANSLATION_FAILURES",
            candidate_results=tuple(cand_results),
        )
