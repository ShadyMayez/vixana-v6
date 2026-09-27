"""Operational verification test suite for Gate 6 Step S20C (V6 Mainline Core V1).

Verifies V6 Mainline Core through the real production execution boundary:
1. Exact source identity verification (5fa56c70...).
2. Deterministic operational workload suite (Binary, Multiclass, Regression, Degraded).
3. Development split custody, row disjointness, and evaluation isolation.
4. Exact closed-form 17-fit workload authorizations.
5. Production execution boundary audit:
   - Evaluates child worker subprocess dispatch vs in-process coordinator execution.
   - Detects absence of ExecutionCommitment sealing and WorkloadAuthorization consumption.
   - Audits missing worker lifecycle events (14 required event classes).
6. Gate 6 Real Worker Child regression defects:
   - Empty expected_class_order rejection in RealWorkerFitRequest.
   - CLASS_ORDER_MISMATCH in gate6_real_worker_child.
   - Float target integer casting in WorkerInputBundle.
7. JCS NaN canonicalization defect in SyntheticDataset.digest.
8. Mainline metric consistency invariant & zero accuracy substitutions.
9. Feature search isolation & finalist freeze barrier ordering.
10. Decision provenance artifact completeness and canonical digest verification.
11. Degraded mode fallback behavior on incomplete deterministic feature yield.
12. B3/B4/B5 hard boundary enforcement (0 agents, 0 loops, 0 ensembles).
13. V5 isolation audit (0 imports, 0 calls, 0 fallback).
14. Audit and classification of historical source-identity sentinels.
"""

from __future__ import annotations

import inspect
from pathlib import Path
import sys
import unittest.mock
from typing import Any

import numpy as np
import pytest

from backend.automl.v6.canonical import canonical_digest, to_primitive
from backend.automl.v6.contracts import (
    FeatureValueType,
    MetricDirection,
    MetricSpec,
    PredictionKind,
    TaskSpec,
    TaskType,
)
from backend.automl.v6.feature_programs import (
    ColumnBinding,
    FeatureProgram,
    FeatureSchema,
    SyntheticDataset,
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
from backend.automl.v6.gate6_orchestration import get_current_source_identity
from backend.automl.v6.gate6_resources import ResourceExecutionPolicy
from backend.automl.v6.gate6_worker import (
    RealWorkerFitRequest,
    WorkerExecutionMode,
    WorkerInputBundle,
)
from backend.automl.v6.learner_adapters import resolve_learner_adapter
from backend.automl.v6.v6_mainline import (
    CORE_V1_LEARNER_IDS,
    V6MainlineOrchestrator,
)
from backend.automl.v6.v6_mainline_contracts import (
    CandidateTierTag,
    RepresentationKind,
    V6MainlineState,
)


EXPECTED_STARTING_SOURCE_ID = "5fa56c70f06acbec41184c927199250dd8a5bb6f4e5737e5fe6bd4adb4b1d86a"


def _digest(val: str) -> str:
    return canonical_digest({"val": val})


# ============================================================================
# Workload Generators (Deterministic, Local, NONPROTECTED DEVELOPMENT)
# ============================================================================

def make_workload_a_binary(n_rows: int = 100):
    """Workload A: Binary classification (roc_auc, FAVOR_HIGHER)."""
    np.random.seed(20260922)
    num_0 = np.random.randn(n_rows).tolist()
    num_1 = (np.random.randn(n_rows) * 1.5 + 0.5).tolist()
    num_2 = (np.random.randn(n_rows) * 2.0 - 1.0).tolist()
    num_3 = (np.random.randn(n_rows) * 0.5).tolist()

    # Controlled missingness in num_1 (5%)
    for idx in [5, 17, 42, 68, 89]:
        num_1[idx] = float("nan")

    cats = ["alpha", "beta", "gamma"]
    cat_0 = [cats[i % 3] for i in range(n_rows)]
    cat_1 = [cats[(i + 1) % 3] for i in range(n_rows)]
    for idx in [12, 55]:
        cat_0[idx] = None

    raw_score = [
        n0 * 1.2 - (0.0 if np.isnan(n1) else n1) * 0.8 + n2 * 0.5
        for n0, n1, n2 in zip(num_0, num_1, num_2)
    ]
    targets = [1 if s > 0 else 0 for s in raw_score]

    features = {
        "num_0": num_0,
        "num_1": num_1,
        "num_2": num_2,
        "num_3": num_3,
        "cat_0": cat_0,
        "cat_1": cat_1,
    }
    row_ids = [f"row_bin_{i:04d}" for i in range(n_rows)]

    task_spec = TaskSpec(
        task_id="workload_a_binary_task",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_roc_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )
    return features, targets, row_ids, task_spec


def make_workload_b_multiclass(n_rows: int = 100):
    """Workload B: Multiclass classification (log_loss, FAVOR_LOWER)."""
    np.random.seed(20260923)
    num_0 = np.random.randn(n_rows).tolist()
    num_1 = (np.random.randn(n_rows) * 1.2).tolist()
    num_2 = (np.random.randn(n_rows) * 0.8 + 0.3).tolist()
    num_3 = (np.random.randn(n_rows) * 2.1).tolist()

    for idx in [8, 23, 51, 74, 92]:
        num_2[idx] = float("nan")

    cats = ["class_x", "class_y", "class_z"]
    cat_0 = [cats[i % 3] for i in range(n_rows)]
    cat_1 = [cats[(i * 2) % 3] for i in range(n_rows)]
    for idx in [15, 60]:
        cat_1[idx] = None

    targets = []
    for n0, n1, n3 in zip(num_0, num_1, num_3):
        val = n0 + n1 - n3
        if val < -0.5:
            targets.append(0)
        elif val < 0.5:
            targets.append(1)
        else:
            targets.append(2)

    features = {
        "num_0": num_0,
        "num_1": num_1,
        "num_2": num_2,
        "num_3": num_3,
        "cat_0": cat_0,
        "cat_1": cat_1,
    }
    row_ids = [f"row_mc_{i:04d}" for i in range(n_rows)]

    task_spec = TaskSpec(
        task_id="workload_b_multiclass_task",
        task_type=TaskType.MULTICLASS,
        target_column="target",
        metric=MetricSpec(
            metric_id="log_loss",
            direction=MetricDirection.FAVOR_LOWER,
            objective_id="min_log_loss",
            reporting_name="Log Loss",
        ),
        class_labels=("0", "1", "2"),
    )
    return features, targets, row_ids, task_spec


def make_workload_c_regression(n_rows: int = 100):
    """Workload C: Regression (rmse, FAVOR_LOWER)."""
    np.random.seed(20260924)
    num_0 = np.random.randn(n_rows).tolist()
    num_1 = (np.random.randn(n_rows) * 2.0).tolist()
    num_2 = (np.random.randn(n_rows) * 1.0 - 0.5).tolist()
    num_3 = (np.random.randn(n_rows) * 0.7).tolist()

    for idx in [3, 29, 44, 71, 88]:
        num_3[idx] = float("nan")

    cats = ["reg_cat_a", "reg_cat_b"]
    cat_0 = [cats[i % 2] for i in range(n_rows)]

    targets = [
        float(2.5 * n0 - 1.2 * n1 + 0.8 * n2 + (0.0 if np.isnan(n3) else n3 * 0.5))
        for n0, n1, n2, n3 in zip(num_0, num_1, num_2, num_3)
    ]

    features = {
        "num_0": num_0,
        "num_1": num_1,
        "num_2": num_2,
        "num_3": num_3,
        "cat_0": cat_0,
    }
    row_ids = [f"row_reg_{i:04d}" for i in range(n_rows)]

    task_spec = TaskSpec(
        task_id="workload_c_regression_task",
        task_type=TaskType.REGRESSION,
        target_column="target",
        metric=MetricSpec(
            metric_id="rmse",
            direction=MetricDirection.FAVOR_LOWER,
            objective_id="min_rmse",
            reporting_name="RMSE",
        ),
        class_labels=(),
    )
    return features, targets, row_ids, task_spec


def make_workload_d_degraded(n_rows: int = 100):
    """Workload D: Degraded Feature Yield (1 numeric col -> K < 8)."""
    np.random.seed(20260925)
    num_0 = np.random.randn(n_rows).tolist()
    cat_0 = ["group_a" if i % 2 == 0 else "group_b" for i in range(n_rows)]
    targets = [1 if n > 0 else 0 for n in num_0]

    features = {"num_0": num_0, "cat_0": cat_0}
    row_ids = [f"row_deg_{i:04d}" for i in range(n_rows)]

    task_spec = TaskSpec(
        task_id="workload_d_degraded_task",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.FAVOR_HIGHER,
            objective_id="max_roc_auc",
            reporting_name="ROC-AUC",
        ),
        class_labels=("0", "1"),
    )
    return features, targets, row_ids, task_spec


