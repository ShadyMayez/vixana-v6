"""Import-safe metric admission semantics shared by contracts and scoring.

This module deliberately imports neither numerical packages nor execution code.
"""

from __future__ import annotations

METRIC_VERSION = "vixana.v6.metric/2.0"
LEGACY_METRIC_VERSION = "vixana.v6.metric/1.0"
TIE_POLICY_HISTORICAL_DESCENDING = "vixana.v6.tie-policy/historical-controller-descending"
TIE_POLICY_LEXICAL_ASCENDING = "vixana.v6.tie-policy/lexical-digest-ascending"

DIRECTIONS = {
    "accuracy": "MAXIMIZE", "balanced_accuracy": "MAXIMIZE",
    "roc_auc": "MAXIMIZE", "log_loss": "MINIMIZE",
    "mae": "MINIMIZE", "rmse": "MINIMIZE", "r2": "MAXIMIZE",
}
ALLOWED_TASK_METRICS = {
    "BINARY": frozenset(("accuracy", "balanced_accuracy", "roc_auc", "log_loss")),
    "MULTICLASS": frozenset(("accuracy", "balanced_accuracy", "log_loss")),
    "REGRESSION": frozenset(("mae", "rmse", "r2")),
}


def expected_tie_policy_for_metric_version(version: str) -> str:
    if version == LEGACY_METRIC_VERSION:
        return TIE_POLICY_HISTORICAL_DESCENDING
    if version == METRIC_VERSION:
        return TIE_POLICY_LEXICAL_ASCENDING
    raise ValueError("Unknown metric contract version: " + str(version))


def validate_task_metric(task: str, metric_name: str, direction: str | None = None) -> None:
    """Reject unsupported names, task mismatch and incorrect metric direction."""
    if not isinstance(task, str) or task not in ALLOWED_TASK_METRICS:
        raise ValueError("Unsupported task type")
    if not isinstance(metric_name, str) or metric_name not in DIRECTIONS:
        raise ValueError("Unsupported metric")
    if metric_name not in ALLOWED_TASK_METRICS[task]:
        raise ValueError("Metric/task mismatch")
    if direction is not None and (not isinstance(direction, str) or direction != DIRECTIONS[metric_name]):
        raise ValueError("Metric direction mismatch")
