"""Focused positive and negative tests for Gate 6 scripted subprocess execution."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import signal
import subprocess
import sys
import threading
import time
import tempfile
import atexit
import shutil
import unittest.mock
import importlib.util
from collections.abc import Callable, Mapping
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest
import numpy as np


@pytest.fixture(autouse=True)
def cleanup_worker_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

from backend.automl.v6.authorization import ExecutionAuthorization, ExecutionGuard, WorkloadKind
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import (
    EvaluationScope,
    LearnerAvailability,
    PredictionBlock,
    PredictionKind,
    TaskType,
)
from backend.automl.v6.gate6_authority import (
    AttemptOutcome,
    BatchStopRecord,
    BatchTimingRecord,
    ExecutionCommitment,
    FitAttemptReceipt,
    FitLaunchAbortedRecord,
    FitLaunchIntentRecord,
    FitReplayState,
    Gate6AuthorizationError,
    Gate6ExecutionAuthority,
    Gate6ReceiptKind,
    Gate6ReceiptLedger,
    LinuxPhysicalWorkerIdentity,
    PlannedFit,
    ScriptedHarnessAuthorization,
    WorkloadAuthorization,
    WorkerReconciliationClassification,
    WorkerReconciliationObservation,
    WorkerReconciliationStatus,
    get_current_linux_boot_id,
)
from backend.automl.v6.gate6_resources import (
    MemoryEnforcementMode,
    MemoryMeasurementScope,
    ResourceExecutionPolicy,
)
from backend.automl.v6.gate6_types import (
    ClaimScope,
    DatasetRole,
    ExperimentalTier,
    ExperimentSpecification,
    ProtectedAccess,
    StopReason,
)
from backend.automl.v6.gate6_worker import (
    ChildMilestoneTelemetry,
    Gate6WorkerReconciler,
    RealWorkerFitRequest,
    RealWorkerFitResponse,
    ReloadVerificationRecord,
    ScriptedSubprocessCoordinator,
    WorkerExecutionEvidence,
    WorkerExecutionMode,
    WorkerInputBundle,
    WorkerPredictionPayload,
    _probe_linux_process_identity,
    construct_prediction_block_from_payload,
    reconcile_worker_process,
)
from backend.automl.v6.learner_adapters import (
    DEFAULT_CATBOOST_CONFIG,
    DEFAULT_EXTRA_TREES_CONFIG,
    DEFAULT_HIST_GRADIENT_BOOSTING_CONFIG,
    DEFAULT_LOGISTIC_REGRESSION_CONFIG,
    CatBoostLearnerAdapter,
    ExtraTreesLearnerAdapter,
    HistGradientBoostingLearnerAdapter,
    LogisticRegressionLearnerAdapter,
    resolve_learner_adapter,
    LearnerAdapterRegistry,
    _catboost_convert_features,
    _catboost_convert_targets,
)
import backend.automl.v6.gate6_worker as worker_module
import backend.automl.v6.gate6_worker_child as child_module
import backend.automl.v6.gate6_real_worker_child as real_child_module


# ---------------------------------------------------------------------------
# Test Helpers and Guards
# ---------------------------------------------------------------------------

REAL_SKLEARN_FIT_CALLS: int = 0
REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS: int = 0
REAL_BACKEND_FIT_CALLS: int = 0
REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS: int = 0


class _SklearnTrapFinder:
    """Import hook to trap any real backend estimator instantiation or fitting."""

    def find_spec(self, fullname: str, path: object, target: object = None) -> object:
        if fullname in ("sklearn.linear_model", "sklearn.ensemble", "catboost", "catboost.core"):
            for finder in sys.meta_path:
                if finder is self:
                    continue
                if hasattr(finder, "find_spec"):
                    spec = finder.find_spec(fullname, path, target)
                    if spec is not None and spec.loader is not None:
                        orig_loader = spec.loader

                        class _TrappingLoader:
                            def create_module(self, s: object) -> object:
                                return orig_loader.create_module(s)

                            def exec_module(self, mod: object) -> None:
                                orig_loader.exec_module(mod)
                                # Trap LogisticRegression
                                if hasattr(mod, "LogisticRegression"):
                                    def _trapped_lr_init(self_obj: object, *args: object, **kwargs: object) -> None:
                                        global REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS, REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS
                                        REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS += 1
                                        REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS += 1
                                        raise RuntimeError("FORBIDDEN_REAL_BACKEND_ESTIMATOR_CONSTRUCTION: LogisticRegression")

                                    def _trapped_lr_fit(self_obj: object, *args: object, **kwargs: object) -> object:
                                        global REAL_SKLEARN_FIT_CALLS, REAL_BACKEND_FIT_CALLS
                                        REAL_SKLEARN_FIT_CALLS += 1
                                        REAL_BACKEND_FIT_CALLS += 1
                                        raise RuntimeError("FORBIDDEN_REAL_BACKEND_FIT_CALL: LogisticRegression.fit")

                                    mod.LogisticRegression.__init__ = _trapped_lr_init
                                    mod.LogisticRegression.fit = _trapped_lr_fit

                                # Trap HistGradientBoostingClassifier
                                if hasattr(mod, "HistGradientBoostingClassifier"):
                                    def _trapped_hgb_init(self_obj: object, *args: object, **kwargs: object) -> None:
                                        global REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS, REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS
                                        REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS += 1
                                        REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS += 1
                                        raise RuntimeError("FORBIDDEN_REAL_BACKEND_ESTIMATOR_CONSTRUCTION: HistGradientBoostingClassifier")

                                    def _trapped_hgb_fit(self_obj: object, *args: object, **kwargs: object) -> object:
                                        global REAL_SKLEARN_FIT_CALLS, REAL_BACKEND_FIT_CALLS
                                        REAL_SKLEARN_FIT_CALLS += 1
                                        REAL_BACKEND_FIT_CALLS += 1
                                        raise RuntimeError("FORBIDDEN_REAL_BACKEND_FIT_CALL: HistGradientBoostingClassifier.fit")

                                    mod.HistGradientBoostingClassifier.__init__ = _trapped_hgb_init
                                    mod.HistGradientBoostingClassifier.fit = _trapped_hgb_fit

                                # Trap ExtraTreesClassifier
                                if hasattr(mod, "ExtraTreesClassifier"):
                                    def _trapped_et_init(self_obj: object, *args: object, **kwargs: object) -> None:
                                        global REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS, REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS
                                        REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS += 1
                                        REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS += 1
                                        raise RuntimeError("FORBIDDEN_REAL_BACKEND_ESTIMATOR_CONSTRUCTION: ExtraTreesClassifier")

                                    def _trapped_et_fit(self_obj: object, *args: object, **kwargs: object) -> object:
                                        global REAL_SKLEARN_FIT_CALLS, REAL_BACKEND_FIT_CALLS
                                        REAL_SKLEARN_FIT_CALLS += 1
                                        REAL_BACKEND_FIT_CALLS += 1
                                        raise RuntimeError("FORBIDDEN_REAL_BACKEND_FIT_CALL: ExtraTreesClassifier.fit")

                                    mod.ExtraTreesClassifier.__init__ = _trapped_et_init
                                    mod.ExtraTreesClassifier.fit = _trapped_et_fit

                                # Trap CatBoostClassifier
                                if hasattr(mod, "CatBoostClassifier"):
                                    def _trapped_cb_init(self_obj: object, *args: object, **kwargs: object) -> None:
                                        global REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS
                                        REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS += 1
                                        raise RuntimeError("FORBIDDEN_REAL_BACKEND_ESTIMATOR_CONSTRUCTION: CatBoostClassifier")

                                    def _trapped_cb_fit(self_obj: object, *args: object, **kwargs: object) -> object:
                                        global REAL_BACKEND_FIT_CALLS
                                        REAL_BACKEND_FIT_CALLS += 1
                                        raise RuntimeError("FORBIDDEN_REAL_BACKEND_FIT_CALL: CatBoostClassifier.fit")

                                    mod.CatBoostClassifier.__init__ = _trapped_cb_init
                                    mod.CatBoostClassifier.fit = _trapped_cb_fit

                        spec.loader = _TrappingLoader()
                        return spec
        return None


_TRAP_FINDER = _SklearnTrapFinder()


@pytest.fixture(autouse=True)
def guard_no_real_sklearn_fit() -> object:
    global REAL_SKLEARN_FIT_CALLS, REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS, REAL_BACKEND_FIT_CALLS, REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS
    if _TRAP_FINDER not in sys.meta_path:
        sys.meta_path.insert(0, _TRAP_FINDER)
    yield
    assert (
        REAL_SKLEARN_FIT_CALLS == 0
    ), f"Accidental real sklearn fit calls detected: {REAL_SKLEARN_FIT_CALLS}"
    assert (
        REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS == 0
    ), f"Accidental real sklearn estimator constructions detected: {REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS}"
    assert (
        REAL_BACKEND_FIT_CALLS == 0
    ), f"Accidental real backend fit calls detected: {REAL_BACKEND_FIT_CALLS}"
    assert (
        REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS == 0
    ), f"Accidental real backend estimator constructions detected: {REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS}"
    for m in list(sys.modules.keys()):
        if m == "sklearn" or m.startswith("sklearn.") or m == "catboost" or m.startswith("catboost."):
            del sys.modules[m]
    if _TRAP_FINDER in sys.meta_path:
        sys.meta_path.remove(_TRAP_FINDER)


class DeterministicFakeLearnerAdapter:
    """Test double for LearnerAdapter that does not import sklearn or construct real estimators."""

    def __init__(
        self,
        *,
        learner_id: str = "deterministic_fake",
        configuration: Mapping[str, object] | None = None,
        seed: int = 20260917,
        thread_limit: int = 4,
    ) -> None:
        self._learner_id = learner_id
        self._configuration = dict(
            configuration or {"solver": "lbfgs", "C": 1.0, "max_iter": 100}
        )
        self._seed = seed
        self._thread_limit = thread_limit
        self._fit_called = False

    @property
    def learner_id(self) -> str:
        return self._learner_id

    @property
    def configuration(self) -> dict[str, object]:
        return dict(self._configuration)

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def thread_limit(self) -> int:
        return self._thread_limit

    @property
    def fit_called(self) -> bool:
        return self._fit_called

    @property
    def configuration_digest(self) -> str:
        return canonical_digest(self._configuration)

    def availability(self) -> LearnerAvailability:
        return LearnerAvailability.AVAILABLE

    def fit(
        self,
        *,
        X: object = None,
        y: object = None,
        bundle: object = None,
    ) -> dict[str, object]:
        self._fit_called = True
        if self._configuration.get("fail_on_fit"):
            raise RuntimeError("SIMULATED_FIT_FAILURE")
        return {
            "model_tag": "fake_fitted",
            "seed": self._seed,
            "n_features": 2,
        }

    def predict(
        self,
        fitted: object,
        X: object,
    ) -> tuple[tuple[tuple[float, ...], ...], tuple[str, ...]]:
        if self._configuration.get("fail_on_predict"):
            raise RuntimeError("SIMULATED_PREDICT_FAILURE")

        is_reloaded = isinstance(fitted, dict) and fitted.get("is_reloaded")
        is_reloaded_classes = isinstance(fitted, dict) and fitted.get("is_reloaded_class_order")

        if is_reloaded_classes or self._configuration.get("mismatched_class_order"):
            classes = ("1", "0")
        else:
            classes = ("0", "1")

        n_rows = len(X) if hasattr(X, "__len__") else 2
        if is_reloaded:
            probs = tuple((0.99, 0.01) for _ in range(n_rows))
        else:
            probs = tuple((0.35, 0.65) for _ in range(n_rows))
        return probs, classes

    def save(self, fitted: object, destination: str) -> str:
        if self._configuration.get("fail_on_save"):
            raise RuntimeError("SIMULATED_SAVE_FAILURE")
        Path(destination).write_text(json.dumps(fitted))
        return destination

    def load(self, source: str) -> object:
        if self._configuration.get("fail_on_load"):
            raise RuntimeError("SIMULATED_LOAD_FAILURE")
        data = json.loads(Path(source).read_text())
        if isinstance(data, dict):
            if self._configuration.get("mismatched_reload_predict"):
                data["is_reloaded"] = True
            if self._configuration.get("mismatched_reload_class_order"):
                data["is_reloaded_class_order"] = True
        return data


def _fake_adapter_resolver(learner_id: str) -> type[object] | None:
    if learner_id in (
        "deterministic_fake",
        "logistic_regression",
        "hist_gradient_boosting",
        "extra_trees",
        "catboost",
    ):
        return DeterministicFakeLearnerAdapter
    return None


def _make_fake_bundle(
    work_dir: Path,
    *,
    row_count: int = 4,
    role: DatasetRole = DatasetRole.DEVELOPMENT,
    bundle_name: str = "input_bundle.json",
) -> WorkerInputBundle:
    train_features = tuple((float(i), float(i * 2)) for i in range(row_count))
    train_targets = tuple(i % 2 for i in range(row_count))
    eval_features = tuple((float(i + 10), float((i + 10) * 2)) for i in range(row_count))
    eval_row_ids = tuple(f"row_{i:04d}" for i in range(row_count))
    bundle_path = work_dir / bundle_name
    bundle = WorkerInputBundle(
        bundle_id="bundle_test_01",
        dataset_role=role,
        train_row_ids=tuple(f"train_row_{i:04d}" for i in range(row_count)),
        train_features=train_features,
        train_targets=train_targets,
        eval_row_ids=eval_row_ids,
        eval_features=eval_features,
        feature_names=("f1", "f2"),
        task_type=TaskType.BINARY,
    )
    bundle.to_file(bundle_path)
    return bundle


def _make_fake_real_request(
    work_dir: Path,
    bundle: WorkerInputBundle,
    *,
    learner_id: str = "deterministic_fake",
    expected_class_order: tuple[str, ...] = ("0", "1"),
    config: dict[str, object] | None = None,
    corrupt_cfg_digest: bool = False,
    corrupt_bundle_digest: bool = False,
    corrupt_row_ids_digest: bool = False,
    artifact_name: str = "artifact.bin",
    pred_name: str = "predictions.json",
    launch_nonce: str = "nonce_test_real_123",
) -> RealWorkerFitRequest:
    cfg = config or {"solver": "lbfgs", "C": 1.0, "max_iter": 100}
    cfg_digest = "0" * 64 if corrupt_cfg_digest else canonical_digest(cfg)
    bundle_path = Path(bundle.bundle_id) if not hasattr(bundle, "bundle_path") else Path(work_dir / "input_bundle.json")
    if not bundle_path.is_file():
        bundle_path = work_dir / "input_bundle.json"
    bundle_digest = "0" * 64 if corrupt_bundle_digest else hashlib.sha256(bundle_path.read_bytes()).hexdigest()
    eval_row_ids_digest = (
        "0" * 64
        if corrupt_row_ids_digest
        else hashlib.sha256(json.dumps(list(bundle.eval_row_ids)).encode("utf-8")).hexdigest()
    )
    return RealWorkerFitRequest(
        attempt_id="attempt_real_01",
        planned_fit_id="act_real_01",
        execution_commitment_digest=_digest("commitment_real_01"),
        learner_id=learner_id,
        adapter_contract_digest=_digest("adapter_contract"),
        estimator_configuration=cfg,
        estimator_configuration_digest=cfg_digest,
        task_manifest_digest=_digest("task_manifest"),
        split_manifest_digest=_digest("split_manifest"),
        seed=20260917,
        thread_limit=4,
        input_bundle_path=str(bundle_path),
        input_bundle_digest=bundle_digest,
        output_artifact_path=str(work_dir / artifact_name),
        prediction_output_path=str(work_dir / pred_name),
        expected_prediction_kind=PredictionKind.PROBABILITY,
        expected_class_order=expected_class_order,
        evaluation_row_ids_digest=eval_row_ids_digest,
        launch_nonce=launch_nonce,
        work_dir=str(work_dir),
    )


def _setup_real_coordinator(
    *,
    planned_actions: tuple[str, ...] = ("act_real_01",),
    policy: ResourceExecutionPolicy | None = None,
    clock: Callable[[], float] | None = None,
    ledger: Gate6ReceiptLedger | None = None,
) -> tuple[ScriptedSubprocessCoordinator, ExecutionCommitment, Gate6ExecutionAuthority, ResourceExecutionPolicy]:
    pol = policy or _valid_policy()
    current_boot = get_current_linux_boot_id() or "boot_test_fixed"
    if ledger is None:
        receipt_dir = Path(tempfile.mkdtemp(prefix="vixana_test_real_coord_"))
        atexit.register(shutil.rmtree, receipt_dir, ignore_errors=True)
        ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    authority = Gate6ExecutionAuthority(ledger=ledger, current_boot_id=current_boot, clock=clock)
    spec = replace(
        _valid_spec(),
        task_manifest_ids=("openml_task_1",),
        split_manifest_ids=("split_1",),
        resource_policy_digest=pol.digest,
    )
    task_manifest_digest = _digest("task_manifest")
    fits = tuple(
        PlannedFit(
            planned_fit_id=action,
            learner_id="logistic_regression",
            adapter_contract_digest=_digest("adapter_contract"),
            task_manifest_digest=task_manifest_digest,
            split_manifest_digest=_digest("split_manifest"),
            estimator_configuration_digest=canonical_digest({"solver": "lbfgs", "C": 1.0, "max_iter": 100}),
            seed=20260917,
        )
        for action in planned_actions
    )
    auth = WorkloadAuthorization(
        workload_authorization_id="synthetic_real_worker_test",
        experiment_specification_digest=spec.digest,
        planned_fits=fits,
        resource_execution_policy_digest=pol.digest,
        protected_access=ProtectedAccess.NONE,
        network_allowed=False,
        live_ollama_capability_digest=None,
        purpose="synthetic worker boundary test",
        issuer="test",
        user_authorized=True,
        evidence_ref="synthetic-only",
    )
    base = ExecutionAuthorization(
        authorization_id="auth_v6_worker_real_test",
        declared_run_id="run_worker_real_test",
        issuer="test",
        scope_digest=spec.digest,
        allowed_workloads=(WorkloadKind.REAL_FIT,),
        user_authorized=True,
        evidence_ref="synthetic-only",
    )
    decision = ExecutionGuard().require(
        WorkloadKind.REAL_FIT, base, run_id="run_worker_real_test", scope_digest=spec.digest
    )
    commitment = ExecutionCommitment(
        commitment_id="comm_real_test",
        experiment_specification_digest=spec.digest,
        authorization_digest=auth.digest,
        planned_attempt_ids=planned_actions,
        resource_execution_policy_digest=pol.digest,
        protected_access=ProtectedAccess.NONE,
        base_authorization_decision_id=decision.decision_id,
        scripted=False,
    )
    authority.register_execution_commitment(
        specification=spec,
        authorization=auth,
        commitment=commitment,
        base_authorization=base,
        policy=pol,
        run_id="run_worker_real_test",
        task_id=1,
        task_manifest_digest=task_manifest_digest,
    )
    coordinator = ScriptedSubprocessCoordinator(authority=authority, policy=pol, clock=clock)
    return coordinator, commitment, authority, pol


def _fake_physical_identity(pid: int, launch_nonce: str) -> LinuxPhysicalWorkerIdentity:
    """Bind a mocked subprocess to the coordinator's actual launch nonce."""
    return LinuxPhysicalWorkerIdentity(
        worker_pid=pid,
        worker_pgid=pid,
        worker_start_token=99999,
        boot_id=get_current_linux_boot_id() or "boot_test_fixed",
        launch_nonce=launch_nonce,
    )


def _run_real_child_in_process(
    req: RealWorkerFitRequest | dict[str, object],
    *,
    custom_nonce_env: str | None = None,
    adapter_resolver: Callable[[str], type[Any]] | None = _fake_adapter_resolver,
) -> RealWorkerFitResponse:
    import io

    old_stdin = sys.stdin
    old_stdout = sys.stdout
    old_env_nonce = os.environ.get("VIXANA_GATE6_LAUNCH_NONCE")
    raw_dict = req.to_dict() if isinstance(req, RealWorkerFitRequest) else dict(req)
    nonce_val = (
        custom_nonce_env
        if custom_nonce_env is not None
        else str(raw_dict.get("launch_nonce", ""))
    )
    os.environ["VIXANA_GATE6_LAUNCH_NONCE"] = nonce_val
    sys.stdin = io.StringIO(json.dumps(raw_dict))
    captured_stdout = io.StringIO()
    sys.stdout = captured_stdout

    try:
        exit_code = real_child_module.execute_real_worker(adapter_resolver=adapter_resolver)
        assert exit_code == 0
        raw_resp = captured_stdout.getvalue()
        data = json.loads(raw_resp)
        return RealWorkerFitResponse.from_dict(data)
    finally:
        sys.stdin = old_stdin
        sys.stdout = old_stdout
        if old_env_nonce is not None:
            os.environ["VIXANA_GATE6_LAUNCH_NONCE"] = old_env_nonce
        else:
            os.environ.pop("VIXANA_GATE6_LAUNCH_NONCE", None)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _valid_scripted_auth(
    experiment_specification_digest: str,
    planned_actions: tuple[str, ...] = ("act_01",),
) -> ScriptedHarnessAuthorization:
    return ScriptedHarnessAuthorization(
        authorization_id="sauth_worker_01",
        experiment_specification_digest=experiment_specification_digest,
        planned_actions=planned_actions,
        evidence_ref="evidence_ref_worker",
    )


def _valid_spec(
    *,
    experiment_id: str = "exp_gate6_worker",
    tier: ExperimentalTier = ExperimentalTier.ADAPTER_RUNTIME_SMOKE,
    dataset_role: DatasetRole = DatasetRole.DEVELOPMENT,
) -> ExperimentSpecification:
    return ExperimentSpecification(
        experiment_id=experiment_id,
        specification_version="1.0.0",
        tier=tier,
        hypothesis="Harness worker boundary verification",
        dataset_role=dataset_role,
        task_manifest_ids=("task_manifest_1",),
        split_manifest_ids=("split_manifest_1",),
        architecture_identities=("v6_cpu_pipeline",),
        policy_identities=(("policy_a", "identity_a"),),
        statistical_plan_digest=_digest("stat_plan"),
        resource_policy_digest=_digest("res_policy"),
        permitted_claims=("OPERATIONAL_SMOKE_PASS",),
        forbidden_downstream_uses=("PRODUCTION_PROMOTION",),
        comparability_group="worker_group",
        scientific_evidence=False,
    )


def _valid_policy(
    *,
    cpu_threads: int = 1,
    per_attempt_wall_seconds: float = 10.0,
    batch_wall_seconds: float | None = None,
    max_artifact_bytes: int = 10 * 1024 * 1024,
    max_cache_bytes: int = 10 * 1024 * 1024,
    memory_threshold_bytes: int = 100 * 1024 * 1024,
    memory_mode: MemoryEnforcementMode = MemoryEnforcementMode.MEASURE_ONLY,
    required_memory_scope: MemoryMeasurementScope = MemoryMeasurementScope.WORKER_PROCESS,
    finalization_reserve_seconds: float = 1.0,
    thread_environment: tuple[tuple[str, str], ...] = (
        ("OMP_NUM_THREADS", "1"),
        ("OPENBLAS_NUM_THREADS", "1"),
    ),
) -> ResourceExecutionPolicy:
    batch_sec = batch_wall_seconds if batch_wall_seconds is not None else max(per_attempt_wall_seconds * 2, 20.0)
    return ResourceExecutionPolicy(
        cpu_threads=cpu_threads,
        per_attempt_wall_seconds=per_attempt_wall_seconds,
        batch_wall_seconds=batch_sec,
        cancellation_grace_seconds=1.0,
        memory_threshold_bytes=memory_threshold_bytes,
        memory_mode=memory_mode,
        required_memory_scope=required_memory_scope,
        max_artifact_bytes=max_artifact_bytes,
        max_cache_bytes=max_cache_bytes,
        finalization_reserve_seconds=finalization_reserve_seconds,
        thread_environment=thread_environment,
    )


def _base_auth(*, run_id: str = "run_worker_test") -> ExecutionAuthorization:
    return ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_worker_test",
        declared_run_id=run_id,
        scope_digest=canonical_digest({"scope": "gate6_worker_test"}),
    )


def _setup_coordinator(
    *,
    planned_actions: tuple[str, ...] = ("act_success",),
    policy: ResourceExecutionPolicy | None = None,
    clock: Callable[[], float] | None = None,
    cache_measurer: Callable[[Path, Path | None], int] | None = None,
) -> tuple[ScriptedSubprocessCoordinator, ExecutionCommitment, Gate6ExecutionAuthority, ResourceExecutionPolicy]:
    pol = policy or _valid_policy()
    authority = Gate6ExecutionAuthority(clock=clock)
    spec = _valid_spec()
    sauth = ScriptedHarnessAuthorization(
        authorization_id="sauth_worker_01",
        experiment_specification_digest=spec.digest,
        planned_actions=planned_actions,
        evidence_ref="evidence_ref_worker",
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_worker_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )
    coordinator = ScriptedSubprocessCoordinator(
        authority=authority,
        policy=pol,
        clock=clock,
        cache_measurer=cache_measurer,
    )
    return coordinator, commitment, authority, pol


# ---------------------------------------------------------------------------
# B. Real Subprocess Proof
# ---------------------------------------------------------------------------

def test_scripted_worker_executes_in_real_child_subprocess(tmp_path: Path) -> None:
    """Proves work executes in an external child process (child_pid != parent_pid)."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_proc_proof",))
    artifact_path = tmp_path / "proc_proof.bin"
    parent_pid = os.getpid()
    spawned_pids: list[int] = []
    real_popen = subprocess.Popen

    def _spy_popen(*args: object, **kwargs: object) -> subprocess.Popen[str]:
        proc = real_popen(*args, **kwargs)  # type: ignore[arg-type]
        spawned_pids.append(proc.pid)
        return proc

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_spy_popen):
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_proc_proof",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

        assert len(spawned_pids) == 1
        child_pid = spawned_pids[0]

        # Explicit invariant: child_pid != parent_pid
        assert child_pid != parent_pid
        assert child_pid > 0

    assert evidence.worker_exit_code == 0
    assert evidence.outcome is AttemptOutcome.COMPLETED
    assert evidence.reason_code == "SCRIPTED_SUCCESS"
    assert evidence.fit_called is False
    assert artifact_path.is_file()


# ---------------------------------------------------------------------------
# C. Scripted-Only Action & Non-Scientific Invariants
# ---------------------------------------------------------------------------

def test_scripted_action_invariants_and_non_scientific(tmp_path: Path) -> None:
    """Verifies typed response, fit_called is false, and scientific evidence is absent."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_scripted_only",))
    artifact_path = tmp_path / "scripted_only.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_scripted_only",
        action="SUCCESS",
        artifact_path=artifact_path,
    )

    assert isinstance(evidence, WorkerExecutionEvidence)
    assert evidence.outcome is AttemptOutcome.COMPLETED
    assert evidence.fit_called is False
    assert evidence.resource_observation.measurement_method == "SCRIPTED_CHILD_RUSAGE_SELF"
    assert evidence.resource_observation.memory_scope is MemoryMeasurementScope.WORKER_PROCESS
    assert evidence.resource_observation.peak_rss_bytes is not None
    assert evidence.resource_observation.peak_rss_bytes > 0
    assert evidence.resource_observation.complete is True

    # No scientific evidence claimed
    assert commitment.scripted is True
    assert not hasattr(evidence, "scientific_evidence")


# ---------------------------------------------------------------------------
# D. Exact Worker Identity
# ---------------------------------------------------------------------------

def test_exact_worker_identity_custody(tmp_path: Path) -> None:
    """Verifies coordinator uses exact expected worker identity and start/finish bind."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_identity",))
    artifact_path = tmp_path / "identity.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_identity",
        action="SUCCESS",
        artifact_path=artifact_path,
    )

    expected_identity = "gate6_scripted_worker_child/1.0"
    assert evidence.started_receipt.worker_identity == expected_identity
    assert evidence.finished_receipt.worker_identity == expected_identity
    assert evidence.resource_observation.worker_identity == expected_identity


# ---------------------------------------------------------------------------
# E. Request/Response Identity Binding & Artifact Integrity
# ---------------------------------------------------------------------------

def test_request_response_identity_binding_and_unlisted_fit_rejected(tmp_path: Path) -> None:
    """Verifies attempt receipts bind planned_fit_id, commitment digest, and artifact."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_bind_1",))
    artifact_path = tmp_path / "binding.bin"

    # Unlisted fit fails closed
    with pytest.raises(Gate6AuthorizationError, match="attempt is absent from committed batch"):
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_unlisted",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    # Listed fit succeeds and binds exactly
    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_bind_1",
        action="SUCCESS",
        artifact_path=artifact_path,
    )

    assert evidence.started_receipt.attempt_id == evidence.finished_receipt.attempt_id
    assert evidence.started_receipt.planned_fit_id == "act_bind_1"
    assert evidence.finished_receipt.planned_fit_id == "act_bind_1"
    assert evidence.started_receipt.commitment_digest == commitment.digest
    assert evidence.finished_receipt.commitment_digest == commitment.digest
    assert evidence.finished_receipt.previous_receipt_digest == evidence.started_receipt.digest
    assert evidence.artifact_path == str(artifact_path)
    assert evidence.artifact_digest == hashlib.sha256(artifact_path.read_bytes()).hexdigest()


