"""
Safe Context + Loop governance runner for Brain V2.

This helper runs the verified Context Engineering, Loop Engineering, Intent
Engineering, and Specification Engineering report tools in a non-destructive
chain. It writes run-scoped artifacts and returns a compact summary only.

It never trains, promotes, exports, mutates BestModelKeeper, mutates scores,
executes terminal commands, installs packages, clones repos, or calls external
APIs.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any, Mapping


JsonDict = dict[str, Any]


GOVERNANCE_CHAIN: list[tuple[str, str, str]] = [
    ("context_manifest", "backend.brain.tools.context_manifest_builder_tool", "context_manifest.json"),
    ("context_provenance", "backend.brain.tools.context_provenance_ledger_tool", "context_provenance_report.json"),
    ("context_budget", "backend.brain.tools.context_budget_optimizer_tool", "context_budget_report.json"),
    ("context_isolation", "backend.brain.tools.context_isolation_guard_tool", "context_isolation_report.json"),
    ("context_compile", "backend.brain.tools.context_compiler_tool", "compiled_context.json"),
    ("context_quality", "backend.brain.tools.context_quality_scorer_tool", "context_quality_report.json"),
    ("context_rot", "backend.brain.tools.context_rot_detector_tool", "context_rot_report.json"),
    ("loop_state", "backend.brain.tools.agent_loop_state_machine_tool", "loop_state.json"),
    ("loop_progress", "backend.brain.tools.loop_progress_evaluator_tool", "loop_progress_report.json"),
    ("loop_termination", "backend.brain.tools.loop_termination_guard_tool", "loop_termination_report.json"),
]

OPTIONAL_GOVERNANCE_TOOLS: list[tuple[str, str, str]] = [
    ("specification_corpus", "backend.brain.tools.specification_corpus_validator_tool", "specification_corpus_report.json"),
    ("capability_catalog", "backend.brain.tools.context_loop_capability_catalog", "context_loop_capability_catalog.json"),
]

BLOCKING_DECISIONS = {
    "block",
    "blocked",
    "stop_safety_blocked",
    "stop_context_rot_blocked",
    "stop_stage_gate_blocked",
    "block_action_due_to_specification",
}

SENSITIVE_ACTIONS = {
    "enter_stage_3",
    "continue_stage_3",
    "final_export",
    "export",
    "install_dependency",
    "clone_repo",
    "pull_repo",
    "run_terminal",
}


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            pass
    return str(value)


def _compact_report(report: Mapping[str, Any]) -> JsonDict:
    privacy_check = report.get("privacy_check", {})
    keeper_safety = report.get("keeper_safety", {})
    return {
        "decision": report.get("decision") or report.get("current_decision") or report.get("status") or "",
        "reason": report.get("reason", ""),
        "confidence": report.get("confidence", None),
        "privacy_passed": privacy_check.get("passed") if isinstance(privacy_check, Mapping) else None,
        "keeper_rule": keeper_safety.get("promotion_rule") if isinstance(keeper_safety, Mapping) else None,
        "artifacts_to_write": list(report.get("artifacts_to_write", []) or []),
        "trace_events_to_write": list(report.get("trace_events_to_write", []) or []),
        "recommended_next_actions": list(report.get("recommended_next_actions", []) or []),
        "blocked_actions": list(report.get("blocked_actions", []) or [])[:8],
    }


def _redacted_context(context: Mapping[str, Any]) -> JsonDict:
    blocked_keys = {
        "dataframe",
        "raw_df",
        "raw_rows",
        "raw_targets",
        "raw_predictions",
        "row_predictions",
        "submission_predictions",
        "model_object",
        "model",
    }
    safe: JsonDict = {}
    for key, value in dict(context).items():
        if key in blocked_keys:
            safe[f"{key}_present"] = True
            continue
        safe[key] = _json_safe(value)
    safe.setdefault("privacy_safe", "raw_rows" not in context and "dataframe" not in context)
    return safe


def _should_run_spec(context: Mapping[str, Any]) -> bool:
    requested_action = str(context.get("requested_action", "")).strip().lower()
    return bool(context.get("run_specification_validation", False)) or requested_action in SENSITIVE_ACTIONS


def _run_one_tool(step_name: str, module_name: str, artifact_name: str, context: JsonDict, output_dir: Path) -> JsonDict:
    module = importlib.import_module(module_name)
    step_dir = output_dir / step_name
    step_dir.mkdir(parents=True, exist_ok=True)
    report = module.run_tool(dict(context), output_dir=step_dir)
    artifact_path = step_dir / artifact_name
    return {
        "step": step_name,
        "module": module_name,
        "artifact": str(artifact_path),
        "artifact_exists": artifact_path.exists(),
        "summary": _compact_report(report if isinstance(report, Mapping) else {}),
    }


def run_context_loop_governance(context: dict[str, Any], output_dir: str | Path, strict: bool = False) -> JsonDict:
    """Run safe governance tools and return a compact, privacy-preserving summary."""

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    safe_context = _redacted_context(context)
    requested_action = str(safe_context.get("requested_action", ""))
    steps = list(GOVERNANCE_CHAIN)
    if _should_run_spec(safe_context):
        steps.append(OPTIONAL_GOVERNANCE_TOOLS[0])
    if bool(safe_context.get("include_capability_catalog", True)):
        safe_context.setdefault("repo_root", ".")
        steps.append(OPTIONAL_GOVERNANCE_TOOLS[1])

    reports: list[JsonDict] = []
    warnings: list[str] = []
    errors: list[JsonDict] = []
    artifacts: JsonDict = {}
    decisions: list[str] = []

    for step_name, module_name, artifact_name in steps:
        try:
            step_report = _run_one_tool(step_name, module_name, artifact_name, safe_context, output_path)
            reports.append(step_report)
            artifacts[step_name] = step_report["artifact"]
            decision = str(step_report.get("summary", {}).get("decision", "") or "")
            if decision:
                decisions.append(decision)
            safe_context[f"{step_name}_report"] = step_report["summary"]
        except Exception as exc:
            error = {
                "step": step_name,
                "module": module_name,
                "error": str(exc),
            }
            errors.append(error)
            warnings.append(f"{step_name} failed: {exc}")
            if strict:
                raise

    blocking = [decision for decision in decisions if decision in BLOCKING_DECISIONS]
    privacy_passed = not bool(context.get("raw_rows") or context.get("dataframe") is not None)
    if not privacy_passed and "block" not in blocking:
        blocking.append("stop_safety_blocked")

    recommended_next_action = "continue"
    should_stop = False
    stop_reason = ""
    if blocking:
        recommended_next_action = blocking[0]
        should_stop = True
        stop_reason = blocking[0]
    elif "retry_with_better_context" in decisions:
        recommended_next_action = "retry_with_better_context"
    elif "compress_context" in decisions:
        recommended_next_action = "compress_context"
    elif requested_action:
        recommended_next_action = requested_action

    summary: JsonDict = {
        "decision": recommended_next_action,
        "recommended_next_action": recommended_next_action,
        "should_stop": should_stop,
        "stop_reason": stop_reason,
        "stage": safe_context.get("stage", ""),
        "requested_action": requested_action,
        "artifacts": artifacts,
        "warnings": warnings,
        "errors": errors,
        "tool_reports": reports,
        "privacy_check": {
            "passed": privacy_passed,
            "raw_context_removed": True,
            "raw_rows_present": bool(context.get("raw_rows")),
            "dataframe_present": context.get("dataframe") is not None,
        },
        "keeper_safety": {
            "promotion_rule": "BestModelKeeper only",
            "can_train_models": False,
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_best_model_keeper": False,
            "can_mutate_scores": False,
        },
        "blocked_actions": [
            "train_model_from_context_loop_governance",
            "promote_model_from_context_loop_governance",
            "export_model_from_context_loop_governance",
            "mutate_best_model_keeper_from_context_loop_governance",
            "mutate_scores_from_context_loop_governance",
            "execute_terminal_from_context_loop_governance",
        ],
        "trace_events_to_write": [
            "context_loop_governance_started",
            "context_loop_governance_tool_completed",
            "context_loop_governance_completed",
        ],
    }
    summary_path = output_path / "context_loop_governance_summary.json"
    summary_path.write_text(json.dumps(_json_safe(summary), indent=2, ensure_ascii=False), encoding="utf-8")
    summary["artifacts"]["summary"] = str(summary_path)
    return _json_safe(summary)


__all__ = ["run_context_loop_governance"]
