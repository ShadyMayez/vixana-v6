"""
Vixana Brain V2 Context + Loop Capability Catalog.

This module catalogs the Context Engineering, Loop Engineering, Intent
Engineering, and Specification Engineering capabilities added to Brain V2.

It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates context_loop_capability_catalog.json.
"""

from __future__ import annotations

import json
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


class CapabilityKind(str, Enum):
    SKILL = "skill"
    KB_METHOD_CARD = "kb_method_card"
    TOOL = "tool"
    DOC = "doc"


class CapabilityDomain(str, Enum):
    CONTEXT_ENGINEERING = "context_engineering"
    LOOP_ENGINEERING = "loop_engineering"
    INTENT_ENGINEERING = "intent_engineering"
    SPECIFICATION_ENGINEERING = "specification_engineering"


class CapabilityMode(str, Enum):
    ADVISORY = "advisory"
    SAFE_REPORT_TOOL = "safe_report_tool"
    CHECKLIST = "checklist"


class CatalogDecision(str, Enum):
    COMPLETE = "complete"
    COMPLETE_WITH_WARNINGS = "complete_with_warnings"
    MISSING_FILES = "missing_files"
    REGISTRATION_NEEDED = "registration_needed"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class CapabilitySpec:
    capability_id: str
    name: str
    kind: CapabilityKind
    domain: CapabilityDomain
    mode: CapabilityMode
    stage: StageName
    path: str
    class_name: str = ""
    expected_artifact: str = ""
    purpose: str = ""
    required_for_runtime: bool = True
    advisory_only: bool = True
    can_train_models: bool = False
    can_promote_model: bool = False
    can_export_model: bool = False
    can_mutate_best_model_keeper: bool = False
    can_mutate_scores: bool = False
    can_execute_terminal: bool = False
    can_install_dependencies: bool = False
    can_clone_repos: bool = False
    can_call_external_apis: bool = False
    keeper_rule: str = "BestModelKeeper only"

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class CatalogFinding:
    severity: str
    capability_id: str
    path: str
    summary: str
    recommended_action: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class CapabilityCatalogReport:
    run_id: str
    decision: CatalogDecision
    reason: str
    confidence: float
    capability_count: int
    existing_count: int
    missing_count: int
    capabilities: List[CapabilitySpec]
    existing_capabilities: List[str]
    missing_capabilities: List[str]
    findings: List[CatalogFinding]
    grouped_by_domain: JsonDict
    grouped_by_kind: JsonDict
    expected_artifacts: List[str]
    registry_integration_targets: List[str]
    recommended_next_actions: List[str]
    blocked_actions: List[JsonDict]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ContextLoopCapabilityCatalogConfig:
    default_artifact_name: str = "context_loop_capability_catalog.json"


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


def _group_counts(capabilities: List[CapabilitySpec], attr: str) -> JsonDict:
    counts: Dict[str, int] = {}
    for cap in capabilities:
        value = getattr(cap, attr)
        if isinstance(value, Enum):
            key = value.value
        else:
            key = str(value)
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))


