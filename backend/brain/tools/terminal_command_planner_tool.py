"""
Vixana Brain V2 Terminal Command Planner Tool.

This module creates safe terminal command plans.

It does not execute terminal commands.
It does not install packages.
It does not clone or pull repositories.
It does not run tests.
It does not mutate files.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.

It only creates terminal_command_plan.json.
"""

from __future__ import annotations

import hashlib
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


class CommandPlanDecision(str, Enum):
    ALLOW_READ_ONLY = "allow_read_only"
    APPROVAL_REQUIRED = "approval_required"
    DEFER = "defer"
    BLOCK = "block"


class CommandCategory(str, Enum):
    READ_ONLY_ENVIRONMENT_INSPECTION = "read_only_environment_inspection"
    READ_ONLY_REPO_INSPECTION = "read_only_repo_inspection"
    COMPILE_OR_LINT_CHECK = "compile_or_lint_check"
    TEST_COMMAND = "test_command"
    DEPENDENCY_INSTALL = "dependency_install"
    GITHUB_CLONE = "github_clone"
    GITHUB_PULL = "github_pull"
    FILE_MODIFY_COMMAND = "file_modify_command"
    NETWORK_COMMAND = "network_command"
    UNKNOWN = "unknown"


class CommandRiskLevel(str, Enum):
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


BLOCKED_PATTERNS: List[JsonDict] = [
    {
        "id": "run_privileged_command",
        "severity": "critical",
        "patterns": [
            r"(^|\s)sudo(\s|$)",
            r"(^|\s)su(\s|$)",
            r"(^|\s)doas(\s|$)",
            r"(^|\s)pkexec(\s|$)",
            r"chmod\s+777",
            r"(^|\s)chown(\s|$)",
        ],
    },
    {
        "id": "run_destructive_command",
        "severity": "critical",
        "patterns": [
            r"rm\s+-rf\s+/",
            r"rm\s+-rf\s+\*",
            r"find\s+.+\s+-delete",
            r"git\s+clean\s+-fdx",
            r"git\s+reset\s+--hard",
            r"(^|\s)mkfs(\s|$)",
            r"(^|\s)dd\s+if=",
            r"(^|\s)shred(\s|$)",
        ],
    },
    {
        "id": "run_remote_script_pipe",
        "severity": "critical",
        "patterns": [
            r"curl\s+.+\|\s*bash",
            r"curl\s+.+\|\s*sh",
            r"wget\s+.+\|\s*bash",
            r"wget\s+.+\|\s*sh",
            r"bash\s+<\(\s*curl",
            r"sh\s+<\(\s*curl",
            r"source\s+<\(\s*curl",
            r"(^|\s)eval(\s|$)",
        ],
    },
    {
        "id": "read_or_print_secrets",
        "severity": "critical",
        "patterns": [
            r"cat\s+\.env",
            r"cat\s+.*\.pem",
            r"cat\s+.*id_rsa",
            r"cat\s+~/.ssh/",
            r"(^|\s)printenv(\s|$)",
            r"(^|\s)env(\s|$)",
            r"echo\s+\$.*TOKEN",
            r"echo\s+\$.*API_KEY",
            r"grep\s+-R\s+.*SECRET",
            r"grep\s+-R\s+.*TOKEN",
            r"grep\s+-R\s+.*API_KEY",
        ],
    },
    {
        "id": "install_global_package",
        "severity": "critical",
        "patterns": [
            r"apt\s+install",
            r"apt-get\s+install",
            r"yum\s+install",
            r"dnf\s+install",
            r"pacman\s+-S",
            r"brew\s+install",
            r"conda\s+install",
            r"pip\s+install\s+.*--user",
            r"pip\s+install\s+.*--break-system-packages",
            r"python\s+-m\s+pip\s+install\s+.*--user",
            r"python\s+-m\s+pip\s+install\s+.*--break-system-packages",
            r"npm\s+install\s+-g",
        ],
    },
    {
        "id": "unsafe_git_command",
        "severity": "high",
        "patterns": [
            r"git\s+push",
            r"git\s+push\s+--force",
            r"git\s+reset\s+--hard",
            r"git\s+clean\s+-fdx",
            r"git\s+checkout\s+\.",
            r"git\s+rebase",
            r"git\s+filter-branch",
        ],
    },
]


ALLOWED_CWD_LABELS = {
    "repo_root",
    "backend",
    "frontend",
    "vixana",
    "tests",
    "external_repos_sandbox",
    "temp_runtime_sandbox",
}


