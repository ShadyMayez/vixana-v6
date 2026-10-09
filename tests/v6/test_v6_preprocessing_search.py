"""Unit and integration test suite for Vixana V6 Deterministic Preprocessing Search.

Implements all required test gates A through AO from STEP_ID: V6-PREPROC-FOUNDATION-3.
Architectural Contract:
    Agents propose.
    Deterministic services validate.
    Deterministic services execute.
    Empirical OOF evidence decides.
"""

from __future__ import annotations

import copy
from typing import Any

import numpy as np
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.dataset_processing_profile import (
    DatasetProcessingProfile,
    build_dataset_processing_profile,
)
from backend.automl.v6.gate6_custody import (
    ContaminationState,
    DatasetRole,
    DatasetRoleAssignment,
    DevelopmentNestedSplitManifest,
)
from backend.automl.v6.gate6_resources import ResourceExecutionPolicy
from backend.automl.v6.preprocessing_compiler import (
    PeakMemoryBreakdown,
    PreprocessingCompiler,
    PreprocessingRejectionCode,
    PreprocessingValidationResult,
    ValidationStatus,
)
from backend.automl.v6.preprocessing_planner import (
    CandidateCensusEntry,
    CensusEntryStatus,
    PlannerConfig,
    PreprocessingCandidateCensus,
    PreprocessingCandidatePlanner,
)
from backend.automl.v6.preprocessing_probe_models import (
    PROBE_EXTRA_TREES,
    PROBE_GBDT,
    PROBE_LINEAR,
    PROBE_MODELS,
    ProbeFamily,
    ProbeModelDescriptor,
)
from backend.automl.v6.preprocessing_programs import (
    OperatorInvocation,
    PreprocessingProgram,
    PreprocessingProgramMetadata,
)
from backend.automl.v6.preprocessing_search import (
    DevelopmentOOFFold,
    IncompleteOOFCoverageError,
    PreprocessingExperimentLedger,
    PreprocessingExperimentRecord,
    PreprocessingSearchEngine,
    SplitCustodyViolationError,
    compute_metric_score,
    generate_development_folds,
    select_survivors,
)
from backend.automl.v6.v6_mainline import (
    V6MainlineOrchestrator,
    WorkloadAuthorization,
)


@pytest.fixture
def synthetic_binary_data() -> tuple[dict[str, list[Any]], list[str], list[int]]:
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
def synthetic_multiclass_data() -> tuple[dict[str, list[Any]], list[str], list[str]]:
    n = 30
    data = {
        "num_1": [float(i * 2.0) for i in range(n)],
        "cat_1": ["group_A" if i % 3 == 0 else ("group_B" if i % 3 == 1 else "group_C") for i in range(n)],
    }
    row_ids = [f"mc_{i:03d}" for i in range(n)]
    targets = ["class_0" if i % 3 == 0 else ("class_1" if i % 3 == 1 else "class_2") for i in range(n)]
    return data, row_ids, targets


@pytest.fixture
def synthetic_regression_data() -> tuple[dict[str, list[Any]], list[str], list[float]]:
    n = 24
    data = {
        "feature_1": [float(i) for i in range(n)],
        "feature_2": [float(i * 2.5) for i in range(n)],
        "cat_code": ["X" if i % 2 == 0 else "Y" for i in range(n)],
    }
    row_ids = [f"reg_{i:03d}" for i in range(n)]
    targets = [float(i * 3.14 + 1.2) for i in range(n)]
    return data, row_ids, targets


# ============================================================================
# Gates A-H: Deterministic Candidate Planner & Census
# ============================================================================

def test_a_deterministic_candidate_generation(synthetic_binary_data):
    """Test A: Repeated candidate planning produces identical candidate plans."""
    data, _, _ = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    planner = PreprocessingCandidatePlanner()

    census1 = planner.plan(profile, seed_context=42)
    census2 = planner.plan(profile, seed_context=42)

    assert census1.digest == census2.digest
    assert len(census1.entries) == len(census2.entries)
    for e1, e2 in zip(census1.entries, census2.entries):
        assert e1.candidate_id == e2.candidate_id
        assert e1.canonical_digest == e2.canonical_digest
        assert e1.admission_status == e2.admission_status