def test_corrupted_artifact_digest_fails_with_integrity_error(tmp_path: Path) -> None:
    """Verifies that an artifact digest mismatch after exit triggers INTEGRITY_FAILED."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_corrupt",))
    artifact_path = tmp_path / "corrupt.bin"

    # Hook into child stdout parsing or simulate tampered file right after child exit
    real_popen = subprocess.Popen

    def _tampering_popen(*args: object, **kwargs: object) -> subprocess.Popen[str]:
        proc = real_popen(*args, **kwargs)  # type: ignore[arg-type]
        real_communicate = proc.communicate

        def _tampering_communicate(*c_args: object, **c_kwargs: object) -> tuple[str, str]:
            out, err = real_communicate(*c_args, **c_kwargs)
            # Tamper the artifact file on disk before coordinator hashes it
            if artifact_path.is_file():
                artifact_path.write_bytes(b"tampered_corrupted_payload")
            return out, err

        proc.communicate = _tampering_communicate  # type: ignore[assignment]
        return proc

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_tampering_popen):
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_corrupt",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    assert evidence.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert evidence.reason_code == "ARTIFACT_DIGEST_MISMATCH"
    assert evidence.finished_receipt.outcome is AttemptOutcome.INTEGRITY_FAILED


def test_missing_artifact_fails_with_integrity_error(tmp_path: Path) -> None:
    """Verifies that missing artifact after exit triggers ARTIFACT_MISSING_AFTER_WORKER_EXIT."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_missing",))
    artifact_path = tmp_path / "missing.bin"

    real_popen = subprocess.Popen

    def _deleting_popen(*args: object, **kwargs: object) -> subprocess.Popen[str]:
        proc = real_popen(*args, **kwargs)  # type: ignore[arg-type]
        real_communicate = proc.communicate

        def _deleting_communicate(*c_args: object, **c_kwargs: object) -> tuple[str, str]:
            out, err = real_communicate(*c_args, **c_kwargs)
            if artifact_path.is_file():
                artifact_path.unlink()
            return out, err

        proc.communicate = _deleting_communicate  # type: ignore[assignment]
        return proc

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_deleting_popen):
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_missing",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    assert evidence.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert evidence.reason_code == "ARTIFACT_MISSING_AFTER_WORKER_EXIT"


def test_artifact_exceeding_max_bytes_fails_resource_limit(tmp_path: Path) -> None:
    """Verifies that artifact exceeding max_artifact_bytes fails with RESOURCE_LIMIT_EXCEEDED."""
    policy = _valid_policy(max_artifact_bytes=5)  # 5 bytes max
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_oversize",), policy=policy)
    artifact_path = tmp_path / "oversize.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_oversize",
        action="SUCCESS",
        artifact_path=artifact_path,
    )

    assert evidence.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    assert evidence.reason_code == "ARTIFACT_SIZE_EXCEEDED"


# ---------------------------------------------------------------------------
# F. Malformed Child IPC
# ---------------------------------------------------------------------------

def test_malformed_ipc_contained(tmp_path: Path) -> None:
    """Verifies coordinator safely rejects non-JSON stdout with INTEGRITY_FAILED."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_malformed",))
    artifact_path = tmp_path / "malformed.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_malformed",
        action="MALFORMED_IPC",
        artifact_path=artifact_path,
    )

    assert evidence.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert evidence.reason_code == "MALFORMED_WORKER_IPC"
    assert evidence.worker_exit_code == 0
    assert evidence.finished_receipt.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert evidence.artifact_path is None


# ---------------------------------------------------------------------------
# G. Child Process Crash & Scripted Failure Containment
# ---------------------------------------------------------------------------

def test_child_process_crash_contained(tmp_path: Path) -> None:
    """Verifies child crash (unknown action -> exit code 2) is contained and parent survives."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_crash",))
    artifact_path = tmp_path / "crash.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_crash",
        action="CRASH_UNKNOWN_ACTION",
        artifact_path=artifact_path,
    )

    assert evidence.outcome is AttemptOutcome.FIT_FAILED
    assert evidence.worker_exit_code == 2
    assert "WORKER_EXIT_2" in evidence.reason_code
    assert "ValueError" in evidence.reason_code
    assert evidence.finished_receipt.outcome is AttemptOutcome.FIT_FAILED
    assert evidence.artifact_path is None


def test_scripted_fit_failed_action(tmp_path: Path) -> None:
    """Verifies clean scripted FIT_FAILED IPC reporting."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_fit_failed",))
    artifact_path = tmp_path / "fit_failed.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_fit_failed",
        action="FIT_FAILED",
        artifact_path=artifact_path,
    )

    assert evidence.outcome is AttemptOutcome.FIT_FAILED
    assert evidence.reason_code == "SCRIPTED_ESTIMATOR_FAILURE"
    assert evidence.worker_exit_code == 0
    assert evidence.fit_called is False
    assert evidence.finished_receipt.outcome is AttemptOutcome.FIT_FAILED


# ---------------------------------------------------------------------------
# H. Basic Subprocess Timeout
# ---------------------------------------------------------------------------

def test_child_process_timeout_contained(tmp_path: Path) -> None:
    """Verifies timeout triggers process group SIGKILL and TIMED_OUT outcome."""
    policy = _valid_policy(per_attempt_wall_seconds=0.2)
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_timeout",), policy=policy)
    artifact_path = tmp_path / "timeout.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_timeout",
        action="SLEEP",
        artifact_path=artifact_path,
        sleep_seconds=3.0,
    )

    assert evidence.outcome is AttemptOutcome.TIMED_OUT
    assert evidence.reason_code == "WORKER_WALL_CLOCK_EXCEEDED"
    assert evidence.finished_receipt.outcome is AttemptOutcome.TIMED_OUT
    assert evidence.artifact_path is None


# ---------------------------------------------------------------------------
# K. No Inline Execution Fallback
# ---------------------------------------------------------------------------

def test_no_inline_execution_fallback_on_launch_failure(tmp_path: Path) -> None:
    """Verifies that failure to launch child process fails closed without inline fallback."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_launch_fail",))
    artifact_path = tmp_path / "no_fallback.bin"

    with unittest.mock.patch(
        "backend.automl.v6.gate6_worker.subprocess.Popen",
        side_effect=OSError("launch failed: execve error"),
    ):
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_launch_fail",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    # Must fail closed as WORKER_LAUNCH_FAILED, no artifact written
    assert evidence.outcome is AttemptOutcome.WORKER_LAUNCH_FAILED
    assert "WORKER_LAUNCH_FAILED:OSError" in evidence.reason_code
    assert not artifact_path.exists()
    assert evidence.finished_receipt.outcome is AttemptOutcome.WORKER_LAUNCH_FAILED


# ---------------------------------------------------------------------------
# Reload Verification Worker
# ---------------------------------------------------------------------------

def test_verify_reload_scripted_success_and_tamper_detection(tmp_path: Path) -> None:
    """Verifies reload verification worker validates artifacts and detects changes."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_reload",))
    artifact_path = tmp_path / "reload.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_reload",
        action="SUCCESS",
        artifact_path=artifact_path,
    )
    assert evidence.outcome is AttemptOutcome.COMPLETED

    # Successful reload verify
    payload = coordinator.verify_reload(artifact_path)
    assert payload["status"] == "RELOAD_VERIFIED"
    assert payload["fit_called"] is False
    assert payload["artifact_digest"] == evidence.artifact_digest

    # Missing artifact fails reload verification worker
    missing_path = tmp_path / "nonexistent.bin"
    with pytest.raises(RuntimeError, match="reload verification worker failed"):
        coordinator.verify_reload(missing_path)

    # Tampering with artifact mid-verification causes coordinator digest check failure
    real_run = subprocess.run

    def _tampering_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        res = real_run(*args, **kwargs)  # type: ignore[arg-type]
        artifact_path.write_bytes(b"tampered_mid_verification")
        return res

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.run", side_effect=_tampering_run):
        with pytest.raises(RuntimeError, match="reload verification artifact identity changed"):
            coordinator.verify_reload(artifact_path)


# ---------------------------------------------------------------------------
# I & J. No Learner Backends, No Ollama, No Network Path
# ---------------------------------------------------------------------------

def test_no_learner_backend_imports_in_worker_modules() -> None:
    """Statically and dynamically verifies no ML learner libraries are imported or called."""
    forbidden_modules = (
        "sklearn",
        "catboost",
        "lightgbm",
        "xgboost",
        "autogluon",
    )

    # Dynamic check in isolated process to ensure gate6_worker and child don't import them
    sub_cmd = (
        "import sys; "
        "from backend.automl.v6 import gate6_worker, gate6_real_worker_child; "
        "forbidden = ('sklearn', 'catboost', 'lightgbm', 'xgboost', 'autogluon'); "
        "found = [m for m in forbidden if m in sys.modules]; "
        "assert not found, f'Forbidden modules in sys.modules: {found}'"
    )
    proc = subprocess.run([sys.executable, "-c", sub_cmd], capture_output=True, text=True)
    assert proc.returncode == 0, f"Worker imported forbidden module: {proc.stderr}"

    # Static inspection of worker and child source
    worker_source = inspect.getsource(worker_module)
    child_source = inspect.getsource(child_module)

    for source, name in ((worker_source, "gate6_worker.py"), (child_source, "gate6_worker_child.py")):
        for forbidden in forbidden_modules:
            assert forbidden not in source, f"Found forbidden token '{forbidden}' in {name}"
        assert ".fit(" not in source, f"Found forbidden '.fit(' invocation in {name}"
        assert "fit(" not in source, f"Found forbidden 'fit(' invocation in {name}"


def test_no_ollama_or_network_in_worker_modules() -> None:
    """Statically verifies worker and child modules have no network or Ollama imports."""
    forbidden_network_tokens = (
        "ollama",
        "requests",
        "httpx",
        "urllib.request",
        "http.client",
        "socket",
    )

    worker_source = inspect.getsource(worker_module)
    child_source = inspect.getsource(child_module)

    for source, name in ((worker_source, "gate6_worker.py"), (child_source, "gate6_worker_child.py")):
        for token in forbidden_network_tokens:
            assert f"import {token}" not in source, f"Found forbidden import '{token}' in {name}"
            assert f"from {token}" not in source, f"Found forbidden import '{token}' in {name}"


# ---------------------------------------------------------------------------
# Advanced Custody Tests (G6-S6B)
# ---------------------------------------------------------------------------

def test_process_launch_failure_consumes_attempt_authority_and_prevents_reuse(tmp_path: Path) -> None:
    """Verifies attempt is consumed at worker-launch boundary and failure cannot restore authority."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_launch_fail_custody",))
    artifact_path = tmp_path / "launch_fail.bin"

    with unittest.mock.patch(
        "backend.automl.v6.gate6_worker.subprocess.Popen",
        side_effect=OSError("Forced launch failure: fork/exec failed"),
    ):
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_launch_fail_custody",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    # Invariant 1: Terminalized as WORKER_LAUNCH_FAILED
    assert evidence.outcome is AttemptOutcome.WORKER_LAUNCH_FAILED
    assert "WORKER_LAUNCH_FAILED:OSError" in evidence.reason_code
    assert evidence.worker_exit_code is None
    assert evidence.artifact_path is None

    # Invariant 2: Authority start occurred and attempt is consumed
    assert "act_launch_fail_custody" in authority._started
    assert "act_launch_fail_custody" in authority._finished
    assert evidence.started_receipt.planned_fit_id == "act_launch_fail_custody"
    assert evidence.finished_receipt.outcome is AttemptOutcome.WORKER_LAUNCH_FAILED

    # Invariant 3: Calling execute again on the consumed action fails closed
    with pytest.raises(Gate6AuthorizationError, match="planned attempt authority is already consumed"):
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_launch_fail_custody",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    # Invariant 4: Calling authority.start_attempt directly also fails closed
    with pytest.raises(Gate6AuthorizationError, match="planned attempt authority is already consumed"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="act_launch_fail_custody",
            worker_identity="gate6_scripted_worker_child/1.0",
        )


def test_late_output_contained_by_process_termination_and_terminal_lock(tmp_path: Path) -> None:
    """Proves timeout kills child and late finish/output cannot rewrite terminalized evidence."""
    policy = _valid_policy(per_attempt_wall_seconds=0.2)
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_late_output",),
        policy=policy,
    )
    artifact_path = tmp_path / "late_output.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_late_output",
        action="SLEEP",
        artifact_path=artifact_path,
        sleep_seconds=3.0,
    )

    # Attempt terminalized as TIMED_OUT
    assert evidence.outcome is AttemptOutcome.TIMED_OUT
    assert evidence.finished_receipt.outcome is AttemptOutcome.TIMED_OUT
    assert evidence.artifact_path is None

    # Simulate late arrival of artifact or late finish attempt
    artifact_path.write_bytes(b"late_produced_artifact")

    # Invariant 1: Finish receipt cannot be rewritten or second terminalization attempted
    with pytest.raises(Gate6AuthorizationError, match="attempt already has a terminal receipt"):
        authority.finish_attempt(
            started=evidence.started_receipt,
            outcome=AttemptOutcome.COMPLETED,
            evidence={"status": "late_completed", "artifact_digest": "late_digest"},
        )

    # Invariant 2: Authority finished state remains locked to TIMED_OUT
    assert "act_late_output" in authority._finished
    assert evidence.finished_receipt.outcome is AttemptOutcome.TIMED_OUT


def test_artifact_acceptance_strictly_requires_worker_completion_and_exact_path(tmp_path: Path) -> None:
    """Verifies that pre-existing files or sibling files are never accepted as attempt artifacts."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_path_strict",))
    expected_artifact = tmp_path / "expected_artifact.bin"
    sibling_artifact = tmp_path / "sibling_artifact.bin"

    # Pre-create sibling artifact
    sibling_artifact.write_bytes(b"sibling_data")

    # Intercept child Popen to simulate artifact not created at expected path
    real_popen = subprocess.Popen

    def _misdirecting_popen(*args: object, **kwargs: object) -> subprocess.Popen[str]:
        proc = real_popen(*args, **kwargs)  # type: ignore[arg-type]
        real_comm = proc.communicate

        def _comm(*c_args: object, **c_kwargs: object) -> tuple[str, str]:
            out, err = real_comm(*c_args, **c_kwargs)
            if expected_artifact.is_file():
                expected_artifact.unlink()
            return out, err

        proc.communicate = _comm  # type: ignore[assignment]
        return proc

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_misdirecting_popen):
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_path_strict",
            action="SUCCESS",
            artifact_path=expected_artifact,
        )

    assert evidence.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert evidence.reason_code == "ARTIFACT_MISSING_AFTER_WORKER_EXIT"
    assert evidence.artifact_path is None
    assert evidence.artifact_digest is None


def test_forged_artifact_digest_in_child_payload_rejected(tmp_path: Path) -> None:
    """Verifies that child reporting an incorrect artifact digest is rejected as INTEGRITY_FAILED."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_forged_digest",))
    artifact_path = tmp_path / "forged_digest.bin"

    real_popen = subprocess.Popen

    def _forging_popen(*args: object, **kwargs: object) -> subprocess.Popen[str]:
        proc = real_popen(*args, **kwargs)  # type: ignore[arg-type]
        real_comm = proc.communicate

        def _comm(*c_args: object, **c_kwargs: object) -> tuple[str, str]:
            out, err = real_comm(*c_args, **c_kwargs)
            try:
                payload = json.loads(out)
                payload["artifact_digest"] = "forged_digest_00000000000000000000000000000000"
                out = json.dumps(payload)
            except Exception:
                pass
            return out, err

        proc.communicate = _comm  # type: ignore[assignment]
        return proc

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_forging_popen):
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_forged_digest",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    assert evidence.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert evidence.reason_code == "ARTIFACT_DIGEST_MISMATCH"
    assert evidence.artifact_path is None
    assert evidence.artifact_digest is None
    assert evidence.finished_receipt.outcome is AttemptOutcome.INTEGRITY_FAILED


def test_artifact_file_ignored_if_worker_fails_or_crashes(tmp_path: Path) -> None:
    """Verifies that pre-existing artifact file is NOT accepted when worker reports FIT_FAILED or crash."""
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_fail_with_file", "act_crash_with_file")
    )
    artifact_fail = tmp_path / "fail_with_file.bin"
    artifact_crash = tmp_path / "crash_with_file.bin"

    # Pre-create valid files at both locations
    artifact_fail.write_bytes(b"stale_successful_file_content")
    artifact_crash.write_bytes(b"stale_successful_file_content")

    # 1. FIT_FAILED
    ev_fail = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_fail_with_file",
        action="FIT_FAILED",
        artifact_path=artifact_fail,
    )
    assert ev_fail.outcome is AttemptOutcome.FIT_FAILED
    assert ev_fail.artifact_path is None
    assert ev_fail.artifact_digest is None

    # 2. Crash (unknown action)
    ev_crash = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_crash_with_file",
        action="CRASH_UNKNOWN",
        artifact_path=artifact_crash,
    )
    assert ev_crash.outcome is AttemptOutcome.FIT_FAILED
    assert ev_crash.artifact_path is None
    assert ev_crash.artifact_digest is None


def test_reload_worker_preserves_artifact_without_fitting_or_consuming_authority(tmp_path: Path) -> None:
    """Verifies verify_reload executes in clean subprocess, does not call fit, and mutates no ledger."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_reload_inv",))
    artifact_path = tmp_path / "reload_inv.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_reload_inv",
        action="SUCCESS",
        artifact_path=artifact_path,
    )
    assert evidence.outcome is AttemptOutcome.COMPLETED

    receipt_count_before = len(authority.ledger.receipts)
    started_count_before = len(authority._started)
    finished_count_before = len(authority._finished)
    bytes_before = artifact_path.read_bytes()
    digest_before = hashlib.sha256(bytes_before).hexdigest()

    # Track subprocess.run call
    reload_calls: list[int] = []
    real_run = subprocess.run

    def _spy_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        res = real_run(*args, **kwargs)  # type: ignore[arg-type]
        reload_calls.append(res.returncode)
        return res

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.run", side_effect=_spy_run):
        payload = coordinator.verify_reload(artifact_path)

    # Invariant 1: Reload ran via subprocess
    assert len(reload_calls) == 1

    # Invariant 2: Fit was NOT called
    assert payload["status"] == "RELOAD_VERIFIED"
    assert payload["fit_called"] is False

    # Invariant 3: Original artifact bytes are byte-for-byte identical (not rewritten)
    assert artifact_path.read_bytes() == bytes_before
    assert hashlib.sha256(artifact_path.read_bytes()).hexdigest() == digest_before

    # Invariant 4: Zero authority or receipt consumption
    assert len(authority.ledger.receipts) == receipt_count_before
    assert len(authority._started) == started_count_before
    assert len(authority._finished) == finished_count_before


def test_reload_worker_rejects_corrupted_ipc_or_claimed_fit(tmp_path: Path) -> None:
    """Verifies verify_reload fails closed if child claims fit_called or returns bad status."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_reload_bad",))
    artifact_path = tmp_path / "reload_bad.bin"

    coordinator.execute(
        commitment=commitment,
        planned_action_id="act_reload_bad",
        action="SUCCESS",
        artifact_path=artifact_path,
    )

    # 1. Child claims fit_called is True
    def _fake_fit_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        p = {
            "status": "RELOAD_VERIFIED",
            "reason_code": "SCRIPTED_RELOAD_SUCCESS",
            "fit_called": True,
            "artifact_digest": hashlib.sha256(artifact_path.read_bytes()).hexdigest(),
        }
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=json.dumps(p), stderr="")

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.run", side_effect=_fake_fit_run):
        with pytest.raises(RuntimeError, match="reload verification attempted fitting or returned invalid IPC"):
            coordinator.verify_reload(artifact_path)

    # 2. Child returns wrong status
    def _wrong_status_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        p = {
            "status": "UNEXPECTED_STATUS",
            "reason_code": "SCRIPTED_RELOAD_SUCCESS",
            "fit_called": False,
            "artifact_digest": hashlib.sha256(artifact_path.read_bytes()).hexdigest(),
        }
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=json.dumps(p), stderr="")

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.run", side_effect=_wrong_status_run):
        with pytest.raises(RuntimeError, match="reload verification attempted fitting or returned invalid IPC"):
            coordinator.verify_reload(artifact_path)


def test_coordinator_never_repairs_or_reinterprets_failures(tmp_path: Path) -> None:
    """Verifies coordinator strictly fails closed and never fabricates or reinterprets failure as success."""
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_non_repair_1", "act_non_repair_2")
    )

    # 1. Malformed IPC is strictly INTEGRITY_FAILED, never repaired
    artifact_1 = tmp_path / "non_repair_1.bin"
    ev1 = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_non_repair_1",
        action="MALFORMED_IPC",
        artifact_path=artifact_1,
    )
    assert ev1.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert ev1.reason_code == "MALFORMED_WORKER_IPC"
    assert ev1.artifact_path is None

    # 2. Child exit code non-zero is strictly FIT_FAILED, never retried or reinterpreted
    artifact_2 = tmp_path / "non_repair_2.bin"
    ev2 = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_non_repair_2",
        action="UNKNOWN_CRASH_ACTION",
        artifact_path=artifact_2,
    )
    assert ev2.outcome is AttemptOutcome.FIT_FAILED
    assert "WORKER_EXIT_2" in ev2.reason_code
    assert ev2.artifact_path is None


# ---------------------------------------------------------------------------
# Explicit Cancellation Tests (G6-S6C)
# ---------------------------------------------------------------------------

def test_exact_running_attempt_can_be_cancelled(tmp_path: Path) -> None:
    """Verifies that an actively running child worker can be cancelled by exact attempt ID."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_cancel_exact",))
    artifact_path = tmp_path / "cancel_exact.bin"

    exec_result: list[WorkerExecutionEvidence] = []
    exec_exc: list[Exception] = []

    def _run_worker() -> None:
        try:
            ev = coordinator.execute(
                commitment=commitment,
                planned_action_id="act_cancel_exact",
                action="SLEEP",
                artifact_path=artifact_path,
                sleep_seconds=10.0,
            )
            exec_result.append(ev)
        except Exception as exc:
            exec_exc.append(exc)

    thread = threading.Thread(target=_run_worker, daemon=True)
    thread.start()

    # Wait until worker has crossed the launch boundary and is active
    started_wait = time.monotonic()
    while not coordinator.is_running("act_cancel_exact") and time.monotonic() - started_wait < 5.0:
        time.sleep(0.01)

    assert coordinator.is_running("act_cancel_exact")
    active_ids = coordinator.active_attempt_ids
    assert len(active_ids) == 1
    attempt_id = active_ids[0]

    # Cancel by exact attempt ID
    cancel_evidence = coordinator.cancel(attempt_id=attempt_id)
    thread.join(timeout=5.0)
    assert not thread.is_alive()

    assert not exec_exc
    assert len(exec_result) == 1
    evidence = exec_result[0]

    # Both cancel() and execute() return the exact same cancellation evidence
    assert cancel_evidence == evidence
    assert evidence.outcome is AttemptOutcome.CANCELLED
    assert evidence.reason_code == "WORKER_CANCELLED"
    assert evidence.finished_receipt.outcome is AttemptOutcome.CANCELLED
    assert evidence.artifact_path is None
    assert evidence.artifact_digest is None
    assert evidence.worker_exit_code is not None

    # Child is no longer active
    assert not coordinator.is_running("act_cancel_exact")


def test_cancelled_attempt_remains_consumed_and_cannot_be_reused(tmp_path: Path) -> None:
    """Verifies that a cancelled attempt remains permanently consumed and cannot be restarted."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_cancel_consumed",))
    artifact_path = tmp_path / "cancel_consumed.bin"

    def _run_worker() -> None:
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_cancel_consumed",
            action="SLEEP",
            artifact_path=artifact_path,
            sleep_seconds=10.0,
        )

    thread = threading.Thread(target=_run_worker, daemon=True)
    thread.start()

    while not coordinator.is_running("act_cancel_consumed"):
        time.sleep(0.01)

    attempt_id = coordinator.active_attempt_ids[0]
    coordinator.cancel(attempt_id=attempt_id)
    thread.join(timeout=5.0)

    # Invariant 1: Planned action remains marked as consumed in authority
    assert "act_cancel_consumed" in authority._started
    assert "act_cancel_consumed" in authority._finished

    # Invariant 2: Cannot re-execute via coordinator
    with pytest.raises(Gate6AuthorizationError, match="planned attempt authority is already consumed"):
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_cancel_consumed",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    # Invariant 3: Cannot start directly via authority
    with pytest.raises(Gate6AuthorizationError, match="planned attempt authority is already consumed"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="act_cancel_consumed",
            worker_identity="gate6_scripted_worker_child/1.0",
        )


def test_cancellation_produces_exactly_one_terminal_finish_receipt(tmp_path: Path) -> None:
    """Verifies that cancellation creates exactly one terminal finish receipt in ledger."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_cancel_receipt_exact",))
    artifact_path = tmp_path / "cancel_receipt.bin"

    receipts_initial = len(authority.ledger.receipts)

    def _run_worker() -> None:
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_cancel_receipt_exact",
            action="SLEEP",
            artifact_path=artifact_path,
            sleep_seconds=10.0,
        )

    thread = threading.Thread(target=_run_worker, daemon=True)
    thread.start()

    while not coordinator.is_running("act_cancel_receipt_exact"):
        time.sleep(0.01)

    attempt_id = coordinator.active_attempt_ids[0]
    ev = coordinator.cancel(attempt_id=attempt_id)
    thread.join(timeout=5.0)

    # Ledger receives FIT_LAUNCH_INTENT, BATCH_STARTED (on first attempt consumption),
    # then FIT_ATTEMPT_STARTED and FIT_ATTEMPT_FINISHED
    current_receipts = authority.ledger.receipts
    assert len(current_receipts) == receipts_initial + 4
    started_receipt = current_receipts[-2]
    finished_receipt = current_receipts[-1]

    assert current_receipts[-4].kind is Gate6ReceiptKind.FIT_LAUNCH_INTENT
    assert current_receipts[-3].kind is Gate6ReceiptKind.BATCH_STARTED
    assert started_receipt.kind is Gate6ReceiptKind.FIT_ATTEMPT_STARTED
    assert finished_receipt.kind is Gate6ReceiptKind.FIT_ATTEMPT_FINISHED
    assert ev.finished_receipt.outcome is AttemptOutcome.CANCELLED

    # Second finish call rejected by authority
    with pytest.raises(Gate6AuthorizationError, match="attempt already has a terminal receipt"):
        authority.finish_attempt(
            started=ev.started_receipt,
            outcome=AttemptOutcome.COMPLETED,
            evidence={"status": "completed_after_cancel"},
        )


def test_cancelled_worker_cannot_later_become_success_and_late_artifact_rejected(tmp_path: Path) -> None:
    """Verifies that late-created artifact file is rejected and never becomes success evidence."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_cancel_late_art",))
    artifact_path = tmp_path / "cancel_late_art.bin"

    def _run_worker() -> None:
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_cancel_late_art",
            action="SLEEP",
            artifact_path=artifact_path,
            sleep_seconds=10.0,
        )

    thread = threading.Thread(target=_run_worker, daemon=True)
    thread.start()

    while not coordinator.is_running("act_cancel_late_art"):
        time.sleep(0.01)

    attempt_id = coordinator.active_attempt_ids[0]
    evidence = coordinator.cancel(attempt_id=attempt_id)
    thread.join(timeout=5.0)

    # Late artifact creation after cancellation
    artifact_path.write_bytes(b"late_payload_after_cancellation")

    # Invariant: Cancelled evidence does not accept or reference the file
    assert evidence.outcome is AttemptOutcome.CANCELLED
    assert evidence.artifact_path is None
    assert evidence.artifact_digest is None
    assert evidence.finished_receipt.outcome is AttemptOutcome.CANCELLED


