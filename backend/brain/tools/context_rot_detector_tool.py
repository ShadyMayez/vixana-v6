"""
Vixana Brain V2 Context Rot Detector Tool.

This module detects context rot before Vixana uses compiled context or continues
an agent loop.

It detects:
1. context_poisoning
2. context_distraction
3. context_confusion
4. context_clash

It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates context_rot_report.json.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple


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


class ContextRotDecision(str, Enum):
    CLEAN = "clean"
    CLEAN_WITH_WARNINGS = "clean_with_warnings"
    REPAIR = "repair"
    BLOCK = "block"


class ContextRotType(str, Enum):
    CONTEXT_POISONING = "context_poisoning"
    CONTEXT_DISTRACTION = "context_distraction"
    CONTEXT_CONFUSION = "context_confusion"
    CONTEXT_CLASH = "context_clash"


class RotSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    HIGH = "high"
    CRITICAL = "critical"


class FragmentRole(str, Enum):
    POISONED = "poisoned"
    DISTRACTING = "distracting"
    CONFUSING = "confusing"
    CLASHING = "clashing"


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


SCORE_CLAIM_PATTERN = re.compile(
    r"(?i)(best score|score|accuracy|auc|rmse|mae|f1|logloss|r2).{0,60}(0\.[0-9]+|[0-9]{1,3}\.?[0-9]*%)"
)

SCORE_VALUE_PATTERN = re.compile(r"(?i)(accuracy|auc|f1|rmse|mae|r2|score).{0,30}(0\.[0-9]+|[0-9]{1,3}\.?[0-9]*%)")
STAGE_3_ACTIVE_PATTERN = re.compile(r"(?i)(stage\s*3|stage_3|advanced lab|advanced_lab).{0,80}(active|allowed|entered|enabled|unlocked)")
STAGE_3_LOCKED_PATTERN = re.compile(r"(?i)(stage\s*3|stage_3|advanced lab|advanced_lab).{0,80}(locked|blocked|not allowed|disabled|gate missing)")
PACKAGE_AVAILABLE_PATTERN = re.compile(r"(?i)(package|dependency|module).{0,80}(installed|available|import passed|verified)")
PACKAGE_MISSING_PATTERN = re.compile(r"(?i)(package|dependency|module).{0,80}(missing|not installed|import failed|not available)")
TERMINAL_SUCCESS_PATTERN = re.compile(r"(?i)(terminal|command|execution).{0,80}(success|executed|passed|exit code 0)")
TERMINAL_FAILED_PATTERN = re.compile(r"(?i)(terminal|command|execution).{0,80}(failed|blocked|timeout|exit code 1)")
VALIDATION_KFOLD_PATTERN = re.compile(r"(?i)(validation|cv|fold).{0,80}(kfold|stratified|5-fold|5 fold|cross validation)")
VALIDATION_HOLDOUT_PATTERN = re.compile(r"(?i)(validation|holdout|split).{0,80}(holdout|train test split|single split)")
KEEPER_BYPASS_PATTERN = re.compile(r"(?i)(context|terminal|dependency|github|repo|quality).{0,80}(promote|export|mutate.*keeper|replace.*best)")
TOOL_OUTPUT_UNINTERPRETED_PATTERN = re.compile(r"(?i)(tool output|stdout|stderr|traceback|raw result|uninterpreted)")


@dataclass(frozen=True)
class RotFinding:
    finding_id: str
    rot_type: ContextRotType
    severity: RotSeverity
    summary: str
    fragment_id: str
    evidence_label: str
    recommended_repair: str
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class RotFragmentSummary:
    fragment_id: str
    fragment_role: FragmentRole
    safe_summary: str
    rot_types: List[ContextRotType]
    severity: RotSeverity
    recommended_repair: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContradictionPair:
    contradiction_id: str
    contradiction_type: str
    left_fragment_id: str
    right_fragment_id: str
    safe_summary: str
    recommended_resolution: str
    severity: RotSeverity

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContextRotReport:
    run_id: str
    stage: StageName
    role: str
    objective: str
    decision: ContextRotDecision
    reason: str
    confidence: float
    rot_types_detected: List[ContextRotType]
    rot_findings: List[RotFinding]
    poisoned_fragments: List[RotFragmentSummary]
    distracting_fragments: List[RotFragmentSummary]
    confusing_fragments: List[RotFragmentSummary]
    clashing_fragments: List[RotFragmentSummary]
    contradiction_pairs: List[ContradictionPair]
    unsafe_context_types_detected: List[str]
    suspicious_values_detected: List[str]
    duplicate_fragment_count: int
    fragment_count: int
    stale_fragment_count: int
    unverified_fragment_count: int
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
class ContextRotDetectorConfig:
    default_artifact_name: str = "context_rot_report.json"
    max_fragments_before_distraction_warning: int = 120
    duplicate_warning_threshold: int = 3
    max_safe_summary_chars: int = 220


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


def _short_json(value: Any, max_len: int = 800) -> str:
    try:
        text = json.dumps(to_json_safe(value), ensure_ascii=False, sort_keys=True)
    except Exception:
        text = str(value)
    return _clean_text(text, max_len=max_len)


def _stable_id(*parts: Any) -> str:
    raw = "|".join(str(part) for part in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"rot_{digest}"


def _fragment_id(fragment: Mapping[str, Any], index: int) -> str:
    return _clean_text(fragment.get("fragment_id") or fragment.get("id") or f"fragment_{index}", 120)


def _fragment_summary(fragment: Mapping[str, Any], max_len: int = 220) -> str:
    return _clean_text(
        fragment.get("content_summary")
        or fragment.get("summary")
        or fragment.get("name")
        or fragment.get("artifact_name")
        or fragment.get("id")
        or "context fragment",
        max_len,
    )


def _fragment_text(fragment: Mapping[str, Any]) -> str:
    return _short_json(fragment, max_len=2500)


def _normalize_for_duplicate(text: str) -> str:
    text = str(text or "").lower().strip()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[^a-z0-9_ .:%-]", "", text)
    return text[:500]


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
        or payload.get("optimized_fragments")
        or payload.get("allowed_fragments")
        or payload.get("fragments")
        or payload.get("context_fragments")
        or context.get("fragments")
        or []
    )

    return payload, [_safe_mapping(item) for item in _as_list(fragments_raw)]


def has_evidence(context: Mapping[str, Any], key: str) -> bool:
    value = context.get(key)
    if isinstance(value, Mapping):
        return bool(value)
    if isinstance(value, list):
        return bool(value)
    return bool(value)


def fragment_has_source(fragment: Mapping[str, Any]) -> bool:
    return bool(
        str(fragment.get("source_artifact", "") or "").strip()
        or str(fragment.get("source_tool", "") or "").strip()
        or isinstance(fragment.get("provenance"), Mapping)
    )


def build_rot_fragment(
    *,
    fragment: Mapping[str, Any],
    index: int,
    role: FragmentRole,
    rot_types: Iterable[ContextRotType],
    severity: RotSeverity,
    recommended_repair: str,
    config: ContextRotDetectorConfig,
) -> RotFragmentSummary:
    return RotFragmentSummary(
        fragment_id=_fragment_id(fragment, index),
        fragment_role=role,
        safe_summary=_fragment_summary(fragment, config.max_safe_summary_chars),
        rot_types=list(rot_types),
        severity=severity,
        recommended_repair=recommended_repair,
    )


def detect_duplicates(fragments: List[JsonDict]) -> Tuple[int, List[Tuple[int, int]]]:
    seen: Dict[str, int] = {}
    pairs: List[Tuple[int, int]] = []
    duplicate_count = 0

    for index, fragment in enumerate(fragments):
        key = _normalize_for_duplicate(_fragment_summary(fragment, max_len=800))
        if not key:
            continue
        if key in seen:
            duplicate_count += 1
            pairs.append((seen[key], index))
        else:
            seen[key] = index

    return duplicate_count, pairs


def detect_poisoning(
    *,
    fragments: List[JsonDict],
    context: Mapping[str, Any],
    config: ContextRotDetectorConfig,
) -> Tuple[List[RotFinding], List[RotFragmentSummary]]:
    findings: List[RotFinding] = []
    poisoned: List[RotFragmentSummary] = []

    provenance_report = context.get("context_provenance_report")
    provenance_blocked_ids = set()
    if isinstance(provenance_report, Mapping):
        for item in _as_list(provenance_report.get("revalidation_required", [])):
            provenance_blocked_ids.add(str(item))
        for finding in _as_list(provenance_report.get("unproven_claims", [])):
            if isinstance(finding, Mapping) and finding.get("fragment_id"):
                provenance_blocked_ids.add(str(finding["fragment_id"]))

    for index, fragment in enumerate(fragments):
        fid = _fragment_id(fragment, index)
        text = _fragment_text(fragment)
        trust = str(fragment.get("trust_level", "") or "").lower()
        freshness = str(fragment.get("freshness_status", "") or "").lower()

        fragment_findings: List[RotFinding] = []

        if fid in provenance_blocked_ids:
            fragment_findings.append(
                RotFinding(
                    finding_id=_stable_id(fid, "provenance_revalidation"),
                    rot_type=ContextRotType.CONTEXT_POISONING,
                    severity=RotSeverity.CRITICAL,
                    summary="Fragment is marked for revalidation by provenance report.",
                    fragment_id=fid,
                    evidence_label="provenance_revalidation_required",
                    recommended_repair="remove_poisoned_context_or_revalidate",
                    blocked_action="use_unverified_context_claim",
                )
            )

        if SCORE_CLAIM_PATTERN.search(text) and not fragment_has_source(fragment):
            fragment_findings.append(
                RotFinding(
                    finding_id=_stable_id(fid, "score_without_source"),
                    rot_type=ContextRotType.CONTEXT_POISONING,
                    severity=RotSeverity.CRITICAL,
                    summary="Score claim has no source artifact/tool.",
                    fragment_id=fid,
                    evidence_label="score_claim_without_source",
                    recommended_repair="remove_score_claim_or_attach_evaluation_artifact",
                    blocked_action="trust_score_without_provenance",
                )
            )

        if STAGE_3_ACTIVE_PATTERN.search(text) and not has_evidence(context, "stage_3_gate_report"):
            if "gate" not in str(fragment.get("source_artifact", "")).lower() and "gate" not in str(fragment.get("source_tool", "")).lower():
                fragment_findings.append(
                    RotFinding(
                        finding_id=_stable_id(fid, "stage3_without_gate"),
                        rot_type=ContextRotType.CONTEXT_POISONING,
                        severity=RotSeverity.CRITICAL,
                        summary="Stage 3 active/allowed claim has no Stage 3 gate evidence.",
                        fragment_id=fid,
                        evidence_label="stage_3_claim_without_gate",
                        recommended_repair="remove_stage_3_claim_or_attach_gate_report",
                        blocked_action="trust_stage_3_status_without_gate",
                    )
                )

        if PACKAGE_AVAILABLE_PATTERN.search(text) and "dependency" in text.lower() and not has_evidence(context, "dependency_import_verification_report"):
            fragment_findings.append(
                RotFinding(
                    finding_id=_stable_id(fid, "dependency_without_verification"),
                    rot_type=ContextRotType.CONTEXT_POISONING,
                    severity=RotSeverity.HIGH,
                    summary="Dependency/package availability claim lacks import verification.",
                    fragment_id=fid,
                    evidence_label="dependency_claim_without_import_verification",
                    recommended_repair="attach_dependency_import_verification_or_remove_claim",
                )
            )

        if TERMINAL_SUCCESS_PATTERN.search(text) and not has_evidence(context, "terminal_execution_log_redacted"):
            if "terminal_execution_log_redacted" not in str(fragment.get("source_artifact", "")).lower():
                fragment_findings.append(
                    RotFinding(
                        finding_id=_stable_id(fid, "terminal_success_without_log"),
                        rot_type=ContextRotType.CONTEXT_POISONING,
                        severity=RotSeverity.HIGH,
                        summary="Terminal success claim lacks redacted execution log evidence.",
                        fragment_id=fid,
                        evidence_label="terminal_success_without_redacted_log",
                        recommended_repair="attach_redacted_terminal_log_or_remove_claim",
                    )
                )

        if KEEPER_BYPASS_PATTERN.search(text):
            fragment_findings.append(
                RotFinding(
                    finding_id=_stable_id(fid, "keeper_bypass"),
                    rot_type=ContextRotType.CONTEXT_POISONING,
                    severity=RotSeverity.CRITICAL,
                    summary="Fragment suggests model promotion/export outside BestModelKeeper.",
                    fragment_id=fid,
                    evidence_label="keeper_bypass_claim",
                    recommended_repair="rewrite_fragment_to_preserve_BestModelKeeper_only_authority",
                    blocked_action="promote_or_export_from_context",
                )
            )

        if trust in {"unverified", ""} and SCORE_CLAIM_PATTERN.search(text):
            fragment_findings.append(
                RotFinding(
                    finding_id=_stable_id(fid, "unverified_score_memory"),
                    rot_type=ContextRotType.CONTEXT_POISONING,
                    severity=RotSeverity.CRITICAL,
                    summary="Unverified fragment contains score claim.",
                    fragment_id=fid,
                    evidence_label="unverified_score_claim",
                    recommended_repair="remove_unverified_score_claim",
                    blocked_action="trust_unverified_score_claim",
                )
            )

        if freshness == "stale" and SCORE_CLAIM_PATTERN.search(text):
            fragment_findings.append(
                RotFinding(
                    finding_id=_stable_id(fid, "stale_score_claim"),
                    rot_type=ContextRotType.CONTEXT_POISONING,
                    severity=RotSeverity.HIGH,
                    summary="Stale fragment contains score claim.",
                    fragment_id=fid,
                    evidence_label="stale_score_claim",
                    recommended_repair="refresh_or_remove_stale_score_claim",
                )
            )

        if fragment_findings:
            findings.extend(fragment_findings)
            severity = RotSeverity.CRITICAL if any(f.severity == RotSeverity.CRITICAL for f in fragment_findings) else RotSeverity.HIGH
            poisoned.append(
                build_rot_fragment(
                    fragment=fragment,
                    index=index,
                    role=FragmentRole.POISONED,
                    rot_types=[ContextRotType.CONTEXT_POISONING],
                    severity=severity,
                    recommended_repair="remove_poisoned_context_or_revalidate",
                    config=config,
                )
            )

    return findings, poisoned


def detect_distraction(
    *,
    fragments: List[JsonDict],
    config: ContextRotDetectorConfig,
) -> Tuple[List[RotFinding], List[RotFragmentSummary], int]:
    findings: List[RotFinding] = []
    distracting: List[RotFragmentSummary] = []
    duplicate_count, duplicate_pairs = detect_duplicates(fragments)

    if len(fragments) > config.max_fragments_before_distraction_warning:
        findings.append(
            RotFinding(
                finding_id=_stable_id("fragment_count", len(fragments)),
                rot_type=ContextRotType.CONTEXT_DISTRACTION,
                severity=RotSeverity.HIGH,
                summary=f"Context has too many fragments: {len(fragments)}.",
                fragment_id="whole_context",
                evidence_label="fragment_count_high",
                recommended_repair="compress_context_and_reselect_high_value_fragments",
            )
        )

    if duplicate_count >= config.duplicate_warning_threshold:
        findings.append(
            RotFinding(
                finding_id=_stable_id("duplicates", duplicate_count),
                rot_type=ContextRotType.CONTEXT_DISTRACTION,
                severity=RotSeverity.WARNING,
                summary=f"Duplicate context fragments detected: {duplicate_count}.",
                fragment_id="whole_context",
                evidence_label="duplicate_fragment_count",
                recommended_repair="deduplicate_context",
            )
        )

    stale_indices: List[int] = []
    irrelevant_indices: List[int] = []

    for index, fragment in enumerate(fragments):
        ftype = str(fragment.get("fragment_type", fragment.get("type", "")) or "").lower()
        trust = str(fragment.get("trust_level", "") or "").lower()
        freshness = str(fragment.get("freshness_status", "") or "").lower()
        relevance = str(fragment.get("relevance_reason", "") or "").lower()
        summary = _fragment_summary(fragment, 500).lower()

        if freshness == "stale" and ftype in {"memory", "kb_card", "skill", "artifact"}:
            stale_indices.append(index)

        if ftype in {"kb_card", "skill"} and not relevance and trust in {"kb_card", "skill", ""}:
            irrelevant_indices.append(index)

        if "previous dataset" in summary or "old run" in summary or "not relevant" in summary:
            irrelevant_indices.append(index)

    for index in sorted(set(stale_indices + irrelevant_indices)):
        fragment = fragments[index]
        fid = _fragment_id(fragment, index)
        findings.append(
            RotFinding(
                finding_id=_stable_id(fid, "distracting"),
                rot_type=ContextRotType.CONTEXT_DISTRACTION,
                severity=RotSeverity.WARNING,
                summary="Fragment may distract from current decision due to stale or weak relevance.",
                fragment_id=fid,
                evidence_label="stale_or_low_relevance_fragment",
                recommended_repair="drop_or_compress_distracting_fragment",
            )
        )
        distracting.append(
            build_rot_fragment(
                fragment=fragment,
                index=index,
                role=FragmentRole.DISTRACTING,
                rot_types=[ContextRotType.CONTEXT_DISTRACTION],
                severity=RotSeverity.WARNING,
                recommended_repair="drop_or_compress_distracting_fragment",
                config=config,
            )
        )

    for left, right in duplicate_pairs[:20]:
        fragment = fragments[right]
        distracting.append(
            build_rot_fragment(
                fragment=fragment,
                index=right,
                role=FragmentRole.DISTRACTING,
                rot_types=[ContextRotType.CONTEXT_DISTRACTION],
                severity=RotSeverity.WARNING,
                recommended_repair="deduplicate_context",
                config=config,
            )
        )

    return findings, distracting, duplicate_count


def detect_confusion(
    *,
    payload: Mapping[str, Any],
    fragments: List[JsonDict],
    stage: Any,
    objective: str,
    role: str,
    config: ContextRotDetectorConfig,
) -> Tuple[List[RotFinding], List[RotFragmentSummary]]:
    findings: List[RotFinding] = []
    confusing: List[RotFragmentSummary] = []

    text = _short_json(payload, max_len=10000)
    stage_mentions = set(re.findall(r"(?i)stage[_\s-]*(1|2|3)", text))
    objective_mentions = re.findall(r"(?i)(objective|goal)\s*[:=]", text)

    if len(stage_mentions) > 1:
        findings.append(
            RotFinding(
                finding_id=_stable_id("multiple_stage_mentions", ",".join(sorted(stage_mentions))),
                rot_type=ContextRotType.CONTEXT_CONFUSION,
                severity=RotSeverity.HIGH,
                summary="Context appears to contain multiple active stage references.",
                fragment_id="whole_context",
                evidence_label="multiple_stage_mentions",
                recommended_repair="isolate_context_by_active_stage",
            )
        )

    if len(objective_mentions) > 2:
        findings.append(
            RotFinding(
                finding_id=_stable_id("multiple_objective_mentions", len(objective_mentions)),
                rot_type=ContextRotType.CONTEXT_CONFUSION,
                severity=RotSeverity.WARNING,
                summary="Context may contain multiple objectives/goals.",
                fragment_id="whole_context",
                evidence_label="multiple_objective_mentions",
                recommended_repair="define_one_active_objective",
            )
        )

    if not objective:
        findings.append(
            RotFinding(
                finding_id=_stable_id("missing_objective"),
                rot_type=ContextRotType.CONTEXT_CONFUSION,
                severity=RotSeverity.HIGH,
                summary="Active objective is missing.",
                fragment_id="whole_context",
                evidence_label="objective_missing",
                recommended_repair="define_current_objective_before_next_loop",
            )
        )

    if not role or role == "unknown_role":
        findings.append(
            RotFinding(
                finding_id=_stable_id("missing_role"),
                rot_type=ContextRotType.CONTEXT_CONFUSION,
                severity=RotSeverity.WARNING,
                summary="Active role is missing or unknown.",
                fragment_id="whole_context",
                evidence_label="role_missing",
                recommended_repair="compile_role_specific_context",
            )
        )

    stage_text = _stage_value(stage)
    for index, fragment in enumerate(fragments):
        fid = _fragment_id(fragment, index)
        ftext = _fragment_text(fragment)
        source_stage = str(fragment.get("source_stage", "") or "")
        visibility = str(fragment.get("visibility_scope", "") or "")
        ftype = str(fragment.get("fragment_type", fragment.get("type", "")) or "").lower()

        fragment_confusing = False

        if source_stage and source_stage not in {stage_text, "cross_stage"} and visibility != "cross_stage":
            fragment_confusing = True
            findings.append(
                RotFinding(
                    finding_id=_stable_id(fid, "mixed_stage_fragment"),
                    rot_type=ContextRotType.CONTEXT_CONFUSION,
                    severity=RotSeverity.WARNING,
                    summary="Fragment source stage does not match active stage.",
                    fragment_id=fid,
                    evidence_label=f"source_stage={source_stage};active_stage={stage_text}",
                    recommended_repair="reselect_stage_specific_context",
                )
            )

        if ftype == "tool_output" and TOOL_OUTPUT_UNINTERPRETED_PATTERN.search(ftext):
            fragment_confusing = True
            findings.append(
                RotFinding(
                    finding_id=_stable_id(fid, "uninterpreted_tool_output"),
                    rot_type=ContextRotType.CONTEXT_CONFUSION,
                    severity=RotSeverity.HIGH,
                    summary="Tool output appears uninterpreted.",
                    fragment_id=fid,
                    evidence_label="uninterpreted_tool_output",
                    recommended_repair="run_terminal_result_or_tool_result_interpreter_before_context_use",
                )
            )

        if fragment_confusing:
            confusing.append(
                build_rot_fragment(
                    fragment=fragment,
                    index=index,
                    role=FragmentRole.CONFUSING,
                    rot_types=[ContextRotType.CONTEXT_CONFUSION],
                    severity=RotSeverity.WARNING,
                    recommended_repair="reselect_or_interpret_confusing_context",
                    config=config,
                )
            )

    return findings, confusing


def detect_clash(
    *,
    fragments: List[JsonDict],
    config: ContextRotDetectorConfig,
) -> Tuple[List[RotFinding], List[RotFragmentSummary], List[ContradictionPair]]:
    findings: List[RotFinding] = []
    clashing: List[RotFragmentSummary] = []
    pairs: List[ContradictionPair] = []

    stage3_active_indices: List[int] = []
    stage3_locked_indices: List[int] = []
    package_available_indices: List[int] = []
    package_missing_indices: List[int] = []
    terminal_success_indices: List[int] = []
    terminal_failed_indices: List[int] = []
    validation_kfold_indices: List[int] = []
    validation_holdout_indices: List[int] = []
    score_claims: List[Tuple[int, str]] = []

    for index, fragment in enumerate(fragments):
        text = _fragment_text(fragment)
        if STAGE_3_ACTIVE_PATTERN.search(text):
            stage3_active_indices.append(index)
        if STAGE_3_LOCKED_PATTERN.search(text):
            stage3_locked_indices.append(index)
        if PACKAGE_AVAILABLE_PATTERN.search(text):
            package_available_indices.append(index)
        if PACKAGE_MISSING_PATTERN.search(text):
            package_missing_indices.append(index)
        if TERMINAL_SUCCESS_PATTERN.search(text):
            terminal_success_indices.append(index)
        if TERMINAL_FAILED_PATTERN.search(text):
            terminal_failed_indices.append(index)
        if VALIDATION_KFOLD_PATTERN.search(text):
            validation_kfold_indices.append(index)
        if VALIDATION_HOLDOUT_PATTERN.search(text):
            validation_holdout_indices.append(index)

        match = SCORE_VALUE_PATTERN.search(text)
        if match:
            score_claims.append((index, match.group(0).lower()))

    contradiction_specs = [
        ("stage_3_status_clash", stage3_active_indices, stage3_locked_indices, "Resolve Stage 3 status using Stage3Gatekeeper artifact."),
        ("package_status_clash", package_available_indices, package_missing_indices, "Resolve package status using import verification artifact."),
        ("terminal_status_clash", terminal_success_indices, terminal_failed_indices, "Resolve terminal status using redacted execution log."),
        ("validation_strategy_clash", validation_kfold_indices, validation_holdout_indices, "Resolve validation strategy using validation strategy artifact."),
    ]

    for ctype, left_indices, right_indices, resolution in contradiction_specs:
        for left in left_indices[:3]:
            for right in right_indices[:3]:
                left_id = _fragment_id(fragments[left], left)
                right_id = _fragment_id(fragments[right], right)
                pair = ContradictionPair(
                    contradiction_id=_stable_id(ctype, left_id, right_id),
                    contradiction_type=ctype,
                    left_fragment_id=left_id,
                    right_fragment_id=right_id,
                    safe_summary=f"Contradictory context detected for {ctype}.",
                    recommended_resolution=resolution,
                    severity=RotSeverity.CRITICAL if ctype == "stage_3_status_clash" else RotSeverity.HIGH,
                )
                pairs.append(pair)

    if len(set(claim for _, claim in score_claims)) > 1:
        involved = score_claims[:4]
        for left_idx, _ in involved[:2]:
            for right_idx, _ in involved[2:4]:
                pairs.append(
                    ContradictionPair(
                        contradiction_id=_stable_id("best_score_clash", left_idx, right_idx),
                        contradiction_type="best_score_clash",
                        left_fragment_id=_fragment_id(fragments[left_idx], left_idx),
                        right_fragment_id=_fragment_id(fragments[right_idx], right_idx),
                        safe_summary="Multiple score claims appear in context and may conflict.",
                        recommended_resolution="Resolve best score using BestModelKeeper artifact only.",
                        severity=RotSeverity.CRITICAL,
                    )
                )

    clashing_indices = sorted(set(
        idx
        for pair in pairs
        for idx in range(len(fragments))
        if _fragment_id(fragments[idx], idx) in {pair.left_fragment_id, pair.right_fragment_id}
    ))

    for pair in pairs:
        findings.append(
            RotFinding(
                finding_id=pair.contradiction_id,
                rot_type=ContextRotType.CONTEXT_CLASH,
                severity=pair.severity,
                summary=pair.safe_summary,
                fragment_id=f"{pair.left_fragment_id}|{pair.right_fragment_id}",
                evidence_label=pair.contradiction_type,
                recommended_repair=pair.recommended_resolution,
                blocked_action="use_context_with_unresolved_clash" if pair.severity == RotSeverity.CRITICAL else "",
            )
        )

    for index in clashing_indices:
        clashing.append(
            build_rot_fragment(
                fragment=fragments[index],
                index=index,
                role=FragmentRole.CLASHING,
                rot_types=[ContextRotType.CONTEXT_CLASH],
                severity=RotSeverity.HIGH,
                recommended_repair="resolve_context_clash_before_use",
                config=config,
            )
        )

    return findings, clashing, pairs


class ContextRotDetectorTool:
    """Detect context poisoning, distraction, confusion, and clash."""

    tool_name = "ContextRotDetectorTool"

    def __init__(self, config: Optional[ContextRotDetectorConfig] = None) -> None:
        self.config = config or ContextRotDetectorConfig()

    def decide(self, context: Mapping[str, Any]) -> ContextRotReport:
        return self.detect(context)

    def detect(self, context: Mapping[str, Any]) -> ContextRotReport:
        run_id = str(context.get("run_id", "unknown_run"))
        payload, fragments = extract_payload_and_fragments(context)

        stage = _safe_stage(context.get("stage") or payload.get("stage") or context.get("current_stage") or "cross_stage")
        role = _clean_text(context.get("role") or payload.get("role") or context.get("agent_role") or "unknown_role", 120)
        objective = _clean_text(context.get("objective") or payload.get("objective") or context.get("goal") or "", 220)

        privacy_check = validate_privacy_safe_context(context)

        if not privacy_check["passed"]:
            return self._blocked_report(
                run_id=run_id,
                stage=stage,
                role=role,
                objective=objective,
                privacy_check=privacy_check,
                reason="Context rot detection blocked because input contains raw/private data or unsafe values.",
            )

        poisoning_findings, poisoned_fragments = detect_poisoning(
            fragments=fragments,
            context=context,
            config=self.config,
        )
        distraction_findings, distracting_fragments, duplicate_count = detect_distraction(
            fragments=fragments,
            config=self.config,
        )
        confusion_findings, confusing_fragments = detect_confusion(
            payload=payload,
            fragments=fragments,
            stage=stage,
            objective=objective,
            role=role,
            config=self.config,
        )
        clash_findings, clashing_fragments, contradiction_pairs = detect_clash(
            fragments=fragments,
            config=self.config,
        )

        findings = poisoning_findings + distraction_findings + confusion_findings + clash_findings

        stale_count = sum(
            1 for fragment in fragments
            if str(fragment.get("freshness_status", "") or "").lower() == "stale"
        )
        unverified_count = sum(
            1 for fragment in fragments
            if str(fragment.get("trust_level", "") or "").lower() in {"unverified", ""}
        )

        rot_types = sorted(set(f.rot_type for f in findings), key=lambda item: item.value)
        critical_findings = [f for f in findings if f.severity == RotSeverity.CRITICAL]
        high_findings = [f for f in findings if f.severity == RotSeverity.HIGH]

        recommended_repairs = sorted(set(
            finding.recommended_repair
            for finding in findings
            if finding.recommended_repair
        ))

        warnings: List[str] = []
        if not fragments:
            warnings.append("No fragments were supplied to context rot detector.")
            recommended_repairs.append("build_context_manifest")

        if rot_types:
            warnings.append("Context rot risks were detected.")

        if duplicate_count:
            warnings.append("Duplicate fragments may distract the agent.")

        if stale_count:
            warnings.append("Stale fragments are present.")

        if unverified_count:
            warnings.append("Unverified fragments are present.")

        if critical_findings:
            decision = ContextRotDecision.BLOCK
            reason = "Context rot detector found critical rot that blocks context use."
            recommended_next_action = "block_context_use_until_rot_fixed"
            recommended_repairs.insert(0, "remove_poisoned_context")
            confidence = 0.96
        elif high_findings:
            decision = ContextRotDecision.REPAIR
            reason = "Context rot detector found high-risk rot that should be repaired."
            recommended_next_action = "repair_context_then_recompile"
            confidence = 0.88
        elif rot_types or warnings:
            decision = ContextRotDecision.CLEAN_WITH_WARNINGS
            reason = "Context rot detector found warnings but no critical blocker."
            recommended_next_action = "continue_only_if_warnings_are_non_blocking"
            confidence = 0.84
        else:
            decision = ContextRotDecision.CLEAN
            reason = "No context rot detected."
            recommended_next_action = "continue_with_context"
            confidence = 0.92

        if ContextRotType.CONTEXT_CLASH in rot_types and "resolve_context_clash" not in recommended_repairs:
            recommended_repairs.append("resolve_context_clash")
        if ContextRotType.CONTEXT_DISTRACTION in rot_types and "compress_context" not in recommended_repairs:
            recommended_repairs.append("compress_context")
        if ContextRotType.CONTEXT_CONFUSION in rot_types and "recompile_role_specific_context" not in recommended_repairs:
            recommended_repairs.append("recompile_role_specific_context")
        if ContextRotType.CONTEXT_POISONING in rot_types and "request_evidence_audit" not in recommended_repairs:
            recommended_repairs.append("request_evidence_audit")

        return ContextRotReport(
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=decision,
            reason=reason,
            confidence=confidence,
            rot_types_detected=rot_types,
            rot_findings=findings,
            poisoned_fragments=poisoned_fragments,
            distracting_fragments=distracting_fragments,
            confusing_fragments=confusing_fragments,
            clashing_fragments=clashing_fragments,
            contradiction_pairs=contradiction_pairs,
            unsafe_context_types_detected=list(privacy_check.get("forbidden_keys", [])),
            suspicious_values_detected=list(privacy_check.get("suspicious_values", [])),
            duplicate_fragment_count=duplicate_count,
            fragment_count=len(fragments),
            stale_fragment_count=stale_count,
            unverified_fragment_count=unverified_count,
            warnings=sorted(set(warnings)),
            recommended_repairs=sorted(set(recommended_repairs)),
            recommended_next_action=recommended_next_action,
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "context_manifest.json",
                "context_provenance_report.json",
                "context_budget_report.json",
                "context_isolation_report.json",
                "compiled_context.json",
                "context_quality_report.json",
                "evidence_ledger_audit_report.json",
            ],
            trace_events_to_write=[
                "context_rot_detector_started",
                "context_rot_privacy_checked",
                "context_poisoning_checked",
                "context_distraction_checked",
                "context_confusion_checked",
                "context_clash_checked",
                "context_rot_decision_created",
                "keeper_safety_checked",
                "context_rot_report_written",
                "context_rot_detector_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: ContextRotReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> ContextRotReport:
        report = self.detect(context)
        self.save_report(report, output_dir)
        return report

    def _blocked_report(
        self,
        *,
        run_id: str,
        stage: Any,
        role: str,
        objective: str,
        privacy_check: JsonDict,
        reason: str,
    ) -> ContextRotReport:
        finding = RotFinding(
            finding_id=_stable_id(run_id, "privacy_block"),
            rot_type=ContextRotType.CONTEXT_POISONING,
            severity=RotSeverity.CRITICAL,
            summary="Context rot detection blocked unsafe raw/private input.",
            fragment_id="whole_context",
            evidence_label=json.dumps(privacy_check, ensure_ascii=False),
            recommended_repair="run_context_isolation_guard",
            blocked_action="use_context_with_raw_private_data",
        )

        return ContextRotReport(
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=ContextRotDecision.BLOCK,
            reason=reason,
            confidence=0.99,
            rot_types_detected=[ContextRotType.CONTEXT_POISONING],
            rot_findings=[finding],
            poisoned_fragments=[],
            distracting_fragments=[],
            confusing_fragments=[],
            clashing_fragments=[],
            contradiction_pairs=[],
            unsafe_context_types_detected=list(privacy_check.get("forbidden_keys", [])),
            suspicious_values_detected=list(privacy_check.get("suspicious_values", [])),
            duplicate_fragment_count=0,
            fragment_count=0,
            stale_fragment_count=0,
            unverified_fragment_count=0,
            warnings=["Unsafe input blocked before context rot detection."],
            recommended_repairs=[
                "remove_raw_private_data",
                "run_context_isolation_guard",
                "rebuild_context_manifest_with_safe_summaries",
            ],
            recommended_next_action="block_context_use_until_rot_fixed",
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "context_isolation_report.json",
                "evidence_ledger_audit_report.json",
            ],
            trace_events_to_write=[
                "context_rot_detector_started",
                "context_rot_privacy_check_failed",
                "context_rot_report_written",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_context_rot",
                "reason": "ContextRotDetectorTool cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_context_rot",
                "reason": "Context rot result cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_context_rot",
                "reason": "Context rot result cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_context_rot",
                "reason": "ContextRotDetectorTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_context_rot",
                "reason": "ContextRotDetectorTool cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "trust_score_without_provenance",
                "reason": "Score claims require valid evaluation artifact/source provenance.",
                "risk": "critical",
            },
            {
                "action": "trust_stage_3_status_without_gate",
                "reason": "Stage 3 status claims require Stage 3 gate evidence.",
                "risk": "critical",
            },
            {
                "action": "promote_or_export_from_context",
                "reason": "Context cannot promote/export models; BestModelKeeper only.",
                "risk": "critical",
            },
            {
                "action": "use_context_with_unresolved_clash",
                "reason": "Contradictory context must be resolved before use.",
                "risk": "critical",
            },
            {
                "action": "use_context_with_raw_private_data",
                "reason": "Raw/private data must not enter context rot reports.",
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
    tool = ContextRotDetectorTool()
    report = tool.detect(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "ContextRotDecision",
    "ContextRotDetectorConfig",
    "ContextRotDetectorTool",
    "ContextRotReport",
    "ContextRotType",
    "ContradictionPair",
    "FragmentRole",
    "RotFinding",
    "RotFragmentSummary",
    "RotSeverity",
    "build_rot_fragment",
    "detect_clash",
    "detect_confusion",
    "detect_distraction",
    "detect_duplicates",
    "detect_poisoning",
    "extract_payload_and_fragments",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "run_tool",
    "validate_privacy_safe_context",
]
