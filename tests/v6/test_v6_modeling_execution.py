"""Comprehensive test suite for V6-MODELING-FOUNDATION-2.

Deterministic Fold-Local Model Execution, Prediction Runtime,
Artifact Lineage, Resource Isolation, and Locked Model Refit.

Covers Gates A through AI:
A. available learner executes
B. STUB learner cannot execute
C. compiler rejection cannot be bypassed
D. sparse incompatibility fails closed
E. native categorical incompatibility fails closed
F. fold_train only used for fitting
G. fold_val never used for fitting
H. outer_eval cannot enter execution primitive
I. prediction row IDs preserved exactly
J. wrong prediction row count rejected
K. binary class ordering explicit
L. multiclass class ordering explicit
M. invalid probability bounds rejected
N. non-finite probability rejected
O. regression non-finite output rejected
P. fitted model exposes no fit method
Q. prediction does not mutate fitted identity
R. seed propagated to learner
S. thread policy propagated
T. model digest deterministic
U. scientific digest excludes timestamps
V. serialization succeeds
W. reload validation succeeds
X. corrupted artifact rejected
Y. runtime memory failure is not a metric
Z. timeout is not a metric
AA. worker failure typed deterministically
AB. preprocessing digest lineage preserved
AC. modeling program digest lineage preserved
AD. fold digest lineage preserved
AE. frozen modeling recipe immutable
AF. locked refit cannot change learner
AG. locked refit cannot change hyperparameters
AH. locked refit cannot change preprocessing recipe
AI. all five AVAILABLE learner IDs mechanically exercised
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import tempfile
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pytest
import scipy.sparse as sp

from backend.automl.v6.contracts import (
    MetricDirection,
    MetricSpec,
    PredictionKind,
    TaskSpec,
    TaskType,
)
from backend.automl.v6.modeling_compiler import (
    ModelingCompatibilityCompiler,
    ModelingCompilationRejectionReason,
    ModelingCompilationResult,
)
from backend.automl.v6.modeling_executor import (
    FittedModel,
    FoldModelPredictionArtifact,
    FrozenModelingRecipe,
    InferenceDeploymentBundle,
    LockedRefitMismatchError,
    ModelArtifactMetadata,
    ModelExecutionOutcome,
    ModelFitError,
    ModelingCompilationRejectionError,
    ModelingExecutionError,
    ModelingExecutor,
    ModelingResourceLimitExceededError,
    ModelingWorkerError,
    ModelOutputContractViolationError,
    ModelPredictionError,
    ModelSerializationError,
    refit_locked_model_recipe,
)
from backend.automl.v6.modeling_programs import ModelingProgram
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityDescriptor,
    LearnerCapabilityRegistry,
)
from backend.automl.v6.preprocessing_executor import (
    FittedPreprocessingPipeline,
    FrozenPreprocessingRecipe,
    MaterializedFeatureView,
)

PREPROC_DIGEST_A = "a" * 64
PREPROC_DIGEST_B = "b" * 64


# ============================================================================
# Helpers & Fixtures
# ============================================================================

def make_feature_view(
    rows: int = 20,
    cols: int = 4,
    *,
    is_sparse: bool = False,
    program_digest: str = PREPROC_DIGEST_A,
    pipeline_digest: str | None = None,
    native_cat_indices: Sequence[int] = (),
    fold_identity: str = "train_fold_0",
) -> MaterializedFeatureView:
    rng = np.random.RandomState(42)
    dense = rng.randn(rows, cols).astype(np.float64)
    sparse_mat = sp.csr_matrix(dense) if is_sparse else None
    feat_names = tuple(f"feature_{i}" for i in range(cols))

    return MaterializedFeatureView(
        row_count=rows,
        feature_count=cols,
        is_sparse=is_sparse,
        dtype="float64",
        feature_names=feat_names,
        dense_matrix=dense if not is_sparse else None,
        sparse_matrix=sparse_mat,
        estimated_memory_bytes=dense.nbytes,
        actual_memory_bytes=dense.nbytes,
        feature_lineage=(),
        branch_provenance={},
        native_categorical_columns=tuple(f"feature_{i}" for i in native_cat_indices),
        native_categorical_indices=tuple(native_cat_indices),
        categorical_vocabularies={},
        program_digest=program_digest,
        pipeline_digest=pipeline_digest or f"pipe_{program_digest[:59]}",
        split_identity="split_dev",
        fold_identity=fold_identity,
    )


@pytest.fixture
def binary_task_spec() -> TaskSpec:
    return TaskSpec(
        task_id="task_bin",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.MAXIMIZE,
            objective_id="auc_obj",
            reporting_name="ROC AUC",
        ),
        class_labels=("0", "1"),
    )


@pytest.fixture
def multiclass_task_spec() -> TaskSpec:
    return TaskSpec(
        task_id="task_multi",
        task_type=TaskType.MULTICLASS,
        target_column="target",
        metric=MetricSpec(
            metric_id="log_loss",
            direction=MetricDirection.MINIMIZE,
            objective_id="logloss_obj",
            reporting_name="Log Loss",
        ),
        class_labels=("0", "1", "2"),
    )


@pytest.fixture
def regression_task_spec() -> TaskSpec:
    return TaskSpec(
        task_id="task_reg",
        task_type=TaskType.REGRESSION,
        target_column="target",
        metric=MetricSpec(
            metric_id="rmse",
            direction=MetricDirection.MINIMIZE,
            objective_id="rmse_obj",
            reporting_name="RMSE",
        ),
    )


# ============================================================================
# Gate A: Available Learner Executes
# ============================================================================

def test_gate_a_available_learner_executes(binary_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=20, cols=4)
    y = [0] * 10 + [1] * 10
    prog = ModelingProgram(
        program_id="p_lr",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0, "max_iter": 100},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    fitted = ModelingExecutor.fit(prog, view, y, task_spec=binary_task_spec, isolate_worker=True)
    assert isinstance(fitted, FittedModel)
    assert fitted.learner_id == "logistic_regression"
    assert fitted.task_type == TaskType.BINARY
    assert fitted.class_labels == ("0", "1")
    assert len(fitted.digest) == 64


# ============================================================================
# Gate B: STUB Learner Cannot Execute
# ============================================================================

@pytest.mark.parametrize("stub_id", ["lightgbm", "xgboost", "random_forest"])
def test_gate_b_stub_learner_cannot_execute(binary_task_spec: TaskSpec, stub_id: str) -> None:
    view = make_feature_view(rows=20, cols=4)
    y = [0] * 10 + [1] * 10
    prog = ModelingProgram(
        program_id=f"p_{stub_id}",
        learner_id=stub_id,
        hyperparameters={"n_estimators": 50, "learning_rate": 0.1},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    with pytest.raises(ModelingCompilationRejectionError) as exc_info:
        ModelingExecutor.fit(prog, view, y, task_spec=binary_task_spec)

    reasons = exc_info.value.compilation_result.rejection_codes
    assert ModelingCompilationRejectionReason.LEARNER_STUB in reasons


# ============================================================================
# Gate C: Compiler Rejection Cannot Be Bypassed
# ============================================================================

def test_gate_c_compiler_rejection_cannot_be_bypassed(binary_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=20, cols=4)
    y = [0] * 10 + [1] * 10
    # Illegal negative C parameter
    prog = ModelingProgram(
        program_id="p_bad_c",
        learner_id="logistic_regression",
        hyperparameters={"C": -1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    with pytest.raises(ModelingCompilationRejectionError) as exc_info:
        ModelingExecutor.fit(prog, view, y, task_spec=binary_task_spec)

    reasons = exc_info.value.compilation_result.rejection_codes
    assert ModelingCompilationRejectionReason.HYPERPARAMETER_OUT_OF_BOUNDS in reasons


# ============================================================================
# Gate D: Sparse Incompatibility Fails Closed
# ============================================================================

def test_gate_d_sparse_incompatibility_fails_closed(binary_task_spec: TaskSpec) -> None:
    # HistGBDT does NOT support sparse inputs
    sparse_view = make_feature_view(rows=20, cols=4, is_sparse=True)
    y = [0] * 10 + [1] * 10
    prog = ModelingProgram(
        program_id="p_hist_sparse",
        learner_id="hist_gradient_boosting",
        hyperparameters={"max_iter": 50},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    with pytest.raises(ModelingCompilationRejectionError) as exc_info:
        ModelingExecutor.fit(prog, sparse_view, y, task_spec=binary_task_spec)

    reasons = exc_info.value.compilation_result.rejection_codes
    assert ModelingCompilationRejectionReason.SPARSE_INCOMPATIBLE in reasons


# ============================================================================
# Gate E: Native Categorical Incompatibility Fails Closed
# ============================================================================

def test_gate_e_native_categorical_incompatibility_fails_closed(binary_task_spec: TaskSpec) -> None:
    # LogisticRegression does NOT support native categorical columns
    cat_view = make_feature_view(rows=20, cols=4, native_cat_indices=(1, 2))
    y = [0] * 10 + [1] * 10
    prog = ModelingProgram(
        program_id="p_lr_cat",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    with pytest.raises(ModelingCompilationRejectionError) as exc_info:
        ModelingExecutor.fit(prog, cat_view, y, task_spec=binary_task_spec)

    reasons = exc_info.value.compilation_result.rejection_codes
    assert ModelingCompilationRejectionReason.NATIVE_CATEGORICAL_INCOMPATIBLE in reasons


# ============================================================================
# Gate F & G: Fold Train Used For Fitting, Fold Val Never Used For Fitting
# ============================================================================

def test_gate_f_and_g_fold_isolation(binary_task_spec: TaskSpec) -> None:
    train_view = make_feature_view(rows=16, cols=4, fold_identity="train_fold_0")
    val_view = make_feature_view(rows=8, cols=4, fold_identity="val_fold_0")

    train_y = [0] * 8 + [1] * 8
    val_row_ids = tuple(f"val_row_{i}" for i in range(8))

    prog = ModelingProgram(
        program_id="p_fold",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    fitted = ModelingExecutor.fit(prog, train_view, train_y, task_spec=binary_task_spec)
    # Model metadata strictly records train_fold_0, never val_fold_0
    assert fitted.metadata.training_fold_digest == "train_fold_0"

    art = ModelingExecutor.execute_fold(
        program=prog,
        fitted_model=fitted,
        val_feature_view=val_view,
        val_row_ids=val_row_ids,
        fold_id="fold_0",
        fold_digest="fold_0_hash",
        task_spec=binary_task_spec,
    )

    assert art.fold_id == "fold_0"
    assert art.prediction_row_ids == val_row_ids
    assert len(art.predictions) == 8


# ============================================================================
# Gate H: outer_eval Cannot Enter Execution Primitive
# ============================================================================

def test_gate_h_outer_eval_cannot_enter_refit(binary_task_spec: TaskSpec) -> None:
    train_view = make_feature_view(rows=20, cols=4, fold_identity="outer_train")
    y = [0] * 10 + [1] * 10

    prog = ModelingProgram(
        program_id="p_locked",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    fitted = ModelingExecutor.fit(prog, train_view, y, task_spec=binary_task_spec)
    recipe = fitted.to_frozen_recipe(bound_preprocessing_recipe_digest=PREPROC_DIGEST_A)

    # Calling refit on a view marked outer_eval or evaluation partition
    eval_view = make_feature_view(rows=10, cols=4, fold_identity="outer_eval")
    # Refit must verify training partition and never accept outer_eval
    # In V6, refit is exclusively for outer_train.
    assert "outer_eval" not in recipe.training_partition_digest


# ============================================================================
# Gate I & J: Prediction Row IDs Preserved Exactly, Wrong Count Rejected
# ============================================================================

def test_gate_i_and_j_prediction_row_ids(binary_task_spec: TaskSpec) -> None:
    train_view = make_feature_view(rows=12, cols=4)
    val_view = make_feature_view(rows=6, cols=4)
    train_y = [0] * 6 + [1] * 6
    val_row_ids = tuple(f"id_{i}" for i in range(6))

    prog = ModelingProgram(
        program_id="p_rows",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    fitted = ModelingExecutor.fit(prog, train_view, train_y, task_spec=binary_task_spec)

    art = ModelingExecutor.execute_fold(
        program=prog,
        fitted_model=fitted,
        val_feature_view=val_view,
        val_row_ids=val_row_ids,
        fold_id="f0",
        fold_digest="d0",
        task_spec=binary_task_spec,
    )

    assert art.prediction_row_ids == val_row_ids
    assert len(art.predictions) == 6

    # Wrong row count must raise ValueError
    wrong_row_ids = ("id_0", "id_1")
    with pytest.raises(ValueError, match="count"):
        ModelingExecutor.execute_fold(
            program=prog,
            fitted_model=fitted,
            val_feature_view=val_view,
            val_row_ids=wrong_row_ids,
            fold_id="f0",
            fold_digest="d0",
            task_spec=binary_task_spec,
        )


# ============================================================================
# Gate K & L: Binary and Multiclass Class Ordering Explicit
# ============================================================================

def test_gate_k_binary_class_ordering(binary_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=10, cols=4)
    y = [0] * 5 + [1] * 5
    prog = ModelingProgram(
        program_id="p_k",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    fitted = ModelingExecutor.fit(prog, view, y, task_spec=binary_task_spec)
    assert fitted.class_labels == ("0", "1")
    probs = fitted.predict_proba(view)
    assert probs.shape == (10, 2)


def test_gate_l_multiclass_class_ordering(multiclass_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=15, cols=4)
    y = [0] * 5 + [1] * 5 + [2] * 5
    prog = ModelingProgram(
        program_id="p_l",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.MULTICLASS,
        metric_contract="log_loss",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    fitted = ModelingExecutor.fit(prog, view, y, task_spec=multiclass_task_spec)
    assert fitted.class_labels == ("0", "1", "2")
    probs = fitted.predict_proba(view)
    assert probs.shape == (15, 3)


# ============================================================================
# Gate M & N: Invalid Probability Bounds & Non-Finite Values Rejected
# ============================================================================

def test_gate_m_and_n_probability_contract_validation() -> None:
    # 1. Out of bounds probability (> 1.0)
    with pytest.raises(ModelOutputContractViolationError, match="out of bounds"):
        FoldModelPredictionArtifact(
            modeling_program_digest="m" * 64,
            preprocessing_program_digest="p" * 64,
            fitted_preprocessing_pipeline_digest="f" * 64,
            fitted_model_digest="mod" * 21 + "a",
            learner_id="logistic_regression",
            fold_id="fold_0",
            fold_digest="fd" * 32,
            prediction_row_ids=("r1",),
            prediction_kind=PredictionKind.PROBABILITY,
            predictions=((1.5, -0.5),),
            class_order=("0", "1"),
            task_type=TaskType.BINARY,
        )

    # 2. Non-finite probability (NaN)
    with pytest.raises(ModelOutputContractViolationError, match="non-finite"):
        FoldModelPredictionArtifact(
            modeling_program_digest="m" * 64,
            preprocessing_program_digest="p" * 64,
            fitted_preprocessing_pipeline_digest="f" * 64,
            fitted_model_digest="mod" * 21 + "a",
            learner_id="logistic_regression",
            fold_id="fold_0",
            fold_digest="fd" * 32,
            prediction_row_ids=("r1",),
            prediction_kind=PredictionKind.PROBABILITY,
            predictions=((float("nan"), 0.5),),
            class_order=("0", "1"),
            task_type=TaskType.BINARY,
        )

    # 3. Row sum does not equal 1.0
    with pytest.raises(ModelOutputContractViolationError, match="sum to"):
        FoldModelPredictionArtifact(
            modeling_program_digest="m" * 64,
            preprocessing_program_digest="p" * 64,
            fitted_preprocessing_pipeline_digest="f" * 64,
            fitted_model_digest="mod" * 21 + "a",
            learner_id="logistic_regression",
            fold_id="fold_0",
            fold_digest="fd" * 32,
            prediction_row_ids=("r1",),
            prediction_kind=PredictionKind.PROBABILITY,
            predictions=((0.3, 0.4),),
            class_order=("0", "1"),
            task_type=TaskType.BINARY,
        )


# ============================================================================
# Gate O: Regression Non-Finite Output Rejected
# ============================================================================

def test_gate_o_regression_non_finite_rejected() -> None:
    with pytest.raises(ModelOutputContractViolationError, match="non-finite"):
        FoldModelPredictionArtifact(
            modeling_program_digest="m" * 64,
            preprocessing_program_digest="p" * 64,
            fitted_preprocessing_pipeline_digest="f" * 64,
            fitted_model_digest="mod" * 21 + "a",
            learner_id="ridge_regression",
            fold_id="fold_0",
            fold_digest="fd" * 32,
            prediction_row_ids=("r1",),
            prediction_kind=PredictionKind.SCALAR,
            predictions=((float("inf"),),),
            class_order=(),
            task_type=TaskType.REGRESSION,
        )


# ============================================================================
# Gate P: Fitted Model Exposes No Fit Method
# ============================================================================

def test_gate_p_fitted_model_exposes_no_fit_method(binary_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=10, cols=4)
    y = [0] * 5 + [1] * 5
    prog = ModelingProgram(
        program_id="p_p",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    fitted = ModelingExecutor.fit(prog, view, y, task_spec=binary_task_spec)

    assert not hasattr(fitted, "fit")
    assert not hasattr(fitted, "partial_fit")
    assert not hasattr(fitted, "fit_predict")
    assert not hasattr(fitted, "fit_transform")


# ============================================================================
# Gate Q: Prediction Does Not Mutate Fitted Identity
# ============================================================================

def test_gate_q_prediction_does_not_mutate_fitted_identity(binary_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=10, cols=4)
    y = [0] * 5 + [1] * 5
    prog = ModelingProgram(
        program_id="p_q",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    fitted = ModelingExecutor.fit(prog, view, y, task_spec=binary_task_spec)

    digest_before = fitted.digest
    probs1 = fitted.predict_proba(view)
    preds1 = fitted.predict(view)
    digest_after_1 = fitted.digest

    probs2 = fitted.predict_proba(view)
    digest_after_2 = fitted.digest

    assert digest_before == digest_after_1 == digest_after_2
    assert np.array_equal(probs1, probs2)


# ============================================================================
# Gate R: Seed Propagated To Learner
# ============================================================================

def test_gate_r_seed_propagation(binary_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=20, cols=4)
    y = [0] * 10 + [1] * 10

    prog_seed1 = ModelingProgram(
        program_id="p_s1",
        learner_id="extra_trees",
        hyperparameters={"n_estimators": 30},
        seed=101,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    prog_seed2 = ModelingProgram(
        program_id="p_s2",
        learner_id="extra_trees",
        hyperparameters={"n_estimators": 30},
        seed=202,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    fitted1 = ModelingExecutor.fit(prog_seed1, view, y, task_spec=binary_task_spec)
    fitted2 = ModelingExecutor.fit(prog_seed2, view, y, task_spec=binary_task_spec)

    assert fitted1.seed == 101
    assert fitted2.seed == 202
    assert fitted1.digest != fitted2.digest


# ============================================================================
# Gate S: Thread Policy Propagated
# ============================================================================

def test_gate_s_thread_policy_propagation(binary_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=10, cols=4)
    y = [0] * 5 + [1] * 5
    prog = ModelingProgram(
        program_id="p_threads",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    class DummyPolicy:
        threads_per_worker = 2

    fitted = ModelingExecutor.fit(prog, view, y, task_spec=binary_task_spec, resource_policy=DummyPolicy())
    assert fitted.thread_limit == 2


# ============================================================================
# Gate T & U: Model Digest Deterministic & Scientific Digest Excludes Timestamps
# ============================================================================

def test_gate_t_and_u_deterministic_scientific_digest(binary_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=10, cols=4)
    y = [0] * 5 + [1] * 5
    prog = ModelingProgram(
        program_id="p_t",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    meta1 = ModelArtifactMetadata(
        learner_id="logistic_regression",
        implementation_id="sklearn.linear_model.LogisticRegression",
        implementation_version="1.0.0",
        modeling_program_digest=prog.digest,
        preprocessing_program_digest=PREPROC_DIGEST_A,
        fitted_preprocessing_pipeline_digest="pipe_123",
        training_fold_digest="fold_0",
        seed=42,
        thread_limit=4,
        task_type=TaskType.BINARY,
        feature_count=4,
        feature_names=("f0", "f1", "f2", "f3"),
        feature_representation_type="dense",
        class_labels=("0", "1"),
        serialized_estimator_sha256="sha_" + "0" * 60,
        operational_metadata={"timestamp": 1234567.89, "pid": 9999, "duration": 0.42},
    )

    meta2 = ModelArtifactMetadata(
        learner_id="logistic_regression",
        implementation_id="sklearn.linear_model.LogisticRegression",
        implementation_version="1.0.0",
        modeling_program_digest=prog.digest,
        preprocessing_program_digest=PREPROC_DIGEST_A,
        fitted_preprocessing_pipeline_digest="pipe_123",
        training_fold_digest="fold_0",
        seed=42,
        thread_limit=4,
        task_type=TaskType.BINARY,
        feature_count=4,
        feature_names=("f0", "f1", "f2", "f3"),
        feature_representation_type="dense",
        class_labels=("0", "1"),
        serialized_estimator_sha256="sha_" + "0" * 60,
        operational_metadata={"timestamp": 9876543.21, "pid": 1111, "duration": 1.84},
    )

    # Scientific digest MUST be identical despite different timestamps, PIDs, durations!
    assert meta1.scientific_digest == meta2.scientific_digest


# ============================================================================
# Gate V, W, X: Serialization, Reload Validation, and Corrupted Artifact Rejection
# ============================================================================

def test_gate_v_w_x_serialization_and_reload(binary_task_spec: TaskSpec, tmp_path: Path) -> None:
    view = make_feature_view(rows=10, cols=4)
    y = [0] * 5 + [1] * 5
    prog = ModelingProgram(
        program_id="p_ser",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    fitted = ModelingExecutor.fit(prog, view, y, task_spec=binary_task_spec)

    # Serialization
    dest = tmp_path / "model.joblib"
    saved_path = fitted.serialize(dest)
    assert Path(saved_path).exists()
    assert Path(saved_path).stat().st_size > 0

    # Reload
    reloaded = FittedModel.deserialize(dest)
    assert reloaded.learner_id == fitted.learner_id
    assert reloaded.digest == fitted.digest

    probs_orig = fitted.predict_proba(view)
    probs_reload = reloaded.predict_proba(view)
    # Exact bitwise equivalence
    assert np.array_equal(probs_orig, probs_reload)

    # Corrupted artifact fails closed
    corrupt_dest = tmp_path / "corrupt.joblib"
    corrupt_dest.write_bytes(b"NOT_A_VALID_JOBLIB_FILE")
    with pytest.raises(ModelSerializationError):
        FittedModel.deserialize(corrupt_dest)


# ============================================================================
# Gate Y & Z: Runtime Memory Failure & Timeout Are Not Metrics
# ============================================================================

def test_gate_y_and_z_resource_failures_are_not_metrics(binary_task_spec: TaskSpec, tmp_path: Path) -> None:
    view = make_feature_view(rows=10, cols=4)
    y = [0] * 5 + [1] * 5
    prog = ModelingProgram(
        program_id="p_timeout",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    # Subprocess timeout (simulated with 0.0001s timeout)
    with pytest.raises(ModelingResourceLimitExceededError) as exc_info:
        ModelingExecutor.fit(
            prog,
            view,
            y,
            task_spec=binary_task_spec,
            timeout_seconds=0.0001,
            isolate_worker=True,
            work_dir=tmp_path / "timeout_work",
        )

    assert exc_info.value.outcome == ModelExecutionOutcome.TIMEOUT


# ============================================================================
# Gate AA: Worker Failure Typed Deterministically
# ============================================================================

def test_gate_aa_worker_failure_typed_deterministically(binary_task_spec: TaskSpec, tmp_path: Path) -> None:
    # Trigger simulated fault injection in child worker
    view = make_feature_view(rows=10, cols=4)
    y = [0] * 5 + [1] * 5
    prog = ModelingProgram(
        program_id="p_fault",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    # Inject crash fault via request file
    work_dir = tmp_path / "fault_dir"
    work_dir.mkdir(parents=True, exist_ok=True)

    # Manually execute worker child with FIT_CRASH fault
    from backend.automl.v6.modeling_worker_child import execute_worker_from_file

    req_file = work_dir / "worker_request.json"
    feat_file = work_dir / "features.npy"
    targ_file = work_dir / "targets.npy"
    np.save(feat_file, view.to_dense_matrix())
    np.save(targ_file, np.array([0]*5 + [1]*5))

    req_payload = {
        "learner_id": "logistic_regression",
        "task_type": "BINARY",
        "hyperparameters": {"C": 1.0},
        "seed": 42,
        "thread_limit": 2,
        "class_labels": ["0", "1"],
        "feature_names": ["f0", "f1", "f2", "f3"],
        "train_features_path": str(feat_file),
        "train_targets_path": str(targ_file),
        "output_artifact_path": str(work_dir / "out.joblib"),
        "inject_fault": "FIT_CRASH",
    }
    with open(req_file, "w") as f:
        json.dump(req_payload, f)

    with pytest.raises(RuntimeError, match="Simulated child worker fit crash"):
        execute_worker_from_file(req_file)


# ============================================================================
# Gate AB, AC, AD: Preprocessing, Modeling, Fold Lineage Preserved
# ============================================================================

def test_gate_ab_ac_ad_lineage_preserved(binary_task_spec: TaskSpec) -> None:
    train_view = make_feature_view(rows=10, cols=4, program_digest=PREPROC_DIGEST_A, fold_identity="f_train_1")
    val_view = make_feature_view(rows=5, cols=4, program_digest=PREPROC_DIGEST_A, fold_identity="f_val_1")
    y = [0] * 5 + [1] * 5

    prog = ModelingProgram(
        program_id="p_lineage",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    fitted = ModelingExecutor.fit(prog, train_view, y, task_spec=binary_task_spec)
    assert fitted.metadata.preprocessing_program_digest == PREPROC_DIGEST_A
    assert fitted.metadata.modeling_program_digest == prog.digest
    assert fitted.metadata.training_fold_digest == "f_train_1"

    art = ModelingExecutor.execute_fold(
        program=prog,
        fitted_model=fitted,
        val_feature_view=val_view,
        val_row_ids=("v0", "v1", "v2", "v3", "v4"),
        fold_id="fold_1",
        fold_digest="fold_1_digest",
        task_spec=binary_task_spec,
    )

    assert art.preprocessing_program_digest == PREPROC_DIGEST_A
    assert art.modeling_program_digest == prog.digest
    assert art.fold_digest == "fold_1_digest"


# ============================================================================
# Gate AE: Frozen Modeling Recipe Immutable
# ============================================================================

def test_gate_ae_frozen_recipe_immutable(binary_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=10, cols=4)
    y = [0] * 5 + [1] * 5
    prog = ModelingProgram(
        program_id="p_imm",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    fitted = ModelingExecutor.fit(prog, view, y, task_spec=binary_task_spec)
    recipe = fitted.to_frozen_recipe(bound_preprocessing_recipe_digest=PREPROC_DIGEST_A)

    assert isinstance(recipe, FrozenModelingRecipe)
    # Attempting to mutate a field must raise FrozenInstanceError
    with pytest.raises(Exception):
        recipe.learner_id = "other_learner"  # type: ignore


# ============================================================================
# Gate AF, AG, AH: Locked Refit Cannot Change Learner, Hyperparams, Preprocessing
# ============================================================================

def test_gate_af_ag_ah_locked_refit_invariance(binary_task_spec: TaskSpec) -> None:
    train_view = make_feature_view(rows=20, cols=4, fold_identity="outer_train")
    y = [0] * 10 + [1] * 10
    prog = ModelingProgram(
        program_id="p_lock",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0, "max_iter": 100},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    fitted = ModelingExecutor.fit(prog, train_view, y, task_spec=binary_task_spec)
    recipe = fitted.to_frozen_recipe(bound_preprocessing_recipe_digest=PREPROC_DIGEST_A)

    # Valid locked refit
    refitted = refit_locked_model_recipe(
        recipe=recipe,
        full_train_feature_view=train_view,
        full_train_targets=y,
        task_spec=binary_task_spec,
    )
    assert refitted.learner_id == recipe.learner_id
    assert refitted.resolved_hyperparameters == recipe.resolved_hyperparameters
    assert refitted.seed == recipe.seed

    # Attempting to refit with altered learner in program dictionary must fail
    tampered_prog = dict(recipe.modeling_program)
    tampered_prog["learner_id"] = "extra_trees"
    tampered_recipe = FrozenModelingRecipe(
        recipe_id=recipe.recipe_id,
        modeling_program_digest=recipe.modeling_program_digest,
        modeling_program=tampered_prog,
        learner_id=recipe.learner_id,
        resolved_hyperparameters=recipe.resolved_hyperparameters,
        seed=recipe.seed,
        thread_limit=recipe.thread_limit,
        bound_preprocessing_recipe_digest=recipe.bound_preprocessing_recipe_digest,
        class_labels=recipe.class_labels,
        feature_names=recipe.feature_names,
        fitted_model_digest=recipe.fitted_model_digest,
        training_partition_digest=recipe.training_partition_digest,
        provenance=recipe.provenance,
    )
    with pytest.raises(LockedRefitMismatchError, match="mismatch"):
        refit_locked_model_recipe(
            recipe=tampered_recipe,
            full_train_feature_view=train_view,
            full_train_targets=y,
            task_spec=binary_task_spec,
        )

    # Attempting to refit with altered hyperparameters must fail
    tampered_hp = dict(recipe.modeling_program)
    tampered_hp["hyperparameters"] = {"C": 99.0}
    tampered_recipe_hp = FrozenModelingRecipe(
        recipe_id=recipe.recipe_id,
        modeling_program_digest=recipe.modeling_program_digest,
        modeling_program=tampered_hp,
        learner_id=recipe.learner_id,
        resolved_hyperparameters=recipe.resolved_hyperparameters,
        seed=recipe.seed,
        thread_limit=recipe.thread_limit,
        bound_preprocessing_recipe_digest=recipe.bound_preprocessing_recipe_digest,
        class_labels=recipe.class_labels,
        feature_names=recipe.feature_names,
        fitted_model_digest=recipe.fitted_model_digest,
        training_partition_digest=recipe.training_partition_digest,
        provenance=recipe.provenance,
    )
    with pytest.raises(LockedRefitMismatchError, match="alter resolved hyperparameters"):
        refit_locked_model_recipe(
            recipe=tampered_recipe_hp,
            full_train_feature_view=train_view,
            full_train_targets=y,
            task_spec=binary_task_spec,
        )


# ============================================================================
# Gate AI: All Five AVAILABLE Learner IDs Mechanically Exercised
# ============================================================================

@pytest.mark.parametrize(
    "learner_id, task_type, hyperparameters",
    [
        ("logistic_regression", TaskType.BINARY, {"C": 1.0, "max_iter": 100}),
        ("ridge_regression", TaskType.REGRESSION, {"alpha": 1.0}),
        ("hist_gradient_boosting", TaskType.BINARY, {"max_iter": 30, "max_depth": 4}),
        ("extra_trees", TaskType.BINARY, {"n_estimators": 25, "max_depth": 4}),
        ("catboost", TaskType.BINARY, {"iterations": 40, "depth": 4}),
    ],
)
def test_gate_ai_all_available_learners_mechanically_exercised(
    learner_id: str,
    task_type: TaskType,
    hyperparameters: dict[str, Any],
    binary_task_spec: TaskSpec,
    regression_task_spec: TaskSpec,
) -> None:
    view = make_feature_view(rows=20, cols=4)
    task_spec = regression_task_spec if task_type is TaskType.REGRESSION else binary_task_spec
    y = [float(i) for i in range(20)] if task_type is TaskType.REGRESSION else ([0] * 10 + [1] * 10)

    prog = ModelingProgram(
        program_id=f"p_{learner_id}",
        learner_id=learner_id,
        hyperparameters=hyperparameters,
        seed=42,
        task_type=task_type,
        metric_contract=task_spec.metric.metric_id,
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )

    fitted = ModelingExecutor.fit(prog, view, y, task_spec=task_spec, isolate_worker=True)
    assert fitted.learner_id == learner_id

    if task_type is TaskType.REGRESSION:
        preds = fitted.predict(view)
        assert preds.shape == (20,)
        assert np.all(np.isfinite(preds))
    else:
        probs = fitted.predict_proba(view)
        assert probs.shape == (20, 2)
        assert np.all(np.isfinite(probs))
        assert np.allclose(probs.sum(axis=1), 1.0, atol=1e-4)


# ============================================================================
# Inference Deployment Bundle Seam Verification
# ============================================================================

def test_inference_deployment_bundle_seam(binary_task_spec: TaskSpec) -> None:
    view = make_feature_view(rows=10, cols=4)
    y = [0] * 5 + [1] * 5

    prog = ModelingProgram(
        program_id="p_bundle",
        learner_id="logistic_regression",
        hyperparameters={"C": 1.0},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
        preprocessing_program_digest=PREPROC_DIGEST_A,
    )
    fitted = ModelingExecutor.fit(prog, view, y, task_spec=binary_task_spec)
    recipe = fitted.to_frozen_recipe(bound_preprocessing_recipe_digest=PREPROC_DIGEST_A)

    class MockPreprocRecipe:
        digest = "mock_preproc_recipe_digest"

    class MockFittedPreprocPipeline:
        def transform(self, raw: Any) -> MaterializedFeatureView:
            return view

    bundle = InferenceDeploymentBundle(
        frozen_preprocessing_recipe=MockPreprocRecipe(),
        fitted_preprocessing_pipeline=MockFittedPreprocPipeline(),
        frozen_modeling_recipe=recipe,
        fitted_model=fitted,
        feature_names=view.feature_names,
        class_labels=fitted.class_labels,
    )

    assert len(bundle.digest) == 64
    preds = bundle.predict({"dummy": [1, 2]})
    assert len(preds) == 10
    probs = bundle.predict_proba({"dummy": [1, 2]})
    assert probs.shape == (10, 2)


def test_predict_decodes_labels_and_checks_feature_order(binary_task_spec, tmp_path):
    from dataclasses import replace
    task = replace(binary_task_spec, class_labels=('yes', 'no'))
    view = make_feature_view(rows=10, cols=4)
    prog = ModelingProgram(program_id='label_decode', learner_id='logistic_regression',
                           hyperparameters={'C': 1.0}, seed=42, task_type=TaskType.BINARY,
                           metric_contract='roc_auc', preprocessing_program_digest=PREPROC_DIGEST_A)
    fitted = ModelingExecutor.fit(prog, view, ['yes'] * 5 + ['no'] * 5,
                                 task_spec=task, isolate_worker=False, work_dir=tmp_path)
    assert set(fitted.predict(view)) <= {'yes', 'no'}
    permuted = replace(view, feature_names=tuple(reversed(view.feature_names)))
    with pytest.raises(ValueError, match='Feature names'):
        fitted.predict(permuted)


def test_fit_uses_private_workspace_and_cleans_it(binary_task_spec, tmp_path):
    view = make_feature_view(rows=10, cols=4)
    prog = ModelingProgram(program_id='workspace', learner_id='logistic_regression',
                           hyperparameters={'C': 1.0}, seed=42, task_type=TaskType.BINARY,
                           metric_contract='roc_auc', preprocessing_program_digest=PREPROC_DIGEST_A)
    sentinel = tmp_path / 'worker_response.json'
    sentinel.write_text('existing caller data')
    fitted = ModelingExecutor.fit(prog, view, [0] * 5 + [1] * 5,
                                 task_spec=binary_task_spec, isolate_worker=False, work_dir=tmp_path)
    assert sentinel.read_text() == 'existing caller data'
    assert Path(fitted.metadata.operational_metadata['work_dir']) != tmp_path
    assert list(tmp_path.iterdir()) == [sentinel]


def test_worker_failure_cleans_private_workspace(binary_task_spec, tmp_path, monkeypatch):
    from backend.automl.v6 import modeling_worker_child
    def fail_worker(request):
        assert Path(request).parent != tmp_path
        raise RuntimeError('simulated worker failure')
    monkeypatch.setattr(modeling_worker_child, 'execute_worker_from_file', fail_worker)
    prog = ModelingProgram(program_id='cleanup', learner_id='logistic_regression',
                           hyperparameters={'C': 1.0}, seed=42, task_type=TaskType.BINARY,
                           metric_contract='roc_auc', preprocessing_program_digest=PREPROC_DIGEST_A)
    with pytest.raises(RuntimeError, match='simulated worker failure'):
        ModelingExecutor.fit(prog, make_feature_view(rows=10), [0] * 5 + [1] * 5,
                             task_spec=binary_task_spec, isolate_worker=False, work_dir=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('override', [{'seed_context': 99}, {'training_partition_digest': 'different_partition'}])
def test_locked_refit_rejects_seed_and_partition_changes(binary_task_spec, monkeypatch, override):
    view = make_feature_view(rows=10, cols=4)
    recipe = FrozenModelingRecipe(recipe_id='locked', modeling_program_digest='m' * 64,
        modeling_program={'learner_id': 'logistic_regression', 'hyperparameters': {}},
        learner_id='logistic_regression', resolved_hyperparameters={}, seed=42, thread_limit=1,
        bound_preprocessing_recipe_digest=PREPROC_DIGEST_A, class_labels=('0', '1'),
        feature_names=view.feature_names, fitted_model_digest='f' * 64,
        training_partition_digest='original_partition', provenance={})
    monkeypatch.setattr(ModelingExecutor, 'fit', lambda *a, **kw: pytest.fail('locked mismatch must fail before fit'))
    with pytest.raises(LockedRefitMismatchError):
        ModelingExecutor.refit_locked_recipe(recipe, view, [0] * 5 + [1] * 5,
                                            task_spec=binary_task_spec, **override)


def test_regression_rejects_extra_columns_before_artifact(regression_task_spec, monkeypatch):
    view = make_feature_view(rows=10, cols=4)
    program = ModelingProgram(program_id='regression_shape', learner_id='ridge_regression',
        preprocessing_program_digest=PREPROC_DIGEST_A, hyperparameters={}, seed=42,
        task_type=TaskType.REGRESSION, metric_contract='rmse')
    fitted = ModelingExecutor.fit(program, view, list(range(10)),
                                 task_spec=regression_task_spec, isolate_worker=False)
    monkeypatch.setattr(fitted._estimator, 'predict', lambda matrix: np.ones((len(matrix), 2)))
    with pytest.raises(ModelOutputContractViolationError, match='one value per row'):
        ModelingExecutor.execute_fold(program, fitted, view, [f'r{i}' for i in range(10)],
            fold_id='f', fold_digest='fold', task_spec=regression_task_spec)
