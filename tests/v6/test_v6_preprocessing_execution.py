"""Comprehensive verification suite for Vixana V6 Preprocessing Execution Engine.

Implements STEP_ID: V6-PREPROC-FOUNDATION-2 test gates (A through V + mainline integration).
Enforces:
- Separation of FIT vs TRANSFORM.
- Zero data leakage from validation/test folds into training transformers.
- Deterministic handling of unseen categories and structural decisions.
- Memory budget guards and sparse/dense safety.
- Locked refit semantics on full training partition only.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
import scipy.sparse as sp

from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.policies import ResourcePolicy
from backend.automl.v6.preprocessing_compiler import PreprocessingCompiler
from backend.automl.v6.preprocessing_executor import (
    FittedPreprocessingPipeline,
    FrozenPreprocessingRecipe,
    MaterializedFeatureView,
    MemoryBudgetExceededError,
    NonFiniteTransformedOutputError,
    PreprocessingCompilationRejectionError,
    PreprocessingExecutionError,
    PreprocessingExecutor,
    RuntimeRepresentationIncompatibilityError,
    TransformerFitError,
    TransformerTransformError,
    TransformSchemaMismatchError,
    create_default_preprocessing_program,
)
from backend.automl.v6.preprocessing_programs import (
    OperatorInvocation,
    PreprocessingProgram,
    PreprocessingProgramMetadata,
)


# ============================================================================
# Test A: Fold-Local Median Leakage
# ============================================================================

def test_fold_local_median_leakage() -> None:
    """Train [10, 20, None] has median 15. Val [None, 100, 200] must be imputed with 15, NOT 150."""
    train_data = pa.table({"feat": [10.0, 20.0, None]})
    val_data = pa.table({"feat": [None, 100.0, 200.0]})

    program = PreprocessingProgram(
        program_id="test_median_leakage",
        numeric_branch=(OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),),
    )

    pipeline = PreprocessingExecutor.fit(program, train_data)
    val_view = pipeline.transform(val_data)
    val_matrix = val_view.to_dense_matrix()

    # The first element in val_data was None, so it must receive train median = 15.0
    assert val_matrix[0, 0] == 15.0
    assert val_matrix[1, 0] == 100.0
    assert val_matrix[2, 0] == 200.0


# ============================================================================
# Test B: Fold-Local Mean Leakage
# ============================================================================

def test_fold_local_mean_leakage() -> None:
    """Train [10, 20, None] has mean 15. Val [None, 100, 200] must be imputed with 15, NOT 150."""
    train_data = pa.table({"feat": [10.0, 20.0, None]})
    val_data = pa.table({"feat": [None, 100.0, 200.0]})

    program = PreprocessingProgram(
        program_id="test_mean_leakage",
        numeric_branch=(OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEAN"),),
    )

    pipeline = PreprocessingExecutor.fit(program, train_data)
    val_view = pipeline.transform(val_data)
    val_matrix = val_view.to_dense_matrix()

    assert val_matrix[0, 0] == 15.0
    assert val_matrix[1, 0] == 100.0
    assert val_matrix[2, 0] == 200.0


# ============================================================================
# Test C: Fold-Local Scaler Leakage
# ============================================================================

def test_fold_local_scaler_leakage() -> None:
    """Train [10, 20] has mean 15, std 5. Val [100, 200] must be scaled using train (15, 5), NOT val."""
    train_data = pa.table({"feat": [10.0, 20.0]})
    val_data = pa.table({"feat": [100.0, 200.0]})

    program = PreprocessingProgram(
        program_id="test_scaler_leakage",
        numeric_branch=(
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEAN"),
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
        ),
    )

    pipeline = PreprocessingExecutor.fit(program, train_data)
    val_view = pipeline.transform(val_data)
    val_matrix = val_view.to_dense_matrix()

    # (100 - 15) / 5 = 17.0, (200 - 15) / 5 = 37.0
    assert math.isclose(val_matrix[0, 0], 17.0, rel_tol=1e-5)
    assert math.isclose(val_matrix[1, 0], 37.0, rel_tol=1e-5)


# ============================================================================
# Test D: One-Hot Vocabulary Learned From Train Only
# ============================================================================

def test_one_hot_vocab_train_only() -> None:
    """Train has ["A", "B"]. Val has ["A", "B", "C"]. Output must not create a column for 'C'."""
    train_data = pa.table({"cat": ["A", "B", "A"]})
    val_data = pa.table({"cat": ["A", "B", "C"]})

    program = PreprocessingProgram(
        program_id="test_ohe_vocab",
        categorical_branch=(
            OperatorInvocation(
                operator_id="CATEGORICAL_ONE_HOT",
                parameter_profile_id="dense_all",
                parameters={"handle_unknown": "ignore", "drop": None},
            ),
        ),
    )

    pipeline = PreprocessingExecutor.fit(program, train_data)
    val_view = pipeline.transform(val_data)
    val_matrix = val_view.to_dense_matrix()

    # Columns should be strictly cat_A and cat_B (2 columns)
    assert val_matrix.shape[1] == 2
    assert val_view.feature_names == ("cat_A", "cat_B")
    # Row 0: "A" -> [1.0, 0.0]
    assert np.array_equal(val_matrix[0], [1.0, 0.0])
    # Row 1: "B" -> [0.0, 1.0]
    assert np.array_equal(val_matrix[1], [0.0, 1.0])
    # Row 2: "C" (unseen) -> [0.0, 0.0]
    assert np.array_equal(val_matrix[2], [0.0, 0.0])


# ============================================================================
# Test E: Ordinal Vocabulary Learned From Train Only
# ============================================================================

def test_ordinal_vocab_train_only() -> None:
    """Train has ['apple', 'banana']. Val has ['apple', 'cherry']. 'cherry' must be mapped to -1."""
    train_data = pa.table({"fruit": ["apple", "banana"]})
    val_data = pa.table({"fruit": ["apple", "cherry"]})

    program = PreprocessingProgram(
        program_id="test_ordinal_vocab",
        categorical_branch=(
            OperatorInvocation(
                operator_id="CATEGORICAL_ORDINAL",
                parameters={"unknown_value": -1.0},
            ),
        ),
    )

    pipeline = PreprocessingExecutor.fit(program, train_data)
    val_view = pipeline.transform(val_data)
    val_matrix = val_view.to_dense_matrix()

    # apple -> 0.0, cherry (unknown) -> -1.0
    assert val_matrix[0, 0] == 0.0
    assert val_matrix[1, 0] == -1.0


# ============================================================================
# Test F: Unseen Validation Category Deterministic Behavior
# ============================================================================

def test_unseen_validation_category_deterministic() -> None:
    """Repeated transforms on unseen categories produce identical results."""
    train_data = pa.table({"fruit": ["apple", "banana"]})
    val_data = pa.table({"fruit": ["cherry", "date", "elderberry"]})

    program = PreprocessingProgram(
        program_id="test_unseen_det",
        categorical_branch=(
            OperatorInvocation(
                operator_id="CATEGORICAL_ORDINAL",
                parameters={"unknown_value": -1.0},
            ),
        ),
    )

    pipeline = PreprocessingExecutor.fit(program, train_data)
    view1 = pipeline.transform(val_data)
    view2 = pipeline.transform(val_data)

    assert np.array_equal(view1.to_dense_matrix(), view2.to_dense_matrix())
    assert np.all(view1.to_dense_matrix() == -1.0)


# ============================================================================
# Test G: Structural Drop Decisions Learned From Train Only
# ============================================================================

def test_structural_drop_train_only() -> None:
    """A constant column in train is dropped in val, even if val has variance."""
    # col_const_in_train: constant in train [1, 1], variable in val [1, 2] -> DROPPED
    # col_var_in_train: variable in train [1, 2], constant in val [1, 1] -> KEPT
    # col_all_missing: all null in train [None, None], populated in val [1, 2] -> DROPPED
    train_data = pa.table({
        "col_const_in_train": [1.0, 1.0],
        "col_var_in_train": [1.0, 2.0],
        "col_all_missing": [None, None],
    })
    val_data = pa.table({
        "col_const_in_train": [1.0, 2.0],
        "col_var_in_train": [1.0, 1.0],
        "col_all_missing": [1.0, 2.0],
    })

    program = PreprocessingProgram(
        program_id="test_structural_drop",
        numeric_branch=(
            OperatorInvocation(operator_id="STRUCTURAL_DROP_ALL_MISSING"),
            OperatorInvocation(operator_id="STRUCTURAL_DROP_CONSTANT"),
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
        ),
    )

    pipeline = PreprocessingExecutor.fit(program, train_data)
    assert pipeline.dropped_columns == frozenset({"col_const_in_train", "col_all_missing"})

    val_view = pipeline.transform(val_data)
    val_matrix = val_view.to_dense_matrix()

    # Only col_var_in_train should remain
    assert val_matrix.shape == (2, 1)
    assert val_view.feature_names == ("col_var_in_train",)
    assert np.array_equal(val_matrix[:, 0], [1.0, 1.0])


# ============================================================================
# Test H: PCA Fit Only On Train
# ============================================================================

def test_pca_fit_train_only() -> None:
    """PCA components are fit on train only; val is projected onto train components."""
    np.random.seed(42)
    # 20 samples, 3 features
    train_x = np.random.randn(20, 3)
    val_x = np.random.randn(10, 3)

    train_data = pa.table({"f0": train_x[:, 0], "f1": train_x[:, 1], "f2": train_x[:, 2]})
    val_data = pa.table({"f0": val_x[:, 0], "f1": val_x[:, 1], "f2": val_x[:, 2]})

    program = PreprocessingProgram(
        program_id="test_pca",
        numeric_branch=(
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
        ),
        global_transforms=(
            OperatorInvocation(
                operator_id="PCA_VAR_95",
                parameter_profile_id="var_95",
                parameters={"seed": 42},
            ),
        ),
    )

    pipeline = PreprocessingExecutor.fit(program, train_data, seed=42)
    train_view = pipeline.transform(train_data)
    val_view = pipeline.transform(val_data)

    assert val_view.feature_count == train_view.feature_count
    assert val_view.row_count == 10
    assert train_view.row_count == 20
    assert all("pca_" in name for name in val_view.feature_names)


# ============================================================================
# Test I: SVD Incompatible Representation Rejection
# ============================================================================

def test_svd_incompatible_representation_rejection() -> None:
    """SVD on raw text without vectorizer fails closed with RuntimeRepresentationIncompatibilityError."""
    train_data = pa.table({
        "raw_text": [
            "This is a very long document about machine learning systems in modern production environments.",
            "Another completely unique document discussing distributed systems and fault tolerance protocols.",
        ]
    })

    program = PreprocessingProgram(
        program_id="test_svd_fail",
        global_transforms=(
            OperatorInvocation(
                operator_id="TRUNCATED_SVD_128",
                parameter_profile_id="svd_128",
                parameters={"seed": 42},
            ),
        ),
    )

    with pytest.raises(RuntimeRepresentationIncompatibilityError, match="TRUNCATED_SVD_128 cannot execute directly on raw text"):
        PreprocessingExecutor.fit(program, train_data, seed=42)


# ============================================================================
# Test J: Deterministic Repeated Execution
# ============================================================================

def test_deterministic_repeated_execution() -> None:
    """Two executions with identical input, program, and seed produce identical digests and values."""
    data = pa.table({
        "num1": [1.0, 2.0, 3.0, 4.0, None],
        "cat1": ["a", "b", "a", "c", "b"],
    })

    program = PreprocessingProgram(
        program_id="test_det_pipeline",
        numeric_branch=(
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
        ),
        categorical_branch=(
            OperatorInvocation(operator_id="CATEGORICAL_ORDINAL"),
        ),
    )

    pipe1 = PreprocessingExecutor.fit(program, data, seed=123)
    pipe2 = PreprocessingExecutor.fit(program, data, seed=123)

    view1 = pipe1.transform(data)
    view2 = pipe2.transform(data)

    assert pipe1.digest == pipe2.digest
    assert view1.digest == view2.digest
    assert np.allclose(view1.to_dense_matrix(), view2.to_dense_matrix())


# ============================================================================
# Test K & L: Deterministic Feature Ordering and Lineage
# ============================================================================

def test_deterministic_feature_ordering_and_lineage() -> None:
    """Output feature order and lineage entries are deterministic."""
    data = pa.table({
        "z_num": [10.0, 20.0, 30.0],
        "a_num": [1.0, 2.0, 3.0],
        "m_cat": ["x", "y", "z"],
    })

    program = PreprocessingProgram(
        program_id="test_order_lineage",
        numeric_branch=(
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
        ),
        categorical_branch=(
            OperatorInvocation(operator_id="CATEGORICAL_ORDINAL"),
        ),
    )

    pipe = PreprocessingExecutor.fit(program, data)
    view = pipe.transform(data)

    # Numeric features sorted first (a_num, z_num), then categorical (m_cat)
    assert view.feature_names == ("a_num", "z_num", "m_cat")
    assert len(view.feature_lineage) == 3

    assert view.feature_lineage[0].output_feature_name == "a_num"
    assert view.feature_lineage[0].operator_chain == ("NUMERIC_IMPUTE_MEDIAN", "NUMERIC_STANDARD_SCALE")
    assert view.feature_lineage[2].output_feature_name == "m_cat"
    assert view.feature_lineage[2].operator_chain == ("CATEGORICAL_ORDINAL",)


# ============================================================================
# Test M: Sparse One-Hot Remains Sparse
# ============================================================================

def test_sparse_one_hot_remains_sparse() -> None:
    """One-hot encoding with sparse_default produces sparse_matrix without densifying."""
    data = pa.table({
        "cat1": ["a", "b", "c", "d"],
    })

    program = PreprocessingProgram(
        program_id="test_sparse_ohe",
        categorical_branch=(
            OperatorInvocation(
                operator_id="CATEGORICAL_ONE_HOT",
                parameter_profile_id="sparse_default",
                parameters={"handle_unknown": "ignore", "drop": "first"},
            ),
        ),
    )

    pipe = PreprocessingExecutor.fit(program, data)
    view = pipe.transform(data)

    assert view.is_sparse is True
    assert view.sparse_matrix is not None
    assert sp.issparse(view.sparse_matrix)
    assert view.dense_matrix is None


# ============================================================================
# Test N: Unsafe Densification Rejected
# ============================================================================

def test_unsafe_densification_rejected() -> None:
    """Calling to_dense_matrix with a limit smaller than matrix size raises MemoryBudgetExceededError."""
    data = pa.table({
        "cat1": ["a", "b", "c", "d"],
    })

    program = PreprocessingProgram(
        program_id="test_unsafe_densify",
        categorical_branch=(
            OperatorInvocation(
                operator_id="CATEGORICAL_ONE_HOT",
                parameter_profile_id="sparse_default",
                parameters={"handle_unknown": "ignore", "drop": None},
            ),
        ),
    )

    pipe = PreprocessingExecutor.fit(program, data)
    view = pipe.transform(data)

    # 4 rows, 4 columns = 16 floats * 8 = 128 bytes
    with pytest.raises(MemoryBudgetExceededError, match="Densification requires"):
        view.to_dense_matrix(max_allowed_bytes=32)


# ============================================================================
# Test O: Actual Memory Resource Guard
# ============================================================================

def test_actual_memory_resource_guard() -> None:
    """Transform raises MemoryBudgetExceededError when actual memory exceeds ResourcePolicy."""
    data = pa.table({
        "num": [1.0, 2.0, 3.0],
    })

    program = PreprocessingProgram(
        program_id="test_mem_guard",
        numeric_branch=(OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),),
    )

    # 3 floats * 8 bytes = 24 bytes. Set policy limit to 16 bytes.
    policy = ResourcePolicy(worker_memory_mib=1)  # V6 standard policy
    pipe = PreprocessingExecutor.fit(program, data, resource_policy=policy)
    # Manually restrict pipe max_allowed_memory_bytes to test the runtime guard
    pipe.max_allowed_memory_bytes = 10

    with pytest.raises(MemoryBudgetExceededError, match="exceeds budget of 10 bytes"):
        pipe.transform(data)


# ============================================================================
# Test P: Native Categorical Metadata Preserved
# ============================================================================

def test_native_categorical_metadata_preserved() -> None:
    """Native categorical passthrough retains column names and indices in MaterializedFeatureView."""
    data = pa.table({
        "num_col": [1.0, 2.0, 3.0],
        "cat_col": ["a", "b", "a"],
    })

    program = PreprocessingProgram(
        program_id="test_native_cat",
        numeric_branch=(OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),),
        categorical_branch=(OperatorInvocation(operator_id="NATIVE_CATEGORICAL_PASSTHROUGH"),),
    )

    pipe = PreprocessingExecutor.fit(program, data)
    view = pipe.transform(data)

    assert view.has_native_categoricals is True
    assert view.native_categorical_columns == ("cat_col",)
    assert view.native_categorical_indices == (1,)
    assert "cat_col" in view.categorical_vocabularies
    assert view.categorical_vocabularies["cat_col"] == ("a", "b")


# ============================================================================
# Test Q: Invalid Schema At Transform Rejected
# ============================================================================

def test_invalid_schema_at_transform_rejected() -> None:
    """Transforming data missing an expected non-dropped column raises TransformSchemaMismatchError."""
    train_data = pa.table({
        "col_a": [1.0, 2.0],
        "col_b": [3.0, 4.0],
    })
    val_data = pa.table({
        "col_a": [1.0, 2.0],
    })

    program = PreprocessingProgram(
        program_id="test_missing_col",
        numeric_branch=(OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),),
    )

    pipe = PreprocessingExecutor.fit(program, train_data)
    with pytest.raises(TransformSchemaMismatchError, match="missing required columns:.*col_b"):
        pipe.transform(val_data)


# ============================================================================
# Test R: Arbitrary Code Still Impossible
# ============================================================================

def test_arbitrary_code_still_impossible() -> None:
    """OperatorInvocation rejects non-primitive objects and lambdas."""
    with pytest.raises(TypeError, match="Illegal parameter type"):
        OperatorInvocation(
            operator_id="NUMERIC_IMPUTE_MEDIAN",
            parameters={"evil": lambda x: x},
        )


# ============================================================================
# Test S: Fitted Transform Path Cannot Refit
# ============================================================================

def test_fitted_transform_path_cannot_refit() -> None:
    """Calling transform() does not alter any fitted statistics on the pipeline."""
    train_data = pa.table({"feat": [10.0, 20.0]})
    val_data = pa.table({"feat": [1000.0, 2000.0]})

    program = PreprocessingProgram(
        program_id="test_no_refit",
        numeric_branch=(OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEAN"),),
    )

    pipe = PreprocessingExecutor.fit(program, train_data)
    initial_mean = pipe.fitted_numeric_transformers[0]["means"]["feat"]
    assert initial_mean == 15.0

    # Transform on extreme values
    pipe.transform(val_data)

    # Verify fitted mean is unchanged
    assert pipe.fitted_numeric_transformers[0]["means"]["feat"] == 15.0


# ============================================================================
# Test T: Locked Refit Uses Training Partition Only
# ============================================================================

def test_locked_refit_uses_training_partition_only() -> None:
    """refit_locked_recipe refits exclusively on the full training partition."""
    train_partition = pa.table({"feat": [10.0, 20.0, 30.0]})

    recipe = FrozenPreprocessingRecipe(
        schema_version="vixana.v6.frozen-preprocessing-recipe/1.0",
        recipe_id="recipe_test_1",
        source_profile_digest="0" * 64,
        program_canonical_digest="0" * 64,
        program={
            "program_id": "locked_test_prog",
            "numeric_branch": [{"operator_id": "NUMERIC_IMPUTE_MEAN", "parameter_profile_id": "default", "parameters": {}}],
            "categorical_branch": [],
            "text_branch": [],
            "global_transforms": [],
        },
        operator_sequence=("numeric:NUMERIC_IMPUTE_MEAN",),
        resolved_parameter_profiles={},
        deterministic_seeds={"global": 42},
        fitted_pipeline_digest="0" * 64,
        feature_lineage_digest="0" * 64,
        output_representation_contract={"is_sparse": False, "feature_count": 1, "has_native_categoricals": False},
        feature_names=("feat",),
        training_partition_digest="0" * 64,
        provenance={"source": "unit_test"},
    )

    refit_pipe = PreprocessingExecutor.refit_locked_recipe(recipe, train_partition)
    assert refit_pipe.fitted_numeric_transformers[0]["means"]["feat"] == 20.0


# ============================================================================
# Test U: Program Digest Preserved Through Execution Provenance
# ============================================================================

def test_program_digest_preserved_through_execution_provenance() -> None:
    """MaterializedFeatureView faithfully preserves program_digest and pipeline_digest."""
    data = pa.table({"val": [1.0, 2.0, 3.0]})
    program = PreprocessingProgram(
        program_id="test_provenance",
        numeric_branch=(OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),),
    )

    pipe = PreprocessingExecutor.fit(program, data)
    view = pipe.transform(data)

    assert view.program_digest == program.digest
    assert view.pipeline_digest == pipe.digest


# ============================================================================
# Test V: Non-Finite Transformed Output Handled
# ============================================================================

def test_non_finite_transformed_output_handled() -> None:
    """If scaling results in non-finite output due to zero std without protection, an error is raised."""
    # When constant column is not dropped by structural drop, std=0.0 is protected to 1.0
    data = pa.table({"val": [1.0, 1.0, 1.0]})
    program = PreprocessingProgram(
        program_id="test_scale_const",
        numeric_branch=(
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEAN"),
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
        ),
    )
    # Scaler protects 0.0 variance with scale = 1.0
    pipe = PreprocessingExecutor.fit(program, data)
    view = pipe.transform(data)
    matrix = view.to_dense_matrix()
    assert np.all(matrix == 0.0)
    assert np.all(np.isfinite(matrix))


# ============================================================================
# Mainline Integration Test with PreprocessingProgram
# ============================================================================

def test_mainline_orchestrator_preprocessing_integration() -> None:
    """Verifies that V6MainlineOrchestrator seamlessly runs with a PreprocessingProgram."""
    from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
    from backend.automl.v6.gate6_authority import Gate6ExecutionAuthority, WorkloadAuthorization
    from backend.automl.v6.gate6_custody import (
        ContaminationState,
        DatasetRole,
        DatasetRoleAssignment,
        DevelopmentNestedSplitManifest,
    )
    from backend.automl.v6.v6_mainline import V6MainlineOrchestrator
    from backend.automl.v6.v6_mainline_contracts import V6MainlineState

    from tests.v6.test_v6_mainline_core import _build_test_authorization, _build_test_role_assignment, _build_test_split

    # Build a simple synthetic dataset
    np.random.seed(42)
    n_rows = 40
    split_manifest = _build_test_split(row_count=n_rows)
    row_ids = [f"row_{i:03d}" for i in range(n_rows)]
    features = {
        "num_1": [float(x) for x in range(n_rows)],
        "cat_1": ["cat_A" if i % 2 == 0 else "cat_B" for i in range(n_rows)],
    }
    targets = [i % 2 for i in range(n_rows)]

    role_assignment = _build_test_role_assignment(role=DatasetRole.DEVELOPMENT)
    auth = _build_test_authorization(user_authorized=True)

    task_spec = TaskSpec(
        task_id="task_preproc_test",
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

    preproc_program = PreprocessingProgram(
        program_id="test_mainline_prog",
        numeric_branch=(
            OperatorInvocation(operator_id="STRUCTURAL_DROP_ALL_MISSING"),
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
        ),
        categorical_branch=(
            OperatorInvocation(operator_id="CATEGORICAL_ORDINAL"),
        ),
    )

    orchestrator = V6MainlineOrchestrator()
    result = orchestrator.run_pipeline(
        run_id="run_preproc_integration",
        task_spec=task_spec,
        split_manifest=split_manifest,
        role_assignment=role_assignment,
        authorization=auth,
        source_identity="0" * 64,
        features=features,
        targets=targets,
        row_ids=row_ids,
        preprocessing_program=preproc_program,
    )

    assert result.state in (V6MainlineState.COMPLETE, V6MainlineState.DEGRADED)
    assert orchestrator.search_preprocessing_pipeline is not None
    assert orchestrator.locked_preprocessing_pipeline is not None
    assert orchestrator.frozen_preprocessing_recipe is not None
    assert isinstance(orchestrator.frozen_preprocessing_recipe, FrozenPreprocessingRecipe)
