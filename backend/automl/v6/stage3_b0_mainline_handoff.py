"""Credit-g B0 source contract. This record conveys no execution authority.

The root seed and resource policy must be approved and independently registered
before Mainline may consume this record. The domain encoding is versioned so a
future scientific decision can pin the exact bytes rather than an ambiguous
concatenation of decimal fields.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from .canonical import canonical_digest
from .contracts import MetricDirection, PredictionKind, TaskSpec
from .gate6_custody import DevelopmentNestedSplitManifest
from .gate6_authority import PlannedFit
from .gate6_resources import (MemoryEnforcementMode, MemoryMeasurementScope,
                              ResourceExecutionPolicy)


B0_TASK_ID = 168757
B0_COMPARATOR = "VIXANA_CORE"
B0_CLASS_ORDER = ("good", "bad")
B0_POSITIVE_CLASS = "bad"
B0_SEED_RULE = "vixana-b0/credit-g-slot-seed/1"
B0_PLANNED_FIT_IDS = (
    "raw_logistic_regression_eval", "raw_hist_gradient_boosting_eval",
    "raw_extra_trees_eval", "raw_catboost_eval",
    *(f"feature_anchor_search_{index}" for index in range(8)),
    "trans_logistic_regression_eval", "trans_hist_gradient_boosting_eval",
    "trans_extra_trees_eval", "trans_catboost_eval", "finalist_refit_eval",
)


def derive_b0_slot_seed(root_seed: int, *, task_id: int, comparator: str,
                        repeat: int, fold: int) -> int:
    """SHA-256 of a domain-separated, length-unambiguous canonical JSON tuple."""
    if type(root_seed) is not int or not 0 <= root_seed <= 2**32 - 1:
        raise ValueError("approved root seed must be an unsigned 32-bit integer")
    if type(task_id) is not int or task_id <= 0 or type(comparator) is not str or not comparator:
        raise ValueError("seed slot identity is invalid")
    if type(repeat) is not int or repeat < 0 or type(fold) is not int or fold < 0:
        raise ValueError("seed fold identity is invalid")
    encoded = json.dumps([B0_SEED_RULE, task_id, comparator, repeat, fold, root_seed],
                         separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return int.from_bytes(hashlib.sha256(encoded).digest()[:4], "big")


@dataclass(frozen=True, slots=True)
class B0CoreHandoff:
    """Proposed B0 coordinates bound to externally approved Gate 6 records."""

    root_seed: int
    derived_seed: int
    policy_digest: str
    seed_approval_digest: str
    resource_approval_digest: str
    positive_class_approval_digest: str
    expires_at_unix_ms: int
    dataset_admission_digest: str
    task_spec_digest: str
    task_manifest_digest: str
    snapshot_manifest_digest: str
    nested_split_digest: str
    outer_train_rows_digest: str
    outer_evaluation_rows_digest: str
    official_split_digest: str
    comparator: str = B0_COMPARATOR
    task_id: int = B0_TASK_ID
    repeat: int = 0
    fold: int = 0
    class_order: tuple[str, str] = B0_CLASS_ORDER
    positive_class: str = B0_POSITIVE_CLASS
    seed_rule: str = B0_SEED_RULE

    def __post_init__(self) -> None:
        for name in ("policy_digest", "seed_approval_digest", "resource_approval_digest",
                     "positive_class_approval_digest", "dataset_admission_digest",
                     "task_spec_digest",
                     "task_manifest_digest", "snapshot_manifest_digest", "nested_split_digest",
                     "outer_train_rows_digest", "outer_evaluation_rows_digest",
                     "official_split_digest"):
            value = getattr(self, name)
            if type(value) is not str or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
                raise ValueError(f"{name} requires a SHA-256 identity")
        if (self.comparator != B0_COMPARATOR or self.task_id != B0_TASK_ID
                or self.repeat != 0 or self.fold != 0 or self.class_order != B0_CLASS_ORDER
                or self.positive_class != B0_POSITIVE_CLASS or self.seed_rule != B0_SEED_RULE):
            raise ValueError("B0 handoff does not match the credit-g fold-zero proposal")
        if type(self.expires_at_unix_ms) is not int or self.expires_at_unix_ms <= 0:
            raise ValueError("B0 handoff requires an explicit expiry")
        expected = derive_b0_slot_seed(self.root_seed, task_id=self.task_id,
                                       comparator=self.comparator, repeat=self.repeat,
                                       fold=self.fold)
        if type(self.derived_seed) is not int or self.derived_seed != expected:
            raise ValueError("B0 derived seed does not match its approved root and slot")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def require_current(self, *, now_unix_ms: int, minimum_remaining_ms: int = 0) -> None:
        if (type(now_unix_ms) is not int or type(minimum_remaining_ms) is not int
                or minimum_remaining_ms < 0
                or now_unix_ms + minimum_remaining_ms >= self.expires_at_unix_ms):
            raise ValueError("B0 approved handoff has expired")

    def validate(self, *, task_spec: TaskSpec, split: DevelopmentNestedSplitManifest,
                 policy: ResourceExecutionPolicy) -> None:
        if (task_spec.task_id != str(B0_TASK_ID) or split.openml_task_id != B0_TASK_ID
                or split.outer_repeat != self.repeat or split.outer_fold != self.fold
                or split.inner_seed != self.derived_seed
                or len(split.outer_train_row_ids) != 900
                or len(split.outer_evaluation_row_ids) != 100):
            raise ValueError("B0 task or official fold identity mismatch")
        if (task_spec.digest != self.task_spec_digest
                or task_spec.target_column != "class" or task_spec.metric.metric_id != "roc_auc"
                or task_spec.metric.direction is not MetricDirection.FAVOR_HIGHER
                or task_spec.class_labels != self.class_order
                or self.positive_class not in self.class_order):
            raise ValueError("B0 objective or source class mapping mismatch")
        if (split.task_manifest_digest != self.task_manifest_digest
                or split.snapshot_manifest_digest != self.snapshot_manifest_digest
                or split.digest != self.nested_split_digest
                or split.outer_train_ordered_rows_digest != self.outer_train_rows_digest
                or split.outer_evaluation_ordered_rows_digest != self.outer_evaluation_rows_digest):
            raise ValueError("B0 admitted task, dataset or fold membership differs")
        if (len(set(split.outer_train_row_ids)) != 900
                or len(set(split.outer_evaluation_row_ids)) != 100
                or set(split.outer_train_row_ids) & set(split.outer_evaluation_row_ids)
                or canonical_digest({"rows": split.outer_train_row_ids}) != self.outer_train_rows_digest
                or canonical_digest({"rows": split.outer_evaluation_row_ids}) != self.outer_evaluation_rows_digest):
            raise ValueError("B0 ordered fold rows do not match the admitted manifest")
        if policy.digest != self.policy_digest:
            raise ValueError("B0 resource policy differs from approved identity")
        if (policy.cpu_threads != 2 or policy.memory_threshold_bytes != 4096 * 1024**2
                or policy.batch_wall_seconds != 300
                or policy.per_attempt_wall_seconds > 300):
            raise ValueError("B0 worker policy differs from proposed ceiling")
        if (policy.memory_mode is MemoryEnforcementMode.MEASURE_ONLY
                or policy.required_memory_scope is not MemoryMeasurementScope.PROCESS_TREE):
            raise ValueError("B0 memory policy requires process-tree limit or enforcement")
        controlled = {"OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                      "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"}
        settings = dict(policy.thread_environment)
        if not controlled.issubset(settings) or any(
            not settings[name].isdigit() or not 0 < int(settings[name]) <= policy.cpu_threads
            for name in controlled
        ):
            raise ValueError("B0 thread environment exceeds approved CPU ceiling")


def validate_b0_probability_block(block: object, *, row_ids: tuple[str, ...],
                                  class_order: tuple[str, str], positive_class: str) -> None:
    """Validate the verified worker's ordered probabilities before export."""
    from .contracts import PredictionBlock

    if not isinstance(block, PredictionBlock) or block.row_ids != row_ids:
        raise ValueError("held-out prediction rows differ from exact official order")
    if block.prediction_kind is not PredictionKind.PROBABILITY:
        raise ValueError("held-out predictions must be class probabilities")
    if block.class_order != class_order or positive_class != class_order[1]:
        raise ValueError("held-out probability columns or positive class differ")
    if not block.is_complete:
        raise ValueError("held-out prediction block is incomplete")
    for row in block.values:
        if any(value < 0 or value > 1 for value in row) or abs(sum(row) - 1) > 1e-6:
            raise ValueError("held-out probabilities are malformed")


def validate_b0_planned_fits(planned_fits: tuple[PlannedFit, ...], derived_seed: int) -> None:
    """One serial attempt for each of Core V1's seventeen fixed coordinates."""
    if (tuple(fit.planned_fit_id for fit in planned_fits) != B0_PLANNED_FIT_IDS
            or any(fit.retry_of_fit_id is not None or fit.seed != derived_seed
                   for fit in planned_fits)):
        raise ValueError("B0 planned fits, retry policy or derived seeds differ")
