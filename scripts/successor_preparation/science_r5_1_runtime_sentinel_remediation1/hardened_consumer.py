"""Hardened Science Consumer Integration Harness.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_RUNTIME_SENTINEL_REMEDIATION1
Hardens synthetic consumer profile binding by requiring deterministic, mandatory
recomputation of profile.digest and enforcing bit-for-bit equality against Modeling plans,
while integrating the RuntimeSentinelGuard for bounded preprocessing execution.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import jsonschema
import pyarrow as pa
from scripts.successor_preparation.unified_repo_binding_v1 import FROZEN_CONTRACT_DIR
from backend.automl.v6.dataset_processing_profile import DatasetProcessingProfile
from backend.automl.v6.preprocessing_compiler import PreprocessingValidationResult
from backend.automl.v6.preprocessing_programs import PreprocessingProgram

from scripts.successor_preparation.science_r5_1_consumer_harness import (
    ConsumerCandidateResult,
    ConsumerPlanResult,
    ConsumerRejectionCode,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.adapter import (
    ScienceR5_1TypedAstAdapter,
)
from scripts.successor_preparation.science_r5_1_typed_ast_adapter_trust_anchor_remediation1.contracts import (
    EXPECTED_PORTFOLIO_SHA256,
    AdapterTranslationResult,
)

from .contracts import (
    GuardRejectionCode,
    GuardStatus,
    GuardedExecutionResult,
    RuntimeSentinelGuardError,
)
from .sentinel_guard import RuntimeSentinelGuard

PLAN_SCHEMA_PATH = FROZEN_CONTRACT_DIR / "JOINT_PREPROCESSING_MODEL_PLAN_R5_1.schema.json"


class HardenedScienceConsumerHarness:
    """Hardened consumer harness enforcing mandatory profile digest recomputation and guarded execution."""

    def __init__(
        self,
        adapter: ScienceR5_1TypedAstAdapter | None = None,
        guard: RuntimeSentinelGuard | None = None,
        schema_path: Path | None = None,
    ):
        self._adapter = adapter or ScienceR5_1TypedAstAdapter()
        self._guard = guard or RuntimeSentinelGuard()
        self._schema_path = schema_path or PLAN_SCHEMA_PATH
        with open(self._schema_path, "r", encoding="utf-8") as f:
            self._plan_schema = json.load(f)

    @property
    def guard(self) -> RuntimeSentinelGuard:
        return self._guard

    @property
    def adapter(self) -> ScienceR5_1TypedAstAdapter:
        return self._adapter

    def validate_and_compile_plan(
        self,
        plan: Mapping[str, Any],
        profile: DatasetProcessingProfile,
    ) -> ConsumerPlanResult:
        """Validates a Modeling R5.1 plan and compiles candidate preprocessing ASTs.

        MANDATORY: Recomputes profile.digest directly from the input DatasetProcessingProfile
        and strictly requires bit-for-bit equality against plan['dataset_profile_digest'].
        """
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

        # 3. Mandatory profile digest recomputation and verification
        recomputed_digest = profile.digest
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
        if plan_prof_digest != recomputed_digest:
            return ConsumerPlanResult(
                plan_id=plan_id,
                is_valid=False,
                total_candidates=0,
                authorized_candidates=0,
                rejection_code=ConsumerRejectionCode.PROFILE_DIGEST_MISMATCH,
                error_message=(
                    f"Plan dataset_profile_digest mismatch: plan declared {plan_prof_digest}, "
                    f"but recomputed profile digest is {recomputed_digest}"
                ),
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

        # 5. Check task type compatibility if profile has target metadata
        if profile.target is not None and hasattr(profile.target, "task_type"):
            expected_task_type = profile.target.task_type.name
            plan_task_type = plan.get("task_type")
            if plan_task_type != expected_task_type:
                return ConsumerPlanResult(
                    plan_id=plan_id,
                    is_valid=False,
                    total_candidates=0,
                    authorized_candidates=0,
                    rejection_code=ConsumerRejectionCode.UNAUTHORIZED_POLICY,
                    error_message=f"Task type mismatch: plan declared {plan_task_type}, profile requires {expected_task_type}",
                )

        # 6. Process each candidate through the remediated Science adapter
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

    def execute_guarded_candidate(
        self,
        plan: Mapping[str, Any],
        profile: DatasetProcessingProfile,
        candidate_id: str,
        train_table: pa.Table,
        val_table: pa.Table | None = None,
    ) -> GuardedExecutionResult:
        """Validates plan, checks candidate authorization, and executes guarded preprocessing."""
        plan_res = self.validate_and_compile_plan(plan, profile)
        if not plan_res.is_valid:
            return GuardedExecutionResult(
                is_valid=False,
                status=GuardStatus.REJECTED_GUARD_BYPASS,
                rejection_code=GuardRejectionCode.PROFILE_DIGEST_MISMATCH
                if plan_res.rejection_code == ConsumerRejectionCode.PROFILE_DIGEST_MISMATCH
                else GuardRejectionCode.GUARD_BYPASS_ATTEMPT_DETECTED,
                error_message=f"Plan validation failed: {plan_res.error_message}",
            )

        target_cand = None
        for cand in plan_res.candidate_results:
            if cand.model_candidate_id == candidate_id or cand.joint_candidate_id == candidate_id:
                target_cand = cand
                break

        if target_cand is None:
            return GuardedExecutionResult(
                is_valid=False,
                status=GuardStatus.REJECTED_GUARD_BYPASS,
                rejection_code=GuardRejectionCode.GUARD_BYPASS_ATTEMPT_DETECTED,
                error_message=f"Candidate {candidate_id!r} not found in validated plan candidates.",
            )

        if not target_cand.is_candidate_authorized or target_cand.program is None:
            return GuardedExecutionResult(
                is_valid=False,
                status=GuardStatus.REJECTED_GUARD_BYPASS,
                rejection_code=GuardRejectionCode.GUARD_BYPASS_ATTEMPT_DETECTED,
                error_message=f"Candidate {candidate_id!r} is not authorized: {target_cand.error_message}",
            )

        # Delegate execution to RuntimeSentinelGuard
        return self._guard.fit_and_transform_guarded(
            program=target_cand.program,
            train_table=train_table,
            val_table=val_table,
            profile=profile,
        )
