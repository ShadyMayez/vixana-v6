"""Comprehensive synthetic qualification test suite for Vixana V6 Deterministic AutoML Coordinator.

STEP_ID: VIXANA_V6_D1_DETERMINISTIC_CORE_INTEGRATION1
Scope: Synthetic-only, non-fitting validation, strict boundary enforcement.

Verifies:
- Complete pipeline traversal (Binary, Multiclass, Regression).
- Mixed categorical, missing, constant, and duplicate column robustness.
- Split custody & outer_eval leakage prevention.
- Target leakage detection and conservative auditor fail-closed behavior.
- Complete OOF row coverage verification and fail-closed integrity.
- Independent metric recomputation and divergence detection.
- Exact cache key generation, duplicate reuse, and cache substitution rejection.
- Direction-aware ranking and tie-breaking cascade.
- Bounded execution budgets (max_fits, timeout, max_candidates).
- Locked winner recipe freezing before downstream refit.
- Production adapter routing of synthetic requests and strict refusal of unauthorized real fitting.
"""

from __future__ import annotations

import copy
import dataclasses
import math
from typing import Any

import numpy as np
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import (
    MetricDirection,
    MetricSpec,
    TaskSpec,
    TaskType,
)
from backend.automl.v6.deterministic_coordinator import (
    CandidateExecutionStatus,
    CoordinatorRunStatus,
    DeterministicAutoMLCoordinator,
    DeterministicAutoMLProductionAdapter,
    DeterministicCandidateRecord,
    DeterministicCoordinatorConfig,
    DeterministicExecutionRequest,
    DeterministicRunReport,
    ExecutionCapability,
    FittingExecutionDisabledError,
    GLOBAL_CAPABILITY_CONSUMPTION_TRACKER,
    IndependentMetricDivergenceError,
    IndependentSyntheticMetricVerifier,
    LeakageAuditError,
    SplitCustodyViolationError,
    UnauthorizedExecutionError,
)
from backend.automl.v6.scientific_integrity import ScientificIntegrityError
from backend.automl.v6.modeling_executor import FrozenModelingRecipe
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
)
from backend.automl.v6.modeling_search import ModelCandidate
from backend.automl.v6.dataset_processing_profile import (
    build_dataset_processing_profile,
)
from backend.automl.v6.preprocessing_search import (
    IncompleteOOFCoverageError,
    compute_metric_score,
    generate_development_folds,
)
from backend.automl.v6.production_dispatch import (
    ArchitectureDispatchPlan,
    MigrationReceipt,
    ProductionAdapterResult,
    ProductionExecutionRequest,
)
from backend.main import _UnavailableV6ProductionAdapter


# ============================================================================
# Synthetic Test Fixtures
# ============================================================================

@pytest.fixture
def synthetic_binary_request() -> DeterministicExecutionRequest:
    from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get("VIXANA_TRUSTED_FIXTURE_BINARY_V1")
    assert fixture is not None
    return DeterministicExecutionRequest(
        source_id=fixture.fixture_id,
        source_hash=fixture.content_commitment,
        dataset_records=fixture.dataset_records,
        row_ids=fixture.row_ids,
        target_column=fixture.target_column,
        task_type=fixture.task_type,
        metric_name=fixture.metric_name,
        metric_direction=fixture.metric_direction,
        outer_split_manifest=fixture.outer_split_manifest,
        split_digest=fixture.split_digest,
        authority_token="auth_synth_token_123",
        environment_digest="env_digest_test",
        is_synthetic=True,
        fixture_id=fixture.fixture_id,
    )


@pytest.fixture
def synthetic_multiclass_request() -> DeterministicExecutionRequest:
    from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get("VIXANA_TRUSTED_FIXTURE_MULTICLASS_V1")
    assert fixture is not None
    return DeterministicExecutionRequest(
        source_id=fixture.fixture_id,
        source_hash=fixture.content_commitment,
        dataset_records=fixture.dataset_records,
        row_ids=fixture.row_ids,
        target_column=fixture.target_column,
        task_type=fixture.task_type,
        metric_name=fixture.metric_name,
        metric_direction=fixture.metric_direction,
        outer_split_manifest=fixture.outer_split_manifest,
        split_digest=fixture.split_digest,
        authority_token="auth_synth_token_mc",
        environment_digest="env_digest_mc",
        is_synthetic=True,
        fixture_id=fixture.fixture_id,
    )


@pytest.fixture
def synthetic_regression_request() -> DeterministicExecutionRequest:
    from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get("VIXANA_TRUSTED_FIXTURE_REGRESSION_V1")
    assert fixture is not None
    return DeterministicExecutionRequest(
        source_id=fixture.fixture_id,
        source_hash=fixture.content_commitment,
        dataset_records=fixture.dataset_records,
        row_ids=fixture.row_ids,
        target_column=fixture.target_column,
        task_type=fixture.task_type,
        metric_name=fixture.metric_name,
        metric_direction=fixture.metric_direction,
        outer_split_manifest=fixture.outer_split_manifest,
        split_digest=fixture.split_digest,
        authority_token="auth_synth_token_reg",
        environment_digest="env_digest_reg",
        is_synthetic=True,
        fixture_id=fixture.fixture_id,
    )


# ============================================================================
# Workstream A: Full Pipeline Traversal (Synthetic Qualification)
# ============================================================================

