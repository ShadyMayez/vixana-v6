"""
Vixana Brain V2 Terminal Result Interpreter Tool.

This module interprets redacted terminal/dependency/GitHub results and converts
them into safe next actions.

It does not execute terminal commands.
It does not install packages.
It does not clone or pull repositories.
It does not run tests.
It does not mutate files.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.

It only creates terminal_result_interpretation_report.json.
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


class InterpretationDecision(str, Enum):
    READY = "ready"
    READY_WITH_WARNINGS = "ready_with_warnings"
    DEFER = "defer"
    BLOCKED = "blocked"


class TerminalResultKind(str, Enum):
    TERMINAL_EXECUTION = "terminal_execution"
    DEPENDENCY_INSTALLATION = "dependency_installation"
    GITHUB_REPO_INTAKE = "github_repo_intake"
    COMMAND_PLAN = "command_plan"
    MIXED = "mixed"
    UNKNOWN = "unknown"


class ResultOutcome(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    TIMEOUT = "timeout"
    NEEDS_APPROVAL = "needs_approval"
    NEEDS_PLAN = "needs_plan"
    UNKNOWN = "unknown"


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
}


ERROR_PATTERNS = {
    "python_traceback": re.compile(r"Traceback \(most recent call last\)", re.IGNORECASE),
    "module_not_found": re.compile(r"No module named ['\"]?([A-Za-z0-9_.-]+)", re.IGNORECASE),
    "import_error": re.compile(r"ImportError|ModuleNotFoundError", re.IGNORECASE),
    "syntax_error": re.compile(r"SyntaxError", re.IGNORECASE),
    "compile_error": re.compile(r"py_compile|compileall|SyntaxError", re.IGNORECASE),
    "pip_failure": re.compile(r"(^|\n)\s*ERROR:|Could not find a version|No matching distribution", re.IGNORECASE),
    "git_dirty": re.compile(r"^\s*(M|A|D|\?\?)\s+", re.MULTILINE),
    "permission_denied": re.compile(r"Permission denied", re.IGNORECASE),
    "timeout": re.compile(r"timed out|timeout", re.IGNORECASE),
}


@dataclass(frozen=True)
class TerminalResultFinding:
    finding_id: str
    severity: FindingSeverity
    summary: str
    evidence_label: str
    recommended_action: str
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class TerminalResultInterpretationReport:
    run_id: str
    stage: StageName
    decision: InterpretationDecision
    result_kind: TerminalResultKind
    outcome: ResultOutcome
    reason: str
    confidence: float
    safe_summary: str
    source_artifacts: List[str]
    findings: List[TerminalResultFinding]
    recommended_next_actions: List[str]
    blocked_actions: List[JsonDict]
    warnings: List[str]
    needs_user_approval: bool
    needs_dependency_plan: bool
    needs_environment_audit: bool
    needs_evidence_audit: bool
    needs_report_update: bool
    can_continue_pipeline: bool
    can_retry_safely: bool
    artifacts_to_write: List[str]
    expected_followup_artifacts: List[str]
    trace_events_to_write: List[str]
    privacy_check: JsonDict
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class TerminalResultInterpreterConfig:
    default_artifact_name: str = "terminal_result_interpretation_report.json"
    max_log_chars_to_consider: int = 12000
    max_summary_chars: int = 500


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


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


def _clean_text(value: Any, max_len: int = 500) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def _lower(value: Any) -> str:
    return str(value or "").strip().lower()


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


def _pick_mapping(context: Mapping[str, Any], keys: List[str]) -> JsonDict:
    for key in keys:
        value = context.get(key)
        if isinstance(value, Mapping):
            return dict(value)
    return {}


def detect_result_kind(context: Mapping[str, Any]) -> TerminalResultKind:
    present = []
    if isinstance(context.get("terminal_execution_log"), Mapping):
        present.append(TerminalResultKind.TERMINAL_EXECUTION)
    if isinstance(context.get("dependency_installation_log"), Mapping):
        present.append(TerminalResultKind.DEPENDENCY_INSTALLATION)
    if isinstance(context.get("github_repo_intake_report"), Mapping):
        present.append(TerminalResultKind.GITHUB_REPO_INTAKE)
    if isinstance(context.get("terminal_command_plan"), Mapping):
        present.append(TerminalResultKind.COMMAND_PLAN)
    if len(present) > 1:
        return TerminalResultKind.MIXED
    if present:
        return present[0]
    return TerminalResultKind.UNKNOWN


def extract_redacted_logs(context: Mapping[str, Any], config: TerminalResultInterpreterConfig) -> str:
    terminal_log = _pick_mapping(context, ["terminal_execution_log"])
    dependency_log = _pick_mapping(context, ["dependency_installation_log"])
    parts: List[str] = []
    for log in [terminal_log, dependency_log]:
        for key in ["stdout_redacted", "stderr_redacted"]:
            value = str(log.get(key, "") or "")
            if value:
                parts.append(value)
    joined = "\n".join(parts)
    return joined[: config.max_log_chars_to_consider]


def determine_outcome(context: Mapping[str, Any]) -> ResultOutcome:
    terminal_log = _pick_mapping(context, ["terminal_execution_log"])
    dependency_log = _pick_mapping(context, ["dependency_installation_log"])
    github_report = _pick_mapping(context, ["github_repo_intake_report"])
    command_plan = _pick_mapping(context, ["terminal_command_plan"])
    raw_decisions = [
        _lower(terminal_log.get("decision")),
        _lower(dependency_log.get("decision")),
        _lower(github_report.get("decision")),
        _lower(command_plan.get("decision")),
    ]
    if any(value in {"blocked", "block"} for value in raw_decisions):
        return ResultOutcome.BLOCKED
    if any(value in {"timeout"} for value in raw_decisions):
        return ResultOutcome.TIMEOUT
    if any(value in {"failed", "failure"} for value in raw_decisions):
        return ResultOutcome.FAILED
    if any(value in {"skipped", "skip"} for value in raw_decisions):
        return ResultOutcome.SKIPPED
    if any(value in {"approval_required"} for value in raw_decisions):
        return ResultOutcome.NEEDS_APPROVAL
    if any(value in {"defer", "deferred"} for value in raw_decisions):
        return ResultOutcome.NEEDS_PLAN
    if any(value in {"executed", "installed", "plan", "ready"} for value in raw_decisions):
        exit_code = terminal_log.get("exit_code", dependency_log.get("exit_code"))
        if exit_code in {0, "0", None, ""}:
            return ResultOutcome.SUCCESS
    return ResultOutcome.UNKNOWN


def collect_source_artifacts(context: Mapping[str, Any]) -> List[str]:
    artifacts = []
    if isinstance(context.get("terminal_execution_log"), Mapping):
        artifacts.append("terminal_execution_log_redacted.json")
    if isinstance(context.get("dependency_installation_log"), Mapping):
        artifacts.append("dependency_installation_log_redacted.json")
    if isinstance(context.get("github_repo_intake_report"), Mapping):
        artifacts.append("github_repo_intake_report.json")
    if isinstance(context.get("terminal_command_plan"), Mapping):
        artifacts.append("terminal_command_plan.json")
    return artifacts


def make_findings(context: Mapping[str, Any], outcome: ResultOutcome, redacted_logs: str) -> List[TerminalResultFinding]:
    findings: List[TerminalResultFinding] = []
    dependency_log = _pick_mapping(context, ["dependency_installation_log"])
    github_report = _pick_mapping(context, ["github_repo_intake_report"])
    command_plan = _pick_mapping(context, ["terminal_command_plan"])

    if outcome == ResultOutcome.BLOCKED:
        findings.append(
            TerminalResultFinding(
                finding_id="terminal_or_dependency_action_blocked",
                severity=FindingSeverity.HIGH,
                summary="The action was blocked by safety checks.",
                evidence_label="blocked_actions_present",
                recommended_action="Review blocked actions and create a safer plan.",
                blocked_action="continue_after_blocked_terminal_action",
            )
        )
    if outcome == ResultOutcome.TIMEOUT:
        findings.append(
            TerminalResultFinding(
                finding_id="terminal_action_timed_out",
                severity=FindingSeverity.WARNING,
                summary="The action timed out.",
                evidence_label="timed_out_true_or_timeout_decision",
                recommended_action="Use a smaller command scope or request a longer approved timeout.",
            )
        )
    if outcome == ResultOutcome.NEEDS_APPROVAL:
        findings.append(
            TerminalResultFinding(
                finding_id="terminal_action_needs_user_approval",
                severity=FindingSeverity.WARNING,
                summary="The planned action requires explicit user approval.",
                evidence_label="approval_required",
                recommended_action="Ask user to approve the exact command plan before execution.",
            )
        )
    if outcome == ResultOutcome.NEEDS_PLAN:
        findings.append(
            TerminalResultFinding(
                finding_id="terminal_action_needs_plan_or_evidence",
                severity=FindingSeverity.WARNING,
                summary="The action is deferred until more planning or evidence exists.",
                evidence_label="defer_decision",
                recommended_action="Create the missing plan, audit, or approval record.",
            )
        )

    if dependency_log:
        import_verification = dependency_log.get("import_verification", {}) or {}
        if isinstance(import_verification, Mapping):
            status = _lower(import_verification.get("status"))
            package_name = _clean_text(dependency_log.get("package_name", ""), 120)
            if status == "available":
                findings.append(
                    TerminalResultFinding(
                        finding_id="dependency_import_available",
                        severity=FindingSeverity.INFO,
                        summary=f"Dependency import is available for package label: {package_name}.",
                        evidence_label="import_verification_available",
                        recommended_action="Run LocalEnvironmentAuditTool to refresh environment status.",
                    )
                )
            elif status in {"missing", "unknown"} and _lower(dependency_log.get("decision")) in {"installed", "failed"}:
                findings.append(
                    TerminalResultFinding(
                        finding_id="dependency_import_verification_failed",
                        severity=FindingSeverity.HIGH,
                        summary="Dependency import verification did not pass.",
                        evidence_label="import_verification_missing_or_unknown",
                        recommended_action="Review redacted install log and create a revised dependency plan.",
                    )
                )

    if github_report:
        if github_report.get("repo_url_valid") is True and github_report.get("clone_command_preview"):
            findings.append(
                TerminalResultFinding(
                    finding_id="github_repo_clone_plan_available",
                    severity=FindingSeverity.INFO,
                    summary="A safe GitHub clone command preview is available.",
                    evidence_label="github_repo_intake_report",
                    recommended_action="Request user approval before routing clone command to terminal gateway.",
                )
            )
        repo_inspection = github_report.get("repo_inspection", {})
        if isinstance(repo_inspection, Mapping) and repo_inspection.get("requirements_like_files"):
            findings.append(
                TerminalResultFinding(
                    finding_id="github_repo_dependencies_need_separate_plan",
                    severity=FindingSeverity.WARNING,
                    summary="Repository metadata suggests dependency files exist.",
                    evidence_label="requirements_like_files_detected",
                    recommended_action="Do not auto-install repo requirements; create dependency installation plan only.",
                )
            )

    if command_plan:
        if command_plan.get("user_approval_required") is True and _lower(command_plan.get("decision")) == "approval_required":
            findings.append(
                TerminalResultFinding(
                    finding_id="command_plan_ready_for_approval",
                    severity=FindingSeverity.INFO,
                    summary="Command plan is ready for user approval.",
                    evidence_label="terminal_command_plan",
                    recommended_action="Ask user to approve the exact command before execution.",
                )
            )

    if ERROR_PATTERNS["module_not_found"].search(redacted_logs):
        match = ERROR_PATTERNS["module_not_found"].search(redacted_logs)
        module = match.group(1) if match else "unknown_module"
        findings.append(
            TerminalResultFinding(
                finding_id="missing_python_module_detected",
                severity=FindingSeverity.HIGH,
                summary=f"A missing Python module was detected: {module}.",
                evidence_label="redacted_log_module_not_found",
                recommended_action="Run LocalEnvironmentAuditTool and create DependencyInstallationPlannerTool plan.",
            )
        )
    if ERROR_PATTERNS["syntax_error"].search(redacted_logs):
        findings.append(
            TerminalResultFinding(
                finding_id="syntax_error_detected",
                severity=FindingSeverity.HIGH,
                summary="A Python syntax error was detected in redacted logs.",
                evidence_label="redacted_log_syntax_error",
                recommended_action="Fix the code manually, then rerun compile through TerminalCommandPlannerTool.",
            )
        )
    if ERROR_PATTERNS["pip_failure"].search(redacted_logs):
        findings.append(
            TerminalResultFinding(
                finding_id="pip_install_failure_detected",
                severity=FindingSeverity.HIGH,
                summary="Package installation failure was detected in redacted logs.",
                evidence_label="redacted_log_pip_failure",
                recommended_action="Review package name/version and create a revised dependency installation plan.",
            )
        )
    if ERROR_PATTERNS["git_dirty"].search(redacted_logs):
        findings.append(
            TerminalResultFinding(
                finding_id="git_worktree_has_changes",
                severity=FindingSeverity.INFO,
                summary="Git status output indicates the working tree has changes.",
                evidence_label="redacted_git_status_summary",
                recommended_action="Review changes before running mutating actions.",
            )
        )
    if not findings and outcome == ResultOutcome.SUCCESS:
        findings.append(
            TerminalResultFinding(
                finding_id="terminal_result_success_no_issues_detected",
                severity=FindingSeverity.INFO,
                summary="The redacted result indicates success and no known issue pattern was detected.",
                evidence_label="redacted_result_success",
                recommended_action="Run evidence audit and update the report narrator.",
            )
        )
    return findings


def derive_next_actions(
    *,
    findings: List[TerminalResultFinding],
    outcome: ResultOutcome,
    result_kind: TerminalResultKind,
) -> List[str]:
    actions = [finding.recommended_action for finding in findings]
    if outcome == ResultOutcome.SUCCESS:
        actions.append("run_evidence_ledger_audit")
        actions.append("update_report_narrator")
    if outcome == ResultOutcome.BLOCKED:
        actions.append("create_safer_plan_before_retry")
    if outcome == ResultOutcome.TIMEOUT:
        actions.append("request_smaller_scope_or_longer_approved_timeout")
    if outcome == ResultOutcome.NEEDS_APPROVAL:
        actions.append("request_user_approval_for_exact_plan")
    if outcome == ResultOutcome.FAILED:
        actions.append("review_redacted_error_summary_and_create_fix_plan")
    if result_kind == TerminalResultKind.DEPENDENCY_INSTALLATION:
        actions.append("rerun_local_environment_audit")
    if result_kind == TerminalResultKind.GITHUB_REPO_INTAKE:
        actions.append("inspect_repo_metadata_only_before_any_use")
    return sorted(set(_clean_text(action, 180) for action in actions if action))


class TerminalResultInterpreterTool:
    """Interpret redacted terminal results into safe next actions."""

    tool_name = "TerminalResultInterpreterTool"

    def __init__(self, config: Optional[TerminalResultInterpreterConfig] = None) -> None:
        self.config = config or TerminalResultInterpreterConfig()

    def decide(self, context: Mapping[str, Any]) -> TerminalResultInterpretationReport:
        return self.interpret(context)

    def interpret(self, context: Mapping[str, Any]) -> TerminalResultInterpretationReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", StageName.CROSS_STAGE.value)))
        privacy_check = validate_privacy_safe_context(context)
        if not privacy_check["passed"]:
            return TerminalResultInterpretationReport(
                run_id=run_id,
                stage=stage,
                decision=InterpretationDecision.BLOCKED,
                result_kind=TerminalResultKind.UNKNOWN,
                outcome=ResultOutcome.BLOCKED,
                reason="Terminal result interpretation blocked because context contains forbidden raw/private data.",
                confidence=0.99,
                safe_summary="Unsafe terminal result context was blocked before interpretation.",
                source_artifacts=[],
                findings=[
                    TerminalResultFinding(
                        finding_id="unsafe_terminal_result_context",
                        severity=FindingSeverity.CRITICAL,
                        summary="Context contains forbidden raw/private data or unredacted logs.",
                        evidence_label=json.dumps(privacy_check, ensure_ascii=False),
                        recommended_action="Rebuild context using redacted logs and aggregate metadata only.",
                        blocked_action="interpret_unredacted_or_private_terminal_result",
                    )
                ],
                recommended_next_actions=["rebuild_context_with_redacted_logs_only"],
                blocked_actions=self._blocked_actions()
                + [
                    {
                        "action": "interpret_unredacted_or_private_terminal_result",
                        "reason": json.dumps(privacy_check, ensure_ascii=False),
                        "risk": "critical",
                    }
                ],
                warnings=["Unsafe context was blocked before interpretation."],
                needs_user_approval=False,
                needs_dependency_plan=False,
                needs_environment_audit=False,
                needs_evidence_audit=True,
                needs_report_update=True,
                can_continue_pipeline=False,
                can_retry_safely=False,
                artifacts_to_write=[self.config.default_artifact_name],
                expected_followup_artifacts=["evidence_ledger_audit_report.json"],
                trace_events_to_write=[
                    "terminal_result_interpreter_started",
                    "terminal_result_privacy_check_failed",
                    "terminal_result_interpretation_report_written",
                ],
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )

        result_kind = detect_result_kind(context)
        outcome = determine_outcome(context)
        redacted_logs = extract_redacted_logs(context, self.config)
        findings = make_findings(context, outcome, redacted_logs)
        source_artifacts = collect_source_artifacts(context)
        recommended_next_actions = derive_next_actions(findings=findings, outcome=outcome, result_kind=result_kind)
        warnings = [
            finding.summary
            for finding in findings
            if finding.severity in {FindingSeverity.WARNING, FindingSeverity.HIGH, FindingSeverity.CRITICAL}
        ]
        needs_user_approval = any("approval" in action.lower() for action in recommended_next_actions)
        needs_dependency_plan = any("dependency" in action.lower() and "plan" in action.lower() for action in recommended_next_actions)
        needs_environment_audit = any("environment" in action.lower() for action in recommended_next_actions)
        needs_evidence_audit = True
        needs_report_update = True
        critical_finding = any(f.severity == FindingSeverity.CRITICAL for f in findings)
        high_finding = any(f.severity == FindingSeverity.HIGH for f in findings)

        if critical_finding or outcome == ResultOutcome.BLOCKED:
            decision = InterpretationDecision.BLOCKED
            can_continue_pipeline = False
            can_retry_safely = True
            reason = "Terminal result interpretation found a blocker."
        elif high_finding or outcome in {ResultOutcome.FAILED, ResultOutcome.TIMEOUT}:
            decision = InterpretationDecision.READY_WITH_WARNINGS
            can_continue_pipeline = False
            can_retry_safely = True
            reason = "Terminal result interpreted with warnings."
        elif outcome in {ResultOutcome.NEEDS_APPROVAL, ResultOutcome.NEEDS_PLAN}:
            decision = InterpretationDecision.DEFER
            can_continue_pipeline = False
            can_retry_safely = True
            reason = "Terminal result requires approval, planning, or additional evidence."
        else:
            decision = InterpretationDecision.READY
            can_continue_pipeline = outcome in {ResultOutcome.SUCCESS, ResultOutcome.SKIPPED}
            can_retry_safely = False
            reason = "Terminal result interpreted successfully."

        safe_summary = self._build_safe_summary(result_kind=result_kind, outcome=outcome, findings=findings)
        return TerminalResultInterpretationReport(
            run_id=run_id,
            stage=stage,
            decision=decision,
            result_kind=result_kind,
            outcome=outcome,
            reason=reason,
            confidence=0.88,
            safe_summary=safe_summary,
            source_artifacts=source_artifacts,
            findings=findings,
            recommended_next_actions=recommended_next_actions,
            blocked_actions=self._blocked_actions(),
            warnings=sorted(set(warnings)),
            needs_user_approval=needs_user_approval,
            needs_dependency_plan=needs_dependency_plan,
            needs_environment_audit=needs_environment_audit,
            needs_evidence_audit=needs_evidence_audit,
            needs_report_update=needs_report_update,
            can_continue_pipeline=can_continue_pipeline,
            can_retry_safely=can_retry_safely,
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "evidence_ledger_audit_report.json",
                "user_facing_run_report.json",
            ],
            trace_events_to_write=[
                "terminal_result_interpreter_started",
                "terminal_result_privacy_checked",
                "terminal_result_kind_detected",
                "terminal_result_outcome_classified",
                "redacted_logs_pattern_checked",
                "safe_next_actions_created",
                "keeper_safety_checked",
                "terminal_result_interpretation_report_written",
                "terminal_result_interpreter_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: TerminalResultInterpretationReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> TerminalResultInterpretationReport:
        report = self.interpret(context)
        self.save_report(report, output_dir)
        return report

    def _build_safe_summary(
        self,
        *,
        result_kind: TerminalResultKind,
        outcome: ResultOutcome,
        findings: List[TerminalResultFinding],
    ) -> str:
        finding_summary = "; ".join(f.summary for f in findings[:3])
        base = f"Result kind: {result_kind.value}. Outcome: {outcome.value}."
        if finding_summary:
            base = f"{base} {finding_summary}"
        return _clean_text(base, self.config.max_summary_chars)

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "execute_command_from_interpreter",
                "reason": "TerminalResultInterpreterTool cannot execute commands.",
                "risk": "critical",
            },
            {
                "action": "install_package_from_interpreter",
                "reason": "TerminalResultInterpreterTool cannot install packages.",
                "risk": "critical",
            },
            {
                "action": "clone_or_pull_repo_from_interpreter",
                "reason": "TerminalResultInterpreterTool cannot clone or pull repositories.",
                "risk": "critical",
            },
            {
                "action": "mutate_files_from_interpreter",
                "reason": "TerminalResultInterpreterTool cannot mutate files.",
                "risk": "critical",
            },
            {
                "action": "promote_from_terminal_result",
                "reason": "Terminal results cannot promote models.",
                "risk": "critical",
            },
            {
                "action": "export_from_terminal_result",
                "reason": "Terminal results cannot export models.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_terminal_result",
                "reason": "Terminal results cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "hide_failed_or_blocked_terminal_action",
                "reason": "Failed/blocked terminal actions must remain visible in safe summary form.",
                "risk": "high",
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
    tool = TerminalResultInterpreterTool()
    report = tool.interpret(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "FindingSeverity",
    "InterpretationDecision",
    "ResultOutcome",
    "TerminalResultFinding",
    "TerminalResultInterpretationReport",
    "TerminalResultInterpreterConfig",
    "TerminalResultInterpreterTool",
    "TerminalResultKind",
    "collect_source_artifacts",
    "detect_result_kind",
    "determine_outcome",
    "extract_redacted_logs",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "make_findings",
    "run_tool",
    "validate_privacy_safe_context",
]