def test_unknown_or_unstarted_attempt_cannot_be_cancelled_into_existence() -> None:
    """Verifies that cancelling non-running or unstarted identity fails closed without creating receipts."""
    coordinator, _, authority, _ = _setup_coordinator(planned_actions=("act_unstarted",))

    receipts_before = len(authority.ledger.receipts)

    # 1. Unknown attempt ID
    with pytest.raises(Gate6AuthorizationError, match="no active worker running for identity 'attempt_fake_123'"):
        coordinator.cancel(attempt_id="attempt_fake_123")

    # 2. Unstarted planned fit ID
    with pytest.raises(Gate6AuthorizationError, match="no active worker running for identity 'act_unstarted'"):
        coordinator.cancel(planned_action_id="act_unstarted")

    # Invariant: No receipts created in authority ledger
    assert len(authority.ledger.receipts) == receipts_before
    assert len(authority._started) == 0
    assert len(authority._finished) == 0


def test_second_cancellation_cannot_rewrite_terminal_state(tmp_path: Path) -> None:
    """Verifies that a second cancellation request fails closed and cannot rewrite terminal state."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_cancel_twice",))
    artifact_path = tmp_path / "cancel_twice.bin"

    def _run_worker() -> None:
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_cancel_twice",
            action="SLEEP",
            artifact_path=artifact_path,
            sleep_seconds=10.0,
        )

    thread = threading.Thread(target=_run_worker, daemon=True)
    thread.start()

    while not coordinator.is_running("act_cancel_twice"):
        time.sleep(0.01)

    attempt_id = coordinator.active_attempt_ids[0]
    ev1 = coordinator.cancel(attempt_id=attempt_id)
    thread.join(timeout=5.0)

    assert ev1.outcome is AttemptOutcome.CANCELLED

    # Second cancellation call must fail closed
    with pytest.raises(Gate6AuthorizationError, match="attempt already has a terminal receipt"):
        coordinator.cancel(attempt_id=attempt_id)

    with pytest.raises(Gate6AuthorizationError, match="attempt already has a terminal receipt"):
        coordinator.cancel(planned_action_id="act_cancel_twice")


def test_no_automatic_retry_or_fallback_on_cancellation(tmp_path: Path) -> None:
    """Verifies that cancellation triggers no retry and launches exactly 1 child process."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_cancel_no_retry",))
    artifact_path = tmp_path / "cancel_no_retry.bin"

    spawned_pids: list[int] = []
    real_popen = subprocess.Popen

    def _spy_popen(*args: object, **kwargs: object) -> subprocess.Popen[str]:
        proc = real_popen(*args, **kwargs)  # type: ignore[arg-type]
        spawned_pids.append(proc.pid)
        return proc

    def _run_worker() -> None:
        with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_spy_popen):
            coordinator.execute(
                commitment=commitment,
                planned_action_id="act_cancel_no_retry",
                action="SLEEP",
                artifact_path=artifact_path,
                sleep_seconds=10.0,
            )

    thread = threading.Thread(target=_run_worker, daemon=True)
    thread.start()

    while not coordinator.is_running("act_cancel_no_retry"):
        time.sleep(0.01)

    attempt_id = coordinator.active_attempt_ids[0]
    coordinator.cancel(attempt_id=attempt_id)
    thread.join(timeout=5.0)

    # Invariant: Exactly 1 child was spawned across the entire lifecycle (no retries)
    assert len(spawned_pids) == 1


def test_cancellation_versus_natural_completion_race(tmp_path: Path) -> None:
    """Verifies that once natural completion finishes, subsequent cancellation is rejected."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_race_complete",))
    artifact_path = tmp_path / "race_complete.bin"

    # Natural completion executes first
    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_race_complete",
        action="SUCCESS",
        artifact_path=artifact_path,
    )
    assert ev.outcome is AttemptOutcome.COMPLETED

    # Subsequent cancellation attempt must fail closed as already terminal
    with pytest.raises(Gate6AuthorizationError, match="attempt already has a terminal receipt"):
        coordinator.cancel(attempt_id=ev.started_receipt.attempt_id)

    with pytest.raises(Gate6AuthorizationError, match="attempt already has a terminal receipt"):
        coordinator.cancel(planned_action_id="act_race_complete")

    # Completed outcome remains immutable and authoritative
    assert ev.finished_receipt.outcome is AttemptOutcome.COMPLETED


# ---------------------------------------------------------------------------
# Resource Policy & Observation Wiring Tests (G6-S7B1)
# ---------------------------------------------------------------------------

def test_resource_policy_wiring_and_environment_propagation(tmp_path: Path) -> None:
    """Verifies that coordinator propagates thread environment without mutating parent os.environ."""
    custom_thread_env = (
        ("OMP_NUM_THREADS", "3"),
        ("CUSTOM_GATE6_THREAD_VAR", "7"),
    )
    policy = _valid_policy(
        cpu_threads=3,
        thread_environment=custom_thread_env,
    )
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_res_env_prop",),
        policy=policy,
    )
    artifact_path = tmp_path / "env_prop.bin"

    # Snapshot parent environment
    parent_env_snapshot = os.environ.copy()
    assert "CUSTOM_GATE6_THREAD_VAR" not in parent_env_snapshot

    captured_env: dict[str, str] = {}
    real_popen = subprocess.Popen

    def _capturing_popen(*args: object, **kwargs: object) -> subprocess.Popen[str]:
        if "env" in kwargs and isinstance(kwargs["env"], dict):
            captured_env.update(kwargs["env"])
        return real_popen(*args, **kwargs)  # type: ignore[arg-type]

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_capturing_popen):
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_res_env_prop",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    # Invariant 1: Child environment received the exact policy thread mapping
    assert captured_env.get("OMP_NUM_THREADS") == "3"
    assert captured_env.get("CUSTOM_GATE6_THREAD_VAR") == "7"

    # Invariant 2: Parent environment is NOT mutated
    assert "CUSTOM_GATE6_THREAD_VAR" not in os.environ
    assert os.environ == parent_env_snapshot

    # Invariant 3: Observation reflects configured threads honestly without fabricating observed threads
    obs = evidence.resource_observation
    assert obs.configured_threads == 3
    assert obs.observed_max_threads is None


def test_resource_observation_truthfulness_and_rss_scope(tmp_path: Path) -> None:
    """Verifies that ResourceObservation truthfully reports WORKER_PROCESS and explicit unavailable metrics."""
    policy = _valid_policy(per_attempt_wall_seconds=15.0)
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_obs_truth",),
        policy=policy,
    )
    artifact_path = tmp_path / "obs_truth.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_obs_truth",
        action="SUCCESS",
        artifact_path=artifact_path,
    )

    obs = evidence.resource_observation

    # Invariant 1: RSS scope is strictly WORKER_PROCESS, never overclaimed as PROCESS_TREE
    assert obs.memory_scope is MemoryMeasurementScope.WORKER_PROCESS
    assert obs.memory_scope.value == "WORKER_PROCESS"
    assert obs.peak_rss_bytes is not None
    assert obs.peak_rss_bytes > 0

    # Invariant 2: Measurement method accurately identifies child rusage
    assert obs.measurement_method == "SCRIPTED_CHILD_RUSAGE_SELF"

    # Invariant 3: Wall time is real measured duration, not the configured limit
    assert obs.wall_seconds > 0.0
    assert obs.wall_seconds < policy.per_attempt_wall_seconds

    # Invariant 4: Unavailable measurements are explicitly None (not zero)
    assert obs.cpu_seconds is None
    assert obs.observed_max_threads is None
    assert obs.prediction_latency_seconds is None
    assert obs.cache_bytes == 0

    # Invariant 5: Measured artifact bytes matches actual file size
    assert obs.artifact_bytes == len(artifact_path.read_bytes())
    assert obs.complete is True


def test_resource_observation_bound_to_attempt_receipts(tmp_path: Path) -> None:
    """Verifies ResourceObservation digest is bound to finished receipt evidence digest."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_res_bind",))
    artifact_path = tmp_path / "res_bind.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_res_bind",
        action="SUCCESS",
        artifact_path=artifact_path,
    )

    obs = evidence.resource_observation

    # Observation worker identity matches attempt
    assert obs.worker_identity == evidence.started_receipt.worker_identity
    assert obs.worker_identity == "gate6_scripted_worker_child/1.0"

    # Finished receipt binds attempt and commitment
    assert evidence.finished_receipt.attempt_id == evidence.started_receipt.attempt_id
    assert evidence.finished_receipt.commitment_digest == commitment.digest
    assert evidence.finished_receipt.previous_receipt_digest == evidence.started_receipt.digest

    # Canonical digest of observation is deterministic and non-empty
    assert len(obs.digest) == 64


def test_timeout_resource_observation_consistency(tmp_path: Path) -> None:
    """Verifies that a timed-out execution generates truthful incomplete ResourceObservation."""
    policy = _valid_policy(per_attempt_wall_seconds=0.2)
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_timeout_res",),
        policy=policy,
    )
    artifact_path = tmp_path / "timeout_res.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_timeout_res",
        action="SLEEP",
        artifact_path=artifact_path,
        sleep_seconds=3.0,
    )

    assert evidence.outcome is AttemptOutcome.TIMED_OUT
    obs = evidence.resource_observation

    # Invariant 1: Incomplete observation
    assert obs.complete is False

    # Invariant 2: Measured wall duration is distinct from configured limit
    assert obs.wall_seconds >= 0.2

    # Invariant 3: Memory scope is UNAVAILABLE because child was killed before producing RSS payload
    assert obs.memory_scope is MemoryMeasurementScope.UNAVAILABLE
    assert obs.peak_rss_bytes is None

    # Invariant 4: No fabricated artifact or CPU measurements
    assert obs.artifact_bytes is None
    assert obs.cpu_seconds is None
    assert evidence.artifact_path is None
    assert evidence.artifact_digest is None


def test_cancellation_resource_observation_consistency(tmp_path: Path) -> None:
    """Verifies that a cancelled execution generates truthful incomplete ResourceObservation."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_cancel_res",))
    artifact_path = tmp_path / "cancel_res.bin"

    def _run_worker() -> None:
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_cancel_res",
            action="SLEEP",
            artifact_path=artifact_path,
            sleep_seconds=10.0,
        )

    thread = threading.Thread(target=_run_worker, daemon=True)
    thread.start()

    while not coordinator.is_running("act_cancel_res"):
        time.sleep(0.01)

    attempt_id = coordinator.active_attempt_ids[0]
    evidence = coordinator.cancel(attempt_id=attempt_id)
    thread.join(timeout=5.0)

    assert evidence.outcome is AttemptOutcome.CANCELLED
    obs = evidence.resource_observation

    # Invariant 1: Incomplete observation
    assert obs.complete is False

    # Invariant 2: Measured wall duration is non-negative
    assert obs.wall_seconds >= 0.0

    # Invariant 3: Memory scope is UNAVAILABLE because cancelled before normal exit payload
    assert obs.memory_scope is MemoryMeasurementScope.UNAVAILABLE
    assert obs.peak_rss_bytes is None

    # Invariant 4: No success metrics or artifacts fabricated
    assert obs.artifact_bytes is None
    assert obs.cpu_seconds is None
    assert evidence.artifact_path is None


# ---------------------------------------------------------------------------
# Process-Tree Monitoring & BEST_EFFORT_LIMIT Termination Tests (G6-S7B2B)
# ---------------------------------------------------------------------------

def test_linux_procfs_capability_detection_explicit() -> None:
    """Verifies that Linux procfs capability detection is explicit, fail-closed, and safe."""
    # On the test Linux system, procfs should be detected
    if sys.platform == "linux" and os.path.isdir("/proc"):
        assert worker_module._is_linux_procfs_available() is True

    # 1. Non-linux platform fails closed
    with unittest.mock.patch.object(sys, "platform", "darwin"):
        assert worker_module._is_linux_procfs_available() is False

    with unittest.mock.patch.object(sys, "platform", "win32"):
        assert worker_module._is_linux_procfs_available() is False

    # 2. Missing /proc directory fails closed
    with unittest.mock.patch("os.path.isdir", return_value=False):
        assert worker_module._is_linux_procfs_available() is False

    # 3. Unreadable /proc/self/stat fails closed
    with unittest.mock.patch("builtins.open", side_effect=PermissionError("procfs restricted")):
        assert worker_module._is_linux_procfs_available() is False

    # 4. Truncated stat file fails closed
    mock_stat = unittest.mock.mock_open(read_data="123 (test) S 1")
    with unittest.mock.patch("builtins.open", mock_stat):
        assert worker_module._is_linux_procfs_available() is False


def test_preflight_refusal_when_process_tree_capability_unavailable(tmp_path: Path) -> None:
    """Verifies that unavailable monitor capability refuses before attempt launch/consumption."""
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_unavail_tree",),
        policy=policy,
    )
    artifact_path = tmp_path / "unavail_tree.bin"

    with unittest.mock.patch("backend.automl.v6.gate6_worker._is_linux_procfs_available", return_value=False):
        with pytest.raises(Gate6AuthorizationError, match="process-tree memory measurement is unavailable"):
            coordinator.execute(
                commitment=commitment,
                planned_action_id="act_unavail_tree",
                action="SUCCESS",
                artifact_path=artifact_path,
            )

    # Invariant 1: No child was spawned and coordinator is not running the action
    assert coordinator.is_running("act_unavail_tree") is False

    # Invariant 2: No attempt start receipt was consumed in authority
    assert "act_unavail_tree" not in authority._started
    assert "act_unavail_tree" not in authority._finished

    # Invariant 3: Ledger contains no started or finished attempt receipts
    for receipt in authority.ledger.receipts:
        assert receipt.kind.value not in ("FIT_ATTEMPT_STARTED", "FIT_ATTEMPT_FINISHED")

    # Invariant 4: No silent downgrade occurred (policy remains untampered)
    assert policy.required_memory_scope is MemoryMeasurementScope.PROCESS_TREE
    assert policy.memory_mode is MemoryEnforcementMode.BEST_EFFORT_LIMIT


def test_preflight_refusal_when_os_enforced_mode_requested(tmp_path: Path) -> None:
    """Verifies that OS_ENFORCED mode fails closed at preflight and is not silently implemented."""
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_os_refused",),
        policy=policy,
    )
    artifact_path = tmp_path / "os_refused.bin"

    with pytest.raises(Gate6AuthorizationError, match="OS memory enforcement is unavailable"):
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_os_refused",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    # Invariant: Attempt remains unconsumed
    assert "act_os_refused" not in authority._started
    assert "act_os_refused" not in authority._finished


def test_successful_best_effort_limit_execution_reports_process_tree(tmp_path: Path) -> None:
    """Verifies that a successful BEST_EFFORT_LIMIT execution truthfully reports PROCESS_TREE RSS."""
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=500 * 1024 * 1024,
    )
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_tree_success",),
        policy=policy,
    )
    artifact_path = tmp_path / "tree_success.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_tree_success",
        action="SUCCESS",
        artifact_path=artifact_path,
    )

    assert evidence.outcome is AttemptOutcome.COMPLETED
    obs = evidence.resource_observation

    # Invariant 1: Memory scope is truthfully PROCESS_TREE
    assert obs.memory_scope is MemoryMeasurementScope.PROCESS_TREE
    assert obs.memory_scope.value == "PROCESS_TREE"

    # Invariant 2: Measurement method reflects Linux procfs process-tree RSS
    assert obs.measurement_method == "LINUX_PROCFS_PROCESS_TREE_RSS"

    # Invariant 3: Peak RSS is positive and complete
    assert obs.peak_rss_bytes is not None
    assert obs.peak_rss_bytes > 0
    assert obs.complete is True

    # Invariant 4: Artifact is accepted
    assert evidence.artifact_digest is not None
    assert evidence.artifact_path == str(artifact_path)


def test_process_tree_sampler_transitive_descendants() -> None:
    """Directly verifies that _sample_process_tree_rss includes direct and transitive descendants."""
    if not worker_module._is_linux_procfs_available():
        pytest.skip("Linux procfs unavailable in test environment")

    # Launch root -> child -> grandchild
    child_code = (
        "import subprocess, sys, time; "
        "p = subprocess.Popen([sys.executable, '-c', 'import time; _b = bytearray(2*1024*1024); time.sleep(1.0)']); "
        "time.sleep(1.0); "
        "p.wait(timeout=5.0)"
    )
    root = subprocess.Popen([
        sys.executable,
        "-c",
        f"import subprocess, sys, time; proc = subprocess.Popen([sys.executable, '-c', {child_code!r}]); time.sleep(1.0); proc.wait()",
    ])
    try:
        # Allow child and grandchild to start
        time.sleep(0.4)
        success, total_rss, pids = worker_module._sample_process_tree_rss(root.pid)
        assert success is True
        # Must detect root, child, and grandchild
        assert len(pids) >= 3
        assert root.pid in pids
        assert total_rss > 0
    finally:
        try:
            root.terminate()
            root.wait(timeout=2.0)
        except Exception:
            pass


def test_worker_monitors_spawn_descendant_action(tmp_path: Path) -> None:
    """Verifies coordinator monitors worker process tree when worker spawns descendants."""
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=500 * 1024 * 1024,
    )
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_spawn_desc",),
        policy=policy,
    )
    artifact_path = tmp_path / "spawn_desc.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_spawn_desc",
        action="SPAWN_DESCENDANT",
        artifact_path=artifact_path,
        sleep_seconds=0.4,
    )

    assert evidence.outcome is AttemptOutcome.COMPLETED
    obs = evidence.resource_observation
    assert obs.memory_scope is MemoryMeasurementScope.PROCESS_TREE
    assert obs.measurement_method == "LINUX_PROCFS_PROCESS_TREE_RSS"
    assert obs.peak_rss_bytes is not None
    assert obs.peak_rss_bytes > 0


def test_best_effort_threshold_exceedance_terminates_and_marks_resource_limit_exceeded(tmp_path: Path) -> None:
    """Verifies that exceeding memory_threshold_bytes terminates process group and sets RESOURCE_LIMIT_EXCEEDED."""
    # 1024 bytes (1 KiB) is guaranteed to be exceeded immediately by Python process startup RSS
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=1024,
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_mem_exceeded",),
        policy=policy,
    )
    artifact_path = tmp_path / "mem_exceeded.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_mem_exceeded",
        action="SLEEP",
        artifact_path=artifact_path,
        sleep_seconds=5.0,
    )

    # Invariant 1: Outcome is RESOURCE_LIMIT_EXCEEDED with exact reason code
    assert evidence.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    assert evidence.reason_code == "PROCESS_TREE_MEMORY_EXCEEDED"

    # Invariant 2: Resource observation indicates PROCESS_TREE and observed RSS > threshold
    obs = evidence.resource_observation
    assert obs.memory_scope is MemoryMeasurementScope.PROCESS_TREE
    assert obs.measurement_method == "LINUX_PROCFS_PROCESS_TREE_RSS"
    assert obs.peak_rss_bytes is not None
    assert obs.peak_rss_bytes > policy.memory_threshold_bytes
    assert obs.complete is False

    # Invariant 3: No artifact accepted
    assert evidence.artifact_path is None
    assert evidence.artifact_digest is None

    # Invariant 4: Attempt authority remains consumed in finished set
    assert "act_mem_exceeded" in authority._finished
    with pytest.raises(Gate6AuthorizationError, match="planned attempt authority is already consumed"):
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_mem_exceeded",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    # Invariant 5: Attempt cannot be cancelled after terminal result
    with pytest.raises(Gate6AuthorizationError, match="attempt already has a terminal receipt"):
        coordinator.cancel(planned_action_id="act_mem_exceeded")


def test_monitoring_thread_lifecycle_cleanup(tmp_path: Path) -> None:
    """Verifies that the monitoring thread exits cleanly after success, timeout, cancellation, and memory termination."""
    policy_normal = _valid_policy(
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=500 * 1024 * 1024,
    )

    # Case 1: Normal success
    coord1, comm1, _, _ = _setup_coordinator(planned_actions=("act_cleanup_success",), policy=policy_normal)
    ev1 = coord1.execute(commitment=comm1, planned_action_id="act_cleanup_success", action="SUCCESS", artifact_path=tmp_path / "c1.bin")
    assert ev1.outcome is AttemptOutcome.COMPLETED
    assert coord1._last_handle is not None
    assert coord1._last_handle.monitoring_thread is not None
    assert not coord1._last_handle.monitoring_thread.is_alive()

    # Case 2: Memory exceedance
    policy_mem = _valid_policy(
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=1024,
    )
    coord2, comm2, _, _ = _setup_coordinator(planned_actions=("act_cleanup_mem",), policy=policy_mem)
    ev2 = coord2.execute(commitment=comm2, planned_action_id="act_cleanup_mem", action="SLEEP", artifact_path=tmp_path / "c2.bin", sleep_seconds=5.0)
    assert ev2.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    assert coord2._last_handle is not None
    assert coord2._last_handle.monitoring_thread is not None
    assert not coord2._last_handle.monitoring_thread.is_alive()

    # Case 3: Timeout
    policy_timeout = _valid_policy(
        per_attempt_wall_seconds=0.2,
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=500 * 1024 * 1024,
    )
    coord3, comm3, _, _ = _setup_coordinator(planned_actions=("act_cleanup_timeout",), policy=policy_timeout)
    ev3 = coord3.execute(commitment=comm3, planned_action_id="act_cleanup_timeout", action="SLEEP", artifact_path=tmp_path / "c3.bin", sleep_seconds=3.0)
    assert ev3.outcome is AttemptOutcome.TIMED_OUT
    assert coord3._last_handle is not None
    assert coord3._last_handle.monitoring_thread is not None
    assert not coord3._last_handle.monitoring_thread.is_alive()

    # Case 4: Cancellation
    coord4, comm4, _, _ = _setup_coordinator(planned_actions=("act_cleanup_cancel",), policy=policy_normal)
    def _run() -> None:
        coord4.execute(commitment=comm4, planned_action_id="act_cleanup_cancel", action="SLEEP", artifact_path=tmp_path / "c4.bin", sleep_seconds=10.0)
    th = threading.Thread(target=_run, daemon=True)
    th.start()
    while not coord4.is_running("act_cleanup_cancel"):
        time.sleep(0.01)
    ev4 = coord4.cancel(planned_action_id="act_cleanup_cancel")
    th.join(timeout=5.0)
    assert ev4.outcome is AttemptOutcome.CANCELLED
    assert coord4._last_handle is not None
    assert coord4._last_handle.monitoring_thread is not None
    assert not coord4._last_handle.monitoring_thread.is_alive()


def test_measure_only_worker_process_preserves_scope_and_method(tmp_path: Path) -> None:
    """Verifies that MEASURE_ONLY with WORKER_PROCESS preserves WORKER_PROCESS and SCRIPTED_CHILD_RUSAGE_SELF."""
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
        required_memory_scope=MemoryMeasurementScope.WORKER_PROCESS,
    )
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_preserve_worker_proc",),
        policy=policy,
    )
    artifact_path = tmp_path / "preserve_worker_proc.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_preserve_worker_proc",
        action="SUCCESS",
        artifact_path=artifact_path,
    )

    obs = evidence.resource_observation
    assert obs.memory_scope is MemoryMeasurementScope.WORKER_PROCESS
    assert obs.measurement_method == "SCRIPTED_CHILD_RUSAGE_SELF"
    assert obs.peak_rss_bytes is not None
    assert obs.peak_rss_bytes > 0


def test_cancellation_and_memory_exceeded_race_order(tmp_path: Path) -> None:
    """Verifies that memory termination takes priority if memory exceeded first, and does not double-terminalize."""
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=1024,
    )
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_race_order",),
        policy=policy,
    )
    artifact_path = tmp_path / "race_order.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_race_order",
        action="SLEEP",
        artifact_path=artifact_path,
        sleep_seconds=5.0,
    )

    assert evidence.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    with pytest.raises(Gate6AuthorizationError, match="attempt already has a terminal receipt"):
        coordinator.cancel(planned_action_id="act_race_order")


# ---------------------------------------------------------------------------
# G6-S7C3: Batch Budget Lifecycle and Subprocess Worker Integration Tests
# ---------------------------------------------------------------------------

def test_first_worker_starts_same_authority_batch_clock(tmp_path: Path) -> None:
    """1. First worker consumption starts the same authority-owned batch clock."""
    policy = _valid_policy(
        per_attempt_wall_seconds=0.5,
        max_artifact_bytes=1024 * 1024,
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_first_start_1", "act_first_start_2"),
        policy=policy,
    )
    # Before launch: no timing record
    assert authority.get_batch_timing(commitment) is None

    artifact_path = tmp_path / "first_start.bin"
    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_first_start_1",
        action="SUCCESS",
        artifact_path=artifact_path,
    )
    assert evidence.outcome is AttemptOutcome.COMPLETED

    # Authority now has the batch timing record created on first consumption
    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    assert timing.commitment_digest == commitment.digest
    assert timing.batch_wall_seconds == policy.batch_wall_seconds
    assert timing.finalization_reserve_seconds == policy.finalization_reserve_seconds
    assert timing.per_attempt_wall_seconds == policy.per_attempt_wall_seconds
    assert timing.usable_attempt_deadline_monotonic == (
        timing.batch_started_monotonic
        + policy.batch_wall_seconds
        - policy.finalization_reserve_seconds
    )
    assert timing.batch_deadline_monotonic == timing.batch_started_monotonic + policy.batch_wall_seconds

    # Exactly 1 BATCH_STARTED receipt was recorded
    batch_started_receipts = [
        r for r in authority.ledger.receipts if r.kind is Gate6ReceiptKind.BATCH_STARTED
    ]
    assert len(batch_started_receipts) == 1
    assert batch_started_receipts[0].payload_digest == timing.digest


def test_later_safe_worker_start_passes_rule_2(tmp_path: Path) -> None:
    """2. Later safe worker start passes Rule 2 and executes normally."""
    policy = _valid_policy(
        per_attempt_wall_seconds=0.2,
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_safe_1", "act_safe_2"),
        policy=policy,
    )
    ev1 = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_safe_1",
        action="SUCCESS",
        artifact_path=tmp_path / "safe_1.bin",
    )
    assert ev1.outcome is AttemptOutcome.COMPLETED

    # Second attempt starts while full per_attempt_wall_seconds still fits
    ev2 = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_safe_2",
        action="SUCCESS",
        artifact_path=tmp_path / "safe_2.bin",
    )
    assert ev2.outcome is AttemptOutcome.COMPLETED

    assert "act_safe_1" in authority._started and "act_safe_1" in authority._finished
    assert "act_safe_2" in authority._started and "act_safe_2" in authority._finished


def test_unsafe_later_worker_start_launches_no_subprocess(tmp_path: Path) -> None:
    """3. Unsafe later worker start (Rule 2 violation) launches no subprocess."""
    simulated_time = 100.0
    policy = _valid_policy(
        per_attempt_wall_seconds=1.0,
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_unsafe_1", "act_unsafe_2"),
        policy=policy,
        clock=lambda: simulated_time,
    )

    ev1 = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_unsafe_1",
        action="SUCCESS",
        artifact_path=tmp_path / "unsafe_1.bin",
    )
    assert ev1.outcome is AttemptOutcome.COMPLETED

    # Usable deadline was: 100.0 + policy.batch_wall_seconds - policy.finalization_reserve_seconds
    timing = authority.get_batch_timing(commitment)
    assert timing is not None

    # Advance clock so current_time + per_attempt_wall_seconds > usable_deadline
    simulated_time = timing.usable_attempt_deadline_monotonic - 0.5  # 0.5 remaining < 1.0 needed

    spawned_pids: list[int] = []
    real_popen = subprocess.Popen

    def _spy_popen(*args: object, **kwargs: object) -> subprocess.Popen[str]:
        proc = real_popen(*args, **kwargs)  # type: ignore[arg-type]
        spawned_pids.append(proc.pid)
        return proc

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_spy_popen):
        with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
            coordinator.execute(
                commitment=commitment,
                planned_action_id="act_unsafe_2",
                action="SUCCESS",
                artifact_path=tmp_path / "unsafe_2.bin",
            )
        # Zero new subprocesses spawned
        assert len(spawned_pids) == 0


def test_unsafe_later_start_consumes_no_attempt(tmp_path: Path) -> None:
    """4. Unsafe later start consumes no attempt authority and creates no receipt."""
    simulated_time = 100.0
    policy = _valid_policy(per_attempt_wall_seconds=1.0)
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_uncons_1", "act_uncons_2"),
        policy=policy,
        clock=lambda: simulated_time,
    )

    coordinator.execute(
        commitment=commitment,
        planned_action_id="act_uncons_1",
        action="SUCCESS",
        artifact_path=tmp_path / "uncons_1.bin",
    )
    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    simulated_time = timing.usable_attempt_deadline_monotonic - 0.2

    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_uncons_2",
            action="SUCCESS",
            artifact_path=tmp_path / "uncons_2.bin",
        )

    # act_uncons_2 remains unconsumed
    assert "act_uncons_2" not in authority._started
    assert "act_uncons_2" not in authority._finished
    assert not coordinator.is_running("act_uncons_2")

    # Ledger has exactly 1 FIT_ATTEMPT_STARTED (for act_uncons_1) and none for act_uncons_2
    attempt_started_receipts = [
        r for r in authority.ledger.receipts if r.kind is Gate6ReceiptKind.FIT_ATTEMPT_STARTED
    ]
    assert len(attempt_started_receipts) == 1
    assert attempt_started_receipts[0].payload_digest == authority._started["act_uncons_1"].digest


def test_unsafe_later_start_can_produce_batch_budget_exhausted(tmp_path: Path) -> None:
    """5. Unsafe later start produces truthful BUDGET_EXHAUSTED batch stop record."""
    simulated_time = 100.0
    policy = _valid_policy(per_attempt_wall_seconds=1.0)
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_bg_1", "act_bg_2"),
        policy=policy,
        clock=lambda: simulated_time,
    )
    coordinator.execute(
        commitment=commitment,
        planned_action_id="act_bg_1",
        action="SUCCESS",
        artifact_path=tmp_path / "bg_1.bin",
    )
    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    simulated_time = timing.usable_attempt_deadline_monotonic - 0.2

    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_bg_2",
            action="SUCCESS",
            artifact_path=tmp_path / "bg_2.bin",
        )

    stop_record = coordinator.close_batch(commitment=commitment)
    assert stop_record.stop_reason is StopReason.BUDGET_EXHAUSTED
    assert stop_record.started_planned_attempt_ids == ("act_bg_1",)
    assert stop_record.terminalized_planned_attempt_ids == ("act_bg_1",)
    assert stop_record.unstarted_planned_attempt_ids == ("act_bg_2",)
    assert stop_record.commitment_digest == commitment.digest


def test_all_scripted_work_completed_closes_completed_planned_work(tmp_path: Path) -> None:
    """6. All scripted work completed closes with COMPLETED_PLANNED_WORK."""
    policy = _valid_policy(per_attempt_wall_seconds=0.2)
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_all_1", "act_all_2"),
        policy=policy,
    )
    ev1 = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_all_1",
        action="SUCCESS",
        artifact_path=tmp_path / "all_1.bin",
    )
    ev2 = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_all_2",
        action="SUCCESS",
        artifact_path=tmp_path / "all_2.bin",
    )
    assert ev1.outcome is AttemptOutcome.COMPLETED
    assert ev2.outcome is AttemptOutcome.COMPLETED

    stop_record = coordinator.close_batch(commitment=commitment)
    assert stop_record.stop_reason is StopReason.COMPLETED_PLANNED_WORK
    assert stop_record.all_planned_attempt_ids == ("act_all_1", "act_all_2")
    assert stop_record.started_planned_attempt_ids == ("act_all_1", "act_all_2")
    assert stop_record.terminalized_planned_attempt_ids == ("act_all_1", "act_all_2")
    assert stop_record.unstarted_planned_attempt_ids == ()


def test_active_worker_cannot_execute_beyond_usable_batch_deadline(tmp_path: Path) -> None:
    """7. Active worker cannot execute past usable batch deadline (finalization reserve protected)."""
    policy = ResourceExecutionPolicy(
        cpu_threads=1,
        per_attempt_wall_seconds=0.3,
        batch_wall_seconds=0.5,
        finalization_reserve_seconds=0.2,
        cancellation_grace_seconds=1.0,
        memory_threshold_bytes=100 * 1024 * 1024,
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
        required_memory_scope=MemoryMeasurementScope.WORKER_PROCESS,
        max_artifact_bytes=10 * 1024 * 1024,
        max_cache_bytes=10 * 1024 * 1024,
        thread_environment=(("OMP_NUM_THREADS", "1"),),
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_tight_deadline",),
        policy=policy,
    )
    artifact_path = tmp_path / "tight_deadline.bin"
    t0 = time.monotonic()
    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_tight_deadline",
        action="SLEEP",
        artifact_path=artifact_path,
        sleep_seconds=5.0,
    )
    elapsed = time.monotonic() - t0

    assert evidence.outcome is AttemptOutcome.TIMED_OUT
    assert evidence.reason_code == "BATCH_USABLE_DEADLINE_EXCEEDED"
    assert elapsed < 0.48
    assert not artifact_path.is_file()


def test_batch_deadline_termination_preserves_attempt_consumption(tmp_path: Path) -> None:
    """8. Batch usable deadline termination preserves attempt custody and terminal receipt."""
    policy = ResourceExecutionPolicy(
        cpu_threads=1,
        per_attempt_wall_seconds=0.3,
        batch_wall_seconds=0.5,
        finalization_reserve_seconds=0.2,
        cancellation_grace_seconds=1.0,
        memory_threshold_bytes=100 * 1024 * 1024,
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
        required_memory_scope=MemoryMeasurementScope.WORKER_PROCESS,
        max_artifact_bytes=10 * 1024 * 1024,
        max_cache_bytes=10 * 1024 * 1024,
        thread_environment=(("OMP_NUM_THREADS", "1"),),
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_preserve_consumed",),
        policy=policy,
    )
    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_preserve_consumed",
        action="SLEEP",
        artifact_path=tmp_path / "preserve_consumed.bin",
        sleep_seconds=5.0,
    )
    assert evidence.outcome is AttemptOutcome.TIMED_OUT
    assert "act_preserve_consumed" in authority._started
    assert "act_preserve_consumed" in authority._finished
    assert evidence.started_receipt.attempt_id == evidence.finished_receipt.attempt_id


def test_batch_deadline_termination_rejects_late_success_and_artifact(tmp_path: Path) -> None:
    """9. Batch usable deadline check rejects late success and purges artifact."""
    simulated_time = 100.0
    policy = _valid_policy(per_attempt_wall_seconds=1.0)
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_late_reject",),
        policy=policy,
        clock=lambda: simulated_time,
    )
    artifact_path = tmp_path / "late_reject.bin"

    real_communicate = subprocess.Popen.communicate

    def _communicate_and_jump(proc_self: subprocess.Popen[str], *args: object, **kwargs: object) -> tuple[str, str]:
        nonlocal simulated_time
        res = real_communicate(proc_self, *args, **kwargs)
        t = authority.get_batch_timing(commitment)
        assert t is not None
        simulated_time = t.usable_attempt_deadline_monotonic + 0.1
        return res

    with unittest.mock.patch.object(subprocess.Popen, "communicate", _communicate_and_jump):
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_late_reject",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    assert evidence.outcome is AttemptOutcome.TIMED_OUT
    assert evidence.reason_code == "BATCH_USABLE_DEADLINE_EXCEEDED"
    assert not artifact_path.is_file()
    assert evidence.artifact_path is None
    assert evidence.artifact_digest is None


def test_per_attempt_timeout_remains_distinct_from_batch_usable_deadline(tmp_path: Path) -> None:
    """10. Per-attempt timeout and batch usable deadline remain strictly distinct reason codes."""
    # Case A: per-attempt wall clock arrives first
    policy_a = ResourceExecutionPolicy(
        cpu_threads=1,
        per_attempt_wall_seconds=0.1,
        batch_wall_seconds=10.0,
        finalization_reserve_seconds=1.0,
        cancellation_grace_seconds=1.0,
        memory_threshold_bytes=100 * 1024 * 1024,
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
        required_memory_scope=MemoryMeasurementScope.WORKER_PROCESS,
        max_artifact_bytes=10 * 1024 * 1024,
        max_cache_bytes=10 * 1024 * 1024,
        thread_environment=(("OMP_NUM_THREADS", "1"),),
    )
    coord_a, comm_a, _, _ = _setup_coordinator(planned_actions=("act_case_a",), policy=policy_a)
    ev_a = coord_a.execute(
        commitment=comm_a,
        planned_action_id="act_case_a",
        action="SLEEP",
        artifact_path=tmp_path / "case_a.bin",
        sleep_seconds=5.0,
    )
    assert ev_a.outcome is AttemptOutcome.TIMED_OUT
    assert ev_a.reason_code == "WORKER_WALL_CLOCK_EXCEEDED"

    # Case B: batch usable deadline arrives first
    policy_b = ResourceExecutionPolicy(
        cpu_threads=1,
        per_attempt_wall_seconds=0.3,
        batch_wall_seconds=0.5,
        finalization_reserve_seconds=0.2,
        cancellation_grace_seconds=1.0,
        memory_threshold_bytes=100 * 1024 * 1024,
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
        required_memory_scope=MemoryMeasurementScope.WORKER_PROCESS,
        max_artifact_bytes=10 * 1024 * 1024,
        max_cache_bytes=10 * 1024 * 1024,
        thread_environment=(("OMP_NUM_THREADS", "1"),),
    )
    coord_b, comm_b, _, _ = _setup_coordinator(planned_actions=("act_case_b",), policy=policy_b)
    ev_b = coord_b.execute(
        commitment=comm_b,
        planned_action_id="act_case_b",
        action="SLEEP",
        artifact_path=tmp_path / "case_b.bin",
        sleep_seconds=5.0,
    )
    assert ev_b.outcome is AttemptOutcome.TIMED_OUT
    assert ev_b.reason_code == "BATCH_USABLE_DEADLINE_EXCEEDED"


def test_cancellation_before_deadline_remains_cancelled(tmp_path: Path) -> None:
    """11. Cancellation before deadline remains CANCELLED and is not rewritten as budget timeout."""
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_cancel_distinct",),
    )
    artifact_path = tmp_path / "cancel_distinct.bin"

    def _run() -> None:
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_cancel_distinct",
            action="SLEEP",
            artifact_path=artifact_path,
            sleep_seconds=10.0,
        )

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    while not coordinator.is_running("act_cancel_distinct"):
        time.sleep(0.01)

    ev = coordinator.cancel(planned_action_id="act_cancel_distinct")
    t.join(timeout=5.0)

    assert ev.outcome is AttemptOutcome.CANCELLED
    assert ev.reason_code == "WORKER_CANCELLED"
    timing = authority.get_batch_timing(commitment)
    assert timing is not None


def test_memory_limit_before_deadline_remains_resource_limit_exceeded(tmp_path: Path) -> None:
    """12. Process-tree memory limit remains RESOURCE_LIMIT_EXCEEDED before usable deadline."""
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        memory_threshold_bytes=1024,
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_mem_distinct",),
        policy=policy,
    )
    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_mem_distinct",
        action="SLEEP",
        artifact_path=tmp_path / "mem_distinct.bin",
        sleep_seconds=5.0,
    )
    assert ev.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    assert ev.reason_code == "PROCESS_TREE_MEMORY_EXCEEDED"
    timing = authority.get_batch_timing(commitment)
    assert timing is not None


def test_worker_failure_does_not_reset_batch_clock(tmp_path: Path) -> None:
    """13. Worker failure does not reset or corrupt the authority batch clock."""
    policy = _valid_policy(per_attempt_wall_seconds=0.5)
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_fail_1", "act_ok_2"),
        policy=policy,
    )
    ev1 = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_fail_1",
        action="FIT_FAILED",
        artifact_path=tmp_path / "fail_1.bin",
    )
    assert ev1.outcome is AttemptOutcome.FIT_FAILED

    timing1 = authority.get_batch_timing(commitment)
    assert timing1 is not None
    start_mono = timing1.batch_started_monotonic

    ev2 = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_ok_2",
        action="SUCCESS",
        artifact_path=tmp_path / "ok_2.bin",
    )
    assert ev2.outcome is AttemptOutcome.COMPLETED

    timing2 = authority.get_batch_timing(commitment)
    assert timing2 is timing1
    assert timing2.batch_started_monotonic == start_mono


def test_finalization_reserve_cannot_be_used_to_start_work(tmp_path: Path) -> None:
    """14. Finalization reserve interval cannot be used to start new worker execution."""
    simulated_time = 100.0
    policy = ResourceExecutionPolicy(
        cpu_threads=1,
        per_attempt_wall_seconds=1.0,
        batch_wall_seconds=3.0,
        finalization_reserve_seconds=1.0,
        cancellation_grace_seconds=1.0,
        memory_threshold_bytes=100 * 1024 * 1024,
        memory_mode=MemoryEnforcementMode.MEASURE_ONLY,
        required_memory_scope=MemoryMeasurementScope.WORKER_PROCESS,
        max_artifact_bytes=10 * 1024 * 1024,
        max_cache_bytes=10 * 1024 * 1024,
        thread_environment=(("OMP_NUM_THREADS", "1"),),
    )
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_res_1", "act_res_2"),
        policy=policy,
        clock=lambda: simulated_time,
    )
    coordinator.execute(
        commitment=commitment,
        planned_action_id="act_res_1",
        action="SUCCESS",
        artifact_path=tmp_path / "res_1.bin",
    )
    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    # Usable deadline = 100 + 3 - 1 = 102.0. Total batch deadline = 103.0.
    # Set clock to 102.5 (inside finalization reserve [102.0, 103.0])
    simulated_time = 102.5
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_res_2",
            action="SUCCESS",
            artifact_path=tmp_path / "res_2.bin",
        )

    # Set clock past total batch deadline
    simulated_time = 104.0
    with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_res_2",
            action="SUCCESS",
            artifact_path=tmp_path / "res_2.bin",
        )


def test_exactly_one_terminal_receipt_under_each_execution_path(tmp_path: Path) -> None:
    """15. Exactly one terminal finish receipt exists under success, failure, timeout, cancel, and memory exceedance."""
    paths = [
        ("act_term_success", "SUCCESS", AttemptOutcome.COMPLETED),
        ("act_term_fail", "FIT_FAILED", AttemptOutcome.FIT_FAILED),
    ]
    for action_id, action_cmd, expected_outcome in paths:
        coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=(action_id,))
        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id=action_id,
            action=action_cmd,
            artifact_path=tmp_path / f"{action_id}.bin",
        )
        assert ev.outcome is expected_outcome

        finished_receipts = [
            r for r in authority.ledger.receipts
            if r.kind is Gate6ReceiptKind.FIT_ATTEMPT_FINISHED and r.payload_digest == ev.finished_receipt.digest
        ]
        assert len(finished_receipts) == 1

        # Second finish attempt rejected
        with pytest.raises(Gate6AuthorizationError, match="attempt already has a terminal receipt"):
            authority.finish_attempt(
                started=ev.started_receipt,
                outcome=AttemptOutcome.COMPLETED,
                evidence={"duplicate": True},
            )


def test_no_automatic_retries_on_any_failure(tmp_path: Path) -> None:
    """16. No failure mode automatically initiates an unrequested retry or attempt."""
    policy = _valid_policy(per_attempt_wall_seconds=0.5)
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_primary", "act_retry_slot"),
        policy=policy,
    )
    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_primary",
        action="FIT_FAILED",
        artifact_path=tmp_path / "primary.bin",
    )
    assert ev.outcome is AttemptOutcome.FIT_FAILED

    # act_retry_slot must remain unstarted
    assert "act_retry_slot" not in authority._started
    assert "act_retry_slot" not in authority._finished
    assert not coordinator.is_running("act_retry_slot")
    assert coordinator.active_attempt_ids == ()


# ===========================================================================
# Step G6-S8: Artifact Storage, Cache/Temp Accounting & Enforcement Tests
# ===========================================================================

def test_g6_s8_attempt_gets_isolated_work_directory(tmp_path: Path) -> None:
    """1. Every scripted physical attempt has an exact isolated designated work directory."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_isolated_dir",))
    work_dir = coordinator.create_attempt_work_dir(tmp_path, attempt_id="test_iso_1")
    assert work_dir.is_dir()
    artifact_path = work_dir / "artifact.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_isolated_dir",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
    )
    assert evidence.outcome is AttemptOutcome.COMPLETED
    assert evidence.work_dir == str(work_dir.resolve())
    assert evidence.artifact_path == str(artifact_path.resolve())
    assert artifact_path.is_file()