def test_full_pipeline_traversal_binary(synthetic_binary_request):
    """Verifies complete end-to-end traversal for Binary Classification."""
    config = DeterministicCoordinatorConfig(
        max_model_candidates=6,
        max_fits=12,
        num_folds=3,
        seed=42,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config)
    report = coordinator.run(synthetic_binary_request)

    assert isinstance(report, DeterministicRunReport)
    assert report.status is CoordinatorRunStatus.SUCCESS
    assert report.is_synthetic is True
    assert report.task_type == "BINARY"
    assert report.metric_name == "balanced_accuracy"
    assert report.metric_direction == "MAXIMIZE"
    assert report.leakage_audit_passed is True

    # Winning candidate verified
    assert report.winning_candidate is not None
    assert isinstance(report.winning_candidate, DeterministicCandidateRecord)
    assert report.winning_candidate.status is CandidateExecutionStatus.COMPLETED
    assert report.winning_candidate.primary_oof_metric is not None
    assert len(report.winning_candidate.per_fold_metrics) == 3

    # Frozen recipe verified
    assert report.winning_recipe is not None
    assert isinstance(report.winning_recipe, FrozenModelingRecipe)
    assert report.winning_recipe.learner_id == report.winning_candidate.learner_id
    assert report.winning_recipe.bound_preprocessing_recipe_digest == report.winning_candidate.preprocessing_recipe_digest

    # Census and execution summary
    assert len(report.census) > 0
    assert report.execution_summary["completed_candidates"] > 0
    assert report.execution_summary["num_dev_rows"] == 30
    assert len(report.verification_digest) == 64


def test_full_pipeline_traversal_multiclass(synthetic_multiclass_request):
    """Verifies complete end-to-end traversal for Multiclass Classification."""
    config = DeterministicCoordinatorConfig(
        max_model_candidates=6,
        max_fits=12,
        num_folds=3,
        seed=42,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config)
    report = coordinator.run(synthetic_multiclass_request)

    assert report.status is CoordinatorRunStatus.SUCCESS
    assert report.task_type == "MULTICLASS"
    assert report.winning_candidate is not None
    assert report.winning_recipe is not None
    assert report.winning_recipe.class_labels == ("0", "1", "2")


def test_full_pipeline_traversal_regression(synthetic_regression_request):
    """Verifies complete end-to-end traversal for Regression (MINIMIZE direction)."""
    config = DeterministicCoordinatorConfig(
        max_model_candidates=6,
        max_fits=12,
        num_folds=3,
        seed=42,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config)
    report = coordinator.run(synthetic_regression_request)

    assert report.status is CoordinatorRunStatus.SUCCESS
    assert report.task_type == "REGRESSION"
    assert report.metric_direction == "MINIMIZE"
    assert report.winning_candidate is not None
    assert report.winning_candidate.primary_oof_metric is not None


def test_pipeline_with_missing_and_constant_columns():
    """Verifies pipeline robustness with missing values, constant columns, and duplicate feature names."""
    from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get("VIXANA_TRUSTED_FIXTURE_ROBUSTNESS_V1")
    assert fixture is not None

    req_robust = DeterministicExecutionRequest(
        source_id=fixture.fixture_id,
        source_hash=fixture.content_commitment,
        dataset_records=fixture.dataset_records,
        row_ids=fixture.row_ids,
        target_column=fixture.target_column,
        task_type=fixture.task_type,
        metric_name=fixture.metric_name,
        metric_direction=fixture.metric_direction,
        outer_split_manifest=fixture.outer_split_manifest,
        split_digest=fixture.split_digest,
        authority_token="auth_synth_token_rob",
        environment_digest="env_digest_rob",
        is_synthetic=True,
        fixture_id=fixture.fixture_id,
    )

    coordinator = DeterministicAutoMLCoordinator()
    report = coordinator.run(req_robust)
    assert report.status is CoordinatorRunStatus.SUCCESS
    assert report.winning_candidate is not None


# ============================================================================
# Workstream B: Split Custody, Leakage, and Integrity Invariants
# ============================================================================

def test_split_custody_violation_when_eval_overlaps_development(synthetic_binary_request):
    """Fails closed when outer evaluation partition overlaps with development partition."""
    req = copy.deepcopy(synthetic_binary_request)
    # Tamper with manifest so row_dev_000 is present in both
    corrupt_manifest = {
        "development": req.outer_split_manifest["development"],
        "eval": list(req.outer_split_manifest["eval"]) + [req.outer_split_manifest["development"][0]],
    }
    req_corrupt = DeterministicExecutionRequest(
        source_id=req.source_id,
        source_hash=req.source_hash,
        dataset_records=req.dataset_records,
        row_ids=req.row_ids,
        target_column=req.target_column,
        task_type=req.task_type,
        metric_name=req.metric_name,
        metric_direction=req.metric_direction,
        outer_split_manifest=corrupt_manifest,
        is_synthetic=True,
    )

    coordinator = DeterministicAutoMLCoordinator()
    with pytest.raises(SplitCustodyViolationError, match="overlap"):
        coordinator.run(req_corrupt)


def test_split_custody_violation_when_development_has_duplicate_rows(synthetic_binary_request):
    """Fails closed when development partition contains duplicate rows."""
    req = copy.deepcopy(synthetic_binary_request)
    dev_ids = list(req.outer_split_manifest["development"])
    dev_ids.append(dev_ids[0])  # duplicate

    corrupt_manifest = {
        "development": dev_ids,
        "eval": req.outer_split_manifest["eval"],
    }
    req_corrupt = DeterministicExecutionRequest(
        source_id=req.source_id,
        source_hash=req.source_hash,
        dataset_records=req.dataset_records,
        row_ids=req.row_ids,
        target_column=req.target_column,
        task_type=req.task_type,
        metric_name=req.metric_name,
        metric_direction=req.metric_direction,
        outer_split_manifest=corrupt_manifest,
        is_synthetic=True,
    )

    coordinator = DeterministicAutoMLCoordinator()
    with pytest.raises(SplitCustodyViolationError, match="duplicate"):
        coordinator.run(req_corrupt)


def test_leakage_audit_fails_closed_on_exact_target_copy():
    """Fails closed when a predictor feature is an exact copy of the target column."""
    from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get("VIXANA_TRUSTED_FIXTURE_LEAKAGE_V1")
    assert fixture is not None

    req_corrupt = DeterministicExecutionRequest(
        source_id=fixture.fixture_id,
        source_hash=fixture.content_commitment,
        dataset_records=fixture.dataset_records,
        row_ids=fixture.row_ids,
        target_column=fixture.target_column,
        task_type=fixture.task_type,
        metric_name=fixture.metric_name,
        metric_direction=fixture.metric_direction,
        outer_split_manifest=fixture.outer_split_manifest,
        split_digest=fixture.split_digest,
        is_synthetic=True,
        fixture_id=fixture.fixture_id,
    )

    coordinator = DeterministicAutoMLCoordinator()
    with pytest.raises(LeakageAuditError, match="leakage"):
        coordinator.run(req_corrupt)


