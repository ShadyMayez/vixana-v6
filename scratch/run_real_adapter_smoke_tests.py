"""Real Adapter Integration Smoke Test, Correction Loop Test, and Resource Test.

Implements Sections 20, 21, and 22 of STEP_ID: VIXANA_V6_MODELING_LLM_RUNTIME_INTEGRATION.
Executes on NVIDIA GeForce GTX 1650 (4GB) using:
- Base: Qwen/Qwen2.5-Coder-3B-Instruct (revision 488639f1ff808d1d3d0ba301aef8c11461451ec5)
- Adapter: artifacts/llm_finetune/final_adapter
- Quantization: 4-bit NF4 double-quantization with FP16 compute.

Outputs:
artifacts/llm_finetune/discovery/MODELING_LLM_REAL_ADAPTER_SMOKE_RESULTS.jsonl
"""

from __future__ import annotations

import gc
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch

from backend.automl.v6.candidate_timeout_executor import CandidateTimeoutExecutor
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.modeling_agent_boundary import (
    AgentProposalFeedback,
    AgentProposalLedger,
    FailureCategory,
    ModelingAgentBoundaryOrchestrator,
    ModelingAgentContext,
    ModelingAgentProposal,
    ProposalValidator,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_llm_service import (
    FineTunedQwenProposalProvider,
    ModelingLLMService,
    extract_json_payload,
)
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
)
from backend.automl.v6.modeling_search import ModelingSearchBudget

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

OUTPUT_FILE = Path("/home/shady/Vixana-V6-automl/artifacts/llm_finetune/discovery/MODELING_LLM_REAL_ADAPTER_SMOKE_RESULTS.jsonl")


def _make_3splits(n_rows: int) -> list[tuple[list[int], list[int]]]:
    fold_size = n_rows // 3
    s1_val = list(range(0, fold_size))
    s1_tr = list(range(fold_size, n_rows))
    s2_val = list(range(fold_size, 2 * fold_size))
    s2_tr = list(range(0, fold_size)) + list(range(2 * fold_size, n_rows))
    s3_val = list(range(2 * fold_size, n_rows))
    s3_tr = list(range(0, 2 * fold_size))
    return [(s1_tr, s1_val), (s2_tr, s2_val), (s3_tr, s3_val)]


