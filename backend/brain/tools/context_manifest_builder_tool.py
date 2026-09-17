"""
Vixana Brain V2 Context Manifest Builder Tool.

This module builds a structured inventory of safe context fragments before
context compilation.

It does not compile the final context.
It does not score context quality.
It does not deeply detect context rot.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.

It only creates context_manifest.json.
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


class ContextManifestDecision(str, Enum):
    READY = "ready"
    READY_WITH_WARNINGS = "ready_with_warnings"
    DEFER = "defer"
    BLOCK = "block"


class ContextFragmentType(str, Enum):
    OBJECTIVE = "objective"
    STAGE_STATE = "stage_state"
    ROLE = "role"
    ARTIFACT = "artifact"
    MEMORY = "memory"
    SKILL = "skill"
    KB_CARD = "kb_card"
    TOOL_OUTPUT = "tool_output"
    CONSTRAINT = "constraint"
    SAFETY_POLICY = "safety_policy"
    KEEPER_STATE = "keeper_state"
    LOOP_STATE = "loop_state"
    TERMINAL_SUMMARY = "terminal_summary"
    DEPENDENCY_SUMMARY = "dependency_summary"
    GITHUB_SUMMARY = "github_summary"
    UNKNOWN = "unknown"


class VisibilityScope(str, Enum):
    STAGE_1_ONLY = "stage_1_only"
    STAGE_2_ONLY = "stage_2_only"
    STAGE_3_ONLY = "stage_3_only"
    CROSS_STAGE = "cross_stage"
    MODELING_ONLY = "modeling_only"
    TERMINAL_SAFE = "terminal_safe"
    SEARCH_SAFE = "search_safe"
    USER_REPORT_SAFE = "user_report_safe"
    INTERNAL_SAFE = "internal_safe"


class PrivacyLevel(str, Enum):
    SAFE_AGGREGATE = "safe_aggregate"
    SAFE_ARTIFACT_REFERENCE = "safe_artifact_reference"
    REDACTED_SUMMARY = "redacted_summary"
    INTERNAL_POLICY = "internal_policy"
    UNKNOWN_SAFE = "unknown_safe"
    BLOCKED_PRIVATE = "blocked_private"


class TrustLevel(str, Enum):
    USER_PROVIDED = "user_provided"
    TOOL_ARTIFACT = "tool_artifact"
    SYSTEM_POLICY = "system_policy"
    KB_CARD = "kb_card"
    SKILL = "skill"
    MEMORY_SUMMARY = "memory_summary"
    BEST_MODEL_KEEPER = "best_model_keeper"
    REDACTED_TERMINAL_RESULT = "redacted_terminal_result"
    UNVERIFIED = "unverified"


class FreshnessStatus(str, Enum):
    CURRENT = "current"
    RECENT = "recent"
    STALE = "stale"
    UNKNOWN = "unknown"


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


REQUIRED_BY_STAGE = {
    "stage_1_data_reasoning": [
        "objective",
        "stage_state",
        "schema_summary_or_profile",
        "target_semantics_summary",
        "metric_summary",
        "data_quality_summary",
        "privacy_policy",
    ],
    "stage_2_modeling": [
        "objective",
        "stage_state",
        "active_metric",
        "validation_strategy",
        "best_model_keeper_summary",
        "candidate_history_summary",
        "safety_policy",
    ],
    "stage_3_advanced_lab": [
        "objective",
        "stage_state",
        "stage_3_gate_evidence",
        "advanced_recovery_reason",
        "protected_candidate_policy",
        "best_model_keeper_summary",
        "privacy_policy",
        "safety_policy",
    ],
    "cross_stage": [
        "objective",
        "stage_state",
        "privacy_policy",
        "keeper_safety",
    ],
}


@dataclass(frozen=True)
class ContextFragment:
    fragment_id: str
    fragment_type: ContextFragmentType
    content_summary: str
    source_artifact: str
    source_tool: str
    source_stage: str
    created_at: str
    trust_level: TrustLevel
    relevance_reason: str
    visibility_scope: VisibilityScope
    privacy_level: PrivacyLevel
    freshness_status: FreshnessStatus
    include_candidate: bool
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContextManifestReport:
    run_id: str
    stage: StageName
    role: str
    objective: str
    decision: ContextManifestDecision
    reason: str
    confidence: float
    fragments: List[ContextFragment]
    fragment_counts_by_type: JsonDict
    fragment_counts_by_visibility: JsonDict
    fragment_counts_by_trust: JsonDict
    required_context_types: List[str]
    missing_required_context: List[str]
    unsafe_context_types_detected: List[str]
    suspicious_values_detected: List[str]
    warnings: List[str]
    recommended_next_actions: List[str]
    expected_followup_artifacts: List[str]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    privacy_check: JsonDict
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContextManifestBuilderConfig:
    default_artifact_name: str = "context_manifest.json"
    max_summary_chars: int = 280
    max_fragments: int = 200


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        try:
            return StageName("cross_stage")
        except Exception:
            return str(value or "cross_stage")  # type: ignore[return-value]


def _stage_value(stage: Any) -> str:
    if isinstance(stage, Enum):
        return str(stage.value)
    return str(stage or "cross_stage")


def _clean_text(value: Any, max_len: int = 280) -> str:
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
    return {"value": value}


def _stable_id(*parts: Any) -> str:
    raw = "|".join(str(part) for part in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"ctx_{digest}"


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


def _infer_visibility(stage: Any, fragment_type: ContextFragmentType, item: Mapping[str, Any]) -> VisibilityScope:
    explicit = str(item.get("visibility_scope", "") or "").strip()
    for scope in VisibilityScope:
        if explicit == scope.value:
            return scope

    if fragment_type in {ContextFragmentType.TERMINAL_SUMMARY, ContextFragmentType.DEPENDENCY_SUMMARY}:
        return VisibilityScope.TERMINAL_SAFE

    if fragment_type == ContextFragmentType.SAFETY_POLICY:
        return VisibilityScope.CROSS_STAGE

    if fragment_type == ContextFragmentType.KEEPER_STATE:
        return VisibilityScope.MODELING_ONLY

    stage_text = _stage_value(stage)
    if stage_text == "stage_1_data_reasoning":
        return VisibilityScope.STAGE_1_ONLY
    if stage_text == "stage_2_modeling":
        return VisibilityScope.STAGE_2_ONLY
    if stage_text == "stage_3_advanced_lab":
        return VisibilityScope.STAGE_3_ONLY
    return VisibilityScope.CROSS_STAGE


def _infer_trust(fragment_type: ContextFragmentType, item: Mapping[str, Any]) -> TrustLevel:
    explicit = str(item.get("trust_level", "") or "").strip()
    for trust in TrustLevel:
        if explicit == trust.value:
            return trust

    if fragment_type == ContextFragmentType.OBJECTIVE:
        return TrustLevel.USER_PROVIDED
    if fragment_type == ContextFragmentType.ARTIFACT:
        return TrustLevel.TOOL_ARTIFACT
    if fragment_type == ContextFragmentType.MEMORY:
        return TrustLevel.MEMORY_SUMMARY
    if fragment_type == ContextFragmentType.SKILL:
        return TrustLevel.SKILL
    if fragment_type == ContextFragmentType.KB_CARD:
        return TrustLevel.KB_CARD
    if fragment_type == ContextFragmentType.SAFETY_POLICY:
        return TrustLevel.SYSTEM_POLICY
    if fragment_type == ContextFragmentType.KEEPER_STATE:
        return TrustLevel.BEST_MODEL_KEEPER
    if fragment_type in {ContextFragmentType.TERMINAL_SUMMARY, ContextFragmentType.DEPENDENCY_SUMMARY}:
        return TrustLevel.REDACTED_TERMINAL_RESULT
    return TrustLevel.UNVERIFIED


def _infer_privacy(fragment_type: ContextFragmentType, item: Mapping[str, Any]) -> PrivacyLevel:
    explicit = str(item.get("privacy_level", "") or "").strip()
    for privacy in PrivacyLevel:
        if explicit == privacy.value:
            return privacy

    if fragment_type in {ContextFragmentType.ARTIFACT, ContextFragmentType.KB_CARD, ContextFragmentType.SKILL}:
        return PrivacyLevel.SAFE_ARTIFACT_REFERENCE
    if fragment_type in {
        ContextFragmentType.TOOL_OUTPUT,
        ContextFragmentType.TERMINAL_SUMMARY,
        ContextFragmentType.DEPENDENCY_SUMMARY,
        ContextFragmentType.GITHUB_SUMMARY,
    }:
        return PrivacyLevel.REDACTED_SUMMARY
    if fragment_type in {ContextFragmentType.SAFETY_POLICY, ContextFragmentType.CONSTRAINT}:
        return PrivacyLevel.INTERNAL_POLICY
    return PrivacyLevel.SAFE_AGGREGATE


def _infer_freshness(item: Mapping[str, Any]) -> FreshnessStatus:
    explicit = str(item.get("freshness_status", "") or "").strip()
    for freshness in FreshnessStatus:
        if explicit == freshness.value:
            return freshness
    if item.get("created_at") or item.get("updated_at") or item.get("artifact_name"):
        return FreshnessStatus.RECENT
    return FreshnessStatus.UNKNOWN


def _make_fragment(
    *,
    run_id: str,
    stage: Any,
    fragment_type: ContextFragmentType,
    content: Any,
    source_artifact: str = "",
    source_tool: str = "",
    source_stage: str = "",
    relevance_reason: str = "",
    include_candidate: bool = True,
    warnings: Optional[List[str]] = None,
) -> ContextFragment:
    item = _safe_mapping(content)
    summary = (
        item.get("content_summary")
        or item.get("summary")
        or item.get("name")
        or item.get("id")
        or item.get("artifact_name")
        or item.get("value")
        or content
    )

    config = ContextManifestBuilderConfig()
    content_summary = _clean_text(summary, max_len=config.max_summary_chars)
    resolved_source_artifact = _clean_text(
        source_artifact or item.get("source_artifact") or item.get("artifact_name") or "",
        160,
    )
    resolved_source_tool = _clean_text(source_tool or item.get("source_tool") or item.get("tool_name") or "", 120)
    resolved_source_stage = _clean_text(source_stage or item.get("source_stage") or _stage_value(stage), 80)
    resolved_relevance = _clean_text(
        relevance_reason or item.get("relevance_reason") or f"Available {fragment_type.value} for current context manifest.",
        220,
    )

    fragment_id = _stable_id(
        run_id,
        _stage_value(stage),
        fragment_type.value,
        content_summary,
        resolved_source_artifact,
        resolved_source_tool,
    )

    return ContextFragment(
        fragment_id=fragment_id,
        fragment_type=fragment_type,
        content_summary=content_summary,
        source_artifact=resolved_source_artifact,
        source_tool=resolved_source_tool,
        source_stage=resolved_source_stage,
        created_at=_clean_text(item.get("created_at") or item.get("updated_at") or utc_now_iso(), 80),
        trust_level=_infer_trust(fragment_type, item),
        relevance_reason=resolved_relevance,
        visibility_scope=_infer_visibility(stage, fragment_type, item),
        privacy_level=_infer_privacy(fragment_type, item),
        freshness_status=_infer_freshness(item),
        include_candidate=include_candidate,
        warnings=warnings or [],
    )


def _count_by(items: Iterable[ContextFragment], attr: str) -> JsonDict:
    counts: Dict[str, int] = {}
    for item in items:
        value = getattr(item, attr)
        if isinstance(value, Enum):
            key = value.value
        else:
            key = str(value)
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))


def _has_fragment_matching(fragments: List[ContextFragment], needles: List[str]) -> bool:
    haystack = " ".join(
        f"{frag.fragment_type.value} {frag.content_summary} {frag.source_artifact} {frag.source_tool}".lower()
        for frag in fragments
    )
    return any(needle.lower() in haystack for needle in needles)


def infer_missing_required_context(stage: Any, fragments: List[ContextFragment], objective: str) -> Tuple[List[str], List[str]]:
    stage_text = _stage_value(stage)
    required = REQUIRED_BY_STAGE.get(stage_text, REQUIRED_BY_STAGE["cross_stage"])
    missing: List[str] = []

    checks = {
        "objective": bool(objective),
        "stage_state": _has_fragment_matching(fragments, ["stage", stage_text]),
        "schema_summary_or_profile": _has_fragment_matching(fragments, ["schema", "profile", "columns"]),
        "target_semantics_summary": _has_fragment_matching(fragments, ["target", "semantics"]),
        "metric_summary": _has_fragment_matching(fragments, ["metric", "accuracy", "auc", "rmse", "mae", "f1"]),
        "data_quality_summary": _has_fragment_matching(fragments, ["data quality", "missingness", "leakage"]),
        "privacy_policy": _has_fragment_matching(fragments, ["privacy", "redaction", "safe"]),
        "active_metric": _has_fragment_matching(fragments, ["metric", "accuracy", "auc", "rmse", "mae", "f1"]),
        "validation_strategy": _has_fragment_matching(fragments, ["validation", "fold", "cv", "holdout"]),
        "best_model_keeper_summary": _has_fragment_matching(fragments, ["bestmodelkeeper", "best model keeper", "best_model_keeper"]),
        "candidate_history_summary": _has_fragment_matching(fragments, ["candidate", "model history", "failed attempt"]),
        "safety_policy": _has_fragment_matching(fragments, ["safety", "policy", "blocked"]),
        "stage_3_gate_evidence": _has_fragment_matching(fragments, ["stage 3 gate", "stage_3_gate"]),
        "advanced_recovery_reason": _has_fragment_matching(fragments, ["advanced recovery", "stage 3 reason"]),
        "protected_candidate_policy": _has_fragment_matching(fragments, ["protected candidate", "protected_candidate"]),
        "keeper_safety": _has_fragment_matching(fragments, ["bestmodelkeeper", "bestmodelkeeper only"]),
    }

    for item in required:
        if not checks.get(item, False):
            missing.append(item)

    return required, missing


class ContextManifestBuilderTool:
    """Build a safe structured context manifest."""

    tool_name = "ContextManifestBuilderTool"

    def __init__(self, config: Optional[ContextManifestBuilderConfig] = None) -> None:
        self.config = config or ContextManifestBuilderConfig()

    def decide(self, context: Mapping[str, Any]) -> ContextManifestReport:
        return self.build(context)

    def build(self, context: Mapping[str, Any]) -> ContextManifestReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", "cross_stage")))
        role = _clean_text(context.get("role", context.get("agent_role", "unknown_role")), 120)
        objective = _clean_text(context.get("objective", context.get("goal", "")), 280)
        privacy_check = validate_privacy_safe_context(context)

        if not privacy_check["passed"]:
            return self._blocked_report(
                run_id=run_id,
                stage=stage,
                role=role,
                objective=objective,
                privacy_check=privacy_check,
                reason="Context manifest build blocked because input context contains raw/private data or unsafe values.",
            )

        fragments: List[ContextFragment] = []

        if objective:
            fragments.append(
                _make_fragment(
                    run_id=run_id,
                    stage=stage,
                    fragment_type=ContextFragmentType.OBJECTIVE,
                    content={"summary": objective, "trust_level": TrustLevel.USER_PROVIDED.value},
                    source_tool="user_or_pipeline",
                    relevance_reason="Current objective for this context manifest.",
                )
            )

        fragments.append(
            _make_fragment(
                run_id=run_id,
                stage=stage,
                fragment_type=ContextFragmentType.STAGE_STATE,
                content={"summary": f"Active stage: {_stage_value(stage)}", "trust_level": TrustLevel.SYSTEM_POLICY.value},
                source_tool="pipeline_state",
                relevance_reason="Active stage controls visibility and required context.",
            )
        )

        if role and role != "unknown_role":
            fragments.append(
                _make_fragment(
                    run_id=run_id,
                    stage=stage,
                    fragment_type=ContextFragmentType.ROLE,
                    content={"summary": f"Active role: {role}", "trust_level": TrustLevel.SYSTEM_POLICY.value},
                    source_tool="pipeline_state",
                    relevance_reason="Active role controls context isolation.",
                )
            )

        self._add_collection(
            fragments,
            run_id=run_id,
            stage=stage,
            collection=context.get("available_artifacts", context.get("artifacts", [])),
            fragment_type=ContextFragmentType.ARTIFACT,
            source_tool_default="artifact_inventory",
            relevance_reason_default="Available artifact reference for context selection.",
        )
        self._add_collection(
            fragments,
            run_id=run_id,
            stage=stage,
            collection=context.get("available_memory", context.get("memory_summaries", [])),
            fragment_type=ContextFragmentType.MEMORY,
            source_tool_default="memory_manager",
            relevance_reason_default="Available memory summary for context selection.",
        )
        self._add_collection(
            fragments,
            run_id=run_id,
            stage=stage,
            collection=context.get("available_skills", context.get("selected_skills", [])),
            fragment_type=ContextFragmentType.SKILL,
            source_tool_default="skill_registry",
            relevance_reason_default="Available skill that may guide the current step.",
        )
        self._add_collection(
            fragments,
            run_id=run_id,
            stage=stage,
            collection=context.get("available_kb_cards", context.get("selected_kb_cards", [])),
            fragment_type=ContextFragmentType.KB_CARD,
            source_tool_default="kb_registry",
            relevance_reason_default="Available KB card that may guide the current step.",
        )
        self._add_collection(
            fragments,
            run_id=run_id,
            stage=stage,
            collection=context.get("available_tool_outputs", context.get("tool_outputs", [])),
            fragment_type=ContextFragmentType.TOOL_OUTPUT,
            source_tool_default="tool_output_inventory",
            relevance_reason_default="Available redacted tool output summary for context selection.",
        )
        self._add_collection(
            fragments,
            run_id=run_id,
            stage=stage,
            collection=context.get("constraints", []),
            fragment_type=ContextFragmentType.CONSTRAINT,
            source_tool_default="constraint_inventory",
            relevance_reason_default="Constraint that must be visible to context compiler.",
        )
        self._add_collection(
            fragments,
            run_id=run_id,
            stage=stage,
            collection=context.get("safety_policies", []),
            fragment_type=ContextFragmentType.SAFETY_POLICY,
            source_tool_default="safety_policy_registry",
            relevance_reason_default="Safety policy that must be preserved in context.",
        )

        self._add_optional_summary(
            fragments,
            run_id=run_id,
            stage=stage,
            key="best_model_keeper_summary",
            context=context,
            fragment_type=ContextFragmentType.KEEPER_STATE,
            source_tool="BestModelKeeper",
            relevance_reason="BestModelKeeper state is the source of truth for model promotion/export.",
        )
        self._add_optional_summary(
            fragments,
            run_id=run_id,
            stage=stage,
            key="loop_state_summary",
            context=context,
            fragment_type=ContextFragmentType.LOOP_STATE,
            source_tool="AgentLoopStateMachineTool",
            relevance_reason="Loop state controls continue/retry/escalate/stop decisions.",
        )
        self._add_optional_summary(
            fragments,
            run_id=run_id,
            stage=stage,
            key="terminal_result_summary",
            context=context,
            fragment_type=ContextFragmentType.TERMINAL_SUMMARY,
            source_tool="TerminalResultInterpreterTool",
            relevance_reason="Only redacted terminal summary may enter context manifest.",
        )
        self._add_optional_summary(
            fragments,
            run_id=run_id,
            stage=stage,
            key="dependency_result_summary",
            context=context,
            fragment_type=ContextFragmentType.DEPENDENCY_SUMMARY,
            source_tool="DependencyInstallationGatewayTool",
            relevance_reason="Only redacted dependency/install summary may enter context manifest.",
        )
        self._add_optional_summary(
            fragments,
            run_id=run_id,
            stage=stage,
            key="github_repo_intake_summary",
            context=context,
            fragment_type=ContextFragmentType.GITHUB_SUMMARY,
            source_tool="GitHubRepoIntakeTool",
            relevance_reason="Only safe GitHub repo intake summary may enter context manifest.",
        )

        if len(fragments) > self.config.max_fragments:
            fragments = fragments[: self.config.max_fragments]

        required_context_types, missing_required_context = infer_missing_required_context(stage, fragments, objective)

        warnings: List[str] = []
        recommended_next_actions: List[str] = [
            "build_context_provenance_ledger",
            "optimize_context_budget",
            "run_context_isolation_guard",
            "compile_context",
            "score_context_quality",
            "detect_context_rot",
        ]

        if not objective:
            warnings.append("Objective is missing.")
            recommended_next_actions.append("define_current_objective_before_context_compilation")

        if missing_required_context:
            warnings.append("Some required context types are missing for this stage.")
            recommended_next_actions.append("request_missing_required_context_before_sensitive_decision")

        if not fragments:
            warnings.append("No safe context fragments were discovered.")

        if missing_required_context:
            decision = ContextManifestDecision.DEFER
            reason = "Context manifest created but required context is missing."
            confidence = 0.78
        elif warnings:
            decision = ContextManifestDecision.READY_WITH_WARNINGS
            reason = "Context manifest created with warnings."
            confidence = 0.84
        else:
            decision = ContextManifestDecision.READY
            reason = "Context manifest created."
            confidence = 0.9

        return ContextManifestReport(
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=decision,
            reason=reason,
            confidence=confidence,
            fragments=fragments,
            fragment_counts_by_type=_count_by(fragments, "fragment_type"),
            fragment_counts_by_visibility=_count_by(fragments, "visibility_scope"),
            fragment_counts_by_trust=_count_by(fragments, "trust_level"),
            required_context_types=required_context_types,
            missing_required_context=missing_required_context,
            unsafe_context_types_detected=[],
            suspicious_values_detected=[],
            warnings=sorted(set(warnings)),
            recommended_next_actions=sorted(set(recommended_next_actions)),
            expected_followup_artifacts=[
                "context_provenance_report.json",
                "context_budget_report.json",
                "context_isolation_report.json",
                "compiled_context.json",
                "context_quality_report.json",
                "context_rot_report.json",
            ],
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "context_manifest_builder_started",
                "context_manifest_privacy_checked",
                "context_fragments_inventoried",
                "required_context_checked",
                "keeper_safety_attached",
                "context_manifest_written",
                "context_manifest_builder_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: ContextManifestReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> ContextManifestReport:
        report = self.build(context)
        self.save_report(report, output_dir)
        return report

    def _add_collection(
        self,
        fragments: List[ContextFragment],
        *,
        run_id: str,
        stage: Any,
        collection: Any,
        fragment_type: ContextFragmentType,
        source_tool_default: str,
        relevance_reason_default: str,
    ) -> None:
        for item in _as_list(collection):
            fragments.append(
                _make_fragment(
                    run_id=run_id,
                    stage=stage,
                    fragment_type=fragment_type,
                    content=item,
                    source_tool=source_tool_default,
                    relevance_reason=relevance_reason_default,
                )
            )

    def _add_optional_summary(
        self,
        fragments: List[ContextFragment],
        *,
        run_id: str,
        stage: Any,
        key: str,
        context: Mapping[str, Any],
        fragment_type: ContextFragmentType,
        source_tool: str,
        relevance_reason: str,
    ) -> None:
        value = context.get(key)
        if value is None:
            return
        fragments.append(
            _make_fragment(
                run_id=run_id,
                stage=stage,
                fragment_type=fragment_type,
                content=value,
                source_tool=source_tool,
                relevance_reason=relevance_reason,
            )
        )

    def _blocked_report(
        self,
        *,
        run_id: str,
        stage: Any,
        role: str,
        objective: str,
        privacy_check: JsonDict,
        reason: str,
    ) -> ContextManifestReport:
        return ContextManifestReport(
            run_id=run_id,
            stage=stage,
            role=role,
            objective=objective,
            decision=ContextManifestDecision.BLOCK,
            reason=reason,
            confidence=0.99,
            fragments=[],
            fragment_counts_by_type={},
            fragment_counts_by_visibility={},
            fragment_counts_by_trust={},
            required_context_types=REQUIRED_BY_STAGE.get(_stage_value(stage), REQUIRED_BY_STAGE["cross_stage"]),
            missing_required_context=REQUIRED_BY_STAGE.get(_stage_value(stage), REQUIRED_BY_STAGE["cross_stage"]),
            unsafe_context_types_detected=list(privacy_check.get("forbidden_keys", [])),
            suspicious_values_detected=list(privacy_check.get("suspicious_values", [])),
            warnings=["Unsafe context blocked before manifest creation."],
            recommended_next_actions=[
                "rebuild_input_context_with_safe_aggregate_summaries_only",
                "remove_raw_private_data",
                "run_context_isolation_guard",
            ],
            expected_followup_artifacts=[
                "context_isolation_report.json",
                "evidence_ledger_audit_report.json",
            ],
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "context_manifest_builder_started",
                "context_manifest_privacy_check_failed",
                "context_manifest_blocked",
                "context_manifest_written",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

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
    tool = ContextManifestBuilderTool()
    report = tool.build(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "ContextFragment",
    "ContextFragmentType",
    "ContextManifestBuilderConfig",
    "ContextManifestBuilderTool",
    "ContextManifestDecision",
    "ContextManifestReport",
    "FreshnessStatus",
    "PrivacyLevel",
    "TrustLevel",
    "VisibilityScope",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "infer_missing_required_context",
    "run_tool",
    "validate_privacy_safe_context",
]