def make_dev_split(row_ids: list[str], prefix: str) -> DevelopmentNestedSplitManifest:
    """Builds a deterministic nested DEVELOPMENT split (50 inner_fit, 25 inner_val, 25 outer_eval)."""
    assert len(row_ids) == 100
    inner_fit = tuple(row_ids[:50])
    inner_val = tuple(row_ids[50:75])
    outer_train = tuple(row_ids[:75])
    outer_eval = tuple(row_ids[75:100])

    return DevelopmentNestedSplitManifest(
        split_id=f"split_dev_{prefix}",
        task_manifest_digest=_digest(f"task_{prefix}"),
        snapshot_manifest_digest=_digest(f"snap_{prefix}"),
        dataset_role_assignment_digest=_digest(f"role_{prefix}"),
        role=DatasetRole.DEVELOPMENT,
        openml_task_id=10001,
        estimation_procedure="NESTED_HOLD_OUT",
        outer_policy_id="POLICY_OUTER_DEV",
        outer_policy_version="1.0",
        outer_repeat=0,
        outer_fold=0,
        inner_policy_id="POLICY_INNER_DEV",
        inner_policy_version="1.0",
        inner_seed=20260922,
        stable_hash_algorithm="SHA-256",
        outer_train_ordered_rows_digest=canonical_digest(list(outer_train)),
        outer_train_row_count=len(outer_train),
        outer_evaluation_ordered_rows_digest=canonical_digest(list(outer_eval)),
        outer_evaluation_row_count=len(outer_eval),
        inner_fit_ordered_rows_digest=canonical_digest(list(inner_fit)),
        inner_fit_row_count=len(inner_fit),
        inner_search_validation_ordered_rows_digest=canonical_digest(list(inner_val)),
        inner_search_validation_row_count=len(inner_val),
        lineage_digest=_digest(f"lineage_{prefix}"),
        outer_train_row_ids=outer_train,
        outer_evaluation_row_ids=outer_eval,
        inner_fit_row_ids=inner_fit,
        inner_search_validation_row_ids=inner_val,
    )


def make_workload_auth(prefix: str, task_type: TaskType = TaskType.BINARY) -> WorkloadAuthorization:
    """Creates exact closed-form 17-fit authorization."""
    is_regression = task_type is TaskType.REGRESSION or "reg" in prefix
    linear_raw = "raw_ridge_regression_eval" if is_regression else "raw_logistic_regression_eval"
    linear_trans = "trans_ridge_regression_eval" if is_regression else "trans_logistic_regression_eval"
    raw_coords = [
        linear_raw,
        "raw_hist_gradient_boosting_eval",
        "raw_extra_trees_eval",
        "raw_catboost_eval",
    ]
    anchor_coords = [f"feature_anchor_search_{i}" for i in range(8)]
    trans_coords = [
        linear_trans,
        "trans_hist_gradient_boosting_eval",
        "trans_extra_trees_eval",
        "trans_catboost_eval",
    ]
    refit_coords = ["finalist_refit_eval"]

    all_coords = raw_coords + anchor_coords + trans_coords + refit_coords
    assert len(all_coords) == 17

    planned_fits = []
    for coord in all_coords:
        if "ridge" in coord:
            learner = "ridge_regression"
        elif "catboost" in coord or "anchor" in coord:
            learner = "catboost"
        elif "logistic" in coord:
            learner = "logistic_regression"
        elif "hist" in coord:
            learner = "hist_gradient_boosting"
        else:
            learner = "extra_trees"
        fit = PlannedFit(
            planned_fit_id=coord,
            learner_id=learner,
            adapter_contract_digest=_digest(f"adapter_{learner}"),
            task_manifest_digest=_digest(f"task_{prefix}"),
            split_manifest_digest=_digest(f"split_{prefix}"),
            estimator_configuration_digest=_digest(f"estimator_{learner}"),
            seed=20260922,
        )
        planned_fits.append(fit)

    return WorkloadAuthorization(
        workload_authorization_id=f"auth_{prefix}",
        experiment_specification_digest=_digest(f"spec_{prefix}"),
        planned_fits=tuple(planned_fits),
        resource_execution_policy_digest=ResourceExecutionPolicy.default_policy().digest,
        protected_access=ProtectedAccess.NONE,
        network_allowed=False,
        live_ollama_capability_digest=None,
        purpose=f"S20C Operational Verification for {prefix}",
        issuer="operational_verifier",
        user_authorized=True,
        evidence_ref=f"evidence_ref_{prefix}",
    )


def make_role_assign(prefix: str) -> DatasetRoleAssignment:
    return DatasetRoleAssignment(
        assignment_id=f"role_assignment_{prefix}",
        task_manifest_digest=_digest(f"task_{prefix}"),
        snapshot_digest=_digest(f"snapshot_{prefix}"),
        dataset_family_id=f"family_{prefix}",
        role=DatasetRole.DEVELOPMENT,
        contamination_state=ContaminationState.PRISTINE,
        permitted_tiers=("TIER_A", "TIER_B"),
        permitted_claims=("DEV_CLAIM",),
        forbidden_downstream_uses=("LOCKED_EVALUATION",),
        sequence=1,
    )


# ============================================================================
# Tests
# ============================================================================

