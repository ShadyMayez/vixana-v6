"""
Vixana Brain V2 Validation Strategy Tool.

This module chooses and audits a validation strategy from privacy-safe aggregate
metadata.

It does not split real data.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.

The output is an advisory validation_strategy_report.json that later executors
can use safely.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

try:
    from backend.brain.messages import StageName, to_json_safe, utc_now_iso
except Exception:  # pragma: no cover
    from datetime import datetime, timezone

    class StageName(str, Enum):
        STAGE_1_DATA_REASONING = "stage_1_data_reasoning"
        STAGE_2_MODELING = "stage_2_modeling"
        STAGE_3_ADVANCED_LAB = "stage_3_advanced_lab"
        CROSS_STAGE = "cross_stage"

    def utc_now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    def to_json_safe(value: Any) -> Any:
        if isinstance(value, Enum):
            return value.value
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if is_dataclass(value):
            return to_json_safe(asdict(value))
        if isinstance(value, Mapping):
            return {str(k): to_json_safe(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [to_json_safe(v) for v in value]
        return str(value)


JsonDict = Dict[str, Any]


class ValidationDecision(str, Enum):
    READY = "ready"
    READY_WITH_WARNINGS = "ready_with_warnings"
    BLOCKED = "blocked"
    DEFER = "defer"


class SplitterType(str, Enum):
    STRATIFIED_KFOLD = "stratified_kfold"
    STRATIFIED_HOLDOUT = "stratified_holdout"
    KFOLD = "kfold"
    HOLDOUT = "holdout"
    GROUP_KFOLD = "group_kfold"
    GROUP_HOLDOUT = "group_holdout"
    TIME_SERIES_SPLIT = "time_series_split"
    TIME_BASED_HOLDOUT = "time_based_holdout"
    PREDEFINED_SPLIT_REQUIRED = "predefined_split_required"


class ValidationRisk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TaskFamily(str, Enum):
    CLASSIFICATION = "classification"
    REGRESSION = "regression"
    UNKNOWN = "unknown"


FORBIDDEN_CONTEXT_KEYS = {
    "raw_rows",
    "rows",
    "sample_rows",
    "samples",
    "raw_target_values",
    "target_values",
    "file_path",
    "filepath",
    "path",
    "absolute_path",
    "local_path",
    "secret",
    "secrets",
    "token",
    "api_key",
    "apikey",
    "password",
    "email",
    "phone",
    "address",
    "unique_ids",
    "identifiers",
    "uuid",
    "guid",
    "raw_text",
    "free_text_payload",
}


@dataclass(frozen=True)
class ValidationWarning:
    warning_id: str
    risk: ValidationRisk
    message: str
    required_action: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class SplitterPlan:
    splitter_type: SplitterType
    cv_folds: Optional[int]
    holdout_size: Optional[float]
    shuffle: bool
    stratify: bool
    group_aware: bool
    time_aware: bool
    random_state_allowed: bool
    reason: str
    executor_requirements: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ValidationStrategyReport:
    run_id: str
    stage: StageName
    decision: ValidationDecision
    task_type: str
    task_family: TaskFamily
    validation_strategy: str
    splitter_plan: SplitterPlan
    reliable_score_expected: bool
    confidence: float
    reason: str
    warnings: List[ValidationWarning]
    leakage_warnings: List[str]
    blocked_actions: List[JsonDict]
    audit_checks: List[JsonDict]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ValidationStrategyConfig:
    default_artifact_name: str = "validation_strategy_report.json"
    tiny_dataset_max_rows: int = 200
    small_dataset_max_rows: int = 1000
    default_cv_folds: int = 5
    max_cv_folds: int = 10
    min_class_count_for_cv: int = 2
    preferred_holdout_size: float = 0.20
    tiny_holdout_size: float = 0.25
    high_imbalance_ratio: float = 5.0
    extreme_imbalance_ratio: float = 20.0


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.STAGE_2_MODELING


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _safe_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    if value is None:
        return default
    return bool(value)


def _as_str_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value]
    return [str(value)]


def find_forbidden_context_keys(payload: Any) -> List[str]:
    found: List[str] = []

    def walk(obj: Any, prefix: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                key_str = str(key)
                key_norm = key_str.lower().strip()
                full_path = f"{prefix}.{key_str}" if prefix else key_str
                if key_norm in FORBIDDEN_CONTEXT_KEYS:
                    found.append(full_path)
                walk(value, full_path)
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                walk(item, f"{prefix}[{idx}]")

    walk(payload)
    return found


def validate_privacy_safe_context(context: Mapping[str, Any]) -> None:
    forbidden = find_forbidden_context_keys(context)
    if forbidden:
        raise ValueError(
            "ValidationStrategyTool received forbidden privacy-sensitive key(s): "
            + ", ".join(forbidden)
        )


def infer_task_family(task_type: str) -> TaskFamily:
    text = task_type.lower()
    if "classification" in text or text in {"binary", "multiclass", "ordinal"}:
        return TaskFamily.CLASSIFICATION
    if "regression" in text:
        return TaskFamily.REGRESSION
    return TaskFamily.UNKNOWN


def parse_class_counts(context: Mapping[str, Any]) -> Dict[str, int]:
    raw = context.get("class_counts", {}) or {}
    if not isinstance(raw, Mapping):
        return {}

    parsed: Dict[str, int] = {}
    for key, value in raw.items():
        count = _safe_int(value, 0)
        if count >= 0:
            parsed[str(key)] = count
    return parsed


def class_balance_summary(class_counts: Mapping[str, int]) -> JsonDict:
    if not class_counts:
        return {
            "n_classes": 0,
            "min_class_count": 0,
            "max_class_count": 0,
            "imbalance_ratio": 0.0,
        }

    counts = [max(0, int(v)) for v in class_counts.values()]
    positive_counts = [v for v in counts if v > 0]

    if not positive_counts:
        return {
            "n_classes": len(class_counts),
            "min_class_count": 0,
            "max_class_count": 0,
            "imbalance_ratio": 0.0,
        }

    min_count = min(positive_counts)
    max_count = max(positive_counts)
    ratio = float(max_count) / float(min_count) if min_count > 0 else 0.0

    return {
        "n_classes": len(class_counts),
        "min_class_count": min_count,
        "max_class_count": max_count,
        "imbalance_ratio": ratio,
    }


def choose_safe_classification_folds(
    *,
    n_rows: int,
    min_class_count: int,
    config: ValidationStrategyConfig,
) -> Optional[int]:
    """
    Pick CV folds that cannot exceed minority class support.

    If min_class_count < 2, CV is unsafe because minority class cannot appear
    in both train and validation across folds.
    """

    if min_class_count < config.min_class_count_for_cv:
        return None

    if n_rows <= config.tiny_dataset_max_rows:
        return min(3, min_class_count)

    return max(2, min(config.default_cv_folds, min_class_count, config.max_cv_folds))


class ValidationStrategyTool:
    """Choose and audit validation strategy from aggregate metadata."""

    tool_name = "ValidationStrategyTool"

    def __init__(self, config: Optional[ValidationStrategyConfig] = None) -> None:
        self.config = config or ValidationStrategyConfig()

    def decide(self, context: Mapping[str, Any]) -> ValidationStrategyReport:
        validate_privacy_safe_context(context)

        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", StageName.STAGE_2_MODELING.value))
        task_type = str(context.get("task_type", context.get("target_type", "unknown")))
        task_family = infer_task_family(task_type)
        n_rows = _safe_int(context.get("n_rows", 0))

        if n_rows <= 0:
            return self._blocked(
                run_id=run_id,
                stage=stage,
                task_type=task_type,
                task_family=task_family,
                reason="n_rows is missing or invalid; validation cannot be planned safely.",
                warning_message="Missing row count blocks validation strategy.",
            )

        temporal_profile = context.get("temporal_profile", {}) or {}
        if not isinstance(temporal_profile, Mapping):
            temporal_profile = {}

        has_time_order = (
            _safe_bool(context.get("has_time_order", False))
            or _safe_bool(context.get("temporal_ordering", False))
            or _safe_bool(temporal_profile.get("has_time_order", False))
            or _safe_bool(temporal_profile.get("is_temporal", False))
        )

        groups = context.get("groups", {}) or {}
        if not isinstance(groups, Mapping):
            groups = {}

        group_count = _safe_int(context.get("group_count", groups.get("group_count", 0)))
        group_col_present = (
            _safe_bool(context.get("group_col_present", False))
            or _safe_bool(groups.get("group_col_present", False))
            or group_count > 0
        )

        duplicate_risk = str(context.get("duplicate_risk", "unknown")).lower()
        leakage_risk = str(context.get("leakage_risk", "unknown")).lower()

        warnings: List[ValidationWarning] = []
        leakage_warnings: List[str] = []
        blocked_actions: List[JsonDict] = []

        if has_time_order:
            leakage_warnings.append("Temporal/order signal detected: random split is blocked.")
            blocked_actions.append(
                {
                    "action": "random_split_temporal_data",
                    "reason": "Temporal data must use time-aware validation.",
                    "risk": "critical",
                }
            )

        if duplicate_risk in {"medium", "high", "critical", "unknown"}:
            leakage_warnings.append(
                "Duplicate/group contamination risk should be reviewed before trusting validation."
            )

        if leakage_risk in {"high", "critical"}:
            warnings.append(
                ValidationWarning(
                    warning_id="validation_leakage_risk",
                    risk=ValidationRisk.HIGH,
                    message="High/critical leakage risk means validation score may be unreliable.",
                    required_action="Run leakage review and ablation before trusting score.",
                )
            )

        if has_time_order:
            report = self._time_aware_report(
                run_id=run_id,
                stage=stage,
                task_type=task_type,
                task_family=task_family,
                n_rows=n_rows,
                warnings=warnings,
                leakage_warnings=leakage_warnings,
                blocked_actions=blocked_actions,
            )
            return report

        if group_col_present:
            report = self._group_aware_report(
                run_id=run_id,
                stage=stage,
                task_type=task_type,
                task_family=task_family,
                n_rows=n_rows,
                group_count=group_count,
                warnings=warnings,
                leakage_warnings=leakage_warnings,
                blocked_actions=blocked_actions,
            )
            return report

        if task_family == TaskFamily.CLASSIFICATION:
            return self._classification_report(
                run_id=run_id,
                stage=stage,
                task_type=task_type,
                n_rows=n_rows,
                class_counts=parse_class_counts(context),
                warnings=warnings,
                leakage_warnings=leakage_warnings,
                blocked_actions=blocked_actions,
            )

        if task_family == TaskFamily.REGRESSION:
            return self._regression_report(
                run_id=run_id,
                stage=stage,
                task_type=task_type,
                n_rows=n_rows,
                warnings=warnings,
                leakage_warnings=leakage_warnings,
                blocked_actions=blocked_actions,
            )

        return self._unknown_task_report(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            warnings=warnings,
            leakage_warnings=leakage_warnings,
            blocked_actions=blocked_actions,
        )

    def save_report(self, report: ValidationStrategyReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> ValidationStrategyReport:
        report = self.decide(context)
        self.save_report(report, output_dir)
        return report

    def _classification_report(
        self,
        *,
        run_id: str,
        stage: StageName,
        task_type: str,
        n_rows: int,
        class_counts: Dict[str, int],
        warnings: List[ValidationWarning],
        leakage_warnings: List[str],
        blocked_actions: List[JsonDict],
    ) -> ValidationStrategyReport:
        summary = class_balance_summary(class_counts)
        min_class_count = int(summary["min_class_count"])
        imbalance_ratio = float(summary["imbalance_ratio"])
        n_classes = int(summary["n_classes"])

        if not class_counts or n_classes < 2:
            warnings.append(
                ValidationWarning(
                    warning_id="classification_class_counts_missing_or_invalid",
                    risk=ValidationRisk.CRITICAL,
                    message="Classification validation requires at least two classes with class counts.",
                    required_action="Return to Stage 1 target semantics repair.",
                )
            )
            return self._blocked(
                run_id=run_id,
                stage=stage,
                task_type=task_type,
                task_family=TaskFamily.CLASSIFICATION,
                reason="Class counts are missing or invalid.",
                warning_message="Cannot validate classification without class counts.",
                existing_warnings=warnings,
                leakage_warnings=leakage_warnings,
                blocked_actions=blocked_actions,
            )

        if min_class_count < self.config.min_class_count_for_cv:
            warnings.append(
                ValidationWarning(
                    warning_id="minority_class_too_small_for_cv",
                    risk=ValidationRisk.CRITICAL,
                    message="Minority class has fewer than 2 samples; CV folds would lose the minority class.",
                    required_action="Use holdout only with warning or request more data; do not run K-fold CV.",
                )
            )
            blocked_actions.append(
                {
                    "action": "classification_cv",
                    "reason": "Minority class support is too small for safe folds.",
                    "risk": "critical",
                }
            )
            splitter_plan = SplitterPlan(
                splitter_type=SplitterType.STRATIFIED_HOLDOUT,
                cv_folds=None,
                holdout_size=self.config.tiny_holdout_size,
                shuffle=True,
                stratify=True,
                group_aware=False,
                time_aware=False,
                random_state_allowed=True,
                reason="CV blocked because minority class support is too small.",
                executor_requirements=[
                    "Use stratified holdout if possible.",
                    "Report unreliable validation score.",
                ],
            )
            return self._report(
                run_id=run_id,
                stage=stage,
                task_type=task_type,
                task_family=TaskFamily.CLASSIFICATION,
                decision=ValidationDecision.READY_WITH_WARNINGS,
                validation_strategy="stratified_holdout_unreliable",
                splitter_plan=splitter_plan,
                reliable_score_expected=False,
                confidence=0.72,
                reason="Classification validation is possible only with warnings because minority support is tiny.",
                warnings=warnings,
                leakage_warnings=leakage_warnings,
                blocked_actions=blocked_actions,
            )

        cv_folds = choose_safe_classification_folds(
            n_rows=n_rows,
            min_class_count=min_class_count,
            config=self.config,
        )

        if cv_folds is None:
            cv_folds = 2

        if imbalance_ratio >= self.config.extreme_imbalance_ratio:
            risk = ValidationRisk.HIGH
            msg = "Extreme class imbalance detected; accuracy may be misleading."
        elif imbalance_ratio >= self.config.high_imbalance_ratio:
            risk = ValidationRisk.MEDIUM
            msg = "Class imbalance detected; use stratification and suitable metrics."
        else:
            risk = ValidationRisk.LOW
            msg = ""

        if msg:
            warnings.append(
                ValidationWarning(
                    warning_id="classification_imbalance_warning",
                    risk=risk,
                    message=msg,
                    required_action="Use stratified split and report minority support.",
                )
            )

        splitter_plan = SplitterPlan(
            splitter_type=SplitterType.STRATIFIED_KFOLD,
            cv_folds=cv_folds,
            holdout_size=None,
            shuffle=True,
            stratify=True,
            group_aware=False,
            time_aware=False,
            random_state_allowed=True,
            reason="Classification task with enough class support; use stratified K-fold.",
            executor_requirements=[
                "Each fold must contain all classes.",
                "Do not set folds greater than min_class_count.",
                "Report class counts per fold.",
            ],
        )

        return self._report(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            task_family=TaskFamily.CLASSIFICATION,
            decision=ValidationDecision.READY_WITH_WARNINGS if warnings else ValidationDecision.READY,
            validation_strategy="stratified_kfold",
            splitter_plan=splitter_plan,
            reliable_score_expected=not any(w.risk in {ValidationRisk.HIGH, ValidationRisk.CRITICAL} for w in warnings),
            confidence=0.88,
            reason="Selected stratified K-fold with folds capped by minority class support.",
            warnings=warnings,
            leakage_warnings=leakage_warnings,
            blocked_actions=blocked_actions,
            extra_audit={
                "class_balance_summary": summary,
                "folds_capped_by_minority_class": True,
            },
        )

    def _regression_report(
        self,
        *,
        run_id: str,
        stage: StageName,
        task_type: str,
        n_rows: int,
        warnings: List[ValidationWarning],
        leakage_warnings: List[str],
        blocked_actions: List[JsonDict],
    ) -> ValidationStrategyReport:
        if n_rows <= self.config.tiny_dataset_max_rows:
            warnings.append(
                ValidationWarning(
                    warning_id="tiny_regression_dataset",
                    risk=ValidationRisk.MEDIUM,
                    message="Tiny regression dataset; validation score may have high variance.",
                    required_action="Report uncertainty and avoid overinterpreting small score differences.",
                )
            )
            splitter = SplitterType.HOLDOUT
            strategy = "holdout_unreliable"
            cv_folds = None
            holdout = self.config.tiny_holdout_size
        else:
            splitter = SplitterType.KFOLD
            strategy = "kfold"
            cv_folds = min(self.config.default_cv_folds, self.config.max_cv_folds)
            holdout = None

        splitter_plan = SplitterPlan(
            splitter_type=splitter,
            cv_folds=cv_folds,
            holdout_size=holdout,
            shuffle=True,
            stratify=False,
            group_aware=False,
            time_aware=False,
            random_state_allowed=True,
            reason="Regression task without temporal/group constraints.",
            executor_requirements=[
                "Fit preprocessing only on train folds.",
                "Report fold scores and mean/std.",
            ],
        )

        return self._report(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            task_family=TaskFamily.REGRESSION,
            decision=ValidationDecision.READY_WITH_WARNINGS if warnings else ValidationDecision.READY,
            validation_strategy=strategy,
            splitter_plan=splitter_plan,
            reliable_score_expected=not warnings,
            confidence=0.84,
            reason="Selected regression validation strategy.",
            warnings=warnings,
            leakage_warnings=leakage_warnings,
            blocked_actions=blocked_actions,
        )

    def _time_aware_report(
        self,
        *,
        run_id: str,
        stage: StageName,
        task_type: str,
        task_family: TaskFamily,
        n_rows: int,
        warnings: List[ValidationWarning],
        leakage_warnings: List[str],
        blocked_actions: List[JsonDict],
    ) -> ValidationStrategyReport:
        if n_rows <= self.config.tiny_dataset_max_rows:
            splitter_type = SplitterType.TIME_BASED_HOLDOUT
            strategy = "time_based_holdout"
            cv_folds = None
            holdout = self.config.tiny_holdout_size
        else:
            splitter_type = SplitterType.TIME_SERIES_SPLIT
            strategy = "time_series_split"
            cv_folds = min(self.config.default_cv_folds, 5)
            holdout = None

        warnings.append(
            ValidationWarning(
                warning_id="temporal_validation_required",
                risk=ValidationRisk.HIGH,
                message="Temporal/order evidence detected; random splitting is unsafe.",
                required_action="Use time-aware split and preserve chronological order.",
            )
        )

        splitter_plan = SplitterPlan(
            splitter_type=splitter_type,
            cv_folds=cv_folds,
            holdout_size=holdout,
            shuffle=False,
            stratify=False,
            group_aware=False,
            time_aware=True,
            random_state_allowed=False,
            reason="Time/order signal detected; random split is forbidden.",
            executor_requirements=[
                "Sort by time/order column before split.",
                "Train must be earlier than validation.",
                "Do not shuffle.",
                "Report time split boundaries.",
            ],
        )

        return self._report(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            task_family=task_family,
            decision=ValidationDecision.READY_WITH_WARNINGS,
            validation_strategy=strategy,
            splitter_plan=splitter_plan,
            reliable_score_expected=False,
            confidence=0.9,
            reason="Selected time-aware validation because temporal/order signal exists.",
            warnings=warnings,
            leakage_warnings=leakage_warnings,
            blocked_actions=blocked_actions,
        )

    def _group_aware_report(
        self,
        *,
        run_id: str,
        stage: StageName,
        task_type: str,
        task_family: TaskFamily,
        n_rows: int,
        group_count: int,
        warnings: List[ValidationWarning],
        leakage_warnings: List[str],
        blocked_actions: List[JsonDict],
    ) -> ValidationStrategyReport:
        if group_count < 2:
            warnings.append(
                ValidationWarning(
                    warning_id="group_count_too_low",
                    risk=ValidationRisk.HIGH,
                    message="Group-aware validation requested but group count is too low or unknown.",
                    required_action="Request valid group metadata or use holdout with warning.",
                )
            )
            splitter_type = SplitterType.GROUP_HOLDOUT
            strategy = "group_holdout_unreliable"
            cv_folds = None
            reliable = False
        else:
            splitter_type = SplitterType.GROUP_KFOLD
            strategy = "group_kfold"
            cv_folds = min(self.config.default_cv_folds, group_count, self.config.max_cv_folds)
            reliable = True

        warnings.append(
            ValidationWarning(
                warning_id="group_validation_required",
                risk=ValidationRisk.MEDIUM,
                message="Group/entity signal detected; ordinary random split may leak entities.",
                required_action="Use group-aware validation and keep groups separated.",
            )
        )

        splitter_plan = SplitterPlan(
            splitter_type=splitter_type,
            cv_folds=cv_folds,
            holdout_size=None if cv_folds else self.config.preferred_holdout_size,
            shuffle=True,
            stratify=False,
            group_aware=True,
            time_aware=False,
            random_state_allowed=True,
            reason="Group/entity evidence exists; use group-aware split.",
            executor_requirements=[
                "Same group must not appear in both train and validation.",
                "Report group counts per fold.",
            ],
        )

        return self._report(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            task_family=task_family,
            decision=ValidationDecision.READY_WITH_WARNINGS,
            validation_strategy=strategy,
            splitter_plan=splitter_plan,
            reliable_score_expected=reliable,
            confidence=0.86,
            reason="Selected group-aware validation because grouped/entity data may leak.",
            warnings=warnings,
            leakage_warnings=leakage_warnings,
            blocked_actions=blocked_actions,
        )

    def _unknown_task_report(
        self,
        *,
        run_id: str,
        stage: StageName,
        task_type: str,
        warnings: List[ValidationWarning],
        leakage_warnings: List[str],
        blocked_actions: List[JsonDict],
    ) -> ValidationStrategyReport:
        warnings.append(
            ValidationWarning(
                warning_id="unknown_task_type",
                risk=ValidationRisk.CRITICAL,
                message="Task type is unknown or ambiguous.",
                required_action="Return to TargetSemanticsRepairTool before modeling.",
            )
        )

        splitter_plan = SplitterPlan(
            splitter_type=SplitterType.PREDEFINED_SPLIT_REQUIRED,
            cv_folds=None,
            holdout_size=None,
            shuffle=False,
            stratify=False,
            group_aware=False,
            time_aware=False,
            random_state_allowed=False,
            reason="Unknown task type blocks validation planning.",
            executor_requirements=["Resolve task type first."],
        )

        return self._report(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            task_family=TaskFamily.UNKNOWN,
            decision=ValidationDecision.BLOCKED,
            validation_strategy="blocked_unknown_task_type",
            splitter_plan=splitter_plan,
            reliable_score_expected=False,
            confidence=0.95,
            reason="Validation blocked because task type is unknown.",
            warnings=warnings,
            leakage_warnings=leakage_warnings,
            blocked_actions=blocked_actions,
        )

    def _blocked(
        self,
        *,
        run_id: str,
        stage: StageName,
        task_type: str,
        task_family: TaskFamily,
        reason: str,
        warning_message: str,
        existing_warnings: Optional[List[ValidationWarning]] = None,
        leakage_warnings: Optional[List[str]] = None,
        blocked_actions: Optional[List[JsonDict]] = None,
    ) -> ValidationStrategyReport:
        warnings = existing_warnings or []
        warnings.append(
            ValidationWarning(
                warning_id="validation_blocked",
                risk=ValidationRisk.CRITICAL,
                message=warning_message,
                required_action="Return to Stage 1 and repair metadata/target before modeling.",
            )
        )

        splitter_plan = SplitterPlan(
            splitter_type=SplitterType.PREDEFINED_SPLIT_REQUIRED,
            cv_folds=None,
            holdout_size=None,
            shuffle=False,
            stratify=False,
            group_aware=False,
            time_aware=False,
            random_state_allowed=False,
            reason=reason,
            executor_requirements=["Do not train Stage 2 candidates until validation is repaired."],
        )

        return self._report(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            task_family=task_family,
            decision=ValidationDecision.BLOCKED,
            validation_strategy="blocked",
            splitter_plan=splitter_plan,
            reliable_score_expected=False,
            confidence=0.95,
            reason=reason,
            warnings=warnings,
            leakage_warnings=leakage_warnings or [],
            blocked_actions=blocked_actions or [],
        )

    def _report(
        self,
        *,
        run_id: str,
        stage: StageName,
        task_type: str,
        task_family: TaskFamily,
        decision: ValidationDecision,
        validation_strategy: str,
        splitter_plan: SplitterPlan,
        reliable_score_expected: bool,
        confidence: float,
        reason: str,
        warnings: List[ValidationWarning],
        leakage_warnings: List[str],
        blocked_actions: List[JsonDict],
        extra_audit: Optional[JsonDict] = None,
    ) -> ValidationStrategyReport:
        audit_checks = [
            {
                "check": "privacy_safe_context",
                "passed": True,
                "reason": "No forbidden private keys were present.",
            },
            {
                "check": "temporal_random_split_blocked",
                "passed": not splitter_plan.time_aware or splitter_plan.shuffle is False,
                "reason": "Temporal plans must not shuffle.",
            },
            {
                "check": "minority_class_fold_safety",
                "passed": True,
                "reason": "Classification folds are capped by minority support when class counts are available.",
            },
            {
                "check": "keeper_unchanged",
                "passed": True,
                "reason": "ValidationStrategyTool cannot mutate BestModelKeeper.",
            },
        ]

        if extra_audit:
            audit_checks.append(extra_audit)

        return ValidationStrategyReport(
            run_id=run_id,
            stage=stage,
            decision=decision,
            task_type=task_type,
            task_family=task_family,
            validation_strategy=validation_strategy,
            splitter_plan=splitter_plan,
            reliable_score_expected=reliable_score_expected,
            confidence=confidence,
            reason=reason,
            warnings=warnings,
            leakage_warnings=leakage_warnings,
            blocked_actions=blocked_actions,
            audit_checks=audit_checks,
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "validation_strategy_started",
                "validation_metadata_audited",
                "validation_splitter_selected",
                "validation_leakage_warnings_created",
                "validation_strategy_report_written",
                "validation_strategy_completed",
            ],
            keeper_safety={
                "can_promote_model": False,
                "can_export_model": False,
                "can_mutate_best_model_keeper": False,
                "promotion_rule": "BestModelKeeper only",
            },
        )


def run_tool(context: Mapping[str, Any], output_dir: Optional[str | Path] = None) -> JsonDict:
    tool = ValidationStrategyTool()
    report = tool.decide(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "JsonDict",
    "SplitterPlan",
    "SplitterType",
    "TaskFamily",
    "ValidationDecision",
    "ValidationRisk",
    "ValidationStrategyConfig",
    "ValidationStrategyReport",
    "ValidationStrategyTool",
    "ValidationWarning",
    "choose_safe_classification_folds",
    "class_balance_summary",
    "find_forbidden_context_keys",
    "infer_task_family",
    "parse_class_counts",
    "run_tool",
    "validate_privacy_safe_context",
]
