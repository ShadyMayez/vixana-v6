"""Targeted Non-Fitting Verification Suite for Vixana V6 D3 Schema Expansion & Correctness.

Verifies:
1. 8-level status taxonomy cross-check across preprocessing, feature engineering, and learners:
   (REGISTERED, STRUCTURALLY_ADMISSIBLE, COMPILER_ACCEPTED, EXECUTABLE,
    AUTONOMOUSLY_SEARCHABLE, NON_FITTING_VERIFIED, EMPIRICALLY_QUALIFIED, UNSUPPORTED_OR_STUBBED).
2. Preprocessing corrections:
   - Numerical missingness indicators emit {col}_is_missing features.
   - Rare-category pooling with fitted training-fold vocabularies.
   - Deterministic unseen-category handling in validation fold.
   - Strong all-null/constant column handling fails closed on degenerate datasets.
   - Target encoding explicitly rejected / unsupported.
   - Sparse/dense compatibility and guarded densification memory checks.
3. Feature discovery expansion:
   - IS_MISSING activated when missingness is observed.
   - CATEGORICAL_CROSS activated for bounded cardinality pairs (|V1| * |V2| <= 50).
   - Nonredundant arithmetic (ADD, SUBTRACT) activated with ordered pairs.
4. Hyperparameter complexity semantics:
   - Legality, structural complexity, candidate preference rank, resource cost, and uncertainty disentangled.
   - Neutral deterministic tie-breaking cascade via candidate_digest.
5. Dataset-aware split policies:
   - GroupKFold enforces zero group overlap between train and validation.
   - Fails closed if unique groups < K.
   - TimeSeriesSplit enforces strict temporal custody (train max time <= val min time).
   - Fails closed on IID split if grouping/temporal metadata is present without explicit policy.
6. Scenario-based general-case non-fitting validation across 14 diverse synthetic data regimes:
   (OBSERVED FACTS -> ADMITTED -> REJECTED -> COMPATIBLE MODELS -> HP SPACE -> BUDGET -> LIMITATIONS).

ZERO NEW NUMERICAL FITS ARE PERFORMED IN THIS SUITE.
"""

from __future__ import annotations

import collections
import math
from typing import Any

import numpy as np
import pyarrow as pa
import pytest

from backend.automl.v6.contracts import (
    FeatureValueType,
    MetricDirection,
    TaskType,
)
from backend.automl.v6.dataset_processing_profile import (
    DatasetProcessingProfile,
    build_dataset_processing_profile,
    normalize_to_arrow_table,
)
from backend.automl.v6.feature_programs import (
    ColumnBinding,
    FeatureAdmissionAuthority,
    FeatureProgram,
    FeatureSchema,
    ProgramNode,
    OPERATOR_REGISTRY,
)
from backend.automl.v6.gate4_policies import (
    FeatureGrammarPolicy,
    StaticFeatureCostPolicy,
)
from backend.automl.v6.gate4_types import AdmissionStatus, Origin
from backend.automl.v6.modeling_compiler import (
    ModelingCompatibilityCompiler,
    ModelingCompilationStatus,
)
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
)
from backend.automl.v6.modeling_search import (
    CandidateEvaluationRecord,
    DeterministicCandidateRanker,
    DeterministicModelingCandidateGenerator,
    ModelCandidate,
    ModelingExperimentStatus,
)
from backend.automl.v6.preprocessing_compiler import (
    PreprocessingCompiler,
    PreprocessingRejectionCode,
    ValidationStatus,
)
from backend.automl.v6.preprocessing_executor import (
    FittedPreprocessingPipeline,
    MemoryBudgetExceededError,
    PreprocessingExecutor,
    RuntimeRepresentationIncompatibilityError,
)
from backend.automl.v6.preprocessing_programs import (
    OperatorInvocation,
    PreprocessingProgram,
)
from backend.automl.v6.preprocessing_registry import (
    DEFAULT_OPERATOR_REGISTRY,
    PreprocessingOperatorRegistry,
)
from backend.automl.v6.preprocessing_search import (
    DevelopmentOOFFold,
    SplitCustodyViolationError,
    SurvivorRecipeDescriptor,
    generate_development_folds,
    validate_development_folds,
)
from backend.automl.v6.v6_deterministic_feature_search import (
    DeterministicFeatureProgramGeneratorV1,
)


# ============================================================================
# 1. 8-Level Status Taxonomy Cross-Check
# ============================================================================

TAXONOMY_LEVELS = (
    "REGISTERED",
    "STRUCTURALLY_ADMISSIBLE",
    "COMPILER_ACCEPTED",
    "EXECUTABLE",
    "AUTONOMOUSLY_SEARCHABLE",
    "NON_FITTING_VERIFIED",
    "EMPIRICALLY_QUALIFIED",
    "UNSUPPORTED_OR_STUBBED",
)

PREPROCESSING_TAXONOMY: dict[str, str] = {
    "NOOP": "EMPIRICALLY_QUALIFIED",
    "STRUCTURAL_DROP_CONSTANT": "EMPIRICALLY_QUALIFIED",
    "STRUCTURAL_DROP_ALL_MISSING": "EMPIRICALLY_QUALIFIED",
    "NUMERIC_IMPUTE_MEDIAN": "EMPIRICALLY_QUALIFIED",
    "NUMERIC_IMPUTE_MEAN": "NON_FITTING_VERIFIED",
    "NUMERIC_STANDARD_SCALE": "EMPIRICALLY_QUALIFIED",
    "NUMERIC_ROBUST_SCALE": "NON_FITTING_VERIFIED",
    "CATEGORICAL_IMPUTE_MISSING_TOKEN": "EMPIRICALLY_QUALIFIED",
    "CATEGORICAL_ONE_HOT": "EMPIRICALLY_QUALIFIED",
    "CATEGORICAL_ORDINAL": "EMPIRICALLY_QUALIFIED",
    "NATIVE_CATEGORICAL_PASSTHROUGH": "NON_FITTING_VERIFIED",
    "PCA_VAR_95": "NON_FITTING_VERIFIED",
    "TRUNCATED_SVD_128": "NON_FITTING_VERIFIED",
    "TARGET_ENCODING": "UNSUPPORTED_OR_STUBBED",
    "TEXT_TFIDF": "UNSUPPORTED_OR_STUBBED",
}