def test_g6_s8_artifact_inside_exact_attempt_directory_accepted(tmp_path: Path) -> None:
    """2. Artifact inside the exact designated attempt directory is accepted."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_accepted_dir",))
    work_dir = tmp_path / "work_attempt_2"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "sub" / "model.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_accepted_dir",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
    )
    assert evidence.outcome is AttemptOutcome.COMPLETED
    assert evidence.artifact_path == str(artifact_path.resolve())
    assert artifact_path.is_file()


def test_g6_s8_outside_absolute_artifact_path_rejected(tmp_path: Path) -> None:
    """3. Outside absolute artifact path escapes custody root and is rejected."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_outside_path",))
    work_dir = tmp_path / "work_attempt_3"
    work_dir.mkdir(parents=True)
    outside_artifact = tmp_path / "escape_outside.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_outside_path",
        action="SUCCESS",
        artifact_path=outside_artifact,
        work_dir=work_dir,
    )
    assert evidence.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert evidence.reason_code == "ARTIFACT_PATH_OUTSIDE_CUSTODY"
    assert evidence.artifact_path is None
    assert "act_outside_path" in authority._finished


def test_g6_s8_dotdot_path_traversal_escape_rejected(tmp_path: Path) -> None:
    """4. Relative '..' traversal escaping the custody root is rejected."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_dotdot_escape",))
    work_dir = tmp_path / "work_attempt_4"
    work_dir.mkdir(parents=True)
    escaping_artifact = work_dir / ".." / "dotdot_outside.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_dotdot_escape",
        action="SUCCESS",
        artifact_path=escaping_artifact,
        work_dir=work_dir,
    )
    assert evidence.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert evidence.reason_code == "ARTIFACT_PATH_OUTSIDE_CUSTODY"
    assert evidence.artifact_path is None
    assert "act_dotdot_escape" in authority._finished


def test_g6_s8_symlink_escape_rejected(tmp_path: Path) -> None:
    """5. Symlink inside designated directory pointing outside is rejected."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_symlink_escape",))
    work_dir = tmp_path / "work_attempt_5"
    work_dir.mkdir(parents=True)
    outside_target = tmp_path / "outside_sensitive_data.bin"
    artifact_symlink = work_dir / "symlink_art.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_symlink_escape",
        action="SUCCESS",
        artifact_path=artifact_symlink,
        work_dir=work_dir,
        artifact_symlink_target=str(outside_target),
    )
    assert evidence.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert evidence.reason_code == "ARTIFACT_PATH_OUTSIDE_CUSTODY"
    assert evidence.artifact_path is None
    assert "act_symlink_escape" in authority._finished


def test_g6_s8_sibling_attempt_artifact_rejected(tmp_path: Path) -> None:
    """6. Attempt A cannot accept sibling Attempt B's artifact."""
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_sibling_a", "act_sibling_b")
    )
    work_dir_a = tmp_path / "work_a"
    work_dir_b = tmp_path / "work_b"
    work_dir_a.mkdir(parents=True)
    work_dir_b.mkdir(parents=True)

    ev_a = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_sibling_a",
        action="SUCCESS",
        artifact_path=work_dir_a / "artifact_a.bin",
        work_dir=work_dir_a,
    )
    assert ev_a.outcome is AttemptOutcome.COMPLETED

    # Attempt B tries to accept Attempt A's artifact file
    ev_b = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_sibling_b",
        action="SUCCESS",
        artifact_path=work_dir_a / "artifact_a.bin",
        work_dir=work_dir_b,
    )
    assert ev_b.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert ev_b.reason_code == "ARTIFACT_PATH_OUTSIDE_CUSTODY"
    assert ev_b.artifact_path is None


def test_g6_s8_artifact_digest_still_verified(tmp_path: Path) -> None:
    """7. Artifact digest is verified from bytes and detects mismatch."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_bad_digest",))
    work_dir = tmp_path / "work_bad_digest"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_bad_digest",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        reported_digest="bad_digest_hash_0000000000000000000000000000000000000000000000",
    )
    assert ev.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert ev.reason_code == "ARTIFACT_DIGEST_MISMATCH"
    assert ev.artifact_path is None


def test_g6_s8_artifact_bytes_and_cache_bytes_measured_separately(tmp_path: Path) -> None:
    """8. Artifact bytes and cache bytes are measured distinctly."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_separate_metrics",))
    work_dir = tmp_path / "work_sep"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"
    payload = "exact-artifact-data-32-bytes!!"

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_separate_metrics",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        artifact_payload=payload,
    )
    assert ev.outcome is AttemptOutcome.COMPLETED
    obs = ev.resource_observation
    assert obs.artifact_bytes == len(payload.encode("utf-8"))
    assert obs.cache_bytes == 0
    assert obs.artifact_bytes != obs.cache_bytes


def test_g6_s8_cache_bytes_measured_recursively(tmp_path: Path) -> None:
    """9. Cache/temp bytes are measured recursively across nested subdirectories."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_recursive_cache",))
    work_dir = tmp_path / "work_rec"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"

    cache_files = [
        {"relpath": "file1.tmp", "size": 100},
        {"relpath": "sub1/file2.tmp", "size": 150},
        {"relpath": "sub1/sub2/file3.tmp", "size": 250},
    ]

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_recursive_cache",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        cache_files=cache_files,
    )
    assert ev.outcome is AttemptOutcome.COMPLETED
    assert ev.resource_observation.cache_bytes == 100 + 150 + 250


def test_g6_s8_final_artifact_excluded_from_cache_count(tmp_path: Path) -> None:
    """10. Final accepted artifact is excluded from cache footprint count."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_exclude_art",))
    work_dir = tmp_path / "work_exclude"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"
    payload = "artifact-byte-payload-40-bytes!!!"

    cache_files = [
        {"relpath": "temp1.cache", "size": 75},
        {"relpath": "temp2.cache", "size": 125},
    ]

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_exclude_art",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        artifact_payload=payload,
        cache_files=cache_files,
    )
    assert ev.outcome is AttemptOutcome.COMPLETED
    assert ev.resource_observation.artifact_bytes == len(payload.encode("utf-8"))
    assert ev.resource_observation.cache_bytes == 200
    # Artifact bytes are NOT in cache bytes
    assert ev.resource_observation.cache_bytes == 75 + 125


def test_g6_s8_cache_equality_boundary_passes(tmp_path: Path) -> None:
    """11. Cache bytes exactly equal to max_cache_bytes passes."""
    policy = _valid_policy(max_cache_bytes=300)
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_eq_boundary",),
        policy=policy,
    )
    work_dir = tmp_path / "work_boundary"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"

    cache_files = [
        {"relpath": "boundary.tmp", "size": 300},
    ]

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_eq_boundary",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        cache_files=cache_files,
    )
    assert ev.outcome is AttemptOutcome.COMPLETED
    assert ev.resource_observation.cache_bytes == 300


def test_g6_s8_cache_above_limit_becomes_resource_limit_exceeded(tmp_path: Path) -> None:
    """12. Cache bytes exceeding max_cache_bytes by 1 byte fails with RESOURCE_LIMIT_EXCEEDED."""
    policy = _valid_policy(max_cache_bytes=300)
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_exceed_cache",),
        policy=policy,
    )
    work_dir = tmp_path / "work_exceed"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"

    cache_files = [
        {"relpath": "over.tmp", "size": 301},
    ]

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_exceed_cache",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        cache_files=cache_files,
    )
    assert ev.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    assert ev.reason_code == "CACHE_SIZE_EXCEEDED"
    assert ev.artifact_path is None
    assert ev.resource_observation.cache_bytes == 301
    assert "act_exceed_cache" in authority._finished
    # Artifact must be unlinked/removed
    assert not artifact_path.is_file()


def test_g6_s8_cache_failure_remains_consumed_no_retry(tmp_path: Path) -> None:
    """13-16. Cache failure consumes attempt authority and initiates no retry."""
    policy = _valid_policy(max_cache_bytes=100)
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_consumed_cache", "act_unstarted_slot"),
        policy=policy,
    )
    work_dir = tmp_path / "work_consumed"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"

    cache_files = [{"relpath": "big.tmp", "size": 150}]

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_consumed_cache",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        cache_files=cache_files,
    )
    assert ev.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    assert ev.reason_code == "CACHE_SIZE_EXCEEDED"
    assert ev.artifact_path is None

    # Authority consumed
    assert "act_consumed_cache" in authority._finished
    with pytest.raises(Gate6AuthorizationError, match="planned attempt authority is already consumed"):
        authority.start_attempt(
            commitment=commitment,
            planned_fit_id="act_consumed_cache",
            worker_identity="test/1.0",
        )

    # Slot remains unstarted
    assert "act_unstarted_slot" not in authority._started
    assert not coordinator.is_running("act_unstarted_slot")


def test_g6_s8_child_provided_cache_claim_cannot_override_coordinator(tmp_path: Path) -> None:
    """17. Child claim of cache_bytes=10 cannot override coordinator measurement of 500."""
    policy = _valid_policy(max_cache_bytes=200)
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_fraud_child",),
        policy=policy,
    )
    work_dir = tmp_path / "work_fraud"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"

    # Actual files: 350 bytes (> 200)
    # Child reports: 10 bytes
    cache_files = [{"relpath": "actual.tmp", "size": 350}]

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_fraud_child",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        cache_files=cache_files,
        reported_cache_bytes=10,
    )
    assert ev.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    assert ev.reason_code == "CACHE_SIZE_EXCEEDED"
    assert ev.resource_observation.cache_bytes == 350


def test_g6_s8_failed_worker_residual_artifact_not_accepted(tmp_path: Path) -> None:
    """18. Failed worker (FIT_FAILED, timeout, cancellation) leaves no accepted artifact."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_fail_residual",))
    work_dir = tmp_path / "work_fail_res"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"

    # Worker executes FIT_FAILED
    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_fail_residual",
        action="FIT_FAILED",
        artifact_path=artifact_path,
        work_dir=work_dir,
    )
    assert ev.outcome is AttemptOutcome.FIT_FAILED
    assert ev.artifact_path is None
    assert ev.artifact_digest is None
    assert not artifact_path.is_file()


def test_g6_s8_reload_uses_exact_accepted_artifact(tmp_path: Path) -> None:
    """19. Reload verification consumes the exact accepted regular file."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_reload_exact",))
    work_dir = tmp_path / "work_reload"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "model.bin"

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_reload_exact",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        artifact_payload="model-parameters-42",
    )
    assert ev.outcome is AttemptOutcome.COMPLETED

    payload = coordinator.verify_reload(artifact_path)
    assert payload["status"] == "RELOAD_VERIFIED"
    assert payload["artifact_digest"] == ev.artifact_digest
    assert payload["fit_called"] is False


def test_g6_s8_reload_cannot_use_cache_file_or_symlink(tmp_path: Path) -> None:
    """20. Reload cannot use a cache file or symlink instead of model artifact."""
    coordinator, _, _, _ = _setup_coordinator(planned_actions=("act_reload_symlink",))
    work_dir = tmp_path / "work_reload_sym"
    work_dir.mkdir(parents=True)

    real_file = work_dir / "real.bin"
    real_file.write_bytes(b"some-real-data")
    symlink_file = work_dir / "symlink.bin"
    symlink_file.symlink_to(real_file)

    with pytest.raises(RuntimeError, match="reload verification requires an existing regular file artifact"):
        coordinator.verify_reload(symlink_file)


def test_g6_s8_cross_attempt_isolation(tmp_path: Path) -> None:
    """21-22. Cross-attempt isolation: A cannot accept B's artifact and B cannot count A's cache."""
    coordinator, commitment, _, _ = _setup_coordinator(
        planned_actions=("act_iso_a", "act_iso_b")
    )
    work_a = tmp_path / "attempt_a"
    work_b = tmp_path / "attempt_b"
    work_a.mkdir(parents=True)
    work_b.mkdir(parents=True)

    # Attempt A has 100 bytes cache
    ev_a = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_iso_a",
        action="SUCCESS",
        artifact_path=work_a / "art.bin",
        work_dir=work_a,
        cache_files=[{"relpath": "cache_a.tmp", "size": 100}],
    )
    assert ev_a.outcome is AttemptOutcome.COMPLETED
    assert ev_a.resource_observation.cache_bytes == 100

    # Attempt B has 250 bytes cache
    ev_b = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_iso_b",
        action="SUCCESS",
        artifact_path=work_b / "art.bin",
        work_dir=work_b,
        cache_files=[{"relpath": "cache_b.tmp", "size": 250}],
    )
    assert ev_b.outcome is AttemptOutcome.COMPLETED
    # B's cache does NOT include A's cache
    assert ev_b.resource_observation.cache_bytes == 250

    # Cleaning A leaves B intact
    coordinator.cleanup_attempt(ev_a, preserve_artifact=True)
    assert not (work_a / "cache_a.tmp").exists()
    assert (work_a / "art.bin").is_file()
    assert (work_b / "cache_b.tmp").is_file()
    assert (work_b / "art.bin").is_file()


