"""
Vixana Brain V2 Dependency Installation Gateway Tool.

This module is the controlled gateway for dependency installation.

It installs only from approved safe dependency installation plans.
It does not invent packages.
It does not install without explicit approval.
It does not install outside the project virtual environment.
It does not use shell invocation.
It does not clone or pull repositories.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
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


class DependencyGatewayDecision(str, Enum):
    INSTALLED = "installed"
    SKIPPED = "skipped"
    BLOCKED = "blocked"
    FAILED = "failed"
    TIMEOUT = "timeout"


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


class ImportVerificationStatus(str, Enum):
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

SUSPICIOUS_VALUE_SAFE_KEYS = {
    "command_hash",
    "dependency_plan_id",
    "run_id",
}


REDACTION_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)"),
    "absolute_path": re.compile(r"(/home/[^\s:]+|/mnt/[^\s:]+|/Users/[^\s:]+|C:\\[^\s:]+|D:\\[^\s:]+)"),
    "secret_like": re.compile(
        r"(?i)(sk-[A-Za-z0-9_-]+|api[_-]?key\s*[:=]\s*[^\s]+|token\s*[:=]\s*[^\s]+|"
        r"secret\s*[:=]\s*[^\s]+|password\s*[:=]\s*[^\s]+)"
    ),
}


PACKAGE_SPEC_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+(?:(?:==|>=|<=|~=|>|<|!=)[A-Za-z0-9.*+!_.-]+)?$")
IMPORT_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")


BLOCKED_PACKAGE_TOKENS = [" ", ";", "|", "&", "`", "$(", "${", "/", "\\", ":", "~"]
BLOCKED_PACKAGE_PREFIXES = ["http://", "https://", "git+", "file:"]
BLOCKED_PACKAGE_SUFFIXES = [".txt", ".in", ".sh", ".py", ".whl", ".tar.gz", ".zip"]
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


PACKAGE_ALIASES = {
    "sklearn": "scikit-learn",
    "cv2": "opencv-python",
    "PIL": "Pillow",
    "yaml": "PyYAML",
}


@dataclass(frozen=True)
class DependencyApprovalRecord:
    approved: bool
    approved_by: str
    approved_at: str
    dependency_plan_id: str
    command_hash: str
    package_name: str
    import_name: str
    allowed_once_only: bool = True
    timeout_seconds: int = 600

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class DependencyImportVerification:
    import_name: str
    package_name: str
    status: ImportVerificationStatus
    version: str
    note: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class DependencyInstallationGatewayLog:
    run_id: str
    stage: StageName
    dependency_plan_id: str
    command_hash: str
    package_name: str
    import_name: str
    version_constraint: str
    safe_package_spec: str
    decision: DependencyGatewayDecision
    reason: str
    risk_level: DependencyRiskLevel
    install_command_preview: str
    executed_command_label: str
    cwd_label: str
    timeout_seconds: int
    exit_code: Optional[int]
    timed_out: bool
    duration_seconds: float
    stdout_redacted: str
    stderr_redacted: str
    stdout_truncated: bool
    stderr_truncated: bool
    import_verification: DependencyImportVerification
    approval_record_summary: JsonDict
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
class DependencyInstallationGatewayConfig:
    default_artifact_name: str = "dependency_installation_log_redacted.json"
    max_stdout_chars: int = 6000
    max_stderr_chars: int = 6000
    default_timeout_seconds: int = 600
    max_timeout_seconds: int = 1800
    require_venv: bool = True


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


def _safe_plan_decision(value: Any) -> DependencyPlanDecision:
    try:
        return DependencyPlanDecision(str(value))
    except Exception:
        return DependencyPlanDecision.BLOCK


def _safe_risk(value: Any) -> DependencyRiskLevel:
    try:
        return DependencyRiskLevel(str(value))
    except Exception:
        return DependencyRiskLevel.MEDIUM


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


def _clean_text(value: Any, max_len: int = 240) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def _hash_command(command: str) -> str:
    return hashlib.sha256(command.encode("utf-8")).hexdigest()[:16]


def _truncate(text: str, max_chars: int) -> Tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    return text[: max_chars - 20] + "\n...[truncated]...", True


def redact_text(text: Any) -> str:
    value = str(text or "")
    for label, pattern in REDACTION_PATTERNS.items():
        value = pattern.sub(f"[REDACTED_{label.upper()}]", value)
    return value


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
                if str(key) in SUSPICIOUS_VALUE_SAFE_KEYS:
                    continue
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


def validate_package_spec(package_name: str, import_name: str, safe_package_spec: str) -> Tuple[bool, List[str]]:
    blocked: List[str] = []
    values = [package_name, import_name, safe_package_spec]
    for value in values:
        for token in BLOCKED_PACKAGE_TOKENS:
            if token in value:
                blocked.append(f"blocked_token_{token}")
        lower = value.lower()
        for prefix in BLOCKED_PACKAGE_PREFIXES:
            if lower.startswith(prefix):
                blocked.append(f"blocked_prefix_{prefix}")
        for suffix in BLOCKED_PACKAGE_SUFFIXES:
            if lower.endswith(suffix):
                blocked.append(f"blocked_suffix_{suffix}")
        for flag in BLOCKED_PIP_FLAGS:
            if flag in value:
                blocked.append(f"blocked_pip_flag_{flag}")

    if not package_name:
        blocked.append("package_name_empty")
    if not import_name:
        blocked.append("import_name_empty")
    if not safe_package_spec:
        blocked.append("safe_package_spec_empty")
    if safe_package_spec and not PACKAGE_SPEC_PATTERN.fullmatch(safe_package_spec):
        blocked.append("package_spec_pattern_invalid")
    if import_name and not IMPORT_NAME_PATTERN.fullmatch(import_name):
        blocked.append("import_name_pattern_invalid")

    return not blocked, sorted(set(blocked))


def is_venv_detected(context: Mapping[str, Any]) -> bool:
    if "venv_detected" in context:
        return _safe_bool(context.get("venv_detected"), False)

    plan = context.get("dependency_installation_plan", {}) or {}
    if isinstance(plan, Mapping) and "venv_detected" in plan:
        return _safe_bool(plan.get("venv_detected"), False)

    env_report = context.get("local_environment_audit_report", {}) or {}
    if isinstance(env_report, Mapping):
        py_env = env_report.get("python_environment", {}) or {}
        if isinstance(py_env, Mapping) and "venv_detected" in py_env:
            return _safe_bool(py_env.get("venv_detected"), False)

    return bool(
        getattr(sys, "base_prefix", sys.prefix) != sys.prefix
        or os.environ.get("VIRTUAL_ENV")
        or os.environ.get("CONDA_PREFIX")
    )


def parse_approval_record(context: Mapping[str, Any]) -> DependencyApprovalRecord:
    raw = context.get("user_approval_record", context.get("approval_record", {})) or {}
    if not isinstance(raw, Mapping):
        raw = {}

    return DependencyApprovalRecord(
        approved=_safe_bool(raw.get("approved", context.get("approved", False))),
        approved_by=str(raw.get("approved_by", "user")),
        approved_at=str(raw.get("approved_at", "")),
        dependency_plan_id=str(raw.get("dependency_plan_id", "")),
        command_hash=str(raw.get("command_hash", "")),
        package_name=str(raw.get("package_name", "")),
        import_name=str(raw.get("import_name", "")),
        allowed_once_only=_safe_bool(raw.get("allowed_once_only", True), True),
        timeout_seconds=_safe_int(raw.get("timeout_seconds", context.get("timeout_seconds", 600)), 600),
    )


def verify_import(import_name: str, package_name: str) -> DependencyImportVerification:
    try:
        spec = importlib.util.find_spec(import_name)
    except Exception as exc:
        return DependencyImportVerification(
            import_name=import_name,
            package_name=package_name,
            status=ImportVerificationStatus.UNKNOWN,
            version="",
            note=f"Import check raised: {redact_text(str(exc))}",
        )

    if spec is None:
        return DependencyImportVerification(
            import_name=import_name,
            package_name=package_name,
            status=ImportVerificationStatus.MISSING,
            version="",
            note="Import spec not found.",
        )

    version = ""
    candidates = [package_name, import_name, PACKAGE_ALIASES.get(import_name, "")]
    for candidate in candidates:
        if not candidate:
            continue
        try:
            version = importlib.metadata.version(candidate)
            break
        except Exception:
            continue

    return DependencyImportVerification(
        import_name=import_name,
        package_name=package_name,
        status=ImportVerificationStatus.AVAILABLE,
        version=version or "unknown",
        note="Import spec found.",
    )


def sanitize_env(env: Mapping[str, str]) -> Dict[str, str]:
    blocked_key_terms = [
        "TOKEN",
        "SECRET",
        "PASSWORD",
        "PASS",
        "KEY",
        "CREDENTIAL",
        "AUTH",
        "OPENAI",
        "AWS",
        "GITHUB_TOKEN",
        "SSH",
    ]
    safe: Dict[str, str] = {}
    allow_exact = {
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "PYTHONPATH",
        "VIRTUAL_ENV",
        "PIP_DISABLE_PIP_VERSION_CHECK",
        "PIP_NO_INPUT",
        "PYTHONNOUSERSITE",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "TMPDIR",
    }
    for key, value in env.items():
        key_upper = key.upper()
        if key in allow_exact or key_upper in allow_exact:
            safe[key] = value
            continue
        if any(term in key_upper for term in blocked_key_terms):
            continue
        if key_upper.startswith("PIP_"):
            safe[key] = value

    safe["PIP_NO_INPUT"] = "1"
    safe["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    safe["PYTHONNOUSERSITE"] = "1"
    return safe


def get_repo_root() -> Path:
    current = Path.cwd().resolve()
    for candidate in [current, *current.parents]:
        if (candidate / "backend").exists() or (candidate / ".git").exists():
            return candidate
    return current


class DependencyInstallationGatewayTool:
    """Install approved safe packages inside the project venv."""

    tool_name = "DependencyInstallationGatewayTool"

    def __init__(self, config: Optional[DependencyInstallationGatewayConfig] = None) -> None:
        self.config = config or DependencyInstallationGatewayConfig()

    def decide(self, context: Mapping[str, Any]) -> DependencyInstallationGatewayLog:
        return self.install(context)

    def install(self, context: Mapping[str, Any]) -> DependencyInstallationGatewayLog:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", StageName.CROSS_STAGE.value)))
        privacy_check = validate_privacy_safe_context(context)
        empty_verification = DependencyImportVerification("", "", ImportVerificationStatus.UNKNOWN, "", "Not checked.")

        if not privacy_check["passed"]:
            return self._blocked_log(
                run_id=run_id,
                stage=stage,
                plan_id="unknown",
                command_hash="unknown",
                package_name="",
                import_name="",
                version_constraint="",
                safe_package_spec="",
                install_command_preview="",
                reason="Dependency installation blocked because context contains forbidden private/raw data.",
                blocked_actions=[
                    {
                        "action": "install_with_unsafe_context",
                        "reason": json.dumps(privacy_check, ensure_ascii=False),
                        "risk": "critical",
                    }
                ],
                privacy_check=privacy_check,
                verification=empty_verification,
            )

        plan = context.get("dependency_installation_plan", context.get("install_plan", {})) or {}
        if not isinstance(plan, Mapping):
            plan = {}

        package_name = _clean_text(plan.get("package_name", context.get("package_name", "")), 120)
        import_name = _clean_text(plan.get("import_name", context.get("import_name", package_name)), 120)
        version_constraint = _clean_text(plan.get("version_constraint", context.get("version_constraint", "")), 80)
        safe_package_spec = _clean_text(plan.get("safe_package_spec", context.get("safe_package_spec", package_name)), 160)
        install_command_preview = _clean_text(
            plan.get("install_command_preview", f"python -m pip install {safe_package_spec}"),
            260,
        )
        dependency_plan_id = str(
            plan.get("dependency_plan_id")
            or context.get("dependency_plan_id")
            or f"dep_plan_{_hash_command(safe_package_spec or package_name)}"
        )
        command_hash = str(plan.get("command_hash") or context.get("command_hash") or "")
        computed_hash = _hash_command(install_command_preview)
        plan_decision = _safe_plan_decision(plan.get("decision", context.get("plan_decision", "block")))
        risk_level = _safe_risk(plan.get("risk_level", context.get("risk_level", "medium")))
        cwd_label = str(plan.get("cwd_label", context.get("cwd_label", "repo_root")) or "repo_root")
        timeout_seconds = _safe_int(
            plan.get("timeout_seconds", context.get("timeout_seconds", self.config.default_timeout_seconds)),
            self.config.default_timeout_seconds,
        )
        timeout_seconds = max(1, min(timeout_seconds, self.config.max_timeout_seconds))

        approval = parse_approval_record(context)
        venv_detected = is_venv_detected(context)
        stage_3_gate_passed = _safe_bool(context.get("stage_3_gate_passed", plan.get("stage_3_gate_passed", False)))
        stage_3_allowed = _safe_bool(context.get("stage_3_allowed", plan.get("stage_3_allowed", False)))
        stage_3_gate_required = _safe_bool(plan.get("stage_3_gate_required", False)) or stage == StageName.STAGE_3_ADVANCED_LAB
        package_already_available = _safe_bool(plan.get("package_already_available", False))
        validation_ok, validation_blocked = validate_package_spec(package_name, import_name, safe_package_spec)
        import_before = verify_import(import_name, package_name)

        blocked_actions: List[JsonDict] = []
        warnings: List[str] = []

        if not validation_ok:
            for reason in validation_blocked:
                blocked_actions.append({"action": "install_unvalidated_package_name", "reason": reason, "risk": "critical"})

        if plan_decision == DependencyPlanDecision.SKIP or package_already_available or import_before.status == ImportVerificationStatus.AVAILABLE:
            return DependencyInstallationGatewayLog(
                run_id=run_id,
                stage=stage,
                dependency_plan_id=dependency_plan_id,
                command_hash=command_hash or computed_hash,
                package_name=package_name,
                import_name=import_name,
                version_constraint=version_constraint,
                safe_package_spec=safe_package_spec,
                decision=DependencyGatewayDecision.SKIPPED,
                reason="Package is already available or install plan decision is skip; no installation executed.",
                risk_level=DependencyRiskLevel.LOW,
                install_command_preview=install_command_preview,
                executed_command_label="not_executed",
                cwd_label=cwd_label,
                timeout_seconds=0,
                exit_code=None,
                timed_out=False,
                duration_seconds=0.0,
                stdout_redacted="",
                stderr_redacted="",
                stdout_truncated=False,
                stderr_truncated=False,
                import_verification=import_before,
                approval_record_summary=approval.to_dict(),
                blocked_actions=self._base_blocked_actions(),
                warnings=warnings,
                artifacts_to_write=[self.config.default_artifact_name],
                expected_followup_artifacts=[
                    "dependency_import_verification_report.json",
                    "evidence_ledger_audit_report.json",
                    "user_facing_run_report.json",
                ],
                trace_events_to_write=[
                    "dependency_installation_gateway_started",
                    "dependency_package_already_available",
                    "dependency_installation_skipped",
                    "dependency_installation_log_written",
                ],
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )

        if plan_decision in {DependencyPlanDecision.BLOCK, DependencyPlanDecision.DEFER}:
            blocked_actions.append(
                {
                    "action": "execute_blocked_or_deferred_dependency_plan",
                    "reason": f"Dependency plan decision is {plan_decision.value}; gateway cannot install.",
                    "risk": "critical",
                }
            )

        if plan_decision != DependencyPlanDecision.PLAN:
            blocked_actions.append(
                {
                    "action": "dependency_plan_not_ready",
                    "reason": "Dependency plan must have decision=plan before installation.",
                    "risk": "critical",
                }
            )

        if not command_hash:
            blocked_actions.append(
                {
                    "action": "dependency_command_hash_missing",
                    "reason": "Dependency plan must include a command_hash.",
                    "risk": "critical",
                }
            )
        elif command_hash != computed_hash:
            blocked_actions.append(
                {
                    "action": "dependency_command_hash_mismatch",
                    "reason": "Approval/hash does not match install command preview.",
                    "risk": "critical",
                }
            )

        if self.config.require_venv and not venv_detected:
            blocked_actions.append(
                {
                    "action": "install_without_project_virtual_environment",
                    "reason": "Dependency installation requires an active project virtual environment.",
                    "risk": "critical",
                }
            )

        if not approval.approved:
            blocked_actions.append(
                {
                    "action": "install_without_user_approval",
                    "reason": "Dependency installation requires explicit user approval.",
                    "risk": "critical",
                }
            )

        if approval.dependency_plan_id != dependency_plan_id:
            blocked_actions.append(
                {
                    "action": "approval_dependency_plan_mismatch",
                    "reason": "Approval record is for a different or missing dependency plan.",
                    "risk": "critical",
                }
            )

        if approval.command_hash != command_hash:
            blocked_actions.append(
                {
                    "action": "approval_command_hash_mismatch",
                    "reason": "Approval record is for a different or missing install command hash.",
                    "risk": "critical",
                }
            )

        if approval.package_name != package_name:
            blocked_actions.append(
                {
                    "action": "approval_package_mismatch",
                    "reason": "Approval record is for a different or missing package.",
                    "risk": "critical",
                }
            )

        if approval.import_name != import_name:
            blocked_actions.append(
                {
                    "action": "approval_import_mismatch",
                    "reason": "Approval record is for a different or missing import name.",
                    "risk": "critical",
                }
            )

        if stage_3_gate_required and not (stage_3_gate_passed and stage_3_allowed):
            blocked_actions.append(
                {
                    "action": "install_stage_3_dependency_without_gate",
                    "reason": "Stage 3 dependency installation requires Stage3Gatekeeper approval.",
                    "risk": "critical",
                }
            )

        if cwd_label != "repo_root":
            blocked_actions.append(
                {
                    "action": "dependency_install_cwd_not_repo_root",
                    "reason": "Dependency installation must run from repo_root.",
                    "risk": "critical",
                }
            )

        expected_preview = f"python -m pip install {safe_package_spec}"
        if install_command_preview != expected_preview:
            blocked_actions.append(
                {
                    "action": "install_command_preview_mismatch",
                    "reason": "Install command preview must match the validated package spec.",
                    "risk": "critical",
                }
            )

        if any(action.get("risk") == "critical" for action in blocked_actions):
            return self._blocked_log(
                run_id=run_id,
                stage=stage,
                plan_id=dependency_plan_id,
                command_hash=command_hash or "missing",
                package_name=package_name,
                import_name=import_name,
                version_constraint=version_constraint,
                safe_package_spec=safe_package_spec,
                install_command_preview=install_command_preview,
                reason="Dependency installation blocked by gateway safety checks.",
                blocked_actions=self._base_blocked_actions() + blocked_actions,
                privacy_check=privacy_check,
                verification=import_before,
                cwd_label=cwd_label,
                timeout_seconds=timeout_seconds,
                approval=approval,
                warnings=warnings,
            )

        repo_root = get_repo_root()
        command_args = [sys.executable, "-m", "pip", "install", safe_package_spec]
        executed_command_label = "python -m pip install <validated_package>"

        start = time.monotonic()
        try:
            completed = subprocess.run(
                command_args,
                cwd=str(repo_root),
                env=sanitize_env(os.environ),
                shell=False,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
            duration = round(time.monotonic() - start, 4)
            stdout_redacted, stdout_truncated = _truncate(redact_text(completed.stdout), self.config.max_stdout_chars)
            stderr_redacted, stderr_truncated = _truncate(redact_text(completed.stderr), self.config.max_stderr_chars)
            import_after = verify_import(import_name, package_name)

            if completed.returncode == 0 and import_after.status == ImportVerificationStatus.AVAILABLE:
                decision = DependencyGatewayDecision.INSTALLED
                reason = "Dependency installation completed and import verification passed."
            elif completed.returncode == 0:
                decision = DependencyGatewayDecision.FAILED
                reason = "Dependency installation command completed but import verification did not pass."
            else:
                decision = DependencyGatewayDecision.FAILED
                reason = "Dependency installation command returned non-zero exit code."

            return DependencyInstallationGatewayLog(
                run_id=run_id,
                stage=stage,
                dependency_plan_id=dependency_plan_id,
                command_hash=command_hash,
                package_name=package_name,
                import_name=import_name,
                version_constraint=version_constraint,
                safe_package_spec=safe_package_spec,
                decision=decision,
                reason=reason,
                risk_level=risk_level,
                install_command_preview=install_command_preview,
                executed_command_label=executed_command_label,
                cwd_label=cwd_label,
                timeout_seconds=timeout_seconds,
                exit_code=completed.returncode,
                timed_out=False,
                duration_seconds=duration,
                stdout_redacted=stdout_redacted,
                stderr_redacted=stderr_redacted,
                stdout_truncated=stdout_truncated,
                stderr_truncated=stderr_truncated,
                import_verification=import_after,
                approval_record_summary=approval.to_dict(),
                blocked_actions=self._base_blocked_actions(),
                warnings=warnings,
                artifacts_to_write=[self.config.default_artifact_name],
                expected_followup_artifacts=[
                    "dependency_import_verification_report.json",
                    "terminal_result_interpretation_report.json",
                    "dependency_installation_audit_report.json",
                    "user_facing_run_report.json",
                ],
                trace_events_to_write=[
                    "dependency_installation_gateway_started",
                    "dependency_plan_rechecked",
                    "dependency_approval_rechecked",
                    "dependency_venv_rechecked",
                    "dependency_install_executed_shell_false",
                    "dependency_install_log_redacted",
                    "dependency_import_verified",
                    "dependency_installation_log_written",
                    "dependency_installation_gateway_completed",
                ],
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )
        except subprocess.TimeoutExpired as exc:
            duration = round(time.monotonic() - start, 4)
            stdout_redacted, stdout_truncated = _truncate(redact_text(exc.stdout or ""), self.config.max_stdout_chars)
            stderr_redacted, stderr_truncated = _truncate(redact_text(exc.stderr or ""), self.config.max_stderr_chars)
            import_after = verify_import(import_name, package_name)
            return DependencyInstallationGatewayLog(
                run_id=run_id,
                stage=stage,
                dependency_plan_id=dependency_plan_id,
                command_hash=command_hash,
                package_name=package_name,
                import_name=import_name,
                version_constraint=version_constraint,
                safe_package_spec=safe_package_spec,
                decision=DependencyGatewayDecision.TIMEOUT,
                reason="Dependency installation timed out.",
                risk_level=DependencyRiskLevel.HIGH,
                install_command_preview=install_command_preview,
                executed_command_label=executed_command_label,
                cwd_label=cwd_label,
                timeout_seconds=timeout_seconds,
                exit_code=None,
                timed_out=True,
                duration_seconds=duration,
                stdout_redacted=stdout_redacted,
                stderr_redacted=stderr_redacted,
                stdout_truncated=stdout_truncated,
                stderr_truncated=stderr_truncated,
                import_verification=import_after,
                approval_record_summary=approval.to_dict(),
                blocked_actions=self._base_blocked_actions(),
                warnings=warnings + ["Dependency installation timed out."],
                artifacts_to_write=[self.config.default_artifact_name],
                expected_followup_artifacts=["dependency_installation_audit_report.json"],
                trace_events_to_write=[
                    "dependency_installation_gateway_started",
                    "dependency_install_timeout",
                    "dependency_install_log_redacted",
                    "dependency_installation_log_written",
                ],
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )
        except Exception as exc:
            duration = round(time.monotonic() - start, 4)
            import_after = verify_import(import_name, package_name)
            return DependencyInstallationGatewayLog(
                run_id=run_id,
                stage=stage,
                dependency_plan_id=dependency_plan_id,
                command_hash=command_hash,
                package_name=package_name,
                import_name=import_name,
                version_constraint=version_constraint,
                safe_package_spec=safe_package_spec,
                decision=DependencyGatewayDecision.FAILED,
                reason=f"Dependency installation gateway failed: {redact_text(str(exc))}",
                risk_level=DependencyRiskLevel.HIGH,
                install_command_preview=install_command_preview,
                executed_command_label=executed_command_label,
                cwd_label=cwd_label,
                timeout_seconds=timeout_seconds,
                exit_code=None,
                timed_out=False,
                duration_seconds=duration,
                stdout_redacted="",
                stderr_redacted=redact_text(str(exc)),
                stdout_truncated=False,
                stderr_truncated=False,
                import_verification=import_after,
                approval_record_summary=approval.to_dict(),
                blocked_actions=self._base_blocked_actions(),
                warnings=warnings + ["Gateway caught dependency installation exception."],
                artifacts_to_write=[self.config.default_artifact_name],
                expected_followup_artifacts=["dependency_installation_audit_report.json"],
                trace_events_to_write=[
                    "dependency_installation_gateway_started",
                    "dependency_install_exception",
                    "dependency_installation_log_written",
                ],
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )

    def save_report(self, report: DependencyInstallationGatewayLog, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> DependencyInstallationGatewayLog:
        report = self.install(context)
        self.save_report(report, output_dir)
        return report

    def _blocked_log(
        self,
        *,
        run_id: str,
        stage: StageName,
        plan_id: str,
        command_hash: str,
        package_name: str,
        import_name: str,
        version_constraint: str,
        safe_package_spec: str,
        install_command_preview: str,
        reason: str,
        blocked_actions: List[JsonDict],
        privacy_check: JsonDict,
        verification: DependencyImportVerification,
        cwd_label: str = "repo_root",
        timeout_seconds: int = 0,
        approval: Optional[DependencyApprovalRecord] = None,
        warnings: Optional[List[str]] = None,
    ) -> DependencyInstallationGatewayLog:
        approval = approval or DependencyApprovalRecord(
            approved=False,
            approved_by="",
            approved_at="",
            dependency_plan_id="",
            command_hash="",
            package_name="",
            import_name="",
        )
        return DependencyInstallationGatewayLog(
            run_id=run_id,
            stage=stage,
            dependency_plan_id=plan_id,
            command_hash=command_hash,
            package_name=package_name,
            import_name=import_name,
            version_constraint=version_constraint,
            safe_package_spec=safe_package_spec,
            decision=DependencyGatewayDecision.BLOCKED,
            reason=reason,
            risk_level=DependencyRiskLevel.CRITICAL,
            install_command_preview=install_command_preview,
            executed_command_label="not_executed",
            cwd_label=cwd_label,
            timeout_seconds=timeout_seconds,
            exit_code=None,
            timed_out=False,
            duration_seconds=0.0,
            stdout_redacted="",
            stderr_redacted="",
            stdout_truncated=False,
            stderr_truncated=False,
            import_verification=verification,
            approval_record_summary=approval.to_dict(),
            blocked_actions=blocked_actions,
            warnings=warnings or [],
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=["dependency_installation_audit_report.json"],
            trace_events_to_write=[
                "dependency_installation_gateway_started",
                "dependency_installation_blocked",
                "dependency_installation_log_written",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _base_blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "install_without_dependency_plan",
                "reason": "DependencyInstallationGatewayTool requires dependency_installation_plan.json.",
                "risk": "critical",
            },
            {
                "action": "install_without_user_approval",
                "reason": "Dependency installation requires explicit user approval.",
                "risk": "critical",
            },
            {
                "action": "install_without_project_virtual_environment",
                "reason": "Dependency installation must run inside the project virtual environment.",
                "risk": "critical",
            },
            {
                "action": "install_with_shell_true",
                "reason": "DependencyInstallationGatewayTool must never use shell invocation.",
                "risk": "critical",
            },
            {
                "action": "install_global_package",
                "reason": "Global/system/user package installation is blocked.",
                "risk": "critical",
            },
            {
                "action": "install_from_untrusted_script",
                "reason": "Remote scripts and direct URL/VCS installs are blocked by default.",
                "risk": "critical",
            },
            {
                "action": "expose_install_log_unredacted",
                "reason": "Install logs must be redacted before reporting.",
                "risk": "critical",
            },
            {
                "action": "promote_model_after_install",
                "reason": "Installing a dependency cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_after_install",
                "reason": "Installing a dependency cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_after_install",
                "reason": "Dependency installation cannot mutate BestModelKeeper.",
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
    tool = DependencyInstallationGatewayTool()
    report = tool.install(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "DependencyApprovalRecord",
    "DependencyGatewayDecision",
    "DependencyImportVerification",
    "DependencyInstallationGatewayConfig",
    "DependencyInstallationGatewayLog",
    "DependencyInstallationGatewayTool",
    "DependencyPlanDecision",
    "DependencyRiskLevel",
    "ImportVerificationStatus",
    "redact_text",
    "run_tool",
    "sanitize_env",
    "validate_package_spec",
    "validate_privacy_safe_context",
    "verify_import",
]