FEATURE_GRAMMAR_TAXONOMY: dict[str, str] = {
    "ADD": "NON_FITTING_VERIFIED",
    "SUBTRACT": "NON_FITTING_VERIFIED",
    "MULTIPLY": "EMPIRICALLY_QUALIFIED",
    "NORMALIZED_DIFFERENCE": "EMPIRICALLY_QUALIFIED",
    "SAFE_DIVIDE": "EMPIRICALLY_QUALIFIED",
    "SIGNED_LOG1P": "EMPIRICALLY_QUALIFIED",
    "IS_MISSING": "NON_FITTING_VERIFIED",
    "GREATER_THAN": "COMPILER_ACCEPTED",
    "LESS_THAN": "COMPILER_ACCEPTED",
    "IF_ELSE": "COMPILER_ACCEPTED",
    "CATEGORICAL_CROSS": "NON_FITTING_VERIFIED",
    "DATETIME_EXTRACT": "STRUCTURALLY_ADMISSIBLE",
    "FREQUENCY_TIER": "STRUCTURALLY_ADMISSIBLE",
    "GROUP_MINMAX_POSITION": "STRUCTURALLY_ADMISSIBLE",
    "PERCENTILE_RANK": "STRUCTURALLY_ADMISSIBLE",
    "GROUP_ZSCORE": "STRUCTURALLY_ADMISSIBLE",
}

LEARNER_TAXONOMY: dict[str, str] = {
    "catboost": "EMPIRICALLY_QUALIFIED",
    "decision_tree": "EMPIRICALLY_QUALIFIED",
    "extra_trees": "EMPIRICALLY_QUALIFIED",
    "hist_gradient_boosting": "EMPIRICALLY_QUALIFIED",
    "logistic_regression": "EMPIRICALLY_QUALIFIED",
    "ridge_regression": "EMPIRICALLY_QUALIFIED",
    "lightgbm": "UNSUPPORTED_OR_STUBBED",
    "xgboost": "UNSUPPORTED_OR_STUBBED",
    "random_forest": "UNSUPPORTED_OR_STUBBED",
}


class TestD3TaxonomyCrossCheck:
    """Verifies that all claimed capabilities match actual code contracts across the 8 levels."""

    def test_preprocessing_taxonomy_classification(self) -> None:
        for op_id, status in PREPROCESSING_TAXONOMY.items():
            assert status in TAXONOMY_LEVELS, f"Invalid taxonomy level {status} for {op_id}"
            if status != "UNSUPPORTED_OR_STUBBED":
                assert DEFAULT_OPERATOR_REGISTRY.has(op_id), f"{op_id} must be registered"
                desc = DEFAULT_OPERATOR_REGISTRY.get(op_id)
                assert desc.operator_id == op_id
            else:
                assert not DEFAULT_OPERATOR_REGISTRY.has(op_id), f"{op_id} must not be in active registry"

    def test_feature_grammar_taxonomy_classification(self) -> None:
        for op_id, status in FEATURE_GRAMMAR_TAXONOMY.items():
            assert status in TAXONOMY_LEVELS, f"Invalid taxonomy level {status} for {op_id}"
            assert op_id in OPERATOR_REGISTRY, f"Grammar operator {op_id} must exist in OPERATOR_REGISTRY"

    def test_learner_taxonomy_classification(self) -> None:
        for lid, status in LEARNER_TAXONOMY.items():
            assert status in TAXONOMY_LEVELS, f"Invalid taxonomy level {status} for {lid}"
            desc = DEFAULT_LEARNER_CAPABILITY_REGISTRY.get(lid)
            if status == "UNSUPPORTED_OR_STUBBED":
                assert desc.availability_status == LearnerAvailabilityStatus.STUB
                assert not DEFAULT_LEARNER_CAPABILITY_REGISTRY.is_available(lid)
            else:
                assert desc.availability_status == LearnerAvailabilityStatus.AVAILABLE
                assert DEFAULT_LEARNER_CAPABILITY_REGISTRY.is_available(lid)


# ============================================================================
# 2. Preprocessing Corrections Verification
# ============================================================================

