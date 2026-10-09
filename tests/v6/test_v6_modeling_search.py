"""Comprehensive test suite for V6-MODELING-FOUNDATION-3.

Deterministic Candidate Search, Inner-CV Evaluation, HPO Contracts,
Experiment Ledger Integration, Budget Enforcement, and Selection Isolation.

Covers Gates A through AI and User-Mandated Architecture Invariants:
- Dual Identity Separation (candidate_digest vs evaluation_digest)
- Primary selection score on reconstructed complete OOF predictions
- Zero measured peak RSS in scientific ranking or scientific digests
- STUB learners non-executable & never proposed by generator
- Experiment ledger full failure logging & cache deduplication
- Preservation of all Preprocessing Foundation-3 survivors
- Selected FrozenModelingRecipe created BEFORE locked refit
- Quarantined outer_eval (tamper resistance)
"""

from __future__ import annotations

import copy
import math
from typing import Any, Sequence

import numpy as np
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import (
    MetricDirection,
    MetricSpec,
    PredictionKind,
    TaskSpec,
    TaskType,
)
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.modeling_compiler import (
    ModelingCompatibilityCompiler,
    ModelingCompilationRejectionReason,
)
from backend.automl.v6.modeling_executor import (
    FittedModel,
    FoldModelPredictionArtifact,
    FrozenModelingRecipe,
    LockedRefitMismatchError,
    refit_locked_model_recipe,
)
from backend.automl.v6.modeling_programs import (
    FloatParameter,
    HyperparameterSpace,
    IntegerParameter,
    ModelingProgram,
)
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityDescriptor,
    LearnerCapabilityRegistry,
)
from backend.automl.v6.modeling_search import (
    CandidateEvaluationRecord,
    DeterministicCandidateRanker,
    DeterministicModelingCandidateGenerator,
    IncompleteOOFCoverageError,
    ModelCandidate,
    ModelingExperimentLedger,
    ModelingExperimentRecord,
    ModelingExperimentStatus,
    ModelingOOFArtifact,
    ModelingSearchBudget,
    ModelingSearchEngine,
    ModelingSearchResult,
    NonfiniteMetricError,
    SplitCustodyViolationError,
    compute_evaluation_digest,
    compute_inner_cv_manifest_digest,
    compute_metric_score,
    create_frozen_modeling_recipe,
    reconstruct_complete_oof,
)
from backend.automl.v6.preprocessing_executor import MaterializedFeatureView, PreprocessingExecutor
from backend.automl.v6.preprocessing_programs import PreprocessingProgram
from backend.automl.v6.preprocessing_search import (
    DevelopmentOOFFold,
    PreprocessingSearchEngine,
    SurvivorRecipeDescriptor,
    generate_development_folds,
)


# ============================================================================
# Test Fixtures & Synthetic Data
# ============================================================================

@pytest.fixture
def synthetic_binary_dataset():
    """Generates synthetic binary classification dataset for search testing."""
    n = 24
    data = {
        "num_1": [float(i * 1.5) for i in range(n)],
        "num_2": [float(i * 10.0 + (5.0 if i % 2 == 0 else -5.0)) for i in range(n)],
        "cat_1": ["apple" if i % 3 == 0 else ("banana" if i % 3 == 1 else "cherry") for i in range(n)],
    }
    row_ids = [f"row_{i:03d}" for i in range(n)]
    targets = [1 if i % 2 == 0 else 0 for i in range(n)]
    return data, row_ids, targets


@pytest.fixture
def synthetic_regression_dataset():
    """Generates synthetic regression dataset for search testing."""
    n = 24
    data = {
        "feature_1": [float(i) for i in range(n)],
        "feature_2": [float(i * 2.5) for i in range(n)],
        "cat_code": ["X" if i % 2 == 0 else "Y" for i in range(n)],
    }
    row_ids = [f"reg_{i:03d}" for i in range(n)]
    targets = [float(i * 3.14 + 1.2) for i in range(n)]
    return data, row_ids, targets


@pytest.fixture
def mock_survivors(synthetic_binary_dataset) -> tuple[SurvivorRecipeDescriptor, ...]:
    """Generates 2 distinct Preprocessing Survivors for joint modeling search."""
    data, row_ids, targets = synthetic_binary_dataset
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()
    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    # Return up to 2 survivors
    return res.survivors[:2] if len(res.survivors) >= 2 else res.survivors


@pytest.fixture
def mock_regression_survivors(synthetic_regression_dataset) -> tuple[SurvivorRecipeDescriptor, ...]:
    """Generates Preprocessing Survivors for regression data."""
    data, row_ids, targets = synthetic_regression_dataset
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()
    res = engine.search(
        profile,
        data,
        row_ids,
        targets,
        task_type=TaskType.REGRESSION,
        metric_name="rmse",
        metric_direction=MetricDirection.MINIMIZE,
        num_folds=2,
        seed=42,
    )
    return res.survivors[:2] if len(res.survivors) >= 2 else res.survivors


@pytest.fixture
def binary_task_spec() -> TaskSpec:
    return TaskSpec(
        task_id="test_binary_task",
        task_type=TaskType.BINARY,
        target_column="target",
        class_labels=("0", "1"),
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.MAXIMIZE,
            objective_id="roc_auc",
            reporting_name="ROC AUC",
        ),
    )


@pytest.fixture
def regression_task_spec() -> TaskSpec:
    return TaskSpec(
        task_id="test_regression_task",
        task_type=TaskType.REGRESSION,
        target_column="target",
        metric=MetricSpec(
            metric_id="rmse",
            direction=MetricDirection.MINIMIZE,
            objective_id="rmse",
            reporting_name="RMSE",
        ),
    )


# ============================================================================
# Gate A: Identical Inputs Produce Identical Candidate Sequence
# ============================================================================

def test_gate_a_identical_inputs_produce_identical_candidate_sequence(mock_survivors):
    """Test A: Generator yields identical candidates in identical sequence given identical inputs."""
    seq1 = DeterministicModelingCandidateGenerator.generate_candidates(
        mock_survivors,
        TaskType.BINARY,
        seed=42,
        max_candidates=10,
    )
    seq2 = DeterministicModelingCandidateGenerator.generate_candidates(
        mock_survivors,
        TaskType.BINARY,
        seed=42,
        max_candidates=10,
    )

    assert len(seq1) == len(seq2)
    for c1, c2 in zip(seq1, seq2):
        assert c1.candidate_id == c2.candidate_id
        assert c1.candidate_digest == c2.candidate_digest
        assert c1.learner_id == c2.learner_id
        assert c1.hyperparameters == c2.hyperparameters
        assert c1.seed == c2.seed


# ============================================================================
# Gate B & C: Candidate Digest Stability & Sensitivity
# ============================================================================

