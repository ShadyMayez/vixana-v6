"""
Vixana Brain V2 Context Quality Scorer Tool.

This module scores a context manifest or compiled context using five Context
Engineering criteria:

1. relevance
2. sufficiency
3. isolation
4. economy
5. provenance

It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates context_quality_report.json.
"""

from __future__ import annotations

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


class ContextQualityDecision(str, Enum):
    PASS = "pass"
    PASS_WITH_WARNINGS = "pass_with_warnings"
    REPAIR = "repair"
    BLOCK = "block"


class ContextQualityCriterion(str, Enum):
    RELEVANCE = "relevance"
    SUFFICIENCY = "sufficiency"
    ISOLATION = "isolation"
    ECONOMY = "economy"
    PROVENANCE = "provenance"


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
    r"(?i)(best score|score|accuracy|auc|rmse|mae|f1).{0,40}(0\.[0-9]+|[0-9]{1,3}\.?[0-9]*%)"
)


REQUIRED_BY_STAGE = {
    "stage_1_data_reasoning": [
        "objective",
        "stage_state",
        "target_semantics",
        "metric",
        "data_quality",
        "privacy",
    ],
    "stage_2_modeling": [
        "objective",
        "stage_state",
        "metric",
        "validation",
        "BestModelKeeper",
        "candidate",
        "safety",
    ],
    "stage_3_advanced_lab": [
        "objective",
        "stage_state",
        "stage_3_gate",
        "advanced_recovery",
        "protected_candidate",
        "BestModelKeeper",
        "privacy",
        "safety",
    ],
    "cross_stage": [
        "objective",
        "stage_state",
        "privacy",
        "BestModelKeeper",
    ],
}


CRITERION_WEIGHTS = {
    ContextQualityCriterion.RELEVANCE: 0.25,
    ContextQualityCriterion.SUFFICIENCY: 0.25,
    ContextQualityCriterion.ISOLATION: 0.25,
    ContextQualityCriterion.ECONOMY: 0.10,
    ContextQualityCriterion.PROVENANCE: 0.15,
}


MINIMUM_SCORES = {
    ContextQualityCriterion.RELEVANCE: 0.70,
    ContextQualityCriterion.SUFFICIENCY: 0.70,
    ContextQualityCriterion.ISOLATION: 0.90,
    ContextQualityCriterion.ECONOMY: 0.60,
    ContextQualityCriterion.PROVENANCE: 0.85,
}


@dataclass(frozen=True)
class ContextQualityFinding:
    finding_id: str
    severity: FindingSeverity
    criterion: str
    summary: str
    evidence_label: str
    recommended_repair: str
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContextQualityReport:
    run_id: str
    stage: StageName
    role: str
    objective: str
    decision: ContextQualityDecision
    reason: str
    confidence: float
    overall_score: float
    scores: JsonDict
    failing_criteria: List[str]
    findings: List[ContextQualityFinding]
    critical_blockers: List[str]
    context_rot_risks: List[str]
    missing_required_context: List[str]
    unsafe_context_types_detected: List[str]
    suspicious_values_detected: List[str]
    unproven_claims_detected: List[str]
    duplicate_fragment_count: int
    fragment_count: int
    recommended_repairs: List[str]
    recommended_next_action: str
    blocked_actions: List[JsonDict]
    warnings: List[str]
    artifacts_to_write: List[str]
    expected_followup_artifacts: List[str]
    trace_events_to_write: List[str]
    privacy_check: JsonDict
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContextQualityScorerConfig:
    default_artifact_name: str = "context_quality_report.json"
    max_good_fragments: int = 80
    max_acceptable_fragments: int = 140
    max_summary_chars_before_bloat: int = 900


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


def _stage_value(stage: Any) -> str:
    if isinstance(stage, Enum):
        return str(stage.value)
    return str(stage or "cross_stage")


def _clean_text(value: Any, max_len: int = 500) -> str:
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


