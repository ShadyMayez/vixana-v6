"""Core B0 execution bridge and deterministic no-fit rehearsal.

This module binds the proposed credit-g fold-zero plan to the existing adapter,
Gate 6, mainline, custody, scoring, and receipt contracts. It never creates a
protected authorization, launches a worker, calls ``run_pipeline`` or calls a
model ``fit`` method. The only executable path here is a synthetic worker
interface that cannot fit.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from backend.automl.v6.contracts import TaskSpec
from tools.release_engineering.stage3_b0_core_adapter import CoreB0AdapterContract
from tools.release_engineering.stage3_b0_prediction_custody import (
    HeldOutTruthEvidence, IndependentMetricEvidence, PredictionEvidence,
    ReportedScoreComparison, SyntheticCustodyContext,
    bind_synthetic_recomputation_receipt,
)
from tools.release_engineering.stage3_benchmark_dataset_evidence import (
    DatasetAdmissionEvidence, EvaluationSplitEvidence,
)
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, BenchmarkExecutionRefused,
)
from tools.release_engineering.stage3_b0_runtime_qualification import (
    build_credit_g_smoke_plan, verify_credit_g_smoke_plan,
)
from tools.release_engineering.stage3_b0_resource_qualification import SOURCE_FILES as RESOURCE_SOURCE_FILES

SCHEMA = "vixana.stage3.b0-core-execution-bridge/1"
PREFLIGHT_SCHEMA = "vixana.stage3.b0-core-first-fit-final-preflight/1"
SMOKE_PLAN_DIGEST = "30552c61ea0094dcd88cfc6b8b02bb8eb8cb9d22cb313d7a0570b12e7fa36905"
PHYSICAL_FIT_AUTHORITY = 0
ROOT = Path(__file__).resolve().parents[2]
COMPATIBILITY_EVIDENCE = ROOT / "docs/benchmark/stage3_b0_core_runtime_compatibility.json"
RESOURCE_QUALIFICATION = ROOT / "docs/benchmark/stage3_b0_os_resource_qualification.json"
PROTECTED_HOST_PREPARATION = ROOT / "docs/benchmark/stage3_b0_protected_host_preparation.json"
PROTECTED_HOST_SOCKET_QUALIFICATION = ROOT / "docs/benchmark/stage3_b0_protected_host_socket_qualification.json"
PROTECTED_BROKER_ACTIVATION_CHECK = ROOT / "docs/benchmark/stage3_b0_protected_broker_activation_check.json"
PROTECTED_PATH_DECISION = ROOT / "docs/benchmark/stage3_b0_protected_path_decision.json"
PROTECTED_PATH_SOURCE_FILES = frozenset({
    "backend/automl/v6/v6_mainline.py",
    "backend/automl/v6/gate6_worker.py",
    "backend/automl/v6/gate6_os_resources.py",
    "tools/release_engineering/stage2_local_broker_entrypoint.py",
    "tools/release_engineering/stage2_broker_adapter.py",
    "tools/release_engineering/stage2_deployment.py",
    "tools/release_engineering/stage2_native_fedora.py",
})
_REQUIRED_BUDGET = {
    "cpu_cores": 2, "memory_limit_mb": 4096, "time_limit_seconds": 300,
    "parallelism": "serial", "attempts_per_slot": 1, "automatic_retry": False,
}
_PRODUCTION_HANDOFF_SOURCES = (
    "backend/automl/v6/v6_mainline.py",
    "backend/automl/v6/v6_mainline_contracts.py",
    "backend/automl/v6/v6_mainline_prediction_export.py",
    "backend/automl/v6/stage3_b0_mainline_handoff.py",
    "backend/automl/v6/gate6_authority.py",
    "backend/automl/v6/gate6_worker.py",
    "backend/automl/v6/gate6_worker_child.py",
    "backend/automl/v6/gate6_os_resources.py",
    "backend/automl/v6/gate6_real_worker_child.py",
    "tools/release_engineering/stage3_b0_authenticated_custody.py",
    "tools/release_engineering/stage3_benchmark_receipts.py",
    "tools/release_engineering/stage3_b0_resource_qualification.py",
)


def _sha(value: object) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def _digest(value: object, label: str) -> str:
    if type(value) is not str or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise BenchmarkContractError(f"{label} requires a SHA-256 reference")
    return value


@dataclass(frozen=True)
class SyntheticNoFitWorker:
    """Worker interface double whose only operation returns supplied artifacts."""

    prediction_payload: Mapping[str, object]
    truth_payload: Mapping[str, object]

    def execute(self, request: Mapping[str, object]) -> dict[str, Mapping[str, object]]:
        if request.get("mode") != "SYNTHETIC_NO_FIT":
            raise BenchmarkExecutionRefused("synthetic worker accepts no genuine workload")
        return {"prediction": dict(self.prediction_payload), "truth": dict(self.truth_payload)}

    def fit(self, *_args: object, **_kwargs: object) -> None:
        raise BenchmarkExecutionRefused("synthetic worker has no fit operation")


@dataclass(frozen=True)
class CoreExecutionBridge:
    adapter: CoreB0AdapterContract
    task_spec: TaskSpec
    smoke_plan: Mapping[str, object]

    def __post_init__(self) -> None:
        if not isinstance(self.adapter, CoreB0AdapterContract) or not isinstance(self.task_spec, TaskSpec):
            raise BenchmarkContractError("Core adapter and TaskSpec are required")
        plan = verify_credit_g_smoke_plan(dict(self.smoke_plan))
        if plan.get("digest") != SMOKE_PLAN_DIGEST:
            raise BenchmarkContractError("credit-g smoke-plan identity changed")
        object.__setattr__(self, "smoke_plan", plan)
        current = self.adapter.primitive()
        if (current["task_id"] != 168757 or current["fold"] != 0 or current["repeat"] != 0
                or current["outer_train_count"] != 900 or current["outer_evaluation_count"] != 100
                or current["core_metric_id"] != "roc_auc"
                or self.task_spec.class_labels != ("good", "bad")
                or self.task_spec != self.adapter.build_core_task_spec(class_labels=("good", "bad"))):
            raise BenchmarkContractError("Core bridge is not bound to credit-g fold zero")

    @property
    def digest(self) -> str:
        return _sha(self.reference())

    def reference(self) -> dict[str, object]:
        current = self.adapter.primitive()
        return {
            "schema": SCHEMA,
            "smoke_plan_digest": SMOKE_PLAN_DIGEST,
            "adapter_digest": self.adapter.digest,
            "task_spec_digest": self.task_spec.digest,
            "loader_import_entrypoint": "tools.release_engineering.stage3_b0_core_runtime_compat.import_openml_scoped",
            "production_entrypoint": current["core_entrypoint"],
            "worker_entrypoint": "backend.automl.v6.gate6_real_worker_child.execute_real_worker",
            "worker_contract": "backend.automl.v6.gate6_worker.RealWorkerFitRequest",
            "authority_contract": "backend.automl.v6.gate6_authority.Gate6ExecutionAuthority",
            "authorization_contract": "backend.automl.v6.gate6_authority.WorkloadAuthorization",
            "custody_contract": "tools.release_engineering.stage3_b0_authenticated_custody",
            "receipt_contract": "tools.release_engineering.stage3_benchmark_receipts",
            "unscored_receipt_reference": "tools.release_engineering.stage3_benchmark_receipts.pending_core_prediction_references",
            "independent_score_reference": "tools.release_engineering.stage3_b0_authenticated_custody.build_core_execution_receipt",
            "integration_status": "SOURCE_IMPLEMENTED_NON_FIT_INTEGRATION_TESTED",
            "production_source_sha256": {
                path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
                for path in _PRODUCTION_HANDOFF_SOURCES
            },
            "production_handoff_requirements": [
                "EXTERNAL_DURABLE_GATE6_REGISTRATION_REQUIRED",
                "EXACT_AUTHORIZED_POLICY_AND_SEED_LINEAGE_REQUIRED",
                "AUTHENTIC_WORKER_PREDICTION_AND_RECEIPTS_REQUIRED",
            ],
            "runtime_blockers": [
                "STAGE2_LOCAL_BROKER_SOCKET_SELINUX_CREATE_DENIAL",
                "PROTECTED_CGROUP_DELEGATION_NOT_QUALIFIED",
                "PROTECTED_CROSS_PROCESS_SERIAL_EXECUTION_NOT_QUALIFIED",
                "PROTECTED_WORKER_CREDENTIAL_DROP_NOT_QUALIFIED",
                "PROTECTED_WHOLE_SLOT_WATCHDOG_NOT_QUALIFIED",
            ],
            "physical_fit_authority": PHYSICAL_FIT_AUTHORITY,
        }

    def build_future_input(self, *, dataset_admission_digest: str,
                           dataset_content_digest: str, nested_split_digest: str,
                           role_assignment_digest: str,
                           workload_authorization_digest: str,
                           resource_policy_digest: str,
                           budget_approval_digest: str,
                           class_order_digest: str,
                           preprocessing_mode: str = "RAW") -> dict[str, object]:
        """Build the adapter's reference-only input envelope; no authority is minted."""
        if dataset_content_digest != self.smoke_plan["official_fold"]["source_content_sha256"]:
            raise BenchmarkContractError("dataset content differs from the pinned credit-g source")
        refs = {
            "schema": "vixana.stage3.b0-core-future-input-reference/1",
            "adapter_digest": self.adapter.digest,
            "task_spec_digest": self.task_spec.digest,
            "dataset_admission_digest": dataset_admission_digest,
            "dataset_content_digest": dataset_content_digest,
            "official_split_digest": self.adapter.primitive()["official_split_digest"],
            "nested_split_digest": nested_split_digest,
            "role_assignment_digest": role_assignment_digest,
            "workload_authorization_digest": workload_authorization_digest,
            "resource_policy_digest": resource_policy_digest,
            "budget_approval_digest": budget_approval_digest,
            "class_order_digest": class_order_digest,
            "outer_train_rows_digest": self.adapter.primitive()["outer_train_rows_digest"],
            "outer_evaluation_rows_digest": self.adapter.primitive()["outer_evaluation_rows_digest"],
            "preprocessing_mode": preprocessing_mode,
            "execution_status": "REFERENCE_ONLY_NOT_AUTHORIZED",
        }
        return self.adapter.future_input_reference(refs, task_spec=self.task_spec)

    def prepare_future_authorized_reference(self, *, input_reference: Mapping[str, object],
                                            root_seed: int | None,
                                            dataset_status: str,
                                            gate6_authorization_status: str,
                                            protected_host_status: str,
                                            resource_policy: Mapping[str, object]) -> dict[str, object]:
        """Check declared prerequisites as source references, never authenticate them."""
        if type(root_seed) is not int or root_seed != self.smoke_plan["seed_policy"]["root_seed"]:
            raise BenchmarkContractError("root seed must match the owner-selected smoke plan")
        if dataset_status != "FORMALLY_ADMITTED":
            raise BenchmarkContractError("formal dataset admission is required before execution")
        if gate6_authorization_status != "AUTHORIZED":
            raise BenchmarkContractError("Gate 6 authorization is required before execution")
        if protected_host_status != "READY":
            raise BenchmarkContractError("protected host qualification is required before execution")
        if type(resource_policy) is not dict or resource_policy != _REQUIRED_BUDGET:
            raise BenchmarkContractError("resource policy does not match the approved smoke ceiling")
        verified = self.adapter.future_input_reference(input_reference, task_spec=self.task_spec)
        return {
            "schema": SCHEMA,
            "bridge_digest": self.digest,
            "input_reference_digest": canonical_digest(verified),
            "root_seed": root_seed,
            "derived_slot_seed": self.smoke_plan["seed_policy"]["derived_slot_seed"],
            "dataset_status": dataset_status,
            "gate6_authorization_status": gate6_authorization_status,
            "protected_host_status": protected_host_status,
            "resource_policy": dict(resource_policy),
            "execution_status": "SOURCE_IMPLEMENTED_REFERENCE_ONLY_PROTECTED_RUNTIME_PENDING",
            "physical_fit_authority": PHYSICAL_FIT_AUTHORITY,
        }

    def rehearse_synthetic(self, *, context: SyntheticCustodyContext,
                           slot: Any, dataset: DatasetAdmissionEvidence,
                           split: EvaluationSplitEvidence,
                           prediction_payload: Mapping[str, object],
                           truth_payload: Mapping[str, object],
                           receipt_payload: Mapping[str, object],
                           reported_score: float | None,
                           reported_representation: str = "RAW_SCIENTIFIC") -> dict[str, object]:
        """Traverse the complete custody/scoring/receipt flow with no-fit artifacts."""
        if not isinstance(context, SyntheticCustodyContext) or not isinstance(dataset, DatasetAdmissionEvidence) or not isinstance(split, EvaluationSplitEvidence):
            raise BenchmarkContractError("synthetic custody parents are required")
        if context.primitive().get("core_adapter_digest") != self.adapter.digest:
            raise BenchmarkContractError("synthetic context is not bound to Core adapter")
        worker = SyntheticNoFitWorker(prediction_payload, truth_payload)
        artifacts = worker.execute({"mode": "SYNTHETIC_NO_FIT"})
        prediction = PredictionEvidence(artifacts["prediction"], context)
        truth = HeldOutTruthEvidence(artifacts["truth"], context)
        for evidence in (prediction, truth):
            record = evidence.primitive()
            if record["class_order"] != ["good", "bad"] or record["positive_class"] != "bad":
                raise BenchmarkContractError("Core credit-g source class order or positive class changed")
        metric = IndependentMetricEvidence(context, prediction, truth,
                                            claimed_metric="roc_auc", claimed_direction="MAXIMIZE")
        comparison = ReportedScoreComparison(
            context, metric, reported_metric="roc_auc", reported_direction="MAXIMIZE",
            reported_score=reported_score, representation=reported_representation)
        trace = bind_synthetic_recomputation_receipt(
            context, prediction, truth, metric, comparison, receipt_payload, slot, dataset, split)
        return {
            "schema": SCHEMA,
            "bridge_digest": self.digest,
            "path": ["plan", "adapter", "synthetic_worker_interface", "prediction_custody",
                     "held_out_truth_custody", "independent_roc_auc", "incomplete_receipt"],
            "prediction_digest": prediction.digest, "truth_digest": truth.digest,
            "metric_digest": metric.digest, "comparison_digest": comparison.digest,
            "trace_digest": canonical_digest(trace), "comparison_status": comparison.status,
            "worker_fit_called": False, "worker_launch": False,
            "production_run_pipeline_called": False,
            "status": "SYNTHETIC_NO_FIT_PATH_COMPLETE_RUNTIME_UNVERIFIED",
            "physical_fit_authority": PHYSICAL_FIT_AUTHORITY,
        }

    def failure_reference(self, *, outcome: str, detail: str) -> dict[str, object]:
        if outcome not in {"FAILURE", "TIMEOUT", "INCOMPLETE_EVIDENCE", "AUTHORIZATION_FAILURE"} or not detail:
            raise BenchmarkContractError("failure evidence requires an explicit terminal outcome and detail")
        return {"schema": SCHEMA, "bridge_digest": self.digest, "outcome": outcome,
                "score": None, "failure_detail": detail, "status": "TERMINAL_FAILURE_NO_SCORE",
                "physical_fit_authority": PHYSICAL_FIT_AUTHORITY}


