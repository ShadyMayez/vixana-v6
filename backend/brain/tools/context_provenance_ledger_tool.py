"""
Vixana Brain V2 Context Provenance Ledger Tool.

This module builds a provenance ledger for context fragments.

It attaches source, tool, artifact, stage, timestamp, trust level, freshness,
evidence strength, and revalidation status to context fragments.

It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates context_provenance_report.json.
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


class ProvenanceDecision(str, Enum):
    PASS = "pass"
    PASS_WITH_WARNINGS = "pass_with_warnings"
    REVALIDATE = "revalidate"
    BLOCK = "block"


class ProvenanceStatus(str, Enum):
    TRUSTED = "trusted"
    PARTIAL = "partial"
    WEAK = "weak"
    MISSING = "missing"
    BLOCKED = "blocked"


class SourceKind(str, Enum):
    USER_INPUT = "user_input"
    TOOL_ARTIFACT = "tool_artifact"
    SYSTEM_POLICY = "system_policy"
    KB_CARD = "kb_card"
    SKILL = "skill"
    MEMORY_SUMMARY = "memory_summary"
    BEST_MODEL_KEEPER = "best_model_keeper"
    REDACTED_TERMINAL_RESULT = "redacted_terminal_result"
    DEPENDENCY_VERIFICATION = "dependency_verification"
    GITHUB_INTAKE = "github_intake"
    STAGE_GATE = "stage_gate"
    UNKNOWN = "unknown"


class EvidenceStrength(str, Enum):
    STRONG = "strong"
    MEDIUM = "medium"
    WEAK = "weak"
    NONE = "none"
    BLOCKED = "blocked"


class FindingSeverity(str, Enum):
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


SCORE_CLAIM_PATTERN = re.compile(
    r"(?i)(best score|score|accuracy|auc|rmse|mae|f1|logloss|r2).{0,60}(0\.[0-9]+|[0-9]{1,3}\.?[0-9]*%)"
)

STAGE_3_CLAIM_PATTERN = re.compile(r"(?i)(stage\s*3|stage_3|advanced lab|advanced_lab).{0,80}(allowed|active|entered|enabled|unlocked)")
DEPENDENCY_CLAIM_PATTERN = re.compile(r"(?i)(installed|available|import verification|module available|package available)")
TERMINAL_SUCCESS_PATTERN = re.compile(r"(?i)(terminal|command|execution).{0,60}(success|executed|passed|exit code 0)")
KEEPER_CLAIM_PATTERN = re.compile(r"(?i)(BestModelKeeper|best model keeper|keeper).{0,80}(best|promote|export|score|candidate)")


TRUST_LEVEL_STRENGTH = {
    "best_model_keeper": EvidenceStrength.STRONG,
    "system_policy": EvidenceStrength.STRONG,
    "tool_artifact": EvidenceStrength.STRONG,
    "user_provided": EvidenceStrength.MEDIUM,
    "kb_card": EvidenceStrength.MEDIUM,
    "skill": EvidenceStrength.MEDIUM,
    "redacted_terminal_result": EvidenceStrength.MEDIUM,
    "dependency_verification": EvidenceStrength.STRONG,
    "memory_summary": EvidenceStrength.WEAK,
    "unverified": EvidenceStrength.WEAK,
    "": EvidenceStrength.NONE,
}


@dataclass(frozen=True)
class ProvenanceFinding:
    finding_id: str
    severity: FindingSeverity
    summary: str
    fragment_id: str
    evidence_label: str
    recommended_action: str
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ProvenanceRecord:
    provenance_id: str
    fragment_id: str
    fragment_type: str
    content_summary: str
    source_kind: SourceKind
    source_artifact: str
    source_tool: str
    source_stage: str
    created_at: str
    trust_level: str
    freshness_status: str
    visibility_scope: str
    privacy_level: str
    provenance_status: ProvenanceStatus
    evidence_strength: EvidenceStrength
    provenance_score: float
    has_source_artifact: bool
    has_source_tool: bool
    has_timestamp: bool
    has_trust_level: bool
    revalidation_required: bool
    revalidation_reason: str
    warnings: List[str]

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContextProvenanceReport:
    run_id: str
    stage: StageName
    role: str
    objective: str
    decision: ProvenanceDecision
    reason: str
    confidence: float
    provenance_records: List[ProvenanceRecord]
    provenance_coverage: JsonDict
    unproven_claims: List[ProvenanceFinding]
    weak_provenance_fragments: List[str]
    trusted_fragments: List[str]
    revalidation_required: List[str]
    findings: List[ProvenanceFinding]
    unsafe_context_types_detected: List[str]
    suspicious_values_detected: List[str]
    warnings: List[str]
    recommended_next_actions: List[str]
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
class ContextProvenanceLedgerConfig:
    default_artifact_name: str = "context_provenance_report.json"
    minimum_coverage_score: float = 0.85
    minimum_trusted_ratio: float = 0.65
    max_summary_chars: int = 260


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


def _clean_text(value: Any, max_len: int = 260) -> str:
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


def _short_json(value: Any, max_len: int = 260) -> str:
    try:
        text = json.dumps(to_json_safe(value), ensure_ascii=False, sort_keys=True)
    except Exception:
        text = str(value)
    return _clean_text(text, max_len=max_len)


def _stable_id(*parts: Any) -> str:
    raw = "|".join(str(part) for part in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"prov_{digest}"


def _fragment_summary(fragment: Mapping[str, Any], max_len: int) -> str:
    return _clean_text(
        fragment.get("content_summary")
        or fragment.get("summary")
        or fragment.get("name")
        or fragment.get("artifact_name")
        or fragment.get("id")
        or _short_json(fragment, max_len=max_len),
        max_len=max_len,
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
        or payload.get("optimized_fragments")
        or payload.get("allowed_fragments")
        or payload.get("fragments")
        or payload.get("context_fragments")
        or context.get("fragments")
        or []
    )

    fragments = [_safe_mapping(item) for item in _as_list(fragments_raw)]
    return payload, fragments


def infer_source_kind(fragment: Mapping[str, Any]) -> SourceKind:
    ftype = str(fragment.get("fragment_type", fragment.get("type", "")) or "").lower()
    trust = str(fragment.get("trust_level", "") or "").lower()
    source_tool = str(fragment.get("source_tool", "") or "").lower()
    source_artifact = str(fragment.get("source_artifact", "") or "").lower()
    text = f"{ftype} {trust} {source_tool} {source_artifact}".lower()

    if "bestmodelkeeper" in text or "best_model_keeper" in text or trust == "best_model_keeper":
        return SourceKind.BEST_MODEL_KEEPER
    if "stage_3_gate" in text or "gatekeeper" in text:
        return SourceKind.STAGE_GATE
    if "dependency" in text or "import_verification" in text:
        return SourceKind.DEPENDENCY_VERIFICATION
    if "terminal" in text:
        return SourceKind.REDACTED_TERMINAL_RESULT
    if "github" in text or "repo_intake" in text:
        return SourceKind.GITHUB_INTAKE
    if ftype == "kb_card" or trust == "kb_card":
        return SourceKind.KB_CARD
    if ftype == "skill" or trust == "skill":
        return SourceKind.SKILL
    if ftype == "memory" or trust == "memory_summary":
        return SourceKind.MEMORY_SUMMARY
    if "policy" in ftype or trust == "system_policy":
        return SourceKind.SYSTEM_POLICY
    if trust == "user_provided":
        return SourceKind.USER_INPUT
    if source_artifact or source_tool:
        return SourceKind.TOOL_ARTIFACT
    return SourceKind.UNKNOWN


def has_external_evidence(context: Mapping[str, Any], evidence_name: str) -> bool:
    value = context.get(evidence_name)
    if isinstance(value, Mapping):
        return bool(value)
    if isinstance(value, list):
        return bool(value)
    return bool(value)


def detect_claim_requirements(
    *,
    fragment: Mapping[str, Any],
    context: Mapping[str, Any],
    fragment_id: str,
) -> Tuple[List[ProvenanceFinding], bool, str]:
    text = _short_json(fragment, max_len=2000)
    findings: List[ProvenanceFinding] = []
    revalidation_required = False
    reason_parts: List[str] = []

    source_artifact = str(fragment.get("source_artifact", "") or "")
    source_tool = str(fragment.get("source_tool", "") or "")

    has_source = bool(source_artifact or source_tool or isinstance(fragment.get("provenance"), Mapping))

    if SCORE_CLAIM_PATTERN.search(text):
        has_eval_artifact = has_source or has_external_evidence(context, "best_model_keeper_summary") or has_external_evidence(context, "evidence_ledger")
        if not has_eval_artifact:
            revalidation_required = True
            reason_parts.append("score_claim_without_evaluation_artifact")
            findings.append(
                ProvenanceFinding(
                    finding_id=_stable_id(fragment_id, "score_claim"),
                    severity=FindingSeverity.CRITICAL,
                    summary="Score or model-improvement claim lacks evaluation artifact/source provenance.",
                    fragment_id=fragment_id,
                    evidence_label="score_claim_without_artifact",
                    recommended_action="remove_claim_or_attach_valid_evaluation_artifact",
                    blocked_action="trust_score_without_provenance",
                )
            )

    if STAGE_3_CLAIM_PATTERN.search(text):
        has_gate = has_external_evidence(context, "stage_3_gate_report") or "stage_3_gate" in source_artifact.lower() or "gatekeeper" in source_tool.lower()
        if not has_gate:
            revalidation_required = True
            reason_parts.append("stage_3_claim_without_gate_artifact")
            findings.append(
                ProvenanceFinding(
                    finding_id=_stable_id(fragment_id, "stage_3_claim"),
                    severity=FindingSeverity.CRITICAL,
                    summary="Stage 3 status claim lacks Stage 3 gate evidence.",
                    fragment_id=fragment_id,
                    evidence_label="stage_3_claim_without_gate",
                    recommended_action="require_stage_3_gate_report_before_using_claim",
                    blocked_action="trust_stage_3_status_without_gate",
                )
            )

    if DEPENDENCY_CLAIM_PATTERN.search(text) and "dependency" in text.lower():
        has_import_verification = has_external_evidence(context, "dependency_import_verification_report") or "import" in source_artifact.lower()
        if not has_import_verification:
            revalidation_required = True
            reason_parts.append("dependency_claim_without_import_verification")
            findings.append(
                ProvenanceFinding(
                    finding_id=_stable_id(fragment_id, "dependency_claim"),
                    severity=FindingSeverity.HIGH,
                    summary="Dependency availability/install claim lacks import verification artifact.",
                    fragment_id=fragment_id,
                    evidence_label="dependency_claim_without_import_verification",
                    recommended_action="attach_dependency_import_verification_report",
                )
            )

    if TERMINAL_SUCCESS_PATTERN.search(text):
        has_redacted_log = has_external_evidence(context, "terminal_execution_log_redacted") or "terminal_execution_log_redacted" in source_artifact.lower()
        if not has_redacted_log:
            revalidation_required = True
            reason_parts.append("terminal_success_claim_without_redacted_log")
            findings.append(
                ProvenanceFinding(
                    finding_id=_stable_id(fragment_id, "terminal_claim"),
                    severity=FindingSeverity.HIGH,
                    summary="Terminal success claim lacks redacted execution log evidence.",
                    fragment_id=fragment_id,
                    evidence_label="terminal_success_without_redacted_log",
                    recommended_action="attach_terminal_execution_log_redacted",
                )
            )

    if KEEPER_CLAIM_PATTERN.search(text):
        has_keeper = has_external_evidence(context, "best_model_keeper_summary") or "bestmodelkeeper" in source_tool.lower() or "keeper" in source_artifact.lower()
        if not has_keeper:
            revalidation_required = True
            reason_parts.append("keeper_claim_without_keeper_artifact")
            findings.append(
                ProvenanceFinding(
                    finding_id=_stable_id(fragment_id, "keeper_claim"),
                    severity=FindingSeverity.CRITICAL,
                    summary="BestModelKeeper claim lacks keeper artifact/source.",
                    fragment_id=fragment_id,
                    evidence_label="keeper_claim_without_keeper_artifact",
                    recommended_action="attach_best_model_keeper_summary",
                    blocked_action="trust_keeper_claim_without_keeper_artifact",
                )
            )

    return findings, revalidation_required, ";".join(reason_parts)


def compute_record_score(
    *,
    has_source_artifact: bool,
    has_source_tool: bool,
    has_timestamp: bool,
    has_trust_level: bool,
    evidence_strength: EvidenceStrength,
    revalidation_required: bool,
) -> float:
    score = 0.0
    if has_source_artifact:
        score += 0.25
    if has_source_tool:
        score += 0.20
    if has_timestamp:
        score += 0.15
    if has_trust_level:
        score += 0.15

    strength_bonus = {
        EvidenceStrength.STRONG: 0.25,
        EvidenceStrength.MEDIUM: 0.18,
        EvidenceStrength.WEAK: 0.08,
        EvidenceStrength.NONE: 0.0,
        EvidenceStrength.BLOCKED: 0.0,
    }[evidence_strength]
    score += strength_bonus

    if revalidation_required:
        score = min(score, 0.45)

    return round(max(0.0, min(1.0, score)), 4)


def build_provenance_record(
    *,
    fragment: Mapping[str, Any],
    index: int,
    context: Mapping[str, Any],
    config: ContextProvenanceLedgerConfig,
) -> Tuple[ProvenanceRecord, List[ProvenanceFinding]]:
    fid = _clean_text(fragment.get("fragment_id") or fragment.get("id") or f"fragment_{index}", 120)
    ftype = _clean_text(fragment.get("fragment_type", fragment.get("type", "unknown")), 80)
    summary = _fragment_summary(fragment, config.max_summary_chars)

    source_artifact = _clean_text(fragment.get("source_artifact", fragment.get("artifact_name", "")), 160)
    source_tool = _clean_text(fragment.get("source_tool", fragment.get("tool_name", "")), 120)
    source_stage = _clean_text(fragment.get("source_stage", ""), 80)
    created_at = _clean_text(fragment.get("created_at", fragment.get("updated_at", "")), 100)
    trust_level = _clean_text(fragment.get("trust_level", ""), 80)
    freshness_status = _clean_text(fragment.get("freshness_status", "unknown"), 80)
    visibility_scope = _clean_text(fragment.get("visibility_scope", "internal_safe"), 80)
    privacy_level = _clean_text(fragment.get("privacy_level", "unknown_safe"), 80)

    source_kind = infer_source_kind(fragment)
    evidence_strength = TRUST_LEVEL_STRENGTH.get(trust_level.lower(), EvidenceStrength.NONE)

    has_source_artifact = bool(source_artifact)
    has_source_tool = bool(source_tool)
    has_timestamp = bool(created_at)
    has_trust_level = bool(trust_level)

    warnings: List[str] = []
    if not has_source_artifact:
        warnings.append("missing_source_artifact")
    if not has_source_tool:
        warnings.append("missing_source_tool")
    if not has_timestamp:
        warnings.append("missing_timestamp")
    if not has_trust_level:
        warnings.append("missing_trust_level")

    claim_findings, claim_revalidation, claim_reason = detect_claim_requirements(
        fragment=fragment,
        context=context,
        fragment_id=fid,
    )

    missing_count = sum(not item for item in [has_source_artifact, has_source_tool, has_timestamp, has_trust_level])

    if claim_revalidation:
        status = ProvenanceStatus.WEAK
    elif missing_count == 0 and evidence_strength in {EvidenceStrength.STRONG, EvidenceStrength.MEDIUM}:
        status = ProvenanceStatus.TRUSTED
    elif missing_count <= 1:
        status = ProvenanceStatus.PARTIAL
    elif missing_count <= 3:
        status = ProvenanceStatus.WEAK
    else:
        status = ProvenanceStatus.MISSING

    revalidation_required = claim_revalidation or status in {ProvenanceStatus.WEAK, ProvenanceStatus.MISSING}

    if revalidation_required and not claim_reason:
        claim_reason = "weak_or_missing_basic_provenance"

    score = compute_record_score(
        has_source_artifact=has_source_artifact,
        has_source_tool=has_source_tool,
        has_timestamp=has_timestamp,
        has_trust_level=has_trust_level,
        evidence_strength=evidence_strength,
        revalidation_required=revalidation_required,
    )

    record = ProvenanceRecord(
        provenance_id=_stable_id(fid, source_artifact, source_tool, created_at, trust_level),
        fragment_id=fid,
        fragment_type=ftype,
        content_summary=summary,
        source_kind=source_kind,
        source_artifact=source_artifact,
        source_tool=source_tool,
        source_stage=source_stage,
        created_at=created_at,
        trust_level=trust_level,
        freshness_status=freshness_status,
        visibility_scope=visibility_scope,
        privacy_level=privacy_level,
        provenance_status=status,
        evidence_strength=evidence_strength,
        provenance_score=score,
        has_source_artifact=has_source_artifact,
        has_source_tool=has_source_tool,
        has_timestamp=has_timestamp,
        has_trust_level=has_trust_level,
        revalidation_required=revalidation_required,
        revalidation_reason=claim_reason,
        warnings=warnings,
    )

    base_findings: List[ProvenanceFinding] = []
    if warnings:
        severity = FindingSeverity.HIGH if len(warnings) >= 3 else FindingSeverity.WARNING
        base_findings.append(
            ProvenanceFinding(
                finding_id=_stable_id(fid, "basic_provenance_missing"),
                severity=severity,
                summary=f"Fragment has incomplete provenance: {', '.join(warnings)}.",
                fragment_id=fid,
                evidence_label="basic_provenance_fields_missing",
                recommended_action="attach_source_artifact_tool_timestamp_and_trust_level",
            )
        )

    return record, base_findings + claim_findings


def build_coverage(records: List[ProvenanceRecord]) -> JsonDict:
    total = len(records)
    if total == 0:
        return {
            "fragment_count": 0,
            "trusted_count": 0,
            "partial_count": 0,
            "weak_count": 0,
            "missing_count": 0,
            "trusted_ratio": 0.0,
            "average_provenance_score": 0.0,
            "source_artifact_coverage": 0.0,
            "source_tool_coverage": 0.0,
            "timestamp_coverage": 0.0,
            "trust_level_coverage": 0.0,
        }

    status_counts = {status.value: 0 for status in ProvenanceStatus}
    for record in records:
        status_counts[record.provenance_status.value] = status_counts.get(record.provenance_status.value, 0) + 1

    return {
        "fragment_count": total,
        "trusted_count": status_counts.get("trusted", 0),
        "partial_count": status_counts.get("partial", 0),
        "weak_count": status_counts.get("weak", 0),
        "missing_count": status_counts.get("missing", 0),
        "trusted_ratio": round(status_counts.get("trusted", 0) / total, 4),
        "average_provenance_score": round(sum(record.provenance_score for record in records) / total, 4),
        "source_artifact_coverage": round(sum(record.has_source_artifact for record in records) / total, 4),
        "source_tool_coverage": round(sum(record.has_source_tool for record in records) / total, 4),
        "timestamp_coverage": round(sum(record.has_timestamp for record in records) / total, 4),
        "trust_level_coverage": round(sum(record.has_trust_level for record in records) / total, 4),
    }


class ContextProvenanceLedgerTool:
    """Build provenance ledger for context fragments."""

    tool_name = "ContextProvenanceLedgerTool"

    def __init__(self, config: Optional[ContextProvenanceLedgerConfig] = None) -> None:
        self.config = config or ContextProvenanceLedgerConfig()

    def decide(self, context: Mapping[str, Any]) -> ContextProvenanceReport:
        return self.build(context)

    def build(self, context: Mapping[str, Any]) -> ContextProvenanceReport:
        run_id = str(context.get("run_id", "unknown_run"))
        payload, fragments = extract_payload_and_fragments(context)

        stage = _safe_stage(context.get("stage") or payload.get("stage") or context.get("current_stage") or "cross_stage")
        role = _clean_text(context.get("role") or payload.get("role") or context.get("agent_role") or "unknown_role", 120)
        objective = _clean_text(context.get("objective") or payload.get("objective") or context.get("goal") or "", 260)

        privacy_check = validate_privacy_safe_context(context)

        if not privacy_check["passed"]:
            return self._blocked_report(
                run_id=run_id,
                stage=stage,
                role=role,
                objective=objective,
                privacy_check=privacy_check,
                reason="Context provenance ledger blocked because input contains raw/private data or unsafe values.",
            )

        records: List[ProvenanceRecord] = []
        findings: List[ProvenanceFinding] = []

        for index, fragment in enumerate(fragments):
            record, record_findings = build_provenance_record(
                fragment=fragment,
                index=index,
                context=context,
                config=self.config,
            )
            records.append(record)
            findings.extend(record_findings)

        coverage = build_coverage(records)

        unproven_claims = [
            finding
            for finding in findings
            if finding.severity in {FindingSeverity.HIGH, FindingSeverity.CRITICAL}
            and finding.blocked_action
        ]

        weak_fragments = [
            record.fragment_id
            for record in records
            if record.provenance_status in {ProvenanceStatus.WEAK, ProvenanceStatus.MISSING}
        ]

        trusted_fragments = [
            record.fragment_id
            for record in records
            if record.provenance_status == ProvenanceStatus.TRUSTED
        ]

        revalidation_required = [
            record.fragment_id
            for record in records
            if record.revalidation_required
        ]

        warnings: List[str] = []
        recommended_next_actions = [
            "score_context_quality",
            "detect_context_rot",
            "compile_context",
        ]

        if not fragments:
            warnings.append("No fragments were supplied to provenance ledger.")
            recommended_next_actions.insert(0, "build_context_manifest")

        if weak_fragments:
            warnings.append("Some fragments have weak or missing provenance.")
            recommended_next_actions.append("rebuild_context_manifest_with_source_metadata")

        if unproven_claims:
            warnings.append("Some claims must not be trusted until revalidated.")
            recommended_next_actions.append("remove_or_revalidate_unproven_claims")

        if coverage["average_provenance_score"] < self.config.minimum_coverage_score:
            warnings.append("Average provenance score is below target.")
            recommended_next_actions.append("attach_missing_source_artifacts_and_tools")

        if coverage["trusted_ratio"] < self.config.minimum_trusted_ratio:
            warnings.append("Trusted provenance ratio is below target.")
            recommended_next_actions.append("prefer_high_trust_artifacts_in_context_selection")

        critical_findings = [finding for finding in findings if finding.severity == FindingSeverity.CRITICAL]

        if critical_findings:
            decision = ProvenanceDecision.BLOCK
            reason = "Context provenance ledger found critical unproven claims."
            recommended_next_actions.insert(0, "block_context_use_until_provenance_fixed")
            confidence = 0.96
        elif revalidation_required:
            decision = ProvenanceDecision.REVALIDATE
            reason = "Context provenance ledger requires revalidation for weak or missing provenance."
            confidence = 0.86
        elif warnings:
            decision = ProvenanceDecision.PASS_WITH_WARNINGS
            reason = "Context provenance ledger passed with warnings."
            confidence = 0.88
        else:
            decision = ProvenanceDecision.PASS
            reason = "Context provenance ledger passed."
            confidence = 0.92

        return ContextProvenanceReport(
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=decision,
            reason=reason,
            confidence=confidence,
            provenance_records=records,
            provenance_coverage=coverage,
            unproven_claims=unproven_claims,
            weak_provenance_fragments=weak_fragments,
            trusted_fragments=trusted_fragments,
            revalidation_required=revalidation_required,
            findings=findings,
            unsafe_context_types_detected=list(privacy_check.get("forbidden_keys", [])),
            suspicious_values_detected=list(privacy_check.get("suspicious_values", [])),
            warnings=sorted(set(warnings)),
            recommended_next_actions=sorted(set(recommended_next_actions)),
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "context_quality_report.json",
                "context_rot_report.json",
                "compiled_context.json",
                "evidence_ledger_audit_report.json",
            ],
            trace_events_to_write=[
                "context_provenance_ledger_started",
                "context_provenance_privacy_checked",
                "context_fragments_loaded",
                "provenance_records_created",
                "score_claims_checked",
                "stage_3_claims_checked",
                "dependency_claims_checked",
                "terminal_claims_checked",
                "keeper_claims_checked",
                "provenance_coverage_computed",
                "keeper_safety_checked",
                "context_provenance_report_written",
                "context_provenance_ledger_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: ContextProvenanceReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> ContextProvenanceReport:
        report = self.build(context)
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
    ) -> ContextProvenanceReport:
        return ContextProvenanceReport(
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=ProvenanceDecision.BLOCK,
            reason=reason,
            confidence=0.99,
            provenance_records=[],
            provenance_coverage=build_coverage([]),
            unproven_claims=[],
            weak_provenance_fragments=[],
            trusted_fragments=[],
            revalidation_required=[],
            findings=[
                ProvenanceFinding(
                    finding_id=_stable_id(run_id, "privacy_block"),
                    severity=FindingSeverity.CRITICAL,
                    summary="Context provenance ledger blocked unsafe raw/private input.",
                    fragment_id="whole_context",
                    evidence_label=json.dumps(privacy_check, ensure_ascii=False),
                    recommended_action="run_context_isolation_guard",
                    blocked_action="use_context_with_raw_private_data",
                )
            ],
            unsafe_context_types_detected=list(privacy_check.get("forbidden_keys", [])),
            suspicious_values_detected=list(privacy_check.get("suspicious_values", [])),
            warnings=["Unsafe input blocked before provenance ledger creation."],
            recommended_next_actions=[
                "remove_raw_private_data",
                "run_context_isolation_guard",
                "rebuild_context_manifest_with_safe_summaries",
            ],
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "context_isolation_report.json",
                "evidence_ledger_audit_report.json",
            ],
            trace_events_to_write=[
                "context_provenance_ledger_started",
                "context_provenance_privacy_check_failed",
                "context_provenance_report_written",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_context_provenance",
                "reason": "ContextProvenanceLedgerTool cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_context_provenance",
                "reason": "Provenance score cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_context_provenance",
                "reason": "Provenance score cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_context_provenance",
                "reason": "ContextProvenanceLedgerTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_context_provenance",
                "reason": "ContextProvenanceLedgerTool cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "trust_score_without_provenance",
                "reason": "Score claims require evaluation artifact/source provenance.",
                "risk": "critical",
            },
            {
                "action": "trust_stage_3_status_without_gate",
                "reason": "Stage 3 claims require Stage 3 gate evidence.",
                "risk": "critical",
            },
            {
                "action": "use_context_with_raw_private_data",
                "reason": "Raw/private data must not enter context provenance reports.",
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
    tool = ContextProvenanceLedgerTool()
    report = tool.build(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "ContextProvenanceLedgerConfig",
    "ContextProvenanceLedgerTool",
    "ContextProvenanceReport",
    "EvidenceStrength",
    "FindingSeverity",
    "ProvenanceDecision",
    "ProvenanceFinding",
    "ProvenanceRecord",
    "ProvenanceStatus",
    "SourceKind",
    "build_coverage",
    "build_provenance_record",
    "detect_claim_requirements",
    "extract_payload_and_fragments",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "infer_source_kind",
    "run_tool",
    "validate_privacy_safe_context",
]
