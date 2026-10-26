"""Exact Gate 6 workload authorization, commitment, and fit consumption."""

from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterable

from .authorization import ExecutionAuthorization, ExecutionGuard, WorkloadKind
from .canonical import canonical_digest, to_primitive
from .gate6_resources import ResourceExecutionPolicy
from .gate6_types import (
    ExperimentSpecification,
    ProtectedAccess,
    ProposedWorkload,
    StopReason,
    require_digest,
    require_identity,
    require_unique,
)
from .manifest import write_json_exclusive



class Gate6AuthorizationError(PermissionError):
    pass


class AttemptOutcome(str, Enum):
    STARTED = "STARTED"
    COMPLETED = "COMPLETED"
    FIT_FAILED = "FIT_FAILED"
    TIMED_OUT = "TIMED_OUT"
    CANCELLED = "CANCELLED"
    RESOURCE_LIMIT_EXCEEDED = "RESOURCE_LIMIT_EXCEEDED"
    INTEGRITY_FAILED = "INTEGRITY_FAILED"
    WORKER_LAUNCH_FAILED = "WORKER_LAUNCH_FAILED"


class Gate6ReceiptKind(str, Enum):
    AUTHORIZATION_ACCEPTED = "AUTHORIZATION_ACCEPTED"
    EXECUTION_COMMITTED = "EXECUTION_COMMITTED"
    BATCH_STARTED = "BATCH_STARTED"
    BATCH_STOPPED = "BATCH_STOPPED"
    FIT_LAUNCH_INTENT = "FIT_LAUNCH_INTENT"
    FIT_LAUNCH_ABORTED = "FIT_LAUNCH_ABORTED"
    FIT_ATTEMPT_STARTED = "FIT_ATTEMPT_STARTED"
    FIT_ATTEMPT_FINISHED = "FIT_ATTEMPT_FINISHED"
    PROTECTED_ACCESS_BOUND = "PROTECTED_ACCESS_BOUND"
    STATISTICAL_CUSTODY_BOUND = "STATISTICAL_CUSTODY_BOUND"
    TIER_ACHIEVEMENT = "TIER_ACHIEVEMENT"
    ROLLOUT_REVIEW = "ROLLOUT_REVIEW"


class FitReplayState(str, Enum):
    UNSTARTED = "UNSTARTED"
    ABORTED_UNCONSUMED = "ABORTED_UNCONSUMED"
    AMBIGUOUS_LAUNCH_QUARANTINE = "AMBIGUOUS_LAUNCH_QUARANTINE"
    CONSUMED_UNFINISHED = "CONSUMED_UNFINISHED"
    FINISHED = "FINISHED"


def get_current_linux_boot_id() -> str | None:
    """Reads Linux kernel boot_id from /proc/sys/kernel/random/boot_id if available."""
    try:
        boot_path = Path("/proc/sys/kernel/random/boot_id")
        if boot_path.is_file():
            val = boot_path.read_text(encoding="utf-8").strip()
            return val if val else None
    except Exception:
        pass
    return None