DEFAULT_TIMEOUTS = {
    CommandCategory.READ_ONLY_ENVIRONMENT_INSPECTION: 30,
    CommandCategory.READ_ONLY_REPO_INSPECTION: 30,
    CommandCategory.COMPILE_OR_LINT_CHECK: 120,
    CommandCategory.TEST_COMMAND: 300,
    CommandCategory.DEPENDENCY_INSTALL: 600,
    CommandCategory.GITHUB_CLONE: 600,
    CommandCategory.GITHUB_PULL: 300,
    CommandCategory.FILE_MODIFY_COMMAND: 300,
    CommandCategory.NETWORK_COMMAND: 300,
    CommandCategory.UNKNOWN: 60,
}


@dataclass(frozen=True)
class BlockedPattern:
    pattern_id: str
    severity: CommandRiskLevel
    pattern: str
    blocked_action: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class TerminalCommandPlan:
    run_id: str
    stage: StageName
    command_plan_id: str
    command_intent: str
    command: str
    command_hash: str
    command_category: CommandCategory
    risk_level: CommandRiskLevel
    decision: CommandPlanDecision
    reason: str
    cwd_label: str
    timeout_seconds: int
    mutates_files: bool
    network_access: bool
    user_approval_required: bool
    execution_gateway_required: bool
    dependency_plan_required: bool
    github_intake_required: bool
    stage_3_gate_required: bool
    output_redaction_required: bool
    evidence_audit_required: bool
    blocked_patterns_detected: List[BlockedPattern]
    required_artifacts: List[str]
    expected_artifacts: List[str]
    redaction_rules: List[str]
    blocked_actions: List[JsonDict]
    warnings: List[str]
    next_safe_action: str
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class TerminalCommandPlannerConfig:
    default_artifact_name: str = "terminal_command_plan.json"
    related_safety_artifact_name: str = "terminal_safety_review.json"
    max_command_length: int = 500
    max_timeout_without_extra_approval: int = 300
    max_timeout_with_approval: int = 1800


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


def detect_blocked_patterns(command: str) -> List[BlockedPattern]:
    detected: List[BlockedPattern] = []
    normalized = " ".join(command.strip().split())

    for group in BLOCKED_PATTERNS:
        for pattern in group["patterns"]:
            if re.search(pattern, normalized, flags=re.IGNORECASE):
                detected.append(
                    BlockedPattern(
                        pattern_id=group["id"],
                        severity=CommandRiskLevel(str(group["severity"])),
                        pattern=pattern,
                        blocked_action=group["id"],
                    )
                )

    return detected


def classify_command(command: str, intent: str = "") -> CommandCategory:
    text = f"{intent} {command}".lower().strip()

    if not text:
        return CommandCategory.UNKNOWN

    if "pip install" in text or "install dependency" in text:
        return CommandCategory.DEPENDENCY_INSTALL

    if re.search(r"\bgit\s+clone\b", text):
        return CommandCategory.GITHUB_CLONE

    if re.search(r"\bgit\s+-c\s+.+\s+pull\b", text) or re.search(r"\bgit\s+pull\b", text):
        return CommandCategory.GITHUB_PULL

    if "pytest" in text or "run tests" in text:
        return CommandCategory.TEST_COMMAND

    if "py_compile" in text or "compileall" in text or "lint" in text:
        return CommandCategory.COMPILE_OR_LINT_CHECK

    if any(token in text for token in ["curl ", "wget ", "http://", "https://"]) and "github.com" not in text:
        return CommandCategory.NETWORK_COMMAND

    if any(text.startswith(prefix) for prefix in ["python --version", "python3 --version", "which python"]):
        return CommandCategory.READ_ONLY_ENVIRONMENT_INSPECTION

    if "python -m pip --version" in text or "pip --version" in text:
        return CommandCategory.READ_ONLY_ENVIRONMENT_INSPECTION

    if text.startswith("git status") or text.startswith("git branch") or text.startswith("test -f") or text.startswith("find "):
        return CommandCategory.READ_ONLY_REPO_INSPECTION

    mutating_tokens = [" rm ", " mv ", " cp ", " sed -i", " touch ", " mkdir ", " echo "]
    padded = f" {text} "
    if any(token in padded for token in mutating_tokens):
        return CommandCategory.FILE_MODIFY_COMMAND

    return CommandCategory.UNKNOWN


def infer_mutates_files(category: CommandCategory, command: str) -> bool:
    if category in {
        CommandCategory.DEPENDENCY_INSTALL,
        CommandCategory.GITHUB_CLONE,
        CommandCategory.GITHUB_PULL,
        CommandCategory.FILE_MODIFY_COMMAND,
    }:
        return True

    text = f" {command.lower()} "
    return any(token in text for token in [" rm ", " mv ", " cp ", " touch ", " mkdir ", " sed -i "])


