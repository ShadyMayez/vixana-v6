"""
Vixana Brain V2 GitHub Repo Intake Tool.

This module validates GitHub repository URLs and creates safe sandbox clone/pull
plans.

It does not execute git commands.
It does not clone repositories.
It does not pull repositories.
It does not run external repo scripts.
It does not install dependencies.
It does not copy external code into Vixana.
It does not overwrite Vixana source.
It does not push to GitHub.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.

It only creates github_repo_intake_report.json.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional
from urllib.parse import urlparse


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


class RepoIntakeDecision(str, Enum):
    PLAN = "plan"
    DEFER = "defer"
    BLOCK = "block"
    SKIP = "skip"


class RepoRiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RepoAction(str, Enum):
    VALIDATE_ONLY = "validate_only"
    CLONE = "clone"
    PULL = "pull"
    INSPECT_EXISTING = "inspect_existing"


class RepoInspectionStatus(str, Enum):
    NOT_AVAILABLE = "not_available"
    INSPECTED_SAFE_METADATA = "inspected_safe_metadata"
    SKIPPED = "skipped"
    BLOCKED = "blocked"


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
    "repo_url",
    "github_repo_url",
}


SAFE_OWNER_REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")
SAFE_REPO_URL_PATTERN = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?$")

BLOCKED_URL_TOKENS = [";", "|", "&", ">", "<", "`", "$(", "${", "\\", " "]
BLOCKED_URL_PREFIXES = ["git@", "ssh://", "http://", "file://", "ftp://"]
BLOCKED_URL_SUBSTRINGS = [
    "raw.githubusercontent.com",
    "codeload.github.com",
    "/archive/",
    "/releases/download/",
    ".zip",
    ".tar.gz",
]


SECRET_LIKE_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "credentials.json",
    "secrets.json",
}


@dataclass(frozen=True)
class GitHubRepoValidation:
    repo_url: str
    normalized_repo_url: str
    valid: bool
    safe_owner: str
    safe_repo: str
    safe_repo_slug: str
    blocked_reasons: List[str]
    warnings: List[str]

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class GitHubRepoInspection:
    status: RepoInspectionStatus
    sandbox_exists: bool
    readme_exists: bool
    license_exists: bool
    requirements_like_files: List[str]
    pyproject_exists: bool
    setup_file_exists: bool
    top_level_entries: List[str]
    possible_secret_files_detected: List[str]
    warnings: List[str]

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class GitHubRepoIntakeReport:
    run_id: str
    stage: StageName
    decision: RepoIntakeDecision
    reason: str
    confidence: float
    action: RepoAction
    repo_url: str
    normalized_repo_url: str
    safe_owner: str
    safe_repo: str
    safe_repo_slug: str
    safe_clone_target_label: str
    clone_command_preview: str
    pull_command_preview: str
    requested_by: str
    repo_need_evidence: List[str]
    safe_builtin_alternative_checked: bool
    repo_url_valid: bool
    repo_validation: GitHubRepoValidation
    repo_inspection: GitHubRepoInspection
    repo_risk_level: RepoRiskLevel
    user_approval_required: bool
    execution_gateway_required: bool
    terminal_command_planner_required: bool
    external_sandbox_required: bool
    redacted_log_required: bool
    repo_inspection_required: bool
    dependency_planning_required_before_install: bool
    evidence_audit_required: bool
    stage_3_gate_required: bool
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
class GitHubRepoIntakeConfig:
    default_artifact_name: str = "github_repo_intake_report.json"
    sandbox_root_label: str = "external_repos"
    max_top_level_entries: int = 80


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


def _safe_action(value: Any) -> RepoAction:
    text = str(value or "").strip().lower()
    aliases = {
        "validate": RepoAction.VALIDATE_ONLY,
        "validate_only": RepoAction.VALIDATE_ONLY,
        "clone": RepoAction.CLONE,
        "pull": RepoAction.PULL,
        "inspect": RepoAction.INSPECT_EXISTING,
        "inspect_existing": RepoAction.INSPECT_EXISTING,
    }
    return aliases.get(text, RepoAction.VALIDATE_ONLY)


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


def _safe_name(value: str) -> str:
    text = str(value or "").strip()
    text = text[:-4] if text.endswith(".git") else text
    text = re.sub(r"[^A-Za-z0-9_.-]", "_", text)
    return text[:100]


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


def validate_github_repo_url(repo_url: str) -> GitHubRepoValidation:
    raw = str(repo_url or "").strip()
    blocked: List[str] = []
    warnings: List[str] = []

    if not raw:
        blocked.append("repo_url_empty")

    lower = raw.lower()
    for prefix in BLOCKED_URL_PREFIXES:
        if lower.startswith(prefix):
            blocked.append(f"blocked_url_prefix_{prefix}")

    for token in BLOCKED_URL_TOKENS:
        if token in raw:
            blocked.append(f"blocked_url_token_{token}")

    for bad in BLOCKED_URL_SUBSTRINGS:
        if bad in lower:
            blocked.append(f"blocked_url_substring_{bad}")

    parsed = urlparse(raw)
    if parsed.scheme != "https":
        blocked.append("scheme_must_be_https")
    if parsed.netloc != "github.com":
        blocked.append("domain_must_be_github_dot_com")
    if parsed.username or parsed.password:
        blocked.append("credentials_in_url_blocked")
    if parsed.query:
        blocked.append("query_string_blocked")
    if parsed.fragment:
        blocked.append("fragment_blocked")

    path_parts = [part for part in parsed.path.split("/") if part]
    if len(path_parts) != 2:
        blocked.append("url_path_must_be_owner_repo")
        owner = ""
        repo = ""
    else:
        owner = path_parts[0]
        repo = path_parts[1]

    if owner and not SAFE_OWNER_REPO_PATTERN.fullmatch(owner):
        blocked.append("owner_name_invalid")
    if repo and not SAFE_OWNER_REPO_PATTERN.fullmatch(repo.replace(".git", "")):
        blocked.append("repo_name_invalid")

    normalized_repo = repo[:-4] if repo.endswith(".git") else repo
    normalized_url = f"https://github.com/{owner}/{normalized_repo}" if owner and normalized_repo else ""
    if raw and not SAFE_REPO_URL_PATTERN.fullmatch(raw):
        blocked.append("repo_url_pattern_invalid")

    safe_owner = _safe_name(owner)
    safe_repo = _safe_name(normalized_repo)
    safe_repo_slug = f"{safe_owner}__{safe_repo}" if safe_owner and safe_repo else ""

    if not safe_owner or not safe_repo:
        blocked.append("safe_owner_or_repo_missing")

    return GitHubRepoValidation(
        repo_url=raw,
        normalized_repo_url=normalized_url,
        valid=not blocked,
        safe_owner=safe_owner,
        safe_repo=safe_repo,
        safe_repo_slug=safe_repo_slug,
        blocked_reasons=sorted(set(blocked)),
        warnings=sorted(set(warnings)),
    )


def get_repo_root() -> Path:
    current = Path.cwd().resolve()
    for candidate in [current, *current.parents]:
        if (candidate / "backend").exists() or (candidate / ".git").exists():
            return candidate
    return current


def safe_sandbox_path(safe_repo_slug: str) -> Path:
    root = get_repo_root()
    sandbox_root = (root / "external_repos").resolve()
    target = (sandbox_root / safe_repo_slug).resolve()
    if sandbox_root not in target.parents and target != sandbox_root:
        raise ValueError("sandbox_path_escape_detected")
    return target


def inspect_existing_sandbox(validation: GitHubRepoValidation, config: GitHubRepoIntakeConfig) -> GitHubRepoInspection:
    warnings: List[str] = []

    if not validation.valid or not validation.safe_repo_slug:
        return GitHubRepoInspection(
            status=RepoInspectionStatus.BLOCKED,
            sandbox_exists=False,
            readme_exists=False,
            license_exists=False,
            requirements_like_files=[],
            pyproject_exists=False,
            setup_file_exists=False,
            top_level_entries=[],
            possible_secret_files_detected=[],
            warnings=["Repo validation failed; inspection skipped."],
        )

    try:
        target = safe_sandbox_path(validation.safe_repo_slug)
    except Exception as exc:
        return GitHubRepoInspection(
            status=RepoInspectionStatus.BLOCKED,
            sandbox_exists=False,
            readme_exists=False,
            license_exists=False,
            requirements_like_files=[],
            pyproject_exists=False,
            setup_file_exists=False,
            top_level_entries=[],
            possible_secret_files_detected=[],
            warnings=[f"Sandbox path validation failed: {str(exc)}"],
        )

    if not target.exists() or not target.is_dir():
        return GitHubRepoInspection(
            status=RepoInspectionStatus.NOT_AVAILABLE,
            sandbox_exists=False,
            readme_exists=False,
            license_exists=False,
            requirements_like_files=[],
            pyproject_exists=False,
            setup_file_exists=False,
            top_level_entries=[],
            possible_secret_files_detected=[],
            warnings=["Sandbox folder does not exist yet. Clone must go through gateway after approval."],
        )

    top_level_entries: List[str] = []
    requirements_like: List[str] = []
    possible_secret_files: List[str] = []
    readme_exists = False
    license_exists = False
    pyproject_exists = False
    setup_file_exists = False

    try:
        for item in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            name = item.name
            lower = name.lower()
            if name.startswith(".") and lower not in {".github"}:
                if lower in SECRET_LIKE_FILENAMES:
                    possible_secret_files.append(name)
                continue

            if len(top_level_entries) < config.max_top_level_entries:
                top_level_entries.append(f"{name}/" if item.is_dir() else name)

            if lower.startswith("readme"):
                readme_exists = True
            if lower.startswith("license") or lower in {"copying", "notice"}:
                license_exists = True
            if lower in {"requirements.txt", "requirements-dev.txt", "environment.yml", "environment.yaml"}:
                requirements_like.append(name)
            if lower == "pyproject.toml":
                pyproject_exists = True
                requirements_like.append(name)
            if lower in {"setup.py", "setup.cfg"}:
                setup_file_exists = True
                requirements_like.append(name)
            if lower in SECRET_LIKE_FILENAMES:
                possible_secret_files.append(name)
    except Exception as exc:
        warnings.append(f"Safe metadata inspection failed: {str(exc)}")

    if possible_secret_files:
        warnings.append("Possible secret-like files detected by name only; contents were not read.")

    return GitHubRepoInspection(
        status=RepoInspectionStatus.INSPECTED_SAFE_METADATA,
        sandbox_exists=True,
        readme_exists=readme_exists,
        license_exists=license_exists,
        requirements_like_files=sorted(set(requirements_like)),
        pyproject_exists=pyproject_exists,
        setup_file_exists=setup_file_exists,
        top_level_entries=top_level_entries,
        possible_secret_files_detected=sorted(set(possible_secret_files)),
        warnings=sorted(set(warnings)),
    )


class GitHubRepoIntakeTool:
    """Validate GitHub repos and create safe sandbox clone/pull plans."""

    tool_name = "GitHubRepoIntakeTool"

    def __init__(self, config: Optional[GitHubRepoIntakeConfig] = None) -> None:
        self.config = config or GitHubRepoIntakeConfig()

    def decide(self, context: Mapping[str, Any]) -> GitHubRepoIntakeReport:
        return self.plan(context)

    def plan(self, context: Mapping[str, Any]) -> GitHubRepoIntakeReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", StageName.CROSS_STAGE.value)))
        action = _safe_action(context.get("action", context.get("repo_action", "validate_only")))
        privacy_check = validate_privacy_safe_context(context)

        if not privacy_check["passed"]:
            validation = GitHubRepoValidation("", "", False, "", "", "", ["unsafe_context"], [])
            inspection = GitHubRepoInspection(
                RepoInspectionStatus.BLOCKED,
                False,
                False,
                False,
                [],
                False,
                False,
                [],
                [],
                ["Unsafe context blocked before repo intake."],
            )
            return self._build_report(
                run_id=run_id,
                stage=stage,
                action=action,
                decision=RepoIntakeDecision.BLOCK,
                reason="GitHub repo intake blocked because context contains forbidden private/raw data.",
                confidence=0.99,
                validation=validation,
                inspection=inspection,
                requested_by="unknown",
                repo_need_evidence=[],
                safe_builtin_alternative_checked=False,
                risk_level=RepoRiskLevel.CRITICAL,
                blocked_actions=self._blocked_actions()
                + [
                    {
                        "action": "github_repo_intake_with_unsafe_context",
                        "reason": json.dumps(privacy_check, ensure_ascii=False),
                        "risk": "critical",
                    }
                ],
                warnings=["Unsafe context was blocked before repo intake."],
                recommended_next_actions=["rebuild_context_with_redacted_aggregate_metadata_only"],
                privacy_check=privacy_check,
                stage_3_gate_required=False,
            )

        repo_url = _clean_text(context.get("repo_url", context.get("github_repo_url", "")), max_len=300)
        validation = validate_github_repo_url(repo_url)
        inspection = inspect_existing_sandbox(validation, self.config)
        requested_by = _clean_text(context.get("requested_by_tool_or_skill", context.get("requested_by", "unknown")), max_len=120)
        repo_need_evidence = _as_str_list(context.get("repo_need_evidence", context.get("evidence", [])))
        reason_repo_is_needed = _clean_text(context.get("reason_repo_is_needed", context.get("reason", "")), max_len=240)
        if reason_repo_is_needed:
            repo_need_evidence.append(reason_repo_is_needed)

        safe_builtin_alternative_checked = _safe_bool(context.get("safe_builtin_alternative_checked", False))
        user_approval_present = _safe_bool(context.get("user_approval_present", False))
        stage_3_gate_passed = _safe_bool(context.get("stage_3_gate_passed", False))
        stage_3_allowed = _safe_bool(context.get("stage_3_allowed", False))
        advanced_repo_needed = _safe_bool(context.get("advanced_repo_needed", False))
        stage_3_gate_required = stage == StageName.STAGE_3_ADVANCED_LAB or advanced_repo_needed

        blocked_actions: List[JsonDict] = []
        warnings: List[str] = list(validation.warnings) + list(inspection.warnings)
        recommended_next_actions: List[str] = []

        if not validation.valid:
            for reason in validation.blocked_reasons:
                blocked_actions.append({"action": "clone_without_url_validation", "reason": reason, "risk": "critical"})

        if not repo_need_evidence:
            warnings.append("Repo need evidence is missing.")
            recommended_next_actions.append("add_repo_need_evidence")

        if not safe_builtin_alternative_checked:
            warnings.append("Safe built-in alternative was not confirmed.")
            recommended_next_actions.append("check_builtin_or_existing_tool_alternative")

        if stage_3_gate_required and not (stage_3_gate_passed and stage_3_allowed):
            blocked_actions.append(
                {
                    "action": "bypass_stage_3_gate_for_advanced_repo",
                    "reason": "Stage 3 advanced repo intake requires Stage3Gatekeeper approval.",
                    "risk": "critical",
                }
            )

        if action in {RepoAction.CLONE, RepoAction.PULL} and not user_approval_present:
            warnings.append("Clone/pull requires explicit user approval before execution.")
            recommended_next_actions.append("request_user_approval_for_exact_git_command")

        if action == RepoAction.PULL and not inspection.sandbox_exists:
            blocked_actions.append(
                {
                    "action": "pull_repo_before_sandbox_exists",
                    "reason": "Pull requires an existing approved sandbox clone.",
                    "risk": "critical",
                }
            )

        if inspection.possible_secret_files_detected:
            warnings.append("Secret-like filenames detected by name only. Contents were not read.")

        risk_level = RepoRiskLevel.MEDIUM
        if action == RepoAction.PULL:
            risk_level = RepoRiskLevel.HIGH
        if inspection.requirements_like_files:
            risk_level = RepoRiskLevel.HIGH
            recommended_next_actions.append("do_not_auto_install_repo_requirements_create_dependency_plan_only")
        if blocked_actions:
            risk_level = RepoRiskLevel.CRITICAL

        if any(item.get("risk") == "critical" for item in blocked_actions):
            decision = RepoIntakeDecision.BLOCK
            reason = "GitHub repo intake blocked by safety checks."
            recommended_next_actions.append("fix_repo_url_or_required_gate_before_clone_or_pull")
        elif not validation.valid:
            decision = RepoIntakeDecision.BLOCK
            reason = "GitHub repo URL is not valid."
        elif not repo_need_evidence:
            decision = RepoIntakeDecision.DEFER
            reason = "GitHub repo intake deferred until repo need evidence exists."
        elif not safe_builtin_alternative_checked:
            decision = RepoIntakeDecision.DEFER
            reason = "GitHub repo intake deferred until built-in alternatives are checked."
        elif action in {RepoAction.CLONE, RepoAction.PULL} and not user_approval_present:
            decision = RepoIntakeDecision.DEFER
            reason = "GitHub clone/pull plan is ready but requires explicit user approval before execution."
        else:
            decision = RepoIntakeDecision.PLAN
            reason = "GitHub repo intake plan created."

        if inspection.sandbox_exists and action == RepoAction.CLONE:
            warnings.append("Sandbox already exists. Pull or inspect may be safer than cloning again.")

        if action == RepoAction.VALIDATE_ONLY:
            recommended_next_actions.append("create_clone_plan_after_user_confirms_repo_is_needed")
        elif action == RepoAction.CLONE:
            recommended_next_actions.append("route_clone_command_to_terminal_command_planner_after_approval")
        elif action == RepoAction.PULL:
            recommended_next_actions.append("route_pull_command_to_terminal_command_planner_after_approval")
        elif action == RepoAction.INSPECT_EXISTING:
            recommended_next_actions.append("use_safe_metadata_summary_only_for_integration_hypothesis")

        return self._build_report(
            run_id=run_id,
            stage=stage,
            action=action,
            decision=decision,
            reason=reason,
            confidence=0.9 if decision == RepoIntakeDecision.PLAN else 0.82,
            validation=validation,
            inspection=inspection,
            requested_by=requested_by,
            repo_need_evidence=sorted(set(repo_need_evidence)),
            safe_builtin_alternative_checked=safe_builtin_alternative_checked,
            risk_level=risk_level,
            blocked_actions=self._blocked_actions() + blocked_actions,
            warnings=sorted(set(warnings)),
            recommended_next_actions=sorted(set(recommended_next_actions)),
            privacy_check=privacy_check,
            stage_3_gate_required=stage_3_gate_required,
        )

    def save_report(self, report: GitHubRepoIntakeReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> GitHubRepoIntakeReport:
        report = self.plan(context)
        self.save_report(report, output_dir)
        return report

    def _build_report(
        self,
        *,
        run_id: str,
        stage: StageName,
        action: RepoAction,
        decision: RepoIntakeDecision,
        reason: str,
        confidence: float,
        validation: GitHubRepoValidation,
        inspection: GitHubRepoInspection,
        requested_by: str,
        repo_need_evidence: List[str],
        safe_builtin_alternative_checked: bool,
        risk_level: RepoRiskLevel,
        blocked_actions: List[JsonDict],
        warnings: List[str],
        recommended_next_actions: List[str],
        privacy_check: JsonDict,
        stage_3_gate_required: bool,
    ) -> GitHubRepoIntakeReport:
        safe_clone_target_label = ""
        clone_command_preview = ""
        pull_command_preview = ""
        if validation.valid and validation.safe_repo_slug:
            safe_clone_target_label = f"{self.config.sandbox_root_label}/{validation.safe_repo_slug}"
            clone_command_preview = f"git clone {validation.normalized_repo_url} {safe_clone_target_label}"
            pull_command_preview = f"git -C {safe_clone_target_label} pull --ff-only"

        return GitHubRepoIntakeReport(
            run_id=run_id,
            stage=stage,
            decision=decision,
            reason=reason,
            confidence=confidence,
            action=action,
            repo_url=validation.repo_url,
            normalized_repo_url=validation.normalized_repo_url,
            safe_owner=validation.safe_owner,
            safe_repo=validation.safe_repo,
            safe_repo_slug=validation.safe_repo_slug,
            safe_clone_target_label=safe_clone_target_label,
            clone_command_preview=clone_command_preview,
            pull_command_preview=pull_command_preview,
            requested_by=requested_by,
            repo_need_evidence=repo_need_evidence,
            safe_builtin_alternative_checked=safe_builtin_alternative_checked,
            repo_url_valid=validation.valid,
            repo_validation=validation,
            repo_inspection=inspection,
            repo_risk_level=risk_level,
            user_approval_required=action in {RepoAction.CLONE, RepoAction.PULL},
            execution_gateway_required=True,
            terminal_command_planner_required=True,
            external_sandbox_required=True,
            redacted_log_required=True,
            repo_inspection_required=True,
            dependency_planning_required_before_install=True,
            evidence_audit_required=True,
            stage_3_gate_required=stage_3_gate_required,
            blocked_actions=blocked_actions,
            warnings=warnings,
            required_artifacts_before_execution=[
                "github_repo_intake_report.json",
                "terminal_command_plan.json",
                "terminal_safety_review.json",
                "user_approval_record.json",
            ],
            expected_artifacts_after_execution=[
                "terminal_execution_log_redacted.json",
                "github_repo_inspection_report.json",
                "terminal_result_interpretation_report.json",
                "github_repo_intake_audit_report.json",
                "user_facing_run_report.json",
            ],
            recommended_next_actions=recommended_next_actions,
            trace_events_to_write=[
                "github_repo_intake_tool_started",
                "github_repo_context_privacy_checked",
                "github_repo_url_validated",
                "github_repo_sandbox_target_created",
                "github_repo_safe_metadata_inspection_checked",
                "github_repo_stage_policy_checked",
                "github_repo_intake_report_written",
                "github_repo_intake_tool_completed",
            ],
            artifacts_to_write=[self.config.default_artifact_name],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "clone_repo_from_intake_tool",
                "reason": "GitHubRepoIntakeTool cannot execute git clone directly.",
                "risk": "critical",
            },
            {
                "action": "pull_repo_from_intake_tool",
                "reason": "GitHubRepoIntakeTool cannot execute git pull directly.",
                "risk": "critical",
            },
            {
                "action": "run_external_repo_script",
                "reason": "External repo scripts must not run automatically.",
                "risk": "critical",
            },
            {
                "action": "install_external_repo_requirements_automatically",
                "reason": "Repo requirements must be planned separately; no auto-install.",
                "risk": "critical",
            },
            {
                "action": "copy_external_code_without_integration_plan",
                "reason": "External code cannot be copied into Vixana without a reviewed integration plan.",
                "risk": "critical",
            },
            {
                "action": "overwrite_vixana_source_from_repo",
                "reason": "External repo must not overwrite Vixana source directly.",
                "risk": "critical",
            },
            {
                "action": "push_to_remote_git",
                "reason": "Repo intake must never push to remote Git.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_repo_result",
                "reason": "Repo intake cannot promote models.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_repo_result",
                "reason": "Repo intake cannot export models.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_repo_result",
                "reason": "Repo intake cannot mutate BestModelKeeper.",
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
    tool = GitHubRepoIntakeTool()
    report = tool.plan(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "GitHubRepoInspection",
    "GitHubRepoIntakeConfig",
    "GitHubRepoIntakeReport",
    "GitHubRepoIntakeTool",
    "GitHubRepoValidation",
    "RepoAction",
    "RepoInspectionStatus",
    "RepoIntakeDecision",
    "RepoRiskLevel",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "inspect_existing_sandbox",
    "run_tool",
    "safe_sandbox_path",
    "validate_github_repo_url",
    "validate_privacy_safe_context",
]