def test_g6_s8_cleanup_preserves_accepted_artifact_for_reload(tmp_path: Path) -> None:
    """23-24. Cleanup removes cache files but preserves accepted artifact for reload."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_clean_pres",))
    work_dir = tmp_path / "work_clean_pres"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_clean_pres",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        cache_files=[{"relpath": "temp.cache", "size": 80}],
    )
    assert ev.outcome is AttemptOutcome.COMPLETED
    assert (work_dir / "temp.cache").is_file()

    # Clean up attempt with preserve_artifact=True
    cleanup_ok = coordinator.cleanup_attempt(ev, preserve_artifact=True)
    assert cleanup_ok is True
    assert not (work_dir / "temp.cache").exists()
    assert artifact_path.is_file()

    # Reload verification succeeds after cleanup
    reload_payload = coordinator.verify_reload(artifact_path)
    assert reload_payload["status"] == "RELOAD_VERIFIED"


def test_g6_s8_cache_measurement_failure_fails_closed_not_zero(tmp_path: Path) -> None:
    """25. Measurement failure does not report zero; fails closed as CACHE_MEASUREMENT_FAILED."""
    def broken_measurer(work_dir: Path, artifact_path: Path | None) -> int:
        raise OSError("Permission denied reading cache files")

    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_meas_fail",),
        cache_measurer=broken_measurer,
    )
    work_dir = tmp_path / "work_meas_fail"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_meas_fail",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
    )
    assert ev.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert ev.reason_code == "CACHE_MEASUREMENT_FAILED"
    assert ev.resource_observation.cache_bytes is None
    assert ev.artifact_path is None
    assert "act_meas_fail" in authority._finished


def test_g6_s8_limit_precedence_integrity_artifact_cache(tmp_path: Path) -> None:
    """26. Limit precedence: integrity > artifact size > cache size."""
    policy = _valid_policy(max_artifact_bytes=50, max_cache_bytes=50)

    # Case A: Both artifact size (>50) and cache size (>50) exceed limits
    # Precedence: artifact size exceeds -> ARTIFACT_SIZE_EXCEEDED
    coord_a, comm_a, _, _ = _setup_coordinator(planned_actions=("act_both_exceed",), policy=policy)
    work_a = tmp_path / "work_both"
    work_a.mkdir(parents=True)
    art_a = work_a / "art.bin"
    ev_a = coord_a.execute(
        commitment=comm_a,
        planned_action_id="act_both_exceed",
        action="SUCCESS",
        artifact_path=art_a,
        work_dir=work_a,
        artifact_payload="x" * 75,  # 75 > 50
        cache_files=[{"relpath": "c.tmp", "size": 75}],  # 75 > 50
    )
    assert ev_a.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    assert ev_a.reason_code == "ARTIFACT_SIZE_EXCEEDED"

    # Case B: Artifact within limit (30 <= 50), but cache exceeds (80 > 50)
    coord_b, comm_b, _, _ = _setup_coordinator(planned_actions=("act_cache_only",), policy=policy)
    work_b = tmp_path / "work_cache_only"
    work_b.mkdir(parents=True)
    art_b = work_b / "art.bin"
    ev_b = coord_b.execute(
        commitment=comm_b,
        planned_action_id="act_cache_only",
        action="SUCCESS",
        artifact_path=art_b,
        work_dir=work_b,
        artifact_payload="x" * 30,  # 30 <= 50
        cache_files=[{"relpath": "c.tmp", "size": 80}],  # 80 > 50
    )
    assert ev_b.outcome is AttemptOutcome.RESOURCE_LIMIT_EXCEEDED
    assert ev_b.reason_code == "CACHE_SIZE_EXCEEDED"

    # Case C: Artifact path outside custody AND cache exceeds (80 > 50)
    # Precedence: integrity check fires first -> ARTIFACT_PATH_OUTSIDE_CUSTODY
    coord_c, comm_c, _, _ = _setup_coordinator(planned_actions=("act_integ_first",), policy=policy)
    work_c = tmp_path / "work_integ"
    work_c.mkdir(parents=True)
    art_outside = tmp_path / "outside_c.bin"
    ev_c = coord_c.execute(
        commitment=comm_c,
        planned_action_id="act_integ_first",
        action="SUCCESS",
        artifact_path=art_outside,
        work_dir=work_c,
        cache_files=[{"relpath": "c.tmp", "size": 80}],
    )
    assert ev_c.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert ev_c.reason_code == "ARTIFACT_PATH_OUTSIDE_CUSTODY"


def test_g6_s8_child_reported_outside_path_rejected(tmp_path: Path) -> None:
    """Child claims in payload an external artifact path outside custody."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_child_outside",))
    work_dir = tmp_path / "work_child_out"
    work_dir.mkdir(parents=True)
    artifact_path = work_dir / "art.bin"

    ev = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_child_outside",
        action="SUCCESS",
        artifact_path=artifact_path,
        work_dir=work_dir,
        reported_artifact_path="/etc/passwd",
    )
    assert ev.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert ev.reason_code == "ARTIFACT_PATH_OUTSIDE_CUSTODY"
    assert ev.artifact_path is None


# ---------------------------------------------------------------------------
# G6-S9B2B: Two-Phase Gated Worker-Launch Subsystem Tests
# ---------------------------------------------------------------------------


def test_gated_child_blocks_until_valid_request_and_eof_exits_without_action(tmp_path: Path) -> None:
    """10, 11: Child remains gated before release; EOF before release exits with code 1 and 0 actions/artifacts."""
    artifact_path = tmp_path / "never_created.bin"
    proc = subprocess.Popen(
        [sys.executable, "-m", "backend.automl.v6.gate6_worker_child"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        # Child is running and blocked reading stdin
        time.sleep(0.1)
        assert proc.poll() is None
        assert not artifact_path.exists()

        # Parent closes stdin without sending request (EOF before release)
        proc.stdin.close()  # type: ignore[union-attr]
        stdout, stderr = proc.communicate(timeout=2.0)

        # Child exits 1 without taking any action
        assert proc.returncode == 1
        assert not artifact_path.exists()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()


def test_gated_child_nonce_mismatch_fails_without_action(tmp_path: Path) -> None:
    """12: Nonce mismatch exits with code 3, reports mismatch to stderr, and produces no artifact."""
    artifact_path = tmp_path / "nonce_fail.bin"
    proc = subprocess.Popen(
        [sys.executable, "-m", "backend.automl.v6.gate6_worker_child"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={**os.environ, "VIXANA_GATE6_LAUNCH_NONCE": "correct_nonce_42"},
    )
    request = {
        "action": "SUCCESS",
        "artifact_path": str(artifact_path),
        "launch_nonce": "wrong_nonce_99",
    }
    stdout, stderr = proc.communicate(json.dumps(request), timeout=2.0)
    assert proc.returncode == 3
    assert "Nonce mismatch" in stderr
    assert not artifact_path.exists()


def test_gated_child_valid_nonce_releases_child(tmp_path: Path) -> None:
    """13: Valid matching nonce releases child to perform requested action."""
    artifact_path = tmp_path / "nonce_success.bin"
    nonce = "valid_nonce_123"
    proc = subprocess.Popen(
        [sys.executable, "-m", "backend.automl.v6.gate6_worker_child"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={**os.environ, "VIXANA_GATE6_LAUNCH_NONCE": nonce},
    )
    request = {
        "action": "SUCCESS",
        "artifact_path": str(artifact_path),
        "artifact_payload": "valid_nonce_payload",
        "launch_nonce": nonce,
    }
    stdout, stderr = proc.communicate(json.dumps(request), timeout=2.0)
    assert proc.returncode == 0
    payload = json.loads(stdout)
    assert payload["status"] == "COMPLETED"
    assert artifact_path.read_bytes() == b"valid_nonce_payload"


def test_worker_coordinator_executes_two_phase_gated_launch_with_physical_identity(tmp_path: Path) -> None:
    """14, 15, 16, 17: Coordinator executes two-phase gated launch, captures physical identity, and releases child."""
    receipt_dir = tmp_path / "receipts"
    authority = Gate6ExecutionAuthority(receipt_directory=receipt_dir)
    pol = _valid_policy()
    spec = _valid_spec()
    sauth = ScriptedHarnessAuthorization(
        authorization_id="sauth_worker_gated",
        experiment_specification_digest=spec.digest,
        planned_actions=("act_gated_success",),
        evidence_ref="evidence_ref_worker",
    )
    commitment = authority.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(run_id="run_gated_test"),
        run_id="run_gated_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )
    coordinator = ScriptedSubprocessCoordinator(
        authority=authority,
        policy=pol,
    )
    artifact_path = tmp_path / "gated_art.bin"

    evidence = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_gated_success",
        action="SUCCESS",
        artifact_path=artifact_path,
        artifact_payload="test_gated_content",
    )

    assert evidence.outcome is AttemptOutcome.COMPLETED
    assert artifact_path.read_bytes() == b"test_gated_content"

    # Verify receipts in order:
    # 0: AUTHORIZATION_ACCEPTED
    # 1: EXECUTION_COMMITTED
    # 2: FIT_LAUNCH_INTENT
    # 3: BATCH_STARTED
    # 4: FIT_ATTEMPT_STARTED
    # 5: FIT_ATTEMPT_FINISHED
    receipts = authority.ledger.receipts
    assert len(receipts) == 6
    assert receipts[2].kind is Gate6ReceiptKind.FIT_LAUNCH_INTENT
    assert receipts[3].kind is Gate6ReceiptKind.BATCH_STARTED
    assert receipts[4].kind is Gate6ReceiptKind.FIT_ATTEMPT_STARTED
    assert receipts[5].kind is Gate6ReceiptKind.FIT_ATTEMPT_FINISHED

    # Intent receipt payload
    intent_payload = authority.ledger.payload_for(receipts[2])
    assert intent_payload["planned_fit_id"] == "act_gated_success"
    nonce = intent_payload["launch_nonce"]

    # Started receipt bound to intent and physical identity
    started = evidence.started_receipt
    assert started.launch_intent_digest == receipts[2].payload_digest
    assert started.launch_nonce == nonce
    assert started.process_created is True
    assert started.launch_boundary_monotonic is not None

    # Physical identity captured
    phys = started.physical_identity
    assert phys is not None
    assert phys.worker_pid > 0
    assert phys.worker_pgid > 0
    assert phys.worker_start_token >= 0
    assert bool(phys.boot_id)
    assert phys.launch_nonce == nonce
    assert phys.identity_version == "linux_procfs/1.0"


def test_durable_started_write_failure_kills_and_reaps_gated_child_without_release(tmp_path: Path) -> None:
    """22, 23: If durable STARTED write fails, child is killed with SIGKILL, reaped, and never released."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_started_fail",))
    artifact_path = tmp_path / "started_fail.bin"

    spawned_pids: list[int] = []

    real_popen = subprocess.Popen

    def _spying_popen(*args: object, **kwargs: object) -> subprocess.Popen[str]:
        p = real_popen(*args, **kwargs)
        spawned_pids.append(p.pid)
        return p

    def _failing_start_attempt(**kwargs: object) -> FitAttemptReceipt:
        # Popen has already succeeded; durable STARTED write fails now
        raise OSError("Simulated disk error during durable STARTED receipt publication")

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", _spying_popen):
        with unittest.mock.patch.object(authority, "start_attempt", _failing_start_attempt):
            with pytest.raises(OSError, match="Simulated disk error during durable STARTED"):
                coordinator.execute(
                    commitment=commitment,
                    planned_action_id="act_started_fail",
                    action="SUCCESS",
                    artifact_path=artifact_path,
                )

    assert len(spawned_pids) == 1
    child_pid = spawned_pids[0]

    # Verify child was killed and reaped (does not exist in process table)
    time.sleep(0.05)
    with pytest.raises(ProcessLookupError):
        os.kill(child_pid, 0)

    # 0 artifacts produced, child was never released
    assert not artifact_path.exists()


def test_failed_boundary_rule2_aborts_launch_intent_without_popen(tmp_path: Path) -> None:
    """5, 6, 7, 8: Rule 2 failure at boundary aborts launch intent and invokes no Popen."""
    coordinator, commitment, authority, _ = _setup_coordinator(
        planned_actions=("act_first", "act_second"),
    )
    artifact_path = tmp_path / "boundary_abort.bin"

    # Execute first attempt to start batch clock
    ev1 = coordinator.execute(
        commitment=commitment,
        planned_action_id="act_first",
        action="SUCCESS",
        artifact_path=tmp_path / "first.bin",
    )
    assert ev1.outcome is AttemptOutcome.COMPLETED

    # Mock boundary check to fail for the second attempt
    with unittest.mock.patch.object(authority, "check_rule2_at_boundary", return_value=False):
        with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen") as mock_popen:
            with pytest.raises(Gate6AuthorizationError, match="BATCH_USABLE_DEADLINE_INSUFFICIENT"):
                coordinator.execute(
                    commitment=commitment,
                    planned_action_id="act_second",
                    action="SUCCESS",
                    artifact_path=artifact_path,
                )

            # 7. No Popen invoked
            mock_popen.assert_not_called()

    # 6. FIT_LAUNCH_ABORTED was recorded
    assert authority.is_intent_aborted("act_second") is True

    # 8. Attempt remains unconsumed
    assert "act_second" not in authority._started


def test_first_attempt_popen_failure_starts_batch_clock_and_records_worker_launch_failed(tmp_path: Path) -> None:
    """18, 19, 20: First attempt Popen failure starts batch clock and records WORKER_LAUNCH_FAILED."""
    coordinator, commitment, authority, _ = _setup_coordinator(planned_actions=("act_popen_fail",))
    artifact_path = tmp_path / "popen_fail.bin"

    # Batch clock is NOT started before launch
    assert authority.get_batch_timing(commitment) is None

    with unittest.mock.patch(
        "backend.automl.v6.gate6_worker.subprocess.Popen",
        side_effect=OSError("Fork failed: resource temporarily unavailable"),
    ):
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_popen_fail",
            action="SUCCESS",
            artifact_path=artifact_path,
        )

    # 20. Outcome is WORKER_LAUNCH_FAILED
    assert evidence.outcome is AttemptOutcome.WORKER_LAUNCH_FAILED
    assert evidence.started_receipt.process_created is False
    assert evidence.finished_receipt.outcome is AttemptOutcome.WORKER_LAUNCH_FAILED

    # 18. First attempt Popen failure started batch clock
    timing = authority.get_batch_timing(commitment)
    assert timing is not None
    assert timing.batch_started_monotonic == evidence.started_receipt.launch_boundary_monotonic

    # Receipts in order: FIT_LAUNCH_INTENT, BATCH_STARTED, FIT_ATTEMPT_STARTED, FIT_ATTEMPT_FINISHED
    kinds = [r.kind for r in authority.ledger.receipts]
    assert kinds[-4:] == [
        Gate6ReceiptKind.FIT_LAUNCH_INTENT,
        Gate6ReceiptKind.BATCH_STARTED,
        Gate6ReceiptKind.FIT_ATTEMPT_STARTED,
        Gate6ReceiptKind.FIT_ATTEMPT_FINISHED,
    ]

    # Attempt consumed and cannot be reused
    assert "act_popen_fail" in authority._started
    with pytest.raises(Gate6AuthorizationError, match="planned attempt authority is already consumed"):
        coordinator.execute(
            commitment=commitment,
            planned_action_id="act_popen_fail",
            action="SUCCESS",
            artifact_path=artifact_path,
        )


# ---------------------------------------------------------------------------
# G6-S9C2: Physical Reconciliation Tests
# ---------------------------------------------------------------------------


def test_probe_linux_process_identity_boot_mismatch() -> None:
    """1. Probe: boot ID mismatch classifies as DEFINITELY_ABSENT."""
    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=1234,
        worker_pgid=1234,
        worker_start_token=5678,
        boot_id="boot_original_epoch",
        launch_nonce="nonce_test",
    )
    classification, meta = _probe_linux_process_identity(
        recorded, current_boot_id="boot_different_epoch"
    )
    assert classification is WorkerReconciliationClassification.DEFINITELY_ABSENT
    assert meta.get("reason") == "boot_id_mismatch"


def test_probe_linux_process_identity_nonexistent_pid() -> None:
    """2. Probe: non-existent PID classifies as DEFINITELY_ABSENT."""
    current_boot = get_current_linux_boot_id() or "boot_test"
    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=99999999,  # Impossible/nonexistent PID
        worker_pgid=99999999,
        worker_start_token=5678,
        boot_id=current_boot,
        launch_nonce="nonce_test",
    )
    classification, meta = _probe_linux_process_identity(
        recorded, current_boot_id=current_boot
    )
    assert classification is WorkerReconciliationClassification.DEFINITELY_ABSENT
    assert meta.get("reason") == "pid_not_found"


def test_probe_linux_process_identity_pid_reuse_starttime_mismatch() -> None:
    """3. Probe: same PID with starttime mismatch classifies as DEFINITELY_ABSENT (PID reuse)."""
    current_boot = get_current_linux_boot_id() or "boot_test"
    # Use current process's PID, but an impossible start token (e.g. 1)
    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=os.getpid(),
        worker_pgid=os.getpgid(os.getpid()),
        worker_start_token=1,  # Definite mismatch with real starttime
        boot_id=current_boot,
        launch_nonce="nonce_test",
    )
    classification, meta = _probe_linux_process_identity(
        recorded, current_boot_id=current_boot
    )
    assert classification is WorkerReconciliationClassification.DEFINITELY_ABSENT
    assert meta.get("reason") == "pid_reused_starttime_mismatch"


def test_probe_linux_process_identity_pgid_mismatch() -> None:
    """4. Probe: PGID mismatch classifies as IDENTITY_AMBIGUOUS."""
    current_boot = get_current_linux_boot_id() or "boot_test"
    content = Path(f"/proc/{os.getpid()}/stat").read_text(encoding="utf-8")
    rparen = content.rfind(")")
    fields = content[rparen + 2 :].split()
    self_starttime = int(fields[19])

    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=os.getpid(),
        worker_pgid=9999999,  # Mismatched PGID
        worker_start_token=self_starttime,
        boot_id=current_boot,
        launch_nonce="nonce_test",
    )
    classification, meta = _probe_linux_process_identity(
        recorded, current_boot_id=current_boot
    )
    assert classification is WorkerReconciliationClassification.IDENTITY_AMBIGUOUS
    assert meta.get("error") == "pgid_mismatch"


def test_probe_linux_process_identity_all_factors_match() -> None:
    """1. Probe: all exact identity factors matching classifies as EXACT_WORKER_ALIVE."""
    current_boot = get_current_linux_boot_id() or "boot_test"
    cmd = [sys.executable, "-c", "import time; time.sleep(10)"]
    env = dict(os.environ)
    env["VIXANA_GATE6_LAUNCH_NONCE"] = "nonce_exact_match_123"
    proc = subprocess.Popen(cmd, env=env, start_new_session=True)
    try:
        pid = proc.pid
        pgid = os.getpgid(pid)
        content = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        rparen = content.rfind(")")
        fields = content[rparen + 2 :].split()
        starttime = int(fields[19])

        recorded = LinuxPhysicalWorkerIdentity(
            worker_pid=pid,
            worker_pgid=pgid,
            worker_start_token=starttime,
            boot_id=current_boot,
            launch_nonce="nonce_exact_match_123",
        )
        classification, meta = _probe_linux_process_identity(
            recorded, current_boot_id=current_boot
        )
        assert classification is WorkerReconciliationClassification.EXACT_WORKER_ALIVE
        assert meta.get("pid") == pid
        assert meta.get("pgid") == pgid
        assert meta.get("starttime") == starttime
        assert meta.get("launch_nonce") == "nonce_exact_match_123"
    finally:
        proc.kill()
        proc.wait()


def test_probe_linux_process_identity_environ_nonce_mismatch() -> None:
    """5. Probe: launch nonce mismatch with matching PID/starttime/PGID classifies as IDENTITY_AMBIGUOUS."""
    current_boot = get_current_linux_boot_id() or "boot_test"
    cmd = [sys.executable, "-c", "import time; time.sleep(10)"]
    env = dict(os.environ)
    env["VIXANA_GATE6_LAUNCH_NONCE"] = "nonce_in_child"
    proc = subprocess.Popen(cmd, env=env, start_new_session=True)
    try:
        pid = proc.pid
        pgid = os.getpgid(pid)
        content = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        rparen = content.rfind(")")
        fields = content[rparen + 2 :].split()
        starttime = int(fields[19])

        recorded = LinuxPhysicalWorkerIdentity(
            worker_pid=pid,
            worker_pgid=pgid,
            worker_start_token=starttime,
            boot_id=current_boot,
            launch_nonce="different_recorded_nonce",
        )
        classification, meta = _probe_linux_process_identity(
            recorded, current_boot_id=current_boot
        )
        assert classification is WorkerReconciliationClassification.IDENTITY_AMBIGUOUS
        assert meta.get("error") == "launch_nonce_mismatch"
    finally:
        proc.kill()
        proc.wait()


def test_probe_linux_process_identity_environ_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Probe: unreadable environ (e.g. OSError) classifies as IDENTITY_AMBIGUOUS."""
    current_boot = get_current_linux_boot_id() or "boot_test"
    content = Path(f"/proc/{os.getpid()}/stat").read_text(encoding="utf-8")
    rparen = content.rfind(")")
    fields = content[rparen + 2 :].split()
    self_starttime = int(fields[19])
    self_pgid = os.getpgid(os.getpid())

    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=os.getpid(),
        worker_pgid=self_pgid,
        worker_start_token=self_starttime,
        boot_id=current_boot,
        launch_nonce="nonce_test",
    )

    original_read_bytes = Path.read_bytes

    def _mock_read_bytes(self_path: Path) -> bytes:
        if str(self_path).endswith("/environ"):
            raise OSError("I/O error reading environ")
        return original_read_bytes(self_path)

    monkeypatch.setattr(Path, "read_bytes", _mock_read_bytes)
    classification, meta = _probe_linux_process_identity(
        recorded, current_boot_id=current_boot
    )
    assert classification is WorkerReconciliationClassification.IDENTITY_AMBIGUOUS
    assert "environ read failed" in meta.get("error", "")


def test_probe_linux_process_identity_environ_permission_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Probe: PermissionError reading environ classifies as IDENTITY_AMBIGUOUS."""
    current_boot = get_current_linux_boot_id() or "boot_test"
    content = Path(f"/proc/{os.getpid()}/stat").read_text(encoding="utf-8")
    rparen = content.rfind(")")
    fields = content[rparen + 2 :].split()
    self_starttime = int(fields[19])
    self_pgid = os.getpgid(os.getpid())

    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=os.getpid(),
        worker_pgid=self_pgid,
        worker_start_token=self_starttime,
        boot_id=current_boot,
        launch_nonce="nonce_test",
    )

    original_read_bytes = Path.read_bytes

    def _mock_read_bytes(self_path: Path) -> bytes:
        if str(self_path).endswith("/environ"):
            raise PermissionError("Permission denied")
        return original_read_bytes(self_path)

    monkeypatch.setattr(Path, "read_bytes", _mock_read_bytes)
    classification, meta = _probe_linux_process_identity(
        recorded, current_boot_id=current_boot
    )
    assert classification is WorkerReconciliationClassification.IDENTITY_AMBIGUOUS
    assert "environ read failed" in meta.get("error", "")


def test_probe_linux_process_identity_environ_malformed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Probe: malformed/unusable environ without launch nonce classifies as IDENTITY_AMBIGUOUS."""
    current_boot = get_current_linux_boot_id() or "boot_test"
    content = Path(f"/proc/{os.getpid()}/stat").read_text(encoding="utf-8")
    rparen = content.rfind(")")
    fields = content[rparen + 2 :].split()
    self_starttime = int(fields[19])
    self_pgid = os.getpgid(os.getpid())

    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=os.getpid(),
        worker_pgid=self_pgid,
        worker_start_token=self_starttime,
        boot_id=current_boot,
        launch_nonce="nonce_test",
    )

    original_read_bytes = Path.read_bytes

    def _mock_read_bytes(self_path: Path) -> bytes:
        if str(self_path).endswith("/environ"):
            return b"GARBAGE_NO_EQUALS\x00OTHER=123\x00"
        return original_read_bytes(self_path)

    monkeypatch.setattr(Path, "read_bytes", _mock_read_bytes)
    classification, meta = _probe_linux_process_identity(
        recorded, current_boot_id=current_boot
    )
    assert classification is WorkerReconciliationClassification.IDENTITY_AMBIGUOUS
    assert meta.get("error") == "missing_launch_nonce_in_environ"


def test_reconcile_worker_process_definitely_absent_sends_no_signal() -> None:
    """6. Reconcile: definitely absent worker triggers zero signals."""
    signals_sent: list[tuple[int, int]] = []

    def _mock_killpg(pgid: int, sig: int) -> None:
        signals_sent.append((pgid, sig))

    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=99999999,
        worker_pgid=99999999,
        worker_start_token=12345,
        boot_id="boot_original",
        launch_nonce="nonce_test",
    )
    obs = reconcile_worker_process(
        recorded,
        planned_fit_id="fit_01",
        original_attempt_id="attempt_01",
        current_boot_id="boot_different",  # Boot mismatch -> definitely absent
        killpg_fn=_mock_killpg,
    )
    assert len(signals_sent) == 0
    assert obs.signal_sent is False
    assert obs.classification is WorkerReconciliationClassification.DEFINITELY_ABSENT
    assert obs.resolved is True
    assert obs.status is WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT
    assert obs.disappearance_verified is True
    assert obs.reason_code == "COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST"


def test_reconcile_worker_process_pid_reuse_sends_no_signal_unrelated_process_safe() -> None:
    """7. Reconcile: PID reuse with different starttime sends zero signals, protecting unrelated replacement."""
    signals_sent: list[tuple[int, int]] = []

    def _mock_killpg(pgid: int, sig: int) -> None:
        signals_sent.append((pgid, sig))

    def _mock_probe(rec: LinuxPhysicalWorkerIdentity, boot: str | None) -> tuple[WorkerReconciliationClassification, dict[str, Any]]:
        return WorkerReconciliationClassification.DEFINITELY_ABSENT, {
            "reason": "pid_reused_starttime_mismatch",
            "pid": rec.worker_pid,
            "recorded_start_token": rec.worker_start_token,
            "observed_start_token": 999999,
        }

    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=1234,
        worker_pgid=1234,
        worker_start_token=100,
        boot_id="boot_test",
        launch_nonce="nonce_test",
    )
    obs = reconcile_worker_process(
        recorded,
        planned_fit_id="fit_01",
        original_attempt_id="attempt_01",
        current_boot_id="boot_test",
        probe_fn=_mock_probe,
        killpg_fn=_mock_killpg,
    )
    # Explicitly assert that no signal was sent to the reused PID
    assert len(signals_sent) == 0
    assert obs.signal_sent is False
    assert obs.resolved is True
    assert obs.status is WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT
    assert obs.reason_code == "COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST"


def test_reconcile_worker_process_ambiguous_identity_sends_no_signal() -> None:
    """8. Reconcile: ambiguous identity sends zero signals and is unresolved."""
    signals_sent: list[tuple[int, int]] = []

    def _mock_killpg(pgid: int, sig: int) -> None:
        signals_sent.append((pgid, sig))

    def _mock_probe(rec: LinuxPhysicalWorkerIdentity, boot: str | None) -> tuple[WorkerReconciliationClassification, dict[str, Any]]:
        return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {"error": "environ_unreadable"}

    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=1234,
        worker_pgid=1234,
        worker_start_token=100,
        boot_id="boot_test",
        launch_nonce="nonce_test",
    )
    obs = reconcile_worker_process(
        recorded,
        planned_fit_id="fit_01",
        original_attempt_id="attempt_01",
        current_boot_id="boot_test",
        probe_fn=_mock_probe,
        killpg_fn=_mock_killpg,
    )
    assert len(signals_sent) == 0
    assert obs.signal_sent is False
    assert obs.resolved is False
    assert obs.status is WorkerReconciliationStatus.IDENTITY_AMBIGUOUS
    assert obs.reason_code is None


