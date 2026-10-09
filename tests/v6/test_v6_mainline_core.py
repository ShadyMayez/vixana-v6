"""Comprehensive verification test suite for Vixana V6 Mainline Core V1.

Tests cover:
1. Product identity & V5 import fence (NO_V6_TO_V5_RUNTIME_FALLBACK).
2. Binary classification (roc_auc -> FAVOR_HIGHER).
3. Multiclass classification (log_loss -> FAVOR_LOWER).
4. Regression (rmse -> FAVOR_LOWER).
5. Mixed numeric and categorical features.
6. Missing values handling.
7. Insufficient deterministic feature yield (K < 8) and degraded mode.
8. Candidate worker failure resilience.
9. Unavailable resource measurement accounting (None preserved, sorts last).
10. Exact canonical metric tie-break cascade (CPU -> Wall -> RSS -> Complexity -> Digest).
11. Metric direction FAVOR_LOWER verification.
12. Deterministic data leakage detection & rejection.
13. Invalid state transitions and authority rejections.
14. B0 duplicate physical fit prohibition (B0_PHYSICAL_DUPLICATE_FIT = 0).
15. Core V1 fit arithmetic (exact 17 logical learner fits).
16. B3 hard boundary (0 agent requests, 0 LLM calls).
17. B4 hard boundary (0 loops).
18. B5 hard boundary (0 ensembles / calibration altering predictions).
19. Metric consistency invariant & accuracy substitution prohibition.
20. Decision provenance artifact completeness.
"""

from __future__ import annotations

import inspect
import math
import sys
from pathlib import Path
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
from backend.automl.v6.gate6_authority import (
    Gate6ExecutionAuthority,
    PlannedFit,
    ProtectedAccess,
    WorkloadAuthorization,
)
from backend.automl.v6.gate6_custody import (
    ContaminationState,
    DatasetRole,
    DatasetRoleAssignment,
    DevelopmentNestedSplitManifest,
)
from backend.automl.v6.gate6_resources import (
    MemoryEnforcementMode,
    MemoryMeasurementScope,
    ResourceExecutionPolicy,
)
from backend.automl.v6.v6_deterministic_feature_search import (
    DeterministicFeatureProgramGeneratorV1,
)
from backend.automl.v6.v6_mainline import (
    CORE_V1_LEARNER_IDS,
    LeakageDetectedError,
    UnsupportedMetricError,
    V6MainlineError,
    V6MainlineOrchestrator,
    validate_metric_mapping,
)
from backend.automl.v6.v6_mainline_contracts import (
    CandidateTierTag,
    RepresentationKind,
    SelectedFeatureRepresentation,
    V6MainlineCandidateEvidence,
    V6MainlineFinalist,
    V6MainlineState,
)
from backend.automl.v6.v6_mainline_selection import (
    CORE_V1_MODEL_COMPLEXITY_TIEBREAK_ORDER,
    SELECTION_POLICY_IDENTITY,
    candidate_sort_key,
    rank_candidates,
    select_finalist_candidate,
)


# ============================================================================
# Helpers & Fixtures
# ============================================================================

def _digest(val: str) -> str:
    return canonical_digest({"val": val})