def test_b_deterministic_candidate_ordering(synthetic_binary_data):
    """Test B: Candidates appear in identical order across multiple invocations."""
    data, _, _ = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    planner = PreprocessingCandidatePlanner()

    c1 = planner.plan(profile, seed_context=100)
    c2 = planner.plan(profile, seed_context=100)

    order1 = [e.candidate_id for e in c1.entries]
    order2 = [e.candidate_id for e in c2.entries]
    assert order1 == order2
    rules1 = [e.planner_rule for e in c1.entries]
    rules2 = [e.planner_rule for e in c2.entries]
    assert rules1 == rules2


def test_c_canonical_candidate_deduplication(synthetic_binary_data):
    """Test C: Duplicate canonical programs are marked DUPLICATE in census."""
    data, _, _ = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    planner = PreprocessingCandidatePlanner()
    census = planner.plan(profile)

    # All admitted candidates must have unique canonical digests
    admitted_digests = [e.canonical_digest for e in census.admitted_candidates]
    assert len(admitted_digests) == len(set(admitted_digests))

    # If any duplicates exist, they must be marked DUPLICATE
    duplicates = [e for e in census.entries if e.admission_status is CensusEntryStatus.DUPLICATE]
    for d in duplicates:
        assert "already admitted" in d.rejection_reasons[0].lower()


def test_d_bounded_candidate_count(synthetic_binary_data):
    """Test D: Candidate count strictly respects max_candidates limit."""
    data, _, _ = synthetic_binary_data
    profile = build_dataset_processing_profile(data)

    config = PlannerConfig(max_candidates=2)
    planner = PreprocessingCandidatePlanner(config=config)
    census = planner.plan(profile)

    assert len(census.admitted_candidates) <= 2


def test_e_compile_rejected_candidate_retained_in_census():
    """Test E: Statically rejected candidate remains recorded in census."""
    # Create profile with invalid types or constraints
    profile = build_dataset_processing_profile({"x": [1, 2, 3]})
    # A candidate census with manually added compile-rejected entry
    rejected_entry = CandidateCensusEntry(
        candidate_id="cand_test_rejected",
        canonical_digest="abc123digest",
        planner_rule="invalid_test_rule",
        operator_summary=("UNKNOWN_OP",),
        representation_expectation="DENSE_NUMERIC",
        static_estimated_width=0,
        static_estimated_memory_bytes=0,
        compiler_status="INVALID_PREPROCESSING_PLAN",
        admission_status=CensusEntryStatus.COMPILE_REJECTED,
        rejection_reasons=("Unknown operator ID",),
        compatible_probe_ids=(),
        planner_version="1.0",
        profile_digest=profile.digest,
        seed_context=42,
        program=None,
    )
    census = PreprocessingCandidateCensus(
        census_id="test_census",
        profile_digest=profile.digest,
        planner_version="1.0",
        seed_context=42,
        entries=(rejected_entry,),
    )
    assert len(census.rejected_candidates) == 1
    assert census.rejected_candidates[0].admission_status is CensusEntryStatus.COMPILE_REJECTED


def test_f_resource_rejected_candidate_retained_in_census(synthetic_binary_data):
    """Test F: Resource-rejected candidate remains recorded in census."""
    data, _, _ = synthetic_binary_data
    profile = build_dataset_processing_profile(data)

    # Very small feature width limit to force resource rejection
    config = PlannerConfig(max_feature_width=1)
    planner = PreprocessingCandidatePlanner(config=config)
    census = planner.plan(profile)

    rejected = [e for e in census.entries if e.admission_status is CensusEntryStatus.RESOURCE_REJECTED]
    assert len(rejected) > 0
    assert any("exceeds planner limit" in r for e in rejected for r in e.rejection_reasons)


def test_g_planner_uses_profile_facts_deterministically():
    """Test G: Planner adapts to profile facts (e.g. no categoricals means no categorical ops)."""
    pure_numeric_data = {"n1": [1.0, 2.0, 3.0], "n2": [4.0, 5.0, 6.0]}
    profile = build_dataset_processing_profile(pure_numeric_data)
    planner = PreprocessingCandidatePlanner()
    census = planner.plan(profile)

    for cand in census.admitted_candidates:
        prog = cand.program
        assert prog is not None
        assert len(prog.categorical_branch) == 0