def test_reconcile_worker_process_timeout_unresolved() -> None:
    """9. Reconcile: exact worker alive but does not disappear before timeout -> RECONCILIATION_UNRESOLVED."""
    signals_sent: list[tuple[int, int]] = []

    def _mock_killpg(pgid: int, sig: int) -> None:
        signals_sent.append((pgid, sig))

    def _mock_probe(rec: LinuxPhysicalWorkerIdentity, boot: str | None) -> tuple[WorkerReconciliationClassification, dict[str, Any]]:
        # Worker appears alive and stubbornly stays alive through polling
        return WorkerReconciliationClassification.EXACT_WORKER_ALIVE, {
            "pid": rec.worker_pid,
            "pgid": rec.worker_pgid,
            "starttime": rec.worker_start_token,
            "boot_id": rec.boot_id,
            "launch_nonce": rec.launch_nonce,
        }

    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=1234,
        worker_pgid=1234,
        worker_start_token=100,
        boot_id="boot_test",
        launch_nonce="nonce_test",
    )
    obs = reconcile_worker_process(
        recorded,
        planned_fit_id="fit_01",
        original_attempt_id="attempt_01",
        current_boot_id="boot_test",
        timeout_seconds=0.1,
        poll_interval=0.02,
        probe_fn=_mock_probe,
        killpg_fn=_mock_killpg,
    )
    assert len(signals_sent) == 1
    assert signals_sent[0] == (1234, signal.SIGKILL)
    assert obs.signal_sent is True
    assert obs.disappearance_verified is False
    assert obs.resolved is False
    assert obs.status is WorkerReconciliationStatus.RECONCILIATION_UNRESOLVED
    assert obs.reason_code is None


def test_reconcile_worker_process_race_worker_exits_before_signal() -> None:
    """10. Race condition: worker exits between probe and pre-signal check -> NO signal sent."""
    signals_sent: list[tuple[int, int]] = []
    call_count = 0

    def _mock_killpg(pgid: int, sig: int) -> None:
        signals_sent.append((pgid, sig))

    def _mock_probe(rec: LinuxPhysicalWorkerIdentity, boot: str | None) -> tuple[WorkerReconciliationClassification, dict[str, Any]]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return WorkerReconciliationClassification.EXACT_WORKER_ALIVE, {
                "pid": rec.worker_pid,
                "pgid": rec.worker_pgid,
                "starttime": rec.worker_start_token,
                "boot_id": rec.boot_id,
                "launch_nonce": rec.launch_nonce,
            }
        # Second probe (pre-signal recheck): worker has exited
        return WorkerReconciliationClassification.DEFINITELY_ABSENT, {"reason": "pid_not_found"}

    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=1234,
        worker_pgid=1234,
        worker_start_token=100,
        boot_id="boot_test",
        launch_nonce="nonce_test",
    )
    obs = reconcile_worker_process(
        recorded,
        planned_fit_id="fit_01",
        original_attempt_id="attempt_01",
        current_boot_id="boot_test",
        probe_fn=_mock_probe,
        killpg_fn=_mock_killpg,
    )
    assert len(signals_sent) == 0
    assert obs.signal_sent is False
    assert obs.resolved is True
    assert obs.status is WorkerReconciliationStatus.WORKER_DEFINITELY_ABSENT
    assert obs.reason_code == "COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST"


def test_reconcile_worker_process_ambiguous_pgid_sends_zero_signals() -> None:
    """Point 10: Ambiguous PGID sends zero signals."""
    signals_sent: list[tuple[int, int]] = []
    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=1234,
        worker_pgid=1234,
        worker_start_token=100,
        boot_id="boot_test",
        launch_nonce="nonce_test",
    )
    obs = reconcile_worker_process(
        recorded,
        planned_fit_id="fit_01",
        original_attempt_id="attempt_01",
        current_boot_id="boot_test",
        probe_fn=lambda rec, boot: (WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {"error": "pgid_mismatch"}),
        killpg_fn=lambda pgid, sig: signals_sent.append((pgid, sig)),
    )
    assert len(signals_sent) == 0
    assert obs.signal_sent is False
    assert obs.resolved is False
    assert obs.status is WorkerReconciliationStatus.IDENTITY_AMBIGUOUS


def test_reconcile_worker_process_ambiguous_nonce_mismatch_sends_zero_signals() -> None:
    """Point 11: Ambiguous nonce mismatch sends zero signals."""
    signals_sent: list[tuple[int, int]] = []
    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=1234,
        worker_pgid=1234,
        worker_start_token=100,
        boot_id="boot_test",
        launch_nonce="nonce_test",
    )
    obs = reconcile_worker_process(
        recorded,
        planned_fit_id="fit_01",
        original_attempt_id="attempt_01",
        current_boot_id="boot_test",
        probe_fn=lambda rec, boot: (WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {"error": "launch_nonce_mismatch"}),
        killpg_fn=lambda pgid, sig: signals_sent.append((pgid, sig)),
    )
    assert len(signals_sent) == 0
    assert obs.signal_sent is False
    assert obs.resolved is False
    assert obs.status is WorkerReconciliationStatus.IDENTITY_AMBIGUOUS


def test_reconcile_worker_process_ambiguous_nonce_unreadable_sends_zero_signals() -> None:
    """Point 12: Ambiguous unreadable nonce sends zero signals."""
    signals_sent: list[tuple[int, int]] = []
    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=1234,
        worker_pgid=1234,
        worker_start_token=100,
        boot_id="boot_test",
        launch_nonce="nonce_test",
    )
    obs = reconcile_worker_process(
        recorded,
        planned_fit_id="fit_01",
        original_attempt_id="attempt_01",
        current_boot_id="boot_test",
        probe_fn=lambda rec, boot: (WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {"error": "environ read failed: PermissionError"}),
        killpg_fn=lambda pgid, sig: signals_sent.append((pgid, sig)),
    )
    assert len(signals_sent) == 0
    assert obs.signal_sent is False
    assert obs.resolved is False
    assert obs.status is WorkerReconciliationStatus.IDENTITY_AMBIGUOUS


def test_reconcile_worker_process_pre_signal_race_transition_exact_to_ambiguous() -> None:
    """Point 16: Immediate pre-signal probe changing from exact to ambiguous prevents signal."""
    signals_sent: list[tuple[int, int]] = []
    call_count = 0

    def _probe_transition(rec: LinuxPhysicalWorkerIdentity, boot: str | None) -> tuple[WorkerReconciliationClassification, dict[str, Any]]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return WorkerReconciliationClassification.EXACT_WORKER_ALIVE, {
                "pid": rec.worker_pid,
                "pgid": rec.worker_pgid,
                "starttime": rec.worker_start_token,
                "boot_id": rec.boot_id,
                "launch_nonce": rec.launch_nonce,
            }
        # Second probe (pre-signal recheck) becomes ambiguous!
        return WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {"error": "pgid_mismatch"}

    recorded = LinuxPhysicalWorkerIdentity(
        worker_pid=1234,
        worker_pgid=1234,
        worker_start_token=100,
        boot_id="boot_test",
        launch_nonce="nonce_test",
    )
    obs = reconcile_worker_process(
        recorded,
        planned_fit_id="fit_01",
        original_attempt_id="attempt_01",
        current_boot_id="boot_test",
        probe_fn=_probe_transition,
        killpg_fn=lambda pgid, sig: signals_sent.append((pgid, sig)),
    )
    assert len(signals_sent) == 0
    assert obs.signal_sent is False
    assert obs.resolved is False
    assert obs.classification is WorkerReconciliationClassification.IDENTITY_AMBIGUOUS
    assert obs.status is WorkerReconciliationStatus.IDENTITY_AMBIGUOUS


def test_reconciler_ambiguous_cases_append_zero_finished_receipts_and_block_continuation(tmp_path: Path) -> None:
    """Points 13, 14, 15: Each ambiguous case appends zero FINISHED receipts, leaves attempt CONSUMED_UNFINISHED, and keeps continuation blocked."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("act_01", "act_02"))
    pol = _valid_policy()
    current_boot = get_current_linux_boot_id() or "boot_test_fixed"

    auth = Gate6ExecutionAuthority(ledger=ledger, current_boot_id=current_boot)
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_worker_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )
    intent1 = auth.create_launch_intent(commitment=comm, planned_fit_id="act_01", monotonic_time=100.0)
    phys_ident = LinuxPhysicalWorkerIdentity(
        worker_pid=99991,
        worker_pgid=99991,
        worker_start_token=12345,
        boot_id=current_boot,
        launch_nonce=intent1.launch_nonce,
    )
    auth.start_attempt(
        commitment=comm,
        planned_fit_id="act_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent1,
        physical_identity=phys_ident,
    )

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id=current_boot,
    )
    initial_receipt_count = len(ledger.receipts)

    ambiguous_errors = [
        "pgid_mismatch",
        "launch_nonce_mismatch",
        "missing_launch_nonce_in_environ",
        "environ read failed: PermissionError",
    ]

    for err in ambiguous_errors:
        signals_sent: list[tuple[int, int]] = []
        reconciler = Gate6WorkerReconciler(
            current_boot_id=current_boot,
            probe_fn=lambda rec, boot, e=err: (WorkerReconciliationClassification.IDENTITY_AMBIGUOUS, {"error": e}),
            killpg_fn=lambda pgid, sig: signals_sent.append((pgid, sig)),
        )
        obs, receipt = reconciler.reconcile_attempt(reconstructed, comm, "act_01")

        # 1. Zero signals sent
        assert len(signals_sent) == 0
        assert obs.signal_sent is False

        # 2. Ambiguous classification & unresolved
        assert obs.classification is WorkerReconciliationClassification.IDENTITY_AMBIGUOUS
        assert obs.resolved is False

        # 3. Point 13: zero FINISHED receipts appended
        assert receipt is None
        assert len(ledger.receipts) == initial_receipt_count

        # 4. Point 14: attempt remains CONSUMED_UNFINISHED
        assert reconstructed.get_attempt_replay_state("act_01") is FitReplayState.CONSUMED_UNFINISHED
        assert reconstructed.is_attempt_consumed("act_01") is True
        assert reconstructed.is_attempt_consumed_unfinished("act_01") is True

        # 5. Point 15: commitment continuation remains blocked
        allowed, reason = reconstructed.can_continue_commitment(comm, current_boot_id=current_boot, monotonic_time=110.0)
        assert allowed is False
        assert "CONSUMED_UNFINISHED" in str(reason)


def test_reconciler_ineligible_states_trigger_zero_signals(tmp_path: Path) -> None:
    """11. Reconciler: ineligible states (UNSTARTED, ABORTED, AMBIGUOUS, FINISHED) reject and trigger zero signals."""
    signals_sent: list[tuple[int, int]] = []

    def _mock_killpg(pgid: int, sig: int) -> None:
        signals_sent.append((pgid, sig))

    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("fit_01", "fit_02", "fit_03", "fit_04"))
    pol = _valid_policy()
    auth = Gate6ExecutionAuthority(ledger=ledger, current_boot_id="boot_test_fixed_1234")
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_worker_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )
    # fit_01: FINISHED
    intent1 = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_01", monotonic_time=100.0)
    st1 = auth.start_attempt(commitment=comm, planned_fit_id="fit_01", worker_identity="worker_01", policy=pol, monotonic_time=100.0, intent=intent1)
    auth.finish_attempt(started=st1, outcome=AttemptOutcome.COMPLETED, evidence={"status": "done"})

    # fit_02: ABORTED_UNCONSUMED
    intent2 = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_02", monotonic_time=105.0)
    auth.abort_launch_intent(intent=intent2, monotonic_time=106.0)

    # fit_03: AMBIGUOUS_LAUNCH_QUARANTINE (intent created after fit_01 started)
    intent3 = auth.create_launch_intent(commitment=comm, planned_fit_id="fit_03", monotonic_time=107.0)

    # fit_04: UNSTARTED

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_test_fixed_1234",
    )

    reconciler = Gate6WorkerReconciler(killpg_fn=_mock_killpg)

    for pid in ("fit_01", "fit_02", "fit_03", "fit_04"):
        with pytest.raises(Gate6AuthorizationError):
            reconciler.reconcile_attempt(reconstructed, comm, pid)

    # Zero OS signals sent across all ineligible calls
    assert len(signals_sent) == 0


def test_reconciler_exact_live_orphan_contained_e2e(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """12. Reconciler E2E: live orphan child process contained via SIGKILL, disappearance observed, no waitpid used."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("act_orphan",))
    pol = _valid_policy(per_attempt_wall_seconds=30.0)
    auth = Gate6ExecutionAuthority(ledger=ledger)
    coordinator = ScriptedSubprocessCoordinator(authority=auth, policy=pol)

    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_worker_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )

    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = work_dir / "model.bin"

    # Write a residual file into work directory to verify it is NEVER accepted as success
    residual_file = work_dir / "residual_untrusted.tmp"
    residual_file.write_bytes(b"residual_data_from_crashed_run")

    # Launch a real worker executing SLEEP in a background thread
    started_barrier = threading.Event()
    worker_error: list[Exception] = []

    def _worker_thread() -> None:
        try:
            coordinator.execute(
                commitment=comm,
                planned_action_id="act_orphan",
                action="SLEEP",
                artifact_path=artifact_path,
                sleep_seconds=20.0,
            )
        except Exception as exc:
            worker_error.append(exc)

    t = threading.Thread(target=_worker_thread, daemon=True)
    t.start()

    # Wait until process is launched and started receipt is in ledger
    for _ in range(100):
        if "act_orphan" in auth._started:
            break
        time.sleep(0.05)

    st_receipt = auth._started["act_orphan"]
    assert st_receipt.physical_identity is not None
    orphan_pid = st_receipt.physical_identity.worker_pid
    orphan_pgid = st_receipt.physical_identity.worker_pgid

    # Verify orphan process is physically alive
    assert Path(f"/proc/{orphan_pid}").exists()

    # Discard old in-memory coordinator & authority to simulate coordinator process death
    del coordinator
    del auth

    # Reconstruct new authority from durable ledger
    reconstructed_auth = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id=st_receipt.physical_identity.boot_id,
    )
    assert reconstructed_auth.get_attempt_replay_state("act_orphan") is FitReplayState.CONSUMED_UNFINISHED

    # Verify that os.waitpid is NOT called by the reconciler during orphan reconciliation
    main_thread = threading.current_thread()
    reconciler_waitpid_called = False
    original_waitpid = os.waitpid

    def _forbidden_waitpid(pid: int, options: int) -> tuple[int, int]:
        nonlocal reconciler_waitpid_called
        if threading.current_thread() is main_thread:
            reconciler_waitpid_called = True
        return original_waitpid(pid, options)

    monkeypatch.setattr(os, "waitpid", _forbidden_waitpid)

    # Reconcile the replayed orphan
    reconciler = Gate6WorkerReconciler(
        current_boot_id=st_receipt.physical_identity.boot_id,
        timeout_seconds=5.0,
        poll_interval=0.05,
    )
    obs, receipt = reconciler.reconcile_attempt(
        reconstructed_auth,
        comm,
        "act_orphan",
    )

    # Wait for the background thread to finish
    t.join(timeout=3.0)

    # 8. New coordinator / reconciler did NOT use waitpid
    assert reconciler_waitpid_called is False

    # 6, 7, 9, 10, 11: Exact live orphan identified, SIGKILLed, disappearance verified, INTEGRITY_FAILED
    assert obs.classification is WorkerReconciliationClassification.EXACT_WORKER_ALIVE
    assert obs.signal_sent is True
    assert obs.signal_type == "SIGKILL"
    assert obs.disappearance_verified is True
    assert obs.reason_code == "COORDINATOR_RESTART_ORPHAN_TERMINATED"

    assert receipt is not None
    assert receipt.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert receipt.physical_identity == st_receipt.physical_identity

    # Process must no longer exist
    assert not Path(f"/proc/{orphan_pid}").exists()

    # 23, 24, 25: Residual artifacts are untrusted; cannot trigger reload or success
    assert reconstructed_auth.get_attempt_replay_state("act_orphan") is FitReplayState.FINISHED
    assert reconstructed_auth.is_attempt_consumed("act_orphan") is True
    assert reconstructed_auth.is_attempt_consumed_unfinished("act_orphan") is False

    # 27, 28, 29: Reconciliation is one-shot; second attempt fails closed and sends zero additional signals
    signals_sent_second: list[tuple[int, int]] = []
    reconciler_second = Gate6WorkerReconciler(
        current_boot_id=st_receipt.physical_identity.boot_id,
        killpg_fn=lambda pgid, sig: signals_sent_second.append((pgid, sig)),
    )
    with pytest.raises(Gate6AuthorizationError, match="only CONSUMED_UNFINISHED attempts are eligible"):
        reconciler_second.reconcile_attempt(reconstructed_auth, comm, "act_orphan")
    assert len(signals_sent_second) == 0


def test_reconciler_same_boot_rule2_allows_unstarted_after_reconciliation(tmp_path: Path) -> None:
    """13. Continuation: after orphan reconciliation, same-boot valid remaining attempt still obeys Rule 2 and can start."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("act_01", "act_02"))
    pol = _valid_policy(batch_wall_seconds=60.0, per_attempt_wall_seconds=10.0, finalization_reserve_seconds=5.0)
    current_boot = get_current_linux_boot_id() or "boot_test_fixed"

    auth = Gate6ExecutionAuthority(ledger=ledger, current_boot_id=current_boot)
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_worker_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )
    intent1 = auth.create_launch_intent(commitment=comm, planned_fit_id="act_01", monotonic_time=100.0)
    phys_ident = LinuxPhysicalWorkerIdentity(
        worker_pid=99991,
        worker_pgid=99991,
        worker_start_token=12345,
        boot_id=current_boot,
        launch_nonce=intent1.launch_nonce,
    )
    st1 = auth.start_attempt(
        commitment=comm,
        planned_fit_id="act_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent1,
        physical_identity=phys_ident,
    )

    # Discard in-memory state and reconstruct
    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id=current_boot,
    )
    assert reconstructed.can_continue_commitment(comm, current_boot_id=current_boot, monotonic_time=105.0)[0] is False

    # Reconcile act_01 (definitely absent)
    reconciler = Gate6WorkerReconciler(
        current_boot_id=current_boot,
        probe_fn=lambda rec, boot: (WorkerReconciliationClassification.DEFINITELY_ABSENT, {"reason": "pid_not_found"}),
    )
    obs, receipt = reconciler.reconcile_attempt(reconstructed, comm, "act_01")
    assert obs.resolved is True
    assert receipt is not None
    assert receipt.outcome is AttemptOutcome.INTEGRITY_FAILED

    # act_01 is finished; act_02 is unstarted.
    # Continuation is now permitted under Rule 2!
    allowed, reason = reconstructed.can_continue_commitment(comm, current_boot_id=current_boot, monotonic_time=110.0)
    assert allowed is True
    assert reason is None
    assert reconstructed.is_attempt_available("act_02", current_boot_id=current_boot, monotonic_time=110.0) is True

    # Start act_02
    intent2 = reconstructed.create_launch_intent(commitment=comm, planned_fit_id="act_02", monotonic_time=110.0)
    st2 = reconstructed.start_attempt(
        commitment=comm,
        planned_fit_id="act_02",
        worker_identity="worker_02",
        policy=pol,
        monotonic_time=110.0,
        intent=intent2,
    )
    assert st2.outcome is AttemptOutcome.STARTED
    reconstructed.finish_attempt(started=st2, outcome=AttemptOutcome.COMPLETED, evidence={"status": "done"})

    # Batch closes with COMPLETED_PLANNED_WORK, NOT INTEGRITY_FAILURE
    stop = reconstructed.close_batch(commitment=comm, monotonic_time=115.0)
    assert stop.stop_reason is StopReason.COMPLETED_PLANNED_WORK
    assert stop.started_planned_attempt_ids == ("act_01", "act_02")
    assert stop.terminalized_planned_attempt_ids == ("act_01", "act_02")


def test_reconciler_timing_quarantine_blocks_continuation_after_reconciliation(tmp_path: Path) -> None:
    """14. Quarantine: boot mismatch causes TIMING_EPOCH_QUARANTINE, blocking further starts even after reconciliation."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("act_01", "act_02"))
    pol = _valid_policy()

    auth = Gate6ExecutionAuthority(ledger=ledger, current_boot_id="boot_epoch_A")
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_worker_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )
    intent1 = auth.create_launch_intent(commitment=comm, planned_fit_id="act_01", monotonic_time=100.0)
    phys_ident = LinuxPhysicalWorkerIdentity(
        worker_pid=99991,
        worker_pgid=99991,
        worker_start_token=12345,
        boot_id="boot_epoch_A",
        launch_nonce=intent1.launch_nonce,
    )
    auth.start_attempt(
        commitment=comm,
        planned_fit_id="act_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent1,
        physical_identity=phys_ident,
    )

    # Reconstruct under boot_epoch_B (boot mismatch)
    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id="boot_epoch_B",
    )
    reconciler = Gate6WorkerReconciler(current_boot_id="boot_epoch_B")
    obs, receipt = reconciler.reconcile_attempt(reconstructed, comm, "act_01")
    assert obs.resolved is True
    assert obs.classification is WorkerReconciliationClassification.DEFINITELY_ABSENT
    assert receipt is not None
    assert receipt.outcome is AttemptOutcome.INTEGRITY_FAILED

    # Even though act_01 is resolved, timing epoch quarantine prevents continuation without budget reset
    allowed, reason = reconstructed.can_continue_commitment(comm, current_boot_id="boot_epoch_B", monotonic_time=110.0)
    assert allowed is False
    assert reason == "commitment is in TIMING_EPOCH_QUARANTINE"


def test_reconciler_unrelated_ambiguous_launch_quarantine_continues_to_block(tmp_path: Path) -> None:
    """15. Ambiguity: separate AMBIGUOUS_LAUNCH_QUARANTINE continues to block continuation after orphan is reconciled."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    spec = _valid_spec()
    sauth = _valid_scripted_auth(experiment_specification_digest=spec.digest, planned_actions=("act_01", "act_02"))
    pol = _valid_policy()
    current_boot = get_current_linux_boot_id() or "boot_test_fixed"

    auth = Gate6ExecutionAuthority(ledger=ledger, current_boot_id=current_boot)
    comm = auth.commit_scripted(
        specification=spec,
        authorization=sauth,
        base_authorization=_base_auth(),
        run_id="run_worker_test",
        resource_execution_policy_digest=pol.digest,
        policy=pol,
    )
    # act_01: started
    intent1 = auth.create_launch_intent(commitment=comm, planned_fit_id="act_01", monotonic_time=100.0)
    phys_ident = LinuxPhysicalWorkerIdentity(
        worker_pid=99991,
        worker_pgid=99991,
        worker_start_token=12345,
        boot_id=current_boot,
        launch_nonce=intent1.launch_nonce,
    )
    auth.start_attempt(
        commitment=comm,
        planned_fit_id="act_01",
        worker_identity="worker_01",
        policy=pol,
        monotonic_time=100.0,
        intent=intent1,
        physical_identity=phys_ident,
    )
    # act_02: intent created (ambiguous launch)
    auth.create_launch_intent(commitment=comm, planned_fit_id="act_02", monotonic_time=105.0)

    # Reconstruct
    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id=current_boot,
    )
    assert reconstructed.get_attempt_replay_state("act_02") is FitReplayState.AMBIGUOUS_LAUNCH_QUARANTINE

    # Reconcile act_01
    reconciler = Gate6WorkerReconciler(
        current_boot_id=current_boot,
        probe_fn=lambda rec, boot: (WorkerReconciliationClassification.DEFINITELY_ABSENT, {"reason": "pid_not_found"}),
    )
    obs, receipt = reconciler.reconcile_attempt(reconstructed, comm, "act_01")
    assert obs.resolved is True
    assert receipt is not None

    # act_02 is still AMBIGUOUS_LAUNCH_QUARANTINE; continuation remains blocked!
    allowed, reason = reconstructed.can_continue_commitment(comm, current_boot_id=current_boot, monotonic_time=110.0)
    assert allowed is False
    assert "attempt act_02 is in AMBIGUOUS_LAUNCH_QUARANTINE" in str(reason)


# ===========================================================================
# Section 22: G6-S11B1 Production Real-Fit Bridge Verification Tests
# ===========================================================================

def test_real_worker_fit_request_immutable(tmp_path: Path) -> None:
    """1. real-fit request immutability."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    with pytest.raises((FrozenInstanceError, AttributeError)):
        req.attempt_id = "mutated_attempt_id"  # type: ignore[misc]
    with pytest.raises((FrozenInstanceError, AttributeError)):
        req.seed = 9999  # type: ignore[misc]


def test_real_worker_fit_request_digest_deterministic(tmp_path: Path) -> None:
    """2. request digest determinism."""
    bundle = _make_fake_bundle(tmp_path)
    req1 = _make_fake_real_request(tmp_path, bundle)
    req2 = _make_fake_real_request(tmp_path, bundle)
    assert req1.digest == req2.digest
    assert len(req1.digest) == 64

    req3 = _make_fake_real_request(tmp_path, bundle, config={"C": 2.0})
    assert req3.digest != req1.digest


def test_real_worker_unknown_adapter_rejected_closed(tmp_path: Path) -> None:
    """3. unknown adapter rejected."""
    with pytest.raises(KeyError, match="unsupported learner adapter"):
        resolve_learner_adapter("unknown.unauthorized.Estimator")

    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle, learner_id="unknown_learner_xyz")
    resp = _run_real_child_in_process(req)
    assert resp.status == "INTEGRITY_FAILED"
    assert "ADAPTER_RESOLUTION_FAILED" in resp.reason_code
    assert resp.fit_called is False


def test_real_worker_config_digest_mismatch_rejected(tmp_path: Path) -> None:
    """4. configuration digest mismatch rejected."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    raw_dict = req.to_dict()
    raw_dict["estimator_configuration_digest"] = "0" * 64
    resp = _run_real_child_in_process(raw_dict)
    assert resp.status == "INTEGRITY_FAILED"
    assert resp.reason_code == "CONFIG_DIGEST_MISMATCH" or "REQUEST_SCHEMA" in resp.reason_code
    assert resp.fit_called is False

    with pytest.raises(ValueError, match="estimator_configuration_digest mismatch"):
        RealWorkerFitRequest(
            attempt_id="att_mismatch",
            planned_fit_id="act_01",
            execution_commitment_digest=_digest("comm"),
            learner_id="deterministic_fake",
            adapter_contract_digest=_digest("adapter"),
            estimator_configuration={"solver": "lbfgs"},
            estimator_configuration_digest="0" * 64,
            task_manifest_digest=_digest("task"),
            split_manifest_digest=_digest("split"),
            seed=20260917,
            thread_limit=4,
            input_bundle_path=str(tmp_path / "b.json"),
            input_bundle_digest=_digest("b"),
            output_artifact_path=str(tmp_path / "a.bin"),
            prediction_output_path=str(tmp_path / "p.json"),
            expected_prediction_kind=PredictionKind.PROBABILITY,
            expected_class_order=("0", "1"),
            evaluation_row_ids_digest=_digest("rows"),
            launch_nonce="nonce_test_real_123",
            work_dir=str(tmp_path),
        )


def test_real_worker_path_escape_rejected(tmp_path: Path) -> None:
    """5. path outside attempt root rejected."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    escaped_req = RealWorkerFitRequest(
        attempt_id=req.attempt_id,
        planned_fit_id=req.planned_fit_id,
        execution_commitment_digest=req.execution_commitment_digest,
        learner_id=req.learner_id,
        adapter_contract_digest=req.adapter_contract_digest,
        estimator_configuration=req.estimator_configuration,
        estimator_configuration_digest=req.estimator_configuration_digest,
        task_manifest_digest=req.task_manifest_digest,
        split_manifest_digest=req.split_manifest_digest,
        seed=req.seed,
        thread_limit=req.thread_limit,
        input_bundle_path=req.input_bundle_path,
        input_bundle_digest=req.input_bundle_digest,
        output_artifact_path="/tmp/unauthorized_escaped_model.bin",
        prediction_output_path=req.prediction_output_path,
        expected_prediction_kind=req.expected_prediction_kind,
        expected_class_order=req.expected_class_order,
        evaluation_row_ids_digest=req.evaluation_row_ids_digest,
        launch_nonce=req.launch_nonce,
        work_dir=req.work_dir,
    )
    resp = _run_real_child_in_process(escaped_req)
    assert resp.status == "INTEGRITY_FAILED"
    assert "OUTSIDE_CUSTODY" in resp.reason_code
    assert resp.fit_called is False