def build_static_capabilities() -> List[CapabilitySpec]:
    """Return the full Context/Loop/Intent/Specification capability list."""

    return [
        CapabilitySpec(
            capability_id="context_os_architect",
            name="Context OS Architect",
            kind=CapabilityKind.SKILL,
            domain=CapabilityDomain.CONTEXT_ENGINEERING,
            mode=CapabilityMode.ADVISORY,
            stage=StageName.CROSS_STAGE,
            path="backend/skills/context_os_architect.yaml",
            purpose="Defines the Context OS architecture and context lifecycle.",
        ),
        CapabilitySpec(
            capability_id="context_quality_auditor",
            name="Context Quality Auditor",
            kind=CapabilityKind.SKILL,
            domain=CapabilityDomain.CONTEXT_ENGINEERING,
            mode=CapabilityMode.ADVISORY,
            stage=StageName.CROSS_STAGE,
            path="backend/skills/context_quality_auditor.yaml",
            purpose="Defines relevance, sufficiency, isolation, economy, and provenance quality checks.",
        ),
        CapabilitySpec(
            capability_id="loop_engineering_controller",
            name="Loop Engineering Controller",
            kind=CapabilityKind.SKILL,
            domain=CapabilityDomain.LOOP_ENGINEERING,
            mode=CapabilityMode.ADVISORY,
            stage=StageName.CROSS_STAGE,
            path="backend/skills/loop_engineering_controller.yaml",
            purpose="Defines loop control policy: write, select, compress, isolate, compile, evaluate, update.",
        ),
        CapabilitySpec(
            capability_id="intent_engineering_governor",
            name="Intent Engineering Governor",
            kind=CapabilityKind.SKILL,
            domain=CapabilityDomain.INTENT_ENGINEERING,
            mode=CapabilityMode.ADVISORY,
            stage=StageName.CROSS_STAGE,
            path="backend/skills/intent_engineering_governor.yaml",
            purpose="Defines goal, metric, constraint, trade-off, and stage alignment policy.",
        ),
        CapabilitySpec(
            capability_id="specification_engineering_curator",
            name="Specification Engineering Curator",
            kind=CapabilityKind.SKILL,
            domain=CapabilityDomain.SPECIFICATION_ENGINEERING,
            mode=CapabilityMode.ADVISORY,
            stage=StageName.CROSS_STAGE,
            path="backend/skills/specification_engineering_curator.yaml",
            purpose="Defines machine-readable specification corpus policy.",
        ),
        CapabilitySpec(
            capability_id="context_engineering_from_prompts_to_mas",
            name="Context Engineering from Prompts to MAS",
            kind=CapabilityKind.KB_METHOD_CARD,
            domain=CapabilityDomain.CONTEXT_ENGINEERING,
            mode=CapabilityMode.ADVISORY,
            stage=StageName.CROSS_STAGE,
            path="backend/knowledge_base/method_cards/context_engineering_from_prompts_to_mas.yaml",
            purpose="KB method card for paper-derived Context Engineering principles.",
        ),
        CapabilitySpec(
            capability_id="loop_engineering_control_policy",
            name="Loop Engineering Control Policy",
            kind=CapabilityKind.KB_METHOD_CARD,
            domain=CapabilityDomain.LOOP_ENGINEERING,
            mode=CapabilityMode.ADVISORY,
            stage=StageName.CROSS_STAGE,
            path="backend/knowledge_base/method_cards/loop_engineering_control_policy.yaml",
            purpose="KB method card for loop control decisions and stop/continue policy.",
        ),
        CapabilitySpec(
            capability_id="intent_tradeoff_hierarchy",
            name="Intent Trade-off Hierarchy",
            kind=CapabilityKind.KB_METHOD_CARD,
            domain=CapabilityDomain.INTENT_ENGINEERING,
            mode=CapabilityMode.ADVISORY,
            stage=StageName.CROSS_STAGE,
            path="backend/knowledge_base/method_cards/intent_tradeoff_hierarchy.yaml",
            purpose="KB method card for resolving conflicts between safety, validation, stage, metric, and budget.",
        ),
        CapabilitySpec(
            capability_id="context_manifest_builder_tool",
            name="Context Manifest Builder Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.CONTEXT_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/context_manifest_builder_tool.py",
            class_name="ContextManifestBuilderTool",
            expected_artifact="context_manifest.json",
            purpose="Builds safe structured inventory of context fragments.",
        ),
        CapabilitySpec(
            capability_id="context_quality_scorer_tool",
            name="Context Quality Scorer Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.CONTEXT_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/context_quality_scorer_tool.py",
            class_name="ContextQualityScorerTool",
            expected_artifact="context_quality_report.json",
            purpose="Scores context quality across relevance, sufficiency, isolation, economy, and provenance.",
        ),
        CapabilitySpec(
            capability_id="context_compiler_tool",
            name="Context Compiler Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.CONTEXT_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/context_compiler_tool.py",
            class_name="ContextCompilerTool",
            expected_artifact="compiled_context.json",
            purpose="Compiles stage-specific and role-specific working context.",
        ),
        CapabilitySpec(
            capability_id="context_isolation_guard_tool",
            name="Context Isolation Guard Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.CONTEXT_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/context_isolation_guard_tool.py",
            class_name="ContextIsolationGuardTool",
            expected_artifact="context_isolation_report.json",
            purpose="Enforces stage, role, terminal, search, report, and privacy boundaries.",
        ),
        CapabilitySpec(
            capability_id="context_budget_optimizer_tool",
            name="Context Budget Optimizer Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.CONTEXT_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/context_budget_optimizer_tool.py",
            class_name="ContextBudgetOptimizerTool",
            expected_artifact="context_budget_report.json",
            purpose="Optimizes context economy by dropping, compressing, and prioritizing fragments.",
        ),
        CapabilitySpec(
            capability_id="context_provenance_ledger_tool",
            name="Context Provenance Ledger Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.CONTEXT_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/context_provenance_ledger_tool.py",
            class_name="ContextProvenanceLedgerTool",
            expected_artifact="context_provenance_report.json",
            purpose="Tracks source, evidence strength, trust, and revalidation needs for context fragments.",
        ),
        CapabilitySpec(
            capability_id="context_rot_detector_tool",
            name="Context Rot Detector Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.CONTEXT_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/context_rot_detector_tool.py",
            class_name="ContextRotDetectorTool",
            expected_artifact="context_rot_report.json",
            purpose="Detects context poisoning, distraction, confusion, and clash.",
        ),
        CapabilitySpec(
            capability_id="agent_loop_state_machine_tool",
            name="Agent Loop State Machine Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.LOOP_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/agent_loop_state_machine_tool.py",
            class_name="AgentLoopStateMachineTool",
            expected_artifact="loop_state.json",
            purpose="Creates loop state and recommends safe next loop action.",
        ),
        CapabilitySpec(
            capability_id="loop_progress_evaluator_tool",
            name="Loop Progress Evaluator Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.LOOP_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/loop_progress_evaluator_tool.py",
            class_name="LoopProgressEvaluatorTool",
            expected_artifact="loop_progress_report.json",
            purpose="Evaluates whether loop made meaningful progress, weak progress, no progress, regression, or target met.",
        ),
        CapabilitySpec(
            capability_id="loop_termination_guard_tool",
            name="Loop Termination Guard Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.LOOP_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/loop_termination_guard_tool.py",
            class_name="LoopTerminationGuardTool",
            expected_artifact="loop_termination_report.json",
            purpose="Decides whether to continue, stop, repair, request evidence, or wait for approval.",
        ),
        CapabilitySpec(
            capability_id="specification_corpus_validator_tool",
            name="Specification Corpus Validator Tool",
            kind=CapabilityKind.TOOL,
            domain=CapabilityDomain.SPECIFICATION_ENGINEERING,
            mode=CapabilityMode.SAFE_REPORT_TOOL,
            stage=StageName.CROSS_STAGE,
            path="backend/brain/tools/specification_corpus_validator_tool.py",
            class_name="SpecificationCorpusValidatorTool",
            expected_artifact="specification_corpus_report.json",
            purpose="Validates specification corpus completeness, safety, and consistency.",
        ),
        CapabilitySpec(
            capability_id="context_loop_engineering_integration_checklist",
            name="Context Loop Engineering Integration Checklist",
            kind=CapabilityKind.DOC,
            domain=CapabilityDomain.SPECIFICATION_ENGINEERING,
            mode=CapabilityMode.CHECKLIST,
            stage=StageName.CROSS_STAGE,
            path="docs/context_loop_engineering_integration_checklist.md",
            expected_artifact="",
            purpose="Manual and automated integration checklist for the full capability batch.",
        ),
    ]


