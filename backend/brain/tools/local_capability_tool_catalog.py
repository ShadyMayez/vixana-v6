from __future__ import annotations

from copy import deepcopy
from typing import Any


CatalogEntry = dict[str, Any]


EXECUTION_MODES = {
    "read_only",
    "planning_only",
    "approval_gated_gateway",
    "redacted_interpreter",
}

REQUIRED_TOOLS = [
    "LocalEnvironmentAuditTool",
    "TerminalCommandPlannerTool",
    "TerminalExecutionGatewayTool",
    "DependencyInstallationPlannerTool",
    "DependencyInstallationGatewayTool",
    "GitHubRepoIntakeTool",
    "TerminalResultInterpreterTool",
]

REQUIRED_FIELDS = [
    "tool_name",
    "module_path",
    "class_name",
    "artifact_name",
    "capability_group",
    "execution_mode",
    "requires_user_approval",
    "requires_gateway",
    "requires_stage_3_gate_for_advanced_actions",
    "can_execute_terminal",
    "can_install_dependencies",
    "can_clone_or_pull_repos",
    "can_mutate_files",
    "can_promote_model",
    "can_export_model",
    "can_mutate_best_model_keeper",
    "can_mutate_scores",
    "safe_in_stage_1",
    "safe_in_stage_2",
    "safe_in_stage_3",
    "blocked_actions",
]

_KEEPER_SAFETY = {
    "can_promote_model": False,
    "can_export_model": False,
    "can_mutate_best_model_keeper": False,
    "can_mutate_scores": False,
    "promotion_rule": "BestModelKeeper only",
}


def _entry(
    *,
    tool_name: str,
    module_path: str,
    class_name: str,
    artifact_name: str,
    capability_group: str,
    execution_mode: str,
    requires_user_approval: bool,
    requires_gateway: bool,
    requires_stage_3_gate_for_advanced_actions: bool,
    can_execute_terminal: bool = False,
    can_install_dependencies: bool = False,
    can_clone_or_pull_repos: bool = False,
    can_mutate_files: bool = False,
    safe_in_stage_1: bool,
    safe_in_stage_2: bool,
    safe_in_stage_3: bool,
    blocked_actions: list[str],
    requires_project_venv: bool = False,
) -> CatalogEntry:
    return {
        "tool_name": tool_name,
        "module_path": module_path,
        "class_name": class_name,
        "artifact_name": artifact_name,
        "capability_group": capability_group,
        "execution_mode": execution_mode,
        "requires_user_approval": requires_user_approval,
        "requires_gateway": requires_gateway,
        "requires_stage_3_gate_for_advanced_actions": requires_stage_3_gate_for_advanced_actions,
        "requires_project_venv": requires_project_venv,
        "can_execute_terminal": can_execute_terminal,
        "can_install_dependencies": can_install_dependencies,
        "can_clone_or_pull_repos": can_clone_or_pull_repos,
        "can_mutate_files": can_mutate_files,
        "safe_in_stage_1": safe_in_stage_1,
        "safe_in_stage_2": safe_in_stage_2,
        "safe_in_stage_3": safe_in_stage_3,
        "blocked_actions": blocked_actions,
        **_KEEPER_SAFETY,
    }