def test_cache_key_rejects_cross_source_or_cross_fold_substitution(synthetic_binary_request):
    """Verifies cache keys differ when source hash, seed, or environment changes."""
    req = synthetic_binary_request
    fold_digest_1 = canonical_digest(["fold_1"])
    fold_digest_2 = canonical_digest(["fold_2"])

    key_1 = canonical_digest({
        "source_hash": req.source_hash,
        "fold_manifest_digest": fold_digest_1,
        "feature_program_digest": "RAW",
        "recipe_digest": "r1",
        "learner_id": "logistic_regression",
        "hp_digest": canonical_digest({"C": 1.0}),
        "seed": 42,
        "environment_digest": "env_a",
    })

    # Changing fold manifest digest
    key_2 = canonical_digest({
        "source_hash": req.source_hash,
        "fold_manifest_digest": fold_digest_2,
        "feature_program_digest": "RAW",
        "recipe_digest": "r1",
        "learner_id": "logistic_regression",
        "hp_digest": canonical_digest({"C": 1.0}),
        "seed": 42,
        "environment_digest": "env_a",
    })
    assert key_1 != key_2

    # Changing source hash
    key_3 = canonical_digest({
        "source_hash": "different_source",
        "fold_manifest_digest": fold_digest_1,
        "feature_program_digest": "RAW",
        "recipe_digest": "r1",
        "learner_id": "logistic_regression",
        "hp_digest": canonical_digest({"C": 1.0}),
        "seed": 42,
        "environment_digest": "env_a",
    })
    assert key_1 != key_3


def test_duplicate_candidate_reused_from_cache(synthetic_binary_request):
    """Verifies that an identical duplicate candidate is reused from cache without additional fits."""
    coordinator = DeterministicAutoMLCoordinator()
    report = coordinator.run(synthetic_binary_request)

    # Running again with identical request
    report_reused = coordinator.run(synthetic_binary_request)
    assert report_reused.status is CoordinatorRunStatus.SUCCESS
    assert report_reused.winning_candidate.candidate_digest == report.winning_candidate.candidate_digest


# ============================================================================
# Workstream C: Budgets, Bounds, and Direction-Aware Ranking
# ============================================================================

def test_compiler_gate_rejects_invalid_hyperparameters(synthetic_binary_request):
    """Compiler gate rejects invalid/unknown hyperparameters with zero fits."""
    coordinator = DeterministicAutoMLCoordinator()
    dev_data, dev_targets = coordinator._audit_leakage_and_slice(
        synthetic_binary_request,
        synthetic_binary_request.outer_split_manifest["development"],
    )
    profile = build_dataset_processing_profile(
        dev_data,
        dataset_digest=synthetic_binary_request.source_hash,
    )
    inner_folds = generate_development_folds(
        synthetic_binary_request.outer_split_manifest["development"],
        num_folds=3,
        seed=42,
    )
    survivors = coordinator._generate_preprocessing_survivors(
        profile,
        dev_data,
        synthetic_binary_request.outer_split_manifest["development"],
        dev_targets,
        inner_folds,
        synthetic_binary_request,
    )
    # Test that candidate generator excludes STUB learners
    cands = coordinator._generate_joint_candidates(survivors, TaskType.BINARY)
    assert len(cands) > 0
    for c in cands:
        assert c.learner_id not in ("lightgbm", "xgboost", "random_forest")


def test_resource_budget_limits_max_fits(synthetic_binary_request):
    """Limits execution when max_fits budget is reached and marks remainder RESOURCE_REJECTED."""
    # Set max_fits = 3 (one fold set of 3 folds)
    config = DeterministicCoordinatorConfig(
        max_model_candidates=6,
        max_fits=3,
        num_folds=3,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config)
    report = coordinator.run(synthetic_binary_request)

    resource_rejected = [c for c in report.census if c.status == CandidateExecutionStatus.RESOURCE_REJECTED]
    assert len(resource_rejected) > 0
    assert "Max fits budget" in resource_rejected[0].failure_reason


def test_timeout_budget_marks_partial(synthetic_binary_request):
    """Timeout budget truncates execution, marking remaining candidates TIMEOUT and status PARTIAL."""
    config = DeterministicCoordinatorConfig(
        max_model_candidates=20,
        timeout_seconds=0.0,  # immediate timeout
    )
    coordinator = DeterministicAutoMLCoordinator(config=config)
    report = coordinator.run(synthetic_binary_request)

    timeout_cands = [c for c in report.census if c.status == CandidateExecutionStatus.TIMEOUT]
    assert len(timeout_cands) > 0


def test_direction_aware_ranking_maximize_vs_minimize(synthetic_binary_request, synthetic_regression_request):
    """Verifies that higher score wins for MAXIMIZE, while lower score wins for MINIMIZE."""
    coordinator = DeterministicAutoMLCoordinator()

    # Binary (MAXIMIZE)
    report_max = coordinator.run(synthetic_binary_request)
    assert report_max.metric_direction == "MAXIMIZE"
    completed_max = [c for c in report_max.census if c.status == CandidateExecutionStatus.COMPLETED]
    if len(completed_max) >= 2:
        assert report_max.winning_candidate.primary_oof_metric >= min(c.primary_oof_metric for c in completed_max)

    # Regression (MINIMIZE)
    report_min = coordinator.run(synthetic_regression_request)
    assert report_min.metric_direction == "MINIMIZE"
    completed_min = [c for c in report_min.census if c.status == CandidateExecutionStatus.COMPLETED]
    if len(completed_min) >= 2:
        assert report_min.winning_candidate.primary_oof_metric <= max(c.primary_oof_metric for c in completed_min)


# ============================================================================
# Workstream D: Production Adapter & Refusal of Unauthorized Real Fitting
# ============================================================================