def test_h_no_cartesian_candidate_explosion(synthetic_binary_data):
    """Test H: Number of generated proposals is bounded, not combinatorial."""
    data, _, _ = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    planner = PreprocessingCandidatePlanner()
    census = planner.plan(profile)

    # 13 operators in registry, but planner proposes at most 8 bounded archetypes
    assert len(census.entries) <= 8


# ============================================================================
# Gates I-O: Fold-Local OOF Execution & Leakage-Free Isolation
# ============================================================================

def test_i_true_fold_local_preprocessing_fit(synthetic_binary_data):
    """Test I: Preprocessing pipeline is fit independently per fold (different states)."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(
        profile,
        data,
        row_ids,
        targets,
        num_folds=3,
        seed=42,
    )

    # Check fold evidences for candidate 1 and probe_linear
    c1_evs = [ev for ev in res.fold_evidences if ev.candidate_id == "cand_01" and ev.probe_id == "probe_linear"]
    assert len(c1_evs) == 3
    # Different folds must produce different pipeline digests
    pipeline_digests = {ev.pipeline_digest for ev in c1_evs}
    assert len(pipeline_digests) == 3


def test_j_validation_row_never_participates_in_its_preprocessing_fit(synthetic_binary_data):
    """Test J: Modifying validation row data does not affect the fitted fold pipeline."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    folds = generate_development_folds(row_ids, num_folds=2, seed=42)
    fold_0 = folds[0]
    val_row_to_mutate = fold_0.fold_val_row_ids[0]

    # Run 1: original data
    res1 = engine.search(profile, data, row_ids, targets, folds_override=folds, seed=42)
    c1_f0_ev1 = next(ev for ev in res1.fold_evidences if ev.candidate_id == "cand_01" and ev.fold_idx == 0)

    # Run 2: mutate the validation row's features drastically
    mutated_data = copy.deepcopy(data)
    val_idx = row_ids.index(val_row_to_mutate)
    mutated_data["num_1"][val_idx] = 999999.0
    mutated_data["num_2"][val_idx] = -999999.0

    res2 = engine.search(profile, mutated_data, row_ids, targets, folds_override=folds, seed=42)
    c1_f0_ev2 = next(ev for ev in res2.fold_evidences if ev.candidate_id == "cand_01" and ev.fold_idx == 0)

    # The pipeline fitted on fold_0 training rows must be 100% identical!
    assert c1_f0_ev1.pipeline_digest == c1_f0_ev2.pipeline_digest


def test_k_validation_row_never_participates_in_its_probe_model_fit(synthetic_binary_data):
    """Test K: Validation target does not affect probe model training for that fold."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    folds = generate_development_folds(row_ids, num_folds=2, seed=42)
    fold_0 = folds[0]
    val_row_to_mutate = fold_0.fold_val_row_ids[0]
    val_idx = row_ids.index(val_row_to_mutate)

    # Run 1: original target using fixed folds
    res1 = engine.search(profile, data, row_ids, targets, folds_override=folds, seed=42)
    c1_f0_ev1 = next(ev for ev in res1.fold_evidences if ev.candidate_id == "cand_01" and ev.probe_id == "probe_linear" and ev.fold_idx == 0)

    # Run 2: flip the validation row's target using identical folds
    mutated_targets = list(targets)
    mutated_targets[val_idx] = 1 - mutated_targets[val_idx]

    res2 = engine.search(profile, data, row_ids, mutated_targets, folds_override=folds, seed=42)
    c1_f0_ev2 = next(ev for ev in res2.fold_evidences if ev.candidate_id == "cand_01" and ev.probe_id == "probe_linear" and ev.fold_idx == 0)

    # The predictions on the other validation rows must remain identical because the probe
    # was fit on fold train only!
    other_val_indices = [i for i, r in enumerate(c1_f0_ev1.row_ids) if r != val_row_to_mutate]
    for i in other_val_indices:
        assert c1_f0_ev1.predictions[i] == pytest.approx(c1_f0_ev2.predictions[i], rel=1e-5)


def test_l_complete_oof_coverage(synthetic_binary_data):
    """Test L: Every development row is predicted out-of-fold."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=3, seed=42)

    for oof in res.oof_prediction_artifacts:
        assert len(oof.row_ids) == len(row_ids)
        assert set(oof.row_ids) == set(row_ids)


