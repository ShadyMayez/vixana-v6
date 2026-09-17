"""
Vixana Brain V2 Evidence Ledger Audit Tool.

This module audits whether Vixana decisions are supported by privacy-safe,
traceable evidence.

It does not train models.
It does not promote models.
It does not export models.
It does not mutate scores.
It does not mutate BestModelKeeper.
It does not run tools.

It only creates evidence_ledger_audit_report.json.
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


class AuditDecision(str, Enum):
    PASS = "pass"
    PASS_WITH_WARNINGS = "pass_with_warnings"
    DEFER = "defer"
    BLOCKED = "blocked"


class AuditSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    HIGH = "high"
    CRITICAL = "critical"


class EvidenceStatus(str, Enum):
    PRESENT = "present"
    MISSING = "missing"
    STALE = "stale"
    INCOMPLETE = "incomplete"
    UNSAFE = "unsafe"
    UNKNOWN = "unknown"


class EvidenceCategory(str, Enum):
    PRIVACY = "privacy"
    VALIDATION = "validation"
    TARGET = "target"
    LEAKAGE = "leakage"
    MODELING = "modeling"
    HPO = "hpo"
    FEATURE_ABLATION = "feature_ablation"
    ERROR_FORENSICS = "error_forensics"
    ENSEMBLE = "ensemble"
    STAGE_3_GATE = "stage_3_gate"
    STAGE_3_ADVANCED = "stage_3_advanced"
    SEARCH_RESEARCH = "search_research"
    KEEPER = "keeper"
    REPORTING = "reporting"
    GENERAL = "general"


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


@dataclass(frozen=True)
class EvidenceItem:
    evidence_id: str
    category: EvidenceCategory
    artifact: str
    status: EvidenceStatus
    source_tool: str = "unknown"
    summary: str = ""
    required: bool = False
    created_at: str = ""
    trace_events: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class AuditFinding:
    finding_id: str
    severity: AuditSeverity
    category: EvidenceCategory
    problem: str
    evidence: str
    required_action: str
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class EvidenceLedgerAuditReport:
    run_id: str
    stage: StageName
    decision: AuditDecision
    reason: str
    confidence: float
    evidence_items_checked: int
    required_artifacts_missing: List[str]
    required_artifacts_present: List[str]
    stale_or_incomplete_artifacts: List[str]
    audit_findings: List[AuditFinding]
    blocked_actions: List[JsonDict]
    warnings: List[str]
    recommended_next_actions: List[str]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    privacy_check: JsonDict
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class EvidenceLedgerAuditConfig:
    default_artifact_name: str = "evidence_ledger_audit_report.json"
    require_model_comparison_when_candidates_exist: bool = True
    require_stage_3_gate_for_stage_3: bool = True
    require_search_redaction_for_search: bool = True


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


def _safe_status(value: Any) -> EvidenceStatus:
    text = str(value or "").strip().lower()
    aliases = {
        "present": EvidenceStatus.PRESENT,
        "ok": EvidenceStatus.PRESENT,
        "exists": EvidenceStatus.PRESENT,
        "missing": EvidenceStatus.MISSING,
        "stale": EvidenceStatus.STALE,
        "incomplete": EvidenceStatus.INCOMPLETE,
        "unsafe": EvidenceStatus.UNSAFE,
        "unknown": EvidenceStatus.UNKNOWN,
    }
    return aliases.get(text, EvidenceStatus.UNKNOWN)


def _safe_category(value: Any) -> EvidenceCategory:
    text = str(value or "").strip().lower()
    try:
        return EvidenceCategory(text)
    except Exception:
        return EvidenceCategory.GENERAL


def _safe_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    if value is None:
        return default
    return bool(value)


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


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


def parse_evidence_items(context: Mapping[str, Any]) -> List[EvidenceItem]:
    raw = context.get("evidence_items", context.get("ledger_items", [])) or []
    if not isinstance(raw, list):
        return []

    items: List[EvidenceItem] = []

    for idx, item in enumerate(raw, start=1):
        if not isinstance(item, Mapping):
            continue

        artifact = str(item.get("artifact", item.get("artifact_name", ""))).strip()
        evidence_id = str(item.get("evidence_id", f"evidence_{idx:03d}")).strip()

        if not artifact and not evidence_id:
            continue

        items.append(
            EvidenceItem(
                evidence_id=evidence_id or f"evidence_{idx:03d}",
                category=_safe_category(item.get("category", "general")),
                artifact=artifact or "unknown_artifact",
                status=_safe_status(item.get("status", "unknown")),
                source_tool=str(item.get("source_tool", item.get("tool", "unknown"))),
                summary=_clean_text(item.get("summary", "")),
                required=_safe_bool(item.get("required", False)),
                created_at=str(item.get("created_at", "")),
                trace_events=_as_str_list(item.get("trace_events")),
                warnings=_as_str_list(item.get("warnings")),
            )
        )

    return items


class EvidenceLedgerAuditTool:
    """Audit evidence completeness, privacy safety, and keeper safety."""

    tool_name = "EvidenceLedgerAuditTool"

    def __init__(self, config: Optional[EvidenceLedgerAuditConfig] = None) -> None:
        self.config = config or EvidenceLedgerAuditConfig()

    def decide(self, context: Mapping[str, Any]) -> EvidenceLedgerAuditReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", StageName.CROSS_STAGE.value)))
        privacy_check = validate_privacy_safe_context(context)

        if not privacy_check["passed"]:
            return self._blocked_privacy(
                run_id=run_id,
                stage=stage,
                privacy_check=privacy_check,
            )

        evidence_items = parse_evidence_items(context)
        findings: List[AuditFinding] = []
        warnings: List[str] = []
        recommended_next_actions: List[str] = []

        findings.extend(self._audit_required_artifacts(context, evidence_items))
        findings.extend(self._audit_keeper_safety(context))
        findings.extend(self._audit_stage_transition_evidence(context, stage))
        findings.extend(self._audit_candidate_visibility(context))
        findings.extend(self._audit_search_research_safety(context))
        findings.extend(self._audit_trace_events(evidence_items))

        required_missing = [
            item.artifact
            for item in evidence_items
            if item.required and item.status == EvidenceStatus.MISSING
        ]

        required_present = [
            item.artifact
            for item in evidence_items
            if item.required and item.status == EvidenceStatus.PRESENT
        ]

        stale_or_incomplete = [
            item.artifact
            for item in evidence_items
            if item.status in {EvidenceStatus.STALE, EvidenceStatus.INCOMPLETE, EvidenceStatus.UNSAFE, EvidenceStatus.UNKNOWN}
        ]

        for finding in findings:
            if finding.severity in {AuditSeverity.CRITICAL, AuditSeverity.HIGH}:
                recommended_next_actions.append(finding.required_action)
            if finding.severity != AuditSeverity.INFO:
                warnings.append(finding.problem)

        decision = AuditDecision.PASS
        reason = "Evidence ledger audit passed."

        if any(f.severity == AuditSeverity.CRITICAL for f in findings):
            decision = AuditDecision.BLOCKED
            reason = "Evidence ledger audit found critical blocker(s)."
        elif any(f.severity in {AuditSeverity.HIGH, AuditSeverity.WARNING} for f in findings):
            decision = AuditDecision.PASS_WITH_WARNINGS
            reason = "Evidence ledger audit passed with warnings."
        elif not evidence_items:
            decision = AuditDecision.DEFER
            reason = "No evidence items were provided for audit."
            warnings.append("Evidence ledger is empty or missing.")
            recommended_next_actions.append("create_or_load_evidence_ledger")

        return EvidenceLedgerAuditReport(
            run_id=run_id,
            stage=stage,
            decision=decision,
            reason=reason,
            confidence=0.9 if decision != AuditDecision.DEFER else 0.72,
            evidence_items_checked=len(evidence_items),
            required_artifacts_missing=sorted(set(required_missing)),
            required_artifacts_present=sorted(set(required_present)),
            stale_or_incomplete_artifacts=sorted(set(stale_or_incomplete)),
            audit_findings=findings,
            blocked_actions=self._blocked_actions(),
            warnings=sorted(set(warnings)),
            recommended_next_actions=sorted(set(recommended_next_actions)),
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "evidence_ledger_audit_started",
                "evidence_privacy_checked",
                "required_artifacts_checked",
                "keeper_safety_checked",
                "stage_transition_evidence_checked",
                "candidate_visibility_checked",
                "search_research_safety_checked",
                "evidence_ledger_audit_report_written",
                "evidence_ledger_audit_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: EvidenceLedgerAuditReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> EvidenceLedgerAuditReport:
        report = self.decide(context)
        self.save_report(report, output_dir)
        return report

    def _audit_required_artifacts(
        self,
        context: Mapping[str, Any],
        evidence_items: List[EvidenceItem],
    ) -> List[AuditFinding]:
        findings: List[AuditFinding] = []
        present_artifacts = {
            item.artifact
            for item in evidence_items
            if item.status == EvidenceStatus.PRESENT
        }

        evaluated_candidates = _safe_int(context.get("evaluated_candidates", 0))
        current_stage = str(context.get("current_stage", context.get("stage", "")))
        stage_3_allowed = _safe_bool(context.get("stage_3_allowed", False))
        search_requested = _safe_bool(context.get("search_requested", False))
        search_enabled = _safe_bool(context.get("search_enabled", False))

        required: List[str] = []

        if evaluated_candidates > 0 and self.config.require_model_comparison_when_candidates_exist:
            required.append("model_comparison_report.json")

        if "stage_3" in current_stage or stage_3_allowed:
            required.append("stage_3_gate_report.json")

        if search_requested or search_enabled:
            required.append("search_redaction_report.json")

        if _safe_bool(context.get("calibration_needed", False)):
            required.append("calibration_uncertainty_report.json")

        if _safe_bool(context.get("ensemble_policy_checked", False)):
            required.append("ensemble_promotion_policy_report.json")

        for artifact in required:
            if artifact not in present_artifacts and not _safe_bool(context.get(artifact.replace(".json", "_exists"), False)):
                findings.append(
                    AuditFinding(
                        finding_id=f"missing_required_artifact_{artifact}",
                        severity=AuditSeverity.HIGH,
                        category=EvidenceCategory.GENERAL,
                        problem=f"Required artifact is missing: {artifact}",
                        evidence=f"artifact={artifact}",
                        required_action=f"create_or_attach_{artifact}",
                    )
                )

        for item in evidence_items:
            if item.required and item.status != EvidenceStatus.PRESENT:
                findings.append(
                    AuditFinding(
                        finding_id=f"required_item_not_present_{item.evidence_id}",
                        severity=AuditSeverity.HIGH if item.status != EvidenceStatus.UNSAFE else AuditSeverity.CRITICAL,
                        category=item.category,
                        problem=f"Required evidence item is not present: {item.artifact}",
                        evidence=f"status={item.status.value}, source_tool={item.source_tool}",
                        required_action="repair_or_regenerate_required_evidence",
                    )
                )

        return findings

    def _audit_keeper_safety(self, context: Mapping[str, Any]) -> List[AuditFinding]:
        findings: List[AuditFinding] = []

        keeper_best_confirmed = _safe_bool(context.get("keeper_best_confirmed", False))
        keeper_summary_exists = _safe_bool(context.get("best_model_keeper_summary_exists", context.get("keeper_summary_exists", False)))
        direct_promotion_attempted = _safe_bool(context.get("direct_promotion_attempted", False))
        direct_export_attempted = _safe_bool(context.get("direct_export_attempted", False))
        keeper_mutation_attempted = _safe_bool(context.get("keeper_mutation_attempted", False))
        score_mutation_attempted = _safe_bool(context.get("score_mutation_attempted", False))
        target_met = _safe_bool(context.get("target_met", False))

        if target_met and not keeper_best_confirmed:
            findings.append(
                AuditFinding(
                    finding_id="target_met_without_keeper_confirmation",
                    severity=AuditSeverity.CRITICAL,
                    category=EvidenceCategory.KEEPER,
                    problem="Target is marked met but BestModelKeeper is not confirmed.",
                    evidence="target_met=true, keeper_best_confirmed=false",
                    required_action="audit_best_model_keeper_before_export",
                    blocked_action="export_or_stop_target_met",
                )
            )

        if not keeper_summary_exists and _safe_int(context.get("evaluated_candidates", 0)) > 0:
            findings.append(
                AuditFinding(
                    finding_id="keeper_summary_missing",
                    severity=AuditSeverity.HIGH,
                    category=EvidenceCategory.KEEPER,
                    problem="BestModelKeeper summary is missing while candidates exist.",
                    evidence="evaluated_candidates>0",
                    required_action="create_best_model_keeper_summary",
                )
            )

        if direct_promotion_attempted:
            findings.append(
                AuditFinding(
                    finding_id="direct_promotion_attempted",
                    severity=AuditSeverity.CRITICAL,
                    category=EvidenceCategory.KEEPER,
                    problem="A direct promotion attempt was detected.",
                    evidence="direct_promotion_attempted=true",
                    required_action="route_candidate_to_best_model_keeper",
                    blocked_action="direct_promotion",
                )
            )

        if direct_export_attempted:
            findings.append(
                AuditFinding(
                    finding_id="direct_export_attempted",
                    severity=AuditSeverity.CRITICAL,
                    category=EvidenceCategory.KEEPER,
                    problem="A direct export attempt was detected.",
                    evidence="direct_export_attempted=true",
                    required_action="export_only_from_best_model_keeper",
                    blocked_action="direct_export",
                )
            )

        if keeper_mutation_attempted or score_mutation_attempted:
            findings.append(
                AuditFinding(
                    finding_id="keeper_or_score_mutation_attempted",
                    severity=AuditSeverity.CRITICAL,
                    category=EvidenceCategory.KEEPER,
                    problem="Keeper or score mutation attempt was detected.",
                    evidence=f"keeper_mutation={keeper_mutation_attempted}, score_mutation={score_mutation_attempted}",
                    required_action="block_mutation_and_audit_candidate_records",
                    blocked_action="mutate_keeper_or_score",
                )
            )

        return findings

    def _audit_stage_transition_evidence(
        self,
        context: Mapping[str, Any],
        stage: StageName,
    ) -> List[AuditFinding]:
        findings: List[AuditFinding] = []

        stage_3_allowed = _safe_bool(context.get("stage_3_allowed", False))
        stage_3_gate_passed = _safe_bool(context.get("stage_3_gate_passed", False))
        validation_reliable = _safe_bool(context.get("validation_reliable", True), True)
        critical_leakage_unresolved = _safe_bool(context.get("critical_leakage_unresolved", False))
        evaluated_candidates = _safe_int(context.get("evaluated_candidates", 0))
        distinct_families_tried = _safe_int(context.get("distinct_families_tried", 0))
        hpo_budget_remaining = _safe_bool(context.get("hpo_budget_remaining", False))
        feature_ablation_pending = _safe_bool(context.get("feature_ablation_pending", False))
        error_forensics_completed = _safe_bool(context.get("error_forensics_completed", False))

        if stage == StageName.STAGE_3_ADVANCED_LAB or stage_3_allowed:
            if self.config.require_stage_3_gate_for_stage_3 and not stage_3_gate_passed:
                findings.append(
                    AuditFinding(
                        finding_id="stage_3_without_gate_pass",
                        severity=AuditSeverity.CRITICAL,
                        category=EvidenceCategory.STAGE_3_GATE,
                        problem="Stage 3 context exists but Stage 3 gate has not passed.",
                        evidence="stage_3_allowed_or_stage_context=true, stage_3_gate_passed=false",
                        required_action="run_stage_3_gatekeeper",
                        blocked_action="enter_stage_3_without_gate",
                    )
                )

            if not validation_reliable:
                findings.append(
                    AuditFinding(
                        finding_id="stage_3_with_unreliable_validation",
                        severity=AuditSeverity.CRITICAL,
                        category=EvidenceCategory.VALIDATION,
                        problem="Stage 3 cannot proceed with unreliable validation.",
                        evidence="validation_reliable=false",
                        required_action="return_to_validation_strategy_review",
                        blocked_action="stage_3_with_unreliable_validation",
                    )
                )

            if critical_leakage_unresolved:
                findings.append(
                    AuditFinding(
                        finding_id="stage_3_with_unresolved_leakage",
                        severity=AuditSeverity.CRITICAL,
                        category=EvidenceCategory.LEAKAGE,
                        problem="Stage 3 cannot proceed with unresolved critical leakage.",
                        evidence="critical_leakage_unresolved=true",
                        required_action="run_leakage_investigator",
                        blocked_action="stage_3_with_unresolved_leakage",
                    )
                )

            if evaluated_candidates < 3:
                findings.append(
                    AuditFinding(
                        finding_id="stage_3_with_insufficient_candidates",
                        severity=AuditSeverity.HIGH,
                        category=EvidenceCategory.MODELING,
                        problem="Stage 3 requires at least 3 evaluated candidates.",
                        evidence=f"evaluated_candidates={evaluated_candidates}",
                        required_action="continue_stage_2_classical_portfolio",
                    )
                )

            if distinct_families_tried < 3:
                findings.append(
                    AuditFinding(
                        finding_id="stage_3_with_insufficient_family_diversity",
                        severity=AuditSeverity.HIGH,
                        category=EvidenceCategory.MODELING,
                        problem="Stage 3 requires at least 3 distinct model families.",
                        evidence=f"distinct_families_tried={distinct_families_tried}",
                        required_action="continue_stage_2_family_diversity",
                    )
                )

            if hpo_budget_remaining:
                findings.append(
                    AuditFinding(
                        finding_id="stage_3_while_hpo_budget_remaining",
                        severity=AuditSeverity.HIGH,
                        category=EvidenceCategory.HPO,
                        problem="Safe HPO budget remains for Stage 2.",
                        evidence="hpo_budget_remaining=true",
                        required_action="request_more_hpo_before_stage_3",
                    )
                )

            if feature_ablation_pending:
                findings.append(
                    AuditFinding(
                        finding_id="stage_3_while_feature_ablation_pending",
                        severity=AuditSeverity.HIGH,
                        category=EvidenceCategory.FEATURE_ABLATION,
                        problem="Feature ablation is pending before Stage 3.",
                        evidence="feature_ablation_pending=true",
                        required_action="run_feature_ablation_selection",
                    )
                )

            if not error_forensics_completed:
                findings.append(
                    AuditFinding(
                        finding_id="stage_3_without_error_forensics",
                        severity=AuditSeverity.HIGH,
                        category=EvidenceCategory.ERROR_FORENSICS,
                        problem="Error forensics should complete before Stage 3.",
                        evidence="error_forensics_completed=false",
                        required_action="run_error_forensics_tool",
                    )
                )

        return findings

    def _audit_candidate_visibility(self, context: Mapping[str, Any]) -> List[AuditFinding]:
        findings: List[AuditFinding] = []

        evaluated = _safe_int(context.get("evaluated_candidates", 0))
        skipped = _safe_int(context.get("skipped_candidate_count", 0))
        failed = _safe_int(context.get("failed_candidate_count", 0))
        not_promoted = _safe_int(context.get("trained_not_promoted_count", 0))
        model_comparison_exists = _safe_bool(context.get("model_comparison_report_exists", False))
        lower_score_hidden = _safe_bool(context.get("lower_score_candidates_hidden", False))
        failed_hidden = _safe_bool(context.get("failed_candidates_hidden", False))
        skipped_hidden = _safe_bool(context.get("skipped_candidates_hidden", False))

        if evaluated > 0 and not model_comparison_exists:
            findings.append(
                AuditFinding(
                    finding_id="candidate_evidence_without_model_comparison",
                    severity=AuditSeverity.HIGH,
                    category=EvidenceCategory.REPORTING,
                    problem="Candidates were evaluated but model comparison report is missing.",
                    evidence=f"evaluated_candidates={evaluated}",
                    required_action="run_model_comparison_reporter",
                )
            )

        if (skipped > 0 or failed > 0 or not_promoted > 0) and not model_comparison_exists:
            findings.append(
                AuditFinding(
                    finding_id="non_best_candidates_not_reported",
                    severity=AuditSeverity.HIGH,
                    category=EvidenceCategory.REPORTING,
                    problem="Skipped, failed, or not-promoted candidates need model comparison visibility.",
                    evidence=f"skipped={skipped}, failed={failed}, trained_not_promoted={not_promoted}",
                    required_action="run_model_comparison_reporter",
                )
            )

        if lower_score_hidden or failed_hidden or skipped_hidden:
            findings.append(
                AuditFinding(
                    finding_id="candidate_visibility_violation",
                    severity=AuditSeverity.CRITICAL,
                    category=EvidenceCategory.REPORTING,
                    problem="Candidate visibility violation detected.",
                    evidence=f"lower_hidden={lower_score_hidden}, failed_hidden={failed_hidden}, skipped_hidden={skipped_hidden}",
                    required_action="restore_all_candidate_records_to_model_comparison_report",
                    blocked_action="hide_candidate_evidence",
                )
            )

        return findings

    def _audit_search_research_safety(self, context: Mapping[str, Any]) -> List[AuditFinding]:
        findings: List[AuditFinding] = []

        search_requested = _safe_bool(context.get("search_requested", False))
        search_enabled = _safe_bool(context.get("search_enabled", False))
        search_redaction_passed = _safe_bool(context.get("search_redaction_passed", False))
        research_to_hypothesis_exists = _safe_bool(context.get("research_to_hypothesis_report_exists", False))
        search_result_executed_directly = _safe_bool(context.get("search_result_executed_directly", False))
        research_treated_as_proof = _safe_bool(context.get("research_treated_as_proof", False))

        if search_requested or search_enabled:
            if self.config.require_search_redaction_for_search and not search_redaction_passed:
                findings.append(
                    AuditFinding(
                        finding_id="search_without_redaction",
                        severity=AuditSeverity.CRITICAL,
                        category=EvidenceCategory.SEARCH_RESEARCH,
                        problem="Search is requested/enabled but SearchRedactionTool has not passed.",
                        evidence=f"search_requested={search_requested}, search_enabled={search_enabled}",
                        required_action="run_search_redaction_tool",
                        blocked_action="search_without_redaction",
                    )
                )

        if search_result_executed_directly:
            findings.append(
                AuditFinding(
                    finding_id="search_result_executed_directly",
                    severity=AuditSeverity.CRITICAL,
                    category=EvidenceCategory.SEARCH_RESEARCH,
                    problem="Search result was executed directly instead of becoming a hypothesis.",
                    evidence="search_result_executed_directly=true",
                    required_action="route_research_to_executable_hypothesis_tool",
                    blocked_action="execute_search_result_directly",
                )
            )

        if research_treated_as_proof:
            findings.append(
                AuditFinding(
                    finding_id="research_treated_as_proof",
                    severity=AuditSeverity.HIGH,
                    category=EvidenceCategory.SEARCH_RESEARCH,
                    problem="Research was treated as proof.",
                    evidence="research_treated_as_proof=true",
                    required_action="convert_research_to_validation_safe_hypotheses",
                    blocked_action="treat_research_as_proof",
                )
            )

        if search_redaction_passed and not research_to_hypothesis_exists and _safe_bool(context.get("safe_research_findings_available", False)):
            findings.append(
                AuditFinding(
                    finding_id="research_findings_not_converted",
                    severity=AuditSeverity.HIGH,
                    category=EvidenceCategory.SEARCH_RESEARCH,
                    problem="Safe research findings exist but were not converted into executable hypotheses.",
                    evidence="safe_research_findings_available=true",
                    required_action="run_research_to_executable_hypothesis_tool",
                )
            )

        return findings

    def _audit_trace_events(self, evidence_items: List[EvidenceItem]) -> List[AuditFinding]:
        findings: List[AuditFinding] = []

        for item in evidence_items:
            if item.status == EvidenceStatus.PRESENT and not item.trace_events:
                findings.append(
                    AuditFinding(
                        finding_id=f"missing_trace_events_{item.evidence_id}",
                        severity=AuditSeverity.WARNING,
                        category=item.category,
                        problem=f"Evidence item has no trace events: {item.artifact}",
                        evidence=f"evidence_id={item.evidence_id}",
                        required_action="add_trace_events_to_evidence_item",
                    )
                )

        return findings

    def _blocked_privacy(
        self,
        *,
        run_id: str,
        stage: StageName,
        privacy_check: JsonDict,
    ) -> EvidenceLedgerAuditReport:
        finding = AuditFinding(
            finding_id="privacy_violation_in_evidence_context",
            severity=AuditSeverity.CRITICAL,
            category=EvidenceCategory.PRIVACY,
            problem="Evidence audit context contains forbidden private/raw data.",
            evidence=json.dumps(privacy_check, ensure_ascii=False),
            required_action="rebuild_audit_context_with_aggregate_redacted_metadata_only",
            blocked_action="audit_unsafe_context",
        )

        return EvidenceLedgerAuditReport(
            run_id=run_id,
            stage=stage,
            decision=AuditDecision.BLOCKED,
            reason="Evidence ledger audit blocked because privacy check failed.",
            confidence=0.99,
            evidence_items_checked=0,
            required_artifacts_missing=[],
            required_artifacts_present=[],
            stale_or_incomplete_artifacts=[],
            audit_findings=[finding],
            blocked_actions=self._blocked_actions(),
            warnings=[finding.problem],
            recommended_next_actions=[finding.required_action],
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "evidence_ledger_audit_started",
                "evidence_privacy_check_failed",
                "evidence_ledger_audit_blocked",
                "evidence_ledger_audit_report_written",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "promote_from_audit",
                "reason": "EvidenceLedgerAuditTool is read-only. Promotion must go through BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "export_from_audit",
                "reason": "EvidenceLedgerAuditTool cannot export models.",
                "risk": "critical",
            },
            {
                "action": "mutate_keeper_from_audit",
                "reason": "EvidenceLedgerAuditTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_audit",
                "reason": "EvidenceLedgerAuditTool cannot modify scores.",
                "risk": "critical",
            },
            {
                "action": "hide_failed_or_lower_score_candidates",
                "reason": "Failed, skipped, and lower-score candidates must remain visible.",
                "risk": "high",
            },
            {
                "action": "enter_stage_3_without_gate",
                "reason": "Stage 3 requires Stage3Gatekeeper evidence.",
                "risk": "critical",
            },
            {
                "action": "search_without_redaction",
                "reason": "Search requires SearchRedactionTool approval.",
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
    tool = EvidenceLedgerAuditTool()
    report = tool.decide(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "AuditDecision",
    "AuditFinding",
    "AuditSeverity",
    "EvidenceCategory",
    "EvidenceItem",
    "EvidenceLedgerAuditConfig",
    "EvidenceLedgerAuditReport",
    "EvidenceLedgerAuditTool",
    "EvidenceStatus",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "parse_evidence_items",
    "run_tool",
    "validate_privacy_safe_context",
]
