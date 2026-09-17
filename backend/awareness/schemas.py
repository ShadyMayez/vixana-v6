from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


def _safe_dict(value: dict[str, Any] | None = None) -> dict[str, Any]:
    return dict(value or {})


@dataclass
class CurrentAnchorState:
    anchor_model_family: str = ""
    anchor_model_name: str = ""
    anchor_metric_name: str = ""
    anchor_score: float | None = None
    anchor_threshold: float | None = None
    anchor_calibrated: bool = False
    anchor_validation_strategy: str = ""
    anchor_artifact_ref: str = ""
    is_strong_anchor: bool = False
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DatasetPersonality:
    task_type: str = "unknown"
    row_count_bucket: str = "unknown"
    feature_count_bucket: str = "unknown"
    missingness_level: str = "unknown"
    categorical_level: str = "unknown"
    high_cardinality_level: str = "unknown"
    imbalance_level: str = "unknown"
    noise_risk: str = "unknown"
    overfit_risk: str = "unknown"
    linear_anchor_suitability: str = "unknown"
    tree_model_suitability: str = "unknown"
    neural_suitability: str = "unknown"
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunWeaknessProfile:
    primary_weakness: str = "unknown"
    secondary_weaknesses: list[str] = field(default_factory=list)
    failed_paths: list[str] = field(default_factory=list)
    repeated_paths: list[str] = field(default_factory=list)
    promising_paths: list[str] = field(default_factory=list)
    calibration_needed: bool = False
    threshold_tuning_needed: bool = False
    data_repair_needed: bool = False
    feature_noise_risk: bool = False
    complexity_overuse_risk: bool = False
    stage3_candidate_needed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BudgetAwarenessState:
    budget_level: str = "unknown"
    max_rounds: int = 0
    current_round: int = 0
    runtime_seconds: float = 0.0
    budget_remaining_ratio: float = 1.0
    cost_pressure: str = "low"
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TaskAwarenessContext:
    run_id: str
    stage: str
    task_type: str
    target_metric: str
    target_score: float | None = None
    current_anchor: CurrentAnchorState = field(default_factory=CurrentAnchorState)
    dataset_personality: DatasetPersonality = field(default_factory=DatasetPersonality)
    weakness_profile: RunWeaknessProfile = field(default_factory=RunWeaknessProfile)
    budget_state: BudgetAwarenessState = field(default_factory=BudgetAwarenessState)
    threshold_optimization: dict[str, Any] = field(default_factory=dict)
    calibration_summary: dict[str, Any] = field(default_factory=dict)
    model_history: list[dict[str, Any]] = field(default_factory=list)
    feature_history: list[dict[str, Any]] = field(default_factory=list)
    failure_modes: list[str] = field(default_factory=list)
    boostables: list[dict[str, Any]] = field(default_factory=list)
    memory_hints: list[dict[str, Any]] = field(default_factory=list)
    stage3_evidence: dict[str, Any] = field(default_factory=dict)
    loop_governor_evidence: dict[str, Any] = field(default_factory=dict)
    supervisor_summary: dict[str, Any] = field(default_factory=dict)
    recovery_summary: dict[str, Any] = field(default_factory=dict)
    artifacts: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "current_anchor": self.current_anchor.to_dict(),
            "dataset_personality": self.dataset_personality.to_dict(),
            "weakness_profile": self.weakness_profile.to_dict(),
            "budget_state": self.budget_state.to_dict(),
            "threshold_optimization": _safe_dict(self.threshold_optimization),
            "calibration_summary": _safe_dict(self.calibration_summary),
            "stage3_evidence": _safe_dict(self.stage3_evidence),
            "loop_governor_evidence": _safe_dict(self.loop_governor_evidence),
            "supervisor_summary": _safe_dict(self.supervisor_summary),
            "recovery_summary": _safe_dict(self.recovery_summary),
            "artifacts": _safe_dict(self.artifacts),
        }