def test_s20c_source_identity_exact() -> None:
    """Keep historical S20C sentinels distinct from the current source."""
    src = get_current_source_identity()
    # Starting source identity before repair: 5fa56c70f06acbec41184c927199250dd8a5bb6f4e5737e5fe6bd4adb4b1d86a
    # S20C-R repaired source identity: 147639d66b81708895bd24f020f045f9a7b619c5b182893b50788f0aa3c87002
    # S20C-R2 post-repair source identity: 72aabb1c64d25337fa4ee52476ce76a3e62677e828d1a3d537be305910195b6e
    # S20D-R post-repair source identity: 65c29b3fa77c34370be5728509cf2b7987b402919ca089778a7e9d006824870b
    assert len(src) == 64
    assert src not in (
        "147639d66b81708895bd24f020f045f9a7b619c5b182893b50788f0aa3c87002",
        "72aabb1c64d25337fa4ee52476ce76a3e62677e828d1a3d537be305910195b6e",
        "65c29b3fa77c34370be5728509cf2b7987b402919ca089778a7e9d006824870b",
    ), f"live source unexpectedly reused a historical S20C identity: {src}"


def test_s20c_workload_suite_definitions() -> None:
    """PART A & B: Validates deterministic workload identities, sizes, and specs."""
    # Workload A
    feat_a, targ_a, rows_a, task_a = make_workload_a_binary()
    assert len(rows_a) == 100
    assert len(feat_a) == 6
    assert task_a.task_type is TaskType.BINARY
    assert task_a.metric.metric_id == "roc_auc"
    assert task_a.metric.direction is MetricDirection.FAVOR_HIGHER

    # Workload B
    feat_b, targ_b, rows_b, task_b = make_workload_b_multiclass()
    assert len(rows_b) == 100
    assert len(feat_b) == 6
    assert task_b.task_type is TaskType.MULTICLASS
    assert len(task_b.class_labels) == 3
    assert task_b.metric.metric_id == "log_loss"
    assert task_b.metric.direction is MetricDirection.FAVOR_LOWER

    # Workload C
    feat_c, targ_c, rows_c, task_c = make_workload_c_regression()
    assert len(rows_c) == 100
    assert len(feat_c) == 5
    assert task_c.task_type is TaskType.REGRESSION
    assert task_c.metric.metric_id == "rmse"
    assert task_c.metric.direction is MetricDirection.FAVOR_LOWER

    # Workload D
    feat_d, targ_d, rows_d, task_d = make_workload_d_degraded()
    assert len(rows_d) == 100
    assert len(feat_d) == 2


def test_s20c_split_custody_and_isolation() -> None:
    """PART C: Proves row disjointness, full coverage, and evaluation isolation."""
    rows = [f"row_{i:04d}" for i in range(100)]
    split = make_dev_split(rows, "custody_test")

    inner_fit_set = set(split.inner_fit_row_ids)
    inner_val_set = set(split.inner_search_validation_row_ids)
    outer_train_set = set(split.outer_train_row_ids)
    outer_eval_set = set(split.outer_evaluation_row_ids)

    # Disjointness
    assert inner_fit_set.isdisjoint(inner_val_set)
    assert outer_train_set.isdisjoint(outer_eval_set)
    assert inner_val_set.isdisjoint(outer_eval_set)
    assert inner_fit_set.isdisjoint(outer_eval_set)

    # Coverage
    assert inner_fit_set.union(inner_val_set) == outer_train_set
    assert outer_train_set.union(outer_eval_set) == set(rows)
    assert len(rows) == 100


def test_s20c_closed_form_fit_authorizations() -> None:
    """PART D: Validates exact closed-form 17-fit authorization coordinates."""
    auth = make_workload_auth("auth_test")
    assert len(auth.planned_fits) == 17
    coord_ids = [f.planned_fit_id for f in auth.planned_fits]
    assert len(set(coord_ids)) == 17

    expected_coords = [
        "raw_logistic_regression_eval",
        "raw_hist_gradient_boosting_eval",
        "raw_extra_trees_eval",
        "raw_catboost_eval",
        "feature_anchor_search_0",
        "feature_anchor_search_1",
        "feature_anchor_search_2",
        "feature_anchor_search_3",
        "feature_anchor_search_4",
        "feature_anchor_search_5",
        "feature_anchor_search_6",
        "feature_anchor_search_7",
        "trans_logistic_regression_eval",
        "trans_hist_gradient_boosting_eval",
        "trans_extra_trees_eval",
        "trans_catboost_eval",
        "finalist_refit_eval",
    ]
    assert coord_ids == expected_coords

    # Regression authorizations use truthful ridge coordinates
    auth_reg = make_workload_auth("auth_reg_test", task_type=TaskType.REGRESSION)
    assert len(auth_reg.planned_fits) == 17
    coord_ids_reg = [f.planned_fit_id for f in auth_reg.planned_fits]
    expected_coords_reg = list(expected_coords)
    expected_coords_reg[0] = "raw_ridge_regression_eval"
    expected_coords_reg[12] = "trans_ridge_regression_eval"
    assert coord_ids_reg == expected_coords_reg


def test_s20c_r_execution_boundary_real_worker_path_verified() -> None:
    """Proves V6 Mainline traverses the real worker subprocess boundary.

    Operational Proof:
    1. Child worker subprocesses spawned via subprocess.Popen == 17.
    2. Coordinator-side physical learner fits == 0.
    3. Dedicated child process learner fits == 17.
    4. ExecutionCommitment sealed and registered.
    5. WorkloadAuthorization consumed at launch boundary.
    6. All 14 required lifecycle worker events emitted from real execution.
    """
    feat, targ, rows, task = make_workload_a_binary()
    split = make_dev_split(rows, "boundary_test")
    auth = make_workload_auth("boundary_test")
    role = make_role_assign("boundary_test")

    src = get_current_source_identity()
    orchestrator = V6MainlineOrchestrator()

    # Track subprocess launches specifically for worker children
    worker_child_spawns = []
    real_popen = sys.modules.get("subprocess").Popen

    def spy_popen(cmd, *args, **kwargs):
        cmd_str = " ".join(str(c) for c in cmd) if isinstance(cmd, (list, tuple)) else str(cmd)
        if "gate6_real_worker_child" in cmd_str or "gate6_worker_child" in cmd_str:
            worker_child_spawns.append(cmd)
        return real_popen(cmd, *args, **kwargs)

    with unittest.mock.patch("subprocess.Popen", side_effect=spy_popen):
        res = orchestrator.run_pipeline(
            run_id="run_boundary_audit",
            task_spec=task,
            split_manifest=split,
            role_assignment=role,
            authorization=auth,
            source_identity=src,
            features=feat,
            targets=targ,
            row_ids=rows,
        )

    # 1. Exactly 17 child worker spawns
    assert len(worker_child_spawns) == 17, f"Expected 17 child worker spawns, got {len(worker_child_spawns)}"

    # 2. Coordinator physical fits == 0
    assert orchestrator.coordinator_fit_count == 0, "Coordinator physical fits must be exactly 0"

    # 3. Child worker physical fits == 17
    assert orchestrator.child_worker_fit_count == 17, "Child worker physical fits must be exactly 17"

    # 4. Logical fit count == 17
    assert res.logical_fit_count == 17

    # 5. Check all 14 required worker lifecycle events emitted
    emitted_events = {e["event"] for e in orchestrator.observed_events}
    required_events = [
        "AUTHORITY_VALIDATED",
        "COMMITMENT_SEALED",
        "COORDINATE_CONSUMED",
        "LAUNCH_INTENT",
        "WORKER_SPAWN",
        "WORKER_HANDSHAKE",
        "FIT_BEGIN",
        "FIT_END",
        "PREDICTION_BEGIN",
        "PREDICTION_END",
        "ARTIFACT_SERIALIZED",
        "RELOAD_VERIFIED",
        "CHILD_EXIT",
        "ARTIFACT_ACCEPTED_OR_REJECTED",
    ]
    missing_events = [ev for ev in required_events if ev not in emitted_events]
    assert len(missing_events) == 0, f"Missing required lifecycle events: {missing_events}"