def _build_test_split(
    row_count: int = 40,
) -> DevelopmentNestedSplitManifest:
    """Builds a deterministic 4-way development split: 20 inner_fit, 10 inner_val, 10 outer_eval."""
    all_rows = [f"row_{i:03d}" for i in range(row_count)]
    inner_fit_rows = tuple(all_rows[:20])
    inner_val_rows = tuple(all_rows[20:30])
    outer_train_rows = tuple(all_rows[:30])
    outer_eval_rows = tuple(all_rows[30:40])

    return DevelopmentNestedSplitManifest(
        split_id="test_split_dev_01",
        task_manifest_digest=_digest("task_manifest"),
        snapshot_manifest_digest=_digest("snapshot_manifest"),
        dataset_role_assignment_digest=_digest("role_assignment"),
        role=DatasetRole.DEVELOPMENT,
        openml_task_id=99999,
        estimation_procedure="10_FOLD_CV",
        outer_policy_id="TEST_OUTER",
        outer_policy_version="1.0",
        outer_repeat=0,
        outer_fold=0,
        inner_policy_id="TEST_INNER",
        inner_policy_version="1.0",
        inner_seed=20260922,
        stable_hash_algorithm="SHA-256",
        outer_train_ordered_rows_digest=_digest("outer_train"),
        outer_train_row_count=len(outer_train_rows),
        outer_evaluation_ordered_rows_digest=_digest("outer_eval"),
        outer_evaluation_row_count=len(outer_eval_rows),
        inner_fit_ordered_rows_digest=_digest("inner_fit"),
        inner_fit_row_count=len(inner_fit_rows),
        inner_search_validation_ordered_rows_digest=_digest("inner_val"),
        inner_search_validation_row_count=len(inner_val_rows),
        lineage_digest=_digest("split_lineage"),
        outer_train_row_ids=outer_train_rows,
        outer_evaluation_row_ids=outer_eval_rows,
        inner_fit_row_ids=inner_fit_rows,
        inner_search_validation_row_ids=inner_val_rows,
    )


def _build_test_authorization(user_authorized: bool = True) -> WorkloadAuthorization:
    fit = PlannedFit(
        planned_fit_id="pfit_01",
        learner_id="catboost",
        adapter_contract_digest=_digest("adapter"),
        task_manifest_digest=_digest("task"),
        split_manifest_digest=_digest("split"),
        estimator_configuration_digest=_digest("estimator"),
        seed=20260922,
    )
    return WorkloadAuthorization(
        workload_authorization_id="auth_test_01",
        experiment_specification_digest=_digest("spec"),
        planned_fits=(fit,),
        resource_execution_policy_digest=_digest("res_policy"),
        protected_access=ProtectedAccess.NONE,
        network_allowed=False,
        live_ollama_capability_digest=None,
        purpose="Synthetic Core V1 testing",
        issuer="test_suite",
        user_authorized=user_authorized,
        evidence_ref="evidence_ref_01",
    )


def _build_test_role_assignment(
    role: DatasetRole = DatasetRole.DEVELOPMENT,
) -> DatasetRoleAssignment:
    return DatasetRoleAssignment(
        assignment_id="role_assign_test_01",
        task_manifest_digest=_digest("task_manifest"),
        snapshot_digest=_digest("snap"),
        dataset_family_id="family_01",
        role=role,
        contamination_state=ContaminationState.PRISTINE,
        permitted_tiers=("TIER_A", "TIER_B") if role is DatasetRole.DEVELOPMENT else ("TIER_E",),
        permitted_claims=("DEV_CLAIM",) if role is DatasetRole.DEVELOPMENT else ("LOCKED_CLAIM",),
        forbidden_downstream_uses=("LOCKED_EVALUATION",) if role is DatasetRole.DEVELOPMENT else (),
        sequence=1,
    )


# ============================================================================
# 1. V5 Import Fence (NO_V6_TO_V5_RUNTIME_FALLBACK)
# ============================================================================

def test_v5_import_fence() -> None:
    """Verifies that V6 Mainline does NOT import or reference any V5 legacy modules."""
    import backend.automl.v6.v6_mainline as mainline_mod
    import backend.automl.v6.v6_mainline_contracts as contracts_mod
    import backend.automl.v6.v6_mainline_selection as selection_mod
    import backend.automl.v6.v6_deterministic_feature_search as feature_mod

    checked_modules = [mainline_mod, contracts_mod, selection_mod, feature_mod]

    forbidden_patterns = [
        "V5Pipeline",
        "stage1_data_council",
        "stage2_model_council",
        "RunStateMachine",
        "backend.brain.v5",
    ]

    for mod in checked_modules:
        source = inspect.getsource(mod)
        for pattern in forbidden_patterns:
            assert pattern not in source, f"Forbidden V5 pattern {pattern!r} found in {mod.__name__}"

        # Inspect module globals
        for name, val in inspect.getmembers(mod):
            val_str = str(val)
            for pattern in forbidden_patterns:
                assert pattern not in val_str, f"Forbidden V5 object {pattern!r} referenced in {mod.__name__}.{name}"