@dataclass
class AgentAwarenessRequest:
    run_id: str
    agent_name: str
    agent_role: str
    proposed_action: str
    proposed_stage: str
    expected_gain: str
    estimated_cost: str
    evidence_refs: list[str] = field(default_factory=list)
    current_anchor_summary: dict[str, Any] = field(default_factory=dict)
    dataset_personality_summary: dict[str, Any] = field(default_factory=dict)
    previous_failures_summary: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AgentAwarenessDecision:
    run_id: str
    agent_name: str
    proposed_action: str
    decision: str
    allowed: bool
    priority: str
    budget_level: str
    reason: str
    weakness_being_fixed: str
    required_evidence_before_action: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    redirect_action: str = ""
    artifact_refs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TeamAgentProposal:
    agent_name: str
    agent_role: str
    action: str
    claim: str
    recommended_action: str = ""
    target_model_family: str = ""
    target_template_id: str = ""
    evidence_refs: list[str] = field(default_factory=list)
    artifact_refs: list[str] = field(default_factory=list)
    expected_gain: float = 0.0
    risk: str = "medium"
    cost: str = "medium"
    preconditions: list[str] = field(default_factory=list)
    blocked_actions: list[str] = field(default_factory=list)
    stop_rule: str = ""
    allowed: bool = True
    source: str = "deterministic"
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TeamConsensusDecision:
    run_id: str
    status: str = "not_available"
    decision: str = ""
    recommended_next_action: str = ""
    recommended_actions: list[str] = field(default_factory=list)
    blocked_actions: list[str] = field(default_factory=list)
    blocked_model_families: list[str] = field(default_factory=list)
    action_queue: list[dict[str, Any]] = field(default_factory=list)
    selected_proposal: dict[str, Any] = field(default_factory=dict)
    supporting_proposals: list[dict[str, Any]] = field(default_factory=list)
    dissenting_proposals: list[dict[str, Any]] = field(default_factory=list)
    missing_evidence: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    confidence: float = 0.0
    llm_used: bool = False
    fallback_used: bool = True
    stop_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CodingAgentStatus:
    status: str = "not_requested"
    dev_mode_enabled: bool = False
    allowed: bool = False
    worktree_path: str = ""
    report_path: str = ""
    diff_path: str = ""
    plan_path: str = ""
    stop_reason: str = ""
    warnings: list[str] = field(default_factory=list)
    executed_tests: list[dict[str, Any]] = field(default_factory=list)
    patch_intent_count: int = 0
    mutated_live_repo: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BigAwarenessBoard:
    run_id: str
    stage: str
    status: str = "ready"
    task_type: str = "unknown"
    target_metric: str = "unknown"
    target_score: float | None = None
    trusted_best_score: float = 0.0
    trusted_best_model: str = ""
    raw_best_score: float = 0.0
    raw_best_model: str = ""
    current_anchor: dict[str, Any] = field(default_factory=dict)
    dataset_personality: dict[str, Any] = field(default_factory=dict)
    weakness_profile: dict[str, Any] = field(default_factory=dict)
    budget_state: dict[str, Any] = field(default_factory=dict)
    model_history: list[dict[str, Any]] = field(default_factory=list)
    failure_modes: list[dict[str, Any]] = field(default_factory=list)
    stage3_evidence: dict[str, Any] = field(default_factory=dict)
    loop_governor_evidence: dict[str, Any] = field(default_factory=dict)
    hpo_status: dict[str, Any] = field(default_factory=dict)
    hpo_history: list[dict[str, Any]] = field(default_factory=list)
    available_tools: list[str] = field(default_factory=list)
    available_capabilities: dict[str, Any] = field(default_factory=dict)
    sanitized_artifacts: dict[str, Any] = field(default_factory=dict)
    blocked_model_families: list[str] = field(default_factory=list)
    recommended_model_families: list[str] = field(default_factory=list)
    evidence_summary: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TaskAwarenessDecision:
    run_id: str
    stage: str
    decision: str
    strategy_mode: str
    current_anchor_action: str
    next_best_action: str
    complexity_level_allowed: str
    model_breadth_allowed: str
    threshold_tuning_required: bool
    calibration_required: bool
    feature_expansion_allowed: bool
    search_allowed: bool
    stage3_gate_recommended: bool
    stop_recommended: bool
    reasons: list[str] = field(default_factory=list)
    blocked_actions: list[str] = field(default_factory=list)
    recommended_agents: list[str] = field(default_factory=list)
    artifacts_to_write: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    keeper_safety: dict[str, Any] = field(
        default_factory=lambda: {
            "promotion_rule": "BestModelKeeper only",
            "can_train_models": False,
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_scores": False,
            "can_mutate_best_model_keeper": False,
        }
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TaskAwarenessReport:
    context: TaskAwarenessContext
    decision: TaskAwarenessDecision
    skill_recommendations: list[dict[str, Any]] = field(default_factory=list)
    failure_mode_summary: list[dict[str, Any]] = field(default_factory=list)
    evidence_summary: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    llm_metadata: dict[str, Any] = field(default_factory=dict)
    big_awareness_board: dict[str, Any] = field(default_factory=dict)
    agent_proposals: list[dict[str, Any]] = field(default_factory=list)
    team_consensus: dict[str, Any] = field(default_factory=dict)
    god_supervisor_decision: dict[str, Any] = field(default_factory=dict)
    coding_agent_status: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "context": self.context.to_dict(),
            "decision": self.decision.to_dict(),
            "skill_recommendations": list(self.skill_recommendations),
            "failure_mode_summary": list(self.failure_mode_summary),
            "evidence_summary": list(self.evidence_summary),
            "warnings": list(self.warnings),
            "llm_metadata": dict(self.llm_metadata),
            "big_awareness_board": _safe_dict(self.big_awareness_board),
            "agent_proposals": list(self.agent_proposals),
            "team_consensus": _safe_dict(self.team_consensus),
            "god_supervisor_decision": _safe_dict(self.god_supervisor_decision),
            "coding_agent_status": _safe_dict(self.coding_agent_status),
        }


@dataclass
class GodSupervisorAwarenessBrief:
    run_id: str
    stage: str
    governor_decision: str
    strategy_mode: str
    current_anchor_state: dict[str, Any] = field(default_factory=dict)
    dataset_personality: dict[str, Any] = field(default_factory=dict)
    primary_weakness: str = ""
    recommended_next_action: str = ""
    blocked_actions: list[str] = field(default_factory=list)
    top_skill_hypotheses: list[dict[str, Any]] = field(default_factory=list)
    stage3_recommendation: dict[str, Any] = field(default_factory=dict)
    traffic_requirements: list[str] = field(default_factory=list)
    missing_evidence: list[str] = field(default_factory=list)
    keeper_safety: dict[str, Any] = field(
        default_factory=lambda: {
            "promotion_rule": "BestModelKeeper only",
            "can_train_models": False,
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_scores": False,
            "can_mutate_best_model_keeper": False,
        }
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AwarenessTraceEvent:
    event: str
    run_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AwarenessMemorySnapshot:
    run_id: str
    latest_decision: dict[str, Any] = field(default_factory=dict)
    latest_brief: dict[str, Any] = field(default_factory=dict)
    evidence_count: int = 0
    skill_registry_size: int = 0
    warnings: list[str] = field(default_factory=list)
    artifacts: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