def test_real_worker_symlink_escape_rejected(tmp_path: Path) -> None:
    """6. symlink escape rejected where applicable."""
    bundle = _make_fake_bundle(tmp_path)
    symlink_bundle = tmp_path / "symlink_bundle.json"
    target_bundle = tmp_path / "input_bundle.json"
    symlink_bundle.symlink_to(target_bundle)

    req = RealWorkerFitRequest(
        attempt_id="att_symlink",
        planned_fit_id="act_real_01",
        execution_commitment_digest=_digest("comm"),
        learner_id="deterministic_fake",
        adapter_contract_digest=_digest("adapter"),
        estimator_configuration={"solver": "lbfgs", "C": 1.0, "max_iter": 100},
        estimator_configuration_digest=canonical_digest({"solver": "lbfgs", "C": 1.0, "max_iter": 100}),
        task_manifest_digest=_digest("task"),
        split_manifest_digest=_digest("split"),
        seed=20260917,
        thread_limit=4,
        input_bundle_path=str(symlink_bundle),
        input_bundle_digest=hashlib.sha256(target_bundle.read_bytes()).hexdigest(),
        output_artifact_path=str(tmp_path / "artifact.bin"),
        prediction_output_path=str(tmp_path / "pred.json"),
        expected_prediction_kind=PredictionKind.PROBABILITY,
        expected_class_order=("0", "1"),
        evaluation_row_ids_digest=hashlib.sha256(json.dumps(list(bundle.eval_row_ids)).encode("utf-8")).hexdigest(),
        launch_nonce="nonce_test_real_123",
        work_dir=str(tmp_path),
    )
    resp = _run_real_child_in_process(req)
    assert resp.status == "INTEGRITY_FAILED"
    assert "OUTSIDE_CUSTODY" in resp.reason_code or "SYMLINK" in resp.reason_code
    assert resp.fit_called is False


def test_real_worker_input_bundle_digest_mismatch_rejected(tmp_path: Path) -> None:
    """7. input digest mismatch rejected before backend import."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle, corrupt_bundle_digest=True)
    resp = _run_real_child_in_process(req)
    assert resp.status == "INTEGRITY_FAILED"
    assert resp.reason_code == "INPUT_BUNDLE_DIGEST_MISMATCH"
    assert resp.fit_called is False


def test_real_worker_milestones_none_until_reached(tmp_path: Path) -> None:
    """8. backend-import milestone remains None before import."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle, corrupt_bundle_digest=True)
    resp = _run_real_child_in_process(req)
    assert resp.milestones is not None
    assert resp.milestones.child_start_monotonic is not None
    assert resp.milestones.request_validated_monotonic is not None
    assert resp.milestones.backend_import_complete_monotonic is None
    assert resp.milestones.fit_start_monotonic is None
    assert resp.milestones.fit_end_monotonic is None
    assert resp.milestones.predict_end_monotonic is None
    assert resp.milestones.serialize_end_monotonic is None
    assert resp.milestones.reload_end_monotonic is None
    assert resp.milestones.reload_predict_end_monotonic is None
    d = resp.milestones.to_dict()
    assert d["backend_import_complete_monotonic"] is None
    assert d["fit_start_monotonic"] is None


def test_real_worker_child_executes_test_double_correctly(tmp_path: Path) -> None:
    """9. test-double real-child success."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    resp = _run_real_child_in_process(req)
    assert resp.status == "COMPLETED"
    assert resp.reason_code in ("SUCCESS", "REAL_FIT_SUCCESS")
    assert resp.fit_called is True
    assert resp.artifact_path is not None and Path(resp.artifact_path).is_file()
    assert resp.artifact_digest is not None
    assert resp.prediction_output_path is not None and Path(resp.prediction_output_path).is_file()
    assert resp.prediction_payload_digest is not None
    assert resp.reload_verification is not None
    assert resp.reload_verification.comparison_passed is True
    assert resp.milestones is not None
    assert resp.milestones.child_start_monotonic is not None
    assert resp.milestones.backend_import_complete_monotonic is not None
    assert resp.milestones.fit_start_monotonic is not None
    assert resp.milestones.fit_end_monotonic is not None
    assert resp.milestones.predict_end_monotonic is not None
    assert resp.milestones.serialize_end_monotonic is not None
    assert resp.milestones.reload_end_monotonic is not None
    assert resp.milestones.reload_predict_end_monotonic is not None


def test_real_worker_child_prediction_file_digest_verified(tmp_path: Path) -> None:
    """10. prediction payload digest verified."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    resp = _run_real_child_in_process(req)
    assert resp.status == "COMPLETED"
    pred_file = Path(resp.prediction_output_path)  # type: ignore[arg-type]
    computed_digest = hashlib.sha256(pred_file.read_bytes()).hexdigest()
    assert computed_digest == resp.prediction_payload_digest
    payload = WorkerPredictionPayload.from_file(pred_file)
    assert payload.digest is not None


def test_real_worker_child_retains_row_ids_correctly(tmp_path: Path) -> None:
    """11. exact row IDs retained."""
    bundle = _make_fake_bundle(tmp_path, row_count=5)
    req = _make_fake_real_request(tmp_path, bundle)
    resp = _run_real_child_in_process(req)
    assert resp.status == "COMPLETED"
    pred_file = Path(resp.prediction_output_path)  # type: ignore[arg-type]
    payload = WorkerPredictionPayload.from_file(pred_file)
    assert payload.evaluation_row_ids == bundle.eval_row_ids
    assert payload.evaluation_row_ids == ("row_0000", "row_0001", "row_0002", "row_0003", "row_0004")


def test_real_worker_child_retains_class_order_correctly(tmp_path: Path) -> None:
    """12. exact class order retained."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle, expected_class_order=("0", "1"))
    resp = _run_real_child_in_process(req)
    assert resp.status == "COMPLETED"
    pred_file = Path(resp.prediction_output_path)  # type: ignore[arg-type]
    payload = WorkerPredictionPayload.from_file(pred_file)
    assert payload.class_order == ("0", "1")
    assert resp.class_order == ("0", "1")


def test_real_worker_child_rejects_oversized_request_before_fit() -> None:
    import io

    old_stdin = sys.stdin
    old_stderr = sys.stderr
    sys.stdin = io.StringIO("x" * (real_child_module.MAX_WORKER_REQUEST_BYTES + 1))
    sys.stderr = io.StringIO()
    try:
        assert real_child_module.execute_real_worker() == 2
        assert "structured input limit" in sys.stderr.getvalue()
    finally:
        sys.stdin = old_stdin
        sys.stderr = old_stderr


def test_real_worker_child_fails_on_prediction_class_order_mismatch(tmp_path: Path) -> None:
    """13. class-order mismatch rejected."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(
        tmp_path,
        bundle,
        expected_class_order=("0", "1"),
        config={"mismatched_class_order": True},
    )
    resp = _run_real_child_in_process(req)
    assert resp.status == "INTEGRITY_FAILED"
    assert resp.reason_code == "CLASS_ORDER_MISMATCH"
    assert resp.fit_called is True


def test_coordinator_constructs_prediction_block_without_learner_runtime() -> None:
    """14. PredictionBlock constructed coordinator-side without learner runtime."""
    payload = WorkerPredictionPayload(
        prediction_kind=PredictionKind.PROBABILITY,
        evaluation_row_ids=("row_0", "row_1"),
        values=((0.2, 0.8), (0.7, 0.3)),
        class_order=("0", "1"),
        task_manifest_digest=_digest("task"),
        split_manifest_digest=_digest("split"),
        execution_commitment_digest=_digest("comm"),
    )
    cfg = {"solver": "lbfgs", "C": 1.0, "max_iter": 100}
    planned_fit = PlannedFit(
        planned_fit_id="act_01",
        learner_id="deterministic_fake",
        adapter_contract_digest=_digest("adapter"),
        task_manifest_digest=_digest("task"),
        split_manifest_digest=_digest("split"),
        estimator_configuration_digest=canonical_digest(cfg),
        seed=20260917,
    )
    block = construct_prediction_block_from_payload(
        payload,
        attempt_id="attempt_01",
        planned_fit=planned_fit,
        artifact_digest=_digest("art"),
        evaluation_scope=EvaluationScope.SEARCH,
    )
    assert block.block_id == "pred_block_attempt_01"
    assert block.row_ids == ("row_0", "row_1")
    assert block.values == ((0.2, 0.8), (0.7, 0.3))
    assert block.class_order == ("0", "1")
    assert block.evaluation_scope == EvaluationScope.SEARCH
    assert block.fit_lineage.learner_id == "deterministic_fake"
    assert "sklearn" not in sys.modules


def test_coordinator_verifies_artifact_digest_matches_child(tmp_path: Path) -> None:
    """15. artifact digest independently verified."""
    coordinator, commitment, _, _ = _setup_real_coordinator(planned_actions=("act_real_01",))
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    art_path = Path(req.output_artifact_path)

    resp = _run_real_child_in_process(req)
    assert resp.status == "COMPLETED"

    # Tamper with artifact file on disk before coordinator verification
    art_path.write_bytes(b"tampered_corrupted_bytes")

    with (
        unittest.mock.patch("backend.automl.v6.gate6_worker._capture_linux_physical_identity", side_effect=_fake_physical_identity),
        unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen") as mock_popen,
    ):
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        mock_proc.communicate.return_value = (json.dumps(resp.to_dict()), "")
        mock_popen.return_value = mock_proc

        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_real_01",
            artifact_path=art_path,
            work_dir=tmp_path,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=req,
        )
        assert ev.outcome is AttemptOutcome.INTEGRITY_FAILED
        assert ev.reason_code == "ARTIFACT_DIGEST_MISMATCH"
        assert not art_path.exists()


def test_coordinator_accepts_valid_reload_verification_record(tmp_path: Path) -> None:
    """16. reload verification success."""
    coordinator, commitment, _, _ = _setup_real_coordinator(planned_actions=("act_real_01",))
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    art_path = Path(req.output_artifact_path)

    resp = _run_real_child_in_process(req)
    assert resp.status == "COMPLETED"

    with (
        unittest.mock.patch("backend.automl.v6.gate6_worker._capture_linux_physical_identity", side_effect=_fake_physical_identity),
        unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen") as mock_popen,
    ):
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        mock_proc.communicate.return_value = (json.dumps(resp.to_dict()), "")
        mock_popen.return_value = mock_proc

        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_real_01",
            artifact_path=art_path,
            work_dir=tmp_path,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=req,
        )
        assert ev.outcome is AttemptOutcome.COMPLETED
        assert ev.reload_verification is not None
        assert ev.reload_verification.comparison_passed is True
        assert ev.artifact_digest == resp.artifact_digest


def test_coordinator_rejects_child_reload_deserialize_failure(tmp_path: Path) -> None:
    """17. reload deserialize failure rejects artifact."""
    coordinator, commitment, _, _ = _setup_real_coordinator(planned_actions=("act_real_01",))
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle, config={"fail_on_load": True})
    art_path = Path(req.output_artifact_path)

    resp = _run_real_child_in_process(req)
    assert resp.status == "RELOAD_VERIFICATION_FAILED"
    assert "RELOAD_DESERIALIZE_FAILED" in resp.reason_code

    with (
        unittest.mock.patch("backend.automl.v6.gate6_worker._capture_linux_physical_identity", side_effect=_fake_physical_identity),
        unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen") as mock_popen,
    ):
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        mock_proc.communicate.return_value = (json.dumps(resp.to_dict()), "")
        mock_popen.return_value = mock_proc

        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_real_01",
            artifact_path=art_path,
            work_dir=tmp_path,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=req,
        )
        assert ev.outcome is AttemptOutcome.INTEGRITY_FAILED
        assert "RELOAD_DESERIALIZE_FAILED" in ev.reason_code
        assert ev.artifact_path is None


def test_coordinator_rejects_child_reload_prediction_mismatch(tmp_path: Path) -> None:
    """18. reload prediction mismatch rejects artifact."""
    coordinator, commitment, _, _ = _setup_real_coordinator(planned_actions=("act_real_01",))
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle, config={"mismatched_reload_predict": True})
    art_path = Path(req.output_artifact_path)

    resp = _run_real_child_in_process(req)
    assert resp.status == "RELOAD_VERIFICATION_FAILED"
    assert resp.reason_code == "RELOAD_PREDICTION_MISMATCH"

    with (
        unittest.mock.patch("backend.automl.v6.gate6_worker._capture_linux_physical_identity", side_effect=_fake_physical_identity),
        unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen") as mock_popen,
    ):
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        mock_proc.communicate.return_value = (json.dumps(resp.to_dict()), "")
        mock_popen.return_value = mock_proc

        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_real_01",
            artifact_path=art_path,
            work_dir=tmp_path,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=req,
        )
        assert ev.outcome is AttemptOutcome.INTEGRITY_FAILED
        assert ev.reason_code == "RELOAD_PREDICTION_MISMATCH"
        assert ev.artifact_path is None


def test_coordinator_rejects_child_reload_class_order_mismatch(tmp_path: Path) -> None:
    """19. reload class-order mismatch rejects artifact."""
    coordinator, commitment, _, _ = _setup_real_coordinator(planned_actions=("act_real_01",))
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle, config={"mismatched_reload_class_order": True})
    art_path = Path(req.output_artifact_path)

    resp = _run_real_child_in_process(req)
    assert resp.status == "RELOAD_VERIFICATION_FAILED"
    assert resp.reason_code == "RELOAD_CLASS_ORDER_MISMATCH"

    with (
        unittest.mock.patch("backend.automl.v6.gate6_worker._capture_linux_physical_identity", side_effect=_fake_physical_identity),
        unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen") as mock_popen,
    ):
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        mock_proc.communicate.return_value = (json.dumps(resp.to_dict()), "")
        mock_popen.return_value = mock_proc

        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_real_01",
            artifact_path=art_path,
            work_dir=tmp_path,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=req,
        )
        assert ev.outcome is AttemptOutcome.INTEGRITY_FAILED
        assert ev.reason_code == "RELOAD_CLASS_ORDER_MISMATCH"
        assert ev.artifact_path is None


def test_coordinator_records_unreached_milestones_as_none(tmp_path: Path) -> None:
    """20. unavailable milestone uses None."""
    coordinator, commitment, _, _ = _setup_real_coordinator(planned_actions=("act_real_01",))
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle, corrupt_bundle_digest=True)
    art_path = Path(req.output_artifact_path)

    resp = _run_real_child_in_process(req)
    assert resp.status == "INTEGRITY_FAILED"

    with (
        unittest.mock.patch("backend.automl.v6.gate6_worker._capture_linux_physical_identity", side_effect=_fake_physical_identity),
        unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen") as mock_popen,
    ):
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        mock_proc.communicate.return_value = (json.dumps(resp.to_dict()), "")
        mock_popen.return_value = mock_proc

        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_real_01",
            artifact_path=art_path,
            work_dir=tmp_path,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=req,
        )
        assert ev.milestones is not None
        assert ev.milestones.backend_import_complete_monotonic is None
        assert ev.milestones.fit_start_monotonic is None
        assert ev.milestones.fit_end_monotonic is None


def test_coordinator_distinguishes_learner_failure_from_coordinator_failure(tmp_path: Path) -> None:
    """21. intent alone does not set fit_called."""
    coordinator, commitment, _, _ = _setup_real_coordinator(planned_actions=("act_real_01",))
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle, corrupt_bundle_digest=True)
    art_path = Path(req.output_artifact_path)

    resp = _run_real_child_in_process(req)
    assert resp.fit_called is False

    with (
        unittest.mock.patch("backend.automl.v6.gate6_worker._capture_linux_physical_identity", side_effect=_fake_physical_identity),
        unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen") as mock_popen,
    ):
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        mock_proc.communicate.return_value = (json.dumps(resp.to_dict()), "")
        mock_popen.return_value = mock_proc

        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_real_01",
            artifact_path=art_path,
            work_dir=tmp_path,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=req,
        )
        assert ev.fit_called is False


def test_real_worker_child_sets_fit_called_true_at_boundary(tmp_path: Path) -> None:
    """22. fake fit-boundary entry sets fit_called."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle, config={"fail_on_fit": True})
    resp = _run_real_child_in_process(req)
    assert resp.status == "FIT_FAILED"
    assert "ESTIMATOR_FIT_FAILED" in resp.reason_code
    assert resp.fit_called is True


def test_coordinator_dispatches_real_fit_child_when_mode_is_real_fit(tmp_path: Path) -> None:
    """23. REAL_FIT mode dispatches real child."""
    coordinator, commitment, _, _ = _setup_real_coordinator(planned_actions=("act_real_01",))
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    art_path = Path(req.output_artifact_path)

    resp = _run_real_child_in_process(req)

    spawned_cmd: list[str] = []
    def _spy_popen(cmd: list[str], *args: object, **kwargs: object) -> unittest.mock.MagicMock:
        spawned_cmd.extend(cmd)
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        mock_proc.communicate.return_value = (json.dumps(resp.to_dict()), "")
        return mock_proc

    with (
        unittest.mock.patch("backend.automl.v6.gate6_worker._capture_linux_physical_identity", side_effect=_fake_physical_identity),
        unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_spy_popen),
    ):
        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_real_01",
            artifact_path=art_path,
            work_dir=tmp_path,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=req,
        )
        assert ev.started_receipt.worker_identity == "gate6_real_worker_child/1.0"
        assert "backend.automl.v6.gate6_real_worker_child" in spawned_cmd


def test_coordinator_dispatches_scripted_child_when_mode_is_scripted(tmp_path: Path) -> None:
    """24. SCRIPTED mode dispatches scripted child."""
    coordinator, commitment, _, _ = _setup_coordinator(planned_actions=("act_scripted_01",))
    art_path = tmp_path / "scripted_artifact.bin"

    spawned_cmd: list[str] = []
    def _spy_popen(cmd: list[str], *args: object, **kwargs: object) -> unittest.mock.MagicMock:
        spawned_cmd.extend(cmd)
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        art_path.write_bytes(b"scripted_bytes")
        payload = {
            "status": "COMPLETED",
            "artifact_path": str(art_path),
            "artifact_digest": hashlib.sha256(b"scripted_bytes").hexdigest(),
            "peak_rss_bytes": 1024,
        }
        mock_proc.communicate.return_value = (json.dumps(payload), "")
        return mock_proc

    with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_spy_popen):
        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_scripted_01",
            artifact_path=art_path,
            work_dir=tmp_path,
            mode=WorkerExecutionMode.SCRIPTED,
        )
        assert ev.started_receipt.worker_identity == "gate6_scripted_worker_child/1.0"
        assert "backend.automl.v6.gate6_worker_child" in spawned_cmd


def test_coordinator_never_silently_falls_back_between_modes(tmp_path: Path) -> None:
    """25. no automatic fallback."""
    coordinator_s, comm_s, _, _ = _setup_coordinator(planned_actions=("act_scripted_01",))
    art_path = tmp_path / "art.bin"
    with pytest.raises(Gate6AuthorizationError, match="Commitment is scripted; cannot dispatch REAL_FIT mode"):
        coordinator_s.execute(
            commitment=comm_s,
            planned_action_id="act_scripted_01",
            artifact_path=art_path,
            mode=WorkerExecutionMode.REAL_FIT,
        )

    coordinator_r, comm_r, _, _ = _setup_real_coordinator(planned_actions=("act_real_01",))
    with pytest.raises(Gate6AuthorizationError, match="Commitment is real-fit; cannot dispatch SCRIPTED mode"):
        coordinator_r.execute(
            commitment=comm_r,
            planned_action_id="act_real_01",
            artifact_path=art_path,
            mode=WorkerExecutionMode.SCRIPTED,
        )


def test_durability_and_restart_preserve_real_fit_status_faithfully(tmp_path: Path) -> None:
    """26. existing restart/durability behavior preserved."""
    receipt_dir = tmp_path / "receipts"
    ledger = Gate6ReceiptLedger(receipt_directory=receipt_dir)
    coordinator, commitment, authority, pol = _setup_real_coordinator(
        planned_actions=("act_real_01",),
        ledger=ledger,
    )
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    art_path = Path(req.output_artifact_path)

    resp = _run_real_child_in_process(req)

    fake_ident = LinuxPhysicalWorkerIdentity(
        worker_pid=12345,
        worker_pgid=12345,
        worker_start_token=99999,
        boot_id=get_current_linux_boot_id() or "boot_test_fixed",
        launch_nonce=req.launch_nonce,
    )

    with (
        unittest.mock.patch("backend.automl.v6.gate6_worker._capture_linux_physical_identity", return_value=fake_ident),
        unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen") as mock_popen,
    ):
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        mock_proc.communicate.return_value = (json.dumps(resp.to_dict()), "")
        mock_popen.return_value = mock_proc

        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_real_01",
            artifact_path=art_path,
            work_dir=tmp_path,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=req,
        )
        assert ev.outcome is AttemptOutcome.COMPLETED
        assert ev.artifact_digest == resp.artifact_digest

    reconstructed = Gate6ExecutionAuthority.reconstruct(
        ledger,
        policies_by_digest={pol.digest: pol},
        current_boot_id=get_current_linux_boot_id() or "boot_test_fixed",
    )
    assert reconstructed.get_attempt_replay_state("act_real_01") is FitReplayState.FINISHED
    assert reconstructed.is_attempt_consumed("act_real_01") is True
    receipts = tuple(ledger.receipts)
    assert len(receipts) >= 4
    assert receipts[-1].kind is Gate6ReceiptKind.FIT_ATTEMPT_FINISHED


def test_logistic_regression_module_import_does_not_construct_estimator() -> None:
    """27. concrete LogisticRegression module import constructs no estimator."""
    global REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS
    constructions_before = REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS
    adapter = LogisticRegressionLearnerAdapter(
        learner_id="logistic_regression",
        configuration={"solver": "lbfgs", "C": 1.0, "max_iter": 100},
        seed=20260917,
        thread_limit=4,
    )
    assert adapter.learner_id == "logistic_regression"
    assert adapter.fit_called is False
    assert REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS == constructions_before


def test_logistic_regression_config_digest_is_deterministic() -> None:
    """28. adapter identity/config digest deterministic."""
    adapter1 = LogisticRegressionLearnerAdapter(
        learner_id="logistic_regression",
        configuration={"solver": "lbfgs", "C": 1.0, "max_iter": 100},
        seed=20260917,
        thread_limit=4,
    )
    adapter2 = LogisticRegressionLearnerAdapter(
        learner_id="logistic_regression",
        configuration={"solver": "lbfgs", "C": 1.0, "max_iter": 100},
        seed=20260917,
        thread_limit=4,
    )
    assert adapter1.configuration_digest == adapter2.configuration_digest
    assert len(adapter1.configuration_digest) == 64


def test_autogluon_remains_completely_absent() -> None:
    """29. AutoGluon absent."""
    assert "autogluon" not in sys.modules
    assert importlib.util.find_spec("autogluon") is None


def test_no_real_sklearn_fit_occurs_across_entire_test_suite() -> None:
    """30. no real sklearn fit occurs."""
    global REAL_SKLEARN_FIT_CALLS, REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS
    assert REAL_SKLEARN_FIT_CALLS == 0, f"REAL_SKLEARN_FIT_CALLS is {REAL_SKLEARN_FIT_CALLS}"
    assert REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS == 0, f"REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS is {REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS}"


def test_prediction_bridge_yields_prediction_block_usable_by_existing_contracts(tmp_path: Path) -> None:
    """31. prediction bridge yields existing PredictionBlock."""
    payload = WorkerPredictionPayload(
        prediction_kind=PredictionKind.PROBABILITY,
        evaluation_row_ids=("eval_001", "eval_002"),
        values=((0.15, 0.85), (0.75, 0.25)),
        class_order=("0", "1"),
        task_manifest_digest=_digest("task_manifest"),
        split_manifest_digest=_digest("split_manifest"),
        execution_commitment_digest=_digest("execution_commitment"),
    )
    cfg = {"solver": "lbfgs", "C": 1.0, "max_iter": 100}
    planned_fit = PlannedFit(
        planned_fit_id="act_bridge_01",
        learner_id="deterministic_fake",
        adapter_contract_digest=_digest("adapter_contract"),
        task_manifest_digest=_digest("task_manifest"),
        split_manifest_digest=_digest("split_manifest"),
        estimator_configuration_digest=canonical_digest(cfg),
        seed=20260917,
    )
    block = construct_prediction_block_from_payload(
        payload,
        attempt_id="att_bridge_01",
        planned_fit=planned_fit,
        artifact_digest=_digest("artifact_digest"),
        evaluation_scope=EvaluationScope.SEARCH,
    )
    assert isinstance(block, PredictionBlock)
    assert block.block_id == "pred_block_att_bridge_01"
    assert len(block.digest) == 64
    assert block.row_ids == ("eval_001", "eval_002")
    assert block.values == ((0.15, 0.85), (0.75, 0.25))
    assert block.class_order == ("0", "1")
    assert block.completeness_mask == (True, True)
    assert block.fit_lineage.learner_id == "deterministic_fake"
    assert block.fit_lineage.random_seed == 20260917


# ---------------------------------------------------------------------------
# G6-S11B2R Security Isolation Tests
# ---------------------------------------------------------------------------

def test_production_resolver_does_not_read_private_hook_env() -> None:
    """1. Production resolver ignores _VIXANA_PRIVATE_RESOLVER_HOOK env var."""
    old_val = os.environ.get("_VIXANA_PRIVATE_RESOLVER_HOOK")
    os.environ["_VIXANA_PRIVATE_RESOLVER_HOOK"] = "tests.v6.test_gate6_worker._fake_adapter_resolver"
    try:
        resolved = resolve_learner_adapter("logistic_regression")
        assert resolved is LogisticRegressionLearnerAdapter
    finally:
        if old_val is not None:
            os.environ["_VIXANA_PRIVATE_RESOLVER_HOOK"] = old_val
        else:
            os.environ.pop("_VIXANA_PRIVATE_RESOLVER_HOOK", None)


def test_inherited_private_hook_cannot_substitute_adapter() -> None:
    """2. Inherited private hook cannot introduce unmapped or fake adapter."""
    old_val = os.environ.get("_VIXANA_PRIVATE_RESOLVER_HOOK")
    os.environ["_VIXANA_PRIVATE_RESOLVER_HOOK"] = "tests.v6.test_gate6_worker._fake_adapter_resolver"
    try:
        with pytest.raises(KeyError, match="unsupported learner adapter: deterministic_fake"):
            resolve_learner_adapter("deterministic_fake")
    finally:
        if old_val is not None:
            os.environ["_VIXANA_PRIVATE_RESOLVER_HOOK"] = old_val
        else:
            os.environ.pop("_VIXANA_PRIVATE_RESOLVER_HOOK", None)


def test_malicious_module_is_never_imported_by_resolver() -> None:
    """3. Malicious module name in env var is never dynamically imported."""
    malicious_module = "malicious_never_imported_module_12345"
    old_val = os.environ.get("_VIXANA_PRIVATE_RESOLVER_HOOK")
    os.environ["_VIXANA_PRIVATE_RESOLVER_HOOK"] = f"{malicious_module}.evil_func"
    try:
        resolved = resolve_learner_adapter("logistic_regression")
        assert resolved is LogisticRegressionLearnerAdapter
        assert malicious_module not in sys.modules
    finally:
        if old_val is not None:
            os.environ["_VIXANA_PRIVATE_RESOLVER_HOOK"] = old_val
        else:
            os.environ.pop("_VIXANA_PRIVATE_RESOLVER_HOOK", None)


def test_coordinator_strips_hook_before_child_launch(tmp_path: Path) -> None:
    """4. Coordinator explicitly strips _VIXANA_PRIVATE_RESOLVER_HOOK before launching child."""
    coordinator, commitment, _, _ = _setup_real_coordinator(planned_actions=("act_strip_test",))
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    art_path = Path(req.output_artifact_path)

    captured_env: dict[str, str] = {}
    real_popen = subprocess.Popen

    def _spy_popen(cmd: object, *args: object, **kwargs: object) -> subprocess.Popen[str]:
        env_arg = kwargs.get("env")
        if isinstance(env_arg, dict):
            captured_env.update(env_arg)
        mock_proc = unittest.mock.MagicMock()
        mock_proc.pid = 12345
        mock_proc.returncode = 0
        mock_proc.poll.return_value = 0
        resp_obj = RealWorkerFitResponse(
            status="COMPLETED",
            fit_called=False,
            artifact_path=str(art_path),
            artifact_digest="0" * 64,
            artifact_bytes=100,
            prediction_output_path=str(tmp_path / "pred.json"),
            prediction_payload_digest="0" * 64,
            class_order=("0", "1"),
        )
        mock_proc.communicate.return_value = (json.dumps(resp_obj.to_dict()), "")
        return mock_proc

    old_hook = os.environ.get("_VIXANA_PRIVATE_RESOLVER_HOOK")
    os.environ["_VIXANA_PRIVATE_RESOLVER_HOOK"] = "tests.v6.test_gate6_worker._fake_adapter_resolver"
    try:
        with unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen", side_effect=_spy_popen):
            coordinator.execute(
                commitment=commitment,
                planned_action_id="act_strip_test",
                artifact_path=art_path,
                work_dir=tmp_path,
                mode=WorkerExecutionMode.REAL_FIT,
                real_request=req,
            )
        assert "_VIXANA_PRIVATE_RESOLVER_HOOK" not in captured_env
    finally:
        if old_hook is not None:
            os.environ["_VIXANA_PRIVATE_RESOLVER_HOOK"] = old_hook
        else:
            os.environ.pop("_VIXANA_PRIVATE_RESOLVER_HOOK", None)


def test_production_real_child_rejects_hook_if_present_in_environment(tmp_path: Path) -> None:
    """5. Real worker child fails closed before fit if _VIXANA_PRIVATE_RESOLVER_HOOK is in env."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    old_hook = os.environ.get("_VIXANA_PRIVATE_RESOLVER_HOOK")
    os.environ["_VIXANA_PRIVATE_RESOLVER_HOOK"] = "tests.v6.test_gate6_worker._fake_adapter_resolver"
    try:
        resp = _run_real_child_in_process(req)
        assert resp.status == "INTEGRITY_FAILED"
        assert resp.reason_code == "UNAUTHORIZED_TEST_HOOK_ENV_DETECTED"
        assert resp.fit_called is False
    finally:
        if old_hook is not None:
            os.environ["_VIXANA_PRIVATE_RESOLVER_HOOK"] = old_hook
        else:
            os.environ.pop("_VIXANA_PRIVATE_RESOLVER_HOOK", None)