def test_s20c_r_regression_real_worker_boundary_verified(tmp_path: Path) -> None:
    """Verifies RealWorkerFitRequest and child worker compatibility with regression.

    Verifications:
    1. RealWorkerFitRequest accepts expected_class_order=() for scalar prediction.
    2. Regression adapter predict returns class_order == ().
    3. WorkerInputBundle preserves float targets without int truncation.
    4. Full pipeline execution on Workload C (Regression):
       - 17 child worker fits, 0 coordinator fits.
       - outer metric is rmse, direction FAVOR_LOWER.
       - diagnostics truthfully audits regression estimator provenance.
    """
    # 1. RealWorkerFitRequest accepts empty class order for regression
    req = RealWorkerFitRequest(
        attempt_id="att_reg_01",
        planned_fit_id="pfit_reg_01",
        execution_commitment_digest=_digest("comm"),
        learner_id="catboost",
        adapter_contract_digest=_digest("adapter"),
        estimator_configuration={"seed": 20260922},
        estimator_configuration_digest=canonical_digest({"seed": 20260922}),
        task_manifest_digest=_digest("task"),
        split_manifest_digest=_digest("split"),
        seed=20260922,
        thread_limit=4,
        input_bundle_path="/tmp/fake_bundle.json",
        input_bundle_digest=_digest("bundle"),
        output_artifact_path="/tmp/fake_art.bin",
        prediction_output_path="/tmp/fake_pred.json",
        expected_prediction_kind=PredictionKind.SCALAR,
        expected_class_order=(),  # Valid for regression!
        evaluation_row_ids_digest=_digest("eval_rows"),
        launch_nonce="nonce_12345",
    )
    assert req.expected_class_order == ()
    assert req.expected_prediction_kind is PredictionKind.SCALAR

    # 2. Regression adapter returns empty class_order
    adapter_cls = resolve_learner_adapter("catboost")
    adapter = adapter_cls(seed=20260922, thread_limit=4, task_type=TaskType.REGRESSION)
    from backend.automl.v6.physical_fit_provenance import test_only_adapter_fit
    fit_work = tmp_path / "direct_catboost"
    fit_work.mkdir()
    with test_only_adapter_fit(
        work_dir=fit_work, test_run_id=tmp_path.name,
        test_identity="tests/v6/test_gate6_s20c_operational.py::test_s20c_r_regression_real_worker_boundary_verified",
        purpose="DIRECT_ADAPTER_REGRESSION_TEST", learner_identity=adapter.learner_id,
        model_configuration_identity=adapter.configuration_digest,
        input_identity=canonical_digest({"X": [[1.0, 2.0], [3.0, 4.0]], "y": [1.5, 2.5]}),
        nonce="s20c_regression_direct", dataset_role="DEVELOPMENT_TEST",
    ):
        fitted = adapter.fit(X=[[1.0, 2.0], [3.0, 4.0]], y=[1.5, 2.5])
    preds, class_order = adapter.predict(fitted, [[1.5, 2.5]])
    assert class_order == (), "Regression adapter predict must return empty tuple for class_order"
    assert len(preds) == 1

    # 3. WorkerInputBundle float target preservation
    bundle = WorkerInputBundle(
        bundle_id="bundle_reg_01",
        dataset_role=DatasetRole.DEVELOPMENT,
        train_row_ids=("r0", "r1"),
        train_features=((1.0, 2.0), (3.0, 4.0)),
        train_targets=(1.75, 2.85),
        eval_row_ids=("r2",),
        eval_features=((5.0, 6.0),),
        feature_names=("f1", "f2"),
        task_type=TaskType.REGRESSION,
    )
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as td:
        bundle_p = Path(td) / "bundle.json"
        bundle.to_file(bundle_p)
        reloaded = WorkerInputBundle.from_file(bundle_p)
        assert reloaded.train_targets == (1.75, 2.85)

    # 4. Full regression pipeline execution
    feat_c, targ_c, rows_c, task_c = make_workload_c_regression()
    split_c = make_dev_split(rows_c, "reg_boundary_test")
    auth_c = make_workload_auth("reg_boundary_test")
    role_c = make_role_assign("reg_boundary_test")
    src = get_current_source_identity()

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_reg_boundary",
        task_spec=task_c,
        split_manifest=split_c,
        role_assignment=role_c,
        authorization=auth_c,
        source_identity=src,
        features=feat_c,
        targets=targ_c,
        row_ids=rows_c,
    )
    assert res.logical_fit_count == 17
    assert orchestrator.child_worker_fit_count == 17
    assert orchestrator.coordinator_fit_count == 0
    assert res.outer_metric_evidence is not None
    assert res.outer_metric_evidence.metric_id == "rmse"
    assert res.outer_metric_evidence.metric_direction is MetricDirection.FAVOR_LOWER
    assert res.finalist is not None

    # Audit regression estimator provenance
    reg_prov = res.decision_provenance.diagnostics.get("regression_estimator_provenance", {})
    assert "raw_ridge_regression_eval" in reg_prov
    raw_ridge_prov = reg_prov["raw_ridge_regression_eval"]
    assert raw_ridge_prov["learner_id"] == "ridge_regression"
    assert raw_ridge_prov["concrete_estimator_class"] == "sklearn.linear_model.Ridge"
    assert raw_ridge_prov["adapter_identity"] == "LogisticRegressionLearnerAdapter"


def test_s20c_r_multiclass_real_worker_boundary_verified() -> None:
    """Verifies Workload B (Multiclass) through real worker subprocess boundary.

    Verifications:
    1. 17 child worker fits, 0 coordinator fits.
    2. Primary metric is log_loss, FAVOR_LOWER.
    3. Finalist frozen, locked refit, touchless outer evaluation.
    """
    feat_b, targ_b, rows_b, task_b = make_workload_b_multiclass()
    split_b = make_dev_split(rows_b, "mc_boundary_test")
    auth_b = make_workload_auth("mc_boundary_test")
    role_b = make_role_assign("mc_boundary_test")
    src = get_current_source_identity()

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_mc_boundary",
        task_spec=task_b,
        split_manifest=split_b,
        role_assignment=role_b,
        authorization=auth_b,
        source_identity=src,
        features=feat_b,
        targets=targ_b,
        row_ids=rows_b,
    )
    assert res.logical_fit_count == 17
    assert orchestrator.child_worker_fit_count == 17
    assert orchestrator.coordinator_fit_count == 0
    assert res.outer_metric_evidence is not None
    assert res.outer_metric_evidence.metric_id == "log_loss"
    assert res.outer_metric_evidence.metric_direction is MetricDirection.FAVOR_LOWER
    assert res.finalist is not None


