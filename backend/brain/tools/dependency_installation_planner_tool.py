"""
Vixana Brain V2 Dependency Installation Planner Tool.

This module creates safe dependency installation plans.

It does not install packages.
It does not execute terminal commands.
It does not call pip.
It does not clone or pull repositories.
It does not mutate files.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.

It only creates dependency_installation_plan.json.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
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


class DependencyPlanDecision(str, Enum):
    PLAN = "plan"
    SKIP = "skip"
    DEFER = "defer"
    BLOCK = "block"


class DependencyRiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class PackageAvailability(str, Enum):
    AVAILABLE = "available"
    MISSING = "missing"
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


PACKAGE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")
IMPORT_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")
VERSION_CONSTRAINT_PATTERN = re.compile(r"^(==|>=|<=|~=|>|<)?[A-Za-z0-9.*+!_.-]*$")


PACKAGE_ALIASES = {
    "sklearn": "scikit-learn",
    "cv2": "opencv-python",
    "PIL": "Pillow",
    "yaml": "PyYAML",
}


BLOCKED_PACKAGE_TOKENS = [
    " ",
    ";",
    "|",
    "&",
    ">",
    "<",
    "`",
    "$(",
    "${",
    "/",
    "\\",
    ":",
    "~",
]


BLOCKED_PACKAGE_PREFIXES = [
    "http://",
    "https://",
    "git+",
    "file:",
]


BLOCKED_PACKAGE_SUFFIXES = [
    ".txt",
    ".in",
    ".sh",
    ".py",
    ".whl",
    ".tar.gz",
    ".zip",
]


BLOCKED_PIP_FLAGS = [
    "--user",
    "--break-system-packages",
    "--root",
    "--prefix",
    "--target",
    "--editable",
    "-e",
    "--index-url",
    "--extra-index-url",
    "--trusted-host",
    "--no-deps",
    "--pre",
]


@dataclass(frozen=True)
class PackageValidationResult:
    package_name: str
    import_name: str
    version_constraint: str
    safe_package_spec: str
    valid: bool
    availability: PackageAvailability
    detected_version: str
    blocked_reasons: List[str]
    warnings: List[str]

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class DependencyInstallationPlan:
    run_id: str
    stage: StageName
    decision: DependencyPlanDecision
    reason: str
    confidence: float
    package_name: str
    import_name: str
    version_constraint: str
    safe_package_spec: str
    requested_by: str
    dependency_need_evidence: List[str]
    safe_alternative_checked: bool
    package_already_available: bool
    detected_version: str
    local_environment_audit_required: bool
    local_environment_audit_present: bool
    venv_detected: bool
    install_command_preview: str
    command_category: str
    cwd_label: str
    timeout_seconds: int
    user_approval_required: bool
    execution_gateway_required: bool
    redacted_log_required: bool
    import_verification_required: bool
    evidence_audit_required: bool
    stage_3_gate_required: bool
    package_validation: PackageValidationResult
    risk_level: DependencyRiskLevel
    blocked_actions: List[JsonDict]
    warnings: List[str]
    required_artifacts_before_execution: List[str]
    expected_artifacts_after_execution: List[str]
    recommended_next_actions: List[str]
    trace_events_to_write: List[str]
    artifacts_to_write: List[str]
    privacy_check: JsonDict
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class DependencyInstallationPlannerConfig:
    default_artifact_name: str = "dependency_installation_plan.json"
    default_timeout_seconds: int = 600
    require_environment_audit: bool = True
    require_venv: bool = True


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


def _clean_text(value: Any, max_len: int = 240) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def _clean_package_name(value: Any) -> str:
    return str(value or "").strip()[:120]


def _default_package_for_import(import_name: str) -> str:
    return PACKAGE_ALIASES.get(import_name, import_name)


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


def local_import_availability(import_name: str, package_name: str) -> Tuple[PackageAvailability, str]:
    if not import_name:
        return PackageAvailability.UNKNOWN, ""

    try:
        spec = importlib.util.find_spec(import_name)
    except Exception:
        spec = None

    if spec is None:
        return PackageAvailability.MISSING, ""

    version = ""
    for candidate in [package_name, import_name, PACKAGE_ALIASES.get(import_name, "")]:
        if not candidate:
            continue
        try:
            version = importlib.metadata.version(candidate)
            break
        except Exception:
            continue

    return PackageAvailability.AVAILABLE, version or "unknown"


def validate_package_input(
    *,
    package_name: str,
    import_name: str,
    version_constraint: str = "",
) -> PackageValidationResult:
    package_name = _clean_package_name(package_name)
    import_name = _clean_package_name(import_name)
    version_constraint = str(version_constraint or "").strip()[:80]

    blocked: List[str] = []
    warnings: List[str] = []

    if not package_name:
        blocked.append("package_name_empty")

    if not import_name:
        blocked.append("import_name_empty")

    package_lower = package_name.lower()
    for token in BLOCKED_PACKAGE_TOKENS:
        if token in package_name or token in version_constraint:
            blocked.append(f"blocked_token_{token}")

    for prefix in BLOCKED_PACKAGE_PREFIXES:
        if package_lower.startswith(prefix):
            blocked.append(f"blocked_prefix_{prefix}")

    for suffix in BLOCKED_PACKAGE_SUFFIXES:
        if package_lower.endswith(suffix):
            blocked.append(f"blocked_suffix_{suffix}")

    for flag in BLOCKED_PIP_FLAGS:
        if flag in package_name or flag in version_constraint:
            blocked.append(f"blocked_pip_flag_{flag}")

    if package_name and not PACKAGE_NAME_PATTERN.fullmatch(package_name):
        blocked.append("package_name_pattern_invalid")

    if import_name and not IMPORT_NAME_PATTERN.fullmatch(import_name):
        blocked.append("import_name_pattern_invalid")

    if version_constraint and not VERSION_CONSTRAINT_PATTERN.fullmatch(version_constraint):
        blocked.append("version_constraint_pattern_invalid")

    if version_constraint and version_constraint[0].isdigit():
        warnings.append("version_constraint_has_no_operator; using exact package spec only if allowed later")

    availability, detected_version = local_import_availability(import_name, package_name)
    safe_package_spec = package_name
    if version_constraint and version_constraint[0] in "=<>~":
        safe_package_spec = f"{package_name}{version_constraint}"

    return PackageValidationResult(
        package_name=package_name,
        import_name=import_name,
        version_constraint=version_constraint,
        safe_package_spec=safe_package_spec,
        valid=not blocked,
        availability=availability,
        detected_version=detected_version,
        blocked_reasons=sorted(set(blocked)),
        warnings=sorted(set(warnings)),
    )


def extract_package_request(context: Mapping[str, Any]) -> Tuple[str, str, str]:
    package_name = _clean_package_name(context.get("package_name", ""))
    import_name = _clean_package_name(context.get("import_name", ""))

    missing_required = _as_str_list(context.get("missing_required_packages"))
    required_packages = _as_str_list(context.get("required_packages"))

    if not package_name and missing_required:
        package_name = _clean_package_name(missing_required[0])

    if not package_name and required_packages:
        package_name = _clean_package_name(required_packages[0])

    if not import_name:
        import_name = package_name

    if package_name and not import_name:
        import_name = package_name

    if import_name and not package_name:
        package_name = _default_package_for_import(import_name)

    if import_name in PACKAGE_ALIASES and package_name == import_name:
        package_name = PACKAGE_ALIASES[import_name]

    version_constraint = str(context.get("version_constraint", "") or "").strip()
    return package_name, import_name, version_constraint


def environment_audit_summary(context: Mapping[str, Any]) -> Tuple[bool, bool, List[str]]:
    report = context.get("local_environment_audit_report", {}) or {}
    if not isinstance(report, Mapping):
        report = {}

    audit_present = bool(report) or _safe_bool(context.get("local_environment_audit_exists", False))
    warnings: List[str] = []

    python_env = report.get("python_environment", {}) if isinstance(report.get("python_environment", {}), Mapping) else {}
    venv_detected = _safe_bool(context.get("venv_detected", python_env.get("venv_detected", False)), False)

    if not audit_present:
        warnings.append("local_environment_audit_report_missing")

    if not venv_detected:
        warnings.append("project_virtual_environment_not_detected")

    return audit_present, venv_detected, warnings


def package_available_in_environment_report(
    context: Mapping[str, Any],
    import_name: str,
    package_name: str,
) -> Tuple[PackageAvailability, str]:
    report = context.get("local_environment_audit_report", {}) or {}
    if not isinstance(report, Mapping):
        return PackageAvailability.UNKNOWN, ""

    audits = report.get("package_audits", []) or []
    if not isinstance(audits, list):
        return PackageAvailability.UNKNOWN, ""

    for item in audits:
        if not isinstance(item, Mapping):
            continue
        item_import = str(item.get("import_name", ""))
        item_dist = str(item.get("distribution_name", ""))
        if item_import == import_name or item_dist == package_name:
            status = str(item.get("status", "unknown"))
            version = str(item.get("version", ""))
            try:
                return PackageAvailability(status), version
            except Exception:
                return PackageAvailability.UNKNOWN, version

    return PackageAvailability.UNKNOWN, ""


class DependencyInstallationPlannerTool:
    """Create safe dependency installation plans without installing packages."""

    tool_name = "DependencyInstallationPlannerTool"

    def __init__(self, config: Optional[DependencyInstallationPlannerConfig] = None) -> None:
        self.config = config or DependencyInstallationPlannerConfig()

    def decide(self, context: Mapping[str, Any]) -> DependencyInstallationPlan:
        return self.plan(context)

    def plan(self, context: Mapping[str, Any]) -> DependencyInstallationPlan:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", StageName.CROSS_STAGE.value)))
        privacy_check = validate_privacy_safe_context(context)

        if not privacy_check["passed"]:
            return self._blocked_privacy_plan(run_id, stage, privacy_check)

        package_name, import_name, version_constraint = extract_package_request(context)
        validation = validate_package_input(
            package_name=package_name,
            import_name=import_name,
            version_constraint=version_constraint,
        )

        env_audit_present, venv_detected, env_warnings = environment_audit_summary(context)
        report_availability, report_version = package_available_in_environment_report(context, import_name, package_name)

        availability = report_availability
        detected_version = report_version
        if availability == PackageAvailability.UNKNOWN:
            availability = validation.availability
            detected_version = validation.detected_version

        package_already_available = availability == PackageAvailability.AVAILABLE
        requested_by = _clean_text(context.get("requested_by_tool_or_skill", context.get("requested_by", "unknown")), max_len=120)
        dependency_need_evidence = _as_str_list(context.get("dependency_need_evidence", context.get("evidence", [])))
        reason_dependency_is_needed = _clean_text(context.get("reason_dependency_is_needed", context.get("reason", "")), max_len=220)
        if reason_dependency_is_needed:
            dependency_need_evidence.append(reason_dependency_is_needed)

        safe_alternative_checked = _safe_bool(context.get("safe_alternative_checked", False))
        user_approval_present = _safe_bool(context.get("user_approval_present", False))
        stage_3_gate_passed = _safe_bool(context.get("stage_3_gate_passed", False))
        stage_3_allowed = _safe_bool(context.get("stage_3_allowed", False))
        advanced_dependency_needed = _safe_bool(context.get("advanced_dependency_needed", False))

        warnings: List[str] = list(env_warnings) + list(validation.warnings)
        blocked_actions: List[JsonDict] = []
        recommended_next_actions: List[str] = []

        if not validation.valid:
            for reason in validation.blocked_reasons:
                blocked_actions.append({"action": "install_unvalidated_package_name", "reason": reason, "risk": "critical"})

        if self.config.require_environment_audit and not env_audit_present:
            warnings.append("Install planning requires local_environment_audit_report.json.")
            recommended_next_actions.append("run_local_environment_audit")

        if self.config.require_venv and not venv_detected:
            warnings.append("Project virtual environment was not detected.")
            recommended_next_actions.append("confirm_or_create_project_virtual_environment_before_install")

        if not dependency_need_evidence:
            warnings.append("Dependency need evidence is missing.")
            recommended_next_actions.append("add_dependency_need_evidence")

        if not safe_alternative_checked:
            warnings.append("Safe fallback/alternative was not confirmed.")
            recommended_next_actions.append("check_safe_alternative_before_install")

        stage_3_gate_required = stage == StageName.STAGE_3_ADVANCED_LAB or advanced_dependency_needed
        if stage_3_gate_required and not (stage_3_gate_passed and stage_3_allowed):
            blocked_actions.append(
                {
                    "action": "install_stage_3_dependency_without_gate",
                    "reason": "Stage 3 advanced dependency requires Stage3Gatekeeper approval.",
                    "risk": "critical",
                }
            )

        install_command_preview = ""
        if validation.valid and validation.safe_package_spec:
            install_command_preview = f"python -m pip install {validation.safe_package_spec}"

        decision = DependencyPlanDecision.PLAN
        reason = "Dependency installation plan created."
        risk_level = DependencyRiskLevel.MEDIUM

        if any(action.get("risk") == "critical" for action in blocked_actions):
            decision = DependencyPlanDecision.BLOCK
            reason = "Dependency installation planning blocked by safety checks."
            risk_level = DependencyRiskLevel.CRITICAL
            recommended_next_actions.append("replace_with_safe_validated_package_or_wait_for_required_gate")
        elif package_already_available:
            decision = DependencyPlanDecision.SKIP
            reason = "Package is already available; installation is not needed."
            risk_level = DependencyRiskLevel.LOW
            recommended_next_actions.append("verify_tool_can_import_existing_package")
        elif not env_audit_present or not dependency_need_evidence:
            decision = DependencyPlanDecision.DEFER
            reason = "Dependency installation planning deferred until required evidence exists."
            risk_level = DependencyRiskLevel.MEDIUM
        elif self.config.require_venv and not venv_detected:
            decision = DependencyPlanDecision.DEFER
            reason = "Dependency installation planning deferred until project virtual environment is confirmed."
            risk_level = DependencyRiskLevel.HIGH
        elif not safe_alternative_checked:
            decision = DependencyPlanDecision.DEFER
            reason = "Dependency installation planning deferred until safe alternatives are checked."
            risk_level = DependencyRiskLevel.MEDIUM
        elif not user_approval_present:
            decision = DependencyPlanDecision.PLAN
            reason = "Plan is ready for user approval; no installation has been executed."
            risk_level = DependencyRiskLevel.MEDIUM
            recommended_next_actions.append("request_user_approval_for_exact_install_command")
        else:
            decision = DependencyPlanDecision.PLAN
            reason = "Plan is ready for execution gateway after approval."
            recommended_next_actions.append("send_approved_plan_to_dependency_installation_gateway")

        required_before_execution = [
            "local_environment_audit_report.json",
            "dependency_installation_plan.json",
            "terminal_safety_review.json",
            "user_approval_record.json",
        ]
        expected_after_execution = [
            "dependency_installation_log_redacted.json",
            "dependency_import_verification_report.json",
            "terminal_result_interpretation_report.json",
            "evidence_ledger_audit_report.json",
        ]

        if not recommended_next_actions:
            recommended_next_actions.append("review_dependency_installation_plan")

        return DependencyInstallationPlan(
            run_id=run_id,
            stage=stage,
            decision=decision,
            reason=reason,
            confidence=0.91 if decision in {DependencyPlanDecision.PLAN, DependencyPlanDecision.SKIP} else 0.82,
            package_name=validation.package_name,
            import_name=validation.import_name,
            version_constraint=validation.version_constraint,
            safe_package_spec=validation.safe_package_spec,
            requested_by=requested_by,
            dependency_need_evidence=sorted(set(dependency_need_evidence)),
            safe_alternative_checked=safe_alternative_checked,
            package_already_available=package_already_available,
            detected_version=detected_version,
            local_environment_audit_required=True,
            local_environment_audit_present=env_audit_present,
            venv_detected=venv_detected,
            install_command_preview=install_command_preview,
            command_category="dependency_install",
            cwd_label="repo_root",
            timeout_seconds=self.config.default_timeout_seconds,
            user_approval_required=True,
            execution_gateway_required=True,
            redacted_log_required=True,
            import_verification_required=True,
            evidence_audit_required=True,
            stage_3_gate_required=stage_3_gate_required,
            package_validation=validation,
            risk_level=risk_level,
            blocked_actions=self._blocked_actions() + blocked_actions,
            warnings=sorted(set(warnings)),
            required_artifacts_before_execution=required_before_execution,
            expected_artifacts_after_execution=expected_after_execution,
            recommended_next_actions=sorted(set(recommended_next_actions)),
            trace_events_to_write=[
                "dependency_installation_planner_started",
                "dependency_context_privacy_checked",
                "package_input_validated",
                "local_environment_audit_checked",
                "package_availability_checked",
                "stage_policy_checked",
                "dependency_installation_plan_written",
                "dependency_installation_planner_completed",
            ],
            artifacts_to_write=[self.config.default_artifact_name],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: DependencyInstallationPlan, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> DependencyInstallationPlan:
        report = self.plan(context)
        self.save_report(report, output_dir)
        return report

    def _blocked_privacy_plan(self, run_id: str, stage: StageName, privacy_check: JsonDict) -> DependencyInstallationPlan:
        validation = PackageValidationResult(
            package_name="",
            import_name="",
            version_constraint="",
            safe_package_spec="",
            valid=False,
            availability=PackageAvailability.UNKNOWN,
            detected_version="",
            blocked_reasons=["unsafe_context"],
            warnings=[],
        )

        return DependencyInstallationPlan(
            run_id=run_id,
            stage=stage,
            decision=DependencyPlanDecision.BLOCK,
            reason="Dependency installation planning blocked because context contains forbidden private/raw data.",
            confidence=0.99,
            package_name="",
            import_name="",
            version_constraint="",
            safe_package_spec="",
            requested_by="unknown",
            dependency_need_evidence=[],
            safe_alternative_checked=False,
            package_already_available=False,
            detected_version="",
            local_environment_audit_required=True,
            local_environment_audit_present=False,
            venv_detected=False,
            install_command_preview="",
            command_category="dependency_install",
            cwd_label="repo_root",
            timeout_seconds=0,
            user_approval_required=True,
            execution_gateway_required=True,
            redacted_log_required=True,
            import_verification_required=True,
            evidence_audit_required=True,
            stage_3_gate_required=False,
            package_validation=validation,
            risk_level=DependencyRiskLevel.CRITICAL,
            blocked_actions=self._blocked_actions()
            + [
                {
                    "action": "plan_dependency_install_with_unsafe_context",
                    "reason": json.dumps(privacy_check, ensure_ascii=False),
                    "risk": "critical",
                }
            ],
            warnings=["Unsafe context was blocked before dependency planning."],
            required_artifacts_before_execution=[],
            expected_artifacts_after_execution=[],
            recommended_next_actions=["rebuild_context_with_redacted_aggregate_metadata_only"],
            trace_events_to_write=[
                "dependency_installation_planner_started",
                "dependency_privacy_check_failed",
                "dependency_installation_plan_blocked",
                "dependency_installation_plan_written",
            ],
            artifacts_to_write=[self.config.default_artifact_name],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "install_package_from_planner",
                "reason": "DependencyInstallationPlannerTool cannot install packages.",
                "risk": "critical",
            },
            {
                "action": "execute_terminal_command_from_planner",
                "reason": "DependencyInstallationPlannerTool cannot execute terminal commands.",
                "risk": "critical",
            },
            {
                "action": "call_pip_from_planner",
                "reason": "DependencyInstallationPlannerTool cannot call pip.",
                "risk": "critical",
            },
            {
                "action": "clone_repo_from_planner",
                "reason": "DependencyInstallationPlannerTool cannot clone or pull repositories.",
                "risk": "critical",
            },
            {
                "action": "promote_from_dependency_plan",
                "reason": "Dependency plans cannot promote models.",
                "risk": "critical",
            },
            {
                "action": "export_from_dependency_plan",
                "reason": "Dependency plans cannot export models.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_dependency_plan",
                "reason": "Dependency plans cannot mutate BestModelKeeper.",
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
    tool = DependencyInstallationPlannerTool()
    report = tool.plan(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "DependencyInstallationPlan",
    "DependencyInstallationPlannerConfig",
    "DependencyInstallationPlannerTool",
    "DependencyPlanDecision",
    "DependencyRiskLevel",
    "PackageAvailability",
    "PackageValidationResult",
    "extract_package_request",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "local_import_availability",
    "run_tool",
    "validate_package_input",
    "validate_privacy_safe_context",
]