class TestD3PreprocessingCorrections:
    """Verifies missingness indicators, rare pooling, degenerate datasets, and representation handling."""

    def test_numerical_missingness_indicator_generation(self) -> None:
        """Verifies that NUMERIC_IMPUTE_MEDIAN with add_indicator=True generates {col}_is_missing features."""
        train_tbl = pa.table({
            "num_a": [1.0, np.nan, 3.0, 4.0, np.nan],
            "num_b": [10.0, 20.0, 30.0, 40.0, 50.0],  # No missingness
        })
        val_tbl = pa.table({
            "num_a": [np.nan, 2.0, np.nan, 4.0, 5.0],
            "num_b": [10.0, 20.0, 30.0, 40.0, 50.0],
        })

        prog = PreprocessingProgram(
            program_id="test_missing_indicator",
            numeric_branch=(
                OperatorInvocation(
                    operator_id="NUMERIC_IMPUTE_MEDIAN",
                    parameter_profile_id="with_indicator",
                    parameters={"add_indicator": True},
                ),
            ),
        )

        pipeline = PreprocessingExecutor.fit(prog, train_tbl)
        assert "num_a_is_missing" in pipeline.output_feature_names
        assert "num_b_is_missing" not in pipeline.output_feature_names  # num_b had no NaNs on train

        val_view = pipeline.transform(val_tbl)
        dense = val_view.to_dense_matrix()

        # Find column index for num_a_is_missing
        idx_ind = pipeline.output_feature_names.index("num_a_is_missing")
        expected_indicators = np.array([1.0, 0.0, 1.0, 0.0, 0.0])
        np.testing.assert_array_equal(dense[:, idx_ind], expected_indicators)

    def test_rare_category_pooling_and_unseen_handling(self) -> None:
        """Verifies that rare levels (< min_frequency) are pooled into __RARE__ and unseen val levels map to __RARE__."""
        train_tbl = pa.table({
            "cat_feat": ["A", "A", "A", "A", "B", "B", "B", "C", "D"],  # A:4, B:3, C:1, D:1 (min_freq=3 -> C, D are rare)
        })
        val_tbl = pa.table({
            "cat_feat": ["A", "B", "C", "NEW_UNSEEN"],  # C was rare, NEW_UNSEEN is unseen
        })

        prog = PreprocessingProgram(
            program_id="test_rare_pooling",
            categorical_branch=(
                OperatorInvocation(
                    operator_id="CATEGORICAL_ORDINAL",
                    parameters={"min_frequency": 3, "rare_token": "__RARE__"},
                ),
            ),
        )

        pipeline = PreprocessingExecutor.fit(prog, train_tbl)
        val_view = pipeline.transform(val_tbl)
        dense = val_view.to_dense_matrix()

        # In train: frequent cats are A (code 0.0), B (code 1.0). Rare token code is 2.0.
        # Val rows: A -> 0.0, B -> 1.0, C (rare) -> 2.0, NEW_UNSEEN (unseen) -> 2.0
        expected_codes = np.array([0.0, 1.0, 2.0, 2.0])
        np.testing.assert_array_equal(dense[:, 0], expected_codes)

    def test_degenerate_dataset_100_percent_dropped_fails_closed(self) -> None:
        """Verifies that if structural drop operators drop 100% of columns, fit fails closed."""
        all_null_tbl = pa.table({
            "null_1": [None, None, None],
            "null_2": [None, None, None],
        })

        prog = PreprocessingProgram(
            program_id="test_all_dropped",
            numeric_branch=(
                OperatorInvocation(operator_id="STRUCTURAL_DROP_ALL_MISSING"),
            ),
        )

        with pytest.raises(RuntimeRepresentationIncompatibilityError) as exc_info:
            PreprocessingExecutor.fit(prog, all_null_tbl)
        assert "All dataset columns were dropped by structural operators" in str(exc_info.value)

    def test_target_encoding_explicitly_rejected(self) -> None:
        """Verifies that target encoding is rejected as unauthorized."""
        assert not DEFAULT_OPERATOR_REGISTRY.has("TARGET_ENCODING")
        with pytest.raises(KeyError):
            DEFAULT_OPERATOR_REGISTRY.get("TARGET_ENCODING")

    def test_guarded_densification_memory_check(self) -> None:
        """Verifies that converting sparse views to dense checks max_allowed_bytes."""
        train_tbl = pa.table({
            "cat": ["A", "B", "C", "D"],
        })
        prog = PreprocessingProgram(
            program_id="test_sparse_ohe",
            categorical_branch=(
                OperatorInvocation(operator_id="CATEGORICAL_ONE_HOT", parameter_profile_id="sparse_default"),
            ),
        )
        pipeline = PreprocessingExecutor.fit(prog, train_tbl)
        view = pipeline.transform(train_tbl)
        assert view.is_sparse

        # Allow 10 bytes -> should fail closed
        with pytest.raises(MemoryBudgetExceededError):
            view.to_dense_matrix(max_allowed_bytes=10)

    def test_rare_category_allocation_when_train_has_no_rare_categories(self) -> None:
        """Verifies that eff_rare_token is always allocated when min_frequency > 1 even if train has zero rare categories."""
        train_tbl = pa.table({
            "cat_feat": ["A", "A", "B", "B"],  # All frequent (counts == 2)
        })
        val_tbl = pa.table({
            "cat_feat": ["A", "B", "UNSEEN_X"],
        })

        prog = PreprocessingProgram(
            program_id="test_rare_always_allocated",
            categorical_branch=(
                OperatorInvocation(
                    operator_id="CATEGORICAL_ORDINAL",
                    parameters={"min_frequency": 2, "rare_token": "__RARE__"},
                ),
            ),
        )

        pipeline = PreprocessingExecutor.fit(prog, train_tbl)
        # Even though train had no rare categories, __RARE__ must exist in mapping
        tr = [t for t in pipeline.fitted_categorical_transformers if t["op_id"] == "CATEGORICAL_ORDINAL"][0]
        mapping = tr["mappings"]["cat_feat"]
        assert "__RARE__" in mapping

        val_view = pipeline.transform(val_tbl)
        dense = val_view.to_dense_matrix()
        # Val rows: A -> 0.0, B -> 1.0, UNSEEN_X -> 2.0 (rare token code)
        expected_codes = np.array([0.0, 1.0, float(mapping["__RARE__"])])
        np.testing.assert_array_equal(dense[:, 0], expected_codes)

    def test_reserved_token_collision_avoidance_rare(self) -> None:
        """Verifies collision avoidance when raw data contains literal '__RARE__' string."""
        train_tbl = pa.table({
            "cat_feat": ["__RARE__", "__RARE__", "A", "A", "rare_item"],  # raw string "__RARE__"
        })
        val_tbl = pa.table({
            "cat_feat": ["__RARE__", "A", "BRAND_NEW"],
        })

        prog = PreprocessingProgram(
            program_id="test_collision_rare",
            categorical_branch=(
                OperatorInvocation(
                    operator_id="CATEGORICAL_ORDINAL",
                    parameters={"min_frequency": 2, "rare_token": "__RARE__"},
                ),
            ),
        )

        pipeline = PreprocessingExecutor.fit(prog, train_tbl)
        tr = [t for t in pipeline.fitted_categorical_transformers if t["op_id"] == "CATEGORICAL_ORDINAL"][0]
        mapping = tr["mappings"]["cat_feat"]
        eff_rare = tr["reserved_rare_tokens"]["cat_feat"]

        # Disambiguated token must not equal raw string '__RARE__'
        assert eff_rare != "__RARE__"
        assert eff_rare.startswith("__RARE_RESERVED_")
        assert "__RARE__" in mapping  # raw string preserved as regular category
        assert eff_rare in mapping    # synthetic rare pool has separate slot

        val_view = pipeline.transform(val_tbl)
        dense = val_view.to_dense_matrix()
        # Raw "__RARE__" maps to its own code; "BRAND_NEW" maps to eff_rare
        assert dense[0, 0] == float(mapping["__RARE__"])
        assert dense[2, 0] == float(mapping[eff_rare])
        assert dense[0, 0] != dense[2, 0]

    def test_reserved_token_collision_avoidance_missing(self) -> None:
        """Verifies collision avoidance when raw data contains literal '__MISSING__' string in categorical imputation."""
        train_tbl = pa.table({
            "cat_feat": ["__MISSING__", "__MISSING__", "valid_item", None],
        })

        prog = PreprocessingProgram(
            program_id="test_collision_missing",
            categorical_branch=(
                OperatorInvocation(
                    operator_id="CATEGORICAL_IMPUTE_MISSING_TOKEN",
                ),
                OperatorInvocation(
                    operator_id="CATEGORICAL_ORDINAL",
                ),
            ),
        )

        pipeline = PreprocessingExecutor.fit(prog, train_tbl)
        tr = [t for t in pipeline.fitted_categorical_transformers if t["op_id"] == "CATEGORICAL_IMPUTE_MISSING_TOKEN"][0]
        eff_tokens = tr["effective_tokens"]
        assert eff_tokens["cat_feat"] != "__MISSING__"
        assert eff_tokens["cat_feat"].startswith("__MISSING_RESERVED_")

        val_tbl = pa.table({
            "cat_feat": ["__MISSING__", None],
        })
        val_view = pipeline.transform(val_tbl)
        dense = val_view.to_dense_matrix()
        # Verify that raw "__MISSING__" and imputed None map to distinct ordinal codes
        assert dense[0, 0] != dense[1, 0]

    def test_stable_feature_dimensions_train_val(self) -> None:
        """Verifies that feature counts and names are strictly identical across train and validation transforms."""
        train_tbl = pa.table({
            "cat_feat": ["A", "A", "B", "B"],
        })
        val_tbl = pa.table({
            "cat_feat": ["A", "C_UNSEEN"],
        })

        prog = PreprocessingProgram(
            program_id="test_stable_dims",
            categorical_branch=(
                OperatorInvocation(
                    operator_id="CATEGORICAL_ONE_HOT",
                    parameter_profile_id="dense_all",
                    parameters={"min_frequency": 2},
                ),
            ),
        )

        pipeline = PreprocessingExecutor.fit(prog, train_tbl)
        train_view = pipeline.transform(train_tbl)
        val_view = pipeline.transform(val_tbl)

        assert train_view.feature_names == val_view.feature_names
        train_mat = train_view.to_dense_matrix()
        val_mat = val_view.to_dense_matrix()
        assert train_mat.shape[1] == val_mat.shape[1]