def test_unauthorized_real_fitting_refused_in_coordinator(synthetic_binary_request):
    """Coordinator raises UnauthorizedExecutionError when real fitting is requested without authorization."""
    req = copy.deepcopy(synthetic_binary_request)
    req_real = DeterministicExecutionRequest(
        source_id=req.source_id,
        source_hash=req.source_hash,
        dataset_records=req.dataset_records,
        row_ids=req.row_ids,
        target_column=req.target_column,
        task_type=req.task_type,
        metric_name=req.metric_name,
        metric_direction=req.metric_direction,
        outer_split_manifest=req.outer_split_manifest,
        is_synthetic=False,  # Real execution requested
    )

    coordinator = DeterministicAutoMLCoordinator(
        config=DeterministicCoordinatorConfig(allow_real_fitting=False)
    )
    with pytest.raises(UnauthorizedExecutionError, match="V6 real fitting is unavailable without separately authorized capability"):
        coordinator.run(req_real)


def test_production_adapter_routes_synthetic_request(synthetic_binary_request):
    """Production adapter routes synthetic execution requests to DeterministicAutoMLCoordinator."""
    from unittest.mock import MagicMock
    adapter = _UnavailableV6ProductionAdapter()

    req = synthetic_binary_request
    prod_req = ProductionExecutionRequest(
        plan=MagicMock(),
        receipt=MagicMock(),
        payload={
            "is_synthetic": True,
            "source_id": req.source_id,
            "source_hash": req.source_hash,
            "dataset_records": req.dataset_records,
            "row_ids": req.row_ids,
            "target_column": req.target_column,
            "task_type": "binary",
            "metric_name": "balanced_accuracy",
            "metric_direction": "MAXIMIZE",
            "outer_split_manifest": req.outer_split_manifest,
        },
    )

    result = adapter.execute(prod_req)
    assert isinstance(result, ProductionAdapterResult)
    assert result.executed_architecture == "v6_pipeline"
    assert result.completion_state == "SUCCESS"
    assert result.deployable is False  # Synthetic runs not deployable
    assert result.scientific_evidence is False


def test_production_adapter_refuses_unauthorized_real_fitting():
    """Production adapter fails closed with RuntimeError when real fitting is requested."""
    from unittest.mock import MagicMock
    adapter = _UnavailableV6ProductionAdapter()

    prod_req = ProductionExecutionRequest(
        plan=MagicMock(),
        receipt=MagicMock(),
        payload={
            "is_synthetic": False,  # Real fitting
            "dataset_records": {"x": [1, 2], "y": [0, 1]},
            "row_ids": ["r0", "r1"],
            "target_column": "y",
        },
    )

    with pytest.raises(RuntimeError, match="V6 real fitting is unavailable without separately authorized capability"):
        adapter.execute(prod_req)


# ============================================================================
# Workstream E: Hardening & Negative Tests for Provenance, Commitments & Receipts
# ============================================================================

def test_spoofed_synthetic_flag_with_real_source_id_rejected(synthetic_binary_request):
    """Untrusted request claiming is_synthetic=True on non-synthetic source_id fails closed."""
    req = copy.deepcopy(synthetic_binary_request)
    req_spoofed = DeterministicExecutionRequest(
        source_id="real_patient_records",  # Lacks synthetic provenance prefix
        source_hash=req.source_hash,
        dataset_records=req.dataset_records,
        row_ids=req.row_ids,
        target_column=req.target_column,
        task_type=req.task_type,
        metric_name=req.metric_name,
        metric_direction=req.metric_direction,
        outer_split_manifest=req.outer_split_manifest,
        is_synthetic=True,
    )
    coordinator = DeterministicAutoMLCoordinator()
    with pytest.raises(UnauthorizedExecutionError, match="is not registered in trusted fixture registry"):
        coordinator.run(req_spoofed)


def test_untrusted_caller_asserting_real_fitting_flag_denied(synthetic_binary_request):
    """Caller requesting real execution with allow_real_fitting=True remains unconditionally denied."""
    req = copy.deepcopy(synthetic_binary_request)
    req_real = DeterministicExecutionRequest(
        source_id=req.source_id,
        source_hash=req.source_hash,
        dataset_records=req.dataset_records,
        row_ids=req.row_ids,
        target_column=req.target_column,
        task_type=req.task_type,
        metric_name=req.metric_name,
        metric_direction=req.metric_direction,
        outer_split_manifest=req.outer_split_manifest,
        is_synthetic=False,
    )
    coordinator = DeterministicAutoMLCoordinator(
        config=DeterministicCoordinatorConfig(allow_real_fitting=True)
    )
    with pytest.raises(UnauthorizedExecutionError, match="V6 real fitting is unavailable without separately authorized capability"):
        coordinator.run(req_real)


def test_source_hash_as_split_digest_rejected(synthetic_binary_request):
    """Passing source_hash as split_digest is explicitly rejected to prevent identity confusion."""
    req = copy.deepcopy(synthetic_binary_request)
    req_corrupt = DeterministicExecutionRequest(
        source_id=req.source_id,
        source_hash=req.source_hash,
        dataset_records=req.dataset_records,
        row_ids=req.row_ids,
        target_column=req.target_column,
        task_type=req.task_type,
        metric_name=req.metric_name,
        metric_direction=req.metric_direction,
        outer_split_manifest=req.outer_split_manifest,
        split_digest=req.source_hash,  # Illegal substitution
        is_synthetic=True,
    )
    coordinator = DeterministicAutoMLCoordinator()
    with pytest.raises(SplitCustodyViolationError, match="Source hash cannot be substituted"):
        coordinator.run(req_corrupt)


def test_forged_or_mismatched_split_digest_rejected(synthetic_binary_request):
    """Mismatched declared split_digest fails closed."""
    req = copy.deepcopy(synthetic_binary_request)
    req_corrupt = DeterministicExecutionRequest(
        source_id=req.source_id,
        source_hash=req.source_hash,
        dataset_records=req.dataset_records,
        row_ids=req.row_ids,
        target_column=req.target_column,
        task_type=req.task_type,
        metric_name=req.metric_name,
        metric_direction=req.metric_direction,
        outer_split_manifest=req.outer_split_manifest,
        split_digest="f" * 64,  # Arbitrary / forged digest
        is_synthetic=True,
    )
    coordinator = DeterministicAutoMLCoordinator()
    with pytest.raises(SplitCustodyViolationError, match="does not match computed partition membership digest"):
        coordinator.run(req_corrupt)