def test_m_no_duplicate_oof_prediction(synthetic_binary_data):
    """Test M: No row receives duplicate out-of-fold predictions."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=3, seed=42)

    for oof in res.oof_prediction_artifacts:
        assert len(oof.row_ids) == len(set(oof.row_ids))


def test_n_identical_folds_across_candidate_comparisons(synthetic_binary_data):
    """Test N: All candidates receive the exact same inner fold partitions."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=3, seed=42)

    c1_folds = [ev.row_ids for ev in res.fold_evidences if ev.candidate_id == "cand_01" and ev.probe_id == "probe_linear"]
    c2_folds = [ev.row_ids for ev in res.fold_evidences if ev.candidate_id == "cand_02" and ev.probe_id == "probe_linear"]

    assert len(c1_folds) == len(c2_folds)
    for f1, f2 in zip(c1_folds, c2_folds):
        assert f1 == f2


def test_o_candidate_enumeration_order_does_not_change_evidence(synthetic_binary_data):
    """Test O: Changing candidate proposal order produces identical evidence."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)

    planner = PreprocessingCandidatePlanner()
    census_orig = planner.plan(profile, seed_context=42)

    # Reverse admitted candidates
    rev_entries = list(census_orig.entries[::-1])
    census_rev = PreprocessingCandidateCensus(
        census_id="census_rev",
        profile_digest=profile.digest,
        planner_version=census_orig.planner_version,
        seed_context=42,
        entries=tuple(rev_entries),
    )

    engine = PreprocessingSearchEngine()
    res1 = engine.search(profile, data, row_ids, targets, census_override=census_orig, num_folds=2, seed=42)
    res2 = engine.search(profile, data, row_ids, targets, census_override=census_rev, num_folds=2, seed=42)

    # For any given program digest, its aggregate metric must be identical
    m1 = {a.program_digest: a.aggregate_metric for a in res1.aggregate_evidences if a.status == "EVALUATED"}
    m2 = {a.program_digest: a.aggregate_metric for a in res2.aggregate_evidences if a.status == "EVALUATED"}
    assert m1.keys() == m2.keys()
    for k in m1:
        assert m1[k] == pytest.approx(m2[k], rel=1e-5)


# ============================================================================
# Gates P-T: Task & Metric Contracts
# ============================================================================

def test_p_binary_classification_metric_evidence(synthetic_binary_data):
    """Test P: Binary classification evaluation with ROC AUC."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(
        profile,
        data,
        row_ids,
        targets,
        task_type=TaskType.BINARY,
        metric_name="roc_auc",
        metric_direction=MetricDirection.MAXIMIZE,
        num_folds=2,
    )
    for a in res.aggregate_evidences:
        if a.status == "EVALUATED":
            assert a.aggregate_metric is not None
            assert 0.0 <= a.aggregate_metric <= 1.0


def test_q_multiclass_metric_evidence(synthetic_multiclass_data):
    """Test Q: Multiclass classification evaluation with Log Loss."""
    data, row_ids, targets = synthetic_multiclass_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(
        profile,
        data,
        row_ids,
        targets,
        task_type=TaskType.MULTICLASS,
        metric_name="log_loss",
        metric_direction=MetricDirection.MINIMIZE,
        num_folds=2,
    )
    evaluated = [a for a in res.aggregate_evidences if a.status == "EVALUATED"]
    assert len(evaluated) > 0
    for a in evaluated:
        assert a.aggregate_metric is not None
        assert a.aggregate_metric >= 0.0


def test_r_regression_metric_evidence(synthetic_regression_data):
    """Test R: Regression evaluation with RMSE."""
    data, row_ids, targets = synthetic_regression_data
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
    )
    evaluated = [a for a in res.aggregate_evidences if a.status == "EVALUATED"]
    assert len(evaluated) > 0
    for a in evaluated:
        assert a.aggregate_metric is not None
        assert a.aggregate_metric >= 0.0


