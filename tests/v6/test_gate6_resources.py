"""Focused positive and negative unit tests for Gate 6 resource policies and observations."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from backend.automl.v6.gate6_resources import (
    AppliedThreadControl,
    MemoryEnforcementMode,
    MemoryMeasurementScope,
    ResourceExecutionPolicy,
    ResourceObservation,
)


# ---------------------------------------------------------------------------
# Test Helpers
# ---------------------------------------------------------------------------

def _valid_policy(
    *,
    cpu_threads: int = 2,
    per_attempt_wall_seconds: float = 10.0,
    batch_wall_seconds: float = 60.0,
    cancellation_grace_seconds: float = 2.0,
    memory_threshold_bytes: int = 1024 * 1024 * 1024,
    memory_mode: MemoryEnforcementMode = MemoryEnforcementMode.MEASURE_ONLY,
    required_memory_scope: MemoryMeasurementScope = MemoryMeasurementScope.WORKER_PROCESS,
    max_artifact_bytes: int = 50 * 1024 * 1024,
    max_cache_bytes: int = 100 * 1024 * 1024,
    finalization_reserve_seconds: float = 5.0,
    thread_environment: tuple[tuple[str, str], ...] = (
        ("OMP_NUM_THREADS", "2"),
        ("OPENBLAS_NUM_THREADS", "2"),
    ),
) -> ResourceExecutionPolicy:
    return ResourceExecutionPolicy(
        cpu_threads=cpu_threads,
        per_attempt_wall_seconds=per_attempt_wall_seconds,
        batch_wall_seconds=batch_wall_seconds,
        cancellation_grace_seconds=cancellation_grace_seconds,
        memory_threshold_bytes=memory_threshold_bytes,
        memory_mode=memory_mode,
        required_memory_scope=required_memory_scope,
        max_artifact_bytes=max_artifact_bytes,
        max_cache_bytes=max_cache_bytes,
        finalization_reserve_seconds=finalization_reserve_seconds,
        thread_environment=thread_environment,
    )


def _valid_observation(
    *,
    worker_identity: str = "gate6_worker_01",
    wall_seconds: float = 1.25,
    cpu_seconds: float | None = 2.10,
    peak_rss_bytes: int | None = 150 * 1024 * 1024,
    memory_scope: MemoryMeasurementScope = MemoryMeasurementScope.WORKER_PROCESS,
    configured_threads: int = 2,
    observed_max_threads: int | None = 2,
    prediction_latency_seconds: float | None = 0.005,
    artifact_bytes: int | None = 1024,
    cache_bytes: int | None = 2048,
    measurement_method: str = "RUSAGE_SELF",
    complete: bool = True,
) -> ResourceObservation:
    return ResourceObservation(
        worker_identity=worker_identity,
        wall_seconds=wall_seconds,
        cpu_seconds=cpu_seconds,
        peak_rss_bytes=peak_rss_bytes,
        memory_scope=memory_scope,
        configured_threads=configured_threads,
        observed_max_threads=observed_max_threads,
        prediction_latency_seconds=prediction_latency_seconds,
        artifact_bytes=artifact_bytes,
        cache_bytes=cache_bytes,
        measurement_method=measurement_method,
        complete=complete,
    )


def test_process_count_limit_requires_versioned_positive_bound() -> None:
    legacy = _valid_policy()
    legacy_digest = legacy.digest
    with pytest.raises(ValueError, match="legacy resource policy"):
        replace(legacy, pids_max=6)
    with pytest.raises(ValueError, match="pids.max"):
        replace(legacy, pids_max=0)
    with pytest.raises(ValueError, match="pids.max"):
        replace(legacy, pids_max=True)
    policy = replace(
        legacy, max_input_materialization_bytes=1024,
        max_control_bundle_bytes=32 * 1024 * 1024,
        pids_max=6, policy_version="3.0.0",
        schema_version="vixana.v6.resource-execution-policy/3.0",
    )
    assert policy.digest != legacy_digest
    assert replace(policy, pids_max=7).digest != policy.digest
    with pytest.raises(ValueError, match="process-count"):
        replace(policy, pids_max=None)


# ---------------------------------------------------------------------------
# D. Memory Enforcement Modes
# ---------------------------------------------------------------------------

def test_memory_enforcement_modes_are_distinct_and_correct() -> None:
    """Verifies that memory enforcement mode enum variants are distinct typed strings."""
    assert MemoryEnforcementMode.MEASURE_ONLY.value == "MEASURE_ONLY"
    assert MemoryEnforcementMode.BEST_EFFORT_LIMIT.value == "BEST_EFFORT_LIMIT"
    assert MemoryEnforcementMode.OS_ENFORCED.value == "OS_ENFORCED"

    modes = {
        MemoryEnforcementMode.MEASURE_ONLY,
        MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        MemoryEnforcementMode.OS_ENFORCED,
    }
    assert len(modes) == 3


# ---------------------------------------------------------------------------
# E. Memory Measurement Scopes
# ---------------------------------------------------------------------------

def test_memory_measurement_scopes_are_distinct_and_correct() -> None:
    """Verifies that measurement scopes are distinct typed values."""
    assert MemoryMeasurementScope.WORKER_PROCESS.value == "WORKER_PROCESS"
    assert MemoryMeasurementScope.PROCESS_TREE.value == "PROCESS_TREE"
    assert MemoryMeasurementScope.UNAVAILABLE.value == "UNAVAILABLE"

    scopes = {
        MemoryMeasurementScope.WORKER_PROCESS,
        MemoryMeasurementScope.PROCESS_TREE,
        MemoryMeasurementScope.UNAVAILABLE,
    }
    assert len(scopes) == 3


# ---------------------------------------------------------------------------
# B. ResourceExecutionPolicy Contract & Immutability
# ---------------------------------------------------------------------------

def test_resource_execution_policy_creation_and_canonical_digest() -> None:
    """Verifies valid policy construction, canonical hashing, and immutability."""
    policy = _valid_policy()

    # Immutability
    with pytest.raises(FrozenInstanceError):
        policy.cpu_threads = 4  # type: ignore[misc]

    # Digest sensitivity
    digest_base = policy.digest
    assert isinstance(digest_base, str)
    assert len(digest_base) == 64

    # Identical parameters produce identical digest
    assert _valid_policy().digest == digest_base

    # Altering parameters alters digest
    policy_threads = _valid_policy(cpu_threads=4)
    assert policy_threads.digest != digest_base

    policy_wall = _valid_policy(per_attempt_wall_seconds=15.0)
    assert policy_wall.digest != digest_base

    policy_mem = _valid_policy(memory_threshold_bytes=2 * 1024 * 1024 * 1024)
    assert policy_mem.digest != digest_base


# ---------------------------------------------------------------------------
# O. Wall-Clock Validations
# ---------------------------------------------------------------------------

def test_resource_execution_policy_wall_clock_validations() -> None:
    """Verifies fail-closed validation on non-positive or inconsistent time budgets."""
    # Non-positive per-attempt wall time
    with pytest.raises(ValueError, match="resource time budgets must be positive"):
        _valid_policy(per_attempt_wall_seconds=0.0)

    with pytest.raises(ValueError, match="resource time budgets must be positive"):
        _valid_policy(per_attempt_wall_seconds=-1.0)

    # Non-positive batch wall time
    with pytest.raises(ValueError, match="resource time budgets must be positive"):
        _valid_policy(batch_wall_seconds=0.0)

    # Batch time smaller than per-attempt time
    with pytest.raises(ValueError, match="batch time cannot be smaller than one attempt limit"):
        _valid_policy(per_attempt_wall_seconds=30.0, batch_wall_seconds=20.0)

    # Non-positive cancellation grace
    with pytest.raises(ValueError, match="resource time budgets must be positive"):
        _valid_policy(cancellation_grace_seconds=0.0)

    # Non-positive finalization reserve
    with pytest.raises(ValueError, match="resource time budgets must be positive"):
        _valid_policy(finalization_reserve_seconds=0.0)


# ---------------------------------------------------------------------------
# F & P. Memory and Byte Budget Validations
# ---------------------------------------------------------------------------

def test_resource_execution_policy_byte_and_thread_validations() -> None:
    """Verifies fail-closed validation on non-positive threads or byte limits."""
    with pytest.raises(ValueError, match="resource policy requires positive CPU threads"):
        _valid_policy(cpu_threads=0)

    with pytest.raises(ValueError, match="resource policy requires positive CPU threads"):
        _valid_policy(cpu_threads=-2)

    with pytest.raises(ValueError, match="resource byte budgets must be positive"):
        _valid_policy(memory_threshold_bytes=0)

    with pytest.raises(ValueError, match="resource byte budgets must be positive"):
        _valid_policy(memory_threshold_bytes=-1024)

    with pytest.raises(ValueError, match="resource byte budgets must be positive"):
        _valid_policy(max_artifact_bytes=0)

    with pytest.raises(ValueError, match="resource byte budgets must be positive"):
        _valid_policy(max_cache_bytes=0)


# ---------------------------------------------------------------------------
# G & H. Thread Environment Controls
# ---------------------------------------------------------------------------

def test_resource_execution_policy_thread_environment_validations() -> None:
    """Verifies that thread environment controls must be unique, non-empty pairs."""
    # Duplicate environment variable names
    with pytest.raises(ValueError, match="thread environment controls must be named and unique"):
        _valid_policy(
            thread_environment=(
                ("OMP_NUM_THREADS", "2"),
                ("OMP_NUM_THREADS", "4"),
            )
        )

    # Blank/empty variable name
    with pytest.raises(ValueError, match="thread environment controls must be named and unique"):
        _valid_policy(thread_environment=(("", "2"),))

    with pytest.raises(ValueError, match="thread environment controls must be named and unique"):
        _valid_policy(thread_environment=(("   ", "2"),))

    # Blank/empty variable value
    with pytest.raises(ValueError, match="thread environment controls must be named and unique"):
        _valid_policy(thread_environment=(("OMP_NUM_THREADS", ""),))

    with pytest.raises(ValueError, match="thread environment controls must be named and unique"):
        _valid_policy(thread_environment=(("OMP_NUM_THREADS", "  "),))


# ---------------------------------------------------------------------------
# D & N. Memory Enforcement & Capability Validation
# ---------------------------------------------------------------------------

def test_resource_execution_policy_os_enforced_requires_process_tree() -> None:
    """Verifies OS_ENFORCED mode strictly requires PROCESS_TREE scope."""
    # Invalid: OS_ENFORCED with WORKER_PROCESS
    with pytest.raises(ValueError, match="OS enforcement must cover the worker process tree"):
        _valid_policy(
            memory_mode=MemoryEnforcementMode.OS_ENFORCED,
            required_memory_scope=MemoryMeasurementScope.WORKER_PROCESS,
        )

    # Invalid: OS_ENFORCED with UNAVAILABLE
    with pytest.raises(ValueError, match="OS enforcement must cover the worker process tree"):
        _valid_policy(
            memory_mode=MemoryEnforcementMode.OS_ENFORCED,
            required_memory_scope=MemoryMeasurementScope.UNAVAILABLE,
        )

    # Valid: OS_ENFORCED with PROCESS_TREE
    policy = _valid_policy(
        memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
    )
    assert policy.memory_mode is MemoryEnforcementMode.OS_ENFORCED


def test_resource_execution_policy_capability_requirements() -> None:
    """Verifies require_capabilities fails closed on missing capabilities."""
    policy_worker = _valid_policy(required_memory_scope=MemoryMeasurementScope.WORKER_PROCESS)
    # Case 1: WORKER_PROCESS requires worker_measurement
    with pytest.raises(RuntimeError, match="worker memory measurement is unavailable"):
        policy_worker.require_capabilities(
            worker_measurement=False,
            process_tree_measurement=True,
            best_effort_termination=True,
            os_enforcement=True,
        )

    # Case 2: PROCESS_TREE requires process_tree_measurement
    policy_tree = _valid_policy(required_memory_scope=MemoryMeasurementScope.PROCESS_TREE)
    with pytest.raises(RuntimeError, match="process-tree memory measurement is unavailable"):
        policy_tree.require_capabilities(
            worker_measurement=True,
            process_tree_measurement=False,
            best_effort_termination=True,
            os_enforcement=True,
        )

    # Case 3: BEST_EFFORT_LIMIT requires best_effort_termination
    policy_best_effort = _valid_policy(
        memory_mode=MemoryEnforcementMode.BEST_EFFORT_LIMIT,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
    )
    with pytest.raises(RuntimeError, match="best-effort memory termination is unavailable"):
        policy_best_effort.require_capabilities(
            worker_measurement=True,
            process_tree_measurement=True,
            best_effort_termination=False,
            os_enforcement=True,
        )

    # Case 4: OS_ENFORCED requires os_enforcement
    policy_os = _valid_policy(
        memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
    )
    with pytest.raises(RuntimeError, match="OS memory enforcement is unavailable"):
        policy_os.require_capabilities(
            worker_measurement=True,
            process_tree_measurement=True,
            best_effort_termination=True,
            os_enforcement=False,
        )

    # Case 5: All required capabilities present passes
    policy_os.require_capabilities(
        worker_measurement=True,
        process_tree_measurement=True,
        best_effort_termination=True,
        os_enforcement=True,
    )


# ---------------------------------------------------------------------------
# G & M. Applied Thread Controls Contract
# ---------------------------------------------------------------------------

def test_applied_thread_control_contract_positive_and_negative() -> None:
    """Verifies AppliedThreadControl invariants and validation."""
    # Positive: environment controls
    ctl_env = AppliedThreadControl(
        requested_threads=2,
        environment_controls=(("OMP_NUM_THREADS", "2"),),
        estimator_controls=(),
        backend_identity="xgboost_cpu",
        mechanism_verified=True,
    )
    assert ctl_env.requested_threads == 2
    assert ctl_env.mechanism_verified is True

    # Positive: estimator controls
    ctl_est = AppliedThreadControl(
        requested_threads=4,
        environment_controls=(),
        estimator_controls=(("n_jobs", "4"),),
        backend_identity="sklearn_rf",
        mechanism_verified=True,
    )
    assert ctl_est.requested_threads == 4

    # Negative: non-positive requested threads
    with pytest.raises(ValueError, match="requested thread count must be positive"):
        AppliedThreadControl(
            requested_threads=0,
            environment_controls=(("OMP_NUM_THREADS", "1"),),
            estimator_controls=(),
            backend_identity="xgboost_cpu",
            mechanism_verified=False,
        )

    # Negative: blank backend identity
    with pytest.raises(ValueError, match="backend_identity is required"):
        AppliedThreadControl(
            requested_threads=2,
            environment_controls=(("OMP_NUM_THREADS", "2"),),
            estimator_controls=(),
            backend_identity="   ",
            mechanism_verified=False,
        )

    # Negative: no controls specified
    with pytest.raises(ValueError, match="thread control requires an applied mechanism"):
        AppliedThreadControl(
            requested_threads=2,
            environment_controls=(),
            estimator_controls=(),
            backend_identity="sklearn_rf",
            mechanism_verified=False,
        )


def test_requested_versus_applied_thread_controls_separate_representation() -> None:
    """Proves requested and applied thread controls can differ honestly."""
    # Requested 8 threads, but environment clamped to 2
    ctl = AppliedThreadControl(
        requested_threads=8,
        environment_controls=(("OMP_NUM_THREADS", "2"),),
        estimator_controls=(("thread_limit", "2"),),
        backend_identity="restricted_backend",
        mechanism_verified=True,
    )
    assert ctl.requested_threads == 8
    assert ctl.environment_controls[0][1] == "2"
    assert ctl.requested_threads != int(ctl.environment_controls[0][1])


# ---------------------------------------------------------------------------
# I. ResourceObservation Contract & Immutability
# ---------------------------------------------------------------------------

def test_resource_observation_positive_and_digest() -> None:
    """Verifies truthful observation creation, canonical digest, and immutability."""
    obs = _valid_observation()

    # Immutability
    with pytest.raises(FrozenInstanceError):
        obs.wall_seconds = 2.0  # type: ignore[misc]

    digest = obs.digest
    assert isinstance(digest, str)
    assert len(digest) == 64

    # Identical parameters yield identical digest
    assert _valid_observation().digest == digest

    # Changing any observation value changes the digest
    assert _valid_observation(wall_seconds=1.5).digest != digest
    assert _valid_observation(peak_rss_bytes=200 * 1024 * 1024).digest != digest
    assert _valid_observation(complete=False).digest != digest


# ---------------------------------------------------------------------------
# J & K. Unavailable vs Zero Observations
# ---------------------------------------------------------------------------

def test_resource_observation_unavailable_measurements_use_none() -> None:
    """Verifies that missing measurements are represented as None and never coerced to 0 or 0.0."""
    obs = _valid_observation(
        cpu_seconds=None,
        observed_max_threads=None,
        prediction_latency_seconds=None,
        artifact_bytes=None,
        cache_bytes=None,
        memory_scope=MemoryMeasurementScope.UNAVAILABLE,
        peak_rss_bytes=None,
    )

    assert obs.cpu_seconds is None
    assert obs.observed_max_threads is None
    assert obs.prediction_latency_seconds is None
    assert obs.artifact_bytes is None
    assert obs.cache_bytes is None
    assert obs.peak_rss_bytes is None
    assert obs.memory_scope is MemoryMeasurementScope.UNAVAILABLE


def test_resource_observation_zero_is_distinguishable_from_unavailable() -> None:
    """Verifies that valid zero measurements remain distinguishable from None (unavailable)."""
    obs_zero = _valid_observation(
        cpu_seconds=0.0,
        prediction_latency_seconds=0.0,
        artifact_bytes=0,
        cache_bytes=0,
        wall_seconds=0.0,
    )
    obs_none = _valid_observation(
        cpu_seconds=None,
        prediction_latency_seconds=None,
        artifact_bytes=None,
        cache_bytes=None,
        wall_seconds=0.0,
    )

    assert obs_zero.cpu_seconds == 0.0
    assert obs_zero.cpu_seconds is not None
    assert obs_zero.artifact_bytes == 0
    assert obs_zero.artifact_bytes is not None
    assert obs_zero.cache_bytes == 0
    assert obs_zero.cache_bytes is not None

    assert obs_none.cpu_seconds is None
    assert obs_none.artifact_bytes is None
    assert obs_none.cache_bytes is None

    assert obs_zero.digest != obs_none.digest


# ---------------------------------------------------------------------------
# L. Observation Consistency Validation Negatives
# ---------------------------------------------------------------------------

def test_resource_observation_memory_scope_consistency_negatives() -> None:
    """Verifies fail-closed consistency between memory_scope and peak_rss_bytes."""
    # UNAVAILABLE scope with peak_rss_bytes provided fails closed
    with pytest.raises(ValueError, match="unavailable memory scope cannot carry peak RSS"):
        _valid_observation(
            memory_scope=MemoryMeasurementScope.UNAVAILABLE,
            peak_rss_bytes=1024 * 1024,
        )

    # WORKER_PROCESS scope without peak_rss_bytes fails closed
    with pytest.raises(ValueError, match="available memory scope requires peak RSS"):
        _valid_observation(
            memory_scope=MemoryMeasurementScope.WORKER_PROCESS,
            peak_rss_bytes=None,
        )

    # PROCESS_TREE scope without peak_rss_bytes fails closed
    with pytest.raises(ValueError, match="available memory scope requires peak RSS"):
        _valid_observation(
            memory_scope=MemoryMeasurementScope.PROCESS_TREE,
            peak_rss_bytes=None,
        )


def test_resource_observation_range_and_identity_negatives() -> None:
    """Verifies fail-closed validation on negative numbers or blank identities."""
    # Negative wall time
    with pytest.raises(ValueError, match="resource observation values are invalid"):
        _valid_observation(wall_seconds=-0.1)

    # Non-positive configured threads
    with pytest.raises(ValueError, match="resource observation values are invalid"):
        _valid_observation(configured_threads=0)

    # Negative optional values
    with pytest.raises(ValueError, match="resource observations cannot be negative"):
        _valid_observation(cpu_seconds=-1.0)

    with pytest.raises(ValueError, match="resource observations cannot be negative"):
        _valid_observation(peak_rss_bytes=-1024)

    with pytest.raises(ValueError, match="resource observations cannot be negative"):
        _valid_observation(observed_max_threads=-1)

    with pytest.raises(ValueError, match="resource observations cannot be negative"):
        _valid_observation(prediction_latency_seconds=-0.01)

    with pytest.raises(ValueError, match="resource observations cannot be negative"):
        _valid_observation(artifact_bytes=-5)

    with pytest.raises(ValueError, match="resource observations cannot be negative"):
        _valid_observation(cache_bytes=-10)

    # Blank identity fields
    with pytest.raises(ValueError, match="worker_identity is required"):
        _valid_observation(worker_identity="   ")

    with pytest.raises(ValueError, match="measurement_method is required"):
        _valid_observation(measurement_method="")


# ---------------------------------------------------------------------------
# Strict Batch Budget & Finalization Reserve Validations (G6-S7C2A)
# ---------------------------------------------------------------------------

def test_resource_execution_policy_finalization_reserve_strict_validation() -> None:
    """Verifies that finalization reserve must be strictly smaller than batch time and allow >= 1 attempt."""
    # 1. Valid ordinary policy: reserve leaves multiple attempt windows (60 - 5 = 55 >= 10)
    p_valid = _valid_policy(
        per_attempt_wall_seconds=10.0,
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=5.0,
    )
    assert p_valid.finalization_reserve_seconds == 5.0
    assert p_valid.batch_wall_seconds - p_valid.finalization_reserve_seconds >= p_valid.per_attempt_wall_seconds

    # 2. Exact valid boundary: batch - reserve == per_attempt (20.0 - 5.0 == 15.0)
    p_boundary = _valid_policy(
        per_attempt_wall_seconds=15.0,
        batch_wall_seconds=20.0,
        finalization_reserve_seconds=5.0,
    )
    assert p_boundary.batch_wall_seconds - p_boundary.finalization_reserve_seconds == p_boundary.per_attempt_wall_seconds

    # 3. Reject: reserve == batch
    with pytest.raises(ValueError, match="finalization reserve must be strictly smaller than batch time"):
        _valid_policy(
            per_attempt_wall_seconds=5.0,
            batch_wall_seconds=20.0,
            finalization_reserve_seconds=20.0,
        )

    # 4. Reject: reserve > batch
    with pytest.raises(ValueError, match="finalization reserve must be strictly smaller than batch time"):
        _valid_policy(
            per_attempt_wall_seconds=5.0,
            batch_wall_seconds=20.0,
            finalization_reserve_seconds=25.0,
        )

    # 5. Reject: batch - reserve < per_attempt (usable window cannot fit one attempt)
    with pytest.raises(
        ValueError,
        match="usable batch time after finalization reserve must be at least one attempt limit",
    ):
        _valid_policy(
            per_attempt_wall_seconds=15.0,
            batch_wall_seconds=20.0,
            finalization_reserve_seconds=6.0,  # 20.0 - 6.0 = 14.0 < 15.0
        )


def test_resource_execution_policy_budget_identity_sensitivity() -> None:
    """Verifies that finalization reserve, batch wall time, and per-attempt time each deterministically alter policy digest."""
    base = _valid_policy(
        per_attempt_wall_seconds=10.0,
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=5.0,
    )
    diff_reserve = _valid_policy(
        per_attempt_wall_seconds=10.0,
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=6.0,
    )
    diff_batch = _valid_policy(
        per_attempt_wall_seconds=10.0,
        batch_wall_seconds=70.0,
        finalization_reserve_seconds=5.0,
    )
    diff_per_attempt = _valid_policy(
        per_attempt_wall_seconds=12.0,
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=5.0,
    )
    identical = _valid_policy(
        per_attempt_wall_seconds=10.0,
        batch_wall_seconds=60.0,
        finalization_reserve_seconds=5.0,
    )

    # Deterministic equality
    assert base.digest == identical.digest
    assert len(base.digest) == 64

    # Distinct digests on parameter changes
    assert base.digest != diff_reserve.digest
    assert base.digest != diff_batch.digest
    assert base.digest != diff_per_attempt.digest
    assert diff_reserve.digest != diff_batch.digest