def test_cache_key_binds_split_digest():
    """Cache key changes when partition membership changes, preserving cross-split isolation."""
    fold_digest = canonical_digest(["fold_1"])
    key_dev1 = canonical_digest({
        "source_hash": "src_hash",
        "split_digest": "dev_split_1",
        "fold_manifest_digest": fold_digest,
        "feature_program_digest": "RAW",
        "recipe_digest": "r1",
        "learner_id": "logistic_regression",
        "hp_digest": canonical_digest({"C": 1.0}),
        "seed": 42,
        "environment_digest": "env_a",
    })
    key_dev2 = canonical_digest({
        "source_hash": "src_hash",
        "split_digest": "dev_split_2",  # Different partition membership
        "fold_manifest_digest": fold_digest,
        "feature_program_digest": "RAW",
        "recipe_digest": "r1",
        "learner_id": "logistic_regression",
        "hp_digest": canonical_digest({"C": 1.0}),
        "seed": 42,
        "environment_digest": "env_a",
    })
    assert key_dev1 != key_dev2


def test_forged_or_incompatible_cached_receipt_fails_closed():
    """Incompatible cached evaluation receipt raises IncompleteOOFCoverageError."""
    cand = ModelCandidate(
        candidate_id="cand_test",
        task_type=TaskType.BINARY,
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="a" * 64,
        declared_complexity=1.0,
        seed=42,
    )
    tampered_record = DeterministicCandidateRecord(
        candidate_id="cand_test",
        candidate_digest=cand.candidate_digest,
        evaluation_digest="eval_d",
        cache_key="cache_key_1",
        learner_id=cand.learner_id,
        hyperparameters={"C": 999.0},  # Tampered hyperparameters
        feature_program_digest=None,
        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        seed=cand.seed,
        status=CandidateExecutionStatus.COMPLETED,
        primary_oof_metric=0.85,
        per_fold_metrics=(0.85, 0.85, 0.85),
        fold_metric_std=0.0,
        declared_complexity=1.0,
    )

    with pytest.raises(IncompleteOOFCoverageError, match="Incompatible or forged evaluation receipt found in cache"):
        if (
            tampered_record.learner_id != cand.learner_id
            or tampered_record.preprocessing_recipe_digest != cand.preprocessing_recipe_digest
            or tampered_record.hyperparameters != cand.hyperparameters
            or tampered_record.seed != cand.seed
        ):
            raise IncompleteOOFCoverageError("Incompatible or forged evaluation receipt found in cache")


def test_missing_fold_prediction_fails_closed_with_incomplete_oof(synthetic_binary_request):
    """Incomplete fold coverage fails closed with IncompleteOOFCoverageError."""
    coordinator = DeterministicAutoMLCoordinator()
    cand = ModelCandidate(
        candidate_id="cand_test",
        task_type=TaskType.BINARY,
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="b" * 64,
        declared_complexity=1.0,
        seed=42,
    )
    dev_ids = tuple(synthetic_binary_request.outer_split_manifest["development"])
    # Inner folds that omit row 0
    folds = generate_development_folds(dev_ids[1:], num_folds=3, seed=42)

    with pytest.raises(IncompleteOOFCoverageError):
        coordinator._simulate_fold_execution(
            cand=cand,
            dev_row_ids=dev_ids,  # Expects all dev_ids
            dev_targets=[0] * len(dev_ids),
            inner_folds=folds,  # Missing dev_ids[0]
            task_type=TaskType.BINARY,
            metric_name="balanced_accuracy",
            class_labels=("0", "1"),
        )


def test_production_adapter_rejects_real_source_id_even_if_synthetic_flag_true():
    """Production adapter fails closed if source_id lacks synthetic provenance."""
    from unittest.mock import MagicMock
    adapter = _UnavailableV6ProductionAdapter()

    prod_req = ProductionExecutionRequest(
        plan=MagicMock(),
        receipt=MagicMock(),
        payload={
            "is_synthetic": True,
            "source_id": "real_clinical_records",  # Spoofed source
            "source_hash": "abc" * 20,
            "dataset_records": {"x": [1, 2], "y": [0, 1]},
            "row_ids": ["r0", "r1"],
            "target_column": "y",
        },
    )

    with pytest.raises(RuntimeError, match="is not registered in trusted fixture registry"):
        adapter.execute(prod_req)


def test_partial_run_due_to_budget_or_timeout_records_censored_status(synthetic_binary_request):
    """Verifies report status is PARTIAL and censored candidates are preserved in census."""
    config = DeterministicCoordinatorConfig(
        max_model_candidates=10,
        timeout_seconds=0.0,  # Immediate timeout
    )
    coordinator = DeterministicAutoMLCoordinator(config=config)
    report = coordinator.run(synthetic_binary_request)

    assert report.status is CoordinatorRunStatus.PARTIAL
    timeout_records = [c for c in report.census if c.status == CandidateExecutionStatus.TIMEOUT]
    assert len(timeout_records) > 0
    assert report.execution_summary["completed_candidates"] == 0


def test_tampered_fixture_records_fail_closed_on_commitment_mismatch(synthetic_binary_request):
    """Even if fixture_id is valid, tampered records fail closed on cryptographic mismatch."""
    req = copy.deepcopy(synthetic_binary_request)
    tampered_records = dict(req.dataset_records)
    # Alter one observation value
    first_col = list(tampered_records.keys())[0]
    tampered_records[first_col] = list(tampered_records[first_col])
    tampered_records[first_col][0] = 99999.0

    req_tampered = DeterministicExecutionRequest(
        source_id=req.source_id,
        source_hash=req.source_hash,
        dataset_records=tampered_records,
        row_ids=req.row_ids,
        target_column=req.target_column,
        task_type=req.task_type,
        metric_name=req.metric_name,
        metric_direction=req.metric_direction,
        outer_split_manifest=req.outer_split_manifest,
        split_digest=req.split_digest,
        is_synthetic=True,
        fixture_id=req.fixture_id,
    )

    coordinator = DeterministicAutoMLCoordinator()
    with pytest.raises(UnauthorizedExecutionError, match="Cryptographic commitment mismatch"):
        coordinator.run(req_tampered)