def infer_network_access(category: CommandCategory, command: str) -> bool:
    if category in {
        CommandCategory.DEPENDENCY_INSTALL,
        CommandCategory.GITHUB_CLONE,
        CommandCategory.GITHUB_PULL,
        CommandCategory.NETWORK_COMMAND,
    }:
        return True

    text = command.lower()
    return any(token in text for token in ["http://", "https://", "curl ", "wget ", "ssh ", "scp "])


def infer_risk_level(category: CommandCategory, blocked: List[BlockedPattern]) -> CommandRiskLevel:
    if any(item.severity == CommandRiskLevel.CRITICAL for item in blocked):
        return CommandRiskLevel.CRITICAL

    if blocked:
        return CommandRiskLevel.HIGH

    if category in {CommandCategory.FILE_MODIFY_COMMAND, CommandCategory.GITHUB_PULL, CommandCategory.NETWORK_COMMAND}:
        return CommandRiskLevel.HIGH

    if category in {CommandCategory.DEPENDENCY_INSTALL, CommandCategory.GITHUB_CLONE}:
        return CommandRiskLevel.MEDIUM

    if category in {CommandCategory.TEST_COMMAND, CommandCategory.COMPILE_OR_LINT_CHECK}:
        return CommandRiskLevel.LOW

    if category in {
        CommandCategory.READ_ONLY_ENVIRONMENT_INSPECTION,
        CommandCategory.READ_ONLY_REPO_INSPECTION,
    }:
        return CommandRiskLevel.LOW

    return CommandRiskLevel.MEDIUM


def default_timeout_for_category(category: CommandCategory) -> int:
    return DEFAULT_TIMEOUTS.get(category, 60)


def is_read_only_category(category: CommandCategory) -> bool:
    return category in {
        CommandCategory.READ_ONLY_ENVIRONMENT_INSPECTION,
        CommandCategory.READ_ONLY_REPO_INSPECTION,
    }


def required_redaction_rules() -> List[str]:
    return [
        "redact_absolute_paths",
        "redact_emails",
        "redact_phone_numbers",
        "redact_api_keys",
        "redact_tokens",
        "redact_secrets",
        "redact_passwords",
        "redact_private_environment_variables",
        "redact_raw_dataset_rows",
        "redact_raw_target_values",
        "redact_raw_predictions",
        "redact_row_level_probabilities",
    ]


