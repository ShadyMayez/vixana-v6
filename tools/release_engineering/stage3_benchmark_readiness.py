"""Pure, non-executing contracts for the prospective Stage 3 benchmark ladder.

This module deliberately contains no dataset client, estimator adapter, subprocess,
or network implementation.  It records identities and validates a dry-run plan; it
cannot download data or launch a fit.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Mapping, Sequence


TASK_SCHEMA = "vixana.stage3.benchmark-task/1"
PLAN_SCHEMA = "vixana.stage3.benchmark-dry-run/1"
FAILURE_SCHEMA = "vixana.stage3.benchmark-failure/1"

ALLOWED_FAMILIES = ("binary_classification", "multiclass_classification", "regression")
ALLOWED_COMPARATORS = (
    "VIXANA_CORE",
    "VIXANA_SEMANTIC",
    "TUNED_RF",
    "AUTOGLUON",
    "FLAML",
    "H2O_AUTOML",
    "GAMA",
)
ALLOWED_FAILURE_KINDS = (
    "TIMEOUT", "MEMORY_LIMIT", "ADAPTER_ERROR", "INVALID_OUTPUT",
    "DATASET_UNAVAILABLE", "AUTHORIZATION_REFUSED",
)


class BenchmarkContractError(ValueError):
    """A benchmark registry or comparison contract is inconsistent."""


class BenchmarkExecutionRefused(PermissionError):
    """A dry-run contract was asked to authorize a live operation."""


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class ProspectiveTask:
    family: str
    source: str
    dataset_id: int
    dataset_name: str
    dataset_version: int
    task_id: int
    target: str
    split_id: str
    metric: str
    rights_label: str
    admission_status: str = "UNADMITTED"
    content_sha256: str | None = None

    def __post_init__(self) -> None:
        if self.family not in ALLOWED_FAMILIES:
            raise BenchmarkContractError("unknown task family")
        if self.source != "OpenML" or not self.dataset_name or not self.target:
            raise BenchmarkContractError("exact OpenML task identity required")
        if type(self.dataset_id) is not int or self.dataset_id <= 0:
            raise BenchmarkContractError("positive dataset_id required")
        if type(self.dataset_version) is not int or self.dataset_version <= 0:
            raise BenchmarkContractError("positive dataset_version required")
        if type(self.task_id) is not int or self.task_id <= 0:
            raise BenchmarkContractError("positive task_id required")
        expected_split = f"openml-task-{self.task_id}-official-cv"
        if self.split_id != expected_split:
            raise BenchmarkContractError("split identity must bind the OpenML task")
        if self.admission_status != "UNADMITTED" or self.content_sha256 is not None:
            raise BenchmarkExecutionRefused(
                "prospective tasks remain UNADMITTED until separately authorized custody"
            )
        if not self.rights_label:
            raise BenchmarkContractError("source rights label required")

    def primitive(self) -> dict[str, object]:
        return {
            "schema": TASK_SCHEMA,
            "family": self.family,
            "source": self.source,
            "dataset_id": self.dataset_id,
            "dataset_name": self.dataset_name,
            "dataset_version": self.dataset_version,
            "task_id": self.task_id,
            "target": self.target,
            "split_id": self.split_id,
            "metric": self.metric,
            "rights_label": self.rights_label,
            "admission_status": self.admission_status,
            "content_sha256": self.content_sha256,
        }


def proposed_b0_registry() -> tuple[ProspectiveTask, ...]:
    """Return three metadata-only candidates; this performs no network access."""
    return (
        ProspectiveTask(
            "binary_classification", "OpenML", 31, "credit-g", 1, 168757,
            "class", "openml-task-168757-official-cv", "roc_auc",
            "OpenML metadata labels the dataset Public; owner rights review required",
        ),
        ProspectiveTask(
            "multiclass_classification", "OpenML", 1596, "covertype", 4, 7593,
            "class", "openml-task-7593-official-cv", "log_loss",
            "OpenML metadata labels the dataset Public; owner rights review required",
        ),
        ProspectiveTask(
            "regression", "OpenML", 43939, "california_housing", 1, 362423,
            "median_house_value", "openml-task-362423-official-cv", "mean_absolute_error",
            "OpenML metadata labels the dataset public; owner rights review required",
        ),
    )


@dataclass(frozen=True)
class NormalizedBudget:
    time_limit_seconds: int
    memory_limit_mb: int
    cpu_cores: int
    seed: int
    max_total_fold_fits: int

    def __post_init__(self) -> None:
        values = (
            self.time_limit_seconds, self.memory_limit_mb, self.cpu_cores,
            self.seed, self.max_total_fold_fits,
        )
        if any(type(value) is not int for value in values):
            raise BenchmarkContractError("budget fields must be integers")
        if min(self.time_limit_seconds, self.memory_limit_mb, self.cpu_cores,
               self.max_total_fold_fits) <= 0 or self.seed < 0:
            raise BenchmarkContractError("budget is outside the dry-run domain")
        if self.max_total_fold_fits > 48:
            raise BenchmarkExecutionRefused(
                "fold-fit budget exceeds authoritative V6 ceiling of 48"
            )


@dataclass(frozen=True)
class FailureRecord:
    task_id: int
    comparator: str
    kind: str
    detail: str

    def __post_init__(self) -> None:
        if self.comparator not in ALLOWED_COMPARATORS:
            raise BenchmarkContractError("unknown comparator")
        if self.kind not in ALLOWED_FAILURE_KINDS or not self.detail:
            raise BenchmarkContractError("invalid failure record")

    def primitive(self) -> dict[str, object]:
        return {
            "schema": FAILURE_SCHEMA,
            "task_id": self.task_id,
            "comparator": self.comparator,
            "kind": self.kind,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class DryRunBenchmarkPlan:
    tasks: tuple[ProspectiveTask, ...]
    comparators: tuple[str, ...]
    budget: NormalizedBudget
    metric_by_family: Mapping[str, str]
    download_allowed: bool = False
    fit_allowed: bool = False
    execute_allowed: bool = False

    def __post_init__(self) -> None:
        if tuple(task.family for task in self.tasks) != ALLOWED_FAMILIES:
            raise BenchmarkContractError("B0 requires binary, multiclass, regression order")
        if not self.comparators or len(set(self.comparators)) != len(self.comparators):
            raise BenchmarkContractError("unique comparator list required")
        if any(name not in ALLOWED_COMPARATORS for name in self.comparators):
            raise BenchmarkContractError("unapproved comparator")
        expected_metrics = {task.family: task.metric for task in self.tasks}
        if dict(self.metric_by_family) != expected_metrics:
            raise BenchmarkContractError("metric normalization does not match task registry")
        if self.download_allowed or self.fit_allowed or self.execute_allowed:
            raise BenchmarkExecutionRefused("safe benchmark plan cannot authorize live work")

    @property
    def digest(self) -> str:
        return _digest({
            "schema": PLAN_SCHEMA,
            "tasks": [task.primitive() for task in self.tasks],
            "comparators": list(self.comparators),
            "budget": self.budget.__dict__,
            "metric_by_family": dict(self.metric_by_family),
            "download_allowed": False,
            "fit_allowed": False,
            "execute_allowed": False,
        })


def reconcile_historical_fit_proposal(*, candidates: int, folds: int, tasks: int) -> int:
    """Validate a historical physical-fit count against the current V6 ceiling."""
    if any(type(value) is not int or value <= 0 for value in (candidates, folds, tasks)):
        raise BenchmarkContractError("positive integer fit dimensions required")
    total = candidates * folds * tasks
    if total > 48:
        raise BenchmarkExecutionRefused(
            f"historical proposal requires {total} physical fold fits; current ceiling is 48"
        )
    return total


def build_safe_b0_dry_run(
    *, budget: NormalizedBudget, comparators: Sequence[str] = ALLOWED_COMPARATORS,
) -> DryRunBenchmarkPlan:
    tasks = proposed_b0_registry()
    return DryRunBenchmarkPlan(
        tasks=tasks,
        comparators=tuple(comparators),
        budget=budget,
        metric_by_family={task.family: task.metric for task in tasks},
    )