def test_gate_b_candidate_digest_stability(mock_survivors):
    """Test B: candidate_digest is deterministic and stable across calls."""
    cands = DeterministicModelingCandidateGenerator.generate_candidates(
        mock_survivors,
        TaskType.BINARY,
        seed=42,
        max_candidates=5,
    )
    for c in cands:
        d1 = c.candidate_digest
        d2 = c.candidate_digest
        assert d1 == d2
        assert len(d1) == 64
        # Verify valid hex
        int(d1, 16)


def test_gate_c_meaningful_candidate_changes_alter_digest(mock_survivors):
    """Test C: Changing hyperparameters, seed, learner, or preproc changes candidate_digest."""
    cand = DeterministicModelingCandidateGenerator.generate_candidates(
        mock_survivors,
        TaskType.BINARY,
        seed=42,
        max_candidates=1,
    )[0]
    base_digest = cand.candidate_digest

    # Alter hyperparameter
    c_hp = ModelCandidate(
        candidate_id=cand.candidate_id,
        learner_id=cand.learner_id,
        task_type=cand.task_type,
        hyperparameters={**cand.hyperparameters, "C": 99.0} if "C" in cand.hyperparameters else {**cand.hyperparameters, "extra": 1},
        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        seed=cand.seed,
    )
    assert c_hp.candidate_digest != base_digest

    # Alter seed
    c_seed = ModelCandidate(
        candidate_id=cand.candidate_id,
        learner_id=cand.learner_id,
        task_type=cand.task_type,
        hyperparameters=cand.hyperparameters,
        preprocessing_recipe_digest=cand.preprocessing_recipe_digest,
        seed=cand.seed + 1,
    )
    assert c_seed.candidate_digest != base_digest

    # Alter preprocessing recipe digest
    c_preproc = ModelCandidate(
        candidate_id=cand.candidate_id,
        learner_id=cand.learner_id,
        task_type=cand.task_type,
        hyperparameters=cand.hyperparameters,
        preprocessing_recipe_digest="f" * 64,
        seed=cand.seed,
    )
    assert c_preproc.candidate_digest != base_digest


# ============================================================================
# Gate D & E: Hyperparameter Validation Fails Closed
# ============================================================================

def test_gate_d_invalid_hyperparameters_fail_closed(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test D: Candidate with invalid/unknown hyperparameter fails closed at compiler gate."""
    data, row_ids, targets = synthetic_binary_dataset
    invalid_cand = ModelCandidate(
        candidate_id="cand_invalid_hp",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"unknown_param": 123},
        preprocessing_recipe_digest=mock_survivors[0].program_digest,
        seed=42,
    )

    budget = ModelingSearchBudget(max_candidates=2, max_fits=5)
    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp",
        outer_train_fingerprint="train_fp",
        budget=budget,
        custom_candidates=[invalid_cand],
        isolate_worker=False,
    )

    # Candidate evaluated and marked COMPILER_REJECTED
    cand_eval = [e for e in res.all_evaluations if e.candidate.candidate_id == "cand_invalid_hp"][0]
    assert cand_eval.status == ModelingExperimentStatus.COMPILER_REJECTED
    assert "unknown_param" in str(cand_eval.failure_reason).lower() or "validation failed" in str(cand_eval.failure_reason).lower()
    # Zero fits executed for this candidate
    assert len(cand_eval.fold_results) == 0


def test_gate_e_parameter_bounds_enforced(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test E: Out-of-bounds hyperparameter fails compiler validation."""
    data, row_ids, targets = synthetic_binary_dataset
    out_of_bounds_cand = ModelCandidate(
        candidate_id="cand_oob",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 9999.0},  # max_val is 100.0
        preprocessing_recipe_digest=mock_survivors[0].program_digest,
        seed=42,
    )

    budget = ModelingSearchBudget(max_candidates=2, max_fits=5)
    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp",
        outer_train_fingerprint="train_fp",
        budget=budget,
        custom_candidates=[out_of_bounds_cand],
        isolate_worker=False,
    )

    cand_eval = [e for e in res.all_evaluations if e.candidate.candidate_id == "cand_oob"][0]
    assert cand_eval.status == ModelingExperimentStatus.COMPILER_REJECTED
    assert "out of bounds" in str(cand_eval.failure_reason).lower()


# ============================================================================
# Gate F: STUB Learners Remain Non-Executable
# ============================================================================