def build_final_preflight(*, bridge: CoreExecutionBridge,
                          compatibility_digest: str) -> dict[str, object]:
    """Produce the single deterministic Core first-fit blocker report."""
    verify_credit_g_smoke_plan(dict(bridge.smoke_plan))
    _digest(compatibility_digest, "compatibility evidence")
    try:
        compatibility = json.loads(COMPATIBILITY_EVIDENCE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkContractError("Core compatibility evidence is unavailable") from exc
    if (type(compatibility) is not dict
            or compatibility.get("digest") != compatibility_digest
            or canonical_digest({k: v for k, v in compatibility.items() if k != "digest"}) != compatibility_digest
            or compatibility.get("physical_fit_authority") != 0
            or compatibility.get("fit_called") is not False
            or compatibility.get("read_only_loader_status") != "CREDIT_G_1000_ROWS_SOURCE_CLASS_ORDER_AND_FOLD_ZERO_VERIFIED"):
        raise BenchmarkContractError("Core compatibility evidence is not the verified no-fit record")
    try:
        resource = json.loads(RESOURCE_QUALIFICATION.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkContractError("disposable resource qualification is unavailable") from exc
    if (type(resource) is not dict
            or resource.get("digest") != canonical_digest({k: v for k, v in resource.items() if k != "digest"})
            or resource.get("status") != "DISPOSABLE_NO_FIT_PASS"
            or resource.get("physical_fit_authority") != 0
            or resource.get("fit_called") is not False
            or type(resource.get("source_sha256")) is not dict
            or set(resource["source_sha256"]) != set(RESOURCE_SOURCE_FILES)
            or any(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest
                   for name, digest in resource["source_sha256"].items())):
        raise BenchmarkContractError("disposable resource evidence is stale or invalid")
    try:
        host_preparation = json.loads(PROTECTED_HOST_PREPARATION.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkContractError("protected-host preparation evidence is unavailable") from exc
    if (type(host_preparation) is not dict
            or host_preparation.get("digest") != canonical_digest(
                {k: v for k, v in host_preparation.items() if k != "digest"})
            or host_preparation.get("status") != "PHASE_A_COMPLETE_OWNER_SECURITY_APPROVAL_PENDING"
            or host_preparation.get("physical_fit_authority") != 0
            or host_preparation.get("phase_b_authorized") is not False
            or host_preparation.get("privileged_changes_applied") is not False):
        raise BenchmarkContractError("protected-host preparation is stale or claims unauthorized changes")
    try:
        socket_qualification = json.loads(
            PROTECTED_HOST_SOCKET_QUALIFICATION.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkContractError("protected-host socket qualification evidence is unavailable") from exc
    if (type(socket_qualification) is not dict
            or socket_qualification.get("digest") != canonical_digest(
                {k: v for k, v in socket_qualification.items() if k != "digest"})
            or socket_qualification.get("status") != "SOCKET_PASS_PROTECTED_HOST_UNQUALIFIED_BASELINE_RESTORED"
            or socket_qualification.get("first_fit_preflight") != "BLOCKED_FIRST_FIT_AUTHORIZATION"
            or type(socket_qualification.get("qualification")) is not dict
            or type(socket_qualification.get("final_host_state")) is not dict
            or type(socket_qualification.get("attempts")) is not list
            or socket_qualification.get("qualification", {}).get("physical_fit_authority") != 0
            or socket_qualification.get("qualification", {}).get("scientific_execution") != "NOT_PERFORMED"
            or socket_qualification.get("final_host_state", {}).get("selinux") != "Enforcing"
            or socket_qualification.get("final_host_state", {}).get("socket") != "inactive"
            or socket_qualification.get("final_host_state", {}).get("service") != "inactive"
            or not socket_qualification.get("attempts")
            or type(socket_qualification["attempts"][-1]) is not dict
            or socket_qualification["attempts"][-1].get("result") != "SOCKET_QUALIFICATION_PASS_NO_FIT_ROLLBACK_VERIFIED"
            or socket_qualification["attempts"][-1].get("fresh_avc") is not None
            or socket_qualification["attempts"][-1].get("rollback_verified") is not True
            or socket_qualification.get("qualification", {}).get("broker_socket") != "PASS_NO_FIT_ROLLED_BACK"):
        raise BenchmarkContractError("protected-host socket qualification evidence is invalid")
    try:
        broker_activation = json.loads(PROTECTED_BROKER_ACTIVATION_CHECK.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkContractError("protected-broker activation check is unavailable") from exc
    if (type(broker_activation) is not dict
            or broker_activation.get("digest") != canonical_digest(
                {k: v for k, v in broker_activation.items() if k != "digest"})
            or broker_activation.get("status") != "STAGE2_INACTIVE_CONFIG_OBSERVED_NO_MUTATION"
            or broker_activation.get("observed_activation_enabled") is not False
            or broker_activation.get("installed_config_path") != "/etc/vixana-stage2/broker.json"
            or broker_activation.get("installed_config_sha256") != "c97491ff2b8bbcc1d11d7d4fef13c324bc6ce28a6b30253062af981d7c9675ab"
            or broker_activation.get("installed_config_schema") != "vixana.stage2.native-fedora-deployment/1"
            or broker_activation.get("installed_config_uid_gid_mode") != "0:0:0600"
            or broker_activation.get("socket_qualification") != "PASS_NO_FIT_ROLLED_BACK"
            or broker_activation.get("broker_activation") != "NOT_ATTEMPTED_INACTIVE_INSTALLED_CONFIG"
            or broker_activation.get("physical_fit_authority") != 0
            or broker_activation.get("scientific_execution") != "NOT_PERFORMED"):
        raise BenchmarkContractError("protected-broker activation check is invalid")
    try:
        protected_path = json.loads(PROTECTED_PATH_DECISION.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkContractError("protected B0 path evidence is unavailable") from exc
    sources = protected_path.get("source_sha256") if type(protected_path) is dict else None
    if (type(protected_path) is not dict
            or protected_path.get("digest") != canonical_digest(
                {k: v for k, v in protected_path.items() if k != "digest"})
            or protected_path.get("schema") != "vixana.stage3.b0-protected-path-decision/1"
            or protected_path.get("status") != "DIRECT_GATE6_PATH_UNQUALIFIED_STAGE2_BROKER_NOT_B0_ENTRYPOINT"
            or protected_path.get("installed_stage2_config_sha256") != broker_activation["installed_config_sha256"]
            or protected_path.get("installed_stage2_config_schema") != broker_activation["installed_config_schema"]
            or protected_path.get("installed_stage2_config_activation_enabled") is not False
            or protected_path.get("one_field_activation_toggle_valid") is not False
            or protected_path.get("stage2_broker_operation") != "PARK_FROZEN_FOLD"
            or protected_path.get("stage2_broker_dispatch") != "INERT_RECORD_ONLY"
            or protected_path.get("stage2_broker_launches_worker") is not False
            or protected_path.get("b0_execution_entrypoint") != "backend.automl.v6.v6_mainline.V6MainlineOrchestrator.run_pipeline"
            or protected_path.get("b0_worker_coordinator") != "backend.automl.v6.gate6_worker.ScriptedSubprocessCoordinator"
            or protected_path.get("b0_source_calls_stage2_local_broker") is not False
            or protected_path.get("protected_host_qualification") != "NOT_RUN"
            or protected_path.get("production_pids_max") != "NOT_SET_BY_CGROUP_V2_ATTEMPT"
            or protected_path.get("physical_fit_authority") != 0
            or protected_path.get("scientific_execution") != "NOT_PERFORMED"
            or type(sources) is not dict or set(sources) != PROTECTED_PATH_SOURCE_FILES):
        raise BenchmarkContractError("protected B0 path evidence is stale or invalid")
    try:
        sources_match = all(hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest
                            for path, digest in sources.items())
    except OSError as exc:
        raise BenchmarkContractError("protected B0 path source is unavailable") from exc
    if not sources_match:
        raise BenchmarkContractError("protected B0 path source drifted")
    reference = bridge.reference()
    expected_source_sha256 = {
        path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        for path in _PRODUCTION_HANDOFF_SOURCES
    }
    if (type(reference) is not dict
            or reference.get("smoke_plan_digest") != SMOKE_PLAN_DIGEST
            or reference.get("production_source_sha256") != expected_source_sha256
            or bridge.digest != canonical_digest(reference)):
        raise BenchmarkContractError("Core bridge source identity is stale or invalid")
    payload: dict[str, object] = {
        "schema": PREFLIGHT_SCHEMA,
        "status": "BLOCKED_FIRST_FIT_AUTHORIZATION",
        "physical_fit_authority": PHYSICAL_FIT_AUTHORITY,
        "smoke_plan_digest": SMOKE_PLAN_DIGEST,
        "proposed_task": dict(bridge.smoke_plan["task"]),
        "official_fold": dict(bridge.smoke_plan["official_fold"]),
        "proposed_resource_policy": dict(bridge.smoke_plan["resource_policy"]),
        "root_seed": bridge.smoke_plan["seed_policy"]["root_seed"],
        "derived_slot_seed": bridge.smoke_plan["seed_policy"]["derived_slot_seed"],
        "bridge_digest": bridge.digest,
        "compatibility_evidence_digest": compatibility_digest,
        "disposable_resource_qualification_digest": resource["digest"],
        "protected_host_preparation_digest": host_preparation["digest"],
        "protected_host_socket_qualification_digest": socket_qualification["digest"],
        "protected_broker_activation_check_digest": broker_activation["digest"],
        "protected_path_decision_digest": protected_path["digest"],
        "execution_boundary": "DISPOSABLE_SCRIPTED_WORKERS_AND_STAGE2_PROTECTED_SOCKET_ONLY_NO_FIT_NO_PREDICTION_NO_DATASET_CONTENT_DOWNLOAD",
        "bridge_reference_runtime_blockers_status": "HISTORICAL_SUPERSEDED_BY_PROTECTED_PATH_DECISION",
        "status_matrix": {
            "synthetic_contract_and_custody": "TECHNICALLY_COMPLETE_WITHIN_SCOPE",
            "production_handoff": "SOURCE_IMPLEMENTED_NON_FIT_INTEGRATION_TESTED",
            "resource_configuration": "RESOURCE_CONFIGURATION_VALIDATED",
            "os_enforcement_source": "SOURCE_IMPLEMENTED",
            "disposable_resource_enforcement": "NON_FIT_CGROUP_V2_EXERCISED",
            "protected_runtime": "STAGE2_SOCKET_PASS_DIRECT_GATE6_UNQUALIFIED",
            "protected_host_preparation": "PHASE_A_RECORD_HISTORICAL_PHASE_B_APPROVED",
            "host_change_authorization": "OWNER_APPROVED_BOUNDED_NO_FIT_ONLY",
            "protected_worker_runtime": "WORKER_RUNTIME_UNQUALIFIED",
            "real_fit": "REAL_FIT_NOT_PERFORMED",
            "scientific_benchmark": "SCIENTIFIC_BENCHMARK_NOT_ACCEPTED",
            "runtime_compatibility": "TECHNICALLY_COMPLETE_WITHIN_SCOPE",
            "formal_dataset_admission": "FORMAL_ADMISSION_PENDING",
            "science_approval": "NOT_REQUIRED_FOR_ENGINEERING_ONLY_SCOPE_REQUIRED_FOR_SCIENTIFIC_CLAIMS",
            "owner_approval": "SCOPE_AND_SEED_APPROVED_RESOURCE_POLICY_PENDING",
            "protected_host_qualification": "DIRECT_GATE6_PROTECTED_PATH_UNQUALIFIED",
            "physical_fit_authority": "PHYSICAL_FIT_AUTHORITY_ZERO",
        },
        "remaining_blockers": [
            "formal_dataset_admission", "registered_resource_policy",
            "protected_gate6_authorization", "protected_host_qualification",
            "protected_runtime_integration_verification",
            "authenticated_real_prediction_truth_custody_and_independent_scoring",
            "protected_process_resource_enforcement_qualification",
            "cross_process_serial_execution_qualification",
            "protected_worker_credential_isolation_qualification",
            "protected_whole_slot_watchdog_qualification",
            "approved_17_fit_budget_allocation",
        ],
        "protected_host_observed_blocker": {
            "component": "Gate6 protected worker coordinator",
            "path": "backend/automl/v6/gate6_worker.py",
            "avc": None,
            "source": "docs/benchmark/stage3_b0_protected_path_decision.json",
            "status": "DIRECT_GATE6_HOST_PATH_UNQUALIFIED",
        },
        "bridge_reference": reference,
    }
    payload["digest"] = canonical_digest(payload)
    return payload