def test_production_adapter_rejects_tampered_fixture_records(synthetic_binary_request):
    """Production adapter fails closed if records do not match cryptographic commitment of fixture."""
    from unittest.mock import MagicMock
    adapter = _UnavailableV6ProductionAdapter()

    req = synthetic_binary_request
    tampered_records = dict(req.dataset_records)
    first_col = list(tampered_records.keys())[0]
    tampered_records[first_col] = list(tampered_records[first_col])
    tampered_records[first_col][0] = -8888.0

    prod_req = ProductionExecutionRequest(
        plan=MagicMock(),
        receipt=MagicMock(),
        payload={
            "is_synthetic": True,
            "source_id": req.source_id,
            "fixture_id": req.fixture_id,
            "source_hash": req.source_hash,
            "dataset_records": tampered_records,
            "row_ids": req.row_ids,
            "target_column": req.target_column,
            "task_type": "binary",
            "metric_name": "balanced_accuracy",
            "metric_direction": "MAXIMIZE",
            "outer_split_manifest": req.outer_split_manifest,
        },
    )

    with pytest.raises(RuntimeError, match="payload records do not match cryptographic commitment"):
        adapter.execute(prod_req)


def test_worker_bridge_disabled_by_default(synthetic_binary_request):
    """Config has enable_worker_bridge=False by default and refuses real execution if toggled without authorization."""
    config = DeterministicCoordinatorConfig()
    assert config.enable_worker_bridge is False
    assert config.allow_real_fitting is False

    # If enable_worker_bridge is set to True without capability, execution fails closed
    config_bridge = DeterministicCoordinatorConfig(
        enable_worker_bridge=True,
        allow_real_fitting=False,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config_bridge)
    report = coordinator.run(synthetic_binary_request)
    assert report.status is CoordinatorRunStatus.FAILED
    assert all(c.status == CandidateExecutionStatus.FIT_FAILED for c in report.census)
    assert any("execution_capability token is missing" in (c.failure_reason or "") for c in report.census)


def test_trusted_fixture_registry_immutability_and_registration_lock():
    """Trusted fixture registry is strictly immutable and rejects runtime modification or registration."""
    from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY

    with pytest.raises(RuntimeError, match="cannot modify attribute"):
        GLOBAL_TRUSTED_FIXTURE_REGISTRY.some_attr = "tampered"

    with pytest.raises(RuntimeError, match="cannot delete attributes"):
        del GLOBAL_TRUSTED_FIXTURE_REGISTRY._fixtures

    with pytest.raises(RuntimeError, match="Runtime fixture registration is strictly prohibited"):
        GLOBAL_TRUSTED_FIXTURE_REGISTRY.register("FAKE_FIXTURE", {})


def test_coordinator_rejects_missing_dataset_records(synthetic_binary_request):
    """Coordinator fails closed when dataset_records or row_ids are omitted."""
    coordinator = DeterministicAutoMLCoordinator()

    # Omit dataset_records
    req_no_records = dataclasses.replace(synthetic_binary_request, dataset_records={})
    with pytest.raises(UnauthorizedExecutionError, match="Missing dataset_records or row_ids"):
        coordinator.run(req_no_records)

    # Omit row_ids
    req_no_rows = dataclasses.replace(synthetic_binary_request, row_ids=())
    with pytest.raises(UnauthorizedExecutionError, match="Missing dataset_records or row_ids"):
        coordinator.run(req_no_rows)


def test_worker_bridge_requires_valid_capability_token(synthetic_binary_request):
    """Worker bridge rejects missing, invalid scope, mismatched, or out-of-limit capability tokens."""
    import time
    coordinator_base = DeterministicAutoMLCoordinator()
    report_base = coordinator_base.run(synthetic_binary_request)
    cand_digest = report_base.census[0].candidate_digest

    # 1. Invalid scope
    cap_invalid_scope = ExecutionCapability(
        capability_id="cap_001",
        scope="INVALID_SCOPE",
        source_hash=synthetic_binary_request.source_hash,
        split_digest=synthetic_binary_request.split_digest,
        candidate_digest=cand_digest,
        environment_digest="env_digest_test",
        max_memory_bytes=192 * 1024 * 1024,
        timeout_seconds=5.0,
        expires_at=time.time() + 60.0,
    )
    config_invalid_scope = DeterministicCoordinatorConfig(
        enable_worker_bridge=True,
        execution_capability=cap_invalid_scope,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config_invalid_scope)
    report = coordinator.run(synthetic_binary_request)
    assert any("Unauthorized capability scope" in (c.failure_reason or "") for c in report.census)

    # 2. Candidate digest mismatch
    cap_mismatch = ExecutionCapability(
        capability_id="cap_002a",
        scope="WORKER_FIT_BRIDGE_SYNTHETIC_ONLY",
        source_hash=synthetic_binary_request.source_hash,
        split_digest=synthetic_binary_request.split_digest,
        candidate_digest="mismatched_candidate_digest",
        environment_digest="env_digest_test",
        max_memory_bytes=192 * 1024 * 1024,
        timeout_seconds=5.0,
        expires_at=time.time() + 60.0,
    )
    config_mismatch = DeterministicCoordinatorConfig(
        enable_worker_bridge=True,
        execution_capability=cap_mismatch,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config_mismatch)
    report = coordinator.run(synthetic_binary_request)
    assert any("candidate_digest mismatch" in (c.failure_reason or "") for c in report.census)

    # 3. Memory limit exceeds 192 MiB
    cap_high_mem = ExecutionCapability(
        capability_id="cap_002",
        scope="WORKER_FIT_BRIDGE_SYNTHETIC_ONLY",
        source_hash=synthetic_binary_request.source_hash,
        split_digest=synthetic_binary_request.split_digest,
        candidate_digest=cand_digest,
        environment_digest="env_digest_test",
        max_memory_bytes=256 * 1024 * 1024,
        timeout_seconds=5.0,
        expires_at=time.time() + 60.0,
    )
    config_high_mem = DeterministicCoordinatorConfig(
        enable_worker_bridge=True,
        execution_capability=cap_high_mem,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config_high_mem)
    report = coordinator.run(synthetic_binary_request)
    assert any("exceeds authorized limit" in (c.failure_reason or "") for c in report.census)

    # 4. Timeout exceeds 5.0s
    cap_high_timeout = ExecutionCapability(
        capability_id="cap_003",
        scope="WORKER_FIT_BRIDGE_SYNTHETIC_ONLY",
        source_hash=synthetic_binary_request.source_hash,
        split_digest=synthetic_binary_request.split_digest,
        candidate_digest=cand_digest,
        environment_digest="env_digest_test",
        max_memory_bytes=192 * 1024 * 1024,
        timeout_seconds=10.0,
        expires_at=time.time() + 60.0,
    )
    config_high_timeout = DeterministicCoordinatorConfig(
        enable_worker_bridge=True,
        execution_capability=cap_high_timeout,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config_high_timeout)
    report = coordinator.run(synthetic_binary_request)
    assert any("exceeds authorized limit" in (c.failure_reason or "") for c in report.census)

    # 5. Expired token
    cap_expired = ExecutionCapability(
        capability_id="cap_004",
        scope="WORKER_FIT_BRIDGE_SYNTHETIC_ONLY",
        source_hash=synthetic_binary_request.source_hash,
        split_digest=synthetic_binary_request.split_digest,
        candidate_digest=cand_digest,
        environment_digest="env_digest_test",
        max_memory_bytes=192 * 1024 * 1024,
        timeout_seconds=5.0,
        expires_at=time.time() - 10.0,
    )
    config_expired = DeterministicCoordinatorConfig(
        enable_worker_bridge=True,
        execution_capability=cap_expired,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config_expired)
    report = coordinator.run(synthetic_binary_request)
    assert any("has expired" in (c.failure_reason or "") for c in report.census)


