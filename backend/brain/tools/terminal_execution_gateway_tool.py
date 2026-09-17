"""
Vixana Brain V2 Terminal Execution Gateway Tool.

This module is the controlled gateway for local terminal execution.

It executes only approved safe command plans.
It does not invent commands.
It does not execute blocked or deferred plans.
It does not use shell invocation.
It does not expose unredacted logs.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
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


class ExecutionDecision(str, Enum):
    EXECUTED = "executed"
    BLOCKED = "blocked"
    DEFERRED = "deferred"
    FAILED = "failed"
    TIMEOUT = "timeout"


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


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class PlanDecision(str, Enum):
    ALLOW_READ_ONLY = "allow_read_only"
    APPROVAL_REQUIRED = "approval_required"
    DEFER = "defer"
    BLOCK = "block"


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


REDACTION_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)"),
    "absolute_path": re.compile(r"(/home/[^\s:]+|/mnt/[^\s:]+|/Users/[^\s:]+|C:\\[^\s:]+|D:\\[^\s:]+)"),
    "secret_like": re.compile(
        r"(?i)(sk-[A-Za-z0-9_-]+|api[_-]?key\s*[:=]\s*[^\s]+|token\s*[:=]\s*[^\s]+|"
        r"secret\s*[:=]\s*[^\s]+|password\s*[:=]\s*[^\s]+)"
    ),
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
            r"(^|\s)rm(\s|$)",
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
        "severity": "critical",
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


SHELL_METACHARACTER_PATTERNS = [
    r"\|",
    r"&&",
    r"\|\|",
    r";",
    r"`",
    r"\$\(",
    r">\s*",
    r"<\s*",
]


ALLOWED_EXECUTABLES = {
    "python",
    "python3",
    "git",
    "test",
    "find",
    "ls",
}


ALLOWED_CWD_LABELS = {
    "repo_root",
    "backend",
    "frontend",
    "vixana",
    "tests",
    "external_repos_sandbox",
    "temp_runtime_sandbox",
}


MUTATING_OR_APPROVAL_CATEGORIES = {
    CommandCategory.COMPILE_OR_LINT_CHECK,
    CommandCategory.TEST_COMMAND,
    CommandCategory.DEPENDENCY_INSTALL,
    CommandCategory.GITHUB_CLONE,
    CommandCategory.GITHUB_PULL,
    CommandCategory.FILE_MODIFY_COMMAND,
    CommandCategory.NETWORK_COMMAND,
}


@dataclass(frozen=True)
class TerminalApprovalRecord:
    approved: bool
    approved_by: str
    approved_at: str
    command_plan_id: str
    command_hash: str
    allowed_once_only: bool = True
    timeout_seconds: int = 60

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class TerminalExecutionLog:
    run_id: str
    stage: StageName
    command_plan_id: str
    command_hash: str
    command_redacted: str
    command_category: CommandCategory
    risk_level: RiskLevel
    decision: ExecutionDecision
    reason: str
    cwd_label: str
    timeout_seconds: int
    exit_code: Optional[int]
    timed_out: bool
    duration_seconds: float
    stdout_redacted: str
    stderr_redacted: str
    stdout_truncated: bool
    stderr_truncated: bool
    blocked_actions: List[JsonDict]
    warnings: List[str]
    expected_artifacts: List[str]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    approval_record_summary: JsonDict
    privacy_check: JsonDict
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class TerminalExecutionGatewayConfig:
    default_artifact_name: str = "terminal_execution_log_redacted.json"
    max_stdout_chars: int = 6000
    max_stderr_chars: int = 6000
    default_timeout_seconds: int = 60
    max_timeout_seconds: int = 1800


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


def _safe_category(value: Any) -> CommandCategory:
    try:
        return CommandCategory(str(value))
    except Exception:
        return CommandCategory.UNKNOWN


def _safe_risk(value: Any) -> RiskLevel:
    try:
        return RiskLevel(str(value))
    except Exception:
        return RiskLevel.MEDIUM


def _safe_plan_decision(value: Any) -> PlanDecision:
    try:
        return PlanDecision(str(value))
    except Exception:
        return PlanDecision.BLOCK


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


def _clean_text(value: Any, max_len: int = 500) -> str:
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


def detect_blocked_patterns(command: str) -> List[JsonDict]:
    detected: List[JsonDict] = []
    normalized = " ".join(command.strip().split())

    for group in BLOCKED_PATTERNS:
        for pattern in group["patterns"]:
            if re.search(pattern, normalized, flags=re.IGNORECASE):
                detected.append(
                    {
                        "action": group["id"],
                        "reason": f"Blocked command pattern detected: {pattern}",
                        "risk": group["severity"],
                    }
                )

    for pattern in SHELL_METACHARACTER_PATTERNS:
        if re.search(pattern, normalized):
            detected.append(
                {
                    "action": "shell_metacharacter_blocked",
                    "reason": f"Shell metacharacter or redirection detected: {pattern}",
                    "risk": "critical",
                }
            )

    return detected


def parse_approval_record(context: Mapping[str, Any]) -> TerminalApprovalRecord:
    raw = context.get("user_approval_record", context.get("approval_record", {})) or {}
    if not isinstance(raw, Mapping):
        raw = {}

    return TerminalApprovalRecord(
        approved=_safe_bool(raw.get("approved", context.get("approved", False))),
        approved_by=str(raw.get("approved_by", "user")),
        approved_at=str(raw.get("approved_at", "")),
        command_plan_id=str(raw.get("command_plan_id", "")),
        command_hash=str(raw.get("command_hash", "")),
        allowed_once_only=_safe_bool(raw.get("allowed_once_only", True), True),
        timeout_seconds=_safe_int(raw.get("timeout_seconds", context.get("timeout_seconds", 60)), 60),
    )


def get_repo_root() -> Path:
    current = Path.cwd().resolve()
    for candidate in [current, *current.parents]:
        if (candidate / "backend").exists() or (candidate / ".git").exists():
            return candidate
    return current


def resolve_cwd(cwd_label: str, repo_root: Optional[Path] = None) -> Path:
    root = repo_root or get_repo_root()
    mapping = {
        "repo_root": root,
        "backend": root / "backend",
        "frontend": root / "frontend",
        "vixana": root / "vixana",
        "tests": root / "tests",
        "external_repos_sandbox": root / "external_repos",
        "temp_runtime_sandbox": root / ".vixana_runtime",
    }

    if cwd_label not in mapping:
        raise ValueError(f"Unsupported cwd_label: {cwd_label}")

    path = mapping[cwd_label].resolve()
    allowed_roots = [
        root.resolve(),
        (root / "external_repos").resolve(),
        (root / ".vixana_runtime").resolve(),
    ]

    if not any(path == allowed or allowed in path.parents for allowed in allowed_roots):
        raise ValueError(f"Resolved cwd escapes allowed roots: {cwd_label}")

    path.mkdir(parents=True, exist_ok=True)
    return path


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

    safe: Dict[str, str] = {}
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


def parse_command_args(command: str) -> List[str]:
    return shlex.split(command)


def executable_name(args: List[str]) -> str:
    if not args:
        return ""
    return Path(args[0]).name


def is_dependency_install_command(args: List[str]) -> bool:
    return len(args) >= 4 and args[0] in {"python", "python3"} and args[1:4] == ["-m", "pip", "install"]


def is_github_url(value: str) -> bool:
    return bool(re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?", value))


def validate_command_args(args: List[str], category: CommandCategory) -> List[JsonDict]:
    blocked: List[JsonDict] = []

    if not args:
        return [{"action": "empty_command", "reason": "Command is empty.", "risk": "critical"}]

    exe = executable_name(args)
    if exe not in ALLOWED_EXECUTABLES:
        blocked.append(
            {"action": "executable_not_allowed", "reason": f"Executable is not in allowlist: {exe}", "risk": "critical"}
        )

    if category == CommandCategory.DEPENDENCY_INSTALL:
        if not is_dependency_install_command(args):
            blocked.append(
                {
                    "action": "invalid_dependency_install_command",
                    "reason": "Dependency installs must use: python -m pip install <package>",
                    "risk": "critical",
                }
            )
        for arg in args:
            if arg in {"--user", "--break-system-packages"}:
                blocked.append({"action": "install_global_package", "reason": f"Forbidden pip argument: {arg}", "risk": "critical"})
            if arg.startswith("git+") or arg.startswith("http://") or arg.startswith("https://"):
                blocked.append(
                    {
                        "action": "unapproved_direct_url_install",
                        "reason": "Direct URL/VCS package installs are blocked by default.",
                        "risk": "critical",
                    }
                )

    if category == CommandCategory.GITHUB_CLONE:
        if len(args) < 3 or args[0] != "git" or args[1] != "clone":
            blocked.append(
                {
                    "action": "invalid_github_clone_command",
                    "reason": "GitHub clone must start with: git clone <repo_url>",
                    "risk": "critical",
                }
            )
        elif not is_github_url(args[2]):
            blocked.append(
                {
                    "action": "invalid_github_repo_url",
                    "reason": "Only https://github.com/owner/repo URLs are allowed.",
                    "risk": "critical",
                }
            )

    if category == CommandCategory.GITHUB_PULL and "pull" not in args:
        blocked.append(
            {
                "action": "invalid_github_pull_command",
                "reason": "GitHub pull command must contain git pull.",
                "risk": "critical",
            }
        )

    return blocked


class TerminalExecutionGatewayTool:
    """Execute approved safe terminal command plans with redacted logs."""

    tool_name = "TerminalExecutionGatewayTool"

    def __init__(self, config: Optional[TerminalExecutionGatewayConfig] = None) -> None:
        self.config = config or TerminalExecutionGatewayConfig()

    def decide(self, context: Mapping[str, Any]) -> TerminalExecutionLog:
        return self.execute(context)

    def execute(self, context: Mapping[str, Any]) -> TerminalExecutionLog:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", StageName.CROSS_STAGE.value)))

        privacy_check = validate_privacy_safe_context(context)
        if not privacy_check["passed"]:
            return self._blocked_log(
                run_id=run_id,
                stage=stage,
                command_plan_id="unknown",
                command_hash="unknown",
                command="",
                category=CommandCategory.UNKNOWN,
                risk_level=RiskLevel.CRITICAL,
                reason="Terminal execution blocked because context contains forbidden private/raw data.",
                blocked_actions=[
                    {
                        "action": "execute_with_unsafe_context",
                        "reason": json.dumps(privacy_check, ensure_ascii=False),
                        "risk": "critical",
                    }
                ],
                privacy_check=privacy_check,
            )

        plan = context.get("terminal_command_plan", context.get("command_plan", {})) or {}
        if not isinstance(plan, Mapping):
            plan = {}

        command = _clean_text(plan.get("command", context.get("command", "")), max_len=700)
        command_plan_id = str(plan.get("command_plan_id", context.get("command_plan_id", "")) or "unknown_plan")
        command_hash = str(plan.get("command_hash", context.get("command_hash", "")) or "")
        computed_hash = _hash_command(command)
        category = _safe_category(plan.get("command_category", context.get("command_category", "unknown")))
        risk_level = _safe_risk(plan.get("risk_level", context.get("risk_level", "medium")))
        plan_decision = _safe_plan_decision(plan.get("decision", context.get("plan_decision", "block")))
        cwd_label = str(plan.get("cwd_label", context.get("cwd_label", "repo_root")) or "repo_root")
        timeout_seconds = _safe_int(
            plan.get("timeout_seconds", context.get("timeout_seconds", self.config.default_timeout_seconds)),
            self.config.default_timeout_seconds,
        )
        timeout_seconds = max(1, min(timeout_seconds, self.config.max_timeout_seconds))

        approval = parse_approval_record(context)
        stage_3_gate_passed = _safe_bool(context.get("stage_3_gate_passed", plan.get("stage_3_gate_passed", False)))
        stage_3_allowed = _safe_bool(context.get("stage_3_allowed", plan.get("stage_3_allowed", False)))
        dependency_plan_exists = _safe_bool(
            context.get("dependency_installation_plan_exists", plan.get("dependency_installation_plan_exists", False))
        )
        github_repo_validated = _safe_bool(context.get("github_repo_validated", plan.get("github_repo_validated", False)))

        blocked_actions: List[JsonDict] = []
        warnings: List[str] = []

        if not command:
            blocked_actions.append({"action": "empty_command", "reason": "No command was provided.", "risk": "critical"})

        if not command_hash:
            blocked_actions.append(
                {"action": "missing_command_hash", "reason": "Approved command plan must include command_hash.", "risk": "critical"}
            )
        elif computed_hash != command_hash:
            blocked_actions.append(
                {
                    "action": "command_hash_mismatch",
                    "reason": "Command hash does not match the approved command plan.",
                    "risk": "critical",
                }
            )

        if plan_decision in {PlanDecision.BLOCK, PlanDecision.DEFER}:
            blocked_actions.append(
                {
                    "action": "execute_blocked_or_deferred_plan",
                    "reason": f"Plan decision is {plan_decision.value}; gateway cannot execute it.",
                    "risk": "critical",
                }
            )

        if plan_decision == PlanDecision.ALLOW_READ_ONLY and category not in {
            CommandCategory.READ_ONLY_ENVIRONMENT_INSPECTION,
            CommandCategory.READ_ONLY_REPO_INSPECTION,
        }:
            blocked_actions.append(
                {
                    "action": "non_read_only_command_without_approval_plan",
                    "reason": "Only read-only categories may execute with allow_read_only.",
                    "risk": "critical",
                }
            )

        blocked_actions.extend(detect_blocked_patterns(command))

        try:
            args = parse_command_args(command)
        except ValueError as exc:
            args = []
            blocked_actions.append({"action": "command_parse_error", "reason": str(exc), "risk": "critical"})

        blocked_actions.extend(validate_command_args(args, category))

        if cwd_label not in ALLOWED_CWD_LABELS:
            blocked_actions.append(
                {"action": "invalid_cwd_label", "reason": f"cwd_label={cwd_label!r} is not allowed.", "risk": "critical"}
            )

        try:
            cwd = resolve_cwd(cwd_label)
        except Exception as exc:
            cwd = get_repo_root()
            blocked_actions.append({"action": "cwd_resolution_failed", "reason": str(exc), "risk": "critical"})

        requires_approval = (
            category in MUTATING_OR_APPROVAL_CATEGORIES
            or _safe_bool(plan.get("mutates_files", False))
            or _safe_bool(plan.get("network_access", False))
            or _safe_bool(plan.get("user_approval_required", False))
        )

        if requires_approval:
            if not approval.approved:
                blocked_actions.append(
                    {"action": "missing_user_approval", "reason": "This command requires explicit user approval.", "risk": "critical"}
                )
            if approval.command_hash != command_hash:
                blocked_actions.append(
                    {"action": "approval_command_hash_mismatch", "reason": "Approval was for a different command hash.", "risk": "critical"}
                )
            if approval.command_plan_id != command_plan_id:
                blocked_actions.append(
                    {
                        "action": "approval_command_plan_mismatch",
                        "reason": "Approval was for a different command plan id.",
                        "risk": "critical",
                    }
                )

        if category == CommandCategory.DEPENDENCY_INSTALL and not dependency_plan_exists:
            blocked_actions.append(
                {
                    "action": "dependency_install_without_plan",
                    "reason": "Dependency installation requires dependency_installation_plan.json.",
                    "risk": "critical",
                }
            )

        if category in {CommandCategory.GITHUB_CLONE, CommandCategory.GITHUB_PULL} and not github_repo_validated:
            blocked_actions.append(
                {
                    "action": "github_action_without_repo_validation",
                    "reason": "GitHub clone/pull requires GitHubRepoIntakeTool validation.",
                    "risk": "critical",
                }
            )

        if stage == StageName.STAGE_3_ADVANCED_LAB and category in {
            CommandCategory.DEPENDENCY_INSTALL,
            CommandCategory.GITHUB_CLONE,
            CommandCategory.GITHUB_PULL,
            CommandCategory.NETWORK_COMMAND,
        }:
            if not (stage_3_gate_passed and stage_3_allowed):
                blocked_actions.append(
                    {
                        "action": "stage_3_terminal_action_without_gate",
                        "reason": "Stage 3 terminal action requires Stage3Gatekeeper approval.",
                        "risk": "critical",
                    }
                )

        if any(item.get("risk") == "critical" for item in blocked_actions):
            return self._blocked_log(
                run_id=run_id,
                stage=stage,
                command_plan_id=command_plan_id,
                command_hash=command_hash or "missing",
                command=command,
                category=category,
                risk_level=RiskLevel.CRITICAL,
                reason="Terminal execution blocked by gateway safety checks.",
                blocked_actions=self._base_blocked_actions() + blocked_actions,
                privacy_check=privacy_check,
                cwd_label=cwd_label,
                timeout_seconds=timeout_seconds,
                approval=approval,
                warnings=warnings,
            )

        start = time.monotonic()
        try:
            completed = subprocess.run(
                args,
                cwd=str(cwd),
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
            decision = ExecutionDecision.EXECUTED if completed.returncode == 0 else ExecutionDecision.FAILED
            reason = "Command executed through gateway." if completed.returncode == 0 else "Command executed but returned non-zero exit code."

            return TerminalExecutionLog(
                run_id=run_id,
                stage=stage,
                command_plan_id=command_plan_id,
                command_hash=command_hash,
                command_redacted=redact_text(command),
                command_category=category,
                risk_level=risk_level,
                decision=decision,
                reason=reason,
                cwd_label=cwd_label,
                timeout_seconds=timeout_seconds,
                exit_code=completed.returncode,
                timed_out=False,
                duration_seconds=duration,
                stdout_redacted=stdout_redacted,
                stderr_redacted=stderr_redacted,
                stdout_truncated=stdout_truncated,
                stderr_truncated=stderr_truncated,
                blocked_actions=self._base_blocked_actions(),
                warnings=warnings,
                expected_artifacts=[
                    "terminal_execution_log_redacted.json",
                    "terminal_result_interpretation_report.json",
                    "terminal_action_audit.json",
                ],
                artifacts_to_write=[self.config.default_artifact_name],
                trace_events_to_write=[
                    "terminal_execution_gateway_started",
                    "terminal_plan_rechecked",
                    "terminal_command_safety_rechecked",
                    "terminal_approval_rechecked",
                    "terminal_command_executed_shell_false",
                    "terminal_output_redacted",
                    "terminal_execution_log_written",
                    "terminal_execution_gateway_completed",
                ],
                approval_record_summary=approval.to_dict(),
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )
        except subprocess.TimeoutExpired as exc:
            duration = round(time.monotonic() - start, 4)
            stdout_redacted, stdout_truncated = _truncate(redact_text(exc.stdout or ""), self.config.max_stdout_chars)
            stderr_redacted, stderr_truncated = _truncate(redact_text(exc.stderr or ""), self.config.max_stderr_chars)
            return TerminalExecutionLog(
                run_id=run_id,
                stage=stage,
                command_plan_id=command_plan_id,
                command_hash=command_hash,
                command_redacted=redact_text(command),
                command_category=category,
                risk_level=risk_level,
                decision=ExecutionDecision.TIMEOUT,
                reason="Command timed out.",
                cwd_label=cwd_label,
                timeout_seconds=timeout_seconds,
                exit_code=None,
                timed_out=True,
                duration_seconds=duration,
                stdout_redacted=stdout_redacted,
                stderr_redacted=stderr_redacted,
                stdout_truncated=stdout_truncated,
                stderr_truncated=stderr_truncated,
                blocked_actions=self._base_blocked_actions(),
                warnings=warnings + ["Command timed out and was stopped."],
                expected_artifacts=["terminal_execution_log_redacted.json"],
                artifacts_to_write=[self.config.default_artifact_name],
                trace_events_to_write=[
                    "terminal_execution_gateway_started",
                    "terminal_command_timeout",
                    "terminal_output_redacted",
                    "terminal_execution_log_written",
                ],
                approval_record_summary=approval.to_dict(),
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )
        except Exception as exc:
            duration = round(time.monotonic() - start, 4)
            return TerminalExecutionLog(
                run_id=run_id,
                stage=stage,
                command_plan_id=command_plan_id,
                command_hash=command_hash,
                command_redacted=redact_text(command),
                command_category=category,
                risk_level=RiskLevel.HIGH,
                decision=ExecutionDecision.FAILED,
                reason=f"Gateway failed before or during execution: {redact_text(str(exc))}",
                cwd_label=cwd_label,
                timeout_seconds=timeout_seconds,
                exit_code=None,
                timed_out=False,
                duration_seconds=duration,
                stdout_redacted="",
                stderr_redacted=redact_text(str(exc)),
                stdout_truncated=False,
                stderr_truncated=False,
                blocked_actions=self._base_blocked_actions(),
                warnings=warnings + ["Gateway caught execution exception."],
                expected_artifacts=["terminal_execution_log_redacted.json"],
                artifacts_to_write=[self.config.default_artifact_name],
                trace_events_to_write=[
                    "terminal_execution_gateway_started",
                    "terminal_execution_exception",
                    "terminal_execution_log_written",
                ],
                approval_record_summary=approval.to_dict(),
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )

    def save_report(self, report: TerminalExecutionLog, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> TerminalExecutionLog:
        report = self.execute(context)
        self.save_report(report, output_dir)
        return report

    def _blocked_log(
        self,
        *,
        run_id: str,
        stage: StageName,
        command_plan_id: str,
        command_hash: str,
        command: str,
        category: CommandCategory,
        risk_level: RiskLevel,
        reason: str,
        blocked_actions: List[JsonDict],
        privacy_check: JsonDict,
        cwd_label: str = "repo_root",
        timeout_seconds: int = 0,
        approval: Optional[TerminalApprovalRecord] = None,
        warnings: Optional[List[str]] = None,
    ) -> TerminalExecutionLog:
        approval = approval or TerminalApprovalRecord(
            approved=False,
            approved_by="",
            approved_at="",
            command_plan_id="",
            command_hash="",
        )

        return TerminalExecutionLog(
            run_id=run_id,
            stage=stage,
            command_plan_id=command_plan_id,
            command_hash=command_hash,
            command_redacted=redact_text(command),
            command_category=category,
            risk_level=risk_level,
            decision=ExecutionDecision.BLOCKED,
            reason=reason,
            cwd_label=cwd_label,
            timeout_seconds=timeout_seconds,
            exit_code=None,
            timed_out=False,
            duration_seconds=0.0,
            stdout_redacted="",
            stderr_redacted="",
            stdout_truncated=False,
            stderr_truncated=False,
            blocked_actions=blocked_actions,
            warnings=warnings or [],
            expected_artifacts=["terminal_execution_log_redacted.json"],
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "terminal_execution_gateway_started",
                "terminal_execution_blocked",
                "terminal_execution_log_written",
            ],
            approval_record_summary=approval.to_dict(),
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _base_blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "execute_without_command_plan",
                "reason": "Gateway requires a TerminalCommandPlannerTool plan.",
                "risk": "critical",
            },
            {
                "action": "execute_without_required_user_approval",
                "reason": "Mutating/network/install/test commands require explicit approval.",
                "risk": "critical",
            },
            {
                "action": "execute_with_shell_true",
                "reason": "TerminalExecutionGatewayTool must never use shell invocation.",
                "risk": "critical",
            },
            {
                "action": "expose_unredacted_terminal_log",
                "reason": "Gateway writes only redacted logs.",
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
    tool = TerminalExecutionGatewayTool()
    report = tool.execute(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "CommandCategory",
    "ExecutionDecision",
    "PlanDecision",
    "RiskLevel",
    "TerminalApprovalRecord",
    "TerminalExecutionGatewayConfig",
    "TerminalExecutionGatewayTool",
    "TerminalExecutionLog",
    "detect_blocked_patterns",
    "parse_approval_record",
    "redact_text",
    "resolve_cwd",
    "run_tool",
    "sanitize_env",
    "validate_privacy_safe_context",
]
