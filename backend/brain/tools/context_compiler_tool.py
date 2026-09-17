"""
Vixana Brain V2 Context Compiler Tool.

This module compiles a context manifest into a safe role/stage-specific working
context package.

It does not score context quality deeply.
It does not detect context rot deeply.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates compiled_context.json.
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


class ContextCompileDecision(str, Enum):
    READY = "ready"
    READY_WITH_WARNINGS = "ready_with_warnings"
    DEFER = "defer"
    BLOCK = "block"


class CompiledContextVisibility(str, Enum):
    STAGE_1_ONLY = "stage_1_only"
    STAGE_2_ONLY = "stage_2_only"
    STAGE_3_ONLY = "stage_3_only"
    CROSS_STAGE = "cross_stage"
    MODELING_ONLY = "modeling_only"
    TERMINAL_SAFE = "terminal_safe"
    SEARCH_SAFE = "search_safe"
    USER_REPORT_SAFE = "user_report_safe"
    INTERNAL_SAFE = "internal_safe"


class CompiledContextSection(str, Enum):
    OBJECTIVE = "objective"
    STAGE_STATE = "stage_state"
    ROLE = "role"
    EVIDENCE = "evidence"
    MEMORY = "memory"
    ARTIFACTS = "artifacts"
    SKILLS = "skills"
    KB_CARDS = "kb_cards"
    TOOL_OUTPUTS = "tool_outputs"
    CONSTRAINTS = "constraints"
    SAFETY = "safety"
    KEEPER_STATE = "keeper_state"
    LOOP_STATE = "loop_state"
    TERMINAL_SUMMARIES = "terminal_summaries"
    DEPENDENCY_SUMMARIES = "dependency_summaries"
    GITHUB_SUMMARIES = "github_summaries"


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


STAGE_VISIBILITY_ALLOWED = {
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


FRAGMENT_TYPE_TO_SECTION = {
    "objective": CompiledContextSection.OBJECTIVE,
    "stage_state": CompiledContextSection.STAGE_STATE,
    "role": CompiledContextSection.ROLE,
    "artifact": CompiledContextSection.ARTIFACTS,
    "memory": CompiledContextSection.MEMORY,
    "skill": CompiledContextSection.SKILLS,
    "kb_card": CompiledContextSection.KB_CARDS,
    "tool_output": CompiledContextSection.TOOL_OUTPUTS,
    "constraint": CompiledContextSection.CONSTRAINTS,
    "safety_policy": CompiledContextSection.SAFETY,
    "keeper_state": CompiledContextSection.KEEPER_STATE,
    "loop_state": CompiledContextSection.LOOP_STATE,
    "terminal_summary": CompiledContextSection.TERMINAL_SUMMARIES,
    "dependency_summary": CompiledContextSection.DEPENDENCY_SUMMARIES,
    "github_summary": CompiledContextSection.GITHUB_SUMMARIES,
}


REQUIRED_SECTION_BY_STAGE = {
    "stage_1_data_reasoning": [
        "objective",
        "stage_state",
        "constraints",
        "safety",
    ],
    "stage_2_modeling": [
        "objective",
        "stage_state",
        "keeper_state",
        "constraints",
        "safety",
    ],
    "stage_3_advanced_lab": [
        "objective",
        "stage_state",
        "keeper_state",
        "constraints",
        "safety",
    ],
    "cross_stage": [
        "objective",
        "stage_state",
        "safety",
    ],
}


@dataclass(frozen=True)
class CompiledContextFragment:
    fragment_id: str
    fragment_type: str
    section: str
    content_summary: str
    source_artifact: str
    source_tool: str
    source_stage: str
    trust_level: str
    visibility_scope: str
    privacy_level: str
    freshness_status: str
    relevance_reason: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class CompiledContextPackage:
    compiled_context_id: str
    run_id: str
    stage: StageName
    role: str
    objective: str
    decision: ContextCompileDecision
    reason: str
    confidence: float
    selected_context_fragments: List[CompiledContextFragment]
    excluded_fragments: List[JsonDict]
    sections: JsonDict
    selected_artifacts: List[str]
    selected_skills: List[str]
    selected_kb_cards: List[str]
    selected_tool_outputs: List[str]
    constraints: List[str]
    safety_context: List[str]
    provenance_summary: JsonDict
    context_quality_status: JsonDict
    context_budget_status: JsonDict
    context_isolation_status: JsonDict
    context_rot_warnings: List[str]
    missing_required_sections: List[str]
    warnings: List[str]
    next_loop_inputs: JsonDict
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
class ContextCompilerConfig:
    default_artifact_name: str = "compiled_context.json"
    max_fragments: int = 80
    max_summary_chars: int = 320
    max_section_items: int = 30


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
    return {"content_summary": str(value)}


def _stable_id(*parts: Any) -> str:
    raw = "|".join(str(part) for part in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"compiled_ctx_{digest}"


def _short_json(value: Any, max_len: int = 320) -> str:
    try:
        text = json.dumps(to_json_safe(value), ensure_ascii=False, sort_keys=True)
    except Exception:
        text = str(value)
    return _clean_text(text, max_len=max_len)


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


def extract_manifest_and_fragments(context: Mapping[str, Any]) -> Tuple[JsonDict, List[JsonDict]]:
    manifest = {}
    if isinstance(context.get("context_manifest"), Mapping):
        manifest = dict(context["context_manifest"])
    elif isinstance(context.get("manifest"), Mapping):
        manifest = dict(context["manifest"])

    fragments_raw = (
        manifest.get("fragments")
        or manifest.get("selected_context_fragments")
        or context.get("fragments")
        or context.get("context_fragments")
        or []
    )

    fragments: List[JsonDict] = []
    for item in _as_list(fragments_raw):
        fragments.append(_safe_mapping(item))

    return manifest, fragments


def _fragment_section(fragment: Mapping[str, Any]) -> CompiledContextSection:
    ftype = str(fragment.get("fragment_type", fragment.get("type", "unknown")) or "unknown")
    return FRAGMENT_TYPE_TO_SECTION.get(ftype, CompiledContextSection.EVIDENCE)


def _fragment_id(fragment: Mapping[str, Any], fallback_index: int) -> str:
    return _clean_text(fragment.get("fragment_id") or fragment.get("id") or f"fragment_{fallback_index}", 120)


def _fragment_summary(fragment: Mapping[str, Any], max_len: int) -> str:
    return _clean_text(
        fragment.get("content_summary")
        or fragment.get("summary")
        or fragment.get("name")
        or fragment.get("id")
        or _short_json(fragment, max_len=max_len),
        max_len=max_len,
    )


def _is_stage_visible(stage: Any, fragment: Mapping[str, Any]) -> bool:
    stage_text = _stage_value(stage)
    visibility = str(fragment.get("visibility_scope", "") or "").strip()
    source_stage = str(fragment.get("source_stage", "") or "").strip()

    allowed = STAGE_VISIBILITY_ALLOWED.get(stage_text, STAGE_VISIBILITY_ALLOWED["cross_stage"])

    if not visibility:
        if not source_stage:
            return True
        return source_stage in {stage_text, "cross_stage"}

    if visibility in allowed:
        return True

    if visibility == "cross_stage":
        return True

    return False


def _is_fragment_safe(fragment: Mapping[str, Any]) -> Tuple[bool, List[str]]:
    reasons: List[str] = []

    privacy_level = str(fragment.get("privacy_level", "") or "").lower()
    if "blocked" in privacy_level or "private" in privacy_level:
        reasons.append("blocked_or_private_privacy_level")

    text = _short_json(fragment, max_len=5000)
    for pattern_name, pattern in SUSPICIOUS_VALUE_PATTERNS.items():
        if pattern.search(text):
            reasons.append(f"suspicious_value_{pattern_name}")

    key_hits = find_forbidden_context_keys(fragment)
    if key_hits:
        reasons.append(f"forbidden_keys:{','.join(key_hits[:5])}")

    return not reasons, reasons


def select_fragments(
    *,
    stage: Any,
    fragments: List[JsonDict],
    config: ContextCompilerConfig,
) -> Tuple[List[CompiledContextFragment], List[JsonDict]]:
    selected: List[CompiledContextFragment] = []
    excluded: List[JsonDict] = []

    for index, fragment in enumerate(fragments):
        include_candidate = fragment.get("include_candidate", True)
        if include_candidate is False:
            excluded.append({
                "fragment_id": _fragment_id(fragment, index),
                "reason": "include_candidate_false",
            })
            continue

        safe, unsafe_reasons = _is_fragment_safe(fragment)
        if not safe:
            excluded.append({
                "fragment_id": _fragment_id(fragment, index),
                "reason": "unsafe_fragment",
                "details": unsafe_reasons,
            })
            continue

        if not _is_stage_visible(stage, fragment):
            excluded.append({
                "fragment_id": _fragment_id(fragment, index),
                "reason": "visibility_scope_not_allowed_for_stage",
                "visibility_scope": fragment.get("visibility_scope", ""),
                "source_stage": fragment.get("source_stage", ""),
            })
            continue

        section = _fragment_section(fragment)
        selected.append(
            CompiledContextFragment(
                fragment_id=_fragment_id(fragment, index),
                fragment_type=_clean_text(fragment.get("fragment_type", "unknown"), 80),
                section=section.value,
                content_summary=_fragment_summary(fragment, config.max_summary_chars),
                source_artifact=_clean_text(fragment.get("source_artifact", ""), 160),
                source_tool=_clean_text(fragment.get("source_tool", ""), 120),
                source_stage=_clean_text(fragment.get("source_stage", ""), 80),
                trust_level=_clean_text(fragment.get("trust_level", "unverified"), 80),
                visibility_scope=_clean_text(fragment.get("visibility_scope", "internal_safe"), 80),
                privacy_level=_clean_text(fragment.get("privacy_level", "unknown_safe"), 80),
                freshness_status=_clean_text(fragment.get("freshness_status", "unknown"), 80),
                relevance_reason=_clean_text(fragment.get("relevance_reason", ""), 220),
            )
        )

        if len(selected) >= config.max_fragments:
            excluded.extend(
                {
                    "fragment_id": _fragment_id(extra, extra_index),
                    "reason": "context_budget_max_fragments_reached",
                }
                for extra_index, extra in enumerate(fragments[index + 1 :], start=index + 1)
            )
            break

    return selected, excluded


def build_sections(selected: List[CompiledContextFragment], config: ContextCompilerConfig) -> JsonDict:
    sections: Dict[str, List[JsonDict]] = {section.value: [] for section in CompiledContextSection}

    for fragment in selected:
        bucket = sections.setdefault(fragment.section, [])
        if len(bucket) < config.max_section_items:
            bucket.append({
                "fragment_id": fragment.fragment_id,
                "summary": fragment.content_summary,
                "source_artifact": fragment.source_artifact,
                "source_tool": fragment.source_tool,
                "trust_level": fragment.trust_level,
            })

    return {key: value for key, value in sections.items() if value}


def collect_by_section(selected: List[CompiledContextFragment], section: CompiledContextSection) -> List[str]:
    values = []
    for fragment in selected:
        if fragment.section == section.value:
            values.append(fragment.content_summary)
    return values


def collect_sources(selected: List[CompiledContextFragment], section: CompiledContextSection) -> List[str]:
    values = []
    for fragment in selected:
        if fragment.section == section.value:
            label = fragment.source_artifact or fragment.content_summary
            if label:
                values.append(label)
    return sorted(set(values))


def build_provenance_summary(selected: List[CompiledContextFragment]) -> JsonDict:
    source_artifacts = sorted(set(f.source_artifact for f in selected if f.source_artifact))
    source_tools = sorted(set(f.source_tool for f in selected if f.source_tool))
    trust_counts: Dict[str, int] = {}
    missing_source_count = 0

    for fragment in selected:
        trust_counts[fragment.trust_level] = trust_counts.get(fragment.trust_level, 0) + 1
        if not fragment.source_artifact and not fragment.source_tool:
            missing_source_count += 1

    return {
        "fragment_count": len(selected),
        "source_artifacts": source_artifacts,
        "source_tools": source_tools,
        "trust_counts": dict(sorted(trust_counts.items())),
        "missing_source_count": missing_source_count,
        "provenance_backed": missing_source_count == 0,
    }


def extract_quality_status(context: Mapping[str, Any]) -> JsonDict:
    report = context.get("context_quality_report")
    if isinstance(report, Mapping):
        return {
            "available": True,
            "decision": report.get("decision", ""),
            "overall_score": report.get("overall_score", None),
            "scores": report.get("scores", {}),
            "failing_criteria": report.get("failing_criteria", []),
            "critical_blockers": report.get("critical_blockers", []),
        }
    return {
        "available": False,
        "decision": "not_scored_yet",
        "overall_score": None,
        "scores": {},
        "failing_criteria": [],
        "critical_blockers": [],
    }


def extract_budget_status(context: Mapping[str, Any], selected_count: int, excluded_count: int) -> JsonDict:
    report = context.get("context_budget_report")
    if isinstance(report, Mapping):
        return {
            "available": True,
            "decision": report.get("decision", ""),
            "budget_used": report.get("budget_used", None),
            "budget_limit": report.get("budget_limit", None),
            "compression_applied": report.get("compression_applied", False),
        }

    return {
        "available": False,
        "selected_fragment_count": selected_count,
        "excluded_fragment_count": excluded_count,
        "compression_applied": False,
    }


def extract_isolation_status(context: Mapping[str, Any]) -> JsonDict:
    report = context.get("context_isolation_report")
    if isinstance(report, Mapping):
        return {
            "available": True,
            "decision": report.get("decision", ""),
            "unsafe_context_types_detected": report.get("unsafe_context_types_detected", []),
            "blocked_fragments": report.get("blocked_fragments", []),
        }
    return {
        "available": False,
        "decision": "not_checked_yet",
        "unsafe_context_types_detected": [],
        "blocked_fragments": [],
    }


def extract_rot_warnings(context: Mapping[str, Any]) -> List[str]:
    report = context.get("context_rot_report")
    if isinstance(report, Mapping):
        risks = report.get("rot_types_detected") or report.get("context_rot_risks") or report.get("warnings") or []
        return [str(item) for item in _as_list(risks)]
    quality = context.get("context_quality_report")
    if isinstance(quality, Mapping):
        return [str(item) for item in _as_list(quality.get("context_rot_risks", []))]
    return []


def detect_missing_sections(stage: Any, sections: Mapping[str, Any], objective: str) -> List[str]:
    stage_text = _stage_value(stage)
    required = REQUIRED_SECTION_BY_STAGE.get(stage_text, REQUIRED_SECTION_BY_STAGE["cross_stage"])

    missing: List[str] = []
    for section in required:
        if section == "objective":
            if not objective and not sections.get(section):
                missing.append(section)
        elif not sections.get(section):
            missing.append(section)

    return missing


class ContextCompilerTool:
    """Compile a safe context package from a context manifest."""

    tool_name = "ContextCompilerTool"

    def __init__(self, config: Optional[ContextCompilerConfig] = None) -> None:
        self.config = config or ContextCompilerConfig()

    def decide(self, context: Mapping[str, Any]) -> CompiledContextPackage:
        return self.compile(context)

    def compile(self, context: Mapping[str, Any]) -> CompiledContextPackage:
        run_id = str(context.get("run_id", "unknown_run"))
        manifest, fragments = extract_manifest_and_fragments(context)

        stage = _safe_stage(
            context.get("stage")
            or manifest.get("stage")
            or context.get("current_stage")
            or "cross_stage"
        )
        role = _clean_text(
            context.get("role")
            or manifest.get("role")
            or context.get("agent_role")
            or "unknown_role",
            120,
        )
        objective = _clean_text(
            context.get("objective")
            or manifest.get("objective")
            or context.get("goal")
            or "",
            320,
        )

        privacy_check = validate_privacy_safe_context(context)

        if not privacy_check["passed"]:
            return self._blocked_package(
                run_id=run_id,
                stage=stage,
                role=role,
                objective=objective,
                privacy_check=privacy_check,
                reason="Context compilation blocked because input contains raw/private data or unsafe values.",
            )

        selected, excluded = select_fragments(stage=stage, fragments=fragments, config=self.config)
        sections = build_sections(selected, self.config)

        provenance_summary = build_provenance_summary(selected)
        quality_status = extract_quality_status(context)
        budget_status = extract_budget_status(context, len(selected), len(excluded))
        isolation_status = extract_isolation_status(context)
        rot_warnings = extract_rot_warnings(context)

        missing_sections = detect_missing_sections(stage, sections, objective)

        warnings: List[str] = []
        recommended_next_actions: List[str] = [
            "score_context_quality",
            "detect_context_rot",
            "run_loop_progress_evaluator",
        ]

        quality_blockers = quality_status.get("critical_blockers") or []
        isolation_blockers = isolation_status.get("unsafe_context_types_detected") or []

        if not fragments:
            warnings.append("No manifest fragments were provided.")
            recommended_next_actions.append("build_context_manifest")

        if not selected:
            warnings.append("No safe fragments were selected.")
            recommended_next_actions.append("rebuild_context_manifest_with_safe_fragments")

        if missing_sections:
            warnings.append("Compiled context is missing required sections.")
            recommended_next_actions.append("request_missing_required_context")

        if excluded:
            warnings.append("Some fragments were excluded by budget, privacy, or visibility rules.")

        if not quality_status.get("available"):
            warnings.append("Context quality report is not available yet.")
            recommended_next_actions.append("score_context_quality")
        elif quality_blockers:
            warnings.append("Existing context quality report contains critical blockers.")

        if not isolation_status.get("available"):
            warnings.append("Context isolation report is not available yet.")
            recommended_next_actions.append("run_context_isolation_guard")
        elif isolation_blockers:
            warnings.append("Existing context isolation report contains blockers.")

        if rot_warnings:
            warnings.append("Context rot warnings are present.")
            recommended_next_actions.append("run_context_rot_detector")

        if quality_blockers or isolation_blockers:
            decision = ContextCompileDecision.BLOCK
            reason = "Compiled context blocked because prior quality/isolation report contains blockers."
            recommended_next_actions.append("block_context_use_until_fixed")
            confidence = 0.95
        elif missing_sections:
            decision = ContextCompileDecision.DEFER
            reason = "Compiled context created but required sections are missing."
            recommended_next_actions.append("repair_context_then_recompile")
            confidence = 0.82
        elif warnings:
            decision = ContextCompileDecision.READY_WITH_WARNINGS
            reason = "Compiled context created with warnings."
            confidence = 0.86
        else:
            decision = ContextCompileDecision.READY
            reason = "Compiled context created."
            confidence = 0.92

        compiled_context_id = _stable_id(
            run_id,
            _stage_value(stage),
            role,
            objective,
            len(selected),
            json.dumps([f.fragment_id for f in selected], sort_keys=True),
        )

        return CompiledContextPackage(
            compiled_context_id=compiled_context_id,
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=decision,
            reason=reason,
            confidence=confidence,
            selected_context_fragments=selected,
            excluded_fragments=excluded,
            sections=sections,
            selected_artifacts=collect_sources(selected, CompiledContextSection.ARTIFACTS),
            selected_skills=collect_by_section(selected, CompiledContextSection.SKILLS),
            selected_kb_cards=collect_by_section(selected, CompiledContextSection.KB_CARDS),
            selected_tool_outputs=collect_by_section(selected, CompiledContextSection.TOOL_OUTPUTS),
            constraints=collect_by_section(selected, CompiledContextSection.CONSTRAINTS),
            safety_context=collect_by_section(selected, CompiledContextSection.SAFETY),
            provenance_summary=provenance_summary,
            context_quality_status=quality_status,
            context_budget_status=budget_status,
            context_isolation_status=isolation_status,
            context_rot_warnings=rot_warnings,
            missing_required_sections=missing_sections,
            warnings=sorted(set(warnings)),
            next_loop_inputs={
                "stage": _stage_value(stage),
                "role": role,
                "objective": objective,
                "compiled_context_id": compiled_context_id,
                "selected_fragment_count": len(selected),
                "excluded_fragment_count": len(excluded),
                "quality_available": quality_status.get("available", False),
                "rot_warnings_present": bool(rot_warnings),
                "recommended_loop_action": self._recommended_loop_action(decision),
            },
            recommended_next_actions=sorted(set(recommended_next_actions)),
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "context_quality_report.json",
                "context_rot_report.json",
                "loop_progress_report.json",
                "loop_termination_report.json",
            ],
            trace_events_to_write=[
                "context_compiler_started",
                "context_compile_privacy_checked",
                "context_manifest_fragments_loaded",
                "context_visibility_rules_applied",
                "context_sections_created",
                "context_provenance_summary_attached",
                "context_quality_status_attached",
                "context_keeper_safety_attached",
                "compiled_context_written",
                "context_compiler_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: CompiledContextPackage, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> CompiledContextPackage:
        report = self.compile(context)
        self.save_report(report, output_dir)
        return report

    def _blocked_package(
        self,
        *,
        run_id: str,
        stage: Any,
        role: str,
        objective: str,
        privacy_check: JsonDict,
        reason: str,
    ) -> CompiledContextPackage:
        compiled_context_id = _stable_id(run_id, _stage_value(stage), role, objective, "blocked")

        return CompiledContextPackage(
            compiled_context_id=compiled_context_id,
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=ContextCompileDecision.BLOCK,
            reason=reason,
            confidence=0.99,
            selected_context_fragments=[],
            excluded_fragments=[],
            sections={},
            selected_artifacts=[],
            selected_skills=[],
            selected_kb_cards=[],
            selected_tool_outputs=[],
            constraints=[],
            safety_context=[],
            provenance_summary={
                "fragment_count": 0,
                "source_artifacts": [],
                "source_tools": [],
                "trust_counts": {},
                "missing_source_count": 0,
                "provenance_backed": False,
            },
            context_quality_status={
                "available": False,
                "decision": "blocked_before_quality_scoring",
                "overall_score": 0.0,
                "scores": {},
                "failing_criteria": ["isolation"],
                "critical_blockers": ["use_context_with_raw_private_data"],
            },
            context_budget_status={
                "available": False,
                "selected_fragment_count": 0,
                "excluded_fragment_count": 0,
                "compression_applied": False,
            },
            context_isolation_status={
                "available": False,
                "decision": "blocked_before_isolation_report",
                "unsafe_context_types_detected": privacy_check.get("forbidden_keys", []),
                "blocked_fragments": [],
            },
            context_rot_warnings=["context_poisoning_or_privacy_leak_risk"],
            missing_required_sections=REQUIRED_SECTION_BY_STAGE.get(_stage_value(stage), REQUIRED_SECTION_BY_STAGE["cross_stage"]),
            warnings=["Unsafe context blocked before compilation."],
            next_loop_inputs={
                "stage": _stage_value(stage),
                "role": role,
                "objective": objective,
                "compiled_context_id": compiled_context_id,
                "recommended_loop_action": "stop_safety_blocked",
            },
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
                "context_compiler_started",
                "context_compile_privacy_check_failed",
                "context_compilation_blocked",
                "compiled_context_written",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _recommended_loop_action(decision: ContextCompileDecision) -> str:
        if decision == ContextCompileDecision.READY:
            return "continue_with_compiled_context"
        if decision == ContextCompileDecision.READY_WITH_WARNINGS:
            return "continue_only_if_warnings_are_non_blocking"
        if decision == ContextCompileDecision.DEFER:
            return "repair_context_then_recompile"
        return "stop_safety_blocked"

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_compiled_context",
                "reason": "ContextCompilerTool cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_compiled_context",
                "reason": "Compiled context cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_compiled_context",
                "reason": "Compiled context cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_compiled_context",
                "reason": "ContextCompilerTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_compiled_context",
                "reason": "ContextCompilerTool cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "execute_terminal_command_from_compiler",
                "reason": "ContextCompilerTool cannot execute terminal commands.",
                "risk": "critical",
            },
            {
                "action": "install_package_from_compiler",
                "reason": "ContextCompilerTool cannot install packages.",
                "risk": "critical",
            },
            {
                "action": "clone_repo_from_compiler",
                "reason": "ContextCompilerTool cannot clone repositories.",
                "risk": "critical",
            },
            {
                "action": "compile_raw_private_data_into_context",
                "reason": "Compiled context must not contain raw/private data.",
                "risk": "critical",
            },
            {
                "action": "enter_stage_3_from_compiler",
                "reason": "ContextCompilerTool cannot unlock or enter Stage 3.",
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
    tool = ContextCompilerTool()
    report = tool.compile(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "CompiledContextFragment",
    "CompiledContextPackage",
    "CompiledContextSection",
    "CompiledContextVisibility",
    "ContextCompileDecision",
    "ContextCompilerConfig",
    "ContextCompilerTool",
    "build_provenance_summary",
    "build_sections",
    "detect_missing_sections",
    "extract_budget_status",
    "extract_isolation_status",
    "extract_manifest_and_fragments",
    "extract_quality_status",
    "extract_rot_warnings",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "run_tool",
    "select_fragments",
    "validate_privacy_safe_context",
]