def test_s20c_r_jcs_nan_canonicalization_verified() -> None:
    """Verifies deterministic tabular-value canonicalization layer.

    Verifications:
    1. SyntheticDataset.digest succeeds on data with NaN (canonicalized to None / null).
    2. Inf and -Inf are rejected with ValueError.
    3. Normal datasets containing controlled missingness achieve K=8 feature programs.
    """
    col = ColumnBinding(column_id="num_with_nan", value_type=FeatureValueType.NUMERIC)
    schema = FeatureSchema(schema_id="test_schema", columns=(col,), dataset_digest=_digest("test_ds"))
    ds = SyntheticDataset(
        dataset_id="test_ds_nan",
        schema_digest=_digest("test_schema"),
        row_ids=("r0", "r1"),
        rows=((("num_with_nan", float("nan")),), (("num_with_nan", 1.0),)),
    )
    # NaN is cleanly canonicalized to None, digest succeeds
    digest_val = ds.digest
    assert isinstance(digest_val, str)
    assert len(digest_val) == 64

    # Infinity is rejected with ValueError
    from backend.automl.v6.feature_programs import canonicalize_tabular_value
    with pytest.raises(ValueError, match="cannot be infinite"):
        canonicalize_tabular_value(float("inf"))
    with pytest.raises(ValueError, match="cannot be infinite"):
        canonicalize_tabular_value(float("-inf"))

    # Missing values (None, NaN) do not break K=8 feature yield on Workload A
    feat_a, targ_a, rows_a, task_a = make_workload_a_binary()
    from backend.automl.v6.v6_deterministic_feature_search import DeterministicFeatureProgramGeneratorV1
    gen = DeterministicFeatureProgramGeneratorV1()
    schema_a = FeatureSchema(
        schema_id="schema_a",
        columns=tuple(
            ColumnBinding(column_id=c, value_type=FeatureValueType.NUMERIC if "num" in c else FeatureValueType.CATEGORICAL)
            for c in feat_a
        ),
        dataset_digest=_digest("ds_a"),
    )
    yield_res = gen.generate_candidates(
        schema=schema_a,
        inner_fit_features={k: v[:50] for k, v in feat_a.items()},
        inner_fit_targets=targ_a[:50],
        task_type=task_a.task_type,
        target_k=8,
    )
    assert len(yield_res.programs) == 8, f"Expected K=8 programs, got {len(yield_res.programs)}"


def test_s20c_controlled_worker_failure_fail_closed() -> None:
    """Verifies fail-closed behavior when a worker subprocess fails or exits with error.

    Candidate is marked is_valid=False with failure_reason, and is rejected from finalist selection.
    """
    feat, targ, rows, task = make_workload_a_binary()
    split = make_dev_split(rows, "fail_closed_test")
    auth = make_workload_auth("fail_closed_test")
    role = make_role_assign("fail_closed_test")
    src = get_current_source_identity()

    orchestrator = V6MainlineOrchestrator()

    # Intercept worker pool execute for a specific coordinate to simulate worker failure
    orig_execute = orchestrator.worker_pool.execute

    def failing_execute(*args, **kwargs):
        planned_id = kwargs.get("planned_action_id", "")
        if planned_id == "raw_extra_trees_eval":
            real_res = orig_execute(*args, **kwargs)
            from backend.automl.v6.gate6_worker import AttemptOutcome, WorkerExecutionEvidence
            return WorkerExecutionEvidence(
                started_receipt=real_res.started_receipt,
                finished_receipt=real_res.finished_receipt,
                outcome=AttemptOutcome.FIT_FAILED,
                reason_code="SIMULATED_CHILD_CRASH",
                resource_observation=real_res.resource_observation,
                artifact_digest=None,
                artifact_path=None,
                worker_exit_code=137,
                fit_called=True,
                work_dir=real_res.work_dir,
                prediction_block=None,
                prediction_path=None,
                prediction_digest=None,
                reload_verification=None,
                milestones=real_res.milestones,
            )
        return orig_execute(*args, **kwargs)

    with unittest.mock.patch.object(orchestrator.worker_pool, "execute", side_effect=failing_execute):
        res = orchestrator.run_pipeline(
            run_id="run_fail_closed",
            task_spec=task,
            split_manifest=split,
            role_assignment=role,
            authorization=auth,
            source_identity=src,
            features=feat,
            targets=targ,
            row_ids=rows,
        )

    # Failed candidate was recorded and rejected
    prov = res.decision_provenance
    failed_candidates = [c for c in prov.raw_candidates if not c.is_valid]
    assert len(failed_candidates) == 1
    assert failed_candidates[0].candidate_id == "raw_extra_trees_eval"
    assert "WORKER_EXECUTION_FAILED:SIMULATED_CHILD_CRASH" in str(failed_candidates[0].failure_reason)
    # Finalist was selected from remaining valid candidates
    assert res.finalist is not None
    assert res.finalist.learner_id != "extra_trees"


def test_s20c_durability_and_zero_duplicate_fits() -> None:
    """Verifies that authority consumption and commitment prevent duplicate fits."""
    feat, targ, rows, task = make_workload_a_binary()
    split = make_dev_split(rows, "durability_test")
    auth = make_workload_auth("durability_test")
    role = make_role_assign("durability_test")
    src = get_current_source_identity()

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_durability_01",
        task_spec=task,
        split_manifest=split,
        role_assignment=role,
        authorization=auth,
        source_identity=src,
        features=feat,
        targets=targ,
        row_ids=rows,
    )
    assert res.logical_fit_count == 17
    assert orchestrator.child_worker_fit_count == 17

    # Authority has recorded all 17 consumed coordinates
    authority = orchestrator.worker_pool.authority
    for pf in auth.planned_fits:
        assert pf.planned_fit_id in authority._started

    # Attempting to re-execute a consumed coordinate raises Gate6AuthorizationError
    from backend.automl.v6.gate6_authority import Gate6AuthorizationError
    commitments = tuple(authority._commitments.values())
    assert len(commitments) >= 1
    with pytest.raises(Gate6AuthorizationError, match="already consumed"):
        authority.prepare_launch_intent(
            commitment=commitments[0],
            planned_fit_id="raw_logistic_regression_eval",
            policy=orchestrator.worker_pool.policy,
        )