_CATALOG: list[CatalogEntry] = [
    _entry(
        tool_name="LocalEnvironmentAuditTool",
        module_path="backend.brain.tools.local_environment_audit_tool",
        class_name="LocalEnvironmentAuditTool",
        artifact_name="local_environment_audit_report.json",
        capability_group="local_environment_audit",
        execution_mode="read_only",
        requires_user_approval=False,
        requires_gateway=False,
        requires_stage_3_gate_for_advanced_actions=False,
        safe_in_stage_1=True,
        safe_in_stage_2=True,
        safe_in_stage_3=True,
        blocked_actions=[
            "execute_terminal_command",
            "install_dependency",
            "clone_or_pull_repo",
            "mutate_files",
            "promote_or_export_model",
        ],
    ),
    _entry(
        tool_name="TerminalCommandPlannerTool",
        module_path="backend.brain.tools.terminal_command_planner_tool",
        class_name="TerminalCommandPlannerTool",
        artifact_name="terminal_command_plan.json",
        capability_group="terminal_command_planning",
        execution_mode="planning_only",
        requires_user_approval=False,
        requires_gateway=False,
        requires_stage_3_gate_for_advanced_actions=True,
        safe_in_stage_1=True,
        safe_in_stage_2=True,
        safe_in_stage_3=True,
        blocked_actions=[
            "execute_terminal_command",
            "shell_true",
            "unapproved_mutation",
            "unredacted_log",
            "promote_or_export_model",
        ],
    ),
    _entry(
        tool_name="TerminalExecutionGatewayTool",
        module_path="backend.brain.tools.terminal_execution_gateway_tool",
        class_name="TerminalExecutionGatewayTool",
        artifact_name="terminal_execution_log_redacted.json",
        capability_group="terminal_execution_gateway",
        execution_mode="approval_gated_gateway",
        requires_user_approval=True,
        requires_gateway=True,
        requires_stage_3_gate_for_advanced_actions=True,
        can_execute_terminal=True,
        can_mutate_files=True,
        safe_in_stage_1=False,
        safe_in_stage_2=True,
        safe_in_stage_3=True,
        blocked_actions=[
            "execution_without_plan",
            "execution_without_required_approval",
            "shell_true",
            "sudo_or_privileged_command",
            "destructive_command",
            "secret_exfiltration",
            "unredacted_log",
            "promote_or_export_model",
        ],
    ),
    _entry(
        tool_name="DependencyInstallationPlannerTool",
        module_path="backend.brain.tools.dependency_installation_planner_tool",
        class_name="DependencyInstallationPlannerTool",
        artifact_name="dependency_installation_plan.json",
        capability_group="dependency_installation_planning",
        execution_mode="planning_only",
        requires_user_approval=False,
        requires_gateway=False,
        requires_stage_3_gate_for_advanced_actions=True,
        safe_in_stage_1=True,
        safe_in_stage_2=True,
        safe_in_stage_3=True,
        blocked_actions=[
            "install_dependency",
            "global_install",
            "sudo_install",
            "direct_url_install",
            "requirements_auto_install",
            "promote_or_export_model",
        ],
    ),
    _entry(
        tool_name="DependencyInstallationGatewayTool",
        module_path="backend.brain.tools.dependency_installation_gateway_tool",
        class_name="DependencyInstallationGatewayTool",
        artifact_name="dependency_installation_log_redacted.json",
        capability_group="dependency_installation_gateway",
        execution_mode="approval_gated_gateway",
        requires_user_approval=True,
        requires_gateway=True,
        requires_stage_3_gate_for_advanced_actions=True,
        can_execute_terminal=True,
        can_install_dependencies=True,
        can_mutate_files=True,
        safe_in_stage_1=False,
        safe_in_stage_2=True,
        safe_in_stage_3=True,
        requires_project_venv=True,
        blocked_actions=[
            "install_without_dependency_plan",
            "install_without_user_approval",
            "install_without_project_virtual_environment",
            "global_install",
            "sudo_install",
            "pip_user_install",
            "break_system_packages",
            "unredacted_install_log",
            "promote_or_export_model",
        ],
    ),
    _entry(
        tool_name="GitHubRepoIntakeTool",
        module_path="backend.brain.tools.github_repo_intake_tool",
        class_name="GitHubRepoIntakeTool",
        artifact_name="github_repo_intake_report.json",
        capability_group="github_repo_intake_planning",
        execution_mode="planning_only",
        requires_user_approval=False,
        requires_gateway=False,
        requires_stage_3_gate_for_advanced_actions=True,
        safe_in_stage_1=True,
        safe_in_stage_2=True,
        safe_in_stage_3=True,
        blocked_actions=[
            "clone_or_pull_repo",
            "run_external_repo_script",
            "auto_install_repo_requirements",
            "copy_external_code_without_plan",
            "overwrite_vixana_source",
            "promote_or_export_model",
        ],
    ),
    _entry(
        tool_name="TerminalResultInterpreterTool",
        module_path="backend.brain.tools.terminal_result_interpreter_tool",
        class_name="TerminalResultInterpreterTool",
        artifact_name="terminal_result_interpretation_report.json",
        capability_group="terminal_result_interpretation",
        execution_mode="redacted_interpreter",
        requires_user_approval=False,
        requires_gateway=False,
        requires_stage_3_gate_for_advanced_actions=False,
        safe_in_stage_1=True,
        safe_in_stage_2=True,
        safe_in_stage_3=True,
        blocked_actions=[
            "execute_terminal_command",
            "raw_stdout",
            "raw_stderr",
            "unredacted_log",
            "trust_terminal_result_as_model_evidence",
            "promote_or_export_model",
        ],
    ),
]