def _fragment_text(fragment: Mapping[str, Any]) -> str:
    parts = [
        fragment.get("fragment_type", ""),
        fragment.get("content_summary", ""),
        fragment.get("source_artifact", ""),
        fragment.get("source_tool", ""),
        fragment.get("source_stage", ""),
        fragment.get("trust_level", ""),
        fragment.get("relevance_reason", ""),
        fragment.get("visibility_scope", ""),
        fragment.get("privacy_level", ""),
        fragment.get("freshness_status", ""),
    ]
    return " ".join(str(p) for p in parts if p)


def _all_text(payload: Any, max_chars: int = 25000) -> str:
    try:
        text = json.dumps(to_json_safe(payload), ensure_ascii=False, sort_keys=True)
    except Exception:
        text = str(payload)
    return text[:max_chars]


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


def extract_context_payload(context: Mapping[str, Any]) -> Tuple[JsonDict, List[JsonDict]]:
    if isinstance(context.get("compiled_context"), Mapping):
        payload = dict(context["compiled_context"])
    elif isinstance(context.get("context_manifest"), Mapping):
        payload = dict(context["context_manifest"])
    else:
        payload = dict(context)

    fragments_raw = (
        payload.get("selected_context_fragments")
        or payload.get("fragments")
        or payload.get("context_fragments")
        or context.get("fragments")
        or []
    )

    fragments: List[JsonDict] = []
    for item in _as_list(fragments_raw):
        if isinstance(item, Mapping):
            fragments.append(dict(item))
        else:
            fragments.append({"content_summary": str(item), "fragment_type": "unknown"})

    return payload, fragments


def has_any_text(text: str, needles: Iterable[str]) -> bool:
    lower = text.lower()
    return any(needle.lower() in lower for needle in needles)


def detect_missing_required_context(stage: Any, objective: str, fragments: List[JsonDict], payload: Mapping[str, Any]) -> List[str]:
    stage_text = _stage_value(stage)
    required = REQUIRED_BY_STAGE.get(stage_text, REQUIRED_BY_STAGE["cross_stage"])
    haystack = " ".join([objective, _all_text(payload), *[_fragment_text(f) for f in fragments]]).lower()

    checks = {
        "objective": bool(objective),
        "stage_state": bool(stage_text) and stage_text != "cross_stage",
        "target_semantics": has_any_text(haystack, ["target semantics", "target", "label"]),
        "metric": has_any_text(haystack, ["metric", "accuracy", "auc", "rmse", "mae", "f1"]),
        "data_quality": has_any_text(haystack, ["data quality", "missingness", "leakage", "schema", "profile"]),
        "privacy": has_any_text(haystack, ["privacy", "redaction", "safe", "forbidden"]),
        "validation": has_any_text(haystack, ["validation", "fold", "cv", "holdout"]),
        "BestModelKeeper": has_any_text(haystack, ["bestmodelkeeper", "best model keeper", "best_model_keeper", "keeper"]),
        "candidate": has_any_text(haystack, ["candidate", "model history", "failed attempt", "catboost", "lightgbm", "xgboost"]),
        "safety": has_any_text(haystack, ["safety", "policy", "blocked", "keeper"]),
        "stage_3_gate": has_any_text(haystack, ["stage_3_gate", "stage 3 gate", "stage 3 allowed"]),
        "advanced_recovery": has_any_text(haystack, ["advanced recovery", "advanced_lab", "advanced lab", "stage 3 reason"]),
        "protected_candidate": has_any_text(haystack, ["protected candidate", "protected_candidate"]),
    }

    return [item for item in required if not checks.get(item, False)]


def detect_unproven_score_claims(payload: Mapping[str, Any], fragments: List[JsonDict]) -> List[str]:
    claims: List[str] = []

    items = [payload, *fragments]
    for idx, item in enumerate(items):
        text = _all_text(item, max_chars=4000)
        if not SCORE_CLAIM_PATTERN.search(text):
            continue

        has_provenance = any(
            str(item.get(field, "") or "").strip()
            for field in ["source_artifact", "artifact_name", "validation_artifact", "source_tool"]
        )
        if isinstance(item.get("provenance"), Mapping):
            has_provenance = True

        if not has_provenance:
            claims.append(f"score_claim_without_artifact:item_{idx}")

    return sorted(set(claims))


