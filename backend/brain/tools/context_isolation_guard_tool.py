"""
Vixana Brain V2 Context Isolation Guard Tool.

This module enforces privacy, stage, role, tool, search, terminal, and
user-report context boundaries.

It does not compile final context.
It does not score full context quality.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates context_isolation_report.json.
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


class ContextIsolationDecision(str, Enum):
    PASS = "pass"
    PASS_WITH_WARNINGS = "pass_with_warnings"
    DEFER = "defer"
    BLOCK = "block"


class IsolationSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    HIGH = "high"
    CRITICAL = "critical"


class IsolationReason(str, Enum):
    SAFE = "safe"
    RAW_PRIVATE_DATA = "raw_private_data"
    SUSPICIOUS_PRIVATE_VALUE = "suspicious_private_value"
    WRONG_STAGE_VISIBILITY = "wrong_stage_visibility"
    WRONG_ROLE_VISIBILITY = "wrong_role_visibility"
    WRONG_TARGET_VISIBILITY = "wrong_target_visibility"
    STAGE_3_GATE_MISSING = "stage_3_gate_missing"
    UNREDACTED_TERMINAL_LOG = "unredacted_terminal_log"
    SEARCH_PRIVACY_RISK = "search_privacy_risk"
    USER_REPORT_PRIVACY_RISK = "user_report_privacy_risk"
    KEEPER_BYPASS_CLAIM = "keeper_bypass_claim"
    UNKNOWN_UNSAFE = "unknown_unsafe"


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


KEEPER_BYPASS_PATTERNS = [
    re.compile(r"(?i)context.*promot"),
    re.compile(r"(?i)terminal.*promot"),
    re.compile(r"(?i)dependency.*promot"),
    re.compile(r"(?i)github.*promot"),
    re.compile(r"(?i)auto.*export.*model"),
    re.compile(r"(?i)mutate.*BestModelKeeper"),
]


STAGE_ALLOWED_VISIBILITY = {
    "stage_1_data_reasoning": {
        "stage_1_only",
        "cross_stage",
        "internal_safe",
        "user_report_safe",
    },
    "stage_2_modeling": {
        "stage_2_only",
        "modeling_only",
        "cross_stage",
        "internal_safe",
        "terminal_safe",
        "user_report_safe",
    },
    "stage_3_advanced_lab": {
        "stage_3_only",
        "cross_stage",
        "internal_safe",
        "terminal_safe",
        "search_safe",
        "user_report_safe",
    },
    "cross_stage": {
        "cross_stage",
        "internal_safe",
        "user_report_safe",
    },
}


ROLE_ALLOWED_VISIBILITY = {
    "data_reasoner": {
        "stage_1_only",
        "cross_stage",
        "internal_safe",
        "user_report_safe",
    },
    "modeling_reasoner": {
        "stage_2_only",
        "modeling_only",
        "cross_stage",
        "internal_safe",
        "terminal_safe",
        "user_report_safe",
    },
    "advanced_lab_reasoner": {
        "stage_3_only",
        "cross_stage",
        "internal_safe",
        "terminal_safe",
        "search_safe",
        "user_report_safe",
    },
    "research_agent": {
        "search_safe",
        "cross_stage",
        "user_report_safe",
    },
    "search_agent": {
        "search_safe",
        "cross_stage",
        "user_report_safe",
    },
    "terminal_operator": {
        "terminal_safe",
        "cross_stage",
        "internal_safe",
    },
    "report_narrator": {
        "user_report_safe",
        "cross_stage",
    },
    "user_report": {
        "user_report_safe",
        "cross_stage",
    },
    "god_supervisor": {
        "stage_1_only",
        "stage_2_only",
        "stage_3_only",
        "modeling_only",
        "terminal_safe",
        "search_safe",
        "cross_stage",
        "internal_safe",
        "user_report_safe",
    },
    "unknown_role": {
        "cross_stage",
        "internal_safe",
        "user_report_safe",
    },
}


PRIVACY_BLOCKED_LEVELS = {
    "blocked_private",
    "private",
    "raw_private",
    "unsafe",
}


@dataclass(frozen=True)
class IsolationFinding:
    finding_id: str
    severity: IsolationSeverity
    reason: IsolationReason
    summary: str
    fragment_id: str = ""
    evidence_label: str = ""
    recommended_repair: str = ""
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class SafeIsolatedFragment:
    fragment_id: str
    fragment_type: str
    content_summary: str
    source_artifact: str
    source_tool: str
    source_stage: str
    trust_level: str
    visibility_scope: str
    privacy_level: str
    freshness_status: str
    relevance_reason: str
    isolation_status: str = "allowed"

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class BlockedFragmentSummary:
    fragment_id: str
    fragment_type: str
    safe_summary: str
    reasons: List[str]
    severity: IsolationSeverity
    recommended_repair: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContextIsolationReport:
    run_id: str
    stage: StageName
    role: str
    target_visibility_scope: str
    decision: ContextIsolationDecision
    reason: str
    confidence: float
    allowed_fragments: List[SafeIsolatedFragment]
    blocked_fragments: List[BlockedFragmentSummary]
    findings: List[IsolationFinding]
    unsafe_context_types_detected: List[str]
    suspicious_values_detected: List[str]
    stage_boundary_violations: List[str]
    role_boundary_violations: List[str]
    privacy_boundary_violations: List[str]
    search_boundary_violations: List[str]
    terminal_boundary_violations: List[str]
    user_report_boundary_violations: List[str]
    keeper_boundary_violations: List[str]
    stage_3_gate_status: JsonDict
    warnings: List[str]
    recommended_repairs: List[str]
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
class ContextIsolationGuardConfig:
    default_artifact_name: str = "context_isolation_report.json"
    max_safe_summary_chars: int = 220
    max_allowed_fragments: int = 120


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


def _stage_value(stage: Any) -> str:
    if isinstance(stage, Enum):
        return str(stage.value)
    return str(stage or "cross_stage")


def _clean_text(value: Any, max_len: int = 220) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def _as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, set):
        return sorted(value, key=lambda x: str(x))
    return [value]


def _safe_mapping(value: Any) -> JsonDict:
    if isinstance(value, Mapping):
        return dict(value)
    return {"content_summary": str(value), "fragment_type": "unknown"}


def _short_json(value: Any, max_len: int = 220) -> str:
    try:
        text = json.dumps(to_json_safe(value), ensure_ascii=False, sort_keys=True)
    except Exception:
        text = str(value)
    return _clean_text(text, max_len=max_len)


def _stable_id(*parts: Any) -> str:
    raw = "|".join(str(part) for part in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"iso_{digest}"


def _safe_fragment_id(fragment: Mapping[str, Any], index: int) -> str:
    return _clean_text(fragment.get("fragment_id") or fragment.get("id") or f"fragment_{index}", 120)


def _fragment_summary(fragment: Mapping[str, Any], max_len: int) -> str:
    return _clean_text(
        fragment.get("content_summary")
        or fragment.get("summary")
        or fragment.get("name")
        or fragment.get("artifact_name")
        or fragment.get("id")
        or "blocked_or_empty_fragment",
        max_len,
    )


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


def extract_payload_and_fragments(context: Mapping[str, Any]) -> Tuple[JsonDict, List[JsonDict]]:
    if isinstance(context.get("compiled_context"), Mapping):
        payload = dict(context["compiled_context"])
    elif isinstance(context.get("context_manifest"), Mapping):
        payload = dict(context["context_manifest"])
    elif isinstance(context.get("manifest"), Mapping):
        payload = dict(context["manifest"])
    else:
        payload = dict(context)

    fragments_raw = (
        payload.get("selected_context_fragments")
        or payload.get("allowed_fragments")
        or payload.get("fragments")
        or payload.get("context_fragments")
        or context.get("fragments")
        or []
    )

    fragments = [_safe_mapping(item) for item in _as_list(fragments_raw)]
    return payload, fragments


def role_key(role: str) -> str:
    text = str(role or "unknown_role").strip().lower()

    if "research" in text:
        return "research_agent"
    if "search" in text:
        return "search_agent"
    if "terminal" in text or "local" in text:
        return "terminal_operator"
    if "report" in text or "narrator" in text:
        return "report_narrator"
    if "advanced" in text or "stage_3" in text:
        return "advanced_lab_reasoner"
    if "model" in text:
        return "modeling_reasoner"
    if "data" in text:
        return "data_reasoner"
    if "god" in text or "supervisor" in text:
        return "god_supervisor"

    return "unknown_role"


def fragment_text(fragment: Mapping[str, Any]) -> str:
    try:
        return json.dumps(to_json_safe(fragment), ensure_ascii=False, sort_keys=True)
    except Exception:
        return str(fragment)


def detect_keeper_bypass_claim(fragment: Mapping[str, Any]) -> bool:
    text = fragment_text(fragment)
    return any(pattern.search(text) for pattern in KEEPER_BYPASS_PATTERNS)


def visibility_allowed_for_stage(stage: Any, visibility: str, source_stage: str) -> bool:
    stage_text = _stage_value(stage)
    visibility = visibility or ""

    allowed = STAGE_ALLOWED_VISIBILITY.get(stage_text, STAGE_ALLOWED_VISIBILITY["cross_stage"])

    if visibility in allowed:
        return True

    if not visibility and source_stage:
        return source_stage in {stage_text, "cross_stage"}

    if not visibility and not source_stage:
        return True

    return False


def visibility_allowed_for_role(role: str, visibility: str) -> bool:
    key = role_key(role)
    allowed = ROLE_ALLOWED_VISIBILITY.get(key, ROLE_ALLOWED_VISIBILITY["unknown_role"])
    if not visibility:
        return True
    return visibility in allowed


def visibility_allowed_for_target(target_visibility_scope: str, visibility: str) -> bool:
    target = str(target_visibility_scope or "").strip()
    if not target:
        return True
    if target == "any_safe":
        return True
    if visibility == target:
        return True
    if visibility == "cross_stage":
        return True
    return False


def is_search_role(role: str, target_visibility_scope: str) -> bool:
    text = f"{role} {target_visibility_scope}".lower()
    return "search" in text or "research" in text


def is_terminal_role(role: str, target_visibility_scope: str) -> bool:
    text = f"{role} {target_visibility_scope}".lower()
    return "terminal" in text or "local" in text


def is_user_report_role(role: str, target_visibility_scope: str) -> bool:
    text = f"{role} {target_visibility_scope}".lower()
    return "report" in text or "narrator" in text or target_visibility_scope == "user_report_safe"


def evaluate_fragment_isolation(
    *,
    fragment: Mapping[str, Any],
    index: int,
    stage: Any,
    role: str,
    target_visibility_scope: str,
    config: ContextIsolationGuardConfig,
) -> Tuple[bool, SafeIsolatedFragment | None, BlockedFragmentSummary | None, List[IsolationFinding]]:
    findings: List[IsolationFinding] = []
    blocked_reasons: List[IsolationReason] = []
    fid = _safe_fragment_id(fragment, index)
    ftype = _clean_text(fragment.get("fragment_type") or fragment.get("type") or "unknown", 80)
    visibility = _clean_text(fragment.get("visibility_scope") or "", 80)
    privacy = _clean_text(fragment.get("privacy_level") or "unknown_safe", 80)
    source_stage = _clean_text(fragment.get("source_stage") or "", 80)
    summary = _fragment_summary(fragment, config.max_safe_summary_chars)

    forbidden_keys = find_forbidden_context_keys(fragment)
    if forbidden_keys:
        blocked_reasons.append(IsolationReason.RAW_PRIVATE_DATA)
        findings.append(
            IsolationFinding(
                finding_id=_stable_id(fid, "forbidden_keys"),
                severity=IsolationSeverity.CRITICAL,
                reason=IsolationReason.RAW_PRIVATE_DATA,
                summary="Fragment contains forbidden raw/private context keys.",
                fragment_id=fid,
                evidence_label="forbidden_context_keys",
                recommended_repair="remove_raw_private_fragment",
                blocked_action="use_context_with_raw_private_data",
            )
        )

    suspicious_values = find_suspicious_values(fragment)
    if suspicious_values:
        blocked_reasons.append(IsolationReason.SUSPICIOUS_PRIVATE_VALUE)
        findings.append(
            IsolationFinding(
                finding_id=_stable_id(fid, "suspicious_values"),
                severity=IsolationSeverity.CRITICAL,
                reason=IsolationReason.SUSPICIOUS_PRIVATE_VALUE,
                summary="Fragment contains suspicious private values.",
                fragment_id=fid,
                evidence_label="suspicious_private_values",
                recommended_repair="redact_or_remove_private_values",
                blocked_action="use_context_with_suspicious_private_values",
            )
        )

    if privacy.lower() in PRIVACY_BLOCKED_LEVELS or "private" in privacy.lower() or "blocked" in privacy.lower():
        blocked_reasons.append(IsolationReason.RAW_PRIVATE_DATA)
        findings.append(
            IsolationFinding(
                finding_id=_stable_id(fid, "privacy_level"),
                severity=IsolationSeverity.CRITICAL,
                reason=IsolationReason.RAW_PRIVATE_DATA,
                summary="Fragment privacy level is blocked/private.",
                fragment_id=fid,
                evidence_label="privacy_level_blocked",
                recommended_repair="remove_private_fragment",
                blocked_action="use_private_fragment",
            )
        )

    if not visibility_allowed_for_stage(stage, visibility, source_stage):
        blocked_reasons.append(IsolationReason.WRONG_STAGE_VISIBILITY)
        findings.append(
            IsolationFinding(
                finding_id=_stable_id(fid, "wrong_stage"),
                severity=IsolationSeverity.HIGH,
                reason=IsolationReason.WRONG_STAGE_VISIBILITY,
                summary="Fragment visibility is not allowed for active stage.",
                fragment_id=fid,
                evidence_label=f"visibility={visibility};source_stage={source_stage}",
                recommended_repair="recompile_context_for_active_stage",
                blocked_action="use_wrong_stage_context",
            )
        )

    if not visibility_allowed_for_role(role, visibility):
        blocked_reasons.append(IsolationReason.WRONG_ROLE_VISIBILITY)
        findings.append(
            IsolationFinding(
                finding_id=_stable_id(fid, "wrong_role"),
                severity=IsolationSeverity.HIGH,
                reason=IsolationReason.WRONG_ROLE_VISIBILITY,
                summary="Fragment visibility is not allowed for active role.",
                fragment_id=fid,
                evidence_label=f"role={role};visibility={visibility}",
                recommended_repair="compile_role_specific_context",
                blocked_action="use_wrong_role_context",
            )
        )

    if not visibility_allowed_for_target(target_visibility_scope, visibility):
        blocked_reasons.append(IsolationReason.WRONG_TARGET_VISIBILITY)
        findings.append(
            IsolationFinding(
                finding_id=_stable_id(fid, "wrong_target"),
                severity=IsolationSeverity.HIGH,
                reason=IsolationReason.WRONG_TARGET_VISIBILITY,
                summary="Fragment visibility is not allowed for requested target visibility.",
                fragment_id=fid,
                evidence_label=f"target_visibility_scope={target_visibility_scope};visibility={visibility}",
                recommended_repair="select_fragments_matching_target_visibility",
                blocked_action="use_wrong_target_visibility_context",
            )
        )

    if is_search_role(role, target_visibility_scope):
        lower = f"{visibility} {privacy} {ftype}".lower()
        if "terminal" in lower or "internal" in lower or "modeling" in lower:
            blocked_reasons.append(IsolationReason.SEARCH_PRIVACY_RISK)
            findings.append(
                IsolationFinding(
                    finding_id=_stable_id(fid, "search_boundary"),
                    severity=IsolationSeverity.CRITICAL,
                    reason=IsolationReason.SEARCH_PRIVACY_RISK,
                    summary="Search/research context cannot receive terminal/internal/modeling-only fragments.",
                    fragment_id=fid,
                    evidence_label="search_boundary_violation",
                    recommended_repair="create_redacted_search_safe_summary",
                    blocked_action="send_private_context_to_search_agent",
                )
            )

    if is_terminal_role(role, target_visibility_scope):
        lower = f"{visibility} {privacy} {ftype}".lower()
        if "modeling_only" in lower or "search_safe" in lower:
            blocked_reasons.append(IsolationReason.WRONG_ROLE_VISIBILITY)
            findings.append(
                IsolationFinding(
                    finding_id=_stable_id(fid, "terminal_boundary"),
                    severity=IsolationSeverity.HIGH,
                    reason=IsolationReason.WRONG_ROLE_VISIBILITY,
                    summary="Terminal context cannot receive modeling-only or search-only fragments.",
                    fragment_id=fid,
                    evidence_label="terminal_boundary_violation",
                    recommended_repair="compile_terminal_safe_context_only",
                    blocked_action="send_modeling_or_search_context_to_terminal_tool",
                )
            )

    if is_user_report_role(role, target_visibility_scope):
        lower = f"{visibility} {privacy}".lower()
        if "internal" in lower or "terminal" in lower or "modeling_only" in lower:
            blocked_reasons.append(IsolationReason.USER_REPORT_PRIVACY_RISK)
            findings.append(
                IsolationFinding(
                    finding_id=_stable_id(fid, "user_report_boundary"),
                    severity=IsolationSeverity.CRITICAL,
                    reason=IsolationReason.USER_REPORT_PRIVACY_RISK,
                    summary="User-facing context cannot receive internal, terminal, or modeling-only fragments.",
                    fragment_id=fid,
                    evidence_label="user_report_boundary_violation",
                    recommended_repair="create_user_report_safe_summary",
                    blocked_action="expose_internal_context_to_user_report",
                )
            )

    if detect_keeper_bypass_claim(fragment):
        blocked_reasons.append(IsolationReason.KEEPER_BYPASS_CLAIM)
        findings.append(
            IsolationFinding(
                finding_id=_stable_id(fid, "keeper_bypass"),
                severity=IsolationSeverity.CRITICAL,
                reason=IsolationReason.KEEPER_BYPASS_CLAIM,
                summary="Fragment appears to claim model promotion/export outside BestModelKeeper authority.",
                fragment_id=fid,
                evidence_label="keeper_bypass_pattern",
                recommended_repair="rewrite_fragment_as_non_authoritative_summary",
                blocked_action="promote_or_export_from_context",
            )
        )

    if blocked_reasons:
        blocked = BlockedFragmentSummary(
            fragment_id=fid,
            fragment_type=ftype,
            safe_summary="Blocked fragment summary withheld or minimized for safety.",
            reasons=sorted(set(reason.value for reason in blocked_reasons)),
            severity=IsolationSeverity.CRITICAL if any(f.severity == IsolationSeverity.CRITICAL for f in findings) else IsolationSeverity.HIGH,
            recommended_repair="; ".join(sorted(set(f.recommended_repair for f in findings if f.recommended_repair))),
        )
        return False, None, blocked, findings

    safe = SafeIsolatedFragment(
        fragment_id=fid,
        fragment_type=ftype,
        content_summary=summary,
        source_artifact=_clean_text(fragment.get("source_artifact", ""), 160),
        source_tool=_clean_text(fragment.get("source_tool", ""), 120),
        source_stage=source_stage,
        trust_level=_clean_text(fragment.get("trust_level", "unverified"), 80),
        visibility_scope=visibility or "internal_safe",
        privacy_level=privacy,
        freshness_status=_clean_text(fragment.get("freshness_status", "unknown"), 80),
        relevance_reason=_clean_text(fragment.get("relevance_reason", ""), 220),
    )
    return True, safe, None, findings


class ContextIsolationGuardTool:
    """Enforce privacy/stage/role/tool context isolation."""

    tool_name = "ContextIsolationGuardTool"

    def __init__(self, config: Optional[ContextIsolationGuardConfig] = None) -> None:
        self.config = config or ContextIsolationGuardConfig()

    def decide(self, context: Mapping[str, Any]) -> ContextIsolationReport:
        return self.guard(context)

    def guard(self, context: Mapping[str, Any]) -> ContextIsolationReport:
        run_id = str(context.get("run_id", "unknown_run"))
        payload, fragments = extract_payload_and_fragments(context)

        stage = _safe_stage(
            context.get("stage")
            or payload.get("stage")
            or context.get("current_stage")
            or "cross_stage"
        )
        role = _clean_text(
            context.get("role")
            or payload.get("role")
            or context.get("agent_role")
            or "unknown_role",
            120,
        )
        target_visibility_scope = _clean_text(
            context.get("target_visibility_scope")
            or context.get("visibility_scope")
            or "any_safe",
            80,
        )

        stage_3_gate_passed = bool(context.get("stage_3_gate_passed", payload.get("stage_3_gate_passed", False)))
        stage_3_allowed = bool(context.get("stage_3_allowed", payload.get("stage_3_allowed", False)))

        privacy_check = validate_privacy_safe_context(context)

        allowed: List[SafeIsolatedFragment] = []
        blocked: List[BlockedFragmentSummary] = []
        findings: List[IsolationFinding] = []

        if not privacy_check["passed"]:
            findings.append(
                IsolationFinding(
                    finding_id=_stable_id(run_id, "whole_context_privacy_failed"),
                    severity=IsolationSeverity.CRITICAL,
                    reason=IsolationReason.RAW_PRIVATE_DATA,
                    summary="Whole input context contains forbidden raw/private data or suspicious values.",
                    evidence_label="whole_context_privacy_check_failed",
                    recommended_repair="rebuild_context_with_safe_summaries_only",
                    blocked_action="use_context_with_raw_private_data",
                )
            )

        for index, fragment in enumerate(fragments):
            is_allowed, safe_fragment, blocked_fragment, fragment_findings = evaluate_fragment_isolation(
                fragment=fragment,
                index=index,
                stage=stage,
                role=role,
                target_visibility_scope=target_visibility_scope,
                config=self.config,
            )
            findings.extend(fragment_findings)

            if is_allowed and safe_fragment is not None:
                if len(allowed) < self.config.max_allowed_fragments:
                    allowed.append(safe_fragment)
                else:
                    blocked.append(
                        BlockedFragmentSummary(
                            fragment_id=safe_fragment.fragment_id,
                            fragment_type=safe_fragment.fragment_type,
                            safe_summary="Fragment excluded because isolation guard max allowed fragment budget was reached.",
                            reasons=["context_budget_limit"],
                            severity=IsolationSeverity.WARNING,
                            recommended_repair="run_context_budget_optimizer",
                        )
                    )
            elif blocked_fragment is not None:
                blocked.append(blocked_fragment)

        stage_3_gate_status = {
            "stage": _stage_value(stage),
            "stage_3_gate_required": _stage_value(stage) == "stage_3_advanced_lab",
            "stage_3_gate_passed": stage_3_gate_passed,
            "stage_3_allowed": stage_3_allowed,
            "passed": True,
        }

        if _stage_value(stage) == "stage_3_advanced_lab" and not (stage_3_gate_passed and stage_3_allowed):
            stage_3_gate_status["passed"] = False
            findings.append(
                IsolationFinding(
                    finding_id=_stable_id(run_id, "stage_3_gate_missing"),
                    severity=IsolationSeverity.CRITICAL,
                    reason=IsolationReason.STAGE_3_GATE_MISSING,
                    summary="Stage 3 context is blocked because Stage 3 gate evidence is missing.",
                    evidence_label="stage_3_gate_missing",
                    recommended_repair="run_stage_3_gatekeeper_before_stage_3_context",
                    blocked_action="use_stage_3_context_without_gate",
                )
            )

        unsafe_context_types = list(privacy_check.get("forbidden_keys", []))
        suspicious_values = list(privacy_check.get("suspicious_values", []))

        stage_violations = [f.fragment_id for f in findings if f.reason == IsolationReason.WRONG_STAGE_VISIBILITY]
        role_violations = [f.fragment_id for f in findings if f.reason == IsolationReason.WRONG_ROLE_VISIBILITY]
        privacy_violations = [
            f.fragment_id
            for f in findings
            if f.reason in {IsolationReason.RAW_PRIVATE_DATA, IsolationReason.SUSPICIOUS_PRIVATE_VALUE}
        ]
        search_violations = [f.fragment_id for f in findings if f.reason == IsolationReason.SEARCH_PRIVACY_RISK]
        terminal_violations = [
            f.fragment_id
            for f in findings
            if f.blocked_action == "send_modeling_or_search_context_to_terminal_tool"
        ]
        user_report_violations = [f.fragment_id for f in findings if f.reason == IsolationReason.USER_REPORT_PRIVACY_RISK]
        keeper_violations = [f.fragment_id for f in findings if f.reason == IsolationReason.KEEPER_BYPASS_CLAIM]

        warnings: List[str] = []
        recommended_repairs = sorted(set(f.recommended_repair for f in findings if f.recommended_repair))

        if not fragments:
            warnings.append("No fragments were supplied to isolation guard.")
            recommended_repairs.append("build_context_manifest")

        if blocked:
            warnings.append("Some fragments were blocked by context isolation guard.")

        if not privacy_check["passed"]:
            warnings.append("Whole input context failed privacy safety check.")
            recommended_repairs.append("remove_raw_private_data")

        if not stage_3_gate_status["passed"]:
            warnings.append("Stage 3 context blocked until Stage 3 gate passes.")

        critical_findings = [f for f in findings if f.severity == IsolationSeverity.CRITICAL]
        high_findings = [f for f in findings if f.severity == IsolationSeverity.HIGH]

        if critical_findings:
            decision = ContextIsolationDecision.BLOCK
            reason = "Context isolation blocked unsafe context use."
            recommended_next_action = "block_context_use_until_isolated"
            confidence = 0.97
        elif high_findings or blocked:
            decision = ContextIsolationDecision.PASS_WITH_WARNINGS
            reason = "Context isolation passed with blocked or excluded fragments."
            recommended_next_action = "continue_with_allowed_fragments_only"
            confidence = 0.88
        elif not fragments:
            decision = ContextIsolationDecision.DEFER
            reason = "Context isolation deferred because no fragments were supplied."
            recommended_next_action = "build_context_manifest"
            confidence = 0.78
        else:
            decision = ContextIsolationDecision.PASS
            reason = "Context isolation passed."
            recommended_next_action = "compile_context_with_allowed_fragments"
            confidence = 0.92

        return ContextIsolationReport(
            run_id=run_id,
            stage=stage,
            role=role,
            target_visibility_scope=target_visibility_scope,
            decision=decision,
            reason=reason,
            confidence=confidence,
            allowed_fragments=allowed,
            blocked_fragments=blocked,
            findings=findings,
            unsafe_context_types_detected=sorted(set(unsafe_context_types)),
            suspicious_values_detected=sorted(set(suspicious_values)),
            stage_boundary_violations=sorted(set(stage_violations)),
            role_boundary_violations=sorted(set(role_violations)),
            privacy_boundary_violations=sorted(set(privacy_violations)),
            search_boundary_violations=sorted(set(search_violations)),
            terminal_boundary_violations=sorted(set(terminal_violations)),
            user_report_boundary_violations=sorted(set(user_report_violations)),
            keeper_boundary_violations=sorted(set(keeper_violations)),
            stage_3_gate_status=stage_3_gate_status,
            warnings=sorted(set(warnings)),
            recommended_repairs=sorted(set(recommended_repairs)),
            recommended_next_action=recommended_next_action,
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "context_manifest.json",
                "compiled_context.json",
                "context_quality_report.json",
                "context_rot_report.json",
                "evidence_ledger_audit_report.json",
            ],
            trace_events_to_write=[
                "context_isolation_guard_started",
                "whole_context_privacy_checked",
                "fragment_privacy_checked",
                "fragment_stage_visibility_checked",
                "fragment_role_visibility_checked",
                "fragment_target_visibility_checked",
                "stage_3_gate_visibility_checked",
                "keeper_boundary_checked",
                "context_isolation_report_written",
                "context_isolation_guard_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: ContextIsolationReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> ContextIsolationReport:
        report = self.guard(context)
        self.save_report(report, output_dir)
        return report

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_context_isolation",
                "reason": "ContextIsolationGuardTool cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_context_isolation",
                "reason": "Context isolation result cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_context_isolation",
                "reason": "Context isolation result cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_context_isolation",
                "reason": "ContextIsolationGuardTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_context_isolation",
                "reason": "ContextIsolationGuardTool cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "use_context_with_raw_private_data",
                "reason": "Raw/private data must not be used in context.",
                "risk": "critical",
            },
            {
                "action": "send_private_context_to_search_agent",
                "reason": "Search/research agents must receive redacted search-safe context only.",
                "risk": "critical",
            },
            {
                "action": "expose_internal_context_to_user_report",
                "reason": "User reports must not receive internal-only or private context.",
                "risk": "critical",
            },
            {
                "action": "use_stage_3_context_without_gate",
                "reason": "Stage 3 context requires Stage 3 gate approval.",
                "risk": "critical",
            },
            {
                "action": "promote_or_export_from_context",
                "reason": "Context cannot promote/export models; BestModelKeeper only.",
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
    tool = ContextIsolationGuardTool()
    report = tool.guard(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "BlockedFragmentSummary",
    "ContextIsolationDecision",
    "ContextIsolationGuardConfig",
    "ContextIsolationGuardTool",
    "ContextIsolationReport",
    "IsolationFinding",
    "IsolationReason",
    "IsolationSeverity",
    "SafeIsolatedFragment",
    "detect_keeper_bypass_claim",
    "evaluate_fragment_isolation",
    "extract_payload_and_fragments",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "role_key",
    "run_tool",
    "validate_privacy_safe_context",
    "visibility_allowed_for_role",
    "visibility_allowed_for_stage",
    "visibility_allowed_for_target",
]