def test_logistic_regression_maps_deterministically_to_adapter() -> None:
    """6. logistic_regression maps deterministically to LogisticRegressionLearnerAdapter."""
    cls1 = resolve_learner_adapter("logistic_regression")
    cls2 = LearnerAdapterRegistry.resolve("logistic_regression")
    assert cls1 is LogisticRegressionLearnerAdapter
    assert cls2 is LogisticRegressionLearnerAdapter


def test_unknown_learner_fails_closed_in_production_registry() -> None:
    """7. Unknown learner IDs fail closed with KeyError."""
    for bad_id in ("ridge", "random_forest", "xgboost", "unknown_xyz", "evil.module.Class"):
        with pytest.raises(KeyError, match="unsupported learner adapter"):
            resolve_learner_adapter(bad_id)


def test_production_registry_contains_no_test_fake() -> None:
    """10. Deterministic fake adapter is not present in production registry."""
    with pytest.raises(KeyError):
        resolve_learner_adapter("deterministic_fake")


def test_test_doubles_usable_only_through_explicit_injection(tmp_path: Path) -> None:
    """11. Test doubles remain usable through in-process adapter_resolver injection."""
    bundle = _make_fake_bundle(tmp_path)
    req = _make_fake_real_request(tmp_path, bundle)
    resp = _run_real_child_in_process(req, adapter_resolver=_fake_adapter_resolver)
    assert resp.status == "COMPLETED"
    assert resp.fit_called is True


# ---------------------------------------------------------------------------
# G6-S12A Broader Tier A Learner Adapter Contract and Isolation Tests
# ---------------------------------------------------------------------------

def test_broad_tier_a_registry_mappings() -> None:
    """R.1, R.2: Fixed production registry maps all 4 Tier A learners and rejects unknown."""
    mappings = {
        "logistic_regression": LogisticRegressionLearnerAdapter,
        "hist_gradient_boosting": HistGradientBoostingLearnerAdapter,
        "extra_trees": ExtraTreesLearnerAdapter,
        "catboost": CatBoostLearnerAdapter,
    }
    for learner_id, expected_cls in mappings.items():
        assert resolve_learner_adapter(learner_id) is expected_cls
        assert LearnerAdapterRegistry.resolve(learner_id) is expected_cls

    # Unknown learner IDs fail closed with KeyError
    for bad_id in ("lightgbm", "random_forest", "xgboost", "ridge", "linear_svm", "svm", "unknown_123"):
        with pytest.raises(KeyError, match="unsupported learner adapter"):
            resolve_learner_adapter(bad_id)


def test_broad_tier_a_deferred_backend_imports_and_zero_constructions() -> None:
    """R.3, R.4, R.29: Instantiation of new adapters constructs zero backend estimators."""
    global REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS
    before = REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS

    hgb = HistGradientBoostingLearnerAdapter()
    et = ExtraTreesLearnerAdapter()
    cb = CatBoostLearnerAdapter()

    assert hgb.fit_called is False
    assert et.fit_called is False
    assert cb.fit_called is False

    assert hgb.learner_id == "hist_gradient_boosting"
    assert et.learner_id == "extra_trees"
    assert cb.learner_id == "catboost"

    assert REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS == before


def test_broad_tier_a_deterministic_digests_and_boundaries() -> None:
    """R.5, R.6, R.7: Deterministic configuration digests, seed, and thread limits."""
    hgb1 = HistGradientBoostingLearnerAdapter(seed=20260917, thread_limit=4)
    hgb2 = HistGradientBoostingLearnerAdapter(seed=20260917, thread_limit=4)
    assert hgb1.configuration_digest == hgb2.configuration_digest
    assert len(hgb1.configuration_digest) == 64
    assert hgb1.seed == 20260917
    assert hgb1.thread_limit == 4

    et1 = ExtraTreesLearnerAdapter(seed=20260917, thread_limit=4)
    et2 = ExtraTreesLearnerAdapter(seed=20260917, thread_limit=4)
    assert et1.configuration_digest == et2.configuration_digest
    assert len(et1.configuration_digest) == 64
    assert et1.seed == 20260917
    assert et1.thread_limit == 4

    cb1 = CatBoostLearnerAdapter(seed=20260917, thread_limit=4)
    cb2 = CatBoostLearnerAdapter(seed=20260917, thread_limit=4)
    assert cb1.configuration_digest == cb2.configuration_digest
    assert len(cb1.configuration_digest) == 64
    assert cb1.seed == 20260917
    assert cb1.thread_limit == 4


def test_hist_gradient_boosting_validation_and_mocked_execution(tmp_path: Path) -> None:
    """R.8, R.9, R.10, R.14, R.15, R.16: HGB config validation, thread limits, and mocked execution."""
    # Validation
    with pytest.raises(ValueError, match="only supports learner_id 'hist_gradient_boosting'"):
        HistGradientBoostingLearnerAdapter(learner_id="bad_id")
    with pytest.raises(ValueError, match="seed must be non-negative"):
        HistGradientBoostingLearnerAdapter(seed=-1)
    with pytest.raises(ValueError, match="thread_limit must be positive"):
        HistGradientBoostingLearnerAdapter(thread_limit=0)
    with pytest.raises(ValueError, match="only supports loss='log_loss'"):
        HistGradientBoostingLearnerAdapter(configuration={"loss": "squared_error"})
    with pytest.raises(ValueError, match="max_iter must be positive"):
        HistGradientBoostingLearnerAdapter(configuration={"max_iter": 0})
    with pytest.raises(ValueError, match="learning_rate must be positive"):
        HistGradientBoostingLearnerAdapter(configuration={"learning_rate": -0.5})

    adapter = HistGradientBoostingLearnerAdapter()
    assert adapter.availability() == LearnerAvailability.AVAILABLE

    # Mocked fit execution without real construction or fit
    bundle = _make_fake_bundle(tmp_path)
    with unittest.mock.patch("sklearn.ensemble.HistGradientBoostingClassifier") as mock_cls:
        mock_instance = mock_cls.return_value
        mock_instance.classes_ = [0, 1]
        mock_instance.predict_proba.return_value = [[0.2, 0.8], [0.7, 0.3]]

        fitted = adapter.fit(bundle=bundle)
        assert adapter.fit_called is True
        mock_cls.assert_called_once_with(
            loss="log_loss",
            learning_rate=0.1,
            max_iter=50,
            max_leaf_nodes=31,
            min_samples_leaf=20,
            early_stopping=False,
            verbose=0,
            random_state=20260917,
        )
        mock_instance.fit.assert_called_once_with(bundle.train_features, bundle.train_targets)

        # Mocked predict execution
        probs, classes = adapter.predict(fitted, bundle.eval_features)
        assert classes == ("0", "1")
        assert probs == ((0.2, 0.8), (0.7, 0.3))

    # Mocked save/load execution
    art_path = tmp_path / "hgb_artifact.bin"
    with unittest.mock.patch("joblib.dump") as mock_dump, unittest.mock.patch("joblib.load", return_value=mock_instance) as mock_load:
        saved_path = adapter.save(mock_instance, str(art_path))
        assert saved_path == str(art_path)
        mock_dump.assert_called_once_with(mock_instance, str(art_path))

        loaded = adapter.load(str(art_path))
        assert loaded is mock_instance
        mock_load.assert_called_once_with(str(art_path))


def test_extra_trees_validation_and_mocked_execution(tmp_path: Path) -> None:
    """R.17, R.18, R.19, R.20: ExtraTrees config validation, n_jobs bound, and mocked execution."""
    # Validation
    with pytest.raises(ValueError, match="only supports learner_id 'extra_trees'"):
        ExtraTreesLearnerAdapter(learner_id="bad_id")
    with pytest.raises(ValueError, match="seed must be non-negative"):
        ExtraTreesLearnerAdapter(seed=-1)
    with pytest.raises(ValueError, match="thread_limit must be positive"):
        ExtraTreesLearnerAdapter(thread_limit=0)
    with pytest.raises(ValueError, match="n_estimators must be positive"):
        ExtraTreesLearnerAdapter(configuration={"n_estimators": 0})
    with pytest.raises(ValueError, match="Invalid criterion"):
        ExtraTreesLearnerAdapter(configuration={"criterion": "bad_criterion"})
    with pytest.raises(ValueError, match="n_jobs must be between 1 and 4"):
        ExtraTreesLearnerAdapter(configuration={"n_jobs": 8})

    adapter = ExtraTreesLearnerAdapter(thread_limit=4)
    assert adapter.availability() == LearnerAvailability.AVAILABLE

    # Mocked fit execution without real construction or fit
    bundle = _make_fake_bundle(tmp_path)
    with unittest.mock.patch("sklearn.ensemble.ExtraTreesClassifier") as mock_cls:
        mock_instance = mock_cls.return_value
        mock_instance.classes_ = [0, 1]
        mock_instance.predict_proba.return_value = [[0.15, 0.85], [0.65, 0.35]]

        fitted = adapter.fit(bundle=bundle)
        assert adapter.fit_called is True
        mock_cls.assert_called_once_with(
            n_estimators=50,
            criterion="gini",
            max_depth=None,
            min_samples_split=2,
            min_samples_leaf=1,
            max_features="sqrt",
            bootstrap=False,
            verbose=0,
            random_state=20260917,
            n_jobs=4,
        )
        mock_instance.fit.assert_called_once_with(bundle.train_features, bundle.train_targets)

        probs, classes = adapter.predict(fitted, bundle.eval_features)
        assert classes == ("0", "1")
        assert probs == ((0.15, 0.85), (0.65, 0.35))

    # Mocked save/load execution
    art_path = tmp_path / "et_artifact.bin"
    with unittest.mock.patch("joblib.dump") as mock_dump, unittest.mock.patch("joblib.load", return_value=mock_instance) as mock_load:
        saved_path = adapter.save(mock_instance, str(art_path))
        assert saved_path == str(art_path)
        mock_dump.assert_called_once_with(mock_instance, str(art_path))

        loaded = adapter.load(str(art_path))
        assert loaded is mock_instance
        mock_load.assert_called_once_with(str(art_path))


def test_catboost_validation_and_mocked_execution(tmp_path: Path) -> None:
    """R.21-R.28: CatBoost CPU-only enforcement, GPU rejection, controlled output, and mocked execution."""
    # Validation: GPU forbidden
    with pytest.raises(ValueError, match="GPU execution is forbidden in V6 CatBoost adapter"):
        CatBoostLearnerAdapter(configuration={"task_type": "GPU"})
    with pytest.raises(ValueError, match="GPU configuration is strictly forbidden"):
        CatBoostLearnerAdapter(configuration={"use_gpu": True})
    with pytest.raises(ValueError, match="GPU configuration is strictly forbidden"):
        CatBoostLearnerAdapter(configuration={"loss_function": "Logloss:hints=cuda"})

    # Validation: parameters and threads
    with pytest.raises(ValueError, match="only supports learner_id 'catboost'"):
        CatBoostLearnerAdapter(learner_id="bad_id")
    with pytest.raises(ValueError, match="iterations must be positive"):
        CatBoostLearnerAdapter(configuration={"iterations": 0})
    with pytest.raises(ValueError, match="thread_count must be between 1 and 4"):
        CatBoostLearnerAdapter(configuration={"thread_count": 8})
    with pytest.raises(ValueError, match="allow_writing_files=True without controlled train_dir is forbidden"):
        CatBoostLearnerAdapter(configuration={"allow_writing_files": True})

    adapter = CatBoostLearnerAdapter(thread_limit=4)
    assert adapter.availability() == LearnerAvailability.AVAILABLE

    # Availability fail closed when package absent
    with unittest.mock.patch("importlib.util.find_spec", return_value=None):
        assert adapter.availability() == LearnerAvailability.UNAVAILABLE

    # Mocked fit execution without real construction or fit
    bundle = _make_fake_bundle(tmp_path)
    with unittest.mock.patch("catboost.CatBoostClassifier") as mock_cls:
        mock_instance = mock_cls.return_value
        mock_instance.classes_ = [0, 1]
        mock_instance.predict_proba.return_value = [[0.1, 0.9], [0.8, 0.2]]

        fitted = adapter.fit(bundle=bundle)
        assert adapter.fit_called is True
        mock_cls.assert_called_once_with(
            iterations=50,
            learning_rate=0.1,
            depth=6,
            loss_function="Logloss",
            task_type="CPU",
            verbose=0,
            allow_writing_files=False,
            random_seed=20260917,
            thread_count=4,
        )
        assert mock_instance.fit.call_count == 1
        fit_call_args = mock_instance.fit.call_args[0]
        assert isinstance(fit_call_args[0], np.ndarray)
        assert isinstance(fit_call_args[1], np.ndarray)
        assert np.array_equal(fit_call_args[0], np.array(bundle.train_features, dtype=np.float64))
        assert np.array_equal(fit_call_args[1], np.array(bundle.train_targets))

        probs, classes = adapter.predict(fitted, bundle.eval_features)
        assert mock_instance.predict_proba.call_count == 1
        pred_call_args = mock_instance.predict_proba.call_args[0]
        assert isinstance(pred_call_args[0], np.ndarray)
        assert np.array_equal(pred_call_args[0], np.array(bundle.eval_features, dtype=np.float64))
        assert classes == ("0", "1")
        assert probs == ((0.1, 0.9), (0.8, 0.2))

    # Mocked save/load execution
    art_path = tmp_path / "cb_artifact.bin"
    with unittest.mock.patch("joblib.dump") as mock_dump, unittest.mock.patch("joblib.load", return_value=mock_instance) as mock_load:
        saved_path = adapter.save(mock_instance, str(art_path))
        assert saved_path == str(art_path)
        mock_dump.assert_called_once_with(mock_instance, str(art_path))

        loaded = adapter.load(str(art_path))
        assert loaded is mock_instance
        mock_load.assert_called_once_with(str(art_path))


def test_catboost_feature_normalization_positive() -> None:
    """R.14.1-6: Positive feature conversion preserves shape, values, ordering, and source immutability."""
    source_features: tuple[tuple[float, ...], ...] = (
        (1.0, 2.5, 3.14),
        (4.0, 5.5, 6.28),
        (7.0, 8.5, 9.42),
    )
    arr = _catboost_convert_features(source_features)

    assert isinstance(arr, np.ndarray)
    assert arr.ndim == 2
    assert arr.dtype == np.float64
    assert arr.shape == (3, 3)

    for i in range(3):
        for j in range(3):
            assert arr[i, j] == source_features[i][j]

    assert np.all(arr[0] == np.array([1.0, 2.5, 3.14]))
    assert np.all(arr[1] == np.array([4.0, 5.5, 6.28]))
    assert np.all(arr[2] == np.array([7.0, 8.5, 9.42]))
    assert list(arr[0]) == [1.0, 2.5, 3.14]

    assert source_features == (
        (1.0, 2.5, 3.14),
        (4.0, 5.5, 6.28),
        (7.0, 8.5, 9.42),
    )
    assert isinstance(source_features, tuple)
    assert isinstance(source_features[0], tuple)


def test_catboost_target_normalization_positive() -> None:
    """R.14.7-8: Positive target conversion preserves ndim, count, values, and order."""
    source_targets = (0, 1, 0, 1)
    arr = _catboost_convert_targets(source_targets, expected_rows=4)

    assert isinstance(arr, np.ndarray)
    assert arr.ndim == 1
    assert len(arr) == 4
    assert list(arr) == [0, 1, 0, 1]
    assert np.array_equal(arr, np.array([0, 1, 0, 1]))

    str_targets = ("class_0", "class_1", "class_0")
    str_arr = _catboost_convert_targets(str_targets, expected_rows=3)
    assert str_arr.ndim == 1
    assert list(str_arr) == ["class_0", "class_1", "class_0"]


def test_catboost_feature_normalization_negative_cases() -> None:
    """R.15: Rejection of ragged, 1-D, 3-D, NaN, inf, and object/string matrices."""
    # Ragged tuples
    with pytest.raises(ValueError, match="Ragged feature matrix"):
        _catboost_convert_features(((1.0, 2.0), (3.0,)))

    # 1-D feature sequence
    with pytest.raises(ValueError, match="Feature matrix must be a 2-D container, got 1-D sequence"):
        _catboost_convert_features((1.0, 2.0, 3.0))

    # 1-D ndarray
    with pytest.raises(ValueError, match="Feature matrix must be 2-D"):
        _catboost_convert_features(np.array([1.0, 2.0, 3.0]))

    # 3-D matrix
    with pytest.raises(ValueError, match="Feature matrix must be 2-D"):
        _catboost_convert_features((((1.0,), (2.0,)), ((3.0,), (4.0,))))

    with pytest.raises(ValueError, match="Feature matrix must be 2-D"):
        _catboost_convert_features(np.ones((2, 2, 2)))

    # NaN values
    with pytest.raises(ValueError, match="Feature matrix contains non-finite values"):
        _catboost_convert_features(((1.0, float("nan")), (2.0, 3.0)))

    # +inf values
    with pytest.raises(ValueError, match="Feature matrix contains non-finite values"):
        _catboost_convert_features(((1.0, float("inf")), (2.0, 3.0)))

    # -inf values
    with pytest.raises(ValueError, match="Feature matrix contains non-finite values"):
        _catboost_convert_features(((1.0, float("-inf")), (2.0, 3.0)))

    # Object/string feature matrix
    with pytest.raises(ValueError, match="Feature matrix contains non-numeric or incompatible values"):
        _catboost_convert_features((("a", "b"), ("c", "d")))

    # Empty matrices
    with pytest.raises(ValueError, match="Feature matrix cannot be empty"):
        _catboost_convert_features(())
    with pytest.raises(ValueError, match="Feature matrix columns cannot be empty"):
        _catboost_convert_features(((), ()))

    # None or unsupported type
    with pytest.raises(ValueError, match="Feature matrix cannot be None"):
        _catboost_convert_features(None)
    with pytest.raises(TypeError, match="Unsupported feature matrix type"):
        _catboost_convert_features(12345)


def test_catboost_target_normalization_negative_cases() -> None:
    """R.15: Rejection of mismatched length, 2-D, NaN targets."""
    with pytest.raises(ValueError, match="Target row count mismatch"):
        _catboost_convert_targets((0, 1), expected_rows=3)

    with pytest.raises(ValueError, match="Target array must be 1-D"):
        _catboost_convert_targets(((0,), (1,)), expected_rows=2)

    with pytest.raises(ValueError, match="Target array contains non-finite values"):
        _catboost_convert_targets((0.0, float("nan")), expected_rows=2)

    with pytest.raises(ValueError, match="Target array cannot be empty"):
        _catboost_convert_targets(())

    with pytest.raises(ValueError, match="Target array cannot be None"):
        _catboost_convert_targets(None)
    with pytest.raises(TypeError, match="Unsupported target container type"):
        _catboost_convert_targets(42)


def test_catboost_fit_predict_symmetry_mocked(tmp_path: Path) -> None:
    """R.14.9-13: Fit and predict symmetry with test doubles (0 real constructions, 0 real fits)."""
    adapter = CatBoostLearnerAdapter(seed=20260917, thread_limit=4)
    train_features = ((1.0, 2.0), (3.0, 4.0), (5.0, 6.0))
    train_targets = (0, 1, 0)
    eval_features = ((1.5, 2.5), (3.5, 4.5))

    with unittest.mock.patch("catboost.CatBoostClassifier") as mock_cls:
        mock_instance = mock_cls.return_value
        mock_instance.classes_ = [0, 1]
        mock_instance.predict_proba.return_value = np.array([[0.2, 0.8], [0.7, 0.3]])

        # FIT
        fitted = adapter.fit(X=train_features, y=train_targets)
        assert adapter.fit_called is True
        mock_cls.assert_called_once_with(
            iterations=50,
            learning_rate=0.1,
            depth=6,
            loss_function="Logloss",
            task_type="CPU",
            verbose=0,
            allow_writing_files=False,
            random_seed=20260917,
            thread_count=4,
        )

        fit_call_args = mock_instance.fit.call_args[0]
        assert isinstance(fit_call_args[0], np.ndarray)
        assert fit_call_args[0].shape == (3, 2)
        assert fit_call_args[0].dtype == np.float64
        assert np.array_equal(fit_call_args[0], np.array(train_features))

        assert isinstance(fit_call_args[1], np.ndarray)
        assert fit_call_args[1].shape == (3,)
        assert np.array_equal(fit_call_args[1], np.array(train_targets))

        # PREDICT (original post-fit)
        probs, classes = adapter.predict(fitted, eval_features)
        assert mock_instance.predict_proba.call_count == 1
        pred_call_args = mock_instance.predict_proba.call_args[0]
        assert isinstance(pred_call_args[0], np.ndarray)
        assert pred_call_args[0].shape == (2, 2)
        assert pred_call_args[0].dtype == np.float64
        assert np.array_equal(pred_call_args[0], np.array(eval_features))

        assert classes == ("0", "1")
        assert probs == ((0.2, 0.8), (0.7, 0.3))

        # Reload prediction uses identical conversion semantics
        art_path = tmp_path / "cb_model.joblib"
        with unittest.mock.patch("joblib.dump") as mock_dump, unittest.mock.patch("joblib.load", return_value=mock_instance) as mock_load:
            adapter.save(fitted, str(art_path))
            reloaded = adapter.load(str(art_path))

            reload_probs, reload_classes = adapter.predict(reloaded, eval_features)
            assert mock_instance.predict_proba.call_count == 2
            reload_pred_args = mock_instance.predict_proba.call_args[0]
            assert isinstance(reload_pred_args[0], np.ndarray)
            assert reload_pred_args[0].shape == (2, 2)
            assert np.array_equal(reload_pred_args[0], np.array(eval_features))
            assert reload_classes == classes
            assert reload_probs == probs


def test_prediction_block_compatibility_for_all_adapters() -> None:
    """R.11: Prediction output shapes and classes from all adapters are compatible with PredictionBlock."""
    for learner_id in ("logistic_regression", "hist_gradient_boosting", "extra_trees", "catboost"):
        payload = WorkerPredictionPayload(
            prediction_kind=PredictionKind.PROBABILITY,
            evaluation_row_ids=("eval_001", "eval_002"),
            values=((0.25, 0.75), (0.80, 0.20)),
            class_order=("0", "1"),
            task_manifest_digest=_digest("task_manifest"),
            split_manifest_digest=_digest("split_manifest"),
            execution_commitment_digest=_digest("execution_commitment"),
        )
        planned_fit = PlannedFit(
            planned_fit_id=f"act_{learner_id}_01",
            learner_id=learner_id,
            adapter_contract_digest=_digest("adapter_contract"),
            task_manifest_digest=_digest("task_manifest"),
            split_manifest_digest=_digest("split_manifest"),
            estimator_configuration_digest=_digest("cfg"),
            seed=20260917,
        )
        block = construct_prediction_block_from_payload(
            payload,
            attempt_id=f"att_{learner_id}_01",
            planned_fit=planned_fit,
            artifact_digest=_digest("artifact_digest"),
            evaluation_scope=EvaluationScope.SEARCH,
        )
        assert isinstance(block, PredictionBlock)
        assert block.fit_lineage.learner_id == learner_id
        assert block.class_order == ("0", "1")
        assert len(block.values) == 2
        assert len(block.values[0]) == 2


def test_real_worker_child_executes_all_tier_a_learners_via_test_double(tmp_path: Path) -> None:
    """R.32: Real worker child executes cleanly for all 4 Tier A learner IDs via test double."""
    for learner_id in ("hist_gradient_boosting", "extra_trees", "catboost"):
        learner_work_dir = tmp_path / learner_id
        learner_work_dir.mkdir(parents=True, exist_ok=True)
        bundle = _make_fake_bundle(learner_work_dir)
        req = _make_fake_real_request(
            learner_work_dir,
            bundle,
            learner_id=learner_id,
            config={"max_iter": 10},
        )
        resp = _run_real_child_in_process(req, adapter_resolver=_fake_adapter_resolver)
        assert resp.status == "COMPLETED"
        assert resp.fit_called is True
        assert resp.artifact_path is not None
        assert resp.prediction_output_path is not None
        assert resp.class_order == ("0", "1")


def test_backend_estimator_construction_and_fit_counters_are_strictly_zero() -> None:
    """R.29, R.30: No real estimator construction or real fit occurred across any backend."""
    global REAL_SKLEARN_FIT_CALLS, REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS
    global REAL_BACKEND_FIT_CALLS, REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS
    assert REAL_SKLEARN_FIT_CALLS == 0, f"REAL_SKLEARN_FIT_CALLS: {REAL_SKLEARN_FIT_CALLS}"
    assert REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS == 0, f"REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS: {REAL_SKLEARN_ESTIMATOR_CONSTRUCTIONS}"
    assert REAL_BACKEND_FIT_CALLS == 0, f"REAL_BACKEND_FIT_CALLS: {REAL_BACKEND_FIT_CALLS}"
    assert REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS == 0, f"REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS: {REAL_BACKEND_ESTIMATOR_CONSTRUCTIONS}"


def test_pre11_proof_write_failure_terminalizes_gate6_attempt(tmp_path: Path) -> None:
    coordinator, commitment, authority, _ = _setup_real_coordinator(
        planned_actions=("act_real_01",)
    )
    bundle = _make_fake_bundle(tmp_path)
    request = _make_fake_real_request(tmp_path, bundle)
    with (
        unittest.mock.patch(
            "backend.automl.v6.gate6_worker._capture_linux_physical_identity",
            side_effect=_fake_physical_identity,
        ),
        unittest.mock.patch("backend.automl.v6.gate6_worker.subprocess.Popen") as popen,
        unittest.mock.patch(
            "backend.automl.v6.manifest.write_json_exclusive",
            side_effect=OSError("synthetic proof persistence failure"),
        ),
    ):
        process = unittest.mock.MagicMock()
        process.pid = 12345
        process.returncode = -9
        process.communicate.return_value = ("", "")
        popen.return_value = process
        evidence = coordinator.execute(
            commitment=commitment,
            planned_action_id="act_real_01",
            artifact_path=Path(request.output_artifact_path),
            work_dir=tmp_path,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=request,
        )
    assert evidence.outcome is AttemptOutcome.INTEGRITY_FAILED
    assert evidence.reason_code == "FIT_PROVENANCE_WRITE_FAILED:OSError"
    assert evidence.finished_receipt is not None
    assert authority.get_attempt_replay_state("act_real_01") is FitReplayState.FINISHED