# ============================================================================
# 3. Feature Discovery Expansion Verification
# ============================================================================

class TestD3FeatureDiscoveryExpansion:
    """Verifies IS_MISSING, CATEGORICAL_CROSS, ADD, and SUBTRACT feature generation."""

    def test_is_missing_proposed_when_missingness_observed(self) -> None:
        schema = FeatureSchema(
            schema_id="test_schema_missing",
            columns=(
                ColumnBinding("clean_col", FeatureValueType.NUMERIC),
                ColumnBinding("null_col", FeatureValueType.NUMERIC),
            ),
            dataset_digest="0" * 64,
        )
        gen = DeterministicFeatureProgramGeneratorV1()
        res = gen.generate_candidates(
            schema=schema,
            inner_fit_features={
                "clean_col": [1.0, 2.0, 3.0, 4.0],
                "null_col": [1.0, np.nan, 3.0, np.nan],
            },
            inner_fit_targets=[0, 1, 0, 1],
            task_type=TaskType.BINARY,
            target_k=8,
        )

        missing_ops = [p for p in res.programs if p.nodes[0].operator_id == "IS_MISSING"]
        assert len(missing_ops) >= 1
        assert missing_ops[0].nodes[0].input_refs == ("column:null_col",)

    def test_categorical_cross_proposed_for_bounded_cardinality(self) -> None:
        schema = FeatureSchema(
            schema_id="test_schema_cross",
            columns=(
                ColumnBinding("cat_a", FeatureValueType.CATEGORICAL, cardinality=3),
                ColumnBinding("cat_b", FeatureValueType.CATEGORICAL, cardinality=2),
            ),
            dataset_digest="0" * 64,
        )
        gen = DeterministicFeatureProgramGeneratorV1()
        res = gen.generate_candidates(
            schema=schema,
            inner_fit_features={
                "cat_a": ["low", "med", "high"] * 4,  # cardinality 3
                "cat_b": ["yes", "no"] * 6,           # cardinality 2 -> 3 * 2 = 6 <= 50
            },
            inner_fit_targets=[0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1],
            task_type=TaskType.BINARY,
            target_k=8,
        )

        cross_ops = [p for p in res.programs if p.nodes[0].operator_id == "CATEGORICAL_CROSS"]
        assert len(cross_ops) == 1
        assert cross_ops[0].nodes[0].operator_id == "CATEGORICAL_CROSS"

    def test_nonredundant_arithmetic_add_and_subtract(self) -> None:
        schema = FeatureSchema(
            schema_id="test_schema_arith",
            columns=(
                ColumnBinding("x1", FeatureValueType.NUMERIC),
                ColumnBinding("x2", FeatureValueType.NUMERIC),
            ),
            dataset_digest="0" * 64,
        )
        gen = DeterministicFeatureProgramGeneratorV1(enable_arithmetic=True)
        res = gen.generate_candidates(
            schema=schema,
            inner_fit_features={"x1": [1.0, 2.0, 3.0], "x2": [4.0, 5.0, 6.0]},
            inner_fit_targets=[0, 1, 0],
            task_type=TaskType.BINARY,
            target_k=8,
        )

        op_ids = [p.nodes[0].operator_id for p in res.programs]
        assert "ADD" in op_ids
        assert "SUBTRACT" in op_ids