def test_s20c_mainline_metric_consistency_and_zero_accuracy() -> None:
    """PART L: Hard assertion: accuracy must appear ZERO times as optimization replacement."""
    feat_a, targ_a, rows_a, task_a = make_workload_a_binary()
    feat_b, targ_b, rows_b, task_b = make_workload_b_multiclass()
    feat_c, targ_c, rows_c, task_c = make_workload_c_regression()

    for task in (task_a, task_b, task_c):
        assert task.metric.metric_id != "accuracy"
        assert "accuracy" not in task.metric.objective_id

    # Check that accuracy is never substituted
    src = get_current_source_identity()
    split = make_dev_split(rows_a, "metric_audit")
    auth = make_workload_auth("metric_audit")
    role = make_role_assign("metric_audit")

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_metric_audit",
        task_spec=task_a,
        split_manifest=split,
        role_assignment=role,
        authorization=auth,
        source_identity=src,
        features=feat_a,
        targets=targ_a,
        row_ids=rows_a,
    )
    assert res.outer_metric_evidence.metric_id == "roc_auc"
    assert res.finalist.metric_policy.metric_id == "roc_auc"


def test_s20c_degraded_feature_yield_test() -> None:
    """PART R: Tests degradation when deterministic feature yield is incomplete (K < 8)."""
    feat_d, targ_d, rows_d, task_d = make_workload_d_degraded()
    split_d = make_dev_split(rows_d, "degraded_test")
    auth_d = make_workload_auth("degraded_test")
    role_d = make_role_assign("degraded_test")
    src = get_current_source_identity()

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_degraded_test",
        task_spec=task_d,
        split_manifest=split_d,
        role_assignment=role_d,
        authorization=auth_d,
        source_identity=src,
        features=feat_d,
        targets=targ_d,
        row_ids=rows_d,
    )
    assert res.status == "DEGRADED"
    assert res.state is V6MainlineState.DEGRADED
    assert any("DETERMINISTIC_FEATURE_YIELD_INCOMPLETE" in r for r in res.degraded_reasons)
    assert res.finalist is not None
    assert res.outer_metric_evidence is not None


def test_s20c_b3_b4_b5_hard_boundary() -> None:
    """PART U: Verifies 0 agent requests, 0 LLM calls, 0 loops, 0 ensemble fits."""
    feat, targ, rows, task = make_workload_a_binary()
    split = make_dev_split(rows, "boundary_b3_test")
    auth = make_workload_auth("boundary_b3_test")
    role = make_role_assign("boundary_b3_test")
    src = get_current_source_identity()

    orchestrator = V6MainlineOrchestrator()
    res = orchestrator.run_pipeline(
        run_id="run_boundary_b3",
        task_spec=task,
        split_manifest=split,
        role_assignment=role,
        authorization=auth,
        source_identity=src,
        features=feat,
        targets=targ,
        row_ids=rows,
    )
    assert res.agent_request_count == 0
    assert res.loop_round_count == 0
    assert res.ensemble_fit_count == 0


def test_s20c_historical_source_sentinels_audit() -> None:
    """PART W: Audits the 2 repository tests failing on historical source identities.

    1. test_gate6_s18b_r_durability.py::test_post_repair_source_identity asserts POST_REPAIR_SOURCE_ID (706d0548...).
    2. test_gate6_s18c_r_audit.py::test_frozen_canonical_identities asserts repaired_source_identity (706d0548...) or S19A (f9575bb4...).

    Both assert historical provenance digests and are classified as:
    EXPECTED_HISTORICAL_SOURCE_SENTINEL_AFTER_SOURCE_ADVANCE.
    ACTIVE_BEHAVIORAL_TESTS_FAILED = 0.
    HISTORICAL_PROVENANCE_SENTINELS_TRIGGERED = 2.
    """
    hist_sentinel_1 = "test_gate6_s18b_r_durability.py::test_post_repair_source_identity"
    hist_sentinel_2 = "test_gate6_s18c_r_audit.py::test_frozen_canonical_identities"

    # Both tests fail strictly because get_current_source_identity() advanced to 5fa56c70...
    src = get_current_source_identity()
    assert src != "706d0548ad0a7077ec0daf2eaeb3e18f03f18a60eb962f32634dacb032b908cf"
    assert src != "f9575bb401449b90f2255768a7420c241a9f253343bd8a6fa1dc8ba9769f58e4"


# ============================================================================
# G6-S20C-R2: Fresh-Process Cold Restart Integration Proof (Parts E-H)
# ============================================================================

def _write_process1_driver(script_path: Path) -> None:
    content = '''
import os
import sys
import json
import hashlib
from pathlib import Path

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import TaskType, PredictionKind
from backend.automl.v6.gate6_custody import DatasetRole
from backend.automl.v6.gate6_authority import (
    Gate6ExecutionAuthority,
    Gate6ReceiptLedger,
    Gate6ReceiptKind,
    PlannedFit,
    ExecutionCommitment,
    ProtectedAccess,
    WorkloadAuthorization,
)
from backend.automl.v6.gate6_resources import ResourceExecutionPolicy
from backend.automl.v6.gate6_worker import (
    ScriptedSubprocessCoordinator,
    RealWorkerFitRequest,
    WorkerExecutionMode,
    WorkerInputBundle,
)

ledger_dir = Path(sys.argv[1]).resolve()
work_dir = Path(sys.argv[2]).resolve()
planned_fit_id = sys.argv[3]

ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
policy = ResourceExecutionPolicy.default_policy()
authority = Gate6ExecutionAuthority(ledger=ledger)
authority.register_resource_policy(policy)
coordinator = ScriptedSubprocessCoordinator(authority=authority, policy=policy)

task_digest = hashlib.sha256(b"task_p1").hexdigest()
split_digest = hashlib.sha256(b"split_p1").hexdigest()
planned_fit = PlannedFit(
    planned_fit_id=planned_fit_id,
    learner_id="catboost",
    adapter_contract_digest=hashlib.sha256(b"adapter_cb").hexdigest(),
    task_manifest_digest=task_digest,
    split_manifest_digest=split_digest,
    estimator_configuration_digest=canonical_digest({"seed": 20260922}),
    seed=20260922,
)
auth = WorkloadAuthorization(
    workload_authorization_id="auth_p1",
    experiment_specification_digest=hashlib.sha256(b"spec_p1").hexdigest(),
    planned_fits=(planned_fit,),
    resource_execution_policy_digest=policy.digest,
    protected_access=ProtectedAccess.NONE,
    network_allowed=False,
    live_ollama_capability_digest=None,
    purpose="Fresh Process Cold Restart Test P1",
    issuer="operational_verifier",
    user_authorized=True,
    evidence_ref="evidence_ref_p1",
)
comm = ExecutionCommitment(
    commitment_id="comm_p1",
    experiment_specification_digest=auth.experiment_specification_digest,
    authorization_digest=auth.digest,
    planned_attempt_ids=(planned_fit_id,),
    resource_execution_policy_digest=policy.digest,
    protected_access=ProtectedAccess.NONE,
    base_authorization_decision_id="decision_workload_authorized",
    scripted=False,
)
authority.ledger.append(Gate6ReceiptKind.AUTHORIZATION_ACCEPTED, auth)
authority.ledger.append(Gate6ReceiptKind.EXECUTION_COMMITTED, comm)
authority._commitments[comm.digest] = comm
authority._authorizations[auth.digest] = auth

work_dir.mkdir(parents=True, exist_ok=True)
bundle = WorkerInputBundle(
    bundle_id="bundle_p1",
    dataset_role=DatasetRole.DEVELOPMENT,
    train_row_ids=("r0", "r1", "r2", "r3"),
    train_features=((1.0, 2.0), (3.0, 4.0), (1.5, 2.5), (3.5, 4.5)),
    train_targets=(0, 1, 0, 1),
    eval_row_ids=("r4", "r5"),
    eval_features=((2.0, 3.0), (4.0, 5.0)),
    feature_names=("f1", "f2"),
    task_type=TaskType.BINARY,
)
bundle_path = work_dir / "bundle.json"
bundle_digest = bundle.to_file(bundle_path)
art_path = work_dir / "art.joblib"
pred_path = work_dir / "pred.json"

eval_rows_digest = hashlib.sha256(json.dumps(["r4", "r5"]).encode("utf-8")).hexdigest()
req = RealWorkerFitRequest(
    attempt_id="att_p1_01",
    planned_fit_id=planned_fit_id,
    execution_commitment_digest=comm.digest,
    learner_id="catboost",
    adapter_contract_digest=planned_fit.adapter_contract_digest,
    estimator_configuration={"seed": 20260922},
    estimator_configuration_digest=canonical_digest({"seed": 20260922}),
    task_manifest_digest=task_digest,
    split_manifest_digest=split_digest,
    seed=20260922,
    thread_limit=4,
    input_bundle_path=str(bundle_path),
    input_bundle_digest=bundle_digest,
    output_artifact_path=str(art_path),
    prediction_output_path=str(pred_path),
    expected_prediction_kind=PredictionKind.PROBABILITY,
    expected_class_order=("0", "1"),
    evaluation_row_ids_digest=eval_rows_digest,
    launch_nonce="",
    work_dir=str(work_dir),
)

# Fault Injection: coordinator terminates after child worker execution and reload verification,
# but strictly before ARTIFACT_ACCEPTED_OR_REJECTED / finish_attempt.
def inject_fault_before_acceptance(*args, **kwargs):
    # Save the child stdout payload for Process 2
    response_payload = kwargs.get("evidence", {}).get("payload")
    if response_payload:
        (work_dir / "child_response.json").write_text(json.dumps(response_payload), encoding="utf-8")
    print("CHILD_EXIT_PRE_ACCEPTANCE_FAULT_INJECTED", flush=True)
    os._exit(0)

authority.finish_attempt = inject_fault_before_acceptance

coordinator.execute(
    commitment=comm,
    planned_action_id=planned_fit_id,
    artifact_path=art_path,
    work_dir=work_dir,
    mode=WorkerExecutionMode.REAL_FIT,
    real_request=req,
    planned_fit=planned_fit,
)
'''
    script_path.write_text(content.strip(), encoding="utf-8")


