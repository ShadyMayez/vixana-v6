"""
Vixana Brain V2 runtime state schemas.

This module defines dependency-light state containers for the three-stage
Brain V2 runtime:

- Stage 1 Data Reasoning
- Stage 2 Modeling Lab
- Stage 3 Advanced Lab

The state objects are JSON-serializable and safe to persist into run artifacts.

Important safety rule:
This module stores evidence and summaries only. It must never directly mutate
scores, models, exports, registry records, or BestModelKeeper state.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional

try:
    from backend.brain.messages import StageName, to_json_safe, utc_now_iso
except Exception:  # pragma: no cover - fallback for isolated tooling
    from datetime import datetime, timezone

    class StageName(str, Enum):
        STAGE_1_DATA_REASONING = "stage_1_data_reasoning"
        STAGE_2_MODELING = "stage_2_modeling"
        STAGE_3_ADVANCED_LAB = "stage_3_advanced_lab"
        EVALUATION = "evaluation"
        EXPORT = "export"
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


class RuntimeDecision(str, Enum):
    """Canonical high-level Brain V2 runtime decisions."""

    CONTINUE_STAGE_1 = "continue_stage_1"
    CONTINUE_STAGE_2 = "continue_stage_2"
    LOOP_TO_STAGE_1 = "loop_to_stage_1"
    ENTER_STAGE_3 = "enter_stage_3"
    RUN_SEARCH = "run_search"
    REQUEST_MORE_HPO = "request_more_hpo"
    STOP_TARGET_MET = "stop_target_met"
    STOP_BUDGET_EXHAUSTED = "stop_budget_exhausted"
    STOP_DATA_INVALID = "stop_data_invalid"
    STOP_NO_SAFE_ACTION = "stop_no_safe_action"
    REQUEST_MORE_EVIDENCE = "request_more_evidence"


class CandidateStatus(str, Enum):
    """Candidate lifecycle status."""

    PLANNED = "planned"
    TRAINING = "training"
    SCORED = "scored"
    PROMOTED = "promoted"
    REJECTED_LOWER_THAN_BEST = "rejected_lower_than_best"
    TRAINED_NOT_PROMOTED = "trained_not_promoted"
    FAILED = "failed"
    SKIPPED = "skipped"


class ToolDecisionStatus(str, Enum):
    """Tool decision status."""

    SELECT = "select"
    SKIP = "skip"
    DEFER = "defer"
    FAILED = "failed"
    FINISHED = "finished"


class CapabilityType(str, Enum):
    """Capability source type."""

    TOOL = "tool"
    SKILL = "skill"
    KB_CARD = "kb_card"
    PROMPT = "prompt"
    MEMORY = "memory"
    SEARCH = "search"


@dataclass
class StageGateState:
    """State for Stage 3 gatekeeping."""

    checked: bool = False
    unlocked: bool = False
    locked_reason: Optional[str] = None
    transition_reason: Optional[str] = None
    enough_candidates: bool = False
    below_target: bool = False
    stuck_signal: bool = False
    stuck_signals: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass
class BudgetState:
    """Lightweight budget state for runtime decisions."""

    max_runtime_seconds: Optional[int] = None
    runtime_seconds: float = 0.0
    max_candidates: Optional[int] = None
    evaluated_candidates: int = 0
    max_stage_1_loops: int = 3
    max_stage_2_loops: int = 5
    max_stage_3_actions: int = 4
    stage_3_actions_used: int = 0
    notes: List[str] = field(default_factory=list)

    @property
    def runtime_exhausted(self) -> bool:
        if self.max_runtime_seconds is None:
            return False
        return self.runtime_seconds >= float(self.max_runtime_seconds)

    @property
    def candidate_budget_exhausted(self) -> bool:
        if self.max_candidates is None:
            return False
        return self.evaluated_candidates >= int(self.max_candidates)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass
class ProfileSummary:
    """Privacy-safe tabular profile summary."""

    task_type: Optional[str] = None
    n_rows: int = 0
    n_cols: int = 0
    target_col: Optional[str] = None
    target_valid: bool = True
    target_type: Optional[str] = None
    missingness_level: str = "unknown"
    leakage_risk: str = "unknown"
    duplicate_risk: str = "unknown"
    imbalance_ratio: Optional[float] = None
    domain: str = "unknown"
    numeric_columns_count: int = 0
    categorical_columns_count: int = 0
    high_cardinality_columns_count: int = 0
    disabled_branches: List[str] = field(
        default_factory=lambda: ["text", "image", "multimodal", "time_series"]
    )
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass
class CandidateRecord:
    """Summary for one model candidate."""

    candidate_id: str
    stage: StageName
    model_name: str
    family: str
    feature_strategy: str = "raw_baseline"
    status: CandidateStatus = CandidateStatus.PLANNED
    score: Optional[float] = None
    metric: Optional[str] = None
    accepted_by_keeper: bool = False
    reason: Optional[str] = None
    artifact_paths: List[str] = field(default_factory=list)
    hypothesis_id: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    risk_flags: List[str] = field(default_factory=list)

    def mark_scored(
        self,
        *,
        score: float,
        metric: str,
        accepted_by_keeper: bool,
        reason: str,
    ) -> None:
        """Record candidate score evidence without promoting directly."""

        self.score = float(score)
        self.metric = metric
        self.accepted_by_keeper = bool(accepted_by_keeper)
        self.reason = reason
        self.finished_at = utc_now_iso()

        if accepted_by_keeper:
            self.status = CandidateStatus.PROMOTED
        else:
            self.status = CandidateStatus.REJECTED_LOWER_THAN_BEST

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass
class ToolDecisionRecord:
    """Record explaining why a tool was selected, skipped, deferred, or failed."""

    capability_name: str
    capability_type: CapabilityType = CapabilityType.TOOL
    stage: StageName = StageName.CROSS_STAGE
    decision: ToolDecisionStatus = ToolDecisionStatus.SKIP
    confidence: float = 0.0
    reason: str = ""
    expected_gain: Optional[float] = None
    expected_cost: str = "unknown"
    risk_flags: List[str] = field(default_factory=list)
    skip_reason: Optional[str] = None
    artifact_path: Optional[str] = None
    trace_events: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass
class SkillMatchRecord:
    """Record for skill loading/matching decisions."""

    skill_name: str
    stage: StageName
    loaded: bool = False
    matched: bool = False
    selected: bool = False
    confidence: float = 0.0
    reason: str = ""
    mapped_tool_or_policy: Optional[str] = None
    skip_reason: Optional[str] = None
    trace_events: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass
class KBGUIDanceRecord:
    """Record for KB retrieval and guidance application."""

    card_id: str
    stage: StageName
    query: str
    selected: bool = False
    applied: bool = False
    confidence: float = 0.0
    reason: str = ""
    guidance_summary: str = ""
    skip_reason: Optional[str] = None
    trace_events: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass
class SearchState:
    """Privacy-safe external search state."""

    enabled: bool = False
    provider: str = "none"
    redaction_passed: bool = False
    redaction_blocked: bool = False
    blocked_reason: Optional[str] = None
    queries_built: int = 0
    sources_found: int = 0
    hypotheses_created: int = 0
    max_hypotheses: int = 2
    artifact_path: Optional[str] = None
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass
class SupervisorDecisionRecord:
    """Persistable God Supervisor decision."""

    decision_id: str
    run_id: str
    current_stage: StageName
    decision: RuntimeDecision
    confidence: float
    reason: str
    created_at: str = field(default_factory=utc_now_iso)
    transition_from: Optional[StageName] = None
    transition_to: Optional[StageName] = None
    transition_reason: Optional[str] = None
    evidence_ids: List[str] = field(default_factory=list)
    blocked_actions: List[JsonDict] = field(default_factory=list)
    next_action_plan: List[JsonDict] = field(default_factory=list)
    advisory_only_confirmation: JsonDict = field(
        default_factory=lambda: {
            "will_not_mutate_scores": True,
            "will_not_mutate_models": True,
            "will_not_export": True,
            "will_not_write_registry": True,
            "will_not_mutate_best_model_keeper": True,
        }
    )

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass
class BrainV2State:
    """
    Shared Brain V2 runtime state.

    This state is an evidence container, not an execution engine.
    """

    run_id: str
    current_stage: StageName = StageName.STAGE_1_DATA_REASONING
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    # Three-stage loop fields.
    stage_1_loop_count: int = 0
    stage_2_loop_count: int = 0
    stage_3_triggered: bool = False
    stage_transition_reason: Optional[str] = None
    god_supervisor_decision: Optional[str] = None

    # Target/score summaries. These mirror evidence only.
    target_score: Optional[float] = None
    best_score: Optional[float] = None
    best_model_name: Optional[str] = None
    score_gap: Optional[float] = None
    target_met: bool = False

    # Stage state.
    profile_summary: ProfileSummary = field(default_factory=ProfileSummary)
    budget_state: BudgetState = field(default_factory=BudgetState)
    stage_3_gate: StageGateState = field(default_factory=StageGateState)
    search_state: SearchState = field(default_factory=SearchState)

    # Evidence summaries.
    candidates: List[CandidateRecord] = field(default_factory=list)
    tool_decisions: List[ToolDecisionRecord] = field(default_factory=list)
    skill_matches: List[SkillMatchRecord] = field(default_factory=list)
    kb_guidance: List[KBGUIDanceRecord] = field(default_factory=list)
    supervisor_decisions: List[SupervisorDecisionRecord] = field(default_factory=list)

    # Runtime evidence.
    families_tried: List[str] = field(default_factory=list)
    feature_strategies_tried: List[str] = field(default_factory=list)
    recent_scores: List[float] = field(default_factory=list)
    plateau_detected: bool = False
    validation_reliable: bool = True
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    # Artifact references.
    trace_path: Optional[str] = None
    model_comparison_path: Optional[str] = None
    tool_decisions_path: Optional[str] = None
    supervisor_decisions_path: Optional[str] = None
    final_report_path: Optional[str] = None

    def touch(self) -> None:
        self.updated_at = utc_now_iso()

    @property
    def evaluated_candidates(self) -> int:
        return len(
            [
                c
                for c in self.candidates
                if c.status
                in {
                    CandidateStatus.SCORED,
                    CandidateStatus.PROMOTED,
                    CandidateStatus.REJECTED_LOWER_THAN_BEST,
                    CandidateStatus.TRAINED_NOT_PROMOTED,
                }
            ]
        )

    @property
    def families_tried_count(self) -> int:
        return len(set(self.families_tried))

    def recompute_score_gap(self) -> None:
        if self.target_score is None or self.best_score is None:
            self.score_gap = None
            self.target_met = False
            return
        self.score_gap = float(self.target_score) - float(self.best_score)
        self.target_met = self.best_score >= self.target_score

    def add_candidate(self, candidate: CandidateRecord) -> None:
        self.candidates.append(candidate)
        if candidate.family and candidate.family not in self.families_tried:
            self.families_tried.append(candidate.family)
        if candidate.feature_strategy and candidate.feature_strategy not in self.feature_strategies_tried:
            self.feature_strategies_tried.append(candidate.feature_strategy)
        if candidate.score is not None:
            self.recent_scores.append(float(candidate.score))
            self.budget_state.evaluated_candidates = self.evaluated_candidates
        self.touch()

    def add_tool_decision(self, decision: ToolDecisionRecord) -> None:
        self.tool_decisions.append(decision)
        self.touch()

    def add_skill_match(self, match: SkillMatchRecord) -> None:
        self.skill_matches.append(match)
        self.touch()

    def add_kb_guidance(self, guidance: KBGUIDanceRecord) -> None:
        self.kb_guidance.append(guidance)
        self.touch()

    def add_supervisor_decision(self, decision: SupervisorDecisionRecord) -> None:
        self.supervisor_decisions.append(decision)
        self.god_supervisor_decision = decision.decision.value
        self.stage_transition_reason = decision.transition_reason
        self.touch()

    def update_best_summary(
        self,
        *,
        best_score: Optional[float],
        best_model_name: Optional[str],
        target_score: Optional[float] = None,
    ) -> None:
        """
        Update evidence summary of current best.

        This does not promote a model. It only mirrors the state reported by
        BestModelKeeper or final model comparison artifacts.
        """

        if target_score is not None:
            self.target_score = float(target_score)
        if best_score is not None:
            self.best_score = float(best_score)
        if best_model_name is not None:
            self.best_model_name = str(best_model_name)
        self.recompute_score_gap()
        self.touch()

    def can_consider_stage_3(self) -> bool:
        """Return whether Stage 3 gate can be considered from state evidence."""

        below_target = (
            self.target_score is not None
            and self.best_score is not None
            and self.best_score < self.target_score
        )
        enough_candidates = self.evaluated_candidates >= 3
        stuck_signal = (
            self.plateau_detected
            or self.families_tried_count >= 3
            or self.stage_1_loop_count >= 1
            or self.stage_2_loop_count >= 2
        )
        return bool(enough_candidates and below_target and stuck_signal)

    def refresh_stage_3_gate(self) -> StageGateState:
        """Refresh Stage 3 gate summary from current evidence."""

        below_target = (
            self.target_score is not None
            and self.best_score is not None
            and self.best_score < self.target_score
        )
        enough_candidates = self.evaluated_candidates >= 3

        stuck_signals: List[str] = []
        if self.plateau_detected:
            stuck_signals.append("plateau_detected")
        if self.families_tried_count >= 3:
            stuck_signals.append("families_tried_count>=3")
        if self.stage_1_loop_count >= 1:
            stuck_signals.append("stage_1_loop_count>=1")
        if self.stage_2_loop_count >= 2:
            stuck_signals.append("stage_2_loop_count>=2")

        stuck_signal = bool(stuck_signals)
        unlocked = bool(enough_candidates and below_target and stuck_signal)

        locked_reason = None
        if not unlocked:
            if not enough_candidates:
                locked_reason = "not_enough_candidate_evidence"
            elif not below_target:
                locked_reason = "target_met_or_missing_score_evidence"
            elif not stuck_signal:
                locked_reason = "no_stuck_signal"

        self.stage_3_gate = StageGateState(
            checked=True,
            unlocked=unlocked,
            locked_reason=locked_reason,
            transition_reason="stage_3_gate_satisfied" if unlocked else None,
            enough_candidates=enough_candidates,
            below_target=bool(below_target),
            stuck_signal=stuck_signal,
            stuck_signals=stuck_signals,
        )
        self.stage_3_triggered = self.stage_3_gate.unlocked
        self.touch()
        return self.stage_3_gate

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "BrainV2State":
        """Build state from a JSON-like dict. Intended for tests and artifacts."""

        state = cls(
            run_id=str(data["run_id"]),
            current_stage=StageName(str(data.get("current_stage", StageName.STAGE_1_DATA_REASONING.value))),
            created_at=str(data.get("created_at", utc_now_iso())),
            updated_at=str(data.get("updated_at", utc_now_iso())),
            stage_1_loop_count=int(data.get("stage_1_loop_count", 0)),
            stage_2_loop_count=int(data.get("stage_2_loop_count", 0)),
            stage_3_triggered=bool(data.get("stage_3_triggered", False)),
            stage_transition_reason=data.get("stage_transition_reason"),
            god_supervisor_decision=data.get("god_supervisor_decision"),
            target_score=data.get("target_score"),
            best_score=data.get("best_score"),
            best_model_name=data.get("best_model_name"),
            score_gap=data.get("score_gap"),
            target_met=bool(data.get("target_met", False)),
            families_tried=[str(x) for x in data.get("families_tried", []) or []],
            feature_strategies_tried=[
                str(x) for x in data.get("feature_strategies_tried", []) or []
            ],
            recent_scores=[float(x) for x in data.get("recent_scores", []) or []],
            plateau_detected=bool(data.get("plateau_detected", False)),
            validation_reliable=bool(data.get("validation_reliable", True)),
            warnings=[str(x) for x in data.get("warnings", []) or []],
            errors=[str(x) for x in data.get("errors", []) or []],
            trace_path=data.get("trace_path"),
            model_comparison_path=data.get("model_comparison_path"),
            tool_decisions_path=data.get("tool_decisions_path"),
            supervisor_decisions_path=data.get("supervisor_decisions_path"),
            final_report_path=data.get("final_report_path"),
        )

        profile_data = data.get("profile_summary")
        if isinstance(profile_data, Mapping):
            state.profile_summary = ProfileSummary(**dict(profile_data))

        budget_data = data.get("budget_state")
        if isinstance(budget_data, Mapping):
            state.budget_state = BudgetState(**dict(budget_data))

        search_data = data.get("search_state")
        if isinstance(search_data, Mapping):
            state.search_state = SearchState(**dict(search_data))

        gate_data = data.get("stage_3_gate")
        if isinstance(gate_data, Mapping):
            state.stage_3_gate = StageGateState(**dict(gate_data))

        return state


def validate_brain_state(state: BrainV2State) -> None:
    """Validate high-level Brain V2 state invariants."""

    if not state.run_id:
        raise ValueError("run_id is required")

    if state.stage_1_loop_count < 0:
        raise ValueError("stage_1_loop_count cannot be negative")

    if state.stage_2_loop_count < 0:
        raise ValueError("stage_2_loop_count cannot be negative")

    if state.target_score is not None and state.target_score < 0:
        raise ValueError("target_score cannot be negative")

    if state.best_score is not None and state.best_score < 0:
        raise ValueError("best_score cannot be negative")

    if state.stage_3_triggered and not state.stage_3_gate.checked:
        raise ValueError("stage_3_triggered requires stage_3_gate.checked=True")

    for candidate in state.candidates:
        if not candidate.candidate_id:
            raise ValueError("candidate_id is required for every candidate")
        if candidate.score is not None and candidate.score < 0:
            raise ValueError(f"candidate score cannot be negative: {candidate.candidate_id}")


def make_initial_state(
    *,
    run_id: str,
    target_score: Optional[float] = None,
    current_stage: StageName = StageName.STAGE_1_DATA_REASONING,
) -> BrainV2State:
    """Create an initial Brain V2 state."""

    state = BrainV2State(
        run_id=run_id,
        current_stage=current_stage,
        target_score=target_score,
    )
    state.recompute_score_gap()
    validate_brain_state(state)
    return state


__all__ = [
    "BrainV2State",
    "BudgetState",
    "CandidateRecord",
    "CandidateStatus",
    "CapabilityType",
    "JsonDict",
    "KBGUIDanceRecord",
    "ProfileSummary",
    "RuntimeDecision",
    "SearchState",
    "SkillMatchRecord",
    "StageGateState",
    "SupervisorDecisionRecord",
    "ToolDecisionRecord",
    "ToolDecisionStatus",
    "make_initial_state",
    "validate_brain_state",
]