@dataclass(frozen=True, slots=True)
class BatchStopRecord:
    commitment_digest: str
    resource_execution_policy_digest: str
    batch_timing_record_digest: str
    stop_reason: StopReason
    batch_stopped_monotonic: float
    all_planned_attempt_ids: tuple[str, ...]
    started_planned_attempt_ids: tuple[str, ...]
    terminalized_planned_attempt_ids: tuple[str, ...]
    unstarted_planned_attempt_ids: tuple[str, ...]
    previous_receipt_digest: str | None = None
    schema_version: str = "vixana.v6.batch-stop-record/1.0"

    def __post_init__(self) -> None:
        require_digest(self.commitment_digest, "commitment_digest")
        require_digest(
            self.resource_execution_policy_digest,
            "resource_execution_policy_digest",
        )
        require_digest(
            self.batch_timing_record_digest,
            "batch_timing_record_digest",
        )
        if self.previous_receipt_digest is not None:
            require_digest(
                self.previous_receipt_digest,
                "previous_receipt_digest",
            )
        if not isinstance(self.stop_reason, StopReason):
            raise ValueError("stop_reason must be an instance of StopReason")
        if self.batch_stopped_monotonic < 0:
            raise ValueError("batch stopped monotonic cannot be negative")
        if not self.all_planned_attempt_ids:
            raise ValueError("all_planned_attempt_ids cannot be empty")
        require_unique(self.all_planned_attempt_ids, "all_planned_attempt_ids")
        require_unique(self.started_planned_attempt_ids, "started_planned_attempt_ids")
        require_unique(
            self.terminalized_planned_attempt_ids,
            "terminalized_planned_attempt_ids",
        )
        require_unique(
            self.unstarted_planned_attempt_ids,
            "unstarted_planned_attempt_ids",
        )
        all_set = set(self.all_planned_attempt_ids)
        started_set = set(self.started_planned_attempt_ids)
        terminal_set = set(self.terminalized_planned_attempt_ids)
        unstarted_set = set(self.unstarted_planned_attempt_ids)

        if not started_set.issubset(all_set):
            raise ValueError("started attempts must be a subset of all planned attempts")
        if not terminal_set.issubset(started_set):
            raise ValueError("terminalized attempts must be a subset of started attempts")
        if started_set & unstarted_set:
            raise ValueError("started and unstarted attempt sets must be disjoint")
        if started_set | unstarted_set != all_set:
            raise ValueError("started and unstarted attempts must partition all planned attempts")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BatchStopRecord:
        return cls(
            commitment_digest=str(data["commitment_digest"]),
            resource_execution_policy_digest=str(data["resource_execution_policy_digest"]),
            batch_timing_record_digest=str(data["batch_timing_record_digest"]),
            stop_reason=StopReason(str(data["stop_reason"])),
            batch_stopped_monotonic=float(data["batch_stopped_monotonic"]),
            all_planned_attempt_ids=tuple(str(x) for x in data["all_planned_attempt_ids"]),
            started_planned_attempt_ids=tuple(str(x) for x in data["started_planned_attempt_ids"]),
            terminalized_planned_attempt_ids=tuple(str(x) for x in data["terminalized_planned_attempt_ids"]),
            unstarted_planned_attempt_ids=tuple(str(x) for x in data["unstarted_planned_attempt_ids"]),
            previous_receipt_digest=(
                str(data["previous_receipt_digest"])
                if data.get("previous_receipt_digest") is not None
                else None
            ),
            schema_version=str(data.get("schema_version", "vixana.v6.batch-stop-record/1.0")),
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class BatchTimingRecord:
    commitment_digest: str
    resource_execution_policy_digest: str
    batch_started_monotonic: float
    batch_wall_seconds: float
    finalization_reserve_seconds: float
    per_attempt_wall_seconds: float
    batch_deadline_monotonic: float
    usable_attempt_deadline_monotonic: float
    runtime_boot_id: str | None = None
    schema_version: str = "vixana.v6.batch-timing-record/1.1"

    def __post_init__(self) -> None:
        require_digest(self.commitment_digest, "commitment_digest")
        require_digest(
            self.resource_execution_policy_digest,
            "resource_execution_policy_digest",
        )
        if self.batch_started_monotonic < 0:
            raise ValueError("batch started monotonic cannot be negative")
        if min(
            self.batch_wall_seconds,
            self.finalization_reserve_seconds,
            self.per_attempt_wall_seconds,
        ) <= 0:
            raise ValueError("timing durations must be positive")
        if self.finalization_reserve_seconds >= self.batch_wall_seconds:
            raise ValueError("finalization reserve must be strictly smaller than batch time")
        expected_batch_deadline = (
            self.batch_started_monotonic + self.batch_wall_seconds
        )
        if abs(self.batch_deadline_monotonic - expected_batch_deadline) > 1e-9:
            raise ValueError("batch deadline does not match start + batch_wall_seconds")
        expected_usable_deadline = (
            expected_batch_deadline - self.finalization_reserve_seconds
        )
        if abs(self.usable_attempt_deadline_monotonic - expected_usable_deadline) > 1e-9:
            raise ValueError(
                "usable attempt deadline does not match batch deadline - finalization_reserve_seconds"
            )
        if self.schema_version not in (
            "vixana.v6.batch-timing-record/1.0",
            "vixana.v6.batch-timing-record/1.1",
            "vixana.v6.batch-timing-record/1.2",
        ):
            raise ValueError(f"unsupported batch timing schema version: {self.schema_version}")
        if self.schema_version == "vixana.v6.batch-timing-record/1.2" and self.runtime_boot_id is None:
            raise ValueError("intake-start batch timing requires a Linux boot identity")
        if self.runtime_boot_id is not None:
            require_identity(self.runtime_boot_id, "runtime_boot_id")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BatchTimingRecord:
        return cls(
            commitment_digest=str(data["commitment_digest"]),
            resource_execution_policy_digest=str(data["resource_execution_policy_digest"]),
            batch_started_monotonic=float(data["batch_started_monotonic"]),
            batch_wall_seconds=float(data["batch_wall_seconds"]),
            finalization_reserve_seconds=float(data["finalization_reserve_seconds"]),
            per_attempt_wall_seconds=float(data["per_attempt_wall_seconds"]),
            batch_deadline_monotonic=float(data["batch_deadline_monotonic"]),
            usable_attempt_deadline_monotonic=float(data["usable_attempt_deadline_monotonic"]),
            runtime_boot_id=(
                str(data["runtime_boot_id"])
                if data.get("runtime_boot_id") is not None
                else None
            ),
            schema_version=str(data.get("schema_version", "vixana.v6.batch-timing-record/1.0")),
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class PlannedFit:
    planned_fit_id: str
    learner_id: str
    adapter_contract_digest: str
    task_manifest_digest: str
    split_manifest_digest: str
    estimator_configuration_digest: str
    seed: int
    retry_of_fit_id: str | None = None
    schema_version: str = "vixana.v6.planned-fit/1.0"

    def __post_init__(self) -> None:
        for value, name in (
            (self.planned_fit_id, "planned_fit_id"),
            (self.learner_id, "learner_id"),
        ):
            require_identity(value, name)
        for value, name in (
            (self.adapter_contract_digest, "adapter_contract_digest"),
            (self.task_manifest_digest, "task_manifest_digest"),
            (self.split_manifest_digest, "split_manifest_digest"),
            (self.estimator_configuration_digest, "estimator_configuration_digest"),
        ):
            require_digest(value, name)
        if self.retry_of_fit_id == self.planned_fit_id:
            raise ValueError("fit cannot retry itself")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlannedFit:
        return cls(
            planned_fit_id=str(data["planned_fit_id"]),
            learner_id=str(data["learner_id"]),
            adapter_contract_digest=str(data["adapter_contract_digest"]),
            task_manifest_digest=str(data["task_manifest_digest"]),
            split_manifest_digest=str(data["split_manifest_digest"]),
            estimator_configuration_digest=str(data["estimator_configuration_digest"]),
            seed=int(data["seed"]),
            retry_of_fit_id=(
                str(data["retry_of_fit_id"])
                if data.get("retry_of_fit_id") is not None
                else None
            ),
            schema_version=str(data.get("schema_version", "vixana.v6.planned-fit/1.0")),
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class WorkloadAuthorization:
    workload_authorization_id: str
    experiment_specification_digest: str
    planned_fits: tuple[PlannedFit, ...]
    resource_execution_policy_digest: str
    protected_access: ProtectedAccess
    network_allowed: bool
    live_ollama_capability_digest: str | None
    purpose: str
    issuer: str
    user_authorized: bool
    evidence_ref: str
    supersedes_authorization_digest: str | None = None
    schema_version: str = "vixana.v6.workload-authorization/1.0"

    def __post_init__(self) -> None:
        for value, name in (
            (self.workload_authorization_id, "workload_authorization_id"),
            (self.purpose, "purpose"),
            (self.issuer, "issuer"),
            (self.evidence_ref, "evidence_ref"),
        ):
            require_identity(value, name)
        require_digest(
            self.experiment_specification_digest,
            "experiment_specification_digest",
        )
        require_digest(
            self.resource_execution_policy_digest,
            "resource_execution_policy_digest",
        )
        if not self.planned_fits:
            raise ValueError("authorization requires an enumerated fit batch")
        require_unique(
            tuple(item.planned_fit_id for item in self.planned_fits),
            "planned fit identities",
        )
        known = {item.planned_fit_id for item in self.planned_fits}
        for fit in self.planned_fits:
            if fit.retry_of_fit_id is not None and fit.retry_of_fit_id not in known:
                raise ValueError("retry slot must reference an enumerated planned fit")
        if self.live_ollama_capability_digest is not None:
            require_digest(
                self.live_ollama_capability_digest,
                "live_ollama_capability_digest",
            )
            if not self.network_allowed:
                raise ValueError("live Ollama capability requires declared network scope")
        if self.supersedes_authorization_digest is not None:
            require_digest(
                self.supersedes_authorization_digest,
                "supersedes_authorization_digest",
            )
        if not self.user_authorized:
            raise ValueError("real workload authorization requires explicit user authority")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkloadAuthorization:
        fits = tuple(
            PlannedFit.from_dict(f) if isinstance(f, dict) else f
            for f in data["planned_fits"]
        )
        return cls(
            workload_authorization_id=str(data["workload_authorization_id"]),
            experiment_specification_digest=str(data["experiment_specification_digest"]),
            planned_fits=fits,
            resource_execution_policy_digest=str(data["resource_execution_policy_digest"]),
            protected_access=ProtectedAccess(str(data["protected_access"])),
            network_allowed=bool(data["network_allowed"]),
            live_ollama_capability_digest=(
                str(data["live_ollama_capability_digest"])
                if data.get("live_ollama_capability_digest") is not None
                else None
            ),
            purpose=str(data["purpose"]),
            issuer=str(data["issuer"]),
            user_authorized=bool(data["user_authorized"]),
            evidence_ref=str(data["evidence_ref"]),
            supersedes_authorization_digest=(
                str(data["supersedes_authorization_digest"])
                if data.get("supersedes_authorization_digest") is not None
                else None
            ),
            schema_version=str(data.get("schema_version", "vixana.v6.workload-authorization/1.0")),
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ScriptedHarnessAuthorization:
    authorization_id: str
    experiment_specification_digest: str
    planned_actions: tuple[str, ...]
    evidence_ref: str
    schema_version: str = "vixana.v6.scripted-harness-authorization/1.0"

    def __post_init__(self) -> None:
        require_identity(self.authorization_id, "authorization_id")
        require_digest(
            self.experiment_specification_digest,
            "experiment_specification_digest",
        )
        if not self.planned_actions:
            raise ValueError("scripted authorization requires exact actions")
        require_unique(self.planned_actions, "planned_actions")
        require_identity(self.evidence_ref, "evidence_ref")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScriptedHarnessAuthorization:
        return cls(
            authorization_id=str(data["authorization_id"]),
            experiment_specification_digest=str(data["experiment_specification_digest"]),
            planned_actions=tuple(str(x) for x in data["planned_actions"]),
            evidence_ref=str(data["evidence_ref"]),
            schema_version=str(data.get("schema_version", "vixana.v6.scripted-harness-authorization/1.0")),
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ExecutionCommitment:
    commitment_id: str
    experiment_specification_digest: str
    authorization_digest: str
    planned_attempt_ids: tuple[str, ...]
    resource_execution_policy_digest: str
    protected_access: ProtectedAccess
    base_authorization_decision_id: str
    scripted: bool
    schema_version: str = "vixana.v6.execution-commitment/1.0"

    def __post_init__(self) -> None:
        require_identity(self.commitment_id, "commitment_id")
        for value, name in (
            (self.experiment_specification_digest, "experiment_specification_digest"),
            (self.authorization_digest, "authorization_digest"),
            (self.resource_execution_policy_digest, "resource_execution_policy_digest"),
        ):
            require_digest(value, name)
        if not self.planned_attempt_ids:
            raise ValueError("commitment requires exact planned attempts")
        require_unique(self.planned_attempt_ids, "planned_attempt_ids")
        if not self.base_authorization_decision_id.startswith("decision_"):
            raise ValueError("commitment requires a base authorization decision")
        if self.scripted and self.protected_access is not ProtectedAccess.NONE:
            raise ValueError("scripted commitment cannot request protected access")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExecutionCommitment:
        return cls(
            commitment_id=str(data["commitment_id"]),
            experiment_specification_digest=str(data["experiment_specification_digest"]),
            authorization_digest=str(data["authorization_digest"]),
            planned_attempt_ids=tuple(str(x) for x in data["planned_attempt_ids"]),
            resource_execution_policy_digest=str(data["resource_execution_policy_digest"]),
            protected_access=ProtectedAccess(str(data["protected_access"])),
            base_authorization_decision_id=str(data["base_authorization_decision_id"]),
            scripted=bool(data["scripted"]),
            schema_version=str(data.get("schema_version", "vixana.v6.execution-commitment/1.0")),
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class LinuxPhysicalWorkerIdentity:
    worker_pid: int
    worker_pgid: int
    worker_start_token: int
    boot_id: str
    launch_nonce: str
    identity_version: str = "linux_procfs/1.0"

    def __post_init__(self) -> None:
        if self.worker_pid <= 0:
            raise ValueError("worker_pid must be positive")
        if self.worker_pgid <= 0:
            raise ValueError("worker_pgid must be positive")
        if self.worker_start_token < 0:
            raise ValueError("worker_start_token cannot be negative")
        require_identity(self.boot_id, "boot_id")
        require_identity(self.launch_nonce, "launch_nonce")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LinuxPhysicalWorkerIdentity:
        return cls(
            worker_pid=int(data["worker_pid"]),
            worker_pgid=int(data["worker_pgid"]),
            worker_start_token=int(data["worker_start_token"]),
            boot_id=str(data["boot_id"]),
            launch_nonce=str(data["launch_nonce"]),
            identity_version=str(data.get("identity_version", "linux_procfs/1.0")),
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


class WorkerReconciliationClassification(str, Enum):
    EXACT_WORKER_ALIVE = "EXACT_WORKER_ALIVE"
    DEFINITELY_ABSENT = "DEFINITELY_ABSENT"
    IDENTITY_AMBIGUOUS = "IDENTITY_AMBIGUOUS"


class WorkerReconciliationStatus(str, Enum):
    ORPHAN_CONTAINED_DISAPPEARED = "ORPHAN_CONTAINED_DISAPPEARED"
    WORKER_DEFINITELY_ABSENT = "WORKER_DEFINITELY_ABSENT"
    IDENTITY_AMBIGUOUS = "IDENTITY_AMBIGUOUS"
    RECONCILIATION_UNRESOLVED = "RECONCILIATION_UNRESOLVED"


@dataclass(frozen=True, slots=True)
class WorkerReconciliationObservation:
    planned_fit_id: str
    original_attempt_id: str
    physical_identity_digest: str
    classification: WorkerReconciliationClassification
    current_boot_id: str
    resolved: bool
    status: WorkerReconciliationStatus
    observed_pid: int | None = None
    observed_start_token: int | None = None
    observed_pgid: int | None = None
    signal_sent: bool = False
    signal_type: str | None = None
    disappearance_verified: bool = False
    reason_code: str | None = None
    detail: str = ""
    reconciliation_version: str = "vixana.v6.worker-reconciliation/1.0"

    def __post_init__(self) -> None:
        require_identity(self.planned_fit_id, "planned_fit_id")
        require_identity(self.original_attempt_id, "original_attempt_id")
        require_digest(self.physical_identity_digest, "physical_identity_digest")
        require_identity(self.current_boot_id, "current_boot_id")

    def to_dict(self) -> dict[str, Any]:
        return {
            "planned_fit_id": self.planned_fit_id,
            "original_attempt_id": self.original_attempt_id,
            "physical_identity_digest": self.physical_identity_digest,
            "classification": self.classification.value,
            "current_boot_id": self.current_boot_id,
            "resolved": self.resolved,
            "status": self.status.value,
            "observed_pid": self.observed_pid,
            "observed_start_token": self.observed_start_token,
            "observed_pgid": self.observed_pgid,
            "signal_sent": self.signal_sent,
            "signal_type": self.signal_type,
            "disappearance_verified": self.disappearance_verified,
            "reason_code": self.reason_code,
            "detail": self.detail,
            "reconciliation_version": self.reconciliation_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkerReconciliationObservation:
        return cls(
            planned_fit_id=str(data["planned_fit_id"]),
            original_attempt_id=str(data["original_attempt_id"]),
            physical_identity_digest=str(data["physical_identity_digest"]),
            classification=WorkerReconciliationClassification(str(data["classification"])),
            current_boot_id=str(data["current_boot_id"]),
            resolved=bool(data["resolved"]),
            status=WorkerReconciliationStatus(str(data["status"])),
            observed_pid=int(data["observed_pid"]) if data.get("observed_pid") is not None else None,
            observed_start_token=int(data["observed_start_token"]) if data.get("observed_start_token") is not None else None,
            observed_pgid=int(data["observed_pgid"]) if data.get("observed_pgid") is not None else None,
            signal_sent=bool(data.get("signal_sent", False)),
            signal_type=str(data["signal_type"]) if data.get("signal_type") is not None else None,
            disappearance_verified=bool(data.get("disappearance_verified", False)),
            reason_code=str(data["reason_code"]) if data.get("reason_code") is not None else None,
            detail=str(data.get("detail", "")),
            reconciliation_version=str(data.get("reconciliation_version", "vixana.v6.worker-reconciliation/1.0")),
        )


@dataclass(frozen=True, slots=True)
class FitLaunchIntentRecord:
    commitment_digest: str
    planned_fit_id: str
    attempt_id: str
    resource_execution_policy_digest: str
    launch_nonce: str
    intent_monotonic: float
    previous_receipt_digest: str | None = None
    schema_version: str = "vixana.v6.fit-launch-intent/1.0"

    def __post_init__(self) -> None:
        require_digest(self.commitment_digest, "commitment_digest")
        require_digest(
            self.resource_execution_policy_digest,
            "resource_execution_policy_digest",
        )
        require_identity(self.planned_fit_id, "planned_fit_id")
        require_identity(self.attempt_id, "attempt_id")
        require_identity(self.launch_nonce, "launch_nonce")
        if self.intent_monotonic < 0:
            raise ValueError("intent monotonic cannot be negative")
        if self.previous_receipt_digest is not None:
            require_digest(self.previous_receipt_digest, "previous_receipt_digest")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FitLaunchIntentRecord:
        return cls(
            commitment_digest=str(data["commitment_digest"]),
            planned_fit_id=str(data["planned_fit_id"]),
            attempt_id=str(data["attempt_id"]),
            resource_execution_policy_digest=str(data["resource_execution_policy_digest"]),
            launch_nonce=str(data["launch_nonce"]),
            intent_monotonic=float(data["intent_monotonic"]),
            previous_receipt_digest=(
                str(data["previous_receipt_digest"])
                if data.get("previous_receipt_digest") is not None
                else None
            ),
            schema_version=str(data.get("schema_version", "vixana.v6.fit-launch-intent/1.0")),
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class FitLaunchAbortedRecord:
    commitment_digest: str
    planned_fit_id: str
    attempt_id: str
    launch_intent_digest: str
    launch_nonce: str
    reason_code: str
    aborted_monotonic: float
    previous_receipt_digest: str | None = None
    schema_version: str = "vixana.v6.fit-launch-aborted/1.0"

    def __post_init__(self) -> None:
        require_digest(self.commitment_digest, "commitment_digest")
        require_digest(self.launch_intent_digest, "launch_intent_digest")
        require_identity(self.planned_fit_id, "planned_fit_id")
        require_identity(self.attempt_id, "attempt_id")
        require_identity(self.launch_nonce, "launch_nonce")
        require_identity(self.reason_code, "reason_code")
        if self.aborted_monotonic < 0:
            raise ValueError("aborted monotonic cannot be negative")
        if self.previous_receipt_digest is not None:
            require_digest(self.previous_receipt_digest, "previous_receipt_digest")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FitLaunchAbortedRecord:
        return cls(
            commitment_digest=str(data["commitment_digest"]),
            planned_fit_id=str(data["planned_fit_id"]),
            attempt_id=str(data["attempt_id"]),
            launch_intent_digest=str(data["launch_intent_digest"]),
            launch_nonce=str(data["launch_nonce"]),
            reason_code=str(data["reason_code"]),
            aborted_monotonic=float(data["aborted_monotonic"]),
            previous_receipt_digest=(
                str(data["previous_receipt_digest"])
                if data.get("previous_receipt_digest") is not None
                else None
            ),
            schema_version=str(data.get("schema_version", "vixana.v6.fit-launch-aborted/1.0")),
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class FitAttemptReceipt:
    attempt_id: str
    commitment_digest: str
    planned_fit_id: str
    sequence: int
    outcome: AttemptOutcome
    worker_identity: str
    evidence_digest: str
    previous_receipt_digest: str | None
    schema_version: str = "vixana.v6.fit-attempt-receipt/1.0"
    launch_intent_digest: str | None = None
    launch_nonce: str | None = None
    process_created: bool = True
    launch_boundary_monotonic: float | None = None
    physical_identity: LinuxPhysicalWorkerIdentity | None = None

    def __post_init__(self) -> None:
        for value, name in (
            (self.attempt_id, "attempt_id"),
            (self.planned_fit_id, "planned_fit_id"),
            (self.worker_identity, "worker_identity"),
        ):
            require_identity(value, name)
        require_digest(self.commitment_digest, "commitment_digest")
        require_digest(self.evidence_digest, "evidence_digest")
        if self.sequence < 0:
            raise ValueError("attempt receipt sequence cannot be negative")
        if self.previous_receipt_digest is not None:
            require_digest(self.previous_receipt_digest, "previous_receipt_digest")
        if self.launch_intent_digest is not None:
            require_digest(self.launch_intent_digest, "launch_intent_digest")
        if self.launch_nonce is not None:
            require_identity(self.launch_nonce, "launch_nonce")
        if (
            self.launch_boundary_monotonic is not None
            and self.launch_boundary_monotonic < 0
        ):
            raise ValueError("launch boundary monotonic cannot be negative")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FitAttemptReceipt:
        phys_data = data.get("physical_identity")
        phys = (
            LinuxPhysicalWorkerIdentity.from_dict(phys_data)
            if phys_data is not None and isinstance(phys_data, dict)
            else (phys_data if isinstance(phys_data, LinuxPhysicalWorkerIdentity) else None)
        )
        return cls(
            attempt_id=str(data["attempt_id"]),
            commitment_digest=str(data["commitment_digest"]),
            planned_fit_id=str(data["planned_fit_id"]),
            sequence=int(data["sequence"]),
            outcome=AttemptOutcome(str(data["outcome"])),
            worker_identity=str(data["worker_identity"]),
            evidence_digest=str(data["evidence_digest"]),
            previous_receipt_digest=(
                str(data["previous_receipt_digest"])
                if data.get("previous_receipt_digest") is not None
                else None
            ),
            schema_version=str(data.get("schema_version", "vixana.v6.fit-attempt-receipt/1.0")),
            launch_intent_digest=(
                str(data["launch_intent_digest"])
                if data.get("launch_intent_digest") is not None
                else None
            ),
            launch_nonce=(
                str(data["launch_nonce"])
                if data.get("launch_nonce") is not None
                else None
            ),
            process_created=bool(data.get("process_created", True)),
            launch_boundary_monotonic=(
                float(data["launch_boundary_monotonic"])
                if data.get("launch_boundary_monotonic") is not None
                else None
            ),
            physical_identity=phys,
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class Gate6Receipt:
    sequence: int
    kind: Gate6ReceiptKind
    payload_digest: str
    previous_receipt_digest: str | None
    schema_version: str = "vixana.v6.gate6-receipt/1.0"

    def __post_init__(self) -> None:
        if self.sequence < 0:
            raise ValueError("Gate 6 receipt sequence cannot be negative")
        require_digest(self.payload_digest, "payload_digest")
        if self.previous_receipt_digest is not None:
            require_digest(self.previous_receipt_digest, "previous_receipt_digest")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self, payload: object | None = None) -> dict[str, Any]:
        data: dict[str, Any] = {
            "sequence": self.sequence,
            "kind": self.kind.value,
            "payload_digest": self.payload_digest,
            "previous_receipt_digest": self.previous_receipt_digest,
            "schema_version": self.schema_version,
            "receipt_digest": self.digest,
        }
        if payload is not None:
            data["payload"] = to_primitive(payload)
        return data

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Gate6Receipt":
        schema_version = str(value.get("schema_version", ""))
        if schema_version != "vixana.v6.gate6-receipt/1.0":
            raise ValueError(f"unsupported Gate 6 receipt schema version: {schema_version}")
        receipt = cls(
            sequence=int(value["sequence"]),
            kind=Gate6ReceiptKind(str(value["kind"])),
            payload_digest=str(value["payload_digest"]),
            previous_receipt_digest=(
                str(value["previous_receipt_digest"])
                if value.get("previous_receipt_digest") is not None
                else None
            ),
            schema_version=schema_version,
        )
        if "payload" in value and value["payload"] is not None:
            if canonical_digest(value["payload"]) != receipt.payload_digest:
                raise ValueError("Gate 6 receipt payload does not match payload_digest")
        if value.get("receipt_digest") != receipt.digest:
            raise ValueError("Gate 6 receipt digest does not match its content")
        return receipt


def _deserialize_receipt_payload(kind: Gate6ReceiptKind, raw: Any) -> Any:
    if kind is Gate6ReceiptKind.AUTHORIZATION_ACCEPTED:
        if isinstance(raw, (ScriptedHarnessAuthorization, WorkloadAuthorization)):
            return raw
        schema = raw.get("schema_version", "")
        if schema == "vixana.v6.scripted-harness-authorization/1.0":
            return ScriptedHarnessAuthorization.from_dict(raw)
        elif schema == "vixana.v6.workload-authorization/1.0":
            return WorkloadAuthorization.from_dict(raw)
        raise ValueError(f"unsupported authorization schema version: {schema}")

    elif kind is Gate6ReceiptKind.EXECUTION_COMMITTED:
        if isinstance(raw, ExecutionCommitment):
            return raw
        return ExecutionCommitment.from_dict(raw)

    elif kind is Gate6ReceiptKind.BATCH_STARTED:
        if isinstance(raw, BatchTimingRecord):
            return raw
        return BatchTimingRecord.from_dict(raw)

    elif kind is Gate6ReceiptKind.FIT_LAUNCH_INTENT:
        if isinstance(raw, FitLaunchIntentRecord):
            return raw
        return FitLaunchIntentRecord.from_dict(raw)

    elif kind is Gate6ReceiptKind.FIT_LAUNCH_ABORTED:
        if isinstance(raw, FitLaunchAbortedRecord):
            return raw
        return FitLaunchAbortedRecord.from_dict(raw)

    elif kind in (Gate6ReceiptKind.FIT_ATTEMPT_STARTED, Gate6ReceiptKind.FIT_ATTEMPT_FINISHED):
        if isinstance(raw, FitAttemptReceipt):
            return raw
        return FitAttemptReceipt.from_dict(raw)

    elif kind is Gate6ReceiptKind.BATCH_STOPPED:
        if isinstance(raw, BatchStopRecord):
            return raw
        return BatchStopRecord.from_dict(raw)

    return raw


class Gate6ReceiptLedger:
    """Append-only authority ledger with fail-closed restart reconstruction."""

    def __init__(
        self,
        receipts: Iterable[Gate6Receipt] = (),
        *,
        receipt_directory: Path | str | None = None,
    ) -> None:
        self._directory: Path | None = (
            Path(receipt_directory).resolve() if receipt_directory is not None else None
        )
        self._receipts: list[Gate6Receipt] = []
        self._payloads: dict[int, Any] = {}

        receipt_tuple = tuple(receipts)
        if self._directory is not None:
            if receipt_tuple:
                raise ValueError("cannot pass both receipts and a durable receipt_directory")
            if self._directory.exists():
                self._load_directory()
            else:
                self._directory.mkdir(parents=True, exist_ok=True)
        else:
            for receipt in receipt_tuple:
                self._append_existing(receipt)

    @classmethod
    def load(cls, receipt_directory: Path | str) -> Gate6ReceiptLedger:
        return cls(receipt_directory=receipt_directory)

    @property
    def directory(self) -> Path | None:
        return self._directory

    @property
    def receipts(self) -> tuple[Gate6Receipt, ...]:
        return tuple(self._receipts)

    def payload_for(self, receipt_or_sequence: Gate6Receipt | int) -> Any:
        seq = (
            receipt_or_sequence.sequence
            if isinstance(receipt_or_sequence, Gate6Receipt)
            else receipt_or_sequence
        )
        return self._payloads.get(seq)

    def _receipt_path(self, sequence: int, kind: Gate6ReceiptKind) -> Path:
        assert self._directory is not None
        return self._directory / f"{sequence:06d}_{kind.value.lower()}.json"

    def append(self, kind: Gate6ReceiptKind, payload: object) -> Gate6Receipt:
        sequence = len(self._receipts)
        previous = self._receipts[-1].digest if self._receipts else None
        receipt = Gate6Receipt(
            sequence=sequence,
            kind=kind,
            payload_digest=canonical_digest(payload),
            previous_receipt_digest=previous,
        )
        if self._directory is not None:
            path = self._receipt_path(sequence, kind)
            record = receipt.to_dict(payload)
            write_json_exclusive(path, record)
        self._receipts.append(receipt)
        if payload is not None:
            self._payloads[sequence] = to_primitive(payload)
        return receipt

    def _append_existing(self, receipt: Gate6Receipt) -> None:
        expected_previous = self._receipts[-1].digest if self._receipts else None
        if receipt.sequence != len(self._receipts):
            raise ValueError("Gate 6 receipt sequence is missing or duplicated")
        if receipt.previous_receipt_digest != expected_previous:
            raise ValueError("Gate 6 receipt chain is broken")
        self._receipts.append(receipt)

    def _load_directory(self) -> None:
        assert self._directory is not None
        if not self._directory.exists():
            return

        all_entries = [p for p in self._directory.iterdir() if not p.name.startswith(".")]
        for p in all_entries:
            if not p.is_file() or not p.name.endswith(".json"):
                raise ValueError(
                    f"unexpected non-receipt entry in Gate 6 receipt directory: {p.name}"
                )

        paths = sorted([p for p in all_entries if p.name.endswith(".json")])
        if not paths:
            return

        loaded_receipts: list[Gate6Receipt] = []
        loaded_payloads: dict[int, Any] = {}
        previous_digest: str | None = None

        for expected_sequence, path in enumerate(paths):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise ValueError(f"malformed Gate 6 receipt JSON at {path.name}: {exc}") from exc

            if not isinstance(raw, dict):
                raise ValueError(f"Gate 6 receipt JSON must be an object: {path.name}")

            receipt = Gate6Receipt.from_dict(raw)

            if receipt.sequence != expected_sequence:
                raise ValueError(
                    f"Gate 6 receipt sequence is not contiguous: expected {expected_sequence}, got {receipt.sequence}"
                )

            expected_filename = f"{expected_sequence:06d}_{receipt.kind.value.lower()}.json"
            if path.name != expected_filename:
                raise ValueError(
                    f"Gate 6 receipt filename does not match content: expected {expected_filename}, got {path.name}"
                )

            if receipt.previous_receipt_digest != previous_digest:
                raise ValueError("Gate 6 receipt chain is broken")

            loaded_receipts.append(receipt)
            if "payload" in raw and raw["payload"] is not None:
                loaded_payloads[receipt.sequence] = raw["payload"]
            previous_digest = receipt.digest

        self._receipts = loaded_receipts
        self._payloads = loaded_payloads

    def require_kinds(self, required: tuple[Gate6ReceiptKind, ...]) -> None:
        present = {receipt.kind for receipt in self._receipts}
        missing = set(required) - present
        if missing:
            raise ValueError(
                "Gate 6 replay is missing authority records: "
                + ", ".join(sorted(item.value for item in missing))
            )


class Gate6ExecutionAuthority:
    def __init__(
        self,
        ledger: Gate6ReceiptLedger | None = None,
        clock: Callable[[], float] | None = None,
        *,
        receipt_directory: Path | str | None = None,
        current_boot_id: str | None = None,
    ) -> None:
        if ledger is not None and receipt_directory is not None:
            raise ValueError("cannot specify both ledger and receipt_directory")
        if receipt_directory is not None:
            self.ledger = Gate6ReceiptLedger(receipt_directory=receipt_directory)
        else:
            self.ledger = ledger or Gate6ReceiptLedger()
        self._clock: Callable[[], float] = clock if clock is not None else time.monotonic
        self._current_boot_id: str | None = current_boot_id
        self._started: dict[str, FitAttemptReceipt] = {}
        self._finished: set[str] = set()
        self._policies: dict[str, ResourceExecutionPolicy] = {}
        self._batch_timings: dict[str, BatchTimingRecord] = {}
        self._batch_stops: dict[str, BatchStopRecord] = {}
        self._budget_refused: set[str] = set()
        self._intents: dict[str, FitLaunchIntentRecord] = {}
        self._aborted: dict[str, FitLaunchAbortedRecord] = {}
        self._failed_starts: set[str] = set()
        self._authorizations: dict[str, Any] = {}
        self._commitments: dict[str, ExecutionCommitment] = {}
        self._replay_states: dict[str, FitReplayState] = {}
        self._ambiguous_quarantine: set[str] = set()
        self._consumed_unfinished: set[str] = set()
        self._timing_quarantined: set[str] = set()
        self._reconstructed: bool = False
        self._reconciliations: dict[str, WorkerReconciliationObservation] = {}
        self._batch_first_attempts: dict[str, str] = {}

    def register_resource_policy(self, policy: ResourceExecutionPolicy) -> None:
        self._policies[policy.digest] = policy

    register_policy = register_resource_policy

    def get_commitment(
        self, commitment: ExecutionCommitment | str
    ) -> ExecutionCommitment | None:
        digest = commitment if isinstance(commitment, str) else commitment.digest
        return self._commitments.get(digest)

    def get_authorization(self, authorization_digest: str) -> WorkloadAuthorization | ScriptedHarnessAuthorization | None:
        """Read an accepted authorization without exposing mutable registry state."""
        return self._authorizations.get(authorization_digest)

    def require_registered_real_handoff(
        self, *, authorization: WorkloadAuthorization,
        commitment: ExecutionCommitment, policy: ResourceExecutionPolicy,
        planned_fit_id: str | None = None,
    ) -> None:
        """Consume, but never create, a durably registered real-fit handoff.

        The durable receipt check also rejects a caller that only writes the
        private in-memory maps. This is an integrity check, not an independent
        owner approval or a protected-host attestation.
        """
        if (type(authorization) is not WorkloadAuthorization
                or type(commitment) is not ExecutionCommitment
                or type(policy) is not ResourceExecutionPolicy
                or commitment.scripted
                or not authorization.user_authorized
                or commitment.authorization_digest != authorization.digest
                or commitment.experiment_specification_digest != authorization.experiment_specification_digest
                or commitment.protected_access is not authorization.protected_access
                or commitment.resource_execution_policy_digest != policy.digest
                or authorization.resource_execution_policy_digest != policy.digest
                or commitment.planned_attempt_ids != tuple(f.planned_fit_id for f in authorization.planned_fits)):
            raise Gate6AuthorizationError("real-fit handoff identities differ")
        if (self._authorizations.get(authorization.digest) != authorization
                or self._commitments.get(commitment.digest) != commitment
                or self._policies.get(policy.digest) != policy):
            raise Gate6AuthorizationError("real-fit handoff is not registered")
        directory = self.ledger.directory
        if directory is None:
            raise Gate6AuthorizationError("real-fit handoff requires a durable receipt ledger")
        try:
            durable = Gate6ReceiptLedger.load(directory)
        except (OSError, ValueError) as exc:
            raise Gate6AuthorizationError("durable Gate 6 receipts could not be verified") from exc
        if tuple(durable.receipts) != tuple(self.ledger.receipts):
            raise Gate6AuthorizationError("durable and in-memory Gate 6 receipts differ")
        accepted = [r.sequence for r in durable.receipts
                    if r.kind is Gate6ReceiptKind.AUTHORIZATION_ACCEPTED
                    and r.payload_digest == authorization.digest]
        committed = [r.sequence for r in durable.receipts
                     if r.kind is Gate6ReceiptKind.EXECUTION_COMMITTED
                     and r.payload_digest == commitment.digest]
        if len(accepted) != 1 or len(committed) != 1 or accepted[0] >= committed[0]:
            raise Gate6AuthorizationError("real-fit handoff lacks ordered durable registration receipts")
        allowed, reason = self.can_continue_commitment(commitment)
        if not allowed:
            raise Gate6AuthorizationError(f"real-fit commitment cannot continue: {reason}")
        checked = ((planned_fit_id,) if planned_fit_id is not None
                   else tuple(fit.planned_fit_id for fit in authorization.planned_fits))
        if planned_fit_id is not None and planned_fit_id not in commitment.planned_attempt_ids:
            raise Gate6AuthorizationError("real-fit attempt is outside the registered commitment")
        if any(not self.is_attempt_available(fit_id) for fit_id in checked):
            raise Gate6AuthorizationError("real-fit attempt is consumed, ambiguous, expired, or replayed")

    def require_durable_completed_attempt(
        self, *, authorization: WorkloadAuthorization,
        commitment: ExecutionCommitment, started: FitAttemptReceipt,
        finished: FitAttemptReceipt,
    ) -> None:
        """Verify result receipts against the accepted durable Gate 6 ledger."""
        if (self._authorizations.get(authorization.digest) != authorization
                or self._commitments.get(commitment.digest) != commitment
                or commitment.authorization_digest != authorization.digest
                or self.ledger.directory is None):
            raise Gate6AuthorizationError("completed attempt lacks registered durable authority")
        try:
            durable = Gate6ReceiptLedger.load(self.ledger.directory)
        except (OSError, ValueError) as exc:
            raise Gate6AuthorizationError("completed attempt durable ledger is invalid") from exc
        if tuple(durable.receipts) != tuple(self.ledger.receipts):
            raise Gate6AuthorizationError("completed attempt ledger state differs")
        pairs = (
            (Gate6ReceiptKind.AUTHORIZATION_ACCEPTED, authorization.digest),
            (Gate6ReceiptKind.EXECUTION_COMMITTED, commitment.digest),
            (Gate6ReceiptKind.FIT_ATTEMPT_STARTED, started.digest),
            (Gate6ReceiptKind.FIT_ATTEMPT_FINISHED, finished.digest),
        )
        positions = []
        for kind, digest in pairs:
            matches = [r.sequence for r in durable.receipts
                       if r.kind is kind and r.payload_digest == digest]
            if len(matches) != 1:
                raise Gate6AuthorizationError("completed attempt receipt is absent or duplicated")
            positions.append(matches[0])
        if (positions != sorted(positions) or len(set(positions)) != len(positions)
                or started.commitment_digest != commitment.digest
                or finished.commitment_digest != commitment.digest
                or started.planned_fit_id != finished.planned_fit_id
                or started.attempt_id != finished.attempt_id
                or started.planned_fit_id not in commitment.planned_attempt_ids
                or finished.outcome is not AttemptOutcome.COMPLETED):
            raise Gate6AuthorizationError("completed attempt receipt lineage differs")

    def get_commitments(self) -> tuple[ExecutionCommitment, ...]:
        return tuple(self._commitments.values())

    def get_batch_timing(
        self, commitment: ExecutionCommitment | str
    ) -> BatchTimingRecord | None:
        digest = commitment if isinstance(commitment, str) else commitment.digest
        return self._batch_timings.get(digest)

    def begin_registered_batch(
        self, *, authorization: WorkloadAuthorization,
        commitment: ExecutionCommitment, policy: ResourceExecutionPolicy,
    ) -> BatchTimingRecord:
        """Start the complete slot clock before intake or preprocessing work."""
        self.require_registered_real_handoff(
            authorization=authorization, commitment=commitment, policy=policy,
        )
        if commitment.digest in self._batch_timings:
            raise Gate6AuthorizationError("registered batch timing already exists")
        start_mono = self._clock()
        boot_id = get_current_linux_boot_id()
        if boot_id is None:
            raise Gate6AuthorizationError("registered batch requires a Linux boot identity")
        timing = BatchTimingRecord(
            commitment_digest=commitment.digest,
            resource_execution_policy_digest=policy.digest,
            batch_started_monotonic=start_mono,
            batch_wall_seconds=policy.batch_wall_seconds,
            finalization_reserve_seconds=policy.finalization_reserve_seconds,
            per_attempt_wall_seconds=policy.per_attempt_wall_seconds,
            batch_deadline_monotonic=start_mono + policy.batch_wall_seconds,
            usable_attempt_deadline_monotonic=(
                start_mono + policy.batch_wall_seconds - policy.finalization_reserve_seconds
            ),
            runtime_boot_id=boot_id,
            schema_version="vixana.v6.batch-timing-record/1.2",
        )
        self.ledger.append(Gate6ReceiptKind.BATCH_STARTED, timing)
        self._batch_timings[commitment.digest] = timing
        self._current_boot_id = boot_id
        return timing

    def batch_stop_for(
        self, commitment: ExecutionCommitment | str
    ) -> BatchStopRecord | None:
        digest = commitment if isinstance(commitment, str) else commitment.digest
        return self._batch_stops.get(digest)

    def get_batch_stop(
        self, commitment: ExecutionCommitment | str
    ) -> BatchStopRecord | None:
        return self.batch_stop_for(commitment)

    def get_launch_intent(
        self, planned_fit_id: str
    ) -> FitLaunchIntentRecord | None:
        return self._intents.get(planned_fit_id)

    def is_intent_aborted(self, planned_fit_id: str) -> bool:
        return planned_fit_id in self._aborted

    def get_launch_aborted(
        self, planned_fit_id: str
    ) -> FitLaunchAbortedRecord | None:
        return self._aborted.get(planned_fit_id)

    def get_attempt_replay_state(self, planned_fit_id: str) -> FitReplayState:
        if planned_fit_id in self._replay_states:
            return self._replay_states[planned_fit_id]
        if planned_fit_id in self._finished:
            return FitReplayState.FINISHED
        if planned_fit_id in self._started:
            return FitReplayState.CONSUMED_UNFINISHED
        if planned_fit_id in self._aborted:
            return FitReplayState.ABORTED_UNCONSUMED
        if planned_fit_id in self._intents:
            intent = self._intents[planned_fit_id]
            comm = self._commitments.get(intent.commitment_digest)
            first_pid = self._batch_first_attempts.get(intent.commitment_digest)
            if (
                comm is not None
                and planned_fit_id == first_pid
                and intent.commitment_digest in self._batch_timings
                and not any(
                    st.commitment_digest == intent.commitment_digest
                    for st in self._started.values()
                )
            ):
                return FitReplayState.CONSUMED_UNFINISHED
            return FitReplayState.AMBIGUOUS_LAUNCH_QUARANTINE
        return FitReplayState.UNSTARTED

    def is_attempt_consumed(self, planned_fit_id: str) -> bool:
        state = self.get_attempt_replay_state(planned_fit_id)
        return state in (FitReplayState.FINISHED, FitReplayState.CONSUMED_UNFINISHED)

    def is_attempt_available(
        self,
        planned_fit_id: str,
        *,
        current_boot_id: str | None = None,
        monotonic_time: float | None = None,
    ) -> bool:
        state = self.get_attempt_replay_state(planned_fit_id)
        if state is not FitReplayState.UNSTARTED:
            return False
        comm = None
        for c in self._commitments.values():
            if planned_fit_id in c.planned_attempt_ids:
                comm = c
                break
        if comm is None:
            return False
        return self.is_continuation_allowed(
            comm,
            current_boot_id=current_boot_id,
            monotonic_time=monotonic_time,
        )

    def is_attempt_ambiguous(self, planned_fit_id: str) -> bool:
        return self.get_attempt_replay_state(planned_fit_id) is FitReplayState.AMBIGUOUS_LAUNCH_QUARANTINE

    def is_attempt_consumed_unfinished(self, planned_fit_id: str) -> bool:
        return self.get_attempt_replay_state(planned_fit_id) is FitReplayState.CONSUMED_UNFINISHED

    def is_timing_epoch_quarantined(self, commitment: ExecutionCommitment | str) -> bool:
        comm_digest = commitment if isinstance(commitment, str) else commitment.digest
        return comm_digest in self._timing_quarantined

    def can_continue_commitment(
        self,
        commitment: ExecutionCommitment | str,
        *,
        current_boot_id: str | None = None,
        monotonic_time: float | None = None,
    ) -> tuple[bool, str | None]:
        comm_digest = (
            commitment if isinstance(commitment, str) else commitment.digest
        )
        comm = self._commitments.get(comm_digest)
        if comm is None:
            return False, f"unknown commitment digest: {comm_digest}"
        if isinstance(commitment, ExecutionCommitment) and commitment != comm:
            return False, "commitment object differs from accepted registry"
        if comm.authorization_digest not in self._authorizations:
            return False, "commitment authorization is absent from accepted registry"

        if comm_digest in self._batch_stops:
            return False, "batch is already closed; no further attempts may start"

        for pid in comm.planned_attempt_ids:
            if pid in self._ambiguous_quarantine:
                return False, f"attempt {pid} is in AMBIGUOUS_LAUNCH_QUARANTINE"

        for pid in comm.planned_attempt_ids:
            if pid in self._consumed_unfinished:
                return False, f"attempt {pid} is CONSUMED_UNFINISHED"

        if comm_digest in self._timing_quarantined:
            return False, "commitment is in TIMING_EPOCH_QUARANTINE"

        timing = self._batch_timings.get(comm_digest)
        if timing is not None:
            if timing.runtime_boot_id is None and self.ledger.directory is not None:
                return False, "batch timing record is missing durable runtime epoch (runtime_boot_id)"
            effective_boot = (
                current_boot_id
                if current_boot_id is not None
                else (
                    self._current_boot_id
                    if self._current_boot_id is not None
                    else get_current_linux_boot_id()
                )
            )
            if timing.runtime_boot_id is not None:
                if effective_boot is None or effective_boot != timing.runtime_boot_id:
                    return False, "runtime boot ID mismatch (TIMING_EPOCH_QUARANTINE)"

            current_mono = (
                monotonic_time
                if monotonic_time is not None
                else self._clock()
            )
            if (
                current_mono + timing.per_attempt_wall_seconds
                > timing.usable_attempt_deadline_monotonic
            ):
                return False, "BATCH_USABLE_DEADLINE_INSUFFICIENT: attempt cannot complete before usable deadline"

        if self._reconstructed:
            policy = self._policies.get(comm.resource_execution_policy_digest)
            if policy is None:
                return False, f"missing registered resource execution policy: {comm.resource_execution_policy_digest}"
            if policy.digest != comm.resource_execution_policy_digest:
                return False, "registered policy digest does not match commitment"
        elif comm.resource_execution_policy_digest in self._policies:
            policy = self._policies.get(comm.resource_execution_policy_digest)
            if policy is not None and policy.digest != comm.resource_execution_policy_digest:
                return False, "registered policy digest does not match commitment"

        return True, None

    def is_continuation_allowed(
        self,
        commitment: ExecutionCommitment | str,
        *,
        current_boot_id: str | None = None,
        monotonic_time: float | None = None,
    ) -> bool:
        allowed, _ = self.can_continue_commitment(
            commitment,
            current_boot_id=current_boot_id,
            monotonic_time=monotonic_time,
        )
        return allowed

    def check_continuation_allowed(
        self,
        commitment: ExecutionCommitment | str,
        *,
        current_boot_id: str | None = None,
        monotonic_time: float | None = None,
    ) -> None:
        allowed, reason = self.can_continue_commitment(
            commitment,
            current_boot_id=current_boot_id,
            monotonic_time=monotonic_time,
        )
        if not allowed:
            raise Gate6AuthorizationError(f"continuation blocked: {reason}")

    def commit_scripted(
        self,
        *,
        specification: ExperimentSpecification,
        authorization: ScriptedHarnessAuthorization,
        base_authorization: ExecutionAuthorization,
        run_id: str,
        resource_execution_policy_digest: str,
        policy: ResourceExecutionPolicy | None = None,
    ) -> ExecutionCommitment:
        if authorization.experiment_specification_digest != specification.digest:
            raise Gate6AuthorizationError("scripted authorization/specification mismatch")
        if policy is not None:
            if policy.digest != resource_execution_policy_digest:
                raise Gate6AuthorizationError(
                    "resource execution policy does not match committed policy digest"
                )
            self._policies[policy.digest] = policy
        decision = ExecutionGuard().require(
            WorkloadKind.SCRIPTED_TEST,
            base_authorization,
            run_id=run_id,
        )
        self.ledger.append(Gate6ReceiptKind.AUTHORIZATION_ACCEPTED, authorization)
        payload = {
            "specification": specification.digest,
            "authorization": authorization.digest,
            "planned_actions": authorization.planned_actions,
            "resource_policy": resource_execution_policy_digest,
            "decision": decision.decision_id,
        }
        commitment = ExecutionCommitment(
            commitment_id=f"commitment_scripted_{canonical_digest(payload)[:20]}",
            experiment_specification_digest=specification.digest,
            authorization_digest=authorization.digest,
            planned_attempt_ids=authorization.planned_actions,
            resource_execution_policy_digest=resource_execution_policy_digest,
            protected_access=ProtectedAccess.NONE,
            base_authorization_decision_id=decision.decision_id,
            scripted=True,
        )
        self.ledger.append(Gate6ReceiptKind.EXECUTION_COMMITTED, commitment)
        self._authorizations[authorization.digest] = authorization
        self._commitments[commitment.digest] = commitment
        return commitment

    def register_execution_commitment(
        self,
        *,
        specification: ExperimentSpecification,
        authorization: WorkloadAuthorization,
        commitment: ExecutionCommitment,
        base_authorization: ExecutionAuthorization,
        policy: ResourceExecutionPolicy,
        run_id: str,
        task_id: int,
        task_manifest_digest: str,
    ) -> ExecutionCommitment:
        """Validate and durably register an exact real-fit commitment before launch."""
        if commitment.scripted:
            raise Gate6AuthorizationError("real commitment cannot be scripted")
        if task_id <= 0 or f"openml_task_{task_id}" not in specification.task_manifest_ids:
            raise Gate6AuthorizationError("task ID is absent from specification")
        require_digest(task_manifest_digest, "task_manifest_digest")
        if any(f.task_manifest_digest != task_manifest_digest for f in authorization.planned_fits):
            raise Gate6AuthorizationError("task manifest digest differs across authorized fits")
        if authorization.experiment_specification_digest != specification.digest:
            raise Gate6AuthorizationError("authorization experiment identity mismatch")
        if commitment.experiment_specification_digest != specification.digest:
            raise Gate6AuthorizationError("commitment experiment identity mismatch")
        if commitment.authorization_digest != authorization.digest:
            raise Gate6AuthorizationError("commitment authorization identity mismatch")
        if (specification.resource_policy_digest != policy.digest
                or authorization.resource_execution_policy_digest != policy.digest
                or commitment.resource_execution_policy_digest != policy.digest):
            raise Gate6AuthorizationError("resource policy identity mismatch")
        if authorization.protected_access is not commitment.protected_access:
            raise Gate6AuthorizationError("protected-access scope mismatch")
        expected_ids = tuple(f.planned_fit_id for f in authorization.planned_fits)
        if commitment.planned_attempt_ids != expected_ids:
            raise Gate6AuthorizationError("exact ordered planned attempt IDs differ from authorization")
        if commitment.digest in self._commitments or commitment.digest in self._batch_stops:
            raise Gate6AuthorizationError("commitment is already registered or closed")
        if any(existing.commitment_id == commitment.commitment_id for existing in self._commitments.values()):
            raise Gate6AuthorizationError("commitment ID is already registered")
        if authorization.digest in self._authorizations:
            raise Gate6AuthorizationError("authorization is already registered")
        decision = ExecutionGuard().require(
            WorkloadKind.REAL_FIT, base_authorization,
            run_id=run_id, scope_digest=specification.digest,
        )
        if commitment.base_authorization_decision_id != decision.decision_id:
            raise Gate6AuthorizationError("base authorization decision identity mismatch")
        if self.ledger._directory is None:
            raise Gate6AuthorizationError("real commitment requires a durable receipt ledger")

        self.ledger.append(Gate6ReceiptKind.AUTHORIZATION_ACCEPTED, authorization)
        self.ledger.append(Gate6ReceiptKind.EXECUTION_COMMITTED, commitment)
        self._policies[policy.digest] = policy
        self._authorizations[authorization.digest] = authorization
        self._commitments[commitment.digest] = commitment
        return commitment

    def reject_proposal(self, proposal: ProposedWorkload) -> None:
        if not proposal.executable:
            raise Gate6AuthorizationError(
                "PROPOSED_UNAUTHORIZED workload cannot create an ExecutionCommitment"
            )

    def prepare_launch_intent(
        self,
        *,
        commitment: ExecutionCommitment,
        planned_fit_id: str,
        policy: ResourceExecutionPolicy | None = None,
        monotonic_time: float | None = None,
    ) -> FitLaunchIntentRecord:
        if planned_fit_id not in commitment.planned_attempt_ids:
            raise Gate6AuthorizationError("attempt is absent from committed batch")
        if planned_fit_id in self._started:
            raise Gate6AuthorizationError("planned attempt authority is already consumed")
        if planned_fit_id in self._failed_starts:
            raise Gate6AuthorizationError(
                f"planned attempt authority is in persistence failure quarantine: {planned_fit_id}"
            )
        if commitment.digest in self._batch_stops:
            raise Gate6AuthorizationError("batch is already closed; no further attempts may start")
        if planned_fit_id in self._aborted:
            raise Gate6AuthorizationError(
                f"cannot prepare intent for already aborted attempt: {planned_fit_id}"
            )
        if planned_fit_id in self._ambiguous_quarantine:
            raise Gate6AuthorizationError(
                f"planned attempt is in AMBIGUOUS_LAUNCH_QUARANTINE: {planned_fit_id}"
            )
        if planned_fit_id in self._consumed_unfinished:
            raise Gate6AuthorizationError(
                f"planned attempt is CONSUMED_UNFINISHED: {planned_fit_id}"
            )
        if planned_fit_id in self._intents:
            raise Gate6AuthorizationError(
                f"duplicate unresolved launch intent for planned attempt: {planned_fit_id}"
            )
        if policy is not None:
            if policy.digest != commitment.resource_execution_policy_digest:
                raise Gate6AuthorizationError(
                    "resource execution policy does not match committed policy digest"
                )
            self._policies[policy.digest] = policy

        current_time = (
            monotonic_time if monotonic_time is not None else self._clock()
        )
        self.check_continuation_allowed(commitment, monotonic_time=current_time)

        timing_record = self._batch_timings.get(commitment.digest)
        if timing_record is not None:
            if current_time < timing_record.batch_started_monotonic:
                raise Gate6AuthorizationError(
                    "monotonic time cannot be earlier than batch start"
                )
            latest_safe_finish = current_time + timing_record.per_attempt_wall_seconds
            if latest_safe_finish > timing_record.usable_attempt_deadline_monotonic:
                self._budget_refused.add(commitment.digest)
                raise Gate6AuthorizationError(
                    "BATCH_USABLE_DEADLINE_INSUFFICIENT: attempt cannot complete before usable deadline"
                )

        nonce = secrets.token_hex(16)
        attempt_id = f"attempt_{canonical_digest({'commitment': commitment.digest, 'planned_fit_id': planned_fit_id, 'launch_nonce': nonce})[:24]}"
        prev_receipt = (
            self.ledger.receipts[-1].digest if self.ledger.receipts else None
        )
        intent = FitLaunchIntentRecord(
            commitment_digest=commitment.digest,
            planned_fit_id=planned_fit_id,
            attempt_id=attempt_id,
            resource_execution_policy_digest=commitment.resource_execution_policy_digest,
            launch_nonce=nonce,
            intent_monotonic=current_time,
            previous_receipt_digest=prev_receipt,
        )
        self.ledger.append(Gate6ReceiptKind.FIT_LAUNCH_INTENT, intent)
        self._intents[planned_fit_id] = intent
        return intent

    create_launch_intent = prepare_launch_intent

    def check_rule2_at_boundary(
        self,
        commitment: ExecutionCommitment,
        launch_boundary_monotonic: float,
    ) -> bool:
        timing = self._batch_timings.get(commitment.digest)
        if timing is None:
            return True
        if launch_boundary_monotonic < timing.batch_started_monotonic:
            raise Gate6AuthorizationError(
                "launch boundary monotonic cannot be earlier than batch start"
            )
        return (
            launch_boundary_monotonic + timing.per_attempt_wall_seconds
            <= timing.usable_attempt_deadline_monotonic
        )

    def abort_launch_intent(
        self,
        *,
        intent: FitLaunchIntentRecord,
        reason_code: str = "RULE2_USABLE_DEADLINE_EXCEEDED",
        monotonic_time: float | None = None,
    ) -> FitLaunchAbortedRecord:
        if intent.planned_fit_id not in self._intents:
            raise Gate6AuthorizationError("cannot abort unregistered launch intent")
        if self._intents[intent.planned_fit_id] != intent:
            raise Gate6AuthorizationError("intent mismatch for planned fit id")
        if intent.planned_fit_id in self._started:
            raise Gate6AuthorizationError(
                "cannot abort launch intent that already crossed into start"
            )
        if intent.planned_fit_id in self._aborted:
            raise Gate6AuthorizationError("launch intent is already aborted")

        aborted_mono = (
            monotonic_time if monotonic_time is not None else self._clock()
        )
        prev_receipt = (
            self.ledger.receipts[-1].digest if self.ledger.receipts else None
        )
        aborted_record = FitLaunchAbortedRecord(
            commitment_digest=intent.commitment_digest,
            planned_fit_id=intent.planned_fit_id,
            attempt_id=intent.attempt_id,
            launch_intent_digest=intent.digest,
            launch_nonce=intent.launch_nonce,
            reason_code=reason_code,
            aborted_monotonic=aborted_mono,
            previous_receipt_digest=prev_receipt,
        )
        self.ledger.append(Gate6ReceiptKind.FIT_LAUNCH_ABORTED, aborted_record)
        self._aborted[intent.planned_fit_id] = aborted_record
        if reason_code.startswith("RULE2"):
            self._budget_refused.add(intent.commitment_digest)
        return aborted_record

    def start_attempt(
        self,
        *,
        commitment: ExecutionCommitment,
        planned_fit_id: str,
        worker_identity: str,
        policy: ResourceExecutionPolicy | None = None,
        monotonic_time: float | None = None,
        intent: FitLaunchIntentRecord | None = None,
        launch_boundary_monotonic: float | None = None,
        physical_identity: LinuxPhysicalWorkerIdentity | None = None,
        process_created: bool = True,
        launch_error: str | None = None,
        runtime_boot_id: str | None = None,
    ) -> FitAttemptReceipt:
        if self._commitments.get(commitment.digest) != commitment:
            raise Gate6AuthorizationError("unregistered or mismatched commitment")
        if planned_fit_id not in commitment.planned_attempt_ids:
            raise Gate6AuthorizationError("attempt is absent from committed batch")
        if planned_fit_id in self._started:
            raise Gate6AuthorizationError("planned attempt authority is already consumed")
        if planned_fit_id in self._failed_starts:
            raise Gate6AuthorizationError(
                f"planned attempt authority is in persistence failure quarantine: {planned_fit_id}"
            )
        if commitment.digest in self._batch_stops:
            raise Gate6AuthorizationError("batch is already closed; no further attempts may start")
        if planned_fit_id in self._aborted:
            raise Gate6AuthorizationError(
                f"cannot start aborted launch intent for planned attempt: {planned_fit_id}"
            )
        if planned_fit_id in self._ambiguous_quarantine:
            raise Gate6AuthorizationError(
                f"planned attempt is in AMBIGUOUS_LAUNCH_QUARANTINE: {planned_fit_id}"
            )
        if planned_fit_id in self._consumed_unfinished:
            raise Gate6AuthorizationError(
                f"planned attempt is CONSUMED_UNFINISHED: {planned_fit_id}"
            )

        if intent is not None:
            if intent.planned_fit_id != planned_fit_id:
                raise Gate6AuthorizationError("intent planned_fit_id does not match attempt")
            if intent.commitment_digest != commitment.digest:
                raise Gate6AuthorizationError("intent commitment does not match attempt")
            if self._intents.get(planned_fit_id) != intent:
                raise Gate6AuthorizationError("unregistered or mismatched launch intent")
        elif planned_fit_id in self._intents:
            intent = self._intents[planned_fit_id]

        if policy is not None:
            if policy.digest != commitment.resource_execution_policy_digest:
                raise Gate6AuthorizationError(
                    "resource execution policy does not match committed policy digest"
                )
            self._policies[policy.digest] = policy

        resolved_policy = self._policies.get(
            commitment.resource_execution_policy_digest
        )
        current_time = (
            launch_boundary_monotonic
            if launch_boundary_monotonic is not None
            else (monotonic_time if monotonic_time is not None else self._clock())
        )
        if self._reconstructed:
            self.check_continuation_allowed(commitment, monotonic_time=current_time)

        timing_record = self._batch_timings.get(commitment.digest)
        if timing_record is not None:
            if current_time < timing_record.batch_started_monotonic:
                raise Gate6AuthorizationError(
                    "monotonic time cannot be earlier than batch start"
                )
            latest_safe_finish = current_time + timing_record.per_attempt_wall_seconds
            if latest_safe_finish > timing_record.usable_attempt_deadline_monotonic:
                self._budget_refused.add(commitment.digest)
                raise Gate6AuthorizationError(
                    "BATCH_USABLE_DEADLINE_INSUFFICIENT: attempt cannot complete before usable deadline"
                )
        elif resolved_policy is not None:
            start_mono = current_time
            boot_id = (
                runtime_boot_id
                if runtime_boot_id is not None
                else (
                    physical_identity.boot_id
                    if physical_identity is not None
                    else (
                        self._current_boot_id
                        if self._current_boot_id is not None
                        else get_current_linux_boot_id()
                    )
                )
            )
            if self._current_boot_id is None:
                self._current_boot_id = boot_id
            timing_record = BatchTimingRecord(
                commitment_digest=commitment.digest,
                resource_execution_policy_digest=resolved_policy.digest,
                batch_started_monotonic=start_mono,
                batch_wall_seconds=resolved_policy.batch_wall_seconds,
                finalization_reserve_seconds=resolved_policy.finalization_reserve_seconds,
                per_attempt_wall_seconds=resolved_policy.per_attempt_wall_seconds,
                batch_deadline_monotonic=start_mono + resolved_policy.batch_wall_seconds,
                usable_attempt_deadline_monotonic=(
                    start_mono
                    + resolved_policy.batch_wall_seconds
                    - resolved_policy.finalization_reserve_seconds
                ),
                runtime_boot_id=boot_id,
                schema_version=(
                    "vixana.v6.batch-timing-record/1.1"
                    if boot_id is not None
                    else "vixana.v6.batch-timing-record/1.0"
                ),
            )
            try:
                self.ledger.append(Gate6ReceiptKind.BATCH_STARTED, timing_record)
                self._batch_timings[commitment.digest] = timing_record
                self._batch_first_attempts[commitment.digest] = planned_fit_id
            except Exception:
                self._failed_starts.add(planned_fit_id)
                raise

        payload: dict[str, Any] = {
            "commitment": commitment.digest,
            "planned_fit_id": planned_fit_id,
            "worker_identity": worker_identity,
            "boundary": "IMMEDIATELY_BEFORE_WORKER_LAUNCH",
        }
        if intent is not None:
            payload["intent"] = intent.digest
        if not process_created:
            payload["process_created"] = False
        if launch_error is not None:
            payload["launch_error"] = launch_error
        if physical_identity is not None:
            payload["physical_identity"] = physical_identity.digest

        attempt_id = (
            intent.attempt_id
            if intent is not None
            else f"attempt_{canonical_digest(payload)[:24]}"
        )
        receipt = FitAttemptReceipt(
            attempt_id=attempt_id,
            commitment_digest=commitment.digest,
            planned_fit_id=planned_fit_id,
            sequence=len(self._started),
            outcome=AttemptOutcome.STARTED,
            worker_identity=worker_identity,
            evidence_digest=canonical_digest(payload),
            previous_receipt_digest=(
                tuple(self._started.values())[-1].digest if self._started else None
            ),
            launch_intent_digest=intent.digest if intent is not None else None,
            launch_nonce=intent.launch_nonce if intent is not None else None,
            process_created=process_created,
            launch_boundary_monotonic=launch_boundary_monotonic,
            physical_identity=physical_identity,
        )
        try:
            self.ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_STARTED, receipt)
            self._started[planned_fit_id] = receipt
        except Exception:
            self._failed_starts.add(planned_fit_id)
            raise
        return receipt

    def finish_attempt(
        self,
        *,
        started: FitAttemptReceipt,
        outcome: AttemptOutcome,
        evidence: object,
    ) -> FitAttemptReceipt:
        if outcome is AttemptOutcome.STARTED:
            raise ValueError("finished attempt requires a terminal outcome")
        authoritative = self._started.get(started.planned_fit_id)
        if authoritative != started:
            raise Gate6AuthorizationError("attempt finish is detached from start custody")
        if started.planned_fit_id in self._finished:
            raise Gate6AuthorizationError("attempt already has a terminal receipt")
        receipt = FitAttemptReceipt(
            attempt_id=started.attempt_id,
            commitment_digest=started.commitment_digest,
            planned_fit_id=started.planned_fit_id,
            sequence=started.sequence,
            outcome=outcome,
            worker_identity=started.worker_identity,
            evidence_digest=canonical_digest(evidence),
            previous_receipt_digest=started.digest,
            launch_intent_digest=started.launch_intent_digest,
            launch_nonce=started.launch_nonce,
            process_created=started.process_created,
            launch_boundary_monotonic=started.launch_boundary_monotonic,
            physical_identity=started.physical_identity,
        )
        self.ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_FINISHED, receipt)
        self._finished.add(started.planned_fit_id)
        self._consumed_unfinished.discard(started.planned_fit_id)
        self._replay_states[started.planned_fit_id] = FitReplayState.FINISHED
        return receipt

    def finish_reconciled_attempt(
        self,
        *,
        commitment: ExecutionCommitment | str,
        planned_fit_id: str,
        reconciliation_observation: WorkerReconciliationObservation,
    ) -> FitAttemptReceipt:
        comm = self.get_commitment(commitment)
        if comm is None:
            raise Gate6AuthorizationError(f"unknown commitment: {commitment}")
        if planned_fit_id not in comm.planned_attempt_ids:
            raise Gate6AuthorizationError("attempt is absent from committed batch")

        replay_state = self.get_attempt_replay_state(planned_fit_id)
        if self._reconstructed:
            if replay_state is not FitReplayState.CONSUMED_UNFINISHED:
                raise Gate6AuthorizationError(
                    f"only CONSUMED_UNFINISHED attempts are eligible for physical reconciliation; "
                    f"attempt {planned_fit_id} is in state {replay_state.value}"
                )
        else:
            if planned_fit_id in self._finished:
                raise Gate6AuthorizationError(f"attempt {planned_fit_id} already has a terminal receipt")
            if planned_fit_id not in self._started:
                raise Gate6AuthorizationError(f"attempt {planned_fit_id} was never started; ineligible for reconciliation")

        if planned_fit_id in self._ambiguous_quarantine:
            raise Gate6AuthorizationError(f"cannot reconcile attempt in AMBIGUOUS_LAUNCH_QUARANTINE: {planned_fit_id}")
        if planned_fit_id in self._aborted:
            raise Gate6AuthorizationError(f"cannot reconcile aborted launch intent: {planned_fit_id}")
        if planned_fit_id in self._finished:
            raise Gate6AuthorizationError(f"attempt {planned_fit_id} already has a terminal receipt")

        started = self._started.get(planned_fit_id)
        if started is None:
            raise Gate6AuthorizationError(f"cannot reconcile attempt {planned_fit_id} without started receipt")
        if started.physical_identity is None:
            raise Gate6AuthorizationError(f"attempt {planned_fit_id} has no durable physical worker identity")

        if reconciliation_observation.planned_fit_id != planned_fit_id:
            raise Gate6AuthorizationError("reconciliation observation planned_fit_id mismatch")
        if reconciliation_observation.original_attempt_id != started.attempt_id:
            raise Gate6AuthorizationError("reconciliation observation original_attempt_id mismatch")
        if reconciliation_observation.physical_identity_digest != started.physical_identity.digest:
            raise Gate6AuthorizationError("reconciliation observation physical_identity_digest mismatch")

        if not reconciliation_observation.resolved:
            raise Gate6AuthorizationError(
                f"cannot terminalize unresolved reconciliation observation: {reconciliation_observation.status.value}"
            )
        if reconciliation_observation.classification is WorkerReconciliationClassification.IDENTITY_AMBIGUOUS:
            raise Gate6AuthorizationError("cannot terminalize attempt with ambiguous physical identity")
        if reconciliation_observation.status is WorkerReconciliationStatus.RECONCILIATION_UNRESOLVED:
            raise Gate6AuthorizationError("cannot terminalize attempt with status RECONCILIATION_UNRESOLVED")
        if reconciliation_observation.reason_code not in (
            "COORDINATOR_RESTART_ORPHAN_TERMINATED",
            "COORDINATOR_RESTART_WORKER_ABSENT_CUSTODY_LOST",
        ):
            raise Gate6AuthorizationError(
                f"invalid reconciliation reason_code: {reconciliation_observation.reason_code}"
            )

        evidence: dict[str, Any] = {
            "status": AttemptOutcome.INTEGRITY_FAILED.value,
            "reason_code": reconciliation_observation.reason_code,
            "reconciliation": reconciliation_observation.to_dict(),
        }

        receipt = FitAttemptReceipt(
            attempt_id=started.attempt_id,
            commitment_digest=started.commitment_digest,
            planned_fit_id=started.planned_fit_id,
            sequence=started.sequence,
            outcome=AttemptOutcome.INTEGRITY_FAILED,
            worker_identity=started.worker_identity,
            evidence_digest=canonical_digest(evidence),
            previous_receipt_digest=started.digest,
            launch_intent_digest=started.launch_intent_digest,
            launch_nonce=started.launch_nonce,
            process_created=started.process_created,
            launch_boundary_monotonic=started.launch_boundary_monotonic,
            physical_identity=started.physical_identity,
        )
        self.ledger.append(Gate6ReceiptKind.FIT_ATTEMPT_FINISHED, receipt)
        self._finished.add(planned_fit_id)
        self._consumed_unfinished.discard(planned_fit_id)
        self._replay_states[planned_fit_id] = FitReplayState.FINISHED
        self._reconciliations[planned_fit_id] = reconciliation_observation
        return receipt

    def get_reconciliation_observation(
        self, planned_fit_id: str
    ) -> WorkerReconciliationObservation | None:
        return self._reconciliations.get(planned_fit_id)

    def close_batch(
        self,
        *,
        commitment: ExecutionCommitment,
        monotonic_time: float | None = None,
    ) -> BatchStopRecord:
        if commitment.digest in self._batch_stops:
            raise Gate6AuthorizationError("batch is already closed")

        timing_record = self._batch_timings.get(commitment.digest)
        if timing_record is None:
            raise Gate6AuthorizationError(
                "cannot close batch: batch clock was never started"
            )

        stop_mono = (
            monotonic_time if monotonic_time is not None else self._clock()
        )
        if stop_mono < timing_record.batch_started_monotonic:
            raise Gate6AuthorizationError(
                "batch stop monotonic cannot be earlier than batch start monotonic"
            )

        unresolved_intents = [
            pid
            for pid in self._intents
            if pid not in self._aborted and pid not in self._started
        ]
        if unresolved_intents:
            raise Gate6AuthorizationError(
                f"cannot close batch with unresolved launch intent: {unresolved_intents}"
            )

        all_planned = commitment.planned_attempt_ids
        started_ids = tuple(
            pid for pid in all_planned if pid in self._started
        )
        terminal_ids = tuple(
            pid for pid in started_ids if pid in self._finished
        )
        running_ids = tuple(
            pid for pid in started_ids if pid not in self._finished
        )
        unstarted_ids = tuple(
            pid for pid in all_planned if pid not in self._started
        )

        if running_ids:
            raise Gate6AuthorizationError(
                "cannot close batch while attempts are still running"
            )

        if not unstarted_ids:
            reason = StopReason.COMPLETED_PLANNED_WORK
        else:
            is_budget_refused = (
                commitment.digest in self._budget_refused
                or (
                    stop_mono + timing_record.per_attempt_wall_seconds
                    > timing_record.usable_attempt_deadline_monotonic
                )
            )
            if not is_budget_refused:
                raise Gate6AuthorizationError(
                    "cannot close batch: unstarted attempts remain and usable batch time is not exhausted"
                )
            reason = StopReason.BUDGET_EXHAUSTED

        prev_digest = (
            self.ledger.receipts[-1].digest if self.ledger.receipts else None
        )
        record = BatchStopRecord(
            commitment_digest=commitment.digest,
            resource_execution_policy_digest=commitment.resource_execution_policy_digest,
            batch_timing_record_digest=timing_record.digest,
            stop_reason=reason,
            batch_stopped_monotonic=stop_mono,
            all_planned_attempt_ids=all_planned,
            started_planned_attempt_ids=started_ids,
            terminalized_planned_attempt_ids=terminal_ids,
            unstarted_planned_attempt_ids=unstarted_ids,
            previous_receipt_digest=prev_digest,
        )
        self.ledger.append(Gate6ReceiptKind.BATCH_STOPPED, record)
        self._batch_stops[commitment.digest] = record
        return record

    def close_batch_if_ready(
        self,
        *,
        commitment: ExecutionCommitment,
        monotonic_time: float | None = None,
    ) -> BatchStopRecord | None:
        if commitment.digest in self._batch_stops:
            raise Gate6AuthorizationError("batch is already closed")

        timing_record = self._batch_timings.get(commitment.digest)
        if timing_record is None:
            return None

        unresolved_intents = [
            pid
            for pid in self._intents
            if pid not in self._aborted and pid not in self._started
        ]
        if unresolved_intents:
            return None

        all_planned = commitment.planned_attempt_ids
        started_ids = tuple(
            pid for pid in all_planned if pid in self._started
        )
        running_ids = tuple(
            pid for pid in started_ids if pid not in self._finished
        )
        if running_ids:
            return None

        unstarted_ids = tuple(
            pid for pid in all_planned if pid not in self._started
        )
        stop_mono = (
            monotonic_time if monotonic_time is not None else self._clock()
        )
        if unstarted_ids:
            is_budget_refused = (
                commitment.digest in self._budget_refused
                or (
                    stop_mono + timing_record.per_attempt_wall_seconds
                    > timing_record.usable_attempt_deadline_monotonic
                )
            )
            if not is_budget_refused:
                return None

        return self.close_batch(
            commitment=commitment,
            monotonic_time=monotonic_time,
        )

    @classmethod
    def reconstruct(
        cls,
        ledger: Gate6ReceiptLedger,
        *,
        clock: Callable[[], float] | None = None,
        policies_by_digest: dict[str, ResourceExecutionPolicy] | None = None,
        current_boot_id: str | None = None,
    ) -> Gate6ExecutionAuthority:
        if not isinstance(ledger, Gate6ReceiptLedger):
            raise TypeError("reconstruct requires an instance of Gate6ReceiptLedger")

        policies: dict[str, ResourceExecutionPolicy] = {}
        if policies_by_digest is not None:
            for digest, policy in policies_by_digest.items():
                if policy.digest != digest:
                    raise ValueError(
                        f"policy digest mismatch in policies_by_digest: provided key {digest} != canonical {policy.digest}"
                    )
                policies[digest] = policy

        effective_boot_id = (
            current_boot_id
            if current_boot_id is not None
            else get_current_linux_boot_id()
        )

        authority = cls(ledger=ledger, clock=clock, current_boot_id=effective_boot_id)
        for digest, policy in policies.items():
            authority.register_resource_policy(policy)

        authorizations: dict[str, Any] = {}
        authorizations_by_id: dict[str, str] = {}
        commitments: dict[str, ExecutionCommitment] = {}
        commitments_by_id: dict[str, str] = {}
        batch_timings: dict[str, BatchTimingRecord] = {}
        batch_stops: dict[str, BatchStopRecord] = {}
        intents: dict[str, FitLaunchIntentRecord] = {}
        aborted: dict[str, FitLaunchAbortedRecord] = {}
        started: dict[str, FitAttemptReceipt] = {}
        finished: set[str] = set()
        budget_refused: set[str] = set()
        timing_quarantined: set[str] = set()
        batch_first_attempts: dict[str, str] = {}

        has_intents = any(
            r.kind is Gate6ReceiptKind.FIT_LAUNCH_INTENT for r in ledger.receipts
        )

        for idx, receipt in enumerate(ledger.receipts):
            if receipt.sequence != idx:
                raise ValueError(
                    f"receipt sequence mismatch: expected {idx}, got {receipt.sequence}"
                )
            raw_payload = ledger.payload_for(receipt)
            if raw_payload is None:
                raise ValueError(
                    f"missing payload for receipt sequence {idx} kind {receipt.kind}"
                )

            deserialized = _deserialize_receipt_payload(receipt.kind, raw_payload)
            if canonical_digest(deserialized) != receipt.payload_digest:
                raise ValueError(
                    f"payload digest mismatch for receipt sequence {idx} kind {receipt.kind}"
                )

            if receipt.kind is Gate6ReceiptKind.AUTHORIZATION_ACCEPTED:
                auth = deserialized
                auth_id = (
                    auth.authorization_id
                    if isinstance(auth, ScriptedHarnessAuthorization)
                    else auth.workload_authorization_id
                )
                if auth_id in authorizations_by_id:
                    if authorizations_by_id[auth_id] != auth.digest:
                        raise ValueError(
                            f"duplicate authorization identity with conflicting content: {auth_id}"
                        )
                    raise ValueError(f"duplicate authorization identity: {auth_id}")
                authorizations[auth.digest] = auth
                authorizations_by_id[auth_id] = auth.digest

            elif receipt.kind is Gate6ReceiptKind.EXECUTION_COMMITTED:
                comm = deserialized
                if comm.authorization_digest not in authorizations:
                    raise ValueError(
                        f"commitment referencing unknown authorization: {comm.authorization_digest}"
                    )
                auth = authorizations[comm.authorization_digest]
                if auth.experiment_specification_digest != comm.experiment_specification_digest:
                    raise ValueError(
                        "commitment referencing unknown specification"
                    )
                expected_attempts = (
                    auth.planned_actions if isinstance(auth, ScriptedHarnessAuthorization)
                    else tuple(f.planned_fit_id for f in auth.planned_fits)
                )
                if comm.planned_attempt_ids != expected_attempts:
                    raise ValueError("commitment planned attempts differ from accepted authorization")
                if comm.commitment_id in commitments_by_id:
                    if commitments_by_id[comm.commitment_id] != comm.digest:
                        raise ValueError(
                            f"duplicate commitment with conflicting content: {comm.commitment_id}"
                        )
                    raise ValueError(f"duplicate commitment: {comm.commitment_id}")
                commitments[comm.digest] = comm
                commitments_by_id[comm.commitment_id] = comm.digest

            elif receipt.kind is Gate6ReceiptKind.BATCH_STARTED:
                timing = deserialized
                if timing.commitment_digest not in commitments:
                    raise ValueError(
                        f"BATCH_STARTED references unknown commitment: {timing.commitment_digest}"
                    )
                comm = commitments[timing.commitment_digest]
                if timing.resource_execution_policy_digest != comm.resource_execution_policy_digest:
                    raise ValueError("changed resource-policy digest in BATCH_STARTED")
                if timing.commitment_digest in batch_timings:
                    raise ValueError("BATCH_STARTED more than once")
                if timing.commitment_digest in batch_stops:
                    raise ValueError("BATCH_STARTED after BATCH_STOPPED")
                if any(
                    st.commitment_digest == timing.commitment_digest
                    for st in started.values()
                ):
                    raise ValueError(
                        "invalid first-attempt BATCH_STARTED ordering: BATCH_STARTED after attempt started"
                    )
                if timing.schema_version == "vixana.v6.batch-timing-record/1.2":
                    if any(pid in intents for pid in comm.planned_attempt_ids):
                        raise ValueError("intake-start BATCH_STARTED followed a launch intent")
                elif has_intents:
                    matching_intents = [
                        pid for pid in comm.planned_attempt_ids if pid in intents
                    ]
                    if not matching_intents:
                        raise ValueError(
                            "invalid first-attempt BATCH_STARTED ordering: BATCH_STARTED before first intent"
                        )
                    batch_first_attempts[timing.commitment_digest] = matching_intents[-1]

                if timing.runtime_boot_id is None:
                    timing_quarantined.add(timing.commitment_digest)
                elif effective_boot_id is None or effective_boot_id != timing.runtime_boot_id:
                    timing_quarantined.add(timing.commitment_digest)

                batch_timings[timing.commitment_digest] = timing

            elif receipt.kind is Gate6ReceiptKind.FIT_LAUNCH_INTENT:
                intent = deserialized
                if intent.commitment_digest not in commitments:
                    raise ValueError(
                        f"FIT_LAUNCH_INTENT references unknown commitment: {intent.commitment_digest}"
                    )
                comm = commitments[intent.commitment_digest]
                if intent.planned_fit_id not in comm.planned_attempt_ids:
                    raise ValueError(
                        f"corrupt impossible attempt IDs: {intent.planned_fit_id} not in commitment"
                    )
                if intent.resource_execution_policy_digest != comm.resource_execution_policy_digest:
                    raise ValueError("changed resource-policy digest in FIT_LAUNCH_INTENT")
                if intent.commitment_digest in batch_stops:
                    raise ValueError(
                        "attempt start after batch stop: FIT_LAUNCH_INTENT after BATCH_STOPPED"
                    )
                if intent.planned_fit_id in started:
                    raise ValueError(
                        f"duplicate unresolved intent: {intent.planned_fit_id} already started"
                    )
                if intent.planned_fit_id in intents and intent.planned_fit_id not in aborted:
                    raise ValueError(f"duplicate unresolved intent: {intent.planned_fit_id}")
                intents[intent.planned_fit_id] = intent

            elif receipt.kind is Gate6ReceiptKind.FIT_LAUNCH_ABORTED:
                ab = deserialized
                if ab.planned_fit_id not in intents:
                    raise ValueError(
                        f"FIT_LAUNCH_ABORTED without matching intent: {ab.planned_fit_id}"
                    )
                intent = intents[ab.planned_fit_id]
                if ab.launch_intent_digest != intent.digest:
                    raise ValueError("FIT_LAUNCH_ABORTED launch_intent_digest mismatch")
                if ab.launch_nonce != intent.launch_nonce:
                    raise ValueError("FIT_LAUNCH_ABORTED launch_nonce mismatch")
                if ab.planned_fit_id in started:
                    raise ValueError("ABORTED after STARTED")
                if ab.planned_fit_id in aborted:
                    raise ValueError(f"duplicate ABORTED: {ab.planned_fit_id}")
                aborted[ab.planned_fit_id] = ab
                if ab.reason_code.startswith("RULE2"):
                    budget_refused.add(ab.commitment_digest)

            elif receipt.kind is Gate6ReceiptKind.FIT_ATTEMPT_STARTED:
                st = deserialized
                if st.commitment_digest not in commitments:
                    raise ValueError(
                        f"FIT_ATTEMPT_STARTED references unknown commitment: {st.commitment_digest}"
                    )
                comm = commitments[st.commitment_digest]
                if st.planned_fit_id not in comm.planned_attempt_ids:
                    raise ValueError(
                        f"corrupt impossible attempt IDs: {st.planned_fit_id} not in commitment"
                    )
                if st.planned_fit_id in aborted:
                    raise ValueError("STARTED after ABORTED")
                if st.planned_fit_id in started:
                    raise ValueError("duplicate STARTED")
                if st.commitment_digest in batch_stops:
                    raise ValueError(
                        "attempt start after batch stop: FIT_ATTEMPT_STARTED after BATCH_STOPPED"
                    )
                if st.launch_intent_digest is not None:
                    if st.planned_fit_id not in intents:
                        raise ValueError("STARTED without matching launch intent")
                    intent = intents[st.planned_fit_id]
                    if st.launch_intent_digest != intent.digest:
                        raise ValueError("STARTED launch_intent_digest does not match intent")
                    if st.launch_nonce != intent.launch_nonce:
                        raise ValueError("STARTED launch_nonce does not match intent")
                elif has_intents:
                    raise ValueError("STARTED without matching launch intent under new protocol")
                started[st.planned_fit_id] = st

            elif receipt.kind is Gate6ReceiptKind.FIT_ATTEMPT_FINISHED:
                fn = deserialized
                if fn.planned_fit_id not in started:
                    raise ValueError("FINISHED without STARTED")
                if fn.planned_fit_id in finished:
                    raise ValueError("duplicate FINISHED")
                st = started[fn.planned_fit_id]
                if fn.attempt_id != st.attempt_id:
                    raise ValueError("finish receipt identity mismatch: attempt_id")
                if fn.commitment_digest != st.commitment_digest:
                    raise ValueError("finish receipt identity mismatch: commitment_digest")
                if fn.sequence != st.sequence:
                    raise ValueError("finish receipt identity mismatch: sequence")
                if fn.worker_identity != st.worker_identity:
                    raise ValueError("finish receipt identity mismatch: worker_identity")
                if fn.launch_intent_digest != st.launch_intent_digest:
                    raise ValueError("finish receipt identity mismatch: launch_intent_digest")
                if fn.launch_nonce != st.launch_nonce:
                    raise ValueError("finish receipt identity mismatch: launch_nonce")
                if fn.previous_receipt_digest != st.digest:
                    raise ValueError("finish receipt identity mismatch: previous_receipt_digest")
                if fn.outcome is AttemptOutcome.STARTED:
                    raise ValueError("finished receipt cannot have outcome STARTED")
                finished.add(fn.planned_fit_id)

            elif receipt.kind is Gate6ReceiptKind.BATCH_STOPPED:
                st_rec = deserialized
                if st_rec.commitment_digest not in commitments:
                    raise ValueError(
                        f"BATCH_STOPPED references unknown commitment: {st_rec.commitment_digest}"
                    )
                comm = commitments[st_rec.commitment_digest]
                if st_rec.commitment_digest in batch_stops:
                    raise ValueError("BATCH_STOPPED twice")
                if st_rec.resource_execution_policy_digest != comm.resource_execution_policy_digest:
                    raise ValueError("changed resource-policy digest in BATCH_STOPPED")
                timing = batch_timings.get(st_rec.commitment_digest)
                if timing is None or st_rec.batch_timing_record_digest != timing.digest:
                    raise ValueError("BATCH_STOPPED batch_timing_record_digest mismatch")
                if st_rec.all_planned_attempt_ids != comm.planned_attempt_ids:
                    raise ValueError(
                        "batch stop lists inconsistent with planned IDs: all_planned_attempt_ids"
                    )
                exp_started = tuple(
                    pid for pid in comm.planned_attempt_ids if pid in started
                )
                if st_rec.started_planned_attempt_ids != exp_started:
                    raise ValueError(
                        "batch stop lists inconsistent with planned IDs: started_planned_attempt_ids"
                    )
                exp_terminal = tuple(
                    pid for pid in exp_started if pid in finished
                )
                if st_rec.terminalized_planned_attempt_ids != exp_terminal:
                    raise ValueError(
                        "batch stop lists inconsistent with planned IDs: terminalized_planned_attempt_ids"
                    )
                exp_unstarted = tuple(
                    pid for pid in comm.planned_attempt_ids if pid not in started
                )
                if st_rec.unstarted_planned_attempt_ids != exp_unstarted:
                    raise ValueError(
                        "batch stop lists inconsistent with planned IDs: unstarted_planned_attempt_ids"
                    )
                batch_stops[st_rec.commitment_digest] = st_rec

        # Derive planned fit replay states
        replay_states: dict[str, FitReplayState] = {}
        ambiguous_quarantine: set[str] = set()
        consumed_unfinished: set[str] = set()

        for comm_digest, comm in commitments.items():
            timing = batch_timings.get(comm_digest)
            for idx, pid in enumerate(comm.planned_attempt_ids):
                if pid in finished:
                    replay_states[pid] = FitReplayState.FINISHED
                elif pid in started:
                    replay_states[pid] = FitReplayState.CONSUMED_UNFINISHED
                    consumed_unfinished.add(pid)
                elif pid in aborted:
                    replay_states[pid] = FitReplayState.ABORTED_UNCONSUMED
                elif pid in intents:
                    first_pid = batch_first_attempts.get(comm_digest)
                    if (pid == first_pid and timing is not None
                            and not any(st.commitment_digest == comm_digest for st in started.values())):
                        replay_states[pid] = FitReplayState.CONSUMED_UNFINISHED
                        consumed_unfinished.add(pid)
                    else:
                        replay_states[pid] = FitReplayState.AMBIGUOUS_LAUNCH_QUARANTINE
                        ambiguous_quarantine.add(pid)
                else:
                    replay_states[pid] = FitReplayState.UNSTARTED

        authority._authorizations = authorizations
        authority._commitments = commitments
        authority._batch_timings = batch_timings
        authority._batch_stops = batch_stops
        authority._intents = intents
        authority._aborted = aborted
        authority._started = started
        authority._finished = finished
        authority._budget_refused = budget_refused
        authority._timing_quarantined = timing_quarantined
        authority._replay_states = replay_states
        authority._ambiguous_quarantine = ambiguous_quarantine
        authority._consumed_unfinished = consumed_unfinished
        authority._batch_first_attempts = batch_first_attempts
        authority._reconstructed = True

        return authority

    @classmethod
    def from_ledger(
        cls,
        ledger: Gate6ReceiptLedger,
        *,
        clock: Callable[[], float] | None = None,
        policies_by_digest: dict[str, ResourceExecutionPolicy] | None = None,
        current_boot_id: str | None = None,
    ) -> Gate6ExecutionAuthority:
        return cls.reconstruct(
            ledger,
            clock=clock,
            policies_by_digest=policies_by_digest,
            current_boot_id=current_boot_id,
        )
