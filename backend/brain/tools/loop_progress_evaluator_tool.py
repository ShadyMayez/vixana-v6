"""
Vixana Brain V2 Loop Progress Evaluator Tool.

This module evaluates whether the current Brain V2 loop is making real progress
or blindly repeating.

It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates loop_progress_report.json.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple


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


class LoopProgressDecision(str, Enum):
    MEANINGFUL_PROGRESS = "meaningful_progress"
    WEAK_PROGRESS = "weak_progress"
    NO_PROGRESS = "no_progress"
    REGRESSION = "regression"
    TARGET_MET = "target_met"
    BLOCKED = "blocked"


class LoopProgressStatus(str, Enum):
    IMPROVING = "improving"
    STABLE = "stable"
    STUCK = "stuck"
    REGRESSED = "regressed"
    TARGET_MET = "target_met"
    BLOCKED = "blocked"


class ProgressSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    HIGH = "high"
    CRITICAL = "critical"


FORBIDDEN_CONTEXT_KEYS = {
    "raw_rows",
    "rows",
    "sample_rows",
    "samples",
    "raw_target_values",
    "target_values",
    "raw_predictions",
    "predictions",
    "validation_predictions",
    "test_predictions",
    "submission_predictions",
    "row_level_probabilities",
    "probabilities",
    "leaderboard_feedback",
    "public_lb",
    "private_lb",
    "raw_search_results",
    "raw_search_pages",
    "page_html",
    "html",
    "full_article",
    "full_text",
    "scraped_text",
    "page_text",
    "raw_stdout",
    "raw_stderr",
    "stdout",
    "stderr",
    "unredacted_stdout",
    "unredacted_stderr",
    "file_path",
    "filepath",
    "path",
    "absolute_path",
    "local_path",
    "dataset_filename",
    "filename",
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


SUSPICIOUS_VALUE_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)"),
    "absolute_path": re.compile(r"(/home/|/mnt/|/Users/|C:\\|D:\\|\\|/root/|/etc/|/var/|/usr/)"),
    "api_key_like": re.compile(r"(?i)(sk-|api[_-]?key|token|secret|password)"),
    "dataset_file_like": re.compile(r"(?i)(train\.csv|test\.csv|submission\.csv|\.parquet|\.xlsx|\.feather)"),
}


@dataclass(frozen=True)
class ProgressFinding:
    finding_id: str
    severity: ProgressSeverity
    summary: str
    evidence_label: str
    signal_type: str
    recommended_action: str
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class LoopProgressReport:
    run_id: str
    stage: StageName
    loop_iteration: int
    decision: LoopProgressDecision
    status: LoopProgressStatus
    reason: str
    confidence: float
    previous_best_score: Optional[float]
    current_best_score: Optional[float]
    target_score: Optional[float]
    improvement_delta: Optional[float]
    target_met: bool
    previous_candidate_count: int
    current_candidate_count: int
    new_candidate_count: int
    new_evidence_count: int
    new_context_repairs: List[str]
    repeated_action_count: int
    no_progress_streak: int
    meaningful_progress_signals: List[str]
    weak_progress_signals: List[str]
    no_progress_signals: List[str]
    regression_signals: List[str]
    context_quality_delta: JsonDict
    context_rot_delta: JsonDict
    validation_progress: JsonDict
    hpo_progress: JsonDict
    feature_ablation_progress: JsonDict
    budget_status: JsonDict
    safety_status: JsonDict
    findings: List[ProgressFinding]
    warnings: List[str]
    recommended_next_action: str
    blocked_actions: List[JsonDict]
    artifacts_to_write: List[str]
    expected_followup_artifacts: List[str]
    trace_events_to_write: List[str]
    privacy_check: JsonDict
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class LoopProgressEvaluatorConfig:
    default_artifact_name: str = "loop_progress_report.json"
    min_score_improvement: float = 0.0005
    regression_tolerance: float = -0.0005
    no_progress_warning_streak: int = 2
    no_progress_stop_streak: int = 3


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        try:
            return StageName("cross_stage")
        except Exception:
            return StageName("stage_1_data_reasoning")


def _stage_value(stage: Any) -> str:
    if isinstance(stage, Enum):
        return str(stage.value)
    return str(stage or "cross_stage")


def _safe_mapping(value: Any) -> JsonDict:
    if isinstance(value, Mapping):
        return dict(value)
    return {}


def _safe_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, set):
        return sorted(value, key=lambda x: str(x))
    return [value]


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(value)
    except Exception:
        return default


def _safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except Exception:
        return default


def _stable_id(*parts: Any) -> str:
    raw = "|".join(str(part) for part in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"progress_{digest}"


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
    return sorted(set(found))


def find_suspicious_values(payload: Any) -> List[str]:
    found: List[str] = []

    def walk(obj: Any, path: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                next_path = f"{path}.{key}" if path else str(key)
                walk(value, next_path)
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                walk(item, f"{path}[{idx}]")
        elif isinstance(obj, str):
            for pattern_name, pattern in SUSPICIOUS_VALUE_PATTERNS.items():
                if pattern.search(obj):
                    found.append(f"{path}:{pattern_name}")

    walk(payload)
    return sorted(set(found))


def validate_privacy_safe_context(context: Mapping[str, Any]) -> JsonDict:
    forbidden = find_forbidden_context_keys(context)
    suspicious = find_suspicious_values(context)
    return {
        "passed": not forbidden and not suspicious,
        "forbidden_keys": forbidden,
        "suspicious_values": suspicious,
    }


def get_report(context: Mapping[str, Any], key: str) -> JsonDict:
    return _safe_mapping(context.get(key))


def get_score(context: Mapping[str, Any], key: str) -> Optional[float]:
    direct = _safe_float(context.get(key))
    if direct is not None:
        return direct

    keeper = get_report(context, "best_model_keeper_summary") or get_report(context, "keeper_summary")
    aliases = {
        "previous_best_score": ["previous_best_score", "previous_score", "last_best_score"],
        "current_best_score": ["current_best_score", "best_score", "score", "validated_score"],
        "target_score": ["target_score", "target", "target_metric_value"],
    }

    for alias in aliases.get(key, []):
        value = _safe_float(keeper.get(alias))
        if value is not None:
            return value

    loop_state = get_report(context, "loop_state") or get_report(context, "previous_loop_state")
    for alias in aliases.get(key, []):
        value = _safe_float(loop_state.get(alias))
        if value is not None:
            return value

    return None


def get_loop_iteration(context: Mapping[str, Any]) -> int:
    loop_state = get_report(context, "loop_state") or get_report(context, "previous_loop_state")
    return _safe_int(context.get("loop_iteration", loop_state.get("loop_iteration", 0)), 0)


def get_previous_progress(context: Mapping[str, Any]) -> JsonDict:
    return get_report(context, "previous_loop_progress_report") or get_report(context, "loop_progress_report")


def get_candidate_counts(context: Mapping[str, Any]) -> Tuple[int, int, int]:
    previous_progress = get_previous_progress(context)
    keeper = get_report(context, "best_model_keeper_summary") or get_report(context, "keeper_summary")

    previous_count = max(
        _safe_int(context.get("previous_candidate_count"), 0),
        _safe_int(previous_progress.get("current_candidate_count"), 0),
        _safe_int(previous_progress.get("previous_candidate_count"), 0),
    )

    current_count = max(
        _safe_int(context.get("current_candidate_count"), 0),
        _safe_int(context.get("candidate_count"), 0),
        _safe_int(context.get("candidates_evaluated"), 0),
        _safe_int(keeper.get("candidate_count"), 0),
        _safe_int(keeper.get("evaluated_candidates"), 0),
        previous_count,
    )

    explicit_new = _safe_int(context.get("new_candidate_count"), -1)
    new_count = explicit_new if explicit_new >= 0 else max(0, current_count - previous_count)

    return previous_count, current_count, new_count


def get_new_evidence_count(context: Mapping[str, Any]) -> int:
    evidence_delta = _safe_mapping(context.get("evidence_delta"))
    explicit = _safe_int(context.get("new_evidence_count"), -1)
    if explicit >= 0:
        return explicit

    if evidence_delta:
        count = 0
        for value in evidence_delta.values():
            if isinstance(value, list):
                count += len(value)
            elif value:
                count += 1
        return count

    return 0


def get_context_repairs(context: Mapping[str, Any]) -> List[str]:
    repairs: List[str] = []
    for key in ["new_context_repairs", "context_repairs", "repairs_applied"]:
        for item in _safe_list(context.get(key)):
            if item:
                repairs.append(str(item))

    for report_key in ["context_budget_report", "context_isolation_report", "context_provenance_report", "context_rot_report"]:
        report = get_report(context, report_key)
        action = report.get("recommended_next_action") or report.get("decision")
        if action and str(action).lower() not in {"pass", "clean", "optimized"}:
            repairs.append(f"{report_key}:{action}")

    return sorted(set(repairs))


def get_repeated_action_count(context: Mapping[str, Any]) -> int:
    explicit = _safe_int(context.get("repeated_action_count"), -1)
    if explicit >= 0:
        return explicit

    previous_action = str(context.get("previous_action", "") or "").strip()
    current_action = str(context.get("current_action", context.get("requested_action", "")) or "").strip()
    previous_progress = get_previous_progress(context)

    previous_repeated = _safe_int(previous_progress.get("repeated_action_count"), 0)
    if previous_action and current_action and previous_action == current_action:
        return previous_repeated + 1
    return 0


def target_met_from_keeper(context: Mapping[str, Any], current_best_score: Optional[float], target_score: Optional[float]) -> bool:
    keeper = get_report(context, "best_model_keeper_summary") or get_report(context, "keeper_summary")

    if bool(keeper.get("target_met")) or bool(keeper.get("BestModelKeeper_target_met")):
        return True

    decision = str(keeper.get("decision", "") or "").lower()
    if decision in {"target_met", "stop_target_met"}:
        return True

    if current_best_score is not None and target_score is not None:
        return current_best_score >= target_score and bool(keeper.get("artifact_name") or keeper.get("source_artifact"))

    return False


def compute_context_quality_delta(context: Mapping[str, Any]) -> JsonDict:
    previous = get_report(context, "previous_context_quality_report")
    current = get_report(context, "context_quality_report")

    previous_score = _safe_float(previous.get("overall_score"), None)
    current_score = _safe_float(current.get("overall_score"), None)

    delta = None
    if previous_score is not None and current_score is not None:
        delta = round(current_score - previous_score, 6)

    return {
        "previous_overall_score": previous_score,
        "current_overall_score": current_score,
        "delta": delta,
        "improved": bool(delta is not None and delta > 0),
        "current_decision": current.get("decision", ""),
    }


def compute_context_rot_delta(context: Mapping[str, Any]) -> JsonDict:
    previous = get_report(context, "previous_context_rot_report")
    current = get_report(context, "context_rot_report")

    previous_types = set(str(x) for x in _safe_list(previous.get("rot_types_detected")))
    current_types = set(str(x) for x in _safe_list(current.get("rot_types_detected")))

    removed = sorted(previous_types - current_types)
    added = sorted(current_types - previous_types)

    return {
        "previous_rot_types": sorted(previous_types),
        "current_rot_types": sorted(current_types),
        "removed_rot_types": removed,
        "added_rot_types": added,
        "rot_removed": bool(removed and not added),
        "rot_worsened": bool(added),
        "current_decision": current.get("decision", ""),
    }


def summarize_status(context: Mapping[str, Any], key: str) -> JsonDict:
    report = get_report(context, key)
    if not report:
        return {"available": False}

    return {
        "available": True,
        "decision": report.get("decision", ""),
        "status": report.get("status", ""),
        "reason": report.get("reason", ""),
        "new_result": bool(report.get("new_result") or report.get("changed") or report.get("improved")),
        "warnings": report.get("warnings", []),
    }


def budget_exhausted(context: Mapping[str, Any]) -> bool:
    budget = get_report(context, "budget_status") or get_report(context, "loop_budget_status")
    return bool(
        context.get("budget_exhausted")
        or budget.get("budget_exhausted")
        or budget.get("loop_budget_exhausted")
        or str(budget.get("decision", "") or "").lower() in {"budget_exhausted", "stop_budget_exhausted"}
    )


def safety_blocked(context: Mapping[str, Any]) -> bool:
    safety = get_report(context, "safety_status")
    isolation = get_report(context, "context_isolation_report")
    return bool(
        safety.get("safety_blocked")
        or str(safety.get("decision", "") or "").lower() == "block"
        or str(isolation.get("decision", "") or "").lower() == "block"
        or isolation.get("critical_blockers")
    )


def make_finding(
    *,
    run_id: str,
    severity: ProgressSeverity,
    summary: str,
    evidence_label: str,
    signal_type: str,
    recommended_action: str,
    blocked_action: str = "",
) -> ProgressFinding:
    return ProgressFinding(
        finding_id=_stable_id(run_id, severity.value, evidence_label, signal_type, summary),
        severity=severity,
        summary=summary,
        evidence_label=evidence_label,
        signal_type=signal_type,
        recommended_action=recommended_action,
        blocked_action=blocked_action,
    )


def stage_continue_action(stage: Any) -> str:
    stage_text = _stage_value(stage)
    if stage_text == "stage_1_data_reasoning":
        return "continue_stage_1"
    if stage_text == "stage_2_modeling":
        return "continue_stage_2"
    if stage_text == "stage_3_advanced_lab":
        return "continue_stage_3"
    return "request_more_evidence"


def evaluate_progress(
    *,
    context: Mapping[str, Any],
    stage: StageName,
    config: LoopProgressEvaluatorConfig,
    privacy_check: Mapping[str, Any],
) -> Tuple[
    LoopProgressDecision,
    LoopProgressStatus,
    str,
    float,
    str,
    List[str],
    List[str],
    List[str],
    List[str],
    List[ProgressFinding],
    int,
]:
    run_id = str(context.get("run_id", "unknown_run"))

    previous_best_score = get_score(context, "previous_best_score")
    current_best_score = get_score(context, "current_best_score")
    target_score = get_score(context, "target_score")

    improvement_delta: Optional[float] = None
    if previous_best_score is not None and current_best_score is not None:
        improvement_delta = round(current_best_score - previous_best_score, 8)

    _, _, new_candidate_count = get_candidate_counts(context)
    new_evidence_count = get_new_evidence_count(context)
    new_context_repairs = get_context_repairs(context)
    repeated_action_count = get_repeated_action_count(context)
    previous_progress = get_previous_progress(context)
    previous_no_progress_streak = _safe_int(previous_progress.get("no_progress_streak"), 0)

    quality_delta = compute_context_quality_delta(context)
    rot_delta = compute_context_rot_delta(context)
    validation_status = summarize_status(context, "validation_strategy_status")
    hpo_status = summarize_status(context, "hpo_status")
    ablation_status = summarize_status(context, "feature_ablation_status")

    meaningful: List[str] = []
    weak: List[str] = []
    no_progress: List[str] = []
    regression: List[str] = []
    findings: List[ProgressFinding] = []

    if not privacy_check.get("passed", False):
        findings.append(make_finding(
            run_id=run_id,
            severity=ProgressSeverity.CRITICAL,
            summary="Progress evaluation blocked because raw/private context was detected.",
            evidence_label="privacy_check_failed",
            signal_type="blocked",
            recommended_action="stop_safety_blocked",
            blocked_action="evaluate_progress_with_raw_private_context",
        ))
        return (
            LoopProgressDecision.BLOCKED,
            LoopProgressStatus.BLOCKED,
            "Unsafe raw/private context blocks progress evaluation.",
            0.99,
            "stop_safety_blocked",
            meaningful,
            weak,
            ["privacy_blocked"],
            regression,
            findings,
            previous_no_progress_streak,
        )

    if safety_blocked(context):
        findings.append(make_finding(
            run_id=run_id,
            severity=ProgressSeverity.CRITICAL,
            summary="Progress evaluation blocked by safety status.",
            evidence_label="safety_blocked",
            signal_type="blocked",
            recommended_action="stop_safety_blocked",
            blocked_action="continue_after_safety_block",
        ))
        return (
            LoopProgressDecision.BLOCKED,
            LoopProgressStatus.BLOCKED,
            "Safety status blocks loop progress.",
            0.96,
            "stop_safety_blocked",
            meaningful,
            weak,
            ["safety_blocked"],
            regression,
            findings,
            previous_no_progress_streak,
        )

    target_met = target_met_from_keeper(context, current_best_score, target_score)
    if target_met:
        meaningful.append("BestModelKeeper_target_met")
        findings.append(make_finding(
            run_id=run_id,
            severity=ProgressSeverity.INFO,
            summary="Target met according to BestModelKeeper or keeper-backed target score.",
            evidence_label="target_met_from_keeper",
            signal_type="meaningful_progress",
            recommended_action="stop_target_met",
        ))
        return (
            LoopProgressDecision.TARGET_MET,
            LoopProgressStatus.TARGET_MET,
            "Target is met according to keeper-backed evidence.",
            0.95,
            "stop_target_met",
            meaningful,
            weak,
            no_progress,
            regression,
            findings,
            0,
        )

    if improvement_delta is not None:
        if improvement_delta > config.min_score_improvement:
            meaningful.append("validated_score_improved")
            findings.append(make_finding(
                run_id=run_id,
                severity=ProgressSeverity.INFO,
                summary=f"Validated best score improved by {improvement_delta}.",
                evidence_label="score_improvement",
                signal_type="meaningful_progress",
                recommended_action=stage_continue_action(stage),
            ))
        elif improvement_delta < config.regression_tolerance:
            regression.append("validated_score_regressed")
            findings.append(make_finding(
                run_id=run_id,
                severity=ProgressSeverity.HIGH,
                summary=f"Validated best score regressed by {improvement_delta}.",
                evidence_label="score_regression",
                signal_type="regression",
                recommended_action="retry_with_better_context",
            ))
        else:
            weak.append("score_stable_no_clear_improvement")

    if new_candidate_count > 0:
        meaningful.append("new_candidate_evaluated")
        findings.append(make_finding(
            run_id=run_id,
            severity=ProgressSeverity.INFO,
            summary=f"New candidate count: {new_candidate_count}.",
            evidence_label="new_candidate_count",
            signal_type="meaningful_progress",
            recommended_action=stage_continue_action(stage),
        ))

    if new_evidence_count > 0:
        meaningful.append("new_evidence_added")
        findings.append(make_finding(
            run_id=run_id,
            severity=ProgressSeverity.INFO,
            summary=f"New evidence count: {new_evidence_count}.",
            evidence_label="new_evidence_count",
            signal_type="meaningful_progress",
            recommended_action=stage_continue_action(stage),
        ))

    if quality_delta.get("improved"):
        meaningful.append("context_quality_improved")
    elif quality_delta.get("delta") is not None and quality_delta.get("delta", 0) <= 0:
        weak.append("context_quality_not_improving")

    if rot_delta.get("rot_removed"):
        meaningful.append("context_rot_removed")
    elif rot_delta.get("rot_worsened"):
        no_progress.append("context_rot_worsened")

    if new_context_repairs:
        weak.append("context_repairs_applied")

    if validation_status.get("new_result"):
        meaningful.append("validation_strategy_fixed_or_updated")

    if hpo_status.get("new_result"):
        meaningful.append("HPO_budget_used_with_valid_result")

    if ablation_status.get("new_result"):
        meaningful.append("feature_ablation_changed_plan")

    if repeated_action_count > 0:
        no_progress.append("same_action_repeated")

    if not meaningful and new_candidate_count == 0:
        no_progress.append("no_new_candidate")

    if not meaningful and new_evidence_count == 0:
        no_progress.append("no_new_evidence")

    if not meaningful and not new_context_repairs:
        no_progress.append("no_context_repair")

    if regression:
        streak = previous_no_progress_streak + 1
        return (
            LoopProgressDecision.REGRESSION,
            LoopProgressStatus.REGRESSED,
            "Best score regressed or evidence worsened.",
            0.88,
            "retry_with_better_context",
            sorted(set(meaningful)),
            sorted(set(weak)),
            sorted(set(no_progress)),
            sorted(set(regression)),
            findings,
            streak,
        )

    if meaningful:
        return (
            LoopProgressDecision.MEANINGFUL_PROGRESS,
            LoopProgressStatus.IMPROVING,
            "Loop made meaningful progress.",
            0.90,
            stage_continue_action(stage),
            sorted(set(meaningful)),
            sorted(set(weak)),
            sorted(set(no_progress)),
            sorted(set(regression)),
            findings,
            0,
        )

    if weak and (not no_progress or new_context_repairs):
        return (
            LoopProgressDecision.WEAK_PROGRESS,
            LoopProgressStatus.STABLE,
            "Loop made weak process progress but no validated score/candidate progress.",
            0.78,
            "continue_only_if_next_action_changes_strategy",
            sorted(set(meaningful)),
            sorted(set(weak)),
            sorted(set(no_progress)),
            sorted(set(regression)),
            findings,
            previous_no_progress_streak,
        )

    streak = previous_no_progress_streak + 1

    if budget_exhausted(context) and streak >= config.no_progress_warning_streak:
        action = "stop_budget_exhausted"
        status = LoopProgressStatus.STUCK
        reason = "No progress and budget appears exhausted."
        confidence = 0.86
    elif streak >= config.no_progress_stop_streak:
        action = "stop_budget_exhausted"
        status = LoopProgressStatus.STUCK
        reason = "No-progress streak reached stop threshold."
        confidence = 0.84
    elif streak >= config.no_progress_warning_streak:
        action = "request_more_evidence"
        status = LoopProgressStatus.STUCK
        reason = "No-progress streak requires new evidence or changed strategy."
        confidence = 0.80
    else:
        action = "retry_with_better_context"
        status = LoopProgressStatus.STABLE
        reason = "No meaningful progress detected; repair context or change strategy before retrying."
        confidence = 0.76

    findings.append(make_finding(
        run_id=run_id,
        severity=ProgressSeverity.WARNING if streak < config.no_progress_stop_streak else ProgressSeverity.HIGH,
        summary=reason,
        evidence_label=f"no_progress_streak={streak}",
        signal_type="no_progress",
        recommended_action=action,
        blocked_action="blind_retry_same_action" if repeated_action_count > 0 else "",
    ))

    return (
        LoopProgressDecision.NO_PROGRESS,
        status,
        reason,
        confidence,
        action,
        sorted(set(meaningful)),
        sorted(set(weak)),
        sorted(set(no_progress)),
        sorted(set(regression)),
        findings,
        streak,
    )


class LoopProgressEvaluatorTool:
    """Evaluate whether the current loop made real progress."""

    tool_name = "LoopProgressEvaluatorTool"

    def __init__(self, config: Optional[LoopProgressEvaluatorConfig] = None) -> None:
        self.config = config or LoopProgressEvaluatorConfig()

    def decide(self, context: Mapping[str, Any]) -> LoopProgressReport:
        return self.evaluate(context)

    def evaluate(self, context: Mapping[str, Any]) -> LoopProgressReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage") or context.get("active_stage") or context.get("current_stage") or "cross_stage")
        loop_iteration = get_loop_iteration(context) + 1

        previous_best_score = get_score(context, "previous_best_score")
        current_best_score = get_score(context, "current_best_score")
        target_score = get_score(context, "target_score")

        improvement_delta: Optional[float] = None
        if previous_best_score is not None and current_best_score is not None:
            improvement_delta = round(current_best_score - previous_best_score, 8)

        previous_candidate_count, current_candidate_count, new_candidate_count = get_candidate_counts(context)
        new_evidence_count = get_new_evidence_count(context)
        new_context_repairs = get_context_repairs(context)
        repeated_action_count = get_repeated_action_count(context)

        privacy_check = validate_privacy_safe_context(context)

        (
            decision,
            status,
            reason,
            confidence,
            recommended_next_action,
            meaningful_signals,
            weak_signals,
            no_progress_signals,
            regression_signals,
            findings,
            no_progress_streak_value,
        ) = evaluate_progress(
            context=context,
            stage=stage,
            config=self.config,
            privacy_check=privacy_check,
        )

        target_met = decision == LoopProgressDecision.TARGET_MET
        quality_delta = compute_context_quality_delta(context)
        rot_delta = compute_context_rot_delta(context)

        warnings = [
            finding.summary
            for finding in findings
            if finding.severity in {ProgressSeverity.WARNING, ProgressSeverity.HIGH, ProgressSeverity.CRITICAL}
        ]

        return LoopProgressReport(
            run_id=run_id,
            stage=stage,
            loop_iteration=loop_iteration,
            decision=decision,
            status=status,
            reason=reason,
            confidence=confidence,
            previous_best_score=previous_best_score,
            current_best_score=current_best_score,
            target_score=target_score,
            improvement_delta=improvement_delta,
            target_met=target_met,
            previous_candidate_count=previous_candidate_count,
            current_candidate_count=current_candidate_count,
            new_candidate_count=new_candidate_count,
            new_evidence_count=new_evidence_count,
            new_context_repairs=new_context_repairs,
            repeated_action_count=repeated_action_count,
            no_progress_streak=no_progress_streak_value,
            meaningful_progress_signals=meaningful_signals,
            weak_progress_signals=weak_signals,
            no_progress_signals=no_progress_signals,
            regression_signals=regression_signals,
            context_quality_delta=quality_delta,
            context_rot_delta=rot_delta,
            validation_progress=summarize_status(context, "validation_strategy_status"),
            hpo_progress=summarize_status(context, "hpo_status"),
            feature_ablation_progress=summarize_status(context, "feature_ablation_status"),
            budget_status=_safe_mapping(context.get("budget_status") or context.get("loop_budget_status")),
            safety_status=_safe_mapping(context.get("safety_status")),
            findings=findings,
            warnings=sorted(set(warnings)),
            recommended_next_action=recommended_next_action,
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "loop_state.json",
                "loop_termination_report.json",
                "context_quality_report.json",
                "context_rot_report.json",
                "model_comparison_report.json",
            ],
            trace_events_to_write=[
                "loop_progress_evaluator_started",
                "loop_progress_privacy_checked",
                "best_score_delta_checked",
                "candidate_delta_checked",
                "evidence_delta_checked",
                "context_quality_delta_checked",
                "context_rot_delta_checked",
                "repeated_action_checked",
                "no_progress_streak_updated",
                "keeper_safety_checked",
                "loop_progress_report_written",
                "loop_progress_evaluator_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: LoopProgressReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> LoopProgressReport:
        report = self.evaluate(context)
        self.save_report(report, output_dir)
        return report

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_loop_progress",
                "reason": "LoopProgressEvaluatorTool cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_loop_progress",
                "reason": "Loop progress cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_loop_progress",
                "reason": "Loop progress cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_loop_progress",
                "reason": "LoopProgressEvaluatorTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_loop_progress",
                "reason": "LoopProgressEvaluatorTool cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "blind_retry_same_action",
                "reason": "Repeating the same action without new evidence is not progress.",
                "risk": "high",
            },
            {
                "action": "trust_target_met_without_keeper",
                "reason": "Target met must come from BestModelKeeper-backed evidence.",
                "risk": "critical",
            },
            {
                "action": "evaluate_progress_with_raw_private_context",
                "reason": "Raw/private context must not enter progress evaluation.",
                "risk": "critical",
            },
        ]

    @staticmethod
    def _keeper_safety() -> JsonDict:
        return {
            "can_train_models": False,
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_best_model_keeper": False,
            "can_mutate_scores": False,
            "promotion_rule": "BestModelKeeper only",
        }


def run_tool(context: Mapping[str, Any], output_dir: Optional[str | Path] = None) -> JsonDict:
    tool = LoopProgressEvaluatorTool()
    report = tool.evaluate(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "LoopProgressDecision",
    "LoopProgressEvaluatorConfig",
    "LoopProgressEvaluatorTool",
    "LoopProgressReport",
    "LoopProgressStatus",
    "ProgressFinding",
    "ProgressSeverity",
    "budget_exhausted",
    "compute_context_quality_delta",
    "compute_context_rot_delta",
    "evaluate_progress",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "get_candidate_counts",
    "get_context_repairs",
    "get_new_evidence_count",
    "get_repeated_action_count",
    "get_score",
    "run_tool",
    "safety_blocked",
    "target_met_from_keeper",
    "validate_privacy_safe_context",
]
