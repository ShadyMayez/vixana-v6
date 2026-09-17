"""
Vixana Brain V2 Loop Termination Guard Tool.

This module decides whether Brain V2 should continue, stop, wait for evidence,
wait for user approval, or block safely.

It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates loop_termination_report.json.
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


class TerminationDecision(str, Enum):
    CONTINUE_LOOP = "continue_loop"
    STOP_TARGET_MET = "stop_target_met"
    STOP_BUDGET_EXHAUSTED = "stop_budget_exhausted"
    STOP_SAFETY_BLOCKED = "stop_safety_blocked"
    STOP_CONTEXT_ROT_BLOCKED = "stop_context_rot_blocked"
    STOP_STAGE_GATE_BLOCKED = "stop_stage_gate_blocked"
    WAIT_FOR_USER_APPROVAL = "wait_for_user_approval"
    REQUEST_MORE_EVIDENCE = "request_more_evidence"
    REPAIR_CONTEXT_THEN_CONTINUE = "repair_context_then_continue"


class TerminationSeverity(str, Enum):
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
class TerminationFinding:
    finding_id: str
    severity: TerminationSeverity
    summary: str
    evidence_label: str
    recommended_action: TerminationDecision
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class LoopTerminationReport:
    run_id: str
    stage: StageName
    loop_iteration: int
    decision: TerminationDecision
    should_stop: bool
    stop_reason: str
    reason: str
    confidence: float
    target_met: bool
    budget_exhausted: bool
    safety_blocked: bool
    context_rot_blocked: bool
    stage_gate_blocked: bool
    user_input_required: bool
    keeper_authority_ok: bool
    safe_high_value_action_remaining: bool
    no_progress_streak: int
    target_status: JsonDict
    budget_status: JsonDict
    safety_status: JsonDict
    context_quality_status: JsonDict
    context_rot_status: JsonDict
    stage_gate_status: JsonDict
    user_approval_status: JsonDict
    remaining_action_summary: JsonDict
    required_context_repairs: List[str]
    required_evidence: List[str]
    findings: List[TerminationFinding]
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
class LoopTerminationGuardConfig:
    default_artifact_name: str = "loop_termination_report.json"
    no_progress_stop_streak: int = 3
    no_progress_warning_streak: int = 2
    stage_3_min_candidates: int = 3


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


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
    return f"termination_{digest}"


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


def get_loop_iteration(context: Mapping[str, Any]) -> int:
    loop_state = get_report(context, "loop_state")
    progress = get_report(context, "loop_progress_report")
    return max(
        _safe_int(context.get("loop_iteration"), 0),
        _safe_int(loop_state.get("loop_iteration"), 0),
        _safe_int(progress.get("loop_iteration"), 0),
    )


def get_no_progress_streak(context: Mapping[str, Any]) -> int:
    progress = get_report(context, "loop_progress_report") or get_report(context, "progress_status")
    return max(
        _safe_int(context.get("no_progress_streak"), 0),
        _safe_int(progress.get("no_progress_streak"), 0),
    )


def keeper_target_met(context: Mapping[str, Any]) -> Tuple[bool, JsonDict]:
    keeper = get_report(context, "best_model_keeper_summary") or get_report(context, "keeper_summary")
    progress = get_report(context, "loop_progress_report")

    current_best = _safe_float(
        context.get("current_best_score", keeper.get("current_best_score", keeper.get("best_score")))
    )
    target_score = _safe_float(context.get("target_score", keeper.get("target_score")))

    artifact_exists = bool(
        keeper.get("artifact_name")
        or keeper.get("source_artifact")
        or keeper.get("validation_artifact")
        or keeper.get("best_model_artifact")
    )

    direct_keeper_target = bool(
        keeper.get("target_met")
        or keeper.get("BestModelKeeper_target_met")
        or str(keeper.get("decision", "")).lower() in {"target_met", "stop_target_met"}
    )

    progress_target = bool(progress.get("target_met")) and artifact_exists

    score_target = (
        current_best is not None
        and target_score is not None
        and current_best >= target_score
        and artifact_exists
    )

    target_met = bool(direct_keeper_target or progress_target or score_target)

    return target_met, {
        "target_met": target_met,
        "keeper_reports_target_met": direct_keeper_target,
        "progress_reports_target_met": progress_target,
        "score_meets_target_with_keeper_artifact": score_target,
        "current_best_score": current_best,
        "target_score": target_score,
        "keeper_artifact_present": artifact_exists,
        "keeper_authority_ok": artifact_exists or direct_keeper_target,
    }


def is_budget_exhausted(context: Mapping[str, Any]) -> Tuple[bool, JsonDict]:
    budget = get_report(context, "budget_status") or get_report(context, "loop_budget_status")
    progress = get_report(context, "loop_progress_report")

    exhausted = bool(
        context.get("budget_exhausted")
        or budget.get("budget_exhausted")
        or budget.get("loop_budget_exhausted")
        or progress.get("budget_exhausted")
        or str(budget.get("decision", "")).lower() in {"budget_exhausted", "stop_budget_exhausted"}
    )

    return exhausted, {
        "budget_exhausted": exhausted,
        "budget_decision": budget.get("decision", ""),
        "remaining_budget": budget.get("remaining_budget", budget.get("budget_remaining", None)),
        "loop_budget_exhausted": budget.get("loop_budget_exhausted", False),
    }


def is_safety_blocked(context: Mapping[str, Any], privacy_check: Mapping[str, Any]) -> Tuple[bool, JsonDict]:
    safety = get_report(context, "safety_status")
    isolation = get_report(context, "context_isolation_report")
    quality = get_report(context, "context_quality_report")
    provenance = get_report(context, "context_provenance_report")

    blockers = []

    if not privacy_check.get("passed", False):
        blockers.append("privacy_check_failed")

    if bool(safety.get("safety_blocked")) or str(safety.get("decision", "")).lower() == "block":
        blockers.append("safety_status_blocked")

    if str(isolation.get("decision", "")).lower() == "block":
        blockers.append("context_isolation_blocked")

    if str(quality.get("decision", "")).lower() == "block":
        blockers.append("context_quality_blocked")

    if str(provenance.get("decision", "")).lower() == "block":
        blockers.append("context_provenance_blocked")

    for report in [isolation, quality, provenance]:
        critical = report.get("critical_blockers")
        if isinstance(critical, list) and critical:
            blockers.extend(str(item) for item in critical)

    return bool(blockers), {
        "safety_blocked": bool(blockers),
        "blockers": sorted(set(blockers)),
        "safety_decision": safety.get("decision", ""),
        "isolation_decision": isolation.get("decision", ""),
        "quality_decision": quality.get("decision", ""),
        "provenance_decision": provenance.get("decision", ""),
    }


def is_context_rot_blocked(context: Mapping[str, Any]) -> Tuple[bool, JsonDict]:
    rot = get_report(context, "context_rot_report")
    rot_types = [str(item) for item in _safe_list(rot.get("rot_types_detected"))]
    decision = str(rot.get("decision", "")).lower()

    blocking_types = {
        "context_poisoning",
        "context_clash",
        "ContextRotType.CONTEXT_POISONING",
        "ContextRotType.CONTEXT_CLASH",
    }

    blocked = decision == "block" or any(item in blocking_types for item in rot_types)

    return blocked, {
        "context_rot_blocked": blocked,
        "decision": rot.get("decision", ""),
        "rot_types_detected": rot_types,
        "blocking_types": sorted(set(item for item in rot_types if item in blocking_types)),
    }


def is_stage_gate_blocked(context: Mapping[str, Any], stage: StageName) -> Tuple[bool, JsonDict]:
    requested = bool(
        context.get("stage_transition_requested")
        or context.get("stage_3_entry_requested")
        or str(context.get("requested_action", "")).lower() in {"enter_stage_3", "stage3", "stage_3"}
    )

    gate = get_report(context, "stage_3_gate_report") or get_report(context, "stage_gate_status")
    stage_text = _stage_value(stage)

    gate_passed = bool(
        gate.get("stage_3_gate_passed")
        or str(gate.get("decision", "")).lower() in {"pass", "allow", "allowed"}
        or context.get("stage_3_gate_passed")
    )
    stage_3_allowed = bool(
        gate.get("stage_3_allowed", True)
        and context.get("stage_3_allowed", True)
    )

    required = stage_text == "stage_3_advanced_lab" or requested
    blocked = bool(required and not (gate_passed and stage_3_allowed))

    return blocked, {
        "stage_gate_blocked": blocked,
        "stage_3_gate_required": required,
        "stage_3_gate_passed": gate_passed,
        "stage_3_allowed": stage_3_allowed,
        "gate_decision": gate.get("decision", ""),
    }


def is_user_input_required(context: Mapping[str, Any]) -> Tuple[bool, JsonDict]:
    approval = get_report(context, "user_approval_status")

    approval_required = bool(
        approval.get("approval_required")
        or context.get("local_action_required")
        or context.get("dependency_install_requested")
        or context.get("github_repo_intake_requested")
    )

    approved = bool(approval.get("approved") or context.get("user_approved"))

    user_confirmation_required = bool(
        context.get("user_confirmation_required")
        or approval.get("user_confirmation_required")
    )

    required = bool((approval_required and not approved) or user_confirmation_required)

    return required, {
        "user_input_required": required,
        "approval_required": approval_required,
        "approved": approved,
        "user_confirmation_required": user_confirmation_required,
    }


def has_safe_high_value_action_remaining(context: Mapping[str, Any], stage: StageName) -> Tuple[bool, JsonDict]:
    remaining = get_report(context, "remaining_action_summary")
    progress = get_report(context, "loop_progress_report")
    loop_state = get_report(context, "loop_state")

    explicit_remaining = context.get("safe_high_value_action_remaining")
    if explicit_remaining is not None:
        value = bool(explicit_remaining)
        return value, {
            "safe_high_value_action_remaining": value,
            "source": "explicit_context_flag",
        }

    actions = []
    for item in _safe_list(remaining.get("actions")):
        if item:
            actions.append(str(item))
    for item in _safe_list(remaining.get("safe_high_value_actions")):
        if item:
            actions.append(str(item))

    recommended = (
        remaining.get("recommended_next_action")
        or progress.get("recommended_next_action")
        or loop_state.get("recommended_next_action")
        or context.get("recommended_next_action")
        or ""
    )

    if recommended:
        actions.append(str(recommended))

    unsafe_stop_actions = {
        "stop_target_met",
        "stop_budget_exhausted",
        "stop_safety_blocked",
        "stop_context_rot_blocked",
        "stop_stage_gate_blocked",
    }

    safe_actions = [
        action
        for action in actions
        if action and action not in unsafe_stop_actions and not action.startswith("stop_")
    ]

    if safe_actions:
        return True, {
            "safe_high_value_action_remaining": True,
            "source": "remaining_action_summary_or_recommendation",
            "safe_actions": sorted(set(safe_actions)),
        }

    stage_text = _stage_value(stage)
    if stage_text in {"stage_1_data_reasoning", "stage_2_modeling", "stage_3_advanced_lab"}:
        return True, {
            "safe_high_value_action_remaining": True,
            "source": "stage_default_continue_possible",
            "safe_actions": [f"continue_{stage_text}"],
        }

    return False, {
        "safe_high_value_action_remaining": False,
        "source": "no_safe_action_found",
        "safe_actions": [],
    }


def make_finding(
    *,
    run_id: str,
    severity: TerminationSeverity,
    summary: str,
    evidence_label: str,
    recommended_action: TerminationDecision,
    blocked_action: str = "",
) -> TerminationFinding:
    return TerminationFinding(
        finding_id=_stable_id(run_id, severity.value, evidence_label, recommended_action.value, summary),
        severity=severity,
        summary=summary,
        evidence_label=evidence_label,
        recommended_action=recommended_action,
        blocked_action=blocked_action,
    )


def choose_termination_decision(
    *,
    context: Mapping[str, Any],
    stage: StageName,
    privacy_check: Mapping[str, Any],
    config: LoopTerminationGuardConfig,
) -> Tuple[
    TerminationDecision,
    bool,
    str,
    str,
    float,
    List[TerminationFinding],
    List[str],
    List[str],
    JsonDict,
]:
    run_id = str(context.get("run_id", "unknown_run"))
    findings: List[TerminationFinding] = []
    repairs: List[str] = []
    evidence: List[str] = []

    target_met, target_status = keeper_target_met(context)
    budget_done, budget_status = is_budget_exhausted(context)
    safety_blocked, safety_status = is_safety_blocked(context, privacy_check)
    rot_blocked, rot_status = is_context_rot_blocked(context)
    gate_blocked, gate_status = is_stage_gate_blocked(context, stage)
    user_required, user_status = is_user_input_required(context)
    high_value_remaining, remaining_status = has_safe_high_value_action_remaining(context, stage)
    streak = get_no_progress_streak(context)

    status_summary = {
        "target_status": target_status,
        "budget_status": budget_status,
        "safety_status": safety_status,
        "context_rot_status": rot_status,
        "stage_gate_status": gate_status,
        "user_approval_status": user_status,
        "remaining_action_summary": remaining_status,
    }

    if safety_blocked:
        findings.append(make_finding(
            run_id=run_id,
            severity=TerminationSeverity.CRITICAL,
            summary="Termination guard stopped the loop due to safety/privacy/isolation/provenance blocker.",
            evidence_label="safety_blocked",
            recommended_action=TerminationDecision.STOP_SAFETY_BLOCKED,
            blocked_action="continue_after_safety_block",
        ))
        return (
            TerminationDecision.STOP_SAFETY_BLOCKED,
            True,
            "safety_blocked",
            "Safety or privacy blocker prevents continuation.",
            0.98,
            findings,
            ["repair_safety_or_isolation_blocker", "remove_raw_private_data"],
            [],
            status_summary,
        )

    if rot_blocked:
        findings.append(make_finding(
            run_id=run_id,
            severity=TerminationSeverity.CRITICAL,
            summary="Termination guard stopped the loop due to unresolved context rot.",
            evidence_label="context_rot_blocked",
            recommended_action=TerminationDecision.STOP_CONTEXT_ROT_BLOCKED,
            blocked_action="continue_with_context_rot_blocker",
        ))
        return (
            TerminationDecision.STOP_CONTEXT_ROT_BLOCKED,
            True,
            "context_rot_blocked",
            "Context poisoning or context clash must be repaired before continuation.",
            0.96,
            findings,
            ["remove_poisoned_context", "resolve_context_clash", "recompile_context"],
            [],
            status_summary,
        )

    if gate_blocked:
        findings.append(make_finding(
            run_id=run_id,
            severity=TerminationSeverity.CRITICAL,
            summary="Termination guard blocked Stage 3 continuation/entry because gate evidence is missing.",
            evidence_label="stage_gate_blocked",
            recommended_action=TerminationDecision.STOP_STAGE_GATE_BLOCKED,
            blocked_action="enter_or_continue_stage_3_without_gate",
        ))
        return (
            TerminationDecision.STOP_STAGE_GATE_BLOCKED,
            True,
            "stage_gate_blocked",
            "Stage 3 requires gate evidence before continuation.",
            0.95,
            findings,
            [],
            ["stage_3_gate_report"],
            status_summary,
        )

    if user_required:
        findings.append(make_finding(
            run_id=run_id,
            severity=TerminationSeverity.HIGH,
            summary="Termination guard is waiting for user approval or user confirmation.",
            evidence_label="user_input_required",
            recommended_action=TerminationDecision.WAIT_FOR_USER_APPROVAL,
        ))
        return (
            TerminationDecision.WAIT_FOR_USER_APPROVAL,
            False,
            "",
            "User approval or confirmation is required before continuing.",
            0.92,
            findings,
            [],
            ["user_approval_record"],
            status_summary,
        )

    if target_met:
        findings.append(make_finding(
            run_id=run_id,
            severity=TerminationSeverity.INFO,
            summary="Termination guard stopped because BestModelKeeper-backed target met evidence exists.",
            evidence_label="BestModelKeeper_target_met",
            recommended_action=TerminationDecision.STOP_TARGET_MET,
        ))
        return (
            TerminationDecision.STOP_TARGET_MET,
            True,
            "target_met",
            "Target met according to BestModelKeeper-backed evidence.",
            0.95,
            findings,
            [],
            [],
            status_summary,
        )

    if budget_done and not high_value_remaining:
        findings.append(make_finding(
            run_id=run_id,
            severity=TerminationSeverity.HIGH,
            summary="Termination guard stopped because budget is exhausted and no safe high-value action remains.",
            evidence_label="budget_exhausted_no_safe_action",
            recommended_action=TerminationDecision.STOP_BUDGET_EXHAUSTED,
        ))
        return (
            TerminationDecision.STOP_BUDGET_EXHAUSTED,
            True,
            "budget_exhausted",
            "Budget exhausted and no safe high-value action remains.",
            0.88,
            findings,
            [],
            [],
            status_summary,
        )

    if streak >= config.no_progress_stop_streak and not high_value_remaining:
        findings.append(make_finding(
            run_id=run_id,
            severity=TerminationSeverity.HIGH,
            summary="Termination guard stopped because no-progress streak reached stop threshold.",
            evidence_label=f"no_progress_streak={streak}",
            recommended_action=TerminationDecision.STOP_BUDGET_EXHAUSTED,
            blocked_action="blind_retry_same_action",
        ))
        return (
            TerminationDecision.STOP_BUDGET_EXHAUSTED,
            True,
            "no_progress_limit",
            "No-progress streak reached stop threshold and no safe high-value action remains.",
            0.84,
            findings,
            [],
            [],
            status_summary,
        )

    quality = get_report(context, "context_quality_report")
    if str(quality.get("decision", "")).lower() in {"repair", "pass_with_warnings"}:
        findings.append(make_finding(
            run_id=run_id,
            severity=TerminationSeverity.WARNING,
            summary="Termination guard recommends context repair before continuing.",
            evidence_label="context_quality_repair_needed",
            recommended_action=TerminationDecision.REPAIR_CONTEXT_THEN_CONTINUE,
        ))
        return (
            TerminationDecision.REPAIR_CONTEXT_THEN_CONTINUE,
            False,
            "",
            "Context repair is recommended before continuing.",
            0.82,
            findings,
            ["repair_context_then_recompile"],
            [],
            status_summary,
        )

    if streak >= config.no_progress_warning_streak:
        findings.append(make_finding(
            run_id=run_id,
            severity=TerminationSeverity.WARNING,
            summary="Termination guard requests more evidence because no-progress streak is high.",
            evidence_label=f"no_progress_streak={streak}",
            recommended_action=TerminationDecision.REQUEST_MORE_EVIDENCE,
            blocked_action="blind_retry_same_action",
        ))
        return (
            TerminationDecision.REQUEST_MORE_EVIDENCE,
            False,
            "",
            "More evidence or a changed strategy is needed before repeating.",
            0.80,
            findings,
            [],
            ["new_evidence_or_changed_strategy"],
            status_summary,
        )

    return (
        TerminationDecision.CONTINUE_LOOP,
        False,
        "",
        "No termination condition is active; the loop can continue.",
        0.86,
        findings,
        repairs,
        evidence,
        status_summary,
    )


class LoopTerminationGuardTool:
    """Create loop_termination_report.json."""

    tool_name = "LoopTerminationGuardTool"

    def __init__(self, config: Optional[LoopTerminationGuardConfig] = None) -> None:
        self.config = config or LoopTerminationGuardConfig()

    def decide(self, context: Mapping[str, Any]) -> LoopTerminationReport:
        return self.guard(context)

    def guard(self, context: Mapping[str, Any]) -> LoopTerminationReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage") or context.get("active_stage") or context.get("current_stage") or "cross_stage")
        loop_iteration = get_loop_iteration(context)

        privacy_check = validate_privacy_safe_context(context)

        (
            decision,
            should_stop,
            stop_reason,
            reason,
            confidence,
            findings,
            required_repairs,
            required_evidence,
            status_summary,
        ) = choose_termination_decision(
            context=context,
            stage=stage,
            privacy_check=privacy_check,
            config=self.config,
        )

        target_status = status_summary["target_status"]
        budget_status = status_summary["budget_status"]
        safety_status = status_summary["safety_status"]
        rot_status = status_summary["context_rot_status"]
        gate_status = status_summary["stage_gate_status"]
        user_status = status_summary["user_approval_status"]
        remaining_status = status_summary["remaining_action_summary"]

        warnings = [
            finding.summary
            for finding in findings
            if finding.severity in {TerminationSeverity.WARNING, TerminationSeverity.HIGH, TerminationSeverity.CRITICAL}
        ]

        return LoopTerminationReport(
            run_id=run_id,
            stage=stage,
            loop_iteration=loop_iteration,
            decision=decision,
            should_stop=should_stop,
            stop_reason=stop_reason,
            reason=reason,
            confidence=confidence,
            target_met=bool(target_status.get("target_met")),
            budget_exhausted=bool(budget_status.get("budget_exhausted")),
            safety_blocked=bool(safety_status.get("safety_blocked")),
            context_rot_blocked=bool(rot_status.get("context_rot_blocked")),
            stage_gate_blocked=bool(gate_status.get("stage_gate_blocked")),
            user_input_required=bool(user_status.get("user_input_required")),
            keeper_authority_ok=bool(target_status.get("keeper_authority_ok", True)),
            safe_high_value_action_remaining=bool(remaining_status.get("safe_high_value_action_remaining")),
            no_progress_streak=get_no_progress_streak(context),
            target_status=target_status,
            budget_status=budget_status,
            safety_status=safety_status,
            context_quality_status=self._summarize_report(context, "context_quality_report"),
            context_rot_status=rot_status,
            stage_gate_status=gate_status,
            user_approval_status=user_status,
            remaining_action_summary=remaining_status,
            required_context_repairs=sorted(set(required_repairs)),
            required_evidence=sorted(set(required_evidence)),
            findings=findings,
            warnings=sorted(set(warnings)),
            recommended_next_action=decision.value,
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "loop_state.json",
                "loop_progress_report.json",
                "context_quality_report.json",
                "context_rot_report.json",
                "final_report.json",
            ],
            trace_events_to_write=[
                "loop_termination_guard_started",
                "termination_privacy_checked",
                "target_met_checked_from_keeper",
                "budget_exhaustion_checked",
                "safety_status_checked",
                "context_rot_blocker_checked",
                "stage_gate_status_checked",
                "user_approval_status_checked",
                "safe_remaining_action_checked",
                "termination_decision_created",
                "keeper_safety_checked",
                "loop_termination_report_written",
                "loop_termination_guard_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: LoopTerminationReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> LoopTerminationReport:
        report = self.guard(context)
        self.save_report(report, output_dir)
        return report

    @staticmethod
    def _summarize_report(context: Mapping[str, Any], key: str) -> JsonDict:
        report = get_report(context, key)
        if not report:
            return {"available": False}
        return {
            "available": True,
            "decision": report.get("decision", ""),
            "reason": report.get("reason", ""),
            "recommended_next_action": report.get("recommended_next_action", ""),
            "warnings": report.get("warnings", []),
            "critical_blockers": report.get("critical_blockers", []),
        }

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_loop_termination",
                "reason": "LoopTerminationGuardTool cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_loop_termination",
                "reason": "Loop termination cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_loop_termination",
                "reason": "Loop termination cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_loop_termination",
                "reason": "LoopTerminationGuardTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_loop_termination",
                "reason": "LoopTerminationGuardTool cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "trust_target_met_without_keeper",
                "reason": "Target met must come from BestModelKeeper-backed evidence.",
                "risk": "critical",
            },
            {
                "action": "continue_after_safety_block",
                "reason": "Safety blockers must stop or repair the loop.",
                "risk": "critical",
            },
            {
                "action": "continue_with_context_rot_blocker",
                "reason": "Context poisoning/clash must stop or repair the loop.",
                "risk": "critical",
            },
            {
                "action": "enter_or_continue_stage_3_without_gate",
                "reason": "Stage 3 requires gate evidence.",
                "risk": "critical",
            },
            {
                "action": "blind_retry_same_action",
                "reason": "Repeated no-progress loops must not continue blindly.",
                "risk": "high",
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
    tool = LoopTerminationGuardTool()
    report = tool.guard(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "LoopTerminationGuardConfig",
    "LoopTerminationGuardTool",
    "LoopTerminationReport",
    "TerminationDecision",
    "TerminationFinding",
    "TerminationSeverity",
    "choose_termination_decision",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "get_no_progress_streak",
    "has_safe_high_value_action_remaining",
    "is_budget_exhausted",
    "is_context_rot_blocked",
    "is_safety_blocked",
    "is_stage_gate_blocked",
    "is_user_input_required",
    "keeper_target_met",
    "run_tool",
    "validate_privacy_safe_context",
]