def get_local_capability_catalog() -> list[CatalogEntry]:
    """Return a copy of the safe local capability catalog."""

    return deepcopy(_CATALOG)


def get_local_capability_tool(tool_name: str) -> CatalogEntry | None:
    """Return one catalog entry by tool name."""

    for entry in _CATALOG:
        if entry["tool_name"] == tool_name:
            return deepcopy(entry)
    return None


def list_local_capability_tools() -> list[str]:
    """Return local capability tool names."""

    return [entry["tool_name"] for entry in _CATALOG]


def list_gateway_tools() -> list[str]:
    """Return approval-gated gateway tools."""

    return [
        entry["tool_name"]
        for entry in _CATALOG
        if entry["execution_mode"] == "approval_gated_gateway"
    ]


def list_planning_tools() -> list[str]:
    """Return planning-only local capability tools."""

    return [
        entry["tool_name"]
        for entry in _CATALOG
        if entry["execution_mode"] == "planning_only"
    ]


def validate_local_capability_catalog() -> dict[str, Any]:
    """Validate catalog completeness and safety invariants."""

    issues: list[str] = []
    by_name = {entry.get("tool_name"): entry for entry in _CATALOG}

    for tool_name in REQUIRED_TOOLS:
        if tool_name not in by_name:
            issues.append(f"missing required tool: {tool_name}")

    for entry in _CATALOG:
        tool_name = str(entry.get("tool_name", "<unknown>"))
        for field in REQUIRED_FIELDS:
            if field not in entry:
                issues.append(f"{tool_name} missing field: {field}")

        if entry.get("execution_mode") not in EXECUTION_MODES:
            issues.append(f"{tool_name} has invalid execution mode: {entry.get('execution_mode')}")

        if not entry.get("module_path"):
            issues.append(f"{tool_name} missing module path")

        if not entry.get("artifact_name"):
            issues.append(f"{tool_name} missing artifact name")

        for field in (
            "can_promote_model",
            "can_export_model",
            "can_mutate_best_model_keeper",
            "can_mutate_scores",
        ):
            if bool(entry.get(field)):
                issues.append(f"{tool_name} violates keeper safety: {field}=true")

        if entry.get("execution_mode") == "approval_gated_gateway" and not entry.get("requires_user_approval"):
            issues.append(f"{tool_name} gateway must require user approval")

        if tool_name == "DependencyInstallationGatewayTool" and not entry.get("requires_project_venv"):
            issues.append("DependencyInstallationGatewayTool must require project venv")

        if tool_name == "GitHubRepoIntakeTool" and entry.get("can_clone_or_pull_repos"):
            issues.append("GitHubRepoIntakeTool cannot clone or pull directly")

        if tool_name == "TerminalCommandPlannerTool" and entry.get("can_execute_terminal"):
            issues.append("TerminalCommandPlannerTool cannot execute terminal commands")

        if tool_name == "TerminalResultInterpreterTool" and entry.get("can_execute_terminal"):
            issues.append("TerminalResultInterpreterTool cannot execute terminal commands")

        if entry.get("safe_in_stage_3") and not entry.get("requires_stage_3_gate_for_advanced_actions"):
            if tool_name in {
                "TerminalCommandPlannerTool",
                "TerminalExecutionGatewayTool",
                "DependencyInstallationPlannerTool",
                "DependencyInstallationGatewayTool",
                "GitHubRepoIntakeTool",
            }:
                issues.append(f"{tool_name} stage 3 advanced actions must require gate")

    return {
        "passed": not issues,
        "issues": issues,
        "tool_count": len(_CATALOG),
        "gateway_tools": list_gateway_tools(),
        "planning_tools": list_planning_tools(),
    }


__all__ = [
    "EXECUTION_MODES",
    "REQUIRED_FIELDS",
    "REQUIRED_TOOLS",
    "get_local_capability_catalog",
    "get_local_capability_tool",
    "list_gateway_tools",
    "list_local_capability_tools",
    "list_planning_tools",
    "validate_local_capability_catalog",
]