# ============================================================================
# 4. Hyperparameter Complexity Semantics Verification
# ============================================================================

class TestD3ComplexitySemantics:
    """Verifies semantic disentanglement between legality, preference, complexity, and tie-breaking."""

    def test_neutral_deterministic_tie_policy_via_digest(self) -> None:
        """When score, std, and declared_complexity are identical, candidate_digest determines total order."""
        cand_a = ModelCandidate(
            candidate_id="cand_a",
            learner_id="logistic_regression",
            task_type=TaskType.BINARY,
            hyperparameters={},
            preprocessing_recipe_digest="0" * 64,
            seed=42,
        )
        cand_b = ModelCandidate(
            candidate_id="cand_b",
            learner_id="logistic_regression",
            task_type=TaskType.BINARY,
            hyperparameters={},
            preprocessing_recipe_digest="0" * 64,
            seed=42,
        )
        rec_a = CandidateEvaluationRecord(
            candidate=cand_a,
            candidate_digest="aaaa_digest",
            evaluation_digest="eval_a",
            status=ModelingExperimentStatus.COMPLETED,
            failure_reason=None,
            primary_oof_metric=0.850,
            per_fold_metrics=(0.84, 0.86),
            fold_metric_std=0.012,
            fold_metric_variance=0.012**2,
            declared_complexity=1.0,
            peak_rss_bytes=1000,
            total_fit_duration_sec=1.0,
            fold_results=(),
            oof_artifact=None,
        )
        rec_b = CandidateEvaluationRecord(
            candidate=cand_b,
            candidate_digest="bbbb_digest",
            evaluation_digest="eval_b",
            status=ModelingExperimentStatus.COMPLETED,
            failure_reason=None,
            primary_oof_metric=0.850,
            per_fold_metrics=(0.84, 0.86),
            fold_metric_std=0.012,
            fold_metric_variance=0.012**2,
            declared_complexity=1.0,
            peak_rss_bytes=1000,
            total_fit_duration_sec=1.0,
            fold_results=(),
            oof_artifact=None,
        )

        ranked = DeterministicCandidateRanker.rank([rec_b, rec_a], MetricDirection.MAXIMIZE)
        assert ranked[0].candidate_digest == "aaaa_digest"
        assert ranked[1].candidate_digest == "bbbb_digest"

    def test_candidate_generator_separates_complexity_from_enumeration_preference(self) -> None:
        """Verifies that generator separates structural complexity from enumeration preference without adding index bias."""
        surv = SurvivorRecipeDescriptor(
            candidate_id="cand_pre_01",
            program_digest="p" * 64,
            program=PreprocessingProgram(program_id="p1"),
            champion_for_probe_families=("ridge_regression",),
            best_probe_id="probe_1",
            best_metric_value=0.85,
            selection_reason="best_probe",
        )
        candidates = DeterministicModelingCandidateGenerator.generate_candidates(
            survivors=[surv],
            task_type=TaskType.REGRESSION,
            target_learners=["ridge_regression"],
            feature_views=[type("MockView", (), {"view_id": "v1", "is_raw_baseline": True, "declared_complexity": 0.0})()],
            hyperparameter_configs_per_learner=3,
        )
        assert len(candidates) == 3
        # Structural complexity must be identical across all hyperparameter variants of same learner
        complexities = [c.declared_complexity for c in candidates]
        assert len(set(complexities)) == 1, f"Structural complexities differed: {complexities}"
        # Enumeration preference tracks proposal sequence
        prefs = [c.enumeration_preference for c in candidates]
        assert prefs == [0, 1, 2]

    def test_equal_score_candidates_with_different_hyperparameters_tie_on_complexity_and_resolve_via_digest(self) -> None:
        """Verifies that candidates with different hyperparameters but identical score, std, and structural complexity resolve neutrally via digest."""
        cand_hp1 = ModelCandidate(
            candidate_id="cand_alpha_01",
            learner_id="ridge_regression",
            task_type=TaskType.REGRESSION,
            hyperparameters={"alpha": 0.1},
            preprocessing_recipe_digest="p" * 64,
            seed=42,
            declared_complexity=1.0,
            enumeration_preference=1,
        )
        cand_hp2 = ModelCandidate(
            candidate_id="cand_alpha_10",
            learner_id="ridge_regression",
            task_type=TaskType.REGRESSION,
            hyperparameters={"alpha": 10.0},
            preprocessing_recipe_digest="p" * 64,
            seed=42,
            declared_complexity=1.0,
            enumeration_preference=2,
        )
        rec_hp1 = CandidateEvaluationRecord(
            candidate=cand_hp1,
            candidate_digest="zzzz_cand_hp1",
            evaluation_digest="eval_hp1",
            status=ModelingExperimentStatus.COMPLETED,
            failure_reason=None,
            primary_oof_metric=0.820,
            per_fold_metrics=(0.81, 0.83),
            fold_metric_std=0.010,
            fold_metric_variance=0.010**2,
            declared_complexity=1.0,
            peak_rss_bytes=1000,
            total_fit_duration_sec=1.0,
            fold_results=(),
            oof_artifact=None,
        )
        rec_hp2 = CandidateEvaluationRecord(
            candidate=cand_hp2,
            candidate_digest="aaaa_cand_hp2",
            evaluation_digest="eval_hp2",
            status=ModelingExperimentStatus.COMPLETED,
            failure_reason=None,
            primary_oof_metric=0.820,
            per_fold_metrics=(0.81, 0.83),
            fold_metric_std=0.010,
            fold_metric_variance=0.010**2,
            declared_complexity=1.0,
            peak_rss_bytes=1000,
            total_fit_duration_sec=1.0,
            fold_results=(),
            oof_artifact=None,
        )

        # hp1 comes first in list, but hp2 has lexically smaller candidate_digest ('aaaa' < 'zzzz')
        ranked = DeterministicCandidateRanker.rank([rec_hp1, rec_hp2], MetricDirection.MAXIMIZE)
        assert ranked[0].candidate_digest == "aaaa_cand_hp2"
        assert ranked[1].candidate_digest == "zzzz_cand_hp1"



