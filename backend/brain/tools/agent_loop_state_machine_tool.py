"""
Vixana Brain V2 Agent Loop State Machine Tool.

This module creates and updates loop_state.json.

It controls safe loop decisions for Context Engineering and Loop Engineering:
write -> select -> compress -> isolate -> compile -> evaluate -> update.

It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates loop_state.json.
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


class LoopDecision(str, Enum):
    CONTINUE_STAGE_1 = "continue_stage_1"
    CONTINUE_STAGE_2 = "continue_stage_2"
    CONTINUE_STAGE_3 = "continue_stage_3"
    RETRY_WITH_BETTER_CONTEXT = "retry_with_better_context"
    COMPRESS_CONTEXT = "compress_context"
    REMOVE_POISONED_CONTEXT = "remove_poisoned_context"
    RESOLVE_CONTEXT_CLASH = "resolve_context_clash"
    REQUEST_MORE_EVIDENCE = "request_more_evidence"
    REQUEST_USER_APPROVAL = "request_user_approval"
    LOOP_TO_STAGE_1 = "loop_to_stage_1"
    ENTER_STAGE_3 = "enter_stage_3"
    STOP_TARGET_MET = "stop_target_met"
    STOP_BUDGET_EXHAUSTED = "stop_budget_exhausted"
    STOP_SAFETY_BLOCKED = "stop_safety_blocked"


class LoopStatus(str, Enum):
    ACTIVE = "active"
    REPAIR_REQUIRED = "repair_required"
    WAITING_FOR_EVIDENCE = "waiting_for_evidence"
    WAITING_FOR_USER_APPROVAL = "waiting_for_user_approval"
    STAGE_TRANSITION_RECOMMENDED = "stage_transition_recommended"
    STOPPED = "stopped"
    BLOCKED = "blocked"


class LoopSeverity(str, Enum):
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
    "absolute_path": re.compile(r"(/home/|/mnt/|/Users/|C:\\|D:\\|\\|/root/|/etc/|/var|/usr/)"),
    "api_key_like": re.compile(r"(?i)(sk-|api[_-]?key|token|secret|password)"),
    "dataset_file_like": re.compile(r"(?i)(train\.csv|test\.csv|submission\.csv|\.parquet|\.xlsx|\.feather)"),
}


@dataclass(frozen=True)
class LoopFinding:
    finding_id: str
    severity: LoopSeverity
    summary: str
    evidence_label: str
    recommended_action: LoopDecision
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class LoopStateReport:
    run_id: str
    loop_state_id: str
    active_stage: StageName
    next_stage: StageName
    active_objective: str
    loop_iteration: int
    previous_action: str
    requested_action: str
    current_decision: LoopDecision
    recommended_next_action: str
    status: LoopStatus
    reason: str
    confidence: float
    evidence_delta: JsonDict
    context_quality_status: JsonDict
    context_rot_status: JsonDict
    context_isolation_status: JsonDict
    context_budget_status: JsonDict
    context_provenance_status: JsonDict
    best_model_keeper_summary: JsonDict
    budget_status: JsonDict
    stage_gate_status: JsonDict
    safety_status: JsonDict
    user_approval_status: JsonDict
    progress_status: JsonDict
    required_context_repairs: List[str]
    required_evidence: List[str]
    stop_reason: str
    findings: List[LoopFinding]
    warnings: List[str]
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
class AgentLoopStateMachineConfig:
    default_artifact_name: str = "loop_state.json"
    no_progress_warning_streak: int = 2
    no_progress_stop_streak: int = 3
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


def _clean_text(value: Any, max_len: int = 320) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def _safe_mapping(value: Any) -> JsonDict:
    if isinstance(value, Mapping):
        return dict(value)
    return {}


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


def _stable_id(*parts: Any) -> str:
    raw = "|".join(str(part) for part in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"loop_{digest}"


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


def normalize_requested_action(value: Any) -> str:
    text = str(value or "").strip().lower()
    aliases = {
        "stage3": "enter_stage_3",
        "stage_3": "enter_stage_3",
        "enter advanced": "enter_stage_3",
        "advanced lab": "enter_stage_3",
        "retry": "retry_with_better_context",
        "repair": "retry_with_better_context",
        "compress": "compress_context",
        "continue": "",
        "stop": "",
    }
    return aliases.get(text, text)


def get_report(context: Mapping[str, Any], key: str) -> JsonDict:
    return _safe_mapping(context.get(key))


def report_decision(report: Mapping[str, Any]) -> str:
    return str(report.get("decision", "") or "").lower()


def report_has_critical_blockers(report: Mapping[str, Any]) -> bool:
    blockers = report.get("critical_blockers") or report.get("blocked_actions") or []
    if isinstance(blockers, list) and blockers:
        return True
    decision = report_decision(report)
    return decision == "block"


def quality_low(report: Mapping[str, Any]) -> bool:
    if not report:
        return False
    decision = report_decision(report)
    if decision in {"repair", "block"}:
        return True
    scores = _safe_mapping(report.get("scores"))
    isolation = _safe_float(scores.get("isolation"), 1.0)
    provenance = _safe_float(scores.get("provenance"), 1.0)
    relevance = _safe_float(scores.get("relevance"), 1.0)
    sufficiency = _safe_float(scores.get("sufficiency"), 1.0)
    return isolation < 0.90 or provenance < 0.85 or relevance < 0.70 or sufficiency < 0.70


def rot_types(report: Mapping[str, Any]) -> List[str]:
    values = report.get("rot_types_detected") or report.get("context_rot_risks") or []
    if isinstance(values, list):
        return [str(v.value if isinstance(v, Enum) else v) for v in values]
    return []


def has_rot(report: Mapping[str, Any], rot_type: str) -> bool:
    return rot_type in rot_types(report)


def stage_3_gate_passed(context: Mapping[str, Any]) -> bool:
    report = get_report(context, "stage_3_gate_report") or get_report(context, "stage_gate_status")
    if report:
        if bool(report.get("stage_3_gate_passed")) and bool(report.get("stage_3_allowed", True)):
            return True
        if str(report.get("decision", "")).lower() in {"pass", "allow", "allowed"}:
            return True
    return bool(context.get("stage_3_gate_passed")) and bool(context.get("stage_3_allowed", True))


def target_met_from_keeper(context: Mapping[str, Any]) -> bool:
    keeper = get_report(context, "best_model_keeper_summary")
    if not keeper:
        keeper = get_report(context, "keeper_summary")

    if bool(keeper.get("target_met")) or bool(keeper.get("BestModelKeeper_target_met")):
        return True

    decision = str(keeper.get("decision", "") or "").lower()
    if decision in {"target_met", "stop_target_met"}:
        return True

    return False


def budget_exhausted(context: Mapping[str, Any]) -> bool:
    budget = get_report(context, "budget_status") or get_report(context, "loop_budget_status")
    if bool(budget.get("budget_exhausted")) or bool(budget.get("loop_budget_exhausted")):
        return True
    if str(budget.get("decision", "") or "").lower() in {"budget_exhausted", "stop_budget_exhausted"}:
        return True
    return bool(context.get("budget_exhausted"))


def needs_user_approval(context: Mapping[str, Any]) -> bool:
    approval = get_report(context, "user_approval_status")
    if bool(approval.get("approval_required")) and not bool(approval.get("approved")):
        return True

    if bool(context.get("local_action_required")) or bool(context.get("dependency_install_requested")) or bool(context.get("github_repo_intake_requested")):
        return not bool(context.get("user_approved"))

    return False


def no_progress_streak(context: Mapping[str, Any]) -> int:
    progress = get_report(context, "progress_status") or get_report(context, "loop_progress_report")
    return _safe_int(
        progress.get("no_progress_streak", context.get("no_progress_streak", 0)),
        default=0,
    )


def candidates_evaluated(context: Mapping[str, Any]) -> int:
    progress = get_report(context, "progress_status") or get_report(context, "loop_progress_report")
    keeper = get_report(context, "best_model_keeper_summary")
    return max(
        _safe_int(context.get("candidate_count"), 0),
        _safe_int(context.get("candidates_evaluated"), 0),
        _safe_int(progress.get("new_candidate_count"), 0),
        _safe_int(progress.get("total_candidate_count"), 0),
        _safe_int(keeper.get("candidate_count"), 0),
        _safe_int(keeper.get("evaluated_candidates"), 0),
    )


def stage_transition_requested(context: Mapping[str, Any], requested_action: str) -> bool:
    return requested_action == LoopDecision.ENTER_STAGE_3.value or bool(context.get("stage_transition_requested"))


def make_finding(
    *,
    run_id: str,
    severity: LoopSeverity,
    summary: str,
    evidence_label: str,
    recommended_action: LoopDecision,
    blocked_action: str = "",
) -> LoopFinding:
    return LoopFinding(
        finding_id=_stable_id(run_id, severity.value, summary, evidence_label, recommended_action.value),
        severity=severity,
        summary=summary,
        evidence_label=evidence_label,
        recommended_action=recommended_action,
        blocked_action=blocked_action,
    )


def choose_loop_decision(
    *,
    context: Mapping[str, Any],
    stage: StageName,
    requested_action: str,
    privacy_check: Mapping[str, Any],
    config: AgentLoopStateMachineConfig,
) -> Tuple[LoopDecision, StageName, LoopStatus, str, List[LoopFinding], List[str], List[str], str, float]:
    run_id = str(context.get("run_id", "unknown_run"))
    findings: List[LoopFinding] = []
    repairs: List[str] = []
    required_evidence: List[str] = []
    stop_reason = ""
    next_stage = stage

    quality = get_report(context, "context_quality_report")
    rot = get_report(context, "context_rot_report")
    isolation = get_report(context, "context_isolation_report")
    provenance = get_report(context, "context_provenance_report")

    safety_status = get_report(context, "safety_status")
    safety_blocked = bool(safety_status.get("safety_blocked")) or str(safety_status.get("decision", "")).lower() == "block"

    if not privacy_check.get("passed", False):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.CRITICAL,
                summary="Loop state blocked because raw/private context was detected.",
                evidence_label="privacy_check_failed",
                recommended_action=LoopDecision.STOP_SAFETY_BLOCKED,
                blocked_action="continue_with_raw_private_context",
            )
        )
        return (
            LoopDecision.STOP_SAFETY_BLOCKED,
            stage,
            LoopStatus.BLOCKED,
            "Raw/private context detected.",
            findings,
            ["run_context_isolation_guard", "remove_raw_private_data"],
            [],
            "privacy_blocked",
            0.99,
        )

    if safety_blocked or report_has_critical_blockers(isolation):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.CRITICAL,
                summary="Loop state blocked by safety or isolation report.",
                evidence_label="safety_or_isolation_block",
                recommended_action=LoopDecision.STOP_SAFETY_BLOCKED,
                blocked_action="continue_after_safety_block",
            )
        )
        return (
            LoopDecision.STOP_SAFETY_BLOCKED,
            stage,
            LoopStatus.BLOCKED,
            "Safety or isolation blocker exists.",
            findings,
            ["repair_safety_or_isolation_blocker"],
            [],
            "safety_blocked",
            0.97,
        )

    if has_rot(rot, "context_poisoning"):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.CRITICAL,
                summary="Context poisoning detected.",
                evidence_label="context_poisoning",
                recommended_action=LoopDecision.REMOVE_POISONED_CONTEXT,
                blocked_action="continue_with_context_poisoning",
            )
        )
        return (
            LoopDecision.REMOVE_POISONED_CONTEXT,
            stage,
            LoopStatus.REPAIR_REQUIRED,
            "Context poisoning must be removed or revalidated before continuing.",
            findings,
            ["remove_poisoned_context", "rebuild_provenance_ledger", "recompile_context"],
            [],
            "",
            0.94,
        )

    if has_rot(rot, "context_clash"):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.CRITICAL,
                summary="Context clash detected.",
                evidence_label="context_clash",
                recommended_action=LoopDecision.RESOLVE_CONTEXT_CLASH,
                blocked_action="continue_with_context_clash",
            )
        )
        return (
            LoopDecision.RESOLVE_CONTEXT_CLASH,
            stage,
            LoopStatus.REPAIR_REQUIRED,
            "Contradictory context must be resolved before continuing.",
            findings,
            ["resolve_context_clash", "run_evidence_ledger_audit", "recompile_context"],
            [],
            "",
            0.93,
        )

    if target_met_from_keeper(context):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.INFO,
                summary="Target met according to BestModelKeeper summary.",
                evidence_label="BestModelKeeper_target_met",
                recommended_action=LoopDecision.STOP_TARGET_MET,
            )
        )
        return (
            LoopDecision.STOP_TARGET_MET,
            stage,
            LoopStatus.STOPPED,
            "BestModelKeeper reports target met.",
            findings,
            [],
            [],
            "target_met",
            0.95,
        )

    if needs_user_approval(context):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.HIGH,
                summary="User approval is required before local mutation or external/local action.",
                evidence_label="user_approval_required",
                recommended_action=LoopDecision.REQUEST_USER_APPROVAL,
            )
        )
        return (
            LoopDecision.REQUEST_USER_APPROVAL,
            stage,
            LoopStatus.WAITING_FOR_USER_APPROVAL,
            "User approval required.",
            findings,
            [],
            ["user_approval_record"],
            "",
            0.92,
        )

    if report_has_critical_blockers(provenance):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.CRITICAL,
                summary="Critical provenance blocker exists.",
                evidence_label="provenance_blocker",
                recommended_action=LoopDecision.RETRY_WITH_BETTER_CONTEXT,
                blocked_action="trust_unproven_context",
            )
        )
        return (
            LoopDecision.RETRY_WITH_BETTER_CONTEXT,
            stage,
            LoopStatus.REPAIR_REQUIRED,
            "Provenance must be fixed before continuing.",
            findings,
            ["rebuild_provenance_ledger", "remove_unproven_claims", "recompile_context"],
            [],
            "",
            0.90,
        )

    if quality_low(quality):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.HIGH,
                summary="Context quality is below the safe threshold.",
                evidence_label="context_quality_low",
                recommended_action=LoopDecision.RETRY_WITH_BETTER_CONTEXT,
            )
        )
        return (
            LoopDecision.RETRY_WITH_BETTER_CONTEXT,
            stage,
            LoopStatus.REPAIR_REQUIRED,
            "Context quality requires repair before the next loop.",
            findings,
            [
                "rebuild_context_manifest",
                "optimize_context_budget",
                "run_context_isolation_guard",
                "rebuild_provenance_ledger",
                "recompile_context",
                "rescore_context_quality",
            ],
            [],
            "",
            0.88,
        )

    if has_rot(rot, "context_distraction"):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.WARNING,
                summary="Context distraction detected.",
                evidence_label="context_distraction",
                recommended_action=LoopDecision.COMPRESS_CONTEXT,
            )
        )
        return (
            LoopDecision.COMPRESS_CONTEXT,
            stage,
            LoopStatus.REPAIR_REQUIRED,
            "Context should be compressed or deduplicated.",
            findings,
            ["compress_context", "deduplicate_context", "recompile_context"],
            [],
            "",
            0.84,
        )

    if has_rot(rot, "context_confusion"):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.WARNING,
                summary="Context confusion detected.",
                evidence_label="context_confusion",
                recommended_action=LoopDecision.RETRY_WITH_BETTER_CONTEXT,
            )
        )
        return (
            LoopDecision.RETRY_WITH_BETTER_CONTEXT,
            stage,
            LoopStatus.REPAIR_REQUIRED,
            "Context should be recompiled for one stage, role, and objective.",
            findings,
            ["recompile_role_specific_context", "define_one_active_objective"],
            [],
            "",
            0.83,
        )

    if stage_transition_requested(context, requested_action):
        if _stage_value(stage) != "stage_2_modeling":
            findings.append(
                make_finding(
                    run_id=run_id,
                    severity=LoopSeverity.HIGH,
                    summary="Stage 3 can only be entered from Stage 2.",
                    evidence_label="invalid_stage_3_transition_source",
                    recommended_action=LoopDecision.LOOP_TO_STAGE_1,
                    blocked_action="enter_stage_3_from_wrong_stage",
                )
            )
            return (
                LoopDecision.LOOP_TO_STAGE_1,
                StageName.STAGE_1_DATA_REASONING,
                LoopStatus.REPAIR_REQUIRED,
                "Stage transition request is invalid from current stage.",
                findings,
                ["return_to_stage_1_or_stage_2_policy_check"],
                [],
                "",
                0.84,
            )

        if candidates_evaluated(context) < config.stage_3_min_candidates:
            findings.append(
                make_finding(
                    run_id=run_id,
                    severity=LoopSeverity.HIGH,
                    summary="Stage 3 blocked because fewer than 3 candidates were evaluated.",
                    evidence_label="stage_3_candidate_count_too_low",
                    recommended_action=LoopDecision.CONTINUE_STAGE_2,
                    blocked_action="enter_stage_3_too_early",
                )
            )
            return (
                LoopDecision.CONTINUE_STAGE_2,
                stage,
                LoopStatus.ACTIVE,
                "Continue Stage 2 before Stage 3 escalation.",
                findings,
                [],
                ["at_least_3_validated_candidates"],
                "",
                0.88,
            )

        if not stage_3_gate_passed(context):
            findings.append(
                make_finding(
                    run_id=run_id,
                    severity=LoopSeverity.CRITICAL,
                    summary="Stage 3 blocked because Stage 3 gate has not passed.",
                    evidence_label="stage_3_gate_missing",
                    recommended_action=LoopDecision.REQUEST_MORE_EVIDENCE,
                    blocked_action="enter_stage_3_without_gate",
                )
            )
            return (
                LoopDecision.REQUEST_MORE_EVIDENCE,
                stage,
                LoopStatus.WAITING_FOR_EVIDENCE,
                "Stage 3 gate evidence is required.",
                findings,
                [],
                ["stage_3_gate_report"],
                "",
                0.95,
            )

        next_stage = StageName.STAGE_3_ADVANCED_LAB
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.INFO,
                summary="Stage 3 entry is allowed by gate evidence.",
                evidence_label="stage_3_gate_passed",
                recommended_action=LoopDecision.ENTER_STAGE_3,
            )
        )
        return (
            LoopDecision.ENTER_STAGE_3,
            next_stage,
            LoopStatus.STAGE_TRANSITION_RECOMMENDED,
            "Stage 3 transition recommended.",
            findings,
            [],
            [],
            "",
            0.91,
        )

    streak = no_progress_streak(context)
    if streak >= config.no_progress_stop_streak and budget_exhausted(context):
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.HIGH,
                summary="Budget exhausted and no-progress streak reached stop threshold.",
                evidence_label="budget_exhausted_no_progress",
                recommended_action=LoopDecision.STOP_BUDGET_EXHAUSTED,
            )
        )
        return (
            LoopDecision.STOP_BUDGET_EXHAUSTED,
            stage,
            LoopStatus.STOPPED,
            "Budget exhausted and no high-value action remains.",
            findings,
            [],
            [],
            "budget_exhausted",
            0.88,
        )

    if streak >= config.no_progress_warning_streak:
        findings.append(
            make_finding(
                run_id=run_id,
                severity=LoopSeverity.WARNING,
                summary="No-progress streak detected.",
                evidence_label="no_progress_streak",
                recommended_action=LoopDecision.REQUEST_MORE_EVIDENCE,
            )
        )
        return (
            LoopDecision.REQUEST_MORE_EVIDENCE,
            stage,
            LoopStatus.WAITING_FOR_EVIDENCE,
            "More evidence or a changed strategy is required before repeating.",
            findings,
            [],
            ["new_evidence_or_changed_strategy"],
            "",
            0.80,
        )

    stage_text = _stage_value(stage)
    if stage_text == "stage_1_data_reasoning":
        decision = LoopDecision.CONTINUE_STAGE_1
    elif stage_text == "stage_2_modeling":
        decision = LoopDecision.CONTINUE_STAGE_2
    elif stage_text == "stage_3_advanced_lab":
        if not stage_3_gate_passed(context):
            decision = LoopDecision.REQUEST_MORE_EVIDENCE
            return (
                decision,
                stage,
                LoopStatus.WAITING_FOR_EVIDENCE,
                "Stage 3 loop requires gate evidence.",
                findings,
                [],
                ["stage_3_gate_report"],
                "",
                0.90,
            )
        decision = LoopDecision.CONTINUE_STAGE_3
    else:
        decision = LoopDecision.REQUEST_MORE_EVIDENCE
        required_evidence.append("active_stage")

    return (
        decision,
        next_stage,
        LoopStatus.ACTIVE if not required_evidence else LoopStatus.WAITING_FOR_EVIDENCE,
        f"Loop can continue with decision {decision.value}.",
        findings,
        repairs,
        required_evidence,
        stop_reason,
        0.86,
    )


class AgentLoopStateMachineTool:
    """Create loop_state.json from current loop evidence."""

    tool_name = "AgentLoopStateMachineTool"

    def __init__(self, config: Optional[AgentLoopStateMachineConfig] = None) -> None:
        self.config = config or AgentLoopStateMachineConfig()

    def decide(self, context: Mapping[str, Any]) -> LoopStateReport:
        return self.update(context)

    def update(self, context: Mapping[str, Any]) -> LoopStateReport:
        run_id = str(context.get("run_id", "unknown_run"))
        previous_loop_state = get_report(context, "previous_loop_state") or get_report(context, "loop_state")

        active_stage = _safe_stage(
            context.get("active_stage")
            or context.get("stage")
            or context.get("current_stage")
            or previous_loop_state.get("active_stage")
            or "cross_stage"
        )

        active_objective = _clean_text(
            context.get("active_objective")
            or context.get("objective")
            or context.get("goal")
            or previous_loop_state.get("active_objective")
            or "",
            320,
        )

        previous_action = _clean_text(
            context.get("previous_action")
            or previous_loop_state.get("current_decision")
            or previous_loop_state.get("recommended_next_action")
            or "",
            120,
        )

        requested_action = normalize_requested_action(
            context.get("requested_action")
            or context.get("next_action")
            or ""
        )

        loop_iteration = _safe_int(
            context.get("loop_iteration", previous_loop_state.get("loop_iteration", 0)),
            0,
        ) + 1

        privacy_check = validate_privacy_safe_context(context)

        (
            decision,
            next_stage,
            status,
            reason,
            findings,
            required_repairs,
            required_evidence,
            stop_reason,
            confidence,
        ) = choose_loop_decision(
            context=context,
            stage=active_stage,
            requested_action=requested_action,
            privacy_check=privacy_check,
            config=self.config,
        )

        loop_state_id = _stable_id(run_id, loop_iteration, _stage_value(active_stage), decision.value, utc_now_iso())

        warnings = [
            finding.summary
            for finding in findings
            if finding.severity in {LoopSeverity.WARNING, LoopSeverity.HIGH, LoopSeverity.CRITICAL}
        ]

        return LoopStateReport(
            run_id=run_id,
            loop_state_id=loop_state_id,
            active_stage=active_stage,
            next_stage=next_stage,
            active_objective=active_objective,
            loop_iteration=loop_iteration,
            previous_action=previous_action,
            requested_action=requested_action,
            current_decision=decision,
            recommended_next_action=decision.value,
            status=status,
            reason=reason,
            confidence=confidence,
            evidence_delta=_safe_mapping(context.get("evidence_delta")),
            context_quality_status=self._summarize_context_report(context, "context_quality_report"),
            context_rot_status=self._summarize_context_report(context, "context_rot_report"),
            context_isolation_status=self._summarize_context_report(context, "context_isolation_report"),
            context_budget_status=self._summarize_context_report(context, "context_budget_report"),
            context_provenance_status=self._summarize_context_report(context, "context_provenance_report"),
            best_model_keeper_summary=_safe_mapping(context.get("best_model_keeper_summary")),
            budget_status=_safe_mapping(context.get("budget_status")),
            stage_gate_status=_safe_mapping(context.get("stage_3_gate_report") or context.get("stage_gate_status")),
            safety_status=_safe_mapping(context.get("safety_status")),
            user_approval_status=_safe_mapping(context.get("user_approval_status")),
            progress_status=_safe_mapping(context.get("progress_status") or context.get("loop_progress_report")),
            required_context_repairs=sorted(set(required_repairs)),
            required_evidence=sorted(set(required_evidence)),
            stop_reason=stop_reason,
            findings=findings,
            warnings=sorted(set(warnings)),
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "loop_progress_report.json",
                "loop_termination_report.json",
                "context_manifest.json",
                "context_quality_report.json",
                "context_rot_report.json",
                "compiled_context.json",
            ],
            trace_events_to_write=[
                "agent_loop_state_machine_started",
                "loop_privacy_checked",
                "loop_previous_state_loaded",
                "context_quality_status_checked",
                "context_rot_status_checked",
                "stage_gate_status_checked",
                "budget_status_checked",
                "keeper_safety_checked",
                "loop_decision_created",
                "loop_state_written",
                "agent_loop_state_machine_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: LoopStateReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> LoopStateReport:
        report = self.update(context)
        self.save_report(report, output_dir)
        return report

    @staticmethod
    def _summarize_context_report(context: Mapping[str, Any], key: str) -> JsonDict:
        report = get_report(context, key)
        if not report:
            return {"available": False}
        return {
            "available": True,
            "decision": report.get("decision", ""),
            "reason": report.get("reason", ""),
            "critical_blockers": report.get("critical_blockers", []),
            "recommended_next_action": report.get("recommended_next_action", ""),
            "warnings": report.get("warnings", []),
            "scores": report.get("scores", {}),
            "rot_types_detected": report.get("rot_types_detected", []),
        }

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_loop_state",
                "reason": "AgentLoopStateMachineTool cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_loop_state",
                "reason": "Loop state cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_loop_state",
                "reason": "Loop state cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_loop_state",
                "reason": "AgentLoopStateMachineTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_loop_state",
                "reason": "AgentLoopStateMachineTool cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "execute_terminal_command_from_loop_state",
                "reason": "AgentLoopStateMachineTool cannot execute terminal commands.",
                "risk": "critical",
            },
            {
                "action": "enter_stage_3_without_gate",
                "reason": "Stage 3 requires Stage 3 gate evidence.",
                "risk": "critical",
            },
            {
                "action": "continue_with_raw_private_context",
                "reason": "Raw/private context must not be used.",
                "risk": "critical",
            },
            {
                "action": "blind_retry_same_action",
                "reason": "Repeating without evidence is blocked by Loop Engineering policy.",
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
    tool = AgentLoopStateMachineTool()
    report = tool.update(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "AgentLoopStateMachineConfig",
    "AgentLoopStateMachineTool",
    "LoopDecision",
    "LoopFinding",
    "LoopSeverity",
    "LoopStateReport",
    "LoopStatus",
    "budget_exhausted",
    "candidates_evaluated",
    "choose_loop_decision",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "needs_user_approval",
    "no_progress_streak",
    "normalize_requested_action",
    "quality_low",
    "rot_types",
    "run_tool",
    "stage_3_gate_passed",
    "target_met_from_keeper",
    "validate_privacy_safe_context",
]
