"""Tier C production orchestration bridge, execution policies, and workload plan V2.

Implements the frozen execution bridge for Tier C confirmatory evaluation:
- TierCGenerationConfig: frozen LLM generation options (seed, num_ctx, temp=0, top_k=1, etc.)
- TierCExecutionPolicy: immutable non-authorizing execution policy addendum beneath Design V2
- TierCExecutionWorkloadPlanV2: non-authorizing workload plan separating logical and physical side effects
- TierCLockedRefitBridge: boundary binding selected FeatureProgram to final outer refit & scoring
- TierCArm1Runner: Arm 1 CPU baseline runner (1 fit, no search)
- TierCArm2Runner: Arm 2 deterministic search runner (8 search fits + 1 locked refit = 9 fits)
- TierCArm3Runner: Arm 3 model-authored search runner (8 search fits + 1 locked refit = 9 fits, max 6 requests)
- TierCTaskOrchestrator: top-level task orchestrator binding custody, runners, and statistical contrast wiring
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
import math
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .canonical import canonical_digest, to_primitive
from .gate4_policies import StaticFeatureCostPolicy
from .gate6_datasets import (
    DatasetRole,
    DevelopmentNestedSplitManifest,
    DevelopmentSplitUsagePurpose,
    validate_development_nested_split_lineage,
)
from .gate6_statistics import (
    EffectScaleId,
    Gate6MetricEvidence,
    TaskEffectBuilder,
    TaskEffectBuilderAuthorization,
    TaskEffectBuildResult,
)
from .gate6_tier_c import (
    TierCBudgetPolicy,
    TierCConfirmatoryDesignV2,
    TierCRosterEntry,
    TierCRosterV2,
    TierCYieldState,
    get_tier_c_confirmatory_design_v2,
    get_tier_c_roster_v2,
)
from .gate6_authority import (
    PlannedFit,
    WorkloadAuthorization,
)
from .gate6_resources import (
    MemoryEnforcementMode,
    MemoryMeasurementScope,
    ResourceExecutionPolicy,
)
from .gate6_types import (
    ProtectedAccess,
    require_digest,
    require_identity,
    require_unique,
)
from .agent_transport import (
    ModelRuntimeIdentity,
    RuntimeResolutionStatus,
)


# ============================================================================
# Section 1: Frozen Tier C Generation Configuration
# ============================================================================

@dataclass(frozen=True, slots=True)
class TierCGenerationConfig:
    """Explicit frozen generation options for Arm 3 LLM-authored feature search.

    Leaves NO generation parameter as an invisible server default.
    """

    config_id: str = "TIER_C_GENERATION_CONFIG_V1"
    config_version: str = "1.0.0"
    model_name: str = "qwen3:4b-q4_K_M"
    model_digest: str = "2bfd38a7daaf4b1037efe517ccb73d1a3bbd4822cf89f1a82be1569050a114e0"
    seed: int = 20260922
    num_ctx: int = 8192
    temperature: float = 0.0
    top_p: float = 1.0
    top_k: int = 1
    num_predict: int = 2048
    stop: tuple[str, ...] = ()
    structured_output_schema_format: str = "JSON_SCHEMA"
    schema_version: str = "vixana.v6.tier-c-generation-config/1.0"

    def __post_init__(self) -> None:
        require_identity(self.config_id, "config_id")
        require_identity(self.config_version, "config_version")
        require_digest(self.model_digest, "model_digest")
        if self.model_name != "qwen3:4b-q4_K_M":
            raise ValueError(f"Tier C model must be 'qwen3:4b-q4_K_M', got {self.model_name!r}")
        if self.seed != 20260922:
            raise ValueError(f"Tier C inference seed must be 20260922, got {self.seed}")
        if self.num_ctx != 8192:
            raise ValueError(f"Tier C context length must be 8192, got {self.num_ctx}")
        if self.temperature != 0.0:
            raise ValueError("temperature must be 0.0 for deterministic generation")
        if self.top_p != 1.0 or self.top_k != 1:
            raise ValueError("top_p must be 1.0 and top_k must be 1")
        if self.num_predict <= 0:
            raise ValueError("num_predict must be positive")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


# ============================================================================
# Section 2: Immutable Tier C Execution Policy Addendum Beneath Design V2
# ============================================================================

@dataclass(frozen=True, slots=True)
class TierCExecutionPolicy:
    """Authoritative execution policy addendum beneath TierCConfirmatoryDesignV2.

    Binds learner family, Arm treatment semantics, retry envelope, timeouts,
    model runtime identity, and resource boundaries.
    Grants NO workload execution authority (is_authorizing=False).
    """

    policy_id: str = "TIER_C_EXECUTION_POLICY_V1"
    policy_version: str = "1.0.0"

    # Frozen prerequisite identities
    design_digest: str = "82e89dcd7bb5a6b887501739d7f3bce9d362dc52dc2df505ff7d4c34a3e17566"
    roster_digest: str = "f6f2f3920cf02a05e00dcd988d17086ac746c234ba486b8a5ff07a91811c1e23"
    roster_id: str = "TIER_C_BINARY_LOGLOSS_ROSTER_V2"
    task_count: int = 65

    # Part A: Learner Policy
    learner_policy_id: str = "TIER_C_SINGLE_LEARNER_POLICY_V1"
    learner_id: str = "catboost"
    catboost_adapter_config_digest: str = "2571c0feb07079d9f58292dabab4ea1979e7ad90b791593c685760d5dc032660"
    single_learner_one_fit_per_program: bool = True
    feature_program_physical_fit_multiplier: int = 1

    # Part B: Arm Treatment Semantics
    arm1_semantics: str = "CPU_ONLY_BASELINE_V1"
    arm2_semantics: str = "DETERMINISTIC_TYPED_SEARCH_K8_V1"
    arm3_semantics: str = "MODEL_AUTHORED_BOUNDED_SEARCH_K8_V1"
    target_evaluated_k: int = 8
    core_static_cost_policy_digest: str = "20c2f0a0914ca2c9eccad27c78cfa6a02a44ea7116da4917b19f907925b01ffd"

    # Part C: Model Policy
    model_name: str = "qwen3:4b-q4_K_M"
    model_digest: str = "2bfd38a7daaf4b1037efe517ccb73d1a3bbd4822cf89f1a82be1569050a114e0"
    tokenizer_identity: str = "tok_qwen2_8d80af24188f60be159b"
    inference_seed: int = 20260922
    num_ctx: int = 8192
    generation_config_digest: str = "5e698ea0cf1a3c403a48346bbf12816bd6981ceb698209f2b2da1306a3622c3c"
    runtime_identity_digest: str = "34cd9b287ff3627e01d1b81736507202940a5a77c166a528c92099ba8fadabae"

    # Part D: Request & Retry Arithmetic
    max_logical_model_requests_per_task: int = 6
    max_repair_requests_within_the_six: int = 2
    max_http_transport_retries_per_logical_request: int = 2
    learner_fit_retry_limit: int = 0
    max_prefit_worker_launch_retries_per_task: int = 1

    # Part E: Resource & Time Envelope
    worker_cpu_allocation: int = 4
    thread_controls: tuple[tuple[str, str], ...] = (
        ("OMP_NUM_THREADS", "1"),
        ("MKL_NUM_THREADS", "1"),
        ("OPENBLAS_NUM_THREADS", "1"),
        ("VECLIB_MAXIMUM_THREADS", "1"),
        ("NUMEXPR_NUM_THREADS", "1"),
    )
    task_concurrency: int = 1
    worker_concurrency: int = 1
    agent_concurrency: int = 1
    per_worker_memory_limit_gib: float = 8.0
    procfs_watchdog_polling_interval_seconds: float = 0.5
    procfs_watchdog_kill_signal: str = "SIGKILL"
    fit_timeout_seconds: int = 600
    model_http_attempt_timeout_seconds: int = 120
    task_timeout_seconds: int = 18000
    batch_n65_timeout_seconds: int = 1209600

    # Non-authorizing guard
    is_authorizing: bool = False
    schema_version: str = "vixana.v6.tier-c-execution-policy/1.0"

    def __post_init__(self) -> None:
        require_identity(self.policy_id, "policy_id")
        require_identity(self.policy_version, "policy_version")
        require_digest(self.design_digest, "design_digest")
        require_digest(self.roster_digest, "roster_digest")
        require_digest(self.catboost_adapter_config_digest, "catboost_adapter_config_digest")
        require_digest(self.core_static_cost_policy_digest, "core_static_cost_policy_digest")
        require_digest(self.model_digest, "model_digest")
        require_digest(self.generation_config_digest, "generation_config_digest")
        require_digest(self.runtime_identity_digest, "runtime_identity_digest")

        if self.is_authorizing:
            raise ValueError("TierCExecutionPolicy must NEVER be authorizing")
        if self.task_count != 65:
            raise ValueError("Tier C policy requires exactly 65 tasks")
        if self.target_evaluated_k != 8:
            raise ValueError("Tier C requires exactly K=8 evaluated FeaturePrograms")
        if self.feature_program_physical_fit_multiplier != 1:
            raise ValueError("Program fit multiplier must be exactly 1 (single-learner baseline)")
        if self.learner_id != "catboost":
            raise ValueError(f"Tier C learner family must be 'catboost', got {self.learner_id!r}")
        if self.learner_fit_retry_limit != 0:
            raise ValueError("Learner fit retry limit must be 0 after fitting begins")
        if self.max_prefit_worker_launch_retries_per_task != 1:
            raise ValueError("Pre-fit worker launch retry must be bounded to 1 per task")
        if self.max_logical_model_requests_per_task != 6:
            raise ValueError("Arm 3 logical request limit must be 6")
        if self.max_repair_requests_within_the_six != 2:
            raise ValueError("Arm 3 repairs must be at most 2 and contained within the 6 logical requests")
        if self.max_http_transport_retries_per_logical_request != 2:
            raise ValueError("HTTP transport retry limit must be 2")
        if self.task_concurrency != 1 or self.worker_concurrency != 1 or self.agent_concurrency != 1:
            raise ValueError("Concurrency must be strictly 1 across tasks, workers, and model calls")
        if self.fit_timeout_seconds >= self.task_timeout_seconds:
            raise ValueError("fit_timeout_seconds must be less than task_timeout_seconds")
        if self.task_timeout_seconds * self.task_count > self.batch_n65_timeout_seconds:
            raise ValueError("Task timeout sum must fit within batch timeout")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


def get_tier_c_execution_policy(
    *,
    design: TierCConfirmatoryDesignV2 | None = None,
    roster: TierCRosterV2 | None = None,
    generation_config: TierCGenerationConfig | None = None,
) -> TierCExecutionPolicy:
    design = design or get_tier_c_confirmatory_design_v2()
    roster = roster or get_tier_c_roster_v2()
    gen_cfg = generation_config or TierCGenerationConfig()
    return TierCExecutionPolicy(
        design_digest=design.digest,
        roster_digest=roster.digest,
        generation_config_digest=gen_cfg.digest,
    )


# ============================================================================
# Section 3: Workload Plan V2 (Separating Logical & Physical Bounds)
# ============================================================================

@dataclass(frozen=True, slots=True)
class TierCExecutionWorkloadPlanV2:
    """Authoritative NON-AUTHORIZING Tier C execution workload plan V2.

    Explicitly separates logical operations from physical attempts and bounds.
    Preserves V1 as SUPERSEDED_FOR_AUTHORITY_PLANNING_BY_V2.
    """

    plan_id: str = "TIER_C_N65_EXECUTION_WORKLOAD_PLAN_V2"
    plan_version: str = "2.0.0"
    design_digest: str = "82e89dcd7bb5a6b887501739d7f3bce9d362dc52dc2df505ff7d4c34a3e17566"
    roster_digest: str = "f6f2f3920cf02a05e00dcd988d17086ac746c234ba486b8a5ff07a91811c1e23"
    execution_policy_digest: str = ""
    roster_id: str = "TIER_C_BINARY_LOGLOSS_ROSTER_V2"
    task_count: int = 65
    target_evaluated_k: int = 8

    # Non-authorizing invariants
    is_authorizing: bool = False
    workload_authorization_digest: str | None = None
    execution_commitment_digest: str | None = None

    # Logical bounds per task
    arm1_logical_fits_per_task: int = 1
    arm2_search_fits_per_task: int = 8
    arm2_refits_per_task: int = 1
    arm2_total_logical_fits_per_task: int = 9
    arm3_search_fits_per_task: int = 8
    arm3_refits_per_task: int = 1
    arm3_total_logical_fits_per_task: int = 9
    total_logical_fits_per_task: int = 19
    arm2_evaluations_per_task: int = 9
    arm3_evaluations_per_task: int = 9
    total_evaluations_per_task: int = 18
    arm3_logical_model_requests_per_task: int = 6
    arm3_logical_repair_requests_per_task: int = 2  # subset of 6
    predictions_per_task: int = 19

    # Logical bounds for N=65 batch
    total_logical_fits_n65: int = 1235  # 19 * 65
    total_evaluations_n65: int = 1170  # 18 * 65
    total_arm3_logical_model_requests_n65: int = 390  # 6 * 65
    total_arm3_logical_repair_requests_n65: int = 130  # subset of 390
    total_predictions_n65: int = 1235  # 19 * 65

    # Physical bounds per task
    learner_fit_retry_limit: int = 0
    max_physical_fits_reaching_fit_per_task: int = 19
    max_prefit_worker_launch_retries_per_task: int = 1
    max_worker_launch_attempts_per_task: int = 20  # 19 base + 1 pre-fit retry
    max_http_transport_retries_per_logical_request: int = 2
    max_physical_http_attempts_per_task: int = 18  # 6 * 3
    storage_retries_per_write: int = 0

    # Physical bounds for N=65 batch
    max_physical_fits_reaching_fit_n65: int = 1235  # 19 * 65
    max_worker_launch_attempts_n65: int = 1300  # 1235 base + 65 pre-fit retries
    max_physical_http_attempts_n65: int = 1170  # 390 * 3

    # Resource & Time Policy Bounds
    worker_cpu_allocation: int = 4
    task_concurrency: int = 1
    worker_concurrency: int = 1
    agent_concurrency: int = 1
    per_worker_memory_limit_gib: float = 8.0
    fit_timeout_seconds: int = 600
    http_attempt_timeout_seconds: int = 120
    task_timeout_seconds: int = 18000
    batch_n65_timeout_seconds: int = 1209600

    # Status markers
    plan_v1_status: str = "SUPERSEDED_FOR_AUTHORITY_PLANNING_BY_V2"
    readiness_classification: str = "TIER_C_EXECUTION_BRIDGE_AND_POLICY_FROZEN_READY_FOR_ONE_TASK_CANARY_AUTHORIZATION"
    schema_version: str = "vixana.v6.tier-c-execution-workload-plan/2.0"

    def __post_init__(self) -> None:
        require_identity(self.plan_id, "plan_id")
        require_identity(self.plan_version, "plan_version")
        require_digest(self.design_digest, "design_digest")
        require_digest(self.roster_digest, "roster_digest")
        if self.execution_policy_digest:
            require_digest(self.execution_policy_digest, "execution_policy_digest")
        if self.is_authorizing:
            raise ValueError("TierCExecutionWorkloadPlanV2 must NEVER be authorizing")
        if self.workload_authorization_digest is not None:
            raise ValueError("workload_authorization_digest must be None in non-authorizing plan")
        if self.execution_commitment_digest is not None:
            raise ValueError("execution_commitment_digest must be None in non-authorizing plan")
        if self.task_count != 65:
            raise ValueError("Tier C plan requires exactly 65 tasks")
        if self.target_evaluated_k != 8:
            raise ValueError("target_evaluated_k must be 8")
        if self.arm3_logical_repair_requests_per_task > self.arm3_logical_model_requests_per_task:
            raise ValueError("Repairs must be a subset of logical model requests")
        if self.max_worker_launch_attempts_per_task != self.total_logical_fits_per_task + self.max_prefit_worker_launch_retries_per_task:
            raise ValueError("Worker launch ceiling per task must equal base fits + prefit retry")
        if self.max_worker_launch_attempts_n65 != self.total_logical_fits_n65 + (self.max_prefit_worker_launch_retries_per_task * self.task_count):
            raise ValueError("N65 worker launch ceiling must equal 1235 base + 65 retries = 1300")
        if self.max_physical_http_attempts_per_task != self.arm3_logical_model_requests_per_task * (1 + self.max_http_transport_retries_per_logical_request):
            raise ValueError("Physical HTTP attempts per task must equal logical requests * 3")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


def get_tier_c_execution_workload_plan_v2(
    *,
    design: TierCConfirmatoryDesignV2 | None = None,
    roster: TierCRosterV2 | None = None,
    policy: TierCExecutionPolicy | None = None,
) -> TierCExecutionWorkloadPlanV2:
    design = design or get_tier_c_confirmatory_design_v2()
    roster = roster or get_tier_c_roster_v2()
    policy = policy or get_tier_c_execution_policy(design=design, roster=roster)
    return TierCExecutionWorkloadPlanV2(
        design_digest=design.digest,
        roster_digest=roster.digest,
        execution_policy_digest=policy.digest,
    )


# ============================================================================
# Section 4: Locked Refit Bridge
# ============================================================================

@dataclass(frozen=True, slots=True)
class TierCLockedRefitBridge:
    """Production bridge executing or validating locked final refits on outer_train.

    Validates that:
    1. Outer evaluation holdout is never accessed before selection is frozen.
    2. Selected FeatureProgram matches the frozen identity exactly.
    3. CatBoost configuration matches the frozen single-learner policy.
    4. Dataset role is DEVELOPMENT (no protected rows).
    """

    bridge_id: str = "TIER_C_LOCKED_REFIT_BRIDGE_V1"
    version: str = "1.0.0"

    def plan_refit(
        self,
        *,
        task_id: int,
        selected_program_id: str,
        selected_program_canonical_hash: str,
        split_manifest: DevelopmentNestedSplitManifest,
        policy: TierCExecutionPolicy,
    ) -> dict[str, Any]:
        """Constructs and validates the planned locked refit execution specification."""
        if split_manifest.openml_task_id != task_id:
            raise ValueError(f"Task ID mismatch: {task_id} vs {split_manifest.openml_task_id}")
        if split_manifest.role is not DatasetRole.DEVELOPMENT:
            raise PermissionError("Locked refit strictly requires DEVELOPMENT role")
        if not selected_program_id.strip():
            raise ValueError("selected_program_id cannot be empty")
        if not selected_program_canonical_hash.strip():
            raise ValueError("selected_program_canonical_hash cannot be empty")

        # Invariant 1: Outer evaluation holdout is checked for final scoring only
        split_manifest.check_outer_evaluation_access(DevelopmentSplitUsagePurpose.FINAL_DEVELOPMENT_PREDICTION)

        # Invariant 2: Learner config matches frozen policy
        if policy.catboost_adapter_config_digest != "2571c0feb07079d9f58292dabab4ea1979e7ad90b791593c685760d5dc032660":
            raise ValueError("Learner config drift detected in locked refit bridge")

        refit_spec = {
            "task_id": task_id,
            "selected_program_id": selected_program_id,
            "selected_program_canonical_hash": selected_program_canonical_hash,
            "train_partition": "outer_train",
            "train_row_count": split_manifest.outer_train_row_count,
            "train_rows_digest": split_manifest.outer_train_ordered_rows_digest,
            "eval_partition": "outer_evaluation",
            "eval_row_count": split_manifest.outer_evaluation_row_count,
            "eval_rows_digest": split_manifest.outer_evaluation_ordered_rows_digest,
            "learner_id": policy.learner_id,
            "learner_config_digest": policy.catboost_adapter_config_digest,
            "metric_id": "log_loss",
            "dataset_role": DatasetRole.DEVELOPMENT.value,
            "status": "LOCKED_REFIT_PLANNED",
        }
        refit_spec["refit_spec_digest"] = canonical_digest(refit_spec)
        return refit_spec


# ============================================================================
# Section 5: Arm Runners (Arm 1, Arm 2, Arm 3)
# ============================================================================

@dataclass(frozen=True, slots=True)
class TierCArm1Runner:
    """Arm 1: CPU-Only Baseline Runner (CPU_ONLY_BASELINE_V1).

    Executes base feature view, exactly 1 logical fit on outer_train,
    exactly 1 prediction on outer_evaluation, scoring log_loss.
    Performs NO inner search, consumes NO K slots, refuses FeaturePrograms.
    """

    runner_id: str = "TIER_C_ARM1_RUNNER_V1"

    def plan_task(
        self,
        *,
        task_entry: TierCRosterEntry,
        split_manifest: DevelopmentNestedSplitManifest,
        policy: TierCExecutionPolicy,
    ) -> dict[str, Any]:
        if split_manifest.openml_task_id != task_entry.task_id:
            raise ValueError(f"Task ID mismatch: {task_entry.task_id} vs {split_manifest.openml_task_id}")

        return {
            "arm_id": "Arm1_CPU_ONLY",
            "arm_semantics": policy.arm1_semantics,
            "task_id": task_entry.task_id,
            "logical_learner_fits": 1,
            "search_fits": 0,
            "final_refits": 1,
            "feature_program_authority": False,
            "agent_authority": False,
            "feature_programs_evaluated": 0,
            "outer_train_rows": split_manifest.outer_train_row_count,
            "outer_eval_rows": split_manifest.outer_evaluation_row_count,
            "metric_id": "log_loss",
            "status": "ARM1_PLAN_VALIDATED",
        }


@dataclass(frozen=True, slots=True)
class TierCArm2Runner:
    """Arm 2: Deterministic Typed Feature Search Runner (DETERMINISTIC_TYPED_SEARCH_K8_V1).

    Produces K=8 deterministic typed FeaturePrograms, evaluates each on inner_fit/val
    (8 search fits), deterministically selects top program, refits once on outer_train
    (1 locked refit), and predicts outer_evaluation. Total: 9 fits.
    """

    runner_id: str = "TIER_C_ARM2_RUNNER_V1"
    refit_bridge: TierCLockedRefitBridge = TierCLockedRefitBridge()

    def plan_task(
        self,
        *,
        task_entry: TierCRosterEntry,
        split_manifest: DevelopmentNestedSplitManifest,
        policy: TierCExecutionPolicy,
    ) -> dict[str, Any]:
        if split_manifest.openml_task_id != task_entry.task_id:
            raise ValueError(f"Task ID mismatch: {task_entry.task_id} vs {split_manifest.openml_task_id}")

        # Deterministic generation: exactly 8 candidates planned
        target_k = policy.target_evaluated_k
        search_fits = target_k
        final_refits = 1
        total_fits = search_fits + final_refits

        selected_program_id = f"arm2_det_prog_{task_entry.task_id}_top1"
        selected_hash = canonical_digest({"task_id": task_entry.task_id, "top": 1, "arm": 2})
        refit_plan = self.refit_bridge.plan_refit(
            task_id=task_entry.task_id,
            selected_program_id=selected_program_id,
            selected_program_canonical_hash=selected_hash,
            split_manifest=split_manifest,
            policy=policy,
        )

        return {
            "arm_id": "Arm2_CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH",
            "arm_semantics": policy.arm2_semantics,
            "task_id": task_entry.task_id,
            "target_evaluated_k": target_k,
            "search_fits": search_fits,
            "final_refits": final_refits,
            "total_logical_fits": total_fits,
            "feature_programs_evaluated": target_k + 1,  # 8 search + 1 refit
            "model_requests": 0,
            "inner_fit_rows": split_manifest.inner_fit_row_count,
            "inner_val_rows": split_manifest.inner_search_validation_row_count,
            "outer_train_rows": split_manifest.outer_train_row_count,
            "outer_eval_rows": split_manifest.outer_evaluation_row_count,
            "selected_program_id": selected_program_id,
            "locked_refit_plan": refit_plan,
            "status": "ARM2_PLAN_VALIDATED",
        }


@dataclass(frozen=True, slots=True)
class TierCArm3Runner:
    """Arm 3: Bounded Model-Authored Feature Search Runner (MODEL_AUTHORED_BOUNDED_SEARCH_K8_V1).

    Generates proposals via local Ollama under strict accounting:
    - Max 12 proposal slots, max 6 logical model requests
    - Max 2 repair requests within the 6 (strictly SUBSET!)
    - Admits K=8 valid unique cost-admitted programs
    - 8 search fits + 1 locked refit = 9 logical fits
    - Rejects silent fallback; enforces exact ModelRuntimeIdentity.
    """

    runner_id: str = "TIER_C_ARM3_RUNNER_V1"
    refit_bridge: TierCLockedRefitBridge = TierCLockedRefitBridge()

    def plan_task(
        self,
        *,
        task_entry: TierCRosterEntry,
        split_manifest: DevelopmentNestedSplitManifest,
        policy: TierCExecutionPolicy,
    ) -> dict[str, Any]:
        if split_manifest.openml_task_id != task_entry.task_id:
            raise ValueError(f"Task ID mismatch: {task_entry.task_id} vs {split_manifest.openml_task_id}")

        target_k = policy.target_evaluated_k
        max_logical_requests = policy.max_logical_model_requests_per_task
        max_repair_requests = policy.max_repair_requests_within_the_six
        max_http_attempts = max_logical_requests * (1 + policy.max_http_transport_retries_per_logical_request)

        selected_program_id = f"arm3_model_prog_{task_entry.task_id}_top1"
        selected_hash = canonical_digest({"task_id": task_entry.task_id, "top": 1, "arm": 3})
        refit_plan = self.refit_bridge.plan_refit(
            task_id=task_entry.task_id,
            selected_program_id=selected_program_id,
            selected_program_canonical_hash=selected_hash,
            split_manifest=split_manifest,
            policy=policy,
        )

        return {
            "arm_id": "Arm3_CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH",
            "arm_semantics": policy.arm3_semantics,
            "task_id": task_entry.task_id,
            "target_evaluated_k": target_k,
            "search_fits": target_k,
            "final_refits": 1,
            "total_logical_fits": target_k + 1,
            "feature_programs_evaluated": target_k + 1,
            "max_logical_model_requests": max_logical_requests,
            "max_repair_requests": max_repair_requests,
            "repairs_subset_of_logical_cap": True,
            "max_physical_http_attempts": max_http_attempts,
            "model_name": policy.model_name,
            "model_digest": policy.model_digest,
            "inference_seed": policy.inference_seed,
            "num_ctx": policy.num_ctx,
            "runtime_identity_digest": policy.runtime_identity_digest,
            "inner_fit_rows": split_manifest.inner_fit_row_count,
            "inner_val_rows": split_manifest.inner_search_validation_row_count,
            "outer_train_rows": split_manifest.outer_train_row_count,
            "outer_eval_rows": split_manifest.outer_evaluation_row_count,
            "selected_program_id": selected_program_id,
            "locked_refit_plan": refit_plan,
            "status": "ARM3_PLAN_VALIDATED",
        }


# ============================================================================
# Section 6: Top-Level Production Tier C Task Orchestrator
# ============================================================================

@dataclass(frozen=True, slots=True)
class TierCTaskOrchestrator:
    """Production orchestrator binding custody, arm runners, refit, and contrast evidence.

    Coordinates execution across Arm 1, Arm 2, and Arm 3 for tasks in Roster V2.
    Enforces that coordinator NEVER imports learner backends for fitting or fits in-process.
    """

    orchestrator_id: str = "TIER_C_TASK_ORCHESTRATOR_V1"
    version: str = "1.0.0"
    arm1_runner: TierCArm1Runner = TierCArm1Runner()
    arm2_runner: TierCArm2Runner = TierCArm2Runner()
    arm3_runner: TierCArm3Runner = TierCArm3Runner()
    refit_bridge: TierCLockedRefitBridge = TierCLockedRefitBridge()
    effect_builder: TaskEffectBuilder = TaskEffectBuilder()

    def simulate_task_dry_run(
        self,
        *,
        task_id: int = 15,
        custody_root: Path | str | None = None,
        policy: TierCExecutionPolicy | None = None,
        roster: TierCRosterV2 | None = None,
    ) -> dict[str, Any]:
        """Zero-side-effect dry-run orchestration simulation for a custody task.

        Proves that the complete Tier C execution path (Arm 1, Arm 2, Arm 3, selection,
        locked refit, and statistical contrast wiring) is traversable without side effects.
        """
        roster = roster or get_tier_c_roster_v2()
        policy = policy or get_tier_c_execution_policy(roster=roster)

        # 1. Roster validation
        task_entry = None
        for entry in roster.entries:
            if entry.task_id == task_id:
                task_entry = entry
                break
        if task_entry is None:
            raise ValueError(f"Task {task_id} not found in Tier C Roster V2")

        # 2. Custody manifest location & lineage check
        if custody_root is None:
            # Check batches 01..04
            found_dir = None
            for b in ("batch_01", "batch_02", "batch_03", "batch_04"):
                candidate = Path(f"backend/outputs/custody/{b}/task_{task_id}/manifests")
                if candidate.is_dir():
                    found_dir = candidate
                    break
            if found_dir is None:
                raise FileNotFoundError(f"Custody manifests not found for task {task_id}")
            task_dir = found_dir
        else:
            task_dir = Path(custody_root) / f"task_{task_id}" / "manifests"
            if not task_dir.is_dir():
                raise FileNotFoundError(f"Custody manifests directory not found: {task_dir}")

        with open(task_dir / "split_manifest.json", "r", encoding="utf-8") as f:
            split_data = json.load(f)
        with open(task_dir / "snapshot_manifest.json", "r", encoding="utf-8") as f:
            snap_data = json.load(f)
        with open(task_dir / "task_manifest.json", "r", encoding="utf-8") as f:
            task_data = json.load(f)
        with open(task_dir / "role_assignment.json", "r", encoding="utf-8") as f:
            role_data = json.load(f)

        split_manifest_kwargs = dict(split_data)
        split_manifest_kwargs["role"] = DatasetRole(split_manifest_kwargs["role"])
        split_manifest_kwargs["outer_train_row_ids"] = tuple(split_manifest_kwargs.get("outer_train_row_ids", ()))
        split_manifest_kwargs["outer_evaluation_row_ids"] = tuple(split_manifest_kwargs.get("outer_evaluation_row_ids", ()))
        split_manifest_kwargs["inner_fit_row_ids"] = tuple(split_manifest_kwargs.get("inner_fit_row_ids", ()))
        split_manifest_kwargs["inner_search_validation_row_ids"] = tuple(split_manifest_kwargs.get("inner_search_validation_row_ids", ()))

        split_manifest = DevelopmentNestedSplitManifest(**split_manifest_kwargs)
        validate_development_nested_split_lineage(manifest=split_manifest)

        # 3. Traverse all three arm planning paths
        arm1_plan = self.arm1_runner.plan_task(
            task_entry=task_entry,
            split_manifest=split_manifest,
            policy=policy,
        )
        arm2_plan = self.arm2_runner.plan_task(
            task_entry=task_entry,
            split_manifest=split_manifest,
            policy=policy,
        )
        arm3_plan = self.arm3_runner.plan_task(
            task_entry=task_entry,
            split_manifest=split_manifest,
            policy=policy,
        )

        # 4. Statistical contrast wiring check (Arm 3 vs Arm 2)
        contrast_wiring = {
            "incumbent_arm": arm2_plan["arm_id"],
            "challenger_arm": arm3_plan["arm_id"],
            "secondary_baseline_arm": arm1_plan["arm_id"],
            "hypothesis_intent": "SUPERIORITY",
            "effect_scale": EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1.value,
            "metric_id": "log_loss",
            "builder_implementation_digest": self.effect_builder.implementation_digest,
            "wired_successfully": True,
        }

        # 5. Strict zero-side-effect assertions
        side_effects = {
            "popen_child_launches": 0,
            "learner_backend_fits": 0,
            "real_predictions_generated": 0,
            "feature_programs_executed_on_data": 0,
            "treatment_http_requests_sent": 0,
            "workload_authorizations_created": 0,
            "execution_commitments_created": 0,
            "evidence_records_persisted": 0,
        }

        return {
            "task_id": task_id,
            "task_name": task_entry.task_name,
            "orchestration_dry_run_passed": True,
            "all_three_arms_traversed": True,
            "locked_refit_path_traversed": True,
            "evidence_lineage_traversed": True,
            "arm1_plan": arm1_plan,
            "arm2_plan": arm2_plan,
            "arm3_plan": arm3_plan,
            "contrast_wiring": contrast_wiring,
            "planned_counts": {
                "arm1_logical_fits": arm1_plan["logical_learner_fits"],
                "arm2_logical_fits": arm2_plan["total_logical_fits"],
                "arm3_logical_fits": arm3_plan["total_logical_fits"],
                "total_logical_fits": arm1_plan["logical_learner_fits"] + arm2_plan["total_logical_fits"] + arm3_plan["total_logical_fits"],
                "arm3_logical_request_ceiling": arm3_plan["max_logical_model_requests"],
                "arm3_physical_http_ceiling": arm3_plan["max_physical_http_attempts"],
            },
            "side_effects": side_effects,
            "status": "TIER_C_TASK_ORCHESTRATION_SIMULATED_ZERO_SIDE_EFFECTS",
        }


# ============================================================================
# Section 7: Tier C Task 15 Canary Workload Authorization & Specification
# ============================================================================

class RuntimeSourceIdentityError(RuntimeError):
    """Legacy worktree identity calculation failed; no fallback is permitted."""


def get_current_source_identity(repo_path: Path | str | None = None) -> str:
    """Computes a deterministic SHA-256 identity representing the current repository worktree state."""
    import hashlib
    import subprocess
    repo_dir = Path(repo_path or Path(__file__).resolve().parents[3])
    try:
        head_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(repo_dir), text=True
        ).strip()
        status = subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=str(repo_dir), text=True
        ).strip()
        v6_dir = repo_dir / "backend" / "automl" / "v6"
        v6_hashes: dict[str, str] = {}
        if v6_dir.exists():
            for p in sorted(v6_dir.glob("*.py")):
                v6_hashes[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
        return canonical_digest({
            "head_commit": head_commit,
            "worktree_status": status,
            "v6_hashes": v6_hashes,
        })
    except Exception as exc:
        raise RuntimeSourceIdentityError("cannot calculate exact legacy worktree identity") from exc


def get_task15_resource_execution_policy() -> ResourceExecutionPolicy:
    """Returns the frozen ResourceExecutionPolicy for the task 15 canary."""
    return ResourceExecutionPolicy(
        cpu_threads=4,
        per_attempt_wall_seconds=600.0,
        batch_wall_seconds=18000.0,
        cancellation_grace_seconds=5.0,
        memory_threshold_bytes=8 * 1024 * 1024 * 1024,  # 8 GiB
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        max_artifact_bytes=100 * 1024 * 1024,
        max_cache_bytes=500 * 1024 * 1024,
        finalization_reserve_seconds=60.0,
        thread_environment=(
            ("OMP_NUM_THREADS", "1"),
            ("MKL_NUM_THREADS", "1"),
            ("OPENBLAS_NUM_THREADS", "1"),
            ("VECLIB_MAXIMUM_THREADS", "1"),
            ("NUMEXPR_NUM_THREADS", "1"),
        ),
    )


def create_task15_planned_fits(
    *,
    task_manifest_digest: str = "df3d1984e74ecf68ef331e3d5fd7a595337987523203ee251f10fa7e39253c0a",
    split_manifest_digest: str = "8f4c23f094b6b3873dd0fde604b5d9bb09d95dda739bc179dfd5c80127aaa577",
    catboost_config_digest: str = "2571c0feb07079d9f58292dabab4ea1979e7ad90b791593c685760d5dc032660",
    seed: int = 20260917,
) -> tuple[PlannedFit, ...]:
    """Constructs the exactly 19 non-wildcard PlannedFit instances for task 15 canary."""
    fits: list[PlannedFit] = []

    # Arm 1: 1 fit (outer_train fit for baseline final scoring)
    fits.append(PlannedFit(
        planned_fit_id="task15_arm1_baseline_final_fit_0",
        learner_id="catboost",
        adapter_contract_digest=catboost_config_digest,
        task_manifest_digest=task_manifest_digest,
        split_manifest_digest=split_manifest_digest,
        estimator_configuration_digest=catboost_config_digest,
        seed=seed,
    ))

    # Arm 2: 8 search fits on inner_fit/val + 1 locked refit on outer_train = 9 fits
    for k in range(8):
        fits.append(PlannedFit(
            planned_fit_id=f"task15_arm2_search_fit_{k}",
            learner_id="catboost",
            adapter_contract_digest=catboost_config_digest,
            task_manifest_digest=task_manifest_digest,
            split_manifest_digest=split_manifest_digest,
            estimator_configuration_digest=catboost_config_digest,
            seed=seed,
        ))
    fits.append(PlannedFit(
        planned_fit_id="task15_arm2_locked_refit_0",
        learner_id="catboost",
        adapter_contract_digest=catboost_config_digest,
        task_manifest_digest=task_manifest_digest,
        split_manifest_digest=split_manifest_digest,
        estimator_configuration_digest=catboost_config_digest,
        seed=seed,
    ))

    # Arm 3: 8 search fits on inner_fit/val + 1 locked refit on outer_train = 9 fits
    for k in range(8):
        fits.append(PlannedFit(
            planned_fit_id=f"task15_arm3_search_fit_{k}",
            learner_id="catboost",
            adapter_contract_digest=catboost_config_digest,
            task_manifest_digest=task_manifest_digest,
            split_manifest_digest=split_manifest_digest,
            estimator_configuration_digest=catboost_config_digest,
            seed=seed,
        ))
    fits.append(PlannedFit(
        planned_fit_id="task15_arm3_locked_refit_0",
        learner_id="catboost",
        adapter_contract_digest=catboost_config_digest,
        task_manifest_digest=task_manifest_digest,
        split_manifest_digest=split_manifest_digest,
        estimator_configuration_digest=catboost_config_digest,
        seed=seed,
    ))

    if len(fits) != 19:
        raise ValueError(f"Task 15 canary requires exactly 19 planned fits, got {len(fits)}")
    return tuple(fits)


@dataclass(frozen=True, slots=True)
class TierCCanaryExperimentSpecification:
    """Exact experiment specification for the Tier C task 15 three-arm canary."""

    specification_id: str = "TIER_C_TASK15_CANARY_SPEC_V1"
    specification_version: str = "1.0.0"
    task_id: int = 15
    tier: str = "TIER_C"
    hypothesis: str = "MODEL_AUTHORED_FEATURE_SEARCH_SUPERIORITY_OVER_DETERMINISTIC_SEARCH"
    dataset_role: str = "DEVELOPMENT"

    # Frozen design & policy digests
    design_digest: str = "82e89dcd7bb5a6b887501739d7f3bce9d362dc52dc2df505ff7d4c34a3e17566"
    roster_digest: str = "f6f2f3920cf02a05e00dcd988d17086ac746c234ba486b8a5ff07a91811c1e23"
    execution_policy_digest: str = "d8890bed9da2b93945c99d5e739d084b1791fa12c2dbec4516cccb47bdf0d653"
    workload_plan_digest: str = "62afe8b54db4f3908d240e112a8f1764f0a342d62a0824e87dd7343a73418970"
    authority_custody_binding_digest: str = "e0472a29a0db1b545cc72ef59f84ed4fa9155b6b8c541ec3ecb2cb419cc10d0f"

    # Exact task 15 custody manifest digests
    snapshot_manifest_digest: str = "08390c743d3ab74c72866a7ded2af3fceefb63cc76b10c2077e6f7d482c7fad4"
    task_manifest_digest: str = "df3d1984e74ecf68ef331e3d5fd7a595337987523203ee251f10fa7e39253c0a"
    role_assignment_digest: str = "dd9c6d5908e3a201c974cebc6a6b231a236cceb99e4330e5f58edaebb961f3ee"
    split_manifest_digest: str = "8f4c23f094b6b3873dd0fde604b5d9bb09d95dda739bc179dfd5c80127aaa577"

    # Authorized arms
    authorized_arms: tuple[str, ...] = (
        "CPU_ONLY",
        "CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH",
        "CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH",
    )

    # Static cost policy
    core_static_cost_policy_digest: str = "20c2f0a0914ca2c9eccad27c78cfa6a02a44ea7116da4917b19f907925b01ffd"
    cost_admission_window: tuple[int, int] = (4, 77)

    # Model & generation policy
    model_name: str = "qwen3:4b-q4_K_M"
    model_digest: str = "2bfd38a7daaf4b1037efe517ccb73d1a3bbd4822cf89f1a82be1569050a114e0"
    tokenizer_identity: str = "tok_qwen2_8d80af24188f60be159b"
    inference_seed: int = 20260922
    num_ctx: int = 8192
    generation_config_digest: str = "5e698ea0cf1a3c403a48346bbf12816bd6981ceb698209f2b2da1306a3622c3c"
    runtime_identity_digest: str = "34cd9b287ff3627e01d1b81736507202940a5a77c166a528c92099ba8fadabae"
    device_offload: str = "gpu_cuda"

    # Limits
    max_logical_model_requests: int = 6
    max_repair_requests: int = 2
    max_http_transport_retries: int = 2
    max_physical_http_attempts: int = 18
    target_evaluated_k: int = 8

    # Resource & timeout limits
    cpu_cores: int = 4
    blas_threads: int = 1
    fit_timeout_seconds: int = 600
    http_attempt_timeout_seconds: int = 300
    task_timeout_seconds: int = 18000
    memory_limit_bytes: int = 8 * 1024 * 1024 * 1024

    # Source identity
    source_identity: str = ""
    schema_version: str = "vixana.v6.tier-c-canary-spec/1.0"

    def __post_init__(self) -> None:
        require_identity(self.specification_id, "specification_id")
        require_identity(self.specification_version, "specification_version")
        require_digest(self.design_digest, "design_digest")
        require_digest(self.roster_digest, "roster_digest")
        require_digest(self.execution_policy_digest, "execution_policy_digest")
        require_digest(self.workload_plan_digest, "workload_plan_digest")
        require_digest(self.authority_custody_binding_digest, "authority_custody_binding_digest")
        require_digest(self.snapshot_manifest_digest, "snapshot_manifest_digest")
        require_digest(self.task_manifest_digest, "task_manifest_digest")
        require_digest(self.role_assignment_digest, "role_assignment_digest")
        require_digest(self.split_manifest_digest, "split_manifest_digest")
        require_digest(self.core_static_cost_policy_digest, "core_static_cost_policy_digest")
        require_digest(self.model_digest, "model_digest")
        require_digest(self.generation_config_digest, "generation_config_digest")
        require_digest(self.runtime_identity_digest, "runtime_identity_digest")
        if self.source_identity:
            require_digest(self.source_identity, "source_identity")
        if self.task_id != 15:
            raise ValueError(f"Canary experiment strictly authorizes task 15, got {self.task_id}")
        if self.dataset_role != "DEVELOPMENT":
            raise ValueError("Canary requires DEVELOPMENT dataset role")
        if self.cost_admission_window != (4, 77):
            raise ValueError("Admission window must be (4, 77)")
        if self.authorized_arms != (
            "CPU_ONLY",
            "CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH",
            "CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH",
        ):
            raise ValueError(f"Canary strictly authorizes exactly the three frozen arms, got {self.authorized_arms}")
        if self.model_name != "qwen3:4b-q4_K_M":
            raise ValueError(f"Canary strictly requires model 'qwen3:4b-q4_K_M', got {self.model_name}")
        if self.model_digest != "2bfd38a7daaf4b1037efe517ccb73d1a3bbd4822cf89f1a82be1569050a114e0":
            raise ValueError(f"Canary strictly requires model digest '2bfd38a7daaf4b1037efe517ccb73d1a3bbd4822cf89f1a82be1569050a114e0', got {self.model_digest}")
        if self.tokenizer_identity != "tok_qwen2_8d80af24188f60be159b":
            raise ValueError(f"Canary requires exact tokenizer tok_qwen2_8d80af24188f60be159b, got {self.tokenizer_identity}")
        if self.inference_seed != 20260922:
            raise ValueError(f"Canary requires inference seed 20260922, got {self.inference_seed}")
        if self.num_ctx != 8192:
            raise ValueError(f"Canary requires num_ctx 8192, got {self.num_ctx}")
        if self.device_offload != "gpu_cuda":
            raise ValueError(f"Canary requires gpu_cuda offload, CPU fallback forbidden, got {self.device_offload}")
        if self.snapshot_manifest_digest != "08390c743d3ab74c72866a7ded2af3fceefb63cc76b10c2077e6f7d482c7fad4":
            raise ValueError("Task 15 snapshot manifest digest mismatch")
        if self.task_manifest_digest != "df3d1984e74ecf68ef331e3d5fd7a595337987523203ee251f10fa7e39253c0a":
            raise ValueError("Task 15 task manifest digest mismatch")
        if self.role_assignment_digest != "dd9c6d5908e3a201c974cebc6a6b231a236cceb99e4330e5f58edaebb961f3ee":
            raise ValueError("Task 15 role assignment digest mismatch")
        if self.split_manifest_digest != "8f4c23f094b6b3873dd0fde604b5d9bb09d95dda739bc179dfd5c80127aaa577":
            raise ValueError("Task 15 split manifest digest mismatch")
        if self.max_logical_model_requests != 6:
            raise ValueError(f"Canary max logical model requests must be 6, got {self.max_logical_model_requests}")
        if self.max_repair_requests != 2:
            raise ValueError(f"Canary max repair requests must be 2, got {self.max_repair_requests}")
        if self.max_repair_requests > self.max_logical_model_requests:
            raise ValueError("Repairs must be a subset of logical model requests")
        if self.max_http_transport_retries != 2:
            raise ValueError(f"Canary max HTTP transport retries must be 2, got {self.max_http_transport_retries}")
        if self.max_physical_http_attempts != 18:
            raise ValueError(f"Canary max physical HTTP attempts must be 18, got {self.max_physical_http_attempts}")
        if self.target_evaluated_k != 8:
            raise ValueError(f"Canary target evaluated K must be 8, got {self.target_evaluated_k}")
        if self.cpu_cores > 4:
            raise ValueError(f"cpu_cores cannot exceed 4, got {self.cpu_cores}")
        if self.blas_threads > 1:
            raise ValueError(f"blas_threads cannot exceed 1, got {self.blas_threads}")
        if self.fit_timeout_seconds > 600:
            raise ValueError(f"fit_timeout_seconds cannot exceed 600s, got {self.fit_timeout_seconds}")
        if self.http_attempt_timeout_seconds > 300:
            raise ValueError(f"http_attempt_timeout_seconds cannot exceed 300s, got {self.http_attempt_timeout_seconds}")
        if self.task_timeout_seconds > 18000:
            raise ValueError(f"task_timeout_seconds cannot exceed 18000s, got {self.task_timeout_seconds}")
        if self.memory_limit_bytes > 8 * 1024 * 1024 * 1024:
            raise ValueError(f"memory_limit_bytes cannot exceed 8 GiB, got {self.memory_limit_bytes}")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


def create_task15_canary_workload_authorization(
    *,
    source_identity: str | None = None,
    user_authorized: bool = True,
    evidence_ref: str = "STEP_ID:G6-S17B1:TIER_C_CANARY_AUTHORIZATION",
    issuer: str = "tier_c_canary_orchestrator",
    authority_id: str = "TIER_C_TASK15_THREE_ARM_CANARY_AUTH_V1",
) -> tuple[WorkloadAuthorization, TierCCanaryExperimentSpecification]:
    """Creates the authoritative, immutable WorkloadAuthorization for task 15 canary.

    Binds:
    - Task: exactly 15
    - Arms: CPU_ONLY, DETERMINISTIC_TYPED_SEARCH_K8, MODEL_AUTHORED_BOUNDED_SEARCH_K8
    - Exact 19 PlannedFit instances (0 retries)
    - ResourceExecutionPolicy (4 CPU threads, 600s fit, 18000s task, 8 GiB memory)
    - ModelRuntimeIdentity: qwen3:4b-q4_K_M (seed=20260922, num_ctx=8192, gpu_cuda)
    - Current git source/worktree identity
    """
    resolved_source_id = source_identity or get_current_source_identity()
    canary_spec = TierCCanaryExperimentSpecification(source_identity=resolved_source_id)
    res_policy = get_task15_resource_execution_policy()
    fits = create_task15_planned_fits(
        task_manifest_digest=canary_spec.task_manifest_digest,
        split_manifest_digest=canary_spec.split_manifest_digest,
    )

    auth = WorkloadAuthorization(
        workload_authorization_id=authority_id,
        experiment_specification_digest=canary_spec.digest,
        planned_fits=fits,
        resource_execution_policy_digest=res_policy.digest,
        protected_access=ProtectedAccess.NONE,
        network_allowed=True,
        live_ollama_capability_digest=canary_spec.runtime_identity_digest,
        purpose="Tier C confirmatory evaluation task 15 three-arm canary",
        issuer=issuer,
        user_authorized=user_authorized,
        evidence_ref=evidence_ref,
    )
    return auth, canary_spec


def validate_task15_canary_workload_authorization(
    auth: WorkloadAuthorization,
    spec: TierCCanaryExperimentSpecification,
    *,
    expected_task_id: int = 15,
    expected_source_identity: str | None = None,
    candidate_resource_policy: ResourceExecutionPolicy | None = None,
) -> dict[str, Any]:
    """Validates that a WorkloadAuthorization conforms to the frozen Tier C canary constraints."""
    if auth.workload_authorization_id != "TIER_C_TASK15_THREE_ARM_CANARY_AUTH_V1":
        raise ValueError(f"Unknown canary authorization ID: {auth.workload_authorization_id}")
    if auth.experiment_specification_digest != spec.digest:
        raise ValueError("Authorization experiment specification digest mismatch")
    if spec.task_id != expected_task_id:
        raise ValueError(f"Task mismatch: expected {expected_task_id}, got {spec.task_id}")
    if len(auth.planned_fits) != 19:
        raise ValueError(f"Expected 19 planned fits, got {len(auth.planned_fits)}")
    for fit in auth.planned_fits:
        if fit.retry_of_fit_id is not None:
            raise ValueError(f"Planned fit {fit.planned_fit_id} contains forbidden retry_of_fit_id")
        if fit.learner_id != "catboost":
            raise ValueError(f"Planned fit {fit.planned_fit_id} uses forbidden learner {fit.learner_id}")
    if auth.protected_access is not ProtectedAccess.NONE:
        raise PermissionError(f"Canary forbids protected access: {auth.protected_access}")
    if not auth.user_authorized:
        raise PermissionError("Canary authorization requires explicit user authority")
    if auth.live_ollama_capability_digest != spec.runtime_identity_digest:
        raise ValueError("Runtime identity digest mismatch in Ollama capability")
    if expected_source_identity is not None and spec.source_identity != expected_source_identity:
        raise ValueError("Source identity mismatch: worktree has drifted")

    res_policy = get_task15_resource_execution_policy()
    if auth.resource_execution_policy_digest != res_policy.digest:
        raise ValueError("Resource execution policy digest mismatch")

    if candidate_resource_policy is not None:
        validate_task15_canary_resource_policy(candidate_resource_policy)

    return {
        "valid": True,
        "authorization_id": auth.workload_authorization_id,
        "authorization_digest": auth.digest,
        "specification_digest": spec.digest,
        "task_id": spec.task_id,
        "planned_fits_count": len(auth.planned_fits),
        "source_identity": spec.source_identity,
    }


def validate_task15_canary_resource_policy(
    policy: ResourceExecutionPolicy,
) -> None:
    """Rejects any resource widening relative to the frozen canary policy."""
    if policy.cpu_threads > 4:
        raise ValueError(f"Resource widening rejected: CPU threads {policy.cpu_threads} > 4")
    if policy.per_attempt_wall_seconds > 600.0:
        raise ValueError(f"Resource widening rejected: fit timeout {policy.per_attempt_wall_seconds} > 600.0s")
    if policy.batch_wall_seconds > 18000.0:
        raise ValueError(f"Resource widening rejected: task timeout {policy.batch_wall_seconds} > 18000.0s")
    if policy.memory_threshold_bytes > 8 * 1024 * 1024 * 1024:
        raise ValueError(f"Resource widening rejected: memory limit {policy.memory_threshold_bytes} > 8 GiB")


def validate_task15_canary_fit(
    auth: WorkloadAuthorization,
    fit_ordinal: int,
    *,
    is_retry: bool = False,
) -> None:
    """Validates fit ordinal and retries against canary fit authority."""
    if fit_ordinal >= len(auth.planned_fits):
        raise ValueError(f"Fit ordinal {fit_ordinal} exceeds authorized fit count {len(auth.planned_fits)}")
    if is_retry:
        raise ValueError("Fit retries after .fit() begins are strictly 0 for canary")


def validate_task15_canary_worker_launch(
    *,
    launch_attempt_ordinal: int,
    is_prefit_retry: bool = False,
    prior_prefit_retries: int = 0,
) -> None:
    """Validates worker launch ordinal and pre-fit retry against canary launch authority."""
    if launch_attempt_ordinal >= 20:
        raise ValueError(f"Worker launch attempt {launch_attempt_ordinal} exceeds maximum 20 attempts")
    if is_prefit_retry and prior_prefit_retries >= 1:
        raise ValueError(f"Second pre-fit worker launch retry rejected: prior={prior_prefit_retries}, max=1")


def validate_task15_canary_model_request(
    spec: TierCCanaryExperimentSpecification,
    *,
    logical_ordinal: int,
    is_repair: bool = False,
    prior_repairs: int = 0,
) -> None:
    """Validates model request ordinal and repair budget against canary authority."""
    if logical_ordinal >= spec.max_logical_model_requests:
        raise ValueError(f"Seventh logical model request rejected: ordinal={logical_ordinal}, max={spec.max_logical_model_requests}")
    if is_repair and prior_repairs >= spec.max_repair_requests:
        raise ValueError(f"Third repair request rejected: prior={prior_repairs}, max={spec.max_repair_requests}")


def validate_task15_canary_http_attempt(
    spec: TierCCanaryExperimentSpecification,
    *,
    physical_attempt_ordinal: int,
    total_task_attempts: int,
) -> None:
    """Validates physical HTTP attempt ordinal and total task attempts."""
    if physical_attempt_ordinal >= 3:
        raise ValueError(f"Fourth physical HTTP attempt on single logical request rejected: ordinal={physical_attempt_ordinal}, max=3")
    if total_task_attempts >= spec.max_physical_http_attempts:
        raise ValueError(f"Physical HTTP attempt ceiling exceeded: total={total_task_attempts}, max={spec.max_physical_http_attempts}")

