"""Pure, non-executing contracts for the prospective Stage 3 benchmark ladder.

This module deliberately contains no dataset client, estimator adapter, subprocess,
or network implementation.  It records identities and validates a dry-run plan; it
cannot download data or launch a fit.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from types import MappingProxyType
from typing import Mapping, Sequence


TASK_SCHEMA = "vixana.stage3.benchmark-task/1"
PLAN_SCHEMA = "vixana.stage3.benchmark-dry-run/1"
FAILURE_SCHEMA = "vixana.stage3.benchmark-failure/1"
LADDER_SCHEMA = "vixana.stage3.benchmark-ladder/1"
COMPARISON_SLOT_SCHEMA = "vixana.stage3.benchmark-comparison-slot/1"

MAX_PRIMITIVE_FITS_PER_EXPERIMENT = 24
CURRENT_AUTHORIZED_PHYSICAL_FITS = 0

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
        if self.max_total_fold_fits > MAX_PRIMITIVE_FITS_PER_EXPERIMENT:
            raise BenchmarkExecutionRefused(
                "per-task fold-fit proposal exceeds scientific ceiling of 24"
            )


@dataclass(frozen=True)
class BenchmarkLadderPhase:
    phase_id: str
    description: str
    planned_task_count: int
    maximum_task_count: int
    openml_suite_ids: tuple[int, ...]
    admission_status: str = "UNADMITTED_PLANNING_ONLY"

    def __post_init__(self) -> None:
        if self.phase_id not in ("B0", "B1", "B2", "B3"):
            raise BenchmarkContractError("unknown benchmark ladder phase")
        if (type(self.planned_task_count) is not int
                or type(self.maximum_task_count) is not int
                or not 0 < self.planned_task_count <= self.maximum_task_count):
            raise BenchmarkContractError("invalid benchmark task envelope")
        if (type(self.openml_suite_ids) is not tuple
                or any(type(item) is not int or item <= 0
                       for item in self.openml_suite_ids)):
            raise BenchmarkContractError("invalid OpenML suite identities")
        if self.admission_status != "UNADMITTED_PLANNING_ONLY":
            raise BenchmarkExecutionRefused("benchmark phase is not admitted")

    def primitive(self) -> dict[str, object]:
        return {
            "schema": LADDER_SCHEMA,
            "phase_id": self.phase_id,
            "description": self.description,
            "planned_task_count": self.planned_task_count,
            "maximum_task_count": self.maximum_task_count,
            "openml_suite_ids": list(self.openml_suite_ids),
            "admission_status": self.admission_status,
        }


def benchmark_ladder() -> tuple[BenchmarkLadderPhase, ...]:
    """Return the non-executing B0–B3 plan without resolving dataset bytes."""
    return (
        BenchmarkLadderPhase("B0", "three-family pilot", 3, 3, ()),
        BenchmarkLadderPhase("B1", "development and ablation ladder", 19, 19, ()),
        BenchmarkLadderPhase("B2", "historical AutoGluon comparison", 50, 50, ()),
        BenchmarkLadderPhase(
            "B3", "prospective AMLB classification 271 plus regression 269",
            104, 104, (271, 269),
        ),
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
        if self.tasks != proposed_b0_registry():
            raise BenchmarkContractError("B0 requires the exact B0 task registry")
        comparators = tuple(self.comparators)
        if not comparators or len(set(comparators)) != len(comparators):
            raise BenchmarkContractError("unique comparator list required")
        if any(name not in ALLOWED_COMPARATORS for name in comparators):
            raise BenchmarkContractError("unapproved comparator")
        expected_metrics = {task.family: task.metric for task in self.tasks}
        metrics = dict(self.metric_by_family)
        if metrics != expected_metrics:
            raise BenchmarkContractError("metric normalization does not match task registry")
        if self.download_allowed or self.fit_allowed or self.execute_allowed:
            raise BenchmarkExecutionRefused("safe benchmark plan cannot authorize live work")
        object.__setattr__(self, "comparators", comparators)
        object.__setattr__(self, "metric_by_family", MappingProxyType(metrics))

    @property
    def digest(self) -> str:
        return _digest({
            "schema": PLAN_SCHEMA,
            "tasks": [task.primitive() for task in self.tasks],
            "comparators": list(self.comparators),
            "budget": dict(self.budget.__dict__),
            "metric_by_family": dict(self.metric_by_family),
            "download_allowed": False,
            "fit_allowed": False,
            "execute_allowed": False,
        })


def historical_fit_proposal_summary(*, candidates: int, folds: int,
                                    tasks: int) -> dict[str, object]:
    """Describe the old campaign without granting any execution authority."""
    if any(type(value) is not int or value <= 0 for value in (candidates, folds, tasks)):
        raise BenchmarkContractError("positive integer fit dimensions required")
    per_task = candidates * folds
    return {
        "candidates_per_task": candidates,
        "folds_per_candidate": folds,
        "tasks": tasks,
        "primitive_fits_per_task": per_task,
        "campaign_primitive_fits": per_task * tasks,
        "per_experiment_ceiling": MAX_PRIMITIVE_FITS_PER_EXPERIMENT,
        "currently_authorized_physical_fits": CURRENT_AUTHORIZED_PHYSICAL_FITS,
        "status": "PLANNING_ONLY_NOT_AUTHORIZED",
    }


def reconcile_historical_fit_proposal(*, candidates: int, folds: int, tasks: int) -> int:
    """Always refuse the historical campaign while physical authority is zero."""
    summary = historical_fit_proposal_summary(
        candidates=candidates, folds=folds, tasks=tasks,
    )
    per_task = summary["primitive_fits_per_task"]
    total = summary["campaign_primitive_fits"]
    if per_task > MAX_PRIMITIVE_FITS_PER_EXPERIMENT:
        raise BenchmarkExecutionRefused(
            f"proposal requires {per_task} fits per task; per-experiment ceiling is 24"
        )
    raise BenchmarkExecutionRefused(
        f"historical proposal records {total} campaign fits ({per_task} per task); "
        "current physical-fit authority is zero"
    )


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


@dataclass(frozen=True)
class DryRunComparisonSlot:
    """One inert, identity-bound B0 task/comparator assignment."""

    plan: DryRunBenchmarkPlan
    task: ProspectiveTask
    comparator: str

    def __post_init__(self) -> None:
        if not isinstance(self.plan, DryRunBenchmarkPlan):
            raise BenchmarkContractError("comparison slot requires a B0 dry-run plan")
        if self.task not in self.plan.tasks:
            raise BenchmarkContractError("comparison slot task is outside its B0 plan")
        if self.comparator not in self.plan.comparators:
            raise BenchmarkContractError("comparison slot comparator is outside its B0 plan")

    @property
    def budget(self) -> NormalizedBudget:
        return self.plan.budget

    @property
    def plan_digest(self) -> str:
        return self.plan.digest

    def primitive(self) -> dict[str, object]:
        return {
            "schema": COMPARISON_SLOT_SCHEMA,
            "plan_digest": self.plan_digest,
            "task": self.task.primitive(),
            "comparator": self.comparator,
            "budget": dict(self.budget.__dict__),
            "download_allowed": False,
            "fit_allowed": False,
            "execute_allowed": False,
        }

    @property
    def digest(self) -> str:
        return _digest(self.primitive())


def build_safe_b0_comparison_matrix(
    plan: DryRunBenchmarkPlan,
) -> tuple[DryRunComparisonSlot, ...]:
    """Expand a validated B0 plan without resolving data or launching work."""
    if not isinstance(plan, DryRunBenchmarkPlan):
        raise BenchmarkContractError("comparison matrix requires a B0 dry-run plan")
    return tuple(
        DryRunComparisonSlot(plan, task, comparator)
        for task in plan.tasks
        for comparator in plan.comparators
    )