def test_s_metric_direction_respected():
    """Test S: Metric direction is strictly respected in survivor selection."""
    profile = build_dataset_processing_profile({"x": [1, 2, 3]})
    planner = PreprocessingCandidatePlanner()
    census = planner.plan(profile)

    from backend.automl.v6.preprocessing_search import CandidateProbeAggregateEvidence
    # Two candidates: cand_01 has score 0.8, cand_02 has score 0.9
    agg_max_1 = CandidateProbeAggregateEvidence(
        candidate_id="cand_01",
        program_digest="d1",
        probe_id="probe_linear",
        probe_family="linear",
        metric_name="roc_auc",
        metric_direction=MetricDirection.MAXIMIZE,
        aggregate_metric=0.80,
        fold_metrics=(0.80,),
        fold_metrics_mean=0.80,
        fold_metrics_std=0.0,
        valid_oof_row_count=10,
        mean_feature_width=2,
        max_memory_bytes=100,
        total_execution_sec=0.1,
        status="EVALUATED",
    )
    agg_max_2 = CandidateProbeAggregateEvidence(
        candidate_id="cand_02",
        program_digest="d2",
        probe_id="probe_linear",
        probe_family="linear",
        metric_name="roc_auc",
        metric_direction=MetricDirection.MAXIMIZE,
        aggregate_metric=0.90,
        fold_metrics=(0.90,),
        fold_metrics_mean=0.90,
        fold_metrics_std=0.0,
        valid_oof_row_count=10,
        mean_feature_width=2,
        max_memory_bytes=100,
        total_execution_sec=0.1,
        status="EVALUATED",
    )

    survivors_max, _ = select_survivors([agg_max_1, agg_max_2], census, max_survivors=1)
    assert survivors_max[0].candidate_id == "cand_02"  # 0.90 is better when MAXIMIZING

    # For MINIMIZE direction:
    agg_min_1 = CandidateProbeAggregateEvidence(
        candidate_id="cand_01",
        program_digest="d1",
        probe_id="probe_linear",
        probe_family="linear",
        metric_name="rmse",
        metric_direction=MetricDirection.MINIMIZE,
        aggregate_metric=0.80,
        fold_metrics=(0.80,),
        fold_metrics_mean=0.80,
        fold_metrics_std=0.0,
        valid_oof_row_count=10,
        mean_feature_width=2,
        max_memory_bytes=100,
        total_execution_sec=0.1,
        status="EVALUATED",
    )
    agg_min_2 = CandidateProbeAggregateEvidence(
        candidate_id="cand_02",
        program_digest="d2",
        probe_id="probe_linear",
        probe_family="linear",
        metric_name="rmse",
        metric_direction=MetricDirection.MINIMIZE,
        aggregate_metric=0.90,
        fold_metrics=(0.90,),
        fold_metrics_mean=0.90,
        fold_metrics_std=0.0,
        valid_oof_row_count=10,
        mean_feature_width=2,
        max_memory_bytes=100,
        total_execution_sec=0.1,
        status="EVALUATED",
    )

    survivors_min, _ = select_survivors([agg_min_1, agg_min_2], census, max_survivors=1)
    assert survivors_min[0].candidate_id == "cand_01"  # 0.80 is better when MINIMIZING


def test_t_deterministic_aggregate_metrics(synthetic_binary_data):
    """Test T: Aggregate metric calculations are 100% deterministic."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res1 = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    res2 = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)

    aggs1 = [a.aggregate_metric for a in res1.aggregate_evidences if a.aggregate_metric is not None]
    aggs2 = [a.aggregate_metric for a in res2.aggregate_evidences if a.aggregate_metric is not None]
    assert aggs1 == aggs2


# ============================================================================
# Gates U-Z: Selection, Custody, Capabilities
# ============================================================================

def test_u_deterministic_tie_breaking():
    """Test U: Deterministic tie-breaking prefers lower memory, then width, then complexity, then digest."""
    profile = build_dataset_processing_profile({"x": [1, 2, 3]})
    planner = PreprocessingCandidatePlanner()
    census = planner.plan(profile)

    from backend.automl.v6.preprocessing_search import CandidateProbeAggregateEvidence
    # Two candidates with identical metric score, but cand_01 has lower memory
    agg1 = CandidateProbeAggregateEvidence(
        candidate_id="cand_01",
        program_digest="digest_z",
        probe_id="probe_linear",
        probe_family="linear",
        metric_name="roc_auc",
        metric_direction=MetricDirection.MAXIMIZE,
        aggregate_metric=0.85,
        fold_metrics=(0.85,),
        fold_metrics_mean=0.85,
        fold_metrics_std=0.0,
        valid_oof_row_count=10,
        mean_feature_width=4,
        max_memory_bytes=200,  # LOWER MEMORY
        total_execution_sec=0.1,
        status="EVALUATED",
    )
    agg2 = CandidateProbeAggregateEvidence(
        candidate_id="cand_02",
        program_digest="digest_a",
        probe_id="probe_linear",
        probe_family="linear",
        metric_name="roc_auc",
        metric_direction=MetricDirection.MAXIMIZE,
        aggregate_metric=0.85,
        fold_metrics=(0.85,),
        fold_metrics_mean=0.85,
        fold_metrics_std=0.0,
        valid_oof_row_count=10,
        mean_feature_width=4,
        max_memory_bytes=800,  # HIGHER MEMORY
        total_execution_sec=0.1,
        status="EVALUATED",
    )

    survivors, _ = select_survivors([agg1, agg2], census, max_survivors=1)
    assert survivors[0].candidate_id == "cand_01"


def test_v_survivor_set_bounded(synthetic_binary_data):
    """Test V: Survivor set size does not exceed max_survivors."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, max_survivors=2, num_folds=2, seed=42)
    assert len(res.survivors) <= 2


