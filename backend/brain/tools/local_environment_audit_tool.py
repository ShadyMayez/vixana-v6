"""
Vixana Brain V2 Local Environment Audit Tool.

This module audits the local Python/repo environment using read-only Python
introspection.

It does not execute terminal commands.
It does not use subprocess.
It does not install packages.
It does not clone or pull repositories.
It does not modify files.
It does not run tests.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.

It only creates local_environment_audit_report.json.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import sys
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


class EnvironmentAuditDecision(str, Enum):
    PASS = "pass"
    PASS_WITH_WARNINGS = "pass_with_warnings"
    DEFER = "defer"
    BLOCKED = "blocked"


class EnvironmentRiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class PackageStatus(str, Enum):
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


DEFAULT_PACKAGE_CHECKS = [
    "numpy",
    "pandas",
    "sklearn",
    "scipy",
    "joblib",
    "matplotlib",
    "lightgbm",
    "xgboost",
    "catboost",
    "torch",
    "tensorflow",
    "fastapi",
    "pydantic",
]


PACKAGE_NAME_ALIASES = {
    "sklearn": "scikit-learn",
    "cv2": "opencv-python",
    "PIL": "Pillow",
}


EXPECTED_REPO_MARKERS = [
    "backend",
    "frontend",
    "vixana",
    "tests",
    "README.md",
]


EXPECTED_BRAIN_FILES = [
    "backend/brain/messages.py",
    "backend/brain/tool_registry.py",
    "backend/brain/skill_registry.py",
    "backend/brain/kb_registry.py",
    "backend/brain/tools/terminal_command_planner_tool.py",
    "backend/brain/tools/terminal_execution_gateway_tool.py",
]


@dataclass(frozen=True)
class PackageAudit:
    import_name: str
    distribution_name: str
    status: PackageStatus
    version: str = ""
    required: bool = False
    note: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class RepoStructureAudit:
    repo_root_detected: bool
    git_repo_detected: bool
    expected_markers_present: List[str]
    expected_markers_missing: List[str]
    expected_brain_files_present: List[str]
    expected_brain_files_missing: List[str]
    safe_repo_label: str = "repo_root"

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class PythonEnvironmentAudit:
    python_version: str
    python_major: int
    python_minor: int
    implementation: str
    executable_label: str
    venv_detected: bool
    virtual_env_label: str
    platform_system: str
    platform_release: str
    machine: str
    cpu_count: int
    cwd_label: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class LocalEnvironmentAuditReport:
    run_id: str
    stage: StageName
    decision: EnvironmentAuditDecision
    reason: str
    confidence: float
    read_only: bool
    terminal_commands_executed: bool
    package_installs_performed: bool
    repo_mutations_performed: bool
    python_environment: PythonEnvironmentAudit
    repo_structure: RepoStructureAudit
    package_audits: List[PackageAudit]
    missing_required_packages: List[str]
    missing_optional_packages: List[str]
    suggested_terminal_plans: List[JsonDict]
    recommended_next_actions: List[str]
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
class LocalEnvironmentAuditConfig:
    default_artifact_name: str = "local_environment_audit_report.json"
    include_default_package_checks: bool = True
    max_required_packages: int = 80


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


def _clean_package_name(value: str) -> str:
    text = str(value or "").strip()
    text = re.sub(r"[^A-Za-z0-9_.-]", "", text)
    return text[:80]


def _distribution_name(import_name: str) -> str:
    return PACKAGE_NAME_ALIASES.get(import_name, import_name)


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


def detect_repo_root(start: Optional[Path] = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / "backend").exists() or (candidate / ".git").exists():
            return candidate
    return current


def audit_python_environment(repo_root: Path) -> PythonEnvironmentAudit:
    venv_detected = bool(
        getattr(sys, "base_prefix", sys.prefix) != sys.prefix
        or os.environ.get("VIRTUAL_ENV")
        or os.environ.get("CONDA_PREFIX")
    )
    virtual_env_label = "project_venv_detected" if venv_detected else "no_venv_detected"
    executable_label = Path(sys.executable).name if sys.executable else "unknown_python"

    return PythonEnvironmentAudit(
        python_version=platform.python_version(),
        python_major=sys.version_info.major,
        python_minor=sys.version_info.minor,
        implementation=platform.python_implementation(),
        executable_label=executable_label,
        venv_detected=venv_detected,
        virtual_env_label=virtual_env_label,
        platform_system=platform.system(),
        platform_release=platform.release(),
        machine=platform.machine(),
        cpu_count=os.cpu_count() or 0,
        cwd_label="repo_root" if repo_root else "unknown",
    )


def audit_repo_structure(repo_root: Path) -> RepoStructureAudit:
    expected_present: List[str] = []
    expected_missing: List[str] = []
    for marker in EXPECTED_REPO_MARKERS:
        if (repo_root / marker).exists():
            expected_present.append(marker)
        else:
            expected_missing.append(marker)

    brain_present: List[str] = []
    brain_missing: List[str] = []
    for file in EXPECTED_BRAIN_FILES:
        if (repo_root / file).exists():
            brain_present.append(file)
        else:
            brain_missing.append(file)

    return RepoStructureAudit(
        repo_root_detected=repo_root.exists(),
        git_repo_detected=(repo_root / ".git").exists(),
        expected_markers_present=expected_present,
        expected_markers_missing=expected_missing,
        expected_brain_files_present=brain_present,
        expected_brain_files_missing=brain_missing,
    )


def audit_package(import_name: str, *, required: bool = False) -> PackageAudit:
    safe_import_name = _clean_package_name(import_name)
    dist_name = _distribution_name(safe_import_name)

    if not safe_import_name:
        return PackageAudit(
            import_name="",
            distribution_name="",
            status=PackageStatus.UNKNOWN,
            required=required,
            note="Invalid or empty package name.",
        )

    spec = importlib.util.find_spec(safe_import_name)
    if spec is None:
        return PackageAudit(
            import_name=safe_import_name,
            distribution_name=dist_name,
            status=PackageStatus.MISSING,
            required=required,
            note="Import spec not found.",
        )

    version = ""
    try:
        version = importlib.metadata.version(dist_name)
    except Exception:
        try:
            version = importlib.metadata.version(safe_import_name)
        except Exception:
            version = "unknown"

    return PackageAudit(
        import_name=safe_import_name,
        distribution_name=dist_name,
        status=PackageStatus.AVAILABLE,
        version=version,
        required=required,
        note="Available by import spec.",
    )


def build_required_package_list(context: Mapping[str, Any], config: LocalEnvironmentAuditConfig) -> List[str]:
    requested = _as_str_list(context.get("required_packages", context.get("packages_to_check", [])))
    clean_requested = [_clean_package_name(pkg) for pkg in requested]
    clean_requested = [pkg for pkg in clean_requested if pkg]

    if config.include_default_package_checks:
        combined = list(dict.fromkeys(clean_requested + DEFAULT_PACKAGE_CHECKS))
    else:
        combined = list(dict.fromkeys(clean_requested))

    return combined[: config.max_required_packages]


def build_suggested_terminal_plans(
    *,
    missing_required_packages: List[str],
    repo_structure: RepoStructureAudit,
    context: Mapping[str, Any],
) -> List[JsonDict]:
    suggestions: List[JsonDict] = [
        {
            "intent": "inspect_git_status",
            "command": "git status --short",
            "cwd_label": "repo_root",
            "tool_required": "TerminalCommandPlannerTool",
            "execution_gateway_required": True,
            "approval_required": False,
            "reason": "Check repo working tree through gateway if needed.",
        }
    ]

    if repo_structure.expected_brain_files_missing:
        suggestions.append(
            {
                "intent": "compile_brain_modules_after_missing_files_fixed",
                "command": "python -m compileall backend/brain",
                "cwd_label": "repo_root",
                "tool_required": "TerminalCommandPlannerTool",
                "execution_gateway_required": True,
                "approval_required": True,
                "reason": "Compile Brain modules after required files exist.",
            }
        )

    if missing_required_packages:
        suggestions.append(
            {
                "intent": "plan_dependency_installation",
                "command": "",
                "cwd_label": "repo_root",
                "tool_required": "DependencyInstallationPlannerTool",
                "execution_gateway_required": False,
                "approval_required": False,
                "missing_packages": missing_required_packages,
                "reason": "Create dependency installation plan before any install.",
            }
        )

    if _safe_bool(context.get("stage_3_gate_passed", False)) and _safe_bool(context.get("advanced_dependency_needed", False)):
        suggestions.append(
            {
                "intent": "stage_3_advanced_dependency_plan",
                "command": "",
                "cwd_label": "repo_root",
                "tool_required": "DependencyInstallationPlannerTool",
                "execution_gateway_required": False,
                "approval_required": False,
                "reason": "Stage 3 advanced dependency must be planned before installation.",
            }
        )

    return suggestions


class LocalEnvironmentAuditTool:
    """Read-only local environment audit using Python introspection."""

    tool_name = "LocalEnvironmentAuditTool"

    def __init__(self, config: Optional[LocalEnvironmentAuditConfig] = None) -> None:
        self.config = config or LocalEnvironmentAuditConfig()

    def decide(self, context: Mapping[str, Any]) -> LocalEnvironmentAuditReport:
        return self.audit(context)

    def audit(self, context: Mapping[str, Any]) -> LocalEnvironmentAuditReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", StageName.CROSS_STAGE.value)))
        privacy_check = validate_privacy_safe_context(context)

        repo_root = detect_repo_root()
        python_env = audit_python_environment(repo_root)
        repo_structure = audit_repo_structure(repo_root)

        if not privacy_check["passed"]:
            return LocalEnvironmentAuditReport(
                run_id=run_id,
                stage=stage,
                decision=EnvironmentAuditDecision.BLOCKED,
                reason="Local environment audit blocked because context contains forbidden private/raw data.",
                confidence=0.99,
                read_only=True,
                terminal_commands_executed=False,
                package_installs_performed=False,
                repo_mutations_performed=False,
                python_environment=python_env,
                repo_structure=repo_structure,
                package_audits=[],
                missing_required_packages=[],
                missing_optional_packages=[],
                suggested_terminal_plans=[],
                recommended_next_actions=["rebuild_context_with_redacted_aggregate_metadata_only"],
                warnings=["Unsafe context was blocked before environment audit."],
                blocked_actions=self._blocked_actions()
                + [
                    {
                        "action": "audit_environment_with_unsafe_context",
                        "reason": json.dumps(privacy_check, ensure_ascii=False),
                        "risk": "critical",
                    }
                ],
                artifacts_to_write=[self.config.default_artifact_name],
                trace_events_to_write=[
                    "local_environment_audit_started",
                    "environment_privacy_check_failed",
                    "local_environment_audit_report_written",
                ],
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )

        required_packages_raw = _as_str_list(context.get("required_packages", []))
        required_set = {_clean_package_name(pkg) for pkg in required_packages_raw if _clean_package_name(pkg)}
        packages_to_check = build_required_package_list(context, self.config)
        package_audits = [audit_package(pkg, required=pkg in required_set) for pkg in packages_to_check]

        missing_required = [
            audit.import_name
            for audit in package_audits
            if audit.required and audit.status == PackageStatus.MISSING
        ]
        missing_optional = [
            audit.import_name
            for audit in package_audits
            if not audit.required and audit.status == PackageStatus.MISSING
        ]

        warnings: List[str] = []
        recommended_next_actions: List[str] = []

        if not python_env.venv_detected:
            warnings.append("No active virtual environment was detected.")
            recommended_next_actions.append("confirm_project_virtual_environment_before_installing_dependencies")

        if repo_structure.expected_markers_missing:
            warnings.append("Some expected repo markers are missing.")
            recommended_next_actions.append("inspect_repo_structure")

        if repo_structure.expected_brain_files_missing:
            warnings.append("Some expected Brain V2 files are missing.")
            recommended_next_actions.append("create_missing_brain_v2_files_before_runtime_integration")

        if missing_required:
            warnings.append("Required package(s) are missing.")
            recommended_next_actions.append("create_dependency_installation_plan")

        if repo_structure.git_repo_detected:
            recommended_next_actions.append("optionally_plan_git_status_read_only_check")
        else:
            warnings.append("No .git directory detected from safe repo-root inspection.")

        suggested_terminal_plans = build_suggested_terminal_plans(
            missing_required_packages=missing_required,
            repo_structure=repo_structure,
            context=context,
        )

        decision = EnvironmentAuditDecision.PASS
        reason = "Local environment audit passed."
        if missing_required or repo_structure.expected_brain_files_missing or not python_env.venv_detected:
            decision = EnvironmentAuditDecision.PASS_WITH_WARNINGS
            reason = "Local environment audit passed with warnings."

        return LocalEnvironmentAuditReport(
            run_id=run_id,
            stage=stage,
            decision=decision,
            reason=reason,
            confidence=0.9,
            read_only=True,
            terminal_commands_executed=False,
            package_installs_performed=False,
            repo_mutations_performed=False,
            python_environment=python_env,
            repo_structure=repo_structure,
            package_audits=package_audits,
            missing_required_packages=missing_required,
            missing_optional_packages=missing_optional,
            suggested_terminal_plans=suggested_terminal_plans,
            recommended_next_actions=sorted(set(recommended_next_actions)),
            warnings=sorted(set(warnings)),
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "local_environment_audit_started",
                "environment_privacy_checked",
                "python_environment_inspected_read_only",
                "repo_structure_inspected_read_only",
                "package_availability_checked_read_only",
                "suggested_terminal_plans_created",
                "local_environment_audit_report_written",
                "local_environment_audit_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: LocalEnvironmentAuditReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> LocalEnvironmentAuditReport:
        report = self.audit(context)
        self.save_report(report, output_dir)
        return report

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "execute_terminal_command_from_environment_audit",
                "reason": "LocalEnvironmentAuditTool is read-only and cannot execute terminal commands.",
                "risk": "critical",
            },
            {
                "action": "install_package_from_environment_audit",
                "reason": "Dependency installation requires DependencyInstallationPlannerTool, approval, and gateway.",
                "risk": "critical",
            },
            {
                "action": "clone_repo_from_environment_audit",
                "reason": "GitHub repo intake requires GitHubRepoIntakeTool, approval, and gateway.",
                "risk": "critical",
            },
            {
                "action": "mutate_files_from_environment_audit",
                "reason": "LocalEnvironmentAuditTool cannot modify files.",
                "risk": "critical",
            },
            {
                "action": "promote_from_environment_audit",
                "reason": "Environment audit cannot promote models.",
                "risk": "critical",
            },
            {
                "action": "export_from_environment_audit",
                "reason": "Environment audit cannot export models.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_environment_audit",
                "reason": "Environment audit cannot mutate BestModelKeeper.",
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
    tool = LocalEnvironmentAuditTool()
    report = tool.audit(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "EnvironmentAuditDecision",
    "EnvironmentRiskLevel",
    "LocalEnvironmentAuditConfig",
    "LocalEnvironmentAuditReport",
    "LocalEnvironmentAuditTool",
    "PackageAudit",
    "PackageStatus",
    "PythonEnvironmentAudit",
    "RepoStructureAudit",
    "audit_package",
    "audit_python_environment",
    "audit_repo_structure",
    "detect_repo_root",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "run_tool",
    "validate_privacy_safe_context",
]