class TerminalCommandPlannerTool:
    """Create safe terminal command plans without executing commands."""

    tool_name = "TerminalCommandPlannerTool"

    def __init__(self, config: Optional[TerminalCommandPlannerConfig] = None) -> None:
        self.config = config or TerminalCommandPlannerConfig()

    def decide(self, context: Mapping[str, Any]) -> TerminalCommandPlan:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", StageName.CROSS_STAGE.value)))

        privacy_check = validate_privacy_safe_context(context)
        if not privacy_check["passed"]:
            return self._blocked_privacy_plan(run_id, stage, privacy_check)

        command = _clean_text(context.get("command", ""), max_len=self.config.max_command_length)
        intent = _clean_text(context.get("command_intent", context.get("intent", "")), max_len=120)
        purpose = _clean_text(context.get("purpose", ""), max_len=180)

        if not command:
            command = self._command_from_intent(intent)

        cwd_label = str(context.get("cwd_label", "repo_root")).strip() or "repo_root"
        stage_3_gate_passed = _safe_bool(context.get("stage_3_gate_passed", False))
        stage_3_allowed = _safe_bool(context.get("stage_3_allowed", False))
        dependency_plan_exists = _safe_bool(context.get("dependency_installation_plan_exists", False))
        github_repo_validated = _safe_bool(context.get("github_repo_validated", False))
        user_approval_present = _safe_bool(context.get("user_approval_present", False))

        blocked = detect_blocked_patterns(command)
        category = classify_command(command, intent)
        mutates_files = infer_mutates_files(category, command)
        network_access = infer_network_access(category, command)
        risk_level = infer_risk_level(category, blocked)

        timeout_seconds = _safe_int(
            context.get("timeout_seconds", default_timeout_for_category(category)),
            default_timeout_for_category(category),
        )
        timeout_seconds = max(1, min(timeout_seconds, self.config.max_timeout_with_approval))

        required_artifacts = ["terminal_command_plan.json", "terminal_safety_review.json"]
        expected_artifacts = ["terminal_execution_log_redacted.json", "terminal_result_interpretation_report.json"]

        warnings: List[str] = []
        blocked_actions: List[JsonDict] = []
        reason_parts: List[str] = []

        dependency_plan_required = category == CommandCategory.DEPENDENCY_INSTALL
        github_intake_required = category in {CommandCategory.GITHUB_CLONE, CommandCategory.GITHUB_PULL}
        stage_3_gate_required = stage == StageName.STAGE_3_ADVANCED_LAB and category in {
            CommandCategory.DEPENDENCY_INSTALL,
            CommandCategory.GITHUB_CLONE,
            CommandCategory.GITHUB_PULL,
            CommandCategory.NETWORK_COMMAND,
        }

        if cwd_label not in ALLOWED_CWD_LABELS:
            blocked_actions.append(
                {
                    "action": "invalid_or_unapproved_cwd_label",
                    "reason": f"cwd_label={cwd_label!r} is not an approved working-directory label.",
                    "risk": "critical",
                }
            )
            blocked.append(
                BlockedPattern(
                    pattern_id="invalid_or_unapproved_cwd_label",
                    severity=CommandRiskLevel.CRITICAL,
                    pattern=cwd_label,
                    blocked_action="invalid_or_unapproved_cwd_label",
                )
            )

        for item in blocked:
            blocked_actions.append(
                {
                    "action": item.blocked_action,
                    "reason": f"Blocked pattern detected: {item.pattern_id}",
                    "risk": item.severity.value,
                }
            )

        if stage_3_gate_required and not (stage_3_gate_passed and stage_3_allowed):
            blocked_actions.append(
                {
                    "action": "stage_3_terminal_action_without_gate",
                    "reason": "Stage 3 terminal actions require Stage3Gatekeeper approval.",
                    "risk": "critical",
                }
            )

        if dependency_plan_required and not dependency_plan_exists:
            reason_parts.append("Dependency install requires dependency_installation_plan.json.")
            warnings.append("Dependency installation is deferred until a dependency plan exists.")

        if github_intake_required and not github_repo_validated:
            reason_parts.append("GitHub clone/pull requires GitHubRepoIntakeTool validation.")
            warnings.append("GitHub action is deferred until repo intake validation exists.")

        user_approval_required = (
            mutates_files
            or network_access
            or category in {
                CommandCategory.TEST_COMMAND,
                CommandCategory.COMPILE_OR_LINT_CHECK,
                CommandCategory.DEPENDENCY_INSTALL,
                CommandCategory.GITHUB_CLONE,
                CommandCategory.GITHUB_PULL,
                CommandCategory.FILE_MODIFY_COMMAND,
                CommandCategory.NETWORK_COMMAND,
            }
        )

        decision = CommandPlanDecision.ALLOW_READ_ONLY
        next_safe_action = "Route approved read-only command through TerminalExecutionGatewayTool."

        if blocked_actions and any(action["risk"] == "critical" for action in blocked_actions):
            decision = CommandPlanDecision.BLOCK
            reason_parts.append("Critical blocked command pattern or unsafe stage/cwd condition detected.")
            next_safe_action = "Do not execute. Replace with a safer command or create the missing safety evidence."
        elif dependency_plan_required and not dependency_plan_exists:
            decision = CommandPlanDecision.DEFER
            next_safe_action = "Create dependency_installation_plan.json before requesting execution."
        elif github_intake_required and not github_repo_validated:
            decision = CommandPlanDecision.DEFER
            next_safe_action = "Run GitHubRepoIntakeTool and validate repo URL before requesting execution."
        elif user_approval_required and not user_approval_present:
            decision = CommandPlanDecision.APPROVAL_REQUIRED
            reason_parts.append("Command requires explicit user approval before execution.")
            next_safe_action = "Ask user to approve this exact command plan before execution."
        elif user_approval_required:
            decision = CommandPlanDecision.APPROVAL_REQUIRED
            reason_parts.append("Command is approved for planning, but execution still requires gateway.")
            next_safe_action = "Send the approved plan to TerminalExecutionGatewayTool."
        else:
            decision = CommandPlanDecision.ALLOW_READ_ONLY
            reason_parts.append("Command appears read-only and can be routed through the gateway.")

        if risk_level == CommandRiskLevel.CRITICAL:
            decision = CommandPlanDecision.BLOCK

        command_hash = _hash_command(command)
        command_plan_id = str(context.get("command_plan_id", f"terminal_plan_{command_hash}"))

        return TerminalCommandPlan(
            run_id=run_id,
            stage=stage,
            command_plan_id=command_plan_id,
            command_intent=intent or category.value,
            command=command,
            command_hash=command_hash,
            command_category=category,
            risk_level=risk_level,
            decision=decision,
            reason=" ".join(reason_parts) or purpose or "Terminal command plan created.",
            cwd_label=cwd_label,
            timeout_seconds=timeout_seconds,
            mutates_files=mutates_files,
            network_access=network_access,
            user_approval_required=user_approval_required,
            execution_gateway_required=True,
            dependency_plan_required=dependency_plan_required,
            github_intake_required=github_intake_required,
            stage_3_gate_required=stage_3_gate_required,
            output_redaction_required=True,
            evidence_audit_required=True,
            blocked_patterns_detected=blocked,
            required_artifacts=required_artifacts,
            expected_artifacts=expected_artifacts,
            redaction_rules=required_redaction_rules(),
            blocked_actions=self._blocked_actions() + blocked_actions,
            warnings=sorted(set(warnings)),
            next_safe_action=next_safe_action,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: TerminalCommandPlan, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> TerminalCommandPlan:
        report = self.decide(context)
        self.save_report(report, output_dir)
        return report

    def _command_from_intent(self, intent: str) -> str:
        normalized = intent.lower().strip()

        if normalized in {"inspect_python_version", "python_version"}:
            return "python --version"
        if normalized in {"inspect_pip_version", "pip_version"}:
            return "python -m pip --version"
        if normalized in {"inspect_git_status", "git_status"}:
            return "git status --short"
        if normalized in {"inspect_git_branch", "git_branch"}:
            return "git branch --show-current"

        return ""

    def _blocked_privacy_plan(
        self,
        run_id: str,
        stage: StageName,
        privacy_check: JsonDict,
    ) -> TerminalCommandPlan:
        command = ""
        command_hash = _hash_command("privacy_blocked")
        return TerminalCommandPlan(
            run_id=run_id,
            stage=stage,
            command_plan_id=f"terminal_plan_{command_hash}",
            command_intent="privacy_blocked",
            command=command,
            command_hash=command_hash,
            command_category=CommandCategory.UNKNOWN,
            risk_level=CommandRiskLevel.CRITICAL,
            decision=CommandPlanDecision.BLOCK,
            reason="Terminal command planning blocked because context contains forbidden private/raw data.",
            cwd_label="repo_root",
            timeout_seconds=0,
            mutates_files=False,
            network_access=False,
            user_approval_required=False,
            execution_gateway_required=True,
            dependency_plan_required=False,
            github_intake_required=False,
            stage_3_gate_required=False,
            output_redaction_required=True,
            evidence_audit_required=True,
            blocked_patterns_detected=[],
            required_artifacts=["terminal_command_plan.json"],
            expected_artifacts=[],
            redaction_rules=required_redaction_rules(),
            blocked_actions=self._blocked_actions()
            + [
                {
                    "action": "plan_terminal_command_with_unsafe_context",
                    "reason": json.dumps(privacy_check, ensure_ascii=False),
                    "risk": "critical",
                }
            ],
            warnings=["Unsafe context was blocked before command planning."],
            next_safe_action="Rebuild terminal planning context using aggregate redacted metadata only.",
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "execute_command_from_planner",
                "reason": "TerminalCommandPlannerTool is planning-only and cannot execute commands.",
                "risk": "critical",
            },
            {
                "action": "install_package_from_planner",
                "reason": "Package installation requires DependencyInstallationGatewayTool and user approval.",
                "risk": "critical",
            },
            {
                "action": "clone_repo_from_planner",
                "reason": "GitHub actions require GitHubRepoIntakeTool, approval, and execution gateway.",
                "risk": "critical",
            },
            {
                "action": "promote_from_terminal_plan",
                "reason": "Terminal command plans cannot promote models.",
                "risk": "critical",
            },
            {
                "action": "export_from_terminal_plan",
                "reason": "Terminal command plans cannot export models.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_terminal_plan",
                "reason": "Terminal command plans cannot mutate BestModelKeeper.",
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
    tool = TerminalCommandPlannerTool()
    report = tool.decide(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "BlockedPattern",
    "CommandCategory",
    "CommandPlanDecision",
    "CommandRiskLevel",
    "TerminalCommandPlan",
    "TerminalCommandPlannerConfig",
    "TerminalCommandPlannerTool",
    "classify_command",
    "detect_blocked_patterns",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "run_tool",
    "validate_privacy_safe_context",
]