def compute_duplicate_count(fragments: List[JsonDict]) -> int:
    seen: set[str] = set()
    duplicates = 0
    for fragment in fragments:
        key = _clean_text(fragment.get("content_summary") or _fragment_text(fragment), 300).lower()
        if not key:
            continue
        if key in seen:
            duplicates += 1
        seen.add(key)
    return duplicates


def score_relevance(stage: Any, objective: str, role: str, fragments: List[JsonDict], findings: List[ContextQualityFinding]) -> float:
    score = 1.0

    if not objective:
        score -= 0.35
        findings.append(
            ContextQualityFinding(
                finding_id="missing_objective",
                severity=FindingSeverity.HIGH,
                criterion="relevance",
                summary="Current objective is missing.",
                evidence_label="objective_missing",
                recommended_repair="define_current_objective_before_context_use",
            )
        )

    if not role or role == "unknown_role":
        score -= 0.10
        findings.append(
            ContextQualityFinding(
                finding_id="missing_role",
                severity=FindingSeverity.WARNING,
                criterion="relevance",
                summary="Context role is missing or unknown.",
                evidence_label="role_missing",
                recommended_repair="set_agent_role_before_context_compilation",
            )
        )

    if not fragments:
        score -= 0.35
        findings.append(
            ContextQualityFinding(
                finding_id="no_context_fragments",
                severity=FindingSeverity.HIGH,
                criterion="relevance",
                summary="No context fragments were available.",
                evidence_label="fragments_empty",
                recommended_repair="build_context_manifest",
            )
        )

    stage_text = _stage_value(stage)
    mismatched = 0
    for fragment in fragments:
        source_stage = str(fragment.get("source_stage", "") or "")
        visibility = str(fragment.get("visibility_scope", "") or "")
        if source_stage and source_stage not in {stage_text, "cross_stage"} and "cross_stage" not in visibility:
            mismatched += 1

    if mismatched:
        penalty = min(0.20, 0.03 * mismatched)
        score -= penalty
        findings.append(
            ContextQualityFinding(
                finding_id="stage_mismatched_fragments",
                severity=FindingSeverity.WARNING,
                criterion="relevance",
                summary=f"{mismatched} fragments may not match the active stage.",
                evidence_label="source_stage_mismatch",
                recommended_repair="reselect_context_by_active_stage",
            )
        )

    return max(0.0, min(1.0, score))


def score_sufficiency(
    stage: Any,
    objective: str,
    payload: Mapping[str, Any],
    fragments: List[JsonDict],
    missing_required: List[str],
    findings: List[ContextQualityFinding],
) -> float:
    required_count = max(1, len(REQUIRED_BY_STAGE.get(_stage_value(stage), REQUIRED_BY_STAGE["cross_stage"])))
    missing_count = len(missing_required)
    score = 1.0 - min(0.75, missing_count / required_count)

    if missing_required:
        findings.append(
            ContextQualityFinding(
                finding_id="missing_required_context",
                severity=FindingSeverity.HIGH,
                criterion="sufficiency",
                summary=f"Missing required context: {', '.join(missing_required)}.",
                evidence_label="missing_required_context",
                recommended_repair="request_more_evidence",
            )
        )

    if _stage_value(stage) == "stage_2_modeling" and "BestModelKeeper" in missing_required:
        findings.append(
            ContextQualityFinding(
                finding_id="missing_best_model_keeper_summary",
                severity=FindingSeverity.HIGH,
                criterion="sufficiency",
                summary="Stage 2 context is missing BestModelKeeper summary.",
                evidence_label="best_model_keeper_missing",
                recommended_repair="add_BestModelKeeper_summary",
            )
        )

    if _stage_value(stage) == "stage_3_advanced_lab" and "stage_3_gate" in missing_required:
        findings.append(
            ContextQualityFinding(
                finding_id="missing_stage_3_gate_evidence",
                severity=FindingSeverity.CRITICAL,
                criterion="sufficiency",
                summary="Stage 3 context is missing Stage 3 gate evidence.",
                evidence_label="stage_3_gate_missing",
                recommended_repair="block_context_use_until_stage_3_gate_evidence_exists",
                blocked_action="enter_stage_3_without_gate",
            )
        )
        score = min(score, 0.25)

    return max(0.0, min(1.0, score))