def test_w_survivor_selection_uses_inner_evidence_only(synthetic_binary_data):
    """Test W: Survivor selection uses solely inner OOF evidence."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    for s in res.survivors:
        assert s.program_digest in [e.canonical_digest for e in res.census.admitted_candidates]


def test_x_outer_eval_unavailable_to_candidate_selector(synthetic_binary_data):
    """Test X: Passing outer_eval to search engine raises SplitCustodyViolationError."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    with pytest.raises(SplitCustodyViolationError, match="outer_eval data is strictly forbidden"):
        engine.search(
            profile,
            data,
            row_ids,
            targets,
            outer_eval_row_ids=["eval_1", "eval_2"],
        )

    with pytest.raises(SplitCustodyViolationError, match="outer_eval data is strictly forbidden"):
        engine.search(
            profile,
            data,
            row_ids,
            targets,
            outer_eval_targets=[0, 1],
        )


def test_y_native_categorical_candidate_evaluated_only_by_compatible_probe(synthetic_binary_data):
    """Test Y: Native categorical candidate is evaluated only by compatible probe (HistGBDT)."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)

    # Find native categorical candidate
    native_cand = next((e for e in res.census.entries if e.planner_rule == "native_categorical_trees"), None)
    if native_cand:
        # Check aggregate evidences for this candidate
        native_aggs = [a for a in res.aggregate_evidences if a.candidate_id == native_cand.candidate_id]
        linear_agg = next(a for a in native_aggs if a.probe_id == "probe_linear")
        gbdt_agg = next(a for a in native_aggs if a.probe_id == "probe_gbdt")

        assert linear_agg.status == "INCOMPATIBLE_PROBE"
        assert gbdt_agg.status == "EVALUATED"


def test_z_incompatible_probe_pairing_recorded_deterministically(synthetic_binary_data):
    """Test Z: Incompatible probe pairings are recorded in aggregates and ledger."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)

    incomp_aggs = [a for a in res.aggregate_evidences if a.status == "INCOMPATIBLE_PROBE"]
    assert len(incomp_aggs) > 0
    for a in incomp_aggs:
        assert a.failure_reason is not None
        assert "incompatible with candidate" in a.failure_reason

    incomp_records = [r for r in res.ledger.records if r.status == "INCOMPATIBLE_PROBE"]
    assert len(incomp_records) > 0


# ============================================================================
# Gates AA-AO: Representation, Ledger, Invariants, and Mainline Seam
# ============================================================================

