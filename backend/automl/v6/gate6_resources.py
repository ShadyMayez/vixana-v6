"""Truthful resource policy and observations for isolated Gate 6 workers.

Version 2 binds sealed Arrow input separately. The historical max_cache_bytes
field remains the shared ceiling for nonmodel workspace residuals, including
worker scratch and prediction output; it excludes sealed input and model bytes.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum

from .canonical import canonical_digest
from .gate6_types import require_identity


class MemoryEnforcementMode(str, Enum):
    MEASURE_ONLY = "MEASURE_ONLY"
    BEST_EFFORT_LIMIT = "BEST_EFFORT_LIMIT"
    OS_ENFORCED = "OS_ENFORCED"


class MemoryMeasurementScope(str, Enum):
    WORKER_PROCESS = "WORKER_PROCESS"
    PROCESS_TREE = "PROCESS_TREE"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True, slots=True)
class ResourceExecutionPolicy:
    cpu_threads: int
    per_attempt_wall_seconds: float
    batch_wall_seconds: float
    cancellation_grace_seconds: float
    memory_threshold_bytes: int
    memory_mode: MemoryEnforcementMode
    required_memory_scope: MemoryMeasurementScope
    max_artifact_bytes: int
    max_cache_bytes: int
    finalization_reserve_seconds: float
    thread_environment: tuple[tuple[str, str], ...]
    max_input_materialization_bytes: int | None = None
    max_control_bundle_bytes: int | None = None
    pids_max: int | None = None
    policy_version: str = "1.0.0"
    schema_version: str = "vixana.v6.resource-execution-policy/1.0"

    def __post_init__(self) -> None:
        if self.cpu_threads <= 0:
            raise ValueError("resource policy requires positive CPU threads")
        if min(
            self.per_attempt_wall_seconds,
            self.batch_wall_seconds,
            self.cancellation_grace_seconds,
            self.finalization_reserve_seconds,
        ) <= 0:
            raise ValueError("resource time budgets must be positive")
        if self.batch_wall_seconds < self.per_attempt_wall_seconds:
            raise ValueError("batch time cannot be smaller than one attempt limit")
        if self.finalization_reserve_seconds >= self.batch_wall_seconds:
            raise ValueError("finalization reserve must be strictly smaller than batch time")
        if (
            self.batch_wall_seconds - self.finalization_reserve_seconds
            < self.per_attempt_wall_seconds
        ):
            raise ValueError(
                "usable batch time after finalization reserve must be at least one attempt limit"
            )
        if min(
            self.memory_threshold_bytes,
            self.max_artifact_bytes,
            self.max_cache_bytes,
        ) <= 0:
            raise ValueError("resource byte budgets must be positive")
        if (self.max_input_materialization_bytes is not None
                and (type(self.max_input_materialization_bytes) is not int
                     or not 0 < self.max_input_materialization_bytes <= 2**63 - 1)):
            raise ValueError("input materialization ceiling must be a positive signed 64-bit integer")
        if self.max_control_bundle_bytes is not None and self.max_control_bundle_bytes != 32 * 1024 * 1024:
            raise ValueError("control bundle ceiling must match the worker structured input limit")
        if self.pids_max is not None and (type(self.pids_max) is not int or not 1 <= self.pids_max <= 2**31 - 1):
            raise ValueError("pids.max must be a positive bounded integer")
        if self.schema_version == "vixana.v6.resource-execution-policy/1.0":
            if (self.policy_version != "1.0.0"
                    or self.max_input_materialization_bytes is not None
                    or self.max_control_bundle_bytes is not None
                    or self.pids_max is not None):
                raise ValueError("legacy resource policy cannot bind input materialization")
        elif self.schema_version == "vixana.v6.resource-execution-policy/2.0":
            if (self.policy_version != "2.0.0"
                    or self.max_input_materialization_bytes is None
                    or self.max_control_bundle_bytes is None
                    or self.pids_max is not None):
                raise ValueError("versioned input materialization ceiling required")
        elif self.schema_version == "vixana.v6.resource-execution-policy/3.0":
            if (self.policy_version != "3.0.0"
                    or self.max_input_materialization_bytes is None
                    or self.max_control_bundle_bytes is None
                    or self.pids_max is None):
                raise ValueError("versioned process-count and input ceilings required")
        else:
            raise ValueError("unknown resource policy schema")
        names = [name for name, _value in self.thread_environment]
        if len(names) != len(set(names)) or any(
            not name.strip() or not value.strip()
            for name, value in self.thread_environment
        ):
            raise ValueError("thread environment controls must be named and unique")
        if self.memory_mode is MemoryEnforcementMode.OS_ENFORCED:
            if self.required_memory_scope is not MemoryMeasurementScope.PROCESS_TREE:
                raise ValueError("OS enforcement must cover the worker process tree")

    @classmethod
    def default_policy(cls) -> ResourceExecutionPolicy:
        return cls(
            cpu_threads=4,
            per_attempt_wall_seconds=600.0,
            batch_wall_seconds=18000.0,
            cancellation_grace_seconds=5.0,
            memory_threshold_bytes=8 * 1024 * 1024 * 1024,
            memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
            required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
            max_artifact_bytes=100 * 1024 * 1024,
            max_cache_bytes=500 * 1024 * 1024,
            finalization_reserve_seconds=60.0,
            thread_environment=(
                ("OMP_NUM_THREADS", "1"),
                ("MKL_NUM_THREADS", "1"),
                ("OPENBLAS_NUM_THREADS", "1"),
                ("VECLIB_MAXIMUM_THREADS", "1"),
                ("NUMEXPR_NUM_THREADS", "1"),
            ),
        )

    @property
    def digest(self) -> str:
        payload = asdict(self)
        if self.schema_version != "vixana.v6.resource-execution-policy/3.0":
            payload.pop("pids_max")
        if self.schema_version == "vixana.v6.resource-execution-policy/1.0":
            payload.pop("max_input_materialization_bytes")
            payload.pop("max_control_bundle_bytes")
        return canonical_digest(payload)

    def require_capabilities(
        self,
        *,
        worker_measurement: bool,
        process_tree_measurement: bool,
        best_effort_termination: bool,
        os_enforcement: bool,
    ) -> None:
        if self.required_memory_scope is MemoryMeasurementScope.WORKER_PROCESS:
            if not worker_measurement:
                raise RuntimeError("worker memory measurement is unavailable")
        elif self.required_memory_scope is MemoryMeasurementScope.PROCESS_TREE:
            if not process_tree_measurement:
                raise RuntimeError("process-tree memory measurement is unavailable")
        if (
            self.memory_mode is MemoryEnforcementMode.BEST_EFFORT_LIMIT
            and not best_effort_termination
        ):
            raise RuntimeError("best-effort memory termination is unavailable")
        if self.memory_mode is MemoryEnforcementMode.OS_ENFORCED and not os_enforcement:
            raise RuntimeError("OS memory enforcement is unavailable")


@dataclass(frozen=True, slots=True)
class AppliedThreadControl:
    requested_threads: int
    environment_controls: tuple[tuple[str, str], ...]
    estimator_controls: tuple[tuple[str, str], ...]
    backend_identity: str
    mechanism_verified: bool

    def __post_init__(self) -> None:
        if self.requested_threads <= 0:
            raise ValueError("requested thread count must be positive")
        require_identity(self.backend_identity, "backend_identity")
        if not self.environment_controls and not self.estimator_controls:
            raise ValueError("thread control requires an applied mechanism")


@dataclass(frozen=True, slots=True)
class ResourceObservation:
    worker_identity: str
    wall_seconds: float
    cpu_seconds: float | None
    peak_rss_bytes: int | None
    memory_scope: MemoryMeasurementScope
    configured_threads: int
    observed_max_threads: int | None
    prediction_latency_seconds: float | None
    artifact_bytes: int | None
    cache_bytes: int | None
    measurement_method: str
    complete: bool
    schema_version: str = "vixana.v6.resource-observation/1.0"

    def __post_init__(self) -> None:
        require_identity(self.worker_identity, "worker_identity")
        require_identity(self.measurement_method, "measurement_method")
        if self.wall_seconds < 0 or self.configured_threads <= 0:
            raise ValueError("resource observation values are invalid")
        for value in (
            self.cpu_seconds,
            self.peak_rss_bytes,
            self.observed_max_threads,
            self.prediction_latency_seconds,
            self.artifact_bytes,
            self.cache_bytes,
        ):
            if value is not None and value < 0:
                raise ValueError("resource observations cannot be negative")
        if self.memory_scope is MemoryMeasurementScope.UNAVAILABLE:
            if self.peak_rss_bytes is not None:
                raise ValueError("unavailable memory scope cannot carry peak RSS")
        elif self.peak_rss_bytes is None:
            raise ValueError("available memory scope requires peak RSS")

    @property
    def digest(self) -> str:
        return canonical_digest(self)