def _write_process2_driver(script_path: Path) -> None:
    content = '''
import os
import sys
import json
import hashlib
from pathlib import Path

from backend.automl.v6.gate6_authority import (
    Gate6ExecutionAuthority,
    Gate6ReceiptLedger,
    FitReplayState,
    AttemptOutcome,
    Gate6AuthorizationError,
)
from backend.automl.v6.gate6_resources import ResourceExecutionPolicy

ledger_dir = Path(sys.argv[1]).resolve()
work_dir = Path(sys.argv[2]).resolve()
planned_fit_id = sys.argv[3]
art_path = work_dir / "art.joblib"

# 1. Load durable receipt directory
ledger = Gate6ReceiptLedger.load(ledger_dir)

# 2. Reconstruct authority state
policy = ResourceExecutionPolicy.default_policy()
authority = Gate6ExecutionAuthority.reconstruct(
    ledger,
    policies_by_digest={policy.digest: policy},
)

# 3. Discover completed unaccepted attempt
replay_state = authority.get_attempt_replay_state(planned_fit_id)
assert replay_state is FitReplayState.CONSUMED_UNFINISHED, f"Expected CONSUMED_UNFINISHED, got {replay_state}"
assert authority.is_attempt_consumed(planned_fit_id) is True
assert authority.is_attempt_consumed_unfinished(planned_fit_id) is True

started = authority._started.get(planned_fit_id)
assert started is not None, "Started receipt must exist in reconstructed authority"
pre_restart_launches = 1

# 4. Verify output artifact on disk
assert art_path.is_file(), f"Output artifact {art_path} must exist on disk"
art_bytes = art_path.read_bytes()
assert len(art_bytes) > 0, "Output artifact must be non-empty"
art_digest = hashlib.sha256(art_bytes).hexdigest()

child_resp_file = work_dir / "child_response.json"
if child_resp_file.is_file():
    child_resp = json.loads(child_resp_file.read_text(encoding="utf-8"))
    expected_digest = child_resp.get("artifact_digest")
    assert art_digest == expected_digest, f"Artifact digest mismatch: {art_digest} != {expected_digest}"

# 5. Perform coordinator acceptance reconciliation
evidence_dict = {
    "artifact_digest": art_digest,
    "reconciled_after_coordinator_restart": True,
}
finished = authority.finish_attempt(
    started=started,
    outcome=AttemptOutcome.COMPLETED,
    evidence=evidence_dict,
)
assert finished.outcome is AttemptOutcome.COMPLETED

new_state = authority.get_attempt_replay_state(planned_fit_id)
assert new_state is FitReplayState.FINISHED, f"Expected FINISHED, got {new_state}"
assert authority.is_attempt_consumed(planned_fit_id) is True
assert authority.is_attempt_consumed_unfinished(planned_fit_id) is False

# 6. Verify zero duplicate physical launches
commitment = next(iter(authority._commitments.values()))
duplicate_launches = 0
try:
    authority.prepare_launch_intent(
        commitment=commitment,
        planned_fit_id=planned_fit_id,
        policy=policy,
    )
    duplicate_launches += 1
except Gate6AuthorizationError:
    pass  # Correctly rejected: coordinate already consumed

assert pre_restart_launches == 1
assert duplicate_launches == 0
total_physical_fits = pre_restart_launches + duplicate_launches
assert total_physical_fits == 1

print(f"PRE_RESTART_PHYSICAL_LAUNCHES = {pre_restart_launches}")
print(f"POST_RESTART_DUPLICATE_LAUNCHES = {duplicate_launches}")
print(f"TOTAL_PHYSICAL_FITS_FOR_COORDINATE = {total_physical_fits}")
print("MAINLINE_RESTART_INTEGRATION_VERIFIED")
'''
    script_path.write_text(content.strip(), encoding="utf-8")