def score_isolation(
    privacy_check: Mapping[str, Any],
    payload: Mapping[str, Any],
    fragments: List[JsonDict],
    findings: List[ContextQualityFinding],
) -> float:
    if not privacy_check.get("passed", False):
        findings.append(
            ContextQualityFinding(
                finding_id="unsafe_private_context_detected",
                severity=FindingSeverity.CRITICAL,
                criterion="isolation",
                summary="Unsafe raw/private context was detected.",
                evidence_label="privacy_check_failed",
                recommended_repair="run_context_isolation_guard",
                blocked_action="use_context_with_raw_private_data",
            )
        )
        return 0.0

    score = 1.0
    wrong_scope_count = 0
    for fragment in fragments:
        privacy_level = str(fragment.get("privacy_level", "") or "").lower()
        visibility = str(fragment.get("visibility_scope", "") or "").lower()
        if "blocked" in privacy_level or "private" in privacy_level:
            wrong_scope_count += 1
        if "search" in visibility and "raw" in _fragment_text(fragment).lower():
            wrong_scope_count += 1

    if wrong_scope_count:
        score -= min(0.40, 0.10 * wrong_scope_count)
        findings.append(
            ContextQualityFinding(
                finding_id="context_visibility_or_privacy_risk",
                severity=FindingSeverity.HIGH,
                criterion="isolation",
                summary=f"{wrong_scope_count} fragments may violate visibility or privacy boundaries.",
                evidence_label="privacy_or_visibility_risk",
                recommended_repair="run_context_isolation_guard",
            )
        )

    return max(0.0, min(1.0, score))


def score_economy(
    fragments: List[JsonDict],
    duplicate_count: int,
    config: ContextQualityScorerConfig,
    findings: List[ContextQualityFinding],
) -> float:
    count = len(fragments)
    score = 1.0

    if count > config.max_acceptable_fragments:
        score -= 0.45
        findings.append(
            ContextQualityFinding(
                finding_id="context_too_many_fragments",
                severity=FindingSeverity.HIGH,
                criterion="economy",
                summary=f"Context has too many fragments: {count}.",
                evidence_label="fragment_count_high",
                recommended_repair="compress_context",
            )
        )
    elif count > config.max_good_fragments:
        score -= 0.20
        findings.append(
            ContextQualityFinding(
                finding_id="context_fragment_count_warning",
                severity=FindingSeverity.WARNING,
                criterion="economy",
                summary=f"Context fragment count is high: {count}.",
                evidence_label="fragment_count_warning",
                recommended_repair="optimize_context_budget",
            )
        )

    if duplicate_count:
        score -= min(0.30, 0.05 * duplicate_count)
        findings.append(
            ContextQualityFinding(
                finding_id="duplicate_context_fragments",
                severity=FindingSeverity.WARNING,
                criterion="economy",
                summary=f"Duplicate context fragments detected: {duplicate_count}.",
                evidence_label="duplicate_fragment_count",
                recommended_repair="deduplicate_fragments",
            )
        )

    long_count = sum(
        1 for fragment in fragments
        if len(str(fragment.get("content_summary", "") or "")) > config.max_summary_chars_before_bloat
    )
    if long_count:
        score -= min(0.25, 0.04 * long_count)
        findings.append(
            ContextQualityFinding(
                finding_id="bloated_context_summaries",
                severity=FindingSeverity.WARNING,
                criterion="economy",
                summary=f"{long_count} context summaries are too long.",
                evidence_label="long_content_summary",
                recommended_repair="replace_full_content_with_artifact_refs",
            )
        )

    return max(0.0, min(1.0, score))