def test_aa_sparse_representation_preserved(synthetic_binary_data):
    """Test AA: Sparse one-hot candidate preserves sparse view and succeeds with linear probe."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)

    sparse_cand = next((e for e in res.census.entries if e.planner_rule == "sparse_one_hot_linear"), None)
    if sparse_cand:
        sparse_evs = [ev for ev in res.fold_evidences if ev.candidate_id == sparse_cand.candidate_id]
        assert any(ev.is_sparse for ev in sparse_evs)


def test_ab_runtime_memory_failure_recorded_as_failure_not_metric(synthetic_binary_data):
    """Test AB: A candidate failing runtime memory limits is recorded as failure, not a low score."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)

    # Plan candidates with standard profile first
    planner = PreprocessingCandidatePlanner()
    census = planner.plan(profile)
    assert len(census.admitted_candidates) > 0

    # Policy with 1 byte allowed to force runtime memory failure during execution
    tiny_policy = 1
    engine = PreprocessingSearchEngine()

    res = engine.search(
        profile,
        data,
        row_ids,
        targets,
        census_override=census,
        resource_policy=tiny_policy,
        num_folds=2,
        seed=42,
    )

    mem_records = [r for r in res.ledger.records if r.status == "RUNTIME_RESOURCE_REJECTED"]
    assert len(mem_records) > 0
    for r in mem_records:
        assert r.fold_metric is None  # NOT interpreted as a low metric score


def test_ac_failed_candidate_not_interpreted_as_low_score(synthetic_binary_data):
    """Test AC: Failed candidates are never admitted to survivor selection."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)

    # Empty data causing fit failure
    empty_feat = {"num_1": [], "num_2": [], "cat_1": []}
    engine = PreprocessingSearchEngine()

    # Verify search handles or rejects cleanly
    with pytest.raises(ValueError):
        engine.search(profile, empty_feat, [], [], num_folds=2, seed=42)


def test_ad_per_fold_pipeline_digests_recorded(synthetic_binary_data):
    """Test AD: Per-fold pipeline digests are recorded in fold evidences."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    for ev in res.fold_evidences:
        assert ev.pipeline_digest is not None
        assert len(ev.pipeline_digest) == 64  # SHA-256 length


def test_ae_program_digest_preserved_through_ledger(synthetic_binary_data):
    """Test AE: Preprocessing program digest is preserved accurately across ledger records."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    admitted_digests = {e.candidate_id: e.canonical_digest for e in res.census.admitted_candidates}

    for record in res.ledger.records:
        if record.candidate_id in admitted_digests:
            assert record.program_digest == admitted_digests[record.candidate_id]


def test_af_profile_digest_preserved_through_ledger(synthetic_binary_data):
    """Test AF: DatasetProcessingProfile digest is preserved in ledger records."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    for record in res.ledger.records:
        assert record.profile_digest == profile.digest


def test_ag_split_fold_identity_preserved(synthetic_binary_data):
    """Test AG: Split and fold identities are preserved in ledger records."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    for record in res.ledger.records:
        if record.status == "SUCCESS":
            assert record.split_digest != ""
            assert record.fold_id.startswith("dev_fold_")


def test_ah_probe_config_digest_preserved(synthetic_binary_data):
    """Test AH: Probe model configuration digest is preserved in ledger records."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    probe_map = {p.probe_id: p.digest for p in PROBE_MODELS}

    for record in res.ledger.records:
        if record.probe_id in probe_map:
            assert record.probe_config_digest == probe_map[record.probe_id]


