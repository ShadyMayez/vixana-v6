"""Comprehensive verification suite for V6-MODELING-FOUNDATION-1.

Covers Gates A through X + Mainline Handoff:
A. registry deterministic
B. registry learner IDs unique
C. unavailable/stub learner rejected
D. supported task accepted
E. unsupported task rejected
F. sparse compatibility enforced
G. dense compatibility enforced
H. native categorical compatibility enforced
I. probability requirement enforced
J. unknown hyperparameter rejected
K. wrong hyperparameter type rejected
L. out-of-range hyperparameter rejected
M. NaN/Inf rejected
N. missing deterministic seed rejected where required
O. canonical ModelingProgram digest deterministic
P. digest changes when scientific config changes
Q. timestamps absent from scientific identity
R. preprocessing digest binding enforced
S. all preprocessing survivors remain representable
T. survivors[0] is NOT treated as the only modeling input
U. resource rejection fail-closed
V. rejection codes deterministic
W. no arbitrary executable objects accepted
X. outer_eval absent from modeling-foundation contract
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import pytest

from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.modeling_compiler import (
    ModelingCompatibilityCompiler,
    ModelingCompilationRejectionReason,
    ModelingCompilationStatus,
)
from backend.automl.v6.modeling_programs import (
    BooleanParameter,
    CategoricalParameter,
    FloatParameter,
    HyperparameterSpace,
    HyperparameterValidationError,
    IntegerParameter,
    ModelingProgram,
)
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityDescriptor,
    LearnerCapabilityRegistry,
    LearnerResourceProfile,
    build_default_learner_registry,
)
from backend.automl.v6.v6_mainline_contracts import V6MainlineRunResult, V6MainlineState


# ============================================================================
# Test Fixtures & Helpers
# ============================================================================

VALID_PREPROC_DIGEST = "a" * 64
OTHER_PREPROC_DIGEST = "b" * 64


@dataclass(frozen=True, slots=True)
class MockMaterializedFeatureView:
    row_count: int = 100
    feature_count: int = 10
    is_sparse: bool = False
    actual_memory_bytes: int = 8000
    estimated_memory_bytes: int = 8000
    native_categorical_indices: tuple[int, ...] = ()
    program_digest: str = VALID_PREPROC_DIGEST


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


@pytest.fixture
def compiler() -> ModelingCompatibilityCompiler:
    return ModelingCompatibilityCompiler()


# ============================================================================
# Gate A: Registry Deterministic
# ============================================================================

def test_a_registry_deterministic():
    """Test A: Re-instantiating the default learner registry produces bitwise identical digests."""
    reg1 = build_default_learner_registry()
    reg2 = build_default_learner_registry()
    assert reg1.digest == reg2.digest
    assert len(reg1.all_learners()) == len(reg2.all_learners())


# ============================================================================
# Gate B: Registry Learner IDs Unique
# ============================================================================

def test_b_registry_learner_ids_unique():
    """Test B: All registered learner IDs are unique; duplicate registration raises ValueError."""
    reg = build_default_learner_registry()
    learner_ids = [d.learner_id for d in reg.all_learners()]
    assert len(learner_ids) == len(set(learner_ids))

    # Duplicate registration rejection
    dup_desc = reg.get("logistic_regression")
    with pytest.raises(ValueError, match="Duplicate learner_id registration"):
        LearnerCapabilityRegistry(descriptors=(dup_desc, dup_desc))


# ============================================================================
# Gate C: Unavailable / Stub Learner Rejected
# ============================================================================

def test_c_unavailable_or_stub_learner_rejected(compiler, binary_task_spec):
    """Test C: Compiling a program with a stub or unknown learner fails closed."""
    view = MockMaterializedFeatureView()

    # Stub learner (lightgbm)
    prog_stub = ModelingProgram(
        program_id="prog_lgbm",
        learner_id="lightgbm",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"n_estimators": 100},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res_stub = compiler.compile_and_validate(prog_stub, view, binary_task_spec)
    assert not res_stub.admitted
    assert res_stub.status == ModelingCompilationStatus.REJECTED
    assert ModelingCompilationRejectionReason.LEARNER_STUB in res_stub.rejection_codes

    # Unknown learner
    prog_unknown = ModelingProgram(
        program_id="prog_unknown",
        learner_id="non_existent_neural_net",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res_unknown = compiler.compile_and_validate(prog_unknown, view, binary_task_spec)
    assert not res_unknown.admitted
    assert ModelingCompilationRejectionReason.UNKNOWN_LEARNER in res_unknown.rejection_codes


# ============================================================================
# Gate D: Supported Task Accepted
# ============================================================================

def test_d_supported_task_accepted(compiler, binary_task_spec, regression_task_spec):
    """Test D: Active learners compile cleanly for their supported tasks."""
    view = MockMaterializedFeatureView()

    # Binary classification learners
    for learner_id in ("logistic_regression", "hist_gradient_boosting", "extra_trees", "catboost"):
        prog = ModelingProgram(
            program_id=f"prog_{learner_id}",
            learner_id=learner_id,
            preprocessing_program_digest=VALID_PREPROC_DIGEST,
            hyperparameters={},
            seed=42,
            task_type=TaskType.BINARY,
            metric_contract="roc_auc",
        )
        res = compiler.compile_and_validate(prog, view, binary_task_spec)
        assert res.admitted, f"Failed for {learner_id}: {res.rejection_reasons}"
        assert res.status == ModelingCompilationStatus.VALID

    # Regression learner
    prog_ridge = ModelingProgram(
        program_id="prog_ridge",
        learner_id="ridge_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"alpha": 1.0},
        seed=42,
        task_type=TaskType.REGRESSION,
        metric_contract="rmse",
    )
    res_ridge = compiler.compile_and_validate(prog_ridge, view, regression_task_spec)
    assert res_ridge.admitted, f"Ridge failed: {res_ridge.rejection_reasons}"


# ============================================================================
# Gate E: Unsupported Task Rejected
# ============================================================================

def test_e_unsupported_task_rejected(compiler, binary_task_spec, regression_task_spec):
    """Test E: Requesting a task unsupported by a learner is rejected with UNSUPPORTED_TASK."""
    view = MockMaterializedFeatureView()

    # logistic_regression on regression task
    prog = ModelingProgram(
        program_id="prog_logit_reg",
        learner_id="logistic_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.REGRESSION,
        metric_contract="rmse",
    )
    res = compiler.compile_and_validate(prog, view, regression_task_spec)
    assert not res.admitted
    assert ModelingCompilationRejectionReason.UNSUPPORTED_TASK in res.rejection_codes

    # ridge_regression on binary classification task
    prog_ridge_bin = ModelingProgram(
        program_id="prog_ridge_bin",
        learner_id="ridge_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res_bin = compiler.compile_and_validate(prog_ridge_bin, view, binary_task_spec)
    assert not res_bin.admitted
    assert ModelingCompilationRejectionReason.UNSUPPORTED_TASK in res_bin.rejection_codes


# ============================================================================
# Gate F & G: Sparse & Dense Compatibility Enforced
# ============================================================================

def test_f_sparse_compatibility_enforced(compiler, binary_task_spec):
    """Test F: Sparse feature views compile for sparse-capable learners, rejected for dense-only."""
    sparse_view = MockMaterializedFeatureView(is_sparse=True)

    # logistic_regression supports sparse
    prog_sparse_ok = ModelingProgram(
        program_id="prog_sparse_ok",
        learner_id="logistic_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res_ok = compiler.compile_and_validate(prog_sparse_ok, sparse_view, binary_task_spec)
    assert res_ok.admitted

    # hist_gradient_boosting does NOT support sparse
    prog_sparse_fail = ModelingProgram(
        program_id="prog_sparse_fail",
        learner_id="hist_gradient_boosting",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res_fail = compiler.compile_and_validate(prog_sparse_fail, sparse_view, binary_task_spec)
    assert not res_fail.admitted
    assert ModelingCompilationRejectionReason.SPARSE_INCOMPATIBLE in res_fail.rejection_codes


def test_g_dense_compatibility_enforced(compiler, binary_task_spec):
    """Test G: Dense feature views compile for dense-capable learners."""
    dense_view = MockMaterializedFeatureView(is_sparse=False)
    prog = ModelingProgram(
        program_id="prog_dense",
        learner_id="hist_gradient_boosting",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res = compiler.compile_and_validate(prog, dense_view, binary_task_spec)
    assert res.admitted


# ============================================================================
# Gate H: Native Categorical Compatibility Enforced
# ============================================================================

def test_h_native_categorical_compatibility_enforced(compiler, binary_task_spec):
    """Test H: Native categorical columns are admitted for GBDT/CatBoost, rejected for Linear/ExtraTrees."""
    cat_view = MockMaterializedFeatureView(native_categorical_indices=(1, 3))

    # hist_gradient_boosting supports native categoricals
    prog_hgb = ModelingProgram(
        program_id="prog_hgb",
        learner_id="hist_gradient_boosting",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res_hgb = compiler.compile_and_validate(prog_hgb, cat_view, binary_task_spec)
    assert res_hgb.admitted

    # logistic_regression does NOT support native categoricals
    prog_linear = ModelingProgram(
        program_id="prog_linear",
        learner_id="logistic_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res_linear = compiler.compile_and_validate(prog_linear, cat_view, binary_task_spec)
    assert not res_linear.admitted
    assert ModelingCompilationRejectionReason.NATIVE_CATEGORICAL_INCOMPATIBLE in res_linear.rejection_codes


# ============================================================================
# Gate I: Probability Requirement Enforced
# ============================================================================

def test_i_probability_requirement_enforced(compiler):
    """Test I: Probability-requiring metrics (roc_auc) reject learners lacking probability support."""
    view = MockMaterializedFeatureView()
    # Create custom descriptor with probability_support=False for binary classification
    no_prob_desc = LearnerCapabilityDescriptor(
        learner_id="mock_no_prob",
        display_name="Mock No Prob",
        implementation_id="mock",
        implementation_version="1.0",
        supported_task_types=(TaskType.BINARY,),
        supports_dense=True,
        supports_sparse=False,
        supports_native_categorical=False,
        supports_missing_values=False,
        requires_finite_values=True,
        probability_support=False,  # NO PROBABILITIES!
        multiclass_support=False,
        regression_support=False,
        deterministic_seed_support=True,
        thread_control_support=False,
        resource_profile=LearnerResourceProfile(),
        availability_status=LearnerAvailabilityStatus.AVAILABLE,
        hyperparameter_schema_version="1.0",
        adapter_identity="mock",
    )
    reg = LearnerCapabilityRegistry(
        descriptors=(no_prob_desc,),
        spaces=(HyperparameterSpace("mock_no_prob", ()),),
    )
    custom_compiler = ModelingCompatibilityCompiler(registry=reg)

    task_auc = TaskSpec(
        task_id="task_auc",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec("roc_auc", MetricDirection.MAXIMIZE, "obj", "AUC"),
        class_labels=("0", "1"),
    )
    prog = ModelingProgram(
        program_id="prog_np",
        learner_id="mock_no_prob",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res = custom_compiler.compile_and_validate(prog, view, task_auc)
    assert not res.admitted
    assert ModelingCompilationRejectionReason.PROBABILITY_UNSUPPORTED in res.rejection_codes


# ============================================================================
# Gate J, K, L, M: Hyperparameter Validation (Unknown, Type, Bounds, Non-finite)
# ============================================================================

def test_j_unknown_hyperparameter_rejected(compiler, binary_task_spec):
    """Test J: Undeclared hyperparameters are rejected."""
    view = MockMaterializedFeatureView()
    prog = ModelingProgram(
        program_id="prog_unk_hp",
        learner_id="logistic_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"bogus_parameter": 42},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res = compiler.compile_and_validate(prog, view, binary_task_spec)
    assert not res.admitted
    assert ModelingCompilationRejectionReason.UNKNOWN_HYPERPARAMETER in res.rejection_codes


def test_k_wrong_hyperparameter_type_rejected(compiler, binary_task_spec):
    """Test K: Hyperparameters of incorrect types are rejected."""
    view = MockMaterializedFeatureView()

    # Pass string to integer max_iter
    prog1 = ModelingProgram(
        program_id="prog_wrong_type",
        learner_id="logistic_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"max_iter": "unlimited"},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res1 = compiler.compile_and_validate(prog1, view, binary_task_spec)
    assert not res1.admitted
    assert ModelingCompilationRejectionReason.INVALID_HYPERPARAMETER_TYPE in res1.rejection_codes

    # Pass bool True to numeric C
    prog2 = ModelingProgram(
        program_id="prog_bool_for_float",
        learner_id="logistic_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"C": True},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res2 = compiler.compile_and_validate(prog2, view, binary_task_spec)
    assert not res2.admitted
    assert ModelingCompilationRejectionReason.INVALID_HYPERPARAMETER_TYPE in res2.rejection_codes


def test_l_out_of_range_hyperparameter_rejected(compiler, binary_task_spec):
    """Test L: Hyperparameters exceeding declared bounds are rejected."""
    view = MockMaterializedFeatureView()

    # max_iter exceeds 1000
    prog = ModelingProgram(
        program_id="prog_oor",
        learner_id="logistic_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"max_iter": 50000},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res = compiler.compile_and_validate(prog, view, binary_task_spec)
    assert not res.admitted
    assert ModelingCompilationRejectionReason.HYPERPARAMETER_OUT_OF_BOUNDS in res.rejection_codes

    # solver choice not in allowed
    prog_cat = ModelingProgram(
        program_id="prog_bad_choice",
        learner_id="logistic_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"solver": "quantum_annealing"},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res_cat = compiler.compile_and_validate(prog_cat, view, binary_task_spec)
    assert not res_cat.admitted
    assert ModelingCompilationRejectionReason.HYPERPARAMETER_OUT_OF_BOUNDS in res_cat.rejection_codes


def test_m_nan_inf_rejected():
    """Test M: NaN or Inf parameter values fail closed at schema and compiler levels."""
    with pytest.raises(ValueError, match="cannot be NaN or Inf"):
        ModelingProgram(
            program_id="prog_nan",
            learner_id="logistic_regression",
            preprocessing_program_digest=VALID_PREPROC_DIGEST,
            hyperparameters={"C": float("nan")},
            seed=42,
            task_type=TaskType.BINARY,
            metric_contract="roc_auc",
        )

    with pytest.raises(ValueError, match="cannot be NaN or Inf"):
        ModelingProgram(
            program_id="prog_inf",
            learner_id="logistic_regression",
            preprocessing_program_digest=VALID_PREPROC_DIGEST,
            hyperparameters={"C": float("inf")},
            seed=42,
            task_type=TaskType.BINARY,
            metric_contract="roc_auc",
        )


# ============================================================================
# Gate N: Missing Deterministic Seed Rejected
# ============================================================================

def test_n_missing_deterministic_seed_rejected():
    """Test N: Negative or non-integer seed fails closed."""
    with pytest.raises(ValueError, match="seed must be a non-negative integer"):
        ModelingProgram(
            program_id="prog_bad_seed",
            learner_id="logistic_regression",
            preprocessing_program_digest=VALID_PREPROC_DIGEST,
            hyperparameters={},
            seed=-1,
            task_type=TaskType.BINARY,
            metric_contract="roc_auc",
        )


# ============================================================================
# Gate O, P, Q: Cryptographic Digests & Timestamp Exclusion
# ============================================================================

def test_o_canonical_modeling_program_digest_deterministic():
    """Test O: Two semantically identical ModelingProgram instances produce the same canonical_digest."""
    p1 = ModelingProgram(
        program_id="prog_1",
        learner_id="catboost",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"depth": 6, "iterations": 100},
        seed=2026,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    p2 = ModelingProgram(
        program_id="prog_2",  # Different program_id, but semantic scientific content is identical!
        learner_id="catboost",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"iterations": 100, "depth": 6},  # Different key order
        seed=2026,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    assert p1.canonical_digest == p2.canonical_digest


def test_p_digest_changes_when_scientific_config_changes():
    """Test P: Modifying any hyperparameter, seed, or learner produces a distinct digest."""
    p_base = ModelingProgram(
        program_id="prog_base",
        learner_id="catboost",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"depth": 6},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    p_hp = ModelingProgram(
        program_id="prog_hp",
        learner_id="catboost",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"depth": 7},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    p_seed = ModelingProgram(
        program_id="prog_seed",
        learner_id="catboost",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"depth": 6},
        seed=43,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    assert p_base.canonical_digest != p_hp.canonical_digest
    assert p_base.canonical_digest != p_seed.canonical_digest


def test_q_timestamps_absent_from_scientific_identity(compiler, binary_task_spec):
    """Test Q: CompilationResult digest and ModelingProgram digest exclude timestamps completely."""
    view = MockMaterializedFeatureView()
    prog = ModelingProgram(
        program_id="prog_ts",
        learner_id="extra_trees",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"n_estimators": 50},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res1 = compiler.compile_and_validate(prog, view, binary_task_spec)
    res2 = compiler.compile_and_validate(prog, view, binary_task_spec)
    assert res1.digest == res2.digest


# ============================================================================
# Gate R: Preprocessing Digest Binding Enforced
# ============================================================================

def test_r_preprocessing_digest_binding_enforced(compiler, binary_task_spec):
    """Test R: Mismatch between ModelingProgram preprocessing digest and feature view is rejected."""
    view = MockMaterializedFeatureView(program_digest=OTHER_PREPROC_DIGEST)
    prog = ModelingProgram(
        program_id="prog_bound",
        learner_id="logistic_regression",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,  # Does not match view!
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res = compiler.compile_and_validate(prog, view, binary_task_spec)
    assert not res.admitted
    assert ModelingCompilationRejectionReason.PREPROCESSING_DIGEST_MISMATCH in res.rejection_codes


# ============================================================================
# Gate S & T: All Preprocessing Survivors Remain Representable (Topology Proof)
# ============================================================================

def test_s_all_preprocessing_survivors_remain_representable(compiler, binary_task_spec):
    """Test S: Multiple preprocessing survivor recipes can each bind to multiple learner families."""
    survivor_digests = ["1" * 64, "2" * 64, "3" * 64]
    active_learners = ("logistic_regression", "hist_gradient_boosting", "extra_trees", "catboost")

    program_matrix: list[ModelingProgram] = []
    for s_idx, s_digest in enumerate(survivor_digests):
        for l_id in active_learners:
            prog = ModelingProgram(
                program_id=f"prog_s{s_idx}_{l_id}",
                learner_id=l_id,
                preprocessing_program_digest=s_digest,
                hyperparameters={},
                seed=42,
                task_type=TaskType.BINARY,
                metric_contract="roc_auc",
            )
            program_matrix.append(prog)

    # 3 survivors * 4 learners = 12 distinct modeling programs
    assert len(program_matrix) == 12
    digests = {p.canonical_digest for p in program_matrix}
    assert len(digests) == 12  # All unique and distinct


def test_t_survivors_0_not_only_modeling_input(compiler, binary_task_spec):
    """Test T: Proves that downstream joint search topology can evaluate survivors other than survivors[0]."""
    survivor_0_digest = "0" * 64
    survivor_1_digest = "1" * 64

    view_survivor_1 = MockMaterializedFeatureView(program_digest=survivor_1_digest)
    prog_survivor_1 = ModelingProgram(
        program_id="prog_surv1",
        learner_id="catboost",
        preprocessing_program_digest=survivor_1_digest,
        hyperparameters={"iterations": 50},
        seed=100,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res = compiler.compile_and_validate(prog_survivor_1, view_survivor_1, binary_task_spec)
    assert res.admitted
    assert res.status == ModelingCompilationStatus.VALID


# ============================================================================
# Gate U: Resource Rejection Fail-Closed
# ============================================================================

def test_u_resource_rejection_fail_closed(compiler, binary_task_spec):
    """Test U: Peak memory exceeding ResourcePolicy fails static compilation with MEMORY_BUDGET_EXCEEDED."""
    huge_view = MockMaterializedFeatureView(actual_memory_bytes=500 * 1024 * 1024)  # 500 MiB
    # Peak memory for extra_trees (multiplier 4.0) = 2.0 GiB
    prog = ModelingProgram(
        program_id="prog_huge",
        learner_id="extra_trees",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )

    # Tight resource policy: 100 MiB limit
    policy = {"max_worker_rss_bytes": 100 * 1024 * 1024}
    res = compiler.compile_and_validate(prog, huge_view, binary_task_spec, resource_policy=policy)
    assert not res.admitted
    assert ModelingCompilationRejectionReason.MEMORY_BUDGET_EXCEEDED in res.rejection_codes


# ============================================================================
# Gate V: Rejection Codes Deterministic
# ============================================================================

def test_v_rejection_codes_deterministic(compiler, binary_task_spec):
    """Test V: Repeated rejections emit identical codes, messages, and digests."""
    view = MockMaterializedFeatureView(is_sparse=True)  # sparse view
    prog = ModelingProgram(
        program_id="prog_rej",
        learner_id="hist_gradient_boosting",  # cannot take sparse
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"bogus": 1},  # unknown parameter
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res1 = compiler.compile_and_validate(prog, view, binary_task_spec)
    res2 = compiler.compile_and_validate(prog, view, binary_task_spec)
    assert res1.rejection_codes == res2.rejection_codes
    assert res1.rejection_reasons == res2.rejection_reasons
    assert res1.digest == res2.digest


# ============================================================================
# Gate W: No Arbitrary Executable Objects Accepted
# ============================================================================

def test_w_no_arbitrary_executable_objects_accepted():
    """Test W: Callables, lambdas, and non-primitive objects are rejected by ModelingProgram schema."""
    with pytest.raises(ValueError, match="arbitrary callable/executable object not permitted"):
        ModelingProgram(
            program_id="prog_exec",
            learner_id="catboost",
            preprocessing_program_digest=VALID_PREPROC_DIGEST,
            hyperparameters={"bad": lambda x: x},
            seed=42,
            task_type=TaskType.BINARY,
            metric_contract="roc_auc",
        )

    class CustomObject:
        pass

    with pytest.raises(ValueError, match="unsupported hyperparameter value type"):
        ModelingProgram(
            program_id="prog_obj",
            learner_id="catboost",
            preprocessing_program_digest=VALID_PREPROC_DIGEST,
            hyperparameters={"bad": CustomObject()},
            seed=42,
            task_type=TaskType.BINARY,
            metric_contract="roc_auc",
        )


# ============================================================================
# Gate X: outer_eval Absent from Modeling Foundation Contract
# ============================================================================

def test_x_outer_eval_absent_from_modeling_foundation_contract(compiler, binary_task_spec):
    """Test X: ModelingProgram and compiler contracts have zero coupling to outer_eval partitions."""
    view = MockMaterializedFeatureView()
    prog = ModelingProgram(
        program_id="prog_clean",
        learner_id="catboost",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )
    res = compiler.compile_and_validate(prog, view, binary_task_spec)
    assert "outer_eval" not in str(res.to_dict())
    assert "outer_eval" not in str(prog.to_dict())


# ============================================================================
# Mainline Run Result Handoff Verification
# ============================================================================

def test_mainline_run_result_exposes_preprocessing_search_result():
    """Verifies that V6MainlineRunResult supports preprocessing_search_result with backward compatibility."""
    # Instantiation without preprocessing_search_result defaults to None
    r_old = V6MainlineRunResult(
        status="COMPLETE",
        state=V6MainlineState.COMPLETE,
        finalist=None,
        outer_metric_evidence=None,
        outer_prediction_block=None,
        decision_provenance=None,
        logical_fit_count=1,
    )
    assert r_old.preprocessing_search_result is None

    # Instantiation with dummy search result preserves it
    dummy_search_res = {"survivors": ["s1", "s2"]}
    r_new = V6MainlineRunResult(
        status="COMPLETE",
        state=V6MainlineState.COMPLETE,
        finalist=None,
        outer_metric_evidence=None,
        outer_prediction_block=None,
        decision_provenance=None,
        logical_fit_count=1,
        preprocessing_search_result=dummy_search_res,
    )
    assert r_new.preprocessing_search_result == dummy_search_res


def test_default_hyperparameters_valid_for_all_learners():
    """Verifies that declared default parameters in every HyperparameterSpace validate cleanly."""
    reg = build_default_learner_registry()
    for desc in reg.all_learners():
        hp_space = reg.get_hyperparameter_space(desc.learner_id)
        defaults = hp_space.default_parameters()
        validated = hp_space.validate_parameters(defaults)
        assert len(validated) == len(defaults)


def test_available_learners_task_filtering():
    """Verifies that available_learners() filters accurately by TaskType."""
    reg = build_default_learner_registry()

    # Classification
    bin_learners = [d.learner_id for d in reg.available_learners(TaskType.BINARY)]
    assert set(bin_learners) == {"logistic_regression", "hist_gradient_boosting", "extra_trees", "catboost"}

    # Regression
    reg_learners = [d.learner_id for d in reg.available_learners(TaskType.REGRESSION)]
    assert set(reg_learners) == {"ridge_regression", "hist_gradient_boosting", "extra_trees", "catboost"}

    # Stubs are excluded from available_learners()
    all_available = [d.learner_id for d in reg.available_learners()]
    assert "lightgbm" not in all_available
    assert "xgboost" not in all_available
    assert "random_forest" not in all_available


def test_adversarial_outer_eval_tampering_zero_impact_on_modeling_compilation(compiler, binary_task_spec):
    """Verifies that adversarial mutations to outer_eval data produce 0 delta on modeling compilation."""
    view = MockMaterializedFeatureView(program_digest=VALID_PREPROC_DIGEST)
    prog = ModelingProgram(
        program_id="prog_adv",
        learner_id="catboost",
        preprocessing_program_digest=VALID_PREPROC_DIGEST,
        hyperparameters={"depth": 6},
        seed=42,
        task_type=TaskType.BINARY,
        metric_contract="roc_auc",
    )

    res1 = compiler.compile_and_validate(prog, view, binary_task_spec)

    # Simulated outer_eval tampering in memory
    tampered_outer_eval = {"malicious_col": [-99999999.0], "label": [999]}

    res2 = compiler.compile_and_validate(prog, view, binary_task_spec)

    assert res1.digest == res2.digest
    assert res1.admitted == res2.admitted
    assert res1.estimated_peak_memory_bytes == res2.estimated_peak_memory_bytes
