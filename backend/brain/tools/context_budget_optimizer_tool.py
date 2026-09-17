"""
Vixana Brain V2 Context Budget Optimizer Tool.

This module optimizes context economy before context compilation or use.

It removes duplicate fragments, compresses long summaries, prioritizes high-value
context, and preserves critical safety/keeper/stage/objective evidence.

It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates context_budget_report.json.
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


class ContextBudgetDecision(str, Enum):
    OPTIMIZED = "optimized"
    OPTIMIZED_WITH_WARNINGS = "optimized_with_warnings"
    DEFER = "defer"
    BLOCK = "block"


class FragmentBudgetAction(str, Enum):
    KEEP = "keep"
    COMPRESS = "compress"
    DROP_DUPLICATE = "drop_duplicate"
    DROP_LOW_PRIORITY = "drop_low_priority"
    DROP_UNSAFE = "drop_unsafe"


class BudgetFindingSeverity(str, Enum):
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


CRITICAL_FRAGMENT_TYPES = {
    "objective",
    "stage_state",
    "role",
    "safety_policy",
    "constraint",
    "keeper_state",
}


CRITICAL_KEYWORDS = {
    "bestmodelkeeper",
    "best model keeper",
    "best_model_keeper",
    "keeper",
    "safety",
    "privacy",
    "redaction",
    "blocked",
    "stage 3 gate",
    "stage_3_gate",
    "stage 3 allowed",
    "protected candidate",
    "protected_candidate",
    "validation",
    "metric",
    "accuracy",
    "auc",
    "rmse",
    "mae",
    "f1",
    "objective",
    "active stage",
    "promotion_rule",
    "bestmodelkeeper only",
}


TRUST_PRIORITY = {
    "best_model_keeper": 1.00,
    "system_policy": 0.95,
    "tool_artifact": 0.88,
    "user_provided": 0.86,
    "kb_card": 0.72,
    "skill": 0.70,
    "redacted_terminal_result": 0.68,
    "memory_summary": 0.60,
    "unverified": 0.25,
}


FRESHNESS_PRIORITY = {
    "current": 1.00,
    "recent": 0.85,
    "unknown": 0.55,
    "stale": 0.25,
}


@dataclass(frozen=True)
class BudgetedContextFragment:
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
    budget_action: FragmentBudgetAction
    priority_score: float
    original_estimated_tokens: int
    optimized_estimated_tokens: int
    compression_applied: bool
    preserve_reason: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class DroppedContextFragment:
    fragment_id: str
    fragment_type: str
    safe_summary: str
    drop_reason: FragmentBudgetAction
    priority_score: float
    estimated_tokens_saved: int

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContextBudgetFinding:
    finding_id: str
    severity: BudgetFindingSeverity
    summary: str
    evidence_label: str
    recommended_action: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContextBudgetReport:
    run_id: str
    stage: StageName
    role: str
    objective: str
    decision: ContextBudgetDecision
    reason: str
    confidence: float
    budget_policy: JsonDict
    budget_before: JsonDict
    budget_after: JsonDict
    optimized_fragments: List[BudgetedContextFragment]
    compressed_fragments: List[BudgetedContextFragment]
    dropped_fragments: List[DroppedContextFragment]
    duplicate_fragments: List[DroppedContextFragment]
    findings: List[ContextBudgetFinding]
    unsafe_context_types_detected: List[str]
    suspicious_values_detected: List[str]
    preserved_critical_fragments: List[str]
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
class ContextBudgetOptimizerConfig:
    default_artifact_name: str = "context_budget_report.json"
    default_max_fragments: int = 80
    default_max_estimated_tokens: int = 6000
    default_max_summary_chars: int = 320
    min_summary_chars: int = 120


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


def _short_json(value: Any, max_len: int = 400) -> str:
    try:
        text = json.dumps(to_json_safe(value), ensure_ascii=False, sort_keys=True)
    except Exception:
        text = str(value)
    return _clean_text(text, max_len=max_len)


def _stable_id(*parts: Any) -> str:
    raw = "|".join(str(part) for part in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"budget_{digest}"


def _fragment_id(fragment: Mapping[str, Any], index: int) -> str:
    return _clean_text(fragment.get("fragment_id") or fragment.get("id") or f"fragment_{index}", 120)


def _fragment_summary(fragment: Mapping[str, Any], max_len: int = 800) -> str:
    return _clean_text(
        fragment.get("content_summary")
        or fragment.get("summary")
        or fragment.get("name")
        or fragment.get("artifact_name")
        or fragment.get("id")
        or _short_json(fragment, max_len=max_len),
        max_len=max_len,
    )


def _estimate_tokens(text: Any) -> int:
    return max(1, int(len(str(text or "")) / 4) + 1)


def _normalize_for_duplicate(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[^a-z0-9_ .:-]", "", text)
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

    fragments = [_safe_mapping(item) for item in _as_list(fragments_raw)]
    return payload, fragments


def is_fragment_unsafe(fragment: Mapping[str, Any]) -> Tuple[bool, List[str]]:
    reasons: List[str] = []

    privacy = str(fragment.get("privacy_level", "") or "").lower()
    if "blocked" in privacy or "private" in privacy or "unsafe" in privacy:
        reasons.append("unsafe_privacy_level")

    key_hits = find_forbidden_context_keys(fragment)
    if key_hits:
        reasons.append("forbidden_keys:" + ",".join(key_hits[:5]))

    suspicious = find_suspicious_values(fragment)
    if suspicious:
        reasons.append("suspicious_values:" + ",".join(suspicious[:5]))

    return bool(reasons), reasons


def is_critical_fragment(fragment: Mapping[str, Any]) -> Tuple[bool, str]:
    ftype = str(fragment.get("fragment_type", fragment.get("type", "")) or "").lower()
    if ftype in CRITICAL_FRAGMENT_TYPES:
        return True, f"critical_fragment_type:{ftype}"

    # Check semantic content, not JSON key names such as "privacy_level";
    # otherwise every safe fragment looks critical and budget pruning breaks.
    text = " ".join(
        str(fragment.get(field, "") or "")
        for field in [
            "content_summary",
            "summary",
            "relevance_reason",
            "source_tool",
            "source_artifact",
            "trust_level",
        ]
    ).lower()
    for keyword in CRITICAL_KEYWORDS:
        if keyword.lower() in text:
            return True, f"critical_keyword:{keyword}"

    return False, ""


def compute_priority(fragment: Mapping[str, Any], index: int) -> float:
    ftype = str(fragment.get("fragment_type", fragment.get("type", "")) or "").lower()
    trust = str(fragment.get("trust_level", "") or "").lower()
    freshness = str(fragment.get("freshness_status", "") or "").lower()
    visibility = str(fragment.get("visibility_scope", "") or "").lower()
    source_artifact = str(fragment.get("source_artifact", "") or "")
    source_tool = str(fragment.get("source_tool", "") or "")
    relevance_reason = str(fragment.get("relevance_reason", "") or "")
    summary = _fragment_summary(fragment, 1200)

    critical, _ = is_critical_fragment(fragment)

    score = 0.15
    score += TRUST_PRIORITY.get(trust, 0.35) * 0.25
    score += FRESHNESS_PRIORITY.get(freshness, 0.55) * 0.15

    if critical:
        score += 0.35

    if source_artifact:
        score += 0.08
    if source_tool:
        score += 0.05
    if relevance_reason:
        score += 0.05

    if visibility in {"cross_stage", "stage_2_only", "modeling_only", "stage_3_only", "stage_1_only"}:
        score += 0.04

    if ftype in {"kb_card", "skill"} and not critical:
        score -= 0.05

    if ftype in {"memory", "unknown"} and trust in {"unverified", ""}:
        score -= 0.10

    score -= min(0.05, index * 0.0005)

    if len(summary) > 1000 and not critical:
        score -= 0.04

    return round(max(0.0, min(1.0, score)), 4)


def compress_summary(summary: str, max_chars: int, min_chars: int) -> Tuple[str, bool]:
    summary = " ".join(str(summary or "").split())
    if len(summary) <= max_chars:
        return summary, False

    max_chars = max(max_chars, min_chars)
    compressed = summary[: max_chars - 3] + "..."
    return compressed, True


def make_budgeted_fragment(
    fragment: Mapping[str, Any],
    *,
    index: int,
    action: FragmentBudgetAction,
    priority_score: float,
    max_summary_chars: int,
    min_summary_chars: int,
    preserve_reason: str,
) -> BudgetedContextFragment:
    fid = _fragment_id(fragment, index)
    original_summary = _fragment_summary(fragment, max_len=5000)
    compressed_summary, compression_applied = compress_summary(
        original_summary,
        max_chars=max_summary_chars,
        min_chars=min_summary_chars,
    )

    original_tokens = _estimate_tokens(original_summary)
    optimized_tokens = _estimate_tokens(compressed_summary)

    if action == FragmentBudgetAction.KEEP and compression_applied:
        action = FragmentBudgetAction.COMPRESS

    return BudgetedContextFragment(
        fragment_id=fid,
        fragment_type=_clean_text(fragment.get("fragment_type", fragment.get("type", "unknown")), 80),
        content_summary=compressed_summary,
        source_artifact=_clean_text(fragment.get("source_artifact", ""), 160),
        source_tool=_clean_text(fragment.get("source_tool", ""), 120),
        source_stage=_clean_text(fragment.get("source_stage", ""), 80),
        trust_level=_clean_text(fragment.get("trust_level", "unverified"), 80),
        visibility_scope=_clean_text(fragment.get("visibility_scope", "internal_safe"), 80),
        privacy_level=_clean_text(fragment.get("privacy_level", "unknown_safe"), 80),
        freshness_status=_clean_text(fragment.get("freshness_status", "unknown"), 80),
        relevance_reason=_clean_text(fragment.get("relevance_reason", ""), 220),
        budget_action=action,
        priority_score=priority_score,
        original_estimated_tokens=original_tokens,
        optimized_estimated_tokens=optimized_tokens,
        compression_applied=compression_applied,
        preserve_reason=preserve_reason,
    )


def make_dropped_fragment(
    fragment: Mapping[str, Any],
    *,
    index: int,
    reason: FragmentBudgetAction,
    priority_score: float,
) -> DroppedContextFragment:
    summary = _fragment_summary(fragment, max_len=140)
    return DroppedContextFragment(
        fragment_id=_fragment_id(fragment, index),
        fragment_type=_clean_text(fragment.get("fragment_type", fragment.get("type", "unknown")), 80),
        safe_summary=summary,
        drop_reason=reason,
        priority_score=priority_score,
        estimated_tokens_saved=_estimate_tokens(_fragment_summary(fragment, max_len=5000)),
    )


def build_budget_policy(context: Mapping[str, Any], config: ContextBudgetOptimizerConfig) -> JsonDict:
    raw_policy = context.get("budget_policy")
    policy = dict(raw_policy) if isinstance(raw_policy, Mapping) else {}

    max_fragments = int(policy.get("max_fragments", context.get("max_fragments", config.default_max_fragments)))
    max_estimated_tokens = int(policy.get("max_estimated_tokens", context.get("max_estimated_tokens", config.default_max_estimated_tokens)))
    max_summary_chars = int(policy.get("max_summary_chars", context.get("max_summary_chars", config.default_max_summary_chars)))

    return {
        "max_fragments": max(1, max_fragments),
        "max_estimated_tokens": max(200, max_estimated_tokens),
        "max_summary_chars": max(config.min_summary_chars, max_summary_chars),
        "min_summary_chars": config.min_summary_chars,
        "deduplicate": True,
        "compress_long_summaries": True,
        "preserve_critical_fragments": True,
        "never_drop_keeper_safety_unless_unsafe": True,
    }


def estimate_budget_for_fragments(fragments: Iterable[Mapping[str, Any]]) -> JsonDict:
    fragments_list = list(fragments)
    summaries = [_fragment_summary(fragment, max_len=5000) for fragment in fragments_list]
    total_chars = sum(len(summary) for summary in summaries)
    total_tokens = sum(_estimate_tokens(summary) for summary in summaries)
    return {
        "fragment_count": len(fragments_list),
        "estimated_chars": total_chars,
        "estimated_tokens": total_tokens,
    }


class ContextBudgetOptimizerTool:
    """Optimize context fragment budget safely."""

    tool_name = "ContextBudgetOptimizerTool"

    def __init__(self, config: Optional[ContextBudgetOptimizerConfig] = None) -> None:
        self.config = config or ContextBudgetOptimizerConfig()

    def decide(self, context: Mapping[str, Any]) -> ContextBudgetReport:
        return self.optimize(context)

    def optimize(self, context: Mapping[str, Any]) -> ContextBudgetReport:
        run_id = str(context.get("run_id", "unknown_run"))
        payload, fragments = extract_payload_and_fragments(context)

        stage = _safe_stage(
            context.get("stage")
            or payload.get("stage")
            or context.get("current_stage")
            or "cross_stage"
        )
        role = _clean_text(context.get("role") or payload.get("role") or context.get("agent_role") or "unknown_role", 120)
        objective = _clean_text(context.get("objective") or payload.get("objective") or context.get("goal") or "", 320)

        privacy_check = validate_privacy_safe_context(context)
        budget_policy = build_budget_policy(context, self.config)

        if not privacy_check["passed"]:
            return self._blocked_report(
                run_id=run_id,
                stage=stage,
                role=role,
                objective=objective,
                budget_policy=budget_policy,
                privacy_check=privacy_check,
                reason="Context budget optimization blocked because input contains raw/private data or unsafe values.",
            )

        budget_before = estimate_budget_for_fragments(fragments)

        findings: List[ContextBudgetFinding] = []
        optimized: List[BudgetedContextFragment] = []
        compressed: List[BudgetedContextFragment] = []
        dropped: List[DroppedContextFragment] = []
        duplicates: List[DroppedContextFragment] = []
        preserved_critical: List[str] = []

        seen_duplicates: Dict[str, str] = {}
        candidate_rows: List[Tuple[float, int, JsonDict, bool, str]] = []

        for index, fragment in enumerate(fragments):
            unsafe, unsafe_reasons = is_fragment_unsafe(fragment)
            priority = compute_priority(fragment, index)
            critical, preserve_reason = is_critical_fragment(fragment)
            fid = _fragment_id(fragment, index)

            if unsafe:
                dropped.append(make_dropped_fragment(
                    fragment,
                    index=index,
                    reason=FragmentBudgetAction.DROP_UNSAFE,
                    priority_score=priority,
                ))
                findings.append(
                    ContextBudgetFinding(
                        finding_id=_stable_id(run_id, fid, "unsafe"),
                        severity=BudgetFindingSeverity.CRITICAL,
                        summary="Unsafe fragment dropped by budget optimizer before compression.",
                        evidence_label=";".join(unsafe_reasons[:4]),
                        recommended_action="run_context_isolation_guard",
                    )
                )
                continue

            duplicate_key = _normalize_for_duplicate(_fragment_summary(fragment, max_len=1000))
            if duplicate_key in seen_duplicates and not critical:
                dup = make_dropped_fragment(
                    fragment,
                    index=index,
                    reason=FragmentBudgetAction.DROP_DUPLICATE,
                    priority_score=priority,
                )
                duplicates.append(dup)
                continue

            seen_duplicates[duplicate_key] = fid

            if critical:
                preserved_critical.append(fid)

            candidate_rows.append((priority, index, fragment, critical, preserve_reason))

        candidate_rows.sort(key=lambda row: (not row[3], -row[0], row[1]))

        token_budget = int(budget_policy["max_estimated_tokens"])
        max_fragments = int(budget_policy["max_fragments"])
        max_summary_chars = int(budget_policy["max_summary_chars"])
        min_summary_chars = int(budget_policy["min_summary_chars"])

        used_tokens = 0

        for priority, index, fragment, critical, preserve_reason in candidate_rows:
            budgeted = make_budgeted_fragment(
                fragment,
                index=index,
                action=FragmentBudgetAction.KEEP,
                priority_score=priority,
                max_summary_chars=max_summary_chars,
                min_summary_chars=min_summary_chars,
                preserve_reason=preserve_reason or "selected_by_priority",
            )

            would_exceed_fragment_count = len(optimized) >= max_fragments
            would_exceed_token_budget = used_tokens + budgeted.optimized_estimated_tokens > token_budget

            if critical:
                optimized.append(budgeted)
                used_tokens += budgeted.optimized_estimated_tokens
                if budgeted.compression_applied:
                    compressed.append(budgeted)
                continue

            if would_exceed_fragment_count or would_exceed_token_budget:
                dropped.append(make_dropped_fragment(
                    fragment,
                    index=index,
                    reason=FragmentBudgetAction.DROP_LOW_PRIORITY,
                    priority_score=priority,
                ))
                continue

            optimized.append(budgeted)
            used_tokens += budgeted.optimized_estimated_tokens

            if budgeted.compression_applied:
                compressed.append(budgeted)

        budget_after = {
            "fragment_count": len(optimized),
            "estimated_chars": sum(len(item.content_summary) for item in optimized),
            "estimated_tokens": sum(item.optimized_estimated_tokens for item in optimized),
            "compressed_fragment_count": len(compressed),
            "dropped_fragment_count": len(dropped),
            "duplicate_fragment_count": len(duplicates),
            "within_fragment_budget": len(optimized) <= max_fragments,
            "within_token_budget": sum(item.optimized_estimated_tokens for item in optimized) <= token_budget or bool(preserved_critical),
            "critical_fragments_preserved": len(preserved_critical),
        }

        warnings: List[str] = []
        recommended_next_actions = [
            "run_context_isolation_guard",
            "build_context_provenance_ledger",
            "compile_context",
            "score_context_quality",
            "detect_context_rot",
        ]

        if duplicates:
            warnings.append("Duplicate context fragments were dropped.")
            findings.append(
                ContextBudgetFinding(
                    finding_id=_stable_id(run_id, "duplicates"),
                    severity=BudgetFindingSeverity.WARNING,
                    summary=f"Dropped duplicate fragments: {len(duplicates)}.",
                    evidence_label="duplicate_fragments",
                    recommended_action="deduplicate_fragments_before_compilation",
                )
            )

        if compressed:
            warnings.append("Long context summaries were compressed.")
            findings.append(
                ContextBudgetFinding(
                    finding_id=_stable_id(run_id, "compressed"),
                    severity=BudgetFindingSeverity.INFO,
                    summary=f"Compressed long fragments: {len(compressed)}.",
                    evidence_label="compressed_fragments",
                    recommended_action="compile_context_with_compressed_summaries",
                )
            )

        if dropped:
            warnings.append("Some fragments were dropped to satisfy safety or budget rules.")

        if not fragments:
            warnings.append("No fragments were supplied to context budget optimizer.")
            recommended_next_actions.insert(0, "build_context_manifest")

        if not optimized and fragments:
            warnings.append("No safe optimized fragments remain.")
            recommended_next_actions.insert(0, "rebuild_context_manifest_with_safe_high_value_fragments")

        critical_findings = [f for f in findings if f.severity == BudgetFindingSeverity.CRITICAL]

        if critical_findings:
            decision = ContextBudgetDecision.BLOCK
            reason = "Context budget optimization blocked unsafe input fragments."
            recommended_next_actions.insert(0, "block_context_use_until_isolated")
            confidence = 0.96
        elif not fragments:
            decision = ContextBudgetDecision.DEFER
            reason = "Context budget optimization deferred because no fragments were supplied."
            confidence = 0.78
        elif warnings:
            decision = ContextBudgetDecision.OPTIMIZED_WITH_WARNINGS
            reason = "Context budget optimized with warnings."
            confidence = 0.88
        else:
            decision = ContextBudgetDecision.OPTIMIZED
            reason = "Context budget optimized."
            confidence = 0.92

        return ContextBudgetReport(
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=decision,
            reason=reason,
            confidence=confidence,
            budget_policy=budget_policy,
            budget_before=budget_before,
            budget_after=budget_after,
            optimized_fragments=optimized,
            compressed_fragments=compressed,
            dropped_fragments=dropped,
            duplicate_fragments=duplicates,
            findings=findings,
            unsafe_context_types_detected=list(privacy_check.get("forbidden_keys", [])),
            suspicious_values_detected=list(privacy_check.get("suspicious_values", [])),
            preserved_critical_fragments=sorted(set(preserved_critical)),
            warnings=sorted(set(warnings)),
            recommended_next_actions=sorted(set(recommended_next_actions)),
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "context_isolation_report.json",
                "context_provenance_report.json",
                "compiled_context.json",
                "context_quality_report.json",
                "context_rot_report.json",
            ],
            trace_events_to_write=[
                "context_budget_optimizer_started",
                "context_budget_privacy_checked",
                "context_budget_before_estimated",
                "duplicate_fragments_detected",
                "critical_fragments_preserved",
                "long_fragments_compressed",
                "low_priority_fragments_dropped",
                "context_budget_after_estimated",
                "keeper_safety_checked",
                "context_budget_report_written",
                "context_budget_optimizer_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: ContextBudgetReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> ContextBudgetReport:
        report = self.optimize(context)
        self.save_report(report, output_dir)
        return report

    def _blocked_report(
        self,
        *,
        run_id: str,
        stage: Any,
        role: str,
        objective: str,
        budget_policy: JsonDict,
        privacy_check: JsonDict,
        reason: str,
    ) -> ContextBudgetReport:
        return ContextBudgetReport(
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=ContextBudgetDecision.BLOCK,
            reason=reason,
            confidence=0.99,
            budget_policy=budget_policy,
            budget_before={
                "fragment_count": 0,
                "estimated_chars": 0,
                "estimated_tokens": 0,
            },
            budget_after={
                "fragment_count": 0,
                "estimated_chars": 0,
                "estimated_tokens": 0,
                "compressed_fragment_count": 0,
                "dropped_fragment_count": 0,
                "duplicate_fragment_count": 0,
                "within_fragment_budget": False,
                "within_token_budget": False,
                "critical_fragments_preserved": 0,
            },
            optimized_fragments=[],
            compressed_fragments=[],
            dropped_fragments=[],
            duplicate_fragments=[],
            findings=[
                ContextBudgetFinding(
                    finding_id=_stable_id(run_id, "privacy_block"),
                    severity=BudgetFindingSeverity.CRITICAL,
                    summary="Context budget optimization blocked because input context contains raw/private data.",
                    evidence_label=json.dumps(privacy_check, ensure_ascii=False),
                    recommended_action="run_context_isolation_guard",
                )
            ],
            unsafe_context_types_detected=list(privacy_check.get("forbidden_keys", [])),
            suspicious_values_detected=list(privacy_check.get("suspicious_values", [])),
            preserved_critical_fragments=[],
            warnings=["Unsafe input blocked before budget optimization."],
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
                "context_budget_optimizer_started",
                "context_budget_privacy_check_failed",
                "context_budget_optimization_blocked",
                "context_budget_report_written",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_context_budget",
                "reason": "ContextBudgetOptimizerTool cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_context_budget",
                "reason": "Context budget result cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_context_budget",
                "reason": "Context budget result cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_context_budget",
                "reason": "ContextBudgetOptimizerTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_context_budget",
                "reason": "ContextBudgetOptimizerTool cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "drop_keeper_or_safety_context_unless_unsafe",
                "reason": "Keeper/safety/stage/objective fragments must be preserved unless unsafe.",
                "risk": "critical",
            },
            {
                "action": "use_unsafe_context_after_budgeting",
                "reason": "Budget optimization must not keep raw/private context.",
                "risk": "critical",
            },
            {
                "action": "execute_terminal_command_from_budget_optimizer",
                "reason": "ContextBudgetOptimizerTool cannot execute terminal commands.",
                "risk": "critical",
            },
            {
                "action": "install_package_from_budget_optimizer",
                "reason": "ContextBudgetOptimizerTool cannot install packages.",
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
    tool = ContextBudgetOptimizerTool()
    report = tool.optimize(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "BudgetFindingSeverity",
    "BudgetedContextFragment",
    "ContextBudgetDecision",
    "ContextBudgetFinding",
    "ContextBudgetOptimizerConfig",
    "ContextBudgetOptimizerTool",
    "ContextBudgetReport",
    "DroppedContextFragment",
    "FragmentBudgetAction",
    "build_budget_policy",
    "compress_summary",
    "compute_priority",
    "estimate_budget_for_fragments",
    "extract_payload_and_fragments",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "is_critical_fragment",
    "is_fragment_unsafe",
    "make_budgeted_fragment",
    "make_dropped_fragment",
    "run_tool",
    "validate_privacy_safe_context",
]