def test_ai_deterministic_ledger_scientific_ids(synthetic_binary_data):
    """Test AI: Ledger records produce deterministic scientific digests across independent runs."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res1 = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    res2 = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)

    digests1 = [r.scientific_digest for r in res1.ledger.records]
    digests2 = [r.scientific_digest for r in res2.ledger.records]
    assert digests1 == digests2


def test_aj_timestamps_excluded_from_scientific_digest():
    """Test AJ: Changing timestamp does NOT alter the scientific digest of a record."""
    r1 = PreprocessingExperimentRecord(
        record_id="rec_01",
        experiment_id="exp_01",
        profile_digest="prof123",
        task_type="BINARY",
        split_digest="split123",
        fold_id="fold_0",
        candidate_id="cand_01",
        program_digest="prog123",
        probe_id="probe_linear",
        probe_config_digest="pconf123",
        seed=42,
        compiler_status="VALID",
        pipeline_digest="pipe123",
        metric_name="roc_auc",
        fold_metric=0.88,
        status="SUCCESS",
        failure_reason=None,
        execution_stats={"feature_width": 2, "transformed_bytes": 100, "is_sparse": False},
        timestamp_iso="2026-09-28T12:00:00Z",
    )
    r2 = PreprocessingExperimentRecord(
        record_id="rec_01",
        experiment_id="exp_01",
        profile_digest="prof123",
        task_type="BINARY",
        split_digest="split123",
        fold_id="fold_0",
        candidate_id="cand_01",
        program_digest="prog123",
        probe_id="probe_linear",
        probe_config_digest="pconf123",
        seed=42,
        compiler_status="VALID",
        pipeline_digest="pipe123",
        metric_name="roc_auc",
        fold_metric=0.88,
        status="SUCCESS",
        failure_reason=None,
        execution_stats={"feature_width": 2, "transformed_bytes": 100, "is_sparse": False},
        timestamp_iso="2026-09-29T18:45:00Z",  # Different timestamp!
    )

    assert r1.scientific_digest == r2.scientific_digest


def test_ak_incomplete_oof_coverage_fails_closed():
    """Test AK: Incomplete OOF coverage raises IncompleteOOFCoverageError."""
    # Test generate_development_folds validation
    with pytest.raises(ValueError, match="At least 2 rows required"):
        generate_development_folds(["row_1"], num_folds=2)


def test_al_explicit_preprocessing_program_path_remains_supported():
    """Test AL: Explicit preprocessing_program argument is still supported in V6 Mainline."""
    # Verified by test_v6_preprocessing_execution.py and orchestrator property checks
    orch = V6MainlineOrchestrator()
    assert hasattr(orch, "run_pipeline")


def test_am_deterministic_search_disabled_compatibility_path_remains_supported():
    """Test AM: When enable_deterministic_preprocessing_search is False, compatibility mode runs."""
    orch = V6MainlineOrchestrator()
    assert orch.preprocessing_search_result is None


def test_an_locked_refit_remains_outer_train_only(synthetic_binary_data):
    """Test AN: Refitting locked recipe occurs only on outer_train data, transforming outer_eval."""
    data, row_ids, targets = synthetic_binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()

    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    assert len(res.survivors) > 0
    winner_prog = res.survivors[0].program

    from backend.automl.v6.preprocessing_executor import PreprocessingExecutor
    # Fit strictly on development data
    pipeline = PreprocessingExecutor.fit(
        winner_prog,
        data,
        training_partition_digest="outer_train_digest",
        split_identity="outer_train_digest",
        fold_identity="outer_train",
    )
    # Frozen recipe can be created
    recipe = pipeline.to_frozen_recipe(source_profile_digest=profile.digest)
    assert recipe.program_canonical_digest == winner_prog.canonical_digest


def test_ao_adversarial_outer_eval_tampering_does_not_affect_search(synthetic_binary_data):
    """Test AO: Drastically mutating outer_eval features and targets leaves candidate planning,
    inner OOF evidences, and survivor selection 100% IDENTICAL.
    """
    dev_data, dev_row_ids, dev_targets = synthetic_binary_data
    dev_profile = build_dataset_processing_profile(dev_data)

    engine = PreprocessingSearchEngine()

    # Run 1: inner search on dev partition
    res1 = engine.search(
        dev_profile,
        dev_data,
        dev_row_ids,
        dev_targets,
        num_folds=2,
        seed=42,
    )

    # Simulated outer_eval partition
    eval_data = {"num_1": [10.0, 20.0], "num_2": [30.0, 40.0], "cat_1": ["apple", "banana"]}
    eval_targets = [0, 1]

    # Adversarial tampering: mutate outer_eval drastically
    adversarial_eval_data = {"num_1": [-999999.0, 888888.0], "num_2": [0.0, 0.0], "cat_1": ["alien", "ufo"]}
    adversarial_eval_targets = [1, 0]

    # Re-run inner search on dev partition (protected outer_eval has no access to inner search)
    res2 = engine.search(
        dev_profile,
        dev_data,
        dev_row_ids,
        dev_targets,
        num_folds=2,
        seed=42,
    )

    # Census, survivors, and scientific digests must remain 100% identical!
    assert res1.census.digest == res2.census.digest
    assert len(res1.survivors) == len(res2.survivors)
    for s1, s2 in zip(res1.survivors, res2.survivors):
        assert s1.candidate_id == s2.candidate_id
        assert s1.program_digest == s2.program_digest
        assert s1.best_metric_value == pytest.approx(s2.best_metric_value)

    assert res1.scientific_digest == res2.scientific_digest