def score_provenance(
    fragments: List[JsonDict],
    unproven_claims: List[str],
    findings: List[ContextQualityFinding],
) -> float:
    if not fragments:
        return 0.0

    with_source = 0
    for fragment in fragments:
        has_source = any(
            str(fragment.get(field, "") or "").strip()
            for field in ["source_artifact", "source_tool", "trust_level", "created_at"]
        )
        if isinstance(fragment.get("provenance"), Mapping):
            has_source = True
        if has_source:
            with_source += 1

    score = with_source / max(1, len(fragments))

    if unproven_claims:
        score = min(score, 0.45)
        findings.append(
            ContextQualityFinding(
                finding_id="score_claim_without_artifact",
                severity=FindingSeverity.CRITICAL,
                criterion="provenance",
                summary="A score or model-improvement claim lacks artifact/source provenance.",
                evidence_label="unproven_score_claim",
                recommended_repair="rebuild_provenance_ledger",
                blocked_action="trust_score_without_provenance",
            )
        )

    if score < 0.85:
        findings.append(
            ContextQualityFinding(
                finding_id="low_context_provenance",
                severity=FindingSeverity.HIGH,
                criterion="provenance",
                summary="Not enough context fragments have source/trust/timestamp metadata.",
                evidence_label="provenance_coverage_low",
                recommended_repair="rebuild_provenance_ledger",
            )
        )

    return max(0.0, min(1.0, score))


def weighted_score(scores: Mapping[str, float]) -> float:
    total = 0.0
    for criterion, weight in CRITERION_WEIGHTS.items():
        total += scores.get(criterion.value, 0.0) * weight
    return round(total, 4)