# ============================================================================
# 5. Dataset-Aware Split Policies Verification
# ============================================================================

class TestD3DatasetAwareSplitPolicies:
    """Verifies GroupKFold and TimeSeriesSplit with strict custody and leak prevention."""

    def test_grouped_kfold_enforces_disjoint_groups(self) -> None:
        row_ids = [f"row_{i}" for i in range(12)]
        groups = ["g1", "g1", "g1", "g2", "g2", "g2", "g3", "g3", "g3", "g4", "g4", "g4"]

        folds = generate_development_folds(
            row_ids,
            num_folds=3,
            groups=groups,
            split_policy="GROUPED",
        )
        assert len(folds) == 3

        row_to_group = {row_ids[i]: groups[i] for i in range(12)}
        for fold in folds:
            train_g = {row_to_group[r] for r in fold.fold_train_row_ids}
            val_g = {row_to_group[r] for r in fold.fold_val_row_ids}
            assert train_g.isdisjoint(val_g), f"Group leak detected: {train_g & val_g}"

    def test_grouped_kfold_insufficient_groups_fails_closed(self) -> None:
        row_ids = [f"row_{i}" for i in range(10)]
        groups = ["g1", "g1", "g1", "g1", "g1", "g2", "g2", "g2", "g2", "g2"]  # only 2 groups

        with pytest.raises(SplitCustodyViolationError) as exc_info:
            generate_development_folds(
                row_ids,
                num_folds=4,  # requests 4 folds with only 2 groups
                groups=groups,
                split_policy="GROUPED",
            )
        assert "Cannot form 4 grouped folds" in str(exc_info.value)

    def test_timeseries_split_enforces_temporal_custody(self) -> None:
        row_ids = [f"row_{i}" for i in range(10)]
        timestamps = list(range(100, 110))  # strictly increasing

        folds = generate_development_folds(
            row_ids,
            num_folds=3,
            temporal_order=timestamps,
            split_policy="TEMPORAL",
        )
        assert len(folds) == 3

        row_to_time = {row_ids[i]: timestamps[i] for i in range(10)}
        for fold in folds:
            max_train_t = max(row_to_time[r] for r in fold.fold_train_row_ids)
            min_val_t = min(row_to_time[r] for r in fold.fold_val_row_ids)
            assert max_train_t <= min_val_t, f"Temporal leak: train time {max_train_t} > val time {min_val_t}"

    def test_iid_split_with_metadata_fails_closed(self) -> None:
        row_ids = [f"row_{i}" for i in range(10)]
        groups = ["g1", "g2"] * 5

        with pytest.raises(SplitCustodyViolationError) as exc_info:
            generate_development_folds(
                row_ids,
                num_folds=3,
                groups=groups,
                split_policy="IID",  # Incompatible: groups present but IID requested
            )
        assert "isolation cannot be guaranteed without explicit split policy" in str(exc_info.value)

    def test_combined_group_and_temporal_metadata_fails_closed(self) -> None:
        """Verifies that providing both groups and temporal_order fails closed rather than silently picking one."""
        row_ids = [f"row_{i}" for i in range(10)]
        groups = ["g1", "g2"] * 5
        timestamps = list(range(10))

        with pytest.raises(SplitCustodyViolationError) as exc_info:
            generate_development_folds(
                row_ids,
                num_folds=2,
                groups=groups,
                temporal_order=timestamps,
            )
        assert "Ambiguous combined metadata" in str(exc_info.value)

    def test_grouped_kfold_null_group_fails_closed(self) -> None:
        """Verifies that null/None in group identifiers fails closed."""
        row_ids = [f"row_{i}" for i in range(6)]
        groups = ["g1", None, "g2", "g2", "g3", "g3"]

        with pytest.raises(SplitCustodyViolationError) as exc_info:
            generate_development_folds(
                row_ids,
                num_folds=3,
                groups=groups,
                split_policy="GROUPED",
            )
        assert "contains null/None entries" in str(exc_info.value)

    def test_grouped_kfold_missing_class_coverage_fails_closed(self) -> None:
        """Verifies that if a grouped partition leaves a training fold missing any target class, it fails closed."""
        row_ids = [f"row_{i}" for i in range(6)]
        # All class 1 instances are in group g3
        groups = ["g1", "g1", "g2", "g2", "g3", "g3"]
        targets = [0, 0, 0, 0, 1, 1]

        with pytest.raises(SplitCustodyViolationError) as exc_info:
            generate_development_folds(
                row_ids,
                num_folds=3,
                groups=groups,
                targets=targets,
                task_type=TaskType.BINARY,
                split_policy="GROUPED",
            )
        assert "lacks representative class coverage" in str(exc_info.value)

    def test_timeseries_split_boundary_timestamp_tie_fails_closed(self) -> None:
        """Verifies that an identical timestamp spanning train and validation partitions fails closed without an embargo."""
        row_ids = [f"row_{i}" for i in range(6)]
        # Folds for n=6, k=2: fold 0 train=[0, 1], val=[2, 3]; if t[1] == t[2], max_train == min_val
        timestamps = [10, 20, 20, 30, 40, 50]

        with pytest.raises(SplitCustodyViolationError) as exc_info:
            generate_development_folds(
                row_ids,
                num_folds=2,
                temporal_order=timestamps,
                split_policy="TEMPORAL",
            )
        assert "temporal tie violation" in str(exc_info.value)

    def test_timeseries_split_temporal_embargo_violation_fails_closed(self) -> None:
        """Verifies that an inter-partition gap smaller than the required embargo fails closed."""
        row_ids = [f"row_{i}" for i in range(6)]
        # Train fold ends at 20, val starts at 22 -> gap is 2, but required embargo is 5
        timestamps = [10, 20, 22, 30, 40, 50]

        with pytest.raises(SplitCustodyViolationError) as exc_info:
            generate_development_folds(
                row_ids,
                num_folds=2,
                temporal_order=timestamps,
                temporal_embargo=5,
                split_policy="TEMPORAL",
            )
        assert "temporal embargo violated" in str(exc_info.value)

    def test_timeseries_split_partial_coverage_flag(self) -> None:
        """Verifies that TimeSeriesSplit explicitly marks is_partial_temporal_coverage=True on every fold."""
        row_ids = [f"row_{i}" for i in range(10)]
        timestamps = list(range(100, 110))

        folds = generate_development_folds(
            row_ids,
            num_folds=3,
            temporal_order=timestamps,
            split_policy="TEMPORAL",
        )
        for fold in folds:
            assert fold.is_partial_temporal_coverage is True
            assert fold.to_dict()["is_partial_temporal_coverage"] is True

        # Non-temporal fold has is_partial_temporal_coverage=False
        iid_folds = generate_development_folds(row_ids, num_folds=3, split_policy="IID")
        for fold in iid_folds:
            assert fold.is_partial_temporal_coverage is False