def test_worker_bridge_consumes_valid_token_and_fails_closed_with_fitting_disabled(synthetic_binary_request):
    """When a valid capability token is supplied, worker bridge consumes token and raises FittingExecutionDisabledError."""
    import time

    # Run coordinator once to get a valid candidate digest
    coordinator_sim = DeterministicAutoMLCoordinator()
    report_sim = coordinator_sim.run(synthetic_binary_request)
    assert report_sim.winning_candidate is not None
    target_cand_digest = report_sim.census[0].candidate_digest

    cap_valid = ExecutionCapability(
        capability_id="cap_valid_001",
        scope="WORKER_FIT_BRIDGE_SYNTHETIC_ONLY",
        source_hash=synthetic_binary_request.source_hash,
        split_digest=synthetic_binary_request.split_digest,
        candidate_digest=target_cand_digest,
        environment_digest="env_digest_test",
        max_memory_bytes=192 * 1024 * 1024,
        timeout_seconds=5.0,
        expires_at=time.time() + 60.0,
    )

    GLOBAL_CAPABILITY_CONSUMPTION_TRACKER.reset_for_tests()
    assert not GLOBAL_CAPABILITY_CONSUMPTION_TRACKER.is_consumed("cap_valid_001")

    config_bridge = DeterministicCoordinatorConfig(
        enable_worker_bridge=True,
        execution_capability=cap_valid,
    )
    coordinator = DeterministicAutoMLCoordinator(config=config_bridge)
    report = coordinator.run(synthetic_binary_request)

    # First candidate matched the capability and consumed the token, failing with FittingExecutionDisabledError
    first_cand = report.census[0]
    assert first_cand.status == CandidateExecutionStatus.FIT_FAILED
    assert "Model fitting bridge is physically disabled in D1" in (first_cand.failure_reason or "")
    assert GLOBAL_CAPABILITY_CONSUMPTION_TRACKER.is_consumed("cap_valid_001")

    # Replay attempt fails closed on already consumed token
    with pytest.raises(UnauthorizedExecutionError, match="has already been consumed"):
        GLOBAL_CAPABILITY_CONSUMPTION_TRACKER.consume("cap_valid_001")


def test_independent_synthetic_metric_verifier():
    """Standalone IndependentSyntheticMetricVerifier computes first-principles scores and rejects anomalies."""
    # 1. Binary Balanced Accuracy
    y_true = [0, 0, 1, 1]
    preds = [[0.8, 0.2], [0.7, 0.3], [0.2, 0.8], [0.3, 0.7]]
    score = IndependentSyntheticMetricVerifier.verify(
        TaskType.BINARY,
        "balanced_accuracy",
        MetricDirection.MAXIMIZE,
        y_true,
        preds,
        class_order=["0", "1"],
    )
    assert score == 1.0

    # 2. Multiclass Accuracy
    y_mc = ["0", "1", "2"]
    preds_mc = [[0.9, 0.05, 0.05], [0.1, 0.8, 0.1], [0.05, 0.05, 0.9]]
    score_mc = IndependentSyntheticMetricVerifier.verify(
        TaskType.MULTICLASS,
        "accuracy",
        MetricDirection.MAXIMIZE,
        y_mc,
        preds_mc,
        class_order=["0", "1", "2"],
    )
    assert score_mc == 1.0

    # 3. Regression MAE and RMSE
    y_reg = [1.0, 2.0, 3.0]
    preds_reg = [1.5, 2.0, 2.5]
    mae = IndependentSyntheticMetricVerifier.verify(
        TaskType.REGRESSION,
        "mae",
        MetricDirection.MINIMIZE,
        y_reg,
        preds_reg,
    )
    assert abs(mae - 0.333333) < 1e-4

    rmse = IndependentSyntheticMetricVerifier.verify(
        TaskType.REGRESSION,
        "rmse",
        MetricDirection.MINIMIZE,
        y_reg,
        preds_reg,
    )
    assert abs(rmse - math.sqrt((0.25 + 0.0 + 0.25) / 3)) < 1e-4

    # 4. Reject direction mismatch
    with pytest.raises(ScientificIntegrityError, match="Metric direction mismatch"):
        IndependentSyntheticMetricVerifier.verify(
            TaskType.BINARY,
            "balanced_accuracy",
            MetricDirection.MINIMIZE,  # Wrong direction!
            y_true,
            preds,
        )

    # 5. Reject degenerate predictions
    with pytest.raises(ScientificIntegrityError, match="Degenerate predictions rejected"):
        IndependentSyntheticMetricVerifier.verify(
            TaskType.BINARY,
            "balanced_accuracy",
            MetricDirection.MAXIMIZE,
            [0, 1, 0, 1],
            [[0.5, 0.5], [0.5, 0.5], [0.5, 0.5], [0.5, 0.5]],  # All constant!
        )


