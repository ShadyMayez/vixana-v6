"""
Vixana Brain V2 tool registry.

This module defines dependency-light tool metadata and deterministic routing
helpers for Brain V2.

The registry describes tools only. It does not execute tools.

Important safety rule:
Tools are advisory/action descriptors. They must never promote models, export
models, mutate BestModelKeeper, overwrite scores, or hide lower-scoring
candidates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Iterable, List, Mapping, Optional

from backend.brain.messages import StageName, to_json_safe, utc_now_iso
from backend.brain.tools.local_capability_tool_catalog import get_local_capability_catalog


JsonDict = Dict[str, Any]

LOCAL_CAPABILITY_TOOL_NAMES = (
    "LocalEnvironmentAuditTool",
    "TerminalCommandPlannerTool",
    "TerminalExecutionGatewayTool",
    "DependencyInstallationPlannerTool",
    "DependencyInstallationGatewayTool",
    "GitHubRepoIntakeTool",
    "TerminalResultInterpreterTool",
)


class ToolCategory(str, Enum):
    """Brain V2 tool categories."""

    DATA_REASONING = "data_reasoning"
    VALIDATION = "validation"
    MODELING = "modeling"
    HPO = "hpo"
    FEATURE_ENGINEERING = "feature_engineering"
    ABLATION = "ablation"
    REPORTING = "reporting"
    SUPERVISION = "supervision"
    RECOVERY = "recovery"
    ADVANCED_LAB = "advanced_lab"
    SEARCH = "search"
    MEMORY = "memory"
    SAFETY = "safety"


class ToolDecision(str, Enum):
    """Tool routing decision."""

    SELECT = "select"
    SKIP = "skip"
    DEFER = "defer"


class ToolCost(str, Enum):
    """Estimated tool cost."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ToolRisk(str, Enum):
    """Estimated tool risk."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ToolSkipReason(str, Enum):
    """Why a tool was skipped."""

    NOT_RELEVANT = "not_relevant"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    UNSUPPORTED = "unsupported"
    UNSAFE = "unsafe"
    TOO_EXPENSIVE = "too_expensive"
    STAGE_LOCKED = "stage_locked"
    DEPENDENCY_MISSING = "dependency_missing"
    PRIVACY_BLOCKED = "privacy_blocked"
    DISABLED_MODALITY = "disabled_modality"


@dataclass(frozen=True)
class ToolSpec:
    """Static description of one Brain V2 tool."""

    tool_name: str
    stage: StageName
    category: ToolCategory
    description: str
    implemented: bool = True
    cost: ToolCost = ToolCost.LOW
    risk: ToolRisk = ToolRisk.LOW

    # Safety flags.
    can_train_model: bool = False
    can_add_features: bool = False
    can_use_external_search: bool = False
    can_call_llm_review: bool = False

    # Hard prohibitions.
    can_promote_model: bool = False
    can_export_model: bool = False
    can_mutate_best_model_keeper: bool = False
    can_write_registry: bool = False

    # Requirements.
    requires_stage_3_unlocked: bool = False
    requires_redaction: bool = False
    requires_fold_safe_validation: bool = False
    requires_ablation: bool = False
    requires_candidate_predictions: bool = False
    requires_dependency: Optional[str] = None
    disabled_branch: Optional[str] = None

    # Outputs.
    expected_outputs: List[str] = field(default_factory=list)
    artifacts_to_write: List[str] = field(default_factory=list)
    trace_events_to_write: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ToolRouteDecision:
    """Result of routing one tool."""

    tool_name: str
    stage: StageName
    decision: ToolDecision
    confidence: float
    reason: str
    expected_gain: float = 0.0
    expected_cost: ToolCost = ToolCost.LOW
    risk_level: ToolRisk = ToolRisk.LOW
    skip_reason: Optional[ToolSkipReason] = None
    warnings: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)
    artifacts_to_write: List[str] = field(default_factory=list)
    new_hypotheses: List[JsonDict] = field(default_factory=list)
    trace_events_to_write: List[str] = field(default_factory=list)
    can_promote_model: bool = False
    can_export_model: bool = False
    can_mutate_best_model_keeper: bool = False
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


class ToolRegistry:
    """Simple in-memory registry for Brain V2 tool specs."""

    def __init__(self, specs: Optional[Iterable[ToolSpec]] = None) -> None:
        self._specs: Dict[str, ToolSpec] = {}
        for spec in specs or []:
            self.register(spec)

    def register(self, spec: ToolSpec) -> None:
        validate_tool_spec(spec)
        self._specs[spec.tool_name] = spec

    def get(self, tool_name: str) -> Optional[ToolSpec]:
        return self._specs.get(tool_name)

    def require(self, tool_name: str) -> ToolSpec:
        spec = self.get(tool_name)
        if spec is None:
            raise KeyError(f"Unknown tool: {tool_name}")
        return spec

    def all_specs(self) -> List[ToolSpec]:
        return list(self._specs.values())

    def names(self) -> List[str]:
        return sorted(self._specs)

    def by_stage(self, stage: StageName) -> List[ToolSpec]:
        return [spec for spec in self._specs.values() if spec.stage == stage]

    def by_category(self, category: ToolCategory) -> List[ToolSpec]:
        return [spec for spec in self._specs.values() if spec.category == category]

    def to_dict(self) -> JsonDict:
        return {
            "tool_count": len(self._specs),
            "tools": [spec.to_dict() for spec in self.all_specs()],
        }

    def route_tools(self, context: Mapping[str, Any]) -> List[ToolRouteDecision]:
        """
        Deterministically route all tools for a safe first-pass plan.

        This helper is intentionally conservative. It selects obvious cheap
        tools and skips/defer risky tools until stronger evidence exists.
        """

        stage = StageName(str(context.get("stage", StageName.CROSS_STAGE.value)))
        decisions: List[ToolRouteDecision] = []

        for spec in self.all_specs():
            if spec.stage not in {stage, StageName.CROSS_STAGE}:
                continue
            decisions.append(route_tool(spec, context))

        return decisions


def validate_confidence(confidence: float) -> None:
    if not isinstance(confidence, (float, int)):
        raise TypeError("confidence must be numeric")
    if confidence < 0.0 or confidence > 1.0:
        raise ValueError("confidence must be between 0.0 and 1.0")


def validate_tool_spec(spec: ToolSpec) -> None:
    """Validate static tool spec safety."""

    if not spec.tool_name:
        raise ValueError("tool_name is required")

    if spec.can_promote_model:
        raise ValueError(f"{spec.tool_name} cannot promote models directly")

    if spec.can_export_model:
        raise ValueError(f"{spec.tool_name} cannot export models directly")

    if spec.can_mutate_best_model_keeper:
        raise ValueError(f"{spec.tool_name} cannot mutate BestModelKeeper directly")

    if spec.can_write_registry:
        raise ValueError(f"{spec.tool_name} cannot write registry directly")

    if spec.can_use_external_search and not spec.requires_redaction:
        raise ValueError(f"{spec.tool_name} uses search but does not require redaction")

    if spec.can_add_features and not spec.requires_ablation:
        raise ValueError(f"{spec.tool_name} adds features but does not require ablation")


def validate_route_decision(decision: ToolRouteDecision) -> None:
    if not decision.tool_name:
        raise ValueError("tool_name is required")
    validate_confidence(decision.confidence)

    if decision.can_promote_model:
        raise ValueError("tool route decision cannot promote models")

    if decision.can_export_model:
        raise ValueError("tool route decision cannot export models")

    if decision.can_mutate_best_model_keeper:
        raise ValueError("tool route decision cannot mutate BestModelKeeper")


def _truthy(context: Mapping[str, Any], key: str) -> bool:
    return bool(context.get(key, False))


def _stage_3_unlocked(context: Mapping[str, Any]) -> bool:
    return bool(context.get("stage_3_unlocked", False))


def _search_enabled(context: Mapping[str, Any]) -> bool:
    return bool(context.get("search_enabled", False))


def _redaction_passed(context: Mapping[str, Any]) -> bool:
    return bool(context.get("redaction_passed", False))


def _dependency_available(context: Mapping[str, Any], dependency: Optional[str]) -> bool:
    if not dependency:
        return True
    available = context.get("available_dependencies", {}) or {}
    if isinstance(available, Mapping):
        return bool(available.get(dependency, False))
    return False


def route_tool(spec: ToolSpec, context: Mapping[str, Any]) -> ToolRouteDecision:
    """
    Route one tool using conservative safety rules.

    Context is expected to contain privacy-safe aggregate fields only.
    """

    # Unsupported/missing implementation.
    if not spec.implemented:
        return _skip(
            spec,
            reason="Tool is registered but not implemented.",
            skip_reason=ToolSkipReason.UNSUPPORTED,
            confidence=0.98,
        )

    # Disabled modality.
    disabled_branches = set(str(x) for x in context.get("disabled_branches", []) or [])
    if spec.disabled_branch and spec.disabled_branch in disabled_branches:
        return _skip(
            spec,
            reason=f"{spec.disabled_branch} branch is disabled.",
            skip_reason=ToolSkipReason.DISABLED_MODALITY,
            confidence=0.98,
            warnings=[f"Disabled branch blocked: {spec.disabled_branch}"],
        )

    # Dependency check.
    if not _dependency_available(context, spec.requires_dependency):
        return _skip(
            spec,
            reason=f"Missing optional dependency: {spec.requires_dependency}",
            skip_reason=ToolSkipReason.DEPENDENCY_MISSING,
            confidence=0.96,
            warnings=[f"Dependency missing: {spec.requires_dependency}"],
        )

    # Stage 3 gate.
    if spec.requires_stage_3_unlocked and not _stage_3_unlocked(context):
        return _skip(
            spec,
            reason="Stage 3 is locked. Advanced tools cannot run yet.",
            skip_reason=ToolSkipReason.STAGE_LOCKED,
            confidence=0.97,
            warnings=["Stage 3 gate conditions are not met."],
        )

    # Search/redaction safety.
    if spec.can_use_external_search:
        if not _search_enabled(context):
            return _skip(
                spec,
                reason="Search is disabled.",
                skip_reason=ToolSkipReason.PRIVACY_BLOCKED,
                confidence=0.99,
                warnings=["No external search was performed."],
            )
        if spec.requires_redaction and not _redaction_passed(context):
            return _skip(
                spec,
                reason="Search requires redaction pass first.",
                skip_reason=ToolSkipReason.PRIVACY_BLOCKED,
                confidence=0.99,
                warnings=["SearchRedactionTool must pass before search."],
            )

    # Stage-specific obvious selections.
    selected_reason = _selection_reason(spec, context)
    if selected_reason:
        return _select(spec, reason=selected_reason)

    # Conservative default.
    return _defer(
        spec,
        reason="No strong evidence to run this tool now.",
        confidence=0.72,
    )


def _selection_reason(spec: ToolSpec, context: Mapping[str, Any]) -> Optional[str]:
    """Return a selection reason if the tool should clearly run."""

    tool = spec.tool_name

    if tool == "TargetSemanticsRepairTool":
        if not bool(context.get("target_valid", True)) or _truthy(context, "target_missing_values"):
            return "Target validity or missing target evidence requires target semantics repair."

    if tool == "LeakageInvestigatorTool":
        leakage_risk = str(context.get("leakage_risk", "unknown")).lower()
        if leakage_risk in {"medium", "high", "critical", "unknown"} or _truthy(context, "id_like_columns_present"):
            return "Leakage risk or ID-like columns require investigation."

    if tool == "DatasetDomainDetectiveTool":
        if str(context.get("domain", "unknown")).lower() in {"unknown", "uncertain", ""}:
            return "Domain is uncertain; domain detective can improve feature hypotheses."

    if tool == "MissingnessMechanismTool":
        missingness_level = str(context.get("missingness_level", "none")).lower()
        if missingness_level not in {"none", "low"}:
            return "Missingness level is non-trivial and needs strategy."

    if tool == "CategoricalEncodingDecisionTool":
        if _truthy(context, "categorical_columns_present") or _truthy(context, "high_cardinality_present"):
            return "Categorical/high-cardinality columns require encoding strategy."

    if tool == "KBRetrievalStrategistTool":
        if bool(context.get("kb_enabled", True)):
            return "KB guidance is enabled and should be retrieved for stage planning."

    if tool == "ValidationStrategyTool":
        if not bool(context.get("validation_strategy_selected", False)) or not bool(context.get("validation_reliable", True)):
            return "Validation strategy must be selected or repaired before trusting scores."

    if tool == "ClassicalPortfolioTool":
        if StageName(str(context.get("stage", StageName.CROSS_STAGE.value))) == StageName.STAGE_2_MODELING:
            return "Stage 2 requires classical/tabular model portfolio planning."

    if tool == "HPOBudgetCommanderTool":
        if _truthy(context, "hpo_needed") or int(context.get("evaluated_candidates", 0) or 0) > 0:
            return "Bounded HPO budget planning is needed."

    if tool == "ModelComparisonReporterTool":
        if int(context.get("evaluated_candidates", 0) or 0) > 0:
            return "Candidate evidence exists and must be compared honestly."

    if tool == "Stage3GatekeeperTool":
        if _stage_3_unlocked(context):
            return "Stage 3 is unlocked and gate evidence should be recorded."

    if tool == "ProtectedNeuralLabTool":
        if _stage_3_unlocked(context):
            return "Stage 3 is unlocked; protected neural fallback may be tested safely."

    if tool == "GodSupervisorTool":
        return "Supervisor decision should be recorded at loop or stage boundaries."

    if tool == "EvidenceLedgerAuditTool":
        return "Evidence ledger should be auditable before final reporting/export."

    if tool == "ToolDecisionReporterTool":
        return "Every run needs visible selected/skipped/deferred tool decisions."

    return None


def _select(spec: ToolSpec, *, reason: str) -> ToolRouteDecision:
    decision = ToolRouteDecision(
        tool_name=spec.tool_name,
        stage=spec.stage,
        decision=ToolDecision.SELECT,
        confidence=0.86,
        reason=reason,
        expected_gain=0.01,
        expected_cost=spec.cost,
        risk_level=spec.risk,
        warnings=[],
        risk_flags=list(spec.risk_flags),
        artifacts_to_write=list(spec.artifacts_to_write),
        trace_events_to_write=["tool_selected", *spec.trace_events_to_write],
        can_promote_model=False,
        can_export_model=False,
        can_mutate_best_model_keeper=False,
    )
    validate_route_decision(decision)
    return decision


def _skip(
    spec: ToolSpec,
    *,
    reason: str,
    skip_reason: ToolSkipReason,
    confidence: float,
    warnings: Optional[List[str]] = None,
) -> ToolRouteDecision:
    decision = ToolRouteDecision(
        tool_name=spec.tool_name,
        stage=spec.stage,
        decision=ToolDecision.SKIP,
        confidence=confidence,
        reason=reason,
        expected_gain=0.0,
        expected_cost=spec.cost,
        risk_level=spec.risk,
        skip_reason=skip_reason,
        warnings=warnings or [],
        risk_flags=list(spec.risk_flags),
        artifacts_to_write=[],
        trace_events_to_write=["tool_skipped"],
    )
    validate_route_decision(decision)
    return decision


def _defer(spec: ToolSpec, *, reason: str, confidence: float) -> ToolRouteDecision:
    decision = ToolRouteDecision(
        tool_name=spec.tool_name,
        stage=spec.stage,
        decision=ToolDecision.DEFER,
        confidence=confidence,
        reason=reason,
        expected_gain=0.0,
        expected_cost=spec.cost,
        risk_level=spec.risk,
        warnings=[],
        risk_flags=list(spec.risk_flags),
        artifacts_to_write=[],
        trace_events_to_write=["tool_deferred"],
    )
    validate_route_decision(decision)
    return decision


def make_default_tool_specs() -> List[ToolSpec]:
    """Create default Brain V2 tool specs."""

    return [
        # Stage 1 tools.
        ToolSpec(
            tool_name="TargetSemanticsRepairTool",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=ToolCategory.DATA_REASONING,
            description="Checks target validity, missing target rows, task type, and repair needs.",
            artifacts_to_write=["target_semantics_report.json"],
            trace_events_to_write=["target_semantics_checked"],
        ),
        ToolSpec(
            tool_name="LeakageInvestigatorTool",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=ToolCategory.SAFETY,
            description="Detects leakage risks and creates ablation hypotheses.",
            risk=ToolRisk.MEDIUM,
            artifacts_to_write=["leakage_investigation_report.json"],
            trace_events_to_write=["leakage_checked"],
            risk_flags=["must_ablate_not_blind_drop"],
        ),
        ToolSpec(
            tool_name="DatasetDomainDetectiveTool",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=ToolCategory.DATA_REASONING,
            description="Detects domain clues from safe metadata and column themes.",
            artifacts_to_write=["domain_detection_report.json"],
            trace_events_to_write=["domain_detected"],
        ),
        ToolSpec(
            tool_name="MissingnessMechanismTool",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=ToolCategory.DATA_REASONING,
            description="Analyzes missingness mechanism and missingness feature strategy.",
            artifacts_to_write=["missingness_strategy_report.json"],
            trace_events_to_write=["missingness_checked"],
        ),
        ToolSpec(
            tool_name="CategoricalEncodingDecisionTool",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=ToolCategory.FEATURE_ENGINEERING,
            description="Chooses encoding strategy for categorical/high-cardinality features.",
            risk=ToolRisk.MEDIUM,
            requires_fold_safe_validation=True,
            artifacts_to_write=["categorical_encoding_decision_report.json"],
            trace_events_to_write=["categorical_encoding_planned"],
            risk_flags=["target_encoding_must_be_fold_safe"],
        ),
        ToolSpec(
            tool_name="RelationshipMiningTool",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=ToolCategory.FEATURE_ENGINEERING,
            description="Suggests bounded interaction/relationship feature hypotheses.",
            cost=ToolCost.MEDIUM,
            risk=ToolRisk.MEDIUM,
            can_add_features=True,
            requires_ablation=True,
            artifacts_to_write=["relationship_mining_report.json"],
            trace_events_to_write=["relationship_hypotheses_created"],
            risk_flags=["feature_explosion_cap_required", "must_ablate_against_baseline"],
        ),
        ToolSpec(
            tool_name="SearchRedactionTool",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=ToolCategory.SEARCH,
            description="Builds privacy-safe context before any external search.",
            artifacts_to_write=["search_redaction_report.json"],
            trace_events_to_write=["search_redaction_checked"],
        ),
        ToolSpec(
            tool_name="KBRetrievalStrategistTool",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=ToolCategory.DATA_REASONING,
            description="Selects KB cards/method guidance for the current stage.",
            artifacts_to_write=["kb_retrieval_plan.json"],
            trace_events_to_write=["kb_query_planned"],
        ),
        ToolSpec(
            tool_name="PhysicsMathTool",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=ToolCategory.FEATURE_ENGINEERING,
            description="Creates bounded physics/math tabular features when strong domain evidence exists.",
            cost=ToolCost.LOW,
            risk=ToolRisk.MEDIUM,
            can_add_features=True,
            requires_ablation=True,
            artifacts_to_write=["physics_math_feature_report.json"],
            trace_events_to_write=["physics_math_features_planned"],
            risk_flags=["must_ablate_against_raw_baseline"],
        ),

        # Stage 2 tools.
        ToolSpec(
            tool_name="ValidationStrategyTool",
            stage=StageName.STAGE_2_MODELING,
            category=ToolCategory.VALIDATION,
            description="Chooses or repairs validation strategy before candidate comparison.",
            artifacts_to_write=["validation_strategy_report.json"],
            trace_events_to_write=["validation_strategy_selected"],
        ),
        ToolSpec(
            tool_name="ClassicalPortfolioTool",
            stage=StageName.STAGE_2_MODELING,
            category=ToolCategory.MODELING,
            description="Plans classical/tabular model family portfolio.",
            can_train_model=True,
            cost=ToolCost.MEDIUM,
            artifacts_to_write=["classical_portfolio_plan.json"],
            trace_events_to_write=["model_portfolio_planned"],
        ),
        ToolSpec(
            tool_name="HPOBudgetCommanderTool",
            stage=StageName.STAGE_2_MODELING,
            category=ToolCategory.HPO,
            description="Allocates bounded HPO budget with valid parameter guards.",
            cost=ToolCost.MEDIUM,
            risk=ToolRisk.MEDIUM,
            artifacts_to_write=["hpo_budget_plan.json"],
            trace_events_to_write=["hpo_budget_planned"],
            risk_flags=["invalid_combo_guards_required", "preserve_family_diversity"],
        ),
        ToolSpec(
            tool_name="ImbalanceThresholdTool",
            stage=StageName.STAGE_2_MODELING,
            category=ToolCategory.MODELING,
            description="Plans imbalance handling and validation-safe threshold review.",
            risk=ToolRisk.MEDIUM,
            requires_fold_safe_validation=True,
            artifacts_to_write=["imbalance_threshold_report.json"],
            trace_events_to_write=["imbalance_strategy_planned"],
        ),
        ToolSpec(
            tool_name="FeatureAblationSelectionTool",
            stage=StageName.STAGE_2_MODELING,
            category=ToolCategory.ABLATION,
            description="Plans feature ablations and safe feature selection.",
            cost=ToolCost.MEDIUM,
            risk=ToolRisk.MEDIUM,
            requires_ablation=True,
            artifacts_to_write=["feature_ablation_report.json"],
            trace_events_to_write=["feature_ablation_planned"],
            risk_flags=["selection_must_be_train_fold_only"],
        ),
        ToolSpec(
            tool_name="ErrorForensicsTool",
            stage=StageName.STAGE_2_MODELING,
            category=ToolCategory.RECOVERY,
            description="Analyzes candidate errors and suggests loopback/recovery causes.",
            artifacts_to_write=["error_forensics_report.json"],
            trace_events_to_write=["error_forensics_created"],
        ),
        ToolSpec(
            tool_name="EnsemblePromotionPolicyTool",
            stage=StageName.STAGE_2_MODELING,
            category=ToolCategory.MODELING,
            description="Checks whether ensemble attempts are validation-safe.",
            cost=ToolCost.MEDIUM,
            risk=ToolRisk.MEDIUM,
            requires_candidate_predictions=True,
            artifacts_to_write=["ensemble_policy_report.json"],
            trace_events_to_write=["ensemble_policy_checked"],
            risk_flags=["stacking_must_be_oof_safe"],
        ),
        ToolSpec(
            tool_name="ModelComparisonReporterTool",
            stage=StageName.STAGE_2_MODELING,
            category=ToolCategory.REPORTING,
            description="Writes honest model comparison including lower-scoring candidates.",
            artifacts_to_write=["model_comparison_report.json"],
            trace_events_to_write=["model_comparison_written"],
        ),

        # Stage 3 tools.
        ToolSpec(
            tool_name="Stage3GatekeeperTool",
            stage=StageName.STAGE_3_ADVANCED_LAB,
            category=ToolCategory.ADVANCED_LAB,
            description="Records and validates Stage 3 gate evidence.",
            requires_stage_3_unlocked=True,
            artifacts_to_write=["stage_3_gate_report.json"],
            trace_events_to_write=["stage_3_gate_checked"],
        ),
        ToolSpec(
            tool_name="ProtectedNeuralLabTool",
            stage=StageName.STAGE_3_ADVANCED_LAB,
            category=ToolCategory.ADVANCED_LAB,
            description="Runs protected tabular neural candidate only after Stage 3 unlock.",
            implemented=True,
            cost=ToolCost.HIGH,
            risk=ToolRisk.HIGH,
            can_train_model=True,
            requires_stage_3_unlocked=True,
            artifacts_to_write=["protected_neural_lab_report.json"],
            trace_events_to_write=["protected_neural_candidate_planned"],
            risk_flags=["protected_candidate", "must_train", "cannot_demote_keeper"],
        ),
        ToolSpec(
            tool_name="AdvancedTabularAdapterTool",
            stage=StageName.STAGE_3_ADVANCED_LAB,
            category=ToolCategory.ADVANCED_LAB,
            description="Routes optional advanced tabular adapters if dependencies exist.",
            cost=ToolCost.HIGH,
            risk=ToolRisk.HIGH,
            can_train_model=True,
            requires_stage_3_unlocked=True,
            artifacts_to_write=["stage_3_adapter_status.json"],
            trace_events_to_write=["advanced_adapter_checked"],
        ),
        ToolSpec(
            tool_name="ResearchToExecutableHypothesisTool",
            stage=StageName.STAGE_3_ADVANCED_LAB,
            category=ToolCategory.SEARCH,
            description="Converts privacy-safe research results into bounded hypotheses.",
            risk=ToolRisk.MEDIUM,
            requires_stage_3_unlocked=True,
            requires_redaction=True,
            artifacts_to_write=["research_hypotheses_report.json"],
            trace_events_to_write=["research_hypothesis_created"],
        ),
        ToolSpec(
            tool_name="Stage3SearchAgentTool",
            stage=StageName.STAGE_3_ADVANCED_LAB,
            category=ToolCategory.SEARCH,
            description="Runs privacy-safe external search when enabled and redacted.",
            cost=ToolCost.MEDIUM,
            risk=ToolRisk.HIGH,
            can_use_external_search=True,
            requires_stage_3_unlocked=True,
            requires_redaction=True,
            artifacts_to_write=["stage_3_search_report.json"],
            trace_events_to_write=["stage_3_search_completed"],
            risk_flags=["never_execute_internet_code", "research_is_not_proof"],
        ),
        ToolSpec(
            tool_name="HermesStage3ReviewTool",
            stage=StageName.STAGE_3_ADVANCED_LAB,
            category=ToolCategory.ADVANCED_LAB,
            description="Optional LLM/Hermes review-only guidance with privacy-safe input.",
            cost=ToolCost.MEDIUM,
            risk=ToolRisk.MEDIUM,
            can_call_llm_review=True,
            requires_stage_3_unlocked=True,
            requires_redaction=True,
            artifacts_to_write=["hermes_stage_3_review.json"],
            trace_events_to_write=["hermes_review_completed"],
            risk_flags=["review_only", "cannot_mutate_state"],
        ),
        ToolSpec(
            tool_name="StrongerHPORetryTool",
            stage=StageName.STAGE_3_ADVANCED_LAB,
            category=ToolCategory.HPO,
            description="Runs stronger bounded HPO retry for promising Stage 2 families.",
            cost=ToolCost.HIGH,
            risk=ToolRisk.MEDIUM,
            requires_stage_3_unlocked=True,
            artifacts_to_write=["stage_3_stronger_hpo_retry_report.json"],
            trace_events_to_write=["stage_3_hpo_retry_planned"],
            risk_flags=["retry_only_promising_families"],
        ),
        ToolSpec(
            tool_name="CalibrationUncertaintyTool",
            stage=StageName.STAGE_3_ADVANCED_LAB,
            category=ToolCategory.MODELING,
            description="Plans validation-safe calibration/uncertainty review for classification.",
            cost=ToolCost.MEDIUM,
            risk=ToolRisk.MEDIUM,
            requires_stage_3_unlocked=True,
            requires_fold_safe_validation=True,
            artifacts_to_write=["calibration_uncertainty_report.json"],
            trace_events_to_write=["calibration_review_planned"],
        ),

        # Cross-stage tools.
        ToolSpec(
            tool_name="GodSupervisorTool",
            stage=StageName.CROSS_STAGE,
            category=ToolCategory.SUPERVISION,
            description="Advisory stage transition supervisor.",
            artifacts_to_write=["god_supervisor_decisions.json"],
            trace_events_to_write=["god_supervisor_decision"],
        ),
        ToolSpec(
            tool_name="EvidenceLedgerAuditTool",
            stage=StageName.CROSS_STAGE,
            category=ToolCategory.SAFETY,
            description="Audits evidence ledger completeness before final report/export.",
            artifacts_to_write=["evidence_ledger_audit.json"],
            trace_events_to_write=["evidence_ledger_audited"],
        ),
        ToolSpec(
            tool_name="ProjectMemoryCuratorTool",
            stage=StageName.CROSS_STAGE,
            category=ToolCategory.MEMORY,
            description="Writes safe aggregate project memory after a run.",
            artifacts_to_write=["project_memory_update.json"],
            trace_events_to_write=["project_memory_curated"],
        ),
        ToolSpec(
            tool_name="ToolDecisionReporterTool",
            stage=StageName.CROSS_STAGE,
            category=ToolCategory.REPORTING,
            description="Writes selected/skipped/deferred tool decision report.",
            artifacts_to_write=["brain_v2_tool_decisions.json"],
            trace_events_to_write=["tool_decision_report_written"],
        ),
        ToolSpec(
            tool_name="ReportNarratorTool",
            stage=StageName.CROSS_STAGE,
            category=ToolCategory.REPORTING,
            description="Creates final honest Brain V2 run report.",
            artifacts_to_write=["brain_v2_final_report.md"],
            trace_events_to_write=["final_report_written"],
        ),
        *_make_local_capability_tool_specs(),
    ]


def _make_local_capability_tool_specs() -> List[ToolSpec]:
    """Register local terminal capability tools as metadata-only descriptors."""

    specs: List[ToolSpec] = []
    for entry in get_local_capability_catalog():
        risk = ToolRisk.HIGH if entry["execution_mode"] == "approval_gated_gateway" else ToolRisk.MEDIUM
        specs.append(
            ToolSpec(
                tool_name=str(entry["tool_name"]),
                stage=StageName.CROSS_STAGE,
                category=ToolCategory.SAFETY,
                description=(
                    f"Local capability catalog entry for {entry['capability_group']} "
                    f"({entry['execution_mode']}); metadata-only until explicit approval wiring exists."
                ),
                implemented=True,
                cost=ToolCost.LOW,
                risk=risk,
                requires_stage_3_unlocked=False,
                requires_redaction=True,
                artifacts_to_write=[str(entry["artifact_name"])],
                trace_events_to_write=["local_capability_tool_registered"],
                risk_flags=[
                    "local_capability_catalog",
                    str(entry["execution_mode"]),
                    "no_auto_execution",
                    "approval_required" if entry["requires_user_approval"] else "planning_or_read_only",
                    "stage_3_gate_required_for_advanced_actions"
                    if entry["requires_stage_3_gate_for_advanced_actions"]
                    else "stage_3_gate_not_required_for_read_only_use",
                    "BestModelKeeper only",
                ],
            )
        )
    return specs


def make_default_tool_registry() -> ToolRegistry:
    """Create default Brain V2 tool registry."""

    return ToolRegistry(make_default_tool_specs())


def route_default_tools(context: Mapping[str, Any]) -> List[JsonDict]:
    """Route default tools and return JSON-safe decisions."""

    registry = make_default_tool_registry()
    return [decision.to_dict() for decision in registry.route_tools(context)]


__all__ = [
    "JsonDict",
    "ToolCategory",
    "ToolCost",
    "ToolDecision",
    "ToolRegistry",
    "ToolRisk",
    "ToolRouteDecision",
    "ToolSkipReason",
    "ToolSpec",
    "make_default_tool_registry",
    "make_default_tool_specs",
    "route_default_tools",
    "route_tool",
    "validate_route_decision",
    "validate_tool_spec",
]