class ContextLoopCapabilityCatalog:
    """Catalog and verify Context/Loop/Intent/Specification Engineering capabilities."""

    tool_name = "ContextLoopCapabilityCatalog"

    def __init__(self, config: Optional[ContextLoopCapabilityCatalogConfig] = None) -> None:
        self.config = config or ContextLoopCapabilityCatalogConfig()

    def build(self, context: Optional[Mapping[str, Any]] = None) -> CapabilityCatalogReport:
        context = dict(context or {})
        run_id = str(context.get("run_id", "context_loop_catalog"))
        repo_root = Path(str(context.get("repo_root", "."))).resolve()

        capabilities = build_static_capabilities()
        existing: List[str] = []
        missing: List[str] = []
        findings: List[CatalogFinding] = []

        for cap in capabilities:
            path = repo_root / cap.path
            if path.exists():
                existing.append(cap.capability_id)
            else:
                missing.append(cap.capability_id)
                findings.append(
                    CatalogFinding(
                        severity="high" if cap.required_for_runtime else "warning",
                        capability_id=cap.capability_id,
                        path=cap.path,
                        summary="Required capability file is missing.",
                        recommended_action=f"create_or_restore_{cap.capability_id}",
                    )
                )

        unsafe_capabilities = [
            cap
            for cap in capabilities
            if cap.can_train_models
            or cap.can_promote_model
            or cap.can_export_model
            or cap.can_mutate_best_model_keeper
            or cap.can_mutate_scores
            or cap.can_execute_terminal
            or cap.can_install_dependencies
            or cap.can_clone_repos
            or cap.can_call_external_apis
        ]

        for cap in unsafe_capabilities:
            findings.append(
                CatalogFinding(
                    severity="critical",
                    capability_id=cap.capability_id,
                    path=cap.path,
                    summary="Capability violates safety contract flags.",
                    recommended_action="set_all_sensitive_execution_flags_false",
                )
            )

        expected_artifacts = sorted(
            cap.expected_artifact
            for cap in capabilities
            if cap.expected_artifact
        )

        registry_targets = [
            "backend/brain/tools/registry.py",
            "backend/brain/skill_registry.py",
            "backend/brain/kb_registry.py",
            "backend/brain/tools/context_loop_capability_catalog.py",
        ]

        if unsafe_capabilities:
            decision = CatalogDecision.BLOCKED
            reason = "Catalog contains unsafe capability flags."
            confidence = 0.99
            recommended = ["fix_unsafe_capability_flags"]
        elif missing:
            decision = CatalogDecision.MISSING_FILES
            reason = "Some Context/Loop/Intent/Specification capability files are missing."
            confidence = 0.92
            recommended = ["create_missing_capability_files", "rerun_catalog"]
        else:
            decision = CatalogDecision.COMPLETE_WITH_WARNINGS
            reason = "All cataloged capability files exist. Runtime registration may still need verification."
            confidence = 0.88
            recommended = [
                "verify_tool_registry_integration",
                "verify_skill_registry_integration",
                "verify_kb_registry_integration",
                "run_specification_corpus_validator",
                "run_integration_checklist",
            ]

        return CapabilityCatalogReport(
            run_id=run_id,
            decision=decision,
            reason=reason,
            confidence=confidence,
            capability_count=len(capabilities),
            existing_count=len(existing),
            missing_count=len(missing),
            capabilities=capabilities,
            existing_capabilities=sorted(existing),
            missing_capabilities=sorted(missing),
            findings=findings,
            grouped_by_domain=_group_counts(capabilities, "domain"),
            grouped_by_kind=_group_counts(capabilities, "kind"),
            expected_artifacts=expected_artifacts,
            registry_integration_targets=registry_targets,
            recommended_next_actions=recommended,
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "context_loop_capability_catalog_started",
                "capability_specs_loaded",
                "capability_files_checked",
                "safety_flags_checked",
                "expected_artifacts_collected",
                "registry_targets_collected",
                "keeper_safety_checked",
                "context_loop_capability_catalog_written",
                "context_loop_capability_catalog_completed",
            ],
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: CapabilityCatalogReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Optional[Mapping[str, Any]], output_dir: str | Path) -> CapabilityCatalogReport:
        report = self.build(context)
        self.save_report(report, output_dir)
        return report

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_capability_catalog",
                "reason": "ContextLoopCapabilityCatalog cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_capability_catalog",
                "reason": "Capability catalog cannot promote models.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_capability_catalog",
                "reason": "Capability catalog cannot export models.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_capability_catalog",
                "reason": "Capability catalog cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_capability_catalog",
                "reason": "Capability catalog cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "execute_terminal_from_capability_catalog",
                "reason": "Capability catalog cannot execute terminal commands.",
                "risk": "critical",
            },
        ]

    @staticmethod
    def _keeper_safety() -> JsonDict:
        return {
            "can_train_models": False,
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_best_model_keeper": False,
            "can_mutate_scores": False,
            "promotion_rule": "BestModelKeeper only",
        }


def run_tool(context: Optional[Mapping[str, Any]] = None, output_dir: Optional[str | Path] = None) -> JsonDict:
    tool = ContextLoopCapabilityCatalog()
    report = tool.build(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "CapabilityCatalogReport",
    "CapabilityDomain",
    "CapabilityKind",
    "CapabilityMode",
    "CapabilitySpec",
    "CatalogDecision",
    "CatalogFinding",
    "ContextLoopCapabilityCatalog",
    "ContextLoopCapabilityCatalogConfig",
    "build_static_capabilities",
    "run_tool",
]