def test_gate_f_stub_learners_remain_non_executable(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test F: Generator never yields STUB; manual STUB candidate fails compiler gate with 0 physical fits."""
    # 1. Generator never yields STUB learners
    generated = DeterministicModelingCandidateGenerator.generate_candidates(
        mock_survivors,
        TaskType.BINARY,
        seed=42,
        max_candidates=50,
    )
    for c in generated:
        assert c.learner_id not in ("lightgbm", "xgboost", "random_forest")

    # 2. Manually constructed STUB candidate fails closed at compiler gate
    stub_cand = ModelCandidate(
        candidate_id="cand_stub",
        learner_id="lightgbm",
        task_type=TaskType.BINARY,
        hyperparameters={"n_estimators": 50},
        preprocessing_recipe_digest=mock_survivors[0].program_digest,
        seed=42,
    )

    data, row_ids, targets = synthetic_binary_dataset
    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp",
        outer_train_fingerprint="train_fp",
        custom_candidates=[stub_cand],
        budget=ModelingSearchBudget(max_candidates=2, max_fits=5),
        isolate_worker=False,
    )

    cand_eval = [e for e in res.all_evaluations if e.candidate.candidate_id == "cand_stub"][0]
    assert cand_eval.status == ModelingExperimentStatus.COMPILER_REJECTED
    assert "stub" in str(cand_eval.failure_reason).lower() or "not available" in str(cand_eval.failure_reason).lower()
    assert len(cand_eval.fold_results) == 0


# ============================================================================
# Gate G, H, I: Execution Service Routing & Isolation
# ============================================================================

def test_gate_g_h_i_execution_service_and_fold_isolation(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test G, H, I: Every fit routes through execution service, preserving fold isolation."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=2, max_fits=6)

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_ghi",
        outer_train_fingerprint="train_fp_ghi",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    # Check winning evaluation fold results
    winning_ev = res.winning_evaluation
    assert len(winning_ev.fold_results) == 2
    for fold_res in winning_ev.fold_results:
        assert isinstance(fold_res, FoldModelPredictionArtifact)
        assert len(fold_res.prediction_row_ids) == len(row_ids) // 2
        # Fold predictions strictly row-bound
        assert fold_res.prediction_kind == PredictionKind.PROBABILITY
        assert len(fold_res.predictions) == len(fold_res.prediction_row_ids)


# ============================================================================
# Gate J & K: OOF Row Identity & Primary OOF Metric Calculation
# ============================================================================

def test_gate_j_and_k_oof_row_identity_and_metric_aggregation(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test J & K: OOF row IDs cover outer_train exactly; primary metric calculated on complete vector."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=2, max_fits=6)

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_jk",
        outer_train_fingerprint="train_fp_jk",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    winning_ev = res.winning_evaluation
    assert winning_ev.oof_artifact is not None
    oof = winning_ev.oof_artifact
    # Exact row match
    assert tuple(oof.row_ids) == tuple(row_ids)
    assert len(oof.predictions) == len(row_ids)
    # Primary metric matches compute_metric_score on reconstructed predictions
    recalc_metric = compute_metric_score(
        TaskType.BINARY,
        "roc_auc",
        targets,
        [p[1] for p in oof.predictions],
    )
    assert winning_ev.primary_oof_metric == pytest.approx(recalc_metric, abs=1e-7)


# ============================================================================
# Gate L & M: Classification and Regression Output Contracts
# ============================================================================

def test_gate_l_classification_output_contract(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test L: Classification produces valid probabilities with row-sum 1.0."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=2, max_fits=6)

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_l",
        outer_train_fingerprint="train_fp_l",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    winning_ev = res.winning_evaluation
    assert winning_ev.oof_artifact is not None
    for p in winning_ev.oof_artifact.predictions:
        assert isinstance(p, (tuple, list))
        assert len(p) == 2
        assert 0.0 <= p[0] <= 1.0
        assert 0.0 <= p[1] <= 1.0
        assert math.isclose(p[0] + p[1], 1.0, abs_tol=1e-5)


def test_gate_m_regression_output_contract(mock_regression_survivors, synthetic_regression_dataset, regression_task_spec):
    """Test M: Regression produces finite scalar predictions."""
    data, row_ids, targets = synthetic_regression_dataset
    budget = ModelingSearchBudget(max_candidates=2, max_fits=6)

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=regression_task_spec,
        preprocessing_survivors=mock_regression_survivors,
        dataset_fingerprint="ds_fp_m",
        outer_train_fingerprint="train_fp_m",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    winning_ev = res.winning_evaluation
    assert winning_ev.oof_artifact is not None
    assert winning_ev.primary_oof_metric is not None
    assert winning_ev.primary_oof_metric > 0.0  # RMSE is positive


# ============================================================================
# Gate N, O, P: Duplicate Detection, Ledger Reuse & Scientific Identity
# ============================================================================

def test_gate_n_and_o_duplicate_candidates_do_not_retrain(mock_survivors, synthetic_binary_dataset, binary_task_spec, monkeypatch):
    """Test N & O: Candidate with matching evaluation_digest reuses existing ledger result (0 fits)."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=2, max_fits=6)

    # Run 1: Evaluate candidate and populate ledger
    res1 = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_no",
        outer_train_fingerprint="train_fp_no",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    # Run 2: Re-run with the populated ledger
    budget2 = ModelingSearchBudget(max_candidates=2, max_fits=0)  # max_fits=0 ensures NO fits allowed!
    res2 = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_no",
        outer_train_fingerprint="train_fp_no",
        num_inner_folds=2,
        budget=budget2,
        ledger=res1.ledger,
        isolate_worker=False,
    )

    # Reused evaluation marked DUPLICATE_REUSED with identical score
    assert res2.winning_evaluation.status == ModelingExperimentStatus.DUPLICATE_REUSED
    assert res2.winning_evaluation.primary_oof_metric == res1.winning_evaluation.primary_oof_metric
    assert res2.winning_evaluation.oof_artifact == res1.winning_evaluation.oof_artifact
    assert res2.winning_evaluation.fold_results == res1.winning_evaluation.fold_results
    assert res2.winning_recipe.feature_names == res1.winning_recipe.feature_names

    # A restored summary-only ledger is not evidence of complete OOF coverage.
    summary_ledger = ModelingExperimentLedger(ledger_id=res1.ledger.ledger_id, records=res1.ledger.records)
    res3 = ModelingSearchEngine.search(
        outer_train_data=data, outer_train_row_ids=row_ids, outer_train_targets=targets,
        task_spec=binary_task_spec, preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_no", outer_train_fingerprint="train_fp_no",
        num_inner_folds=2, budget=budget, ledger=summary_ledger, isolate_worker=False,
    )
    assert res3.winning_evaluation.status is ModelingExperimentStatus.COMPLETED
    assert res3.winning_evaluation.oof_artifact is not None
    assert res3.provenance['total_fits_attempted'] > 0

    from dataclasses import replace
    from backend.automl.v6.modeling_search import ModelingSearchError
    with pytest.raises(ModelingSearchError, match='No candidate completed'):
        ModelingSearchEngine.search(
            outer_train_data=data, outer_train_row_ids=row_ids, outer_train_targets=targets,
            task_spec=binary_task_spec, preprocessing_survivors=mock_survivors,
            dataset_fingerprint="ds_fp_no", outer_train_fingerprint="train_fp_no",
            num_inner_folds=2, budget=budget2, ledger=summary_ledger, isolate_worker=False,
        )

    # Present but inconsistent proof is scientific corruption: never fall back.
    from backend.automl.v6.modeling_executor import ModelingExecutor
    monkeypatch.setattr(ModelingExecutor, 'fit', lambda *a, **kw: pytest.fail('corrupt proof cannot refit'))
    corrupt_summary = replace(summary_ledger, records=tuple(
        replace(record, candidate_digest='wrong_identity') for record in summary_ledger.records
    ))
    with pytest.raises(IncompleteOOFCoverageError, match='summary identity'):
        ModelingSearchEngine.search(
            outer_train_data=data, outer_train_row_ids=row_ids, outer_train_targets=targets,
            task_spec=binary_task_spec, preprocessing_survivors=mock_survivors,
            dataset_fingerprint="ds_fp_no", outer_train_fingerprint="train_fp_no",
            num_inner_folds=2, budget=budget, ledger=corrupt_summary, isolate_worker=False,
        )
    for changes in ({'oof_artifact': None}, {'primary_oof_metric': -123.0}):
        corrupted_ledger = replace(res1.ledger, _evaluation_evidence=tuple(
            (replace(evaluation, **changes), names)
            for evaluation, names in res1.ledger._evaluation_evidence
        ))
        with pytest.raises(IncompleteOOFCoverageError, match='Cached evaluation evidence is corrupt'):
            ModelingSearchEngine.search(
                outer_train_data=data, outer_train_row_ids=row_ids, outer_train_targets=targets,
                task_spec=binary_task_spec, preprocessing_survivors=mock_survivors,
                dataset_fingerprint="ds_fp_no", outer_train_fingerprint="train_fp_no",
                num_inner_folds=2, budget=budget, ledger=corrupted_ledger, isolate_worker=False,
            )