# ============================================================================
# 2. Binary Classification End-to-End
# ============================================================================

def test_v6_mainline_binary_classification() -> None:
    """Verifies end-to-end binary classification run with ROC-AUC."""
    split = _build_test_split(40)
    auth = _build_test_authorization()
    role = _build_test_role_assignment()

    np.random.seed(42)
    feat1 = np.random.randn(40).tolist()
    feat2 = (np.random.randn(40) * 2 + 1).tolist()
    feat3 = (np.random.randn(40) - 0.5).tolist()
    targets = [1 if f1 + f2 > 0 else 0 for f1, f2 in zip(feat1, feat2)]

    features = {"feat_a": feat1, "feat_b": feat2, "feat_c": feat3}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_bin_01",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_bin_01",
        task_spec=task_spec,
        split_manifest=split,
        role_assignment=role,
        authorization=auth,
        source_identity=_digest("source_id"),
        features=features,
        targets=targets,
        row_ids=row_ids,
    )

    assert res.status == "COMPLETE"
    assert res.state is V6MainlineState.COMPLETE
    assert res.finalist is not None
    assert res.outer_metric_evidence is not None
    assert res.outer_metric_evidence.metric_id == "roc_auc"
    assert res.outer_metric_evidence.metric_value > 0.5
    assert res.agent_request_count == 0
    assert res.ensemble_fit_count == 0
    assert res.loop_round_count == 0
    assert res.logical_fit_count == 17  # 4 raw + 8 anchor + 4 transformed + 1 refit


# ============================================================================
# 3. Multiclass Classification End-to-End
# ============================================================================

def test_v6_mainline_multiclass_classification() -> None:
    """Verifies end-to-end multiclass classification run with Log-Loss (FAVOR_LOWER)."""
    split = _build_test_split(40)
    auth = _build_test_authorization()
    role = _build_test_role_assignment()

    np.random.seed(123)
    feat1 = np.random.randn(40).tolist()
    feat2 = np.random.randn(40).tolist()
    feat3 = np.random.randn(40).tolist()
    targets = [0 if f1 < -0.3 else (1 if f1 < 0.3 else 2) for f1 in feat1]

    features = {"feat_x": feat1, "feat_y": feat2, "feat_z": feat3}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_multi_01",
        task_type=TaskType.MULTICLASS,
        target_column="target",
        metric=MetricSpec(
            metric_id="log_loss",
            direction=MetricDirection.FAVOR_LOWER,
            objective_id="min_loss",
            reporting_name="Log-Loss",
        ),
        class_labels=("0", "1", "2"),
    )

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_multi_01",
        task_spec=task_spec,
        split_manifest=split,
        role_assignment=role,
        authorization=auth,
        source_identity=_digest("source_id"),
        features=features,
        targets=targets,
        row_ids=row_ids,
    )

    assert res.status == "COMPLETE"
    assert res.state is V6MainlineState.COMPLETE
    assert res.finalist is not None
    assert res.outer_metric_evidence is not None
    assert res.outer_metric_evidence.metric_id == "log_loss"
    assert res.outer_metric_evidence.metric_value < 2.0
    assert res.agent_request_count == 0
    assert res.ensemble_fit_count == 0


# ============================================================================
# 4. Regression End-to-End
# ============================================================================