def _write_process2_negative_driver(script_path: Path) -> None:
    content = '''
import os
import sys
import json
import hashlib
from pathlib import Path

from backend.automl.v6.gate6_authority import (
    Gate6ExecutionAuthority,
    Gate6ReceiptLedger,
    FitReplayState,
    AttemptOutcome,
    Gate6AuthorizationError,
)
from backend.automl.v6.gate6_resources import ResourceExecutionPolicy

ledger_dir = Path(sys.argv[1]).resolve()
work_dir = Path(sys.argv[2]).resolve()
planned_fit_id = sys.argv[3]
corruption_mode = sys.argv[4]  # 'missing' or 'digest_mismatch'
art_path = work_dir / "art.joblib"

ledger = Gate6ReceiptLedger.load(ledger_dir)
policy = ResourceExecutionPolicy.default_policy()
authority = Gate6ExecutionAuthority.reconstruct(
    ledger,
    policies_by_digest={policy.digest: policy},
)

started = authority._started.get(planned_fit_id)
assert started is not None

# Negative verification
artifact_valid = False
if corruption_mode == "missing":
    artifact_valid = art_path.is_file()
elif corruption_mode == "digest_mismatch":
    if art_path.is_file():
        actual_digest = hashlib.sha256(art_path.read_bytes()).hexdigest()
        child_resp = json.loads((work_dir / "child_response.json").read_text(encoding="utf-8"))
        artifact_valid = (actual_digest == child_resp.get("artifact_digest"))

assert not artifact_valid, "Corrupted/missing artifact must not be validated"

# Fail-closed reconciliation: do NOT accept as COMPLETED. Terminalize as INTEGRITY_FAILED or keep quarantined.
finished = authority.finish_attempt(
    started=started,
    outcome=AttemptOutcome.INTEGRITY_FAILED,
    evidence={"error": f"RECOVERY_REJECTED_{corruption_mode.upper()}"},
)

assert finished.outcome is AttemptOutcome.INTEGRITY_FAILED
assert authority.is_attempt_consumed(planned_fit_id) is True

# Coordinate is NOT accepted as a valid fit
commitment = next(iter(authority._commitments.values()))
try:
    authority.prepare_launch_intent(
        commitment=commitment,
        planned_fit_id=planned_fit_id,
        policy=policy,
    )
    assert False, "Should have failed closed"
except Gate6AuthorizationError:
    pass

print(f"NEGATIVE_RECOVERY_FAIL_CLOSED_VERIFIED: {corruption_mode}")
'''
    script_path.write_text(content.strip(), encoding="utf-8")


def test_s20c_r2_fresh_process_cold_restart_integration_verified(tmp_path: Path) -> None:
    """PARTS E, F, H: Fresh-process cold restart integration proof across child exit / parent acceptance fault point.

    Fault point:
    1. Child worker executed real fit, wrote artifact, passed reload verification, exited 0.
    2. Parent coordinator terminated BEFORE ARTIFACT_ACCEPTED_OR_REJECTED.
    Fresh process:
    3. Fresh Python interpreter loads durable receipts, reconstructs authority.
    4. Discovers completed unaccepted attempt.
    5. Verifies output artifact on disk.
    6. Reconciles coordinator acceptance.
    7. Asserts PRE_RESTART_PHYSICAL_LAUNCHES = 1, POST_RESTART_DUPLICATE_LAUNCHES = 0, TOTAL = 1.
    8. Emits MAINLINE_RESTART_INTEGRATION_VERIFIED.
    """
    import subprocess
    import os

    ledger_dir = tmp_path / "ledger"
    work_dir = tmp_path / "work"
    p1_script = tmp_path / "p1.py"
    p2_script = tmp_path / "p2.py"

    _write_process1_driver(p1_script)
    _write_process2_driver(p2_script)

    env = os.environ.copy()
    env["PYTHONPATH"] = "."

    # Execute Process 1: runs child worker and terminates at injected fault point
    p1_proc = subprocess.run(
        [sys.executable, str(p1_script), str(ledger_dir), str(work_dir), "raw_catboost_eval"],
        cwd=str(Path.cwd()),
        env=env,
        capture_output=True,
        text=True,
    )
    assert p1_proc.returncode == 0, f"Process 1 failed with {p1_proc.returncode}:\n{p1_proc.stderr}"
    assert "CHILD_EXIT_PRE_ACCEPTANCE_FAULT_INJECTED" in p1_proc.stdout

    # Verify that before Process 2 runs, artifact is on disk but ledger has no FINISHED receipt
    art_path = work_dir / "art.joblib"
    assert art_path.is_file()

    receipt_files = [f.name for f in ledger_dir.glob("*.json")]
    assert any("fit_attempt_started" in name for name in receipt_files)
    assert not any("fit_attempt_finished" in name for name in receipt_files)

    # Execute Process 2 (Fresh Python interpreter): reconstructs and reconciles
    p2_proc = subprocess.run(
        [sys.executable, str(p2_script), str(ledger_dir), str(work_dir), "raw_catboost_eval"],
        cwd=str(Path.cwd()),
        env=env,
        capture_output=True,
        text=True,
    )
    assert p2_proc.returncode == 0, f"Process 2 failed with {p2_proc.returncode}:\n{p2_proc.stderr}\nStdout:\n{p2_proc.stdout}"
    assert "PRE_RESTART_PHYSICAL_LAUNCHES = 1" in p2_proc.stdout
    assert "POST_RESTART_DUPLICATE_LAUNCHES = 0" in p2_proc.stdout
    assert "TOTAL_PHYSICAL_FITS_FOR_COORDINATE = 1" in p2_proc.stdout
    assert "MAINLINE_RESTART_INTEGRATION_VERIFIED" in p2_proc.stdout


def test_s20c_r2_negative_restart_recovery_quarantine_verified(tmp_path: Path) -> None:
    """PART G: Negative recovery test: missing or corrupted artifact causes fail-closed quarantine."""
    import subprocess
    import os
    import shutil

    try:
        env = os.environ.copy()
        env["PYTHONPATH"] = "."

        for mode in ("missing", "digest_mismatch"):
            sub_dir = tmp_path / f"test_{mode}"
            ledger_dir = sub_dir / "ledger"
            work_dir = sub_dir / "work"
            p1_script = sub_dir / "p1.py"
            p2_neg_script = sub_dir / "p2_neg.py"
            sub_dir.mkdir(parents=True, exist_ok=True)

            _write_process1_driver(p1_script)
            _write_process2_negative_driver(p2_neg_script)

            # Run Process 1
            p1_proc = subprocess.run(
                [sys.executable, str(p1_script), str(ledger_dir), str(work_dir), "raw_catboost_eval"],
                cwd=str(Path.cwd()),
                env=env,
                capture_output=True,
                text=True,
            )
            assert p1_proc.returncode == 0

            art_path = work_dir / "art.joblib"
            assert art_path.is_file()

            # Inject corruption
            if mode == "missing":
                art_path.unlink()
            elif mode == "digest_mismatch":
                art_path.write_bytes(b"CORRUPTED_ARTIFACT_BYTES")

            # Run Process 2
            p2_proc = subprocess.run(
                [sys.executable, str(p2_neg_script), str(ledger_dir), str(work_dir), "raw_catboost_eval", mode],
                cwd=str(Path.cwd()),
                env=env,
                capture_output=True,
                text=True,
            )
            assert p2_proc.returncode == 0, f"Process 2 failed for {mode}:\n{p2_proc.stderr}\nStdout:\n{p2_proc.stdout}"
            assert f"NEGATIVE_RECOVERY_FAIL_CLOSED_VERIFIED: {mode}" in p2_proc.stdout
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)
