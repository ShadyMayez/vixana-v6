"""Side-effect-free admission checks for the deterministic coordinator."""

from __future__ import annotations

from typing import Any

from .contracts import MetricDirection, TaskType
from .metric_registry import validate_task_metric
from .policies import SplitPolicy, coordinator_split_strategy


_LEGACY_SPLIT_NAMES = {
    "IID": "IID",
    "GROUPED": "GROUPED", "GroupKFold": "GROUPED",
    "TEMPORAL": "TEMPORAL", "TimeSeriesSplit": "TEMPORAL",
}


def _matching_custody_column(request: Any, column: str, supplied: Any) -> bool:
    """Require the declared grouping/order to be the committed record column."""
    try:
        values = request.dataset_records[column]
        return (len(values) == len(request.row_ids) == len(supplied)
                and all(value is not None for value in supplied)
                and tuple(values) == tuple(supplied))
    except (KeyError, TypeError, ValueError):
        return False


def _matching_legacy_custody_column(request: Any, supplied: Any) -> bool:
    """Legacy aliases need a committed non-target column even without a name."""
    try:
        return any(
            name != request.target_column
            and _matching_custody_column(request, name, supplied)
            for name in request.dataset_records
        )
    except (AttributeError, TypeError):
        return False


def validate_coordinator_admission(request: Any, config: Any) -> str:
    """Return qualified fold vocabulary before profiling, ledger or scheduling."""
    if not isinstance(request.task_type, TaskType):
        raise ValueError("task_type must be TaskType")
    if not isinstance(request.metric_direction, MetricDirection):
        raise ValueError("metric_direction must be MetricDirection")
    validate_task_metric(request.task_type.value, request.metric_name,
                         request.metric_direction.value)

    policy = request.split_policy
    if isinstance(policy, SplitPolicy):
        normalized = coordinator_split_strategy(policy.strategy)
    elif isinstance(policy, str) and type(policy) is str and policy in _LEGACY_SPLIT_NAMES:
        normalized = _LEGACY_SPLIT_NAMES[policy]
    else:
        raise ValueError("unsupported or untyped coordinator split policy")

    if normalized == "GROUPED":
        if request.groups is None or request.temporal_order is not None:
            raise ValueError("grouped execution requires groups only")
        if isinstance(policy, SplitPolicy) and not _matching_custody_column(
                request, policy.group_column, request.groups):
            raise ValueError("group policy column and row custody mismatch")
        if len(request.groups) != len(request.row_ids) or any(g is None for g in request.groups):
            raise ValueError("group metadata and row custody mismatch")
        if not isinstance(policy, SplitPolicy) and not _matching_legacy_custody_column(
                request, request.groups):
            raise ValueError("legacy group metadata lacks a committed source column")
    elif normalized == "TEMPORAL":
        if request.temporal_order is None or request.groups is not None:
            raise ValueError("temporal execution requires order only")
        if isinstance(policy, SplitPolicy) and not _matching_custody_column(
                request, policy.time_column, request.temporal_order):
            raise ValueError("temporal policy column and row custody mismatch")
        if (len(request.temporal_order) != len(request.row_ids)
                or any(t is None for t in request.temporal_order)):
            raise ValueError("temporal metadata and row custody mismatch")
        if not isinstance(policy, SplitPolicy) and not _matching_legacy_custody_column(
                request, request.temporal_order):
            raise ValueError("legacy temporal metadata lacks a committed source column")
    elif request.groups is not None or request.temporal_order is not None:
        raise ValueError("IID execution cannot ignore group or temporal metadata")

    if request.is_synthetic is not True:
        raise ValueError("non-synthetic coordinator execution unavailable")
    if request.authority_token is not None:
        raise ValueError("legacy request authority token is not an execution grant")
    if config.trial_execution_token is not None:
        raise ValueError("legacy single-token configuration is disabled")
    worker_material = (
        config.authority_adapter, config.trial_execution_tokens,
        config.execution_capability, getattr(config, "token_issuer", None),
        getattr(config, "supervisor_channel", None),
        getattr(config, "popen_factory", None),
    )
    if not (config.enable_worker_bridge or config.allow_real_fitting) and any(
            item is not None for item in worker_material):
        raise ValueError("worker credentials supplied without an authorized worker path")
    if config.enable_worker_bridge or config.allow_real_fitting:
        if config.authority_adapter is None or not config.trial_execution_tokens:
            raise ValueError("worker path requires explicit adapter and fold tokens")
        # An adapter is only a transport; a token-shaped object and the
        # ExecutionCapability self-digest are not authenticated permission.
        # Candidate/fold binding and one-use consumption are possible only
        # after a trusted authority verifies the final worker request. No
        # such pre-effect verifier is wired into this coordinator entry.
        raise ValueError("worker execution lacks authenticated pre-effect admission")
    return normalized