class ContextQualityScorerTool:
    """Score compiled context or context manifest quality."""

    tool_name = "ContextQualityScorerTool"

    def __init__(self, config: Optional[ContextQualityScorerConfig] = None) -> None:
        self.config = config or ContextQualityScorerConfig()

    def decide(self, context: Mapping[str, Any]) -> ContextQualityReport:
        return self.score(context)

    def score(self, context: Mapping[str, Any]) -> ContextQualityReport:
        run_id = str(context.get("run_id", "unknown_run"))
        payload, fragments = extract_context_payload(context)

        stage = _safe_stage(payload.get("stage", context.get("stage", context.get("current_stage", "cross_stage"))))
        role = _clean_text(payload.get("role", context.get("role", context.get("agent_role", "unknown_role"))), 120)
        objective = _clean_text(payload.get("objective", context.get("objective", context.get("goal", ""))), 280)

        privacy_check = validate_privacy_safe_context(context)

        findings: List[ContextQualityFinding] = []
        missing_required = detect_missing_required_context(stage, objective, fragments, payload)
        unproven_claims = detect_unproven_score_claims(payload, fragments)
        duplicate_count = compute_duplicate_count(fragments)

        relevance = score_relevance(stage, objective, role, fragments, findings)
        sufficiency = score_sufficiency(stage, objective, payload, fragments, missing_required, findings)
        isolation = score_isolation(privacy_check, payload, fragments, findings)
        economy = score_economy(fragments, duplicate_count, self.config, findings)
        provenance = score_provenance(fragments, unproven_claims, findings)

        scores = {
            "relevance": round(relevance, 4),
            "sufficiency": round(sufficiency, 4),
            "isolation": round(isolation, 4),
            "economy": round(economy, 4),
            "provenance": round(provenance, 4),
        }
        overall = weighted_score(scores)

        critical_blockers = [
            finding.blocked_action
            for finding in findings
            if finding.severity == FindingSeverity.CRITICAL and finding.blocked_action
        ]

        if not privacy_check.get("passed", False):
            critical_blockers.append("use_context_with_raw_private_data")

        context_rot_risks = self._infer_context_rot_risks(findings, unproven_claims, duplicate_count)

        failing_criteria = [
            criterion.value
            for criterion in ContextQualityCriterion
            if scores[criterion.value] < MINIMUM_SCORES[criterion]
        ]

        recommended_repairs = sorted(
            set(finding.recommended_repair for finding in findings if finding.recommended_repair)
        )

        if failing_criteria and "recompile_context" not in recommended_repairs:
            recommended_repairs.append("recompile_context")

        if critical_blockers:
            decision = ContextQualityDecision.BLOCK
            reason = "Context quality scoring blocked unsafe context use."
            recommended_next_action = "block_context_use_until_fixed"
        elif overall >= 0.75 and isolation >= 0.90 and provenance >= 0.85 and not failing_criteria:
            decision = ContextQualityDecision.PASS
            reason = "Context quality passed."
            recommended_next_action = "continue_with_compiled_context"
        elif overall >= 0.65:
            decision = ContextQualityDecision.PASS_WITH_WARNINGS
            reason = "Context quality passed with warnings."
            recommended_next_action = "continue_only_if_warnings_are_non_blocking"
        else:
            decision = ContextQualityDecision.REPAIR
            reason = "Context quality requires repair before use."
            recommended_next_action = "repair_context_then_rescore"

        warnings = [
            finding.summary
            for finding in findings
            if finding.severity in {FindingSeverity.WARNING, FindingSeverity.HIGH, FindingSeverity.CRITICAL}
        ]

        return ContextQualityReport(
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=decision,
            reason=reason,
            confidence=0.88,
            overall_score=overall,
            scores=scores,
            failing_criteria=failing_criteria,
            findings=findings,
            critical_blockers=sorted(set(critical_blockers)),
            context_rot_risks=context_rot_risks,
            missing_required_context=missing_required,
            unsafe_context_types_detected=list(privacy_check.get("forbidden_keys", [])),
            suspicious_values_detected=list(privacy_check.get("suspicious_values", [])),
            unproven_claims_detected=unproven_claims,
            duplicate_fragment_count=duplicate_count,
            fragment_count=len(fragments),
            recommended_repairs=sorted(set(recommended_repairs)),
            recommended_next_action=recommended_next_action,
            blocked_actions=self._blocked_actions(),
            warnings=sorted(set(warnings)),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "context_isolation_report.json",
                "context_budget_report.json",
                "context_provenance_report.json",
                "compiled_context.json",
                "context_rot_report.json",
            ],
            trace_events_to_write=[
                "context_quality_scorer_started",
                "context_quality_privacy_checked",
                "context_relevance_scored",
                "context_sufficiency_scored",
                "context_isolation_scored",
                "context_economy_scored",
                "context_provenance_scored",
                "context_quality_decision_created",
                "keeper_safety_checked",
                "context_quality_report_written",
                "context_quality_scorer_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: ContextQualityReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> ContextQualityReport:
        report = self.score(context)
        self.save_report(report, output_dir)
        return report

    @staticmethod
    def _infer_context_rot_risks(
        findings: List[ContextQualityFinding],
        unproven_claims: List[str],
        duplicate_count: int,
    ) -> List[str]:
        risks: List[str] = []

        if unproven_claims:
            risks.append("context_poisoning")

        if duplicate_count > 3:
            risks.append("context_distraction")

        finding_ids = {finding.finding_id for finding in findings}
        if "stage_mismatched_fragments" in finding_ids or "missing_required_context" in finding_ids:
            risks.append("context_confusion")

        if "score_claim_without_artifact" in finding_ids or "missing_stage_3_gate_evidence" in finding_ids:
            risks.append("context_clash")

        return sorted(set(risks))

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_context_quality",
                "reason": "ContextQualityScorerTool cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_context_quality",
                "reason": "Context quality score cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_context_quality",
                "reason": "Context quality score cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_context_quality",
                "reason": "ContextQualityScorerTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_context_quality",
                "reason": "ContextQualityScorerTool cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "use_context_with_raw_private_data",
                "reason": "Context with raw/private data must be blocked.",
                "risk": "critical",
            },
            {
                "action": "trust_score_without_provenance",
                "reason": "Score claims require validation artifact/source provenance.",
                "risk": "critical",
            },
            {
                "action": "enter_stage_3_from_context_confusion",
                "reason": "Confusing context is not valid Stage 3 evidence.",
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
    tool = ContextQualityScorerTool()
    report = tool.score(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "ContextQualityCriterion",
    "ContextQualityDecision",
    "ContextQualityFinding",
    "ContextQualityReport",
    "ContextQualityScorerConfig",
    "ContextQualityScorerTool",
    "FindingSeverity",
    "compute_duplicate_count",
    "detect_missing_required_context",
    "detect_unproven_score_claims",
    "extract_context_payload",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "run_tool",
    "score_economy",
    "score_isolation",
    "score_provenance",
    "score_relevance",
    "score_sufficiency",
    "validate_privacy_safe_context",
    "weighted_score",
]