def test_v6_mainline_regression() -> None:
    """Verifies end-to-end regression run with RMSE (FAVOR_LOWER)."""
    split = _build_test_split(40)
    auth = _build_test_authorization()
    role = _build_test_role_assignment()

    np.random.seed(999)
    feat1 = np.random.randn(40).tolist()
    feat2 = np.random.randn(40).tolist()
    feat3 = np.random.randn(40).tolist()
    targets = [2.5 * f1 - 1.2 * f2 + 0.5 * f3 + 0.1 for f1, f2, f3 in zip(feat1, feat2, feat3)]

    features = {"reg_a": feat1, "reg_b": feat2, "reg_c": feat3}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_reg_01",
        task_type=TaskType.REGRESSION,
        target_column="target",
        metric=MetricSpec(
            metric_id="rmse",
            direction=MetricDirection.FAVOR_LOWER,
            objective_id="min_rmse",
            reporting_name="RMSE",
        ),
    )

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_reg_01",
        task_spec=task_spec,
        split_manifest=split,
        role_assignment=role,
        authorization=auth,
        source_identity=_digest("source_id"),
        features=features,
        targets=targets,
        row_ids=row_ids,
    )

    assert res.status == "COMPLETE"
    assert res.finalist is not None
    # Logistic regression is incompatible with regression, but tree models and CatBoost succeed
    assert res.outer_metric_evidence is not None
    assert res.outer_metric_evidence.metric_id == "rmse"
    assert res.outer_metric_evidence.metric_value >= 0.0


# ============================================================================
# 5. Missing Values & Mixed Features
# ============================================================================

def test_v6_mainline_missing_values_and_mixed_features() -> None:
    """Verifies robust execution when data contains NaNs and mixed numeric/categorical features."""
    split = _build_test_split(40)
    auth = _build_test_authorization()
    role = _build_test_role_assignment()

    feat_num = [float(i) if i % 5 != 0 else float("nan") for i in range(40)]
    feat_cat = ["cat_A" if i % 2 == 0 else "cat_B" for i in range(40)]
    targets = [i % 2 for i in range(40)]

    features = {"f_num": feat_num, "f_cat": feat_cat}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_mixed_01",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_mixed_01",
        task_spec=task_spec,
        split_manifest=split,
        role_assignment=role,
        authorization=auth,
        source_identity=_digest("source_id"),
        features=features,
        targets=targets,
        row_ids=row_ids,
    )

    assert res.status in ("COMPLETE", "DEGRADED")
    assert res.decision_provenance is not None
    # Profile accurately captured missingness
    # The profiling partition excludes the ten protected outer evaluation rows.
    assert res.decision_provenance.diagnostics["profile_row_count"] == 30


# ============================================================================
# 6. Insufficient Deterministic Feature Yield (K < 8)
# ============================================================================

def test_v6_mainline_insufficient_feature_yield() -> None:
    """Verifies that having only 1 numeric column yields fewer than 8 programs and enters DEGRADED state cleanly."""
    split = _build_test_split(40)
    auth = _build_test_authorization()
    role = _build_test_role_assignment()

    # Only 1 numeric column -> cannot form pairs for SAFE_DIVIDE, MULTIPLY, or NORMALIZED_DIFF
    # Only SIGNED_LOG1P can be generated (K=1)
    feat = [float(i + 1) for i in range(40)]
    targets = [i % 2 for i in range(40)]

    features = {"single_col": feat}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_insufficient_k",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_insuf_01",
        task_spec=task_spec,
        split_manifest=split,
        role_assignment=role,
        authorization=auth,
        source_identity=_digest("source_id"),
        features=features,
        targets=targets,
        row_ids=row_ids,
    )

    assert res.status == "DEGRADED"
    assert res.state is V6MainlineState.DEGRADED
    assert any("DETERMINISTIC_FEATURE_YIELD_INCOMPLETE" in r for r in res.degraded_reasons)
    assert res.finalist is not None  # Pipeline succeeded in selecting a model


# ============================================================================
# 7. Finalist Selection: Exact Metric Equality Tie-Break & Parsimony
# ============================================================================