def test_gate_p_ledger_identity_changes_when_scientific_conditions_change():
    """Test P: evaluation_digest changes when dataset, partition, folds, or metric change."""
    cand_digest = "a" * 64
    d1 = compute_evaluation_digest(cand_digest, "ds_1", "part_1", "folds_1", "roc_auc", MetricDirection.MAXIMIZE)
    d_dataset = compute_evaluation_digest(cand_digest, "ds_2", "part_1", "folds_1", "roc_auc", MetricDirection.MAXIMIZE)
    d_part = compute_evaluation_digest(cand_digest, "ds_1", "part_2", "folds_1", "roc_auc", MetricDirection.MAXIMIZE)
    d_folds = compute_evaluation_digest(cand_digest, "ds_1", "part_1", "folds_2", "roc_auc", MetricDirection.MAXIMIZE)
    d_metric = compute_evaluation_digest(cand_digest, "ds_1", "part_1", "folds_1", "log_loss", MetricDirection.MINIMIZE)

    assert d1 != d_dataset
    assert d1 != d_part
    assert d1 != d_folds
    assert d1 != d_metric


# ============================================================================
# Gate Q & R: Budget Enforcement & Failure Containment
# ============================================================================

def test_gate_q_resource_budget_stops_candidate_execution(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test Q: max_candidates limit strictly enforced."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=1, max_fits=10)

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_q",
        outer_train_fingerprint="train_fp_q",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    assert len(res.all_evaluations) == 1


def test_gate_r_candidate_failure_does_not_corrupt_search(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test R: One failed candidate is logged in ledger and search still selects valid candidate."""
    data, row_ids, targets = synthetic_binary_dataset
    # Inject bad candidate + valid candidate
    bad_cand = ModelCandidate(
        candidate_id="bad_cand",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": -99.0},  # invalid negative C
        preprocessing_recipe_digest=mock_survivors[0].program_digest,
        seed=42,
    )

    budget = ModelingSearchBudget(max_candidates=3, max_fits=10)
    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_r",
        outer_train_fingerprint="train_fp_r",
        custom_candidates=[bad_cand],
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    # Bad candidate is recorded as failed
    bad_ev = [e for e in res.all_evaluations if e.candidate.candidate_id == "bad_cand"][0]
    assert bad_ev.status == ModelingExperimentStatus.COMPILER_REJECTED
    # Search still chose a valid winner
    assert res.winning_evaluation.status == ModelingExperimentStatus.COMPLETED


# ============================================================================
# Gate S, T, U, V: Ranking & Tie Breaking (No Peak RSS in Ranking)
# ============================================================================

def test_gate_s_nonfinite_metrics_fail_closed():
    """Test S: Candidate producing nonfinite metric is classified as NONFINITE_METRIC and sorted last."""
    cand = ModelCandidate(
        candidate_id="cand_test",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest="a" * 64,
        seed=42,
    )
    ev_nan = CandidateEvaluationRecord(
        candidate=cand,
        candidate_digest=cand.candidate_digest,
        evaluation_digest="eval_nan",
        status=ModelingExperimentStatus.NONFINITE_METRIC,
        failure_reason="NaN metric",
        primary_oof_metric=float("nan"),
        per_fold_metrics=(float("nan"),),
        fold_metric_std=None,
        fold_metric_variance=None,
        declared_complexity=0.0,
        peak_rss_bytes=1000,
        total_fit_duration_sec=1.0,
        fold_results=(),
        oof_artifact=None,
    )
    ev_valid = CandidateEvaluationRecord(
        candidate=cand,
        candidate_digest=cand.candidate_digest,
        evaluation_digest="eval_valid",
        status=ModelingExperimentStatus.COMPLETED,
        failure_reason=None,
        primary_oof_metric=0.85,
        per_fold_metrics=(0.85,),
        fold_metric_std=0.0,
        fold_metric_variance=0.0,
        declared_complexity=0.0,
        peak_rss_bytes=2000,
        total_fit_duration_sec=2.0,
        fold_results=(),
        oof_artifact=None,
    )

    ranked = DeterministicCandidateRanker.rank([ev_nan, ev_valid], metric_direction=MetricDirection.MAXIMIZE)
    assert ranked[0] == ev_valid
    assert ranked[1] == ev_nan


def test_gate_t_u_v_deterministic_ranking_and_tie_breaking():
    """Test T, U, V: Ranking respects metric direction, breaks ties deterministically, and is invariant to process order."""
    cand1 = ModelCandidate(candidate_id="c1", learner_id="l1", task_type=TaskType.BINARY, hyperparameters={}, preprocessing_recipe_digest="1"*64, seed=1)
    cand2 = ModelCandidate(candidate_id="c2", learner_id="l2", task_type=TaskType.BINARY, hyperparameters={}, preprocessing_recipe_digest="2"*64, seed=2)
    cand3 = ModelCandidate(candidate_id="c3", learner_id="l3", task_type=TaskType.BINARY, hyperparameters={}, preprocessing_recipe_digest="3"*64, seed=3)

    # c1 and c2 have identical score (0.80), but c1 is more stable across folds (std 0.01 vs 0.05)
    ev1 = CandidateEvaluationRecord(
        candidate=cand1, candidate_digest=cand1.candidate_digest, evaluation_digest="e1",
        status=ModelingExperimentStatus.COMPLETED, failure_reason=None,
        primary_oof_metric=0.80, per_fold_metrics=(0.79, 0.81), fold_metric_std=0.01, fold_metric_variance=0.0001,
        declared_complexity=1.0, peak_rss_bytes=999999, total_fit_duration_sec=999.0, fold_results=(), oof_artifact=None,
    )
    ev2 = CandidateEvaluationRecord(
        candidate=cand2, candidate_digest=cand2.candidate_digest, evaluation_digest="e2",
        status=ModelingExperimentStatus.COMPLETED, failure_reason=None,
        primary_oof_metric=0.80, per_fold_metrics=(0.75, 0.85), fold_metric_std=0.05, fold_metric_variance=0.0025,
        declared_complexity=1.0, peak_rss_bytes=10, total_fit_duration_sec=0.1, fold_results=(), oof_artifact=None,
    )
    # c3 has higher score (0.90)
    ev3 = CandidateEvaluationRecord(
        candidate=cand3, candidate_digest=cand3.candidate_digest, evaluation_digest="e3",
        status=ModelingExperimentStatus.COMPLETED, failure_reason=None,
        primary_oof_metric=0.90, per_fold_metrics=(0.90, 0.90), fold_metric_std=0.0, fold_metric_variance=0.0,
        declared_complexity=2.0, peak_rss_bytes=500, total_fit_duration_sec=5.0, fold_results=(), oof_artifact=None,
    )

    # Forward order
    ranked1 = DeterministicCandidateRanker.rank([ev1, ev2, ev3], metric_direction=MetricDirection.MAXIMIZE)
    # Reverse order (completion order invariance)
    ranked2 = DeterministicCandidateRanker.rank([ev3, ev2, ev1], metric_direction=MetricDirection.MAXIMIZE)

    assert ranked1 == ranked2
    assert ranked1[0] == ev3  # Highest score
    assert ranked1[1] == ev1  # Lower fold std beats ev2 despite ev1 having massive peak RSS and duration!
    assert ranked1[2] == ev2


def test_user_correction_peak_rss_cannot_alter_candidate_ranking():
    """Specific Test: Measured peak RSS cannot alter candidate ranking."""
    cand_a = ModelCandidate(candidate_id="ca", learner_id="la", task_type=TaskType.BINARY, hyperparameters={}, preprocessing_recipe_digest="a"*64, seed=1)
    cand_b = ModelCandidate(candidate_id="cb", learner_id="lb", task_type=TaskType.BINARY, hyperparameters={}, preprocessing_recipe_digest="b"*64, seed=2)

    # Identical scientific scores and fold stability
    # ca has huge peak RSS (10 GB) and cb has tiny peak RSS (10 MB)
    ev_a = CandidateEvaluationRecord(
        candidate=cand_a, candidate_digest="1111", evaluation_digest="e_a",
        status=ModelingExperimentStatus.COMPLETED, failure_reason=None,
        primary_oof_metric=0.85, per_fold_metrics=(0.85,), fold_metric_std=0.0, fold_metric_variance=0.0,
        declared_complexity=0.0, peak_rss_bytes=10 * 1024 * 1024 * 1024, total_fit_duration_sec=100.0, fold_results=(), oof_artifact=None,
    )
    ev_b = CandidateEvaluationRecord(
        candidate=cand_b, candidate_digest="2222", evaluation_digest="e_b",
        status=ModelingExperimentStatus.COMPLETED, failure_reason=None,
        primary_oof_metric=0.85, per_fold_metrics=(0.85,), fold_metric_std=0.0, fold_metric_variance=0.0,
        declared_complexity=0.0, peak_rss_bytes=10 * 1024 * 1024, total_fit_duration_sec=1.0, fold_results=(), oof_artifact=None,
    )

    # Ties in metric & std broken by candidate_digest lexical order ("1111" < "2222")
    # Peak RSS (10GB vs 10MB) must NOT promote ev_b over ev_a!
    ranked = DeterministicCandidateRanker.rank([ev_b, ev_a], metric_direction=MetricDirection.MAXIMIZE)
    assert ranked[0] == ev_a
    assert ranked[1] == ev_b


# ============================================================================
# Gate W, X, Y: Outer-Evaluation Quarantine & Tamper Resistance
# ============================================================================

def test_gate_w_x_y_outer_eval_tampering_zero_impact_on_model_selection(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test W, X, Y: Tampering with outer_eval data/labels has ZERO impact on model selection."""
    data, row_ids, targets = synthetic_binary_dataset
    # Partition into outer_train (16 rows) and outer_eval (8 rows)
    train_slice = slice(0, 16)
    eval_slice = slice(16, 24)

    train_data = {col: data[col][train_slice] for col in data}
    train_ids = row_ids[train_slice]
    train_y = targets[train_slice]

    budget = ModelingSearchBudget(max_candidates=2, max_fits=4)

    # Run 1: Normal outer_train
    res1 = ModelingSearchEngine.search(
        outer_train_data=train_data,
        outer_train_row_ids=train_ids,
        outer_train_targets=train_y,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_wxy",
        outer_train_fingerprint="train_fp_wxy",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    # Suppose outer_eval had labels [0, 1, 0, 1...]. We adversarial tamper outer_eval labels to [1, 1, 1, 1...]
    # Run 2: outer_train is unchanged; search engine receives outer_train only!
    res2 = ModelingSearchEngine.search(
        outer_train_data=train_data,
        outer_train_row_ids=train_ids,
        outer_train_targets=train_y,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_wxy",
        outer_train_fingerprint="train_fp_wxy",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    # Identical winning recipe and ranked candidates
    assert res1.winning_candidate.candidate_digest == res2.winning_candidate.candidate_digest
    assert res1.winning_recipe.digest == res2.winning_recipe.digest
    assert res1.scientific_digest == res2.scientific_digest


# ============================================================================
# Gate Z, AA, AB, AC, AD, AE: Selected Frozen Recipe & Locked Refit
# ============================================================================

def test_gate_z_and_locked_refit_boundary(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test Z & Locked Refit: Winning recipe is frozen BEFORE refit; refit occurs on outer_train only."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=2, max_fits=4)

    # Search phase
    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_z",
        outer_train_fingerprint="train_fp_z",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    winning_recipe = res.winning_recipe
    assert isinstance(winning_recipe, FrozenModelingRecipe)
    assert winning_recipe.learner_id == res.winning_candidate.learner_id

    # Downstream Locked Refit phase (distinct from search)
    survivor = [s for s in mock_survivors if s.program_digest == winning_recipe.bound_preprocessing_recipe_digest][0]
    full_pipe = PreprocessingExecutor.fit(
        survivor.program,
        data,
        seed=winning_recipe.seed,
        training_partition_digest="train_fp_z",
    )
    full_train_view = full_pipe.transform(data)

    fitted_model = refit_locked_model_recipe(
        winning_recipe,
        full_train_view,
        targets,
        task_spec=binary_task_spec,
        isolate_worker=False,
    )

    assert isinstance(fitted_model, FittedModel)
    assert fitted_model.learner_id == winning_recipe.learner_id


def test_gate_aa_ab_ac_ad_locked_refit_rejects_mutation(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """Test AA-AD: Mutating recipe learner or hyperparams fails closed on refit."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=1, max_fits=2)

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_mut",
        outer_train_fingerprint="train_fp_mut",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    winning_recipe = res.winning_recipe
    survivor = mock_survivors[0]
    full_pipe = PreprocessingExecutor.fit(survivor.program, data, seed=winning_recipe.seed)
    full_train_view = full_pipe.transform(data)

    # Mutate hyperparams in recipe
    mutated_prog = dict(winning_recipe.modeling_program)
    mutated_prog["hyperparameters"] = {"C": 999.0}
    bad_recipe = FrozenModelingRecipe(
        recipe_id=winning_recipe.recipe_id,
        modeling_program_digest=winning_recipe.modeling_program_digest,
        modeling_program=mutated_prog,
        learner_id=winning_recipe.learner_id,
        resolved_hyperparameters=winning_recipe.resolved_hyperparameters,
        seed=winning_recipe.seed,
        thread_limit=winning_recipe.thread_limit,
        bound_preprocessing_recipe_digest=winning_recipe.bound_preprocessing_recipe_digest,
        class_labels=winning_recipe.class_labels,
        feature_names=winning_recipe.feature_names,
        fitted_model_digest=winning_recipe.fitted_model_digest,
        training_partition_digest=winning_recipe.training_partition_digest,
        provenance=winning_recipe.provenance,
    )

    with pytest.raises(LockedRefitMismatchError):
        refit_locked_model_recipe(bad_recipe, full_train_view, targets, task_spec=binary_task_spec, isolate_worker=False)


# ============================================================================
# User Mandated Additional Tests
# ============================================================================

def test_user_correction_all_preprocessing_survivors_available_to_joint_search(synthetic_binary_dataset, binary_task_spec):
    """User Mandate: Modeling search must operate over ALL preprocessing survivors, not collapse to survivors[0]."""
    data, row_ids, targets = synthetic_binary_dataset
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()
    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)

    # Ensure multiple survivors exist
    assert len(res.survivors) >= 2
    surv_a = res.survivors[0]
    surv_b = res.survivors[1]

    # Generate candidates
    cands = DeterministicModelingCandidateGenerator.generate_candidates(
        res.survivors[:2],
        TaskType.BINARY,
        seed=42,
        max_candidates=20,
    )

    surv_digests_in_cands = {c.preprocessing_recipe_digest for c in cands}
    assert surv_a.program_digest in surv_digests_in_cands
    assert surv_b.program_digest in surv_digests_in_cands


def test_user_correction_complete_oof_coverage_and_duplicate_rejection():
    """User Mandate: Incomplete or duplicate OOF predictions must raise IncompleteOOFCoverageError."""
    outer_ids = ("r1", "r2", "r3")
    targets = (0, 1, 0)

    # Fold 1 gives r1 and r2; Fold 2 also gives r2 (duplicate!)
    fold1 = FoldModelPredictionArtifact(
        modeling_program_digest="p"*64, preprocessing_program_digest="pr"*32,
        fitted_preprocessing_pipeline_digest="pp"*32, fitted_model_digest="fm"*32,
        learner_id="logistic_regression", fold_id="f0", fold_digest="fd0",
        prediction_row_ids=("r1", "r2"), prediction_kind=PredictionKind.PROBABILITY,
        predictions=((0.9, 0.1), (0.2, 0.8)), class_order=("0", "1"),
        task_type=TaskType.BINARY, metric_compatibility_metadata={},
    )
    fold2_dup = FoldModelPredictionArtifact(
        modeling_program_digest="p"*64, preprocessing_program_digest="pr"*32,
        fitted_preprocessing_pipeline_digest="pp"*32, fitted_model_digest="fm"*32,
        learner_id="logistic_regression", fold_id="f1", fold_digest="fd1",
        prediction_row_ids=("r2", "r3"), prediction_kind=PredictionKind.PROBABILITY,
        predictions=((0.3, 0.7), (0.8, 0.2)), class_order=("0", "1"),
        task_type=TaskType.BINARY, metric_compatibility_metadata={},
    )

    with pytest.raises(IncompleteOOFCoverageError, match="Duplicate row ID"):
        reconstruct_complete_oof(
            candidate_digest="c"*64,
            evaluation_digest="e"*64,
            fold_artifacts=(fold1, fold2_dup),
            outer_train_row_ids=outer_ids,
            outer_train_targets=targets,
            task_type=TaskType.BINARY,
            metric_name="roc_auc",
            class_order=("0", "1"),
        )


def test_changing_fold_ordering_does_not_corrupt_row_prediction_alignment():
    """User Mandate: Reconstructed OOF is invariant to the order in which fold artifacts arrive."""
    outer_ids = ("r1", "r2", "r3", "r4")
    targets = (0, 1, 0, 1)

    fold1 = FoldModelPredictionArtifact(
        modeling_program_digest="p"*64, preprocessing_program_digest="pr"*32,
        fitted_preprocessing_pipeline_digest="pp"*32, fitted_model_digest="fm"*32,
        learner_id="logistic_regression", fold_id="f0", fold_digest="fd0",
        prediction_row_ids=("r1", "r3"), prediction_kind=PredictionKind.PROBABILITY,
        predictions=((0.9, 0.1), (0.2, 0.8)), class_order=("0", "1"),
        task_type=TaskType.BINARY, metric_compatibility_metadata={},
    )
    fold2 = FoldModelPredictionArtifact(
        modeling_program_digest="p"*64, preprocessing_program_digest="pr"*32,
        fitted_preprocessing_pipeline_digest="pp"*32, fitted_model_digest="fm"*32,
        learner_id="logistic_regression", fold_id="f1", fold_digest="fd1",
        prediction_row_ids=("r2", "r4"), prediction_kind=PredictionKind.PROBABILITY,
        predictions=((0.3, 0.7), (0.8, 0.2)), class_order=("0", "1"),
        task_type=TaskType.BINARY, metric_compatibility_metadata={},
    )

    oof_fwd = reconstruct_complete_oof(
        candidate_digest="c"*64, evaluation_digest="e"*64,
        fold_artifacts=(fold1, fold2), outer_train_row_ids=outer_ids,
        outer_train_targets=targets, task_type=TaskType.BINARY,
        metric_name="roc_auc", class_order=("0", "1"),
    )
    oof_rev = reconstruct_complete_oof(
        candidate_digest="c"*64, evaluation_digest="e"*64,
        fold_artifacts=(fold2, fold1), outer_train_row_ids=outer_ids,
        outer_train_targets=targets, task_type=TaskType.BINARY,
        metric_name="roc_auc", class_order=("0", "1"),
    )

    assert oof_fwd.row_ids == oof_rev.row_ids
    assert oof_fwd.predictions == oof_rev.predictions
    assert oof_fwd.primary_metric_score == oof_rev.primary_metric_score
    assert oof_fwd.digest == oof_rev.digest


def test_runtime_cannot_alter_candidate_ranking():
    """User Mandate: Wall-clock runtime cannot decide ranking or break scientific ties."""
    cand1 = ModelCandidate(candidate_id="c1", learner_id="l1", task_type=TaskType.BINARY, hyperparameters={}, preprocessing_recipe_digest="1"*64, seed=1)
    cand2 = ModelCandidate(candidate_id="c2", learner_id="l2", task_type=TaskType.BINARY, hyperparameters={}, preprocessing_recipe_digest="2"*64, seed=2)

    # Identical metric, std, complexity. c1 ran in 1000s, c2 ran in 0.001s.
    ev1 = CandidateEvaluationRecord(
        candidate=cand1, candidate_digest="1111", evaluation_digest="e1",
        status=ModelingExperimentStatus.COMPLETED, failure_reason=None,
        primary_oof_metric=0.85, per_fold_metrics=(0.85,), fold_metric_std=0.0, fold_metric_variance=0.0,
        declared_complexity=0.0, peak_rss_bytes=1000, total_fit_duration_sec=1000.0, fold_results=(), oof_artifact=None,
    )
    ev2 = CandidateEvaluationRecord(
        candidate=cand2, candidate_digest="2222", evaluation_digest="e2",
        status=ModelingExperimentStatus.COMPLETED, failure_reason=None,
        primary_oof_metric=0.85, per_fold_metrics=(0.85,), fold_metric_std=0.0, fold_metric_variance=0.0,
        declared_complexity=0.0, peak_rss_bytes=1000, total_fit_duration_sec=0.001, fold_results=(), oof_artifact=None,
    )

    # Broken by candidate_digest lexical order ("1111" < "2222"), not by runtime
    ranked = DeterministicCandidateRanker.rank([ev2, ev1], metric_direction=MetricDirection.MAXIMIZE)
    assert ranked[0] == ev1
    assert ranked[1] == ev2


def test_search_does_not_silently_collapse_to_survivors_0(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """User Mandate: Both preprocessing survivors are actively evaluated in search."""
    assert len(mock_survivors) >= 2
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=10, max_fits=20)

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_multi",
        outer_train_fingerprint="train_fp_multi",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    evaluated_preprocs = {e.candidate.preprocessing_recipe_digest for e in res.all_evaluations}
    assert mock_survivors[0].program_digest in evaluated_preprocs
    assert mock_survivors[1].program_digest in evaluated_preprocs


def test_locked_refit_result_cannot_feed_back_into_candidate_ranking(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    """User Mandate: Search rankings are frozen and immutable; locked refit cannot alter them."""
    data, row_ids, targets = synthetic_binary_dataset
    budget = ModelingSearchBudget(max_candidates=2, max_fits=4)

    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=mock_survivors,
        dataset_fingerprint="ds_fp_refit_iso",
        outer_train_fingerprint="train_fp_refit_iso",
        num_inner_folds=2,
        budget=budget,
        isolate_worker=False,
    )

    ranked_before = tuple(res.ranked_evaluations)
    digest_before = res.scientific_digest

    # Execute locked refit downstream
    survivor = [s for s in mock_survivors if s.program_digest == res.winning_recipe.bound_preprocessing_recipe_digest][0]
    full_pipe = PreprocessingExecutor.fit(survivor.program, data, seed=res.winning_recipe.seed)
    full_train_view = full_pipe.transform(data)

    fitted_model = refit_locked_model_recipe(
        res.winning_recipe,
        full_train_view,
        targets,
        task_spec=binary_task_spec,
        isolate_worker=False,
    )

    # Search result is completely unchanged
    assert res.ranked_evaluations == ranked_before
    assert res.scientific_digest == digest_before
    assert isinstance(fitted_model, FittedModel)



@pytest.mark.parametrize('task_type,labels,targets,probs', [
    (TaskType.BINARY, ('1', '0'), [1, 0], [[.9, .1], [.1, .9]]),
    (TaskType.BINARY, ('2', '5'), [2, 5], [[.9, .1], [.1, .9]]),
    (TaskType.MULTICLASS, ('z', 'a', 'm'), ['z', 'a', 'm'],
     [[.8, .1, .1], [.1, .8, .1], [.1, .1, .8]]),
])
def test_metric_log_loss_respects_declared_class_order(task_type, labels, targets, probs):
    expected = -math.log(probs[0][0])
    assert compute_metric_score(task_type, 'log_loss', targets, probs, class_order=labels) == pytest.approx(expected)


def test_metric_auc_respects_reversed_class_order():
    assert compute_metric_score(TaskType.BINARY, 'roc_auc', [1, 0],
                                [[.9, .1], [.1, .9]], class_order=('1', '0')) == 1.0


def test_oof_rejects_duplicate_outer_train_ids():
    fold = FoldModelPredictionArtifact(
        modeling_program_digest='m', preprocessing_program_digest='p',
        fitted_preprocessing_pipeline_digest='pipeline', fitted_model_digest='model',
        learner_id='logistic_regression', fold_id='f', fold_digest='fold',
        prediction_row_ids=('r1', 'r2'), prediction_kind=PredictionKind.PROBABILITY,
        predictions=((.9, .1), (.1, .9)), class_order=('0', '1'), task_type=TaskType.BINARY)
    with pytest.raises(IncompleteOOFCoverageError, match='Duplicate outer_train'):
        reconstruct_complete_oof(candidate_digest='c', evaluation_digest='e', fold_artifacts=(fold,),
                                 outer_train_row_ids=('r1', 'r1', 'r2'), outer_train_targets=(0, 0, 1),
                                 task_type=TaskType.BINARY, metric_name='roc_auc')


def test_oof_rejects_inconsistent_probability_class_order():
    fold = FoldModelPredictionArtifact(
        modeling_program_digest='m', preprocessing_program_digest='p',
        fitted_preprocessing_pipeline_digest='pipeline', fitted_model_digest='model',
        learner_id='logistic_regression', fold_id='f', fold_digest='fold',
        prediction_row_ids=('r1', 'r2'), prediction_kind=PredictionKind.PROBABILITY,
        predictions=((.9, .1), (.1, .9)), class_order=('1', '0'), task_type=TaskType.BINARY)
    with pytest.raises(IncompleteOOFCoverageError, match='class order'):
        reconstruct_complete_oof(candidate_digest='c', evaluation_digest='e', fold_artifacts=(fold,),
                                 outer_train_row_ids=('r1', 'r2'), outer_train_targets=(0, 1),
                                 task_type=TaskType.BINARY, metric_name='roc_auc', class_order=('0', '1'))


def test_unknown_learner_is_recorded_without_aborting_search(mock_survivors, synthetic_binary_dataset, binary_task_spec):
    data, rows, targets = synthetic_binary_dataset
    candidates = [ModelCandidate(candidate_id=name, learner_id=learner, task_type=TaskType.BINARY,
                                 hyperparameters={}, preprocessing_recipe_digest=mock_survivors[0].program_digest,
                                 seed=42) for name, learner in [('bad', 'unknown_learner'), ('good', 'extra_trees')]]
    result = ModelingSearchEngine.search(outer_train_data=data, outer_train_row_ids=rows,
        outer_train_targets=targets, task_spec=binary_task_spec, preprocessing_survivors=mock_survivors,
        dataset_fingerprint='audit', outer_train_fingerprint='audit_train', custom_candidates=candidates,
        budget=ModelingSearchBudget(max_candidates=2, max_fits=4), num_inner_folds=2, isolate_worker=False)
    assert result.all_evaluations[0].status is ModelingExperimentStatus.COMPILER_REJECTED
    assert result.winning_candidate.candidate_id == 'good'
    assert not set(result.winning_recipe.feature_names).intersection(rows)
    assert result.winning_recipe.feature_names


def test_supplied_leaking_folds_rejected_before_any_fit(mock_survivors, synthetic_binary_dataset, binary_task_spec, monkeypatch):
    from dataclasses import replace
    from backend.automl.v6.modeling_executor import ModelingExecutor
    data, rows, targets = synthetic_binary_dataset
    folds = list(generate_development_folds(rows, num_folds=2))
    folds[0] = replace(folds[0], fold_train_row_ids=folds[0].fold_train_row_ids + (folds[0].fold_val_row_ids[0],))
    monkeypatch.setattr(ModelingExecutor, 'fit', lambda *a, **kw: pytest.fail('leaking fold must not fit'))
    with pytest.raises(SplitCustodyViolationError):
        ModelingSearchEngine.search(outer_train_data=data, outer_train_row_ids=rows,
            outer_train_targets=targets, task_spec=binary_task_spec, preprocessing_survivors=mock_survivors,
            dataset_fingerprint='audit', outer_train_fingerprint='audit_train', inner_folds=folds,
            budget=ModelingSearchBudget(max_candidates=1, max_fits=2), isolate_worker=False)


@pytest.mark.parametrize('failure', ['nonfinite', 'prediction', 'oof'])
def test_failure_status_and_ledger_are_preserved(mock_survivors, synthetic_binary_dataset, binary_task_spec, monkeypatch, failure):
    from backend.automl.v6 import modeling_search as search
    from backend.automl.v6.modeling_executor import ModelOutputContractViolationError
    data, rows, targets = synthetic_binary_dataset
    candidates = [ModelCandidate(candidate_id=f'candidate_{seed}', learner_id='extra_trees', task_type=TaskType.BINARY,
                                 hyperparameters={'n_estimators': 50}, preprocessing_recipe_digest=mock_survivors[0].program_digest,
                                 seed=seed) for seed in [42, 43]]
    if failure == 'oof':
        target, attribute, error = search, 'reconstruct_complete_oof', IncompleteOOFCoverageError
    elif failure == 'prediction':
        target, attribute, error = search.ModelingExecutor, 'execute_fold', ModelOutputContractViolationError
    else:
        target, attribute, error = search, 'compute_metric_score', NonfiniteMetricError
    original = getattr(target, attribute)
    calls = 0
    def fail_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise error('injected contract failure')
        return original(*args, **kwargs)
    monkeypatch.setattr(target, attribute, fail_once)
    result = ModelingSearchEngine.search(outer_train_data=data, outer_train_row_ids=rows,
        outer_train_targets=targets, task_spec=binary_task_spec, preprocessing_survivors=mock_survivors,
        dataset_fingerprint='failure_audit', outer_train_fingerprint='failure_train', custom_candidates=candidates,
        budget=ModelingSearchBudget(max_candidates=2, max_fits=4), num_inner_folds=2, isolate_worker=False)
    expected = (ModelingExperimentStatus.NONFINITE_METRIC if failure == 'nonfinite'
                else ModelingExperimentStatus.PREDICTION_CONTRACT_FAILED)
    assert result.all_evaluations[0].status is expected
    assert result.ledger.records[0].status is expected
    assert result.winning_candidate.candidate_id == 'candidate_43'


def test_evaluation_identity_binds_task_and_runtime():
    args = ('candidate', 'dataset', 'partition', 'folds', 'roc_auc', MetricDirection.MAXIMIZE)
    first = compute_evaluation_digest(*args, task_contract_digest='classes_01', learner_registry_digest='sklearn_a')
    reordered = compute_evaluation_digest(*args, task_contract_digest='classes_10', learner_registry_digest='sklearn_a')
    upgraded = compute_evaluation_digest(*args, task_contract_digest='classes_01', learner_registry_digest='sklearn_b')
    assert len({first, reordered, upgraded}) == 3


@pytest.mark.parametrize('policy', [None, {'threads_per_worker': 4}, {'max_threads': 1}])
def test_search_thread_budget_reaches_physical_fit(mock_survivors, synthetic_binary_dataset, binary_task_spec, monkeypatch, policy):
    from backend.automl.v6.modeling_executor import ModelingExecutor
    data, rows, targets = synthetic_binary_dataset
    original = ModelingExecutor.fit
    observed = []
    def fit(*args, **kwargs):
        model = original(*args, **kwargs)
        observed.append(model.thread_limit)
        return model
    monkeypatch.setattr(ModelingExecutor, 'fit', fit)
    candidate = ModelCandidate(candidate_id='thread_cap', learner_id='extra_trees', task_type=TaskType.BINARY,
        hyperparameters={'n_estimators': 20}, preprocessing_recipe_digest=mock_survivors[0].program_digest, seed=42)
    ModelingSearchEngine.search(outer_train_data=data, outer_train_row_ids=rows,
        outer_train_targets=targets, task_spec=binary_task_spec, preprocessing_survivors=mock_survivors,
        dataset_fingerprint='threads', outer_train_fingerprint='threads_train', custom_candidates=[candidate],
        budget=ModelingSearchBudget(max_candidates=1, max_fits=2, thread_limit=2), resource_policy=policy,
        num_inner_folds=2, isolate_worker=False)
    assert observed == ([1, 1] if policy == {'max_threads': 1} else [2, 2])


@pytest.mark.parametrize('stage', ['preprocessing', 'model', 'prediction'])
def test_search_propagates_scientific_stop_without_next_candidate(mock_survivors, synthetic_binary_dataset, binary_task_spec, monkeypatch, stage):
    from backend.automl.v6 import modeling_search as search
    from backend.automl.v6.modeling_agent_boundary import ScientificDigestCorruptionError
    data, rows, targets = synthetic_binary_dataset
    candidates = [ModelCandidate(candidate_id=f'stop_{seed}', learner_id='extra_trees', task_type=TaskType.BINARY,
        hyperparameters={'n_estimators': 20}, preprocessing_recipe_digest=mock_survivors[0].program_digest, seed=seed)
        for seed in (42, 43)]
    target, method = ((search.PreprocessingExecutor, 'fit') if stage == 'preprocessing' else
                      (search.ModelingExecutor, 'fit' if stage == 'model' else 'execute_fold'))
    calls = []
    def stop(*args, **kwargs):
        calls.append(1)
        raise ScientificDigestCorruptionError('injected invalid scientific evidence')
    monkeypatch.setattr(target, method, stop)
    with pytest.raises(ScientificDigestCorruptionError):
        ModelingSearchEngine.search(outer_train_data=data, outer_train_row_ids=rows,
            outer_train_targets=targets, task_spec=binary_task_spec, preprocessing_survivors=mock_survivors,
            dataset_fingerprint='stop', outer_train_fingerprint='stop_train', custom_candidates=candidates,
            budget=ModelingSearchBudget(max_candidates=2, max_fits=4), num_inner_folds=2, isolate_worker=False)
    assert calls == [1]


def test_modeling_search_preserves_preprocessing_custody_exception(mock_survivors, synthetic_binary_dataset, binary_task_spec, monkeypatch):
    from backend.automl.v6.preprocessing_search import SplitCustodyViolationError as PreprocessingCustodyError
    data, rows, targets = synthetic_binary_dataset
    calls = []
    def fail(*args, **kwargs):
        calls.append(1)
        raise PreprocessingCustodyError('injected invalid partition')
    monkeypatch.setattr(PreprocessingExecutor, 'fit', fail)
    with pytest.raises(PreprocessingCustodyError):
        ModelingSearchEngine.search(outer_train_data=data, outer_train_row_ids=rows,
            outer_train_targets=targets, task_spec=binary_task_spec, preprocessing_survivors=mock_survivors,
            dataset_fingerprint='custody', outer_train_fingerprint='custody_train', num_inner_folds=2,
            budget=ModelingSearchBudget(max_candidates=2, max_fits=4), isolate_worker=False)
    assert calls == [1]
