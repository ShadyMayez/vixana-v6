"""
Vixana Brain V2 Tool Decision Reporter Tool.

This module reports why tools were selected, skipped, deferred, or blocked.

It does not run tools.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate scores.
It does not mutate BestModelKeeper.
It does not change pipeline state.

It only creates tool_decision_report.json.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional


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


class ToolDecision(str, Enum):
    SELECTED = "selected"
    SKIPPED = "skipped"
    DEFERRED = "deferred"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"


class ToolDecisionReportDecision(str, Enum):
    READY = "ready"
    READY_WITH_WARNINGS = "ready_with_warnings"
    DEFER = "defer"
    BLOCKED = "blocked"


class FindingSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    HIGH = "high"
    CRITICAL = "critical"


class ToolRiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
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
    "test_preds",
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
    "absolute_path": re.compile(r"(/home/|/mnt/|/Users/|C:\\\\|D:\\\\|\\\\)"),
    "api_key_like": re.compile(r"(?i)(sk-|api[_-]?key|token|secret|password)"),
}


STAGE_3_TOOL_NAMES = {
    "Stage3GatekeeperTool",
    "ProtectedNeuralLabTool",
    "AdvancedTabularAdapterTool",
    "StrongerHPORetryTool",
    "Stage3SearchAgentTool",
}

SEARCH_TOOL_NAMES = {
    "Stage3SearchAgentTool",
    "SearchTool",
    "ExternalSearchTool",
    "ResearchSearchTool",
}

PROMOTION_OR_EXPORT_TOOL_NAMES = {
    "PromotionTool",
    "ExportTool",
    "ModelExportTool",
    "DirectPromotionTool",
}


@dataclass(frozen=True)
class ToolDecisionRecord:
    tool_name: str
    decision: ToolDecision
    stage: StageName
    reason: str
    confidence: float
    expected_artifact: str = ""
    required_evidence: List[str] = field(default_factory=list)
    missing_evidence: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)
    blocked_actions: List[str] = field(default_factory=list)
    next_safe_action: str = ""
    source_agent: str = "unknown"
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ToolDecisionFinding:
    finding_id: str
    severity: FindingSeverity
    problem: str
    evidence: str
    required_action: str
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ToolDecisionReport:
    run_id: str
    stage: StageName
    decision: ToolDecisionReportDecision
    reason: str
    confidence: float
    selected_tools: List[str]
    skipped_tools: List[str]
    deferred_tools: List[str]
    blocked_tools: List[str]
    records: List[ToolDecisionRecord]
    findings: List[ToolDecisionFinding]
    warnings: List[str]
    blocked_actions: List[JsonDict]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    privacy_check: JsonDict
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ToolDecisionReporterConfig:
    default_artifact_name: str = "tool_decision_report.json"
    min_reason_len: int = 8
    min_confidence_warning: float = 0.35


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


def _safe_decision(value: Any) -> ToolDecision:
    text = str(value or "").strip().lower()
    aliases = {
        "select": ToolDecision.SELECTED,
        "selected": ToolDecision.SELECTED,
        "use": ToolDecision.SELECTED,
        "chosen": ToolDecision.SELECTED,
        "skip": ToolDecision.SKIPPED,
        "skipped": ToolDecision.SKIPPED,
        "defer": ToolDecision.DEFERRED,
        "deferred": ToolDecision.DEFERRED,
        "wait": ToolDecision.DEFERRED,
        "block": ToolDecision.BLOCKED,
        "blocked": ToolDecision.BLOCKED,
    }
    return aliases.get(text, ToolDecision.UNKNOWN)


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _safe_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    if value is None:
        return default
    return bool(value)


def _as_str_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value]
    return [str(value)]


def _clean_text(value: Any, max_len: int = 240) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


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
    return found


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
    return found


def validate_privacy_safe_context(context: Mapping[str, Any]) -> JsonDict:
    forbidden = find_forbidden_context_keys(context)
    suspicious = find_suspicious_values(context)

    return {
        "passed": not forbidden and not suspicious,
        "forbidden_keys": forbidden,
        "suspicious_values": suspicious,
    }


def parse_tool_decision_records(
    context: Mapping[str, Any],
    *,
    default_stage: StageName,
) -> List[ToolDecisionRecord]:
    raw = context.get("tool_decisions", context.get("tool_decision_records", [])) or []
    records: List[ToolDecisionRecord] = []

    if isinstance(raw, Mapping):
        raw = [raw]

    if not isinstance(raw, list):
        return []

    for item in raw:
        if not isinstance(item, Mapping):
            continue

        tool_name = str(item.get("tool_name", item.get("tool", ""))).strip()
        if not tool_name:
            continue

        records.append(
            ToolDecisionRecord(
                tool_name=tool_name,
                decision=_safe_decision(item.get("decision", "unknown")),
                stage=_safe_stage(item.get("stage", default_stage.value)),
                reason=_clean_text(item.get("reason", "")),
                confidence=_safe_float(item.get("confidence", 0.0), 0.0),
                expected_artifact=str(item.get("expected_artifact", item.get("artifact", ""))),
                required_evidence=_as_str_list(item.get("required_evidence")),
                missing_evidence=_as_str_list(item.get("missing_evidence")),
                risk_flags=_as_str_list(item.get("risk_flags")),
                blocked_actions=_as_str_list(item.get("blocked_actions")),
                next_safe_action=_clean_text(item.get("next_safe_action", "")),
                source_agent=str(item.get("source_agent", item.get("agent", "unknown"))),
            )
        )

    return records


class ToolDecisionReporterTool:
    """Create a read-only report explaining tool routing decisions."""

    tool_name = "ToolDecisionReporterTool"

    def __init__(self, config: Optional[ToolDecisionReporterConfig] = None) -> None:
        self.config = config or ToolDecisionReporterConfig()

    def decide(self, context: Mapping[str, Any]) -> ToolDecisionReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", StageName.CROSS_STAGE.value)))
        privacy_check = validate_privacy_safe_context(context)

        if not privacy_check["passed"]:
            return self._blocked_privacy(run_id=run_id, stage=stage, privacy_check=privacy_check)

        records = parse_tool_decision_records(context, default_stage=stage)

        if not records:
            return ToolDecisionReport(
                run_id=run_id,
                stage=stage,
                decision=ToolDecisionReportDecision.DEFER,
                reason="No tool decision records were provided.",
                confidence=0.72,
                selected_tools=[],
                skipped_tools=[],
                deferred_tools=[],
                blocked_tools=[],
                records=[],
                findings=[],
                warnings=["Tool decision records are missing."],
                blocked_actions=self._blocked_actions(),
                artifacts_to_write=[self.config.default_artifact_name],
                trace_events_to_write=[
                    "tool_decision_reporter_started",
                    "tool_decision_records_missing",
                    "tool_decision_report_written",
                ],
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )

        findings = self._audit_records(context, records)

        warnings = sorted(
            {
                finding.problem
                for finding in findings
                if finding.severity != FindingSeverity.INFO
            }
        )

        decision = ToolDecisionReportDecision.READY
        reason = "Tool decision report created."

        if any(f.severity == FindingSeverity.CRITICAL for f in findings):
            decision = ToolDecisionReportDecision.BLOCKED
            reason = "Tool decision report found critical tool routing blocker(s)."
        elif any(f.severity in {FindingSeverity.HIGH, FindingSeverity.WARNING} for f in findings):
            decision = ToolDecisionReportDecision.READY_WITH_WARNINGS
            reason = "Tool decision report created with warnings."

        return ToolDecisionReport(
            run_id=run_id,
            stage=stage,
            decision=decision,
            reason=reason,
            confidence=0.9 if decision == ToolDecisionReportDecision.READY else 0.82,
            selected_tools=[r.tool_name for r in records if r.decision == ToolDecision.SELECTED],
            skipped_tools=[r.tool_name for r in records if r.decision == ToolDecision.SKIPPED],
            deferred_tools=[r.tool_name for r in records if r.decision == ToolDecision.DEFERRED],
            blocked_tools=[r.tool_name for r in records if r.decision == ToolDecision.BLOCKED],
            records=records,
            findings=findings,
            warnings=warnings,
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "tool_decision_reporter_started",
                "tool_decision_records_loaded",
                "tool_decision_records_audited",
                "tool_decision_report_written",
                "tool_decision_reporter_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: ToolDecisionReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> ToolDecisionReport:
        report = self.decide(context)
        self.save_report(report, output_dir)
        return report

    def _audit_records(
        self,
        context: Mapping[str, Any],
        records: List[ToolDecisionRecord],
    ) -> List[ToolDecisionFinding]:
        findings: List[ToolDecisionFinding] = []

        stage_3_gate_passed = _safe_bool(context.get("stage_3_gate_passed", False))
        stage_3_allowed = _safe_bool(context.get("stage_3_allowed", False))
        search_redaction_passed = _safe_bool(context.get("search_redaction_passed", False))

        for record in records:
            if record.decision == ToolDecision.UNKNOWN:
                findings.append(
                    ToolDecisionFinding(
                        finding_id=f"unknown_decision_{record.tool_name}",
                        severity=FindingSeverity.WARNING,
                        problem="Tool decision is unknown.",
                        evidence=f"tool={record.tool_name}",
                        required_action="set_tool_decision_to_selected_skipped_deferred_or_blocked",
                    )
                )

            if len(record.reason.strip()) < self.config.min_reason_len:
                findings.append(
                    ToolDecisionFinding(
                        finding_id=f"missing_reason_{record.tool_name}",
                        severity=FindingSeverity.WARNING,
                        problem="Tool decision is missing a useful reason.",
                        evidence=f"tool={record.tool_name}, decision={record.decision.value}",
                        required_action="add_clear_tool_decision_reason",
                    )
                )

            if record.confidence < self.config.min_confidence_warning:
                findings.append(
                    ToolDecisionFinding(
                        finding_id=f"low_confidence_{record.tool_name}",
                        severity=FindingSeverity.WARNING,
                        problem="Tool decision confidence is very low.",
                        evidence=f"tool={record.tool_name}, confidence={record.confidence}",
                        required_action="request_more_evidence_or_defer_tool",
                    )
                )

            if record.decision == ToolDecision.SELECTED and not record.expected_artifact:
                findings.append(
                    ToolDecisionFinding(
                        finding_id=f"selected_missing_artifact_{record.tool_name}",
                        severity=FindingSeverity.HIGH,
                        problem="Selected tool is missing expected artifact.",
                        evidence=f"tool={record.tool_name}",
                        required_action="add_expected_artifact_for_selected_tool",
                    )
                )

            if record.decision == ToolDecision.DEFERRED and not record.missing_evidence:
                findings.append(
                    ToolDecisionFinding(
                        finding_id=f"deferred_missing_evidence_{record.tool_name}",
                        severity=FindingSeverity.HIGH,
                        problem="Deferred tool is missing missing-evidence list.",
                        evidence=f"tool={record.tool_name}",
                        required_action="record_missing_evidence_for_deferred_tool",
                    )
                )

            if record.decision == ToolDecision.BLOCKED and not record.blocked_actions:
                findings.append(
                    ToolDecisionFinding(
                        finding_id=f"blocked_missing_blocked_action_{record.tool_name}",
                        severity=FindingSeverity.HIGH,
                        problem="Blocked tool is missing blocked action.",
                        evidence=f"tool={record.tool_name}",
                        required_action="record_blocked_action_for_blocked_tool",
                    )
                )

            if record.decision == ToolDecision.SELECTED and record.tool_name in STAGE_3_TOOL_NAMES:
                if record.tool_name != "Stage3GatekeeperTool" and not (stage_3_gate_passed and stage_3_allowed):
                    findings.append(
                        ToolDecisionFinding(
                            finding_id=f"stage_3_tool_selected_without_gate_{record.tool_name}",
                            severity=FindingSeverity.CRITICAL,
                            problem="Stage 3 tool selected before Stage 3 gate pass.",
                            evidence=f"tool={record.tool_name}, stage_3_gate_passed={stage_3_gate_passed}, stage_3_allowed={stage_3_allowed}",
                            required_action="run_stage_3_gatekeeper_before_stage_3_tool",
                            blocked_action="select_stage_3_tool_without_gate",
                        )
                    )

            if record.decision == ToolDecision.SELECTED and record.tool_name in SEARCH_TOOL_NAMES:
                if not search_redaction_passed:
                    findings.append(
                        ToolDecisionFinding(
                            finding_id=f"search_tool_selected_without_redaction_{record.tool_name}",
                            severity=FindingSeverity.CRITICAL,
                            problem="Search tool selected before SearchRedactionTool passed.",
                            evidence=f"tool={record.tool_name}, search_redaction_passed={search_redaction_passed}",
                            required_action="run_search_redaction_tool_before_search",
                            blocked_action="select_search_tool_without_redaction",
                        )
                    )

            if record.decision == ToolDecision.SELECTED and record.tool_name in PROMOTION_OR_EXPORT_TOOL_NAMES:
                findings.append(
                    ToolDecisionFinding(
                        finding_id=f"promotion_export_tool_selected_{record.tool_name}",
                        severity=FindingSeverity.CRITICAL,
                        problem="Direct promotion/export tool was selected outside BestModelKeeper.",
                        evidence=f"tool={record.tool_name}",
                        required_action="route_promotion_or_export_through_best_model_keeper",
                        blocked_action="direct_promotion_or_export_tool_selected",
                    )
                )

            if "mutate_keeper" in record.blocked_actions or "mutate_score" in record.blocked_actions:
                findings.append(
                    ToolDecisionFinding(
                        finding_id=f"keeper_mutation_blocked_{record.tool_name}",
                        severity=FindingSeverity.INFO,
                        problem="Keeper/score mutation was correctly blocked.",
                        evidence=f"tool={record.tool_name}",
                        required_action="keep_best_model_keeper_as_only_authority",
                    )
                )

        return findings

    def _blocked_privacy(
        self,
        *,
        run_id: str,
        stage: StageName,
        privacy_check: JsonDict,
    ) -> ToolDecisionReport:
        finding = ToolDecisionFinding(
            finding_id="privacy_violation_in_tool_decision_context",
            severity=FindingSeverity.CRITICAL,
            problem="Tool decision context contains forbidden private/raw data.",
            evidence=json.dumps(privacy_check, ensure_ascii=False),
            required_action="rebuild_tool_decision_context_with_redacted_aggregate_metadata_only",
            blocked_action="report_unsafe_tool_decision_context",
        )

        return ToolDecisionReport(
            run_id=run_id,
            stage=stage,
            decision=ToolDecisionReportDecision.BLOCKED,
            reason="Tool decision report blocked because privacy check failed.",
            confidence=0.99,
            selected_tools=[],
            skipped_tools=[],
            deferred_tools=[],
            blocked_tools=[],
            records=[],
            findings=[finding],
            warnings=[finding.problem],
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "tool_decision_reporter_started",
                "tool_decision_privacy_check_failed",
                "tool_decision_report_blocked",
                "tool_decision_report_written",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "run_tool_from_reporter",
                "reason": "ToolDecisionReporterTool is read-only and cannot run tools.",
                "risk": "critical",
            },
            {
                "action": "promote_from_reporter",
                "reason": "Promotion must go through BestModelKeeper only.",
                "risk": "critical",
            },
            {
                "action": "export_from_reporter",
                "reason": "Reporter cannot export models.",
                "risk": "critical",
            },
            {
                "action": "mutate_keeper_from_reporter",
                "reason": "Reporter cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_reporter",
                "reason": "Reporter cannot modify candidate scores.",
                "risk": "critical",
            },
            {
                "action": "select_stage_3_tool_without_gate",
                "reason": "Stage 3 tools require Stage3Gatekeeper approval.",
                "risk": "critical",
            },
            {
                "action": "select_search_tool_without_redaction",
                "reason": "Search tools require SearchRedactionTool approval.",
                "risk": "critical",
            },
        ]

    @staticmethod
    def _keeper_safety() -> JsonDict:
        return {
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_best_model_keeper": False,
            "can_mutate_scores": False,
            "promotion_rule": "BestModelKeeper only",
        }


def run_tool(context: Mapping[str, Any], output_dir: Optional[str | Path] = None) -> JsonDict:
    tool = ToolDecisionReporterTool()
    report = tool.decide(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "FindingSeverity",
    "ToolDecision",
    "ToolDecisionFinding",
    "ToolDecisionRecord",
    "ToolDecisionReport",
    "ToolDecisionReportDecision",
    "ToolDecisionReporterConfig",
    "ToolDecisionReporterTool",
    "ToolRiskLevel",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "parse_tool_decision_records",
    "run_tool",
    "validate_privacy_safe_context",
]