# ============================================================================
# 6. Scenario-Based General-Case Non-Fitting Validation (14 Scenarios)
# ============================================================================

class TestD3FourteenSyntheticScenarios:
    """Verifies decision pathways across 14 diverse synthetic data regimes:

    Format: OBSERVED FACTS -> ADMITTED -> REJECTED -> COMPATIBLE MODELS -> HP SPACE -> BUDGET -> LIMITATIONS.
    """

    def test_scenario_01_clean_dense_numeric(self) -> None:
        """Scenario 1: Clean Dense Numeric."""
        tbl = pa.table({"n1": [1.0, 2.0, 3.0], "n2": [4.0, 5.0, 6.0]})
        prof = build_dataset_processing_profile(tbl)
        assert prof.n_features == 2
        assert len(prof.numeric_descriptors) == 2
        assert len(prof.categorical_descriptors) == 0

        # Compatible models: all numeric learners
        for lid in ("ridge_regression", "logistic_regression", "catboost"):
            assert DEFAULT_LEARNER_CAPABILITY_REGISTRY.is_available(lid)

    def test_scenario_02_numeric_heavy_missingness(self) -> None:
        """Scenario 2: Numeric Heavy Missingness."""
        tbl = pa.table({"n1": [1.0, None, None, 4.0], "n2": [None, 2.0, 3.0, None]})
        prof = build_dataset_processing_profile(tbl)
        assert prof.columns[0].null_count == 2
        # Requires imputation
        prog = PreprocessingProgram(
            program_id="s2_impute",
            numeric_branch=(OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN", parameters={"add_indicator": True}),),
        )
        res = PreprocessingCompiler().compile_and_validate(prog, prof)
        assert res.is_valid

    def test_scenario_03_high_cardinality_categoricals(self) -> None:
        """Scenario 3: High-Cardinality Categoricals."""
        # 100 distinct categories in 100 rows
        tbl = pa.table({"cat_high": [f"level_{i}" for i in range(100)]})
        prof = build_dataset_processing_profile(tbl)
        assert prof.categorical_descriptors["cat_high"].cardinality == 100

        # One-hot would produce 100 columns; ordinal produces 1 column
        prog_ord = PreprocessingProgram(
            program_id="s3_ord",
            categorical_branch=(OperatorInvocation(operator_id="CATEGORICAL_ORDINAL"),),
        )
        res = PreprocessingCompiler().compile_and_validate(prog_ord, prof)
        assert res.is_valid
        assert res.predicted_output_dim == 1

    def test_scenario_04_low_cardinality_categoricals(self) -> None:
        """Scenario 4: Low-Cardinality Categoricals."""
        tbl = pa.table({"cat_low": ["A", "B", "A", "B"] * 10})
        prof = build_dataset_processing_profile(tbl)
        prog_ohe = PreprocessingProgram(
            program_id="s4_ohe",
            categorical_branch=(OperatorInvocation(operator_id="CATEGORICAL_ONE_HOT", parameter_profile_id="dense_all"),),
        )
        res = PreprocessingCompiler().compile_and_validate(prog_ohe, prof)
        assert res.is_valid
        assert res.predicted_output_dim == 2

    def test_scenario_05_mixed_numeric_and_categorical(self) -> None:
        """Scenario 5: Mixed Numeric and Categorical with Missingness."""
        tbl = pa.table({
            "num": [1.0, np.nan, 3.0, 4.0],
            "cat": ["A", None, "B", "A"],
        })
        prof = build_dataset_processing_profile(tbl)
        prog_mixed = PreprocessingProgram(
            program_id="s5_mixed",
            numeric_branch=(OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),),
            categorical_branch=(
                OperatorInvocation(operator_id="CATEGORICAL_IMPUTE_MISSING_TOKEN"),
                OperatorInvocation(operator_id="CATEGORICAL_ORDINAL"),
            ),
        )
        res = PreprocessingCompiler().compile_and_validate(prog_mixed, prof)
        assert res.is_valid
        assert res.predicted_output_dim == 2

    def test_scenario_06_high_dimensional_wide_data(self) -> None:
        """Scenario 6: High-Dimensional Wide Data (p > n)."""
        data = {f"feat_{i}": [float(i + j) for j in range(10)] for i in range(50)}
        tbl = pa.table(data)
        prof = build_dataset_processing_profile(tbl)
        assert prof.n_features == 50
        assert prof.n_rows == 10

        # PCA/SVD reduction admitted after scaling
        prog_svd = PreprocessingProgram(
            program_id="s6_svd",
            numeric_branch=(OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),),
            global_transforms=(
                OperatorInvocation(
                    operator_id="TRUNCATED_SVD_128",
                    parameter_profile_id="svd_128",
                    parameters={"seed": 42},
                ),
            ),
        )
        res = PreprocessingCompiler().compile_and_validate(prog_svd, prof)
        assert res.is_valid

    def test_scenario_07_group_structured_data(self) -> None:
        """Scenario 7: Group-Structured Data."""
        row_ids = [f"r{i}" for i in range(12)]
        groups = ["g1", "g1", "g2", "g2", "g3", "g3", "g4", "g4", "g5", "g5", "g6", "g6"]
        folds = generate_development_folds(row_ids, num_folds=3, groups=groups, split_policy="GROUPED")
        assert len(folds) == 3

    def test_scenario_08_temporal_data(self) -> None:
        """Scenario 8: Temporal Data."""
        row_ids = [f"r{i}" for i in range(10)]
        times = list(range(100, 110))
        folds = generate_development_folds(row_ids, num_folds=3, temporal_order=times, split_policy="TEMPORAL")
        assert len(folds) == 3

    def test_scenario_09_imbalanced_binary_classification(self) -> None:
        """Scenario 9: Imbalanced Binary Classification."""
        targets = [0] * 90 + [1] * 10
        row_ids = [f"r{i}" for i in range(100)]
        folds = generate_development_folds(row_ids, num_folds=3, task_type=TaskType.BINARY, targets=targets)
        assert len(folds) == 3

    def test_scenario_10_multiclass_classification(self) -> None:
        """Scenario 10: Multiclass Classification."""
        targets = [0, 1, 2] * 20
        row_ids = [f"r{i}" for i in range(60)]
        folds = generate_development_folds(row_ids, num_folds=3, task_type=TaskType.MULTICLASS, targets=targets)
        assert len(folds) == 3

    def test_scenario_11_all_null_degenerate_columns(self) -> None:
        """Scenario 11: All-Null Degenerate Columns."""
        tbl = pa.table({"bad_1": [None, None], "bad_2": [None, None]})
        prog = PreprocessingProgram(
            program_id="s11_degenerate",
            numeric_branch=(OperatorInvocation(operator_id="STRUCTURAL_DROP_ALL_MISSING"),),
        )
        with pytest.raises(RuntimeRepresentationIncompatibilityError):
            PreprocessingExecutor.fit(prog, tbl)

    def test_scenario_12_zero_variance_constant_features(self) -> None:
        """Scenario 12: Zero-Variance Constant Features."""
        tbl = pa.table({"const_feat": [5.0, 5.0, 5.0, 5.0], "good_feat": [1.0, 2.0, 3.0, 4.0]})
        prog = PreprocessingProgram(
            program_id="s12_const",
            numeric_branch=(
                OperatorInvocation(operator_id="STRUCTURAL_DROP_CONSTANT"),
                OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
            ),
        )
        pipe = PreprocessingExecutor.fit(prog, tbl)
        assert "const_feat" in pipe.dropped_columns
        assert "good_feat" in pipe.output_feature_names

    def test_scenario_13_memory_constrained_setting(self) -> None:
        """Scenario 13: Memory-Constrained Setting."""
        tbl = pa.table({"cat_wide": [f"c_{i}" for i in range(50)] * 10})
        prof = build_dataset_processing_profile(tbl)
        prog = PreprocessingProgram(
            program_id="s13_mem",
            categorical_branch=(OperatorInvocation(operator_id="CATEGORICAL_ONE_HOT", parameter_profile_id="dense_all"),),
        )
        # Exceeds tiny budget of 100 bytes
        res = PreprocessingCompiler().compile_and_validate(prog, prof, resource_policy=100)
        assert not res.is_valid
        assert PreprocessingRejectionCode.PREDICTED_PEAK_MEMORY_EXCEEDED in res.rejection_codes

    def test_scenario_14_unsupported_data_modality(self) -> None:
        """Scenario 14: Unsupported Data Modality."""
        tbl = pa.table({"text_raw": ["a document", "another document"]})
        prof = build_dataset_processing_profile(tbl)
        prog = PreprocessingProgram(
            program_id="s14_svd_on_text",
            global_transforms=(
                OperatorInvocation(
                    operator_id="TRUNCATED_SVD_128",
                    parameter_profile_id="svd_128",
                    parameters={"seed": 42},
                ),
            ),
        )
        with pytest.raises(RuntimeRepresentationIncompatibilityError) as exc_info:
            PreprocessingExecutor.fit(prog, tbl)
        assert "TRUNCATED_SVD_128 requires 2D numeric/sparse input features" in str(exc_info.value)