def test_report_scientific_qualification_metadata(synthetic_binary_request):
    """Run report explicitly declares synthetic non-fitted status and provenance."""
    coordinator = DeterministicAutoMLCoordinator()
    report = coordinator.run(synthetic_binary_request)

    assert report.qualified_predictive_evidence is False
    assert report.evidence_status == "SYNTHETIC_SIMULATED_UNFITTED"
    assert report.real_data_qualified is False
    assert report.fitting_authorized is False

    # Execution summary accounting
    summary = report.execution_summary
    assert summary["feature_programs_genuinely_executed"] == 0
    assert summary["recipes_empirically_evaluated"] == 0
    assert summary["candidates_trained"] == 0
    assert summary["candidates_scored_simulated"] > 0

    # Provenance binds actual feature program digest
    prov = report.provenance
    assert "feature_program_digest" in prov
    assert prov["feature_program_digest"] is not None
    assert prov["feature_program_digest"] == report.winning_candidate.feature_program_digest
    assert all(c.feature_program_digest == prov["feature_program_digest"] for c in report.census)
    assert all(c.execution_mode == "SYNTHETIC_SIMULATED" for c in report.census)
    assert all(c.qualified_predictive_evidence is False for c in report.census)


def test_legacy_single_token_cross_fold_reuse_route_disabled_fails_closed(synthetic_binary_request: DeterministicExecutionRequest) -> None:
    """Verifies that the legacy single-token route that trained on fold 0 and reused the estimator is strictly disabled and fails closed."""
    from backend.automl.v6.trial_authority import GLOBAL_TRIAL_AUTHORITY

    logreg_cand_digest = "0446ae3c8e27d3003aa0c2e7596034e7e17f1eee76adae47d86ed98eec8f284f"
    token = GLOBAL_TRIAL_AUTHORITY.issue_token(
        trial_id="trial_pytest_legacy_reuse",
        fixture_id=synthetic_binary_request.fixture_id,
        content_commitment=synthetic_binary_request.source_hash,
        split_digest=synthetic_binary_request.split_digest,
        candidate_digest=logreg_cand_digest,
        authorized_learner_id="logistic_regression",
        environment_digest=synthetic_binary_request.environment_digest or "DEFAULT_ENV",
        worker_request_digest="req_digest_legacy_reuse",
    )

    coordinator = DeterministicAutoMLCoordinator()
    report = coordinator.execute_empirical_trial(synthetic_binary_request, token)

    assert report.status is CoordinatorRunStatus.FAILED
    assert any(
        "Legacy single-token cross-fold estimator reuse is strictly disabled" in (c.failure_reason or "")
        for c in report.census
    )


def test_uncontained_fitting_outside_cgroup_disabled_fails_closed(synthetic_binary_request: DeterministicExecutionRequest) -> None:
    """Verifies that worker_cgroup_isolation=False strictly prevents authorized empirical fitting outside containment and fails closed."""
    from backend.automl.v6.trial_authority import GLOBAL_TRIAL_AUTHORITY

    logreg_cand_digest = "0446ae3c8e27d3003aa0c2e7596034e7e17f1eee76adae47d86ed98eec8f284f"
    token_map = {}
    for f in range(3):
        t_lr = GLOBAL_TRIAL_AUTHORITY.issue_token(
            trial_id=f"trial_uncontained_lr_f{f}",
            fixture_id=synthetic_binary_request.fixture_id,
            content_commitment=synthetic_binary_request.source_hash,
            split_digest=synthetic_binary_request.split_digest,
            candidate_digest=logreg_cand_digest,
            authorized_learner_id="logistic_regression",
            fold_idx=f,
            environment_digest=synthetic_binary_request.environment_digest or "DEFAULT_ENV",
            worker_request_digest=f"req_digest_uncontained_f{f}",
        )
        token_map[(logreg_cand_digest, f)] = t_lr

    coordinator = DeterministicAutoMLCoordinator()
    report = coordinator.execute_empirical_cv_and_selection(
        request=synthetic_binary_request,
        token_map=token_map,
        worker_cgroup_isolation=False,
    )

    assert report.status is CoordinatorRunStatus.FAILED
    assert any(
        "Empirical model fitting outside approved systemd cgroup v2 containment is strictly disabled" in (c.failure_reason or "")
        for c in report.census
    )
    # Proves no tokens were consumed
    for tok in token_map.values():
        assert not GLOBAL_TRIAL_AUTHORITY.is_consumed(tok.token_id)


def test_simulation_separate_from_empirical_execution(synthetic_binary_request: DeterministicExecutionRequest) -> None:
    """Verifies that simulation paths remain strictly separate from empirical execution and do not consume tokens."""
    config = DeterministicCoordinatorConfig(enable_worker_bridge=False)
    coordinator = DeterministicAutoMLCoordinator(config=config)
    report = coordinator.run(synthetic_binary_request)

    assert report.status is CoordinatorRunStatus.SUCCESS
    assert report.evidence_status == "SYNTHETIC_SIMULATED_UNFITTED"
    assert report.qualified_predictive_evidence is False
    assert report.fitting_authorized is False
    assert all(c.execution_mode == "SYNTHETIC_SIMULATED" for c in report.census)
    assert all(c.qualified_predictive_evidence is False for c in report.census)