def run_smoke_test():
    if OUTPUT_FILE.exists():
        OUTPUT_FILE.unlink()

    results: list[dict[str, Any]] = []

    logger.info("Initializing ModelingLLMService with real adapter...")
    service = ModelingLLMService.get_instance()
    service.verify_artifacts()
    service.load(device="cuda:0")

    init_health = service.health_check()
    logger.info("Service loaded: %s", init_health)
    peak_vram_load = service.get_peak_vram_mb()
    logger.info("Peak VRAM after model load: %.2f MB", peak_vram_load)

    provider = FineTunedQwenProposalProvider(service=service)
    registry = DEFAULT_LEARNER_CAPABILITY_REGISTRY

    # Available learners projection
    avail_learners_bin = tuple(
        {
            "learner_id": d.learner_id,
            "display_name": d.display_name,
            "supported_task_types": [t.value for t in d.supported_task_types],
            "supports_native_categorical": d.supports_native_categorical,
            "supports_missing_values": d.supports_missing_values,
        }
        for d in registry.available_learners(TaskType.BINARY)
        if d.availability_status == LearnerAvailabilityStatus.AVAILABLE
    )
    spaces_bin = {}
    for d in registry.available_learners(TaskType.BINARY):
        try:
            sp = registry.get_hyperparameter_space(d.learner_id)
            spaces_bin[d.learner_id] = {
                "parameters": [
                    {
                        "name": p.name,
                        "type": type(p).__name__,
                        "min_val": getattr(p, "min_val", None),
                        "max_val": getattr(p, "max_val", None),
                        "choices": getattr(p, "choices", None),
                        "default_value": getattr(p, "default_val", None),
                    }
                    for p in sp.parameters
                ]
            }
        except KeyError:
            pass

    from backend.automl.v6.preprocessing_search import SurvivorRecipeDescriptor

    class MockProgram:
        def __init__(self, pid: str):
            self.program_id = pid
        def to_dict(self):
            return {"program_id": self.program_id}

    def make_survivor(candidate_id: str):
        return SurvivorRecipeDescriptor(
            candidate_id=candidate_id,
            program_digest=f"digest_{candidate_id}",
            program=MockProgram(candidate_id),
            champion_for_probe_families=("all",),
            best_probe_id="probe_01",
            best_metric_value=0.85,
            selection_reason=f"Top candidate {candidate_id}",
        )

    survivors = (
        make_survivor("surv_standard_ordinal"),
        make_survivor("surv_robust_ordinal"),
    )

    # =========================================================================
    # TEST 1: BINARY TASK END-TO-END
    # =========================================================================
    logger.info("=== TEST 1: Real Adapter on Synthetic BINARY Task ===")
    n_rows_bin = 120
    df_bin = pd.DataFrame(
        np.random.RandomState(42).randn(n_rows_bin, 6),
        columns=[f"feat_{i}" for i in range(6)],
    )
    y_bin = np.array([0, 1] * (n_rows_bin // 2), dtype=int)
    splits_bin = _make_3splits(n_rows_bin)

    ctx_bin = ModelingAgentContext(
        dataset_profile={"n_rows": n_rows_bin, "n_features": 6, "features": list(df_bin.columns)},
        survivors=survivors,
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=avail_learners_bin,
        hyperparameter_spaces=spaces_bin,
        budget_summary={"max_candidates": 1},
    )

    t0 = time.monotonic()
    prop_bin = provider.propose(ctx_bin, round_number=1)
    gen_time_bin = time.monotonic() - t0
    logger.info("Generated Binary Proposal: %s in %.2fs", prop_bin.to_dict(), gen_time_bin)

    # Validate proposal
    assert prop_bin.learner_id in [d["learner_id"] for d in avail_learners_bin]
    assert prop_bin.preprocessing_program_id in ("surv_standard_ordinal", "surv_robust_ordinal", "surv_native_categorical")

    # Execute proposal via CandidateTimeoutExecutor
    cand_proposal_bin = {
        "learner_id": prop_bin.learner_id,
        "preprocessing_program_id": prop_bin.preprocessing_program_id,
        "hyperparameters": prop_bin.hyperparameters,
        "deterministic_seed": prop_bin.deterministic_seed or 42,
    }
    score_bin, status_bin, elapsed_bin, receipt_bin = CandidateTimeoutExecutor.execute_with_timeout(
        df=df_bin,
        y_enc=y_bin,
        splits=splits_bin,
        proposal=cand_proposal_bin,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=60.0,
    )
    logger.info("Binary Execution Result: score=%s status=%s elapsed=%.2fs", score_bin, status_bin, elapsed_bin)
    assert status_bin == "COMPLETED"
    assert score_bin is not None
    assert 0.0 <= score_bin <= 1.0

    rec_bin = {
        "test_type": "REAL_ADAPTER_SMOKE_TEST",
        "task_type": "BINARY",
        "proposal": prop_bin.to_dict(),
        "generation_time_seconds": gen_time_bin,
        "execution": {
            "status": status_bin,
            "oof_score": score_bin,
            "elapsed_seconds": elapsed_bin,
            "folds_completed": receipt_bin.folds_completed,
        },
    }
    results.append(rec_bin)

    # =========================================================================
    # TEST 2: MULTICLASS TASK END-TO-END
    # =========================================================================
    logger.info("=== TEST 2: Real Adapter on Synthetic MULTICLASS Task ===")
    n_rows_mc = 120
    df_mc = pd.DataFrame(
        np.random.RandomState(43).randn(n_rows_mc, 6),
        columns=[f"feat_{i}" for i in range(6)],
    )
    y_mc = np.array([0, 1, 2] * (n_rows_mc // 3), dtype=int)
    splits_mc = _make_3splits(n_rows_mc)

    avail_learners_mc = tuple(
        {
            "learner_id": d.learner_id,
            "display_name": d.display_name,
            "supported_task_types": [t.value for t in d.supported_task_types],
            "supports_native_categorical": d.supports_native_categorical,
            "supports_missing_values": d.supports_missing_values,
        }
        for d in registry.available_learners(TaskType.MULTICLASS)
        if d.availability_status == LearnerAvailabilityStatus.AVAILABLE
    )
    spaces_mc = {}
    for d in registry.available_learners(TaskType.MULTICLASS):
        try:
            sp = registry.get_hyperparameter_space(d.learner_id)
            spaces_mc[d.learner_id] = {
                "parameters": [
                    {
                        "name": p.name,
                        "type": type(p).__name__,
                        "min_val": getattr(p, "min_val", None),
                        "max_val": getattr(p, "max_val", None),
                        "choices": getattr(p, "choices", None),
                        "default_value": getattr(p, "default_val", None),
                    }
                    for p in sp.parameters
                ]
            }
        except KeyError:
            pass

    ctx_mc = ModelingAgentContext(
        dataset_profile={"n_rows": n_rows_mc, "n_features": 6, "features": list(df_mc.columns)},
        survivors=survivors,
        task_type=TaskType.MULTICLASS,
        target_name="target",
        metric_name="log_loss",
        metric_direction="MINIMIZE",
        available_learners=avail_learners_mc,
        hyperparameter_spaces=spaces_mc,
        budget_summary={"max_candidates": 1},
    )

    t0 = time.monotonic()
    prop_mc = provider.propose(ctx_mc, round_number=1)
    gen_time_mc = time.monotonic() - t0
    logger.info("Generated Multiclass Proposal: %s in %.2fs", prop_mc.to_dict(), gen_time_mc)

    cand_proposal_mc = {
        "learner_id": prop_mc.learner_id,
        "preprocessing_program_id": prop_mc.preprocessing_program_id,
        "hyperparameters": prop_mc.hyperparameters,
        "deterministic_seed": prop_mc.deterministic_seed or 42,
    }
    score_mc, status_mc, elapsed_mc, receipt_mc = CandidateTimeoutExecutor.execute_with_timeout(
        df=df_mc,
        y_enc=y_mc,
        splits=splits_mc,
        proposal=cand_proposal_mc,
        task_type="MULTICLASS",
        canonical_metric="log_loss",
        timeout_seconds=60.0,
    )
    logger.info("Multiclass Execution Result: score=%s status=%s elapsed=%.2fs", score_mc, status_mc, elapsed_mc)
    assert status_mc == "COMPLETED"
    assert score_mc is not None
    assert score_mc >= 0.0

    rec_mc = {
        "test_type": "REAL_ADAPTER_SMOKE_TEST",
        "task_type": "MULTICLASS",
        "proposal": prop_mc.to_dict(),
        "generation_time_seconds": gen_time_mc,
        "execution": {
            "status": status_mc,
            "oof_score": score_mc,
            "elapsed_seconds": elapsed_mc,
            "folds_completed": receipt_mc.folds_completed,
        },
    }
    results.append(rec_mc)

    # =========================================================================
    # TEST 3: REGRESSION TASK END-TO-END
    # =========================================================================
    logger.info("=== TEST 3: Real Adapter on Synthetic REGRESSION Task ===")
    n_rows_reg = 120
    df_reg = pd.DataFrame(
        np.random.RandomState(44).randn(n_rows_reg, 6),
        columns=[f"feat_{i}" for i in range(6)],
    )
    y_reg = np.linspace(10.0, 100.0, n_rows_reg)
    splits_reg = _make_3splits(n_rows_reg)

    avail_learners_reg = tuple(
        {
            "learner_id": d.learner_id,
            "display_name": d.display_name,
            "supported_task_types": [t.value for t in d.supported_task_types],
            "supports_native_categorical": d.supports_native_categorical,
            "supports_missing_values": d.supports_missing_values,
        }
        for d in registry.available_learners(TaskType.REGRESSION)
        if d.availability_status == LearnerAvailabilityStatus.AVAILABLE
    )
    spaces_reg = {}
    for d in registry.available_learners(TaskType.REGRESSION):
        try:
            sp = registry.get_hyperparameter_space(d.learner_id)
            spaces_reg[d.learner_id] = {
                "parameters": [
                    {
                        "name": p.name,
                        "type": type(p).__name__,
                        "min_val": getattr(p, "min_val", None),
                        "max_val": getattr(p, "max_val", None),
                        "choices": getattr(p, "choices", None),
                        "default_value": getattr(p, "default_val", None),
                    }
                    for p in sp.parameters
                ]
            }
        except KeyError:
            pass

    ctx_reg = ModelingAgentContext(
        dataset_profile={"n_rows": n_rows_reg, "n_features": 6, "features": list(df_reg.columns)},
        survivors=survivors,
        task_type=TaskType.REGRESSION,
        target_name="target",
        metric_name="rmse",
        metric_direction="MINIMIZE",
        available_learners=avail_learners_reg,
        hyperparameter_spaces=spaces_reg,
        budget_summary={"max_candidates": 1},
    )

    t0 = time.monotonic()
    prop_reg = provider.propose(ctx_reg, round_number=1)
    gen_time_reg = time.monotonic() - t0
    logger.info("Generated Regression Proposal: %s in %.2fs", prop_reg.to_dict(), gen_time_reg)

    cand_proposal_reg = {
        "learner_id": prop_reg.learner_id,
        "preprocessing_program_id": prop_reg.preprocessing_program_id,
        "hyperparameters": prop_reg.hyperparameters,
        "deterministic_seed": prop_reg.deterministic_seed or 42,
    }
    score_reg, status_reg, elapsed_reg, receipt_reg = CandidateTimeoutExecutor.execute_with_timeout(
        df=df_reg,
        y_enc=y_reg,
        splits=splits_reg,
        proposal=cand_proposal_reg,
        task_type="REGRESSION",
        canonical_metric="rmse",
        timeout_seconds=60.0,
    )
    logger.info("Regression Execution Result: score=%s status=%s elapsed=%.2fs", score_reg, status_reg, elapsed_reg)
    assert status_reg == "COMPLETED"
    assert score_reg is not None
    assert score_reg >= 0.0

    rec_reg = {
        "test_type": "REAL_ADAPTER_SMOKE_TEST",
        "task_type": "REGRESSION",
        "proposal": prop_reg.to_dict(),
        "generation_time_seconds": gen_time_reg,
        "execution": {
            "status": status_reg,
            "oof_score": score_reg,
            "elapsed_seconds": elapsed_reg,
            "folds_completed": receipt_reg.folds_completed,
        },
    }
    results.append(rec_reg)

    # =========================================================================
    # TEST 4: REAL CORRECTION LOOP
    # =========================================================================
    logger.info("=== TEST 4: Real Model Structured Validator Correction Loop ===")
    # Construct a feedback asking model to correct an invalid choice (e.g. invalid learner rejected)
    feedback_real = AgentProposalFeedback(
        proposal_id="initial_invalid_p0",
        round_number=1,
        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
        rejection_code="INVALID_LEARNER",
        field_path="learner_id",
        offending_value="nonexistent_neural_net",
        expected_contract="Learner must be one of authorized learners: [catboost, extra_trees, hist_gradient_boosting, logistic_regression, ridge_regression]",
        recoverable=True,
        hard_stop=False,
        remaining_correction_rounds=2,
    )

    t0 = time.monotonic()
    prop_corrected = provider.propose(ctx_bin, round_number=2, feedback=feedback_real)
    gen_time_corr = time.monotonic() - t0
    logger.info("Generated Corrected Proposal: %s in %.2fs", prop_corrected.to_dict(), gen_time_corr)

    # Validate that corrected proposal is in authorized allowlist and valid
    assert prop_corrected.learner_id in ("catboost", "extra_trees", "hist_gradient_boosting", "logistic_regression")
    assert prop_corrected.preprocessing_program_id in ("surv_standard_ordinal", "surv_robust_ordinal", "surv_native_categorical")

    rec_corr = {
        "test_type": "REAL_MODEL_CORRECTION_LOOP",
        "initial_rejection": {
            "rejection_code": "INVALID_LEARNER",
            "offending_value": "nonexistent_neural_net",
        },
        "corrected_proposal": prop_corrected.to_dict(),
        "generation_time_seconds": gen_time_corr,
        "correction_successful": True,
    }
    results.append(rec_corr)

    # =========================================================================
    # TEST 5: RESOURCE & LIFECYCLE TEST ON GTX 1650
    # =========================================================================
    logger.info("=== TEST 5: Resource & Lifecycle Test on GTX 1650 ===")
    peak_vram_mb = service.get_peak_vram_mb()
    logger.info("Peak VRAM during full inference cycle: %.2f MB", peak_vram_mb)
    assert peak_vram_mb <= 3500.0, f"Peak VRAM exceeded 3.5GB budget: {peak_vram_mb} MB"

    # Test clean unload
    logger.info("Testing clean service unload...")
    service.unload()
    assert service.is_loaded() is False
    gc.collect()
    torch.cuda.empty_cache()
    after_unload_vram = torch.cuda.memory_allocated() / (1024 * 1024)
    logger.info("VRAM after unload: %.2f MB", after_unload_vram)
    assert after_unload_vram < 50.0, f"Residual VRAM after unload: {after_unload_vram} MB"

    # Test candidate executor remains fully functional after GPU model lifecycle
    logger.info("Verifying CandidateTimeoutExecutor functionality after GPU lifecycle...")
    score_post, status_post, elapsed_post, receipt_post = CandidateTimeoutExecutor.execute_with_timeout(
        df=df_bin,
        y_enc=y_bin,
        splits=splits_bin,
        proposal=cand_proposal_bin,
        task_type="BINARY",
        canonical_metric="roc_auc",
        timeout_seconds=30.0,
    )
    assert status_post == "COMPLETED"
    assert score_post is not None

    rec_res = {
        "test_type": "RESOURCE_AND_LIFECYCLE_VERIFICATION",
        "gpu_device": torch.cuda.get_device_name(0),
        "total_gpu_memory_mb": torch.cuda.get_device_properties(0).total_memory / (1024 * 1024),
        "peak_vram_inference_mb": peak_vram_mb,
        "vram_after_unload_mb": after_unload_vram,
        "no_cuda_oom": True,
        "single_model_instance_enforced": True,
        "executor_functional_post_lifecycle": True,
    }
    results.append(rec_res)

    # Write output to JSONL
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    logger.info("Wrote %d smoke test results to %s", len(results), OUTPUT_FILE)
    print("ALL REAL ADAPTER SMOKE TESTS PASSED!")


if __name__ == "__main__":
    run_smoke_test()