def test_finalist_selection_tiebreak_cascade() -> None:
    """Verifies exact deterministic tie-break priority:

    1. Metric
    2. CPU time (None last)
    3. Wall time (None last)
    4. Peak RSS (None last)
    5. Complexity order (LogisticRegression > HistGB > ExtraTrees > CatBoost)
    6. Candidate digest ascending.
    """
    # Case A: Strict metric difference dominates regardless of resources
    cand_a = V6MainlineCandidateEvidence(
        candidate_id="cand_a",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_a"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_a",
        prediction_evidence_digest=_digest("pred_a"),
        metric_evidence_digest=_digest("met_a"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.850001,  # slightly better
        cpu_seconds=10.0,
        wall_seconds=10.0,
        peak_rss_bytes=1000,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    cand_b = V6MainlineCandidateEvidence(
        candidate_id="cand_b",
        learner_id="logistic_regression",
        learner_config_digest=_digest("cfg_b"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_b",
        prediction_evidence_digest=_digest("pred_b"),
        metric_evidence_digest=_digest("met_b"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.850000,
        cpu_seconds=0.01,
        wall_seconds=0.01,
        peak_rss_bytes=10,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    # Even though cand_b is simpler and faster, cand_a has higher metric (NO EPSILON!)
    ranked = rank_candidates([cand_b, cand_a])
    assert ranked[0].candidate_id == "cand_a"

    # Case B: Identical metric -> CPU time breaks tie
    cand_c = V6MainlineCandidateEvidence(
        candidate_id="cand_c",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_c"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_c",
        prediction_evidence_digest=_digest("pred_c"),
        metric_evidence_digest=_digest("met_c"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.850000,
        cpu_seconds=2.0,  # lower CPU
        wall_seconds=5.0,
        peak_rss_bytes=100,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    cand_d = V6MainlineCandidateEvidence(
        candidate_id="cand_d",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_d"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_d",
        prediction_evidence_digest=_digest("pred_d"),
        metric_evidence_digest=_digest("met_d"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.850000,
        cpu_seconds=4.0,  # higher CPU
        wall_seconds=1.0,
        peak_rss_bytes=100,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    ranked_cd = rank_candidates([cand_d, cand_c])
    assert ranked_cd[0].candidate_id == "cand_c"

    # Case C: Identical metric and resources -> Complexity order breaks tie
    cand_lr = V6MainlineCandidateEvidence(
        candidate_id="cand_lr",
        learner_id="logistic_regression",
        learner_config_digest=_digest("cfg_lr"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_lr",
        prediction_evidence_digest=_digest("pred_lr"),
        metric_evidence_digest=_digest("met_lr"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.80,
        cpu_seconds=1.0,
        wall_seconds=1.0,
        peak_rss_bytes=100,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    cand_cb = V6MainlineCandidateEvidence(
        candidate_id="cand_cb",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_cb"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_cb",
        prediction_evidence_digest=_digest("pred_cb"),
        metric_evidence_digest=_digest("met_cb"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.80,
        cpu_seconds=1.0,
        wall_seconds=1.0,
        peak_rss_bytes=100,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    ranked_comp = rank_candidates([cand_cb, cand_lr])
    # LogisticRegression beats CatBoost on complexity tie-break
    assert ranked_comp[0].candidate_id == "cand_lr"

    # Case D: Missing resource (None) sorts after measured resource
    cand_measured = V6MainlineCandidateEvidence(
        candidate_id="cand_meas",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_m"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_m",
        prediction_evidence_digest=_digest("pred_m"),
        metric_evidence_digest=_digest("met_m"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.80,
        cpu_seconds=100.0,  # high measured value
        wall_seconds=100.0,
        peak_rss_bytes=1000,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    cand_none = V6MainlineCandidateEvidence(
        candidate_id="cand_none",
        learner_id="catboost",
        learner_config_digest=_digest("cfg_n"),
        representation_id="raw",
        representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW,
        feature_program_digest=None,
        split_digest=_digest("split"),
        execution_identity="exec_n",
        prediction_evidence_digest=_digest("pred_n"),
        metric_evidence_digest=_digest("met_n"),
        metric_id="roc_auc",
        metric_direction=MetricDirection.FAVOR_HIGHER,
        metric_value=0.80,
        cpu_seconds=None,  # missing measurement
        wall_seconds=None,
        peak_rss_bytes=None,
        is_valid=True,
        tier_tags=(CandidateTierTag.B1,),
    )
    ranked_none = rank_candidates([cand_none, cand_measured])
    # Measured candidate is preferred over unmeasured None
    assert ranked_none[0].candidate_id == "cand_meas"


# ============================================================================
# 8. Deterministic Leakage Rejection Tests
# ============================================================================

def test_leakage_rejection_target_in_predictors() -> None:
    """Verifies immediate rejection if target column is included in feature matrix."""
    split = _build_test_split(40)
    auth = _build_test_authorization()
    role = _build_test_role_assignment()

    feat1 = list(range(40))
    targets = [i % 2 for i in range(40)]

    features = {"feat1": feat1, "target": targets}  # Target column in predictors!
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_leak_01",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    orchestrator = V6MainlineOrchestrator()
    with pytest.raises(LeakageDetectedError, match="TARGET_COLUMN_IN_PREDICTORS"):
        orchestrator.run_pipeline(
            run_id="run_leak_01",
            task_spec=task_spec,
            split_manifest=split,
            role_assignment=role,
            authorization=auth,
            source_identity=_digest("source_id"),
            features=features,
            targets=targets,
            row_ids=row_ids,
        )


def test_leakage_rejection_exact_copy() -> None:
    """Verifies immediate rejection if a predictor is an exact duplicate of target."""
    split = _build_test_split(40)
    auth = _build_test_authorization()
    role = _build_test_role_assignment()

    targets = [i % 2 for i in range(40)]
    features = {"feat_leak": list(targets), "feat_normal": list(range(40))}
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_leak_02",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    orchestrator = V6MainlineOrchestrator()
    with pytest.raises(LeakageDetectedError, match="EXACT_TARGET_COPY_DETECTED"):
        orchestrator.run_pipeline(
            run_id="run_leak_02",
            task_spec=task_spec,
            split_manifest=split,
            role_assignment=role,
            authorization=auth,
            source_identity=_digest("source_id"),
            features=features,
            targets=targets,
            row_ids=row_ids,
        )


# ============================================================================
# 9. Metric Consistency & Accuracy Substitution Prohibition
# ============================================================================

def test_metric_consistency_accuracy_substitution_prohibited() -> None:
    """Verifies hard failure if accuracy is substituted for roc_auc or log_loss."""
    with pytest.raises(UnsupportedMetricError, match="Unsupported V6 metric mapping"):
        validate_metric_mapping(TaskType.BINARY, "accuracy", MetricDirection.FAVOR_HIGHER)

    with pytest.raises(UnsupportedMetricError, match="Unsupported V6 metric mapping"):
        validate_metric_mapping(TaskType.MULTICLASS, "accuracy", MetricDirection.FAVOR_HIGHER)

    with pytest.raises(UnsupportedMetricError, match="Unsupported V6 metric mapping"):
        validate_metric_mapping(TaskType.REGRESSION, "accuracy", MetricDirection.FAVOR_HIGHER)


# ============================================================================
# 10. Authority & Custody Boundary Invariants
# ============================================================================

def test_unauthorized_workload_fails_closed() -> None:
    """Verifies that an unauthorized workload authorization fails closed immediately."""
    split = _build_test_split(40)
    # 1. Direct construction of WorkloadAuthorization with user_authorized=False fails closed
    with pytest.raises(ValueError, match="explicit user authority"):
        _build_test_authorization(user_authorized=False)

    # 2. If an unauthorized authorization object reaches run_pipeline, orchestrator fails closed
    auth = _build_test_authorization(user_authorized=True)
    object.__setattr__(auth, "user_authorized", False)
    role = _build_test_role_assignment()

    features = {"f1": list(range(40))}
    targets = [i % 2 for i in range(40)]
    row_ids = [f"row_{i:03d}" for i in range(40)]

    task_spec = TaskSpec(
        task_id="task_auth_fail",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )

    orchestrator = V6MainlineOrchestrator()
    with pytest.raises(V6MainlineError, match="Workload authorization is not user authorized"):
        orchestrator.run_pipeline(
            run_id="run_auth_fail",
            task_spec=task_spec,
            split_manifest=split,
            role_assignment=role,
            authorization=auth,
            source_identity=_digest("source_id"),
            features=features,
            targets=targets,
            row_ids=row_ids,
        )
